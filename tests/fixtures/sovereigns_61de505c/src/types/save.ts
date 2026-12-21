import type { FactionId } from './content';
import type { GameMode, GameState } from './game';

export const SAVE_SCHEMA_VERSION = 1;
export const MAX_SAVE_SLOTS = 6;
export const TOTAL_CAMPAIGN_STAGES = 5;

export interface AudioSettings {
  readonly masterVolume: number;
  readonly musicVolume: number;
  readonly sfxVolume: number;
  readonly ambientVolume: number;
  readonly muted: boolean;
}

export interface DisplaySettings {
  readonly animationSpeed: 'normal' | 'fast';
  readonly showHexCoords: boolean;
  readonly showCombatOdds: boolean;
  readonly fogOfWarDefault: boolean;
  readonly highContrastHud: boolean;
}

export interface UserSettings {
  readonly schemaVersion: number;
  readonly audio: AudioSettings;
  readonly display: DisplaySettings;
}

export interface CampaignStageRecord {
  readonly stageNumber: number;
  readonly stageId: string;
  readonly completed: boolean;
  readonly bestTurns: number | null;
  readonly completedAtIso: string | null;
}

export interface CampaignProgress {
  readonly schemaVersion: number;
  readonly unlockedStage: number;
  readonly stages: readonly CampaignStageRecord[];
}

export interface SaveSlotMetadata {
  readonly slotId: string;
  readonly label: string;
  readonly savedAtIso: string;
  readonly mapId: string;
  readonly mode: GameMode;
  readonly turn: number;
  readonly activePlayerName: string;
  readonly activeFactionId: FactionId;
}

export interface SaveGamePayload {
  readonly schemaVersion: number;
  readonly metadata: SaveSlotMetadata;
  readonly gameState: GameState;
}

export type ValidationResult<T> =
  | { readonly valid: true; readonly data: T }
  | { readonly valid: false; readonly errors: readonly string[] };

const VALID_FACTIONS: ReadonlySet<string> = new Set([
  'ember_dominion',
  'verdant_covenant',
  'astral_conclave',
  'umbral_dynasty',
]);

const VALID_MODES: ReadonlySet<string> = new Set([
  'skirmish',
  'campaign',
  'tutorial',
  'hotseat',
  'ai_soak',
]);

const VALID_MATCH_STATUSES: ReadonlySet<string> = new Set([
  'active',
  'victory',
  'draw',
]);

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function clamp01(value: unknown, fallback: number): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return fallback;
  }
  return Math.max(0, Math.min(1, value));
}

export function createDefaultUserSettings(): UserSettings {
  return {
    schemaVersion: SAVE_SCHEMA_VERSION,
    audio: {
      masterVolume: 0.85,
      musicVolume: 0.55,
      sfxVolume: 0.8,
      ambientVolume: 0.4,
      muted: false,
    },
    display: {
      animationSpeed: 'normal',
      showHexCoords: false,
      showCombatOdds: true,
      fogOfWarDefault: false,
      highContrastHud: false,
    },
  };
}

export function createDefaultCampaignProgress(): CampaignProgress {
  const stages: CampaignStageRecord[] = [];
  for (let i = 1; i <= TOTAL_CAMPAIGN_STAGES; i += 1) {
    stages.push({
      stageNumber: i,
      stageId: `campaign_stage_${i}`,
      completed: false,
      bestTurns: null,
      completedAtIso: null,
    });
  }
  return {
    schemaVersion: SAVE_SCHEMA_VERSION,
    unlockedStage: 1,
    stages,
  };
}

export function validateUserSettings(raw: unknown): ValidationResult<UserSettings> {
  if (!isRecord(raw)) {
    return { valid: false, errors: ['Settings payload must be an object.'] };
  }
  const defaults = createDefaultUserSettings();
  const audioRaw = isRecord(raw.audio) ? raw.audio : {};
  const displayRaw = isRecord(raw.display) ? raw.display : {};

  const sanitized: UserSettings = {
    schemaVersion: SAVE_SCHEMA_VERSION,
    audio: {
      masterVolume: clamp01(audioRaw.masterVolume, defaults.audio.masterVolume),
      musicVolume: clamp01(audioRaw.musicVolume, defaults.audio.musicVolume),
      sfxVolume: clamp01(audioRaw.sfxVolume, defaults.audio.sfxVolume),
      ambientVolume: clamp01(audioRaw.ambientVolume, defaults.audio.ambientVolume),
      muted: typeof audioRaw.muted === 'boolean' ? audioRaw.muted : defaults.audio.muted,
    },
    display: {
      animationSpeed:
        displayRaw.animationSpeed === 'fast' || displayRaw.animationSpeed === 'normal'
          ? displayRaw.animationSpeed
          : defaults.display.animationSpeed,
      showHexCoords:
        typeof displayRaw.showHexCoords === 'boolean'
          ? displayRaw.showHexCoords
          : defaults.display.showHexCoords,
      showCombatOdds:
        typeof displayRaw.showCombatOdds === 'boolean'
          ? displayRaw.showCombatOdds
          : defaults.display.showCombatOdds,
      fogOfWarDefault:
        typeof displayRaw.fogOfWarDefault === 'boolean'
          ? displayRaw.fogOfWarDefault
          : defaults.display.fogOfWarDefault,
      highContrastHud:
        typeof displayRaw.highContrastHud === 'boolean'
          ? displayRaw.highContrastHud
          : defaults.display.highContrastHud,
    },
  };

  return { valid: true, data: sanitized };
}

export function validateCampaignProgress(raw: unknown): ValidationResult<CampaignProgress> {
  const errors: string[] = [];
  if (!isRecord(raw)) {
    return { valid: false, errors: ['Campaign progress must be an object.'] };
  }
  if (raw.schemaVersion !== SAVE_SCHEMA_VERSION) {
    errors.push(`Unsupported campaign schemaVersion: ${String(raw.schemaVersion)}`);
  }
  if (
    typeof raw.unlockedStage !== 'number' ||
    !Number.isInteger(raw.unlockedStage) ||
    raw.unlockedStage < 1 ||
    raw.unlockedStage > TOTAL_CAMPAIGN_STAGES
  ) {
    errors.push('unlockedStage must be an integer within valid campaign bounds.');
  }
  if (!Array.isArray(raw.stages) || raw.stages.length !== TOTAL_CAMPAIGN_STAGES) {
    errors.push(`stages must be an array of length ${TOTAL_CAMPAIGN_STAGES}.`);
  }
  if (errors.length > 0) {
    return { valid: false, errors };
  }

  const validatedStages: CampaignStageRecord[] = [];
  for (const item of raw.stages as unknown[]) {
    if (!isRecord(item)) {
      return { valid: false, errors: ['Each campaign stage record must be an object.'] };
    }
    if (
      typeof item.stageNumber !== 'number' ||
      !Number.isInteger(item.stageNumber) ||
      typeof item.stageId !== 'string' ||
      typeof item.completed !== 'boolean'
    ) {
      return { valid: false, errors: ['Invalid campaign stage record fields.'] };
    }
    const bestTurns =
      item.bestTurns === null || (typeof item.bestTurns === 'number' && Number.isInteger(item.bestTurns) && item.bestTurns > 0)
        ? item.bestTurns
        : null;
    const completedAtIso =
      item.completedAtIso === null || typeof item.completedAtIso === 'string'
        ? item.completedAtIso
        : null;
    validatedStages.push({
      stageNumber: item.stageNumber,
      stageId: item.stageId,
      completed: item.completed,
      bestTurns,
      completedAtIso,
    });
  }

  return {
    valid: true,
    data: {
      schemaVersion: SAVE_SCHEMA_VERSION,
      unlockedStage: raw.unlockedStage as number,
      stages: validatedStages,
    },
  };
}

export function validateSaveGamePayload(raw: unknown): ValidationResult<SaveGamePayload> {
  const errors: string[] = [];
  if (!isRecord(raw)) {
    return { valid: false, errors: ['Save payload must be a JSON object.'] };
  }
  if (raw.schemaVersion !== SAVE_SCHEMA_VERSION) {
    errors.push(`Incompatible save schemaVersion: ${String(raw.schemaVersion)}`);
  }

  if (!isRecord(raw.metadata)) {
    errors.push('Missing or invalid save metadata.');
  } else {
    const m = raw.metadata;
    if (typeof m.slotId !== 'string' || m.slotId.trim().length === 0) {
      errors.push('metadata.slotId must be a non-empty string.');
    }
    if (typeof m.label !== 'string' || m.label.length > 80) {
      errors.push('metadata.label must be a string up to 80 characters.');
    }
    if (typeof m.savedAtIso !== 'string' || m.savedAtIso.length === 0) {
      errors.push('metadata.savedAtIso must be a valid ISO string.');
    }
    if (typeof m.mapId !== 'string' || m.mapId.length === 0) {
      errors.push('metadata.mapId must be a non-empty string.');
    }
    if (typeof m.mode !== 'string' || !VALID_MODES.has(m.mode)) {
      errors.push('metadata.mode is invalid.');
    }
    if (typeof m.turn !== 'number' || !Number.isInteger(m.turn) || m.turn < 1) {
      errors.push('metadata.turn must be a positive integer.');
    }
    if (typeof m.activeFactionId !== 'string' || !VALID_FACTIONS.has(m.activeFactionId)) {
      errors.push('metadata.activeFactionId is invalid.');
    }
  }

  if (!isRecord(raw.gameState)) {
    errors.push('Missing or invalid gameState.');
  } else {
    const gs = raw.gameState;
    if (gs.schemaVersion !== SAVE_SCHEMA_VERSION) {
      errors.push('gameState.schemaVersion mismatch.');
    }
    if (typeof gs.mapId !== 'string' || gs.mapId.length === 0) {
      errors.push('gameState.mapId must be a non-empty string.');
    }
    if (typeof gs.turn !== 'number' || !Number.isInteger(gs.turn) || gs.turn < 1) {
      errors.push('gameState.turn must be a positive integer.');
    }
    if (typeof gs.status !== 'string' || !VALID_MATCH_STATUSES.has(gs.status)) {
      errors.push('gameState.status is invalid.');
    }
    if (!Array.isArray(gs.players) || gs.players.length < 2 || gs.players.length > 4) {
      errors.push('gameState.players must contain 2 to 4 players.');
    }
    if (!isRecord(gs.tiles) || Object.keys(gs.tiles).length === 0) {
      errors.push('gameState.tiles must be a non-empty map.');
    }
    if (!isRecord(gs.units)) {
      errors.push('gameState.units must be an object.');
    }
    if (!isRecord(gs.rngState)) {
      errors.push('gameState.rngState must be present.');
    } else {
      const r = gs.rngState;
      if (
        typeof r.seed !== 'number' ||
        typeof r.a !== 'number' ||
        typeof r.b !== 'number' ||
        typeof r.c !== 'number' ||
        typeof r.d !== 'number'
      ) {
        errors.push('gameState.rngState has invalid numeric fields.');
      }
    }
  }

  if (errors.length > 0) {
    return { valid: false, errors };
  }

  return {
    valid: true,
    data: raw as unknown as SaveGamePayload,
  };
}

