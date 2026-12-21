/**
 * Autonomous offline 3-tier tactical AI (Easy / Normal / Hard) for Sovereigns of the Arcane.
 * Pure headless module using deterministic seeded PRNG with zero hidden resource cheats.
 */

import { createRng, hashSeed, type SeededRng } from '../core/rng';
import { getFactionSpells, getSpellById } from '../data/spells';
import { getElementalMultiplier } from '../engine/combat';
import * as gameStateModule from '../engine/gameState';
import {
  checkVictoryConditions,
  cloneGameState,
  dispatchAction,
  getPlayers,
  predictUnitCombat,
} from '../engine/gameState';
import { compareHexCoords, hexDistance, hexToKey } from '../engine/hexMath';
import type { CreatureDefinition, ElementType, SpellDefinition } from '../types/content';
import type { GameAction, GameEvent, GameState, HexCoord, PlayerId, UnitId, UnitInstance } from '../types/game';
import * as aiProfilesModule from './aiProfiles';
import { normalizeAiDifficulty, type AiBehaviorConfig, type AiDifficulty } from './aiProfiles';
import {
  asRecord,
  buildTacticalContext,
  canUnitAct,
  canUnitMove,
  getFriendlySummonCoords,
  getPlayerDifficulty,
  getPlayerFaction,
  getSummonableFactionCreatures,
  getTerrainStats,
  getTileStructure,
  getTileTerrainType,
  getUnitAttackRange,
  getUnitCoord,
  getUnitDef,
  getUnitElement,
  getUnitHp,
  getUnitHpRatio,
  getUnitId,
  getUnitMaxHp,
  getUnitMovementType,
  isSovereignUnit,
  readBool,
  readCoord,
  readNum,
  readStr,
  type TacticalContext,
} from './evaluator';

export { normalizeAiDifficulty, type AiDifficulty } from './aiProfiles';

export type AiActionKind =
  | 'evolve'
  | 'capture'
  | 'attack'
  | 'cast_spell'
  | 'summon'
  | 'move'
  | 'defend'
  | 'end_turn';

export interface AiDecisionOptions {
  difficulty?: AiDifficulty | string;
  seed?: number | string;
  excludedSignatures?: ReadonlySet<string>;
  stepIndex?: number;
}

export interface AiTurnOptions extends AiDecisionOptions {
  maxActions?: number;
}

export interface ScoredAction {
  kind: AiActionKind;
  payload: Record<string, unknown>;
  action: GameAction;
  score: number;
  signature: string;
  reason: string;
}

export interface AiTurnResult {
  state: GameState;
  actions: GameAction[];
  events: GameEvent[];
  playerId: PlayerId;
  difficulty: AiDifficulty;
  endedTurn: boolean;
  actionsTaken: number;
}

interface DifficultyTuning {
  noiseSpan: number;
  topK: number;
  lookaheadWeight: number;
  retreatThreshold: number;
  sovereignGuardWeight: number;
  counterWeight: number;
  terrainWeight: number;
  focusFireWeight: number;
  manaReserve: number;
  evolvePriority: number;
  spellThreshold: number;
}

type AnyFn = (...args: unknown[]) => unknown;

const ACTION_TYPE_VARIANTS: Record<AiActionKind, readonly string[]> = {
  move: ['move', 'MOVE_UNIT', 'MOVE', 'move_unit', 'moveUnit'],
  attack: ['attack', 'ATTACK_UNIT', 'ATTACK', 'attack_unit', 'attackUnit'],
  summon: ['summon', 'SUMMON_CREATURE', 'SUMMON_UNIT', 'SUMMON', 'summon_creature', 'summonUnit'],
  capture: ['capture', 'CAPTURE_STRUCTURE', 'CAPTURE', 'capture_structure', 'captureStructure'],
  cast_spell: ['cast_spell', 'CAST_SPELL', 'castSpell', 'SPELL', 'spell'],
  evolve: ['evolve', 'EVOLVE_UNIT', 'EVOLVE', 'evolve_unit', 'evolveUnit'],
  defend: ['defend', 'DEFEND_UNIT', 'DEFEND', 'defend_unit', 'defendUnit'],
  end_turn: ['end_turn', 'END_TURN', 'endTurn'],
};

const resolvedActionTypes: Partial<Record<AiActionKind, string>> = {};

function getModuleFn(mod: unknown, name: string): AnyFn | null {
  const rec = asRecord(mod);
  const fn = rec ? rec[name] : undefined;
  return typeof fn === 'function' ? (fn as AnyFn) : null;
}

function resolveAiProfile(difficulty: AiDifficulty): AiBehaviorConfig {
  const getter =
    getModuleFn(aiProfilesModule, 'getAiProfile') ??
    getModuleFn(aiProfilesModule, 'getAiBehaviorConfig') ??
    getModuleFn(aiProfilesModule, 'getProfileForDifficulty');
  if (getter) {
    const result = getter(difficulty);
    if (asRecord(result)) return result as AiBehaviorConfig;
  }
  const rec = asRecord(aiProfilesModule);
  const map = asRecord(rec?.AI_PROFILES ?? rec?.AI_BEHAVIOR_PROFILES ?? rec?.profiles);
  if (map && asRecord(map[difficulty])) return map[difficulty] as AiBehaviorConfig;
  return { difficulty } as unknown as AiBehaviorConfig;
}

function extractTuning(difficulty: AiDifficulty, profile: AiBehaviorConfig): DifficultyTuning {
  const base: Record<AiDifficulty, DifficultyTuning> = {
    easy: {
      noiseSpan: 26,
      topK: 3,
      lookaheadWeight: 0.35,
      retreatThreshold: 0.14,
      sovereignGuardWeight: 0.45,
      counterWeight: 0.25,
      terrainWeight: 0.45,
      focusFireWeight: 0.4,
      manaReserve: 0,
      evolvePriority: 55,
      spellThreshold: 22,
    },
    normal: {
      noiseSpan: 6,
      topK: 2,
      lookaheadWeight: 0.8,
      retreatThreshold: 0.34,
      sovereignGuardWeight: 1.0,
      counterWeight: 0.85,
      terrainWeight: 1.0,
      focusFireWeight: 1.0,
      manaReserve: 12,
      evolvePriority: 95,
      spellThreshold: 26,
    },
    hard: {
      noiseSpan: 0.25,
      topK: 1,
      lookaheadWeight: 1.15,
      retreatThreshold: 0.42,
      sovereignGuardWeight: 1.45,
      counterWeight: 1.35,
      terrainWeight: 1.3,
      focusFireWeight: 1.35,
      manaReserve: 18,
      evolvePriority: 120,
      spellThreshold: 30,
    },
  };
  const b = base[difficulty];
  return {
    noiseSpan: readNum(profile, ['noiseSpan', 'randomness', 'scoreJitter'], b.noiseSpan),
    topK: Math.max(1, Math.round(readNum(profile, ['topK', 'candidatePool'], b.topK))),
    lookaheadWeight: readNum(profile, ['lookaheadWeight', 'tacticalDepth'], b.lookaheadWeight),
    retreatThreshold: readNum(profile, ['retreatThreshold', 'retreatHpRatio'], b.retreatThreshold),
    sovereignGuardWeight: readNum(profile, ['sovereignGuardWeight', 'sovereignDefenseWeight'], b.sovereignGuardWeight),
    counterWeight: readNum(profile, ['counterWeight', 'counterSummonWeight'], b.counterWeight),
    terrainWeight: readNum(profile, ['terrainWeight', 'terrainEvaluationWeight'], b.terrainWeight),
    focusFireWeight: readNum(profile, ['focusFireWeight'], b.focusFireWeight),
    manaReserve: readNum(profile, ['manaReserve', 'spellManaReserve'], b.manaReserve),
    evolvePriority: readNum(profile, ['evolvePriority'], b.evolvePriority),
    spellThreshold: readNum(profile, ['spellThreshold'], b.spellThreshold),
  };
}

function resolveActivePlayerId(state: GameState, explicitId?: PlayerId): PlayerId {
  if (explicitId) return explicitId;
  const direct = readStr(state, ['activePlayerId', 'currentPlayerId'], '');
  if (direct) return direct as PlayerId;
  const players = getPlayers(state);
  const idx = readNum(state, ['activePlayerIndex', 'currentPlayerIndex', 'turnPlayerIndex'], 0);
  const player = players[idx] ?? players[0];
  return (player ? readStr(player, ['id', 'playerId'], 'player_1') : 'player_1') as PlayerId;
}

function isMatchFinished(state: GameState): boolean {
  if (readBool(state, ['isGameOver', 'gameOver', 'finished'], false)) return true;
  if (readStr(state, ['winnerId', 'winner'], '').length > 0) return true;
  const phase = readStr(state, ['phase', 'status'], '').toLowerCase();
  if (phase === 'finished' || phase === 'ended' || phase === 'game_over') return true;
  const check = asRecord(checkVictoryConditions(state));
  if (!check) return false;
  return (
    readBool(check, ['isOver', 'gameOver', 'hasWinner', 'ended', 'isVictory'], false) ||
    readStr(check, ['winnerId', 'winner'], '').length > 0
  );
}

function createDecisionRng(state: GameState, playerId: PlayerId, stepIndex: number, seed?: number | string): SeededRng {
  const turn = readNum(state, ['turn', 'turnNumber', 'round'], 1);
  const stateSeed = readNum(state, ['seed', 'rngSeed'], readNum(asRecord(state)?.rngState, ['seed', 'state'], 1337));
  const base = seed !== undefined ? String(seed) : String(stateSeed);
  return createRng(hashSeed(`${base}:t${turn}:p${playerId}:s${stepIndex}`));
}

function buildAction(kind: AiActionKind, payload: Record<string, unknown>, typeOverride?: string): GameAction {
  const type = typeOverride ?? resolvedActionTypes[kind] ?? ACTION_TYPE_VARIANTS[kind][0];
  return { type, ...payload } as unknown as GameAction;
}

function extractActionResult(
  raw: unknown,
  fallbackState: GameState,
): { ok: boolean; state: GameState; events: GameEvent[] } {
  const rec = asRecord(raw);
  if (!rec) return { ok: false, state: fallbackState, events: [] };
  const ok =
    typeof rec.ok === 'boolean'
      ? rec.ok
      : typeof rec.success === 'boolean'
        ? rec.success
        : typeof rec.valid === 'boolean'
          ? rec.valid
          : rec.state !== undefined && !rec.error;
  const nextState = (rec.state ?? rec.nextState ?? fallbackState) as GameState;
  const events = Array.isArray(rec.events) ? (rec.events as GameEvent[]) : [];
  return { ok, state: nextState, events };
}

function probeAndDispatch(
  state: GameState,
  kind: AiActionKind,
  payload: Record<string, unknown>,
): { ok: boolean; action: GameAction; state: GameState; events: GameEvent[] } {
  const preferred = resolvedActionTypes[kind];
  const variants = preferred ? [preferred, ...ACTION_TYPE_VARIANTS[kind].filter((v) => v !== preferred)] : ACTION_TYPE_VARIANTS[kind];
  for (const typeName of variants) {
    const action = buildAction(kind, payload, typeName);
    try {
      const cloned = cloneGameState(state);
      const res = extractActionResult(dispatchAction(cloned, action), cloned);
      if (res.ok) {
        resolvedActionTypes[kind] = typeName;
        return { ok: true, action, state: res.state, events: res.events };
      }
    } catch {
      // Try next dialect variant
    }
    if (preferred && typeName === preferred) break;
  }
  return { ok: false, action: buildAction(kind, payload), state, events: [] };
}

function extractCoords(raw: unknown): HexCoord[] {
  const out: HexCoord[] = [];
  const seen = new Set<string>();
  const push = (c: HexCoord | null) => {
    if (!c) return;
    const k = hexToKey(c);
    if (seen.has(k)) return;
    seen.add(k);
    out.push(c);
  };
  if (Array.isArray(raw)) {
    for (const item of raw) push(readCoord(item));
  } else if (raw instanceof Map) {
    for (const val of raw.values()) push(readCoord(val));
  } else if (asRecord(raw)) {
    for (const val of Object.values(raw as Record<string, unknown>)) push(readCoord(val));
  }
  return out.sort(compareHexCoords);
}

function getUnitPower(unit: UnitInstance): number {
  const def = getUnitDef(unit);
  const atk = readNum(unit, ['attack', 'atk', 'power'], def ? readNum(def, ['attack', 'atk'], 10) : 10);
  const maxHp = getUnitMaxHp(unit);
  const level = readNum(unit, ['level'], 1);
  return (isSovereignUnit(unit) ? 185 : 28) + maxHp * 0.55 + atk * 1.45 + level * 7;
}

function resolveFallbackObjective(ctx: TacticalContext): HexCoord | null {
  if (ctx.primaryTargetCoord) return ctx.primaryTargetCoord;
  if (ctx.capturableStructures.length > 0) {
    const origin = ctx.friendlySovereign ? getUnitCoord(ctx.friendlySovereign) : { q: 0, r: 0 };
    const sorted = [...ctx.capturableStructures].sort(
      (a, b) => hexDistance(origin, a.coord) - hexDistance(origin, b.coord),
    );
    return sorted[0].coord;
  }
  const origin = ctx.friendlySovereign ? getUnitCoord(ctx.friendlySovereign) : { q: 0, r: 0 };
  let farthest: HexCoord | null = null;
  let bestDist = -1;
  for (const tile of ctx.tileByKey.values()) {
    const c = readCoord(tile);
    if (!c) continue;
    const d = hexDistance(origin, c);
    if (d > bestDist) {
      bestDist = d;
      farthest = c;
    }
  }
  return farthest;
}

function estimateCombat(state: GameState, attacker: UnitInstance, defender: UnitInstance) {
  const pred = asRecord(predictUnitCombat(state, getUnitId(attacker), getUnitId(defender)));
  const elemMult = getElementalMultiplier(getUnitElement(attacker), getUnitElement(defender));
  if (pred) {
    const dmg = readNum(pred, ['expectedDamage', 'attackerDamage', 'damage', 'maxDamage'], 10);
    const counter = readNum(pred, ['expectedCounterDamage', 'counterDamage', 'defenderDamage', 'counterattackDamage'], 0);
    const defDies = readBool(pred, ['defenderWillDie', 'canKill', 'lethal'], dmg >= getUnitHp(defender));
    const atkDies = readBool(pred, ['attackerWillDie', 'attackerLethal'], counter >= getUnitHp(attacker));
    return { dmg, counter, defDies, atkDies, elemMult: readNum(pred, ['elementalMultiplier'], elemMult) };
  }
  const defA = getUnitDef(attacker);
  const defD = getUnitDef(defender);
  const atk = readNum(attacker, ['attack', 'atk'], defA ? readNum(defA, ['attack'], 10) : 10);
  const def = readNum(defender, ['defense', 'def'], defD ? readNum(defD, ['defense'], 4) : 4);
  const dmg = Math.max(2, Math.round((atk - def * 0.45) * elemMult));
  const counter = hexDistance(getUnitCoord(attacker), getUnitCoord(defender)) <= getUnitAttackRange(defender).max ? Math.round(dmg * 0.45) : 0;
  return {
    dmg,
    counter,
    defDies: dmg >= getUnitHp(defender),
    atkDies: counter >= getUnitHp(attacker),
    elemMult,
  };
}

function collectEvolutionsAndCaptures(
  ctx: TacticalContext,
  tuning: DifficultyTuning,
  out: ScoredAction[],
): void {
  const checkEvolve = getModuleFn(gameStateModule, 'checkEvolutionEligibility');
  const checkCapture = getModuleFn(gameStateModule, 'canCaptureStructure');
  for (const unit of ctx.friendlyUnits) {
    const unitId = getUnitId(unit);
    const coord = getUnitCoord(unit);
    if (checkEvolve) {
      try {
        const res = checkEvolve.length >= 3 ? checkEvolve(ctx.state, ctx.playerId, unitId) : checkEvolve(ctx.state, unitId);
        const eligible = typeof res === 'boolean' ? res : readBool(res, ['canEvolve', 'eligible', 'ok', 'valid'], false);
        if (eligible) {
          const payload = { playerId: ctx.playerId, unitId };
          out.push({
            kind: 'evolve',
            payload,
            action: buildAction('evolve', payload),
            score: tuning.evolvePriority + getUnitPower(unit) * 0.25,
            signature: `evolve:${unitId}`,
            reason: 'Evolve veteran creature',
          });
        }
      } catch {
        // Ignore unsupported check
      }
    }
    if (!canUnitAct(unit)) continue;
    const tile = ctx.tileByKey.get(hexToKey(coord));
    const struct = tile ? getTileStructure(tile) : null;
    if (!struct || struct.ownerId === ctx.playerId) continue;
    let canCap = true;
    if (checkCapture) {
      try {
        const res = checkCapture.length >= 3 ? checkCapture(ctx.state, ctx.playerId, unitId) : checkCapture(ctx.state, unitId);
        canCap = typeof res === 'boolean' ? res : readBool(res, ['canCapture', 'valid', 'ok'], true);
      } catch {
        canCap = true;
      }
    }
    if (canCap) {
      const payload = { playerId: ctx.playerId, unitId, coord, targetCoord: coord };
      out.push({
        kind: 'capture',
        payload,
        action: buildAction('capture', payload),
        score: 72 + struct.value * 1.15 + (struct.ownerId ? 24 : 0),
        signature: `capture:${unitId}:${hexToKey(coord)}`,
        reason: `Capture ${struct.type}`,
      });
    }
  }
}

function collectAttacks(ctx: TacticalContext, tuning: DifficultyTuning, out: ScoredAction[]): void {
  const getAttackable = getModuleFn(gameStateModule, 'getAttackableHexes');
  const sovCoord = ctx.friendlySovereign ? getUnitCoord(ctx.friendlySovereign) : null;
  const turnAggro = Math.min(28, Math.max(0, ctx.turn - 8) * 1.6);
  for (const unit of ctx.friendlyUnits) {
    if (!canUnitAct(unit)) continue;
    const unitId = getUnitId(unit);
    const uCoord = getUnitCoord(unit);
    const range = getUnitAttackRange(unit);
    const coords = getAttackable ? extractCoords(getAttackable(ctx.state, unitId)) : [];
    const targets: UnitInstance[] = [];
    if (coords.length > 0) {
      for (const c of coords) {
        const occ = ctx.unitByKey.get(hexToKey(c));
        if (occ && ctx.visibleEnemies.some((e) => getUnitId(e) === getUnitId(occ))) targets.push(occ);
      }
    } else {
      for (const e of ctx.visibleEnemies) {
        const d = hexDistance(uCoord, getUnitCoord(e));
        if (d >= range.min && d <= range.max) targets.push(e);
      }
    }
    for (const enemy of targets) {
      const enemyId = getUnitId(enemy);
      const eCoord = getUnitCoord(enemy);
      const est = estimateCombat(ctx.state, unit, enemy);
      const enemyIsSov = isSovereignUnit(enemy);
      const selfIsSov = isSovereignUnit(unit);
      let score = est.dmg * 2.1 - est.counter * (selfIsSov ? 2.6 : 1.15) + turnAggro;
      if (est.defDies) score += enemyIsSov ? 1200 : 68 + getUnitPower(enemy) * 0.45;
      if (enemyIsSov) score += 42 + (1 - getUnitHpRatio(enemy)) * 65;
      if (est.atkDies && !(est.defDies && enemyIsSov)) score -= selfIsSov ? 900 : getUnitPower(unit) * 0.85;
      score += (1 - getUnitHpRatio(enemy)) * 28 * tuning.focusFireWeight;
      if (est.elemMult > 1.05) score += 14 * tuning.counterWeight;
      if (sovCoord && hexDistance(sovCoord, eCoord) <= 3) {
        score += (4 - hexDistance(sovCoord, eCoord)) * 18 * tuning.sovereignGuardWeight;
      }
      const payload = {
        playerId: ctx.playerId,
        unitId,
        attackerId: unitId,
        defenderId: enemyId,
        targetId: enemyId,
        targetUnitId: enemyId,
        targetCoord: eCoord,
        coord: eCoord,
        to: eCoord,
      };
      out.push({
        kind: 'attack',
        payload,
        action: buildAction('attack', payload),
        score,
        signature: `attack:${unitId}:${enemyId}`,
        reason: `Attack ${enemyId}`,
      });
    }
  }
}

function collectSpells(ctx: TacticalContext, tuning: DifficultyTuning, out: ScoredAction[]): void {
  const getCastable = getModuleFn(gameStateModule, 'getCastableSpells');
  const getTargets = getModuleFn(gameStateModule, 'getValidSpellTargetHexes');
  const rawSpells = getCastable ? getCastable(ctx.state, ctx.playerId) : getFactionSpells(getPlayerFaction(ctx.player));
  const spells: SpellDefinition[] = [];
  if (Array.isArray(rawSpells)) {
    for (const s of rawSpells) {
      const resolved = typeof s === 'string' ? getSpellById(s) : (s as SpellDefinition);
      if (resolved) spells.push(resolved);
    }
  }
  for (const spell of spells) {
    const spellId = readStr(spell, ['id', 'spellId'], '');
    const cost = readNum(spell, ['manaCost', 'cost'], 20);
    if (!spellId || cost > ctx.mana) continue;
    const damage = readNum(spell, ['damage', 'power', 'baseDamage'], 0);
    const heal = readNum(spell, ['heal', 'healing', 'healAmount'], 0);
    const radius = readNum(spell, ['aoeRadius', 'radius', 'areaRadius'], 0);
    const category = readStr(spell, ['category', 'kind', 'effectType', 'targetType'], '').toLowerCase();
    const isHeal = heal > 0 || category.includes('heal') || category.includes('buff') || category.includes('ally');
    const isOffense = damage > 0 || category.includes('damage') || category.includes('attack') || category.includes('debuff') || category.includes('enemy');
    let coords: HexCoord[] = [];
    if (getTargets) {
      try {
        const res = getTargets.length === 2 ? getTargets(ctx.state, spellId) : getTargets(ctx.state, ctx.playerId, spellId);
        coords = extractCoords(res);
      } catch {
        coords = [];
      }
    }
    if (coords.length === 0) {
      coords = isHeal ? ctx.friendlyUnits.map(getUnitCoord) : ctx.visibleEnemies.map(getUnitCoord);
    }
    for (const target of coords.slice(0, 32)) {
      let value = 0;
      if (isOffense) {
        for (const e of ctx.visibleEnemies) {
          if (hexDistance(target, getUnitCoord(e)) > radius) continue;
          const eff = Math.max(damage, 14);
          const kills = eff >= getUnitHp(e);
          value += eff * 2.1 + (kills ? (isSovereignUnit(e) ? 1300 : 65) : 0) + (isSovereignUnit(e) ? 35 : 0);
        }
        if (radius > 0) {
          for (const f of ctx.friendlyUnits) {
            if (hexDistance(target, getUnitCoord(f)) <= radius) value -= isSovereignUnit(f) ? 90 : 28;
          }
        }
      } else if (isHeal) {
        for (const f of ctx.friendlyUnits) {
          if (hexDistance(target, getUnitCoord(f)) > radius) continue;
          const missing = getUnitMaxHp(f) - getUnitHp(f);
          const healGain = Math.min(missing, Math.max(heal, 16));
          value += healGain * (isSovereignUnit(f) ? 3.2 : 1.7) + (heal === 0 ? 18 : 0);
        }
      } else {
        value = 26;
      }
      const needArmyPenalty = ctx.armySize <= 1 && value < 500 ? 30 : 0;
      const score = value - cost * 0.55 - needArmyPenalty;
      if (score < tuning.spellThreshold) continue;
      const targetUnit = ctx.unitByKey.get(hexToKey(target));
      const payload = {
        playerId: ctx.playerId,
        spellId,
        targetCoord: target,
        target,
        coord: target,
        targetHex: target,
        targetUnitId: targetUnit ? getUnitId(targetUnit) : undefined,
      };
      out.push({
        kind: 'cast_spell',
        payload,
        action: buildAction('cast_spell', payload),
        score,
        signature: `spell:${spellId}:${hexToKey(target)}`,
        reason: `Cast ${spellId}`,
      });
    }
  }
}

function scoreSummonCreature(def: CreatureDefinition, ctx: TacticalContext, tuning: DifficultyTuning): number {
  const cost = Math.max(1, readNum(def, ['manaCost', 'summonCost', 'cost'], 20));
  const upkeep = readNum(def, ['upkeep', 'manaUpkeep'], 2);
  const hp = readNum(def, ['maxHp', 'hp', 'baseHp'], 25);
  const atk = readNum(def, ['attack', 'atk', 'baseAttack'], 8);
  const range = readNum(def, ['maxRange', 'attackRange', 'range'], 1);
  const moveType = readStr(def, ['movementType'], 'ground');
  const elem = readStr(def, ['element'], 'arcane') as ElementType;
  let counterBonus = 0;
  let enemyTotal = 0;
  for (const [eKey, count] of Object.entries(ctx.enemyElementCounts)) {
    if (!count) continue;
    enemyTotal += count;
    counterBonus += (getElementalMultiplier(elem, eKey as ElementType) - 1) * 42 * count;
  }
  if (enemyTotal > 0) counterBonus /= enemyTotal;
  if (ctx.enemyHasFlying && (range > 1 || moveType === 'flying')) counterBonus += 16;
  if (ctx.sovereignThreatLevel > 0) counterBonus += hp * 0.4;
  const upkeepPenalty = ctx.netMana - upkeep < 0 && ctx.armySize >= 2 ? 32 : upkeep * 2.2;
  return (hp * 0.7 + atk * 2.2 + (range > 1 ? 10 : 0) + (moveType === 'flying' ? 9 : 0)) / Math.sqrt(cost) * 4.5 + counterBonus * tuning.counterWeight - upkeepPenalty;
}

function collectSummons(ctx: TacticalContext, tuning: DifficultyTuning, out: ScoredAction[]): void {
  if (ctx.armySize >= ctx.armyCap) return;
  const coords = getFriendlySummonCoords(ctx);
  if (coords.length === 0) return;
  const creatures = getSummonableFactionCreatures(getPlayerFaction(ctx.player));
  const canSummonFn = getModuleFn(gameStateModule, 'canSummonCreature');
  const objective = resolveFallbackObjective(ctx);
  const sovCoord = ctx.friendlySovereign ? getUnitCoord(ctx.friendlySovereign) : null;
  const nearestEnemy = ctx.visibleEnemies[0] ? getUnitCoord(ctx.visibleEnemies[0]) : objective;
  const reserve = ctx.armySize >= 2 && ctx.sovereignThreatLevel === 0 ? tuning.manaReserve : 0;

  for (const def of creatures) {
    const creatureId = readStr(def, ['id', 'creatureId'], '');
    const cost = readNum(def, ['manaCost', 'summonCost', 'cost'], 20);
    if (!creatureId || cost > ctx.mana - reserve) continue;
    const baseScore = scoreSummonCreature(def, ctx, tuning) + (ctx.armySize < 3 ? 28 : 8);
    let bestCoord: HexCoord | null = null;
    let bestHexScore = -Infinity;
    for (const c of coords) {
      if (canSummonFn) {
        try {
          const check = canSummonFn.length >= 4 ? canSummonFn(ctx.state, ctx.playerId, creatureId, c) : canSummonFn(ctx.state, creatureId, c);
          const ok = typeof check === 'boolean' ? check : readBool(check, ['canSummon', 'valid', 'ok'], true);
          if (!ok) continue;
        } catch {
          // Continue to dispatch validation
        }
      }
      const tile = ctx.tileByKey.get(hexToKey(c));
      const stats = tile ? getTerrainStats(getTileTerrainType(tile)) : { defenseBonus: 0, attackBonus: 0, hazardDamage: 0 };
      let hexScore = stats.defenseBonus * 3 * tuning.terrainWeight - stats.hazardDamage * 3;
      if (nearestEnemy) hexScore -= hexDistance(c, nearestEnemy) * 2.4;
      if (sovCoord && ctx.sovereignThreatLevel > 0) hexScore -= hexDistance(c, sovCoord) * 1.5;
      if (hexScore > bestHexScore) {
        bestHexScore = hexScore;
        bestCoord = c;
      }
    }
    if (!bestCoord) continue;
    const payload = {
      playerId: ctx.playerId,
      creatureId,
      creatureDefId: creatureId,
      definitionId: creatureId,
      coord: bestCoord,
      targetCoord: bestCoord,
      target: bestCoord,
      position: bestCoord,
      to: bestCoord,
    };
    out.push({
      kind: 'summon',
      payload,
      action: buildAction('summon', payload),
      score: baseScore + bestHexScore,
      signature: `summon:${creatureId}:${hexToKey(bestCoord)}`,
      reason: `Summon ${creatureId}`,
    });
  }
}

function scoreHexPosition(
  unit: UnitInstance,
  coord: HexCoord,
  ctx: TacticalContext,
  tuning: DifficultyTuning,
  objective: HexCoord | null,
): number {
  const key = hexToKey(coord);
  const tile = ctx.tileByKey.get(key);
  const terrain = tile ? getTileTerrainType(tile) : 'grassland';
  const tStats = getTerrainStats(terrain);
  const struct = tile ? getTileStructure(tile) : null;
  const threat = ctx.threatMap.get(key) ?? 0;
  const hpRatio = getUnitHpRatio(unit);
  const isSov = isSovereignUnit(unit);
  const isFlying = getUnitMovementType(unit) === 'flying';
  const range = getUnitAttackRange(unit);
  const turnAggro = Math.min(2.2, 1 + Math.max(0, ctx.turn - 10) * 0.08);

  let score = tStats.defenseBonus * 2.6 * tuning.terrainWeight + tStats.attackBonus * 1.4;
  if (tStats.hazardDamage > 0 && !isFlying) score -= tStats.hazardDamage * 4.5;
  if (struct && struct.ownerId !== ctx.playerId) score += 52 + struct.value * 0.85;
  if (struct && struct.ownerId === ctx.playerId && isSov) score += 16;

  const shouldRetreat = !isSov && hpRatio < tuning.retreatThreshold && ctx.turn < 35;
  if (isSov) {
    score -= threat * (hpRatio < 0.65 ? 2.4 : 1.35) * tuning.sovereignGuardWeight;
  } else if (shouldRetreat) {
    score -= threat * 2.2;
    if (ctx.friendlySovereign) score -= hexDistance(coord, getUnitCoord(ctx.friendlySovereign)) * 2.0;
  } else {
    score -= threat * (0.45 / turnAggro);
  }

  if (canUnitAct(unit) && !shouldRetreat) {
    let bestThreatAttack = 0;
    for (const enemy of ctx.visibleEnemies) {
      const d = hexDistance(coord, getUnitCoord(enemy));
      if (d < range.min || d > range.max) continue;
      const approx = 26 + (isSovereignUnit(enemy) ? 55 : 0) + (1 - getUnitHpRatio(enemy)) * 24 * tuning.focusFireWeight;
      if (approx > bestThreatAttack) bestThreatAttack = approx;
    }
    score += bestThreatAttack * tuning.lookaheadWeight;
  }

  if (!shouldRetreat && objective) {
    const dist = hexDistance(coord, objective);
    score -= dist * (isSov ? 2.0 : 4.2) * turnAggro;
  }
  if (!isSov && ctx.friendlySovereign && ctx.sovereignThreatLevel > 0) {
    const dSov = hexDistance(coord, getUnitCoord(ctx.friendlySovereign));
    if (dSov <= 2) score += 18 * tuning.sovereignGuardWeight;
  }
  if (!isSov && ctx.capturableStructures.length > 0 && !shouldRetreat) {
    let minCap = Infinity;
    for (const s of ctx.capturableStructures) {
      const d = hexDistance(coord, s.coord);
      if (d < minCap) minCap = d;
    }
    if (minCap <= 5) score += (6 - minCap) * 5.5;
  }
  return score;
}

function collectMovesAndDefends(ctx: TacticalContext, tuning: DifficultyTuning, out: ScoredAction[]): void {
  const getReachable = getModuleFn(gameStateModule, 'getReachableHexes');
  const objective = resolveFallbackObjective(ctx);
  for (const unit of ctx.friendlyUnits) {
    const unitId = getUnitId(unit);
    const origin = getUnitCoord(unit);
    if (canUnitMove(unit) && getReachable) {
      const reachable = extractCoords(getReachable(ctx.state, unitId));
      const originScore = scoreHexPosition(unit, origin, ctx, tuning, objective);
      let bestCoord: HexCoord | null = null;
      let bestGain = 2.0;
      for (const dest of reachable) {
        if (dest.q === origin.q && dest.r === origin.r) continue;
        if (ctx.unitByKey.has(hexToKey(dest))) continue;
        const gain = scoreHexPosition(unit, dest, ctx, tuning, objective) - originScore;
        if (gain > bestGain) {
          bestGain = gain;
          bestCoord = dest;
        }
      }
      if (bestCoord) {
        const payload = {
          playerId: ctx.playerId,
          unitId,
          to: bestCoord,
          target: bestCoord,
          targetCoord: bestCoord,
          destination: bestCoord,
          coord: bestCoord,
        };
        out.push({
          kind: 'move',
          payload,
          action: buildAction('move', payload),
          score: 18 + bestGain,
          signature: `move:${unitId}:${hexToKey(bestCoord)}`,
          reason: `Move ${unitId} to ${hexToKey(bestCoord)}`,
        });
      }
    }
    if (canUnitAct(unit)) {
      const threat = ctx.threatMap.get(hexToKey(origin)) ?? 0;
      const tile = ctx.tileByKey.get(hexToKey(origin));
      const onFriendlyStruct = tile ? getTileStructure(tile)?.ownerId === ctx.playerId : false;
      if (threat > 0 || onFriendlyStruct || isSovereignUnit(unit)) {
        const payload = { playerId: ctx.playerId, unitId };
        out.push({
          kind: 'defend',
          payload,
          action: buildAction('defend', payload),
          score: 4 + Math.min(14, threat * 0.45) + (onFriendlyStruct ? 4 : 0),
          signature: `defend:${unitId}`,
          reason: `Defend with ${unitId}`,
        });
      }
    }
  }
}

export function evaluateAiActions(
  state: GameState,
  playerId?: PlayerId,
  options: AiDecisionOptions = {},
): ScoredAction[] {
  const activeId = resolveActivePlayerId(state, playerId);
  const tempProfile = resolveAiProfile('normal');
  const probeCtx = buildTacticalContext(state, activeId, tempProfile);
  const difficulty = normalizeAiDifficulty(options.difficulty ?? getPlayerDifficulty(probeCtx.player));
  const profile = resolveAiProfile(difficulty);
  const ctx = difficulty === 'normal' ? probeCtx : buildTacticalContext(state, activeId, profile);
  const tuning = extractTuning(difficulty, profile);
  const rng = createDecisionRng(state, activeId, options.stepIndex ?? 0, options.seed);

  const candidates: ScoredAction[] = [];
  collectEvolutionsAndCaptures(ctx, tuning, candidates);
  collectAttacks(ctx, tuning, candidates);
  collectSpells(ctx, tuning, candidates);
  collectSummons(ctx, tuning, candidates);
  collectMovesAndDefends(ctx, tuning, candidates);

  const excluded = options.excludedSignatures;
  const filtered = excluded ? candidates.filter((c) => !excluded.has(c.signature)) : candidates;
  for (const c of filtered) {
    c.score += (rng.next() - 0.5) * tuning.noiseSpan;
  }
  filtered.sort((a, b) => b.score - a.score || a.signature.localeCompare(b.signature));
  return filtered;
}

export function chooseNextAiAction(
  state: GameState,
  playerId?: PlayerId,
  options: AiDecisionOptions = {},
): GameAction {
  const activeId = resolveActivePlayerId(state, playerId);
  const endPayload = { playerId: activeId };
  if (isMatchFinished(state)) return buildAction('end_turn', endPayload);

  const ranked = evaluateAiActions(state, activeId, options);
  const player = getPlayers(state).find((p) => readStr(p, ['id', 'playerId'], '') === activeId);
  const difficulty = normalizeAiDifficulty(options.difficulty ?? (player ? getPlayerDifficulty(player) : 'normal'));
  const tuning = extractTuning(difficulty, resolveAiProfile(difficulty));
  const rng = createDecisionRng(state, activeId, (options.stepIndex ?? 0) + 97, options.seed);

  const poolSize = Math.min(tuning.topK, ranked.length);
  const ordered: ScoredAction[] = [];
  if (poolSize > 1) {
    const pickedIdx = Math.floor(rng.next() * poolSize);
    ordered.push(ranked[pickedIdx], ...ranked.filter((_, i) => i !== pickedIdx));
  } else {
    ordered.push(...ranked);
  }

  for (const candidate of ordered.slice(0, 8)) {
    if (candidate.score <= 0) break;
    const res = probeAndDispatch(state, candidate.kind, candidate.payload);
    if (res.ok) return res.action;
  }
  return probeAndDispatch(state, 'end_turn', endPayload).action;
}

export function executeAiTurn(
  state: GameState,
  playerId?: PlayerId,
  options: AiTurnOptions = {},
): AiTurnResult {
  const activeId = resolveActivePlayerId(state, playerId);
  const player = getPlayers(state).find((p) => readStr(p, ['id', 'playerId'], '') === activeId);
  const difficulty = normalizeAiDifficulty(options.difficulty ?? (player ? getPlayerDifficulty(player) : 'normal'));
  const maxActions = Math.max(1, options.maxActions ?? 48);

  let current = cloneGameState(state);
  const actions: GameAction[] = [];
  const events: GameEvent[] = [];
  const excluded = new Set<string>(options.excludedSignatures ?? []);
  let endedTurn = false;

  for (let step = 0; step < maxActions; step++) {
    if (isMatchFinished(current)) break;
    if (resolveActivePlayerId(current) !== activeId) {
      endedTurn = true;
      break;
    }
    const ranked = evaluateAiActions(current, activeId, { ...options, difficulty, excludedSignatures: excluded, stepIndex: step });
    let applied = false;
    for (const candidate of ranked.slice(0, 6)) {
      if (candidate.score <= 0) break;
      const res = probeAndDispatch(current, candidate.kind, candidate.payload);
      if (res.ok) {
        current = res.state;
        actions.push(res.action);
        events.push(...res.events);
        if (candidate.kind === 'defend' || candidate.kind === 'move') excluded.add(candidate.signature);
        applied = true;
        break;
      }
      excluded.add(candidate.signature);
    }
    if (!applied) {
      const endRes = probeAndDispatch(current, 'end_turn', { playerId: activeId });
      if (endRes.ok) {
        current = endRes.state;
        actions.push(endRes.action);
        events.push(...endRes.events);
        endedTurn = true;
      }
      break;
    }
  }

  if (!endedTurn && !isMatchFinished(current) && resolveActivePlayerId(current) === activeId) {
    const endRes = probeAndDispatch(current, 'end_turn', { playerId: activeId });
    if (endRes.ok) {
      current = endRes.state;
      actions.push(endRes.action);
      events.push(...endRes.events);
      endedTurn = true;
    }
  }

  return {
    state: current,
    actions,
    events,
    playerId: activeId,
    difficulty,
    endedTurn,
    actionsTaken: actions.length,
  };
}

export const computeAiTurn = executeAiTurn;

export function planAiTurn(state: GameState, playerId?: PlayerId, options: AiTurnOptions = {}): GameAction[] {
  return executeAiTurn(state, playerId, options).actions;
}

export class TacticalAi {
  private difficulty: AiDifficulty;
  private readonly seed?: number | string;
  private readonly maxActionsPerTurn: number;

  constructor(options: { difficulty?: AiDifficulty | string; seed?: number | string; maxActionsPerTurn?: number } = {}) {
    this.difficulty = normalizeAiDifficulty(options.difficulty ?? 'normal');
    this.seed = options.seed;
    this.maxActionsPerTurn = options.maxActionsPerTurn ?? 48;
  }

  getDifficulty(): AiDifficulty {
    return this.difficulty;
  }

  setDifficulty(difficulty: AiDifficulty | string): void {
    this.difficulty = normalizeAiDifficulty(difficulty);
  }

  evaluateActions(state: GameState, playerId?: PlayerId, options: AiDecisionOptions = {}): ScoredAction[] {
    return evaluateAiActions(state, playerId, { difficulty: this.difficulty, seed: this.seed, ...options });
  }

  chooseNextAction(state: GameState, playerId?: PlayerId, options: AiDecisionOptions = {}): GameAction {
    return chooseNextAiAction(state, playerId, { difficulty: this.difficulty, seed: this.seed, ...options });
  }

  executeTurn(state: GameState, playerId?: PlayerId, options: AiTurnOptions = {}): AiTurnResult {
    return executeAiTurn(state, playerId, {
      difficulty: this.difficulty,
      seed: this.seed,
      maxActions: this.maxActionsPerTurn,
      ...options,
    });
  }

  planTurn(state: GameState, playerId?: PlayerId, options: AiTurnOptions = {}): GameAction[] {
    return this.executeTurn(state, playerId, options).actions;
  }
}

export function createTacticalAi(
  options: { difficulty?: AiDifficulty | string; seed?: number | string; maxActionsPerTurn?: number } = {},
): TacticalAi {
  return new TacticalAi(options);
}

