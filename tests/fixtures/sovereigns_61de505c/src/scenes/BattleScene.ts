import Phaser from 'phaser';
import {
  HEX_RADIUS,
  axialToWorld,
  getElementColor,
  getFactionPalette,
  structureTextureKey,
  terrainTextureKey,
  unitTextureKey,
  worldToAxial,
} from './BootScene';
import {
  asRecord,
  getTileTerrain,
  getUnitCoord,
  getUnitDefId,
  getUnitHp,
  getUnitId,
  getUnitMaxHp,
  getUnitOwnerId,
  isUnitSovereign,
  readBool,
  readNum,
  readStr,
} from '../engine/evolution';
import { isFogOfWarEnabled } from '../engine/fogOfWar';
import { getAllTiles, getAllUnits, getPlayer } from '../engine/gameState';
import {
  hexToKey,
  type CombatPrediction,
  type CombatResult,
  type GameState,
  type HexCoord,
  type HexKey,
  type PlayerId,
  type TileState,
  type UnitId,
  type UnitInstance,
} from '../types/game';

export interface BattleSceneCallbacks {
  onReady?: () => void;
  onHexClick?: (coord: HexCoord) => void;
  onHexHover?: (coord: HexCoord | null) => void;
  onHexRightClick?: (coord: HexCoord) => void;
}

export interface BattleSceneHighlights {
  selectedHex?: HexCoord | null;
  hoveredHex?: HexCoord | null;
  reachableHexes?: HexCoord[];
  attackableHexes?: HexCoord[];
  summonableHexes?: HexCoord[];
  spellTargetHexes?: HexCoord[];
  pathHexes?: HexCoord[];
}

interface TileVisual {
  key: HexKey;
  coord: HexCoord;
  worldX: number;
  worldY: number;
  terrain: string;
  sprite: Phaser.GameObjects.Image;
  structureSprite: Phaser.GameObjects.Image | null;
  beaconRing: Phaser.GameObjects.Arc | null;
  fogOverlay: Phaser.GameObjects.Polygon;
  envNode: EnvAnimNode | null;
}

interface EnvAnimNode {
  kind: 'water' | 'lava' | 'ruins';
  graphic: Phaser.GameObjects.Arc;
  phase: number;
  baseAlpha: number;
}

interface UnitVisual {
  id: UnitId;
  creatureId: string;
  container: Phaser.GameObjects.Container;
  pedestal: Phaser.GameObjects.Arc;
  sprite: Phaser.GameObjects.Image;
  crown: Phaser.GameObjects.Star | null;
  hpFill: Phaser.GameObjects.Rectangle;
  hpBg: Phaser.GameObjects.Rectangle;
  baseY: number;
  phase: number;
}

const MIN_ZOOM = 0.45;
const MAX_ZOOM = 1.85;
const DRAG_THRESHOLD_SQ = 36;
const PAN_SPEED_PX = 560;
const HEX_CORNERS: number[] = (() => {
  const pts: number[] = [];
  for (let i = 0; i < 6; i += 1) {
    const rad = (Math.PI / 180) * (60 * i - 30);
    pts.push(HEX_RADIUS * Math.cos(rad), HEX_RADIUS * Math.sin(rad));
  }
  return pts;
})();

export class BattleScene extends Phaser.Scene {
  public static readonly KEY = 'BattleScene';

  private state: GameState | null = null;
  private viewerId: PlayerId | null = null;
  private callbacks: BattleSceneCallbacks = {};
  private highlights: BattleSceneHighlights = {};

  private readonly tileVisuals = new Map<HexKey, TileVisual>();
  private readonly unitVisuals = new Map<UnitId, UnitVisual>();
  private readonly envNodes: EnvAnimNode[] = [];
  private readonly dustMotes: Phaser.GameObjects.Arc[] = [];

  private overlayGfx!: Phaser.GameObjects.Graphics;
  private pathGfx!: Phaser.GameObjects.Graphics;
  private previewGfx!: Phaser.GameObjects.Graphics;
  private previewBadge!: Phaser.GameObjects.Text;

  private boardBounds = { minX: -400, maxX: 400, minY: -300, maxY: 300 };
  private hasFittedOnce = false;
  private lastHoverKey: HexKey | null = null;

  private isDragging = false;
  private dragMoved = false;
  private dragStartX = 0;
  private dragStartY = 0;
  private camStartX = 0;
  private camStartY = 0;

  private cursors: Phaser.Types.Input.Keyboard.CursorKeys | null = null;
  private panKeys: Record<'w' | 'a' | 's' | 'd', Phaser.Input.Keyboard.Key> | null = null;

  public constructor() {
    super({ key: BattleScene.KEY });
  }

  public create(): void {
    this.cameras.main.setBackgroundColor('#0b0e17');

    this.overlayGfx = this.add.graphics().setDepth(25);
    this.pathGfx = this.add.graphics().setDepth(27);
    this.previewGfx = this.add.graphics().setDepth(52);
    this.previewBadge = this.add
      .text(0, 0, '', {
        fontFamily: 'Plus Jakarta Sans, Inter, sans-serif',
        fontSize: '13px',
        fontStyle: 'bold',
        color: '#f4f6fb',
        backgroundColor: 'rgba(11, 14, 23, 0.9)',
        padding: { x: 8, y: 4 },
      })
      .setOrigin(0.5)
      .setDepth(54)
      .setVisible(false);

    this.createAmbientDust();
    this.setupInput();

    this.scale.on(Phaser.Scale.Events.RESIZE, this.handleResize, this);
    this.events.once(Phaser.Scenes.Events.SHUTDOWN, this.destroySceneResources, this);

    if (this.state) {
      this.syncState(this.state, this.viewerId);
    }

    this.game.events.emit('battle:ready', this);
    this.callbacks.onReady?.();
  }

  public update(time: number, delta: number): void {
    const dt = delta * 0.001;
    this.updateKeyboardPan(dt);

    const t = time * 0.001;
    for (let i = 0; i < this.envNodes.length; i += 1) {
      const node = this.envNodes[i];
      const wave = Math.sin(t * (node.kind === 'lava' ? 2.4 : 1.7) + node.phase);
      node.graphic.setAlpha(node.baseAlpha + wave * 0.14);
      const s = 1 + wave * (node.kind === 'ruins' ? 0.12 : 0.07);
      node.graphic.setScale(s);
    }

    this.unitVisuals.forEach((uv) => {
      if (uv.container.visible && !this.tweens.isTweening(uv.container)) {
        uv.sprite.y = -10 + Math.sin(t * 2.2 + uv.phase) * 2.2;
      }
    });

    for (let i = 0; i < this.dustMotes.length; i += 1) {
      const mote = this.dustMotes[i];
      mote.y -= dt * (6 + (i % 4) * 2.5);
      if (mote.y < this.boardBounds.minY - 120) {
        mote.y = this.boardBounds.maxY + 120;
      }
    }
  }

  public setCallbacks(callbacks: BattleSceneCallbacks): void {
    this.callbacks = callbacks;
  }

  public syncState(state: GameState, viewerPlayerId?: PlayerId | null): void {
    this.state = state;
    if (viewerPlayerId !== undefined) {
      this.viewerId = viewerPlayerId;
    }
    if (!this.scene.isActive() || !this.overlayGfx) {
      return;
    }

    const tiles = getAllTiles(state);
    const units = getAllUnits(state);
    const mapChanged = tiles.length !== this.tileVisuals.size || !this.hasMatchingTileKeys(tiles);

    if (mapChanged) {
      this.clearBoard();
      this.buildTiles(tiles);
      this.hasFittedOnce = false;
    }

    this.updateTileStructuresAndFog(state, tiles);
    this.syncUnits(state, units);
    this.redrawOverlays();

    if (!this.hasFittedOnce && tiles.length > 0) {
      this.fitBoardToViewport();
      this.hasFittedOnce = true;
    }
  }

  public setHighlights(highlights: BattleSceneHighlights): void {
    this.highlights = { ...highlights };
    if (this.overlayGfx) {
      this.redrawOverlays();
    }
  }

  public showCombatPreview(
    attackerCoord: HexCoord,
    defenderCoord: HexCoord,
    prediction: CombatPrediction | null,
  ): void {
    if (!this.previewGfx || !this.previewBadge) {
      return;
    }
    this.previewGfx.clear();
    if (!prediction) {
      this.previewBadge.setVisible(false);
      return;
    }

    const from = axialToWorld(attackerCoord);
    const to = axialToWorld(defenderCoord);
    this.previewGfx.lineStyle(3, 0xf87171, 0.88);
    this.previewGfx.lineBetween(from.x, from.y, to.x, to.y);
    this.previewGfx.fillStyle(0xf87171, 0.92);
    this.previewGfx.fillCircle(to.x, to.y, 6);

    const rec = asRecord(prediction);
    const dmg = Math.round(
      readNum(rec, 'attackerDamage', readNum(rec, 'expectedDamage', readNum(rec, 'damage', 0))),
    );
    const counter = Math.round(
      readNum(rec, 'counterDamage', readNum(rec, 'defenderDamage', readNum(rec, 'retaliationDamage', 0))),
    );
    const lethal = readBool(rec, 'defenderLikelyKilled', readBool(rec, 'isLethal', false));

    const label = counter > 0 ? `-${dmg} HP  |  Ctr -${counter}` : `-${dmg} HP${lethal ? '  [LETHAL]' : ''}`;
    this.previewBadge.setText(label);
    this.previewBadge.setPosition((from.x + to.x) * 0.5, (from.y + to.y) * 0.5 - 24);
    this.previewBadge.setVisible(true);
  }

  public animateUnitMove(unitId: UnitId, path: HexCoord[]): Promise<void> {
    const uv = this.unitVisuals.get(unitId);
    if (!uv || path.length === 0) {
      return Promise.resolve();
    }
    return new Promise((resolve) => {
      const steps = path.map((c) => axialToWorld(c));
      let idx = 0;
      const runStep = (): void => {
        if (idx >= steps.length) {
          uv.baseY = uv.container.y;
          resolve();
          return;
        }
        const pt = steps[idx];
        idx += 1;
        this.tweens.add({
          targets: uv.container,
          x: pt.x,
          y: pt.y,
          duration: 135,
          ease: 'Sine.easeInOut',
          onComplete: runStep,
        });
      };
      runStep();
    });
  }

  public animateCombat(
    attackerId: UnitId,
    defenderId: UnitId,
    result?: Partial<CombatResult>,
  ): Promise<void> {
    const atk = this.unitVisuals.get(attackerId);
    const def = this.unitVisuals.get(defenderId);
    if (!atk || !def) {
      return Promise.resolve();
    }

    const rec = asRecord(result ?? {});
    const dmg = Math.round(
      readNum(rec, 'damageDealt', readNum(rec, 'attackerDamage', readNum(rec, 'damage', 0))),
    );
    const isCrit = readBool(rec, 'isCritical', readBool(rec, 'critical', false));
    const defeated = readBool(rec, 'defenderDefeated', readBool(rec, 'defenderKilled', false));
    const element = readStr(rec, 'element', 'physical');
    const color = getElementColor(element);

    const origX = atk.container.x;
    const origY = atk.container.y;
    const lungeX = origX + (def.container.x - origX) * 0.35;
    const lungeY = origY + (def.container.y - origY) * 0.35;

    return new Promise((resolve) => {
      this.tweens.add({
        targets: atk.container,
        x: lungeX,
        y: lungeY,
        duration: 110,
        yoyo: true,
        ease: 'Quad.easeOut',
        onYoyo: () => {
          this.spawnBurst(def.container.x, def.container.y - 8, color, isCrit ? 16 : 10);
          if (isCrit) {
            this.cameras.main.shake(160, 0.006);
          }
          if (dmg > 0) {
            this.spawnFloatingText(
              def.container.x,
              def.container.y - 34,
              isCrit ? `-${dmg}!` : `-${dmg}`,
              isCrit ? '#fbbf24' : '#f87171',
            );
          }
          if (defeated) {
            this.tweens.add({
              targets: def.container,
              alpha: 0,
              scaleX: 0.4,
              scaleY: 0.4,
              duration: 240,
              ease: 'Cubic.easeIn',
            });
          }
        },
        onComplete: () => resolve(),
      });
    });
  }

  public animateSpellCast(casterCoord: HexCoord, targetCoord: HexCoord, element = 'arcane'): Promise<void> {
    const from = axialToWorld(casterCoord);
    const to = axialToWorld(targetCoord);
    const color = getElementColor(element);

    const orb = this.add.circle(from.x, from.y - 12, 9, color, 0.95).setDepth(55);
    const ring = this.add.circle(to.x, to.y, 10, color, 0.2).setStrokeStyle(3, color, 0.9).setDepth(54);
    ring.setVisible(false);

    return new Promise((resolve) => {
      this.tweens.add({
        targets: orb,
        x: to.x,
        y: to.y - 8,
        duration: 260,
        ease: 'Cubic.easeInOut',
        onComplete: () => {
          orb.destroy();
          ring.setVisible(true);
          this.spawnBurst(to.x, to.y - 6, color, 18);
          this.tweens.add({
            targets: ring,
            scale: 4.2,
            alpha: 0,
            duration: 320,
            ease: 'Cubic.easeOut',
            onComplete: () => {
              ring.destroy();
              resolve();
            },
          });
        },
      });
    });
  }

  public animateSummon(coord: HexCoord, factionId: string): Promise<void> {
    const pos = axialToWorld(coord);
    const pal = getFactionPalette(factionId);
    const circle = this.add
      .circle(pos.x, pos.y, 12, pal.glowHex, 0.22)
      .setStrokeStyle(3, pal.accentHex, 0.95)
      .setDepth(53);
    this.spawnBurst(pos.x, pos.y, pal.glowHex, 14);

    return new Promise((resolve) => {
      this.tweens.add({
        targets: circle,
        scale: 3.4,
        alpha: 0,
        duration: 360,
        ease: 'Quad.easeOut',
        onComplete: () => {
          circle.destroy();
          resolve();
        },
      });
    });
  }

  public animateEvolution(unitId: UnitId, newCreatureId: string): Promise<void> {
    const uv = this.unitVisuals.get(unitId);
    if (!uv) {
      return Promise.resolve();
    }
    const pillar = this.add
      .rectangle(uv.container.x, uv.container.y - 24, 34, 120, 0xfbbf24, 0.45)
      .setDepth(56);
    this.spawnBurst(uv.container.x, uv.container.y - 12, 0xfbbf24, 22);
    this.spawnFloatingText(uv.container.x, uv.container.y - 52, 'EVOLVED!', '#fbbf24');

    return new Promise((resolve) => {
      this.tweens.add({
        targets: pillar,
        scaleX: 2.2,
        alpha: 0,
        duration: 480,
        ease: 'Cubic.easeOut',
        onComplete: () => {
          const texKey = unitTextureKey(newCreatureId);
          if (this.textures.exists(texKey)) {
            uv.sprite.setTexture(texKey);
            uv.creatureId = newCreatureId;
          }
          pillar.destroy();
          resolve();
        },
      });
    });
  }

  public focusHex(coord: HexCoord, immediate = false): void {
    const pt = axialToWorld(coord);
    if (immediate) {
      this.cameras.main.centerOn(pt.x, pt.y);
    } else {
      this.cameras.main.pan(pt.x, pt.y, 320, 'Sine.easeInOut', true);
    }
  }

  public fitBoardToViewport(): void {
    const cam = this.cameras.main;
    const bw = Math.max(200, this.boardBounds.maxX - this.boardBounds.minX + HEX_RADIUS * 3.5);
    const bh = Math.max(200, this.boardBounds.maxY - this.boardBounds.minY + HEX_RADIUS * 3.8);
    const zoom = Phaser.Math.Clamp(Math.min(cam.width / bw, cam.height / bh) * 0.9, MIN_ZOOM, 1.25);
    cam.setZoom(zoom);
    cam.centerOn(
      (this.boardBounds.minX + this.boardBounds.maxX) * 0.5,
      (this.boardBounds.minY + this.boardBounds.maxY) * 0.5,
    );
  }

  public zoomBy(delta: number): void {
    const cam = this.cameras.main;
    cam.setZoom(Phaser.Math.Clamp(cam.zoom + delta, MIN_ZOOM, MAX_ZOOM));
  }

  public resetCamera(): void {
    this.fitBoardToViewport();
  }

  private hasMatchingTileKeys(tiles: TileState[]): boolean {
    for (let i = 0; i < tiles.length; i += 1) {
      const rec = asRecord(tiles[i]);
      const coord = asRecord(rec.coord ?? rec);
      const key = hexToKey({ q: readNum(coord, 'q', 0), r: readNum(coord, 'r', 0) });
      if (!this.tileVisuals.has(key)) {
        return false;
      }
    }
    return true;
  }

  private buildTiles(tiles: TileState[]): void {
    let minX = Number.POSITIVE_INFINITY;
    let maxX = Number.NEGATIVE_INFINITY;
    let minY = Number.POSITIVE_INFINITY;
    let maxY = Number.NEGATIVE_INFINITY;

    for (const tile of tiles) {
      const rec = asRecord(tile);
      const coordRec = asRecord(rec.coord ?? rec);
      const coord: HexCoord = { q: readNum(coordRec, 'q', 0), r: readNum(coordRec, 'r', 0) };
      const key = hexToKey(coord);
      const pos = axialToWorld(coord);
      const terrain = getTileTerrain(tile).toLowerCase();

      minX = Math.min(minX, pos.x);
      maxX = Math.max(maxX, pos.x);
      minY = Math.min(minY, pos.y);
      maxY = Math.max(maxY, pos.y);

      const texKey = this.textures.exists(terrainTextureKey(terrain))
        ? terrainTextureKey(terrain)
        : terrainTextureKey('grassland');
      const sprite = this.add.image(pos.x, pos.y, texKey).setDepth(10);

      const fogOverlay = this.add
        .polygon(pos.x, pos.y, HEX_CORNERS, 0x070a12, 0)
        .setOrigin(0, 0)
        .setDepth(40);

      const envNode = this.createEnvAnimNode(terrain, pos.x, pos.y, coord.q * 0.7 + coord.r * 1.1);

      this.tileVisuals.set(key, {
        key,
        coord,
        worldX: pos.x,
        worldY: pos.y,
        terrain,
        sprite,
        structureSprite: null,
        beaconRing: null,
        fogOverlay,
        envNode,
      });
    }

    if (Number.isFinite(minX)) {
      this.boardBounds = { minX, maxX, minY, maxY };
    }
  }

  private createEnvAnimNode(terrain: string, x: number, y: number, phase: number): EnvAnimNode | null {
    if (terrain.includes('water')) {
      const g = this.add.circle(x, y, 22, 0x38bdf8, 0.16).setDepth(15);
      const node: EnvAnimNode = { kind: 'water', graphic: g, phase, baseAlpha: 0.16 };
      this.envNodes.push(node);
      return node;
    }
    if (terrain.includes('lava')) {
      const g = this.add.circle(x, y, 20, 0xf97316, 0.24).setDepth(15);
      const node: EnvAnimNode = { kind: 'lava', graphic: g, phase, baseAlpha: 0.24 };
      this.envNodes.push(node);
      return node;
    }
    if (terrain.includes('ruin')) {
      const g = this.add.circle(x, y, 18, 0x818cf8, 0.22).setDepth(15);
      const node: EnvAnimNode = { kind: 'ruins', graphic: g, phase, baseAlpha: 0.22 };
      this.envNodes.push(node);
      return node;
    }
    return null;
  }

  private updateTileStructuresAndFog(state: GameState, tiles: TileState[]): void {
    const fogEnabled = isFogOfWarEnabled(state) && Boolean(this.viewerId);

    for (const tile of tiles) {
      const rec = asRecord(tile);
      const coordRec = asRecord(rec.coord ?? rec);
      const key = hexToKey({ q: readNum(coordRec, 'q', 0), r: readNum(coordRec, 'r', 0) });
      const tv = this.tileVisuals.get(key);
      if (!tv) {
        continue;
      }

      const structRec = asRecord(rec.structure);
      const structType = readStr(structRec, 'type', readStr(rec, 'structureType', '')).toLowerCase();
      const ownerId = readStr(structRec, 'ownerId', readStr(rec, 'structureOwnerId', ''));

      if (structType && structType !== 'none') {
        const sKey = structureTextureKey(structType);
        if (!tv.structureSprite && this.textures.exists(sKey)) {
          tv.structureSprite = this.add.image(tv.worldX, tv.worldY - 4, sKey).setDepth(20);
        }
        const ownerPlayer = ownerId ? getPlayer(state, ownerId) : null;
        const factionId = ownerPlayer ? readStr(asRecord(ownerPlayer), 'factionId', '') : '';
        const ringColor = factionId ? getFactionPalette(factionId).glowHex : 0x94a3b8;
        if (!tv.beaconRing) {
          tv.beaconRing = this.add
            .circle(tv.worldX, tv.worldY + 4, 24, ringColor, 0.12)
            .setStrokeStyle(2.5, ringColor, 0.85)
            .setDepth(19);
        } else {
          tv.beaconRing.setStrokeStyle(2.5, ringColor, 0.85);
          tv.beaconRing.setFillStyle(ringColor, 0.12);
        }
      }

      if (!fogEnabled || !this.viewerId) {
        tv.fogOverlay.setFillStyle(0x070a12, 0);
      } else {
        const vis = this.readTileVisibility(state, this.viewerId, key);
        const alpha = vis === 'visible' ? 0 : vis === 'explored' ? 0.48 : 0.88;
        tv.fogOverlay.setFillStyle(0x070a12, alpha);
      }
    }
  }

  private readTileVisibility(state: GameState, viewerId: PlayerId, key: HexKey): 'visible' | 'explored' | 'hidden' {
    const fogRoot = asRecord(asRecord(state).fogOfWar);
    const playerFog = asRecord(fogRoot[viewerId]);
    const visible = playerFog.visible ?? playerFog.visibleHexes;
    const explored = playerFog.explored ?? playerFog.exploredHexes;

    if (this.collectionHasKey(visible, key)) {
      return 'visible';
    }
    if (this.collectionHasKey(explored, key)) {
      return 'explored';
    }
    return 'hidden';
  }

  private collectionHasKey(collection: unknown, key: string): boolean {
    if (collection instanceof Set) {
      return collection.has(key);
    }
    if (Array.isArray(collection)) {
      return collection.includes(key);
    }
    if (collection && typeof collection === 'object') {
      return Boolean((collection as Record<string, unknown>)[key]);
    }
    return false;
  }

  private syncUnits(state: GameState, units: UnitInstance[]): void {
    const seen = new Set<UnitId>();
    const fogEnabled = isFogOfWarEnabled(state) && Boolean(this.viewerId);

    for (const unit of units) {
      const id = getUnitId(unit);
      const hp = getUnitHp(unit);
      if (hp <= 0) {
        continue;
      }
      seen.add(id);
      const coord = getUnitCoord(unit);
      const key = hexToKey(coord);
      const pos = axialToWorld(coord);
      const ownerId = getUnitOwnerId(unit);
      const owner = getPlayer(state, ownerId);
      const factionId = owner ? readStr(asRecord(owner), 'factionId', 'ember_dominion') : 'ember_dominion';
      const pal = getFactionPalette(factionId);
      const creatureId = getUnitDefId(unit);
      const maxHp = Math.max(1, getUnitMaxHp(unit));
      const ratio = Phaser.Math.Clamp(hp / maxHp, 0, 1);
      const rec = asRecord(unit);
      const exhausted = readBool(rec, 'hasActed', false) && readBool(rec, 'hasMoved', false);

      let uv = this.unitVisuals.get(id);
      if (!uv) {
        const container = this.add.container(pos.x, pos.y).setDepth(30);
        const pedestal = this.add
          .circle(0, 12, 26, pal.accentHex, 0.24)
          .setStrokeStyle(3, pal.glowHex, 0.95);
        const texKey = this.textures.exists(unitTextureKey(creatureId))
          ? unitTextureKey(creatureId)
          : terrainTextureKey('magical_ruins');
        const sprite = this.add.image(0, -10, texKey).setScale(0.76);
        const crown = isUnitSovereign(unit)
          ? this.add.star(0, -44, 5, 4, 9, 0xfbbf24, 1).setStrokeStyle(1.5, 0x0b0e17)
          : null;
        const hpBg = this.add.rectangle(0, 28, 46, 6, 0x0b0e17, 0.92).setStrokeStyle(1, 0xd4af37, 0.55);
        const hpFill = this.add.rectangle(-22, 28, 44 * ratio, 4, pal.glowHex, 1).setOrigin(0, 0.5);

        container.add(crown ? [pedestal, sprite, crown, hpBg, hpFill] : [pedestal, sprite, hpBg, hpFill]);
        uv = {
          id,
          creatureId,
          container,
          pedestal,
          sprite,
          crown,
          hpFill,
          hpBg,
          baseY: pos.y,
          phase: (coord.q * 1.3 + coord.r * 0.9) % 6.28,
        };
        this.unitVisuals.set(id, uv);
      } else {
        if (!this.tweens.isTweening(uv.container)) {
          uv.container.setPosition(pos.x, pos.y);
          uv.baseY = pos.y;
        }
        if (uv.creatureId !== creatureId && this.textures.exists(unitTextureKey(creatureId))) {
          uv.sprite.setTexture(unitTextureKey(creatureId));
          uv.creatureId = creatureId;
        }
        uv.hpFill.width = 44 * ratio;
        uv.hpFill.setFillStyle(ratio > 0.35 ? pal.glowHex : 0xef4444, 1);
      }

      const visible = !fogEnabled || ownerId === this.viewerId || this.readTileVisibility(state, this.viewerId!, key) === 'visible';
      uv.container.setVisible(visible);
      uv.container.setAlpha(exhausted ? 0.68 : 1);
      uv.container.setScale(1);
    }

    this.unitVisuals.forEach((uv, id) => {
      if (!seen.has(id)) {
        uv.container.destroy();
        this.unitVisuals.delete(id);
      }
    });
  }

  private redrawOverlays(): void {
    this.overlayGfx.clear();
    this.pathGfx.clear();

    for (const c of this.highlights.reachableHexes ?? []) {
      this.drawHexHighlight(this.overlayGfx, c, 0x38bdf8, 0.18, 0.85, 2.5);
    }
    for (const c of this.highlights.summonableHexes ?? []) {
      this.drawHexHighlight(this.overlayGfx, c, 0xfbbf24, 0.2, 0.9, 2.6);
    }
    for (const c of this.highlights.spellTargetHexes ?? []) {
      this.drawHexHighlight(this.overlayGfx, c, 0xc084fc, 0.22, 0.9, 2.6);
    }
    for (const c of this.highlights.attackableHexes ?? []) {
      this.drawHexHighlight(this.overlayGfx, c, 0xef4444, 0.24, 0.95, 3);
    }
    if (this.highlights.selectedHex) {
      this.drawHexHighlight(this.overlayGfx, this.highlights.selectedHex, 0xd4af37, 0.14, 1, 3.5);
    }
    if (this.highlights.hoveredHex) {
      this.drawHexHighlight(this.overlayGfx, this.highlights.hoveredHex, 0xf4f6fb, 0.08, 0.72, 2);
    }

    const path = this.highlights.pathHexes ?? [];
    if (path.length >= 2) {
      this.pathGfx.lineStyle(4, 0x38bdf8, 0.85);
      const start = axialToWorld(path[0]);
      this.pathGfx.beginPath();
      this.pathGfx.moveTo(start.x, start.y);
      for (let i = 1; i < path.length; i += 1) {
        const p = axialToWorld(path[i]);
        this.pathGfx.lineTo(p.x, p.y);
      }
      this.pathGfx.strokePath();
      for (let i = 1; i < path.length; i += 1) {
        const p = axialToWorld(path[i]);
        this.pathGfx.fillStyle(0xf4f6fb, 0.9);
        this.pathGfx.fillCircle(p.x, p.y, i === path.length - 1 ? 6 : 3.5);
      }
    }
  }

  private drawHexHighlight(
    gfx: Phaser.GameObjects.Graphics,
    coord: HexCoord,
    color: number,
    fillAlpha: number,
    strokeAlpha: number,
    lineWidth: number,
  ): void {
    const pos = axialToWorld(coord);
    const r = HEX_RADIUS - 4;
    gfx.fillStyle(color, fillAlpha);
    gfx.lineStyle(lineWidth, color, strokeAlpha);
    gfx.beginPath();
    for (let i = 0; i < 6; i += 1) {
      const rad = (Math.PI / 180) * (60 * i - 30);
      const px = pos.x + r * Math.cos(rad);
      const py = pos.y + r * Math.sin(rad);
      if (i === 0) gfx.moveTo(px, py);
      else gfx.lineTo(px, py);
    }
    gfx.closePath();
    gfx.fillPath();
    gfx.strokePath();
  }

  private spawnBurst(x: number, y: number, color: number, count: number): void {
    for (let i = 0; i < count; i += 1) {
      const angle = (Math.PI * 2 * i) / count;
      const dist = 24 + (i % 3) * 14;
      const p = this.add.circle(x, y, 3.2, color, 0.95).setDepth(58);
      this.tweens.add({
        targets: p,
        x: x + Math.cos(angle) * dist,
        y: y + Math.sin(angle) * dist,
        alpha: 0,
        scale: 0.2,
        duration: 300,
        ease: 'Quad.easeOut',
        onComplete: () => p.destroy(),
      });
    }
  }

  private spawnFloatingText(x: number, y: number, text: string, color: string): void {
    const label = this.add
      .text(x, y, text, {
        fontFamily: 'Cinzel, Georgia, serif',
        fontSize: '18px',
        fontStyle: 'bold',
        color,
        stroke: '#0b0e17',
        strokeThickness: 4,
      })
      .setOrigin(0.5)
      .setDepth(60);
    this.tweens.add({
      targets: label,
      y: y - 34,
      alpha: 0,
      duration: 720,
      ease: 'Cubic.easeOut',
      onComplete: () => label.destroy(),
    });
  }

  private createAmbientDust(): void {
    for (let i = 0; i < 24; i += 1) {
      const mote = this.add
        .circle(((i * 97) % 1200) - 600, ((i * 61) % 800) - 400, 1.8, 0xd4af37, 0.22)
        .setDepth(4);
      this.dustMotes.push(mote);
    }
  }

  private setupInput(): void {
    this.input.mouse?.disableContextMenu();
    if (this.input.keyboard) {
      this.cursors = this.input.keyboard.createCursorKeys();
      this.panKeys = {
        w: this.input.keyboard.addKey(Phaser.Input.Keyboard.KeyCodes.W),
        a: this.input.keyboard.addKey(Phaser.Input.Keyboard.KeyCodes.A),
        s: this.input.keyboard.addKey(Phaser.Input.Keyboard.KeyCodes.S),
        d: this.input.keyboard.addKey(Phaser.Input.Keyboard.KeyCodes.D),
      };
    }

    this.input.on('pointerdown', (pointer: Phaser.Input.Pointer) => {
      this.isDragging = true;
      this.dragMoved = false;
      this.dragStartX = pointer.x;
      this.dragStartY = pointer.y;
      this.camStartX = this.cameras.main.scrollX;
      this.camStartY = this.cameras.main.scrollY;
    });

    this.input.on('pointermove', (pointer: Phaser.Input.Pointer) => {
      if (this.isDragging && (pointer.leftButtonDown() || pointer.rightButtonDown() || pointer.middleButtonDown())) {
        const dx = pointer.x - this.dragStartX;
        const dy = pointer.y - this.dragStartY;
        if (dx * dx + dy * dy > DRAG_THRESHOLD_SQ) {
          this.dragMoved = true;
        }
        if (this.dragMoved) {
          const cam = this.cameras.main;
          cam.scrollX = this.camStartX - dx / cam.zoom;
          cam.scrollY = this.camStartY - dy / cam.zoom;
          return;
        }
      }
      const coord = worldToAxial(pointer.worldX, pointer.worldY);
      const key = hexToKey(coord);
      if (key !== this.lastHoverKey) {
        this.lastHoverKey = key;
        const valid = this.tileVisuals.has(key) ? coord : null;
        this.highlights.hoveredHex = valid;
        this.redrawOverlays();
        this.callbacks.onHexHover?.(valid);
      }
    });

    this.input.on('pointerup', (pointer: Phaser.Input.Pointer) => {
      const wasDrag = this.dragMoved;
      this.isDragging = false;
      this.dragMoved = false;
      if (wasDrag) {
        return;
      }
      const coord = worldToAxial(pointer.worldX, pointer.worldY);
      if (!this.tileVisuals.has(hexToKey(coord))) {
        return;
      }
      if (pointer.rightButtonReleased()) {
        this.callbacks.onHexRightClick?.(coord);
      } else {
        this.callbacks.onHexClick?.(coord);
      }
    });

    this.input.on('wheel', (_p: Phaser.Input.Pointer, _go: unknown, _dx: number, dy: number) => {
      this.zoomBy(dy > 0 ? -0.1 : 0.1);
    });
  }

  private updateKeyboardPan(dt: number): void {
    if (!this.cursors && !this.panKeys) {
      return;
    }
    let vx = 0;
    let vy = 0;
    if (this.cursors?.left.isDown || this.panKeys?.a.isDown) vx -= 1;
    if (this.cursors?.right.isDown || this.panKeys?.d.isDown) vx += 1;
    if (this.cursors?.up.isDown || this.panKeys?.w.isDown) vy -= 1;
    if (this.cursors?.down.isDown || this.panKeys?.s.isDown) vy += 1;
    if (vx !== 0 || vy !== 0) {
      const cam = this.cameras.main;
      cam.scrollX += (vx * PAN_SPEED_PX * dt) / cam.zoom;
      cam.scrollY += (vy * PAN_SPEED_PX * dt) / cam.zoom;
    }
  }

  private handleResize(): void {
    if (this.tileVisuals.size > 0 && !this.hasFittedOnce) {
      this.fitBoardToViewport();
      this.hasFittedOnce = true;
    }
  }

  private clearBoard(): void {
    this.tileVisuals.forEach((tv) => {
      tv.sprite.destroy();
      tv.structureSprite?.destroy();
      tv.beaconRing?.destroy();
      tv.fogOverlay.destroy();
      tv.envNode?.graphic.destroy();
    });
    this.tileVisuals.clear();
    this.envNodes.length = 0;

    this.unitVisuals.forEach((uv) => uv.container.destroy());
    this.unitVisuals.clear();
  }

  private destroySceneResources(): void {
    this.scale.off(Phaser.Scale.Events.RESIZE, this.handleResize, this);
    this.clearBoard();
    for (const m of this.dustMotes) {
      m.destroy();
    }
    this.dustMotes.length = 0;
  }
}

