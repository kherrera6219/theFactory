import Phaser from 'phaser';
import type { HexCoord } from '../types/game';
import { axialToWorld, getElementColor, getFactionPalette, HEX_RADIUS } from './BootScene';
import type { CameraController } from './CameraController';

export type AttackVisualStyle = 'melee' | 'ranged' | 'magic';

export type CombatSfxCue =
  | 'unit_move_step'
  | 'combat_melee_strike'
  | 'combat_ranged_shot'
  | 'combat_magic_cast'
  | 'combat_hit_elemental'
  | 'combat_critical_hit'
  | 'vfx_summon_ember'
  | 'vfx_conduit_capture'
  | 'vfx_creature_evolve'
  | 'vfx_spell_detonate_fatal'
  | 'unit_defeat'
  | 'heal_chime';

export interface AnimatableTarget {
  x: number;
  y: number;
  alpha: number;
  scaleX: number;
  scaleY: number;
  active?: boolean;
}

export interface CombatAnimatorOptions {
  camera?: CameraController | null;
  baseDepth?: number;
  speedMultiplier?: number;
  onSfx?: (cue: CombatSfxCue) => void;
}

export interface FloatingTextOptions {
  color?: string;
  fontSize?: number;
  strokeColor?: string;
  durationMs?: number;
  risePx?: number;
  scalePeak?: number;
  offsetY?: number;
}

export interface CounterattackAnimationParams {
  damage: number;
  attackType?: AttackVisualStyle;
  element?: string;
  isCritical?: boolean;
  attackerDefeated?: boolean;
}

export interface CombatAnimationParams {
  attackerCoord: HexCoord;
  defenderCoord: HexCoord;
  attackerTarget?: AnimatableTarget | null;
  defenderTarget?: AnimatableTarget | null;
  attackType?: AttackVisualStyle;
  element?: string;
  damage: number;
  isCritical?: boolean;
  isMiss?: boolean;
  defenderDefeated?: boolean;
  statusApplied?: string;
  counterattack?: CounterattackAnimationParams;
}

export interface SpellImpactEntry {
  coord: HexCoord;
  amount?: number;
  isHeal?: boolean;
  isCritical?: boolean;
  statusLabel?: string;
  defeatedTarget?: AnimatableTarget | null;
}

export interface SpellAnimationParams {
  casterCoord?: HexCoord;
  targetCoords: HexCoord[];
  element?: string;
  isHealing?: boolean;
  isBuff?: boolean;
  isFatal?: boolean;
  label?: string;
  impacts?: SpellImpactEntry[];
}

export interface SummonAnimationParams {
  coord: HexCoord;
  target?: AnimatableTarget | null;
  factionId?: string;
  element?: string;
  unitName?: string;
}

export interface CaptureAnimationParams {
  coord: HexCoord;
  factionId?: string;
  structureName?: string;
}

export interface EvolutionAnimationParams {
  coord: HexCoord;
  target?: AnimatableTarget | null;
  factionId?: string;
  evolvedName?: string;
  onTransform?: () => void;
}

const DISPLAY_FONT = "'Cinzel', 'Palatino Linotype', 'Book Antiqua', Georgia, serif";

function colorToCss(hex: number): string {
  return `#${(hex & 0xffffff).toString(16).padStart(6, '0')}`;
}

function isTargetAlive(target: AnimatableTarget | null | undefined): target is AnimatableTarget {
  return Boolean(target && target.active !== false);
}

export class CombatAnimator {
  private readonly scene: Phaser.Scene;
  private readonly baseDepth: number;
  private camera: CameraController | null;
  private onSfx: ((cue: CombatSfxCue) => void) | null;
  private speedMultiplier: number;

  private activeAnimations = 0;
  private destroyed = false;

  private readonly activeTweens = new Set<Phaser.Tweens.Tween>();
  private readonly activeTimers = new Set<Phaser.Time.TimerEvent>();
  private readonly ephemeralObjects = new Set<Phaser.GameObjects.GameObject>();
  private readonly idleWaiters = new Set<() => void>();
  private readonly popupStackMap = new Map<string, { count: number; ts: number }>();

  public constructor(scene: Phaser.Scene, options: CombatAnimatorOptions = {}) {
    this.scene = scene;
    this.camera = options.camera ?? null;
    this.baseDepth = options.baseDepth ?? 500;
    this.speedMultiplier = Phaser.Math.Clamp(options.speedMultiplier ?? 1, 0.25, 4);
    this.onSfx = options.onSfx ?? null;
  }

  public setCameraController(camera: CameraController | null): void {
    this.camera = camera;
  }

  public setSfxCallback(cb: ((cue: CombatSfxCue) => void) | null): void {
    this.onSfx = cb;
  }

  public setSpeedMultiplier(multiplier: number): void {
    this.speedMultiplier = Phaser.Math.Clamp(multiplier, 0.25, 4);
  }

  public getSpeedMultiplier(): number {
    return this.speedMultiplier;
  }

  public isAnimating(): boolean {
    return this.activeAnimations > 0;
  }

  public waitForIdle(): Promise<void> {
    if (this.destroyed || this.activeAnimations <= 0) {
      return Promise.resolve();
    }
    return new Promise<void>((resolve) => {
      this.idleWaiters.add(resolve);
    });
  }

  public async animateMove(
    target: AnimatableTarget,
    path: HexCoord[],
    stepDurationMs = 155,
  ): Promise<void> {
    if (this.destroyed || !isTargetAlive(target) || path.length === 0) {
      return;
    }
    return this.trackAnimation(async () => {
      const baseScaleY = target.scaleY;
      for (let i = 0; i < path.length; i += 1) {
        if (this.destroyed || !isTargetAlive(target)) {
          return;
        }
        const dest = axialToWorld(path[i]);
        if (Math.hypot(dest.x - target.x, dest.y - target.y) < 1) {
          continue;
        }
        this.emitSfx('unit_move_step');
        this.spawnRadialBurst(target.x, target.y + 14, 0xcbd5e1, 4, 16, 220);
        const dur = this.scaleMs(stepDurationMs);
        const hopTween = this.runTween({
          targets: target,
          scaleY: baseScaleY * 1.07,
          duration: dur * 0.5,
          yoyo: true,
          ease: 'Sine.easeOut',
        });
        const moveTween = this.runTween({
          targets: target,
          x: dest.x,
          y: dest.y,
          duration: dur,
          ease: 'Cubic.easeInOut',
        });
        await Promise.all([hopTween, moveTween]);
      }
      if (isTargetAlive(target)) {
        target.scaleY = baseScaleY;
      }
    });
  }

  public async animateCombat(params: CombatAnimationParams): Promise<void> {
    if (this.destroyed) {
      return;
    }
    return this.trackAnimation(async () => {
      const attackType = params.attackType ?? 'melee';
      const element = params.element ?? 'physical';

      await this.playStrikePhase({
        fromCoord: params.attackerCoord,
        toCoord: params.defenderCoord,
        attackerTarget: params.attackerTarget,
        defenderTarget: params.defenderTarget,
        attackType,
        element,
        damage: params.damage,
        isCritical: Boolean(params.isCritical),
        isMiss: Boolean(params.isMiss),
        statusApplied: params.statusApplied,
      });

      if (params.defenderDefeated) {
        await this.playDefeatEffect(params.defenderCoord, params.defenderTarget, element);
      }

      if (!this.destroyed && params.counterattack && !params.defenderDefeated) {
        await this.waitMs(95);
        const ctr = params.counterattack;
        await this.playStrikePhase({
          fromCoord: params.defenderCoord,
          toCoord: params.attackerCoord,
          attackerTarget: params.defenderTarget,
          defenderTarget: params.attackerTarget,
          attackType: ctr.attackType ?? 'melee',
          element: ctr.element ?? 'physical',
          damage: ctr.damage,
          isCritical: Boolean(ctr.isCritical),
          isMiss: false,
        });
        if (ctr.attackerDefeated) {
          await this.playDefeatEffect(
            params.attackerCoord,
            params.attackerTarget,
            ctr.element ?? 'physical',
          );
        }
      }
    });
  }

  public async animateSpellCast(params: SpellAnimationParams): Promise<void> {
    if (this.destroyed) {
      return;
    }
    return this.trackAnimation(async () => {
      const color = getElementColor(params.element ?? 'arcane');
      const cssColor = colorToCss(color);
      this.emitSfx(params.isHealing ? 'heal_chime' : 'combat_magic_cast');

      if (params.casterCoord) {
        const casterPos = axialToWorld(params.casterCoord);
        this.spawnExpandingRing(casterPos.x, casterPos.y, color, 14, HEX_RADIUS * 0.95, 360, 3);
        if (params.label) {
          this.showFloatingText(casterPos.x, casterPos.y - 36, params.label, {
            color: cssColor,
            fontSize: 16,
            durationMs: 950,
          });
        }
      }

      const targets = params.targetCoords.length > 0
        ? params.targetCoords
        : (params.impacts ?? []).map((entry) => entry.coord);

      if (params.casterCoord && targets.length > 0) {
        const casterPos = axialToWorld(params.casterCoord);
        const beams = targets.map((coord) => {
          const dest = axialToWorld(coord);
          return this.spawnProjectile(casterPos.x, casterPos.y, dest.x, dest.y, color, 'magic');
        });
        await Promise.all(beams);
      }

      if (params.isFatal) {
        this.emitSfx('vfx_spell_detonate_fatal');
        this.camera?.shake(280, 0.0085);
      } else if (!params.isHealing && !params.isBuff) {
        this.emitSfx('combat_hit_elemental');
        this.camera?.shake(150, 0.004);
      }

      const impactTasks: Promise<void>[] = [];
      for (const coord of targets) {
        const pos = axialToWorld(coord);
        this.spawnExpandingRing(pos.x, pos.y, color, 8, HEX_RADIUS * 1.15, 420, 3.5);
        this.spawnRadialBurst(pos.x, pos.y, color, params.isFatal ? 18 : 11, HEX_RADIUS * 0.95, 460);
      }

      for (const impact of params.impacts ?? []) {
        if (typeof impact.amount === 'number' && impact.amount > 0) {
          if (impact.isHeal) {
            this.showHealPopup(impact.coord, impact.amount);
          } else {
            this.showDamagePopup(impact.coord, impact.amount, impact.isCritical, params.element);
          }
        }
        if (impact.statusLabel) {
          this.showStatusPopup(impact.coord, impact.statusLabel, cssColor);
        }
        if (impact.defeatedTarget) {
          impactTasks.push(this.playDefeatEffect(impact.coord, impact.defeatedTarget, params.element));
        }
      }

      await Promise.all([this.waitMs(260), ...impactTasks]);
    });
  }

  public async animateSummon(params: SummonAnimationParams): Promise<void> {
    if (this.destroyed) {
      return;
    }
    return this.trackAnimation(async () => {
      const pos = axialToWorld(params.coord);
      const palette = getFactionPalette(params.factionId ?? 'astral');
      const color = params.element ? getElementColor(params.element) : palette.glowHex;
      this.emitSfx('vfx_summon_ember');

      const circle = this.trackObject(
        this.scene.add.circle(pos.x, pos.y, HEX_RADIUS * 0.78, color, 0.22),
      );
      circle.setStrokeStyle(2.5, palette.glowHex, 0.95);
      circle.setDepth(this.baseDepth + 4);
      circle.setBlendMode(Phaser.BlendModes.ADD);
      circle.setScale(0.25);

      const pillar = this.trackObject(this.scene.add.graphics());
      pillar.setDepth(this.baseDepth + 5);
      pillar.setBlendMode(Phaser.BlendModes.ADD);
      pillar.fillStyle(color, 0.36);
      pillar.fillRect(pos.x - 14, pos.y - 110, 28, 120);
      pillar.fillStyle(0xfef3c7, 0.45);
      pillar.fillRect(pos.x - 5, pos.y - 110, 10, 120);

      this.spawnRadialBurst(pos.x, pos.y, palette.glowHex, 14, HEX_RADIUS * 0.9, 520);

      const tasks: Promise<void>[] = [
        this.runTween({
          targets: circle,
          scaleX: 1.15,
          scaleY: 1.15,
          alpha: 0,
          duration: this.scaleMs(480),
          ease: 'Cubic.easeOut',
        }).then(() => this.destroyTracked(circle)),
        this.runTween({
          targets: pillar,
          alpha: 0,
          duration: this.scaleMs(420),
          ease: 'Quad.easeOut',
        }).then(() => this.destroyTracked(pillar)),
      ];

      if (isTargetAlive(params.target)) {
        const destScaleX = params.target.scaleX || 1;
        const destScaleY = params.target.scaleY || 1;
        params.target.alpha = 0;
        params.target.scaleX = destScaleX * 0.45;
        params.target.scaleY = destScaleY * 0.45;
        tasks.push(
          this.runTween({
            targets: params.target,
            alpha: 1,
            scaleX: destScaleX,
            scaleY: destScaleY,
            duration: this.scaleMs(360),
            ease: 'Back.easeOut',
          }),
        );
      }

      if (params.unitName) {
        this.showFloatingText(pos.x, pos.y - 38, `SUMMONED ${params.unitName.toUpperCase()}`, {
          color: palette.glow,
          fontSize: 14,
          durationMs: 900,
        });
      }

      await Promise.all(tasks);
    });
  }

  public async animateCapture(params: CaptureAnimationParams): Promise<void> {
    if (this.destroyed) {
      return;
    }
    return this.trackAnimation(async () => {
      const pos = axialToWorld(params.coord);
      const palette = getFactionPalette(params.factionId ?? 'astral');
      this.emitSfx('vfx_conduit_capture');

      this.spawnExpandingRing(pos.x, pos.y, palette.glowHex, 10, HEX_RADIUS * 1.18, 520, 3.5);
      this.spawnExpandingRing(pos.x, pos.y, 0xfbbf24, 6, HEX_RADIUS * 0.85, 380, 2);
      this.spawnRadialBurst(pos.x, pos.y, palette.glowHex, 12, HEX_RADIUS * 0.88, 480);

      const label = params.structureName ? `${params.structureName.toUpperCase()} CAPTURED` : 'CAPTURED!';
      this.showFloatingText(pos.x, pos.y - 34, label, {
        color: '#fbbf24',
        fontSize: 15,
        durationMs: 1050,
      });
      await this.waitMs(320);
    });
  }

  public async animateLevelUp(coord: HexCoord, newLevel?: number): Promise<void> {
    if (this.destroyed) {
      return;
    }
    return this.trackAnimation(async () => {
      const pos = axialToWorld(coord);
      this.emitSfx('heal_chime');
      this.spawnExpandingRing(pos.x, pos.y, 0xfbbf24, 10, HEX_RADIUS * 0.95, 440, 2.5);
      this.spawnRadialBurst(pos.x, pos.y, 0xfde68a, 10, HEX_RADIUS * 0.72, 420);
      const label = typeof newLevel === 'number' ? `LEVEL ${newLevel}!` : 'LEVEL UP!';
      this.showFloatingText(pos.x, pos.y - 36, label, {
        color: '#fbbf24',
        fontSize: 16,
        durationMs: 950,
      });
      await this.waitMs(260);
    });
  }

  public async animateEvolution(params: EvolutionAnimationParams): Promise<void> {
    if (this.destroyed) {
      return;
    }
    return this.trackAnimation(async () => {
      const pos = axialToWorld(params.coord);
      const palette = getFactionPalette(params.factionId ?? 'astral');
      this.emitSfx('vfx_creature_evolve');
      this.camera?.shake(220, 0.0055);

      const orb = this.trackObject(this.scene.add.circle(pos.x, pos.y, 10, 0xfde68a, 0.85));
      orb.setStrokeStyle(3, palette.glowHex, 1);
      orb.setDepth(this.baseDepth + 12);
      orb.setBlendMode(Phaser.BlendModes.ADD);

      this.spawnExpandingRing(pos.x, pos.y, palette.glowHex, 14, HEX_RADIUS * 1.25, 580, 4);
      this.spawnRadialBurst(pos.x, pos.y, 0xfbbf24, 20, HEX_RADIUS * 1.1, 640);

      await this.runTween({
        targets: orb,
        scaleX: 4.8,
        scaleY: 4.8,
        alpha: 1,
        duration: this.scaleMs(260),
        ease: 'Cubic.easeIn',
      });

      params.onTransform?.();

      if (isTargetAlive(params.target)) {
        const sx = params.target.scaleX || 1;
        const sy = params.target.scaleY || 1;
        params.target.scaleX = sx * 1.25;
        params.target.scaleY = sy * 1.25;
        void this.runTween({
          targets: params.target,
          scaleX: sx,
          scaleY: sy,
          duration: this.scaleMs(320),
          ease: 'Back.easeOut',
        });
      }

      await this.runTween({
        targets: orb,
        scaleX: 6.4,
        scaleY: 6.4,
        alpha: 0,
        duration: this.scaleMs(340),
        ease: 'Cubic.easeOut',
      });
      this.destroyTracked(orb);

      const banner = params.evolvedName ? `EVOLVED: ${params.evolvedName.toUpperCase()}` : 'EVOLVED!';
      this.showFloatingText(pos.x, pos.y - 44, banner, {
        color: '#fde68a',
        fontSize: 18,
        durationMs: 1200,
        risePx: 54,
      });
      await this.waitMs(220);
    });
  }

  public async animateDefeat(
    coord: HexCoord,
    target?: AnimatableTarget | null,
    element?: string,
  ): Promise<void> {
    if (this.destroyed) {
      return;
    }
    return this.trackAnimation(() => this.playDefeatEffect(coord, target, element));
  }

  public showDamagePopup(
    coord: HexCoord,
    damage: number,
    isCritical = false,
    element?: string,
  ): void {
    const pos = axialToWorld(coord);
    const elemColor = element && element !== 'physical' ? colorToCss(getElementColor(element)) : '#f87171';
    const label = isCritical ? `CRIT! -${Math.max(0, Math.round(damage))}` : `-${Math.max(0, Math.round(damage))}`;
    this.showFloatingText(pos.x, pos.y - 24, label, {
      color: isCritical ? '#fde047' : elemColor,
      fontSize: isCritical ? 23 : 19,
      durationMs: isCritical ? 1050 : 860,
      scalePeak: isCritical ? 1.28 : 1.1,
    });
  }

  public showHealPopup(coord: HexCoord, amount: number): void {
    const pos = axialToWorld(coord);
    this.showFloatingText(pos.x, pos.y - 24, `+${Math.max(0, Math.round(amount))} HP`, {
      color: '#4ade80',
      fontSize: 18,
      durationMs: 880,
    });
  }

  public showXpPopup(coord: HexCoord, xp: number): void {
    if (xp <= 0) {
      return;
    }
    const pos = axialToWorld(coord);
    this.showFloatingText(pos.x, pos.y - 30, `+${Math.round(xp)} XP`, {
      color: '#fbbf24',
      fontSize: 15,
      durationMs: 850,
    });
  }

  public showStatusPopup(coord: HexCoord, label: string, color = '#c084fc'): void {
    const pos = axialToWorld(coord);
    this.showFloatingText(pos.x, pos.y - 34, label.toUpperCase(), {
      color,
      fontSize: 13,
      durationMs: 920,
    });
  }

  public showFloatingText(
    worldX: number,
    worldY: number,
    text: string,
    options: FloatingTextOptions = {},
  ): void {
    if (this.destroyed) {
      return;
    }
    const staggerY = this.computePopupStagger(worldX, worldY);
    const startY = worldY + (options.offsetY ?? 0) - staggerY;
    const popup = this.trackObject(
      this.scene.add.text(worldX, startY, text, {
        fontFamily: DISPLAY_FONT,
        fontSize: `${options.fontSize ?? 17}px`,
        fontStyle: 'bold',
        color: options.color ?? '#f4f6fb',
        stroke: options.strokeColor ?? '#0b0e17',
        strokeThickness: 4,
      }),
    );
    popup.setOrigin(0.5, 0.5);
    popup.setDepth(this.baseDepth + 30);
    popup.setShadow(0, 2, '#020617', 5, true, true);
    popup.setScale(0.7);

    const totalMs = this.scaleMs(options.durationMs ?? 880);
    const risePx = options.risePx ?? 42;
    const peakScale = options.scalePeak ?? 1.08;

    void this.runTween({
      targets: popup,
      scaleX: peakScale,
      scaleY: peakScale,
      duration: totalMs * 0.22,
      ease: 'Back.easeOut',
    });

    void this.runTween({
      targets: popup,
      y: startY - risePx,
      alpha: 0,
      duration: totalMs,
      ease: 'Cubic.easeOut',
    }).then(() => this.destroyTracked(popup));
  }

  public cancelAll(): void {
    for (const tween of Array.from(this.activeTweens)) {
      tween.stop();
    }
    this.activeTweens.clear();

    for (const timer of Array.from(this.activeTimers)) {
      timer.remove(false);
    }
    this.activeTimers.clear();

    for (const obj of Array.from(this.ephemeralObjects)) {
      if (obj.active) {
        obj.destroy();
      }
    }
    this.ephemeralObjects.clear();
    this.popupStackMap.clear();
    this.activeAnimations = 0;
    this.flushIdleWaiters();
  }

  public destroy(): void {
    if (this.destroyed) {
      return;
    }
    this.destroyed = true;
    this.cancelAll();
    this.camera = null;
    this.onSfx = null;
  }

  private async playStrikePhase(params: {
    fromCoord: HexCoord;
    toCoord: HexCoord;
    attackerTarget?: AnimatableTarget | null;
    defenderTarget?: AnimatableTarget | null;
    attackType: AttackVisualStyle;
    element: string;
    damage: number;
    isCritical: boolean;
    isMiss: boolean;
    statusApplied?: string;
  }): Promise<void> {
    const from = axialToWorld(params.fromCoord);
    const to = axialToWorld(params.toCoord);
    const color = getElementColor(params.element);

    if (params.attackType === 'melee') {
      this.emitSfx('combat_melee_strike');
      if (isTargetAlive(params.attackerTarget)) {
        const ox = params.attackerTarget.x;
        const oy = params.attackerTarget.y;
        const lungeX = ox + (to.x - ox) * 0.42;
        const lungeY = oy + (to.y - oy) * 0.42;
        await this.runTween({
          targets: params.attackerTarget,
          x: lungeX,
          y: lungeY,
          duration: this.scaleMs(125),
          ease: 'Cubic.easeIn',
        });
        this.spawnSlashArc(to.x, to.y, Phaser.Math.Angle.Between(from.x, from.y, to.x, to.y), color);
        void this.runTween({
          targets: params.attackerTarget,
          x: ox,
          y: oy,
          duration: this.scaleMs(160),
          ease: 'Cubic.easeOut',
        });
      } else {
        this.spawnSlashArc(to.x, to.y, Phaser.Math.Angle.Between(from.x, from.y, to.x, to.y), color);
      }
    } else {
      this.emitSfx(params.attackType === 'magic' ? 'combat_magic_cast' : 'combat_ranged_shot');
      await this.spawnProjectile(from.x, from.y, to.x, to.y, color, params.attackType);
    }

    if (this.destroyed) {
      return;
    }

    if (params.isMiss) {
      this.showFloatingText(to.x, to.y - 24, 'MISS', { color: '#cbd5e1', fontSize: 16 });
      await this.waitMs(140);
      return;
    }

    this.emitSfx(params.isCritical ? 'combat_critical_hit' : 'combat_hit_elemental');
    this.camera?.shake(params.isCritical ? 210 : 120, params.isCritical ? 0.007 : 0.0035);
    this.spawnExpandingRing(to.x, to.y, color, 6, params.isCritical ? 54 : 36, 300, params.isCritical ? 3.5 : 2.2);
    this.spawnRadialBurst(to.x, to.y, color, params.isCritical ? 14 : 8, params.isCritical ? 56 : 38, 340);
    this.showDamagePopup(params.toCoord, params.damage, params.isCritical, params.element);

    if (params.statusApplied) {
      this.showStatusPopup(params.toCoord, params.statusApplied, colorToCss(color));
    }

    if (isTargetAlive(params.defenderTarget)) {
      const dx = params.defenderTarget.x;
      const pushX = Math.sign(to.x - from.x || 1) * (params.isCritical ? 9 : 5);
      await this.runTween({
        targets: params.defenderTarget,
        x: dx + pushX,
        alpha: 0.55,
        duration: this.scaleMs(75),
        yoyo: true,
        ease: 'Quad.easeOut',
      });
      if (isTargetAlive(params.defenderTarget)) {
        params.defenderTarget.x = dx;
        params.defenderTarget.alpha = 1;
      }
    } else {
      await this.waitMs(140);
    }
  }

  private async playDefeatEffect(
    coord: HexCoord,
    target?: AnimatableTarget | null,
    element?: string,
  ): Promise<void> {
    const pos = axialToWorld(coord);
    const color = getElementColor(element ?? 'shadow');
    this.emitSfx('unit_defeat');
    this.camera?.shake(180, 0.0055);
    this.spawnExpandingRing(pos.x, pos.y, 0xef4444, 10, HEX_RADIUS * 1.05, 420, 3);
    this.spawnRadialBurst(pos.x, pos.y, color, 16, HEX_RADIUS * 0.9, 480);

    if (isTargetAlive(target)) {
      await this.runTween({
        targets: target,
        alpha: 0,
        scaleX: target.scaleX * 0.35,
        scaleY: target.scaleY * 0.35,
        y: target.y + 12,
        duration: this.scaleMs(320),
        ease: 'Cubic.easeIn',
      });
    } else {
      await this.waitMs(220);
    }
  }

  private spawnSlashArc(x: number, y: number, angle: number, color: number): void {
    const gfx = this.trackObject(this.scene.add.graphics());
    gfx.setDepth(this.baseDepth + 14);
    gfx.setBlendMode(Phaser.BlendModes.ADD);
    gfx.lineStyle(5, color, 0.92);
    gfx.beginPath();
    gfx.arc(x, y, 28, angle - 0.95, angle + 0.95, false);
    gfx.strokePath();
    gfx.lineStyle(2, 0xffffff, 0.85);
    gfx.beginPath();
    gfx.arc(x, y, 24, angle - 0.75, angle + 0.75, false);
    gfx.strokePath();

    void this.runTween({
      targets: gfx,
      alpha: 0,
      duration: this.scaleMs(230),
      ease: 'Quad.easeOut',
    }).then(() => this.destroyTracked(gfx));
  }

  private async spawnProjectile(
    fromX: number,
    fromY: number,
    toX: number,
    toY: number,
    color: number,
    style: 'ranged' | 'magic',
  ): Promise<void> {
    const dist = Math.hypot(toX - fromX, toY - fromY);
    const duration = this.scaleMs(Phaser.Math.Clamp(dist * 0.65, 160, 360));
    const radius = style === 'magic' ? 8 : 5;
    const orb = this.trackObject(this.scene.add.circle(fromX, fromY, radius, color, 0.95));
    orb.setStrokeStyle(2, 0xffffff, 0.85);
    orb.setDepth(this.baseDepth + 15);
    orb.setBlendMode(Phaser.BlendModes.ADD);

    const trail = this.trackObject(this.scene.add.graphics());
    trail.setDepth(this.baseDepth + 13);
    trail.setBlendMode(Phaser.BlendModes.ADD);

    await this.runTween({
      targets: orb,
      x: toX,
      y: toY,
      duration,
      ease: style === 'magic' ? 'Sine.easeInOut' : 'Linear',
      onUpdate: () => {
        trail.clear();
        trail.lineStyle(style === 'magic' ? 4 : 2.5, color, 0.55);
        trail.beginPath();
        trail.moveTo(fromX, fromY);
        trail.lineTo(orb.x, orb.y);
        trail.strokePath();
      },
    });

    this.destroyTracked(orb);
    void this.runTween({
      targets: trail,
      alpha: 0,
      duration: this.scaleMs(140),
      ease: 'Quad.easeOut',
    }).then(() => this.destroyTracked(trail));
  }

  private spawnExpandingRing(
    x: number,
    y: number,
    color: number,
    startRadius: number,
    endRadius: number,
    durationMs: number,
    lineWidth = 2.5,
  ): void {
    const ring = this.trackObject(this.scene.add.circle(x, y, startRadius, color, 0.08));
    ring.setStrokeStyle(lineWidth, color, 0.9);
    ring.setDepth(this.baseDepth + 10);
    ring.setBlendMode(Phaser.BlendModes.ADD);
    const endScale = Math.max(1, endRadius / Math.max(1, startRadius));

    void this.runTween({
      targets: ring,
      scaleX: endScale,
      scaleY: endScale,
      alpha: 0,
      duration: this.scaleMs(durationMs),
      ease: 'Cubic.easeOut',
    }).then(() => this.destroyTracked(ring));
  }

  private spawnRadialBurst(
    x: number,
    y: number,
    color: number,
    count: number,
    radius: number,
    durationMs: number,
  ): void {
    const dur = this.scaleMs(durationMs);
    for (let i = 0; i < count; i += 1) {
      const angle = (Math.PI * 2 * i) / count + ((i % 3) - 1) * 0.16;
      const dist = radius * (0.55 + ((i * 37) % 10) * 0.045);
      const dot = this.trackObject(this.scene.add.circle(x, y, i % 2 === 0 ? 3.2 : 2.2, color, 0.92));
      dot.setDepth(this.baseDepth + 16);
      dot.setBlendMode(Phaser.BlendModes.ADD);
      void this.runTween({
        targets: dot,
        x: x + Math.cos(angle) * dist,
        y: y + Math.sin(angle) * dist,
        scaleX: 0.2,
        scaleY: 0.2,
        alpha: 0,
        duration: dur,
        ease: 'Cubic.easeOut',
      }).then(() => this.destroyTracked(dot));
    }
  }

  private computePopupStagger(worldX: number, worldY: number): number {
    const bucket = `${Math.round(worldX / 36)},${Math.round(worldY / 36)}`;
    const now = this.scene.time.now;
    const prev = this.popupStackMap.get(bucket);
    if (!prev || now - prev.ts > 420) {
      this.popupStackMap.set(bucket, { count: 1, ts: now });
      return 0;
    }
    const nextCount = (prev.count % 4) + 1;
    this.popupStackMap.set(bucket, { count: nextCount, ts: now });
    return (nextCount - 1) * 22;
  }

  private scaleMs(ms: number): number {
    return Math.max(16, Math.round(ms / this.speedMultiplier));
  }

  private emitSfx(cue: CombatSfxCue): void {
    this.onSfx?.(cue);
  }

  private trackObject<T extends Phaser.GameObjects.GameObject>(obj: T): T {
    this.ephemeralObjects.add(obj);
    return obj;
  }

  private destroyTracked(obj: Phaser.GameObjects.GameObject): void {
    this.ephemeralObjects.delete(obj);
    if (obj.active) {
      obj.destroy();
    }
  }

  private runTween(config: Phaser.Types.Tweens.TweenBuilderConfig): Promise<void> {
    if (this.destroyed) {
      return Promise.resolve();
    }
    return new Promise<void>((resolve) => {
      let settled = false;
      const finish = (tween?: Phaser.Tweens.Tween): void => {
        if (tween) {
          this.activeTweens.delete(tween);
        }
        if (!settled) {
          settled = true;
          resolve();
        }
      };
      const tween = this.scene.tweens.add({
        ...config,
        onComplete: (tw, targets) => {
          config.onComplete?.(tw, targets);
          finish(tw);
        },
        onStop: (tw, targets) => {
          config.onStop?.(tw, targets);
          finish(tw);
        },
      });
      this.activeTweens.add(tween);
    });
  }

  private waitMs(ms: number): Promise<void> {
    if (this.destroyed) {
      return Promise.resolve();
    }
    return new Promise<void>((resolve) => {
      const timer = this.scene.time.delayedCall(this.scaleMs(ms), () => {
        this.activeTimers.delete(timer);
        resolve();
      });
      this.activeTimers.add(timer);
    });
  }

  private async trackAnimation(fn: () => Promise<void>): Promise<void> {
    this.activeAnimations += 1;
    try {
      await fn();
    } finally {
      this.activeAnimations = Math.max(0, this.activeAnimations - 1);
      if (this.activeAnimations === 0) {
        this.flushIdleWaiters();
      }
    }
  }

  private flushIdleWaiters(): void {
    for (const resolve of Array.from(this.idleWaiters)) {
      resolve();
    }
    this.idleWaiters.clear();
  }
}

