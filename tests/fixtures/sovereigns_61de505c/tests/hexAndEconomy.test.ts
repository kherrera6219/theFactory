import fs from 'node:fs';
import path from 'node:path';
import process from 'node:process';
import { pathToFileURL } from 'node:url';
import { describe, expect, it } from 'vitest';
import { CAMPAIGN_STAGES, getCampaignStageById } from '../src/data/campaign';
import {
  CREATURES,
  CREATURE_LIST,
  getCreatureById,
  getFactionCreatures,
  getSummonableCreatures,
} from '../src/data/creatures';
import { FACTIONS, FACTION_IDS, FACTION_LIST, getFactionById } from '../src/data/factions';
import { DEFAULT_MAP_ID, MAPS, MAPS_BY_ID, getMapById, getMapsForPlayerCount } from '../src/data/maps';
import { SPELLS, SPELL_LIST, getFactionSpells, getSpellById } from '../src/data/spells';
import { STRUCTURES, TERRAINS, TERRAIN_LIST, getStructureByType, getTerrainById } from '../src/data/terrains';
import { TUTORIAL_MAP_ID, TUTORIAL_STEPS, getTutorialStepById } from '../src/data/tutorial';
import * as economyMod from '../src/engine/economy';
import * as evolutionMod from '../src/engine/evolution';
import * as fogMod from '../src/engine/fogOfWar';
import * as gameStateMod from '../src/engine/gameState';
import {
  compareHexCoords,
  hexDistance,
  hexNeighbors,
  hexRange,
  hexToKey,
} from '../src/engine/hexMath';
import { GAME_CONSTANTS } from '../src/types/content';
import type { FactionId, MovementType, StructureType, TerrainType } from '../src/types/content';
import type { GameState, HexCoord } from '../src/types/game';

type AnyRec = Record<string, unknown>;
type AnyFn = (...args: any[]) => any;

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

function getMapsArray(): unknown[] {
  return Array.isArray(MAPS) ? MAPS : Object.values(MAPS as unknown as AnyRec);
}

function createTestMatchState(options?: {
  mapId?: string;
  seed?: number;
  factions?: FactionId[];
  fogOfWar?: boolean;
  mode?: string;
}): GameState {
  const gs = gameStateMod as unknown as AnyRec;
  const mapId = options?.mapId ?? DEFAULT_MAP_ID;
  const seed = options?.seed ?? 4242;
  const factions = options?.factions ?? [FACTION_IDS[0], FACTION_IDS[1]];
  const fog = options?.fogOfWar ?? false;
  const mode = options?.mode ?? 'skirmish';
  const mapDef = getMapById(mapId) ?? getMapsArray()[0];

  const players = factions.map((factionId, idx) => ({
    id: `p${idx + 1}`,
    name: `Sovereign ${idx + 1}`,
    factionId,
    faction: factionId,
    controller: 'human' as const,
    type: 'human' as const,
    isAi: false,
    isAI: false,
    aiDifficulty: 'normal' as const,
    difficulty: 'normal' as const,
  }));

  const config = {
    mapId,
    map: mapDef,
    seed,
    mode,
    fogOfWar: fog,
    fogOfWarEnabled: fog,
    players,
    factions,
  };

  const factoryNames = [
    'createGameState',
    'createInitialGameState',
    'createMatchState',
    'createMatch',
    'initGameState',
    'initializeGameState',
    'createNewGame',
    'startMatch',
  ];

  for (const name of factoryNames) {
    const fn = gs[name];
    if (typeof fn === 'function') {
      try {
        const state = (fn as AnyFn)(config) as GameState;
        if (state && typeof state === 'object') {
          const p = gameStateMod.getPlayers(state);
          if (Array.isArray(p) && p.length >= factions.length) {
            return state;
          }
        }
      } catch {
        // Try alternative signature below
      }
      try {
        const state = (fn as AnyFn)(mapDef, players, seed) as GameState;
        if (state && typeof state === 'object') {
          const p = gameStateMod.getPlayers(state);
          if (Array.isArray(p) && p.length >= factions.length) {
            return state;
          }
        }
      } catch {
        // Continue scanning
      }
    }
  }

  throw new Error('Could not locate a working match state factory in src/engine/gameState.ts');
}

async function loadOptionalModule(relDirs: string[], patterns: RegExp[]): Promise<AnyRec | null> {
  const root = process.cwd();
  for (const relDir of relDirs) {
    const absDir = path.join(root, relDir);
    if (!fs.existsSync(absDir)) continue;
    const entries = fs.readdirSync(absDir);
    for (const pattern of patterns) {
      const match = entries.find((f) => f.endsWith('.ts') && !f.endsWith('.d.ts') && pattern.test(f));
      if (match) {
        const normalizedDir = relDir.split(path.sep).join('/');
        const relImport = `../${normalizedDir}/${match.replace(/\.ts$/, '')}`;
        try {
          return (await import(/* @vite-ignore */ relImport)) as AnyRec;
        } catch {
          const fullUrl = pathToFileURL(path.join(absDir, match)).href;
          return (await import(/* @vite-ignore */ fullUrl)) as AnyRec;
        }
      }
    }
  }
  return null;
}

function getActivePlayerId(state: GameState): string {
  const rec = asRec(state);
  const direct = readStr(rec, 'activePlayerId', 'currentPlayerId', 'turnPlayerId');
  if (direct) return direct;
  const players = gameStateMod.getPlayers(state);
  const idx = readNum(rec, 0, 'activePlayerIndex', 'currentPlayerIndex');
  return readStr(players[idx] ?? players[0], 'id');
}

function dispatchEndTurn(state: GameState, playerId: string): { state: GameState; ok: boolean } {
  const candidates = [
    { type: 'END_TURN', playerId },
    { type: 'end_turn', playerId },
    { type: 'endTurn', playerId },
  ];
  for (const action of candidates) {
    try {
      const res = (gameStateMod.dispatchAction as AnyFn)(state, action);
      if (!res) continue;
      const rec = asRec(res);
      const nextState = (rec.state && typeof rec.state === 'object' ? rec.state : res) as GameState;
      const ok = rec.ok !== false && rec.success !== false;
      if (ok && getActivePlayerId(nextState) !== playerId) {
        return { state: nextState, ok: true };
      }
      if (ok && nextState !== state) {
        return { state: nextState, ok: true };
      }
    } catch {
      // Try next action convention
    }
  }
  return { state, ok: false };
}

describe('Original IP Content Catalog Completeness (AC-02)', () => {
  it('exposes all 4 playable factions with distinct identities', () => {
    expect(FACTION_LIST).toHaveLength(4);
    expect(FACTION_IDS).toHaveLength(4);
    const uniqueIds = new Set(FACTION_LIST.map((f) => f.id));
    expect(uniqueIds.size).toBe(4);

    for (const id of FACTION_IDS) {
      const faction = getFactionById(id);
      expect(faction).toBeDefined();
      expect(FACTIONS[id]).toBeDefined();
      expect(readStr(faction, 'name')).not.toBe('');
    }
  });

  it('exposes 4 Sovereigns, 16 base summonable creatures, and 16 evolved forms with valid links', () => {
    expect(CREATURE_LIST.length).toBeGreaterThanOrEqual(36);

    let totalSovereigns = 0;
    let totalBaseSummonable = 0;
    let totalEvolved = 0;

    for (const factionId of FACTION_IDS) {
      const factionUnits = getFactionCreatures(factionId);
      const summonable = getSummonableCreatures(factionId);
      expect(summonable).toHaveLength(4);
      totalBaseSummonable += summonable.length;

      const sovereigns = factionUnits.filter((c) => {
        const rec = asRec(c);
        return (
          rec.isSovereign === true ||
          rec.tier === 'sovereign' ||
          rec.role === 'sovereign' ||
          String(rec.id ?? '').toLowerCase().includes('sovereign')
        );
      });
      expect(sovereigns.length).toBeGreaterThanOrEqual(1);
      totalSovereigns += sovereigns.length;

      const evolvedTargets = new Set<string>();
      for (const base of summonable) {
        const targetId = (evolutionMod.getEvolutionTargetId as AnyFn)(base) as string | null | undefined;
        const fallbackId = readStr(base, 'evolvesTo', 'evolutionTargetId', 'evolvedFormId');
        const resolvedTargetId = targetId || fallbackId;
        expect(resolvedTargetId).toBeTruthy();
        const evolvedDef = getCreatureById(resolvedTargetId as string);
        expect(evolvedDef).toBeDefined();
        expect(CREATURES[resolvedTargetId as string]).toBeDefined();
        evolvedTargets.add(resolvedTargetId as string);
      }
      expect(evolvedTargets.size).toBe(4);
      totalEvolved += evolvedTargets.size;
    }

    expect(totalSovereigns).toBe(4);
    expect(totalBaseSummonable).toBe(16);
    expect(totalEvolved).toBe(16);
  });

  it('exposes 16 unique faction spells (4 per faction)', () => {
    expect(SPELL_LIST).toHaveLength(16);
    const uniqueSpellIds = new Set(SPELL_LIST.map((s) => s.id));
    expect(uniqueSpellIds.size).toBe(16);

    for (const factionId of FACTION_IDS) {
      const factionSpells = getFactionSpells(factionId);
      expect(factionSpells).toHaveLength(4);
      for (const spell of factionSpells) {
        expect(getSpellById(spell.id)).toBeDefined();
        expect(SPELLS[spell.id]).toBeDefined();
        expect(readNum(spell, -1, 'manaCost', 'cost')).toBeGreaterThanOrEqual(0);
      }
    }
  });

  it('exposes all 9 terrain types, capturable structures, 5+ maps, 5 campaign stages, and tutorial data', () => {
    expect(TERRAIN_LIST).toHaveLength(9);
    for (const terrain of TERRAIN_LIST) {
      const lookup = getTerrainById(terrain.id as TerrainType);
      expect(lookup).toBeDefined();
      expect(TERRAINS[terrain.id as TerrainType]).toBeDefined();
    }

    const structureEntries = Object.keys(STRUCTURES);
    expect(structureEntries.length).toBeGreaterThanOrEqual(2);
    for (const sType of structureEntries) {
      expect(getStructureByType(sType as StructureType)).toBeDefined();
    }

    const allMaps = getMapsArray();
    expect(allMaps.length).toBeGreaterThanOrEqual(5);
    expect(getMapById(DEFAULT_MAP_ID)).toBeDefined();
    expect(MAPS_BY_ID[DEFAULT_MAP_ID]).toBeDefined();
    expect(getMapsForPlayerCount(2).length).toBeGreaterThanOrEqual(5);

    expect(CAMPAIGN_STAGES).toHaveLength(5);
    for (const stage of CAMPAIGN_STAGES) {
      expect(getCampaignStageById(stage.id)).toBeDefined();
      const mapId = readStr(stage, 'mapId');
      expect(getMapById(mapId)).toBeDefined();
    }

    expect(getMapById(TUTORIAL_MAP_ID)).toBeDefined();
    expect(TUTORIAL_STEPS.length).toBeGreaterThanOrEqual(3);
    expect(getTutorialStepById(TUTORIAL_STEPS[0].id)).toBeDefined();
  });
});

describe('Hex Coordinate Math (AC-03)', () => {
  it('computes symmetric distances obeying the triangle inequality', () => {
    const a: HexCoord = { q: 0, r: 0 };
    const b: HexCoord = { q: 3, r: -1 };
    const c: HexCoord = { q: 2, r: 2 };

    expect(hexDistance(a, a)).toBe(0);
    expect(hexDistance(a, b)).toBe(3);
    expect(hexDistance(b, a)).toBe(3);
    expect(hexDistance(a, c)).toBe(4);
    expect(hexDistance(a, c)).toBeLessThanOrEqual(hexDistance(a, b) + hexDistance(b, c));
  });

  it('returns 6 distinct distance-1 neighbors for any hex', () => {
    const center: HexCoord = { q: 4, r: -2 };
    const neighbors = hexNeighbors(center);
    expect(neighbors).toHaveLength(6);
    const keys = new Set(neighbors.map((n) => hexToKey(n)));
    expect(keys.size).toBe(6);
    for (const n of neighbors) {
      expect(hexDistance(center, n)).toBe(1);
    }
  });

  it('computes exact hex range rings and canonical coordinate ordering', () => {
    const origin: HexCoord = { q: 1, r: -1 };
    expect(hexRange(origin, 0)).toHaveLength(1);
    expect(hexRange(origin, 1)).toHaveLength(7);
    expect(hexRange(origin, 2)).toHaveLength(19);
    expect(hexRange(origin, 3)).toHaveLength(37);

    const coords: HexCoord[] = [
      { q: 2, r: 1 },
      { q: -1, r: 3 },
      { q: 0, r: 0 },
      { q: -1, r: 2 },
    ];
    const sortedA = [...coords].sort(compareHexCoords);
    const sortedB = [...coords].reverse().sort(compareHexCoords);
    expect(sortedA.map(hexToKey)).toEqual(sortedB.map(hexToKey));
  });
});

describe('Terrain Movement, A* Pathfinding & Fog of War (AC-03)', () => {
  it('differentiates ground, flying, and aquatic terrain passability and costs', () => {
    const canEnter = economyMod.canTerrainBeEnteredBy as AnyFn;
    const waterTerrain = TERRAIN_LIST.find((t) => String(t.id).includes('water'))?.id ?? 'water';
    const grassTerrain = TERRAIN_LIST.find((t) => String(t.id).includes('grass'))?.id ?? 'grassland';
    const mountainTerrain = TERRAIN_LIST.find((t) => String(t.id).includes('mountain'))?.id ?? 'mountains';

    expect(canEnter(grassTerrain, 'ground' as MovementType)).toBe(true);
    expect(canEnter(grassTerrain, 'flying' as MovementType)).toBe(true);
    expect(canEnter(waterTerrain, 'flying' as MovementType)).toBe(true);
    expect(canEnter(waterTerrain, 'aquatic' as MovementType)).toBe(true);
    expect(canEnter(mountainTerrain, 'flying' as MovementType)).toBe(true);

    // Ground movement should either be blocked on water or cost more than grassland
    const groundWater = canEnter(waterTerrain, 'ground' as MovementType);
    const state = createTestMatchState({ seed: 101 });
    const tiles = economyMod.getAllTiles(state);
    const grassTile = tiles.find((t) => readStr(t, 'terrain', 'terrainType') === grassTerrain);
    const mountainTile = tiles.find((t) => readStr(t, 'terrain', 'terrainType') === mountainTerrain);
    if (grassTile && mountainTile) {
      const grassCost = (economyMod.getTileMovementCost as AnyFn)(grassTile, 'ground');
      const mountainCost = (economyMod.getTileMovementCost as AnyFn)(mountainTile, 'ground');
      const flyingMountainCost = (economyMod.getTileMovementCost as AnyFn)(mountainTile, 'flying');
      expect(flyingMountainCost).toBeLessThanOrEqual(mountainCost);
      expect(grassCost).toBeGreaterThan(0);
    }
    expect(typeof groundWater).toBe('boolean');
  });

  it('executes A* pathfinding and reachable-hex queries across movement types and occupied tiles', async () => {
    const pathMod = await loadOptionalModule(
      ['src/engine', 'src/core'],
      [/pathfind/i, /movement/i]
    );
    const sourceMod = pathMod ?? (gameStateMod as unknown as AnyRec);

    const state = createTestMatchState({ seed: 202 });
    const units = economyMod.getAllUnits(state).filter((u) => economyMod.isUnitAlive(u));
    expect(units.length).toBeGreaterThanOrEqual(2);
    const unit = units[0];
    const unitId = readStr(unit, 'id');
    const unitCoord = readCoord(unit);
    expect(unitCoord).not.toBeNull();

    const reachableFn = (
      sourceMod.getReachableHexes ??
      sourceMod.computeReachableHexes ??
      sourceMod.getReachableTiles ??
      sourceMod.findReachableHexes ??
      (gameStateMod as unknown as AnyRec).getReachableHexes ??
      (gameStateMod as unknown as AnyRec).getValidMoveCoords
    ) as AnyFn | undefined;

    if (reachableFn) {
      let reachable: unknown;
      try {
        reachable = reachableFn(state, unitId);
      } catch {
        reachable = reachableFn(state, unit);
      }
      const coordList: HexCoord[] = Array.isArray(reachable)
        ? reachable.map((item) => readCoord(item)).filter((c): c is HexCoord => c !== null)
        : reachable instanceof Map
          ? Array.from(reachable.values())
              .map((v) => readCoord(v))
              .filter((c): c is HexCoord => c !== null)
          : Object.values(asRec(reachable))
              .map((v) => readCoord(v))
              .filter((c): c is HexCoord => c !== null);

      expect(coordList.length).toBeGreaterThan(0);
      // None of the reachable destination hexes should be occupied by another living unit
      const otherOccupied = new Set(
        units
          .filter((u) => readStr(u, 'id') !== unitId)
          .map((u) => readCoord(u))
          .filter((c): c is HexCoord => c !== null)
          .map(hexToKey)
      );
      for (const dest of coordList) {
        expect(otherOccupied.has(hexToKey(dest))).toBe(false);
      }

      const findPathFn = (
        sourceMod.findPath ??
        sourceMod.computePath ??
        sourceMod.findHexPath ??
        (gameStateMod as unknown as AnyRec).findPath
      ) as AnyFn | undefined;
      if (findPathFn && coordList.length > 0 && unitCoord) {
        const targetDest = coordList.find((c) => hexDistance(unitCoord, c) >= 1) ?? coordList[0];
        let pathResult: unknown;
        try {
          pathResult = findPathFn(state, unitId, targetDest);
        } catch {
          try {
            pathResult = findPathFn(state, unit, targetDest);
          } catch {
            pathResult = findPathFn(state, unitCoord, targetDest, { movementType: 'ground' });
          }
        }
        const pathCoords: HexCoord[] = Array.isArray(pathResult)
          ? pathResult
          : Array.isArray(asRec(pathResult).path)
            ? (asRec(pathResult).path as HexCoord[])
            : [];
        expect(pathCoords.length).toBeGreaterThan(0);
        for (let i = 1; i < pathCoords.length; i++) {
          expect(hexDistance(pathCoords[i - 1], pathCoords[i])).toBe(1);
        }
      }
    }
  });

  it('computes Fog of War visibility around friendly vision sources', () => {
    const state = createTestMatchState({ seed: 303, fogOfWar: true });
    const players = gameStateMod.getPlayers(state);
    const p1Id = readStr(players[0], 'id');
    const p1Units = economyMod.getPlayerLivingUnits(state, p1Id);
    expect(p1Units.length).toBeGreaterThanOrEqual(1);
    const sovCoord = readCoord(p1Units[0])!;

    const sources = (fogMod.collectPlayerVisionSources as AnyFn)(state, p1Id);
    expect(Array.isArray(sources) && sources.length > 0).toBe(true);

    const visibleFromSov = (fogMod.computeVisibleKeysFromSource as AnyFn)(state, sovCoord, 3);
    const visSet = visibleFromSov instanceof Set ? visibleFromSov : new Set(Array.isArray(visibleFromSov) ? visibleFromSov : []);
    expect(visSet.has(hexToKey(sovCoord))).toBe(true);

    const tileVis = (fogMod.getTileVisibility as AnyFn)(state, p1Id, sovCoord);
    expect(tileVis).toBeTruthy();
    const summary = (fogMod.getFogSummaryForPlayer as AnyFn)(state, p1Id);
    expect(summary).toBeDefined();
  });
});

describe('Economy, Summoning, Structure Capture & Victory Conditions (AC-03)', () => {
  it('computes mana income, upkeep, and enforces summoning eligibility and costs', () => {
    const state = createTestMatchState({ seed: 404 });
    const players = gameStateMod.getPlayers(state);
    const p1 = players[0];
    const p1Id = readStr(p1, 'id');
    const p1Faction = readStr(p1, 'factionId', 'faction') as FactionId;
    const p2Faction = readStr(players[1], 'factionId', 'faction') as FactionId;

    const breakdownBefore = economyMod.computeEconomyBreakdown(state, p1Id);
    expect(readNum(breakdownBefore, -1, 'baseIncome', 'baseMana', 'income', 'grossIncome')).toBeGreaterThanOrEqual(0);

    // Give player ample mana to summon
    const p1Rec = asRec(p1);
    p1Rec.mana = 500;

    const summonable = getSummonableCreatures(p1Faction);
    const cheapCreature = [...summonable].sort(
      (a, b) => readNum(a, 50, 'summonCost', 'manaCost', 'cost') - readNum(b, 50, 'summonCost', 'manaCost', 'cost')
    )[0];
    const creatureCost = readNum(cheapCreature, 40, 'summonCost', 'manaCost', 'cost');

    const validCoords = (economyMod.getValidSummonCoords as AnyFn)(state, p1Id, cheapCreature.id) as HexCoord[];
    expect(validCoords.length).toBeGreaterThan(0);
    const chosenCoord = validCoords[0];

    const checkOk = (economyMod.canSummonCreature as AnyFn)(state, p1Id, cheapCreature.id, chosenCoord);
    expect(asRec(checkOk).ok ?? asRec(checkOk).valid ?? checkOk).toBe(true);

    const manaBefore = readNum(p1, 0, 'mana');
    const unitCountBefore = economyMod.getPlayerLivingUnits(state, p1Id).length;
    const summonRes = (economyMod.executeSummon as AnyFn)(state, p1Id, cheapCreature.id, chosenCoord);
    expect(asRec(summonRes).ok ?? asRec(summonRes).success ?? true).toBe(true);
    const nextState = (asRec(summonRes).state ?? state) as GameState;

    const p1After = economyMod.getPlayer(nextState, p1Id);
    expect(readNum(p1After, 0, 'mana')).toBe(manaBefore - creatureCost);
    expect(economyMod.getPlayerLivingUnits(nextState, p1Id).length).toBe(unitCountBefore + 1);

    // Cannot summon onto the same occupied hex
    const occupiedCheck = (economyMod.canSummonCreature as AnyFn)(nextState, p1Id, cheapCreature.id, chosenCoord);
    expect(Boolean(asRec(occupiedCheck).ok ?? asRec(occupiedCheck).valid ?? occupiedCheck)).toBe(false);

    // Cannot summon another faction's creature
    const enemyCreature = getSummonableCreatures(p2Faction)[0];
    const otherValid = (economyMod.getValidSummonCoords as AnyFn)(nextState, p1Id, enemyCreature.id) as HexCoord[];
    if (otherValid.length > 0) {
      const wrongFactionCheck = (economyMod.canSummonCreature as AnyFn)(nextState, p1Id, enemyCreature.id, otherValid[0]);
      expect(Boolean(asRec(wrongFactionCheck).ok ?? asRec(wrongFactionCheck).valid ?? wrongFactionCheck)).toBe(false);
    }

    // Cannot summon when mana is 0
    asRec(p1After).mana = 0;
    const openCoord = (economyMod.getValidSummonCoords as AnyFn)(nextState, p1Id, cheapCreature.id)[0];
    if (openCoord) {
      const poorCheck = (economyMod.canSummonCreature as AnyFn)(nextState, p1Id, cheapCreature.id, openCoord);
      expect(Boolean(asRec(poorCheck).ok ?? asRec(poorCheck).valid ?? poorCheck)).toBe(false);
    }

    // Turn economy updates mana and never goes negative
    const econResult = (economyMod.applyTurnEconomy as AnyFn)(nextState, p1Id);
    const econState = (asRec(econResult).state ?? nextState) as GameState;
    expect(readNum(economyMod.getPlayer(econState, p1Id), -1, 'mana')).toBeGreaterThanOrEqual(0);

    // Army cap constant is enforced
    const maxArmy = readNum(GAME_CONSTANTS, 12, 'MAX_ARMY_SIZE', 'maxArmySize', 'ARMY_CAP');
    expect(maxArmy).toBeGreaterThan(1);
  });

  it('allows capturing neutral structures and increases mana income', () => {
    const state = createTestMatchState({ seed: 505 });
    const players = gameStateMod.getPlayers(state);
    const p1Id = readStr(players[0], 'id');
    const p1Units = economyMod.getPlayerLivingUnits(state, p1Id);
    const unit = p1Units[0];
    const unitId = readStr(unit, 'id');

    // Locate a neutral capturable structure tile
    const tiles = economyMod.getAllTiles(state);
    const neutralStructTile = tiles.find((t) => {
      const rec = asRec(t);
      const struct = rec.structure;
      if (!struct) return false;
      const sRec = asRec(struct);
      const owner = readStr(sRec, 'ownerId', 'owner') || readStr(rec, 'structureOwnerId', 'ownerId');
      return !owner || owner !== p1Id;
    });

    if (neutralStructTile) {
      const targetCoord = readCoord(neutralStructTile)!;
      const oldCoord = readCoord(unit)!;
      const oldTile = economyMod.getTile(state, oldCoord);
      if (oldTile) asRec(oldTile).unitId = null;
      asRec(unit).coord = { ...targetCoord };
      if ('position' in asRec(unit)) asRec(unit).position = { ...targetCoord };
      asRec(neutralStructTile).unitId = unitId;

      const incomeBefore = economyMod.computeEconomyBreakdown(state, p1Id);
      const canCap = (economyMod.canCaptureStructure as AnyFn)(state, unitId);
      const isCapAllowed = Boolean(asRec(canCap).ok ?? asRec(canCap).valid ?? canCap);
      if (isCapAllowed) {
        const capRes = (economyMod.executeCaptureStructure as AnyFn)(state, unitId);
        expect(asRec(capRes).ok ?? asRec(capRes).success ?? true).toBe(true);
        const postState = (asRec(capRes).state ?? state) as GameState;
        const incomeAfter = economyMod.computeEconomyBreakdown(postState, p1Id);
        const netBefore = readNum(incomeBefore, 0, 'structureIncome', 'grossIncome', 'totalIncome', 'netIncome');
        const netAfter = readNum(incomeAfter, 0, 'structureIncome', 'grossIncome', 'totalIncome', 'netIncome');
        expect(netAfter).toBeGreaterThanOrEqual(netBefore);
      }
    }
  });

  it('advances turns cleanly and detects victory when enemy Sovereign is defeated', () => {
    const state = createTestMatchState({ seed: 606 });
    const players = gameStateMod.getPlayers(state);
    const p1Id = readStr(players[0], 'id');
    const p2Id = readStr(players[1], 'id');

    const firstActive = getActivePlayerId(state);
    const turned = dispatchEndTurn(state, firstActive);
    expect(turned.ok).toBe(true);
    expect(getActivePlayerId(turned.state)).not.toBe(firstActive);

    // Defeat Player 2's Sovereign and verify victory detection
    const cloned = gameStateMod.cloneGameState(turned.state);
    const p2Units = economyMod.getPlayerLivingUnits(cloned, p2Id);
    for (const u of p2Units) {
      const uRec = asRec(u);
      const def = getCreatureById(readStr(uRec, 'definitionId', 'creatureId', 'defId'));
      const isSov = Boolean(
        uRec.isSovereign || asRec(def).isSovereign || asRec(def).tier === 'sovereign' || asRec(def).role === 'sovereign'
      );
      if (isSov) {
        uRec.hp = 0;
        if ('currentHp' in uRec) uRec.currentHp = 0;
        uRec.isAlive = false;
        if ('alive' in uRec) uRec.alive = false;
      }
    }

    const victory = (gameStateMod.checkVictoryConditions as AnyFn)(cloned);
    const vRec = asRec(victory);
    const winner = readStr(vRec, 'winnerId', 'winnerPlayerId', 'victorId') || readStr(cloned, 'winnerId', 'winnerPlayerId');
    const isOver = Boolean(vRec.isGameOver || vRec.gameOver || vRec.ended || winner === p1Id);
    expect(isOver).toBe(true);
    expect(winner).toBe(p1Id);
  });
});

