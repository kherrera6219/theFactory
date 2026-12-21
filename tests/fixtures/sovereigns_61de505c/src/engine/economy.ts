import { getCreatureById } from '../data/creatures.ts';
import { getStructureByType, getTerrainById } from '../data/terrains.ts';
import { GAME_CONSTANTS } from '../types/content.ts';
import type {
  AttackType,
  ElementType,
  FactionId,
  MovementType,
  StructureType,
  TerrainType,
} from '../types/content.ts';
import type {
  GameEvent,
  GameState,
  HexCoord,
  HexKey,
  PlayerId,
  PlayerState,
  TileState,
  UnitId,
  UnitInstance,
} from '../types/game.ts';
import { compareHexCoords, hexDistance, hexNeighbors, hexToKey } from './hexMath.ts';

export type AnyRecord = Record<string, unknown>;

export interface CreatureProfile {
  id: string;
  name: string;
  factionId: FactionId;
  tier: number;
  isSovereign: boolean;
  isSummonable: boolean;
  element: ElementType;
  attackType: AttackType;
  movementType: MovementType;
  maxHp: number;
  attack: number;
  defense: number;
  magic: number;
  resistance: number;
  movement: number;
  range: number;
  vision: number;
  manaCost: number;
  upkeep: number;
  xpToEvolve: number;
  evolvesTo: string | null;
  evolvesFrom: string | null;
  abilities: string[];
  raw: AnyRecord;
}

export interface TerrainProfile {
  id: TerrainType;
  name: string;
  defenseBonus: number;
  attackModifier: number;
  blocksVision: boolean;
  healPerTurn: number;
  damagePerTurn: number;
  movementCosts: Record<MovementType, number>;
  raw: AnyRecord;
}

export interface StructureProfile {
  type: StructureType;
  name: string;
  manaPerTurn: number;
  defenseBonus: number;
  healPerTurn: number;
  allowsSummoning: boolean;
  visionRange: number;
  capturable: boolean;
  raw: AnyRecord;
}

export interface EconomyBreakdown {
  playerId: PlayerId;
  currentMana: number;
  baseIncome: number;
  structureIncome: number;
  grossIncome: number;
  totalIncome: number;
  upkeep: number;
  totalUpkeep: number;
  netIncome: number;
  projectedMana: number;
  controlledStructures: number;
  armySize: number;
  unitCount: number;
  maxArmySize: number;
  armyCap: number;
  canSummonMore: boolean;
}

export interface TurnEconomyResult {
  playerId: PlayerId;
  previousMana: number;
  newMana: number;
  delta: number;
  upkeepDeficit: number;
  breakdown: EconomyBreakdown;
  events: GameEvent[];
}

export interface SummonValidationResult {
  ok: boolean;
  valid: boolean;
  canSummon: boolean;
  manaCost: number;
  reason?: string;
  error?: string;
}

export interface SummonExecutionResult {
  ok: boolean;
  success: boolean;
  unit: UnitInstance | null;
  manaSpent: number;
  events: GameEvent[];
  reason?: string;
  error?: string;
}

export interface CaptureValidationResult {
  ok: boolean;
  valid: boolean;
  canCapture: boolean;
  structureType?: StructureType;
  coord?: HexCoord;
  reason?: string;
  error?: string;
}

export interface CaptureExecutionResult {
  ok: boolean;
  success: boolean;
  structureType?: StructureType;
  previousOwnerId?: PlayerId | null;
  newOwnerId?: PlayerId;
  coord?: HexCoord;
  manaPerTurn: number;
  events: GameEvent[];
  reason?: string;
  error?: string;
}

const DEFAULT_TERRAIN_COSTS: Record<string, Record<MovementType, number>> = {
  grassland: { ground: 1, flying: 1, aquatic: 2 },
  roads: { ground: 1, flying: 1, aquatic: 2 },
  road: { ground: 1, flying: 1, aquatic: 2 },
  forest: { ground: 2, flying: 1, aquatic: Infinity },
  mountains: { ground: 3, flying: 1, aquatic: Infinity },
  mountain: { ground: 3, flying: 1, aquatic: Infinity },
  desert: { ground: 2, flying: 1, aquatic: Infinity },
  swamp: { ground: 2, flying: 1, aquatic: 1 },
  water: { ground: Infinity, flying: 1, aquatic: 1 },
  lava: { ground: Infinity, flying: 1, aquatic: Infinity },
  magical_ruins: { ground: 1, flying: 1, aquatic: 2 },
  ruins: { ground: 1, flying: 1, aquatic: 2 },
};

const DEFAULT_TERRAIN_DEFENSE: Record<string, number> = {
  grassland: 0,
  roads: 0,
  road: 0,
  forest: 2,
  mountains: 3,
  mountain: 3,
  desert: 0,
  swamp: 1,
  water: 1,
  lava: 0,
  magical_ruins: 2,
  ruins: 2,
};

const DEFAULT_STRUCTURES: Record<string, Omit<StructureProfile, 'raw'>> = {
  citadel: {
    type: 'citadel' as StructureType,
    name: 'Arcane Citadel',
    manaPerTurn: 15,
    defenseBonus: 3,
    healPerTurn: 10,
    allowsSummoning: true,
    visionRange: 3,
    capturable: true,
  },
  mana_conduit: {
    type: 'mana_conduit' as StructureType,
    name: 'Mana Conduit',
    manaPerTurn: 10,
    defenseBonus: 1,
    healPerTurn: 5,
    allowsSummoning: false,
    visionRange: 2,
    capturable: true,
  },
  arcane_spire: {
    type: 'arcane_spire' as StructureType,
    name: 'Arcane Spire',
    manaPerTurn: 8,
    defenseBonus: 2,
    healPerTurn: 5,
    allowsSummoning: true,
    visionRange: 3,
    capturable: true,
  },
  shrine: {
    type: 'shrine' as StructureType,
    name: 'Healing Shrine',
    manaPerTurn: 6,
    defenseBonus: 2,
    healPerTurn: 12,
    allowsSummoning: false,
    visionRange: 2,
    capturable: true,
  },
};

export function asRec(value: unknown): AnyRecord {
  return value !== null && typeof value === 'object' ? (value as AnyRecord) : {};
}

export function readNumber(rec: AnyRecord, keys: string[], fallback = 0): number {
  for (const key of keys) {
    const val = rec[key];
    if (typeof val === 'number' && Number.isFinite(val)) {
      return val;
    }
  }
  return fallback;
}

export function readString(rec: AnyRecord, keys: string[], fallback = ''): string {
  for (const key of keys) {
    const val = rec[key];
    if (typeof val === 'string' && val.length > 0) {
      return val;
    }
  }
  return fallback;
}

export function readBool(rec: AnyRecord, keys: string[], fallback = false): boolean {
  for (const key of keys) {
    const val = rec[key];
    if (typeof val === 'boolean') {
      return val;
    }
  }
  return fallback;
}

export function readCoord(obj: unknown): HexCoord | null {
  if (obj === null || typeof obj !== 'object') {
    return null;
  }
  const rec = obj as AnyRecord;
  if (typeof rec.q === 'number' && typeof rec.r === 'number' && Number.isFinite(rec.q) && Number.isFinite(rec.r)) {
    return { q: rec.q, r: rec.r };
  }
  for (const nestedKey of ['coord', 'position', 'hex']) {
    const nested = rec[nestedKey];
    if (nested !== null && typeof nested === 'object') {
      const nRec = nested as AnyRecord;
      if (typeof nRec.q === 'number' && typeof nRec.r === 'number' && Number.isFinite(nRec.q) && Number.isFinite(nRec.r)) {
        return { q: nRec.q, r: nRec.r };
      }
    }
  }
  return null;
}

export function getConstant(keys: string[], fallback: number): number {
  return readNumber(asRec(GAME_CONSTANTS), keys, fallback);
}

export function getTileMap(state: GameState): Record<HexKey, TileState> {
  const rec = asRec(state);
  if (!rec.tiles || typeof rec.tiles !== 'object') {
    rec.tiles = {};
  }
  return rec.tiles as Record<HexKey, TileState>;
}

export function getUnitMap(state: GameState): Record<UnitId, UnitInstance> {
  const rec = asRec(state);
  if (!rec.units || typeof rec.units !== 'object') {
    rec.units = {};
  }
  return rec.units as Record<UnitId, UnitInstance>;
}

export function getPlayers(state: GameState): PlayerState[] {
  const raw = asRec(state).players;
  return Array.isArray(raw) ? (raw as PlayerState[]) : [];
}

export function getPlayer(state: GameState, playerId: PlayerId): PlayerState | undefined {
  return getPlayers(state).find((p) => readString(asRec(p), ['id']) === playerId);
}

export function getTile(state: GameState, coordOrKey: HexCoord | HexKey): TileState | undefined {
  const key = typeof coordOrKey === 'string' ? coordOrKey : hexToKey(coordOrKey);
  return getTileMap(state)[key];
}

export function getAllTiles(state: GameState): TileState[] {
  return Object.values(getTileMap(state));
}

export function getUnit(state: GameState, unitId: UnitId): UnitInstance | undefined {
  return getUnitMap(state)[unitId];
}

export function getAllUnits(state: GameState): UnitInstance[] {
  return Object.values(getUnitMap(state));
}

export function isUnitAlive(unit: UnitInstance | undefined | null): boolean {
  if (!unit) return false;
  const rec = asRec(unit);
  if (readBool(rec, ['isDead', 'defeated'], false)) return false;
  return readNumber(rec, ['hp', 'currentHp'], 0) > 0;
}

export function getPlayerLivingUnits(state: GameState, playerId: PlayerId): UnitInstance[] {
  return getAllUnits(state).filter(
    (u) => readString(asRec(u), ['ownerId', 'playerId']) === playerId && isUnitAlive(u),
  );
}

export function makeGameEvent(
  state: GameState,
  type: string,
  playerId: PlayerId | null,
  payload?: AnyRecord,
): GameEvent {
  const stateRec = asRec(state);
  const seq = readNumber(stateRec, ['nextEventSeq'], 0) + 1;
  stateRec.nextEventSeq = seq;
  const data = payload ? { ...payload } : {};
  return {
    id: `evt-${seq}`,
    seq,
    type,
    turn: readNumber(stateRec, ['turn'], 1),
    playerId,
    payload: data,
    data,
  } as unknown as GameEvent;
}

export function getCreatureProfile(creatureId: string): CreatureProfile | null {
  if (!creatureId) return null;
  const def = getCreatureById(creatureId);
  if (!def) return null;
  const raw = asRec(def);
  const stats = asRec(raw.stats);
  const isSovereign = readBool(raw, ['isSovereign', 'sovereign'], false);
  const evolvesFrom = readString(raw, ['evolvesFrom', 'baseCreatureId', 'preEvolutionId'], '') || null;
  const evolvesTo = readString(raw, ['evolvesTo', 'evolutionTargetId', 'evolvedFormId'], '') || null;
  const tier = readNumber(raw, ['tier'], evolvesFrom ? 2 : 1);
  const isSummonable = !isSovereign && !evolvesFrom && tier <= 1 && readBool(raw, ['summonable', 'isSummonable'], true);
  const abilitiesRaw = Array.isArray(raw.abilities) ? raw.abilities : [];
  const abilities = abilitiesRaw.map((a) => (typeof a === 'string' ? a : readString(asRec(a), ['id', 'name']))).filter(Boolean);
  const maxHp = readNumber(raw, ['maxHp', 'hp'], readNumber(stats, ['maxHp', 'hp'], 50));
  return {
    id: readString(raw, ['id'], creatureId),
    name: readString(raw, ['name'], creatureId),
    factionId: readString(raw, ['factionId'], 'ember_dominion') as FactionId,
    tier,
    isSovereign,
    isSummonable,
    element: readString(raw, ['element', 'affinity'], 'arcane') as ElementType,
    attackType: readString(raw, ['attackType'], 'melee') as AttackType,
    movementType: readString(raw, ['movementType'], 'ground') as MovementType,
    maxHp,
    attack: readNumber(raw, ['attack', 'atk'], readNumber(stats, ['attack', 'atk'], 12)),
    defense: readNumber(raw, ['defense', 'def'], readNumber(stats, ['defense', 'def'], 8)),
    magic: readNumber(raw, ['magic', 'mag', 'spellPower'], readNumber(stats, ['magic', 'mag'], 8)),
    resistance: readNumber(raw, ['resistance', 'res', 'magicDefense'], readNumber(stats, ['resistance', 'res'], 6)),
    movement: readNumber(raw, ['movement', 'move', 'speed', 'movementPoints'], readNumber(stats, ['movement', 'move', 'speed'], 3)),
    range: readNumber(raw, ['range', 'attackRange'], readNumber(stats, ['range', 'attackRange'], 1)),
    vision: readNumber(raw, ['vision', 'visionRange', 'sight'], readNumber(stats, ['vision', 'visionRange'], 3)),
    manaCost: readNumber(raw, ['manaCost', 'summonCost', 'cost'], 25),
    upkeep: isSovereign ? 0 : readNumber(raw, ['upkeep', 'upkeepCost', 'maintenance'], 3),
    xpToEvolve: readNumber(raw, ['xpToEvolve', 'evolveXp', 'evolutionXp'], getConstant(['EVOLUTION_XP_THRESHOLD', 'XP_TO_EVOLVE'], 100)),
    evolvesTo,
    evolvesFrom,
    abilities,
    raw,
  };
}

function resolveTerrainMovementCost(raw: AnyRecord, terrainId: string, movementType: MovementType): number {
  const passableBy = raw.passableBy;
  if (Array.isArray(passableBy) && !passableBy.includes(movementType)) {
    return Infinity;
  }
  const impassableFor = raw.impassableFor;
  if (Array.isArray(impassableFor) && impassableFor.includes(movementType)) {
    return Infinity;
  }
  const passableMap = raw.passable;
  if (passableMap && typeof passableMap === 'object' && (passableMap as AnyRecord)[movementType] === false) {
    return Infinity;
  }
  const costObj = raw.movementCosts ?? raw.movementCost;
  if (costObj && typeof costObj === 'object') {
    const entry = (costObj as AnyRecord)[movementType];
    if (entry === null || entry === false) return Infinity;
    if (typeof entry === 'number') {
      return !Number.isFinite(entry) || entry <= 0 || entry >= 99 ? Infinity : entry;
    }
  } else if (typeof raw.movementCost === 'number' && movementType === 'ground') {
    return !Number.isFinite(raw.movementCost) || raw.movementCost <= 0 || raw.movementCost >= 99 ? Infinity : raw.movementCost;
  }
  const directCost = raw[`${movementType}Cost`];
  if (directCost === null || directCost === false) return Infinity;
  if (typeof directCost === 'number') {
    return !Number.isFinite(directCost) || directCost <= 0 || directCost >= 99 ? Infinity : directCost;
  }
  const fallbackTable = DEFAULT_TERRAIN_COSTS[terrainId] ?? DEFAULT_TERRAIN_COSTS.grassland;
  return fallbackTable[movementType] ?? 1;
}

export function getTerrainProfile(terrain: TerrainType | string): TerrainProfile {
  const def = getTerrainById(terrain as TerrainType);
  const raw = asRec(def);
  const id = (readString(raw, ['id'], String(terrain || 'grassland')) || 'grassland') as TerrainType;
  return {
    id,
    name: readString(raw, ['name'], id),
    defenseBonus: readNumber(raw, ['defenseBonus', 'defense', 'defenseModifier'], DEFAULT_TERRAIN_DEFENSE[id] ?? 0),
    attackModifier: readNumber(raw, ['attackModifier', 'attackBonus'], 0),
    blocksVision: readBool(raw, ['blocksVision', 'blocksSight'], id === 'forest' || id === 'mountains'),
    healPerTurn: readNumber(raw, ['healPerTurn', 'healing'], 0),
    damagePerTurn: readNumber(raw, ['damagePerTurn', 'hazardDamage'], 0),
    movementCosts: {
      ground: resolveTerrainMovementCost(raw, id, 'ground'),
      flying: resolveTerrainMovementCost(raw, id, 'flying'),
      aquatic: resolveTerrainMovementCost(raw, id, 'aquatic'),
    },
    raw,
  };
}

export function getTileMovementCost(tileOrTerrain: TileState | TerrainType | string, movementType: string): number {
  const terrain = typeof tileOrTerrain === 'string'
    ? tileOrTerrain
    : readString(asRec(tileOrTerrain), ['terrain'], 'grassland');
  const profile = getTerrainProfile(terrain);
  const key = (movementType === 'flying' || movementType === 'aquatic' ? movementType : 'ground') as MovementType;
  return profile.movementCosts[key];
}

export function canTerrainBeEnteredBy(terrain: TerrainType | string, movementType: string): boolean {
  const cost = getTileMovementCost(terrain, movementType);
  return Number.isFinite(cost) && cost > 0 && cost < 99;
}

export function getStructureProfile(structureType: StructureType | string): StructureProfile {
  const def = getStructureByType(structureType as StructureType);
  const raw = asRec(def);
  const typeKey = String(structureType || 'mana_conduit');
  const fallback = DEFAULT_STRUCTURES[typeKey] ?? {
    type: typeKey as StructureType,
    name: typeKey.replace(/_/g, ' '),
    manaPerTurn: 10,
    defenseBonus: 1,
    healPerTurn: 5,
    allowsSummoning: typeKey === 'citadel' || typeKey === 'summoning_gate' || typeKey === 'arcane_spire',
    visionRange: 2,
    capturable: true,
  };
  return {
    type: readString(raw, ['type', 'id'], fallback.type) as StructureType,
    name: readString(raw, ['name'], fallback.name),
    manaPerTurn: readNumber(raw, ['manaPerTurn', 'manaIncome', 'income', 'manaGeneration'], fallback.manaPerTurn),
    defenseBonus: readNumber(raw, ['defenseBonus', 'defense'], fallback.defenseBonus),
    healPerTurn: readNumber(raw, ['healPerTurn', 'healing'], fallback.healPerTurn),
    allowsSummoning: readBool(raw, ['allowsSummoning', 'canSummon', 'isSummonPoint'], fallback.allowsSummoning),
    visionRange: readNumber(raw, ['visionRange', 'vision'], fallback.visionRange),
    capturable: readBool(raw, ['capturable', 'isCapturable'], fallback.capturable),
    raw,
  };
}

export function createUnitInstance(
  state: GameState,
  creatureId: string,
  ownerId: PlayerId,
  factionId: FactionId,
  coord: HexCoord,
  exhausted = false,
): UnitInstance {
  const stateRec = asRec(state);
  const seq = readNumber(stateRec, ['nextUnitSeq'], 0) + 1;
  stateRec.nextUnitSeq = seq;
  const profile = getCreatureProfile(creatureId);
  const id = `unit-${seq}`;
  const maxHp = profile?.maxHp ?? 50;
  const movement = profile?.movement ?? 3;
  const statusList: unknown[] = [];
  return {
    id,
    creatureId: profile?.id ?? creatureId,
    definitionId: profile?.id ?? creatureId,
    name: profile?.name ?? creatureId,
    ownerId,
    factionId,
    coord: { q: coord.q, r: coord.r },
    hp: maxHp,
    maxHp,
    attack: profile?.attack ?? 12,
    defense: profile?.defense ?? 8,
    magic: profile?.magic ?? 8,
    resistance: profile?.resistance ?? 6,
    movement,
    remainingMovement: exhausted ? 0 : movement,
    range: profile?.range ?? 1,
    vision: profile?.vision ?? 3,
    attackType: profile?.attackType ?? 'melee',
    movementType: profile?.movementType ?? 'ground',
    element: profile?.element ?? 'arcane',
    tier: profile?.tier ?? 1,
    isSovereign: profile?.isSovereign ?? false,
    level: 1,
    xp: 0,
    upkeep: profile?.upkeep ?? 0,
    hasMoved: exhausted,
    hasActed: exhausted,
    hasAttacked: exhausted,
    isDefending: false,
    summonedOnTurn: readNumber(stateRec, ['turn'], 1),
    statuses: statusList,
    statusEffects: statusList,
    abilities: profile ? [...profile.abilities] : [],
  } as unknown as UnitInstance;
}

export function computeEconomyBreakdown(state: GameState, playerId: PlayerId): EconomyBreakdown {
  const player = getPlayer(state, playerId);
  const pRec = asRec(player);
  const currentMana = readNumber(pRec, ['mana'], 0);
  const livingUnits = getPlayerLivingUnits(state, playerId);
  const hasLivingSovereign = livingUnits.some((u) => readBool(asRec(u), ['isSovereign'], false));
  const baseIncome = player && !readBool(pRec, ['isEliminated'], false) && hasLivingSovereign
    ? getConstant(['BASE_MANA_INCOME', 'BASE_INCOME', 'SOVEREIGN_MANA_INCOME'], 15)
    : 0;

  let structureIncome = 0;
  let controlledStructures = 0;
  for (const tile of getAllTiles(state)) {
    const structure = asRec(tile).structure;
    if (structure && typeof structure === 'object') {
      const sRec = asRec(structure);
      if (readString(sRec, ['ownerId']) === playerId) {
        controlledStructures += 1;
        const fallbackIncome = getStructureProfile(readString(sRec, ['type'], 'mana_conduit')).manaPerTurn;
        structureIncome += readNumber(sRec, ['manaPerTurn', 'manaIncome'], fallbackIncome);
      }
    }
  }

  let upkeep = 0;
  for (const unit of livingUnits) {
    const uRec = asRec(unit);
    if (readBool(uRec, ['isSovereign'], false)) continue;
    const creatureId = readString(uRec, ['creatureId', 'definitionId']);
    const fallbackUpkeep = getCreatureProfile(creatureId)?.upkeep ?? 0;
    upkeep += Math.max(0, readNumber(uRec, ['upkeep'], fallbackUpkeep));
  }

  const grossIncome = baseIncome + structureIncome;
  const netIncome = grossIncome - upkeep;
  const maxArmySize = getConstant(['MAX_ARMY_SIZE', 'ARMY_CAP', 'MAX_UNITS_PER_PLAYER'], 12);
  const armySize = livingUnits.length;

  return {
    playerId,
    currentMana,
    baseIncome,
    structureIncome,
    grossIncome,
    totalIncome: grossIncome,
    upkeep,
    totalUpkeep: upkeep,
    netIncome,
    projectedMana: Math.max(0, currentMana + netIncome),
    controlledStructures,
    armySize,
    unitCount: armySize,
    maxArmySize,
    armyCap: maxArmySize,
    canSummonMore: armySize < maxArmySize,
  };
}

export function applyTurnEconomy(state: GameState, playerId: PlayerId): TurnEconomyResult {
  const player = getPlayer(state, playerId);
  const breakdown = computeEconomyBreakdown(state, playerId);
  if (!player || readBool(asRec(player), ['isEliminated'], false)) {
    return {
      playerId,
      previousMana: breakdown.currentMana,
      newMana: breakdown.currentMana,
      delta: 0,
      upkeepDeficit: 0,
      breakdown,
      events: [],
    };
  }

  const pRec = asRec(player);
  const previousMana = breakdown.currentMana;
  const rawNext = previousMana + breakdown.netIncome;
  const manaCap = getConstant(['MAX_MANA', 'MANA_CAP'], 999);
  const newMana = Math.max(0, Math.min(manaCap, rawNext));
  const upkeepDeficit = rawNext < 0 ? Math.abs(rawNext) : 0;
  pRec.mana = newMana;

  if (pRec.stats && typeof pRec.stats === 'object') {
    const stats = asRec(pRec.stats);
    stats.manaGenerated = readNumber(stats, ['manaGenerated'], 0) + Math.max(0, breakdown.grossIncome);
  }

  const event = makeGameEvent(state, 'economy_updated', playerId, {
    previousMana,
    newMana,
    delta: newMana - previousMana,
    baseIncome: breakdown.baseIncome,
    structureIncome: breakdown.structureIncome,
    grossIncome: breakdown.grossIncome,
    upkeep: breakdown.upkeep,
    netIncome: breakdown.netIncome,
    upkeepDeficit,
  });

  return {
    playerId,
    previousMana,
    newMana,
    delta: newMana - previousMana,
    upkeepDeficit,
    breakdown: { ...breakdown, currentMana: newMana, projectedMana: Math.max(0, newMana + breakdown.netIncome) },
    events: [event],
  };
}

function isCoordOccupied(state: GameState, coord: HexCoord): boolean {
  const tile = getTile(state, coord);
  if (!tile) return true;
  const tileUnitId = readString(asRec(tile), ['unitId']);
  if (tileUnitId && isUnitAlive(getUnit(state, tileUnitId))) {
    return true;
  }
  const targetKey = hexToKey(coord);
  return getAllUnits(state).some((u) => {
    if (!isUnitAlive(u)) return false;
    const c = readCoord(u);
    return c !== null && hexToKey(c) === targetKey;
  });
}

function isValidSummonAnchor(state: GameState, playerId: PlayerId, coord: HexCoord): boolean {
  const livingUnits = getPlayerLivingUnits(state, playerId);
  const player = getPlayer(state, playerId);
  const sovId = readString(asRec(player), ['sovereignUnitId']);
  for (const unit of livingUnits) {
    const uRec = asRec(unit);
    if (readBool(uRec, ['isSovereign'], false) || (sovId && readString(uRec, ['id']) === sovId)) {
      const uCoord = readCoord(uRec);
      if (uCoord && hexDistance(uCoord, coord) === 1) {
        return true;
      }
    }
  }
  for (const tile of getAllTiles(state)) {
    const tRec = asRec(tile);
    if (!tRec.structure || typeof tRec.structure !== 'object') continue;
    const sRec = asRec(tRec.structure);
    if (readString(sRec, ['ownerId']) !== playerId) continue;
    const sType = readString(sRec, ['type'], 'mana_conduit');
    const allowsSummoning = readBool(sRec, ['allowsSummoning'], getStructureProfile(sType).allowsSummoning);
    if (!allowsSummoning) continue;
    const sCoord = readCoord(tRec);
    if (sCoord && hexDistance(sCoord, coord) <= 1) {
      return true;
    }
  }
  return false;
}

export function getValidSummonCoords(state: GameState, playerId: PlayerId, creatureId?: string): HexCoord[] {
  const profile = creatureId ? getCreatureProfile(creatureId) : null;
  const movementType = profile?.movementType ?? 'ground';
  const seen = new Set<HexKey>();
  const candidates: HexCoord[] = [];

  const addCandidate = (c: HexCoord): void => {
    const key = hexToKey(c);
    if (seen.has(key)) return;
    seen.add(key);
    const tile = getTile(state, key);
    if (!tile || isCoordOccupied(state, c)) return;
    if (!canTerrainBeEnteredBy(readString(asRec(tile), ['terrain'], 'grassland'), movementType)) return;
    candidates.push({ q: c.q, r: c.r });
  };

  for (const unit of getPlayerLivingUnits(state, playerId)) {
    if (!readBool(asRec(unit), ['isSovereign'], false)) continue;
    const uCoord = readCoord(unit);
    if (uCoord) {
      for (const n of hexNeighbors(uCoord)) addCandidate(n);
    }
  }
  for (const tile of getAllTiles(state)) {
    const tRec = asRec(tile);
    if (!tRec.structure || typeof tRec.structure !== 'object') continue;
    const sRec = asRec(tRec.structure);
    if (readString(sRec, ['ownerId']) !== playerId) continue;
    if (!readBool(sRec, ['allowsSummoning'], getStructureProfile(readString(sRec, ['type'])).allowsSummoning)) continue;
    const sCoord = readCoord(tRec);
    if (sCoord) {
      addCandidate(sCoord);
      for (const n of hexNeighbors(sCoord)) addCandidate(n);
    }
  }
  return candidates.sort(compareHexCoords);
}

export function canSummonCreature(
  state: GameState,
  playerId: PlayerId,
  creatureId: string,
  coord: HexCoord,
): SummonValidationResult {
  const fail = (reason: string, manaCost = 0): SummonValidationResult => ({
    ok: false,
    valid: false,
    canSummon: false,
    manaCost,
    reason,
    error: reason,
  });
  const player = getPlayer(state, playerId);
  if (!player || readBool(asRec(player), ['isEliminated'], false)) {
    return fail('Player is not active');
  }
  const profile = getCreatureProfile(creatureId);
  if (!profile) {
    return fail(`Unknown creature: ${creatureId}`);
  }
  if (profile.isSovereign) {
    return fail('Cannot summon a Sovereign', profile.manaCost);
  }
  if (!profile.isSummonable) {
    return fail('Evolved creatures cannot be summoned directly', profile.manaCost);
  }
  const playerFaction = readString(asRec(player), ['factionId']);
  if (playerFaction && profile.factionId !== playerFaction) {
    return fail('Creature belongs to another faction', profile.manaCost);
  }
  const breakdown = computeEconomyBreakdown(state, playerId);
  if (breakdown.armySize >= breakdown.maxArmySize) {
    return fail(`Army cap reached (${breakdown.armySize}/${breakdown.maxArmySize})`, profile.manaCost);
  }
  if (breakdown.currentMana < profile.manaCost) {
    return fail(`Insufficient mana (need ${profile.manaCost}, have ${breakdown.currentMana})`, profile.manaCost);
  }
  const tile = getTile(state, coord);
  if (!tile) {
    return fail('Target hex is out of bounds', profile.manaCost);
  }
  if (isCoordOccupied(state, coord)) {
    return fail('Target hex is occupied', profile.manaCost);
  }
  const terrain = readString(asRec(tile), ['terrain'], 'grassland');
  if (!canTerrainBeEnteredBy(terrain, profile.movementType)) {
    return fail(`${profile.name} cannot be summoned onto ${terrain}`, profile.manaCost);
  }
  if (!isValidSummonAnchor(state, playerId, coord)) {
    return fail('Must summon adjacent to your Sovereign or a friendly Citadel', profile.manaCost);
  }
  return { ok: true, valid: true, canSummon: true, manaCost: profile.manaCost };
}

export function executeSummon(
  state: GameState,
  playerId: PlayerId,
  creatureId: string,
  coord: HexCoord,
): SummonExecutionResult {
  const check = canSummonCreature(state, playerId, creatureId, coord);
  if (!check.ok) {
    return { ok: false, success: false, unit: null, manaSpent: 0, events: [], reason: check.reason, error: check.reason };
  }
  const player = getPlayer(state, playerId)!;
  const pRec = asRec(player);
  const profile = getCreatureProfile(creatureId)!;
  pRec.mana = Math.max(0, readNumber(pRec, ['mana'], 0) - profile.manaCost);
  if (pRec.stats && typeof pRec.stats === 'object') {
    const stats = asRec(pRec.stats);
    stats.manaSpent = readNumber(stats, ['manaSpent'], 0) + profile.manaCost;
    stats.unitsSummoned = readNumber(stats, ['unitsSummoned'], 0) + 1;
  }
  const summonSickness = readBool(asRec(GAME_CONSTANTS), ['SUMMON_SICKNESS', 'SUMMONED_UNITS_EXHAUSTED'], true);
  const factionId = readString(pRec, ['factionId'], profile.factionId) as FactionId;
  const unit = createUnitInstance(state, profile.id, playerId, factionId, coord, summonSickness);
  const unitId = readString(asRec(unit), ['id']);
  getUnitMap(state)[unitId] = unit;
  const tile = getTile(state, coord);
  if (tile) {
    asRec(tile).unitId = unitId;
  }
  const event = makeGameEvent(state, 'unit_summoned', playerId, {
    unitId,
    creatureId: profile.id,
    creatureName: profile.name,
    coord: { q: coord.q, r: coord.r },
    manaCost: profile.manaCost,
  });
  return { ok: true, success: true, unit, manaSpent: profile.manaCost, events: [event] };
}

function resolveCaptureArgs(
  state: GameState,
  unitOrPlayerId: UnitId | PlayerId | UnitInstance,
  unitIdOrCoord?: UnitId | UnitInstance | HexCoord,
): { unit: UnitInstance | undefined; expectedPlayerId?: PlayerId; explicitCoord?: HexCoord } {
  if (unitOrPlayerId && typeof unitOrPlayerId === 'object') {
    return { unit: unitOrPlayerId, explicitCoord: readCoord(unitIdOrCoord) ?? undefined };
  }
  if (typeof unitIdOrCoord === 'string') {
    return { unit: getUnit(state, unitIdOrCoord), expectedPlayerId: unitOrPlayerId };
  }
  if (unitIdOrCoord && typeof unitIdOrCoord === 'object') {
    const asCoord = readCoord(unitIdOrCoord);
    const rec = asRec(unitIdOrCoord);
    if (readString(rec, ['id']) && !('q' in rec && 'r' in rec)) {
      return { unit: unitIdOrCoord as UnitInstance, expectedPlayerId: unitOrPlayerId };
    }
    return { unit: getUnit(state, unitOrPlayerId), explicitCoord: asCoord ?? undefined };
  }
  return { unit: getUnit(state, unitOrPlayerId) };
}

export function canCaptureStructure(
  state: GameState,
  unitOrPlayerId: UnitId | PlayerId | UnitInstance,
  unitIdOrCoord?: UnitId | UnitInstance | HexCoord,
): CaptureValidationResult {
  const fail = (reason: string): CaptureValidationResult => ({
    ok: false,
    valid: false,
    canCapture: false,
    reason,
    error: reason,
  });
  const { unit, expectedPlayerId, explicitCoord } = resolveCaptureArgs(state, unitOrPlayerId, unitIdOrCoord);
  if (!unit || !isUnitAlive(unit)) {
    return fail('Unit not found or defeated');
  }
  const uRec = asRec(unit);
  const ownerId = readString(uRec, ['ownerId', 'playerId']) as PlayerId;
  if (expectedPlayerId && ownerId !== expectedPlayerId) {
    return fail('Unit does not belong to active player');
  }
  if (readBool(uRec, ['hasActed'], false)) {
    return fail('Unit has already acted this turn');
  }
  const unitCoord = readCoord(uRec);
  if (!unitCoord) {
    return fail('Unit has no valid board coordinates');
  }
  const targetCoord = explicitCoord ?? unitCoord;
  if (hexDistance(unitCoord, targetCoord) !== 0) {
    return fail('Unit must stand on the structure hex to capture it');
  }
  const tile = getTile(state, targetCoord);
  if (!tile) {
    return fail('Target hex does not exist');
  }
  const structure = asRec(tile).structure;
  if (!structure || typeof structure !== 'object') {
    return fail('No capturable structure on this hex');
  }
  const sRec = asRec(structure);
  const structureType = readString(sRec, ['type'], 'mana_conduit') as StructureType;
  const profile = getStructureProfile(structureType);
  if (!profile.capturable) {
    return fail('Structure cannot be captured');
  }
  if (readString(sRec, ['ownerId']) === ownerId) {
    return fail('Structure is already controlled by your faction');
  }
  return { ok: true, valid: true, canCapture: true, structureType, coord: { q: targetCoord.q, r: targetCoord.r } };
}

export function executeCaptureStructure(
  state: GameState,
  unitOrPlayerId: UnitId | PlayerId | UnitInstance,
  unitIdOrCoord?: UnitId | UnitInstance | HexCoord,
): CaptureExecutionResult {
  const check = canCaptureStructure(state, unitOrPlayerId, unitIdOrCoord);
  if (!check.ok || !check.coord || !check.structureType) {
    return { ok: false, success: false, manaPerTurn: 0, events: [], reason: check.reason, error: check.reason };
  }
  const { unit } = resolveCaptureArgs(state, unitOrPlayerId, unitIdOrCoord);
  const uRec = asRec(unit);
  const ownerId = readString(uRec, ['ownerId', 'playerId']) as PlayerId;
  const unitId = readString(uRec, ['id']);
  const tile = getTile(state, check.coord)!;
  const sRec = asRec(asRec(tile).structure);
  const previousOwnerId = (readString(sRec, ['ownerId']) || null) as PlayerId | null;
  const profile = getStructureProfile(check.structureType);
  const manaPerTurn = readNumber(sRec, ['manaPerTurn'], profile.manaPerTurn);

  sRec.ownerId = ownerId;
  uRec.hasActed = true;
  uRec.hasMoved = true;
  uRec.remainingMovement = 0;

  const player = getPlayer(state, ownerId);
  if (player) {
    const pRec = asRec(player);
    if (pRec.stats && typeof pRec.stats === 'object') {
      const stats = asRec(pRec.stats);
      stats.structuresCaptured = readNumber(stats, ['structuresCaptured'], 0) + 1;
    }
  }

  const event = makeGameEvent(state, 'structure_captured', ownerId, {
    unitId,
    structureType: check.structureType,
    structureName: readString(sRec, ['name'], profile.name),
    previousOwnerId,
    newOwnerId: ownerId,
    coord: { q: check.coord.q, r: check.coord.r },
    manaPerTurn,
  });

  return {
    ok: true,
    success: true,
    structureType: check.structureType,
    previousOwnerId,
    newOwnerId: ownerId,
    coord: { q: check.coord.q, r: check.coord.r },
    manaPerTurn,
    events: [event],
  };
}

