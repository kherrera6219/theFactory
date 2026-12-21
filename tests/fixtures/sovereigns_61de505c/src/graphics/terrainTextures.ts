import type Phaser from 'phaser';
import { FACTION_LIST } from '../data/factions';
import { STRUCTURES, TERRAIN_LIST } from '../data/terrains';
import type { FactionId, StructureType, TerrainType } from '../types/content';

export type TextureTarget = Phaser.Scene | Phaser.Textures.TextureManager;
export type HexTextureOrientation = 'pointy' | 'flat';
export type HexOverlayKind =
  | 'move'
  | 'attack'
  | 'spell'
  | 'select'
  | 'hover'
  | 'path'
  | 'fog_shroud'
  | 'fog_explored';

export interface TerrainTextureOptions {
  hexRadius?: number;
  orientation?: HexTextureOrientation;
  forceRegenerate?: boolean;
}

interface BiomePalette {
  baseInner: string;
  baseOuter: string;
  rimLight: string;
  rimDark: string;
  accent: string;
  detail: string;
}

const DEFAULT_HEX_RADIUS = 52;
const HEX_PADDING = 10;

const FACTION_COLOR_FALLBACK: Record<string, { primary: string; glow: string; dark: string }> = {
  ember: { primary: '#e0532c', glow: '#ff9b42', dark: '#54190d' },
  verdant: { primary: '#2fa866', glow: '#7ef2a6', dark: '#103b25' },
  astral: { primary: '#4f86f7', glow: '#93c5fd', dark: '#172959' },
  umbral: { primary: '#9d4edd', glow: '#e0aaff', dark: '#2d1145' },
  neutral: { primary: '#94a3b8', glow: '#cbd5e1', dark: '#334155' },
};

export function getTerrainTextureKey(terrainId: TerrainType | string): string {
  return `terrain_${String(terrainId)}`;
}

export function getStructureTextureKey(
  structureType: StructureType | string,
  factionId: FactionId | 'neutral' = 'neutral',
): string {
  return `structure_${String(structureType)}_${String(factionId)}`;
}

export function getHexOverlayTextureKey(kind: HexOverlayKind): string {
  return `hex_overlay_${kind}`;
}

function resolveTextureManager(target: TextureTarget): Phaser.Textures.TextureManager {
  return 'textures' in target ? target.textures : target;
}

function hashString(input: string): number {
  let h = 2166136261;
  for (let i = 0; i < input.length; i += 1) {
    h ^= input.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

function createLocalRng(seedStr: string): () => number {
  let a = hashString(seedStr) || 1;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function getHexVertices(
  cx: number,
  cy: number,
  radius: number,
  orientation: HexTextureOrientation,
): Array<{ x: number; y: number }> {
  const offset = orientation === 'pointy' ? -Math.PI / 6 : 0;
  const pts: Array<{ x: number; y: number }> = [];
  for (let i = 0; i < 6; i += 1) {
    const angle = offset + (i * Math.PI) / 3;
    pts.push({ x: cx + Math.cos(angle) * radius, y: cy + Math.sin(angle) * radius });
  }
  return pts;
}

function traceHexPath(
  ctx: CanvasRenderingContext2D,
  cx: number,
  cy: number,
  radius: number,
  orientation: HexTextureOrientation,
): void {
  const pts = getHexVertices(cx, cy, radius, orientation);
  ctx.beginPath();
  ctx.moveTo(pts[0].x, pts[0].y);
  for (let i = 1; i < pts.length; i += 1) {
    ctx.lineTo(pts[i].x, pts[i].y);
  }
  ctx.closePath();
}

function resolveFactionColors(factionId: string): { primary: string; glow: string; dark: string } {
  const key = factionId.toLowerCase();
  if (key.includes('ember')) return FACTION_COLOR_FALLBACK.ember;
  if (key.includes('verdant')) return FACTION_COLOR_FALLBACK.verdant;
  if (key.includes('astral')) return FACTION_COLOR_FALLBACK.astral;
  if (key.includes('umbral')) return FACTION_COLOR_FALLBACK.umbral;
  return FACTION_COLOR_FALLBACK.neutral;
}

function resolveBiomePalette(terrainId: string): BiomePalette {
  const id = terrainId.toLowerCase();
  if (id.includes('forest')) {
    return { baseInner: '#214734', baseOuter: '#11291e', rimLight: '#3f7d58', rimDark: '#0a1811', accent: '#36754e', detail: '#65b57c' };
  }
  if (id.includes('mount')) {
    return { baseInner: '#4c566a', baseOuter: '#272e3b', rimLight: '#8b9bb4', rimDark: '#161b24', accent: '#6d7b94', detail: '#e2e8f0' };
  }
  if (id.includes('desert')) {
    return { baseInner: '#b08346', baseOuter: '#6e4c23', rimLight: '#e0b872', rimDark: '#3f2a12', accent: '#cfa059', detail: '#f0d49c' };
  }
  if (id.includes('swamp')) {
    return { baseInner: '#2d453d', baseOuter: '#182422', rimLight: '#4e7564', rimDark: '#0d1413', accent: '#458a6d', detail: '#7ef2a6' };
  }
  if (id.includes('water')) {
    return { baseInner: '#1b4f7a', baseOuter: '#0d2642', rimLight: '#38bdf8', rimDark: '#071629', accent: '#2c7fb8', detail: '#93e1ff' };
  }
  if (id.includes('lava')) {
    return { baseInner: '#471c19', baseOuter: '#1c0c0d', rimLight: '#ff6b2b', rimDark: '#120607', accent: '#ff5100', detail: '#ffd166' };
  }
  if (id.includes('road')) {
    return { baseInner: '#5d5a54', baseOuter: '#353431', rimLight: '#a69d8b', rimDark: '#1e1d1b', accent: '#7c7568', detail: '#d4af37' };
  }
  if (id.includes('ruin')) {
    return { baseInner: '#2d2b45', baseOuter: '#171629', rimLight: '#818cf8', rimDark: '#0c0b17', accent: '#6366f1', detail: '#38bdf8' };
  }
  return { baseInner: '#36613b', baseOuter: '#1d3a24', rimLight: '#69a66b', rimDark: '#102114', accent: '#4f8551', detail: '#99cf82' };
}

function drawBiomeDetails(
  ctx: CanvasRenderingContext2D,
  terrainId: string,
  cx: number,
  cy: number,
  r: number,
  palette: BiomePalette,
  rng: () => number,
): void {
  const id = terrainId.toLowerCase();

  // Subtle procedural organic grain
  for (let i = 0; i < 42; i += 1) {
    const a = rng() * Math.PI * 2;
    const d = Math.sqrt(rng()) * r * 0.85;
    const x = cx + Math.cos(a) * d;
    const y = cy + Math.sin(a) * d;
    ctx.fillStyle = i % 2 === 0 ? 'rgba(255,255,255,0.04)' : 'rgba(0,0,0,0.09)';
    ctx.beginPath();
    ctx.arc(x, y, 1 + rng() * 2.2, 0, Math.PI * 2);
    ctx.fill();
  }

  if (id.includes('forest')) {
    const trees = [
      { x: -0.34, y: -0.22, s: 0.25 },
      { x: 0.28, y: -0.26, s: 0.24 },
      { x: -0.05, y: 0.04, s: 0.29 },
      { x: -0.36, y: 0.24, s: 0.22 },
      { x: 0.34, y: 0.2, s: 0.24 },
      { x: 0.04, y: -0.38, s: 0.2 },
    ];
    for (const t of trees) {
      const tx = cx + t.x * r;
      const ty = cy + t.y * r;
      const tr = t.s * r;
      ctx.fillStyle = 'rgba(5, 12, 8, 0.45)';
      ctx.beginPath();
      ctx.ellipse(tx + 3, ty + 5, tr * 1.05, tr * 0.85, 0, 0, Math.PI * 2);
      ctx.fill();
      const grad = ctx.createRadialGradient(tx - tr * 0.3, ty - tr * 0.35, tr * 0.1, tx, ty, tr);
      grad.addColorStop(0, palette.detail);
      grad.addColorStop(0.55, palette.accent);
      grad.addColorStop(1, '#12291c');
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(tx, ty, tr, 0, Math.PI * 2);
      ctx.fill();
    }
    return;
  }

  if (id.includes('mount')) {
    const peaks = [
      { x: cx - r * 0.26, y: cy + r * 0.22, w: r * 0.44, h: r * 0.62 },
      { x: cx + r * 0.24, y: cy + r * 0.26, w: r * 0.42, h: r * 0.56 },
      { x: cx, y: cy + r * 0.12, w: r * 0.54, h: r * 0.78 },
    ];
    for (const p of peaks) {
      // Left lit slope
      ctx.fillStyle = '#6f7e99';
      ctx.beginPath();
      ctx.moveTo(p.x, p.y - p.h);
      ctx.lineTo(p.x - p.w * 0.55, p.y);
      ctx.lineTo(p.x + p.w * 0.05, p.y + 3);
      ctx.closePath();
      ctx.fill();
      // Right shaded slope
      ctx.fillStyle = '#252d3d';
      ctx.beginPath();
      ctx.moveTo(p.x, p.y - p.h);
      ctx.lineTo(p.x + p.w * 0.05, p.y + 3);
      ctx.lineTo(p.x + p.w * 0.55, p.y);
      ctx.closePath();
      ctx.fill();
      // Snow cap
      ctx.fillStyle = palette.detail;
      ctx.beginPath();
      ctx.moveTo(p.x, p.y - p.h);
      ctx.lineTo(p.x - p.w * 0.19, p.y - p.h * 0.63);
      ctx.lineTo(p.x + p.w * 0.02, p.y - p.h * 0.7);
      ctx.lineTo(p.x + p.w * 0.18, p.y - p.h * 0.62);
      ctx.closePath();
      ctx.fill();
    }
    return;
  }

  if (id.includes('desert')) {
    for (let i = -2; i <= 2; i += 1) {
      const y = cy + i * r * 0.24;
      ctx.strokeStyle = i % 2 === 0 ? 'rgba(240, 212, 156, 0.36)' : 'rgba(63, 42, 18, 0.32)';
      ctx.lineWidth = 3.2;
      ctx.beginPath();
      ctx.moveTo(cx - r * 0.8, y + 4);
      ctx.bezierCurveTo(cx - r * 0.25, y - 9, cx + r * 0.25, y + 11, cx + r * 0.8, y - 3);
      ctx.stroke();
    }
    for (let i = 0; i < 4; i += 1) {
      const rx = cx + (rng() - 0.5) * r * 0.9;
      const ry = cy + (rng() - 0.5) * r * 0.7;
      ctx.fillStyle = '#5c4022';
      ctx.beginPath();
      ctx.ellipse(rx, ry, 5 + rng() * 3, 3 + rng() * 2, rng(), 0, Math.PI * 2);
      ctx.fill();
    }
    return;
  }

  if (id.includes('swamp')) {
    for (let i = 0; i < 4; i += 1) {
      const px = cx + (rng() - 0.5) * r * 0.8;
      const py = cy + (rng() - 0.5) * r * 0.75;
      const pr = r * (0.16 + rng() * 0.14);
      const grad = ctx.createRadialGradient(px, py, 1, px, py, pr);
      grad.addColorStop(0, 'rgba(126, 242, 166, 0.32)');
      grad.addColorStop(0.6, 'rgba(30, 62, 52, 0.7)');
      grad.addColorStop(1, 'rgba(13, 20, 19, 0.1)');
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.ellipse(px, py, pr * 1.2, pr * 0.8, rng() * Math.PI, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.strokeStyle = 'rgba(162, 245, 190, 0.35)';
    ctx.lineWidth = 1.2;
    for (let i = 0; i < 5; i += 1) {
      const bx = cx + (rng() - 0.5) * r * 0.7;
      const by = cy + (rng() - 0.5) * r * 0.6;
      ctx.beginPath();
      ctx.arc(bx, by, 2.5 + rng() * 3.5, 0, Math.PI * 2);
      ctx.stroke();
    }
    return;
  }

  if (id.includes('water')) {
    for (let i = -2; i <= 2; i += 1) {
      const y = cy + i * r * 0.22;
      ctx.strokeStyle = i % 2 === 0 ? 'rgba(147, 225, 255, 0.28)' : 'rgba(56, 189, 248, 0.22)';
      ctx.lineWidth = 1.8;
      ctx.beginPath();
      ctx.moveTo(cx - r * 0.65, y);
      ctx.quadraticCurveTo(cx - r * 0.2, y - 5, cx, y);
      ctx.quadraticCurveTo(cx + r * 0.2, y + 5, cx + r * 0.65, y);
      ctx.stroke();
    }
    const caustic = ctx.createRadialGradient(cx - r * 0.15, cy - r * 0.15, 2, cx, cy, r * 0.7);
    caustic.addColorStop(0, 'rgba(147, 225, 255, 0.24)');
    caustic.addColorStop(1, 'rgba(147, 225, 255, 0)');
    ctx.fillStyle = caustic;
    ctx.fillRect(cx - r, cy - r, r * 2, r * 2);
    return;
  }

  if (id.includes('lava')) {
    const veins = [
      [[-0.6, -0.3], [-0.15, -0.05], [0.22, 0.12], [0.65, 0.32]],
      [[-0.5, 0.38], [-0.08, 0.08], [0.18, -0.22], [0.55, -0.42]],
      [[-0.12, -0.62], [0.02, -0.1], [-0.1, 0.48]],
    ];
    ctx.lineCap = 'round';
    for (const pts of veins) {
      ctx.strokeStyle = 'rgba(255, 81, 0, 0.45)';
      ctx.lineWidth = 7;
      ctx.beginPath();
      pts.forEach(([px, py], idx) => {
        if (idx === 0) ctx.moveTo(cx + px * r, cy + py * r);
        else ctx.lineTo(cx + px * r, cy + py * r);
      });
      ctx.stroke();
      ctx.strokeStyle = '#ffd166';
      ctx.lineWidth = 2.2;
      ctx.stroke();
    }
    return;
  }

  if (id.includes('road')) {
    ctx.fillStyle = 'rgba(30, 29, 27, 0.42)';
    ctx.fillRect(cx - r * 0.34, cy - r, r * 0.68, r * 2);
    for (let row = -4; row <= 4; row += 1) {
      for (let col = -2; col <= 2; col += 1) {
        const sx = cx + col * 11 + (row % 2 === 0 ? 3 : -2);
        const sy = cy + row * 10;
        ctx.fillStyle = (row + col) % 2 === 0 ? '#787166' : '#635d54';
        ctx.strokeStyle = '#24221f';
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.roundRect(sx - 4.5, sy - 3.5, 9, 7, 2);
        ctx.fill();
        ctx.stroke();
      }
    }
    return;
  }

  if (id.includes('ruin')) {
    // Arcane runic circle
    const glow = ctx.createRadialGradient(cx, cy, 2, cx, cy, r * 0.62);
    glow.addColorStop(0, 'rgba(56, 189, 248, 0.42)');
    glow.addColorStop(0.55, 'rgba(99, 102, 241, 0.22)');
    glow.addColorStop(1, 'rgba(99, 102, 241, 0)');
    ctx.fillStyle = glow;
    ctx.beginPath();
    ctx.arc(cx, cy, r * 0.62, 0, Math.PI * 2);
    ctx.fill();

    ctx.strokeStyle = 'rgba(129, 140, 248, 0.78)';
    ctx.lineWidth = 1.6;
    ctx.beginPath();
    ctx.arc(cx, cy, r * 0.44, 0, Math.PI * 2);
    ctx.stroke();
    ctx.beginPath();
    ctx.arc(cx, cy, r * 0.28, 0, Math.PI * 2);
    ctx.stroke();

    // Ruined monolith pillars
    for (let i = 0; i < 4; i += 1) {
      const ang = (i * Math.PI) / 2 + Math.PI / 4;
      const px = cx + Math.cos(ang) * r * 0.52;
      const py = cy + Math.sin(ang) * r * 0.52;
      ctx.fillStyle = '#474566';
      ctx.strokeStyle = '#141322';
      ctx.lineWidth = 1.2;
      ctx.fillRect(px - 4, py - 7, 8, 12);
      ctx.strokeRect(px - 4, py - 7, 8, 12);
    }
    return;
  }

  // Default Grassland tufts & wildflowers
  ctx.strokeStyle = 'rgba(153, 207, 130, 0.45)';
  ctx.lineWidth = 1.3;
  for (let i = 0; i < 14; i += 1) {
    const a = rng() * Math.PI * 2;
    const d = Math.sqrt(rng()) * r * 0.72;
    const gx = cx + Math.cos(a) * d;
    const gy = cy + Math.sin(a) * d;
    ctx.beginPath();
    ctx.moveTo(gx, gy);
    ctx.lineTo(gx - 2.5, gy - 5);
    ctx.moveTo(gx, gy);
    ctx.lineTo(gx + 2, gy - 6);
    ctx.stroke();
  }
}

function bakeTerrainCanvas(
  terrainId: string,
  radius: number,
  orientation: HexTextureOrientation,
): HTMLCanvasElement {
  const hexW = orientation === 'pointy' ? Math.sqrt(3) * radius : 2 * radius;
  const hexH = orientation === 'pointy' ? 2 * radius : Math.sqrt(3) * radius;
  const w = Math.ceil(hexW + HEX_PADDING * 2);
  const h = Math.ceil(hexH + HEX_PADDING * 2);
  const cx = w / 2;
  const cy = h / 2;

  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');
  if (!ctx) return canvas;

  const palette = resolveBiomePalette(terrainId);
  const rng = createLocalRng(`terrain_${terrainId}`);

  ctx.save();
  traceHexPath(ctx, cx, cy, radius, orientation);
  ctx.clip();

  const bg = ctx.createRadialGradient(cx - radius * 0.22, cy - radius * 0.28, radius * 0.12, cx, cy, radius * 1.05);
  bg.addColorStop(0, palette.baseInner);
  bg.addColorStop(1, palette.baseOuter);
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, w, h);

  drawBiomeDetails(ctx, terrainId, cx, cy, radius, palette, rng);

  // Inner bevel shadow & top-left rim light
  traceHexPath(ctx, cx, cy, radius - 1.5, orientation);
  ctx.strokeStyle = 'rgba(0, 0, 0, 0.42)';
  ctx.lineWidth = 3;
  ctx.stroke();

  traceHexPath(ctx, cx, cy - 0.8, radius - 2.8, orientation);
  ctx.strokeStyle = palette.rimLight;
  ctx.globalAlpha = 0.28;
  ctx.lineWidth = 1.4;
  ctx.stroke();
  ctx.restore();

  // Crisp dark obsidian outer edge
  traceHexPath(ctx, cx, cy, radius, orientation);
  ctx.strokeStyle = palette.rimDark;
  ctx.lineWidth = 1.6;
  ctx.stroke();

  return canvas;
}

function bakeStructureCanvas(structureType: string, factionId: string, size: number): HTMLCanvasElement {
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');
  if (!ctx) return canvas;

  const cx = size / 2;
  const cy = size / 2 + 4;
  const colors = resolveFactionColors(factionId);
  const kind = structureType.toLowerCase();

  // Ambient magical aura
  const aura = ctx.createRadialGradient(cx, cy - 6, 4, cx, cy, size * 0.42);
  aura.addColorStop(0, `${colors.glow}66`);
  aura.addColorStop(0.65, `${colors.primary}22`);
  aura.addColorStop(1, 'rgba(0,0,0,0)');
  ctx.fillStyle = aura;
  ctx.beginPath();
  ctx.arc(cx, cy, size * 0.42, 0, Math.PI * 2);
  ctx.fill();

  // Stone plinth
  ctx.fillStyle = '#242b3d';
  ctx.strokeStyle = '#d4af37';
  ctx.lineWidth = 1.4;
  ctx.beginPath();
  ctx.ellipse(cx, cy + 12, size * 0.28, size * 0.14, 0, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();

  if (kind.includes('citadel') || kind.includes('keep') || kind.includes('fort')) {
    // Twin turrets & central keep
    ctx.fillStyle = '#333d54';
    ctx.strokeStyle = '#111622';
    ctx.lineWidth = 1.5;
    ctx.fillRect(cx - 20, cy - 12, 12, 24);
    ctx.strokeRect(cx - 20, cy - 12, 12, 24);
    ctx.fillRect(cx + 8, cy - 12, 12, 24);
    ctx.strokeRect(cx + 8, cy - 12, 12, 24);
    ctx.fillStyle = '#424e6b';
    ctx.fillRect(cx - 11, cy - 22, 22, 34);
    ctx.strokeRect(cx - 11, cy - 22, 22, 34);
    // Roof spire
    ctx.fillStyle = colors.primary;
    ctx.beginPath();
    ctx.moveTo(cx, cy - 36);
    ctx.lineTo(cx - 12, cy - 21);
    ctx.lineTo(cx + 12, cy - 21);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    // Glowing citadel gate
    ctx.fillStyle = colors.glow;
    ctx.beginPath();
    ctx.arc(cx, cy + 5, 5, Math.PI, 0);
    ctx.lineTo(cx + 5, cy + 12);
    ctx.lineTo(cx - 5, cy + 12);
    ctx.closePath();
    ctx.fill();
  } else {
    // Mana Conduit / Arcane Spire crystal obelisk
    ctx.fillStyle = colors.dark;
    ctx.beginPath();
    ctx.moveTo(cx, cy - 34);
    ctx.lineTo(cx + 13, cy - 4);
    ctx.lineTo(cx, cy + 14);
    ctx.lineTo(cx - 13, cy - 4);
    ctx.closePath();
    ctx.fill();

    const crystalGrad = ctx.createLinearGradient(cx - 10, cy - 32, cx + 10, cy + 10);
    crystalGrad.addColorStop(0, '#ffffff');
    crystalGrad.addColorStop(0.35, colors.glow);
    crystalGrad.addColorStop(1, colors.primary);
    ctx.fillStyle = crystalGrad;
    ctx.beginPath();
    ctx.moveTo(cx, cy - 31);
    ctx.lineTo(cx + 9, cy - 4);
    ctx.lineTo(cx, cy + 10);
    ctx.lineTo(cx - 9, cy - 4);
    ctx.closePath();
    ctx.fill();

    // Floating gilded orbit ring
    ctx.strokeStyle = '#d4af37';
    ctx.lineWidth = 1.6;
    ctx.beginPath();
    ctx.ellipse(cx, cy - 6, 17, 6, -0.25, 0, Math.PI * 2);
    ctx.stroke();
  }

  return canvas;
}

function bakeOverlayCanvas(
  kind: HexOverlayKind,
  radius: number,
  orientation: HexTextureOrientation,
): HTMLCanvasElement {
  const hexW = orientation === 'pointy' ? Math.sqrt(3) * radius : 2 * radius;
  const hexH = orientation === 'pointy' ? 2 * radius : Math.sqrt(3) * radius;
  const w = Math.ceil(hexW + HEX_PADDING * 2);
  const h = Math.ceil(hexH + HEX_PADDING * 2);
  const cx = w / 2;
  const cy = h / 2;

  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');
  if (!ctx) return canvas;

  const styles: Record<HexOverlayKind, { fill: string; stroke: string; lineWidth: number }> = {
    move: { fill: 'rgba(56, 189, 248, 0.22)', stroke: '#38bdf8', lineWidth: 2.6 },
    attack: { fill: 'rgba(239, 68, 68, 0.26)', stroke: '#f87171', lineWidth: 3.0 },
    spell: { fill: 'rgba(168, 85, 247, 0.28)', stroke: '#c084fc', lineWidth: 2.8 },
    select: { fill: 'rgba(212, 175, 55, 0.20)', stroke: '#fbbf24', lineWidth: 3.4 },
    hover: { fill: 'rgba(244, 246, 251, 0.12)', stroke: 'rgba(244, 246, 251, 0.65)', lineWidth: 2.0 },
    path: { fill: 'rgba(56, 189, 248, 0.34)', stroke: '#e0f2fe', lineWidth: 2.2 },
    fog_shroud: { fill: 'rgba(7, 10, 18, 0.92)', stroke: 'rgba(15, 23, 42, 0.95)', lineWidth: 1.5 },
    fog_explored: { fill: 'rgba(11, 14, 23, 0.56)', stroke: 'rgba(15, 23, 42, 0.35)', lineWidth: 1.0 },
  };

  const s = styles[kind];
  traceHexPath(ctx, cx, cy, radius - 1.5, orientation);
  ctx.fillStyle = s.fill;
  ctx.fill();
  ctx.strokeStyle = s.stroke;
  ctx.lineWidth = s.lineWidth;
  ctx.stroke();

  return canvas;
}

function registerCanvas(
  textures: Phaser.Textures.TextureManager,
  key: string,
  canvas: HTMLCanvasElement,
  forceRegenerate: boolean,
): void {
  if (textures.exists(key)) {
    if (!forceRegenerate) return;
    textures.remove(key);
  }
  textures.addCanvas(key, canvas);
}

export function registerTerrainTextures(
  target: TextureTarget,
  options: TerrainTextureOptions = {},
): string[] {
  if (typeof document === 'undefined') return [];
  const textures = resolveTextureManager(target);
  const radius = options.hexRadius ?? DEFAULT_HEX_RADIUS;
  const orientation = options.orientation ?? 'pointy';
  const force = options.forceRegenerate ?? false;
  const created: string[] = [];

  for (const terrain of TERRAIN_LIST) {
    const key = getTerrainTextureKey(terrain.id);
    if (force || !textures.exists(key)) {
      registerCanvas(textures, key, bakeTerrainCanvas(String(terrain.id), radius, orientation), force);
    }
    created.push(key);
  }

  const structureDefs = Object.values(STRUCTURES);
  const factionOwners: Array<FactionId | 'neutral'> = [
    'neutral',
    ...FACTION_LIST.map((f) => f.id),
  ];
  const structSize = Math.round(radius * 1.75);
  for (const struct of structureDefs) {
    const sType = (struct as unknown as { type?: string; id?: string }).type
      ?? (struct as unknown as { id?: string }).id
      ?? 'conduit';
    for (const owner of factionOwners) {
      const key = getStructureTextureKey(sType, owner);
      if (force || !textures.exists(key)) {
        registerCanvas(textures, key, bakeStructureCanvas(sType, String(owner), structSize), force);
      }
      created.push(key);
    }
  }

  const overlays: HexOverlayKind[] = [
    'move',
    'attack',
    'spell',
    'select',
    'hover',
    'path',
    'fog_shroud',
    'fog_explored',
  ];
  for (const kind of overlays) {
    const key = getHexOverlayTextureKey(kind);
    if (force || !textures.exists(key)) {
      registerCanvas(textures, key, bakeOverlayCanvas(kind, radius, orientation), force);
    }
    created.push(key);
  }

  return created;
}

