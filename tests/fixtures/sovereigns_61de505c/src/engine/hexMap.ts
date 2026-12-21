import type {
  MapDefinition,
  MovementType,
  StructureType,
  TerrainDefinition,
  TerrainType,
} from '../types/content';
import type {
  GameState,
  HexCoord,
  HexKey,
  PlayerId,
  StructureState,
  UnitId,
} from '../types/game';
import { getTerrainById } from '../data/terrains';
import {
  compareHexCoords,
  hexDistance,
  hexEquals,
  hexToKey,
} from './hexMath';

export interface HexOccupant {
  readonly unitId: UnitId;
  readonly playerId: PlayerId;
}

export interface HexMapStructure {
  readonly type: StructureType;
  readonly ownerId: PlayerId | null;
}

export interface HexMapTile {
  readonly key: HexKey;
  readonly coord: HexCoord;
  readonly terrain: TerrainType;
  readonly structure: HexMapStructure | null;
  readonly elevation: number;
  readonly occupant: HexOccupant | null;
  readonly occupantUnitId: UnitId | null;
  readonly occupantPlayerId: PlayerId | null;
}

export interface HexMapTileInput {
  readonly coord?: HexCoord;
  readonly q?: number;
  readonly r?: number;
  readonly terrain: TerrainType;
  readonly structure?: HexMapStructure | StructureState | StructureType | null;
  readonly elevation?: number;
  readonly occupant?: HexOccupant | null;
  readonly occupantUnitId?: UnitId | null;
  readonly occupantPlayerId?: PlayerId | null;
}

export interface HexMapInitOptions {
  readonly mapId?: string;
  readonly width?: number;
  readonly height?: number;
  readonly tiles: Iterable<HexMapTileInput>;
}

export interface PassThroughOptions {
  readonly allowPassThroughAllies?: boolean;
  readonly allowPassThroughEnemies?: boolean;
}

export interface VisibilitySource {
  readonly coord: HexCoord;
  readonly visionRange: number;
  readonly ignoresOpaqueTerrain?: boolean;
}

export interface HexMapBounds {
  readonly minQ: number;
  readonly maxQ: number;
  readonly minR: number;
  readonly maxR: number;
  readonly width: number;
  readonly height: number;
}

interface MutableHexTile {
  readonly key: HexKey;
  readonly coord: HexCoord;
  terrain: TerrainType;
  structure: HexMapStructure | null;
  elevation: number;
  occupant: HexOccupant | null;
  occupantUnitId: UnitId | null;
  occupantPlayerId: PlayerId | null;
}

const AXIAL_DIRECTIONS: readonly HexCoord[] = [
  { q: 1, r: 0 },
  { q: 1, r: -1 },
  { q: 0, r: -1 },
  { q: -1, r: 0 },
  { q: -1, r: 1 },
  { q: 0, r: 1 },
];

const DEFAULT_TERRAIN_COSTS: Readonly<Record<string, Readonly<Record<string, number>>>> = {
  grassland: { ground: 1, flying: 1, aquatic: Infinity },
  forest: { ground: 2, flying: 1, aquatic: Infinity },
  mountains: { ground: 3, flying: 1, aquatic: Infinity },
  mountain: { ground: 3, flying: 1, aquatic: Infinity },
  desert: { ground: 2, flying: 1, aquatic: Infinity },
  swamp: { ground: 2, flying: 1, aquatic: 1 },
  water: { ground: Infinity, flying: 1, aquatic: 1 },
  lava: { ground: Infinity, flying: 1, aquatic: Infinity },
  roads: { ground: 0.5, flying: 1, aquatic: Infinity },
  road: { ground: 0.5, flying: 1, aquatic: Infinity },
  magical_ruins: { ground: 1, flying: 1, aquatic: Infinity },
  ruins: { ground: 1, flying: 1, aquatic: Infinity },
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

function readCoord(raw: unknown): HexCoord | null {
  if (!isRecord(raw)) {
    return null;
  }
  if (typeof raw.q === 'number' && typeof raw.r === 'number') {
    return { q: raw.q, r: raw.r };
  }
  if (isRecord(raw.coord) && typeof raw.coord.q === 'number' && typeof raw.coord.r === 'number') {
    return { q: raw.coord.q, r: raw.coord.r };
  }
  if (isRecord(raw.position) && typeof raw.position.q === 'number' && typeof raw.position.r === 'number') {
    return { q: raw.position.q, r: raw.position.r };
  }
  return null;
}

function readStructure(raw: unknown): HexMapStructure | null {
  if (raw === null || raw === undefined) {
    return null;
  }
  if (typeof raw === 'string') {
    return { type: raw as StructureType, ownerId: null };
  }
  if (isRecord(raw) && typeof raw.type === 'string') {
    const owner = typeof raw.ownerId === 'string' ? (raw.ownerId as PlayerId) : null;
    return { type: raw.type as StructureType, ownerId: owner };
  }
  return null;
}

function readNumberProp(obj: Record<string, unknown>, keys: readonly string[]): number | undefined {
  for (const key of keys) {
    const val = obj[key];
    if (typeof val === 'number' && Number.isFinite(val)) {
      return val;
    }
  }
  return undefined;
}

function readBooleanProp(obj: Record<string, unknown>, keys: readonly string[]): boolean | undefined {
  for (const key of keys) {
    const val = obj[key];
    if (typeof val === 'boolean') {
      return val;
    }
  }
  return undefined;
}

function resolveTerrainDef(terrain: TerrainType): TerrainDefinition | undefined {
  try {
    return getTerrainById(terrain) as TerrainDefinition | undefined;
  } catch {
    return undefined;
  }
}

function extractMovementCost(terrain: TerrainType, movementType: MovementType): number {
  const def = resolveTerrainDef(terrain);
  if (isRecord(def)) {
    if (isRecord(def.passable) && def.passable[movementType] === false) {
      return Infinity;
    }
    if (Array.isArray(def.passableBy) && !def.passableBy.includes(movementType)) {
      return Infinity;
    }
    if (Array.isArray(def.impassableFor) && def.impassableFor.includes(movementType)) {
      return Infinity;
    }
    for (const key of ['movementCost', 'movementCosts', 'moveCost', 'moveCosts', 'costs']) {
      const raw = def[key];
      if (isRecord(raw) && movementType in raw) {
        const entry = raw[movementType];
        if (entry === null || entry === undefined || entry === false) {
          return Infinity;
        }
        if (typeof entry === 'number') {
          return entry > 0 && Number.isFinite(entry) ? entry : Infinity;
        }
      } else if (typeof raw === 'number') {
        if (movementType === 'flying') {
          return 1;
        }
        if (movementType === 'ground') {
          return raw > 0 && Number.isFinite(raw) ? raw : Infinity;
        }
      }
    }
  }

  const fallback = DEFAULT_TERRAIN_COSTS[String(terrain)];
  if (fallback && movementType in fallback) {
    return fallback[movementType];
  }
  return movementType === 'flying' ? 1 : Infinity;
}

function extractOpaque(terrain: TerrainType): boolean {
  const def = resolveTerrainDef(terrain);
  if (isRecord(def)) {
    const flag = readBooleanProp(def, [
      'blocksLineOfSight',
      'blocksSight',
      'blocksVision',
      'opaque',
      'isOpaque',
    ]);
    if (flag !== undefined) {
      return flag;
    }
  }
  return String(terrain) === 'mountains' || String(terrain) === 'mountain';
}

function roundCubeToHex(fq: number, fr: number, fs: number): HexCoord {
  let rq = Math.round(fq);
  let rr = Math.round(fr);
  const rs = Math.round(fs);
  const dq = Math.abs(rq - fq);
  const dr = Math.abs(rr - fr);
  const ds = Math.abs(rs - fs);
  if (dq > dr && dq > ds) {
    rq = -rr - rs;
  } else if (dr > ds) {
    rr = -rq - rs;
  }
  return { q: rq === 0 ? 0 : rq, r: rr === 0 ? 0 : rr };
}

function computeHexLine(from: HexCoord, to: HexCoord): HexCoord[] {
  const dist = hexDistance(from, to);
  if (dist === 0) {
    return [{ q: from.q, r: from.r }];
  }
  const epsQ = 1e-6;
  const epsR = 2e-6;
  const aq = from.q + epsQ;
  const ar = from.r + epsR;
  const as = -from.q - from.r - epsQ - epsR;
  const bq = to.q + epsQ;
  const br = to.r + epsR;
  const bs = -to.q - to.r - epsQ - epsR;
  const coords: HexCoord[] = [];
  for (let i = 0; i <= dist; i += 1) {
    const t = i / dist;
    coords.push(
      roundCubeToHex(aq + (bq - aq) * t, ar + (br - ar) * t, as + (bs - as) * t)
    );
  }
  return coords;
}

export class HexMap {
  public readonly mapId: string;
  public readonly width: number;
  public readonly height: number;

  private readonly tiles: Map<HexKey, MutableHexTile> = new Map();
  private readonly unitToKey: Map<UnitId, HexKey> = new Map();

  public constructor(options: HexMapInitOptions) {
    this.mapId = options.mapId ?? 'custom';
    let minQ = Infinity;
    let maxQ = -Infinity;
    let minR = Infinity;
    let maxR = -Infinity;

    for (const input of options.tiles) {
      const coord = readCoord(input);
      if (!coord) {
        continue;
      }
      const key = hexToKey(coord);
      const occupant: HexOccupant | null = input.occupant
        ? { unitId: input.occupant.unitId, playerId: input.occupant.playerId }
        : input.occupantUnitId && input.occupantPlayerId
          ? { unitId: input.occupantUnitId, playerId: input.occupantPlayerId }
          : null;

      const tile: MutableHexTile = {
        key,
        coord: { q: coord.q, r: coord.r },
        terrain: input.terrain,
        structure: readStructure(input.structure),
        elevation: input.elevation ?? 0,
        occupant,
        occupantUnitId: occupant ? occupant.unitId : null,
        occupantPlayerId: occupant ? occupant.playerId : null,
      };
      this.tiles.set(key, tile);
      if (occupant) {
        this.unitToKey.set(occupant.unitId, key);
      }
      if (coord.q < minQ) minQ = coord.q;
      if (coord.q > maxQ) maxQ = coord.q;
      if (coord.r < minR) minR = coord.r;
      if (coord.r > maxR) maxR = coord.r;
    }

    const computedWidth = this.tiles.size > 0 ? maxQ - minQ + 1 : 0;
    const computedHeight = this.tiles.size > 0 ? maxR - minR + 1 : 0;
    this.width = options.width ?? computedWidth;
    this.height = options.height ?? computedHeight;
  }

  public static fromTiles(
    tiles: Iterable<HexMapTileInput>,
    options?: { readonly mapId?: string; readonly width?: number; readonly height?: number }
  ): HexMap {
    return new HexMap({
      mapId: options?.mapId,
      width: options?.width,
      height: options?.height,
      tiles,
    });
  }

  public static fromMapDefinition(mapDef: MapDefinition): HexMap {
    const raw = mapDef as unknown as Record<string, unknown>;
    const rawTiles = Array.isArray(raw.tiles) ? raw.tiles : [];
    const inputs: HexMapTileInput[] = [];

    for (const item of rawTiles) {
      if (!isRecord(item)) {
        continue;
      }
      const coord = readCoord(item);
      if (!coord || typeof item.terrain !== 'string') {
        continue;
      }
      const structureRaw = item.structure ?? item.structureType ?? null;
      const structure = readStructure(structureRaw);
      const owner = typeof item.ownerId === 'string' ? (item.ownerId as PlayerId) : null;
      inputs.push({
        coord,
        terrain: item.terrain as TerrainType,
        structure: structure ? { type: structure.type, ownerId: structure.ownerId ?? owner } : null,
        elevation: typeof item.elevation === 'number' ? item.elevation : 0,
      });
    }

    return new HexMap({
      mapId: typeof raw.id === 'string' ? raw.id : 'map',
      width: typeof raw.width === 'number' ? raw.width : undefined,
      height: typeof raw.height === 'number' ? raw.height : undefined,
      tiles: inputs,
    });
  }

  public static fromGameState(state: GameState): HexMap {
    const raw = state as unknown as Record<string, unknown>;
    const tileSource = raw.tiles ?? raw.mapTiles ?? raw.board;
    const rawTiles: unknown[] = Array.isArray(tileSource)
      ? tileSource
      : tileSource instanceof Map
        ? Array.from(tileSource.values())
        : isRecord(tileSource)
          ? Object.values(tileSource)
          : [];

    const inputs: HexMapTileInput[] = [];
    for (const item of rawTiles) {
      if (!isRecord(item)) {
        continue;
      }
      const coord = readCoord(item);
      if (!coord || typeof item.terrain !== 'string') {
        continue;
      }
      inputs.push({
        coord,
        terrain: item.terrain as TerrainType,
        structure: readStructure(item.structure),
        elevation: typeof item.elevation === 'number' ? item.elevation : 0,
      });
    }

    const map = new HexMap({
      mapId: typeof raw.mapId === 'string' ? raw.mapId : 'state',
      width: readNumberProp(raw, ['mapWidth', 'width']),
      height: readNumberProp(raw, ['mapHeight', 'height']),
      tiles: inputs,
    });

    const unitsSource = raw.units;
    if (unitsSource !== undefined) {
      map.syncOccupants(unitsSource as Iterable<unknown> | Record<string, unknown>);
    }
    return map;
  }

  public get size(): number {
    return this.tiles.size;
  }

  public hasTile(coord: HexCoord): boolean {
    return this.tiles.has(hexToKey(coord));
  }

  public hasKey(key: HexKey): boolean {
    return this.tiles.has(key);
  }

  public isInBounds(coord: HexCoord): boolean {
    return this.hasTile(coord);
  }

  public getTile(coord: HexCoord): HexMapTile | undefined {
    return this.tiles.get(hexToKey(coord));
  }

  public getTileByKey(key: HexKey): HexMapTile | undefined {
    return this.tiles.get(key);
  }

  public getAllTiles(): HexMapTile[] {
    return Array.from(this.tiles.values()).sort((a, b) => compareHexCoords(a.coord, b.coord));
  }

  public getAllCoords(): HexCoord[] {
    return this.getAllTiles().map((tile) => tile.coord);
  }

  public getBounds(): HexMapBounds {
    if (this.tiles.size === 0) {
      return { minQ: 0, maxQ: 0, minR: 0, maxR: 0, width: 0, height: 0 };
    }
    let minQ = Infinity;
    let maxQ = -Infinity;
    let minR = Infinity;
    let maxR = -Infinity;
    for (const tile of this.tiles.values()) {
      if (tile.coord.q < minQ) minQ = tile.coord.q;
      if (tile.coord.q > maxQ) maxQ = tile.coord.q;
      if (tile.coord.r < minR) minR = tile.coord.r;
      if (tile.coord.r > maxR) maxR = tile.coord.r;
    }
    return {
      minQ,
      maxQ,
      minR,
      maxR,
      width: maxQ - minQ + 1,
      height: maxR - minR + 1,
    };
  }

  public getNeighbors(coord: HexCoord): HexMapTile[] {
    const neighbors: HexMapTile[] = [];
    for (const dir of AXIAL_DIRECTIONS) {
      const tile = this.tiles.get(hexToKey({ q: coord.q + dir.q, r: coord.r + dir.r }));
      if (tile) {
        neighbors.push(tile);
      }
    }
    return neighbors;
  }

  public getPassableNeighbors(coord: HexCoord, movementType: MovementType): HexMapTile[] {
    return this.getNeighbors(coord).filter((tile) => this.isPassable(tile.coord, movementType));
  }

  public getTilesInRange(center: HexCoord, maxRadius: number, minRadius = 0): HexMapTile[] {
    if (maxRadius < 0 || minRadius > maxRadius) {
      return [];
    }
    const result: HexMapTile[] = [];
    for (let dq = -maxRadius; dq <= maxRadius; dq += 1) {
      const rMin = Math.max(-maxRadius, -dq - maxRadius);
      const rMax = Math.min(maxRadius, -dq + maxRadius);
      for (let dr = rMin; dr <= rMax; dr += 1) {
        const coord = { q: center.q + dq, r: center.r + dr };
        if (hexDistance(center, coord) < minRadius) {
          continue;
        }
        const tile = this.tiles.get(hexToKey(coord));
        if (tile) {
          result.push(tile);
        }
      }
    }
    return result.sort((a, b) => compareHexCoords(a.coord, b.coord));
  }

  public getTilesInRing(center: HexCoord, radius: number): HexMapTile[] {
    if (radius < 0) {
      return [];
    }
    if (radius === 0) {
      const tile = this.getTile(center);
      return tile ? [tile] : [];
    }
    const result: HexMapTile[] = [];
    let q = center.q + AXIAL_DIRECTIONS[4].q * radius;
    let r = center.r + AXIAL_DIRECTIONS[4].r * radius;
    for (let side = 0; side < 6; side += 1) {
      const dir = AXIAL_DIRECTIONS[side];
      for (let step = 0; step < radius; step += 1) {
        const tile = this.tiles.get(hexToKey({ q, r }));
        if (tile) {
          result.push(tile);
        }
        q += dir.q;
        r += dir.r;
      }
    }
    return result;
  }

  public getLineTiles(from: HexCoord, to: HexCoord): HexMapTile[] {
    const result: HexMapTile[] = [];
    for (const coord of computeHexLine(from, to)) {
      const tile = this.getTile(coord);
      if (tile) {
        result.push(tile);
      }
    }
    return result;
  }

  public getTerrain(coord: HexCoord): TerrainType | undefined {
    return this.getTile(coord)?.terrain;
  }

  public getTerrainDefinition(coord: HexCoord): TerrainDefinition | undefined {
    const tile = this.getTile(coord);
    return tile ? resolveTerrainDef(tile.terrain) : undefined;
  }

  public setTerrain(coord: HexCoord, terrain: TerrainType): boolean {
    const tile = this.tiles.get(hexToKey(coord));
    if (!tile) {
      return false;
    }
    tile.terrain = terrain;
    return true;
  }

  public getMovementCost(coord: HexCoord, movementType: MovementType): number {
    const tile = this.tiles.get(hexToKey(coord));
    if (!tile) {
      return Infinity;
    }
    return extractMovementCost(tile.terrain, movementType);
  }

  public isPassable(coord: HexCoord, movementType: MovementType): boolean {
    return Number.isFinite(this.getMovementCost(coord, movementType));
  }

  public getDefenseModifier(coord: HexCoord): number {
    const def = this.getTerrainDefinition(coord);
    return isRecord(def)
      ? (readNumberProp(def, ['defenseBonus', 'defenseModifier', 'defenseMod', 'defense']) ?? 0)
      : 0;
  }

  public getAttackModifier(coord: HexCoord): number {
    const def = this.getTerrainDefinition(coord);
    return isRecord(def)
      ? (readNumberProp(def, ['attackBonus', 'attackModifier', 'attackMod', 'attack']) ?? 0)
      : 0;
  }

  public isOpaque(coord: HexCoord): boolean {
    const tile = this.tiles.get(hexToKey(coord));
    return tile ? extractOpaque(tile.terrain) : true;
  }

  public blocksLineOfSight(coord: HexCoord): boolean {
    return this.isOpaque(coord);
  }

  public hasLineOfSight(from: HexCoord, to: HexCoord, ignoresOpaqueTerrain = false): boolean {
    if (!this.hasTile(from) || !this.hasTile(to)) {
      return false;
    }
    if (hexEquals(from, to) || hexDistance(from, to) <= 1 || ignoresOpaqueTerrain) {
      return true;
    }
    const line = computeHexLine(from, to);
    for (let i = 1; i < line.length - 1; i += 1) {
      if (!this.hasTile(line[i]) || this.isOpaque(line[i])) {
        return false;
      }
    }
    return true;
  }

  public getOccupant(coord: HexCoord): HexOccupant | null {
    return this.tiles.get(hexToKey(coord))?.occupant ?? null;
  }

  public getOccupantUnitId(coord: HexCoord): UnitId | null {
    return this.tiles.get(hexToKey(coord))?.occupantUnitId ?? null;
  }

  public getOccupantPlayerId(coord: HexCoord): PlayerId | null {
    return this.tiles.get(hexToKey(coord))?.occupantPlayerId ?? null;
  }

  public isOccupied(coord: HexCoord): boolean {
    return this.getOccupant(coord) !== null;
  }

  public isOccupiedBy(coord: HexCoord, playerId: PlayerId): boolean {
    return this.getOccupantPlayerId(coord) === playerId;
  }

  public isOccupiedByEnemy(coord: HexCoord, playerId: PlayerId): boolean {
    const owner = this.getOccupantPlayerId(coord);
    return owner !== null && owner !== playerId;
  }

  public canStopOn(
    coord: HexCoord,
    movingUnitId: UnitId | null = null,
    movementType: MovementType = 'ground'
  ): boolean {
    const tile = this.tiles.get(hexToKey(coord));
    if (!tile || !this.isPassable(coord, movementType)) {
      return false;
    }
    if (tile.occupant === null) {
      return true;
    }
    return movingUnitId !== null && tile.occupant.unitId === movingUnitId;
  }

  public canPassThrough(
    coord: HexCoord,
    movingPlayerId: PlayerId | undefined,
    movementType: MovementType,
    options?: PassThroughOptions
  ): boolean {
    const tile = this.tiles.get(hexToKey(coord));
    if (!tile || !this.isPassable(coord, movementType)) {
      return false;
    }
    if (tile.occupant === null) {
      return true;
    }
    if (movingPlayerId !== undefined && tile.occupant.playerId === movingPlayerId) {
      return options?.allowPassThroughAllies ?? true;
    }
    return options?.allowPassThroughEnemies ?? false;
  }

  public setOccupant(coord: HexCoord, unitId: UnitId, playerId: PlayerId): boolean {
    const tile = this.tiles.get(hexToKey(coord));
    if (!tile) {
      return false;
    }
    const prevKey = this.unitToKey.get(unitId);
    if (prevKey && prevKey !== tile.key) {
      const prevTile = this.tiles.get(prevKey);
      if (prevTile && prevTile.occupantUnitId === unitId) {
        prevTile.occupant = null;
        prevTile.occupantUnitId = null;
        prevTile.occupantPlayerId = null;
      }
    }
    if (tile.occupant && tile.occupant.unitId !== unitId) {
      this.unitToKey.delete(tile.occupant.unitId);
    }
    const occupant: HexOccupant = { unitId, playerId };
    tile.occupant = occupant;
    tile.occupantUnitId = unitId;
    tile.occupantPlayerId = playerId;
    this.unitToKey.set(unitId, tile.key);
    return true;
  }

  public clearOccupant(coord: HexCoord): boolean {
    const tile = this.tiles.get(hexToKey(coord));
    if (!tile || tile.occupant === null) {
      return false;
    }
    this.unitToKey.delete(tile.occupant.unitId);
    tile.occupant = null;
    tile.occupantUnitId = null;
    tile.occupantPlayerId = null;
    return true;
  }

  public moveOccupant(from: HexCoord, to: HexCoord): boolean {
    const fromTile = this.tiles.get(hexToKey(from));
    const toTile = this.tiles.get(hexToKey(to));
    if (!fromTile || !toTile || fromTile.occupant === null) {
      return false;
    }
    if (fromTile.key === toTile.key) {
      return true;
    }
    if (toTile.occupant !== null && toTile.occupant.unitId !== fromTile.occupant.unitId) {
      return false;
    }
    const { unitId, playerId } = fromTile.occupant;
    fromTile.occupant = null;
    fromTile.occupantUnitId = null;
    fromTile.occupantPlayerId = null;
    const occupant: HexOccupant = { unitId, playerId };
    toTile.occupant = occupant;
    toTile.occupantUnitId = unitId;
    toTile.occupantPlayerId = playerId;
    this.unitToKey.set(unitId, toTile.key);
    return true;
  }

  public clearAllOccupants(): void {
    for (const tile of this.tiles.values()) {
      tile.occupant = null;
      tile.occupantUnitId = null;
      tile.occupantPlayerId = null;
    }
    this.unitToKey.clear();
  }

  public findUnitCoord(unitId: UnitId): HexCoord | null {
    const key = this.unitToKey.get(unitId);
    return key ? (this.tiles.get(key)?.coord ?? null) : null;
  }

  public syncOccupants(units: Iterable<unknown> | Record<string, unknown>): void {
    this.clearAllOccupants();
    const list: unknown[] =
      units instanceof Map
        ? Array.from(units.values())
        : Symbol.iterator in Object(units)
          ? Array.from(units as Iterable<unknown>)
          : isRecord(units)
            ? Object.values(units)
            : [];

    for (const unit of list) {
      if (!isRecord(unit)) {
        continue;
      }
      const hp = readNumberProp(unit, ['hp', 'currentHp']);
      if (hp !== undefined && hp <= 0) {
        continue;
      }
      const alive = readBooleanProp(unit, ['alive', 'isAlive']);
      if (alive === false) {
        continue;
      }
      const coord = readCoord(unit);
      const id = typeof unit.id === 'string' ? (unit.id as UnitId) : null;
      const owner = typeof unit.ownerId === 'string'
        ? (unit.ownerId as PlayerId)
        : typeof unit.playerId === 'string'
          ? (unit.playerId as PlayerId)
          : null;
      if (coord && id && owner) {
        this.setOccupant(coord, id, owner);
      }
    }
  }

  public getStructure(coord: HexCoord): HexMapStructure | null {
    return this.tiles.get(hexToKey(coord))?.structure ?? null;
  }

  public setStructure(coord: HexCoord, structure: HexMapStructure | StructureState | null): boolean {
    const tile = this.tiles.get(hexToKey(coord));
    if (!tile) {
      return false;
    }
    tile.structure = readStructure(structure);
    return true;
  }

  public setStructureOwner(coord: HexCoord, ownerId: PlayerId | null): boolean {
    const tile = this.tiles.get(hexToKey(coord));
    if (!tile || tile.structure === null) {
      return false;
    }
    tile.structure = { type: tile.structure.type, ownerId };
    return true;
  }

  public getStructureTiles(ownerId?: PlayerId | null): HexMapTile[] {
    return this.getAllTiles().filter((tile) => {
      if (tile.structure === null) {
        return false;
      }
      return ownerId === undefined ? true : tile.structure.ownerId === ownerId;
    });
  }

  public getValidSummonCoords(
    anchorCoords: readonly HexCoord[],
    movementType: MovementType,
    radius = 1
  ): HexCoord[] {
    const seen = new Set<HexKey>();
    const valid: HexCoord[] = [];
    for (const anchor of anchorCoords) {
      for (const tile of this.getTilesInRange(anchor, radius, 1)) {
        if (seen.has(tile.key)) {
          continue;
        }
        if (this.canStopOn(tile.coord, null, movementType)) {
          seen.add(tile.key);
          valid.push(tile.coord);
        }
      }
    }
    return valid.sort(compareHexCoords);
  }

  public computeVisibleHexes(sources: readonly VisibilitySource[]): Set<HexKey> {
    const visible = new Set<HexKey>();
    for (const source of sources) {
      if (!this.hasTile(source.coord) || source.visionRange < 0) {
        continue;
      }
      for (const tile of this.getTilesInRange(source.coord, source.visionRange, 0)) {
        if (this.hasLineOfSight(source.coord, tile.coord, source.ignoresOpaqueTerrain === true)) {
          visible.add(tile.key);
        }
      }
    }
    return visible;
  }

  public clone(): HexMap {
    const clonedTiles: HexMapTileInput[] = Array.from(this.tiles.values()).map((tile) => ({
      coord: { q: tile.coord.q, r: tile.coord.r },
      terrain: tile.terrain,
      structure: tile.structure ? { type: tile.structure.type, ownerId: tile.structure.ownerId } : null,
      elevation: tile.elevation,
      occupant: tile.occupant ? { unitId: tile.occupant.unitId, playerId: tile.occupant.playerId } : null,
    }));
    return new HexMap({
      mapId: this.mapId,
      width: this.width,
      height: this.height,
      tiles: clonedTiles,
    });
  }
}

