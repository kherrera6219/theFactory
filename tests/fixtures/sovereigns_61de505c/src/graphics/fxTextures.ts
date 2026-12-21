import type Phaser from 'phaser';
import { FACTION_LIST } from '../data/factions';
import type { FactionId } from '../types/content';
import type { TextureTarget } from './terrainTextures';

export interface FxTextureOptions {
  forceRegenerate?: boolean;
}

export const FX_PARTICLE_KEYS = {
  spark: 'fx_spark',
  ember: 'fx_ember',
  glowOrb: 'fx_glow_orb',
  runeMote: 'fx_rune_mote',
  smokeWisp: 'fx_smoke_wisp',
  leafPetal: 'fx_leaf_petal',
  starFlare: 'fx_star_flare',
  shard: 'fx_shard',
} as const;

export const FX_COMBAT_KEYS = {
  slashMelee: 'fx_slash_melee',
  slashCrit: 'fx_slash_crit',
  impactRing: 'fx_impact_ring',
  shieldWard: 'fx_shield_ward',
  healCross: 'fx_heal_cross',
  deathVortex: 'fx_death_vortex',
  evolveMandala: 'fx_evolve_mandala',
  captureBeam: 'fx_capture_beam',
} as const;

const ELEMENT_STYLES: Record<string, { core: string; mid: string; outer: string }> = {
  fire: { core: '#fff7ed', mid: '#fb923c', outer: '#dc2626' },
  ember: { core: '#fff7ed', mid: '#fb923c', outer: '#dc2626' },
  nature: { core: '#ecfdf5', mid: '#4ade80', outer: '#15803d' },
  verdant: { core: '#ecfdf5', mid: '#4ade80', outer: '#15803d' },
  arcane: { core: '#eff6ff', mid: '#38bdf8', outer: '#4f46e5' },
  astral: { core: '#eff6ff', mid: '#38bdf8', outer: '#4f46e5' },
  shadow: { core: '#faf5ff', mid: '#c084fc', outer: '#6b21a8' },
  umbral: { core: '#faf5ff', mid: '#c084fc', outer: '#6b21a8' },
  water: { core: '#f0f9ff', mid: '#38bdf8', outer: '#0369a1' },
  physical: { core: '#f8fafc', mid: '#cbd5e1', outer: '#64748b' },
};

const STATUS_BADGES: Array<{ id: string; bg: string; fg: string; symbol: string }> = [
  { id: 'burn', bg: '#7c2d12', fg: '#fb923c', symbol: 'flame' },
  { id: 'poison', bg: '#14532d', fg: '#4ade80', symbol: 'drop' },
  { id: 'freeze', bg: '#0c4a6e', fg: '#7dd3fc', symbol: 'crystal' },
  { id: 'stun', bg: '#713f12', fg: '#fde047', symbol: 'star' },
  { id: 'shield', bg: '#1e3a8a', fg: '#93c5fd', symbol: 'shield' },
  { id: 'haste', bg: '#164e63', fg: '#67e8f9', symbol: 'chevron' },
  { id: 'weaken', bg: '#4c1d95', fg: '#d8b4fe', symbol: 'down' },
  { id: 'regen', bg: '#064e3b', fg: '#6ee7b7', symbol: 'plus' },
  { id: 'curse', bg: '#3b0764', fg: '#e879f9', symbol: 'eye' },
  { id: 'rooted', bg: '#3f2e18', fg: '#a3e635', symbol: 'ring' },
];

export function getElementProjectileKey(element: string): string {
  return `fx_proj_${element.toLowerCase()}`;
}

export function getElementBurstKey(element: string): string {
  return `fx_burst_${element.toLowerCase()}`;
}

export function getSummonCircleKey(factionId: FactionId | string): string {
  return `fx_summon_circle_${String(factionId)}`;
}

export function getStatusIconKey(status: string): string {
  return `fx_status_${status.toLowerCase()}`;
}

function resolveTextureManager(target: TextureTarget): Phaser.Textures.TextureManager {
  return 'textures' in target ? target.textures : target;
}

function createCanvas(w: number, h: number): [HTMLCanvasElement, CanvasRenderingContext2D | null] {
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  return [canvas, canvas.getContext('2d')];
}

function registerCanvas(
  textures: Phaser.Textures.TextureManager,
  key: string,
  canvas: HTMLCanvasElement,
  force: boolean,
): void {
  if (textures.exists(key)) {
    if (!force) return;
    textures.remove(key);
  }
  textures.addCanvas(key, canvas);
}

function bakeParticle(kind: keyof typeof FX_PARTICLE_KEYS): HTMLCanvasElement {
  const [canvas, ctx] = createCanvas(32, 32);
  if (!ctx) return canvas;
  const cx = 16;
  const cy = 16;

  if (kind === 'glowOrb' || kind === 'ember' || kind === 'smokeWisp') {
    const g = ctx.createRadialGradient(cx, cy, 1, cx, cy, 15);
    if (kind === 'ember') {
      g.addColorStop(0, '#fffbeb');
      g.addColorStop(0.4, '#fb923c');
      g.addColorStop(1, 'rgba(220,38,38,0)');
    } else if (kind === 'smokeWisp') {
      g.addColorStop(0, 'rgba(203,213,225,0.45)');
      g.addColorStop(1, 'rgba(15,23,42,0)');
    } else {
      g.addColorStop(0, '#ffffff');
      g.addColorStop(0.45, 'rgba(56,189,248,0.75)');
      g.addColorStop(1, 'rgba(56,189,248,0)');
    }
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(cx, cy, 15, 0, Math.PI * 2);
    ctx.fill();
    return canvas;
  }

  if (kind === 'starFlare' || kind === 'spark') {
    ctx.fillStyle = '#ffffff';
    ctx.beginPath();
    for (let i = 0; i < 8; i += 1) {
      const r = i % 2 === 0 ? 14 : 3.5;
      const a = (i * Math.PI) / 4;
      const x = cx + Math.cos(a) * r;
      const y = cy + Math.sin(a) * r;
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.closePath();
    ctx.fill();
    return canvas;
  }

  if (kind === 'leafPetal') {
    ctx.fillStyle = '#4ade80';
    ctx.beginPath();
    ctx.ellipse(cx, cy, 10, 5, -0.5, 0, Math.PI * 2);
    ctx.fill();
    return canvas;
  }

  // runeMote or shard
  ctx.fillStyle = kind === 'shard' ? '#93c5fd' : '#fbbf24';
  ctx.beginPath();
  ctx.moveTo(cx, 3);
  ctx.lineTo(cx + 8, cy);
  ctx.lineTo(cx, 29);
  ctx.lineTo(cx - 8, cy);
  ctx.closePath();
  ctx.fill();
  return canvas;
}

function bakeCombatFx(kind: keyof typeof FX_COMBAT_KEYS): HTMLCanvasElement {
  const size = kind === 'evolveMandala' ? 144 : kind === 'captureBeam' ? 96 : 96;
  const [canvas, ctx] = createCanvas(size, size);
  if (!ctx) return canvas;
  const cx = size / 2;
  const cy = size / 2;

  if (kind === 'slashMelee' || kind === 'slashCrit') {
    const isCrit = kind === 'slashCrit';
    ctx.strokeStyle = isCrit ? '#fbbf24' : '#f8fafc';
    ctx.lineWidth = isCrit ? 9 : 6;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.arc(cx - 10, cy + 10, 36, -Math.PI * 0.72, Math.PI * 0.12);
    ctx.stroke();
    ctx.strokeStyle = isCrit ? '#ef4444' : '#38bdf8';
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.arc(cx - 6, cy + 14, 30, -Math.PI * 0.68, Math.PI * 0.08);
    ctx.stroke();
    return canvas;
  }

  if (kind === 'impactRing' || kind === 'deathVortex') {
    const g = ctx.createRadialGradient(cx, cy, 12, cx, cy, 42);
    g.addColorStop(0, kind === 'deathVortex' ? 'rgba(168,85,247,0.7)' : 'rgba(255,255,255,0)');
    g.addColorStop(0.7, kind === 'deathVortex' ? 'rgba(88,28,135,0.5)' : 'rgba(251,191,36,0.75)');
    g.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(cx, cy, 42, 0, Math.PI * 2);
    ctx.fill();
    return canvas;
  }

  if (kind === 'shieldWard') {
    ctx.strokeStyle = '#38bdf8';
    ctx.fillStyle = 'rgba(56, 189, 248, 0.22)';
    ctx.lineWidth = 3.2;
    ctx.beginPath();
    ctx.arc(cx, cy, 34, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    return canvas;
  }

  if (kind === 'healCross') {
    ctx.fillStyle = '#4ade80';
    ctx.fillRect(cx - 8, cy - 26, 16, 52);
    ctx.fillRect(cx - 26, cy - 8, 52, 16);
    return canvas;
  }

  if (kind === 'captureBeam') {
    const g = ctx.createLinearGradient(cx - 20, 0, cx + 20, 0);
    g.addColorStop(0, 'rgba(56,189,248,0)');
    g.addColorStop(0.5, 'rgba(186,230,253,0.85)');
    g.addColorStop(1, 'rgba(56,189,248,0)');
    ctx.fillStyle = g;
    ctx.fillRect(cx - 20, 4, 40, size - 8);
    return canvas;
  }

  // evolveMandala
  ctx.strokeStyle = '#fbbf24';
  ctx.lineWidth = 2.4;
  ctx.beginPath();
  ctx.arc(cx, cy, 60, 0, Math.PI * 2);
  ctx.stroke();
  ctx.strokeStyle = '#38bdf8';
  ctx.lineWidth = 1.6;
  ctx.beginPath();
  ctx.arc(cx, cy, 44, 0, Math.PI * 2);
  ctx.stroke();
  for (let i = 0; i < 6; i += 1) {
    const a1 = (i * Math.PI) / 3;
    const a2 = ((i + 2) * Math.PI) / 3;
    ctx.beginPath();
    ctx.moveTo(cx + Math.cos(a1) * 58, cy + Math.sin(a1) * 58);
    ctx.lineTo(cx + Math.cos(a2) * 58, cy + Math.sin(a2) * 58);
    ctx.stroke();
  }
  return canvas;
}

function bakeElementFx(element: string, isBurst: boolean): HTMLCanvasElement {
  const size = isBurst ? 96 : 40;
  const [canvas, ctx] = createCanvas(size, size);
  if (!ctx) return canvas;
  const cx = size / 2;
  const cy = size / 2;
  const s = ELEMENT_STYLES[element] ?? ELEMENT_STYLES.arcane;

  const g = ctx.createRadialGradient(cx, cy, 2, cx, cy, size * 0.46);
  g.addColorStop(0, s.core);
  g.addColorStop(0.45, s.mid);
  g.addColorStop(0.85, s.outer);
  g.addColorStop(1, 'rgba(0,0,0,0)');
  ctx.fillStyle = g;
  ctx.beginPath();
  ctx.arc(cx, cy, size * 0.46, 0, Math.PI * 2);
  ctx.fill();
  return canvas;
}

function bakeSummonCircle(factionId: string): HTMLCanvasElement {
  const size = 128;
  const [canvas, ctx] = createCanvas(size, size);
  if (!ctx) return canvas;
  const cx = size / 2;
  const cy = size / 2;
  const key = factionId.toLowerCase();
  const style = key.includes('ember')
    ? ELEMENT_STYLES.ember
    : key.includes('verdant')
      ? ELEMENT_STYLES.verdant
      : key.includes('umbral')
        ? ELEMENT_STYLES.umbral
        : ELEMENT_STYLES.astral;

  const glow = ctx.createRadialGradient(cx, cy, 8, cx, cy, 58);
  glow.addColorStop(0, `${style.mid}44`);
  glow.addColorStop(1, 'rgba(0,0,0,0)');
  ctx.fillStyle = glow;
  ctx.beginPath();
  ctx.arc(cx, cy, 58, 0, Math.PI * 2);
  ctx.fill();

  ctx.strokeStyle = style.mid;
  ctx.lineWidth = 2.4;
  ctx.beginPath();
  ctx.arc(cx, cy, 52, 0, Math.PI * 2);
  ctx.stroke();
  ctx.beginPath();
  ctx.arc(cx, cy, 38, 0, Math.PI * 2);
  ctx.stroke();

  ctx.strokeStyle = style.core;
  ctx.lineWidth = 1.4;
  for (let i = 0; i < 6; i += 1) {
    const a = (i * Math.PI) / 3;
    const x = cx + Math.cos(a) * 45;
    const y = cy + Math.sin(a) * 45;
    ctx.beginPath();
    ctx.arc(x, y, 4, 0, Math.PI * 2);
    ctx.stroke();
  }
  return canvas;
}

function bakeStatusIcon(badge: (typeof STATUS_BADGES)[number]): HTMLCanvasElement {
  const [canvas, ctx] = createCanvas(32, 32);
  if (!ctx) return canvas;
  const cx = 16;
  const cy = 16;

  ctx.fillStyle = badge.bg;
  ctx.strokeStyle = '#d4af37';
  ctx.lineWidth = 1.8;
  ctx.beginPath();
  ctx.arc(cx, cy, 13, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();

  ctx.fillStyle = badge.fg;
  ctx.strokeStyle = badge.fg;
  ctx.lineWidth = 2;
  if (badge.symbol === 'plus') {
    ctx.fillRect(cx - 2.5, cy - 7, 5, 14);
    ctx.fillRect(cx - 7, cy - 2.5, 14, 5);
  } else if (badge.symbol === 'ring') {
    ctx.beginPath();
    ctx.arc(cx, cy, 6, 0, Math.PI * 2);
    ctx.stroke();
  } else if (badge.symbol === 'chevron') {
    ctx.beginPath();
    ctx.moveTo(cx - 6, cy + 4);
    ctx.lineTo(cx, cy - 5);
    ctx.lineTo(cx + 6, cy + 4);
    ctx.stroke();
  } else if (badge.symbol === 'down') {
    ctx.beginPath();
    ctx.moveTo(cx - 6, cy - 4);
    ctx.lineTo(cx, cy + 5);
    ctx.lineTo(cx + 6, cy - 4);
    ctx.stroke();
  } else {
    ctx.beginPath();
    ctx.moveTo(cx, cy - 7);
    ctx.lineTo(cx + 6, cy);
    ctx.lineTo(cx, cy + 7);
    ctx.lineTo(cx - 6, cy);
    ctx.closePath();
    ctx.fill();
  }
  return canvas;
}

export function registerFxTextures(
  target: TextureTarget,
  options: FxTextureOptions = {},
): string[] {
  if (typeof document === 'undefined') return [];
  const textures = resolveTextureManager(target);
  const force = options.forceRegenerate ?? false;
  const created: string[] = [];

  (Object.keys(FX_PARTICLE_KEYS) as Array<keyof typeof FX_PARTICLE_KEYS>).forEach((k) => {
    const key = FX_PARTICLE_KEYS[k];
    if (force || !textures.exists(key)) registerCanvas(textures, key, bakeParticle(k), force);
    created.push(key);
  });

  (Object.keys(FX_COMBAT_KEYS) as Array<keyof typeof FX_COMBAT_KEYS>).forEach((k) => {
    const key = FX_COMBAT_KEYS[k];
    if (force || !textures.exists(key)) registerCanvas(textures, key, bakeCombatFx(k), force);
    created.push(key);
  });

  for (const element of Object.keys(ELEMENT_STYLES)) {
    const projKey = getElementProjectileKey(element);
    const burstKey = getElementBurstKey(element);
    if (force || !textures.exists(projKey)) registerCanvas(textures, projKey, bakeElementFx(element, false), force);
    if (force || !textures.exists(burstKey)) registerCanvas(textures, burstKey, bakeElementFx(element, true), force);
    created.push(projKey, burstKey);
  }

  for (const faction of FACTION_LIST) {
    const key = getSummonCircleKey(faction.id);
    if (force || !textures.exists(key)) registerCanvas(textures, key, bakeSummonCircle(String(faction.id)), force);
    created.push(key);
  }

  for (const badge of STATUS_BADGES) {
    const key = getStatusIconKey(badge.id);
    if (force || !textures.exists(key)) registerCanvas(textures, key, bakeStatusIcon(badge), force);
    created.push(key);
  }

  return created;
}

