import { getCreatureById } from '../data/creatures';
import { GAME_CONSTANTS } from '../types/content';
import type { CreatureDefinition, TerrainType } from '../types/content';
import { hexToKey } from '../types/game';
import type {
  GameEvent,
  GameState,
  HexCoord,
  HexKey,
  PlayerId,
  PlayerState,
  StatusEffectInstance,
  TileState,
  UnitId,
  UnitInstance,
} from '../types/game';

export type CreatureLookup =
  | Readonly<Record<string, CreatureDefinition>>
  | ((id: string) => CreatureDefinition | undefined);

export interface CombatXpInput {
  damageDealt?: number;
  damage?: number;
  targetDefeated?: boolean;
  killed?: boolean;
  targetIsSovereign?: boolean;
  targetTier?: number;
  isCounterattack?: boolean;
}

export type XpActionType = 'capture' | 'heal' | 'spell' | 'buff' | 'survive_turn';

export interface EvolutionCheckOptions {
  catalog?: CreatureLookup;
  creatures?: CreatureLookup;
  def?: CreatureDefinition;
  state?: GameState;
}

export interface AwardXpOptions extends EvolutionCheckOptions {
  autoEvolve?: boolean;
  reason?: string;
  turn?: number;
}

export interface EvolutionOptions extends EvolutionCheckOptions {
  consumeAction?: boolean;
  turn?: number;
}

export interface EvolutionEligibility {
  canEvolve: boolean;
  reason?: string;
  currentCreatureId: string;
  targetCreatureId: string | null;
  currentXp: number;
  requiredXp: number;
  xpRemaining: number;
  manaCost: number;
}

export interface EvolutionResult {
  success: boolean;
  reason?: string;
  unitId: UnitId;
  fromCreatureId: string;
  toCreatureId: string | null;
  unlockedAbilities: string[];
  statDeltas: {
    maxHp: number;
    hp: number;
    attack: number;
    defense: number;
  };
  manaSpent: number;
  events: GameEvent[];
}

export interface XpAwardResult {
  unitId: UnitId;
  xpGained: number;
  previousXp: number;
  newXp: number;
  previousLevel: number;
  newLevel: number;
  leveledUp: boolean;
  levelsGained: number;
  statGains: {
    maxHp: number;
    attack: number;
    defense: number;
  };
  canEvolve: boolean;
  evolutionTargetId: string | null;
  evolved: boolean;
  evolutionResult?: EvolutionResult;
  events: GameEvent[];
}

export interface UnitProgressionInfo {
  unitId: UnitId;
  level: number;
  maxLevel: number;
  xp: number;
  nextLevelXp: number | null;
  levelProgressRatio: number;
  evolution: EvolutionEligibility;
}

export function asRecord(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' ? (value as Record<string, unknown>) : {};
}

export function readNum(obj: unknown, keys: readonly string[], fallback: number): number {
  const rec = asRecord(obj);
  for (const key of keys) {
    const val = rec[key];
    if (typeof val === 'number' && Number.isFinite(val)) return val;
  }
  return fallback;
}

export function readStr(obj: unknown, keys: readonly string[], fallback: string): string {
  const rec = asRecord(obj);
  for (const key of keys) {
    const val = rec[key];
    if (typeof val === 'string' && val.length > 0) return val;
  }
  return fallback;
}

export function readBool(obj: unknown, keys: readonly string[], fallback: boolean): boolean {
  const rec = asRecord(obj);
  for (const key of keys) {
    const val = rec[key];
    if (typeof val === 'boolean') return val;
  }
  return fallback;
}

export function writeField(target: unknown, keys: readonly string[] | string, value: unknown): void {
  if (target === null || typeof target !== 'object') return;
  const rec = target as Record<string, unknown>;
  if (typeof keys === 'string') {
    rec[keys] = value;
    return;
  }
  let matched = false;
  for (const key of keys) {
    if (key in rec) {
      rec[key] = value;
      matched = true;
    }
  }
  if (!matched && keys.length > 0) rec[keys[0]] = value;
}

export function getGameConstant(keys: readonly string[], fallback: number): number {
  return readNum(GAME_CONSTANTS, keys, fallback);
}

export function readCreatureStat(
  def: CreatureDefinition | undefined,
  keys: readonly string[],
  fallback: number,
): number {
  if (!def) return fallback;
  const rec = asRecord(def);
  const direct = readNum(rec, keys, Number.NaN);
  if (Number.isFinite(direct)) return direct;
  const stats = readNum(rec.stats, keys, Number.NaN);
  if (Number.isFinite(stats)) return stats;
  const baseStats = readNum(rec.baseStats, keys, Number.NaN);
  return Number.isFinite(baseStats) ? baseStats : fallback;
}

export function resolveCreatureDef(
  lookup: CreatureLookup | undefined,
  creatureId: string | undefined,
): CreatureDefinition | undefined;
export function resolveCreatureDef(
  creatureId: string | undefined,
  lookup?: CreatureLookup,
): CreatureDefinition | undefined;
export function resolveCreatureDef(
  first: CreatureLookup | string | undefined,
  second?: CreatureLookup | string,
): CreatureDefinition | undefined {
  const id = typeof first === 'string' ? first : typeof second === 'string' ? second : undefined;
  const lookup = typeof first === 'string' ? (typeof second === 'string' ? undefined : second) : first;
  if (!id) return undefined;
  if (typeof lookup === 'function') return lookup(id);
  if (lookup && typeof lookup === 'object') return lookup[id];
  return getCreatureById(id);
}

export function getPlayerById(
  state: GameState | undefined,
  playerId: PlayerId,
): PlayerState | undefined {
  if (!state) return undefined;
  const players = asRecord(state).players;
  if (Array.isArray(players)) {
    return players.find((p) => readStr(p, ['id', 'playerId'], '') === playerId) as PlayerState | undefined;
  }
  if (players instanceof Map) return players.get(playerId) as PlayerState | undefined;
  if (players && typeof players === 'object') {
    return (players as Record<string, PlayerState>)[playerId];
  }
  return undefined;
}

export function getUnitById(
  state: GameState | undefined,
  unitId: UnitId,
): UnitInstance | undefined {
  if (!state) return undefined;
  const units = asRecord(state).units;
  if (Array.isArray(units)) {
    return units.find((u) => readStr(u, ['id', 'unitId'], '') === unitId) as UnitInstance | undefined;
  }
  if (units instanceof Map) return units.get(unitId) as UnitInstance | undefined;
  if (units && typeof units === 'object') {
    return (units as Record<string, UnitInstance>)[unitId];
  }
  return undefined;
}

export function getTileAtCoord(
  state: GameState | undefined,
  coord: HexCoord,
): TileState | undefined {
  if (!state) return undefined;
  const stateRec = asRecord(state);
  const mapRec = asRecord(stateRec.map);
  if (typeof mapRec.getTile === 'function') {
    return (mapRec.getTile as (c: HexCoord) => TileState | undefined)(coord);
  }
  const collection = stateRec.tiles ?? mapRec.tiles;
  if (!collection) return undefined;
  const primaryKey: HexKey = hexToKey(coord);
  const fallbackKey = `${coord.q},${coord.r}`;
  if (collection instanceof Map) {
    return (collection.get(primaryKey) ?? collection.get(fallbackKey)) as TileState | undefined;
  }
  if (Array.isArray(collection)) {
    return collection.find((tile) => {
      const c = asRecord(asRecord(tile).coord ?? tile);
      return c.q === coord.q && c.r === coord.r;
    }) as TileState | undefined;
  }
  if (typeof collection === 'object') {
    const rec = collection as Record<string, TileState | undefined>;
    return rec[primaryKey] ?? rec[fallbackKey];
  }
  return undefined;
}

export function getTileTerrain(tile: TileState | null | undefined): TerrainType | undefined {
  const terrain = readStr(tile, ['terrain', 'terrainType'], '');
  return terrain ? (terrain as TerrainType) : undefined;
}

export function setTileUnitId(tile: TileState | null | undefined, unitId: UnitId | null): void;
export function setTileUnitId(
  state: GameState | undefined,
  coord: HexCoord,
  unitId: UnitId | null,
): void;
export function setTileUnitId(
  tileOrState: TileState | GameState | null | undefined,
  unitIdOrCoord: UnitId | HexCoord | null,
  maybeUnitId?: UnitId | null,
): void {
  if (unitIdOrCoord && typeof unitIdOrCoord === 'object' && 'q' in unitIdOrCoord && 'r' in unitIdOrCoord) {
    const tile = getTileAtCoord(tileOrState as GameState | undefined, unitIdOrCoord);
    if (tile) writeField(tile, ['unitId', 'occupantUnitId', 'occupantId'], maybeUnitId ?? null);
    return;
  }
  if (tileOrState) {
    writeField(tileOrState, ['unitId', 'occupantUnitId', 'occupantId'], unitIdOrCoord);
  }
}

export function getUnitId(unit: UnitInstance): UnitId {
  return readStr(unit, ['id', 'unitId'], '') as UnitId;
}

export function getUnitOwnerId(unit: UnitInstance): PlayerId {
  return readStr(unit, ['ownerId', 'playerId', 'factionPlayerId'], '') as PlayerId;
}

export function getUnitDefId(unit: UnitInstance): string {
  return readStr(unit, ['creatureId', 'definitionId', 'defId', 'templateId'], '');
}

export function getUnitCoord(unit: UnitInstance): HexCoord {
  const rec = asRecord(unit);
  const source = asRecord(rec.coord ?? rec.position ?? rec.hex ?? rec);
  return {
    q: readNum(source, ['q'], 0),
    r: readNum(source, ['r'], 0),
  };
}

export function getUnitHp(unit: UnitInstance): number {
  return readNum(unit, ['hp', 'currentHp'], 0);
}

export function getUnitMaxHp(unit: UnitInstance, def?: CreatureDefinition): number {
  return readNum(unit, ['maxHp'], readCreatureStat(def, ['maxHp', 'hp'], Math.max(1, getUnitHp(unit))));
}

export function setUnitHp(unit: UnitInstance, hp: number, def?: CreatureDefinition): number {
  const maxHp = Math.max(1, getUnitMaxHp(unit, def));
  const clamped = Math.max(0, Math.min(maxHp, Math.round(hp)));
  writeField(unit, ['hp', 'currentHp'], clamped);
  return clamped;
}

export function getUnitStatuses(unit: UnitInstance): StatusEffectInstance[] {
  const rec = asRecord(unit);
  if (Array.isArray(rec.statusEffects)) return rec.statusEffects as StatusEffectInstance[];
  if (Array.isArray(rec.statuses)) return rec.statuses as StatusEffectInstance[];
  const created: StatusEffectInstance[] = [];
  if (unit && typeof unit === 'object') (unit as unknown as Record<string, unknown>).statusEffects = created;
  return created;
}

export function isUnitSovereign(unit: UnitInstance, def?: CreatureDefinition): boolean {
  return readBool(unit, ['isSovereign'], readBool(def, ['isSovereign'], false));
}

export function getUnitXp(unit: UnitInstance): number {
  return Math.max(0, readNum(unit, ['xp', 'experience'], 0));
}

export function getUnitLevel(unit: UnitInstance): number {
  return Math.max(1, Math.floor(readNum(unit, ['level'], 1)));
}

export function getXpThresholdForLevel(level: number): number {
  const normalized = Math.max(1, Math.floor(level));
  if (normalized <= 1) return 0;
  const baseStep = getGameConstant(['XP_PER_LEVEL', 'LEVEL_UP_XP_BASE'], 50);
  return Math.round(baseStep * (normalized - 1) * (1 + (normalized - 2) * 0.2));
}

export function getLevelForXp(xp: number): number {
  const maxLevel = Math.max(1, Math.floor(getGameConstant(['MAX_UNIT_LEVEL'], 5)));
  const clampedXp = Math.max(0, xp);
  let level = 1;
  while (level < maxLevel && clampedXp >= getXpThresholdForLevel(level + 1)) {
    level += 1;
  }
  return level;
}

export function getEvolutionTargetId(def: CreatureDefinition | undefined): string | null {
  if (!def || readBool(def, ['isSovereign'], false)) return null;
  const target = readStr(def, ['evolvesTo', 'evolutionId', 'evolvedFormId', 'nextEvolutionId'], '');
  return target || null;
}

export function getEvolutionRequiredXp(def: CreatureDefinition | undefined): number {
  return Math.max(
    1,
    readNum(
      def,
      ['evolutionXp', 'xpToEvolve', 'evolveXp', 'evolutionXpRequired'],
      getGameConstant(['EVOLUTION_XP_THRESHOLD', 'BASE_EVOLUTION_XP'], 100),
    ),
  );
}

export function calculateCombatXp(input: CombatXpInput): number;
export function calculateCombatXp(
  damageDealt: number,
  targetDefeated?: boolean,
  targetIsSovereign?: boolean,
  isCounterattack?: boolean,
): number;
export function calculateCombatXp(
  first: CombatXpInput | number,
  targetDefeatedArg = false,
  targetIsSovereignArg = false,
  isCounterattackArg = false,
): number {
  const input: CombatXpInput =
    typeof first === 'number'
      ? {
          damageDealt: first,
          targetDefeated: targetDefeatedArg,
          targetIsSovereign: targetIsSovereignArg,
          isCounterattack: isCounterattackArg,
        }
      : first;
  const damage = Math.max(0, input.damageDealt ?? input.damage ?? 0);
  const killed = Boolean(input.targetDefeated ?? input.killed);
  const baseAttackXp = getGameConstant(['XP_PER_ATTACK', 'COMBAT_XP_BASE'], 15);
  const killBonus = killed ? getGameConstant(['XP_PER_KILL', 'KILL_XP_BONUS'], 35) : 0;
  const sovereignBonus = killed && input.targetIsSovereign ? 25 : 0;
  const tierBonus = killed && (input.targetTier ?? 1) > 1 ? ((input.targetTier ?? 1) - 1) * 10 : 0;
  const rawXp = baseAttackXp + Math.round(damage * 0.5) + killBonus + sovereignBonus + tierBonus;
  const scaled = input.isCounterattack ? Math.round(rawXp * 0.65) : rawXp;
  return Math.max(damage > 0 || killed ? 10 : 5, scaled);
}

export function calculateActionXp(action: XpActionType, potency = 0): number {
  switch (action) {
    case 'capture':
      return getGameConstant(['XP_PER_CAPTURE'], 25);
    case 'heal':
      return Math.max(8, Math.round(10 + Math.max(0, potency) * 0.3));
    case 'spell':
      return getGameConstant(['XP_PER_SPELL'], 15);
    case 'buff':
      return 12;
    case 'survive_turn':
      return 5;
  }
}

function createEvent(type: string, payload: Record<string, unknown>, turn?: number): GameEvent {
  return {
    type,
    ...(turn !== undefined ? { turn } : {}),
    ...payload,
    payload,
  } as unknown as GameEvent;
}

function extractAbilityIds(source: unknown): string[] {
  const raw = asRecord(source).abilities;
  if (!Array.isArray(raw)) return [];
  const ids: string[] = [];
  for (const entry of raw) {
    const id = typeof entry === 'string' ? entry : readStr(entry, ['id', 'name'], '');
    if (id && !ids.includes(id)) ids.push(id);
  }
  return ids;
}

function normalizeOptions(
  input: CreatureDefinition | CreatureLookup | AwardXpOptions | EvolutionOptions | undefined,
  stateArg?: GameState,
): AwardXpOptions & EvolutionOptions {
  if (!input) return stateArg ? { state: stateArg } : {};
  if (typeof input === 'function') return { catalog: input, ...(stateArg ? { state: stateArg } : {}) };
  const rec = asRecord(input);
  if (
    'catalog' in rec ||
    'creatures' in rec ||
    'def' in rec ||
    'state' in rec ||
    'autoEvolve' in rec ||
    'consumeAction' in rec ||
    'reason' in rec ||
    'turn' in rec
  ) {
    const opts = input as AwardXpOptions & EvolutionOptions;
    return stateArg && !opts.state ? { ...opts, state: stateArg } : opts;
  }
  if ('id' in rec && typeof rec.id === 'string' && ('factionId' in rec || 'stats' in rec || 'tier' in rec)) {
    return { def: input as CreatureDefinition, ...(stateArg ? { state: stateArg } : {}) };
  }
  return { catalog: input as CreatureLookup, ...(stateArg ? { state: stateArg } : {}) };
}

function resolveTurn(state?: GameState, explicitTurn?: number): number | undefined {
  if (typeof explicitTurn === 'number') return explicitTurn;
  if (!state) return undefined;
  const turn = readNum(state, ['turn', 'turnNumber'], Number.NaN);
  return Number.isFinite(turn) ? turn : undefined;
}

export function canUnitEvolve(
  unit: UnitInstance,
  options?: EvolutionCheckOptions | CreatureLookup | CreatureDefinition,
): EvolutionEligibility {
  const opts = normalizeOptions(options);
  const lookup = opts.catalog ?? opts.creatures;
  const currentCreatureId = getUnitDefId(unit);
  const currentDef = opts.def ?? resolveCreatureDef(lookup, currentCreatureId);
  const currentXp = getUnitXp(unit);
  const requiredXp = getEvolutionRequiredXp(currentDef);
  const targetCreatureId = getEvolutionTargetId(currentDef);
  const manaCost = Math.max(0, readNum(currentDef, ['evolutionManaCost', 'evolutionCost'], 0));
  const xpRemaining = Math.max(0, requiredXp - currentXp);
  const base: EvolutionEligibility = {
    canEvolve: false,
    currentCreatureId,
    targetCreatureId,
    currentXp,
    requiredXp,
    xpRemaining,
    manaCost,
  };
  if (getUnitHp(unit) <= 0) return { ...base, reason: 'Defeated units cannot evolve.' };
  if (isUnitSovereign(unit, currentDef)) return { ...base, reason: 'Sovereigns cannot evolve.' };
  if (!targetCreatureId) return { ...base, reason: 'Unit is already at its apex form.' };
  if (currentCreatureId === targetCreatureId) return { ...base, reason: 'Unit has already evolved.' };
  const targetDef = resolveCreatureDef(lookup, targetCreatureId);
  if (!targetDef) return { ...base, reason: `Evolution target '${targetCreatureId}' was not found.` };
  const minLevel = readNum(currentDef, ['evolutionLevel', 'minEvolutionLevel'], 0);
  if (currentXp < requiredXp) {
    return { ...base, reason: `Requires ${xpRemaining} more XP to evolve.` };
  }
  if (minLevel > 0 && getUnitLevel(unit) < minLevel) {
    return { ...base, reason: `Requires level ${minLevel} to evolve.` };
  }
  if (manaCost > 0 && opts.state) {
    const player = getPlayerById(opts.state, getUnitOwnerId(unit));
    if (player && readNum(player, ['mana'], 0) < manaCost) {
      return { ...base, reason: `Requires ${manaCost} mana to evolve.` };
    }
  }
  return { ...base, canEvolve: true };
}

export function evolveUnit(
  unit: UnitInstance,
  options?: EvolutionOptions | CreatureLookup,
): EvolutionResult;
export function evolveUnit(
  state: GameState,
  unitOrId: UnitInstance | UnitId,
  options?: EvolutionOptions | CreatureLookup,
): EvolutionResult;
export function evolveUnit(
  first: GameState | UnitInstance,
  second?: UnitInstance | UnitId | EvolutionOptions | CreatureLookup,
  third?: EvolutionOptions | CreatureLookup,
): EvolutionResult {
  const isStateCall =
    typeof second === 'string' ||
    (third !== undefined && second !== undefined) ||
    ('players' in asRecord(first) && 'units' in asRecord(first));
  const state = isStateCall ? (first as GameState) : undefined;
  const unit =
    isStateCall && typeof second === 'string'
      ? getUnitById(state, second)
      : isStateCall
        ? (second as UnitInstance | undefined)
        : (first as UnitInstance);
  const opts = normalizeOptions(isStateCall ? third : (second as EvolutionOptions | CreatureLookup), state);
  if (!unit) {
    return {
      success: false,
      reason: 'Unit not found.',
      unitId: typeof second === 'string' ? second : '',
      fromCreatureId: '',
      toCreatureId: null,
      unlockedAbilities: [],
      statDeltas: { maxHp: 0, hp: 0, attack: 0, defense: 0 },
      manaSpent: 0,
      events: [],
    };
  }
  const unitId = getUnitId(unit);
  const lookup = opts.catalog ?? opts.creatures;
  const eligibility = canUnitEvolve(unit, opts);
  if (!eligibility.canEvolve || !eligibility.targetCreatureId) {
    return {
      success: false,
      reason: eligibility.reason ?? 'Unit is not eligible to evolve.',
      unitId,
      fromCreatureId: eligibility.currentCreatureId,
      toCreatureId: eligibility.targetCreatureId,
      unlockedAbilities: [],
      statDeltas: { maxHp: 0, hp: 0, attack: 0, defense: 0 },
      manaSpent: 0,
      events: [],
    };
  }
  const fromDef = opts.def ?? resolveCreatureDef(lookup, eligibility.currentCreatureId);
  const toDef = resolveCreatureDef(lookup, eligibility.targetCreatureId)!;
  const prevMaxHp = getUnitMaxHp(unit, fromDef);
  const prevHp = getUnitHp(unit);
  const prevAttack = readNum(unit, ['attack'], readCreatureStat(fromDef, ['attack'], 10));
  const prevDefense = readNum(unit, ['defense'], readCreatureStat(fromDef, ['defense'], 4));
  const bonusLevels = Math.max(0, getUnitLevel(unit) - 1);

  const newMaxHp = Math.max(
    prevMaxHp + 6,
    readCreatureStat(toDef, ['maxHp', 'hp'], prevMaxHp + 10) + bonusLevels * 2,
  );
  const newAttack = Math.max(
    prevAttack + 2,
    readCreatureStat(toDef, ['attack'], prevAttack + 3) + bonusLevels,
  );
  const newDefense = Math.max(
    prevDefense + 1,
    readCreatureStat(toDef, ['defense'], prevDefense + 2) + Math.floor(bonusLevels * 0.5),
  );
  const maxHpDelta = newMaxHp - prevMaxHp;
  const healBonus = Math.round(newMaxHp * 0.25);
  const newHp = Math.min(newMaxHp, prevHp + maxHpDelta + healBonus);

  writeField(unit, ['creatureId', 'definitionId', 'defId'], toDef.id);
  if ('name' in asRecord(unit) && typeof toDef.name === 'string') writeField(unit, ['name'], toDef.name);
  writeField(unit, ['maxHp'], newMaxHp);
  writeField(unit, ['hp', 'currentHp'], newHp);
  writeField(unit, ['attack'], newAttack);
  writeField(unit, ['defense'], newDefense);
  writeField(unit, ['movement', 'moveRange'], readCreatureStat(toDef, ['movement', 'moveRange'], readNum(unit, ['movement', 'moveRange'], 3)));
  writeField(unit, ['range', 'attackRange'], readCreatureStat(toDef, ['range', 'attackRange'], readNum(unit, ['range', 'attackRange'], 1)));
  writeField(unit, ['minRange'], readCreatureStat(toDef, ['minRange'], readNum(unit, ['minRange'], 1)));
  writeField(unit, ['critChance', 'criticalChance'], readCreatureStat(toDef, ['critChance', 'criticalChance'], readNum(unit, ['critChance', 'criticalChance'], 0.1)));
  writeField(unit, ['vision', 'visionRange'], readCreatureStat(toDef, ['vision', 'visionRange'], readNum(unit, ['vision', 'visionRange'], 3)));
  writeField(unit, ['tier'], readNum(toDef, ['tier'], 2));
  writeField(unit, ['isEvolved', 'evolved'], true);
  writeField(unit, ['element', 'elementType'], readStr(toDef, ['element', 'elementType'], readStr(unit, ['element', 'elementType'], 'neutral')));
  writeField(unit, ['attackType'], readStr(toDef, ['attackType'], readStr(unit, ['attackType'], 'melee')));
  writeField(unit, ['movementType'], readStr(toDef, ['movementType'], readStr(unit, ['movementType'], 'ground')));
  writeField(unit, ['upkeep', 'manaUpkeep'], readCreatureStat(toDef, ['upkeep', 'manaUpkeep'], readNum(unit, ['upkeep', 'manaUpkeep'], 0)));

  const fromAbilities = new Set(extractAbilityIds(fromDef));
  const toAbilities = extractAbilityIds(toDef);
  const unlockedAbilities = toAbilities.filter((id) => !fromAbilities.has(id));
  if (toAbilities.length > 0 || 'abilities' in asRecord(unit)) {
    writeField(unit, ['abilities'], [...toAbilities]);
  }
  if (opts.consumeAction) writeField(unit, ['hasAttacked', 'hasActed'], true);

  let manaSpent = 0;
  if (eligibility.manaCost > 0 && opts.state) {
    const player = getPlayerById(opts.state, getUnitOwnerId(unit));
    if (player) {
      manaSpent = eligibility.manaCost;
      writeField(player, ['mana'], Math.max(0, readNum(player, ['mana'], 0) - manaSpent));
    }
  }
  if (opts.state) {
    const player = getPlayerById(opts.state, getUnitOwnerId(unit));
    const stats = asRecord(asRecord(player).stats);
    if ('unitsEvolved' in stats || 'evolutions' in stats) {
      writeField(stats, ['unitsEvolved', 'evolutions'], readNum(stats, ['unitsEvolved', 'evolutions'], 0) + 1);
    }
  }

  const nextEligibility = canUnitEvolve(unit, { catalog: lookup, state: opts.state });
  writeField(unit, ['canEvolve'], nextEligibility.canEvolve);

  const statDeltas = {
    maxHp: maxHpDelta,
    hp: newHp - prevHp,
    attack: newAttack - prevAttack,
    defense: newDefense - prevDefense,
  };
  const turn = resolveTurn(opts.state, opts.turn);
  const events: GameEvent[] = [
    createEvent(
      'unit_evolved',
      {
        unitId,
        ownerId: getUnitOwnerId(unit),
        fromCreatureId: eligibility.currentCreatureId,
        toCreatureId: toDef.id,
        fromName: readStr(fromDef, ['name'], eligibility.currentCreatureId),
        toName: readStr(toDef, ['name'], toDef.id),
        coord: getUnitCoord(unit),
        unlockedAbilities,
        statDeltas,
        manaSpent,
      },
      turn,
    ),
  ];
  return {
    success: true,
    unitId,
    fromCreatureId: eligibility.currentCreatureId,
    toCreatureId: toDef.id,
    unlockedAbilities,
    statDeltas,
    manaSpent,
    events,
  };
}

export function awardUnitXp(
  unit: UnitInstance,
  xpAmount: number,
  defOrOptions?: CreatureDefinition | CreatureLookup | AwardXpOptions,
): XpAwardResult;
export function awardUnitXp(
  state: GameState,
  unitOrId: UnitInstance | UnitId,
  xpAmount: number,
  defOrOptions?: CreatureDefinition | CreatureLookup | AwardXpOptions,
): XpAwardResult;
export function awardUnitXp(
  first: GameState | UnitInstance,
  second: UnitInstance | UnitId | number,
  third?: number | CreatureDefinition | CreatureLookup | AwardXpOptions,
  fourth?: CreatureDefinition | CreatureLookup | AwardXpOptions,
): XpAwardResult {
  const isStateCall = typeof second !== 'number';
  const state = isStateCall ? (first as GameState) : undefined;
  const unit =
    isStateCall && typeof second === 'string'
      ? getUnitById(state, second)
      : isStateCall
        ? (second as UnitInstance | undefined)
        : (first as UnitInstance);
  const rawXp = isStateCall ? (typeof third === 'number' ? third : 0) : (second as number);
  const opts = normalizeOptions(
    (isStateCall ? fourth : (third as CreatureDefinition | CreatureLookup | AwardXpOptions)),
    state,
  );
  if (!unit) {
    return {
      unitId: typeof second === 'string' ? second : '',
      xpGained: 0,
      previousXp: 0,
      newXp: 0,
      previousLevel: 1,
      newLevel: 1,
      leveledUp: false,
      levelsGained: 0,
      statGains: { maxHp: 0, attack: 0, defense: 0 },
      canEvolve: false,
      evolutionTargetId: null,
      evolved: false,
      events: [],
    };
  }
  const unitId = getUnitId(unit);
  const lookup = opts.catalog ?? opts.creatures;
  const def = opts.def ?? resolveCreatureDef(lookup, getUnitDefId(unit));
  const previousXp = getUnitXp(unit);
  const previousLevel = getUnitLevel(unit);
  const xpGained = getUnitHp(unit) > 0 && rawXp > 0 ? Math.round(rawXp) : 0;
  const newXp = previousXp + xpGained;
  const newLevel = Math.max(previousLevel, getLevelForXp(newXp));
  const levelsGained = newLevel - previousLevel;
  const sovereign = isUnitSovereign(unit, def);
  const turn = resolveTurn(opts.state, opts.turn);
  const events: GameEvent[] = [];

  writeField(unit, ['xp', 'experience'], newXp);
  if (xpGained > 0) {
    events.push(
      createEvent(
        'xp_gained',
        { unitId, ownerId: getUnitOwnerId(unit), amount: xpGained, totalXp: newXp, reason: opts.reason ?? 'combat' },
        turn,
      ),
    );
  }

  const statGains = { maxHp: 0, attack: 0, defense: 0 };
  if (levelsGained > 0) {
    const hpPerLevel = sovereign ? 6 : getGameConstant(['LEVEL_UP_HP_GAIN'], 4);
    const atkPerLevel = getGameConstant(['LEVEL_UP_ATTACK_GAIN'], 2);
    const defPerLevel = getGameConstant(['LEVEL_UP_DEFENSE_GAIN'], 1);
    statGains.maxHp = levelsGained * hpPerLevel;
    statGains.attack = levelsGained * atkPerLevel;
    statGains.defense = levelsGained * defPerLevel;
    const updatedMaxHp = getUnitMaxHp(unit, def) + statGains.maxHp;
    writeField(unit, ['level'], newLevel);
    writeField(unit, ['maxHp'], updatedMaxHp);
    writeField(unit, ['hp', 'currentHp'], Math.min(updatedMaxHp, getUnitHp(unit) + statGains.maxHp));
    writeField(unit, ['attack'], readNum(unit, ['attack'], readCreatureStat(def, ['attack'], 10)) + statGains.attack);
    writeField(unit, ['defense'], readNum(unit, ['defense'], readCreatureStat(def, ['defense'], 4)) + statGains.defense);
    events.push(
      createEvent(
        'unit_leveled_up',
        { unitId, ownerId: getUnitOwnerId(unit), previousLevel, newLevel, statGains, coord: getUnitCoord(unit) },
        turn,
      ),
    );
  }

  const eligibility = canUnitEvolve(unit, { catalog: lookup, def, state: opts.state });
  writeField(unit, ['canEvolve'], eligibility.canEvolve);
  if (eligibility.canEvolve && !opts.autoEvolve) {
    events.push(
      createEvent(
        'evolution_ready',
        { unitId, ownerId: getUnitOwnerId(unit), targetCreatureId: eligibility.targetCreatureId, coord: getUnitCoord(unit) },
        turn,
      ),
    );
  }

  let evolved = false;
  let evolutionResult: EvolutionResult | undefined;
  if (eligibility.canEvolve && opts.autoEvolve) {
    evolutionResult = evolveUnit(unit, { catalog: lookup, def, state: opts.state, turn });
    evolved = evolutionResult.success;
    events.push(...evolutionResult.events);
  }

  return {
    unitId,
    xpGained,
    previousXp,
    newXp,
    previousLevel,
    newLevel,
    leveledUp: levelsGained > 0,
    levelsGained,
    statGains,
    canEvolve: evolved ? false : eligibility.canEvolve,
    evolutionTargetId: evolved ? null : eligibility.targetCreatureId,
    evolved,
    evolutionResult,
    events,
  };
}

export function canPlayerEvolveUnit(
  state: GameState,
  playerId: PlayerId,
  unitId: UnitId,
  catalog?: CreatureLookup,
): EvolutionEligibility {
  const unit = getUnitById(state, unitId);
  if (!unit) {
    return {
      canEvolve: false,
      reason: 'Unit not found.',
      currentCreatureId: '',
      targetCreatureId: null,
      currentXp: 0,
      requiredXp: 100,
      xpRemaining: 100,
      manaCost: 0,
    };
  }
  if (getUnitOwnerId(unit) !== playerId) {
    return { ...canUnitEvolve(unit, { catalog, state }), canEvolve: false, reason: 'You do not control this unit.' };
  }
  return canUnitEvolve(unit, { catalog, state });
}

export function getUnitProgressionInfo(
  unit: UnitInstance,
  options?: EvolutionCheckOptions | CreatureLookup,
): UnitProgressionInfo {
  const level = getUnitLevel(unit);
  const maxLevel = Math.max(1, Math.floor(getGameConstant(['MAX_UNIT_LEVEL'], 5)));
  const xp = getUnitXp(unit);
  const currentFloor = getXpThresholdForLevel(level);
  const nextLevelXp = level < maxLevel ? getXpThresholdForLevel(level + 1) : null;
  const levelProgressRatio =
    nextLevelXp === null
      ? 1
      : Math.max(0, Math.min(1, (xp - currentFloor) / Math.max(1, nextLevelXp - currentFloor)));
  return {
    unitId: getUnitId(unit),
    level,
    maxLevel,
    xp,
    nextLevelXp,
    levelProgressRatio,
    evolution: canUnitEvolve(unit, options),
  };
}

