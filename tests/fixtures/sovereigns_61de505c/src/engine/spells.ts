import { SeededRng, createRng } from '../core/rng';
import type { SeededRngState } from '../core/rng';
import { getCreatureById } from '../data/creatures';
import { getSpellById } from '../data/spells';
import { getTerrainById } from '../data/terrains';
import type {
  CreatureDefinition,
  ElementType,
  FactionId,
  MovementType,
  SpellDefinition,
  SpellEffectDefinition,
  SpellTargetType,
  StatusEffectType,
  TerrainDefinition,
  TerrainType,
} from '../types/content';
import type {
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
import { getEffectiveUnitStats, getElementalMultiplier, resolveTerrainDef } from './combat';
import type { CombatCatalog, TerrainLookup } from './combat';
import {
  asRecord,
  getGameConstant,
  getTileAtCoord,
  getUnitCoord,
  getUnitHp,
  getUnitMaxHp,
  getUnitOwnerId,
  getUnitStatuses,
  readBool,
  readNum,
  readStr,
} from './evolution';
import type { CreatureLookup } from './evolution';
import { hexDistance, hexRange, hexToKey } from './hexMath';

export type SpellLookup =
  | Readonly<Record<string, SpellDefinition>>
  | ((spellId: string) => SpellDefinition | undefined);

export interface SpellCatalog extends CombatCatalog {
  spells?: SpellLookup;
}

export interface CastSpellOptions {
  rng?: SeededRng;
  catalog?: SpellCatalog;
  secondaryTargetCoord?: HexCoord;
  casterUnitId?: UnitId;
  ignoreManaCost?: boolean;
  ignoreCooldown?: boolean;
  ignoreRange?: boolean;
}

export interface SpellValidationResult {
  canCast: boolean;
  reason?: string;
  manaCost: number;
  remainingCooldown: number;
  distance: number;
  inRange: boolean;
}

export interface SpellPreviewUnitImpact {
  unitId: UnitId;
  coord: HexCoord;
  minDamage: number;
  maxDamage: number;
  expectedDamage: number;
  expectedHealing: number;
  estimatedKill: boolean;
  appliedStatuses: StatusEffectType[];
  cleansedCount: number;
  elementalMultiplier: number;
}

export interface SpellPrediction {
  spellId: string;
  casterId: PlayerId;
  targetCoord: HexCoord;
  affectedHexes: HexCoord[];
  unitImpacts: SpellPreviewUnitImpact[];
  totalExpectedDamage: number;
  totalExpectedHealing: number;
  affectedEnemies: number;
  affectedAllies: number;
  terrainChanges: Array<{ coord: HexCoord; from: TerrainType; to: TerrainType }>;
  canCast: boolean;
  reason?: string;
}

export interface SpellUnitOutcome {
  unitId: UnitId;
  coord: HexCoord;
  damageDealt: number;
  healingDone: number;
  shieldAbsorbed: number;
  isCritical: boolean;
  defeated: boolean;
  appliedStatuses: StatusEffectType[];
  cleansedStatuses: StatusEffectType[];
  elementalMultiplier: number;
}

export interface SpellResolutionResult {
  success: boolean;
  reason?: string;
  spellId: string;
  casterId: PlayerId;
  casterUnitId?: UnitId;
  targetCoord: HexCoord;
  manaSpent: number;
  cooldownApplied: number;
  affectedHexes: HexCoord[];
  unitOutcomes: SpellUnitOutcome[];
  summonedUnitIds: UnitId[];
  teleportedUnitIds: UnitId[];
  terrainChanges: Array<{ coord: HexCoord; from: TerrainType; to: TerrainType }>;
  manaDelta: number;
  defeatedUnitIds: UnitId[];
  events: GameEvent[];
}

const NEGATIVE_STATUSES = new Set<string>([
  'burn', 'burning', 'ignite', 'poison', 'poisoned', 'venom', 'stun', 'stunned',
  'freeze', 'frozen', 'root', 'rooted', 'snare', 'slow', 'slowed', 'weaken',
  'weakened', 'curse', 'cursed', 'vulnerable', 'sunder', 'chill',
]);

function setField(target: unknown, keys: readonly string[], value: unknown): void {
  const rec = asRecord(target);
  for (const key of keys) {
    if (key in rec) {
      rec[key] = value;
      return;
    }
  }
  if (keys.length > 0) rec[keys[0]] = value;
}

function makeEvent(type: string, turn: number, data: Record<string, unknown>): GameEvent {
  return { type, turn, ...data } as unknown as GameEvent;
}

function getTurnNumber(state: GameState): number {
  return readNum(state, ['turn', 'turnNumber', 'round'], 1);
}

function resolveCreature(lookup: CreatureLookup | undefined, id: string): CreatureDefinition | undefined {
  if (lookup) {
    const found = typeof lookup === 'function' ? lookup(id) : lookup[id];
    if (found) return found;
  }
  return getCreatureById(id);
}

function resolveTerrain(lookup: TerrainLookup | undefined, terrain: TerrainType): TerrainDefinition | undefined {
  return resolveTerrainDef(lookup, terrain) ?? getTerrainById(terrain);
}

export function resolveSpellDef(
  lookup: SpellLookup | undefined,
  spellOrId: string | SpellDefinition,
): SpellDefinition | undefined {
  if (typeof spellOrId !== 'string') return spellOrId;
  if (lookup) {
    const found = typeof lookup === 'function' ? lookup(spellOrId) : lookup[spellOrId];
    if (found) return found;
  }
  return getSpellById(spellOrId);
}

function getPlayers(state: GameState): PlayerState[] {
  const raw = asRecord(state).players;
  if (Array.isArray(raw)) return raw as PlayerState[];
  if (raw && typeof raw === 'object') return Object.values(raw as Record<string, PlayerState>);
  return [];
}

function findPlayer(state: GameState, playerId: PlayerId): PlayerState | undefined {
  return getPlayers(state).find((p) => readStr(p, ['id', 'playerId'], '') === playerId);
}

function getUnits(state: GameState): UnitInstance[] {
  const raw = asRecord(state).units;
  if (Array.isArray(raw)) return raw as UnitInstance[];
  if (raw && typeof raw === 'object') return Object.values(raw as Record<string, UnitInstance>);
  return [];
}

function getTiles(state: GameState): TileState[] {
  const raw = asRecord(state).tiles;
  if (Array.isArray(raw)) return raw as TileState[];
  if (raw && typeof raw === 'object') return Object.values(raw as Record<string, TileState>);
  return [];
}

function getUnitIdentifier(unit: UnitInstance): UnitId {
  return readStr(unit, ['id', 'unitId'], '') as UnitId;
}

function getUnitAt(state: GameState, coord: HexCoord): UnitInstance | undefined {
  const key = hexToKey(coord);
  return getUnits(state).find((u) => getUnitHp(u) > 0 && hexToKey(getUnitCoord(u)) === key);
}

function getTileTerrainType(tile: TileState): TerrainType {
  return readStr(tile, ['terrain', 'terrainType'], 'grassland') as TerrainType;
}

function getTileCoord(tile: TileState): HexCoord {
  const rec = asRecord(tile);
  if (rec.coord && typeof rec.coord === 'object') return rec.coord as HexCoord;
  return { q: readNum(tile, ['q'], 0), r: readNum(tile, ['r'], 0) };
}

function setTileOccupant(tile: TileState | undefined, unitId: UnitId | null): void {
  if (!tile) return;
  setField(tile, ['unitId', 'occupantId', 'occupantUnitId'], unitId);
}

function isTilePassableFor(tile: TileState, movementType: MovementType, terrains?: TerrainLookup): boolean {
  const terrain = getTileTerrainType(tile);
  if (movementType === 'flying') return true;
  if (movementType === 'aquatic') return terrain !== 'mountains' && terrain !== 'lava';
  const def = resolveTerrain(terrains, terrain);
  const cost = readNum(def, ['movementCost', 'moveCost'], terrain === 'water' || terrain === 'lava' ? 99 : 1);
  const passable = readBool(def, ['passable', 'isPassable'], cost < 90 && terrain !== 'water' && terrain !== 'lava');
  return passable && cost < 90;
}

function resolveRng(state: GameState, provided?: SeededRng): { rng: SeededRng; sync: () => void } {
  if (provided) return { rng: provided, sync: () => {} };
  const rec = asRecord(state);
  if (rec.rngState && typeof rec.rngState === 'object') {
    const rng = SeededRng.fromState(rec.rngState as SeededRngState);
    return {
      rng,
      sync: () => {
        const maybe = rng as unknown as { getState?: () => SeededRngState };
        if (typeof maybe.getState === 'function') rec.rngState = maybe.getState();
      },
    };
  }
  return { rng: createRng(getTurnNumber(state) * 1009 + 7919), sync: () => {} };
}

function extractEffects(spell: SpellDefinition): SpellEffectDefinition[] {
  const rec = asRecord(spell);
  if (Array.isArray(rec.effects) && rec.effects.length > 0) return rec.effects as SpellEffectDefinition[];
  if (rec.effect && typeof rec.effect === 'object') return [rec.effect as SpellEffectDefinition];
  return [spell as unknown as SpellEffectDefinition];
}

function getEffectKind(effect: SpellEffectDefinition): string {
  return readStr(effect, ['kind', 'type', 'effectKind', 'effectType'], 'damage').toLowerCase();
}

function getSpellTargetType(spell: SpellDefinition): SpellTargetType {
  return readStr(spell, ['targetType', 'target', 'targeting'], 'enemy_unit') as SpellTargetType;
}

function getSpellRadius(spell: SpellDefinition, effects: SpellEffectDefinition[]): number {
  const base = readNum(spell, ['radius', 'aoeRadius', 'areaRadius'], 0);
  return effects.reduce((max, e) => Math.max(max, readNum(e, ['radius', 'aoeRadius'], 0)), base);
}

function getCooldownMap(player: PlayerState): Record<string, number> {
  const rec = asRecord(player);
  const existing = rec.spellCooldowns ?? rec.cooldowns;
  if (existing && typeof existing === 'object') return existing as Record<string, number>;
  const created: Record<string, number> = {};
  rec.spellCooldowns = created;
  return created;
}

export function getSpellCooldown(player: PlayerState, spellId: string): number {
  return Math.max(0, Number(getCooldownMap(player)[spellId] ?? 0));
}

export function tickPlayerSpellCooldowns(player: PlayerState): Record<string, number> {
  const map = getCooldownMap(player);
  for (const key of Object.keys(map)) {
    const next = Math.max(0, Math.floor(Number(map[key] ?? 0)) - 1);
    if (next <= 0) delete map[key];
    else map[key] = next;
  }
  return { ...map };
}

export function getCasterOrigin(
  state: GameState,
  playerId: PlayerId,
  casterUnitId?: UnitId,
): { unit?: UnitInstance; coord?: HexCoord } {
  const alive = getUnits(state).filter((u) => getUnitOwnerId(u) === playerId && getUnitHp(u) > 0);
  if (casterUnitId) {
    const found = alive.find((u) => getUnitIdentifier(u) === casterUnitId);
    if (found) return { unit: found, coord: getUnitCoord(found) };
  }
  const sovereign = alive.find((u) => readBool(u, ['isSovereign'], false));
  const chosen = sovereign ?? alive[0];
  return chosen ? { unit: chosen, coord: getUnitCoord(chosen) } : {};
}

export function getSpellAffectedHexes(state: GameState, targetCoord: HexCoord, radius: number): HexCoord[] {
  const coords = radius > 0 ? hexRange(targetCoord, radius) : [targetCoord];
  return coords
    .filter((c) => Boolean(getTileAtCoord(state, c)))
    .sort((a, b) => (a.q !== b.q ? a.q - b.q : a.r - b.r));
}

function isFactionEligible(player: PlayerState, spell: SpellDefinition): boolean {
  const spellFaction = readStr(spell, ['factionId', 'faction'], '') as FactionId | '';
  if (!spellFaction) return true;
  const playerFaction = readStr(player, ['factionId', 'faction'], '');
  if (!playerFaction || spellFaction === playerFaction) return true;
  const unlocked = asRecord(player).unlockedSpells ?? asRecord(player).spells;
  return Array.isArray(unlocked) && unlocked.includes(readStr(spell, ['id'], ''));
}

export function canCastSpell(
  state: GameState,
  playerId: PlayerId,
  spellOrId: string | SpellDefinition,
  targetCoord?: HexCoord,
  options: CastSpellOptions = {},
): SpellValidationResult {
  const spell = resolveSpellDef(options.catalog?.spells, spellOrId);
  if (!spell) {
    return { canCast: false, reason: 'Spell definition not found.', manaCost: 0, remainingCooldown: 0, distance: 0, inRange: false };
  }
  const spellId = readStr(spell, ['id'], typeof spellOrId === 'string' ? spellOrId : '');
  const manaCost = readNum(spell, ['manaCost', 'cost'], 0);
  const player = findPlayer(state, playerId);
  if (!player || readBool(player, ['isEliminated', 'eliminated'], false)) {
    return { canCast: false, reason: 'Caster player is unavailable.', manaCost, remainingCooldown: 0, distance: 0, inRange: false };
  }
  if (!isFactionEligible(player, spell)) {
    return { canCast: false, reason: 'Spell does not belong to player faction.', manaCost, remainingCooldown: 0, distance: 0, inRange: false };
  }
  const remainingCooldown = getSpellCooldown(player, spellId);
  if (!options.ignoreCooldown && remainingCooldown > 0) {
    return { canCast: false, reason: `Spell is on cooldown (${remainingCooldown} turns).`, manaCost, remainingCooldown, distance: 0, inRange: false };
  }
  const currentMana = readNum(player, ['mana', 'currentMana'], 0);
  if (!options.ignoreManaCost && currentMana < manaCost) {
    return { canCast: false, reason: `Insufficient mana (${currentMana}/${manaCost}).`, manaCost, remainingCooldown, distance: 0, inRange: false };
  }
  const origin = getCasterOrigin(state, playerId, options.casterUnitId);
  const targetType = getSpellTargetType(spell);
  const isGlobal = targetType === ('global' as SpellTargetType) || targetType === ('all_allies' as SpellTargetType) || targetType === ('all_enemies' as SpellTargetType);
  const range = readNum(spell, ['range', 'castRange'], isGlobal ? 99 : 4);
  if (!targetCoord) {
    return { canCast: Boolean(origin.coord || isGlobal), reason: origin.coord || isGlobal ? undefined : 'No living caster available.', manaCost, remainingCooldown, distance: 0, inRange: true };
  }
  const tile = getTileAtCoord(state, targetCoord);
  if (!tile) {
    return { canCast: false, reason: 'Target hex is outside the map.', manaCost, remainingCooldown, distance: Infinity, inRange: false };
  }
  const distance = origin.coord ? hexDistance(origin.coord, targetCoord) : 0;
  const inRange = options.ignoreRange || isGlobal || distance <= range;
  if (!inRange) {
    return { canCast: false, reason: `Target is out of spell range (${distance}/${range}).`, manaCost, remainingCooldown, distance, inRange: false };
  }
  const targetUnit = getUnitAt(state, targetCoord);
  const tType = String(targetType).toLowerCase();
  if ((tType === 'enemy_unit' || tType === 'enemy') && (!targetUnit || getUnitOwnerId(targetUnit) === playerId)) {
    return { canCast: false, reason: 'Spell requires an enemy unit target.', manaCost, remainingCooldown, distance, inRange };
  }
  if ((tType === 'ally_unit' || tType === 'ally' || tType === 'friendly_unit') && (!targetUnit || getUnitOwnerId(targetUnit) !== playerId)) {
    return { canCast: false, reason: 'Spell requires an allied unit target.', manaCost, remainingCooldown, distance, inRange };
  }
  if ((tType === 'any_unit' || tType === 'unit') && !targetUnit) {
    return { canCast: false, reason: 'Spell requires a unit target.', manaCost, remainingCooldown, distance, inRange };
  }
  if ((tType === 'empty_tile' || tType === 'empty_hex' || tType === 'empty') && targetUnit) {
    return { canCast: false, reason: 'Target hex must be unoccupied.', manaCost, remainingCooldown, distance, inRange };
  }
  const effects = extractEffects(spell);
  const summonEff = effects.find((e) => getEffectKind(e) === 'summon' || getEffectKind(e) === 'conjure');
  if (summonEff) {
    const armyCap = readNum(player, ['armyCap', 'maxArmySize'], getGameConstant(['MAX_ARMY_SIZE', 'ARMY_CAP'], 12));
    const aliveCount = getUnits(state).filter((u) => getUnitOwnerId(u) === playerId && getUnitHp(u) > 0).length;
    if (aliveCount >= armyCap) {
      return { canCast: false, reason: `Army cap reached (${aliveCount}/${armyCap}).`, manaCost, remainingCooldown, distance, inRange };
    }
    if (targetUnit) {
      return { canCast: false, reason: 'Summon target hex is occupied.', manaCost, remainingCooldown, distance, inRange };
    }
    const creatureDef = resolveCreature(options.catalog?.creatures, readStr(summonEff, ['creatureId', 'summonCreatureId', 'unitDefId'], ''));
    const moveType = readStr(creatureDef, ['movementType'], 'ground') as MovementType;
    if (!isTilePassableFor(tile, moveType, options.catalog?.terrains)) {
      return { canCast: false, reason: 'Summoned creature cannot occupy this terrain.', manaCost, remainingCooldown, distance, inRange };
    }
  }
  return { canCast: true, manaCost, remainingCooldown, distance, inRange };
}

export function getValidSpellTargets(
  state: GameState,
  playerId: PlayerId,
  spellOrId: string | SpellDefinition,
  options: CastSpellOptions = {},
): HexCoord[] {
  const baseCheck = canCastSpell(state, playerId, spellOrId, undefined, options);
  if (!baseCheck.canCast) return [];
  const coords: HexCoord[] = [];
  for (const tile of getTiles(state)) {
    const coord = getTileCoord(tile);
    if (canCastSpell(state, playerId, spellOrId, coord, options).canCast) coords.push(coord);
  }
  return coords.sort((a, b) => (a.q !== b.q ? a.q - b.q : a.r - b.r));
}

function computeSpellDamageBounds(
  basePower: number,
  spellElement: ElementType,
  casterMagicBonus: number,
  targetUnit: UnitInstance,
  targetDef: CreatureDefinition | undefined,
  targetTerrain: TerrainDefinition | undefined,
): { min: number; max: number; expected: number; elementalMultiplier: number; shieldAmount: number } {
  const stats = getEffectiveUnitStats(targetUnit, targetDef, targetTerrain);
  const elementalMultiplier = getElementalMultiplier(spellElement, stats.element);
  const mitigated = Math.max(1, basePower + casterMagicBonus - Math.floor(stats.defense * 0.35));
  const scaled = mitigated * elementalMultiplier * stats.damageTakenMultiplier;
  const min = Math.max(1, Math.floor(scaled * 0.9));
  const max = Math.max(min, Math.ceil(scaled * 1.1));
  return { min, max, expected: Math.max(1, Math.round(scaled)), elementalMultiplier, shieldAmount: stats.shieldAmount };
}

function effectTargetsUnit(kind: string, effect: SpellEffectDefinition, isAlly: boolean): boolean {
  const explicitAllies = readBool(effect, ['affectsAllies', 'friendlyFire'], false);
  const explicitEnemies = readBool(effect, ['affectsEnemies'], false);
  if (kind === 'heal' || kind === 'aoe_heal' || kind === 'restore_hp' || kind === 'buff' || kind === 'shield' || kind === 'barrier' || kind === 'ward' || kind === 'refresh' || kind === 'extra_action') {
    return isAlly || explicitEnemies;
  }
  if (kind === 'cleanse' || kind === 'dispel' || kind === 'purify') return isAlly || explicitEnemies;
  if (kind === 'damage' || kind === 'aoe_damage' || kind === 'magic_damage' || kind === 'direct_damage' || kind === 'drain' || kind === 'life_drain' || kind === 'siphon' || kind === 'debuff') {
    return !isAlly || explicitAllies;
  }
  if (kind === 'status' || kind === 'apply_status') {
    const statusName = readStr(effect, ['status', 'statusEffect', 'statusType'], '').toLowerCase();
    const isNeg = NEGATIVE_STATUSES.has(statusName);
    return isNeg ? !isAlly || explicitAllies : isAlly || explicitEnemies;
  }
  return false;
}

export function previewSpellCast(
  state: GameState,
  playerId: PlayerId,
  spellOrId: string | SpellDefinition,
  targetCoord: HexCoord,
  options: CastSpellOptions = {},
): SpellPrediction {
  const spell = resolveSpellDef(options.catalog?.spells, spellOrId);
  const spellId = spell ? readStr(spell, ['id'], '') : typeof spellOrId === 'string' ? spellOrId : '';
  const validation = canCastSpell(state, playerId, spellOrId, targetCoord, options);
  if (!spell) {
    return { spellId, casterId: playerId, targetCoord, affectedHexes: [], unitImpacts: [], totalExpectedDamage: 0, totalExpectedHealing: 0, affectedEnemies: 0, affectedAllies: 0, terrainChanges: [], canCast: false, reason: validation.reason };
  }
  const effects = extractEffects(spell);
  const affectedHexes = getSpellAffectedHexes(state, targetCoord, getSpellRadius(spell, effects));
  const origin = getCasterOrigin(state, playerId, options.casterUnitId);
  const casterTile = origin.coord ? getTileAtCoord(state, origin.coord) : undefined;
  const casterTerrain = casterTile ? resolveTerrain(options.catalog?.terrains, getTileTerrainType(casterTile)) : undefined;
  const casterMagicBonus = readNum(casterTerrain, ['magicBonus', 'magicAttackBonus'], 0);
  const spellElement = readStr(spell, ['element', 'elementType'], 'arcane') as ElementType;

  const unitImpacts: SpellPreviewUnitImpact[] = [];
  const terrainChanges: Array<{ coord: HexCoord; from: TerrainType; to: TerrainType }> = [];
  let totalExpectedDamage = 0;
  let totalExpectedHealing = 0;
  let affectedEnemies = 0;
  let affectedAllies = 0;

  for (const hex of affectedHexes) {
    const tile = getTileAtCoord(state, hex);
    if (!tile) continue;
    const terrain = getTileTerrainType(tile);
    for (const effect of effects) {
      const kind = getEffectKind(effect);
      if (kind === 'terrain' || kind === 'transform_terrain' || kind === 'terraform') {
        const to = readStr(effect, ['terrain', 'terrainType', 'targetTerrain'], terrain) as TerrainType;
        if (to !== terrain) terrainChanges.push({ coord: hex, from: terrain, to });
      }
    }
    const unit = getUnitAt(state, hex);
    if (!unit) continue;
    const isAlly = getUnitOwnerId(unit) === playerId;
    const def = resolveCreature(options.catalog?.creatures, readStr(unit, ['definitionId', 'creatureId', 'defId'], ''));
    const tDef = resolveTerrain(options.catalog?.terrains, terrain);
    let minDamage = 0;
    let maxDamage = 0;
    let expectedDamage = 0;
    let expectedHealing = 0;
    let cleansedCount = 0;
    let elementalMultiplier = 1.0;
    const appliedStatuses: StatusEffectType[] = [];

    for (const effect of effects) {
      const kind = getEffectKind(effect);
      if (!effectTargetsUnit(kind, effect, isAlly)) continue;
      const power = readNum(effect, ['amount', 'value', 'power', 'damage', 'healing', 'potency'], 0);
      if (kind === 'damage' || kind === 'aoe_damage' || kind === 'magic_damage' || kind === 'direct_damage' || kind === 'drain' || kind === 'life_drain' || kind === 'siphon') {
        const elem = readStr(effect, ['element', 'elementType'], spellElement) as ElementType;
        const est = computeSpellDamageBounds(Math.max(1, power), elem, casterMagicBonus, unit, def, tDef);
        minDamage += Math.max(0, est.min - est.shieldAmount);
        maxDamage += Math.max(0, est.max - est.shieldAmount);
        expectedDamage += Math.max(0, est.expected - est.shieldAmount);
        elementalMultiplier = est.elementalMultiplier;
      } else if (kind === 'heal' || kind === 'aoe_heal' || kind === 'restore_hp') {
        const missing = Math.max(0, getUnitMaxHp(unit, def) - getUnitHp(unit));
        expectedHealing += Math.min(missing, Math.max(0, power));
      } else if (kind === 'cleanse' || kind === 'dispel' || kind === 'purify') {
        cleansedCount += getUnitStatuses(unit).filter((s) => NEGATIVE_STATUSES.has(readStr(s, ['type', 'kind', 'id'], '').toLowerCase())).length;
      }
      const statusName = readStr(effect, ['status', 'statusEffect', 'statusType'], '') as StatusEffectType | '';
      if (statusName) appliedStatuses.push(statusName);
    }
    if (expectedDamage > 0 || expectedHealing > 0 || appliedStatuses.length > 0 || cleansedCount > 0) {
      if (isAlly) affectedAllies += 1;
      else affectedEnemies += 1;
      totalExpectedDamage += expectedDamage;
      totalExpectedHealing += expectedHealing;
      unitImpacts.push({
        unitId: getUnitIdentifier(unit),
        coord: hex,
        minDamage,
        maxDamage,
        expectedDamage,
        expectedHealing,
        estimatedKill: expectedDamage >= getUnitHp(unit),
        appliedStatuses,
        cleansedCount,
        elementalMultiplier,
      });
    }
  }
  return {
    spellId,
    casterId: playerId,
    targetCoord,
    affectedHexes,
    unitImpacts,
    totalExpectedDamage,
    totalExpectedHealing,
    affectedEnemies,
    affectedAllies,
    terrainChanges,
    canCast: validation.canCast,
    reason: validation.reason,
  };
}

function applyStatusToUnit(
  unit: UnitInstance,
  statusType: StatusEffectType,
  duration: number,
  potency: number,
  sourcePlayerId: PlayerId,
): void {
  const statuses = getUnitStatuses(unit);
  const existing = statuses.find((s) => readStr(s, ['type', 'kind', 'id'], '').toLowerCase() === String(statusType).toLowerCase());
  if (existing) {
    setField(existing, ['duration', 'remainingTurns', 'turns'], Math.max(readNum(existing, ['duration', 'remainingTurns'], 0), duration));
    setField(existing, ['potency', 'value', 'power'], Math.max(readNum(existing, ['potency', 'value'], 0), potency));
    return;
  }
  const instance = {
    type: statusType,
    duration,
    remainingTurns: duration,
    potency,
    sourcePlayerId,
  } as unknown as StatusEffectInstance;
  statuses.push(instance);
  if (!Array.isArray(asRecord(unit).statuses) && !Array.isArray(asRecord(unit).statusEffects)) {
    asRecord(unit).statuses = statuses;
  }
}

function absorbWithShields(unit: UnitInstance, incoming: number): { remaining: number; absorbed: number } {
  let remaining = incoming;
  let absorbed = 0;
  const statuses = getUnitStatuses(unit);
  for (let i = statuses.length - 1; i >= 0 && remaining > 0; i -= 1) {
    const name = readStr(statuses[i], ['type', 'kind', 'id'], '').toLowerCase();
    if (name !== 'shield' && name !== 'ward' && name !== 'aegis' && name !== 'fortify') continue;
    const shieldVal = Math.max(0, readNum(statuses[i], ['potency', 'value', 'power'], 4));
    const take = Math.min(remaining, shieldVal);
    remaining -= take;
    absorbed += take;
    const left = shieldVal - take;
    if (left <= 0) statuses.splice(i, 1);
    else setField(statuses[i], ['potency', 'value', 'power'], left);
  }
  return { remaining, absorbed };
}

function summonUnitFromSpell(
  state: GameState,
  playerId: PlayerId,
  creatureDef: CreatureDefinition,
  coord: HexCoord,
  canActImmediately: boolean,
): UnitId {
  const existing = getUnits(state);
  const id = `summon_${playerId}_${getTurnNumber(state)}_${existing.length + 1}` as UnitId;
  const statsRec = asRecord(asRecord(creatureDef).stats ?? creatureDef);
  const maxHp = readNum(statsRec, ['maxHp', 'hp'], 20);
  const movement = readNum(statsRec, ['movement', 'move', 'speed'], 3);
  const statuses: StatusEffectInstance[] = [];
  const template = existing[0] ? asRecord(existing[0]) : undefined;
  const created: Record<string, unknown> = {
    id,
    definitionId: readStr(creatureDef, ['id'], ''),
    ownerId: playerId,
    factionId: readStr(creatureDef, ['factionId', 'faction'], ''),
    coord: { q: coord.q, r: coord.r },
    hp: maxHp,
    maxHp,
    attack: readNum(statsRec, ['attack'], 8),
    defense: readNum(statsRec, ['defense'], 3),
    movement,
    movementRemaining: canActImmediately ? movement : 0,
    range: readNum(statsRec, ['range', 'attackRange'], 1),
    minRange: readNum(statsRec, ['minRange'], 1),
    level: 1,
    xp: 0,
    hasMoved: !canActImmediately,
    hasAttacked: !canActImmediately,
    isDefending: false,
    isSovereign: false,
    statuses,
  };
  if (template && 'creatureId' in template) created.creatureId = created.definitionId;
  if (template && 'playerId' in template) created.playerId = playerId;
  if (template && 'currentHp' in template) created.currentHp = maxHp;
  if (template && 'statusEffects' in template) created.statusEffects = statuses;

  const rawUnits = asRecord(state).units;
  if (Array.isArray(rawUnits)) rawUnits.push(created as unknown as UnitInstance);
  else if (rawUnits && typeof rawUnits === 'object') (rawUnits as Record<string, UnitInstance>)[id] = created as unknown as UnitInstance;
  setTileOccupant(getTileAtCoord(state, coord), id);
  return id;
}

export function castSpell(
  state: GameState,
  playerId: PlayerId,
  spellOrId: string | SpellDefinition,
  targetCoord: HexCoord,
  options: CastSpellOptions = {},
): SpellResolutionResult {
  const spell = resolveSpellDef(options.catalog?.spells, spellOrId);
  const spellId = spell ? readStr(spell, ['id'], '') : typeof spellOrId === 'string' ? spellOrId : '';
  const validation = canCastSpell(state, playerId, spellOrId, targetCoord, options);
  if (!spell || !validation.canCast) {
    return {
      success: false,
      reason: validation.reason ?? 'Cannot cast spell.',
      spellId,
      casterId: playerId,
      targetCoord,
      manaSpent: 0,
      cooldownApplied: 0,
      affectedHexes: [],
      unitOutcomes: [],
      summonedUnitIds: [],
      teleportedUnitIds: [],
      terrainChanges: [],
      manaDelta: 0,
      defeatedUnitIds: [],
      events: [],
    };
  }

  const player = findPlayer(state, playerId)!;
  const turn = getTurnNumber(state);
  const { rng, sync } = resolveRng(state, options.rng);
  const manaSpent = options.ignoreManaCost ? 0 : validation.manaCost;
  if (manaSpent > 0) {
    setField(player, ['mana', 'currentMana'], Math.max(0, readNum(player, ['mana', 'currentMana'], 0) - manaSpent));
  }
  const cooldownApplied = options.ignoreCooldown ? 0 : readNum(spell, ['cooldown', 'cooldownTurns'], 0);
  if (cooldownApplied > 0) getCooldownMap(player)[spellId] = cooldownApplied;

  const effects = extractEffects(spell);
  const affectedHexes = getSpellAffectedHexes(state, targetCoord, getSpellRadius(spell, effects));
  const origin = getCasterOrigin(state, playerId, options.casterUnitId);
  const casterTile = origin.coord ? getTileAtCoord(state, origin.coord) : undefined;
  const casterTerrain = casterTile ? resolveTerrain(options.catalog?.terrains, getTileTerrainType(casterTile)) : undefined;
  const casterMagicBonus = readNum(casterTerrain, ['magicBonus', 'magicAttackBonus'], 0);
  const spellElement = readStr(spell, ['element', 'elementType'], 'arcane') as ElementType;
  const critChance = getGameConstant(['SPELL_CRIT_CHANCE', 'BASE_CRIT_CHANCE'], 0.08);

  const events: GameEvent[] = [
    makeEvent('spell_cast', turn, { playerId, spellId, targetCoord, manaSpent, affectedHexes }),
  ];
  const unitOutcomes: SpellUnitOutcome[] = [];
  const summonedUnitIds: UnitId[] = [];
  const teleportedUnitIds: UnitId[] = [];
  const terrainChanges: Array<{ coord: HexCoord; from: TerrainType; to: TerrainType }> = [];
  const defeatedUnitIds: UnitId[] = [];
  let manaDelta = -manaSpent;
  let totalDrainHeal = 0;

  for (const hex of affectedHexes) {
    const tile = getTileAtCoord(state, hex);
    if (!tile) continue;
    const terrain = getTileTerrainType(tile);
    for (const effect of effects) {
      const kind = getEffectKind(effect);
      if (kind === 'terrain' || kind === 'transform_terrain' || kind === 'terraform') {
        const to = readStr(effect, ['terrain', 'terrainType', 'targetTerrain'], terrain) as TerrainType;
        if (to !== terrain) {
          setField(tile, ['terrain', 'terrainType'], to);
          terrainChanges.push({ coord: hex, from: terrain, to });
          events.push(makeEvent('terrain_changed', turn, { coord: hex, from: terrain, to, spellId }));
        }
      } else if (kind === 'summon' || kind === 'conjure') {
        if (!getUnitAt(state, hex)) {
          const cDef = resolveCreature(options.catalog?.creatures, readStr(effect, ['creatureId', 'summonCreatureId', 'unitDefId'], ''));
          if (cDef) {
            const uid = summonUnitFromSpell(state, playerId, cDef, hex, readBool(effect, ['canActImmediately'], false));
            summonedUnitIds.push(uid);
            events.push(makeEvent('unit_summoned', turn, { playerId, unitId: uid, coord: hex, spellId }));
          }
        }
      } else if (kind === 'teleport' || kind === 'blink') {
        const dest = options.secondaryTargetCoord ?? hex;
        const mover = options.secondaryTargetCoord ? getUnitAt(state, hex) : origin.unit;
        const destTile = getTileAtCoord(state, dest);
        if (mover && getUnitOwnerId(mover) === playerId && destTile && !getUnitAt(state, dest)) {
          const prevCoord = getUnitCoord(mover);
          setTileOccupant(getTileAtCoord(state, prevCoord), null);
          setField(mover, ['coord', 'position'], { q: dest.q, r: dest.r });
          const uid = getUnitIdentifier(mover);
          setTileOccupant(destTile, uid);
          teleportedUnitIds.push(uid);
          events.push(makeEvent('unit_teleported', turn, { unitId: uid, from: prevCoord, to: dest, spellId }));
        }
      } else if (kind === 'mana' || kind === 'restore_mana') {
        const gain = readNum(effect, ['amount', 'value', 'power'], 0);
        if (gain !== 0 && hexToKey(hex) === hexToKey(targetCoord)) {
          setField(player, ['mana', 'currentMana'], Math.max(0, readNum(player, ['mana', 'currentMana'], 0) + gain));
          manaDelta += gain;
          events.push(makeEvent('mana_changed', turn, { playerId, delta: gain, spellId }));
        }
      }
    }

    const unit = getUnitAt(state, hex);
    if (!unit) continue;
    const isAlly = getUnitOwnerId(unit) === playerId;
    const def = resolveCreature(options.catalog?.creatures, readStr(unit, ['definitionId', 'creatureId', 'defId'], ''));
    const tDef = resolveTerrain(options.catalog?.terrains, getTileTerrainType(tile));
    const outcome: SpellUnitOutcome = {
      unitId: getUnitIdentifier(unit),
      coord: hex,
      damageDealt: 0,
      healingDone: 0,
      shieldAbsorbed: 0,
      isCritical: false,
      defeated: false,
      appliedStatuses: [],
      cleansedStatuses: [],
      elementalMultiplier: 1.0,
    };

    for (const effect of effects) {
      const kind = getEffectKind(effect);
      if (!effectTargetsUnit(kind, effect, isAlly)) continue;
      const power = readNum(effect, ['amount', 'value', 'power', 'damage', 'healing', 'potency'], 0);
      if (kind === 'damage' || kind === 'aoe_damage' || kind === 'magic_damage' || kind === 'direct_damage' || kind === 'drain' || kind === 'life_drain' || kind === 'siphon') {
        const elem = readStr(effect, ['element', 'elementType'], spellElement) as ElementType;
        const bounds = computeSpellDamageBounds(Math.max(1, power), elem, casterMagicBonus, unit, def, tDef);
        const isCrit = rng.chance(critChance);
        const rolled = rng.nextInt(bounds.min, bounds.max);
        const rawDamage = isCrit ? Math.round(rolled * 1.5) : rolled;
        const { remaining, absorbed } = absorbWithShields(unit, rawDamage);
        const nextHp = Math.max(0, getUnitHp(unit) - remaining);
        setField(unit, ['hp', 'currentHp'], nextHp);
        outcome.damageDealt += remaining;
        outcome.shieldAbsorbed += absorbed;
        outcome.isCritical = outcome.isCritical || isCrit;
        outcome.elementalMultiplier = bounds.elementalMultiplier;
        if (kind === 'drain' || kind === 'life_drain' || kind === 'siphon') {
          totalDrainHeal += Math.max(1, Math.round(remaining * readNum(effect, ['drainRatio', 'lifestealRatio'], 0.5)));
        }
        if (nextHp <= 0 && !outcome.defeated) {
          outcome.defeated = true;
          setTileOccupant(tile, null);
          defeatedUnitIds.push(outcome.unitId);
          events.push(makeEvent('unit_defeated', turn, { unitId: outcome.unitId, ownerId: getUnitOwnerId(unit), killerPlayerId: playerId, coord: hex, spellId }));
        }
      } else if (kind === 'heal' || kind === 'aoe_heal' || kind === 'restore_hp') {
        const curHp = getUnitHp(unit);
        const maxHp = getUnitMaxHp(unit, def);
        const healed = Math.min(Math.max(0, maxHp - curHp), Math.max(0, power));
        if (healed > 0) {
          setField(unit, ['hp', 'currentHp'], curHp + healed);
          outcome.healingDone += healed;
        }
      } else if (kind === 'cleanse' || kind === 'dispel' || kind === 'purify') {
        const statuses = getUnitStatuses(unit);
        for (let i = statuses.length - 1; i >= 0; i -= 1) {
          const name = readStr(statuses[i], ['type', 'kind', 'id'], '') as StatusEffectType;
          if (NEGATIVE_STATUSES.has(String(name).toLowerCase())) {
            statuses.splice(i, 1);
            outcome.cleansedStatuses.push(name);
          }
        }
      } else if (kind === 'refresh' || kind === 'extra_action') {
        setField(unit, ['hasMoved'], false);
        setField(unit, ['hasAttacked', 'hasActed'], false);
        setField(unit, ['movementRemaining'], readNum(unit, ['movement'], 3));
      }
      const statusName = readStr(effect, ['status', 'statusEffect', 'statusType'], '') as StatusEffectType | '';
      if (statusName && !outcome.defeated) {
        const duration = Math.max(1, readNum(effect, ['duration', 'turns'], 2));
        const potency = Math.max(1, readNum(effect, ['potency', 'statusPotency', 'amount', 'value'], 3));
        applyStatusToUnit(unit, statusName, duration, potency, playerId);
        outcome.appliedStatuses.push(statusName);
      }
    }
    if (outcome.damageDealt > 0 || outcome.healingDone > 0 || outcome.shieldAbsorbed > 0 || outcome.appliedStatuses.length > 0 || outcome.cleansedStatuses.length > 0) {
      unitOutcomes.push(outcome);
    }
  }

  if (totalDrainHeal > 0 && origin.unit && getUnitHp(origin.unit) > 0) {
    const def = resolveCreature(options.catalog?.creatures, readStr(origin.unit, ['definitionId', 'creatureId', 'defId'], ''));
    const curHp = getUnitHp(origin.unit);
    const healed = Math.min(Math.max(0, getUnitMaxHp(origin.unit, def) - curHp), totalDrainHeal);
    if (healed > 0) {
      setField(origin.unit, ['hp', 'currentHp'], curHp + healed);
      events.push(makeEvent('unit_healed', turn, { unitId: getUnitIdentifier(origin.unit), amount: healed, spellId }));
    }
  }

  const statsRec = asRecord(asRecord(player).stats);
  if ('spellsCast' in statsRec && typeof statsRec.spellsCast === 'number') statsRec.spellsCast += 1;
  sync();

  return {
    success: true,
    spellId,
    casterId: playerId,
    casterUnitId: origin.unit ? getUnitIdentifier(origin.unit) : undefined,
    targetCoord,
    manaSpent,
    cooldownApplied,
    affectedHexes,
    unitOutcomes,
    summonedUnitIds,
    teleportedUnitIds,
    terrainChanges,
    manaDelta,
    defeatedUnitIds,
    events,
  };
}

