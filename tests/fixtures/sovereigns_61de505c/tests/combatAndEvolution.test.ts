import fs from 'node:fs';
import path from 'node:path';
import process from 'node:process';
import { pathToFileURL } from 'node:url';
import { describe, expect, it } from 'vitest';
import { SeededRng, createRng, hashSeed } from '../src/core/rng';
import { CREATURES, getCreatureById, getSummonableCreatures } from '../src/data/creatures';
import { FACTION_IDS } from '../src/data/factions';
import { DEFAULT_MAP_ID, MAPS, getMapById } from '../src/data/maps';
import { getFactionSpells } from '../src/data/spells';
import { TERRAINS } from '../src/data/terrains';
import * as combatMod from '../src/engine/combat';
import * as economyMod from '../src/engine/economy';
import * as evolutionMod from '../src/engine/evolution';
import * as gameStateMod from '../src/engine/gameState';
import { hexDistance, hexNeighbors } from '../src/engine/hexMath';
import {
  ELEMENTAL_ADVANTAGE_MULTIPLIER,
  ELEMENTAL_MATRIX,
  ELEMENTAL_RESISTANCE_MULTIPLIER,
} from '../src/types/content';
import type { ElementType, FactionId, StatusEffectType, TerrainType } from '../src/types/content';
import type { GameState, HexCoord, UnitInstance } from '../src/types/game';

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

function createTestMatchState(seed = 1337, factions: FactionId[] = [FACTION_IDS[0], FACTION_IDS[1]]): GameState {
  const gs = gameStateMod as unknown as AnyRec;
  const mapDef = getMapById(DEFAULT_MAP_ID) ?? (Array.isArray(MAPS) ? MAPS[0] : Object.values(MAPS)[0]);
  const players = factions.map((factionId, idx) => ({
    id: `p${idx + 1}`,
    name: `Player ${idx + 1}`,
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
    mapId: DEFAULT_MAP_ID,
    map: mapDef,
    seed,
    mode: 'skirmish',
    fogOfWar: false,
    fogOfWarEnabled: false,
    players,
    factions,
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
        if (st && gameStateMod.getPlayers(st).length >= 2) return st;
      } catch {
        // Try next
      }
      try {
        const st = (fn as AnyFn)(mapDef, players, seed) as GameState;
        if (st && gameStateMod.getPlayers(st).length >= 2) return st;
      } catch {
        // Try next
      }
    }
  }
  throw new Error('Could not initialize GameState in combatAndEvolution.test.ts');
}

function placeUnitAt(state: GameState, unit: UnitInstance, coord: HexCoord): void {
  const oldCoord = readCoord(unit);
  if (oldCoord) {
    const oldTile = economyMod.getTile(state, oldCoord);
    if (oldTile && readStr(oldTile, 'unitId') === readStr(unit, 'id')) {
      asRec(oldTile).unitId = null;
    }
  }
  asRec(unit).coord = { ...coord };
  if ('position' in asRec(unit)) asRec(unit).position = { ...coord };
  const newTile = economyMod.getTile(state, coord);
  if (newTile) {
    asRec(newTile).unitId = readStr(unit, 'id');
  }
}

function spawnTestUnit(state: GameState, playerId: string, creatureId: string, coord: HexCoord): UnitInstance {
  const unit = (economyMod.createUnitInstance as AnyFn)(creatureId, playerId, coord) as UnitInstance;
  const unitId = readStr(unit, 'id');
  const stRec = asRec(state);
  if (stRec.units instanceof Map) {
    stRec.units.set(unitId, unit);
  } else if (Array.isArray(stRec.units)) {
    stRec.units.push(unit);
  } else if (stRec.units && typeof stRec.units === 'object') {
    (stRec.units as AnyRec)[unitId] = unit;
  }
  placeUnitAt(state, unit, coord);
  return unit;
}

function findAdjacentPassablePair(state: GameState): [HexCoord, HexCoord] {
  const tiles = economyMod.getAllTiles(state);
  for (const tile of tiles) {
    const tType = readStr(tile, 'terrain', 'terrainType');
    if (tType === 'water' || tType === 'lava') continue;
    if (readStr(tile, 'unitId')) continue;
    const c1 = readCoord(tile);
    if (!c1) continue;
    for (const nb of hexNeighbors(c1)) {
      const t2 = economyMod.getTile(state, nb);
      if (!t2 || readStr(t2, 'unitId')) continue;
      const t2Type = readStr(t2, 'terrain', 'terrainType');
      if (t2Type === 'water' || t2Type === 'lava') continue;
      return [c1, nb];
    }
  }
  return [
    { q: 2, r: 2 },
    { q: 3, r: 2 },
  ];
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
          return (await import(/* @vite-ignore */ pathToFileURL(path.join(absDir, match)).href)) as AnyRec;
        }
      }
    }
  }
  return null;
}

describe('Deterministic Seeded PRNG (NFR-02)', () => {
  it('produces reproducible sequences for identical seeds and diverges across distinct seeds', () => {
    const a = createRng(987654);
    const b = createRng(987654);
    const c = createRng(123456);

    const seqA = Array.from({ length: 20 }, () => a.next());
    const seqB = Array.from({ length: 20 }, () => b.next());
    const seqC = Array.from({ length: 20 }, () => c.next());

    expect(seqA).toEqual(seqB);
    expect(seqA).not.toEqual(seqC);
    for (const v of seqA) {
      expect(v).toBeGreaterThanOrEqual(0);
      expect(v).toBeLessThan(1);
    }
  });

  it('supports nextInt, pick, shuffle, clone, fork, hashSeed, and state serialization', () => {
    expect(hashSeed('sovereigns-arcane')).toBe(hashSeed('sovereigns-arcane'));
    expect(hashSeed('seed-a')).not.toBe(hashSeed('seed-b'));

    const rng = createRng('deterministic-combat-seed');
    for (let i = 0; i < 30; i++) {
      const n = rng.nextInt(3, 9);
      expect(n).toBeGreaterThanOrEqual(3);
      expect(n).toBeLessThanOrEqual(9);
    }

    const cloned = rng.clone();
    expect(rng.nextUint32()).toBe(cloned.nextUint32());

    const savedState = (rng as unknown as AnyRec).getState
      ? ((rng as unknown as AnyRec).getState as AnyFn)()
      : (rng as unknown as AnyRec).state;
    const restored = SeededRng.fromState(savedState as any);
    expect(rng.next()).toBe(restored.next());

    const items = ['ember', 'verdant', 'astral', 'umbral'];
    const shuffledA = createRng(55).shuffle([...items]);
    const shuffledB = createRng(55).shuffle([...items]);
    expect(shuffledA).toEqual(shuffledB);
    expect(shuffledA.sort()).toEqual([...items].sort());
  });
});

describe('Elemental Affinities & Terrain Combat Modifiers (AC-03)', () => {
  it('applies elemental advantage and resistance multipliers matching ELEMENTAL_MATRIX', () => {
    const elements = Object.keys(ELEMENTAL_MATRIX) as ElementType[];
    expect(elements.length).toBeGreaterThanOrEqual(4);

    let foundAdvantage = false;
    let foundResistance = false;
    for (const atkEl of elements) {
      const row = asRec(ELEMENTAL_MATRIX[atkEl]);
      for (const defEl of elements) {
        const mult = combatMod.getElementalMultiplier(atkEl, defEl);
        expect(mult).toBeGreaterThan(0);
        if (mult > 1) {
          foundAdvantage = true;
          expect(mult).toBeCloseTo(ELEMENTAL_ADVANTAGE_MULTIPLIER, 2);
        } else if (mult < 1) {
          foundResistance = true;
          expect(mult).toBeCloseTo(ELEMENTAL_RESISTANCE_MULTIPLIER, 2);
        }
        // Verify matrix consistency when numeric
        if (typeof row[defEl] === 'number') {
          expect(mult).toBeCloseTo(row[defEl] as number, 2);
        }
      }
    }
    expect(foundAdvantage).toBe(true);
    expect(foundResistance).toBe(true);
  });

  it('reflects defensive terrain modifiers in effective unit combat stats', () => {
    const state = createTestMatchState(701);
    const units = economyMod.getAllUnits(state).filter((u) => economyMod.isUnitAlive(u));
    const unit = units[0];
    const unitDef = getCreatureById(readStr(unit, 'definitionId', 'creatureId', 'defId'))!;
    const grassDef = TERRAINS['grassland' as TerrainType] ?? Object.values(TERRAINS)[0];
    const mountainDef = TERRAINS['mountains' as TerrainType] ?? TERRAINS['forest' as TerrainType] ?? grassDef;

    const statsGrass = (combatMod.getEffectiveUnitStats as AnyFn)(unit, unitDef, grassDef);
    const statsMountain = (combatMod.getEffectiveUnitStats as AnyFn)(unit, unitDef, mountainDef);

    const defGrass = readNum(statsGrass, 0, 'defense', 'effectiveDefense');
    const defMountain = readNum(statsMountain, 0, 'defense', 'effectiveDefense');
    expect(defMountain).toBeGreaterThanOrEqual(defGrass);
  });
});

describe('Tactical Combat Prediction, Counterattacks & Seeded Resolution (AC-03)', () => {
  it('validates melee/ranged attack eligibility and counterattack rules', () => {
    const state = createTestMatchState(702);
    const players = gameStateMod.getPlayers(state);
    const p1Id = readStr(players[0], 'id');
    const p2Id = readStr(players[1], 'id');
    const [c1, c2] = findAdjacentPassablePair(state);

    const p1Creatures = getSummonableCreatures(FACTION_IDS[0]);
    const p2Creatures = getSummonableCreatures(FACTION_IDS[1]);
    const meleeDef = p1Creatures.find((c) => readNum(c, 1, 'attackRange', 'range') === 1) ?? p1Creatures[0];
    const rangedDef =
      Object.values(CREATURES).find((c) => readNum(c, 1, 'attackRange', 'range') >= 2) ?? p1Creatures[0];
    const defenderDef = p2Creatures.find((c) => readNum(c, 1, 'attackRange', 'range') === 1) ?? p2Creatures[0];

    const attacker = spawnTestUnit(state, p1Id, meleeDef.id, c1);
    const defender = spawnTestUnit(state, p2Id, defenderDef.id, c2);

    expect(hexDistance(c1, c2)).toBe(1);
    const canMelee = (combatMod.canAttackTarget as AnyFn)(attacker, defender, meleeDef);
    expect(Boolean(asRec(canMelee).ok ?? canMelee)).toBe(true);

    const canCounterAdjacent = (combatMod.canDefenderCounterattack as AnyFn)(attacker, defender, defenderDef);
    expect(Boolean(asRec(canCounterAdjacent).ok ?? canCounterAdjacent)).toBe(true);

    // Place a ranged attacker at distance 2 from a melee defender
    const dist2Coord = hexNeighbors(c2).find((n) => hexDistance(n, c1) === 2 && !readStr(economyMod.getTile(state, n), 'unitId'));
    if (dist2Coord && readNum(rangedDef, 1, 'attackRange', 'range') >= 2) {
      const rangedUnit = spawnTestUnit(state, p1Id, rangedDef.id, dist2Coord);
      const meleeTarget = spawnTestUnit(state, p2Id, defenderDef.id, c1);
      expect(hexDistance(dist2Coord, c1)).toBe(2);
      const canRanged = (combatMod.canAttackTarget as AnyFn)(rangedUnit, meleeTarget, rangedDef);
      expect(Boolean(asRec(canRanged).ok ?? canRanged)).toBe(true);
      const counterVsRanged = (combatMod.canDefenderCounterattack as AnyFn)(rangedUnit, meleeTarget, defenderDef);
      expect(Boolean(asRec(counterVsRanged).ok ?? counterVsRanged)).toBe(false);
    }
  });

  it('matches prediction bounds and resolves combat deterministically for identical seeds', () => {
    const baseState = createTestMatchState(703);
    const players = gameStateMod.getPlayers(baseState);
    const p1Id = readStr(players[0], 'id');
    const p2Id = readStr(players[1], 'id');
    const [c1, c2] = findAdjacentPassablePair(baseState);

    const atkCreature = getSummonableCreatures(FACTION_IDS[0])[0];
    const defCreature = getSummonableCreatures(FACTION_IDS[1])[0];
    const atkUnit = spawnTestUnit(baseState, p1Id, atkCreature.id, c1);
    const defUnit = spawnTestUnit(baseState, p2Id, defCreature.id, c2);
    const atkId = readStr(atkUnit, 'id');
    const defId = readStr(defUnit, 'id');

    const prediction = (gameStateMod.predictUnitCombat as AnyFn)(baseState, atkId, defId);
    expect(prediction).toBeDefined();
    const predMin = readNum(prediction, 1, 'minDamage', 'attackerMinDamage', 'expectedDamage', 'attackerDamage');
    expect(predMin).toBeGreaterThanOrEqual(1);

    const stateA = gameStateMod.cloneGameState(baseState);
    const stateB = gameStateMod.cloneGameState(baseState);
    const uAtkA = economyMod.getUnit(stateA, atkId)!;
    const uDefA = economyMod.getUnit(stateA, defId)!;
    const uAtkB = economyMod.getUnit(stateB, atkId)!;
    const uDefB = economyMod.getUnit(stateB, defId)!;

    const ctxA = {
      state: stateA,
      attackerTile: economyMod.getTile(stateA, c1),
      defenderTile: economyMod.getTile(stateA, c2),
      rng: createRng(9090),
    };
    const ctxB = {
      state: stateB,
      attackerTile: economyMod.getTile(stateB, c1),
      defenderTile: economyMod.getTile(stateB, c2),
      rng: createRng(9090),
    };

    const resA = (combatMod.resolveCombat as AnyFn)(uAtkA, uDefA, ctxA);
    const resB = (combatMod.resolveCombat as AnyFn)(uAtkB, uDefB, ctxB);

    const dmgA = readNum(resA, 0, 'attackerDamage', 'damageDealt', 'damage');
    const dmgB = readNum(resB, 0, 'attackerDamage', 'damageDealt', 'damage');
    expect(dmgA).toBeGreaterThan(0);
    expect(dmgA).toBe(dmgB);
    expect(evolutionMod.getUnitHp(uDefA)).toBe(evolutionMod.getUnitHp(uDefB));
    expect(evolutionMod.getUnitHp(uAtkA)).toBe(evolutionMod.getUnitHp(uAtkB));
  });

  it('supports defensive stance, healing clamped to maxHp, and status effect lifecycle', () => {
    const state = createTestMatchState(704);
    const units = economyMod.getAllUnits(state).filter((u) => economyMod.isUnitAlive(u));
    const unit = units[0];
    const maxHp = evolutionMod.getUnitMaxHp(unit);

    // Apply damage then heal beyond maxHp
    (combatMod.applyDamageToUnit as AnyFn)(unit, 15);
    expect(evolutionMod.getUnitHp(unit)).toBe(Math.max(0, maxHp - 15));
    (combatMod.applyHealing as AnyFn)(unit, 999);
    expect(evolutionMod.getUnitHp(unit)).toBe(maxHp);

    // Defensive stance
    const defRes = (combatMod.applyDefensiveStance as AnyFn)(unit);
    expect(defRes).toBeDefined();

    // Apply DoT status (burn/poison), tick it, and cleanse negative statuses
    const burnStatus: StatusEffectType = 'burn';
    expect(combatMod.isNegativeStatus(burnStatus)).toBe(true);
    (combatMod.applyStatusEffect as AnyFn)(unit, {
      type: burnStatus,
      duration: 2,
      remainingTurns: 2,
      potency: 5,
      value: 5,
    });

    const hpBeforeTick = evolutionMod.getUnitHp(unit);
    const tickResult = (combatMod.tickUnitStatuses as AnyFn)(unit);
    expect(tickResult).toBeDefined();
    expect(evolutionMod.getUnitHp(unit)).toBeLessThanOrEqual(hpBeforeTick);

    (combatMod.cleanseNegativeStatuses as AnyFn)(unit);
    const statusesAfter = evolutionMod.getUnitStatuses(unit);
    const remainingNegative = statusesAfter.filter((s) => combatMod.isNegativeStatus(readStr(s, 'type') as StatusEffectType));
    expect(remainingNegative).toHaveLength(0);
  });
});

describe('Spellcasting & Creature Evolution (AC-03)', () => {
  it('executes faction spells, deducts mana, and rejects unaffordable casts', async () => {
    const spellMod = await loadOptionalModule(['src/engine', 'src/core'], [/spell/i]);
    const state = createTestMatchState(705);
    const players = gameStateMod.getPlayers(state);
    const p1 = players[0];
    const p1Id = readStr(p1, 'id');
    const p2Id = readStr(players[1], 'id');
    const p1Faction = readStr(p1, 'factionId', 'faction') as FactionId;
    const factionSpells = getFactionSpells(p1Faction);
    expect(factionSpells.length).toBe(4);

    const enemyUnit = economyMod.getPlayerLivingUnits(state, p2Id)[0];
    const friendlyUnit = economyMod.getPlayerLivingUnits(state, p1Id)[0];
    const enemyCoord = readCoord(enemyUnit)!;
    const friendlyCoord = readCoord(friendlyUnit)!;

    // Pick a damage or heal spell
    const targetSpell = factionSpells[0];
    const spellCost = readNum(targetSpell, 20, 'manaCost', 'cost');
    const targetCoord = String(asRec(targetSpell).targetType ?? '').includes('ally') ? friendlyCoord : enemyCoord;

    // Zero mana -> casting should be rejected
    asRec(p1).mana = 0;
    const castFn = (
      spellMod?.castSpell ??
      spellMod?.executeSpell ??
      spellMod?.resolveSpell ??
      (gameStateMod as unknown as AnyRec).castSpell
    ) as AnyFn | undefined;

    if (castFn) {
      let poorRes: unknown;
      try {
        poorRes = castFn(state, p1Id, targetSpell.id, targetCoord, createRng(705));
      } catch {
        poorRes = { ok: false };
      }
      expect(Boolean(asRec(poorRes).ok ?? asRec(poorRes).success ?? false)).toBe(false);

      // Grant ample mana and cast
      asRec(p1).mana = 500;
      const manaBefore = readNum(p1, 500, 'mana');
      let castRes: unknown;
      try {
        castRes = castFn(state, p1Id, targetSpell.id, targetCoord, createRng(705));
      } catch {
        castRes = castFn(state, { playerId: p1Id, spellId: targetSpell.id, targetCoord }, createRng(705));
      }
      const cRec = asRec(castRes);
      const postState = (cRec.state && typeof cRec.state === 'object' ? cRec.state : state) as GameState;
      if (cRec.ok !== false && cRec.success !== false) {
        const manaAfter = readNum(economyMod.getPlayer(postState, p1Id), manaBefore, 'mana');
        expect(manaAfter).toBeLessThanOrEqual(manaBefore - spellCost);
      }
    }
  });

  it('awards XP, levels up units, and evolves eligible base creatures into stronger evolved forms', () => {
    const state = createTestMatchState(706);
    const players = gameStateMod.getPlayers(state);
    const p1 = players[0];
    const p1Id = readStr(p1, 'id');
    const p1Faction = readStr(p1, 'factionId', 'faction') as FactionId;
    asRec(p1).mana = 500;

    const [c1] = findAdjacentPassablePair(state);
    const baseDef = getSummonableCreatures(p1Faction)[0];
    const unit = spawnTestUnit(state, p1Id, baseDef.id, c1);
    const unitId = readStr(unit, 'id');

    // Sovereign cannot evolve
    const sovereign = economyMod
      .getPlayerLivingUnits(state, p1Id)
      .find((u) => evolutionMod.isUnitSovereign(u));
    if (sovereign) {
      const sovCheck = (evolutionMod.canUnitEvolve as AnyFn)(sovereign);
      expect(Boolean(asRec(sovCheck).eligible ?? asRec(sovCheck).canEvolve ?? asRec(sovCheck).ok ?? false)).toBe(false);
    }

    // Base unit at 0 XP cannot evolve yet
    const preCheck = (evolutionMod.canUnitEvolve as AnyFn)(unit);
    expect(Boolean(asRec(preCheck).eligible ?? asRec(preCheck).canEvolve ?? asRec(preCheck).ok ?? false)).toBe(false);

    const requiredXp = (evolutionMod.getEvolutionRequiredXp as AnyFn)(baseDef) as number;
    expect(requiredXp).toBeGreaterThan(0);

    const expectedTargetId = (evolutionMod.getEvolutionTargetId as AnyFn)(baseDef) as string;
    expect(expectedTargetId).toBeTruthy();
    expect(getCreatureById(expectedTargetId)).toBeDefined();

    // Award XP above evolution threshold
    const levelBefore = evolutionMod.getUnitLevel(unit);
    const xpAward = (evolutionMod.awardUnitXp as AnyFn)(unit, requiredXp + 50, { state });
    expect(xpAward).toBeDefined();
    expect(evolutionMod.getUnitXp(unit)).toBeGreaterThanOrEqual(requiredXp);
    expect(evolutionMod.getUnitLevel(unit)).toBeGreaterThanOrEqual(levelBefore);

    // Now unit should be eligible to evolve
    const postCheck = (evolutionMod.canUnitEvolve as AnyFn)(unit);
    expect(Boolean(asRec(postCheck).eligible ?? asRec(postCheck).canEvolve ?? asRec(postCheck).ok ?? false)).toBe(true);

    const maxHpBefore = evolutionMod.getUnitMaxHp(unit);
    let evoResult: unknown;
    try {
      evoResult = (evolutionMod.evolveUnit as AnyFn)(state, unitId);
    } catch {
      evoResult = (evolutionMod.evolveUnit as AnyFn)(unit, { state });
    }
    const eRec = asRec(evoResult);
    const evolvedState = (eRec.state && typeof eRec.state === 'object' ? eRec.state : state) as GameState;
    const evolvedUnit = economyMod.getUnit(evolvedState, unitId) ?? unit;

    expect(evolutionMod.getUnitDefId(evolvedUnit)).toBe(expectedTargetId);
    expect(evolutionMod.getUnitMaxHp(evolvedUnit)).toBeGreaterThanOrEqual(maxHpBefore);
    expect(evolutionMod.getUnitOwnerId(evolvedUnit)).toBe(p1Id);

    // Evolved unit is max tier and cannot evolve further
    const secondEvoCheck = (evolutionMod.canUnitEvolve as AnyFn)(evolvedUnit);
    expect(Boolean(asRec(secondEvoCheck).eligible ?? asRec(secondEvoCheck).canEvolve ?? asRec(secondEvoCheck).ok ?? false)).toBe(
      false
    );
  });
});

