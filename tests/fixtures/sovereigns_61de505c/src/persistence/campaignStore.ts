import { CAMPAIGN_STAGES, getCampaignStage, getCampaignStageById } from '../data/campaign';
import type { FactionId } from '../types/content';
import type { AIDifficulty } from '../types/game';
import {
  TOTAL_CAMPAIGN_STAGES,
  createDefaultCampaignProgress,
  validateCampaignProgress,
  type CampaignProgress,
} from '../types/save';
import {
  getDefaultStorage,
  interpretValidationResult,
  isPlainObject,
  sanitizeJsonValue,
  type PersistenceResult,
  type StorageLike,
} from './saveManager';

export { TOTAL_CAMPAIGN_STAGES };

export const CAMPAIGN_STORAGE_KEY = 'sota_campaign_progress_v1';

export interface StageVictoryDetails {
  turnsTaken?: number;
  factionId?: FactionId;
  difficulty?: AIDifficulty;
  score?: number;
  unitsLost?: number;
  enemiesDefeated?: number;
}

export interface StageAttemptDetails {
  factionId?: FactionId;
  difficulty?: AIDifficulty;
}

export interface CampaignStageStatus {
  stageNumber: number;
  stageId: string;
  unlocked: boolean;
  completed: boolean;
  bestTurns: number | null;
  bestScore: number | null;
  attempts: number;
  lastPlayedAt: string | null;
  completedAt: string | null;
}

export type CampaignProgressListener = (progress: CampaignProgress) => void;

interface ResolvedStageRef {
  stageNumber: number;
  stageId: string;
}

function resolveStageRef(stageNumberOrId: number | string): ResolvedStageRef | null {
  if (typeof stageNumberOrId === 'number') {
    if (!Number.isInteger(stageNumberOrId) || stageNumberOrId < 1 || stageNumberOrId > TOTAL_CAMPAIGN_STAGES) {
      return null;
    }
    const stageDef = getCampaignStage(stageNumberOrId) as unknown as Record<string, unknown> | undefined;
    const stageId = typeof stageDef?.id === 'string' ? stageDef.id : `stage-${stageNumberOrId}`;
    return { stageNumber: stageNumberOrId, stageId };
  }

  const byId = getCampaignStageById(stageNumberOrId) as unknown as Record<string, unknown> | undefined;
  if (byId) {
    const stageNumber =
      typeof byId.stageNumber === 'number'
        ? byId.stageNumber
        : typeof byId.number === 'number'
          ? byId.number
          : typeof byId.index === 'number'
            ? byId.index + 1
            : CAMPAIGN_STAGES.findIndex((s) => (s as unknown as Record<string, unknown>).id === stageNumberOrId) + 1;
    if (stageNumber >= 1 && stageNumber <= TOTAL_CAMPAIGN_STAGES) {
      return { stageNumber, stageId: stageNumberOrId };
    }
  }

  for (let i = 0; i < CAMPAIGN_STAGES.length; i += 1) {
    const rec = CAMPAIGN_STAGES[i] as unknown as Record<string, unknown>;
    if (rec.id === stageNumberOrId || rec.stageId === stageNumberOrId) {
      return { stageNumber: i + 1, stageId: stageNumberOrId };
    }
  }

  return null;
}

function getAllStageRefs(): ResolvedStageRef[] {
  const refs: ResolvedStageRef[] = [];
  for (let i = 1; i <= TOTAL_CAMPAIGN_STAGES; i += 1) {
    const resolved = resolveStageRef(i);
    if (resolved) {
      refs.push(resolved);
    }
  }
  return refs;
}

function cloneProgress(progress: CampaignProgress): CampaignProgress {
  return sanitizeJsonValue(JSON.parse(JSON.stringify(progress)) as CampaignProgress);
}

function getStageRecordContainer(rec: Record<string, unknown>): Record<string, unknown> | unknown[] | null {
  if (isPlainObject(rec.stages) || Array.isArray(rec.stages)) {
    return rec.stages as Record<string, unknown> | unknown[];
  }
  if (isPlainObject(rec.stageRecords) || Array.isArray(rec.stageRecords)) {
    return rec.stageRecords as Record<string, unknown> | unknown[];
  }
  if (isPlainObject(rec.completedStages)) {
    return rec.completedStages;
  }
  if (isPlainObject(rec.records) || Array.isArray(rec.records)) {
    return rec.records as Record<string, unknown> | unknown[];
  }
  return null;
}

function findStageRecord(rec: Record<string, unknown>, ref: ResolvedStageRef): Record<string, unknown> | null {
  const container = getStageRecordContainer(rec);
  if (!container) {
    return null;
  }
  if (Array.isArray(container)) {
    for (const item of container) {
      if (!isPlainObject(item)) {
        continue;
      }
      if (
        item.stageId === ref.stageId ||
        item.id === ref.stageId ||
        item.stageNumber === ref.stageNumber ||
        item.stage === ref.stageNumber
      ) {
        return item;
      }
    }
    const byIndex = container[ref.stageNumber - 1];
    return isPlainObject(byIndex) ? byIndex : null;
  }
  const direct = container[ref.stageId] ?? container[String(ref.stageNumber)];
  return isPlainObject(direct) ? direct : null;
}

function readHighestUnlocked(rec: Record<string, unknown>): number {
  if (typeof rec.highestUnlockedStage === 'number' && Number.isFinite(rec.highestUnlockedStage)) {
    return Math.max(1, Math.min(TOTAL_CAMPAIGN_STAGES, Math.floor(rec.highestUnlockedStage)));
  }
  if (typeof rec.unlockedStage === 'number' && Number.isFinite(rec.unlockedStage)) {
    return Math.max(1, Math.min(TOTAL_CAMPAIGN_STAGES, Math.floor(rec.unlockedStage)));
  }
  if (Array.isArray(rec.unlockedStages)) {
    let maxStage = 1;
    for (const item of rec.unlockedStages) {
      if (typeof item === 'number' && item > maxStage) {
        maxStage = item;
      } else if (typeof item === 'string') {
        const resolved = resolveStageRef(item);
        if (resolved && resolved.stageNumber > maxStage) {
          maxStage = resolved.stageNumber;
        }
      }
    }
    return Math.min(TOTAL_CAMPAIGN_STAGES, maxStage);
  }
  if (Array.isArray(rec.unlockedStageIds)) {
    let maxStage = 1;
    for (const item of rec.unlockedStageIds) {
      if (typeof item === 'string') {
        const resolved = resolveStageRef(item);
        if (resolved && resolved.stageNumber > maxStage) {
          maxStage = resolved.stageNumber;
        }
      }
    }
    return Math.min(TOTAL_CAMPAIGN_STAGES, maxStage);
  }
  let maxUnlocked = 1;
  for (const ref of getAllStageRefs()) {
    const stageRec = findStageRecord(rec, ref);
    if (stageRec?.unlocked === true && ref.stageNumber > maxUnlocked) {
      maxUnlocked = ref.stageNumber;
    }
  }
  return maxUnlocked;
}

function writeUnlockedStage(rec: Record<string, unknown>, targetStageNumber: number): void {
  const clamped = Math.max(1, Math.min(TOTAL_CAMPAIGN_STAGES, targetStageNumber));
  const targetRef = resolveStageRef(clamped);

  if (typeof rec.highestUnlockedStage === 'number') {
    rec.highestUnlockedStage = Math.max(rec.highestUnlockedStage, clamped);
  }
  if (typeof rec.unlockedStage === 'number') {
    rec.unlockedStage = Math.max(rec.unlockedStage, clamped);
  }
  if (Array.isArray(rec.unlockedStages)) {
    const sample = rec.unlockedStages[0];
    const value = typeof sample === 'string' && targetRef ? targetRef.stageId : clamped;
    if (!rec.unlockedStages.includes(value)) {
      rec.unlockedStages.push(value);
    }
  }
  if (Array.isArray(rec.unlockedStageIds) && targetRef && !rec.unlockedStageIds.includes(targetRef.stageId)) {
    rec.unlockedStageIds.push(targetRef.stageId);
  }
  if (targetRef) {
    const stageRec = findStageRecord(rec, targetRef);
    if (stageRec && 'unlocked' in stageRec) {
      stageRec.unlocked = true;
    }
  }
}

function isStageMarkedCompleted(rec: Record<string, unknown>, ref: ResolvedStageRef): boolean {
  if (Array.isArray(rec.completedStageIds) && rec.completedStageIds.includes(ref.stageId)) {
    return true;
  }
  if (Array.isArray(rec.completedStages)) {
    if (rec.completedStages.includes(ref.stageNumber) || rec.completedStages.includes(ref.stageId)) {
      return true;
    }
  }
  const stageRec = findStageRecord(rec, ref);
  return stageRec?.completed === true;
}

function isStageMarkedUnlocked(rec: Record<string, unknown>, ref: ResolvedStageRef): boolean {
  if (ref.stageNumber <= readHighestUnlocked(rec)) {
    return true;
  }
  if (Array.isArray(rec.unlockedStages)) {
    if (rec.unlockedStages.includes(ref.stageNumber) || rec.unlockedStages.includes(ref.stageId)) {
      return true;
    }
  }
  if (Array.isArray(rec.unlockedStageIds) && rec.unlockedStageIds.includes(ref.stageId)) {
    return true;
  }
  const stageRec = findStageRecord(rec, ref);
  return stageRec?.unlocked === true;
}

function upsertStageRecord(
  rec: Record<string, unknown>,
  ref: ResolvedStageRef,
  updater: (record: Record<string, unknown>) => void,
): void {
  const existing = findStageRecord(rec, ref);
  if (existing) {
    updater(existing);
    return;
  }
  const container = getStageRecordContainer(rec);
  const created: Record<string, unknown> = {
    stageId: ref.stageId,
    stageNumber: ref.stageNumber,
    unlocked: true,
    completed: false,
    attempts: 0,
    bestTurns: null,
    bestScore: null,
    lastPlayedAt: null,
    completedAt: null,
  };
  updater(created);
  if (Array.isArray(container)) {
    container.push(created);
  } else if (isPlainObject(container)) {
    container[ref.stageId] = created;
  }
}

function buildStageStatus(rec: Record<string, unknown>, ref: ResolvedStageRef): CampaignStageStatus {
  const stageRec = findStageRecord(rec, ref);
  return {
    stageNumber: ref.stageNumber,
    stageId: ref.stageId,
    unlocked: isStageMarkedUnlocked(rec, ref),
    completed: isStageMarkedCompleted(rec, ref),
    bestTurns: typeof stageRec?.bestTurns === 'number' && Number.isFinite(stageRec.bestTurns) ? stageRec.bestTurns : null,
    bestScore: typeof stageRec?.bestScore === 'number' && Number.isFinite(stageRec.bestScore) ? stageRec.bestScore : null,
    attempts: typeof stageRec?.attempts === 'number' && Number.isFinite(stageRec.attempts) ? stageRec.attempts : 0,
    lastPlayedAt: typeof stageRec?.lastPlayedAt === 'string' ? stageRec.lastPlayedAt : null,
    completedAt: typeof stageRec?.completedAt === 'string' ? stageRec.completedAt : null,
  };
}

export class CampaignStore {
  private readonly storage: StorageLike;
  private readonly listeners = new Set<CampaignProgressListener>();

  constructor(storage?: StorageLike) {
    this.storage = storage ?? getDefaultStorage();
  }

  load(): CampaignProgress {
    const defaults = createDefaultCampaignProgress();
    try {
      const raw = this.storage.getItem(CAMPAIGN_STORAGE_KEY);
      if (!raw) {
        return defaults;
      }
      const parsed = sanitizeJsonValue(JSON.parse(raw));
      const check = interpretValidationResult(validateCampaignProgress(parsed));
      if (!check.valid || !isPlainObject(parsed)) {
        return defaults;
      }
      return cloneProgress(parsed as unknown as CampaignProgress);
    } catch {
      return defaults;
    }
  }

  getProgress(): CampaignProgress {
    return this.load();
  }

  save(progress: CampaignProgress): PersistenceResult<CampaignProgress> {
    try {
      const cloned = cloneProgress(progress);
      const rec = cloned as unknown as Record<string, unknown>;
      if ('updatedAt' in rec) {
        rec.updatedAt = new Date().toISOString();
      }
      const check = interpretValidationResult(validateCampaignProgress(cloned));
      if (!check.valid) {
        return { ok: false, error: check.errors[0] ?? 'Invalid campaign progress', errors: check.errors };
      }
      this.storage.setItem(CAMPAIGN_STORAGE_KEY, JSON.stringify(cloned));
      this.notify(cloned);
      return { ok: true, data: cloned };
    } catch (err) {
      return {
        ok: false,
        error: err instanceof Error ? err.message : 'Failed to save campaign progress',
      };
    }
  }

  reset(): CampaignProgress {
    const defaults = createDefaultCampaignProgress();
    try {
      this.storage.setItem(CAMPAIGN_STORAGE_KEY, JSON.stringify(defaults));
    } catch {
      // Ignore storage errors during reset
    }
    this.notify(defaults);
    return defaults;
  }

  getHighestUnlockedStage(): number {
    const rec = this.load() as unknown as Record<string, unknown>;
    return readHighestUnlocked(rec);
  }

  isStageUnlocked(stageNumberOrId: number | string): boolean {
    const ref = resolveStageRef(stageNumberOrId);
    if (!ref) {
      return false;
    }
    const rec = this.load() as unknown as Record<string, unknown>;
    return isStageMarkedUnlocked(rec, ref);
  }

  isStageCompleted(stageNumberOrId: number | string): boolean {
    const ref = resolveStageRef(stageNumberOrId);
    if (!ref) {
      return false;
    }
    const rec = this.load() as unknown as Record<string, unknown>;
    return isStageMarkedCompleted(rec, ref);
  }

  getCompletedStageCount(): number {
    const rec = this.load() as unknown as Record<string, unknown>;
    let count = 0;
    for (const ref of getAllStageRefs()) {
      if (isStageMarkedCompleted(rec, ref)) {
        count += 1;
      }
    }
    return count;
  }

  isCampaignCompleted(): boolean {
    return this.getCompletedStageCount() >= TOTAL_CAMPAIGN_STAGES;
  }

  getStageStatus(stageNumberOrId: number | string): CampaignStageStatus | null {
    const ref = resolveStageRef(stageNumberOrId);
    if (!ref) {
      return null;
    }
    const rec = this.load() as unknown as Record<string, unknown>;
    return buildStageStatus(rec, ref);
  }

  getAllStageStatuses(): CampaignStageStatus[] {
    const rec = this.load() as unknown as Record<string, unknown>;
    return getAllStageRefs().map((ref) => buildStageStatus(rec, ref));
  }

  unlockStage(stageNumberOrId: number | string): PersistenceResult<CampaignProgress> {
    const ref = resolveStageRef(stageNumberOrId);
    if (!ref) {
      return { ok: false, error: `Unknown campaign stage: ${String(stageNumberOrId)}` };
    }
    const progress = this.load();
    const rec = progress as unknown as Record<string, unknown>;
    writeUnlockedStage(rec, ref.stageNumber);
    return this.save(progress);
  }

  recordStageAttempt(
    stageNumberOrId: number | string,
    details?: StageAttemptDetails,
  ): PersistenceResult<CampaignProgress> {
    const ref = resolveStageRef(stageNumberOrId);
    if (!ref) {
      return { ok: false, error: `Unknown campaign stage: ${String(stageNumberOrId)}` };
    }
    const progress = this.load();
    const rec = progress as unknown as Record<string, unknown>;
    const now = new Date().toISOString();

    upsertStageRecord(rec, ref, (stageRec) => {
      const currentAttempts = typeof stageRec.attempts === 'number' && Number.isFinite(stageRec.attempts) ? stageRec.attempts : 0;
      stageRec.attempts = currentAttempts + 1;
      stageRec.lastPlayedAt = now;
      if (details?.factionId) {
        stageRec.factionId = details.factionId;
      }
      if (details?.difficulty) {
        stageRec.difficulty = details.difficulty;
      }
    });

    if (typeof rec.lastPlayedStage === 'number') {
      rec.lastPlayedStage = ref.stageNumber;
    }
    if (typeof rec.lastPlayedStageId === 'string') {
      rec.lastPlayedStageId = ref.stageId;
    }

    return this.save(progress);
  }

  recordStageVictory(
    stageNumberOrId: number | string,
    details?: StageVictoryDetails,
  ): PersistenceResult<CampaignProgress> {
    const ref = resolveStageRef(stageNumberOrId);
    if (!ref) {
      return { ok: false, error: `Unknown campaign stage: ${String(stageNumberOrId)}` };
    }
    const progress = this.load();
    const rec = progress as unknown as Record<string, unknown>;
    const now = new Date().toISOString();

    if (Array.isArray(rec.completedStageIds) && !rec.completedStageIds.includes(ref.stageId)) {
      rec.completedStageIds.push(ref.stageId);
    }
    if (Array.isArray(rec.completedStages)) {
      const sample = rec.completedStages[0];
      const value = typeof sample === 'string' ? ref.stageId : ref.stageNumber;
      if (!rec.completedStages.includes(value)) {
        rec.completedStages.push(value);
      }
    }

    upsertStageRecord(rec, ref, (stageRec) => {
      stageRec.unlocked = true;
      stageRec.completed = true;
      stageRec.lastPlayedAt = now;
      if (!stageRec.completedAt) {
        stageRec.completedAt = now;
      }
      const prevAttempts = typeof stageRec.attempts === 'number' && Number.isFinite(stageRec.attempts) ? stageRec.attempts : 0;
      stageRec.attempts = Math.max(1, prevAttempts);

      if (typeof details?.turnsTaken === 'number' && Number.isFinite(details.turnsTaken) && details.turnsTaken > 0) {
        const prevBest = typeof stageRec.bestTurns === 'number' && Number.isFinite(stageRec.bestTurns) ? stageRec.bestTurns : null;
        if (prevBest === null || details.turnsTaken < prevBest) {
          stageRec.bestTurns = Math.floor(details.turnsTaken);
        }
      }
      if (typeof details?.score === 'number' && Number.isFinite(details.score)) {
        const prevScore = typeof stageRec.bestScore === 'number' && Number.isFinite(stageRec.bestScore) ? stageRec.bestScore : null;
        if (prevScore === null || details.score > prevScore) {
          stageRec.bestScore = Math.floor(details.score);
        }
      }
      if (details?.factionId) {
        stageRec.factionId = details.factionId;
      }
      if (details?.difficulty) {
        stageRec.difficulty = details.difficulty;
      }
    });

    writeUnlockedStage(rec, ref.stageNumber);
    if (ref.stageNumber < TOTAL_CAMPAIGN_STAGES) {
      writeUnlockedStage(rec, ref.stageNumber + 1);
    }

    if (typeof rec.lastPlayedStage === 'number') {
      rec.lastPlayedStage = ref.stageNumber;
    }
    if (typeof rec.lastPlayedStageId === 'string') {
      rec.lastPlayedStageId = ref.stageId;
    }
    if (typeof rec.totalVictories === 'number') {
      rec.totalVictories += 1;
    }

    return this.save(progress);
  }

  exportToJson(): string {
    return JSON.stringify(this.load(), null, 2);
  }

  importFromJson(json: string): PersistenceResult<CampaignProgress> {
    try {
      const parsed = sanitizeJsonValue(JSON.parse(json));
      if (!isPlainObject(parsed)) {
        return { ok: false, error: 'Campaign progress JSON must be an object' };
      }
      const check = interpretValidationResult(validateCampaignProgress(parsed));
      if (!check.valid) {
        return { ok: false, error: check.errors[0] ?? 'Invalid campaign progress payload', errors: check.errors };
      }
      return this.save(parsed as unknown as CampaignProgress);
    } catch (err) {
      return {
        ok: false,
        error: err instanceof Error ? err.message : 'Failed to parse campaign progress JSON',
      };
    }
  }

  subscribe(listener: CampaignProgressListener): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  private notify(progress: CampaignProgress): void {
    for (const listener of this.listeners) {
      try {
        listener(cloneProgress(progress));
      } catch {
        // Isolate listener exceptions from persistence flow
      }
    }
  }
}

export function createCampaignStore(storage?: StorageLike): CampaignStore {
  return new CampaignStore(storage);
}

export const campaignStore = new CampaignStore();

