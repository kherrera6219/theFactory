import Phaser from 'phaser';
import { CREATURE_LIST } from '../data/creatures';
import { FACTION_LIST } from '../data/factions';
import { STRUCTURES, TERRAIN_LIST } from '../data/terrains';
import { asRecord, readBool, readNum, readStr } from '../engine/evolution';
import type { HexCoord } from '../types/game';

export const HEX_RADIUS = 56;
const SQRT3 = Math.sqrt(3);
export const HEX_WIDTH = SQRT3 * HEX_RADIUS;
export const HEX_HEIGHT = 2 * HEX_RADIUS;

const HEX_CANVAS_SIZE = 128;
const UNIT_CANVAS_SIZE = 112;

export interface FactionVisualPalette {
  primary: string;
  secondary: string;
  glow: string;
  accentHex: number;
  glowHex: number;
}

const DEFAULT_FACTION_PALETTES: Record<string, FactionVisualPalette> = {
  ember_dominion: {
    primary: '#ea580c',
    secondary: '#7c2d12',
    glow: '#fb923c',
    accentHex: 0xea580c,
    glowHex: 0xfb923c,
  },
  ember: {
    primary: '#ea580c',
    secondary: '#7c2d12',
    glow: '#fb923c',
    accentHex: 0xea580c,
    glowHex: 0xfb923c,
  },
  verdant_covenant: {
    primary: '#16a34a',
    secondary: '#14532d',
    glow: '#4ade80',
    accentHex: 0x16a34a,
    glowHex: 0x4ade80,
  },
  verdant: {
    primary: '#16a34a',
    secondary: '#14532d',
    glow: '#4ade80',
    accentHex: 0x16a34a,
    glowHex: 0x4ade80,
  },
  astral_conclave: {
    primary: '#0284c7',
    secondary: '#1e3a8a',
    glow: '#38bdf8',
    accentHex: 0x0284c7,
    glowHex: 0x38bdf8,
  },
  astral: {
    primary: '#0284c7',
    secondary: '#1e3a8a',
    glow: '#38bdf8',
    accentHex: 0x0284c7,
    glowHex: 0x38bdf8,
  },
  umbral_dynasty: {
    primary: '#9333ea',
    secondary: '#4c1d95',
    glow: '#c084fc',
    accentHex: 0x9333ea,
    glowHex: 0xc084fc,
  },
  umbral: {
    primary: '#9333ea',
    secondary: '#4c1d95',
    glow: '#c084fc',
    accentHex: 0x9333ea,
    glowHex: 0xc084fc,
  },
};

const ELEMENT_COLOR_MAP: Record<string, number> = {
  fire: 0xf97316,
  ember: 0xf97316,
  flame: 0xf97316,
  nature: 0x22c55e,
  verdant: 0x22c55e,
  earth: 0xa16207,
  water: 0x0ea5e9,
  frost: 0x67e8f9,
  ice: 0x67e8f9,
  arcane: 0x38bdf8,
  astral: 0x818cf8,
  lightning: 0xfacc15,
  shadow: 0xa855f7,
  umbral: 0xc084fc,
  void: 0x7e22ce,
  neutral: 0xd4af37,
  physical: 0xe2e8f0,
};

export function axialToWorld(coord: HexCoord): { x: number; y: number } {
  return {
    x: HEX_RADIUS * (SQRT3 * coord.q + (SQRT3 / 2) * coord.r),
    y: HEX_RADIUS * (1.5 * coord.r),
  };
}

export function worldToAxial(worldX: number, worldY: number): HexCoord {
  const fq = ((SQRT3 / 3) * worldX - (1 / 3) * worldY) / HEX_RADIUS;
  const fr = ((2 / 3) * worldY) / HEX_RADIUS;
  const fs = -fq - fr;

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

export function terrainTextureKey(terrain: string): string {
  return `hex-terrain-${terrain.toLowerCase()}`;
}

export function structureTextureKey(structure: string): string {
  return `hex-structure-${structure.toLowerCase()}`;
}

export function unitTextureKey(creatureId: string): string {
  return `unit-sprite-${creatureId}`;
}

export function getElementColor(element: string): number {
  return ELEMENT_COLOR_MAP[element.toLowerCase()] ?? 0xd4af37;
}

function parseHexColor(color: string, fallback: number): number {
  const clean = color.replace('#', '').trim();
  if (/^[0-9a-fA-F]{6}$/.test(clean)) {
    return Number.parseInt(clean, 16);
  }
  return fallback;
}

export function getFactionPalette(factionId: string): FactionVisualPalette {
  const key = factionId.toLowerCase();
  if (DEFAULT_FACTION_PALETTES[key]) {
    return DEFAULT_FACTION_PALETTES[key];
  }
  for (const faction of FACTION_LIST) {
    const rec = asRecord(faction);
    const id = readStr(rec, 'id', '').toLowerCase();
    if (id === key || key.includes(id) || id.includes(key)) {
      const colorsRec = asRecord(rec.colors ?? rec.palette ?? rec);
      const primary = readStr(colorsRec, 'primary', readStr(rec, 'primaryColor', readStr(rec, 'color', '#d4af37')));
      const secondary = readStr(colorsRec, 'secondary', readStr(rec, 'secondaryColor', '#1e293b'));
      const glow = readStr(colorsRec, 'glow', readStr(rec, 'accentColor', primary));
      return {
        primary,
        secondary,
        glow,
        accentHex: parseHexColor(primary, 0xd4af37),
        glowHex: parseHexColor(glow, 0xfbbf24),
      };
    }
  }
  return {
    primary: '#d4af37',
    secondary: '#334155',
    glow: '#fde68a',
    accentHex: 0xd4af37,
    glowHex: 0xfde68a,
  };
}

function makeSeededRand(seedText: string): () => number {
  let h = 0x811c9dc5 >>> 0;
  for (let i = 0; i < seedText.length; i += 1) {
    h ^= seedText.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return () => {
    h = (h + 0x6d2b79f5) >>> 0;
    let t = Math.imul(h ^ (h >>> 15), 1 | h);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 0x100000000;
  };
}

function tracePointyHex(ctx: CanvasRenderingContext2D, cx: number, cy: number, radius: number): void {
  ctx.beginPath();
  for (let i = 0; i < 6; i += 1) {
    const angle = (Math.PI / 180) * (60 * i - 30);
    const px = cx + radius * Math.cos(angle);
    const py = cy + radius * Math.sin(angle);
    if (i === 0) {
      ctx.moveTo(px, py);
    } else {
      ctx.lineTo(px, py);
    }
  }
  ctx.closePath();
}

export class BootScene extends Phaser.Scene {
  public static readonly KEY = 'BootScene';

  public constructor() {
    super({ key: BootScene.KEY });
  }

  public create(): void {
    this.bakeAllTerrainTextures();
    this.bakeAllStructureTextures();
    this.bakeAllCreatureTextures();
    this.bakeOverlayAndVfxTextures();

    this.game.events.emit('boot:complete');
    this.scene.start('BattleScene');
  }

  private createCanvasTexture(
    key: string,
    width: number,
    height: number,
    draw: (ctx: CanvasRenderingContext2D, w: number, h: number) => void,
  ): void {
    if (this.textures.exists(key)) {
      return;
    }
    const tex = this.textures.createCanvas(key, width, height);
    if (!tex) {
      return;
    }
    const ctx = tex.getContext();
    ctx.clearRect(0, 0, width, height);
    draw(ctx, width, height);
    tex.refresh();
  }

  private bakeAllTerrainTextures(): void {
    const terrainIds = new Set<string>([
      'grassland',
      'forest',
      'mountains',
      'desert',
      'swamp',
      'water',
      'lava',
      'roads',
      'magical_ruins',
    ]);
    for (const terrain of TERRAIN_LIST) {
      const rec = asRecord(terrain);
      const id = readStr(rec, 'id', readStr(rec, 'type', '')).toLowerCase();
      if (id) {
        terrainIds.add(id);
      }
    }
    for (const terrainId of terrainIds) {
      this.createCanvasTexture(terrainTextureKey(terrainId), HEX_CANVAS_SIZE, HEX_CANVAS_SIZE, (ctx) => {
        this.drawTerrainHex(ctx, terrainId);
      });
    }
  }

  private drawTerrainHex(ctx: CanvasRenderingContext2D, terrainId: string): void {
    const cx = HEX_CANVAS_SIZE / 2;
    const cy = HEX_CANVAS_SIZE / 2;
    const r = HEX_RADIUS;
    const rand = makeSeededRand(`terrain:${terrainId}`);

    ctx.save();
    tracePointyHex(ctx, cx, cy, r);
    ctx.clip();

    const palettes: Record<string, [string, string, string]> = {
      grassland: ['#3d6b35', '#274925', '#193118'],
      forest: ['#254a2e', '#173220', '#0e2015'],
      mountains: ['#596475', '#363f4f', '#1d2431'],
      desert: ['#b88948', '#8c5e2a', '#593918'],
      swamp: ['#33503f', '#21362c', '#12211c'],
      water: ['#1a5d8c', '#113c63', '#09213c'],
      lava: ['#3d2323', '#231317', '#13090c'],
      roads: ['#69645d', '#48443f', '#2c2927'],
      magical_ruins: ['#383d63', '#242744', '#14172b'],
    };

    const normalized = this.normalizeTerrainKind(terrainId);
    const [c0, c1, c2] = palettes[normalized] ?? palettes.grassland;
    const grad = ctx.createRadialGradient(cx - 12, cy - 16, 6, cx, cy, r * 1.15);
    grad.addColorStop(0, c0);
    grad.addColorStop(0.58, c1);
    grad.addColorStop(1, c2);
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, HEX_CANVAS_SIZE, HEX_CANVAS_SIZE);

    for (let i = 0; i < 42; i += 1) {
      const gx = cx + (rand() - 0.5) * r * 1.7;
      const gy = cy + (rand() - 0.5) * r * 1.7;
      const gr = 1.2 + rand() * 3.5;
      ctx.fillStyle = rand() > 0.5 ? 'rgba(255,255,255,0.045)' : 'rgba(0,0,0,0.09)';
      ctx.beginPath();
      ctx.arc(gx, gy, gr, 0, Math.PI * 2);
      ctx.fill();
    }

    this.drawTerrainBiomeDetails(ctx, normalized, cx, cy, r, rand);
    ctx.restore();

    ctx.save();
    tracePointyHex(ctx, cx, cy, r - 1.5);
    const rimGrad = ctx.createLinearGradient(cx - r, cy - r, cx + r, cy + r);
    rimGrad.addColorStop(0, 'rgba(244, 246, 251, 0.24)');
    rimGrad.addColorStop(0.45, 'rgba(212, 175, 55, 0.14)');
    rimGrad.addColorStop(1, 'rgba(5, 8, 15, 0.62)');
    ctx.strokeStyle = rimGrad;
    ctx.lineWidth = 2.6;
    ctx.stroke();

    tracePointyHex(ctx, cx, cy, r);
    ctx.strokeStyle = 'rgba(7, 10, 18, 0.85)';
    ctx.lineWidth = 1.5;
    ctx.stroke();
    ctx.restore();
  }

  private normalizeTerrainKind(id: string): string {
    const low = id.toLowerCase();
    if (low.includes('mountain')) return 'mountains';
    if (low.includes('road')) return 'roads';
    if (low.includes('ruin') || low.includes('arcane')) return 'magical_ruins';
    if (low.includes('forest') || low.includes('wood')) return 'forest';
    if (low.includes('desert') || low.includes('sand')) return 'desert';
    if (low.includes('swamp') || low.includes('marsh')) return 'swamp';
    if (low.includes('water') || low.includes('sea') || low.includes('river')) return 'water';
    if (low.includes('lava') || low.includes('volcan')) return 'lava';
    return 'grassland';
  }

  private drawTerrainBiomeDetails(
    ctx: CanvasRenderingContext2D,
    kind: string,
    cx: number,
    cy: number,
    r: number,
    rand: () => number,
  ): void {
    if (kind === 'grassland') {
      for (let i = 0; i < 18; i += 1) {
        const bx = cx + (rand() - 0.5) * r * 1.4;
        const by = cy + (rand() - 0.5) * r * 1.35;
        ctx.strokeStyle = rand() > 0.4 ? 'rgba(134, 207, 110, 0.42)' : 'rgba(67, 128, 60, 0.55)';
        ctx.lineWidth = 1.4;
        ctx.beginPath();
        ctx.moveTo(bx, by);
        ctx.quadraticCurveTo(bx - 3, by - 5, bx - 5, by - 8);
        ctx.moveTo(bx, by);
        ctx.quadraticCurveTo(bx + 2, by - 6, bx + 4, by - 9);
        ctx.stroke();
      }
      for (let i = 0; i < 5; i += 1) {
        ctx.fillStyle = rand() > 0.5 ? 'rgba(253, 224, 71, 0.45)' : 'rgba(244, 246, 251, 0.35)';
        ctx.beginPath();
        ctx.arc(cx + (rand() - 0.5) * 56, cy + (rand() - 0.5) * 54, 1.5, 0, Math.PI * 2);
        ctx.fill();
      }
      return;
    }

    if (kind === 'forest') {
      const trees = [
        { x: cx - 18, y: cy - 12, s: 15 },
        { x: cx + 16, y: cy - 14, s: 14 },
        { x: cx - 4, y: cy - 2, s: 18 },
        { x: cx - 20, y: cy + 16, s: 13 },
        { x: cx + 18, y: cy + 14, s: 16 },
      ];
      for (const t of trees) {
        ctx.fillStyle = 'rgba(5, 14, 10, 0.48)';
        ctx.beginPath();
        ctx.ellipse(t.x + 4, t.y + 7, t.s * 0.9, t.s * 0.65, 0, 0, Math.PI * 2);
        ctx.fill();

        const cg = ctx.createRadialGradient(t.x - 4, t.y - 5, 2, t.x, t.y, t.s);
        cg.addColorStop(0, '#5ea85b');
        cg.addColorStop(0.55, '#2b6a3c');
        cg.addColorStop(1, '#112f1d');
        ctx.fillStyle = cg;
        ctx.beginPath();
        ctx.arc(t.x, t.y, t.s, 0, Math.PI * 2);
        ctx.fill();
        ctx.beginPath();
        ctx.arc(t.x - t.s * 0.45, t.y + 3, t.s * 0.62, 0, Math.PI * 2);
        ctx.arc(t.x + t.s * 0.45, t.y + 2, t.s * 0.58, 0, Math.PI * 2);
        ctx.fill();
      }
      return;
    }

    if (kind === 'mountains') {
      const peaks = [
        { x: cx - 16, y: cy + 18, w: 26, h: 36 },
        { x: cx + 18, y: cy + 20, w: 24, h: 32 },
        { x: cx, y: cy + 22, w: 34, h: 48 },
      ];
      for (const p of peaks) {
        ctx.fillStyle = '#3c4759';
        ctx.beginPath();
        ctx.moveTo(p.x, p.y - p.h);
        ctx.lineTo(p.x - p.w, p.y);
        ctx.lineTo(p.x, p.y + 4);
        ctx.closePath();
        ctx.fill();

        ctx.fillStyle = '#6c7a8e';
        ctx.beginPath();
        ctx.moveTo(p.x, p.y - p.h);
        ctx.lineTo(p.x + p.w, p.y);
        ctx.lineTo(p.x, p.y + 4);
        ctx.closePath();
        ctx.fill();

        ctx.fillStyle = 'rgba(236, 242, 250, 0.88)';
        ctx.beginPath();
        ctx.moveTo(p.x, p.y - p.h);
        ctx.lineTo(p.x - p.w * 0.32, p.y - p.h * 0.62);
        ctx.lineTo(p.x, p.y - p.h * 0.52);
        ctx.lineTo(p.x + p.w * 0.34, p.y - p.h * 0.64);
        ctx.closePath();
        ctx.fill();
      }
      return;
    }

    if (kind === 'desert') {
      for (let i = -2; i <= 2; i += 1) {
        const dy = cy + i * 15;
        ctx.strokeStyle = i % 2 === 0 ? 'rgba(245, 208, 134, 0.36)' : 'rgba(92, 54, 18, 0.35)';
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.moveTo(cx - r, dy + 4);
        ctx.bezierCurveTo(cx - 18, dy - 8, cx + 18, dy + 10, cx + r, dy - 4);
        ctx.stroke();
      }
      return;
    }

    if (kind === 'swamp') {
      for (let i = 0; i < 4; i += 1) {
        const px = cx + (rand() - 0.5) * 52;
        const py = cy + (rand() - 0.5) * 44;
        const pg = ctx.createRadialGradient(px, py, 1, px, py, 14);
        pg.addColorStop(0, 'rgba(132, 204, 22, 0.42)');
        pg.addColorStop(0.6, 'rgba(21, 94, 72, 0.52)');
        pg.addColorStop(1, 'rgba(12, 34, 28, 0)');
        ctx.fillStyle = pg;
        ctx.beginPath();
        ctx.ellipse(px, py, 15, 9, rand() * 0.4, 0, Math.PI * 2);
        ctx.fill();
      }
      return;
    }

    if (kind === 'water') {
      for (let i = -2; i <= 2; i += 1) {
        const wy = cy + i * 14;
        ctx.strokeStyle = 'rgba(125, 211, 252, 0.34)';
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(cx - 38, wy);
        ctx.quadraticCurveTo(cx - 14, wy - 6, cx + 6, wy);
        ctx.quadraticCurveTo(cx + 24, wy + 6, cx + 40, wy - 1);
        ctx.stroke();
      }
      return;
    }

    if (kind === 'lava') {
      ctx.strokeStyle = '#ff6b1a';
      ctx.lineWidth = 4.2;
      ctx.shadowColor = '#f97316';
      ctx.shadowBlur = 10;
      ctx.beginPath();
      ctx.moveTo(cx - 36, cy - 18);
      ctx.lineTo(cx - 8, cy - 2);
      ctx.lineTo(cx + 12, cy - 16);
      ctx.lineTo(cx + 38, cy + 4);
      ctx.moveTo(cx - 8, cy - 2);
      ctx.lineTo(cx - 18, cy + 28);
      ctx.moveTo(cx + 12, cy - 16);
      ctx.lineTo(cx + 16, cy + 26);
      ctx.stroke();
      ctx.strokeStyle = '#fde047';
      ctx.lineWidth = 1.6;
      ctx.stroke();
      ctx.shadowBlur = 0;
      return;
    }

    if (kind === 'roads') {
      ctx.fillStyle = 'rgba(155, 145, 130, 0.42)';
      ctx.fillRect(cx - 14, cy - r, 28, r * 2);
      for (let y = cy - 42; y <= cy + 42; y += 12) {
        for (let x = cx - 10; x <= cx + 10; x += 10) {
          ctx.fillStyle = (x + y) % 20 === 0 ? 'rgba(204, 196, 182, 0.35)' : 'rgba(40, 36, 32, 0.35)';
          ctx.fillRect(x - 3, y - 3, 7, 6);
        }
      }
      return;
    }

    // magical_ruins
    ctx.strokeStyle = 'rgba(56, 189, 248, 0.58)';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.arc(cx, cy, 24, 0, Math.PI * 2);
    ctx.stroke();
    ctx.beginPath();
    ctx.arc(cx, cy, 13, 0, Math.PI * 2);
    ctx.stroke();
    for (let i = 0; i < 4; i += 1) {
      const a = (Math.PI / 2) * i + Math.PI / 4;
      const mx = cx + Math.cos(a) * 24;
      const my = cy + Math.sin(a) * 24;
      ctx.fillStyle = '#94a3b8';
      ctx.fillRect(mx - 4, my - 9, 8, 16);
      ctx.fillStyle = '#38bdf8';
      ctx.fillRect(mx - 1.5, my - 5, 3, 8);
    }
  }

  private bakeAllStructureTextures(): void {
    const structureIds = new Set<string>([
      'mana_conduit',
      'citadel',
      'arcane_spire',
      'sanctuary',
      'ruined_keep',
      'obelisk',
    ]);
    for (const key of Object.keys(STRUCTURES)) {
      structureIds.add(key.toLowerCase());
    }
    for (const structureId of structureIds) {
      this.createCanvasTexture(structureTextureKey(structureId), HEX_CANVAS_SIZE, HEX_CANVAS_SIZE, (ctx) => {
        this.drawStructureSprite(ctx, structureId);
      });
    }
  }

  private drawStructureSprite(ctx: CanvasRenderingContext2D, structureId: string): void {
    const cx = HEX_CANVAS_SIZE / 2;
    const cy = HEX_CANVAS_SIZE / 2 + 6;
    const low = structureId.toLowerCase();

    ctx.save();
    ctx.fillStyle = 'rgba(5, 8, 16, 0.55)';
    ctx.beginPath();
    ctx.ellipse(cx, cy + 18, 28, 11, 0, 0, Math.PI * 2);
    ctx.fill();

    if (low.includes('citadel') || low.includes('keep')) {
      ctx.fillStyle = '#334155';
      ctx.fillRect(cx - 22, cy - 8, 44, 26);
      ctx.fillStyle = '#475569';
      ctx.fillRect(cx - 26, cy - 22, 14, 40);
      ctx.fillRect(cx + 12, cy - 22, 14, 40);
      ctx.fillRect(cx - 9, cy - 32, 18, 50);
      ctx.fillStyle = '#d4af37';
      ctx.fillRect(cx - 10, cy - 34, 20, 4);
      ctx.fillStyle = '#38bdf8';
      ctx.beginPath();
      ctx.arc(cx, cy - 12, 4.5, 0, Math.PI * 2);
      ctx.fill();
    } else if (low.includes('conduit') || low.includes('obelisk')) {
      const g = ctx.createRadialGradient(cx, cy - 12, 2, cx, cy - 12, 24);
      g.addColorStop(0, 'rgba(56, 189, 248, 0.85)');
      g.addColorStop(1, 'rgba(56, 189, 248, 0)');
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(cx, cy - 12, 24, 0, Math.PI * 2);
      ctx.fill();

      ctx.fillStyle = '#1e293b';
      ctx.fillRect(cx - 14, cy + 8, 28, 10);
      ctx.fillStyle = '#38bdf8';
      ctx.beginPath();
      ctx.moveTo(cx, cy - 36);
      ctx.lineTo(cx + 11, cy - 10);
      ctx.lineTo(cx, cy + 12);
      ctx.lineTo(cx - 11, cy - 10);
      ctx.closePath();
      ctx.fill();
      ctx.strokeStyle = '#e0f2fe';
      ctx.lineWidth = 1.5;
      ctx.stroke();
    } else {
      ctx.fillStyle = '#3b4259';
      ctx.fillRect(cx - 16, cy - 6, 32, 24);
      ctx.beginPath();
      ctx.moveTo(cx - 20, cy - 6);
      ctx.lineTo(cx, cy - 32);
      ctx.lineTo(cx + 20, cy - 6);
      ctx.closePath();
      ctx.fillStyle = '#d4af37';
      ctx.fill();
      ctx.fillStyle = '#fbbf24';
      ctx.beginPath();
      ctx.arc(cx, cy + 4, 5, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
  }

  private bakeAllCreatureTextures(): void {
    for (const creature of CREATURE_LIST) {
      const rec = asRecord(creature);
      const id = readStr(rec, 'id', '');
      if (!id) continue;
      this.createCanvasTexture(unitTextureKey(id), UNIT_CANVAS_SIZE, UNIT_CANVAS_SIZE, (ctx) => {
        this.drawCreatureSprite(ctx, rec);
      });
    }
  }

  private drawCreatureSprite(ctx: CanvasRenderingContext2D, rec: Record<string, unknown>): void {
    const cx = UNIT_CANVAS_SIZE / 2;
    const cy = UNIT_CANVAS_SIZE / 2;
    const factionId = readStr(rec, 'factionId', 'ember_dominion');
    const movementType = readStr(rec, 'movementType', 'ground').toLowerCase();
    const attackType = readStr(rec, 'attackType', 'melee').toLowerCase();
    const isSovereign = readBool(rec, 'isSovereign', false);
    const tier = readNum(rec, 'tier', 1);
    const isEvolved = tier >= 2 || Boolean(rec.evolvesFromId);
    const palette = getFactionPalette(factionId);

    ctx.save();
    // Ground shadow
    ctx.fillStyle = 'rgba(4, 6, 12, 0.58)';
    ctx.beginPath();
    ctx.ellipse(cx, cy + 32, isSovereign ? 28 : 23, 9, 0, 0, Math.PI * 2);
    ctx.fill();

    // Faction pedestal aura
    const aura = ctx.createRadialGradient(cx, cy + 8, 6, cx, cy + 4, isSovereign ? 42 : 34);
    aura.addColorStop(0, `${palette.glow}55`);
    aura.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = aura;
    ctx.beginPath();
    ctx.arc(cx, cy + 4, isSovereign ? 42 : 34, 0, Math.PI * 2);
    ctx.fill();

    // Wings for flying units
    if (movementType === 'flying') {
      ctx.fillStyle = palette.secondary;
      ctx.strokeStyle = palette.glow;
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.moveTo(cx - 8, cy + 2);
      ctx.quadraticCurveTo(cx - 42, cy - 28, cx - 36, cy + 12);
      ctx.lineTo(cx - 10, cy + 14);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();

      ctx.beginPath();
      ctx.moveTo(cx + 8, cy + 2);
      ctx.quadraticCurveTo(cx + 42, cy - 28, cx + 36, cy + 12);
      ctx.lineTo(cx + 10, cy + 14);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    }

    // Aquatic fins/wave crest
    if (movementType === 'aquatic') {
      ctx.strokeStyle = '#38bdf8';
      ctx.lineWidth = 2.4;
      ctx.beginPath();
      ctx.arc(cx, cy + 26, 22, Math.PI * 0.15, Math.PI * 0.85);
      ctx.stroke();
    }

    // Cloak / torso silhouette
    const bodyGrad = ctx.createLinearGradient(cx, cy - 26, cx, cy + 30);
    bodyGrad.addColorStop(0, palette.glow);
    bodyGrad.addColorStop(0.45, palette.primary);
    bodyGrad.addColorStop(1, palette.secondary);
    ctx.fillStyle = bodyGrad;
    ctx.beginPath();
    ctx.moveTo(cx, cy - (isSovereign ? 26 : 18));
    ctx.lineTo(cx + (isEvolved || isSovereign ? 22 : 17), cy + 24);
    ctx.lineTo(cx - (isEvolved || isSovereign ? 22 : 17), cy + 24);
    ctx.closePath();
    ctx.fill();
    ctx.strokeStyle = '#0b0e17';
    ctx.lineWidth = 2;
    ctx.stroke();

    // Head / helm
    ctx.fillStyle = '#1e293b';
    ctx.beginPath();
    ctx.arc(cx, cy - 16, isSovereign ? 13 : 11, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = isSovereign || isEvolved ? '#d4af37' : palette.glow;
    ctx.lineWidth = 2;
    ctx.stroke();

    // Sovereign crown or evolved crest
    if (isSovereign) {
      ctx.fillStyle = '#fbbf24';
      ctx.beginPath();
      ctx.moveTo(cx - 12, cy - 25);
      ctx.lineTo(cx - 8, cy - 38);
      ctx.lineTo(cx - 3, cy - 29);
      ctx.lineTo(cx, cy - 41);
      ctx.lineTo(cx + 3, cy - 29);
      ctx.lineTo(cx + 8, cy - 38);
      ctx.lineTo(cx + 12, cy - 25);
      ctx.closePath();
      ctx.fill();
    } else if (isEvolved) {
      ctx.strokeStyle = '#fbbf24';
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      ctx.moveTo(cx - 9, cy - 24);
      ctx.lineTo(cx - 16, cy - 36);
      ctx.moveTo(cx + 9, cy - 24);
      ctx.lineTo(cx + 16, cy - 36);
      ctx.stroke();
    }

    // Glowing eyes
    ctx.fillStyle = '#f8fafc';
    ctx.beginPath();
    ctx.arc(cx - 4, cy - 16, 2, 0, Math.PI * 2);
    ctx.arc(cx + 4, cy - 16, 2, 0, Math.PI * 2);
    ctx.fill();

    // Weapon / arcane focus by attack type
    if (attackType === 'magic' || attackType === 'ranged') {
      ctx.strokeStyle = '#d4af37';
      ctx.lineWidth = 2.6;
      ctx.beginPath();
      ctx.moveTo(cx + 19, cy + 24);
      ctx.lineTo(cx + 22, cy - 22);
      ctx.stroke();
      ctx.fillStyle = palette.glow;
      ctx.beginPath();
      ctx.arc(cx + 22, cy - 26, 5.5, 0, Math.PI * 2);
      ctx.fill();
    } else {
      ctx.strokeStyle = '#e2e8f0';
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.moveTo(cx + 16, cy + 16);
      ctx.lineTo(cx + 29, cy - 14);
      ctx.stroke();
    }
    ctx.restore();
  }

  private bakeOverlayAndVfxTextures(): void {
    this.createCanvasTexture('hex-overlay-fill', HEX_CANVAS_SIZE, HEX_CANVAS_SIZE, (ctx) => {
      tracePointyHex(ctx, HEX_CANVAS_SIZE / 2, HEX_CANVAS_SIZE / 2, HEX_RADIUS - 3);
      ctx.fillStyle = '#ffffff';
      ctx.fill();
    });

    this.createCanvasTexture('hex-overlay-ring', HEX_CANVAS_SIZE, HEX_CANVAS_SIZE, (ctx) => {
      tracePointyHex(ctx, HEX_CANVAS_SIZE / 2, HEX_CANVAS_SIZE / 2, HEX_RADIUS - 4);
      ctx.strokeStyle = '#ffffff';
      ctx.lineWidth = 4;
      ctx.stroke();
    });

    this.createCanvasTexture('vfx-spark', 48, 48, (ctx) => {
      const g = ctx.createRadialGradient(24, 24, 2, 24, 24, 22);
      g.addColorStop(0, 'rgba(255,255,255,1)');
      g.addColorStop(0.45, 'rgba(255,255,255,0.65)');
      g.addColorStop(1, 'rgba(255,255,255,0)');
      ctx.fillStyle = g;
      ctx.fillRect(0, 0, 48, 48);
    });

    this.createCanvasTexture('vfx-ring', 96, 96, (ctx) => {
      ctx.strokeStyle = '#ffffff';
      ctx.lineWidth = 4;
      ctx.beginPath();
      ctx.arc(48, 48, 36, 0, Math.PI * 2);
      ctx.stroke();
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.arc(48, 48, 26, 0, Math.PI * 2);
      ctx.stroke();
    });

    this.createCanvasTexture('vfx-slash', 80, 80, (ctx) => {
      ctx.strokeStyle = '#ffffff';
      ctx.lineWidth = 7;
      ctx.lineCap = 'round';
      ctx.beginPath();
      ctx.arc(40, 44, 28, Math.PI * 1.12, Math.PI * 1.88);
      ctx.stroke();
    });

    this.createCanvasTexture('vfx-bolt', 48, 24, (ctx) => {
      const g = ctx.createRadialGradient(30, 12, 2, 24, 12, 22);
      g.addColorStop(0, '#ffffff');
      g.addColorStop(0.55, 'rgba(255,255,255,0.75)');
      g.addColorStop(1, 'rgba(255,255,255,0)');
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.ellipse(24, 12, 22, 9, 0, 0, Math.PI * 2);
      ctx.fill();
    });
  }
}

