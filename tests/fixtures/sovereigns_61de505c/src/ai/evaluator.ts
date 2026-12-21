/**
 * Pure headless tactical board & action evaluator for Sovereigns of the Arcane.
 * Evaluates positions, combat exchanges, summoning, spellcasting, captures, retreats, and board states.
 */

import { CREATURE_LIST, getCreatureById } from '../data/creatures';
import { getStructureByType, getTerrainById } from '../data/terrains';
import { getElementalMultiplier } from '../engine/combat';
import { getVisibleEnemiesForPlayer, isFogOfWarEnabled } from '../engine/fogOfWar';
import {
  computeEconomyBreakdown,
  getAllTiles,
  getAllUnits,
  getPlayer,
  getPlayerLivingUnits,
  getPlayers,
  predictUnitCombat,
} from '../engine/gameState';
import { hexDistance, hexNeighbors, hexRange, hexToKey } from '../engine/hexMath';
import type {
  CreatureDefinition,
  ElementType,
  FactionId,
  MovementType,
  SpellDefinition,
  StructureType,
  TerrainType,
} from '../types/content';
import type {
  GameState,
  HexCoord,
  HexKey,
  PlayerId,
  PlayerState,
  TileState,
  UnitId,
  UnitInstance,
} from '../types/game';
import { normalizeAiDifficulty, type AiBehaviorConfig, type AiDifficulty } from './aiProfiles';

export interface StructureInfo {
  coord: HexCoord;
  type: StructureType;
  ownerId: PlayerId | null;
  manaPerTurn: number;
  canSummon: boolean;
  value: number;
}

export interface CombatEstimate {
  expectedDamage: number;
  counterDamage: number;
  defenderWillDie: boolean;
  attackerWillDie: boolean;
  elementalMultiplier: number;
}

export interface TacticalContext {
  state: GameState;
  playerId: PlayerId;
  player: PlayerState;
  turn: number;
  mana: number;
  manaIncome: number;
  manaUpkeep: number;
  netMana: number;
  armySize: number;
  armyCap: number;
  friendlyUnits: UnitInstance[];
  friendlySovereign: UnitInstance | null;
  visibleEnemies: UnitInstance[];
  enemySovereigns: UnitInstance[];
  primaryTargetCoord: HexCoord | null;
  capturableStructures: StructureInfo[];
  friendlyStructures: StructureInfo[];
  tileByKey: Map<HexKey, TileState>;
  unitByKey: Map<HexKey, UnitInstance>;
  threatMap: Map<HexKey, number>;
  sovereignThreatLevel: number;
  enemyElementCounts: Partial<Record<ElementType, number>>;
  enemyHasFlying: boolean;
  enemyHasRanged: boolean;
}

/* -------------------------------------------------------------------------- */
/* Safe Domain Readers                                                        */
/* -------------------------------------------------------------------------- */

export function asRecord(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === 'object' ? (value as Record<string, unknown>) : null;
}

export function readNum(obj: unknown, keys: readonly string[], fallback: number): number {
  const rec = asRecord(obj);
  if (!rec) return fallback;
  for (const key of keys) {
    const val = rec[key];
    if (typeof val === 'number' && Number.isFinite(val)) return val;
  }
  return fallback;
}

export function readStr(obj: unknown, keys: readonly string[], fallback: string): string {
  const rec = asRecord(obj);
  if (!rec) return fallback;
  for (const key of keys) {
    const val = rec[key];
    if (typeof val === 'string' && val.length > 0) return val;
  }
  return fallback;
}

export function readBool(obj: unknown, keys: readonly string[], fallback: boolean): boolean {
  const rec = asRecord(obj);
  if (!rec) return fallback;
  for (const key of keys) {
    const val = rec[key];
    if (typeof val === 'boolean') return val;
  }
  return fallback;
}

export function readCoord(obj: unknown): HexCoord | null {
  const rec = asRecord(obj);
  if (!rec) return null;
  if (typeof rec.q === 'number' && typeof rec.r === 'number') return { q: rec.q, r: rec.r };
  for (const k of ['coord', 'position', 'hex', 'target', 'targetCoord']) {
    const n = asRecord(rec[k]);
    if (n && typeof n.q === 'number' && typeof n.r === 'number') return { q: n.q, r: n.r };
  }
  return null;
}

export function getUnitId(unit: UnitInstance): UnitId {
  return readStr(unit, ['id', 'unitId'], '') as UnitId;
}

export function getUnitOwner(unit: UnitInstance): PlayerId {
  return readStr(unit, ['ownerId', 'playerId', 'owner'], '') as PlayerId;
}

export function getUnitCoord(unit: UnitInstance): HexCoord {
  return readCoord(unit) ?? { q: 0, r: 0 };
}

export function getUnitHp(unit: UnitInstance): number {
  return readNum(unit, ['hp', 'currentHp'], 0);
}

export function getUnitDef(unit: UnitInstance): CreatureDefinition | undefined {
  const id = readStr(unit, ['creatureId', 'definitionId', 'creatureDefId', 'defId', 'templateId'], '');
  return id ? getCreatureById(id) : undefined;
}

export function getUnitMaxHp(unit: UnitInstance): number {
  const def = getUnitDef(unit);
  const base = def ? readNum(def, ['maxHp', 'hp', 'baseHp'], 30) : 30;
  return Math.max(1, readNum(unit, ['maxHp', 'maximumHp'], base));
}

export function getUnitHpRatio(unit: UnitInstance): number {
  return Math.max(0, Math.min(1, getUnitHp(unit) / getUnitMaxHp(unit)));
}

export function isLivingUnit(unit: UnitInstance): boolean {
  return !readBool(unit, ['isDead', 'dead', 'defeated'], false) && getUnitHp(unit) > 0;
}

export function isSovereignUnit(unit: UnitInstance): boolean {
  if (readBool(unit, ['isSovereign', 'sovereign'], false)) return true;
  const def = getUnitDef(unit);
  return def ? readBool(def, ['isSovereign', 'sovereign'], false) : false;
}

export function getUnitElement(unit: UnitInstance): ElementType {
  const direct = readStr(unit, ['element'], '');
  if (direct) return direct as ElementType;
  const def = getUnitDef(unit);
  return (def ? readStr(def, ['element'], 'arcane') : 'arcane') as ElementType;
}

export function getUnitMovementType(unit: UnitInstance): MovementType {
  const direct = readStr(unit, ['movementType'], '');
  if (direct) return direct as MovementType;
  const def = getUnitDef(unit);
  return (def ? readStr(def, ['movementType'], 'ground') : 'ground') as MovementType;
}

export function getUnitAttackPower(unit: UnitInstance): number {
  const def = getUnitDef(unit);
  const base = def ? readNum(def, ['attack', 'attackPower', 'baseAttack', 'power'], 12) : 12;
  return Math.max(1, readNum(unit, ['attack', 'attackPower', 'power'], base));
}

export function getUnitDefensePower(unit: UnitInstance): number {
  const def = getUnitDef(unit);
  const base = def ? readNum(def, ['defense', 'armor', 'baseDefense'], 5) : 5;
  return Math.max(0, readNum(unit, ['defense', 'armor'], base));
}

export function getUnitMoveRange(unit: UnitInstance): number {
  const def = getUnitDef(unit);
  const base = def ? readNum(def, ['movement', 'moveRange', 'speed'], 3) : 3;
  return Math.max(1, readNum(unit, ['movement', 'moveRange', 'maxMovement'], base));
}

export function getUnitAttackRange(unit: UnitInstance): { min: number; max: number } {
  const def = getUnitDef(unit);
  const min = readNum(unit, ['minRange'], def ? readNum(def, ['minRange'], 1) : 1);
  const max = readNum(unit, ['maxRange', 'attackRange', 'range'], def ? readNum(def, ['maxRange', 'attackRange', 'range'], 1) : 1);
  return { min: Math.max(1, min), max: Math.max(1, max) };
}

function hasIncapacitatingStatus(unit: UnitInstance): boolean {
  const rec = asRecord(unit);
  const list = rec && Array.isArray(rec.statuses) ? rec.statuses : rec && Array.isArray(rec.statusEffects) ? rec.statusEffects : [];
  return list.some((s) => {
    const t = readStr(s, ['type', 'id', 'status'], '').toLowerCase();
    return t === 'stunned' || t === 'frozen' || t === 'paralyzed';
  });
}

export function canUnitMove(unit: UnitInstance): boolean {
  if (!isLivingUnit(unit) || hasIncapacitatingStatus(unit)) return false;
  if (readBool(unit, ['hasMoved', 'moved', 'hasActed', 'acted'], false)) return false;
  return readNum(unit, ['remainingMovement', 'movementLeft'], 1) > 0;
}

export function canUnitAct(unit: UnitInstance): boolean {
  if (!isLivingUnit(unit) || hasIncapacitatingStatus(unit)) return false;
  return !readBool(unit, ['hasActed', 'acted', 'hasAttacked'], false);
}

export function getPlayerMana(player: PlayerState): number {
  return readNum(player, ['mana', 'currentMana'], 0);
}

export function getPlayerFaction(player: PlayerState): FactionId {
  return readStr(player, ['factionId', 'faction'], 'ember_dominion') as FactionId;
}

export function getPlayerDifficulty(player: PlayerState): AiDifficulty {
  return normalizeAiDifficulty(readStr(player, ['aiDifficulty', 'difficulty', 'aiLevel'], 'normal'));
}

export function getTileCoord(tile: TileState): HexCoord {
  return readCoord(tile) ?? { q: 0, r: 0 };
}

export function getTileTerrainType(tile: TileState): TerrainType {
  return readStr(tile, ['terrain', 'terrainType'], 'grassland') as TerrainType;
}

export function getTileStructure(tile: TileState): StructureInfo | null {
  const rec = asRecord(tile);
  if (!rec) return null;
  const raw = rec.structure;
  let structType = '';
  let ownerId: PlayerId | null = null;
  if (typeof raw === 'string' && raw.length > 0) {
    structType = raw;
    const o = readStr(tile, ['structureOwnerId', 'ownerId', 'controllerId'], '');
    ownerId = o ? (o as PlayerId) : null;
  } else if (asRecord(raw)) {
    structType = readStr(raw, ['type', 'structureType', 'id'], '');
    const o = readStr(raw, ['ownerId', 'controllerId', 'playerId'], '');
    ownerId = o ? (o as PlayerId) : null;
  }
  if (!structType || structType === 'none') return null;
  const def = getStructureByType(structType as StructureType);
  const manaPerTurn = def ? readNum(def, ['manaPerTurn', 'manaIncome', 'manaBonus'], 5) : 5;
  const canSummon = def
    ? readBool(def, ['canSummon', 'allowsSummoning', 'isSummonPoint'], structType.toLowerCase().includes('citadel'))
    : structType.toLowerCase().includes('citadel');
  return { coord: getTileCoord(tile), type: structType as StructureType, ownerId, manaPerTurn, canSummon, value: manaPerTurn * 6 + (canSummon ? 45 : 15) };
}

export function getTerrainStats(terrain: TerrainType): { defenseBonus: number; attackBonus: number; hazardDamage: number } {
  const def = getTerrainById(terrain);
  const defenseBonus = def ? readNum(def, ['defenseBonus', 'defenseModifier', 'defense'], 0) : 0;
  const attackBonus = def ? readNum(def, ['attackBonus', 'attackModifier', 'attack'], 0) : 0;
  const rawHazard = def ? readNum(def, ['hazardDamage', 'turnDamage', 'damagePerTurn'], 0) : 0;
  return { defenseBonus, attackBonus, hazardDamage: rawHazard === 0 && terrain === 'lava' ? 10 : rawHazard };
}

export function getSummonableFactionCreatures(factionId: FactionId): CreatureDefinition[] {
  return CREATURE_LIST.filter((c) => {
    if (readStr(c, ['factionId', 'faction'], '') !== factionId) return false;
    if (readBool(c, ['isSovereign', 'sovereign', 'isEvolved', 'evolved'], false)) return false;
    if (readStr(c, ['evolvesFrom', 'previousFormId'], '').length > 0) return false;
    return readBool(c, ['summonable', 'canSummon'], true);
  });
}

export function getFriendlySummonCoords(ctx: TacticalContext): HexCoord[] {
  const anchors: HexCoord[] = [];
  if (ctx.friendlySovereign) anchors.push(getUnitCoord(ctx.friendlySovereign));
  for (const s of ctx.friendlyStructures) if (s.canSummon) anchors.push(s.coord);
  const seen = new Set<HexKey>();
  const coords: HexCoord[] = [];
  for (const anchor of anchors) {
    for (const n of hexNeighbors(anchor)) {
      const key = hexToKey(n);
      if (seen.has(key) || !ctx.tileByKey.has(key) || ctx.unitByKey.has(key)) continue;
      seen.add(key);
      coords.push(n);
    }
  }
  return coords;
}

function pw(profile: AiBehaviorConfig | undefined, keys: readonly string[], fallback: number): number {
  return readNum(profile, keys, fallback);
}

export function getUnitValue(unit: UnitInstance): number {
  if (isSovereignUnit(unit)) return 260;
  const def = getUnitDef(unit);
  const cost = def ? readNum(def, ['manaCost', 'summonCost', 'cost'], 30) : 30;
  const evolved = def && (readBool(def, ['isEvolved', 'evolved'], false) || readStr(def, ['evolvesFrom'], '').length > 0);
  return cost + getUnitAttackPower(unit) * 1.4 + getUnitMaxHp(unit) * 0.45 + (evolved ? 35 : 0);
}

/* -------------------------------------------------------------------------- */
/* Tactical Context Construction                                              */
/* -------------------------------------------------------------------------- */

export function buildTacticalContext(state: GameState, playerId: PlayerId, profile?: AiBehaviorConfig): TacticalContext {
  const player = getPlayer(state, playerId) ?? getPlayers(state)[0];
  const turn = readNum(state, ['turn', 'turnNumber', 'round'], 1);
  const tiles = getAllTiles(state);
  const allUnits = getAllUnits(state).filter(isLivingUnit);
  const tileByKey = new Map<HexKey, TileState>();
  const unitByKey = new Map<HexKey, UnitInstance>();
  const capturableStructures: StructureInfo[] = [];
  const friendlyStructures: StructureInfo[] = [];

  for (const tile of tiles) {
    tileByKey.set(hexToKey(getTileCoord(tile)), tile);
    const struct = getTileStructure(tile);
    if (struct) {
      if (struct.ownerId === playerId) friendlyStructures.push(struct);
      else capturableStructures.push(struct);
    }
  }
  for (const u of allUnits) unitByKey.set(hexToKey(getUnitCoord(u)), u);

  const friendlyUnits = getPlayerLivingUnits(state, playerId).filter(isLivingUnit);
  const friendlySovereign = friendlyUnits.find(isSovereignUnit) ?? null;
  const visibleEnemies = isFogOfWarEnabled(state)
    ? getVisibleEnemiesForPlayer(state, playerId).filter(isLivingUnit)
    : allUnits.filter((u) => getUnitOwner(u) !== playerId);
  const enemySovereigns = visibleEnemies.filter(isSovereignUnit);

  const econ = computeEconomyBreakdown(state, playerId);
  const mana = player ? getPlayerMana(player) : 0;
  const fallbackIncome = 10 + friendlyStructures.reduce((sum, s) => sum + s.manaPerTurn, 0);
  const manaIncome = readNum(econ, ['manaIncome', 'totalIncome', 'income', 'grossIncome'], fallbackIncome);
  const manaUpkeep = readNum(econ, ['manaUpkeep', 'totalUpkeep', 'upkeep'], Math.max(0, friendlyUnits.length - 1) * 3);
  const netMana = readNum(econ, ['netMana', 'netIncome', 'net'], manaIncome - manaUpkeep);
  const armySize = readNum(econ, ['armySize', 'unitCount', 'currentArmy'], friendlyUnits.length);
  const armyCap = readNum(econ, ['armyCap', 'maxArmySize', 'maxArmy'], 12);

  const threatMap = new Map<HexKey, number>();
  const enemyElementCounts: Partial<Record<ElementType, number>> = {};
  let enemyHasFlying = false;
  let enemyHasRanged = false;

  for (const enemy of visibleEnemies) {
    const el = getUnitElement(enemy);
    enemyElementCounts[el] = (enemyElementCounts[el] ?? 0) + 1;
    if (getUnitMovementType(enemy) === 'flying') enemyHasFlying = true;
    const range = getUnitAttackRange(enemy);
    if (range.max > 1) enemyHasRanged = true;
    const eCoord = getUnitCoord(enemy);
    const reach = Math.min(6, getUnitMoveRange(enemy) + range.max);
    const threatPower = getUnitAttackPower(enemy) * (0.45 + 0.55 * getUnitHpRatio(enemy));
    for (const h of hexRange(eCoord, reach)) {
      const key = hexToKey(h);
      if (!tileByKey.has(key)) continue;
      const dist = hexDistance(eCoord, h);
      const factor = dist <= range.max ? 1.0 : Math.max(0.3, 1 - (dist - range.max) * 0.16);
      threatMap.set(key, (threatMap.get(key) ?? 0) + threatPower * factor);
    }
  }

  let sovereignThreatLevel = 0;
  if (friendlySovereign) {
    const sCoord = getUnitCoord(friendlySovereign);
    const direct = threatMap.get(hexToKey(sCoord)) ?? 0;
    const adj = hexNeighbors(sCoord).reduce((acc, n) => acc + (threatMap.get(hexToKey(n)) ?? 0), 0) / 6;
    const hpUrgency = 1 + (1 - getUnitHpRatio(friendlySovereign)) * 1.4;
    sovereignThreatLevel = (direct + adj * 0.5) * hpUrgency * pw(profile, ['sovereignDefenseWeight', 'defenseWeight'], 1.0);
  }

  const origin = friendlySovereign ? getUnitCoord(friendlySovereign) : { q: 0, r: 0 };
  let primaryTargetCoord: HexCoord | null = null;
  if (enemySovereigns.length > 0) {
    let best = enemySovereigns[0];
    let bestRank = Number.POSITIVE_INFINITY;
    for (const es of enemySovereigns) {
      const rank = hexDistance(origin, getUnitCoord(es)) * 2 + getUnitHpRatio(es) * 8;
      if (rank < bestRank) {
        bestRank = rank;
        best = es;
      }
    }
    primaryTargetCoord = getUnitCoord(best);
  } else if (visibleEnemies.length > 0) {
    primaryTargetCoord = getUnitCoord(visibleEnemies.reduce((a, b) => (hexDistance(origin, getUnitCoord(a)) <= hexDistance(origin, getUnitCoord(b)) ? a : b)));
  } else if (capturableStructures.length > 0) {
    primaryTargetCoord = capturableStructures.reduce((a, b) => (hexDistance(origin, a.coord) <= hexDistance(origin, b.coord) ? a : b)).coord;
  }

  return {
    state, playerId, player, turn, mana, manaIncome, manaUpkeep, netMana, armySize, armyCap,
    friendlyUnits, friendlySovereign, visibleEnemies, enemySovereigns, primaryTargetCoord,
    capturableStructures, friendlyStructures, tileByKey, unitByKey, threatMap, sovereignThreatLevel,
    enemyElementCounts, enemyHasFlying, enemyHasRanged,
  };
}

/* -------------------------------------------------------------------------- */
/* Combat, Positioning, Retreat & Capture Evaluation                          */
/* -------------------------------------------------------------------------- */

export function estimateCombatExchange(
  state: GameState,
  attacker: UnitInstance,
  defender: UnitInstance,
  fromCoord?: HexCoord,
): CombatEstimate {
  const aCoord = fromCoord ?? getUnitCoord(attacker);
  const dCoord = getUnitCoord(defender);
  const elMult = getElementalMultiplier(getUnitElement(attacker), getUnitElement(defender));
  const samePos = aCoord.q === getUnitCoord(attacker).q && aCoord.r === getUnitCoord(attacker).r;

  if (samePos) {
    const pred = predictUnitCombat(state, getUnitId(attacker), getUnitId(defender));
    if (pred) {
      const expectedDamage = readNum(pred, ['expectedDamage', 'attackerDamage', 'damage', 'estimatedDamage'], 0);
      const counterDamage = readNum(pred, ['expectedCounterDamage', 'counterDamage', 'defenderDamage', 'retaliationDamage'], 0);
      return {
        expectedDamage,
        counterDamage,
        defenderWillDie: readBool(pred, ['defenderWillDie', 'isLethal', 'killsDefender'], expectedDamage >= getUnitHp(defender)),
        attackerWillDie: readBool(pred, ['attackerWillDie', 'killsAttacker'], counterDamage >= getUnitHp(attacker)),
        elementalMultiplier: readNum(pred, ['elementalMultiplier'], elMult),
      };
    }
  }

  const tiles = getAllTiles(state);
  const findTerrain = (c: HexCoord): TerrainType => {
    const t = tiles.find((tile) => { const tc = getTileCoord(tile); return tc.q === c.q && tc.r === c.r; });
    return t ? getTileTerrainType(t) : 'grassland';
  };
  const aTerr = getTerrainStats(findTerrain(aCoord));
  const dTerr = getTerrainStats(findTerrain(dCoord));
  const rawDmg = (getUnitAttackPower(attacker) + aTerr.attackBonus) * elMult - (getUnitDefensePower(defender) + dTerr.defenseBonus) * 0.55;
  const expectedDamage = Math.max(1, Math.round(rawDmg));
  const defenderWillDie = expectedDamage >= getUnitHp(defender);
  const dist = hexDistance(aCoord, dCoord);
  const dRange = getUnitAttackRange(defender);
  let counterDamage = 0;
  if (!defenderWillDie && dist >= dRange.min && dist <= dRange.max) {
    const cMult = getElementalMultiplier(getUnitElement(defender), getUnitElement(attacker));
    const rawCounter = ((getUnitAttackPower(defender) + dTerr.attackBonus) * cMult - (getUnitDefensePower(attacker) + aTerr.defenseBonus) * 0.55) * 0.75;
    counterDamage = Math.max(1, Math.round(rawCounter));
  }
  return { expectedDamage, counterDamage, defenderWillDie, attackerWillDie: counterDamage >= getUnitHp(attacker), elementalMultiplier: elMult };
}

export function evaluateAttackTarget(
  ctx: TacticalContext,
  attacker: UnitInstance,
  target: UnitInstance,
  fromCoord: HexCoord,
  profile?: AiBehaviorConfig,
): number {
  const est = estimateCombatExchange(ctx.state, attacker, target, fromCoord);
  const aggr = pw(profile, ['aggression', 'aggressionWeight', 'attackWeight'], 1.0);
  const focus = pw(profile, ['focusFireWeight', 'killBonusWeight'], 1.0);
  const risk = pw(profile, ['riskAversion', 'preservationWeight', 'sovereignDefenseWeight'], 1.0);
  const targetVal = getUnitValue(target);
  const attackerVal = getUnitValue(attacker);
  const targetMaxHp = getUnitMaxHp(target);
  const attackerMaxHp = getUnitMaxHp(attacker);

  let score = (est.expectedDamage / targetMaxHp) * targetVal * 1.15 * aggr;
  if (est.defenderWillDie) score += (isSovereignUnit(target) ? 2500 : targetVal * 0.95) * focus;
  score += (1 - getUnitHpRatio(target)) * 28 * focus;
  if (est.elementalMultiplier > 1.05) score += 18 * aggr;
  else if (est.elementalMultiplier < 0.95) score -= 12 * risk;
  if (isSovereignUnit(target)) score += 90 * aggr;
  if (ctx.friendlySovereign && hexDistance(getUnitCoord(target), getUnitCoord(ctx.friendlySovereign)) <= 2) {
    score += 45 * risk;
  }
  score -= (est.counterDamage / attackerMaxHp) * attackerVal * (isSovereignUnit(attacker) ? 1.8 : 0.85) * risk;
  if (est.attackerWillDie) score -= isSovereignUnit(attacker) ? 3000 : attackerVal * 1.25 * risk;
  return score;
}

export function evaluateRetreatNeed(ctx: TacticalContext, unit: UnitInstance, profile?: AiBehaviorConfig): boolean {
  const threshold = pw(profile, ['retreatThreshold', 'retreatHpThreshold'], isSovereignUnit(unit) ? 0.55 : 0.32);
  const hpRatio = getUnitHpRatio(unit);
  const threat = ctx.threatMap.get(hexToKey(getUnitCoord(unit))) ?? 0;
  if (isSovereignUnit(unit)) return hpRatio < threshold && threat > 0;
  return hpRatio <= threshold && threat >= getUnitHp(unit) * 0.65;
}

export function evaluateCaptureAction(ctx: TacticalContext, unit: UnitInstance, tile: TileState, profile?: AiBehaviorConfig): number {
  const struct = getTileStructure(tile);
  if (!struct || struct.ownerId === ctx.playerId) return -1000;
  const capW = pw(profile, ['captureWeight', 'structureCaptureWeight', 'capturePriority'], 1.0);
  const enemyBonus = struct.ownerId !== null ? 30 : 0;
  const sovereignPenalty = isSovereignUnit(unit) && (ctx.threatMap.get(hexToKey(struct.coord)) ?? 0) > getUnitHp(unit) * 0.5 ? -80 : 0;
  return (struct.value * 2.1 + enemyBonus) * capW + sovereignPenalty;
}

export function evaluateDefendAction(ctx: TacticalContext, unit: UnitInstance, profile?: AiBehaviorConfig): number {
  const coord = getUnitCoord(unit);
  const threat = ctx.threatMap.get(hexToKey(coord)) ?? 0;
  const tile = ctx.tileByKey.get(hexToKey(coord));
  const terr = tile ? getTerrainStats(getTileTerrainType(tile)) : { defenseBonus: 0, attackBonus: 0, hazardDamage: 0 };
  const hpRatio = getUnitHpRatio(unit);
  const defW = pw(profile, ['defenseWeight', 'sovereignDefenseWeight', 'terrainWeight'], 1.0);
  if (threat <= 0) return -5;
  let score = 6 + (1 - hpRatio) * 32 + terr.defenseBonus * 2.5;
  if (isSovereignUnit(unit)) score += 28;
  const struct = tile ? getTileStructure(tile) : null;
  if (struct && struct.ownerId === ctx.playerId) score += 18;
  return score * defW;
}

export function evaluateMoveDestination(
  ctx: TacticalContext,
  unit: UnitInstance,
  destCoord: HexCoord,
  profile?: AiBehaviorConfig,
): number {
  const key = hexToKey(destCoord);
  const tile = ctx.tileByKey.get(key);
  if (!tile) return -1000;
  const terrain = getTileTerrainType(tile);
  const tStats = getTerrainStats(terrain);
  const terrW = pw(profile, ['terrainWeight', 'positioningWeight'], 1.0);
  const capW = pw(profile, ['captureWeight', 'structureCaptureWeight'], 1.0);
  const aggr = pw(profile, ['aggression', 'aggressionWeight'], 1.0);
  const risk = pw(profile, ['riskAversion', 'sovereignDefenseWeight'], 1.0);
  const threat = ctx.threatMap.get(key) ?? 0;
  const isSov = isSovereignUnit(unit);
  const retreating = evaluateRetreatNeed(ctx, unit, profile);

  let score = (tStats.defenseBonus * 4.2 + tStats.attackBonus * 2.5) * terrW;
  if (tStats.hazardDamage > 0 && getUnitMovementType(unit) !== 'flying' && getUnitElement(unit) !== 'fire') {
    score -= tStats.hazardDamage * 4.5;
  }

  const struct = getTileStructure(tile);
  if (struct && struct.ownerId !== ctx.playerId) score += struct.value * 1.9 * capW;
  else if (struct && struct.ownerId === ctx.playerId && threat > 0) score += 18 * risk;

  if (retreating) {
    score -= threat * (isSov ? 4.2 : 2.6) * risk;
    if (ctx.friendlySovereign && !isSov) score -= hexDistance(destCoord, getUnitCoord(ctx.friendlySovereign)) * 4;
    for (const s of ctx.friendlyStructures) score += Math.max(0, 6 - hexDistance(destCoord, s.coord)) * 2.5;
    return score;
  }

  if (isSov) {
    score -= threat * 2.4 * risk;
    if (ctx.turn <= 4 && ctx.capturableStructures.length > 0) {
      const nearest = Math.min(...ctx.capturableStructures.map((s) => hexDistance(destCoord, s.coord)));
      score -= nearest * 5 * capW;
    }
  } else {
    score -= threat * 0.45 * risk;
    if (ctx.sovereignThreatLevel > 25 && ctx.friendlySovereign) {
      const dSov = hexDistance(destCoord, getUnitCoord(ctx.friendlySovereign));
      if (dSov <= 2) score += (3 - dSov) * 26 * risk;
    }
  }

  if (!isSov && ctx.capturableStructures.length > 0) {
    const bestCapDist = Math.min(...ctx.capturableStructures.map((s) => hexDistance(destCoord, s.coord)));
    score += Math.max(0, 10 - bestCapDist) * 3.8 * capW;
  }

  if (ctx.primaryTargetCoord) {
    const curDist = hexDistance(getUnitCoord(unit), ctx.primaryTargetCoord);
    const nextDist = hexDistance(destCoord, ctx.primaryTargetCoord);
    const range = getUnitAttackRange(unit);
    const idealDist = range.max > 1 ? range.max : 1;
    const progress = Math.abs(curDist - idealDist) - Math.abs(nextDist - idealDist);
    score += progress * (isSov ? 4 : 11) * aggr - Math.abs(nextDist - idealDist) * (isSov ? 1.2 : 3.2) * aggr;
  }
  return score;
}

/* -------------------------------------------------------------------------- */
/* Summoning, Spellcasting, Evolution & Board Evaluation                      */
/* -------------------------------------------------------------------------- */

export function evaluateSummonOption(
  ctx: TacticalContext,
  creature: CreatureDefinition,
  coord: HexCoord,
  profile?: AiBehaviorConfig,
): number {
  const cost = readNum(creature, ['manaCost', 'summonCost', 'cost'], 25);
  const upkeep = readNum(creature, ['upkeep', 'manaUpkeep', 'maintenanceCost'], 2);
  if (ctx.mana < cost || ctx.armySize >= ctx.armyCap) return -1000;

  const reserve = pw(profile, ['manaReserve', 'minManaReserve'], 15);
  const counterW = pw(profile, ['counterSummonWeight', 'counterWeight'], 1.0);
  const sumW = pw(profile, ['summonWeight', 'summoningWeight', 'economyWeight'], 1.0);
  const atk = readNum(creature, ['attack', 'attackPower', 'baseAttack'], 10);
  const hp = readNum(creature, ['maxHp', 'hp', 'baseHp'], 25);
  const range = readNum(creature, ['maxRange', 'attackRange', 'range'], 1);
  const moveType = readStr(creature, ['movementType'], 'ground') as MovementType;
  const el = readStr(creature, ['element'], 'arcane') as ElementType;

  let score = ((atk * 2.1 + hp * 0.7) / Math.max(10, cost)) * 28 * sumW;
  if (ctx.netMana - upkeep < -4 && ctx.mana - cost < reserve) score -= 45;
  if (ctx.mana - cost < reserve && ctx.sovereignThreatLevel < 20) score -= 18;
  if (ctx.friendlyUnits.length <= 2) score += 32;

  for (const [enemyEl, count] of Object.entries(ctx.enemyElementCounts)) {
    if (!count) continue;
    const mult = getElementalMultiplier(el, enemyEl as ElementType);
    if (mult > 1.05) score += count * 14 * counterW;
    else if (mult < 0.95) score -= count * 6 * counterW;
  }
  if (ctx.enemyHasFlying && (range > 1 || moveType === 'flying')) score += 18 * counterW;
  if (ctx.enemyHasRanged && (moveType === 'flying' || hp >= 36)) score += 14 * counterW;

  const tile = ctx.tileByKey.get(hexToKey(coord));
  if (tile) {
    const tStats = getTerrainStats(getTileTerrainType(tile));
    score += tStats.defenseBonus * 2.5;
    if (tStats.hazardDamage > 0 && moveType !== 'flying' && el !== 'fire') score -= 40;
  }
  if (ctx.friendlySovereign && ctx.sovereignThreatLevel > 20 && hexDistance(coord, getUnitCoord(ctx.friendlySovereign)) <= 1) {
    score += 36;
  }
  if (ctx.primaryTargetCoord) score += Math.max(0, 12 - hexDistance(coord, ctx.primaryTargetCoord)) * 2.2;
  return score;
}

export function evaluateSpellCast(
  ctx: TacticalContext,
  spell: SpellDefinition,
  targetCoord: HexCoord,
  profile?: AiBehaviorConfig,
): number {
  const cost = readNum(spell, ['manaCost', 'cost'], 20);
  if (ctx.mana < cost) return -1000;
  const spellW = pw(profile, ['spellWeight', 'spellUsageWeight', 'spellPriority'], 1.0);
  const radius = Math.max(0, readNum(spell, ['radius', 'aoeRadius', 'areaRadius'], 0));
  const damage = readNum(spell, ['damage', 'baseDamage', 'power'], 0);
  const heal = readNum(spell, ['heal', 'healAmount', 'healing'], 0);
  const spellEl = readStr(spell, ['element'], 'arcane') as ElementType;
  const category = readStr(spell, ['category', 'type', 'effectType', 'targetType'], '').toLowerCase();
  const affectedHexes = radius > 0 ? hexRange(targetCoord, radius) : [targetCoord];

  let value = 0;
  for (const h of affectedHexes) {
    const unit = ctx.unitByKey.get(hexToKey(h));
    if (!unit) continue;
    const friendly = getUnitOwner(unit) === ctx.playerId;
    if (damage > 0 || category.includes('damage') || category.includes('attack') || category.includes('debuff')) {
      const mult = getElementalMultiplier(spellEl, getUnitElement(unit));
      const effDmg = Math.max(damage, 12) * mult;
      if (!friendly) {
        const lethal = effDmg >= getUnitHp(unit);
        value += effDmg * 1.9 + (lethal ? (isSovereignUnit(unit) ? 2400 : getUnitValue(unit) * 0.9) : 0);
        if (isSovereignUnit(unit)) value += 55;
      } else if (radius > 0) {
        value -= effDmg * (isSovereignUnit(unit) ? 5.0 : 2.1);
      }
    }
    if (heal > 0 || category.includes('heal') || category.includes('buff') || category.includes('shield')) {
      if (friendly) {
        const missing = getUnitMaxHp(unit) - getUnitHp(unit);
        const effHeal = Math.min(missing, Math.max(heal, 10));
        value += effHeal * (isSovereignUnit(unit) ? 3.4 : 1.7) + (category.includes('buff') || category.includes('shield') ? 22 : 0);
      }
    }
  }
  if (value === 0 && (category.includes('summon') || category.includes('terrain') || category.includes('reveal'))) {
    value = 34;
  }
  const efficiency = value - cost * 0.85;
  return efficiency * spellW;
}

export function evaluateEvolveAction(ctx: TacticalContext, unit: UnitInstance, profile?: AiBehaviorConfig): number {
  const w = pw(profile, ['evolveWeight', 'evolutionPriority'], 1.0);
  const hpBonus = getUnitHpRatio(unit) < 0.65 ? 35 : 15;
  const threatBonus = (ctx.threatMap.get(hexToKey(getUnitCoord(unit))) ?? 0) > 0 ? 20 : 0;
  return (140 + hpBonus + threatBonus) * w;
}

export function evaluateBoardState(state: GameState, playerId: PlayerId, profile?: AiBehaviorConfig): number {
  const ctx = buildTacticalContext(state, playerId, profile);
  if (!ctx.friendlySovereign) return -100000;
  const allEnemies = getAllUnits(state).filter((u) => isLivingUnit(u) && getUnitOwner(u) !== playerId);
  if (!allEnemies.some(isSovereignUnit)) return 100000;

  let score = ctx.mana * 0.9 + ctx.manaIncome * 4.5 + ctx.netMana * 3.0;
  score += ctx.friendlyStructures.reduce((sum, s) => sum + s.value * 1.4, 0);
  for (const u of ctx.friendlyUnits) {
    score += getUnitValue(u) * (0.4 + 0.6 * getUnitHpRatio(u));
    const tile = ctx.tileByKey.get(hexToKey(getUnitCoord(u)));
    if (tile) score += getTerrainStats(getTileTerrainType(tile)).defenseBonus * 2;
  }
  for (const e of ctx.visibleEnemies) {
    score -= getUnitValue(e) * (0.4 + 0.6 * getUnitHpRatio(e));
  }
  score -= ctx.sovereignThreatLevel * 2.2;
  return score;
}

