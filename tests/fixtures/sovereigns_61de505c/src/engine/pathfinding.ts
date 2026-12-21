import type { MovementType } from '../types/content';
import type { HexCoord, HexKey, PlayerId, UnitId } from '../types/game';
import type { HexMap } from './hexMap';
import {
  compareHexCoords,
  hexDistance,
  hexEquals,
  hexHasLineOfSight,
  hexToKey,
} from './hexMath';

const COST_EPSILON = 1e-9;
const DEFAULT_MIN_STEP_COST = 0.5;
const DEFAULT_MAX_NODES_EXPLORED = 4096;

export interface PathfindingOptions {
  readonly movementType: MovementType;
  readonly movingPlayerId?: PlayerId;
  readonly movingUnitId?: UnitId;
  readonly maxCost?: number;
  readonly allowPassThroughAllies?: boolean;
  readonly allowPassThroughEnemies?: boolean;
  readonly allowOccupiedGoal?: boolean;
  readonly stopAdjacentToGoal?: boolean;
  readonly minStepCost?: number;
  readonly maxNodesExplored?: number;
  readonly customCostModifier?: (coord: HexCoord, baseCost: number) => number;
}

export interface PathResult {
  readonly reachable: boolean;
  readonly path: readonly HexCoord[];
  readonly totalCost: number;
  readonly stepCosts: readonly number[];
  readonly visitedCount: number;
}

export interface ReachableOptions {
  readonly movementType: MovementType;
  readonly movingPlayerId?: PlayerId;
  readonly movingUnitId?: UnitId;
  readonly allowPassThroughAllies?: boolean;
  readonly allowPassThroughEnemies?: boolean;
  readonly customCostModifier?: (coord: HexCoord, baseCost: number) => number;
}

export interface ReachableTileInfo {
  readonly coord: HexCoord;
  readonly cost: number;
  readonly remainingMovement: number;
  readonly canStop: boolean;
  readonly path: readonly HexCoord[];
}

export interface ReachableResult {
  readonly origin: HexCoord;
  readonly movementPoints: number;
  readonly tiles: ReadonlyMap<HexKey, ReachableTileInfo>;
  readonly reachableCoords: readonly HexCoord[];
  readonly getPathTo: (target: HexCoord) => readonly HexCoord[] | null;
}

export interface AttackRangeOptions {
  readonly requiresLineOfSight?: boolean;
  readonly ignoresOpaqueTerrain?: boolean;
  readonly isOpaque?: (coord: HexCoord) => boolean;
}

export interface TargetableHexOptions extends AttackRangeOptions {
  readonly targetMode?: 'enemy' | 'ally' | 'any';
  readonly getOccupantPlayerId?: (coord: HexCoord) => PlayerId | null | undefined;
}

interface PriorityNode {
  readonly key: HexKey;
  readonly coord: HexCoord;
  readonly gCost: number;
  readonly hCost: number;
  readonly fCost: number;
}

interface OptionalHexMapCapabilities {
  isOpaque?: (coord: HexCoord) => boolean;
  blocksLineOfSight?: (coord: HexCoord) => boolean;
  blocksVision?: (coord: HexCoord) => boolean;
  getOccupantPlayerId?: (coord: HexCoord) => PlayerId | null | undefined;
}

function comparePriorityNodes(a: PriorityNode, b: PriorityNode): number {
  if (Math.abs(a.fCost - b.fCost) > COST_EPSILON) return a.fCost - b.fCost;
  if (Math.abs(a.hCost - b.hCost) > COST_EPSILON) return a.hCost - b.hCost;
  if (Math.abs(a.gCost - b.gCost) > COST_EPSILON) return a.gCost - b.gCost;
  return compareHexCoords(a.coord, b.coord);
}

class MinHeap<T> {
  private readonly items: T[] = [];
  private readonly compare: (a: T, b: T) => number;

  public constructor(compare: (a: T, b: T) => number) {
    this.compare = compare;
  }

  public get size(): number {
    return this.items.length;
  }

  public push(item: T): void {
    this.items.push(item);
    this.siftUp(this.items.length - 1);
  }

  public pop(): T | undefined {
    if (this.items.length === 0) return undefined;
    const root = this.items[0];
    const last = this.items.pop();
    if (this.items.length > 0 && last !== undefined) {
      this.items[0] = last;
      this.siftDown(0);
    }
    return root;
  }

  private siftUp(index: number): void {
    let current = index;
    while (current > 0) {
      const parent = (current - 1) >> 1;
      if (this.compare(this.items[current], this.items[parent]) >= 0) break;
      [this.items[current], this.items[parent]] = [this.items[parent], this.items[current]];
      current = parent;
    }
  }

  private siftDown(index: number): void {
    let current = index;
    const len = this.items.length;
    while (true) {
      const left = current * 2 + 1;
      const right = left + 1;
      let smallest = current;
      if (left < len && this.compare(this.items[left], this.items[smallest]) < 0) smallest = left;
      if (right < len && this.compare(this.items[right], this.items[smallest]) < 0) smallest = right;
      if (smallest === current) break;
      [this.items[current], this.items[smallest]] = [this.items[smallest], this.items[current]];
      current = smallest;
    }
  }
}

function emptyPathResult(visitedCount = 0): PathResult {
  return { reachable: false, path: [], totalCost: Infinity, stepCosts: [], visitedCount };
}

function resolveStepCost(
  map: HexMap,
  coord: HexCoord,
  options: Pick<PathfindingOptions, 'movementType' | 'customCostModifier'>
): number {
  const baseCost = map.getMovementCost(coord, options.movementType);
  if (!Number.isFinite(baseCost) || baseCost <= 0) return Infinity;
  if (options.customCostModifier) {
    const modified = options.customCostModifier(coord, baseCost);
    return Number.isFinite(modified) && modified > 0 ? modified : Infinity;
  }
  return baseCost;
}

function reconstructPath(
  cameFrom: ReadonlyMap<HexKey, HexKey>,
  coordsByKey: ReadonlyMap<HexKey, HexCoord>,
  stepCostByKey: ReadonlyMap<HexKey, number>,
  endKey: HexKey
): { path: HexCoord[]; stepCosts: number[] } {
  const reversedKeys: HexKey[] = [];
  let current: HexKey | undefined = endKey;
  while (current !== undefined) {
    reversedKeys.push(current);
    current = cameFrom.get(current);
  }
  reversedKeys.reverse();

  const path: HexCoord[] = [];
  const stepCosts: number[] = [];
  for (let i = 0; i < reversedKeys.length; i += 1) {
    const key = reversedKeys[i];
    const coord = coordsByKey.get(key);
    if (coord) path.push(coord);
    if (i > 0) stepCosts.push(stepCostByKey.get(key) ?? 0);
  }
  return { path, stepCosts };
}

function isValidGoalStop(map: HexMap, coord: HexCoord, options: PathfindingOptions): boolean {
  if (!map.isPassable(coord, options.movementType)) return false;
  if (options.allowOccupiedGoal) return true;
  return map.canStopOn(coord, options.movingUnitId ?? null, options.movementType);
}

function resolveOpaqueChecker(
  map: HexMap,
  options?: AttackRangeOptions
): (coord: HexCoord) => boolean {
  if (options?.ignoresOpaqueTerrain) return () => false;
  if (options?.isOpaque) return options.isOpaque;

  const cap = map as unknown as OptionalHexMapCapabilities;
  if (typeof cap.isOpaque === 'function') return (c) => cap.isOpaque!(c);
  if (typeof cap.blocksLineOfSight === 'function') return (c) => cap.blocksLineOfSight!(c);
  if (typeof cap.blocksVision === 'function') return (c) => cap.blocksVision!(c);

  return (coord: HexCoord): boolean => {
    const tile = map.getTile(coord) as unknown as Record<string, unknown> | undefined;
    if (!tile) return true;
    if (typeof tile.blocksLineOfSight === 'boolean') return tile.blocksLineOfSight;
    if (typeof tile.blocksVision === 'boolean') return tile.blocksVision;
    return tile.terrain === 'mountains' || tile.terrain === 'forest';
  };
}

function resolveOccupantPlayerId(
  map: HexMap,
  coord: HexCoord,
  options?: TargetableHexOptions
): PlayerId | null {
  if (options?.getOccupantPlayerId) return options.getOccupantPlayerId(coord) ?? null;
  const cap = map as unknown as OptionalHexMapCapabilities;
  if (typeof cap.getOccupantPlayerId === 'function') {
    return cap.getOccupantPlayerId(coord) ?? null;
  }
  const tile = map.getTile(coord) as unknown as Record<string, unknown> | undefined;
  if (!tile) return null;
  if (typeof tile.occupantPlayerId === 'string') return tile.occupantPlayerId as PlayerId;
  const hasUnit = typeof tile.occupantUnitId === 'string' || typeof tile.unitId === 'string';
  if (hasUnit && typeof tile.ownerPlayerId === 'string') return tile.ownerPlayerId as PlayerId;
  return null;
}

/**
 * Deterministic A* pathfinding across a hexagonal grid supporting ground,
 * flying, and aquatic movement types, ally pass-through, and occupied-tile rules.
 */
export function findPath(
  map: HexMap,
  start: HexCoord,
  goal: HexCoord,
  options: PathfindingOptions
): PathResult {
  const startTile = map.getTile(start);
  const goalTile = map.getTile(goal);
  if (!startTile || !goalTile) return emptyPathResult(0);

  const stopAdjacent = options.stopAdjacentToGoal === true;
  const maxCost = options.maxCost ?? Infinity;
  const minStepCost = Math.max(COST_EPSILON, options.minStepCost ?? DEFAULT_MIN_STEP_COST);
  const maxNodes = options.maxNodesExplored ?? DEFAULT_MAX_NODES_EXPLORED;

  if (stopAdjacent) {
    if (hexDistance(startTile.coord, goalTile.coord) === 1) {
      return { reachable: true, path: [startTile.coord], totalCost: 0, stepCosts: [], visitedCount: 1 };
    }
  } else {
    if (hexEquals(startTile.coord, goalTile.coord)) {
      return { reachable: true, path: [startTile.coord], totalCost: 0, stepCosts: [], visitedCount: 1 };
    }
    if (!isValidGoalStop(map, goalTile.coord, options)) return emptyPathResult(0);
  }

  const openSet = new MinHeap<PriorityNode>(comparePriorityNodes);
  const bestG = new Map<HexKey, number>();
  const cameFrom = new Map<HexKey, HexKey>();
  const coordsByKey = new Map<HexKey, HexCoord>();
  const stepCostByKey = new Map<HexKey, number>();
  const closedSet = new Set<HexKey>();

  const heuristic = (coord: HexCoord): number => {
    const dist = hexDistance(coord, goalTile.coord);
    return (stopAdjacent ? Math.max(0, dist - 1) : dist) * minStepCost;
  };

  const startH = heuristic(startTile.coord);
  bestG.set(startTile.key, 0);
  coordsByKey.set(startTile.key, startTile.coord);
  openSet.push({ key: startTile.key, coord: startTile.coord, gCost: 0, hCost: startH, fCost: startH });

  let visitedCount = 0;
  while (openSet.size > 0 && visitedCount < maxNodes) {
    const current = openSet.pop();
    if (!current || closedSet.has(current.key)) continue;
    closedSet.add(current.key);
    visitedCount += 1;

    const reachedGoal = stopAdjacent
      ? hexDistance(current.coord, goalTile.coord) === 1 &&
        map.canStopOn(current.coord, options.movingUnitId ?? null, options.movementType)
      : current.key === goalTile.key;

    if (reachedGoal) {
      const { path, stepCosts } = reconstructPath(cameFrom, coordsByKey, stepCostByKey, current.key);
      return { reachable: true, path, totalCost: current.gCost, stepCosts, visitedCount };
    }

    for (const neighbor of map.getNeighbors(current.coord)) {
      if (closedSet.has(neighbor.key)) continue;
      const isGoalTile = neighbor.key === goalTile.key;
      if (isGoalTile && stopAdjacent) continue;

      const canEnter = isGoalTile
        ? isValidGoalStop(map, neighbor.coord, options)
        : map.canPassThrough(neighbor.coord, options.movingPlayerId, options.movementType, {
            allowPassThroughAllies: options.allowPassThroughAllies ?? true,
            allowPassThroughEnemies: options.allowPassThroughEnemies ?? false,
          });
      if (!canEnter) continue;

      const stepCost = resolveStepCost(map, neighbor.coord, options);
      if (!Number.isFinite(stepCost)) continue;

      const tentativeG = current.gCost + stepCost;
      if (tentativeG > maxCost + COST_EPSILON) continue;

      const previousBest = bestG.get(neighbor.key);
      if (previousBest !== undefined && tentativeG >= previousBest - COST_EPSILON) continue;

      bestG.set(neighbor.key, tentativeG);
      cameFrom.set(neighbor.key, current.key);
      coordsByKey.set(neighbor.key, neighbor.coord);
      stepCostByKey.set(neighbor.key, stepCost);

      const hCost = heuristic(neighbor.coord);
      openSet.push({
        key: neighbor.key,
        coord: neighbor.coord,
        gCost: tentativeG,
        hCost,
        fCost: tentativeG + hCost,
      });
    }
  }

  return emptyPathResult(visitedCount);
}

/**
 * Computes all reachable hexes within a unit's movement allowance using
 * deterministic Dijkstra flood-fill, distinguishing pass-through tiles from valid stops.
 */
export function computeReachableTiles(
  map: HexMap,
  origin: HexCoord,
  movementPoints: number,
  options: ReachableOptions
): ReachableResult {
  const originTile = map.getTile(origin);
  const tiles = new Map<HexKey, ReachableTileInfo>();
  const clampedMp = Math.max(0, movementPoints);

  if (!originTile) {
    return { origin, movementPoints: clampedMp, tiles, reachableCoords: [], getPathTo: () => null };
  }

  const openSet = new MinHeap<PriorityNode>(comparePriorityNodes);
  const bestG = new Map<HexKey, number>();
  const cameFrom = new Map<HexKey, HexKey>();
  const coordsByKey = new Map<HexKey, HexCoord>();
  const stepCostByKey = new Map<HexKey, number>();
  const settled = new Set<HexKey>();

  bestG.set(originTile.key, 0);
  coordsByKey.set(originTile.key, originTile.coord);
  openSet.push({ key: originTile.key, coord: originTile.coord, gCost: 0, hCost: 0, fCost: 0 });

  while (openSet.size > 0) {
    const current = openSet.pop();
    if (!current || settled.has(current.key)) continue;
    settled.add(current.key);

    const isOrigin = current.key === originTile.key;
    const canStop = isOrigin
      ? true
      : map.canStopOn(current.coord, options.movingUnitId ?? null, options.movementType);
    const { path } = reconstructPath(cameFrom, coordsByKey, stepCostByKey, current.key);

    tiles.set(current.key, {
      coord: current.coord,
      cost: current.gCost,
      remainingMovement: Math.max(0, clampedMp - current.gCost),
      canStop,
      path,
    });

    for (const neighbor of map.getNeighbors(current.coord)) {
      if (settled.has(neighbor.key)) continue;
      const canPass = map.canPassThrough(
        neighbor.coord,
        options.movingPlayerId,
        options.movementType,
        {
          allowPassThroughAllies: options.allowPassThroughAllies ?? true,
          allowPassThroughEnemies: options.allowPassThroughEnemies ?? false,
        }
      );
      if (!canPass) continue;

      const stepCost = resolveStepCost(map, neighbor.coord, options);
      if (!Number.isFinite(stepCost)) continue;

      const tentativeG = current.gCost + stepCost;
      if (tentativeG > clampedMp + COST_EPSILON) continue;

      const previousBest = bestG.get(neighbor.key);
      if (previousBest !== undefined && tentativeG >= previousBest - COST_EPSILON) continue;

      bestG.set(neighbor.key, tentativeG);
      cameFrom.set(neighbor.key, current.key);
      coordsByKey.set(neighbor.key, neighbor.coord);
      stepCostByKey.set(neighbor.key, stepCost);
      openSet.push({
        key: neighbor.key,
        coord: neighbor.coord,
        gCost: tentativeG,
        hCost: 0,
        fCost: tentativeG,
      });
    }
  }

  const reachableCoords: HexCoord[] = [];
  for (const info of tiles.values()) {
    if (info.canStop && !hexEquals(info.coord, originTile.coord)) {
      reachableCoords.push(info.coord);
    }
  }
  reachableCoords.sort(compareHexCoords);

  return {
    origin: originTile.coord,
    movementPoints: clampedMp,
    tiles,
    reachableCoords,
    getPathTo: (target: HexCoord): readonly HexCoord[] | null => {
      const info = tiles.get(hexToKey(target));
      return info && info.canStop ? info.path : null;
    },
  };
}

/**
 * Computes all in-bounds hex coordinates within [minRange, maxRange] of origin,
 * optionally enforcing line-of-sight across opaque terrain.
 */
export function computeAttackRange(
  map: HexMap,
  origin: HexCoord,
  minRange: number,
  maxRange: number,
  options?: AttackRangeOptions
): readonly HexCoord[] {
  const originTile = map.getTile(origin);
  const effectiveMax = Math.floor(maxRange);
  const effectiveMin = Math.max(1, Math.floor(minRange));
  if (!originTile || effectiveMax < effectiveMin) return [];

  const checkLos = options?.requiresLineOfSight === true && !options?.ignoresOpaqueTerrain;
  const isOpaque = checkLos ? resolveOpaqueChecker(map, options) : null;
  const results: HexCoord[] = [];

  for (let dq = -effectiveMax; dq <= effectiveMax; dq += 1) {
    const rMin = Math.max(-effectiveMax, -dq - effectiveMax);
    const rMax = Math.min(effectiveMax, -dq + effectiveMax);
    for (let dr = rMin; dr <= rMax; dr += 1) {
      const candidate: HexCoord = { q: originTile.coord.q + dq, r: originTile.coord.r + dr };
      const dist = hexDistance(originTile.coord, candidate);
      if (dist < effectiveMin || dist > effectiveMax) continue;
      const tile = map.getTile(candidate);
      if (!tile) continue;
      if (isOpaque && !hexHasLineOfSight(originTile.coord, tile.coord, isOpaque)) continue;
      results.push(tile.coord);
    }
  }

  results.sort(compareHexCoords);
  return results;
}

/**
 * Computes attack-range hexes filtered by occupant allegiance ('enemy', 'ally', or 'any').
 */
export function computeTargetableHexes(
  map: HexMap,
  origin: HexCoord,
  minRange: number,
  maxRange: number,
  actingPlayerId?: PlayerId,
  options?: TargetableHexOptions
): readonly HexCoord[] {
  const mode = options?.targetMode ?? 'enemy';
  const inRange = computeAttackRange(map, origin, minRange, maxRange, options);
  const targets: HexCoord[] = [];

  for (const coord of inRange) {
    const occupantPlayer = resolveOccupantPlayerId(map, coord, options);
    if (occupantPlayer === null) continue;
    if (mode === 'any') {
      targets.push(coord);
    } else if (mode === 'enemy') {
      if (actingPlayerId === undefined || occupantPlayer !== actingPlayerId) targets.push(coord);
    } else if (mode === 'ally') {
      if (actingPlayerId !== undefined && occupantPlayer === actingPlayerId) targets.push(coord);
    }
  }
  return targets;
}

/**
 * Computes the union of all hexes a unit could threaten after moving within movementPoints.
 */
export function computeThreatenedHexes(
  map: HexMap,
  origin: HexCoord,
  movementPoints: number,
  minRange: number,
  maxRange: number,
  moveOptions: ReachableOptions,
  attackOptions?: AttackRangeOptions
): readonly HexCoord[] {
  const reachable = computeReachableTiles(map, origin, movementPoints, moveOptions);
  const threatened = new Map<HexKey, HexCoord>();
  const launchCoords: HexCoord[] = [origin, ...reachable.reachableCoords];

  for (const fromCoord of launchCoords) {
    for (const target of computeAttackRange(map, fromCoord, minRange, maxRange, attackOptions)) {
      threatened.set(hexToKey(target), target);
    }
  }

  return Array.from(threatened.values()).sort(compareHexCoords);
}

/**
 * Calculates total movement cost along an explicit adjacent hex path, or Infinity if invalid.
 */
export function computeMovementCostForPath(
  map: HexMap,
  path: readonly HexCoord[],
  options: Pick<PathfindingOptions, 'movementType' | 'customCostModifier'>
): number {
  if (path.length === 0) return Infinity;
  if (!map.getTile(path[0])) return Infinity;
  let total = 0;
  for (let i = 1; i < path.length; i += 1) {
    if (hexDistance(path[i - 1], path[i]) !== 1) return Infinity;
    if (!map.isPassable(path[i], options.movementType)) return Infinity;
    const stepCost = resolveStepCost(map, path[i], options);
    if (!Number.isFinite(stepCost)) return Infinity;
    total += stepCost;
  }
  return total;
}

/**
 * Selects the deterministic reachable stop hex minimizing hex distance to any target coord.
 */
export function findNearestReachableHex(
  map: HexMap,
  origin: HexCoord,
  targets: readonly HexCoord[],
  movementPoints: number,
  options: ReachableOptions
): ReachableTileInfo | null {
  if (targets.length === 0) return null;
  const reachable = computeReachableTiles(map, origin, movementPoints, options);
  let best: ReachableTileInfo | null = null;
  let bestDist = Infinity;

  for (const coord of reachable.reachableCoords) {
    const info = reachable.tiles.get(hexToKey(coord));
    if (!info || !info.canStop) continue;
    let minDist = Infinity;
    for (const target of targets) {
      const d = hexDistance(coord, target);
      if (d < minDist) minDist = d;
    }
    if (
      best === null ||
      minDist < bestDist ||
      (minDist === bestDist && info.cost < best.cost - COST_EPSILON) ||
      (minDist === bestDist &&
        Math.abs(info.cost - best.cost) <= COST_EPSILON &&
        compareHexCoords(info.coord, best.coord) < 0)
    ) {
      best = info;
      bestDist = minDist;
    }
  }
  return best;
}

