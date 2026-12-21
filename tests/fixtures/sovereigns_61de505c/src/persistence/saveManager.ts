import type { GameState } from '../types/game';
import {
  MAX_SAVE_SLOTS,
  SAVE_SCHEMA_VERSION,
  createDefaultUserSettings,
  validateSaveGamePayload,
  type SaveGamePayload,
  type SaveSlotMetadata,
  type UserSettings,
  type ValidationResult,
} from '../types/save';

export { MAX_SAVE_SLOTS, SAVE_SCHEMA_VERSION };

export const SAVE_SLOT_KEY_PREFIX = 'sota_save_slot_v1_';
export const AUTOSAVE_STORAGE_KEY = 'sota_autosave_v1';
export const SETTINGS_STORAGE_KEY = 'sota_user_settings_v1';
export const MAX_SAVE_PAYLOAD_BYTES = 2 * 1024 * 1024;

const MAX_SANITIZE_DEPTH = 32;
const FORBIDDEN_JSON_KEYS = new Set(['__proto__', 'constructor', 'prototype']);

export interface StorageLike {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
  clear?(): void;
}

export interface PersistenceResult<T> {
  ok: boolean;
  data?: T;
  error?: string;
  errors?: string[];
}

export interface NormalizedValidationResult {
  valid: boolean;
  errors: string[];
}

export interface SerializeSaveOptions {
  slotId?: string;
  slotIndex?: number;
  label?: string;
  savedAt?: string;
}

export interface SaveSlotSummary {
  slot: number;
  slotId: string;
  occupied: boolean;
  corrupted: boolean;
  metadata: SaveSlotMetadata | null;
  savedAt: string | null;
}

export class MemoryStorage implements StorageLike {
  private readonly store = new Map<string, string>();

  getItem(key: string): string | null {
    return this.store.has(key) ? (this.store.get(key) ?? null) : null;
  }

  setItem(key: string, value: string): void {
    this.store.set(key, String(value));
  }

  removeItem(key: string): void {
    this.store.delete(key);
  }

  clear(): void {
    this.store.clear();
  }
}

export function createMemoryStorage(): MemoryStorage {
  return new MemoryStorage();
}

let fallbackMemoryStorage: MemoryStorage | null = null;

export function getDefaultStorage(): StorageLike {
  try {
    if (typeof globalThis !== 'undefined' && 'localStorage' in globalThis && globalThis.localStorage) {
      const probeKey = '__sota_storage_probe__';
      globalThis.localStorage.setItem(probeKey, '1');
      globalThis.localStorage.removeItem(probeKey);
      return globalThis.localStorage;
    }
  } catch {
    // Fall back to in-memory storage when localStorage is unavailable or restricted.
  }
  if (!fallbackMemoryStorage) {
    fallbackMemoryStorage = new MemoryStorage();
  }
  return fallbackMemoryStorage;
}

export function isPlainObject(value: unknown): value is Record<string, unknown> {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    return false;
  }
  const proto = Object.getPrototypeOf(value);
  return proto === Object.prototype || proto === null;
}

function sanitizeValueRecursive(value: unknown, depth: number): unknown {
  if (depth > MAX_SANITIZE_DEPTH) {
    throw new Error('Save payload exceeds maximum nesting depth');
  }
  if (value === null || typeof value !== 'object') {
    return value;
  }
  if (Array.isArray(value)) {
    return value.map((item) => sanitizeValueRecursive(item, depth + 1));
  }
  if (!isPlainObject(value)) {
    return value;
  }
  const clean: Record<string, unknown> = {};
  for (const [key, entry] of Object.entries(value)) {
    if (FORBIDDEN_JSON_KEYS.has(key)) {
      continue;
    }
    clean[key] = sanitizeValueRecursive(entry, depth + 1);
  }
  return clean;
}

export function sanitizeJsonValue<T>(value: T): T {
  return sanitizeValueRecursive(value, 0) as T;
}

export function interpretValidationResult(result: ValidationResult | unknown): NormalizedValidationResult {
  if (typeof result === 'boolean') {
    return {
      valid: result,
      errors: result ? [] : ['Payload failed schema validation'],
    };
  }
  if (isPlainObject(result)) {
    const valid =
      typeof result.valid === 'boolean'
        ? result.valid
        : typeof result.ok === 'boolean'
          ? result.ok
          : false;
    const errors: string[] = [];
    if (Array.isArray(result.errors)) {
      for (const item of result.errors) {
        if (typeof item === 'string' && item.trim().length > 0) {
          errors.push(item);
        }
      }
    }
    if (typeof result.error === 'string' && result.error.trim().length > 0 && !errors.includes(result.error)) {
      errors.push(result.error);
    }
    if (!valid && errors.length === 0) {
      errors.push('Payload failed schema validation');
    }
    return { valid, errors };
  }
  return { valid: false, errors: ['Invalid validation result'] };
}

function cloneJsonSafe<T>(value: T): T {
  return sanitizeJsonValue(JSON.parse(JSON.stringify(value)) as T);
}

function readStringField(rec: Record<string, unknown>, keys: string[], fallback: string): string {
  for (const key of keys) {
    const val = rec[key];
    if (typeof val === 'string' && val.length > 0) {
      return val;
    }
  }
  return fallback;
}

function readNumberField(rec: Record<string, unknown>, keys: string[], fallback: number): number {
  for (const key of keys) {
    const val = rec[key];
    if (typeof val === 'number' && Number.isFinite(val)) {
      return val;
    }
  }
  return fallback;
}

function resolveSlotKey(slot: number | string): { key: string; slotId: string; slotIndex: number } | null {
  if (typeof slot === 'number') {
    if (!Number.isInteger(slot) || slot < 1 || slot > MAX_SAVE_SLOTS) {
      return null;
    }
    return {
      key: `${SAVE_SLOT_KEY_PREFIX}${slot}`,
      slotId: `slot-${slot}`,
      slotIndex: slot,
    };
  }
  const trimmed = slot.trim();
  if (trimmed.length === 0) {
    return null;
  }
  if (trimmed === 'autosave') {
    return { key: AUTOSAVE_STORAGE_KEY, slotId: 'autosave', slotIndex: 0 };
  }
  const numericMatch = /^(?:slot-)?(\d+)$/.exec(trimmed);
  if (numericMatch) {
    const parsed = Number.parseInt(numericMatch[1], 10);
    if (parsed >= 1 && parsed <= MAX_SAVE_SLOTS) {
      return {
        key: `${SAVE_SLOT_KEY_PREFIX}${parsed}`,
        slotId: `slot-${parsed}`,
        slotIndex: parsed,
      };
    }
  }
  return null;
}

export function buildSaveMetadata(state: GameState, options: SerializeSaveOptions = {}): SaveSlotMetadata {
  const rec = state as unknown as Record<string, unknown>;
  const savedAt = options.savedAt ?? new Date().toISOString();
  const slotId = options.slotId ?? (typeof options.slotIndex === 'number' ? `slot-${options.slotIndex}` : 'export');
  const turnNumber = readNumberField(rec, ['turnNumber', 'turn', 'round'], 1);
  const mode = readStringField(rec, ['mode', 'gameMode'], 'skirmish');
  const mapId = readStringField(rec, ['mapId'], 'unknown-map');

  const playersRaw = Array.isArray(rec.players) ? rec.players : [];
  const activePlayerIndex = readNumberField(rec, ['activePlayerIndex', 'currentPlayerIndex'], 0);
  const activePlayerId = readStringField(rec, ['activePlayerId', 'currentPlayerId'], '');

  let activePlayerRec: Record<string, unknown> | null = null;
  if (activePlayerId) {
    for (const p of playersRaw) {
      if (isPlainObject(p) && p.id === activePlayerId) {
        activePlayerRec = p;
        break;
      }
    }
  }
  if (!activePlayerRec && isPlainObject(playersRaw[activePlayerIndex])) {
    activePlayerRec = playersRaw[activePlayerIndex] as Record<string, unknown>;
  }

  const resolvedPlayerId = activePlayerRec
    ? readStringField(activePlayerRec, ['id'], activePlayerId || 'player-1')
    : activePlayerId || 'player-1';
  const activePlayerName = activePlayerRec
    ? readStringField(activePlayerRec, ['name', 'label'], resolvedPlayerId)
    : resolvedPlayerId;
  const activeFactionId = activePlayerRec
    ? readStringField(activePlayerRec, ['factionId', 'faction'], 'ember_dominion')
    : 'ember_dominion';

  const defaultLabel = `${activePlayerName} - Turn ${turnNumber}`;
  const label = options.label && options.label.trim().length > 0 ? options.label.trim() : defaultLabel;

  const metadata: Record<string, unknown> = {
    slotId,
    slotIndex: options.slotIndex ?? 0,
    name: label,
    label,
    savedAt,
    turnNumber,
    mode,
    mapId,
    activePlayerId: resolvedPlayerId,
    activePlayerName,
    activeFactionId,
    playerCount: playersRaw.length,
  };

  return metadata as unknown as SaveSlotMetadata;
}

export function serializeGameState(state: GameState, options: SerializeSaveOptions = {}): SaveGamePayload {
  const savedAt = options.savedAt ?? new Date().toISOString();
  const clonedState = cloneJsonSafe(state);
  const metadata = buildSaveMetadata(clonedState, { ...options, savedAt });

  const payload: Record<string, unknown> = {
    schemaVersion: SAVE_SCHEMA_VERSION,
    savedAt,
    metadata,
    state: clonedState,
  };

  return payload as unknown as SaveGamePayload;
}

export function extractGameState(payload: SaveGamePayload): GameState | null {
  const rec = payload as unknown as Record<string, unknown>;
  const candidate = rec.state ?? rec.gameState;
  if (!isPlainObject(candidate)) {
    return null;
  }
  return cloneJsonSafe(candidate as unknown as GameState);
}

export function parseAndValidateSaveJson(rawJson: string): PersistenceResult<SaveGamePayload> {
  if (typeof rawJson !== 'string' || rawJson.trim().length === 0) {
    return { ok: false, error: 'Save payload is empty', errors: ['Save payload is empty'] };
  }
  if (rawJson.length > MAX_SAVE_PAYLOAD_BYTES) {
    return {
      ok: false,
      error: 'Save payload exceeds maximum allowed size',
      errors: ['Save payload exceeds maximum allowed size'],
    };
  }
  try {
    const parsed = sanitizeJsonValue(JSON.parse(rawJson));
    if (!isPlainObject(parsed)) {
      return { ok: false, error: 'Save payload must be a JSON object', errors: ['Save payload must be a JSON object'] };
    }
    const check = interpretValidationResult(validateSaveGamePayload(parsed));
    if (!check.valid) {
      return { ok: false, error: check.errors[0] ?? 'Invalid save payload', errors: check.errors };
    }
    return { ok: true, data: parsed as unknown as SaveGamePayload };
  } catch (err) {
    const message = err instanceof Error ? err.message : 'Failed to parse save JSON';
    return { ok: false, error: message, errors: [message] };
  }
}

export function exportSaveToJson(payload: SaveGamePayload): string {
  return JSON.stringify(sanitizeJsonValue(payload), null, 2);
}

function mergeUserSettings(defaults: UserSettings, candidate: unknown): UserSettings {
  if (!isPlainObject(candidate)) {
    return defaults;
  }
  const defRec = cloneJsonSafe(defaults) as unknown as Record<string, unknown>;
  for (const [key, defaultValue] of Object.entries(defRec)) {
    const incoming = candidate[key];
    if (incoming === undefined || incoming === null) {
      continue;
    }
    if (isPlainObject(defaultValue) && isPlainObject(incoming)) {
      const mergedSub: Record<string, unknown> = { ...defaultValue };
      for (const [subKey, subDefault] of Object.entries(defaultValue)) {
        const subIncoming = incoming[subKey];
        if (typeof subIncoming === typeof subDefault) {
          if (typeof subIncoming === 'number' && !Number.isFinite(subIncoming)) {
            continue;
          }
          mergedSub[subKey] = subIncoming;
        }
      }
      defRec[key] = mergedSub;
    } else if (typeof incoming === typeof defaultValue) {
      if (typeof incoming === 'number' && !Number.isFinite(incoming)) {
        continue;
      }
      defRec[key] = incoming;
    }
  }
  return defRec as unknown as UserSettings;
}

export class SaveManager {
  private readonly storage: StorageLike;

  constructor(storage?: StorageLike) {
    this.storage = storage ?? getDefaultStorage();
  }

  saveToSlot(slot: number | string, state: GameState, label?: string): PersistenceResult<SaveGamePayload> {
    const resolved = resolveSlotKey(slot);
    if (!resolved) {
      return { ok: false, error: `Invalid save slot: ${String(slot)}` };
    }
    try {
      const payload = serializeGameState(state, {
        slotId: resolved.slotId,
        slotIndex: resolved.slotIndex,
        label,
      });
      const check = interpretValidationResult(validateSaveGamePayload(payload));
      if (!check.valid) {
        return { ok: false, error: check.errors[0] ?? 'Save payload validation failed', errors: check.errors };
      }
      const serialized = JSON.stringify(payload);
      if (serialized.length > MAX_SAVE_PAYLOAD_BYTES) {
        return { ok: false, error: 'Serialized save exceeds maximum allowed size' };
      }
      this.storage.setItem(resolved.key, serialized);
      return { ok: true, data: payload };
    } catch (err) {
      return {
        ok: false,
        error: err instanceof Error ? err.message : 'Failed to write save slot',
      };
    }
  }

  loadFromSlot(slot: number | string): PersistenceResult<SaveGamePayload> {
    const resolved = resolveSlotKey(slot);
    if (!resolved) {
      return { ok: false, error: `Invalid save slot: ${String(slot)}` };
    }
    try {
      const raw = this.storage.getItem(resolved.key);
      if (!raw) {
        return { ok: false, error: `Save slot ${resolved.slotId} is empty` };
      }
      return parseAndValidateSaveJson(raw);
    } catch (err) {
      return {
        ok: false,
        error: err instanceof Error ? err.message : 'Failed to read save slot',
      };
    }
  }

  deleteSlot(slot: number | string): PersistenceResult<boolean> {
    const resolved = resolveSlotKey(slot);
    if (!resolved) {
      return { ok: false, error: `Invalid save slot: ${String(slot)}` };
    }
    try {
      this.storage.removeItem(resolved.key);
      return { ok: true, data: true };
    } catch (err) {
      return {
        ok: false,
        error: err instanceof Error ? err.message : 'Failed to delete save slot',
      };
    }
  }

  hasSlot(slot: number | string): boolean {
    const resolved = resolveSlotKey(slot);
    if (!resolved) {
      return false;
    }
    try {
      return this.storage.getItem(resolved.key) !== null;
    } catch {
      return false;
    }
  }

  listSlots(): SaveSlotSummary[] {
    const summaries: SaveSlotSummary[] = [];
    for (let slot = 1; slot <= MAX_SAVE_SLOTS; slot += 1) {
      const resolved = resolveSlotKey(slot);
      if (!resolved) {
        continue;
      }
      let raw: string | null = null;
      try {
        raw = this.storage.getItem(resolved.key);
      } catch {
        raw = null;
      }
      if (!raw) {
        summaries.push({
          slot,
          slotId: resolved.slotId,
          occupied: false,
          corrupted: false,
          metadata: null,
          savedAt: null,
        });
        continue;
      }
      const parsed = parseAndValidateSaveJson(raw);
      if (!parsed.ok || !parsed.data) {
        summaries.push({
          slot,
          slotId: resolved.slotId,
          occupied: true,
          corrupted: true,
          metadata: null,
          savedAt: null,
        });
        continue;
      }
      const payloadRec = parsed.data as unknown as Record<string, unknown>;
      const metadata = isPlainObject(payloadRec.metadata)
        ? (payloadRec.metadata as unknown as SaveSlotMetadata)
        : null;
      const savedAt =
        typeof payloadRec.savedAt === 'string'
          ? payloadRec.savedAt
          : isPlainObject(payloadRec.metadata) && typeof payloadRec.metadata.savedAt === 'string'
            ? payloadRec.metadata.savedAt
            : null;
      summaries.push({
        slot,
        slotId: resolved.slotId,
        occupied: true,
        corrupted: false,
        metadata,
        savedAt,
      });
    }
    return summaries;
  }

  saveAutosave(state: GameState, label = 'Autosave'): PersistenceResult<SaveGamePayload> {
    return this.saveToSlot('autosave', state, label);
  }

  loadAutosave(): PersistenceResult<SaveGamePayload> {
    return this.loadFromSlot('autosave');
  }

  clearAutosave(): PersistenceResult<boolean> {
    return this.deleteSlot('autosave');
  }

  exportSlotJson(slot: number | string): PersistenceResult<string> {
    const loaded = this.loadFromSlot(slot);
    if (!loaded.ok || !loaded.data) {
      return { ok: false, error: loaded.error ?? 'Failed to export save slot', errors: loaded.errors };
    }
    return { ok: true, data: exportSaveToJson(loaded.data) };
  }

  exportStateJson(state: GameState, label?: string): PersistenceResult<string> {
    try {
      const payload = serializeGameState(state, { slotId: 'export', label });
      const check = interpretValidationResult(validateSaveGamePayload(payload));
      if (!check.valid) {
        return { ok: false, error: check.errors[0] ?? 'Save payload validation failed', errors: check.errors };
      }
      return { ok: true, data: exportSaveToJson(payload) };
    } catch (err) {
      return {
        ok: false,
        error: err instanceof Error ? err.message : 'Failed to export match state',
      };
    }
  }

  importJsonToSlot(slot: number | string, rawJson: string): PersistenceResult<SaveGamePayload> {
    const resolved = resolveSlotKey(slot);
    if (!resolved) {
      return { ok: false, error: `Invalid save slot: ${String(slot)}` };
    }
    const parsed = parseAndValidateSaveJson(rawJson);
    if (!parsed.ok || !parsed.data) {
      return parsed;
    }
    try {
      const cloned = cloneJsonSafe(parsed.data);
      const rec = cloned as unknown as Record<string, unknown>;
      if (isPlainObject(rec.metadata)) {
        rec.metadata.slotId = resolved.slotId;
        rec.metadata.slotIndex = resolved.slotIndex;
      }
      this.storage.setItem(resolved.key, JSON.stringify(cloned));
      return { ok: true, data: cloned };
    } catch (err) {
      return {
        ok: false,
        error: err instanceof Error ? err.message : 'Failed to import save into slot',
      };
    }
  }

  loadSettings(): UserSettings {
    const defaults = createDefaultUserSettings();
    try {
      const raw = this.storage.getItem(SETTINGS_STORAGE_KEY);
      if (!raw) {
        return defaults;
      }
      const parsed = sanitizeJsonValue(JSON.parse(raw));
      return mergeUserSettings(defaults, parsed);
    } catch {
      return defaults;
    }
  }

  saveSettings(settings: UserSettings): PersistenceResult<UserSettings> {
    try {
      const defaults = createDefaultUserSettings();
      const sanitized = mergeUserSettings(defaults, sanitizeJsonValue(settings));
      this.storage.setItem(SETTINGS_STORAGE_KEY, JSON.stringify(sanitized));
      return { ok: true, data: sanitized };
    } catch (err) {
      return {
        ok: false,
        error: err instanceof Error ? err.message : 'Failed to save user settings',
      };
    }
  }

  updateSettings(patch: Partial<UserSettings>): PersistenceResult<UserSettings> {
    const current = this.loadSettings();
    const merged = mergeUserSettings(current, sanitizeJsonValue(patch));
    return this.saveSettings(merged);
  }

  resetSettings(): UserSettings {
    const defaults = createDefaultUserSettings();
    try {
      this.storage.setItem(SETTINGS_STORAGE_KEY, JSON.stringify(defaults));
    } catch {
      // Ignore storage write errors on reset.
    }
    return defaults;
  }

  clearAllSaves(): void {
    for (let slot = 1; slot <= MAX_SAVE_SLOTS; slot += 1) {
      this.deleteSlot(slot);
    }
    this.clearAutosave();
  }
}

let defaultSaveManager: SaveManager | null = null;

export function getSaveManager(): SaveManager {
  if (!defaultSaveManager) {
    defaultSaveManager = new SaveManager();
  }
  return defaultSaveManager;
}

export const saveManager = getSaveManager();

