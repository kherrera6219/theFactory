import { getFactionById } from '../data/factions';
import {
  asRec,
  getAllTiles,
  getAllUnits,
  getPlayer,
  isUnitAlive,
  readCoord,
  readNumber,
  readString,
} from '../engine/economy';
import {
  getUnitCoord,
  getUnitOwnerId,
  isUnitSovereign,
} from '../engine/evolution';
import { getPlayerFog, isFogOfWarEnabled } from '../engine/fogOfWar';
import type { FactionId } from '../types/content';
import { hexToKey } from '../types/game';
import type {
  GameState,
  HexCoord,
  HexKey,
  PlayerId,
  TileState,
  UnitId,
  UnitInstance,
} from '../types/game';

export interface MinimapViewportRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface MinimapOptions {
  canvas: HTMLCanvasElement;
  onNavigate?: (coord: HexCoord, normalized: { x: number; y: number }) => void;
  width?: number;
  height?: number;
}

export interface MinimapRenderOptions {
  viewerPlayerId?: PlayerId;
  selectedUnitId?: UnitId | null;
  selectedCoord?: HexCoord | null;
  hoveredCoord?: HexCoord | null;
}

interface ProjectedTile {
  tile: TileState;
  coord: HexCoord;
  key: HexKey;
  wx: number;
  wy: number;
  sx: number;
  sy: number;
}

interface FogLookup {
  enabled: boolean;
  visible: Set<string>;
  explored: Set<string>;
}

const SQRT3 = Math.sqrt(3);

const TERRAIN_COLORS: Record<string, string> = {
  grassland: '#3a5a3c',
  forest: '#1f3b2c',
  mountains: '#647082',
  mountain: '#647082',
  desert: '#9e824c',
  swamp: '#37473b',
  water: '#1e466e',
  lava: '#c9411e',
  roads: '#867a67',
  road: '#867a67',
  magical_ruins: '#5d4a8a',
  ruins: '#5d4a8a',
};

const FACTION_FALLBACK_COLORS: Record<string, string> = {
  ember_dominion: '#ef4444',
  verdant_covenant: '#22c55e',
  astral_conclave: '#38bdf8',
  umbral_dynasty: '#a855f7',
};

function clamp01(value: number): number {
  if (value < 0) return 0;
  if (value > 1) return 1;
  return value;
}

function extractKeySet(raw: unknown): Set<string> {
  const out = new Set<string>();
  if (!raw) return out;
  if (raw instanceof Set) {
    for (const item of raw) {
      if (typeof item === 'string') out.add(item);
    }
    return out;
  }
  if (Array.isArray(raw)) {
    for (const item of raw) {
      if (typeof item === 'string') out.add(item);
    }
    return out;
  }
  if (typeof raw === 'object') {
    for (const [k, v] of Object.entries(raw as Record<string, unknown>)) {
      if (v) out.add(k);
    }
  }
  return out;
}

function resolveActivePlayerId(state: GameState): PlayerId {
  const rec = asRec(state);
  const direct = readString(rec, ['activePlayerId', 'currentPlayerId']);
  if (direct) return direct;
  const players = Array.isArray(rec.players) ? rec.players : [];
  const idx = readNumber(rec, ['activePlayerIndex', 'currentPlayerIndex'], 0);
  return readString(asRec(players[idx]), ['id', 'playerId']) || '';
}

function resolveFactionColor(state: GameState, playerId: PlayerId | null): string {
  if (!playerId) return '#d4af37';
  const player = getPlayer(state, playerId);
  const pRec = asRec(player);
  const directColor = readString(pRec, ['color', 'primaryColor']);
  if (directColor) return directColor;
  const factionId = readString(pRec, ['factionId', 'faction']) as FactionId;
  if (factionId) {
    const faction = getFactionById(factionId);
    const fRec = asRec(faction);
    const factionColor = readString(fRec, ['primaryColor', 'color', 'accentColor']);
    if (factionColor) return factionColor;
    if (FACTION_FALLBACK_COLORS[factionId]) return FACTION_FALLBACK_COLORS[factionId];
  }
  return '#e2e8f0';
}

function getTileCoord(tile: TileState): HexCoord {
  const rec = asRec(tile);
  return readCoord(rec) ?? { q: readNumber(rec, ['q'], 0), r: readNumber(rec, ['r'], 0) };
}

function getTileTerrainKey(tile: TileState): string {
  const rec = asRec(tile);
  return readString(rec, ['terrain', 'terrainType', 'type']).toLowerCase();
}

function getTileStructureOwner(tile: TileState): { hasStructure: boolean; ownerId: PlayerId | null } {
  const rec = asRec(tile);
  const structure = rec.structure;
  if (structure && typeof structure === 'object') {
    const sRec = asRec(structure);
    const sType = readString(sRec, ['type', 'structureType', 'id']);
    if (sType && sType !== 'none') {
      const owner = readString(sRec, ['ownerId', 'ownerPlayerId', 'controllerId']);
      return { hasStructure: true, ownerId: owner || null };
    }
  }
  const directType = readString(rec, ['structureType']);
  if (directType && directType !== 'none') {
    const owner = readString(rec, ['structureOwnerId', 'ownerId']);
    return { hasStructure: true, ownerId: owner || null };
  }
  return { hasStructure: false, ownerId: null };
}

export class Minimap {
  private readonly canvas: HTMLCanvasElement;
  private readonly ctx: CanvasRenderingContext2D | null;
  private readonly onNavigate?: (coord: HexCoord, normalized: { x: number; y: number }) => void;
  private readonly fallbackWidth: number;
  private readonly fallbackHeight: number;

  private projected: ProjectedTile[] = [];
  private layoutSignature = '';
  private hexRadius = 5;
  private mapRect = { x: 0, y: 0, width: 1, height: 1 };
  private viewport: MinimapViewportRect | null = null;
  private lastState: GameState | null = null;
  private lastRenderOptions: MinimapRenderOptions = {};
  private isDragging = false;
  private cssWidth = 240;
  private cssHeight = 160;

  private readonly boundPointerDown: (ev: PointerEvent) => void;
  private readonly boundPointerMove: (ev: PointerEvent) => void;
  private readonly boundPointerUp: (ev: PointerEvent) => void;

  constructor(options: MinimapOptions) {
    this.canvas = options.canvas;
    this.ctx = this.canvas.getContext('2d');
    this.onNavigate = options.onNavigate;
    this.fallbackWidth = options.width ?? 240;
    this.fallbackHeight = options.height ?? 160;

    this.boundPointerDown = (ev) => this.handlePointerDown(ev);
    this.boundPointerMove = (ev) => this.handlePointerMove(ev);
    this.boundPointerUp = (ev) => this.handlePointerUp(ev);

    this.canvas.addEventListener('pointerdown', this.boundPointerDown);
    this.canvas.addEventListener('pointermove', this.boundPointerMove);
    this.canvas.addEventListener('pointerup', this.boundPointerUp);
    this.canvas.addEventListener('pointercancel', this.boundPointerUp);
  }

  public setViewport(rect: MinimapViewportRect | null): void {
    this.viewport = rect
      ? {
          x: clamp01(rect.x),
          y: clamp01(rect.y),
          width: clamp01(rect.width),
          height: clamp01(rect.height),
        }
      : null;
    if (this.lastState) {
      this.render(this.lastState, this.lastRenderOptions);
    }
  }

  public updateViewport(rect: MinimapViewportRect | null): void {
    this.setViewport(rect);
  }

  public update(
    state: GameState,
    viewerOrOptions?: PlayerId | MinimapRenderOptions,
    selectedCoord?: HexCoord | null
  ): void {
    this.render(state, viewerOrOptions, selectedCoord);
  }

  public resize(): void {
    this.layoutSignature = '';
    if (this.lastState) {
      this.render(this.lastState, this.lastRenderOptions);
    }
  }

  public render(
    state: GameState,
    viewerOrOptions?: PlayerId | MinimapRenderOptions,
    selectedCoord?: HexCoord | null
  ): void {
    const options: MinimapRenderOptions =
      typeof viewerOrOptions === 'string'
        ? { viewerPlayerId: viewerOrOptions, selectedCoord: selectedCoord ?? null }
        : { ...(viewerOrOptions ?? {}) };
    if (selectedCoord !== undefined && options.selectedCoord === undefined) {
      options.selectedCoord = selectedCoord;
    }

    this.lastState = state;
    this.lastRenderOptions = options;

    const ctx = this.ctx;
    if (!ctx) return;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const width = Math.max(120, Math.floor(this.canvas.clientWidth || this.fallbackWidth));
    const height = Math.max(90, Math.floor(this.canvas.clientHeight || this.fallbackHeight));
    if (this.cssWidth !== width || this.cssHeight !== height || this.canvas.width !== Math.floor(width * dpr)) {
      this.cssWidth = width;
      this.cssHeight = height;
      this.canvas.width = Math.floor(width * dpr);
      this.canvas.height = Math.floor(height * dpr);
      this.layoutSignature = '';
    }

    ctx.save();
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    // Obsidian cartography background
    ctx.fillStyle = '#090d16';
    ctx.fillRect(0, 0, width, height);

    const tiles = getAllTiles(state);
    if (tiles.length === 0) {
      ctx.restore();
      return;
    }

    this.ensureLayout(tiles, width, height);
    const viewerId = options.viewerPlayerId ?? resolveActivePlayerId(state);
    const fog = this.buildFogLookup(state, viewerId);

    // 1. Render terrain hexes
    const radius = Math.max(2.2, this.hexRadius);
    for (const item of this.projected) {
      const isVisible = !fog.enabled || fog.visible.has(item.key);
      const isExplored = !fog.enabled || isVisible || fog.explored.has(item.key);

      if (!isExplored) {
        this.drawHex(ctx, item.sx, item.sy, radius, '#0d1322', 'rgba(212, 175, 55, 0.06)');
        continue;
      }

      const terrainKey = getTileTerrainKey(item.tile);
      const baseColor = TERRAIN_COLORS[terrainKey] ?? '#2c374f';
      this.drawHex(ctx, item.sx, item.sy, radius, baseColor, 'rgba(9, 13, 22, 0.45)');

      if (!isVisible) {
        this.drawHex(ctx, item.sx, item.sy, radius, 'rgba(9, 13, 22, 0.52)');
      }

      // Structure marker
      const structInfo = getTileStructureOwner(item.tile);
      if (structInfo.hasStructure) {
        const markerColor = resolveFactionColor(state, structInfo.ownerId);
        const size = Math.max(2.4, radius * 0.55);
        ctx.fillStyle = markerColor;
        ctx.strokeStyle = '#0b0e17';
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(item.sx, item.sy - size);
        ctx.lineTo(item.sx + size, item.sy);
        ctx.lineTo(item.sx, item.sy + size);
        ctx.lineTo(item.sx - size, item.sy);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
      }
    }

    // Build fast lookup for unit positions
    const posMap = new Map<string, ProjectedTile>();
    for (const item of this.projected) {
      posMap.set(item.key, item);
    }

    // 2. Render living units
    const units = getAllUnits(state);
    let selectedUnitCoord: HexCoord | null = options.selectedCoord ?? null;
    for (const unit of units) {
      if (!isUnitAlive(unit)) continue;
      const coord = getUnitCoord(unit);
      const key = hexToKey(coord);
      const ownerId = getUnitOwnerId(unit);

      if (options.selectedUnitId && readString(asRec(unit), ['id', 'unitId']) === options.selectedUnitId) {
        selectedUnitCoord = coord;
      }

      if (fog.enabled && ownerId !== viewerId && !fog.visible.has(key)) {
        continue;
      }

      const proj = posMap.get(key);
      if (!proj) continue;

      const color = resolveFactionColor(state, ownerId);
      this.drawUnitMarker(ctx, proj.sx, proj.sy, color, isUnitSovereign(unit), radius);
    }

    // 3. Highlight selected & hovered coordinates
    if (options.hoveredCoord) {
      const hoverProj = posMap.get(hexToKey(options.hoveredCoord));
      if (hoverProj) {
        this.drawHex(ctx, hoverProj.sx, hoverProj.sy, radius + 0.8, undefined, 'rgba(244, 246, 251, 0.7)');
      }
    }
    if (selectedUnitCoord) {
      const selProj = posMap.get(hexToKey(selectedUnitCoord));
      if (selProj) {
        ctx.strokeStyle = '#38bdf8';
        ctx.lineWidth = 1.6;
        ctx.beginPath();
        ctx.arc(selProj.sx, selProj.sy, Math.max(4.5, radius * 1.15), 0, Math.PI * 2);
        ctx.stroke();
      }
    }

    // 4. Camera viewport box
    if (this.viewport) {
      const vx = this.mapRect.x + this.viewport.x * this.mapRect.width;
      const vy = this.mapRect.y + this.viewport.y * this.mapRect.height;
      const vw = Math.max(10, this.viewport.width * this.mapRect.width);
      const vh = Math.max(8, this.viewport.height * this.mapRect.height);
      ctx.fillStyle = 'rgba(212, 175, 55, 0.12)';
      ctx.strokeStyle = '#d4af37';
      ctx.lineWidth = 1.4;
      ctx.fillRect(vx, vy, vw, vh);
      ctx.strokeRect(vx, vy, vw, vh);
    }

    ctx.restore();
  }

  public destroy(): void {
    this.canvas.removeEventListener('pointerdown', this.boundPointerDown);
    this.canvas.removeEventListener('pointermove', this.boundPointerMove);
    this.canvas.removeEventListener('pointerup', this.boundPointerUp);
    this.canvas.removeEventListener('pointercancel', this.boundPointerUp);
    this.projected = [];
    this.lastState = null;
  }

  public dispose(): void {
    this.destroy();
  }

  private ensureLayout(tiles: TileState[], width: number, height: number): void {
    const sig = `${tiles.length}:${width}x${height}`;
    if (sig === this.layoutSignature && this.projected.length === tiles.length) {
      for (let i = 0; i < tiles.length; i++) {
        this.projected[i].tile = tiles[i];
      }
      return;
    }

    let minX = Infinity;
    let maxX = -Infinity;
    let minY = Infinity;
    let maxY = -Infinity;

    const raw: ProjectedTile[] = tiles.map((tile) => {
      const coord = getTileCoord(tile);
      const wx = SQRT3 * (coord.q + coord.r * 0.5);
      const wy = 1.5 * coord.r;
      if (wx < minX) minX = wx;
      if (wx > maxX) maxX = wx;
      if (wy < minY) minY = wy;
      if (wy > maxY) maxY = wy;
      return { tile, coord, key: hexToKey(coord), wx, wy, sx: 0, sy: 0 };
    });

    const pad = 10;
    const worldW = Math.max(1, maxX - minX + SQRT3);
    const worldH = Math.max(1, maxY - minY + 2);
    const availW = Math.max(20, width - pad * 2);
    const availH = Math.max(20, height - pad * 2);
    const scale = Math.min(availW / worldW, availH / worldH);

    const drawW = worldW * scale;
    const drawH = worldH * scale;
    const offsetX = (width - drawW) * 0.5;
    const offsetY = (height - drawH) * 0.5;

    for (const item of raw) {
      item.sx = offsetX + (item.wx - minX + SQRT3 * 0.5) * scale;
      item.sy = offsetY + (item.wy - minY + 1) * scale;
    }

    this.projected = raw;
    this.hexRadius = scale * 1.03;
    this.mapRect = { x: offsetX, y: offsetY, width: drawW, height: drawH };
    this.layoutSignature = sig;
  }

  private buildFogLookup(state: GameState, viewerId: PlayerId): FogLookup {
    if (!viewerId || !isFogOfWarEnabled(state)) {
      return { enabled: false, visible: new Set(), explored: new Set() };
    }
    const fogRec = asRec(getPlayerFog(state, viewerId));
    const visible = extractKeySet(fogRec.visible ?? fogRec.visibleKeys ?? fogRec.visibleHexes);
    const explored = extractKeySet(fogRec.explored ?? fogRec.exploredKeys ?? fogRec.exploredHexes);
    return { enabled: true, visible, explored };
  }

  private drawHex(
    ctx: CanvasRenderingContext2D,
    cx: number,
    cy: number,
    radius: number,
    fill?: string,
    stroke?: string
  ): void {
    ctx.beginPath();
    for (let i = 0; i < 6; i++) {
      const angle = (Math.PI / 180) * (60 * i - 30);
      const x = cx + radius * Math.cos(angle);
      const y = cy + radius * Math.sin(angle);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.closePath();
    if (fill) {
      ctx.fillStyle = fill;
      ctx.fill();
    }
    if (stroke) {
      ctx.strokeStyle = stroke;
      ctx.lineWidth = 0.7;
      ctx.stroke();
    }
  }

  private drawUnitMarker(
    ctx: CanvasRenderingContext2D,
    x: number,
    y: number,
    color: string,
    sovereign: boolean,
    hexRadius: number
  ): void {
    const dotR = Math.max(sovereign ? 3.6 : 2.3, hexRadius * (sovereign ? 0.65 : 0.44));
    ctx.fillStyle = color;
    ctx.strokeStyle = sovereign ? '#fbbf24' : '#0b0e17';
    ctx.lineWidth = sovereign ? 1.6 : 1;
    ctx.beginPath();
    ctx.arc(x, y, dotR, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  }

  private handlePointerDown(ev: PointerEvent): void {
    if (ev.button !== 0) return;
    this.isDragging = true;
    if (typeof this.canvas.setPointerCapture === 'function') {
      try {
        this.canvas.setPointerCapture(ev.pointerId);
      } catch {
        // Ignore capture errors in synthetic test environments
      }
    }
    this.navigateFromEvent(ev);
  }

  private handlePointerMove(ev: PointerEvent): void {
    if (!this.isDragging) return;
    this.navigateFromEvent(ev);
  }

  private handlePointerUp(ev: PointerEvent): void {
    if (!this.isDragging) return;
    this.isDragging = false;
    if (typeof this.canvas.releasePointerCapture === 'function') {
      try {
        this.canvas.releasePointerCapture(ev.pointerId);
      } catch {
        // Ignore release errors
      }
    }
  }

  private navigateFromEvent(ev: PointerEvent): void {
    if (!this.onNavigate || this.projected.length === 0) return;
    const rect = this.canvas.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;

    const lx = ((ev.clientX - rect.left) / rect.width) * this.cssWidth;
    const ly = ((ev.clientY - rect.top) / rect.height) * this.cssHeight;

    const normX = clamp01((lx - this.mapRect.x) / Math.max(1, this.mapRect.width));
    const normY = clamp01((ly - this.mapRect.y) / Math.max(1, this.mapRect.height));

    let best = this.projected[0];
    let bestDist = Infinity;
    for (const item of this.projected) {
      const dx = item.sx - lx;
      const dy = item.sy - ly;
      const d2 = dx * dx + dy * dy;
      if (d2 < bestDist) {
        bestDist = d2;
        best = item;
      }
    }

    this.onNavigate(best.coord, { x: normX, y: normY });
  }
}

