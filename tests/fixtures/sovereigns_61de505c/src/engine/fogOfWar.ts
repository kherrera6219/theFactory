import { getCreatureById } from '../data/creatures.ts';
import { getStructureByType, getTerrainById } from '../data/terrains.ts';
import { GAME_CONSTANTS } from '../types/content.ts';
import type { StructureType, TerrainType } from '../types/content.ts';
import type {
  GameState,
  HexCoord,
  HexKey,
  PlayerId,
  PlayerState,
  TileState,
  UnitId,
  UnitInstance,
} from '../types/game.ts';
import { compareHexCoords, hexDistance, hexRange, hexToKey, keyToHex } from './hexMath.ts';

export type FogVisibility = 'unexplored' | 'explored' | 'visible';

export interface PlayerFogState {
  playerId: PlayerId;
  visible: HexKey[];
  explored: HexKey[];
  visibilityByHex: Record<HexKey, FogVisibility>;
  temporaryReveals: HexKey[];
}

export interface FogVisionSource {
  coord: HexCoord;
  range: number;
  elevated: boolean;
}

export interface FogSummary {
  totalTiles: number;
  visibleCount: number;
  exploredCount: number;
  unexploredCount: number;
  exploredRatio: number;
}

type AnyRecord = Record<string, unknown>;

const BLIND_STATUSES = new Set(['blind', 'blinded', 'obscured']);
const SIGHT_BOOST_STATUSES = new Set(['truesight', 'arcane_sight', 'farsight', 'far_sight', 'illuminated']);

function asRec(value: unknown): AnyRecord {
  return value !== null && typeof value === 'object' ? (value as AnyRecord) : {};
}

function readString(rec: AnyRecord, keys: readonly string[], fallback = ''): string {
  for (const key of keys) {
    const v = rec[key];
    if (typeof v === 'string' && v.length > 0) {
      return v;
    }
  }
  return fallback;
}

function readNumber(rec: AnyRecord, keys: readonly string[], fallback: number): number {
  for (const key of keys) {
    const v = rec[key];
    if (typeof v === 'number' && Number.isFinite(v)) {
      return v;
    }
  }
  return fallback;
}

function readOptionalNumber(rec: AnyRecord, keys: readonly string[]): number | null {
  for (const key of keys) {
    const v = rec[key];
    if (typeof v === 'number' && Number.isFinite(v)) {
      return v;
    }
  }
  return null;
}

function readBool(rec: AnyRecord, keys: readonly string[], fallback: boolean): boolean {
  for (const key of keys) {
    const v = rec[key];
    if (typeof v === 'boolean') {
      return v;
    }
  }
  return fallback;
}

function readCoord(rec: AnyRecord): HexCoord | null {
  if (typeof rec.q === 'number' && typeof rec.r === 'number') {
    return { q: rec.q, r: rec.r };
  }
  for (const nestedKey of ['coord', 'position', 'hex']) {
    const nested = asRec(rec[nestedKey]);
    if (typeof nested.q === 'number' && typeof nested.r === 'number') {
      return { q: nested.q, r: nested.r };
    }
  }
  return null;
}

function readConstant(keys: readonly string[], fallback: number): number {
  const constants = asRec(GAME_CONSTANTS);
  return readNumber(constants, keys, fallback);
}

function getTileMap(state: GameState): Record<HexKey, TileState> {
  const raw = asRec(state).tiles;
  return raw !== null && typeof raw === 'object' ? (raw as Record<HexKey, TileState>) : {};
}

function getUnitMap(state: GameState): Record<UnitId, UnitInstance> {
  const raw = asRec(state).units;
  return raw !== null && typeof raw === 'object' ? (raw as Record<UnitId, UnitInstance>) : {};
}

function getPlayers(state: GameState): PlayerState[] {
  const raw = asRec(state).players;
  return Array.isArray(raw) ? (raw as PlayerState[]) : [];
}

function getFogStore(state: GameState): Record<PlayerId, PlayerFogState> {
  const rec = asRec(state);
  if (rec.fogOfWar === null || typeof rec.fogOfWar !== 'object') {
    rec.fogOfWar = {};
  }
  return rec.fogOfWar as Record<PlayerId, PlayerFogState>;
}

function normalizeHexKey(coordOrKey: HexCoord | HexKey): HexKey {
  return typeof coordOrKey === 'string' ? coordOrKey : hexToKey(coordOrKey);
}

function sortHexKeys(keys: Iterable<HexKey>): HexKey[] {
  const list = Array.from(keys);
  list.sort((a, b) => compareHexCoords(keyToHex(a), keyToHex(b)));
  return list;
}

function isUnitAlive(unit: UnitInstance): boolean {
  const rec = asRec(unit);
  if (readBool(rec, ['isAlive'], true) === false) {
    return false;
  }
  const hp = readNumber(rec, ['hp', 'currentHp'], 1);
  return hp > 0;
}

function getUnitOwnerId(unit: UnitInstance): PlayerId {
  return readString(asRec(unit), ['ownerId', 'playerId']);
}

function getUnitStatusIds(unit: UnitInstance): string[] {
  const rec = asRec(unit);
  const raw = rec.statuses ?? rec.statusEffects;
  if (!Array.isArray(raw)) {
    return [];
  }
  const result: string[] = [];
  for (const item of raw) {
    if (typeof item === 'string') {
      result.push(item.toLowerCase());
    } else if (item !== null && typeof item === 'object') {
      const id = readString(asRec(item), ['type', 'id', 'status']);
      if (id) {
        result.push(id.toLowerCase());
      }
    }
  }
  return result;
}

function axialToCube(coord: HexCoord): { x: number; y: number; z: number } {
  const x = coord.q;
  const z = coord.r;
  const y = -x - z;
  return { x, y, z };
}

function cubeRoundToAxial(fx: number, fy: number, fz: number): HexCoord {
  let rx = Math.round(fx);
  let ry = Math.round(fy);
  let rz = Math.round(fz);

  const dx = Math.abs(rx - fx);
  const dy = Math.abs(ry - fy);
  const dz = Math.abs(rz - fz);

  if (dx > dy && dx > dz) {
    rx = -ry - rz;
  } else if (dy > dz) {
    ry = -rx - rz;
  } else {
    rz = -rx - ry;
  }

  return { q: rx === 0 ? 0 : rx, r: rz === 0 ? 0 : rz };
}

function traceHexLine(origin: HexCoord, target: HexCoord, nudgeSign: 1 | -1): HexCoord[] {
  const dist = hexDistance(origin, target);
  if (dist <= 0) {
    return [{ q: origin.q, r: origin.r }];
  }
  const a = axialToCube(origin);
  const b = axialToCube(target);
  const epsX = 1e-6 * nudgeSign;
  const epsY = 2e-6 * nudgeSign;
  const epsZ = -3e-6 * nudgeSign;
  const ax = a.x + epsX;
  const ay = a.y + epsY;
  const az = a.z + epsZ;
  const bx = b.x + epsX;
  const by = b.y + epsY;
  const bz = b.z + epsZ;

  const line: HexCoord[] = [];
  for (let i = 0; i <= dist; i += 1) {
    const t = i / dist;
    line.push(
      cubeRoundToAxial(
        ax + (bx - ax) * t,
        ay + (by - ay) * t,
        az + (bz - az) * t,
      ),
    );
  }
  return line;
}

function doesTileBlockLineOfSight(tile: TileState): boolean {
  const terrain = readString(asRec(tile), ['terrain'], 'grassland') as TerrainType;
  try {
    const def = getTerrainById(terrain);
    const defRec = asRec(def);
    for (const key of ['blocksLineOfSight', 'blocksVision', 'opaque']) {
      if (typeof defRec[key] === 'boolean') {
        return defRec[key] as boolean;
      }
    }
  } catch {
    // Fallback to terrain type check below.
  }
  return terrain === 'mountains';
}

function hasLineOfSight(
  tiles: Record<HexKey, TileState>,
  origin: HexCoord,
  target: HexCoord,
): boolean {
  if (hexDistance(origin, target) <= 1) {
    return true;
  }

  const isPathClear = (nudgeSign: 1 | -1): boolean => {
    const line = traceHexLine(origin, target, nudgeSign);
    for (let i = 1; i < line.length - 1; i += 1) {
      const intermediate = tiles[hexToKey(line[i])];
      if (intermediate && doesTileBlockLineOfSight(intermediate)) {
        return false;
      }
    }
    return true;
  };

  return isPathClear(1) || isPathClear(-1);
}

function extractExistingExplored(rawEntry: unknown): Set<HexKey> {
  const explored = new Set<HexKey>();
  const rec = asRec(rawEntry);
  if (Array.isArray(rec.explored)) {
    for (const k of rec.explored) {
      if (typeof k === 'string') {
        explored.add(k);
      }
    }
  }
  const byHex = asRec(rec.visibilityByHex);
  for (const [k, v] of Object.entries(byHex)) {
    if (v === 'explored' || v === 'visible') {
      explored.add(k);
    }
  }
  for (const [k, v] of Object.entries(rec)) {
    if (v === 'explored' || v === 'visible') {
      explored.add(k);
    }
  }
  return explored;
}

function extractTemporaryReveals(rawEntry: unknown): HexKey[] {
  const rec = asRec(rawEntry);
  if (!Array.isArray(rec.temporaryReveals)) {
    return [];
  }
  return rec.temporaryReveals.filter((k): k is HexKey => typeof k === 'string');
}

export function isFogOfWarEnabled(state: GameState): boolean {
  const rec = asRec(state);
  if (typeof rec.fogOfWarEnabled === 'boolean') {
    return rec.fogOfWarEnabled;
  }
  const fogRec = asRec(rec.fogOfWar);
  if (typeof fogRec.enabled === 'boolean') {
    return fogRec.enabled;
  }
  return false;
}

export function getUnitVisionRange(state: GameState, unit: UnitInstance): number {
  const uRec = asRec(unit);
  const creatureId = readString(uRec, ['creatureId', 'definitionId', 'typeId']);
  let creatureRec: AnyRecord = {};
  if (creatureId) {
    try {
      creatureRec = asRec(getCreatureById(creatureId));
    } catch {
      creatureRec = {};
    }
  }
  const statsRec = asRec(creatureRec.stats);
  const isSovereign = readBool(uRec, ['isSovereign'], readBool(creatureRec, ['isSovereign'], false));
  const movementType = readString(uRec, ['movementType'], readString(creatureRec, ['movementType'], 'ground'));

  const defaultBase = isSovereign
    ? readConstant(['SOVEREIGN_VISION_RANGE', 'DEFAULT_SOVEREIGN_VISION'], 4)
    : movementType === 'flying'
      ? readConstant(['FLYING_VISION_RANGE', 'DEFAULT_VISION_RANGE'], 3)
      : readConstant(['DEFAULT_VISION_RANGE', 'UNIT_VISION_RANGE'], 3);

  let vision =
    readOptionalNumber(uRec, ['visionRange', 'vision', 'sightRange', 'sight']) ??
    readOptionalNumber(creatureRec, ['visionRange', 'vision', 'sightRange', 'sight']) ??
    readOptionalNumber(statsRec, ['visionRange', 'vision', 'sightRange', 'sight']) ??
    defaultBase;

  const coord = readCoord(uRec);
  if (coord) {
    const tile = getTileMap(state)[hexToKey(coord)];
    if (tile) {
      const terrain = readString(asRec(tile), ['terrain'], 'grassland') as TerrainType;
      let terrainBonus: number | null = null;
      try {
        const tDef = asRec(getTerrainById(terrain));
        terrainBonus = readOptionalNumber(tDef, ['visionBonus', 'sightBonus']);
      } catch {
        terrainBonus = null;
      }
      if (terrainBonus !== null) {
        vision += terrainBonus;
      } else if (terrain === 'mountains') {
        vision += 1;
      }
    }
  }

  const statuses = getUnitStatusIds(unit);
  if (statuses.some((s) => BLIND_STATUSES.has(s))) {
    vision -= 1;
  }
  if (statuses.some((s) => SIGHT_BOOST_STATUSES.has(s))) {
    vision += 1;
  }

  return Math.max(1, Math.floor(vision));
}

export function getStructureVisionRange(tile: TileState): number {
  const sRec = asRec(asRec(tile).structure);
  const ownerId = readString(sRec, ['ownerId']);
  if (!ownerId) {
    return 0;
  }
  const direct = readOptionalNumber(sRec, ['visionRange', 'vision', 'sightRange']);
  if (direct !== null) {
    return Math.max(1, Math.floor(direct));
  }
  const sType = readString(sRec, ['type', 'id']) as StructureType;
  if (sType) {
    try {
      const def = asRec(getStructureByType(sType));
      const fromDef = readOptionalNumber(def, ['visionRange', 'vision', 'sightRange']);
      if (fromDef !== null) {
        return Math.max(1, Math.floor(fromDef));
      }
    } catch {
      // Fallback below.
    }
  }
  return sType === 'citadel' ? 3 : 2;
}

export function collectPlayerVisionSources(state: GameState, playerId: PlayerId): FogVisionSource[] {
  const sources: FogVisionSource[] = [];
  const tiles = getTileMap(state);
  const units = getUnitMap(state);

  for (const unit of Object.values(units)) {
    if (!isUnitAlive(unit) || getUnitOwnerId(unit) !== playerId) {
      continue;
    }
    const uRec = asRec(unit);
    const coord = readCoord(uRec);
    if (!coord) {
      continue;
    }
    const creatureId = readString(uRec, ['creatureId', 'definitionId', 'typeId']);
    let movementType = readString(uRec, ['movementType']);
    if (!movementType && creatureId) {
      try {
        movementType = readString(asRec(getCreatureById(creatureId)), ['movementType'], 'ground');
      } catch {
        movementType = 'ground';
      }
    }
    const tile = tiles[hexToKey(coord)];
    const onMountains = tile ? readString(asRec(tile), ['terrain']) === 'mountains' : false;
    sources.push({
      coord,
      range: getUnitVisionRange(state, unit),
      elevated: movementType === 'flying' || onMountains,
    });
  }

  for (const tile of Object.values(tiles)) {
    const tRec = asRec(tile);
    const sRec = asRec(tRec.structure);
    if (readString(sRec, ['ownerId']) !== playerId) {
      continue;
    }
    const coord = readCoord(tRec);
    if (!coord) {
      continue;
    }
    const range = getStructureVisionRange(tile);
    if (range > 0) {
      const sType = readString(sRec, ['type', 'id']);
      sources.push({
        coord,
        range,
        elevated: sType === 'citadel' || sType === 'watchtower',
      });
    }
  }

  return sources;
}

export function computeVisibleKeysFromSource(
  state: GameState,
  source: FogVisionSource,
): HexKey[] {
  const tiles = getTileMap(state);
  const range = Math.max(0, Math.floor(source.range));
  const candidates = hexRange(source.coord, range);
  const visible: HexKey[] = [];

  for (const coord of candidates) {
    const key = hexToKey(coord);
    if (!tiles[key]) {
      continue;
    }
    if (source.elevated || hasLineOfSight(tiles, source.coord, coord)) {
      visible.push(key);
    }
  }

  return sortHexKeys(visible);
}

export function recomputeFogForPlayer(state: GameState, playerId: PlayerId): PlayerFogState {
  const tiles = getTileMap(state);
  const allKeys = sortHexKeys(Object.keys(tiles));
  const fogStore = getFogStore(state);
  const existing = fogStore[playerId];
  const temporaryReveals = extractTemporaryReveals(existing);

  if (!isFogOfWarEnabled(state)) {
    const visibilityByHex: Record<HexKey, FogVisibility> = {};
    for (const key of allKeys) {
      visibilityByHex[key] = 'visible';
    }
    const fullState: PlayerFogState = {
      playerId,
      visible: [...allKeys],
      explored: [...allKeys],
      visibilityByHex,
      temporaryReveals,
    };
    fogStore[playerId] = fullState;
    return fullState;
  }

  const exploredSet = extractExistingExplored(existing);
  const visibleSet = new Set<HexKey>();

  for (const source of collectPlayerVisionSources(state, playerId)) {
    for (const key of computeVisibleKeysFromSource(state, source)) {
      visibleSet.add(key);
      exploredSet.add(key);
    }
  }

  for (const tempKey of temporaryReveals) {
    if (tiles[tempKey]) {
      visibleSet.add(tempKey);
      exploredSet.add(tempKey);
    }
  }

  const visibilityByHex: Record<HexKey, FogVisibility> = {};
  for (const key of allKeys) {
    if (visibleSet.has(key)) {
      visibilityByHex[key] = 'visible';
    } else if (exploredSet.has(key)) {
      visibilityByHex[key] = 'explored';
    } else {
      visibilityByHex[key] = 'unexplored';
    }
  }

  const nextFog: PlayerFogState = {
    playerId,
    visible: sortHexKeys(visibleSet),
    explored: sortHexKeys(exploredSet),
    visibilityByHex,
    temporaryReveals: sortHexKeys(new Set(temporaryReveals.filter((k) => Boolean(tiles[k])))),
  };

  fogStore[playerId] = nextFog;
  return nextFog;
}

export function recomputeAllFog(state: GameState): void {
  const players = getPlayers(state);
  for (const player of players) {
    const pid = readString(asRec(player), ['id']);
    if (pid) {
      recomputeFogForPlayer(state, pid);
    }
  }
}

export function initFogOfWar(state: GameState): void {
  const rec = asRec(state);
  rec.fogOfWar = {};
  recomputeAllFog(state);
}

export function getPlayerFog(state: GameState, playerId: PlayerId): PlayerFogState {
  const fogStore = getFogStore(state);
  const existing = fogStore[playerId];
  if (existing && typeof existing === 'object' && existing.visibilityByHex) {
    return existing;
  }
  return recomputeFogForPlayer(state, playerId);
}

export function getTileVisibility(
  state: GameState,
  playerId: PlayerId,
  coordOrKey: HexCoord | HexKey,
): FogVisibility {
  const key = normalizeHexKey(coordOrKey);
  const tiles = getTileMap(state);
  if (!tiles[key]) {
    return 'unexplored';
  }
  if (!isFogOfWarEnabled(state)) {
    return 'visible';
  }
  const fog = getPlayerFog(state, playerId);
  return fog.visibilityByHex[key] ?? 'unexplored';
}

export function isHexVisibleToPlayer(
  state: GameState,
  playerId: PlayerId,
  coordOrKey: HexCoord | HexKey,
): boolean {
  return getTileVisibility(state, playerId, coordOrKey) === 'visible';
}

export function isHexExploredByPlayer(
  state: GameState,
  playerId: PlayerId,
  coordOrKey: HexCoord | HexKey,
): boolean {
  const visibility = getTileVisibility(state, playerId, coordOrKey);
  return visibility === 'visible' || visibility === 'explored';
}

function resolveUnitAndViewer(
  state: GameState,
  first: UnitInstance | UnitId | PlayerId,
  second: PlayerId | UnitInstance | UnitId,
): { unit: UnitInstance | null; viewerId: PlayerId } {
  if (typeof first === 'object' && first !== null) {
    return { unit: first, viewerId: String(second) };
  }
  if (typeof second === 'object' && second !== null) {
    return { unit: second, viewerId: String(first) };
  }

  const firstStr = String(first);
  const secondStr = String(second);
  const unitMap = getUnitMap(state);
  const players = getPlayers(state);
  const isFirstUnit = firstStr in unitMap;
  const isSecondUnit = secondStr in unitMap;
  const isFirstPlayer = players.some((p) => readString(asRec(p), ['id']) === firstStr);
  const isSecondPlayer = players.some((p) => readString(asRec(p), ['id']) === secondStr);

  if (isFirstUnit && !isSecondUnit) {
    return { unit: unitMap[firstStr] ?? null, viewerId: secondStr };
  }
  if (isSecondUnit && !isFirstUnit) {
    return { unit: unitMap[secondStr] ?? null, viewerId: firstStr };
  }
  if (isFirstPlayer && !isSecondPlayer) {
    return { unit: unitMap[secondStr] ?? null, viewerId: firstStr };
  }
  return { unit: unitMap[firstStr] ?? null, viewerId: secondStr };
}

export function isUnitVisibleToPlayer(
  state: GameState,
  unitOrViewer: UnitInstance | UnitId | PlayerId,
  viewerOrUnit: PlayerId | UnitInstance | UnitId,
): boolean {
  const { unit, viewerId } = resolveUnitAndViewer(state, unitOrViewer, viewerOrUnit);
  if (!unit || !isUnitAlive(unit)) {
    return false;
  }
  if (getUnitOwnerId(unit) === viewerId) {
    return true;
  }
  if (!isFogOfWarEnabled(state)) {
    return true;
  }
  const coord = readCoord(asRec(unit));
  if (!coord) {
    return false;
  }
  return isHexVisibleToPlayer(state, viewerId, coord);
}

export function getVisibleUnitsForPlayer(
  state: GameState,
  viewerPlayerId: PlayerId,
): UnitInstance[] {
  const units = getUnitMap(state);
  const visible: UnitInstance[] = [];
  for (const unit of Object.values(units)) {
    if (isUnitVisibleToPlayer(state, unit, viewerPlayerId)) {
      visible.push(unit);
    }
  }
  return visible;
}

export function getVisibleEnemiesForPlayer(
  state: GameState,
  viewerPlayerId: PlayerId,
): UnitInstance[] {
  return getVisibleUnitsForPlayer(state, viewerPlayerId).filter(
    (unit) => getUnitOwnerId(unit) !== viewerPlayerId,
  );
}

export function revealAreaForPlayer(
  state: GameState,
  playerId: PlayerId,
  center: HexCoord,
  radius: number,
  persistentForTurn = true,
): HexKey[] {
  const tiles = getTileMap(state);
  const fog = getPlayerFog(state, playerId);
  const revealed: HexKey[] = [];
  const tempSet = new Set<HexKey>(fog.temporaryReveals);
  const exploredSet = new Set<HexKey>(fog.explored);
  const visibleSet = new Set<HexKey>(fog.visible);

  for (const coord of hexRange(center, Math.max(0, Math.floor(radius)))) {
    const key = hexToKey(coord);
    if (!tiles[key]) {
      continue;
    }
    revealed.push(key);
    exploredSet.add(key);
    visibleSet.add(key);
    fog.visibilityByHex[key] = 'visible';
    if (persistentForTurn) {
      tempSet.add(key);
    }
  }

  fog.visible = sortHexKeys(visibleSet);
  fog.explored = sortHexKeys(exploredSet);
  fog.temporaryReveals = sortHexKeys(tempSet);
  return sortHexKeys(revealed);
}

export function clearTemporaryRevealsForPlayer(state: GameState, playerId: PlayerId): void {
  const fogStore = getFogStore(state);
  const existing = fogStore[playerId];
  if (existing && Array.isArray(existing.temporaryReveals) && existing.temporaryReveals.length > 0) {
    existing.temporaryReveals = [];
    recomputeFogForPlayer(state, playerId);
  }
}

export function getFogViewerPlayerId(
  state: GameState,
  preferredPlayerId?: PlayerId | null,
): PlayerId | null {
  const players = getPlayers(state);
  if (preferredPlayerId) {
    const exists = players.some((p) => readString(asRec(p), ['id']) === preferredPlayerId);
    if (exists) {
      return preferredPlayerId;
    }
  }
  const activeId = readString(asRec(state), ['activePlayerId']);
  const activePlayer = players.find((p) => readString(asRec(p), ['id']) === activeId);
  if (activePlayer && readString(asRec(activePlayer), ['controller']) === 'human') {
    return activeId;
  }
  const livingHumans = players.filter((p) => {
    const pRec = asRec(p);
    return readString(pRec, ['controller']) === 'human' && !readBool(pRec, ['isEliminated'], false);
  });
  if (livingHumans.length === 1) {
    return readString(asRec(livingHumans[0]), ['id']) || null;
  }
  return activeId || (players[0] ? readString(asRec(players[0]), ['id']) || null : null);
}

export function getFogSummaryForPlayer(state: GameState, playerId: PlayerId): FogSummary {
  const totalTiles = Object.keys(getTileMap(state)).length;
  const fog = getPlayerFog(state, playerId);
  const visibleCount = fog.visible.length;
  const exploredCount = fog.explored.length;
  const unexploredCount = Math.max(0, totalTiles - exploredCount);
  return {
    totalTiles,
    visibleCount,
    exploredCount,
    unexploredCount,
    exploredRatio: totalTiles > 0 ? exploredCount / totalTiles : 1,
  };
}

