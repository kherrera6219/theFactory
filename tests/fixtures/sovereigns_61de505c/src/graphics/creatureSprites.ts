import type Phaser from 'phaser';
import { CREATURE_LIST } from '../data/creatures';
import { FACTION_LIST } from '../data/factions';
import type { CreatureDefinition, FactionId } from '../types/content';
import type { TextureTarget } from './terrainTextures';

export type CreaturePose = 'idle' | 'attack' | 'evolve';

export interface CreatureSpriteOptions {
  size?: number;
  forceRegenerate?: boolean;
}

type SilhouetteArchetype =
  | 'sovereign'
  | 'dragon'
  | 'golem'
  | 'beast'
  | 'knight'
  | 'mage'
  | 'wraith'
  | 'avian'
  | 'aquatic';

interface FactionPalette {
  primary: string;
  secondary: string;
  glow: string;
  dark: string;
  trim: string;
}

const DEFAULT_SPRITE_SIZE = 112;

const FACTION_PALETTES: Record<string, FactionPalette> = {
  ember: { primary: '#dc4a24', secondary: '#ff8a3d', glow: '#ffd166', dark: '#3b1109', trim: '#f59e0b' },
  verdant: { primary: '#2b995d', secondary: '#65d68c', glow: '#b8ffcf', dark: '#0e2e1d', trim: '#d4af37' },
  astral: { primary: '#3b74e8', secondary: '#7dd3fc', glow: '#e0f2fe', dark: '#101f45', trim: '#c7d2fe' },
  umbral: { primary: '#8b3fd1', secondary: '#c77dff', glow: '#f3d9ff', dark: '#210c36', trim: '#e2a3ff' },
};

export function getCreatureTextureKey(creatureId: string, pose: CreaturePose = 'idle'): string {
  return `unit_${creatureId}_${pose}`;
}

export function getFactionCrestTextureKey(factionId: FactionId | string): string {
  return `crest_${String(factionId)}`;
}

function resolveTextureManager(target: TextureTarget): Phaser.Textures.TextureManager {
  return 'textures' in target ? target.textures : target;
}

function getFactionPalette(factionId: string): FactionPalette {
  const id = factionId.toLowerCase();
  if (id.includes('ember')) return FACTION_PALETTES.ember;
  if (id.includes('verdant')) return FACTION_PALETTES.verdant;
  if (id.includes('astral')) return FACTION_PALETTES.astral;
  if (id.includes('umbral')) return FACTION_PALETTES.umbral;
  return FACTION_PALETTES.astral;
}

function readMeta(creature: CreatureDefinition): {
  isSovereign: boolean;
  isEvolved: boolean;
  archetype: SilhouetteArchetype;
} {
  const rec = creature as unknown as Record<string, unknown>;
  const id = String(rec.id ?? '').toLowerCase();
  const name = String(rec.name ?? '').toLowerCase();
  const text = `${id} ${name}`;
  const isSovereign = Boolean(rec.isSovereign) || text.includes('sovereign') || text.includes('archon_lord');
  const tier = typeof rec.tier === 'number' ? rec.tier : 1;
  const isEvolved = Boolean(rec.evolvesFrom) || Boolean(rec.isEvolved) || tier >= 2;

  if (isSovereign) return { isSovereign: true, isEvolved: true, archetype: 'sovereign' };
  if (/(wyvern|dragon|drake|hydra|serpent|wyrm)/.test(text)) return { isSovereign, isEvolved, archetype: 'dragon' };
  if (/(golem|titan|colossus|treant|sentinel|behemoth|elemental|warden)/.test(text)) return { isSovereign, isEvolved, archetype: 'golem' };
  if (/(wraith|specter|shade|phantom|vampire|lich|reaper|shadow|banshee|stalker)/.test(text)) return { isSovereign, isEvolved, archetype: 'wraith' };
  if (/(phoenix|griffin|hawk|owl|harpy|roc|raven|valkyrie|angel|seraph)/.test(text)) return { isSovereign, isEvolved, archetype: 'avian' };
  if (/(leviathan|kraken|siren|tide|naga|kelpie|abyssal|merfolk)/.test(text)) return { isSovereign, isEvolved, archetype: 'aquatic' };
  if (/(mage|oracle|mystic|weaver|sage|arcanist|seer|priest|druid|conjurer)/.test(text)) return { isSovereign, isEvolved, archetype: 'mage' };
  if (/(knight|paladin|templar|guard|vanguard|lancer|champion|blade|crusader)/.test(text)) return { isSovereign, isEvolved, archetype: 'knight' };
  return { isSovereign, isEvolved, archetype: 'beast' };
}

function drawPedestal(
  ctx: CanvasRenderingContext2D,
  cx: number,
  cy: number,
  scale: number,
  palette: FactionPalette,
  isSovereign: boolean,
  isEvolved: boolean,
): void {
  const py = cy + 28 * scale;
  ctx.fillStyle = 'rgba(4, 6, 12, 0.58)';
  ctx.beginPath();
  ctx.ellipse(cx, py + 4 * scale, 30 * scale, 12 * scale, 0, 0, Math.PI * 2);
  ctx.fill();

  const ringGrad = ctx.createLinearGradient(cx - 28 * scale, py, cx + 28 * scale, py);
  ringGrad.addColorStop(0, palette.dark);
  ringGrad.addColorStop(0.5, isSovereign ? '#fbbf24' : palette.primary);
  ringGrad.addColorStop(1, palette.dark);
  ctx.fillStyle = ringGrad;
  ctx.strokeStyle = isSovereign ? '#fde68a' : isEvolved ? palette.glow : palette.trim;
  ctx.lineWidth = (isSovereign ? 2.4 : 1.6) * scale;
  ctx.beginPath();
  ctx.ellipse(cx, py, 26 * scale, 10 * scale, 0, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();

  if (isSovereign || isEvolved) {
    ctx.strokeStyle = `${palette.glow}88`;
    ctx.lineWidth = 1.2 * scale;
    ctx.beginPath();
    ctx.ellipse(cx, py, 32 * scale, 13 * scale, 0, 0, Math.PI * 2);
    ctx.stroke();
  }
}

function drawCreatureBody(
  ctx: CanvasRenderingContext2D,
  cx: number,
  cy: number,
  scale: number,
  archetype: SilhouetteArchetype,
  palette: FactionPalette,
  isEvolved: boolean,
): void {
  const bodyGrad = ctx.createLinearGradient(cx, cy - 34 * scale, cx, cy + 26 * scale);
  bodyGrad.addColorStop(0, palette.secondary);
  bodyGrad.addColorStop(0.5, palette.primary);
  bodyGrad.addColorStop(1, palette.dark);

  ctx.strokeStyle = '#090c14';
  ctx.lineWidth = 1.8 * scale;

  if (archetype === 'sovereign') {
    // Radiant crown halo
    ctx.strokeStyle = '#fbbf24';
    ctx.lineWidth = 2 * scale;
    ctx.beginPath();
    ctx.arc(cx, cy - 22 * scale, 18 * scale, Math.PI * 0.9, Math.PI * 2.1);
    ctx.stroke();

    // Flowing arcane mantle
    ctx.fillStyle = bodyGrad;
    ctx.strokeStyle = '#090c14';
    ctx.beginPath();
    ctx.moveTo(cx, cy - 20 * scale);
    ctx.lineTo(cx + 24 * scale, cy + 22 * scale);
    ctx.quadraticCurveTo(cx, cy + 29 * scale, cx - 24 * scale, cy + 22 * scale);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    // Gilded shoulder armor & head
    ctx.fillStyle = '#d4af37';
    ctx.beginPath();
    ctx.ellipse(cx, cy - 9 * scale, 16 * scale, 7 * scale, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#181f33';
    ctx.beginPath();
    ctx.arc(cx, cy - 20 * scale, 9 * scale, 0, Math.PI * 2);
    ctx.fill();

    // Crown spikes
    ctx.fillStyle = '#fbbf24';
    ctx.beginPath();
    ctx.moveTo(cx - 9 * scale, cy - 25 * scale);
    ctx.lineTo(cx - 6 * scale, cy - 36 * scale);
    ctx.lineTo(cx, cy - 29 * scale);
    ctx.lineTo(cx, cy - 39 * scale);
    ctx.lineTo(cx + 6 * scale, cy - 36 * scale);
    ctx.lineTo(cx + 9 * scale, cy - 25 * scale);
    ctx.closePath();
    ctx.fill();

    // Arcane staff
    ctx.strokeStyle = '#d4af37';
    ctx.lineWidth = 2.6 * scale;
    ctx.beginPath();
    ctx.moveTo(cx + 18 * scale, cy - 28 * scale);
    ctx.lineTo(cx + 14 * scale, cy + 22 * scale);
    ctx.stroke();
    ctx.fillStyle = palette.glow;
    ctx.beginPath();
    ctx.arc(cx + 18 * scale, cy - 30 * scale, 5.5 * scale, 0, Math.PI * 2);
    ctx.fill();
  } else if (archetype === 'dragon' || archetype === 'avian') {
    // Spread wings
    ctx.fillStyle = palette.dark;
    for (const dir of [-1, 1]) {
      ctx.beginPath();
      ctx.moveTo(cx, cy - 4 * scale);
      ctx.quadraticCurveTo(cx + dir * 24 * scale, cy - 34 * scale, cx + dir * 36 * scale, cy - 12 * scale);
      ctx.lineTo(cx + dir * 26 * scale, cy + 8 * scale);
      ctx.lineTo(cx + dir * 12 * scale, cy + 4 * scale);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    }
    // Torso & sinuous neck
    ctx.fillStyle = bodyGrad;
    ctx.beginPath();
    ctx.ellipse(cx, cy + 6 * scale, 13 * scale, 17 * scale, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    // Horned/crested head
    ctx.beginPath();
    ctx.moveTo(cx - 7 * scale, cy - 12 * scale);
    ctx.lineTo(cx, cy - 28 * scale);
    ctx.lineTo(cx + 10 * scale, cy - 16 * scale);
    ctx.lineTo(cx + 4 * scale, cy - 8 * scale);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  } else if (archetype === 'golem') {
    // Massive shoulders & torso
    ctx.fillStyle = bodyGrad;
    ctx.beginPath();
    ctx.moveTo(cx - 24 * scale, cy - 14 * scale);
    ctx.lineTo(cx + 24 * scale, cy - 14 * scale);
    ctx.lineTo(cx + 16 * scale, cy + 16 * scale);
    ctx.lineTo(cx - 16 * scale, cy + 16 * scale);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    // Heavy fists
    ctx.fillStyle = palette.dark;
    ctx.fillRect(cx - 31 * scale, cy - 4 * scale, 11 * scale, 19 * scale);
    ctx.fillRect(cx + 20 * scale, cy - 4 * scale, 11 * scale, 19 * scale);
    // Glowing runic core
    ctx.fillStyle = palette.glow;
    ctx.beginPath();
    ctx.moveTo(cx, cy - 9 * scale);
    ctx.lineTo(cx + 7 * scale, cy + 1 * scale);
    ctx.lineTo(cx, cy + 10 * scale);
    ctx.lineTo(cx - 7 * scale, cy + 1 * scale);
    ctx.closePath();
    ctx.fill();
  } else if (archetype === 'wraith' || archetype === 'mage') {
    // Ethereal hooded robe
    ctx.fillStyle = bodyGrad;
    ctx.beginPath();
    ctx.moveTo(cx, cy - 30 * scale);
    ctx.quadraticCurveTo(cx + 20 * scale, cy - 10 * scale, cx + 18 * scale, cy + 20 * scale);
    ctx.lineTo(cx + 6 * scale, cy + 14 * scale);
    ctx.lineTo(cx, cy + 24 * scale);
    ctx.lineTo(cx - 6 * scale, cy + 14 * scale);
    ctx.lineTo(cx - 18 * scale, cy + 20 * scale);
    ctx.quadraticCurveTo(cx - 20 * scale, cy - 10 * scale, cx, cy - 30 * scale);
    ctx.fill();
    ctx.stroke();
    // Orbiting arcane motes
    ctx.fillStyle = palette.glow;
    ctx.beginPath();
    ctx.arc(cx - 18 * scale, cy - 14 * scale, 4 * scale, 0, Math.PI * 2);
    ctx.arc(cx + 18 * scale, cy - 14 * scale, 4 * scale, 0, Math.PI * 2);
    ctx.fill();
  } else if (archetype === 'knight') {
    // Armored body
    ctx.fillStyle = bodyGrad;
    ctx.beginPath();
    ctx.roundRect(cx - 13 * scale, cy - 10 * scale, 26 * scale, 28 * scale, 6 * scale);
    ctx.fill();
    ctx.stroke();
    // Crested helm
    ctx.fillStyle = '#cbd5e1';
    ctx.beginPath();
    ctx.arc(cx, cy - 18 * scale, 9 * scale, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    // Tower shield
    ctx.fillStyle = palette.dark;
    ctx.strokeStyle = palette.trim;
    ctx.beginPath();
    ctx.moveTo(cx - 22 * scale, cy - 10 * scale);
    ctx.lineTo(cx - 6 * scale, cy - 10 * scale);
    ctx.lineTo(cx - 6 * scale, cy + 12 * scale);
    ctx.lineTo(cx - 14 * scale, cy + 22 * scale);
    ctx.lineTo(cx - 22 * scale, cy + 12 * scale);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    // Greatsword
    ctx.strokeStyle = '#e2e8f0';
    ctx.lineWidth = 3 * scale;
    ctx.beginPath();
    ctx.moveTo(cx + 16 * scale, cy - 32 * scale);
    ctx.lineTo(cx + 16 * scale, cy + 14 * scale);
    ctx.stroke();
  } else if (archetype === 'aquatic') {
    // Coiling serpentine/leviathan form
    ctx.strokeStyle = palette.primary;
    ctx.lineWidth = 11 * scale;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(cx - 18 * scale, cy + 16 * scale);
    ctx.bezierCurveTo(cx - 16 * scale, cy - 14 * scale, cx + 18 * scale, cy + 10 * scale, cx + 12 * scale, cy - 18 * scale);
    ctx.stroke();
    ctx.fillStyle = palette.glow;
    ctx.beginPath();
    ctx.arc(cx + 12 * scale, cy - 20 * scale, 8 * scale, 0, Math.PI * 2);
    ctx.fill();
  } else {
    // Predatory beast / stag / wolf silhouette
    ctx.fillStyle = bodyGrad;
    ctx.beginPath();
    ctx.ellipse(cx, cy + 5 * scale, 18 * scale, 12 * scale, -0.15, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    // Head & horns/ears
    ctx.beginPath();
    ctx.arc(cx + 12 * scale, cy - 11 * scale, 10 * scale, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    ctx.strokeStyle = palette.trim;
    ctx.lineWidth = 2.2 * scale;
    ctx.beginPath();
    ctx.moveTo(cx + 10 * scale, cy - 19 * scale);
    ctx.lineTo(cx + 4 * scale, cy - 31 * scale);
    ctx.moveTo(cx + 15 * scale, cy - 19 * scale);
    ctx.lineTo(cx + 22 * scale, cy - 30 * scale);
    ctx.stroke();
  }

  // Glowing eyes
  ctx.fillStyle = palette.glow;
  ctx.beginPath();
  ctx.arc(cx - 3 * scale, cy - 19 * scale, 2.2 * scale, 0, Math.PI * 2);
  ctx.arc(cx + 3 * scale, cy - 19 * scale, 2.2 * scale, 0, Math.PI * 2);
  ctx.fill();

  // Evolution crest wings/chevron
  if (isEvolved && archetype !== 'sovereign') {
    ctx.strokeStyle = '#fbbf24';
    ctx.lineWidth = 1.8 * scale;
    ctx.beginPath();
    ctx.moveTo(cx - 10 * scale, cy - 34 * scale);
    ctx.lineTo(cx, cy - 41 * scale);
    ctx.lineTo(cx + 10 * scale, cy - 34 * scale);
    ctx.stroke();
  }
}

export function renderCreatureToCanvas(
  creature: CreatureDefinition,
  pose: CreaturePose = 'idle',
  size: number = DEFAULT_SPRITE_SIZE,
): HTMLCanvasElement | null {
  if (typeof document === 'undefined') return null;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');
  if (!ctx) return canvas;

  const cx = size / 2;
  const cy = size / 2 + 4;
  const scale = size / DEFAULT_SPRITE_SIZE;
  const palette = getFactionPalette(String(creature.factionId));
  const meta = readMeta(creature);

  // Ambient back-glow
  const glowRadius = (pose === 'evolve' ? 46 : meta.isSovereign ? 40 : 32) * scale;
  const aura = ctx.createRadialGradient(cx, cy - 6 * scale, 3 * scale, cx, cy - 4 * scale, glowRadius);
  aura.addColorStop(0, pose === 'evolve' ? 'rgba(251, 191, 36, 0.62)' : `${palette.glow}55`);
  aura.addColorStop(0.6, `${palette.primary}22`);
  aura.addColorStop(1, 'rgba(0, 0, 0, 0)');
  ctx.fillStyle = aura;
  ctx.beginPath();
  ctx.arc(cx, cy - 4 * scale, glowRadius, 0, Math.PI * 2);
  ctx.fill();

  if (pose === 'evolve') {
    ctx.strokeStyle = 'rgba(251, 191, 36, 0.78)';
    ctx.lineWidth = 2 * scale;
    ctx.beginPath();
    ctx.arc(cx, cy - 4 * scale, 34 * scale, 0, Math.PI * 2);
    ctx.stroke();
  }

  drawPedestal(ctx, cx, cy, scale, palette, meta.isSovereign, meta.isEvolved);

  ctx.save();
  if (pose === 'attack') {
    ctx.translate(cx, cy);
    ctx.rotate(0.14);
    ctx.translate(-cx + 5 * scale, -cy - 2 * scale);
  } else if (pose === 'evolve') {
    ctx.translate(cx, cy);
    ctx.scale(1.08, 1.08);
    ctx.translate(-cx, -cy - 4 * scale);
  }
  drawCreatureBody(ctx, cx, cy, scale, meta.archetype, palette, meta.isEvolved);
  ctx.restore();

  if (pose === 'attack') {
    ctx.strokeStyle = palette.glow;
    ctx.lineWidth = 3.2 * scale;
    ctx.beginPath();
    ctx.arc(cx + 6 * scale, cy - 4 * scale, 32 * scale, -0.9, 0.85);
    ctx.stroke();
  }

  return canvas;
}

export function getCreaturePortraitDataUrl(creature: CreatureDefinition, size = 96): string {
  const canvas = renderCreatureToCanvas(creature, 'idle', size);
  return canvas ? canvas.toDataURL('image/png') : '';
}

function bakeFactionCrestCanvas(factionId: string, size = 64): HTMLCanvasElement {
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');
  if (!ctx) return canvas;

  const cx = size / 2;
  const cy = size / 2;
  const palette = getFactionPalette(factionId);

  // Shield medallion
  const grad = ctx.createRadialGradient(cx, cy - 8, 4, cx, cy, size * 0.45);
  grad.addColorStop(0, palette.secondary);
  grad.addColorStop(0.7, palette.primary);
  grad.addColorStop(1, palette.dark);
  ctx.fillStyle = grad;
  ctx.strokeStyle = '#d4af37';
  ctx.lineWidth = 2.4;
  ctx.beginPath();
  ctx.moveTo(cx, 6);
  ctx.lineTo(size - 9, 16);
  ctx.lineTo(size - 12, size * 0.62);
  ctx.lineTo(cx, size - 6);
  ctx.lineTo(12, size * 0.62);
  ctx.lineTo(9, 16);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();

  // Inner emblem diamond/star
  ctx.fillStyle = palette.glow;
  ctx.beginPath();
  ctx.moveTo(cx, cy - 14);
  ctx.lineTo(cx + 10, cy);
  ctx.lineTo(cx, cy + 14);
  ctx.lineTo(cx - 10, cy);
  ctx.closePath();
  ctx.fill();

  return canvas;
}

export function registerCreatureSprites(
  target: TextureTarget,
  options: CreatureSpriteOptions = {},
): string[] {
  if (typeof document === 'undefined') return [];
  const textures = resolveTextureManager(target);
  const size = options.size ?? DEFAULT_SPRITE_SIZE;
  const force = options.forceRegenerate ?? false;
  const poses: CreaturePose[] = ['idle', 'attack', 'evolve'];
  const created: string[] = [];

  for (const creature of CREATURE_LIST) {
    for (const pose of poses) {
      const key = getCreatureTextureKey(creature.id, pose);
      if (force || !textures.exists(key)) {
        if (textures.exists(key)) textures.remove(key);
        const canvas = renderCreatureToCanvas(creature, pose, size);
        if (canvas) textures.addCanvas(key, canvas);
      }
      created.push(key);
    }
  }

  for (const faction of FACTION_LIST) {
    const key = getFactionCrestTextureKey(faction.id);
    if (force || !textures.exists(key)) {
      if (textures.exists(key)) textures.remove(key);
      textures.addCanvas(key, bakeFactionCrestCanvas(String(faction.id), 64));
    }
    created.push(key);
  }

  return created;
}

