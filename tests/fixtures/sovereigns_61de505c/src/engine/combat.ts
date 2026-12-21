import { SeededRng, createRng } from '../core/rng';
import { CREATURES } from '../data/creatures';
import { TERRAINS } from '../data/terrains';
import { hexDistance } from './hexMath';
import {
  ELEMENTAL_ADVANTAGE_MULTIPLIER,
  ELEMENTAL_MATRIX,
  ELEMENTAL_RESISTANCE_MULTIPLIER,
  GAME_CONSTANTS,
} from '../types/content';
import type {
  AttackType,
  CreatureDefinition,
  ElementType,
  StatusEffectType,
  TerrainDefinition,
  TerrainType,
} from '../types/content';
import { hexToKey } from '../types/game';
import type {
  CombatPrediction,
  CombatResult,
  GameEvent,
  GameState,
  HexCoord,
  PlayerId,
  PlayerState,
  StatusEffectInstance,
  TileState,
  UnitId,
  UnitInstance,
} from '../types/game';

export { hexDistance };

export type CreatureLookup =
  | Readonly<Record<string, CreatureDefinition>>
  | ((id: string) => CreatureDefinition | undefined);

export type TerrainLookup =
  | Readonly<Record<string, TerrainDefinition>>
  | ((terrain: TerrainType) => TerrainDefinition | undefined);

export interface CombatCatalog {
  creatures?: CreatureLookup;
  terrains?: TerrainLookup;
}

export interface CombatContext {
  attacker: UnitInstance;
  defender: UnitInstance;
  attackerTile?: TileState | null;
  defenderTile?: TileState | null;
  attackerDef?: CreatureDefinition;
  defenderDef?: CreatureDefinition;
  attackerTerrain?: TerrainDefinition;
  defenderTerrain?: TerrainDefinition;
  catalog?: CombatCatalog;
  state?: GameState;
}

export interface EffectiveCombatStats {
  attack: number;
  defense: number;
  critChance: number;
  minRange: number;
  maxRange: number;
  attackType: AttackType;
  element: ElementType;
  terrainAttackBonus: number;
  terrainDefenseBonus: number;
  isDefending: boolean;
  isStunned: boolean;
  isRooted: boolean;
  shieldAmount: number;
  damageDealtMultiplier: number;
  damageTakenMultiplier: number;
  abilities: Set<string>;
}

export interface DamageApplicationResult {
  unitId: UnitId;
  rawDamage: number;
  actualDamage: number;
  absorbedByShield: number;
  previousHp: number;
  newHp: number;
  defeated: boolean;
}

export interface StatusTickResult {
  unitId: UnitId;
  damageTaken: number;
  healingDone: number;
  expiredStatuses: StatusEffectType[];
  unitDefeated: boolean;
  stunned: boolean;
  rooted: boolean;
  events: GameEvent[];
}

export interface HealResult {
  targetId: UnitId;
  amountRequested: number;
  amountHealed: number;
  previousHp: number;
  newHp: number;
  maxHp: number;
  events: GameEvent[];
}

export interface DefendResult {
  unitId: UnitId;
  defenseBonus: number;
  alreadyDefending: boolean;
  events: GameEvent[];
}

export interface CombatXpAward {
  xpGained: number;
  leveledUp: boolean;
  previousLevel: number;
  newLevel: number;
  canEvolve: boolean;
  events: GameEvent[];
}

interface StrikeEstimate {
  scaledBase: number;
  baseMin: number;
  baseMax: number;
  critMax: number;
  minDamage: number;
  maxDamage: number;
  expectedDamage: number;
  critChance: number;
  critDamage: number;
  elementalMultiplier: number;
  killChance: number;
  modifiers: string[];
}

const NEGATIVE_STATUS_KEYS = new Set<string>([
  'burn', 'burning', 'ignite', 'poison', 'poisoned', 'venom',
  'stun', 'stunned', 'freeze', 'frozen', 'root', 'rooted', 'snare',
  'slow', 'slowed', 'weaken', 'weakened', 'curse', 'cursed',
  'vulnerable', 'sunder', 'chill',
]);

const SHIELD_STATUS_KEYS = new Set<string>(['shield', 'ward', 'aegis', 'fortify']);

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' ? (value as Record<string, unknown>) : {};
}

function readNum(target: unknown, keys: readonly string[], fallback: number): number {
  const rec = asRecord(target);
  for (const key of keys) {
    const val = rec[key];
    if (typeof val === 'number' && Number.isFinite(val)) return val;
  }
  return fallback;
}

function readStr(target: unknown, keys: readonly string[], fallback: string): string {
  const rec = asRecord(target);
  for (const key of keys) {
    const val = rec[key];
    if (typeof val === 'string' && val.length > 0) return val;
  }
  return fallback;
}

function readBool(target: unknown, keys: readonly string[], fallback: boolean): boolean {
  const rec = asRecord(target);
  for (const key of keys) {
    const val = rec[key];
    if (typeof val === 'boolean') return val;
  }
  return fallback;
}

function readConst(keys: readonly string[], fallback: number): number {
  return readNum(GAME_CONSTANTS, keys, fallback);
}

function readCreatureStat(def: CreatureDefinition | undefined, keys: readonly string[], fallback: number): number {
  if (!def) return fallback;
  const rec = asRecord(def);
  const fromStats = readNum(rec.stats, keys, Number.NaN);
  if (Number.isFinite(fromStats)) return fromStats;
  return readNum(rec, keys, fallback);
}

function getUnitId(unit: UnitInstance): UnitId {
  return readStr(unit, ['id', 'unitId'], '') as UnitId;
}

function getUnitOwnerId(unit: UnitInstance): PlayerId {
  return readStr(unit, ['ownerId', 'playerId', 'factionOwnerId'], '') as PlayerId;
}

function getUnitDefId(unit: UnitInstance): string {
  return readStr(unit, ['creatureId', 'definitionId', 'defId', 'templateId'], '');
}

function getUnitCoord(unit: UnitInstance): HexCoord {
  const rec = asRecord(unit);
  const nested = asRecord(rec.coord ?? rec.position ?? rec.hex);
  if (typeof nested.q === 'number' && typeof nested.r === 'number') {
    return { q: nested.q, r: nested.r };
  }
  return { q: readNum(rec, ['q'], 0), r: readNum(rec, ['r'], 0) };
}

function getUnitHp(unit: UnitInstance): number {
  return Math.max(0, readNum(unit, ['hp', 'currentHp'], 0));
}

function getUnitMaxHp(unit: UnitInstance, def?: CreatureDefinition): number {
  return Math.max(1, readNum(unit, ['maxHp'], readCreatureStat(def, ['maxHp', 'hp'], 20)));
}

function setUnitHp(unit: UnitInstance, hp: number): void {
  const rec = asRecord(unit);
  const clamped = Math.max(0, Math.round(hp));
  if ('currentHp' in rec) rec.currentHp = clamped;
  if ('hp' in rec || !('currentHp' in rec)) rec.hp = clamped;
}

function isUnitSovereign(unit: UnitInstance, def?: CreatureDefinition): boolean {
  return readBool(unit, ['isSovereign'], readBool(def, ['isSovereign'], false));
}

function getUnitStatuses(unit: UnitInstance): StatusEffectInstance[] {
  const rec = asRecord(unit);
  const list = rec.statuses ?? rec.statusEffects;
  return Array.isArray(list) ? (list as StatusEffectInstance[]) : [];
}

function ensureUnitStatuses(unit: UnitInstance): StatusEffectInstance[] {
  const rec = asRecord(unit);
  if (Array.isArray(rec.statuses)) return rec.statuses as StatusEffectInstance[];
  if (Array.isArray(rec.statusEffects)) return rec.statusEffects as StatusEffectInstance[];
  const list: StatusEffectInstance[] = [];
  rec.statuses = list;
  return list;
}

function getTileAtCoord(state: GameState | undefined, coord: HexCoord): TileState | undefined {
  if (!state) return undefined;
  const rec = asRecord(state);
  const tiles = rec.tiles ?? asRecord(rec.map).tiles;
  const key = hexToKey(coord);
  if (tiles instanceof Map) return tiles.get(key) as TileState | undefined;
  if (Array.isArray(tiles)) {
    return (tiles as TileState[]).find((tile) => {
      const t = asRecord(tile);
      const c = asRecord(t.coord ?? t.position);
      const q = typeof c.q === 'number' ? c.q : t.q;
      const r = typeof c.r === 'number' ? c.r : t.r;
      return q === coord.q && r === coord.r;
    });
  }
  const mapRec = asRecord(tiles);
  return (mapRec[key] ?? mapRec[`${coord.q},${coord.r}`]) as TileState | undefined;
}

function setTileUnitId(tile: TileState | null | undefined, unitId: UnitId | null): void {
  if (!tile) return;
  const rec = asRecord(tile);
  if ('occupantUnitId' in rec) rec.occupantUnitId = unitId;
  if ('unitId' in rec || !('occupantUnitId' in rec)) rec.unitId = unitId;
}

function getPlayerById(state: GameState | undefined, playerId: PlayerId): PlayerState | undefined {
  if (!state || !playerId) return undefined;
  const players = asRecord(state).players;
  if (Array.isArray(players)) {
    return (players as PlayerState[]).find((p) => readStr(p, ['id', 'playerId'], '') === playerId);
  }
  return asRecord(players)[playerId] as PlayerState | undefined;
}

function makeEvent(type: string, state: GameState | undefined, payload: Record<string, unknown>): GameEvent {
  const turn = readNum(state, ['turn', 'turnNumber'], 1);
  return { type, turn, ...payload } as unknown as GameEvent;
}

export function resolveCreatureDef(
  lookup: CreatureLookup | undefined,
  creatureId: string,
): CreatureDefinition | undefined {
  if (!creatureId) return undefined;
  if (lookup) {
    const found = typeof lookup === 'function' ? lookup(creatureId) : lookup[creatureId];
    if (found) return found;
  }
  return (CREATURES as unknown as Record<string, CreatureDefinition | undefined>)[creatureId];
}

export function resolveTerrainDef(
  lookup: TerrainLookup | undefined,
  terrain: TerrainType | undefined,
): TerrainDefinition | undefined {
  if (!terrain) return undefined;
  if (lookup) {
    const found = typeof lookup === 'function' ? lookup(terrain) : lookup[terrain];
    if (found) return found;
  }
  return (TERRAINS as unknown as Record<string, TerrainDefinition | undefined>)[terrain];
}

export function isNegativeStatus(status: string): boolean {
  return NEGATIVE_STATUS_KEYS.has(status.toLowerCase());
}

export function getElementalMultiplier(attackerElement: ElementType, defenderElement: ElementType): number {
  const matrix = ELEMENTAL_MATRIX as unknown as Record<string, unknown>;
  const row = matrix?.[attackerElement];
  if (row && typeof row === 'object') {
    if (Array.isArray(row)) {
      if (row.includes(defenderElement)) return ELEMENTAL_ADVANTAGE_MULTIPLIER;
      const reverse = matrix?.[defenderElement];
      if (Array.isArray(reverse) && reverse.includes(attackerElement)) return ELEMENTAL_RESISTANCE_MULTIPLIER;
      return 1.0;
    }
    const rec = row as Record<string, unknown>;
    const direct = rec[defenderElement];
    if (typeof direct === 'number' && Number.isFinite(direct)) return direct;
    if (Array.isArray(rec.strongAgainst) && rec.strongAgainst.includes(defenderElement)) {
      return ELEMENTAL_ADVANTAGE_MULTIPLIER;
    }
    if (Array.isArray(rec.weakAgainst) && rec.weakAgainst.includes(defenderElement)) {
      return ELEMENTAL_RESISTANCE_MULTIPLIER;
    }
  }
  return 1.0;
}

function extractUnitAbilities(unit: UnitInstance, def?: CreatureDefinition): Set<string> {
  const result = new Set<string>();
  const addFrom = (raw: unknown): void => {
    if (!Array.isArray(raw)) return;
    for (const item of raw) {
      if (typeof item === 'string') result.add(item.toLowerCase());
      else if (item && typeof item === 'object') {
        const id = readStr(item, ['id', 'name'], '').toLowerCase();
        if (id) result.add(id);
      }
    }
  };
  addFrom(asRecord(def).abilities);
  addFrom(asRecord(unit).abilities);
  return result;
}

function getStatusName(status: StatusEffectInstance): string {
  return readStr(status, ['type', 'kind', 'id', 'status'], '').toLowerCase();
}

export function getEffectiveUnitStats(
  unit: UnitInstance,
  def?: CreatureDefinition,
  terrain?: TerrainDefinition,
): EffectiveCombatStats {
  const baseAttack = readNum(unit, ['attack', 'baseAttack'], readCreatureStat(def, ['attack'], 10));
  const baseDefense = readNum(unit, ['defense', 'baseDefense'], readCreatureStat(def, ['defense'], 4));
  const baseCrit = readNum(
    unit,
    ['critChance', 'criticalChance'],
    readCreatureStat(def, ['critChance', 'criticalChance'], readConst(['BASE_CRIT_CHANCE'], 0.1)),
  );
  const maxRange = Math.max(1, readNum(unit, ['range', 'attackRange'], readCreatureStat(def, ['range', 'attackRange'], 1)));
  const minRange = Math.max(1, readNum(unit, ['minRange'], readCreatureStat(def, ['minRange'], 1)));
  const attackType = readStr(
    unit,
    ['attackType'],
    readStr(def, ['attackType'], maxRange > 1 ? 'ranged' : 'melee'),
  ) as AttackType;
  const element = readStr(unit, ['element', 'elementType'], readStr(def, ['element', 'elementType'], 'neutral')) as ElementType;

  const terrainDefenseBonus = readNum(terrain, ['defenseBonus', 'defenseModifier', 'defBonus'], 0);
  const terrainAttackBonus =
    attackType === 'magic'
      ? readNum(terrain, ['magicBonus', 'magicAttackBonus', 'attackBonus', 'attackModifier'], 0)
      : readNum(terrain, ['attackBonus', 'attackModifier'], 0);

  const isDefending = readBool(unit, ['isDefending', 'defending'], false);
  const defendFlatBonus = isDefending ? readConst(['DEFENSIVE_STANCE_DEFENSE_BONUS'], 3) : 0;

  let attackMod = terrainAttackBonus;
  let defenseMod = terrainDefenseBonus + defendFlatBonus;
  let critMod = 0;
  let damageDealtMultiplier = 1.0;
  let damageTakenMultiplier = isDefending ? 0.78 : 1.0;
  let isStunned = false;
  let isRooted = false;
  let shieldAmount = 0;

  for (const status of getUnitStatuses(unit)) {
    const name = getStatusName(status);
    const potency = readNum(status, ['potency', 'value', 'magnitude', 'power'], 2);
    if (name === 'stun' || name === 'stunned' || name === 'freeze' || name === 'frozen') isStunned = true;
    else if (name === 'root' || name === 'rooted' || name === 'snare') isRooted = true;
    else if (name === 'empower' || name === 'empowered' || name === 'bless' || name === 'fury' || name === 'might') {
      damageDealtMultiplier *= 1.2;
      attackMod += Math.max(1, Math.round(potency * 0.5));
    } else if (name === 'weaken' || name === 'weakened' || name === 'curse' || name === 'cursed') {
      damageDealtMultiplier *= 0.8;
    } else if (name === 'vulnerable' || name === 'sunder' || name === 'exposed') {
      damageTakenMultiplier *= 1.2;
      defenseMod -= Math.max(1, Math.round(potency * 0.5));
    } else if (SHIELD_STATUS_KEYS.has(name)) {
      shieldAmount += Math.max(0, potency);
      defenseMod += 1;
    } else if (name === 'haste' || name === 'focus' || name === 'inspired') {
      critMod += 0.08;
    }
  }

  const abilities = extractUnitAbilities(unit, def);
  if (abilities.has('arcane_focus') || abilities.has('keen_eye') || abilities.has('precision')) critMod += 0.1;
  if (abilities.has('berserk') && getUnitHp(unit) <= getUnitMaxHp(unit, def) * 0.5) damageDealtMultiplier *= 1.2;

  return {
    attack: Math.max(1, baseAttack + attackMod),
    defense: Math.max(0, baseDefense + defenseMod),
    critChance: Math.max(0, Math.min(0.75, baseCrit + critMod)),
    minRange,
    maxRange,
    attackType,
    element,
    terrainAttackBonus,
    terrainDefenseBonus,
    isDefending,
    isStunned,
    isRooted,
    shieldAmount,
    damageDealtMultiplier,
    damageTakenMultiplier,
    abilities,
  };
}

export function canAttackTarget(
  attacker: UnitInstance,
  defender: UnitInstance,
  attackerDef?: CreatureDefinition,
  state?: GameState,
): { canAttack: boolean; reason?: string; distance: number } {
  const distance = hexDistance(getUnitCoord(attacker), getUnitCoord(defender));
  if (getUnitHp(attacker) <= 0) return { canAttack: false, reason: 'Attacker is defeated.', distance };
  if (getUnitHp(defender) <= 0) return { canAttack: false, reason: 'Target is already defeated.', distance };
  if (getUnitOwnerId(attacker) === getUnitOwnerId(defender)) {
    return { canAttack: false, reason: 'Cannot attack an allied unit.', distance };
  }
  if (readBool(attacker, ['hasAttacked', 'hasActed'], false)) {
    return { canAttack: false, reason: 'Unit has already acted this turn.', distance };
  }
  const stats = getEffectiveUnitStats(attacker, attackerDef);
  if (stats.isStunned) return { canAttack: false, reason: 'Unit is stunned and cannot attack.', distance };
  if (distance < stats.minRange || distance > stats.maxRange) {
    return {
      canAttack: false,
      reason: `Target distance ${distance} is outside attack range (${stats.minRange}-${stats.maxRange}).`,
      distance,
    };
  }
  if (state && !getTileAtCoord(state, getUnitCoord(defender))) {
    return { canAttack: false, reason: 'Target tile does not exist.', distance };
  }
  return { canAttack: true, distance };
}

export function canDefenderCounterattack(
  attacker: UnitInstance,
  defender: UnitInstance,
  distance: number,
  attackerDef?: CreatureDefinition,
  defenderDef?: CreatureDefinition,
  defenderSurvives = true,
): boolean {
  if (!defenderSurvives || getUnitHp(defender) <= 0) return false;
  const attackerStats = getEffectiveUnitStats(attacker, attackerDef);
  if (attackerStats.abilities.has('no_counter') || attackerStats.abilities.has('ambush') || attackerStats.abilities.has('unstoppable')) {
    return false;
  }
  const defenderStats = getEffectiveUnitStats(defender, defenderDef);
  if (defenderStats.isStunned) return false;
  return distance >= defenderStats.minRange && distance <= defenderStats.maxRange;
}

function computeStrikeEstimate(
  attackerStats: EffectiveCombatStats,
  defenderStats: EffectiveCombatStats,
  defenderCurrentHp: number,
  isCounterattack: boolean,
): StrikeEstimate {
  const modifiers: string[] = [];
  const elementalMultiplier = getElementalMultiplier(attackerStats.element, defenderStats.element);
  if (elementalMultiplier > 1.01) modifiers.push('Elemental Advantage');
  else if (elementalMultiplier < 0.99) modifiers.push('Elemental Resistance');

  const counterMultiplier = isCounterattack ? readConst(['COUNTERATTACK_MULTIPLIER', 'COUNTER_DAMAGE_MULTIPLIER'], 0.75) : 1.0;
  if (isCounterattack) modifiers.push('Counterattack Penalty');
  if (defenderStats.terrainDefenseBonus !== 0) modifiers.push(`Terrain Defense (${defenderStats.terrainDefenseBonus > 0 ? '+' : ''}${defenderStats.terrainDefenseBonus})`);
  if (attackerStats.terrainAttackBonus !== 0) modifiers.push(`Terrain Attack (${attackerStats.terrainAttackBonus > 0 ? '+' : ''}${attackerStats.terrainAttackBonus})`);
  if (defenderStats.isDefending) modifiers.push('Defensive Stance');
  if (defenderStats.shieldAmount > 0) modifiers.push(`Shield (${defenderStats.shieldAmount})`);

  const hasPierce = attackerStats.abilities.has('armor_pierce') || attackerStats.abilities.has('pierce');
  const defenseFactor = attackerStats.attackType === 'magic' ? 0.45 : 0.6;
  if (attackerStats.attackType === 'magic') modifiers.push('Magic Armor Bypass');
  if (hasPierce) modifiers.push('Armor Pierce');

  const effectiveDefense = Math.max(0, defenderStats.defense * (hasPierce ? 0.65 : 1.0));
  const rawBase = Math.max(2, attackerStats.attack - effectiveDefense * defenseFactor);
  const scaledBase = rawBase * elementalMultiplier * counterMultiplier * attackerStats.damageDealtMultiplier * defenderStats.damageTakenMultiplier;
  const baseMin = Math.max(1, Math.floor(scaledBase * 0.9));
  const baseMax = Math.max(baseMin, Math.ceil(scaledBase * 1.1));
  const critMultiplier = readConst(['CRIT_MULTIPLIER', 'CRITICAL_MULTIPLIER'], 1.5);
  const critMax = Math.max(baseMax, Math.round(baseMax * critMultiplier));

  const shield = defenderStats.shieldAmount;
  const minDamage = shield > 0 ? Math.max(0, baseMin - shield) : baseMin;
  const maxDamage = shield > 0 ? Math.max(0, baseMax - shield) : baseMax;
  const critMin = shield > 0 ? Math.max(0, Math.round(baseMin * critMultiplier) - shield) : Math.round(baseMin * critMultiplier);
  const critDamage = shield > 0 ? Math.max(0, critMax - shield) : critMax;

  const avgNormal = (minDamage + maxDamage) / 2;
  const avgCrit = (critMin + critDamage) / 2;
  const expectedDamage = Math.round((avgNormal * (1 - attackerStats.critChance) + avgCrit * attackerStats.critChance) * 10) / 10;

  const rangeKillProb = (lo: number, hi: number): number => {
    if (lo >= defenderCurrentHp) return 1;
    if (hi < defenderCurrentHp) return 0;
    return (hi - defenderCurrentHp + 1) / (hi - lo + 1);
  };
  const killChance = Math.round(
    (rangeKillProb(minDamage, maxDamage) * (1 - attackerStats.critChance) + rangeKillProb(critMin, critDamage) * attackerStats.critChance) * 1000,
  ) / 1000;

  return {
    scaledBase, baseMin, baseMax, critMax,
    minDamage, maxDamage, expectedDamage,
    critChance: attackerStats.critChance,
    critDamage, elementalMultiplier, killChance, modifiers,
  };
}

function resolveParticipants(ctx: CombatContext) {
  const attackerDef = ctx.attackerDef ?? resolveCreatureDef(ctx.catalog?.creatures, getUnitDefId(ctx.attacker));
  const defenderDef = ctx.defenderDef ?? resolveCreatureDef(ctx.catalog?.creatures, getUnitDefId(ctx.defender));
  const attackerTile = ctx.attackerTile ?? getTileAtCoord(ctx.state, getUnitCoord(ctx.attacker));
  const defenderTile = ctx.defenderTile ?? getTileAtCoord(ctx.state, getUnitCoord(ctx.defender));
  const attackerTerrain = ctx.attackerTerrain ?? resolveTerrainDef(ctx.catalog?.terrains, readStr(attackerTile, ['terrain', 'terrainType'], '') as TerrainType);
  const defenderTerrain = ctx.defenderTerrain ?? resolveTerrainDef(ctx.catalog?.terrains, readStr(defenderTile, ['terrain', 'terrainType'], '') as TerrainType);
  return { attackerDef, defenderDef, attackerTile, defenderTile, attackerTerrain, defenderTerrain };
}

export function predictCombat(ctx: CombatContext): CombatPrediction {
  const { attackerDef, defenderDef, attackerTerrain, defenderTerrain } = resolveParticipants(ctx);
  const check = canAttackTarget(ctx.attacker, ctx.defender, attackerDef, ctx.state);
  const attackerStats = getEffectiveUnitStats(ctx.attacker, attackerDef, attackerTerrain);
  const defenderStats = getEffectiveUnitStats(ctx.defender, defenderDef, defenderTerrain);
  const defenderHp = getUnitHp(ctx.defender);
  const attackerHp = getUnitHp(ctx.attacker);

  const attackEst = computeStrikeEstimate(attackerStats, defenderStats, defenderHp, false);
  const canCounter = canDefenderCounterattack(
    ctx.attacker, ctx.defender, check.distance, attackerDef, defenderDef, attackEst.minDamage < defenderHp,
  );
  const counterEst = canCounter ? computeStrikeEstimate(defenderStats, attackerStats, attackerHp, true) : null;
  const defenderKillChance = counterEst
    ? Math.round(counterEst.killChance * (1 - attackEst.killChance) * 1000) / 1000
    : 0;

  return {
    attackerId: getUnitId(ctx.attacker),
    defenderId: getUnitId(ctx.defender),
    canAttack: check.canAttack,
    distance: check.distance,
    attackerDamageMin: attackEst.minDamage,
    attackerDamageMax: attackEst.maxDamage,
    attackerExpectedDamage: attackEst.expectedDamage,
    attackerCritChance: attackEst.critChance,
    attackerKillChance: attackEst.killChance,
    canCounterattack: canCounter,
    defenderDamageMin: counterEst?.minDamage ?? 0,
    defenderDamageMax: counterEst?.maxDamage ?? 0,
    defenderExpectedDamage: counterEst?.expectedDamage ?? 0,
    counterDamageMin: counterEst?.minDamage ?? 0,
    counterDamageMax: counterEst?.maxDamage ?? 0,
    counterExpectedDamage: counterEst?.expectedDamage ?? 0,
    defenderCritChance: counterEst?.critChance ?? 0,
    defenderKillChance,
    elementalMultiplier: attackEst.elementalMultiplier,
    terrainDefenseBonus: defenderStats.terrainDefenseBonus,
    terrainAttackBonus: attackerStats.terrainAttackBonus,
    modifiers: attackEst.modifiers,
  } as unknown as CombatPrediction;
}

export function applyStatusEffect(
  unit: UnitInstance,
  statusType: StatusEffectType,
  duration: number,
  potency = 2,
  sourceUnitId?: UnitId,
): StatusEffectInstance {
  const list = ensureUnitStatuses(unit);
  const normalized = String(statusType).toLowerCase();
  const existing = list.find((s) => getStatusName(s) === normalized);
  const turns = Math.max(1, Math.round(duration));
  if (existing) {
    const rec = asRecord(existing);
    const nextTurns = Math.max(readNum(rec, ['remainingTurns', 'duration'], 0), turns);
    const nextPotency = Math.max(readNum(rec, ['potency', 'value', 'magnitude'], 0), potency);
    rec.duration = nextTurns;
    rec.remainingTurns = nextTurns;
    rec.potency = nextPotency;
    rec.value = nextPotency;
    if (sourceUnitId) rec.sourceUnitId = sourceUnitId;
    return existing;
  }
  const created = {
    type: statusType,
    duration: turns,
    remainingTurns: turns,
    potency,
    value: potency,
    sourceUnitId,
  } as unknown as StatusEffectInstance;
  list.push(created);
  return created;
}

export function removeStatusEffect(unit: UnitInstance, statusType: StatusEffectType): boolean {
  const list = ensureUnitStatuses(unit);
  const normalized = String(statusType).toLowerCase();
  const idx = list.findIndex((s) => getStatusName(s) === normalized);
  if (idx < 0) return false;
  list.splice(idx, 1);
  return true;
}

export function cleanseNegativeStatuses(unit: UnitInstance, maxCount = Number.POSITIVE_INFINITY): StatusEffectType[] {
  const list = ensureUnitStatuses(unit);
  const removed: StatusEffectType[] = [];
  for (let i = list.length - 1; i >= 0 && removed.length < maxCount; i--) {
    const name = getStatusName(list[i]);
    if (isNegativeStatus(name)) {
      removed.push(readStr(list[i], ['type', 'kind', 'id'], name) as StatusEffectType);
      list.splice(i, 1);
    }
  }
  return removed;
}

export function applyDamageToUnit(
  unit: UnitInstance,
  rawDamage: number,
  state?: GameState,
  _def?: CreatureDefinition,
  options?: { ignoreShield?: boolean },
): DamageApplicationResult {
  const unitId = getUnitId(unit);
  const previousHp = getUnitHp(unit);
  let remaining = Math.max(0, Math.round(rawDamage));
  let absorbedByShield = 0;

  if (!options?.ignoreShield && remaining > 0) {
    const statuses = ensureUnitStatuses(unit);
    for (let i = statuses.length - 1; i >= 0 && remaining > 0; i--) {
      if (!SHIELD_STATUS_KEYS.has(getStatusName(statuses[i]))) continue;
      const rec = asRecord(statuses[i]);
      const pool = Math.max(0, readNum(rec, ['potency', 'value', 'magnitude'], 0));
      const absorbed = Math.min(pool, remaining);
      absorbedByShield += absorbed;
      remaining -= absorbed;
      const left = pool - absorbed;
      if (left <= 0) statuses.splice(i, 1);
      else {
        rec.potency = left;
        rec.value = left;
      }
    }
  }

  const newHp = Math.max(0, previousHp - remaining);
  setUnitHp(unit, newHp);
  const defeated = previousHp > 0 && newHp <= 0;
  if (defeated) {
    const tile = getTileAtCoord(state, getUnitCoord(unit));
    if (tile && readStr(tile, ['occupantUnitId', 'unitId'], '') === unitId) setTileUnitId(tile, null);
  }
  return { unitId, rawDamage, actualDamage: previousHp - newHp, absorbedByShield, previousHp, newHp, defeated };
}

export function applyHealing(unit: UnitInstance, amount: number, state?: GameState, def?: CreatureDefinition): HealResult {
  const targetId = getUnitId(unit);
  const previousHp = getUnitHp(unit);
  const maxHp = getUnitMaxHp(unit, def);
  const requested = Math.max(0, Math.round(amount));
  if (previousHp <= 0 || requested <= 0) {
    return { targetId, amountRequested: requested, amountHealed: 0, previousHp, newHp: previousHp, maxHp, events: [] };
  }
  const newHp = Math.min(maxHp, previousHp + requested);
  const amountHealed = newHp - previousHp;
  setUnitHp(unit, newHp);
  const events = amountHealed > 0 ? [makeEvent('unit_healed', state, { unitId: targetId, amount: amountHealed, newHp, maxHp })] : [];
  return { targetId, amountRequested: requested, amountHealed, previousHp, newHp, maxHp, events };
}

export function applyDefensiveStance(unit: UnitInstance, state?: GameState): DefendResult {
  const unitId = getUnitId(unit);
  const rec = asRecord(unit);
  const alreadyDefending = readBool(rec, ['isDefending', 'defending'], false);
  const defenseBonus = readConst(['DEFENSIVE_STANCE_DEFENSE_BONUS'], 3);
  rec.isDefending = true;
  rec.hasActed = true;
  rec.hasAttacked = true;
  rec.hasMoved = true;
  const events = [makeEvent('unit_defended', state, { unitId, defenseBonus })];
  return { unitId, defenseBonus, alreadyDefending, events };
}

export function tickUnitStatuses(unit: UnitInstance, state?: GameState, def?: CreatureDefinition): StatusTickResult {
  const unitId = getUnitId(unit);
  const list = ensureUnitStatuses(unit);
  const expiredStatuses: StatusEffectType[] = [];
  const events: GameEvent[] = [];
  let damageTaken = 0;
  let healingDone = 0;
  let stunned = false;
  let rooted = false;
  let unitDefeated = false;

  for (let i = list.length - 1; i >= 0; i--) {
    const status = list[i];
    const name = getStatusName(status);
    const rec = asRecord(status);
    const potency = Math.max(1, readNum(rec, ['potency', 'value', 'magnitude'], 2));
    if (name === 'burn' || name === 'burning' || name === 'ignite' || name === 'poison' || name === 'poisoned' || name === 'venom') {
      const dmg = applyDamageToUnit(unit, potency, state, def, { ignoreShield: name.startsWith('poison') || name === 'venom' });
      damageTaken += dmg.actualDamage;
      events.push(makeEvent('status_damage', state, { unitId, status: name, amount: dmg.actualDamage, newHp: dmg.newHp }));
      if (dmg.defeated) {
        unitDefeated = true;
        events.push(makeEvent('unit_defeated', state, { unitId, sovereignDefeated: isUnitSovereign(unit, def), cause: name }));
      }
    } else if (name === 'regen' || name === 'regeneration') {
      const heal = applyHealing(unit, potency, state, def);
      healingDone += heal.amountHealed;
      events.push(...heal.events);
    } else if (name === 'stun' || name === 'stunned' || name === 'freeze' || name === 'frozen') stunned = true;
    else if (name === 'root' || name === 'rooted' || name === 'snare') rooted = true;

    const remaining = readNum(rec, ['remainingTurns', 'duration'], 1) - 1;
    if (remaining <= 0) {
      expiredStatuses.push(readStr(rec, ['type', 'kind', 'id'], name) as StatusEffectType);
      list.splice(i, 1);
    } else {
      rec.remainingTurns = remaining;
      rec.duration = remaining;
    }
  }
  return { unitId, damageTaken, healingDone, expiredStatuses, unitDefeated, stunned, rooted, events };
}

function acquireRng(rngOrSeed?: SeededRng | number, state?: GameState): { rng: SeededRng; syncBack: () => void } {
  if (rngOrSeed instanceof SeededRng) return { rng: rngOrSeed, syncBack: () => {} };
  if (typeof rngOrSeed === 'number') return { rng: createRng(rngOrSeed), syncBack: () => {} };
  const stateRec = asRecord(state);
  const rngState = stateRec.rngState;
  if (rngState && typeof rngState === 'object') {
    const rng = SeededRng.fromState(rngState as Parameters<typeof SeededRng.fromState>[0]);
    return { rng, syncBack: () => { stateRec.rngState = rng.getState(); } };
  }
  return { rng: createRng(1), syncBack: () => {} };
}

function rollStrike(estimate: StrikeEstimate, rng: SeededRng): { damage: number; isCrit: boolean } {
  const variance = 0.9 + rng.next() * 0.2;
  const normal = Math.min(estimate.baseMax, Math.max(estimate.baseMin, Math.round(estimate.scaledBase * variance)));
  const isCrit = rng.chance(estimate.critChance);
  if (!isCrit) return { damage: normal, isCrit: false };
  const critMultiplier = readConst(['CRIT_MULTIPLIER', 'CRITICAL_MULTIPLIER'], 1.5);
  const critDmg = Math.min(estimate.critMax, Math.max(normal, Math.round(normal * critMultiplier)));
  return { damage: critDmg, isCrit: true };
}

export function calculateCombatXp(damageDealt: number, targetDefeated: boolean, targetIsSovereign: boolean, wasAttacker: boolean): number {
  const base = wasAttacker ? 15 : 10;
  const damageBonus = Math.min(20, Math.floor(Math.max(0, damageDealt) * 0.5));
  const killBonus = targetDefeated ? (targetIsSovereign ? 60 : 35) : 0;
  return base + damageBonus + killBonus;
}

export function applyCombatXp(unit: UnitInstance, xpAmount: number, state?: GameState, def?: CreatureDefinition): CombatXpAward {
  const rec = asRecord(unit);
  const previousLevel = readNum(rec, ['level'], 1);
  const currentXp = readNum(rec, ['xp', 'experience'], 0);
  const maxLevel = readConst(['MAX_UNIT_LEVEL'], 5);
  const xpPerLevel = readConst(['XP_PER_LEVEL'], 100);
  const nextXp = currentXp + Math.max(0, Math.round(xpAmount));
  if ('experience' in rec) rec.experience = nextXp;
  if ('xp' in rec || !('experience' in rec)) rec.xp = nextXp;

  let level = previousLevel;
  while (level < maxLevel && nextXp >= level * xpPerLevel) {
    level += 1;
    const maxHp = getUnitMaxHp(unit, def) + 4;
    rec.maxHp = maxHp;
    setUnitHp(unit, Math.min(maxHp, getUnitHp(unit) + 4));
    rec.attack = readNum(rec, ['attack'], readCreatureStat(def, ['attack'], 10)) + 2;
    rec.defense = readNum(rec, ['defense'], readCreatureStat(def, ['defense'], 4)) + 1;
  }
  rec.level = level;
  const evolveLevel = readNum(def, ['evolveLevel', 'evolutionLevel'], readConst(['EVOLUTION_LEVEL'], 3));
  const canEvolve = Boolean(readStr(def, ['evolvesInto', 'evolvedFormId'], '')) && level >= evolveLevel;
  if (canEvolve) rec.canEvolve = true;

  const events: GameEvent[] = [];
  if (xpAmount > 0) events.push(makeEvent('xp_gained', state, { unitId: getUnitId(unit), amount: xpAmount, totalXp: nextXp }));
  if (level > previousLevel) events.push(makeEvent('unit_leveled_up', state, { unitId: getUnitId(unit), previousLevel, newLevel: level, canEvolve }));
  return { xpGained: xpAmount, leveledUp: level > previousLevel, previousLevel, newLevel: level, canEvolve, events };
}

function recordPlayerStat(state: GameState | undefined, playerId: PlayerId, key: string, delta: number): void {
  if (!delta) return;
  const player = getPlayerById(state, playerId);
  if (!player) return;
  const stats = asRecord(asRecord(player).stats);
  stats[key] = (typeof stats[key] === 'number' ? (stats[key] as number) : 0) + delta;
}

export function resolveCombat(ctx: CombatContext, rngOrSeed?: SeededRng | number): CombatResult {
  const { attackerDef, defenderDef, attackerTerrain, defenderTerrain } = resolveParticipants(ctx);
  const check = canAttackTarget(ctx.attacker, ctx.defender, attackerDef, ctx.state);
  const attackerId = getUnitId(ctx.attacker);
  const defenderId = getUnitId(ctx.defender);
  if (!check.canAttack) {
    return {
      resolved: false, reason: check.reason, attackerId, defenderId, distance: check.distance,
      attackerDamage: 0, defenderDamage: 0, attackerCrit: false, defenderCrit: false,
      counterattacked: false, attackerDefeated: false, defenderDefeated: false,
      attackerXpGained: 0, defenderXpGained: 0, attackerLeveledUp: false, defenderLeveledUp: false,
      lifestealHealed: 0, statusesApplied: [], events: [],
    } as unknown as CombatResult;
  }

  const { rng, syncBack } = acquireRng(rngOrSeed, ctx.state);
  const attackerStats = getEffectiveUnitStats(ctx.attacker, attackerDef, attackerTerrain);
  const defenderStats = getEffectiveUnitStats(ctx.defender, defenderDef, defenderTerrain);
  const attackEst = computeStrikeEstimate(attackerStats, defenderStats, getUnitHp(ctx.defender), false);
  const strike = rollStrike(attackEst, rng);
  const hit = applyDamageToUnit(ctx.defender, strike.damage, ctx.state, defenderDef);

  const attackerRec = asRecord(ctx.attacker);
  attackerRec.hasAttacked = true;
  attackerRec.hasActed = true;
  attackerRec.isDefending = false;

  const events: GameEvent[] = [];
  const statusesApplied: StatusEffectType[] = [];
  let lifestealHealed = 0;

  if (hit.actualDamage > 0 && (attackerStats.abilities.has('lifesteal') || attackerStats.abilities.has('drain'))) {
    const heal = applyHealing(ctx.attacker, Math.max(1, Math.round(hit.actualDamage * 0.3)), ctx.state, attackerDef);
    lifestealHealed = heal.amountHealed;
    events.push(...heal.events);
  }
  if (!hit.defeated) {
    if (attackerStats.abilities.has('burn_strike') || attackerStats.abilities.has('ignite')) {
      applyStatusEffect(ctx.defender, 'burn' as StatusEffectType, 2, 3, attackerId);
      statusesApplied.push('burn' as StatusEffectType);
    }
    if (attackerStats.abilities.has('poison_strike') || attackerStats.abilities.has('venom')) {
      applyStatusEffect(ctx.defender, 'poison' as StatusEffectType, 3, 2, attackerId);
      statusesApplied.push('poison' as StatusEffectType);
    }
    if (attackerStats.abilities.has('frost_strike') || attackerStats.abilities.has('chill')) {
      applyStatusEffect(ctx.defender, 'slow' as StatusEffectType, 2, 1, attackerId);
      statusesApplied.push('slow' as StatusEffectType);
    }
  }

  let counterattacked = false;
  let defenderDamage = 0;
  let defenderCrit = false;
  let attackerDefeated = false;
  if (canDefenderCounterattack(ctx.attacker, ctx.defender, check.distance, attackerDef, defenderDef, !hit.defeated)) {
    counterattacked = true;
    const counterEst = computeStrikeEstimate(defenderStats, attackerStats, getUnitHp(ctx.attacker), true);
    const counterRoll = rollStrike(counterEst, rng);
    const counterHit = applyDamageToUnit(ctx.attacker, counterRoll.damage, ctx.state, attackerDef);
    defenderDamage = counterHit.actualDamage;
    defenderCrit = counterRoll.isCrit;
    attackerDefeated = counterHit.defeated;
  }

  const attackerOwner = getUnitOwnerId(ctx.attacker);
  const defenderOwner = getUnitOwnerId(ctx.defender);
  recordPlayerStat(ctx.state, attackerOwner, 'damageDealt', hit.actualDamage);
  recordPlayerStat(ctx.state, defenderOwner, 'damageTaken', hit.actualDamage);
  if (hit.defeated) {
    recordPlayerStat(ctx.state, attackerOwner, 'unitsDefeated', 1);
    recordPlayerStat(ctx.state, defenderOwner, 'unitsLost', 1);
  }
  if (counterattacked) {
    recordPlayerStat(ctx.state, defenderOwner, 'damageDealt', defenderDamage);
    recordPlayerStat(ctx.state, attackerOwner, 'damageTaken', defenderDamage);
    if (attackerDefeated) {
      recordPlayerStat(ctx.state, defenderOwner, 'unitsDefeated', 1);
      recordPlayerStat(ctx.state, attackerOwner, 'unitsLost', 1);
    }
  }

  events.unshift(makeEvent('combat_resolved', ctx.state, {
    attackerId, defenderId, attackerDamage: hit.actualDamage, defenderDamage,
    attackerCrit: strike.isCrit, defenderCrit, counterattacked,
    defenderDefeated: hit.defeated, attackerDefeated,
  }));
  if (hit.defeated) {
    events.push(makeEvent('unit_defeated', ctx.state, { unitId: defenderId, killerId: attackerId, sovereignDefeated: isUnitSovereign(ctx.defender, defenderDef) }));
  }
  if (attackerDefeated) {
    events.push(makeEvent('unit_defeated', ctx.state, { unitId: attackerId, killerId: defenderId, sovereignDefeated: isUnitSovereign(ctx.attacker, attackerDef) }));
  }

  const attackerXp = !attackerDefeated
    ? applyCombatXp(ctx.attacker, calculateCombatXp(hit.actualDamage, hit.defeated, isUnitSovereign(ctx.defender, defenderDef), true), ctx.state, attackerDef)
    : null;
  const defenderXp = !hit.defeated
    ? applyCombatXp(ctx.defender, calculateCombatXp(defenderDamage, attackerDefeated, isUnitSovereign(ctx.attacker, attackerDef), false), ctx.state, defenderDef)
    : null;
  if (attackerXp) events.push(...attackerXp.events);
  if (defenderXp) events.push(...defenderXp.events);

  syncBack();
  return {
    resolved: true, attackerId, defenderId, distance: check.distance,
    attackerDamage: hit.actualDamage, defenderDamage,
    attackerCrit: strike.isCrit, defenderCrit, counterattacked,
    attackerHpAfter: getUnitHp(ctx.attacker), defenderHpAfter: hit.newHp,
    attackerDefeated, defenderDefeated: hit.defeated,
    attackerXpGained: attackerXp?.xpGained ?? 0, defenderXpGained: defenderXp?.xpGained ?? 0,
    attackerLeveledUp: attackerXp?.leveledUp ?? false, defenderLeveledUp: defenderXp?.leveledUp ?? false,
    lifestealHealed, statusesApplied, events,
  } as unknown as CombatResult;
}

