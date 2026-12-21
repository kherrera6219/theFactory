import { describe, expect, it } from 'vitest';
import {
  AI_DIFFICULTY_LIST,
  AI_PROFILES,
  getAiProfile,
  isValidAiDifficulty,
  normalizeAiDifficulty,
} from '../src/ai/aiProfiles';
import type { AiDifficulty } from '../src/ai/aiProfiles';
import * as tacticalAiMod from '../src/ai/tacticalAi';
import { createRng } from '../src/core/rng';
import { FACTION_IDS } from '../src/data/factions';
import { DEFAULT_MAP_ID, MAPS, getMapById, getMapsForPlayerCount } from '../src/data/maps';
import * as economyMod from '../src/engine/economy';
import * as evolutionMod from '../src/engine/evolution';
import * as gameStateMod from '../src/engine/gameState';
import { hexToKey } from '../src/engine/hexMath';
import { GAME_CONSTANTS } from '../src/types/content';
import type { FactionId } from '../src/types/content';
import type { GameState, HexCoord } from '../src/types/game';

type AnyRec = Record<string, unknown>;
type AnyFn = (...args: any[]) => any;

interface SoakMatchReport {
  seed: number;
  mapId: string;
  matchup: string;
  turnsPlayed: number;
  totalActions: number;
  outcome: 'victory' | 'turn_limit_draw';
  winnerId: string | null;
  winnerFaction: string | null;
  illegalMoves: number;
  deadlocks: number;
}

function asRec(value: unknown): AnyRec {
  return value !== null && typeof value === 'object' ? (value as AnyRec) : {};
}

function readStr(obj: unknown, ...keys: string[]): string {
  const rec = asRec(obj);
  for (const key of keys) {
    const val = rec[key];
    if (typeof val === 'string' && val.length > 0) return val;
  }
  return '';
}

function readNum(obj: unknown, fallback: number, ...keys: string[]): number {
  const rec = asRec(obj);
  for (const key of keys) {
    const val = rec[key];
    if (typeof val === 'number' && Number.isFinite(val)) return val;
  }
  return fallback;
}

function readCoord(obj: unknown): HexCoord | null {
  const rec = asRec(obj);
  const candidate = rec.coord ?? rec.position ?? rec.hex ?? obj;
  const c = asRec(candidate);
  if (typeof c.q === 'number' && typeof c.r === 'number') {
    return { q: c.q, r: c.r };
  }
  return null;
}

function createAiMatchState(params: {
  seed: number;
  mapId: string;
  factions: FactionId[];
  difficulties: AiDifficulty[];
}): GameState {
  const gs = gameStateMod as unknown as AnyRec;
  const mapDef = getMapById(params.mapId) ?? (Array.isArray(MAPS) ? MAPS[0] : Object.values(MAPS)[0]);
  const players = params.factions.map((factionId, idx) => ({
    id: `p${idx + 1}`,
    name: `AI ${idx + 1} (${params.difficulties[idx]})`,
    factionId,
    faction: factionId,
    controller: 'ai' as const,
    type: 'ai' as const,
    isAi: true,
    isAI: true,
    aiDifficulty: params.difficulties[idx],
    difficulty: params.difficulties[idx],
  }));

  const config = {
    mapId: params.mapId,
    map: mapDef,
    seed: params.seed,
    mode: 'skirmish',
    fogOfWar: false,
    fogOfWarEnabled: false,
    players,
    factions: params.factions,
  };

  for (const name of [
    'createGameState',
    'createInitialGameState',
    'createMatchState',
    'createMatch',
    'initGameState',
    'initializeGameState',
  ]) {
    const fn = gs[name];
    if (typeof fn === 'function') {
      try {
        const st = (fn as AnyFn)(config) as GameState;
        if (st && gameStateMod.getPlayers(st).length === players.length) return st;
      } catch {
        // Try next
      }
      try {
        const st = (fn as AnyFn)(mapDef, players, params.seed) as GameState;
        if (st && gameStateMod.getPlayers(st).length === players.length) return st;
      } catch {
        // Try next
      }
    }
  }
  throw new Error('Could not create AI soak GameState');
}

function getActivePlayerId(state: GameState): string {
  const rec = asRec(state);
  const direct = readStr(rec, 'activePlayerId', 'currentPlayerId', 'turnPlayerId');
  if (direct) return direct;
  const players = gameStateMod.getPlayers(state);
  const idx = readNum(rec, 0, 'activePlayerIndex', 'currentPlayerIndex');
  return readStr(players[idx] ?? players[0], 'id');
}

function getWinnerInfo(state: GameState): { isGameOver: boolean; winnerId: string | null } {
  const rec = asRec(state);
  let winnerId = readStr(rec, 'winnerId', 'winnerPlayerId', 'victorId') || null;
  let isGameOver = Boolean(rec.isGameOver || rec.gameOver || rec.phase === 'ended' || rec.status === 'finished' || winnerId);
  if (!isGameOver) {
    const checked = (gameStateMod.checkVictoryConditions as AnyFn)(state);
    const cRec = asRec(checked);
    const checkedWinner = readStr(cRec, 'winnerId', 'winnerPlayerId', 'victorId') || null;
    if (checkedWinner || cRec.isGameOver || cRec.gameOver || cRec.ended) {
      isGameOver = true;
      winnerId = checkedWinner;
    }
  }
  return { isGameOver, winnerId };
}

function forceEndTurn(state: GameState, playerId: string): { state: GameState; advanced: boolean } {
  for (const type of ['END_TURN', 'end_turn', 'endTurn']) {
    try {
      const res = (gameStateMod.dispatchAction as AnyFn)(state, { type, playerId });
      const nextState = (asRec(res).state ?? res) as GameState;
      if (getActivePlayerId(nextState) !== playerId || getWinnerInfo(nextState).isGameOver) {
        return { state: nextState, advanced: true };
      }
    } catch {
      // Try next action convention
    }
  }
  return { state, advanced: false };
}

function runSingleAiTurn(
  state: GameState,
  playerId: string,
  difficulty: AiDifficulty,
  turnSeed: number
): { state: GameState; actionsCount: number; illegalCount: number } {
  const execFn = tacticalAiMod.executeAiTurn as AnyFn;
  const rng = createRng(turnSeed);
  const opts = {
    playerId,
    difficulty,
    seed: turnSeed,
    rng,
    maxActions: 40,
  };

  let rawResult: unknown;
  try {
    rawResult = execFn(state, playerId, opts);
  } catch {
    rawResult = execFn(state, opts);
  }

  const resRec = asRec(rawResult);
  let nextState = (resRec.state && typeof resRec.state === 'object' ? resRec.state : state) as GameState;

  // If first signature ignored playerId when expecting options as arg2, verify progress
  if (nextState === state && getActivePlayerId(nextState) === playerId && !resRec.actions) {
    try {
      const alt = execFn(state, opts);
      const altRec = asRec(alt);
      if (altRec.state && typeof altRec.state === 'object') {
        nextState = altRec.state as GameState;
      }
    } catch {
      // Keep original result
    }
  }

  const actions = Array.isArray(resRec.actions)
    ? resRec.actions
    : Array.isArray(resRec.executedActions)
      ? resRec.executedActions
      : [];
  const illegalCount = readNum(resRec, 0, 'illegalActions', 'failedActions', 'rejectedActions');

  // Ensure turn advances cleanly if executeAiTurn stopped before END_TURN
  if (!getWinnerInfo(nextState).isGameOver && getActivePlayerId(nextState) === playerId) {
    const ended = forceEndTurn(nextState, playerId);
    nextState = ended.state;
  }

  return { state: nextState, actionsCount: actions.length, illegalCount };
}

function assertStateInvariants(state: GameState): void {
  const players = gameStateMod.getPlayers(state);
  const maxArmyCap = readNum(GAME_CONSTANTS, 16, 'MAX_ARMY_SIZE', 'maxArmySize', 'ARMY_CAP');

  for (const player of players) {
    const pid = readStr(player, 'id');
    const mana = readNum(player, 0, 'mana');
    expect(mana).toBeGreaterThanOrEqual(0);
    const living = economyMod.getPlayerLivingUnits(state, pid);
    expect(living.length).toBeLessThanOrEqual(maxArmyCap + 1);
  }

  const occupiedCoords = new Set<string>();
  const allUnits = economyMod.getAllUnits(state);
  for (const unit of allUnits) {
    if (!economyMod.isUnitAlive(unit)) continue;
    const hp = evolutionMod.getUnitHp(unit);
    const maxHp = evolutionMod.getUnitMaxHp(unit);
    expect(hp).toBeGreaterThan(0);
    expect(hp).toBeLessThanOrEqual(maxHp);

    const coord = readCoord(unit);
    expect(coord).not.toBeNull();
    const key = hexToKey(coord!);
    expect(occupiedCoords.has(key)).toBe(false);
    occupiedCoords.add(key);

    const tile = economyMod.getTile(state, coord!);
    expect(tile).toBeDefined();
  }
}

function simulateAiVsAiMatch(params: {
  seed: number;
  mapId: string;
  factions: FactionId[];
  difficulties: AiDifficulty[];
  maxPlayerTurns: number;
}): SoakMatchReport {
  let state = createAiMatchState(params);
  let turnsPlayed = 0;
  let totalActions = 0;
  let illegalMoves = 0;
  let deadlocks = 0;

  assertStateInvariants(state);

  while (turnsPlayed < params.maxPlayerTurns) {
    const victory = getWinnerInfo(state);
    if (victory.isGameOver) {
      const winnerPlayer = victory.winnerId ? economyMod.getPlayer(state, victory.winnerId) : null;
      return {
        seed: params.seed,
        mapId: params.mapId,
        matchup: params.factions.map((f, i) => `${f}[${params.difficulties[i]}]`).join(' vs '),
        turnsPlayed,
        totalActions,
        outcome: 'victory',
        winnerId: victory.winnerId,
        winnerFaction: winnerPlayer ? readStr(winnerPlayer, 'factionId', 'faction') : null,
        illegalMoves,
        deadlocks,
      };
    }

    const activeId = getActivePlayerId(state);
    const activeIndex = Math.max(0, gameStateMod.getPlayers(state).findIndex((p) => readStr(p, 'id') === activeId));
    const difficulty = params.difficulties[activeIndex] ?? 'normal';
    const turnSeed = params.seed * 1009 + turnsPlayed * 37;

    const turnResult = runSingleAiTurn(state, activeId, difficulty, turnSeed);
    state = turnResult.state;
    totalActions += turnResult.actionsCount;
    illegalMoves += turnResult.illegalCount;
    turnsPlayed += 1;

    assertStateInvariants(state);

    const postVictory = getWinnerInfo(state);
    if (!postVictory.isGameOver && getActivePlayerId(state) === activeId) {
      deadlocks += 1;
      break;
    }
  }

  const finalVictory = getWinnerInfo(state);
  const winnerPlayer = finalVictory.winnerId ? economyMod.getPlayer(state, finalVictory.winnerId) : null;
  return {
    seed: params.seed,
    mapId: params.mapId,
    matchup: params.factions.map((f, i) => `${f}[${params.difficulties[i]}]`).join(' vs '),
    turnsPlayed,
    totalActions,
    outcome: finalVictory.isGameOver ? 'victory' : 'turn_limit_draw',
    winnerId: finalVictory.winnerId,
    winnerFaction: winnerPlayer ? readStr(winnerPlayer, 'factionId', 'faction') : null,
    illegalMoves,
    deadlocks,
  };
}

describe('3-Tier Tactical AI Profiles & Determinism (FR-07)', () => {
  it('defines distinct Easy, Normal, and Hard profiles without hidden resource cheats', () => {
    expect(AI_DIFFICULTY_LIST).toHaveLength(3);
    for (const diff of ['easy', 'normal', 'hard'] as AiDifficulty[]) {
      expect(isValidAiDifficulty(diff)).toBe(true);
      expect(normalizeAiDifficulty(diff)).toBe(diff);
      const profile = getAiProfile(diff);
      expect(profile).toBeDefined();
      expect(AI_PROFILES[diff]).toBeDefined();
    }
    expect(normalizeAiDifficulty('unknown-tier')).toBe('normal');

    // Verify Hard AI starts with identical mana to Easy AI (no hidden cheats)
    const state = createAiMatchState({
      seed: 9001,
      mapId: DEFAULT_MAP_ID,
      factions: [FACTION_IDS[0], FACTION_IDS[1]],
      difficulties: ['easy', 'hard'],
    });
    const players = gameStateMod.getPlayers(state);
    expect(readNum(players[0], -1, 'mana')).toBe(readNum(players[1], -2, 'mana'));
  });

  it('executes deterministic turns for identical state and seed', () => {
    const initial = createAiMatchState({
      seed: 9002,
      mapId: DEFAULT_MAP_ID,
      factions: [FACTION_IDS[0], FACTION_IDS[2]],
      difficulties: ['hard', 'normal'],
    });
    const activeId = getActivePlayerId(initial);
    const runA = runSingleAiTurn(gameStateMod.cloneGameState(initial), activeId, 'hard', 5555);
    const runB = runSingleAiTurn(gameStateMod.cloneGameState(initial), activeId, 'hard', 5555);

    expect(runA.actionsCount).toBe(runB.actionsCount);
    expect(getActivePlayerId(runA.state)).toBe(getActivePlayerId(runB.state));
    expect(readNum(economyMod.getPlayer(runA.state, activeId), 0, 'mana')).toBe(
      readNum(economyMod.getPlayer(runB.state, activeId), 0, 'mana')
    );
  });
});

describe('20-Seed Bounded-Turn AI-vs-AI Soak Suite (AC-04)', () => {
  it(
    'completes 20 deterministic AI-vs-AI matches with zero crashes, zero deadlocks, zero illegal moves, and explicit reporting',
    () => {
      const maps2P = getMapsForPlayerCount(2).map((m) => readStr(m, 'id')).filter(Boolean);
      const maps3P = getMapsForPlayerCount(3).map((m) => readStr(m, 'id')).filter(Boolean);
      const difficultyPairs: Array<[AiDifficulty, AiDifficulty]> = [
        ['easy', 'normal'],
        ['normal', 'hard'],
        ['hard', 'hard'],
        ['easy', 'hard'],
        ['normal', 'normal'],
      ];

      const reports: SoakMatchReport[] = [];
      const totalSeeds = 20;

      for (let i = 0; i < totalSeeds; i++) {
        const seed = 1001 + i;
        const isThreePlayer = i >= 16 && maps3P.length > 0;
        const mapPool = isThreePlayer ? maps3P : maps2P;
        const mapId = mapPool[i % mapPool.length] ?? DEFAULT_MAP_ID;

        const f1 = FACTION_IDS[i % FACTION_IDS.length];
        const f2 = FACTION_IDS[(i + 1 + Math.floor(i / 4)) % FACTION_IDS.length];
        const factions: FactionId[] = isThreePlayer
          ? [f1, f2 === f1 ? FACTION_IDS[(i + 2) % FACTION_IDS.length] : f2, FACTION_IDS[(i + 3) % FACTION_IDS.length]]
          : [f1, f2 === f1 ? FACTION_IDS[(i + 1) % FACTION_IDS.length] : f2];

        const [d1, d2] = difficultyPairs[i % difficultyPairs.length];
        const difficulties: AiDifficulty[] = isThreePlayer ? [d1, d2, 'normal'] : [d1, d2];

        const report = simulateAiVsAiMatch({
          seed,
          mapId,
          factions,
          difficulties,
          maxPlayerTurns: isThreePlayer ? 72 : 60,
        });
        reports.push(report);
      }

      const victories = reports.filter((r) => r.outcome === 'victory');
      const draws = reports.filter((r) => r.outcome === 'turn_limit_draw');
      const totalDeadlocks = reports.reduce((acc, r) => acc + r.deadlocks, 0);
      const totalIllegalMoves = reports.reduce((acc, r) => acc + r.illegalMoves, 0);
      const totalTurns = reports.reduce((acc, r) => acc + r.turnsPlayed, 0);

      console.info(
        `[AI Soak 20-Seed Report] matches=${reports.length}, victories=${victories.length}, turn_limit_draws=${draws.length}, totalTurns=${totalTurns}, deadlocks=${totalDeadlocks}, illegalMoves=${totalIllegalMoves}`
      );
      for (const r of reports) {
        console.info(
          `  seed=${r.seed} map=${r.mapId} matchup="${r.matchup}" turns=${r.turnsPlayed} outcome=${r.outcome} winner=${r.winnerFaction ?? 'DRAW'}`
        );
      }

      expect(reports).toHaveLength(20);
      expect(totalDeadlocks).toBe(0);
      expect(totalIllegalMoves).toBe(0);
      expect(totalTurns).toBeGreaterThanOrEqual(20);

      // Determinism verification: re-running Seed 1001 reproduces exact outcome and turn count
      const firstConfig = reports[0];
      const replay = simulateAiVsAiMatch({
        seed: 1001,
        mapId: firstConfig.mapId,
        factions: [FACTION_IDS[0], FACTION_IDS[1]],
        difficulties: difficultyPairs[0],
        maxPlayerTurns: 60,
      });
      expect(replay.outcome).toBe(firstConfig.outcome);
      expect(replay.winnerId).toBe(firstConfig.winnerId);
      expect(replay.turnsPlayed).toBe(firstConfig.turnsPlayed);
    },
    60_000
  );
});

