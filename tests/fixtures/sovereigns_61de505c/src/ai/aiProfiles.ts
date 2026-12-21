/**
 * Difficulty profiles, bounded search budgets, faction tactical tendencies,
 * and turn-phase pacing modifiers for the offline tactical AI.
 *
 * All difficulty differences are strictly behavioral (decision quality,
 * lookahead depth, threat awareness, mana budgeting, counter-summoning, and
 * spell timing) with zero hidden resource or combat cheats.
 */

import type { FactionId } from '../types/content';

export type AiDifficulty = 'easy' | 'normal' | 'hard';

export type MatchPhase = 'early' | 'mid' | 'late';

export interface AiTurnBudget {
  readonly maxActionsPerTurn: number;
  readonly maxCandidatesPerUnit: number;
  readonly maxSummonsPerTurn: number;
  readonly maxSpellsPerTurn: number;
  readonly lookaheadDepth: number;
}

export interface AiPhaseModifiers {
  readonly phase: MatchPhase;
  readonly captureMultiplier: number;
  readonly summonMultiplier: number;
  readonly aggressionMultiplier: number;
  readonly sovereignHuntMultiplier: number;
  readonly spellMultiplier: number;
}

export interface AiBehaviorConfig {
  readonly difficulty: AiDifficulty;
  readonly label: string;
  readonly description: string;
  readonly budget: AiTurnBudget;
  readonly maxActionsPerTurn: number;
  readonly maxCandidatesPerUnit: number;
  readonly maxSummonsPerTurn: number;
  readonly maxSpellsPerTurn: number;
  readonly lookaheadDepth: number;
  readonly useLookahead: boolean;
  /** Max deterministic PRNG jitter applied to candidate scores (0 on Hard). */
  readonly decisionNoise: number;
  /** Probability (via seeded RNG) of selecting a runner-up candidate. */
  readonly suboptimalPickChance: number;
  /** Weight for advancing and dealing damage to hostile forces. */
  readonly aggressionWeight: number;
  /** Weight bonus for attacks or spells that eliminate a target unit. */
  readonly killBonusWeight: number;
  /** Weight for concentrating fire on already wounded enemies. */
  readonly focusFireWeight: number;
  /** Weight for pressuring and finishing the enemy Sovereign. */
  readonly sovereignHuntWeight: number;
  /** Weight for intercepting threats near the friendly Sovereign. */
  readonly sovereignDefenseWeight: number;
  /** Penalty multiplier for exposing the friendly Sovereign to lethal threat. */
  readonly sovereignCautionWeight: number;
  /** Weight for securing neutral or enemy Mana Conduits and Citadels. */
  readonly captureWeight: number;
  /** Weight for defensive terrain positioning and lava hazard avoidance. */
  readonly terrainWeight: number;
  /** Weight for exploiting elemental strengths and avoiding weaknesses. */
  readonly elementalCounterWeight: number;
  /** HP ratio below which wounded units evaluate retreat/defend/healing. */
  readonly retreatThresholdHpRatio: number;
  /** Weight for disengaging critically wounded units out of danger. */
  readonly retreatWeight: number;
  /** Weight for entering defensive stance when holding ground or wounded. */
  readonly defendWeight: number;
  /** Weight for evolving XP-ready creatures into stronger forms. */
  readonly evolutionWeight: number;
  /** Weight scaling the tactical value of casting faction spells. */
  readonly spellUsageWeight: number;
  /** Minimum evaluated score required before committing mana to a spell. */
  readonly spellMinScoreThreshold: number;
  /** Weight scaling creature summoning priority. */
  readonly summonWeight: number;
  /** Weight for moving in mutually supporting formations during pushes. */
  readonly coordinatedPushWeight: number;
  /** Weight for avoiding high enemy threat zones unless trading favorably. */
  readonly threatAvoidanceWeight: number;
  /** Baseline mana reserved for reactive summoning or spellcasting. */
  readonly manaReserveBase: number;
  /** Additional mana kept available for high-impact spells when ahead. */
  readonly manaReserveForSpells: number;
  /** Minimum acceptable net mana income after upkeep when summoning. */
  readonly minNetManaAfterUpkeep: number;
  /** Target fraction of army cap the AI aims to fill before saving mana. */
  readonly maxArmyCapRatio: number;
  /** 0..1 awareness for counter-summoning enemy elements, fliers, or ranged units. */
  readonly counterSummonAwareness: number;
  /** Extra preservation multiplier for evolved or high-XP veteran creatures. */
  readonly preferEvolvedSurvival: number;
}

export type AiProfile = AiBehaviorConfig;

interface FactionTacticalBias {
  readonly aggressionDelta: number;
  readonly captureDelta: number;
  readonly terrainDelta: number;
  readonly spellDelta: number;
  readonly focusFireDelta: number;
  readonly manaReserveDelta: number;
}

export const AI_DIFFICULTY_LIST: readonly AiDifficulty[] = ['easy', 'normal', 'hard'] as const;

const EASY_BUDGET: AiTurnBudget = Object.freeze({
  maxActionsPerTurn: 48,
  maxCandidatesPerUnit: 24,
  maxSummonsPerTurn: 2,
  maxSpellsPerTurn: 1,
  lookaheadDepth: 0,
});

const NORMAL_BUDGET: AiTurnBudget = Object.freeze({
  maxActionsPerTurn: 72,
  maxCandidatesPerUnit: 40,
  maxSummonsPerTurn: 3,
  maxSpellsPerTurn: 2,
  lookaheadDepth: 1,
});

const HARD_BUDGET: AiTurnBudget = Object.freeze({
  maxActionsPerTurn: 96,
  maxCandidatesPerUnit: 56,
  maxSummonsPerTurn: 4,
  maxSpellsPerTurn: 2,
  lookaheadDepth: 2,
});

export const AI_PROFILES: Readonly<Record<AiDifficulty, Readonly<AiBehaviorConfig>>> = Object.freeze({
  easy: Object.freeze({
    difficulty: 'easy',
    label: 'Novice',
    description:
      'Approachable opponent with basic summoning, opportunistic attacks, and limited threat foresight.',
    budget: EASY_BUDGET,
    maxActionsPerTurn: EASY_BUDGET.maxActionsPerTurn,
    maxCandidatesPerUnit: EASY_BUDGET.maxCandidatesPerUnit,
    maxSummonsPerTurn: EASY_BUDGET.maxSummonsPerTurn,
    maxSpellsPerTurn: EASY_BUDGET.maxSpellsPerTurn,
    lookaheadDepth: EASY_BUDGET.lookaheadDepth,
    useLookahead: false,
    decisionNoise: 18,
    suboptimalPickChance: 0.32,
    aggressionWeight: 0.9,
    killBonusWeight: 0.75,
    focusFireWeight: 0.5,
    sovereignHuntWeight: 0.95,
    sovereignDefenseWeight: 0.75,
    sovereignCautionWeight: 0.75,
    captureWeight: 0.75,
    terrainWeight: 0.45,
    elementalCounterWeight: 0.35,
    retreatThresholdHpRatio: 0.2,
    retreatWeight: 0.35,
    defendWeight: 0.45,
    evolutionWeight: 0.85,
    spellUsageWeight: 0.65,
    spellMinScoreThreshold: 26,
    summonWeight: 0.85,
    coordinatedPushWeight: 0.4,
    threatAvoidanceWeight: 0.4,
    manaReserveBase: 5,
    manaReserveForSpells: 5,
    minNetManaAfterUpkeep: -10,
    maxArmyCapRatio: 0.75,
    counterSummonAwareness: 0.25,
    preferEvolvedSurvival: 0.85,
  }),
  normal: Object.freeze({
    difficulty: 'normal',
    label: 'Adept',
    description:
      'Balanced tactician that secures Mana Conduits, leverages terrain and elements, and protects its Sovereign.',
    budget: NORMAL_BUDGET,
    maxActionsPerTurn: NORMAL_BUDGET.maxActionsPerTurn,
    maxCandidatesPerUnit: NORMAL_BUDGET.maxCandidatesPerUnit,
    maxSummonsPerTurn: NORMAL_BUDGET.maxSummonsPerTurn,
    maxSpellsPerTurn: NORMAL_BUDGET.maxSpellsPerTurn,
    lookaheadDepth: NORMAL_BUDGET.lookaheadDepth,
    useLookahead: true,
    decisionNoise: 5,
    suboptimalPickChance: 0.08,
    aggressionWeight: 1.1,
    killBonusWeight: 1.15,
    focusFireWeight: 1.0,
    sovereignHuntWeight: 1.25,
    sovereignDefenseWeight: 1.15,
    sovereignCautionWeight: 1.15,
    captureWeight: 1.15,
    terrainWeight: 0.95,
    elementalCounterWeight: 0.95,
    retreatThresholdHpRatio: 0.32,
    retreatWeight: 0.85,
    defendWeight: 0.85,
    evolutionWeight: 1.2,
    spellUsageWeight: 1.05,
    spellMinScoreThreshold: 18,
    summonWeight: 1.05,
    coordinatedPushWeight: 0.9,
    threatAvoidanceWeight: 0.95,
    manaReserveBase: 15,
    manaReserveForSpells: 15,
    minNetManaAfterUpkeep: -4,
    maxArmyCapRatio: 0.9,
    counterSummonAwareness: 0.75,
    preferEvolvedSurvival: 1.2,
  }),
  hard: Object.freeze({
    difficulty: 'hard',
    label: 'Archmage',
    description:
      'Disciplined strategist using threat lookahead, counter-summoning, focus fire, tactical retreats, and decisive spell timing.',
    budget: HARD_BUDGET,
    maxActionsPerTurn: HARD_BUDGET.maxActionsPerTurn,
    maxCandidatesPerUnit: HARD_BUDGET.maxCandidatesPerUnit,
    maxSummonsPerTurn: HARD_BUDGET.maxSummonsPerTurn,
    maxSpellsPerTurn: HARD_BUDGET.maxSpellsPerTurn,
    lookaheadDepth: HARD_BUDGET.lookaheadDepth,
    useLookahead: true,
    decisionNoise: 0,
    suboptimalPickChance: 0,
    aggressionWeight: 1.25,
    killBonusWeight: 1.55,
    focusFireWeight: 1.45,
    sovereignHuntWeight: 1.6,
    sovereignDefenseWeight: 1.55,
    sovereignCautionWeight: 1.5,
    captureWeight: 1.45,
    terrainWeight: 1.35,
    elementalCounterWeight: 1.4,
    retreatThresholdHpRatio: 0.38,
    retreatWeight: 1.25,
    defendWeight: 1.1,
    evolutionWeight: 1.5,
    spellUsageWeight: 1.35,
    spellMinScoreThreshold: 14,
    summonWeight: 1.2,
    coordinatedPushWeight: 1.35,
    threatAvoidanceWeight: 1.35,
    manaReserveBase: 20,
    manaReserveForSpells: 25,
    minNetManaAfterUpkeep: 0,
    maxArmyCapRatio: 1.0,
    counterSummonAwareness: 1.0,
    preferEvolvedSurvival: 1.5,
  }),
});

const DIFFICULTY_ALIASES: Readonly<Record<string, AiDifficulty>> = Object.freeze({
  easy: 'easy',
  novice: 'easy',
  apprentice: 'easy',
  casual: 'easy',
  low: 'easy',
  normal: 'normal',
  adept: 'normal',
  medium: 'normal',
  standard: 'normal',
  balanced: 'normal',
  hard: 'hard',
  archmage: 'hard',
  master: 'hard',
  expert: 'hard',
  high: 'hard',
});

const FACTION_TACTICAL_BIASES: Readonly<Partial<Record<FactionId, FactionTacticalBias>>> = Object.freeze({
  ember_dominion: {
    aggressionDelta: 0.12,
    captureDelta: 0,
    terrainDelta: -0.04,
    spellDelta: 0.08,
    focusFireDelta: 0.08,
    manaReserveDelta: -3,
  },
  verdant_covenant: {
    aggressionDelta: -0.04,
    captureDelta: 0.1,
    terrainDelta: 0.14,
    spellDelta: 0.04,
    focusFireDelta: 0,
    manaReserveDelta: 2,
  },
  astral_conclave: {
    aggressionDelta: 0,
    captureDelta: 0.08,
    terrainDelta: 0.05,
    spellDelta: 0.16,
    focusFireDelta: 0.06,
    manaReserveDelta: 6,
  },
  umbral_dynasty: {
    aggressionDelta: 0.06,
    captureDelta: 0.04,
    terrainDelta: 0.06,
    spellDelta: 0.1,
    focusFireDelta: 0.14,
    manaReserveDelta: 2,
  },
});

export function isValidAiDifficulty(value: unknown): value is AiDifficulty {
  return value === 'easy' || value === 'normal' || value === 'hard';
}

export function normalizeAiDifficulty(raw?: unknown): AiDifficulty {
  if (isValidAiDifficulty(raw)) {
    return raw;
  }
  if (typeof raw === 'string') {
    const normalized = raw.trim().toLowerCase();
    const mapped = DIFFICULTY_ALIASES[normalized];
    if (mapped) {
      return mapped;
    }
  }
  return 'normal';
}

export function getAiDifficultyDisplayName(difficulty?: unknown): string {
  const normalized = normalizeAiDifficulty(difficulty);
  return AI_PROFILES[normalized].label;
}

export function clampWeight(value: number, min = 0.1, max = 3.0): number {
  if (!Number.isFinite(value)) return min;
  return Math.max(min, Math.min(max, value));
}

export function getAiProfile(difficulty?: unknown): AiBehaviorConfig {
  return AI_PROFILES[normalizeAiDifficulty(difficulty)];
}

/**
 * Returns a difficulty profile subtly adapted to a faction's tactical identity
 * without breaking difficulty ordering or introducing any resource bonuses.
 */
export function getAiProfileForFaction(
  difficulty?: unknown,
  factionId?: FactionId,
): AiBehaviorConfig {
  const base = getAiProfile(difficulty);
  if (!factionId) {
    return base;
  }
  const bias = FACTION_TACTICAL_BIASES[factionId];
  if (!bias) {
    return base;
  }
  const scale = base.difficulty === 'easy' ? 0.45 : base.difficulty === 'normal' ? 0.8 : 1.0;
  return Object.freeze({
    ...base,
    aggressionWeight: clampWeight(base.aggressionWeight + bias.aggressionDelta * scale),
    captureWeight: clampWeight(base.captureWeight + bias.captureDelta * scale),
    terrainWeight: clampWeight(base.terrainWeight + bias.terrainDelta * scale),
    spellUsageWeight: clampWeight(base.spellUsageWeight + bias.spellDelta * scale),
    focusFireWeight: clampWeight(base.focusFireWeight + bias.focusFireDelta * scale),
    manaReserveBase: Math.max(0, Math.round(base.manaReserveBase + bias.manaReserveDelta * scale)),
  });
}

/**
 * Computes deterministic match-phase multipliers so AI expands early, contests
 * the board mid-game, and escalates decisively toward enemy Sovereigns late-game
 * to avoid passive stalemates.
 */
export function getPhaseModifiers(
  profile: AiBehaviorConfig,
  turn: number,
): AiPhaseModifiers {
  const safeTurn = Number.isFinite(turn) ? Math.max(1, Math.floor(turn)) : 1;
  const discipline = profile.difficulty === 'hard' ? 1.12 : profile.difficulty === 'normal' ? 1.0 : 0.85;

  if (safeTurn <= 4) {
    return {
      phase: 'early',
      captureMultiplier: 1.35 * discipline,
      summonMultiplier: 1.2 * discipline,
      aggressionMultiplier: 0.92,
      sovereignHuntMultiplier: 0.9,
      spellMultiplier: 0.85,
    };
  }

  if (safeTurn <= 12) {
    return {
      phase: 'mid',
      captureMultiplier: 1.05,
      summonMultiplier: 1.0,
      aggressionMultiplier: 1.08,
      sovereignHuntMultiplier: 1.15,
      spellMultiplier: 1.05,
    };
  }

  const lateEscalation = Math.min(0.65, (safeTurn - 12) * 0.04);
  return {
    phase: 'late',
    captureMultiplier: 0.78,
    summonMultiplier: 0.95,
    aggressionMultiplier: 1.22 + lateEscalation,
    sovereignHuntMultiplier: 1.45 + lateEscalation * 1.4,
    spellMultiplier: 1.15 + lateEscalation * 0.35,
  };
}

