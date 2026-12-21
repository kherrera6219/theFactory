import type {
  ElementType,
  FactionId,
  StatusEffectType,
  StructureType,
  TerrainType,
} from './content';
import type { SeededRngState } from '../core/rng';

export type PlayerId = string;
export type UnitId = string;
export type HexKey = string;

export interface HexCoord {
  readonly q: number;
  readonly r: number;
}

export interface CubeCoord {
  readonly q: number;
  readonly r: number;
  readonly s: number;
}

export type GameMode = 'skirmish' | 'campaign' | 'tutorial' | 'hotseat' | 'ai_soak';

export type AIDifficulty = 'easy' | 'normal' | 'hard';

export type ControllerType = 'human' | 'ai';

export type FogVisibility = 'unexplored' | 'explored' | 'visible';

export type MatchStatus = 'active' | 'victory' | 'draw';

export interface StatusEffectInstance {
  readonly type: StatusEffectType;
  readonly duration: number;
  readonly magnitude: number;
  readonly sourcePlayerId?: PlayerId;
}

export interface UnitInstance {
  readonly id: UnitId;
  readonly definitionId: string;
  readonly ownerId: PlayerId;
  readonly position: HexCoord;
  readonly hp: number;
  readonly maxHp: number;
  readonly attack: number;
  readonly defense: number;
  readonly movement: number;
  readonly range: number;
  readonly vision: number;
  readonly xp: number;
  readonly level: number;
  readonly hasMoved: boolean;
  readonly hasActed: boolean;
  readonly isDefending: boolean;
  readonly statuses: readonly StatusEffectInstance[];
  readonly summonedOnTurn: number;
}

export interface StructureState {
  readonly type: StructureType;
  readonly ownerId: PlayerId | null;
}

export interface TileState {
  readonly coord: HexCoord;
  readonly terrain: TerrainType;
  readonly structure: StructureState | null;
}

export interface EconomyBreakdown {
  readonly baseIncome: number;
  readonly structureIncome: number;
  readonly totalIncome: number;
  readonly unitUpkeep: number;
  readonly netIncome: number;
  readonly currentMana: number;
  readonly armyCount: number;
  readonly maxArmySize: number;
}

export interface PlayerMatchStats {
  readonly unitsSummoned: number;
  readonly unitsLost: number;
  readonly enemiesDefeated: number;
  readonly damageDealt: number;
  readonly damageTaken: number;
  readonly spellsCast: number;
  readonly structuresCaptured: number;
  readonly evolutionsCompleted: number;
  readonly totalManaGenerated: number;
}

export interface PlayerState {
  readonly id: PlayerId;
  readonly name: string;
  readonly factionId: FactionId;
  readonly controller: ControllerType;
  readonly aiDifficulty?: AIDifficulty;
  readonly mana: number;
  readonly eliminated: boolean;
  readonly sovereignUnitId: UnitId;
  readonly spellCooldowns: Readonly<Record<string, number>>;
  readonly stats: PlayerMatchStats;
}

export interface PlayerSetupConfig {
  readonly id?: PlayerId;
  readonly name: string;
  readonly factionId: FactionId;
  readonly controller: ControllerType;
  readonly aiDifficulty?: AIDifficulty;
  readonly startingMana?: number;
}

export interface MatchConfig {
  readonly mapId: string;
  readonly mode: GameMode;
  readonly players: readonly PlayerSetupConfig[];
  readonly seed: number;
  readonly fogOfWar: boolean;
  readonly maxTurns?: number;
  readonly maxArmySize?: number;
  readonly campaignStageId?: string;
}

export interface CombatPrediction {
  readonly attackerId: UnitId;
  readonly defenderId: UnitId;
  readonly attackerMinDamage: number;
  readonly attackerMaxDamage: number;
  readonly attackerExpectedDamage: number;
  readonly attackerCritChance: number;
  readonly canCounterattack: boolean;
  readonly counterMinDamage: number;
  readonly counterMaxDamage: number;
  readonly counterExpectedDamage: number;
  readonly counterCritChance: number;
  readonly elementalMultiplier: number;
  readonly terrainDefenseBonus: number;
  readonly attackerEffectiveDefense: number;
  readonly defenderEffectiveDefense: number;
  readonly expectedDefenderHpAfter: number;
  readonly expectedAttackerHpAfter: number;
  readonly lethalPossible: boolean;
  readonly lethalGuaranteed: boolean;
}

export interface CombatResult {
  readonly attackerId: UnitId;
  readonly defenderId: UnitId;
  readonly attackDamage: number;
  readonly attackCritical: boolean;
  readonly elementalMultiplier: number;
  readonly defenderDefeated: boolean;
  readonly counterattackOccurred: boolean;
  readonly counterDamage: number;
  readonly counterCritical: boolean;
  readonly attackerDefeated: boolean;
  readonly attackerXpGained: number;
  readonly defenderXpGained: number;
  readonly statusesAppliedToDefender: readonly StatusEffectType[];
  readonly statusesAppliedToAttacker: readonly StatusEffectType[];
  readonly lifestealHealed: number;
}

export type GameAction =
  | {
      readonly type: 'MOVE_UNIT';
      readonly playerId: PlayerId;
      readonly unitId: UnitId;
      readonly destination: HexCoord;
    }
  | {
      readonly type: 'ATTACK_UNIT';
      readonly playerId: PlayerId;
      readonly attackerId: UnitId;
      readonly defenderId: UnitId;
    }
  | {
      readonly type: 'SUMMON_UNIT';
      readonly playerId: PlayerId;
      readonly creatureDefId: string;
      readonly targetHex: HexCoord;
    }
  | {
      readonly type: 'CAST_SPELL';
      readonly playerId: PlayerId;
      readonly spellId: string;
      readonly targetHex: HexCoord;
    }
  | {
      readonly type: 'CAPTURE_STRUCTURE';
      readonly playerId: PlayerId;
      readonly unitId: UnitId;
    }
  | {
      readonly type: 'EVOLVE_UNIT';
      readonly playerId: PlayerId;
      readonly unitId: UnitId;
    }
  | {
      readonly type: 'DEFEND_UNIT';
      readonly playerId: PlayerId;
      readonly unitId: UnitId;
    }
  | {
      readonly type: 'END_TURN';
      readonly playerId: PlayerId;
    }
  | {
      readonly type: 'SURRENDER';
      readonly playerId: PlayerId;
    };

export type GameEvent =
  | { readonly type: 'MATCH_STARTED'; readonly seed: number; readonly mapId: string }
  | { readonly type: 'TURN_STARTED'; readonly turn: number; readonly playerId: PlayerId; readonly manaAfterIncome: number; readonly netIncome: number }
  | { readonly type: 'UNIT_MOVED'; readonly unitId: UnitId; readonly path: readonly HexCoord[] }
  | { readonly type: 'UNIT_ATTACKED'; readonly result: CombatResult }
  | { readonly type: 'UNIT_DAMAGED'; readonly unitId: UnitId; readonly amount: number; readonly element: ElementType; readonly critical: boolean; readonly source: string }
  | { readonly type: 'UNIT_HEALED'; readonly unitId: UnitId; readonly amount: number; readonly source: string }
  | { readonly type: 'UNIT_DEFEATED'; readonly unitId: UnitId; readonly ownerId: PlayerId; readonly killerPlayerId?: PlayerId; readonly position: HexCoord }
  | { readonly type: 'UNIT_SUMMONED'; readonly unitId: UnitId; readonly definitionId: string; readonly ownerId: PlayerId; readonly position: HexCoord; readonly manaCost: number }
  | { readonly type: 'UNIT_EVOLVED'; readonly unitId: UnitId; readonly fromDefId: string; readonly toDefId: string; readonly position: HexCoord }
  | { readonly type: 'UNIT_LEVELED_UP'; readonly unitId: UnitId; readonly newLevel: number }
  | { readonly type: 'UNIT_DEFENDED'; readonly unitId: UnitId }
  | { readonly type: 'SPELL_CAST'; readonly playerId: PlayerId; readonly spellId: string; readonly targetHex: HexCoord; readonly affectedUnitIds: readonly UnitId[] }
  | { readonly type: 'STRUCTURE_CAPTURED'; readonly coord: HexCoord; readonly structureType: StructureType; readonly newOwnerId: PlayerId; readonly previousOwnerId: PlayerId | null }
  | { readonly type: 'STATUS_APPLIED'; readonly unitId: UnitId; readonly status: StatusEffectType; readonly duration: number }
  | { readonly type: 'STATUS_EXPIRED'; readonly unitId: UnitId; readonly status: StatusEffectType }
  | { readonly type: 'PLAYER_ELIMINATED'; readonly playerId: PlayerId }
  | { readonly type: 'MATCH_ENDED'; readonly winnerId: PlayerId | null; readonly isDraw: boolean; readonly reason: string };

export interface BattleLogEntry {
  readonly id: number;
  readonly turn: number;
  readonly playerId: PlayerId | null;
  readonly category: 'combat' | 'summon' | 'spell' | 'economy' | 'evolution' | 'system';
  readonly message: string;
}

export interface GameState {
  readonly schemaVersion: number;
  readonly matchId: string;
  readonly mapId: string;
  readonly mapWidth: number;
  readonly mapHeight: number;
  readonly mode: GameMode;
  readonly campaignStageId: string | null;
  readonly fogOfWar: boolean;
  readonly turn: number;
  readonly maxTurns: number;
  readonly maxArmySize: number;
  readonly activePlayerIndex: number;
  readonly status: MatchStatus;
  readonly winnerId: PlayerId | null;
  readonly isDraw: boolean;
  readonly endReason: string | null;
  readonly players: readonly PlayerState[];
  readonly tiles: Readonly<Record<HexKey, TileState>>;
  readonly units: Readonly<Record<UnitId, UnitInstance>>;
  readonly fogByPlayer: Readonly<Record<PlayerId, Readonly<Record<HexKey, FogVisibility>>>>;
  readonly battleLog: readonly BattleLogEntry[];
  readonly nextUnitSeq: number;
  readonly nextLogSeq: number;
  readonly rngState: SeededRngState;
}

export interface ActionResult {
  readonly ok: boolean;
  readonly error?: string;
  readonly state: GameState;
  readonly events: readonly GameEvent[];
}

export function hexToKey(coord: HexCoord): HexKey {
  return `${coord.q},${coord.r}`;
}

export function keyToHex(key: HexKey): HexCoord {
  const parts = key.split(',');
  const q = Number(parts[0]);
  const r = Number(parts[1]);
  if (!Number.isInteger(q) || !Number.isInteger(r)) {
    throw new Error(`Invalid HexKey: ${key}`);
  }
  return { q, r };
}

