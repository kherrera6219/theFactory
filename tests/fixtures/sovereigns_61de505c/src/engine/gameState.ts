import { SeededRng, createRng } from '../core/rng.ts';
import type { SeededRngState } from '../core/rng.ts';
import { CREATURE_LIST, getCreatureById, getFactionCreatures } from '../data/creatures.ts';
import { FACTION_IDS, FACTION_LIST, getFactionById } from '../data/factions.ts';
import { DEFAULT_MAP_ID, MAPS, getMapById } from '../data/maps.ts';
import { getFactionSpells, getSpellById } from '../data/spells.ts';
import { getTerrainById } from '../data/terrains.ts';
import {
  ELEMENTAL_ADVANTAGE_MULTIPLIER,
  ELEMENTAL_MATRIX,
  ELEMENTAL_RESISTANCE_MULTIPLIER,
} from '../types/content.ts';
import type { FactionId, StructureType, TerrainType } from '../types/content.ts';
import type {
  ActionResult,
  CombatPrediction,
  GameAction,
  GameEvent,
  GameState,
  HexCoord,
  HexKey,
  MatchConfig,
  PlayerId,
  PlayerState,
  TileState,
  UnitId,
  UnitInstance,
} from '../types/game.ts';
import { compareHexCoords, hexDistance, hexNeighbors, hexRange, hexToKey } from './hexMath.ts';
import {
  asRec,
  canTerrainBeEnteredBy,
  createUnitInstance,
  getAllTiles,
  getAllUnits,
  getConstant,
  getCreatureProfile,
  getPlayer,
  getPlayerLivingUnits,
  getPlayers,
  getStructureProfile,
  getTile,
  getTileMap,
  getUnit,
  getUnitMap,
  makeGameEvent,
  readBool,
  readCoord,
  readNumber,
  readString,
} from './economy.ts';
import type { AnyRecord } from './economy.ts';
import { initFogOfWar, recomputeAllFog } from './fogOfWar.ts';

export {
  applyTurnEconomy,
  canCaptureStructure,
  canSummonCreature,
  computeEconomyBreakdown,
  executeCaptureStructure,
  executeSummon,
  getAllTiles,
  getAllUnits,
  getPlayer,
  getPlayerLivingUnits,
  getPlayers,
  getTile,
  getUnit,
} from './economy.ts';
export { initFogOfWar, isUnitVisibleToPlayer, recomputeAllFog, recomputeFogForPlayer } from './fogOfWar.ts';

export interface ReachableHexEntry {
  coord: HexCoord;
  cost: number;
  path: HexCoord[];
}

export interface EvolutionCheckResult {
  canEvolve: boolean;
  reason?: string;
  targetId?: string;
  requiredXp: number;
  currentXp: number;
  manaCost: number;
}

export interface VictoryCheckResult {
  ended: boolean;
  status: 'in_progress' | 'victory' | 'defeat' | 'draw';
  winnerId: PlayerId | null;
  events: GameEvent[];
}

export type StateListener = (state: GameState, events: GameEvent[]) => void;

const NEGATIVE_STATUSES = new Set([
  'burn', 'burning', 'poison', 'poisoned', 'stun', 'stunned', 'freeze', 'frozen',
  'slow', 'slowed', 'chilled', 'weaken', 'weakened', 'curse', 'cursed', 'blind',
  'blinded', 'root', 'rooted', 'entangled', 'vulnerable', 'sunder', 'bleed',
]);

function normalizeSeed(seed: unknown): number {
  if (typeof seed === 'number' && Number.isFinite(seed)) return (seed >>> 0) || 1;
  const str = typeof seed === 'string' && seed.length > 0 ? seed : 'sovereigns-default-seed';
  let h = 0x811c9dc5;
  for (let i = 0; i < str.length; i += 1) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 0x01000193);
  }
  return (h >>> 0) || 1;
}

function extractRngState(rng: SeededRng): SeededRngState {
  const rec = rng as unknown as AnyRecord;
  return typeof rec.getState === 'function'
    ? (rec.getState as () => SeededRngState)()
    : (rec.state as SeededRngState);
}

function restoreRng(state: GameState): SeededRng {
  const rec = asRec(state);
  if (rec.rngState && typeof rec.rngState === 'object') return SeededRng.fromState(rec.rngState as SeededRngState);
  return createRng(normalizeSeed(rec.seed));
}

function saveRng(state: GameState, rng: SeededRng): void {
  asRec(state).rngState = extractRngState(rng);
}

function pushLog(state: GameState, playerId: PlayerId | null, type: string, message: string, coord?: HexCoord): void {
  const rec = asRec(state);
  if (!Array.isArray(rec.battleLog)) rec.battleLog = [];
  const log = rec.battleLog as AnyRecord[];
  log.push({
    id: `log-${log.length + 1}`,
    turn: readNumber(rec, ['turn'], 1),
    playerId,
    type,
    message,
    ...(coord ? { coord: { q: coord.q, r: coord.r } } : {}),
  });
  if (log.length > 250) log.splice(0, log.length - 250);
}

function recordEvents(state: GameState, events: GameEvent[]): void {
  const rec = asRec(state);
  if (!Array.isArray(rec.eventHistory)) rec.eventHistory = [];
  const hist = rec.eventHistory as GameEvent[];
  hist.push(...events);
  if (hist.length > 400) hist.splice(0, hist.length - 400);
}

function failResult(state: GameState, error: string): ActionResult {
  return { ok: false, success: false, error, state, events: [] } as unknown as ActionResult;
}

function okResult(state: GameState, events: GameEvent[], extra?: AnyRecord): ActionResult {
  recordEvents(state, events);
  return { ok: true, success: true, state, events, ...(extra ?? {}) } as unknown as ActionResult;
}

function unitHp(u: UnitInstance): number {
  return readNumber(asRec(u), ['hp', 'currentHp'], 0);
}

function setUnitHp(u: UnitInstance, value: number): void {
  const r = asRec(u);
  const clamped = Math.max(0, Math.min(readNumber(r, ['maxHp'], 999), Math.round(value)));
  r.hp = clamped;
  if ('currentHp' in r) r.currentHp = clamped;
  if ('isAlive' in r) r.isAlive = clamped > 0;
}

function unitOwner(u: UnitInstance): PlayerId {
  return readString(asRec(u), ['ownerId', 'playerId']);
}

function unitDefId(u: UnitInstance): string {
  return readString(asRec(u), ['creatureId', 'definitionId']);
}

function unitMoveLeft(u: UnitInstance): number {
  return readNumber(asRec(u), ['remainingMovement', 'movementLeft', 'movement'], 3);
}

function setUnitMoveLeft(u: UnitInstance, value: number): void {
  const r = asRec(u);
  const v = Math.max(0, value);
  r.remainingMovement = v;
  if ('movementLeft' in r) r.movementLeft = v;
}

function unitStatuses(u: UnitInstance): AnyRecord[] {
  const r = asRec(u);
  if (!Array.isArray(r.statusEffects)) r.statusEffects = Array.isArray(r.statuses) ? r.statuses : [];
  return r.statusEffects as AnyRecord[];
}

function hasAnyStatus(u: UnitInstance, names: string[]): boolean {
  return unitStatuses(u).some((s) => names.includes(readString(s, ['type', 'id'])));
}

function addStatus(u: UnitInstance, type: string, duration: number, magnitude = 0): void {
  const list = unitStatuses(u);
  const existing = list.find((s) => readString(s, ['type', 'id']) === type);
  if (existing) {
    existing.duration = Math.max(readNumber(existing, ['duration', 'remainingTurns'], 0), duration);
    if (magnitude > 0) existing.magnitude = Math.max(readNumber(existing, ['magnitude', 'value'], 0), magnitude);
    return;
  }
  list.push({ type, id: type, duration, remainingTurns: duration, magnitude, value: magnitude });
}

function getElementalMult(atkEl: string, defEl: string): number {
  const row = asRec((ELEMENTAL_MATRIX as unknown as AnyRecord)[atkEl]);
  if (typeof row[defEl] === 'number') return row[defEl] as number;
  const strong = row.strongAgainst ?? row.strong;
  if (Array.isArray(strong) && strong.includes(defEl)) return ELEMENTAL_ADVANTAGE_MULTIPLIER;
  const weak = row.weakAgainst ?? row.weak;
  if (Array.isArray(weak) && weak.includes(defEl)) return ELEMENTAL_RESISTANCE_MULTIPLIER;
  return 1;
}

function getTileMoveCost(tile: TileState, moveType: string): number {
  const terrain = readString(asRec(tile), ['terrain'], 'grassland') as TerrainType;
  if (moveType === 'flying') return 1;
  if (!canTerrainBeEnteredBy(terrain, moveType)) return Number.POSITIVE_INFINITY;
  if (moveType === 'aquatic' && (terrain === 'water' || terrain === 'swamp')) return 1;
  const def = asRec(getTerrainById(terrain));
  const cost = readNumber(def, ['movementCost', 'moveCost'], 1);
  return cost > 0 && Number.isFinite(cost) ? cost : 1;
}

function getUnitRange(unit: UnitInstance): { min: number; max: number } {
  const u = asRec(unit);
  const prof = asRec(getCreatureProfile(unitDefId(unit)) ?? getCreatureById(unitDefId(unit)));
  const min = readNumber(u, ['minRange'], readNumber(prof, ['minRange'], 1));
  const max = readNumber(u, ['attackRange', 'range', 'maxRange'], readNumber(prof, ['attackRange', 'range', 'maxRange'], 1));
  return { min: Math.max(1, min), max: Math.max(min, max) };
}

function getUnitStats(state: GameState, unit: UnitInstance) {
  const u = asRec(unit);
  const prof = asRec(getCreatureProfile(unitDefId(unit)) ?? getCreatureById(unitDefId(unit)));
  const coord = readCoord(u);
  const tile = coord ? getTile(state, coord) : null;
  const tRec = tile ? asRec(tile) : {};
  const tDef = tile ? asRec(getTerrainById(readString(tRec, ['terrain'], 'grassland') as TerrainType)) : {};
  const sRec = tRec.structure && typeof tRec.structure === 'object' ? asRec(tRec.structure) : {};
  let atk = readNumber(u, ['attack'], readNumber(prof, ['attack'], 6)) + readNumber(tDef, ['attackModifier', 'attackBonus'], 0);
  let def = readNumber(u, ['defense'], readNumber(prof, ['defense'], 4)) + readNumber(tDef, ['defenseModifier', 'defenseBonus'], 0) + readNumber(sRec, ['defenseBonus'], 0);
  if (readBool(u, ['isDefending', 'defending'], false)) def += 3;
  if (hasAnyStatus(unit, ['empower', 'empowered', 'blessed', 'inspired'])) atk = Math.round(atk * 1.2);
  if (hasAnyStatus(unit, ['weaken', 'weakened', 'cursed', 'curse'])) atk = Math.max(1, Math.round(atk * 0.8));
  if (hasAnyStatus(unit, ['fortify', 'fortified', 'shield', 'shielded'])) def = Math.round(def * 1.25);
  if (hasAnyStatus(unit, ['vulnerable', 'sunder', 'sundered'])) def = Math.max(0, Math.round(def * 0.75));
  return {
    attack: Math.max(1, atk),
    defense: Math.max(0, def),
    critChance: readNumber(u, ['critChance'], readNumber(prof, ['critChance'], 0.1)),
    element: readString(u, ['element'], readString(prof, ['element'], 'arcane')),
    movementType: readString(u, ['movementType'], readString(prof, ['movementType'], 'ground')),
    movement: readNumber(u, ['movement'], readNumber(prof, ['movement'], 3)),
  };
}

function findSovereignIdForFaction(factionId: FactionId): string {
  const fromFaction = readString(asRec(getFactionById(factionId)), ['sovereignId', 'sovereignCreatureId']);
  if (fromFaction && getCreatureProfile(fromFaction)) return fromFaction;
  const sov = getFactionCreatures(factionId).find((c) => readBool(asRec(c), ['isSovereign'], false));
  if (sov) return readString(asRec(sov), ['id']);
  const fallback = CREATURE_LIST.find((c) => readString(asRec(c), ['factionId']) === factionId && readBool(asRec(c), ['isSovereign'], false));
  return fallback ? readString(asRec(fallback), ['id']) : readString(asRec(CREATURE_LIST[0]), ['id']);
}

function createStructureState(type: StructureType, ownerId: PlayerId | null): AnyRecord {
  const p = getStructureProfile(type);
  return {
    type: p.type, name: p.name, ownerId, manaPerTurn: p.manaPerTurn,
    defenseBonus: p.defenseBonus, healPerTurn: p.healPerTurn,
    allowsSummoning: p.allowsSummoning, visionRange: p.visionRange,
  };
}

export function cloneGameState(state: GameState): GameState {
  return typeof structuredClone === 'function' ? structuredClone(state) : (JSON.parse(JSON.stringify(state)) as GameState);
}

export function createGameState(config: MatchConfig): GameState {
  const cfg = asRec(config);
  const numericSeed = normalizeSeed(cfg.seed);
  const rng = createRng(numericSeed);
  const mapId = readString(cfg, ['mapId'], DEFAULT_MAP_ID);
  const mapDef = getMapById(mapId) ?? getMapById(DEFAULT_MAP_ID) ?? MAPS[0];
  const mapRec = asRec(mapDef);
  const tiles: Record<HexKey, TileState> = {};
  const tileEntries = Array.isArray(mapRec.tiles) ? mapRec.tiles : mapRec.tiles && typeof mapRec.tiles === 'object' ? Object.values(mapRec.tiles as AnyRecord) : [];

  for (const entry of tileEntries) {
    const rec = asRec(entry);
    const coord = readCoord(rec);
    if (!coord) continue;
    const key = hexToKey(coord);
    const rawStruct = rec.structure ?? rec.structureType;
    let structure: AnyRecord | null = null;
    if (typeof rawStruct === 'string' && rawStruct.length > 0) structure = createStructureState(rawStruct as StructureType, null);
    else if (rawStruct && typeof rawStruct === 'object') {
      const sType = readString(asRec(rawStruct), ['type', 'id']);
      if (sType) structure = createStructureState(sType as StructureType, null);
    }
    tiles[key] = { coord: { q: coord.q, r: coord.r }, key, terrain: readString(rec, ['terrain'], 'grassland') as TerrainType, structure, unitId: null } as unknown as TileState;
  }

  const defaultFactions = FACTION_IDS.length >= 2 ? FACTION_IDS : FACTION_LIST.map((f) => readString(asRec(f), ['id']) as FactionId);
  const rawPlayers = Array.isArray(cfg.players) ? cfg.players.map((p) => asRec(p)) : [];
  const playerCfgs = rawPlayers.length >= 2 ? rawPlayers : [
    { id: 'player-1', name: 'Player 1', factionId: defaultFactions[0], controller: 'human', aiDifficulty: 'normal' },
    { id: 'player-2', name: 'AI Sovereign', factionId: defaultFactions[1], controller: 'ai', aiDifficulty: 'normal' },
  ];
  const startMana = readNumber(cfg, ['startingMana'], getConstant(['STARTING_MANA', 'INITIAL_MANA'], 60));
  const players: PlayerState[] = playerCfgs.slice(0, 4).map((pCfg, idx) => {
    const fid = (readString(pCfg, ['factionId'], defaultFactions[idx % defaultFactions.length]) || defaultFactions[0]) as FactionId;
    return {
      id: readString(pCfg, ['id'], `player-${idx + 1}`),
      name: readString(pCfg, ['name'], readString(asRec(getFactionById(fid)), ['name'], `Sovereign ${idx + 1}`)),
      factionId: fid,
      controller: readString(pCfg, ['controller'], idx === 0 ? 'human' : 'ai'),
      aiDifficulty: readString(pCfg, ['aiDifficulty', 'difficulty'], 'normal'),
      mana: readNumber(pCfg, ['startingMana', 'mana'], startMana),
      sovereignUnitId: null, isEliminated: false, eliminatedOnTurn: null, spellCooldowns: {},
      stats: {
        unitsSummoned: 0, unitsLost: 0, enemiesDefeated: 0, unitsEvolved: 0, spellsCast: 0,
        structuresCaptured: 0, damageDealt: 0, damageTaken: 0, healingDone: 0, manaGenerated: 0, manaSpent: 0,
      },
    } as unknown as PlayerState;
  });

  const state = {
    id: `match-${numericSeed}`, seed: numericSeed, rngState: extractRngState(rng),
    mode: readString(cfg, ['mode'], 'skirmish'), mapId: readString(mapRec, ['id'], mapId),
    mapName: readString(mapRec, ['name'], mapId), width: readNumber(mapRec, ['width'], 12), height: readNumber(mapRec, ['height'], 10),
    turn: 1, maxTurns: readNumber(cfg, ['maxTurns', 'turnLimit'], 150), activePlayerIndex: 0,
    activePlayerId: readString(asRec(players[0]), ['id']), phase: 'main', status: 'in_progress', winnerId: null,
    fogOfWarEnabled: readBool(cfg, ['fogOfWarEnabled', 'fogOfWar'], false), fogOfWar: {},
    players, tiles, units: {}, nextUnitSeq: 0, nextEventSeq: 0,
    campaignStageId: readString(cfg, ['campaignStageId'], '') || null, tutorialStepIndex: 0, battleLog: [], eventHistory: [],
  } as unknown as GameState;

  const rawSpawns = Array.isArray(mapRec.spawns) ? mapRec.spawns : Array.isArray(mapRec.spawnPoints) ? mapRec.spawnPoints : [];
  const usedKeys = new Set<HexKey>();
  const allCoords = getAllTiles(state).map((t) => readCoord(asRec(t))).filter((c): c is HexCoord => c !== null).sort(compareHexCoords);

  players.forEach((player, idx) => {
    const pRec = asRec(player);
    const pid = readString(pRec, ['id']);
    const fid = readString(pRec, ['factionId']) as FactionId;
    let spawn = readCoord(asRec(rawSpawns[idx]));
    if (!spawn || !getTile(state, spawn) || usedKeys.has(hexToKey(spawn))) {
      spawn = allCoords.find((c) => {
        const t = getTile(state, c);
        return t && !usedKeys.has(hexToKey(c)) && canTerrainBeEnteredBy(readString(asRec(t), ['terrain']), 'ground');
      }) ?? allCoords[0];
    }
    if (spawn) {
      usedKeys.add(hexToKey(spawn));
      const sov = createUnitInstance(state, findSovereignIdForFaction(fid), pid, fid, spawn, false);
      const sovId = readString(asRec(sov), ['id']);
      getUnitMap(state)[sovId] = sov;
      const tile = getTile(state, spawn);
      if (tile) {
        const tRec = asRec(tile);
        tRec.unitId = sovId;
        tRec.structure = tRec.structure && typeof tRec.structure === 'object'
          ? { ...asRec(tRec.structure), ownerId: pid }
          : createStructureState('citadel' as StructureType, pid);
      }
      pRec.sovereignUnitId = sovId;
    }
  });

  initFogOfWar(state);
  const firstPid = readString(asRec(players[0]), ['id']);
  recordEvents(state, [
    makeGameEvent(state, 'match_started', null, { mapId: readString(mapRec, ['id'], mapId), seed: numericSeed }),
    makeGameEvent(state, 'turn_started', firstPid, { turn: 1 }),
  ]);
  pushLog(state, firstPid, 'system', `Match commenced on ${readString(mapRec, ['name'], mapId)}.`);
  return state;
}

export function getReachableHexes(state: GameState, unitId: UnitId): ReachableHexEntry[] {
  const unit = getUnit(state, unitId);
  if (!unit || unitHp(unit) <= 0 || hasAnyStatus(unit, ['stun', 'stunned', 'freeze', 'frozen', 'root', 'rooted', 'entangled'])) return [];
  const start = readCoord(asRec(unit));
  if (!start) return [];
  const stats = getUnitStats(state, unit);
  const budget = Math.max(0, unitMoveLeft(unit) - (hasAnyStatus(unit, ['slow', 'slowed', 'chilled']) ? 1 : 0));
  if (budget <= 0) return [];

  const ownerId = unitOwner(unit);
  const startKey = hexToKey(start);
  const bestCost = new Map<HexKey, number>([[startKey, 0]]);
  const parent = new Map<HexKey, HexCoord>();
  const queue: Array<{ coord: HexCoord; cost: number }> = [{ coord: start, cost: 0 }];

  while (queue.length > 0) {
    queue.sort((a, b) => a.cost - b.cost || compareHexCoords(a.coord, b.coord));
    const cur = queue.shift()!;
    const curKey = hexToKey(cur.coord);
    if (cur.cost > (bestCost.get(curKey) ?? Infinity)) continue;
    for (const next of hexNeighbors(cur.coord)) {
      const tile = getTile(state, next);
      if (!tile) continue;
      const occId = readString(asRec(tile), ['unitId']);
      if (occId) {
        const occ = getUnit(state, occId);
        if (occ && unitHp(occ) > 0 && unitOwner(occ) !== ownerId) continue;
      }
      const step = getTileMoveCost(tile, stats.movementType);
      const nextCost = cur.cost + step;
      if (!Number.isFinite(nextCost) || nextCost > budget) continue;
      const nextKey = hexToKey(next);
      if (nextCost < (bestCost.get(nextKey) ?? Infinity)) {
        bestCost.set(nextKey, nextCost);
        parent.set(nextKey, cur.coord);
        queue.push({ coord: next, cost: nextCost });
      }
    }
  }

  const results: ReachableHexEntry[] = [];
  for (const [key, cost] of bestCost.entries()) {
    if (key === startKey) continue;
    const tile = getTileMap(state)[key];
    if (!tile || readString(asRec(tile), ['unitId'])) continue;
    const coord = readCoord(asRec(tile));
    if (!coord) continue;
    const path: HexCoord[] = [coord];
    let walker = coord;
    while (hexToKey(walker) !== startKey) {
      const prev = parent.get(hexToKey(walker));
      if (!prev) break;
      path.push(prev);
      walker = prev;
    }
    path.reverse();
    results.push({ coord, cost, path });
  }
  return results.sort((a, b) => a.cost - b.cost || compareHexCoords(a.coord, b.coord));
}

export function findUnitPath(state: GameState, unitId: UnitId, target: HexCoord): ReachableHexEntry | null {
  const tKey = hexToKey(target);
  return getReachableHexes(state, unitId).find((e) => hexToKey(e.coord) === tKey) ?? null;
}

export function getAttackableHexes(state: GameState, unitId: UnitId): HexCoord[] {
  const unit = getUnit(state, unitId);
  if (!unit || unitHp(unit) <= 0 || readBool(asRec(unit), ['hasActed'], false)) return [];
  if (hasAnyStatus(unit, ['stun', 'stunned', 'freeze', 'frozen'])) return [];
  const origin = readCoord(asRec(unit));
  if (!origin) return [];
  const { min, max } = getUnitRange(unit);
  const ownerId = unitOwner(unit);
  return getAllUnits(state)
    .filter((u) => unitHp(u) > 0 && unitOwner(u) !== ownerId)
    .map((u) => readCoord(asRec(u)))
    .filter((c): c is HexCoord => c !== null && hexDistance(origin, c) >= min && hexDistance(origin, c) <= max)
    .sort(compareHexCoords);
}

export function predictUnitCombat(state: GameState, attackerId: UnitId, defenderId: UnitId): CombatPrediction | null {
  const atk = getUnit(state, attackerId);
  const def = getUnit(state, defenderId);
  if (!atk || !def || unitHp(atk) <= 0 || unitHp(def) <= 0) return null;
  const atkCoord = readCoord(asRec(atk));
  const defCoord = readCoord(asRec(def));
  if (!atkCoord || !defCoord) return null;
  const dist = hexDistance(atkCoord, defCoord);
  const aStats = getUnitStats(state, atk);
  const dStats = getUnitStats(state, def);
  const elMult = getElementalMult(aStats.element, dStats.element);
  const baseDmg = Math.max(1, Math.round((aStats.attack * elMult) - (dStats.defense * 0.55)));
  const minDamage = Math.max(1, Math.floor(baseDmg * 0.9));
  const maxDamage = Math.max(minDamage, Math.ceil(baseDmg * 1.1));
  const defRange = getUnitRange(def);
  const canCounter = unitHp(def) > baseDmg && dist >= defRange.min && dist <= defRange.max && !hasAnyStatus(def, ['stun', 'stunned', 'freeze', 'frozen']);
  const counterEl = getElementalMult(dStats.element, aStats.element);
  const counterBase = canCounter ? Math.max(1, Math.round((dStats.attack * counterEl * 0.8) - (aStats.defense * 0.55))) : 0;
  return {
    attackerId, defenderId, distance: dist, elementalMultiplier: elMult,
    expectedDamage: baseDmg, minDamage, maxDamage, critChance: aStats.critChance,
    canCounterattack: canCounter, counterDamage: counterBase, expectedCounterDamage: counterBase,
    attackerWillKill: baseDmg >= unitHp(def), defenderWillKill: canCounter && counterBase >= unitHp(atk),
  } as unknown as CombatPrediction;
}

function awardXp(state: GameState, unit: UnitInstance, amount: number, events: GameEvent[]): void {
  if (amount <= 0 || unitHp(unit) <= 0) return;
  const u = asRec(unit);
  u.xp = readNumber(u, ['xp'], 0) + amount;
  const level = readNumber(u, ['level'], 1);
  const threshold = level * getConstant(['XP_PER_LEVEL'], 50);
  events.push(makeGameEvent(state, 'xp_gained', unitOwner(unit), { unitId: readString(u, ['id']), amount, totalXp: u.xp }));
  if ((u.xp as number) >= threshold && level < 5) {
    u.level = level + 1;
    u.maxHp = readNumber(u, ['maxHp'], 10) + 3;
    setUnitHp(unit, unitHp(unit) + 3);
    u.attack = readNumber(u, ['attack'], 6) + 1;
    u.defense = readNumber(u, ['defense'], 4) + 1;
    events.push(makeGameEvent(state, 'unit_leveled_up', unitOwner(unit), { unitId: readString(u, ['id']), level: u.level }));
  }
}

function removeUnitFromBoard(state: GameState, unit: UnitInstance): void {
  setUnitHp(unit, 0);
  const coord = readCoord(asRec(unit));
  if (coord) {
    const tile = getTile(state, coord);
    if (tile && readString(asRec(tile), ['unitId']) === readString(asRec(unit), ['id'])) asRec(tile).unitId = null;
  }
}

export function checkEvolutionEligibility(state: GameState, unitId: UnitId): EvolutionCheckResult {
  const unit = getUnit(state, unitId);
  if (!unit || unitHp(unit) <= 0) return { canEvolve: false, reason: 'Unit not alive', requiredXp: 0, currentXp: 0, manaCost: 0 };
  const u = asRec(unit);
  const def = asRec(getCreatureById(unitDefId(unit)) ?? getCreatureProfile(unitDefId(unit)));
  const targetId = readString(def, ['evolvesInto', 'evolutionTargetId', 'evolvedFormId']);
  const requiredXp = readNumber(def, ['evolutionXp', 'evolveXp'], getConstant(['EVOLUTION_XP'], 60));
  const manaCost = readNumber(def, ['evolutionManaCost', 'evolveManaCost'], 0);
  const currentXp = readNumber(u, ['xp'], 0);
  if (!targetId || !getCreatureById(targetId)) return { canEvolve: false, reason: 'No evolved form', requiredXp, currentXp, manaCost };
  if (readBool(u, ['isEvolved'], false)) return { canEvolve: false, reason: 'Already evolved', requiredXp, currentXp, manaCost };
  if (currentXp < requiredXp) return { canEvolve: false, reason: 'Insufficient XP', targetId, requiredXp, currentXp, manaCost };
  const player = getPlayer(state, unitOwner(unit));
  if (!player || readNumber(asRec(player), ['mana'], 0) < manaCost) return { canEvolve: false, reason: 'Insufficient mana', targetId, requiredXp, currentXp, manaCost };
  return { canEvolve: true, targetId, requiredXp, currentXp, manaCost };
}

export function checkVictoryConditions(state: GameState): VictoryCheckResult {
  const sRec = asRec(state);
  const events: GameEvent[] = [];
  const players = getPlayers(state);
  for (const player of players) {
    const p = asRec(player);
    if (readBool(p, ['isEliminated'], false)) continue;
    const pid = readString(p, ['id']);
    const sovId = readString(p, ['sovereignUnitId']);
    const sov = sovId ? getUnit(state, sovId) : getPlayerLivingUnits(state, pid).find((u) => readBool(asRec(u), ['isSovereign'], false));
    if (!sov || unitHp(sov) <= 0) {
      p.isEliminated = true;
      p.eliminatedOnTurn = readNumber(sRec, ['turn'], 1);
      for (const u of getPlayerLivingUnits(state, pid)) removeUnitFromBoard(state, u);
      for (const t of getAllTiles(state)) {
        const st = asRec(t).structure;
        if (st && typeof st === 'object' && readString(asRec(st), ['ownerId']) === pid) asRec(st).ownerId = null;
      }
      events.push(makeGameEvent(state, 'player_eliminated', pid, { turn: sRec.turn }));
      pushLog(state, pid, 'defeat', `${readString(p, ['name'], pid)}'s Sovereign has fallen!`);
    }
  }
  const alive = players.filter((p) => !readBool(asRec(p), ['isEliminated'], false));
  if (alive.length <= 1) {
    const winnerId = alive.length === 1 ? readString(asRec(alive[0]), ['id']) : null;
    sRec.status = winnerId ? 'victory' : 'draw';
    sRec.winnerId = winnerId;
    sRec.phase = 'ended';
    events.push(makeGameEvent(state, 'match_ended', winnerId, { status: sRec.status, winnerId }));
    return { ended: true, status: sRec.status as 'victory' | 'draw', winnerId, events };
  }
  if (readNumber(sRec, ['turn'], 1) > readNumber(sRec, ['maxTurns'], 150)) {
    sRec.status = 'draw';
    sRec.winnerId = null;
    sRec.phase = 'ended';
    events.push(makeGameEvent(state, 'match_ended', null, { status: 'draw', winnerId: null, reason: 'turn_limit' }));
    return { ended: true, status: 'draw', winnerId: null, events };
  }
  return { ended: false, status: 'in_progress', winnerId: null, events };
}

export function getCastableSpells(state: GameState, playerId: PlayerId) {
  const player = getPlayer(state, playerId);
  if (!player) return [];
  const p = asRec(player);
  const fid = readString(p, ['factionId']) as FactionId;
  const mana = readNumber(p, ['mana'], 0);
  const cds = asRec(p.spellCooldowns);
  return getFactionSpells(fid).filter((sp) => {
    const sr = asRec(sp);
    return mana >= readNumber(sr, ['manaCost', 'cost'], 0) && readNumber(cds, [readString(sr, ['id'])], 0) <= 0;
  });
}

export function getValidSpellTargetHexes(state: GameState, playerId: PlayerId, spellId: string): HexCoord[] {
  const player = getPlayer(state, playerId);
  const spell = getSpellById(spellId);
  if (!player || !spell) return [];
  const sov = getUnit(state, readString(asRec(player), ['sovereignUnitId']));
  const origin = sov && unitHp(sov) > 0 ? readCoord(asRec(sov)) : null;
  if (!origin) return [];
  const sp = asRec(spell);
  const range = readNumber(sp, ['range'], 4);
  const targetType = readString(sp, ['targetType'], 'any');
  return getAllTiles(state)
    .map((t) => ({ tile: t, coord: readCoord(asRec(t)) }))
    .filter((x): x is { tile: TileState; coord: HexCoord } => x.coord !== null && (range <= 0 || hexDistance(origin, x.coord) <= range))
    .filter(({ tile }) => {
      const uId = readString(asRec(tile), ['unitId']);
      const u = uId ? getUnit(state, uId) : null;
      if (targetType === 'enemy_unit' || targetType === 'enemy') return Boolean(u && unitHp(u) > 0 && unitOwner(u) !== playerId);
      if (targetType === 'ally_unit' || targetType === 'ally' || targetType === 'friendly') return Boolean(u && unitHp(u) > 0 && unitOwner(u) === playerId);
      if (targetType === 'empty_hex' || targetType === 'empty') return !u || unitHp(u) <= 0;
      return true;
    })
    .map((x) => x.coord)
    .sort(compareHexCoords);
}

function advanceTurn(state: GameState, events: GameEvent[]): void {
  const sRec = asRec(state);
  const players = getPlayers(state);
  const prevId = readString(sRec, ['activePlayerId']);
  events.push(makeGameEvent(state, 'turn_ended', prevId, { turn: sRec.turn }));
  let idx = readNumber(sRec, ['activePlayerIndex'], 0);
  let wrapped = false;
  for (let i = 0; i < players.length; i += 1) {
    idx = (idx + 1) % players.length;
    if (idx === 0) wrapped = true;
    if (!readBool(asRec(players[idx]), ['isEliminated'], false)) break;
  }
  if (wrapped) sRec.turn = readNumber(sRec, ['turn'], 1) + 1;
  sRec.activePlayerIndex = idx;
  const nextPlayer = players[idx];
  const nextPid = readString(asRec(nextPlayer), ['id']);
  sRec.activePlayerId = nextPid;
  const pRec = asRec(nextPlayer);
  const cds = asRec(pRec.spellCooldowns);
  for (const k of Object.keys(cds)) cds[k] = Math.max(0, readNumber(cds, [k], 0) - 1);

  const living = getPlayerLivingUnits(state, nextPid);
  let upkeep = 0;
  for (const unit of living) {
    const u = asRec(unit);
    u.hasMoved = false; u.hasActed = false; u.hasAttacked = false; u.isDefending = false;
    setUnitMoveLeft(unit, getUnitStats(state, unit).movement);
    const list = unitStatuses(unit);
    for (let i = list.length - 1; i >= 0; i -= 1) {
      const st = list[i];
      const stType = readString(st, ['type', 'id']);
      const mag = readNumber(st, ['magnitude', 'value'], 3);
      if (['burn', 'burning', 'poison', 'poisoned', 'bleed'].includes(stType)) setUnitHp(unit, unitHp(unit) - mag);
      else if (['regen', 'regeneration'].includes(stType)) setUnitHp(unit, unitHp(unit) + mag);
      const rem = readNumber(st, ['duration', 'remainingTurns'], 1) - 1;
      if (rem <= 0) list.splice(i, 1); else { st.duration = rem; st.remainingTurns = rem; }
    }
    if (unitHp(unit) <= 0) { removeUnitFromBoard(state, unit); continue; }
    const coord = readCoord(u);
    const tile = coord ? getTile(state, coord) : null;
    const struct = tile && asRec(tile).structure && typeof asRec(tile).structure === 'object' ? asRec(asRec(tile).structure) : null;
    if (struct && readString(struct, ['ownerId']) === nextPid) setUnitHp(unit, unitHp(unit) + readNumber(struct, ['healPerTurn'], 0));
    if (!readBool(u, ['isSovereign'], false)) upkeep += readNumber(u, ['upkeep'], readNumber(asRec(getCreatureProfile(unitDefId(unit))), ['upkeep'], 0));
  }

  let structureIncome = 0;
  for (const t of getAllTiles(state)) {
    const st = asRec(t).structure;
    if (st && typeof st === 'object' && readString(asRec(st), ['ownerId']) === nextPid) structureIncome += readNumber(asRec(st), ['manaPerTurn'], 0);
  }
  const gross = getConstant(['BASE_MANA_INCOME', 'SOVEREIGN_MANA_INCOME'], 20) + structureIncome;
  const net = gross - upkeep;
  pRec.mana = Math.max(0, readNumber(pRec, ['mana'], 0) + net);
  const pStats = asRec(pRec.stats);
  pStats.manaGenerated = readNumber(pStats, ['manaGenerated'], 0) + Math.max(0, gross);
  events.push(makeGameEvent(state, 'economy_updated', nextPid, { gross, upkeep, net, mana: pRec.mana }));
  const vic = checkVictoryConditions(state);
  events.push(...vic.events);
  if (!vic.ended) events.push(makeGameEvent(state, 'turn_started', nextPid, { turn: sRec.turn }));
  recomputeAllFog(state);
}

export function applyAction(state: GameState, action: GameAction): ActionResult {
  const sRec = asRec(state);
  if (readString(sRec, ['status'], 'in_progress') !== 'in_progress') return failResult(state, 'Match has already ended.');
  const act = asRec(action);
  const type = readString(act, ['type']);
  const activePid = readString(sRec, ['activePlayerId']);
  const actorPid = readString(act, ['playerId'], activePid);
  if (actorPid !== activePid) return failResult(state, 'Action does not belong to the active player.');
  const player = getPlayer(state, activePid);
  if (!player) return failResult(state, 'Active player not found.');
  const events: GameEvent[] = [];

  switch (type) {
    case 'move': {
      const unitId = readString(act, ['unitId']);
      const target = readCoord(asRec(act.to ?? act.target ?? act.coord ?? act.destination ?? act));
      const unit = getUnit(state, unitId);
      if (!unit || !target || unitHp(unit) <= 0 || unitOwner(unit) !== activePid) return failResult(state, 'Invalid move unit or target.');
      if (readBool(asRec(unit), ['hasActed', 'hasMoved'], false)) return failResult(state, 'Unit cannot move again this turn.');
      const found = findUnitPath(state, unitId, target);
      if (!found) return failResult(state, 'Target hex is not reachable.');
      const from = readCoord(asRec(unit))!;
      const oldTile = getTile(state, from);
      const newTile = getTile(state, target);
      if (oldTile) asRec(oldTile).unitId = null;
      if (newTile) asRec(newTile).unitId = unitId;
      const u = asRec(unit);
      u.coord = { q: target.q, r: target.r };
      if ('position' in u) u.position = { q: target.q, r: target.r };
      setUnitMoveLeft(unit, unitMoveLeft(unit) - found.cost);
      u.hasMoved = true;
      recomputeAllFog(state);
      events.push(makeGameEvent(state, 'unit_moved', activePid, { unitId, from, to: target, cost: found.cost, path: found.path }));
      return okResult(state, events);
    }
    case 'attack': {
      const atkId = readString(act, ['attackerId', 'unitId']);
      let defId = readString(act, ['defenderId', 'targetUnitId']);
      if (!defId) {
        const tCoord = readCoord(asRec(act.target ?? act.targetCoord ?? act.coord ?? act));
        const tile = tCoord ? getTile(state, tCoord) : null;
        defId = tile ? readString(asRec(tile), ['unitId']) : '';
      }
      const atk = getUnit(state, atkId);
      const def = getUnit(state, defId);
      if (!atk || !def || unitHp(atk) <= 0 || unitHp(def) <= 0 || unitOwner(atk) !== activePid || unitOwner(def) === activePid) return failResult(state, 'Invalid attack participants.');
      if (readBool(asRec(atk), ['hasActed'], false) || hasAnyStatus(atk, ['stun', 'stunned', 'freeze', 'frozen'])) return failResult(state, 'Attacker cannot act.');
      const pred = predictUnitCombat(state, atkId, defId);
      const { min, max } = getUnitRange(atk);
      const dist = readNumber(asRec(pred), ['distance'], 99);
      if (!pred || dist < min || dist > max) return failResult(state, 'Target out of range.');
      const rng = restoreRng(state);
      const isCrit = rng.next() < readNumber(asRec(pred), ['critChance'], 0.1);
      const variance = 0.9 + rng.next() * 0.2;
      const dmg = Math.max(1, Math.round(readNumber(asRec(pred), ['expectedDamage'], 1) * variance * (isCrit ? 1.5 : 1)));
      setUnitHp(def, unitHp(def) - dmg);
      const defDead = unitHp(def) <= 0;
      let counterDmg = 0;
      if (!defDead && readBool(asRec(pred), ['canCounterattack'], false)) {
        counterDmg = Math.max(1, Math.round(readNumber(asRec(pred), ['counterDamage'], 1) * (0.9 + rng.next() * 0.2)));
        setUnitHp(atk, unitHp(atk) - counterDmg);
      }
      saveRng(state, rng);
      const atkDead = unitHp(atk) <= 0;
      const pStats = asRec(asRec(player).stats);
      const dPlayer = getPlayer(state, unitOwner(def));
      const dStats = dPlayer ? asRec(asRec(dPlayer).stats) : {};
      pStats.damageDealt = readNumber(pStats, ['damageDealt'], 0) + dmg;
      pStats.damageTaken = readNumber(pStats, ['damageTaken'], 0) + counterDmg;
      dStats.damageTaken = readNumber(dStats, ['damageTaken'], 0) + dmg;
      dStats.damageDealt = readNumber(dStats, ['damageDealt'], 0) + counterDmg;
      if (defDead) {
        removeUnitFromBoard(state, def);
        pStats.enemiesDefeated = readNumber(pStats, ['enemiesDefeated'], 0) + 1;
        dStats.unitsLost = readNumber(dStats, ['unitsLost'], 0) + 1;
        events.push(makeGameEvent(state, 'unit_defeated', activePid, { unitId: defId, killerId: atkId }));
      }
      if (atkDead) {
        removeUnitFromBoard(state, atk);
        pStats.unitsLost = readNumber(pStats, ['unitsLost'], 0) + 1;
        dStats.enemiesDefeated = readNumber(dStats, ['enemiesDefeated'], 0) + 1;
        events.push(makeGameEvent(state, 'unit_defeated', unitOwner(def), { unitId: atkId, killerId: defId }));
      }
      asRec(atk).hasActed = true; asRec(atk).hasAttacked = true; setUnitMoveLeft(atk, 0);
      if (!atkDead) awardXp(state, atk, defDead ? 35 : 15, events);
      if (!defDead) awardXp(state, def, atkDead ? 30 : 10, events);
      events.push(makeGameEvent(state, 'combat_resolved', activePid, { attackerId: atkId, defenderId: defId, damage: dmg, counterDamage: counterDmg, isCrit, defenderDefeated: defDead, attackerDefeated: atkDead }));
      const vic = checkVictoryConditions(state);
      events.push(...vic.events);
      recomputeAllFog(state);
      return okResult(state, events);
    }
    case 'summon': {
      const creatureId = readString(act, ['creatureId']);
      const coord = readCoord(asRec(act.coord ?? act.target ?? act.to ?? act));
      const def = getCreatureById(creatureId);
      if (!def || !coord) return failResult(state, 'Invalid creature or summon hex.');
      const cRec = asRec(def);
      const pRec = asRec(player);
      const fid = readString(pRec, ['factionId']) as FactionId;
      if (readString(cRec, ['factionId']) !== fid || readBool(cRec, ['isSovereign'], false) || readBool(cRec, ['isEvolved'], false)) return failResult(state, 'Creature cannot be directly summoned by this faction.');
      const cost = readNumber(cRec, ['manaCost', 'summonCost', 'cost'], 20);
      if (readNumber(pRec, ['mana'], 0) < cost) return failResult(state, 'Insufficient mana.');
      if (getPlayerLivingUnits(state, activePid).length >= getConstant(['MAX_ARMY_SIZE', 'ARMY_CAP'], 12)) return failResult(state, 'Army size cap reached.');
      const tile = getTile(state, coord);
      if (!tile || readString(asRec(tile), ['unitId'])) return failResult(state, 'Target hex is occupied or invalid.');
      if (!canTerrainBeEnteredBy(readString(asRec(tile), ['terrain']), readString(cRec, ['movementType'], 'ground'))) return failResult(state, 'Terrain impassable for creature.');
      const anchors: HexCoord[] = [];
      const sov = getUnit(state, readString(pRec, ['sovereignUnitId']));
      if (sov && unitHp(sov) > 0) { const c = readCoord(asRec(sov)); if (c) anchors.push(c); }
      for (const t of getAllTiles(state)) {
        const st = asRec(t).structure;
        if (st && typeof st === 'object' && readString(asRec(st), ['ownerId']) === activePid && readBool(asRec(st), ['allowsSummoning'], readString(asRec(st), ['type']) === 'citadel')) {
          const c = readCoord(asRec(t)); if (c) anchors.push(c);
        }
      }
      if (!anchors.some((a) => hexDistance(a, coord) === 1)) return failResult(state, 'Must summon adjacent to Sovereign or owned Citadel.');
      pRec.mana = readNumber(pRec, ['mana'], 0) - cost;
      const unit = createUnitInstance(state, creatureId, activePid, fid, coord, true);
      const uId = readString(asRec(unit), ['id']);
      getUnitMap(state)[uId] = unit;
      asRec(tile).unitId = uId;
      const st = asRec(pRec.stats);
      st.unitsSummoned = readNumber(st, ['unitsSummoned'], 0) + 1;
      st.manaSpent = readNumber(st, ['manaSpent'], 0) + cost;
      recomputeAllFog(state);
      events.push(makeGameEvent(state, 'unit_summoned', activePid, { unitId: uId, creatureId, coord, manaCost: cost }));
      return okResult(state, events, { unitId: uId });
    }
    case 'capture': {
      const unitId = readString(act, ['unitId']);
      const unit = getUnit(state, unitId);
      if (!unit || unitHp(unit) <= 0 || unitOwner(unit) !== activePid || readBool(asRec(unit), ['hasActed'], false)) return failResult(state, 'Unit cannot capture.');
      const coord = readCoord(asRec(unit));
      const tile = coord ? getTile(state, coord) : null;
      const struct = tile && asRec(tile).structure && typeof asRec(tile).structure === 'object' ? asRec(asRec(tile).structure) : null;
      if (!struct || readString(struct, ['ownerId']) === activePid) return failResult(state, 'No capturable structure on hex.');
      struct.ownerId = activePid;
      asRec(unit).hasActed = true; setUnitMoveLeft(unit, 0);
      const st = asRec(asRec(player).stats);
      st.structuresCaptured = readNumber(st, ['structuresCaptured'], 0) + 1;
      awardXp(state, unit, 15, events);
      recomputeAllFog(state);
      events.push(makeGameEvent(state, 'structure_captured', activePid, { unitId, coord, structureType: struct.type }));
      return okResult(state, events);
    }
    case 'cast_spell':
    case 'castSpell': {
      const spellId = readString(act, ['spellId']);
      const target = readCoord(asRec(act.target ?? act.targetCoord ?? act.coord ?? act));
      const spell = getSpellById(spellId);
      if (!spell || !target) return failResult(state, 'Invalid spell or target.');
      const sp = asRec(spell);
      const pRec = asRec(player);
      if (readString(sp, ['factionId']) && readString(sp, ['factionId']) !== readString(pRec, ['factionId'])) return failResult(state, 'Spell belongs to another faction.');
      const cost = readNumber(sp, ['manaCost', 'cost'], 15);
      const cds = asRec(pRec.spellCooldowns);
      if (readNumber(cds, [spellId], 0) > 0) return failResult(state, 'Spell is on cooldown.');
      if (readNumber(pRec, ['mana'], 0) < cost) return failResult(state, 'Insufficient mana.');
      const validHexes = getValidSpellTargetHexes(state, activePid, spellId);
      if (!validHexes.some((c) => hexToKey(c) === hexToKey(target))) return failResult(state, 'Target hex is out of range or invalid.');
      pRec.mana = readNumber(pRec, ['mana'], 0) - cost;
      cds[spellId] = readNumber(sp, ['cooldown'], 1);
      const pStats = asRec(pRec.stats);
      pStats.spellsCast = readNumber(pStats, ['spellsCast'], 0) + 1;
      pStats.manaSpent = readNumber(pStats, ['manaSpent'], 0) + cost;
      const radius = readNumber(sp, ['radius', 'aoeRadius'], 0);
      const spEl = readString(sp, ['element'], 'arcane');
      const effects = Array.isArray(sp.effects) ? (sp.effects as AnyRecord[]) : [sp];
      for (const h of hexRange(target, radius)) {
        const t = getTile(state, h);
        const u = t && readString(asRec(t), ['unitId']) ? getUnit(state, readString(asRec(t), ['unitId'])) : null;
        if (!u || unitHp(u) <= 0) continue;
        const isAlly = unitOwner(u) === activePid;
        for (const eff of effects) {
          const eType = readString(eff, ['type', 'kind']);
          const amt = readNumber(eff, ['damage', 'amount', 'power', 'value', 'heal'], 0);
          if ((eType === 'damage' || readNumber(eff, ['damage'], 0) > 0) && !isAlly) {
            const dmg = Math.max(1, Math.round(amt * getElementalMult(spEl, getUnitStats(state, u).element)));
            setUnitHp(u, unitHp(u) - dmg);
            pStats.damageDealt = readNumber(pStats, ['damageDealt'], 0) + dmg;
            if (unitHp(u) <= 0) { removeUnitFromBoard(state, u); pStats.enemiesDefeated = readNumber(pStats, ['enemiesDefeated'], 0) + 1; events.push(makeGameEvent(state, 'unit_defeated', activePid, { unitId: readString(asRec(u), ['id']), spellId })); }
          } else if ((eType === 'heal' || readNumber(eff, ['heal'], 0) > 0) && isAlly) {
            setUnitHp(u, unitHp(u) + amt);
            pStats.healingDone = readNumber(pStats, ['healingDone'], 0) + amt;
          } else if (eType === 'cleanse' && isAlly) {
            asRec(u).statusEffects = unitStatuses(u).filter((s) => !NEGATIVE_STATUSES.has(readString(s, ['type', 'id'])));
          } else if (eType === 'status' || readString(eff, ['status', 'statusEffect'])) {
            const stName = readString(eff, ['status', 'statusEffect']);
            if (stName && (NEGATIVE_STATUSES.has(stName) ? !isAlly : isAlly)) addStatus(u, stName, readNumber(eff, ['duration'], 2), readNumber(eff, ['magnitude', 'value'], 3));
          }
        }
      }
      events.push(makeGameEvent(state, 'spell_cast', activePid, { spellId, target, manaCost: cost }));
      const vic = checkVictoryConditions(state);
      events.push(...vic.events);
      recomputeAllFog(state);
      return okResult(state, events);
    }
    case 'evolve': {
      const unitId = readString(act, ['unitId']);
      const unit = getUnit(state, unitId);
      if (!unit || unitOwner(unit) !== activePid) return failResult(state, 'Invalid unit for evolution.');
      const check = checkEvolutionEligibility(state, unitId);
      if (!check.canEvolve || !check.targetId) return failResult(state, check.reason ?? 'Cannot evolve.');
      const nextDef = asRec(getCreatureById(check.targetId));
      const pRec = asRec(player);
      pRec.mana = readNumber(pRec, ['mana'], 0) - check.manaCost;
      const u = asRec(unit);
      const oldMax = readNumber(u, ['maxHp'], 10);
      const newMax = Math.max(oldMax + 5, readNumber(nextDef, ['maxHp', 'hp'], oldMax + 8));
      u.creatureId = check.targetId;
      if ('definitionId' in u) u.definitionId = check.targetId;
      u.name = readString(nextDef, ['name'], readString(u, ['name']));
      u.maxHp = newMax;
      setUnitHp(unit, unitHp(unit) + (newMax - oldMax));
      u.attack = readNumber(nextDef, ['attack'], readNumber(u, ['attack'], 6) + 3);
      u.defense = readNumber(nextDef, ['defense'], readNumber(u, ['defense'], 4) + 2);
      u.movement = readNumber(nextDef, ['movement'], readNumber(u, ['movement'], 3));
      u.attackRange = readNumber(nextDef, ['attackRange', 'range'], readNumber(u, ['attackRange'], 1));
      u.isEvolved = true;
      if (Array.isArray(nextDef.abilities)) u.abilities = [...nextDef.abilities];
      const st = asRec(pRec.stats);
      st.unitsEvolved = readNumber(st, ['unitsEvolved'], 0) + 1;
      events.push(makeGameEvent(state, 'unit_evolved', activePid, { unitId, targetCreatureId: check.targetId }));
      return okResult(state, events);
    }
    case 'defend': {
      const unit = getUnit(state, readString(act, ['unitId']));
      if (!unit || unitHp(unit) <= 0 || unitOwner(unit) !== activePid || readBool(asRec(unit), ['hasActed'], false)) return failResult(state, 'Unit cannot defend.');
      asRec(unit).isDefending = true; asRec(unit).hasActed = true; setUnitMoveLeft(unit, 0);
      events.push(makeGameEvent(state, 'unit_defended', activePid, { unitId: readString(asRec(unit), ['id']) }));
      return okResult(state, events);
    }
    case 'wait': {
      const unit = getUnit(state, readString(act, ['unitId']));
      if (!unit || unitHp(unit) <= 0 || unitOwner(unit) !== activePid) return failResult(state, 'Invalid unit.');
      asRec(unit).hasActed = true; setUnitMoveLeft(unit, 0);
      events.push(makeGameEvent(state, 'unit_waited', activePid, { unitId: readString(asRec(unit), ['id']) }));
      return okResult(state, events);
    }
    case 'end_turn':
    case 'endTurn': {
      advanceTurn(state, events);
      return okResult(state, events);
    }
    case 'surrender':
    case 'forfeit': {
      const pRec = asRec(player);
      const sov = getUnit(state, readString(pRec, ['sovereignUnitId']));
      if (sov) removeUnitFromBoard(state, sov);
      const vic = checkVictoryConditions(state);
      events.push(...vic.events);
      if (!vic.ended) advanceTurn(state, events);
      return okResult(state, events);
    }
    default:
      return failResult(state, `Unsupported action type: ${type}`);
  }
}

export const dispatchAction = applyAction;

export class GameStateController {
  private state: GameState;
  private readonly listeners = new Set<StateListener>();

  constructor(configOrState: MatchConfig | GameState) {
    const rec = asRec(configOrState);
    this.state = rec.tiles && rec.players && rec.units ? (configOrState as GameState) : createGameState(configOrState as MatchConfig);
  }

  getState(): GameState {
    return this.state;
  }

  setState(next: GameState): void {
    this.state = next;
    for (const fn of this.listeners) fn(this.state, []);
  }

  clone(): GameState {
    return cloneGameState(this.state);
  }

  subscribe(listener: StateListener): () => void {
    this.listeners.add(listener);
    return () => { this.listeners.delete(listener); };
  }

  dispatch(action: GameAction): ActionResult {
    const res = applyAction(this.state, action);
    if (readBool(asRec(res), ['ok', 'success'], false)) {
      const evs = (asRec(res).events as GameEvent[]) ?? [];
      for (const fn of this.listeners) fn(this.state, evs);
    }
    return res;
  }

  getActivePlayer(): PlayerState | undefined {
    return getPlayer(this.state, readString(asRec(this.state), ['activePlayerId']));
  }

  isMatchOver(): boolean {
    return readString(asRec(this.state), ['status'], 'in_progress') !== 'in_progress';
  }

  getReachableHexes(unitId: UnitId): ReachableHexEntry[] {
    return getReachableHexes(this.state, unitId);
  }

  getAttackableHexes(unitId: UnitId): HexCoord[] {
    return getAttackableHexes(this.state, unitId);
  }

  predictCombat(attackerId: UnitId, defenderId: UnitId): CombatPrediction | null {
    return predictUnitCombat(this.state, attackerId, defenderId);
  }

  checkEvolution(unitId: UnitId): EvolutionCheckResult {
    return checkEvolutionEligibility(this.state, unitId);
  }

  getValidSpellTargets(spellId: string): HexCoord[] {
    return getValidSpellTargetHexes(this.state, readString(asRec(this.state), ['activePlayerId']), spellId);
  }
}

