import type { CubeCoord, HexCoord, HexKey } from '../types/game';
import { hexToKey, keyToHex } from '../types/game';

export type { CubeCoord, HexCoord, HexKey };
export { hexToKey, keyToHex };

export interface Point2D {
  readonly x: number;
  readonly y: number;
}

export type HexOrientation = 'pointy' | 'flat';

export interface HexLayout {
  readonly orientation: HexOrientation;
  readonly size: number;
  readonly origin: Point2D;
}

export interface FractionalCube {
  readonly q: number;
  readonly r: number;
  readonly s: number;
}

export interface OffsetCoord {
  readonly col: number;
  readonly row: number;
}

export interface HexMetrics {
  readonly width: number;
  readonly height: number;
  readonly horizSpacing: number;
  readonly vertSpacing: number;
}

export interface LineOfSightOptions {
  readonly includeEndpoints?: boolean;
  readonly symmetric?: boolean;
}

export const SQRT3 = Math.sqrt(3);

/**
 * Six axial neighbor offsets ordered counter-clockwise in standard math space
 * (East, Northeast, Northwest, West, Southwest, Southeast).
 */
export const HEX_DIRECTIONS: readonly HexCoord[] = Object.freeze([
  Object.freeze({ q: 1, r: 0 }),
  Object.freeze({ q: 1, r: -1 }),
  Object.freeze({ q: 0, r: -1 }),
  Object.freeze({ q: -1, r: 0 }),
  Object.freeze({ q: -1, r: 1 }),
  Object.freeze({ q: 0, r: 1 }),
]);

/**
 * Six axial diagonal offsets (distance 2 along hex vertex axes).
 */
export const HEX_DIAGONALS: readonly HexCoord[] = Object.freeze([
  Object.freeze({ q: 2, r: -1 }),
  Object.freeze({ q: 1, r: -2 }),
  Object.freeze({ q: -1, r: -1 }),
  Object.freeze({ q: -2, r: 1 }),
  Object.freeze({ q: -1, r: 2 }),
  Object.freeze({ q: 1, r: 1 }),
]);

const LINE_NUDGE_Q = 1e-6;
const LINE_NUDGE_R = 2e-6;
const LINE_NUDGE_S = -3e-6;

function normalizeZero(value: number): number {
  return value === 0 ? 0 : value;
}

function positiveModulo(value: number, modulus: number): number {
  return ((value % modulus) + modulus) % modulus;
}

function resolveLayout(
  sizeOrLayout: number | HexLayout,
  orientation: HexOrientation = 'pointy'
): HexLayout {
  if (typeof sizeOrLayout === 'number') {
    return {
      orientation,
      size: sizeOrLayout,
      origin: { x: 0, y: 0 },
    };
  }
  return sizeOrLayout;
}

export function createHex(q: number, r: number): HexCoord {
  return {
    q: normalizeZero(q),
    r: normalizeZero(r),
  };
}

export function createHexLayout(
  size: number,
  orientation: HexOrientation = 'pointy',
  origin: Point2D = { x: 0, y: 0 }
): HexLayout {
  return { orientation, size, origin };
}

export function axialToCube(hex: HexCoord): CubeCoord {
  const q = normalizeZero(hex.q);
  const r = normalizeZero(hex.r);
  const s = normalizeZero(-q - r);
  return { q, r, s };
}

export function cubeToAxial(cube: CubeCoord): HexCoord {
  return createHex(cube.q, cube.r);
}

export function isValidCube(cube: CubeCoord): boolean {
  return (
    Number.isInteger(cube.q) &&
    Number.isInteger(cube.r) &&
    Number.isInteger(cube.s) &&
    cube.q + cube.r + cube.s === 0
  );
}

export function hexEquals(a: HexCoord, b: HexCoord): boolean {
  return a.q === b.q && a.r === b.r;
}

/**
 * Deterministic strict total ordering over axial hex coordinates (r then q).
 */
export function compareHexCoords(a: HexCoord, b: HexCoord): number {
  if (a.r !== b.r) {
    return a.r - b.r;
  }
  return a.q - b.q;
}

export function hexAdd(a: HexCoord, b: HexCoord): HexCoord {
  return createHex(a.q + b.q, a.r + b.r);
}

export function hexSubtract(a: HexCoord, b: HexCoord): HexCoord {
  return createHex(a.q - b.q, a.r - b.r);
}

export function hexScale(hex: HexCoord, factor: number): HexCoord {
  return createHex(hex.q * factor, hex.r * factor);
}

export function hexDirection(directionIndex: number): HexCoord {
  return HEX_DIRECTIONS[positiveModulo(directionIndex, 6)];
}

export function hexNeighbor(hex: HexCoord, directionIndex: number): HexCoord {
  return hexAdd(hex, hexDirection(directionIndex));
}

export function hexNeighbors(hex: HexCoord): HexCoord[] {
  return HEX_DIRECTIONS.map((dir) => createHex(hex.q + dir.q, hex.r + dir.r));
}

export function hexDiagonalNeighbor(
  hex: HexCoord,
  directionIndex: number
): HexCoord {
  return hexAdd(hex, HEX_DIAGONALS[positiveModulo(directionIndex, 6)]);
}

export function cubeDistance(a: CubeCoord, b: CubeCoord): number {
  return Math.max(
    Math.abs(a.q - b.q),
    Math.abs(a.r - b.r),
    Math.abs(a.s - b.s)
  );
}

export function hexDistance(a: HexCoord, b: HexCoord): number {
  const dq = a.q - b.q;
  const dr = a.r - b.r;
  const ds = -dq - dr;
  return Math.max(Math.abs(dq), Math.abs(dr), Math.abs(ds));
}

export function areHexesAdjacent(a: HexCoord, b: HexCoord): boolean {
  return hexDistance(a, b) === 1;
}

export function cubeRound(frac: FractionalCube): CubeCoord {
  let q = Math.round(frac.q);
  let r = Math.round(frac.r);
  let s = Math.round(frac.s);

  const qDiff = Math.abs(q - frac.q);
  const rDiff = Math.abs(r - frac.r);
  const sDiff = Math.abs(s - frac.s);

  if (qDiff > rDiff && qDiff > sDiff) {
    q = -r - s;
  } else if (rDiff > sDiff) {
    r = -q - s;
  } else {
    s = -q - r;
  }

  return {
    q: normalizeZero(q),
    r: normalizeZero(r),
    s: normalizeZero(s),
  };
}

export function axialRound(q: number, r: number): HexCoord {
  const rounded = cubeRound({ q, r, s: -q - r });
  return createHex(rounded.q, rounded.r);
}

export function cubeLerp(
  a: FractionalCube,
  b: FractionalCube,
  t: number
): FractionalCube {
  return {
    q: a.q + (b.q - a.q) * t,
    r: a.r + (b.r - a.r) * t,
    s: a.s + (b.s - a.s) * t,
  };
}

function traceNudgedLine(
  a: HexCoord,
  b: HexCoord,
  nudgeSign: 1 | -1
): HexCoord[] {
  const dist = hexDistance(a, b);
  if (dist === 0) {
    return [createHex(a.q, a.r)];
  }

  const cubeA = axialToCube(a);
  const cubeB = axialToCube(b);
  const nudgedA: FractionalCube = {
    q: cubeA.q + LINE_NUDGE_Q * nudgeSign,
    r: cubeA.r + LINE_NUDGE_R * nudgeSign,
    s: cubeA.s + LINE_NUDGE_S * nudgeSign,
  };
  const nudgedB: FractionalCube = {
    q: cubeB.q + LINE_NUDGE_Q * nudgeSign,
    r: cubeB.r + LINE_NUDGE_R * nudgeSign,
    s: cubeB.s + LINE_NUDGE_S * nudgeSign,
  };

  const line: HexCoord[] = [];
  for (let i = 0; i <= dist; i += 1) {
    const t = i / dist;
    const rounded = cubeRound(cubeLerp(nudgedA, nudgedB, t));
    line.push(cubeToAxial(rounded));
  }
  return line;
}

/**
 * Returns the discrete sequence of hex coordinates forming a straight line
 * from `a` to `b` inclusive, with deterministic tie-breaking on shared edges.
 */
export function hexLineDraw(a: HexCoord, b: HexCoord): HexCoord[] {
  return traceNudgedLine(a, b, 1);
}

function isLineUnobstructed(
  line: readonly HexCoord[],
  isOpaque: (coord: HexCoord) => boolean,
  includeEndpoints: boolean
): boolean {
  const startIndex = includeEndpoints ? 0 : 1;
  const endIndex = includeEndpoints ? line.length - 1 : line.length - 2;
  for (let i = startIndex; i <= endIndex; i += 1) {
    if (isOpaque(line[i])) {
      return false;
    }
  }
  return true;
}

/**
 * Checks line of sight between `origin` and `target`.
 * By default, endpoints do not block sight into/out of themselves and edge ties
 * are resolved symmetrically so `LOS(a, b) === LOS(b, a)`.
 */
export function hexHasLineOfSight(
  origin: HexCoord,
  target: HexCoord,
  isOpaque: (coord: HexCoord) => boolean,
  options: LineOfSightOptions = {}
): boolean {
  const includeEndpoints = options.includeEndpoints ?? false;
  const symmetric = options.symmetric ?? true;

  if (!includeEndpoints && hexDistance(origin, target) <= 1) {
    return true;
  }

  const primaryLine = traceNudgedLine(origin, target, 1);
  if (isLineUnobstructed(primaryLine, isOpaque, includeEndpoints)) {
    return true;
  }

  if (!symmetric) {
    return false;
  }

  const alternateLine = traceNudgedLine(origin, target, -1);
  return isLineUnobstructed(alternateLine, isOpaque, includeEndpoints);
}

/**
 * Returns all hex coordinates within `radius` (inclusive) of `center`,
 * ordered deterministically.
 */
export function hexRange(center: HexCoord, radius: number): HexCoord[] {
  if (radius < 0) {
    return [];
  }
  const rMax = Math.floor(radius);
  const results: HexCoord[] = [];
  for (let dr = -rMax; dr <= rMax; dr += 1) {
    const dqMin = Math.max(-rMax, -dr - rMax);
    const dqMax = Math.min(rMax, -dr + rMax);
    for (let dq = dqMin; dq <= dqMax; dq += 1) {
      results.push(createHex(center.q + dq, center.r + dr));
    }
  }
  return results;
}

/**
 * Returns all hex coordinates at exact hex distance `radius` from `center`.
 */
export function hexRing(center: HexCoord, radius: number): HexCoord[] {
  if (radius < 0) {
    return [];
  }
  const rInt = Math.floor(radius);
  if (rInt === 0) {
    return [createHex(center.q, center.r)];
  }

  const results: HexCoord[] = [];
  let current = hexAdd(center, hexScale(HEX_DIRECTIONS[4], rInt));
  for (let side = 0; side < 6; side += 1) {
    for (let step = 0; step < rInt; step += 1) {
      results.push(current);
      current = hexNeighbor(current, side);
    }
  }
  return results;
}

/**
 * Returns hex coordinates spiralling outward from `center` across rings 0..maxRadius.
 */
export function hexSpiral(center: HexCoord, maxRadius: number): HexCoord[] {
  if (maxRadius < 0) {
    return [];
  }
  const rMax = Math.floor(maxRadius);
  const results: HexCoord[] = [];
  for (let radius = 0; radius <= rMax; radius += 1) {
    results.push(...hexRing(center, radius));
  }
  return results;
}

/**
 * Rotates a hex coordinate 60 degrees counter-clockwise around `center`.
 */
export function hexRotateLeft(
  hex: HexCoord,
  center: HexCoord = { q: 0, r: 0 }
): HexCoord {
  const rel = axialToCube(hexSubtract(hex, center));
  return hexAdd(center, createHex(-rel.s, -rel.q));
}

/**
 * Rotates a hex coordinate 60 degrees clockwise around `center`.
 */
export function hexRotateRight(
  hex: HexCoord,
  center: HexCoord = { q: 0, r: 0 }
): HexCoord {
  const rel = axialToCube(hexSubtract(hex, center));
  return hexAdd(center, createHex(-rel.r, -rel.s));
}

export function axialToOddR(hex: HexCoord): OffsetCoord {
  const parity = positiveModulo(hex.r, 2);
  return {
    col: normalizeZero(hex.q + (hex.r - parity) / 2),
    row: normalizeZero(hex.r),
  };
}

export function oddRToAxial(offset: OffsetCoord): HexCoord {
  const parity = positiveModulo(offset.row, 2);
  return createHex(offset.col - (offset.row - parity) / 2, offset.row);
}

export function axialToOddQ(hex: HexCoord): OffsetCoord {
  const parity = positiveModulo(hex.q, 2);
  return {
    col: normalizeZero(hex.q),
    row: normalizeZero(hex.r + (hex.q - parity) / 2),
  };
}

export function oddQToAxial(offset: OffsetCoord): HexCoord {
  const parity = positiveModulo(offset.col, 2);
  return createHex(offset.col, offset.row - (offset.col - parity) / 2);
}

export function hexMetrics(
  size: number,
  orientation: HexOrientation = 'pointy'
): HexMetrics {
  if (orientation === 'flat') {
    const width = 2 * size;
    const height = SQRT3 * size;
    return {
      width,
      height,
      horizSpacing: width * 0.75,
      vertSpacing: height,
    };
  }
  const width = SQRT3 * size;
  const height = 2 * size;
  return {
    width,
    height,
    horizSpacing: width,
    vertSpacing: height * 0.75,
  };
}

export function hexToPixel(
  hex: HexCoord,
  sizeOrLayout: number | HexLayout,
  orientation: HexOrientation = 'pointy'
): Point2D {
  const layout = resolveLayout(sizeOrLayout, orientation);
  if (layout.orientation === 'flat') {
    const x = layout.size * (1.5 * hex.q) + layout.origin.x;
    const y = layout.size * ((SQRT3 / 2) * hex.q + SQRT3 * hex.r) + layout.origin.y;
    return { x: normalizeZero(x), y: normalizeZero(y) };
  }
  const x = layout.size * (SQRT3 * hex.q + (SQRT3 / 2) * hex.r) + layout.origin.x;
  const y = layout.size * (1.5 * hex.r) + layout.origin.y;
  return { x: normalizeZero(x), y: normalizeZero(y) };
}

export function pixelToHex(
  point: Point2D,
  sizeOrLayout: number | HexLayout,
  orientation: HexOrientation = 'pointy'
): HexCoord {
  const layout = resolveLayout(sizeOrLayout, orientation);
  const dx = point.x - layout.origin.x;
  const dy = point.y - layout.origin.y;

  if (layout.orientation === 'flat') {
    const q = ((2 / 3) * dx) / layout.size;
    const r = ((-1 / 3) * dx + (SQRT3 / 3) * dy) / layout.size;
    return axialRound(q, r);
  }

  const q = ((SQRT3 / 3) * dx - (1 / 3) * dy) / layout.size;
  const r = ((2 / 3) * dy) / layout.size;
  return axialRound(q, r);
}

export function hexCorners(
  center: Point2D,
  size: number,
  orientation: HexOrientation = 'pointy'
): Point2D[] {
  const angleOffsetDeg = orientation === 'pointy' ? -30 : 0;
  const corners: Point2D[] = [];
  for (let i = 0; i < 6; i += 1) {
    const angleRad = ((60 * i + angleOffsetDeg) * Math.PI) / 180;
    corners.push({
      x: center.x + size * Math.cos(angleRad),
      y: center.y + size * Math.sin(angleRad),
    });
  }
  return corners;
}

export function hexPolygonPoints(
  hex: HexCoord,
  sizeOrLayout: number | HexLayout,
  orientation: HexOrientation = 'pointy'
): Point2D[] {
  const layout = resolveLayout(sizeOrLayout, orientation);
  const center = hexToPixel(hex, layout);
  return hexCorners(center, layout.size, layout.orientation);
}

/**
 * Computes all in-bounds hexes visible from `origin` within `visionRange`
 * using symmetric line-of-sight checks.
 */
export function computeVisibleHexes(
  origin: HexCoord,
  visionRange: number,
  isInBounds: (coord: HexCoord) => boolean,
  isOpaque: (coord: HexCoord) => boolean
): HexCoord[] {
  const candidates = hexRange(origin, Math.max(0, Math.floor(visionRange)));
  const visible: HexCoord[] = [];
  for (const coord of candidates) {
    if (!isInBounds(coord)) {
      continue;
    }
    if (hexHasLineOfSight(origin, coord, isOpaque)) {
      visible.push(coord);
    }
  }
  return visible;
}

