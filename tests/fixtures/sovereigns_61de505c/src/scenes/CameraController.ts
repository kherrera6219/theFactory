import Phaser from 'phaser';
import type { HexCoord } from '../types/game';
import { axialToWorld } from './BootScene';

export interface WorldBounds {
  minX: number;
  minY: number;
  maxX: number;
  maxY: number;
}

export interface CameraViewportRect {
  x: number;
  y: number;
  width: number;
  height: number;
  zoom: number;
  centerX: number;
  centerY: number;
}

export interface CameraFocusOptions {
  zoom?: number;
  immediate?: boolean;
}

export interface CameraControllerOptions {
  minZoom?: number;
  maxZoom?: number;
  defaultZoom?: number;
  zoomStep?: number;
  zoomLerp?: number;
  panLerp?: number;
  keyboardPanSpeed?: number;
  dragThreshold?: number;
  padding?: number;
}

interface KeyboardBindings {
  up: Phaser.Input.Keyboard.Key;
  down: Phaser.Input.Keyboard.Key;
  left: Phaser.Input.Keyboard.Key;
  right: Phaser.Input.Keyboard.Key;
  w: Phaser.Input.Keyboard.Key;
  a: Phaser.Input.Keyboard.Key;
  s: Phaser.Input.Keyboard.Key;
  d: Phaser.Input.Keyboard.Key;
  zoomIn: Phaser.Input.Keyboard.Key;
  zoomOut: Phaser.Input.Keyboard.Key;
}

const DEFAULT_OPTIONS: Required<CameraControllerOptions> = {
  minZoom: 0.45,
  maxZoom: 1.85,
  defaultZoom: 1.0,
  zoomStep: 0.14,
  zoomLerp: 0.22,
  panLerp: 0.2,
  keyboardPanSpeed: 760,
  dragThreshold: 6,
  padding: 240,
};

export class CameraController {
  private readonly scene: Phaser.Scene;
  private readonly camera: Phaser.Cameras.Scene2D.Camera;
  private readonly options: Required<CameraControllerOptions>;

  private bounds: WorldBounds = {
    minX: -900,
    minY: -700,
    maxX: 900,
    maxY: 700,
  };
  private boundsPadding: number;

  private currentCenterX = 0;
  private currentCenterY = 0;
  private targetCenterX = 0;
  private targetCenterY = 0;
  private currentZoom: number;
  private targetZoom: number;

  private inputEnabled = true;
  private isPointerDown = false;
  private activePointerId = -1;
  private pointerDownX = 0;
  private pointerDownY = 0;
  private lastPointerX = 0;
  private lastPointerY = 0;
  private dragging = false;
  private lastGestureWasDrag = false;

  private keys: KeyboardBindings | null = null;
  private destroyed = false;

  private readonly viewportCache: CameraViewportRect = {
    x: 0,
    y: 0,
    width: 0,
    height: 0,
    zoom: 1,
    centerX: 0,
    centerY: 0,
  };

  private readonly onPointerDownBound: (pointer: Phaser.Input.Pointer) => void;
  private readonly onPointerMoveBound: (pointer: Phaser.Input.Pointer) => void;
  private readonly onPointerUpBound: (pointer: Phaser.Input.Pointer) => void;
  private readonly onWheelBound: (
    pointer: Phaser.Input.Pointer,
    currentlyOver: Phaser.GameObjects.GameObject[],
    deltaX: number,
    deltaY: number,
    deltaZ: number,
  ) => void;
  private readonly onResizeBound: () => void;

  public constructor(scene: Phaser.Scene, options: CameraControllerOptions = {}) {
    this.scene = scene;
    this.camera = scene.cameras.main;
    this.options = {
      ...DEFAULT_OPTIONS,
      ...options,
    };
    this.boundsPadding = this.options.padding;
    this.currentZoom = Phaser.Math.Clamp(
      this.options.defaultZoom,
      this.options.minZoom,
      this.options.maxZoom,
    );
    this.targetZoom = this.currentZoom;

    this.currentCenterX = this.camera.scrollX + this.camera.width * 0.5;
    this.currentCenterY = this.camera.scrollY + this.camera.height * 0.5;
    this.targetCenterX = this.currentCenterX;
    this.targetCenterY = this.currentCenterY;

    this.camera.setZoom(this.currentZoom);
    this.camera.setRoundPixels(false);

    this.onPointerDownBound = this.handlePointerDown.bind(this);
    this.onPointerMoveBound = this.handlePointerMove.bind(this);
    this.onPointerUpBound = this.handlePointerUp.bind(this);
    this.onWheelBound = this.handleWheel.bind(this);
    this.onResizeBound = this.handleResize.bind(this);

    this.bindInput();
  }

  public setWorldBounds(bounds: WorldBounds, padding = this.options.padding): void {
    this.bounds = {
      minX: Math.min(bounds.minX, bounds.maxX),
      minY: Math.min(bounds.minY, bounds.maxY),
      maxX: Math.max(bounds.minX, bounds.maxX),
      maxY: Math.max(bounds.minY, bounds.maxY),
    };
    this.boundsPadding = Math.max(0, padding);
    this.clampTargets();
    this.clampCurrent();
    this.applyCameraTransform();
  }

  public fitBounds(bounds: WorldBounds, immediate = true): void {
    this.setWorldBounds(bounds, this.boundsPadding);
    const worldW = Math.max(1, this.bounds.maxX - this.bounds.minX + this.boundsPadding);
    const worldH = Math.max(1, this.bounds.maxY - this.bounds.minY + this.boundsPadding);
    const viewW = Math.max(1, this.camera.width);
    const viewH = Math.max(1, this.camera.height);

    const fitZoom = Math.min(viewW / worldW, viewH / worldH) * 0.92;
    const clampedZoom = Phaser.Math.Clamp(fitZoom, this.options.minZoom, this.options.maxZoom);
    const centerX = (this.bounds.minX + this.bounds.maxX) * 0.5;
    const centerY = (this.bounds.minY + this.bounds.maxY) * 0.5;

    this.focusOnWorld(centerX, centerY, { zoom: clampedZoom, immediate });
  }

  public focusOnWorld(x: number, y: number, options: CameraFocusOptions = {}): void {
    this.targetCenterX = x;
    this.targetCenterY = y;
    if (typeof options.zoom === 'number' && Number.isFinite(options.zoom)) {
      this.targetZoom = Phaser.Math.Clamp(options.zoom, this.options.minZoom, this.options.maxZoom);
    }
    this.clampTargets();

    if (options.immediate) {
      this.currentCenterX = this.targetCenterX;
      this.currentCenterY = this.targetCenterY;
      this.currentZoom = this.targetZoom;
      this.applyCameraTransform();
    }
  }

  public focusOnHex(coord: HexCoord, options: CameraFocusOptions = {}): void {
    const world = axialToWorld(coord);
    this.focusOnWorld(world.x, world.y, options);
  }

  public panBy(dx: number, dy: number, immediate = false): void {
    this.targetCenterX += dx;
    this.targetCenterY += dy;
    this.clampTargets();
    if (immediate) {
      this.currentCenterX = this.targetCenterX;
      this.currentCenterY = this.targetCenterY;
      this.applyCameraTransform();
    }
  }

  public setZoom(
    zoom: number,
    immediate = false,
    anchorScreenX?: number,
    anchorScreenY?: number,
  ): void {
    const nextZoom = Phaser.Math.Clamp(zoom, this.options.minZoom, this.options.maxZoom);
    if (Math.abs(nextZoom - this.targetZoom) < 0.0001) {
      return;
    }

    if (typeof anchorScreenX === 'number' && typeof anchorScreenY === 'number') {
      const halfW = this.camera.width * 0.5;
      const halfH = this.camera.height * 0.5;
      const anchorWorldX = this.targetCenterX + (anchorScreenX - halfW) / this.targetZoom;
      const anchorWorldY = this.targetCenterY + (anchorScreenY - halfH) / this.targetZoom;
      this.targetCenterX = anchorWorldX - (anchorScreenX - halfW) / nextZoom;
      this.targetCenterY = anchorWorldY - (anchorScreenY - halfH) / nextZoom;
    }

    this.targetZoom = nextZoom;
    this.clampTargets();

    if (immediate) {
      this.currentZoom = this.targetZoom;
      this.currentCenterX = this.targetCenterX;
      this.currentCenterY = this.targetCenterY;
      this.applyCameraTransform();
    }
  }

  public zoomIn(step = this.options.zoomStep): void {
    this.setZoom(this.targetZoom * (1 + step), false);
  }

  public zoomOut(step = this.options.zoomStep): void {
    this.setZoom(this.targetZoom / (1 + step), false);
  }

  public resetZoom(immediate = false): void {
    this.setZoom(this.options.defaultZoom, immediate);
  }

  public shake(durationMs = 160, intensity = 0.0045): void {
    if (this.destroyed) {
      return;
    }
    this.camera.shake(durationMs, intensity, false);
  }

  public setInputEnabled(enabled: boolean): void {
    this.inputEnabled = enabled;
    if (!enabled) {
      this.isPointerDown = false;
      this.activePointerId = -1;
      this.dragging = false;
    }
  }

  public isPointerDragging(): boolean {
    return this.dragging;
  }

  public consumeDragFlag(): boolean {
    const wasDrag = this.lastGestureWasDrag;
    this.lastGestureWasDrag = false;
    return wasDrag;
  }

  public getZoom(): number {
    return this.currentZoom;
  }

  public getBounds(): WorldBounds {
    return { ...this.bounds };
  }

  public getWorldPoint(screenX: number, screenY: number): { x: number; y: number } {
    const pt = this.camera.getWorldPoint(screenX, screenY);
    return { x: pt.x, y: pt.y };
  }

  public getViewportRect(): CameraViewportRect {
    const invZoom = 1 / Math.max(0.01, this.currentZoom);
    const width = this.camera.width * invZoom;
    const height = this.camera.height * invZoom;
    this.viewportCache.x = this.currentCenterX - width * 0.5;
    this.viewportCache.y = this.currentCenterY - height * 0.5;
    this.viewportCache.width = width;
    this.viewportCache.height = height;
    this.viewportCache.zoom = this.currentZoom;
    this.viewportCache.centerX = this.currentCenterX;
    this.viewportCache.centerY = this.currentCenterY;
    return this.viewportCache;
  }

  public update(deltaMs: number): void {
    if (this.destroyed) {
      return;
    }

    const dtSec = Math.min(0.05, Math.max(0.001, deltaMs / 1000));

    if (this.inputEnabled && this.keys && !this.isDomInputFocused()) {
      let moveX = 0;
      let moveY = 0;
      if (this.keys.left.isDown || this.keys.a.isDown) moveX -= 1;
      if (this.keys.right.isDown || this.keys.d.isDown) moveX += 1;
      if (this.keys.up.isDown || this.keys.w.isDown) moveY -= 1;
      if (this.keys.down.isDown || this.keys.s.isDown) moveY += 1;

      if (moveX !== 0 || moveY !== 0) {
        const invLen = moveX !== 0 && moveY !== 0 ? 0.70710678 : 1;
        const speed = (this.options.keyboardPanSpeed / this.currentZoom) * dtSec;
        this.targetCenterX += moveX * invLen * speed;
        this.targetCenterY += moveY * invLen * speed;
        this.clampTargets();
      }

      if (this.keys.zoomIn.isDown) {
        this.setZoom(this.targetZoom * (1 + 0.9 * dtSec), false);
      } else if (this.keys.zoomOut.isDown) {
        this.setZoom(this.targetZoom / (1 + 0.9 * dtSec), false);
      }
    }

    const frameScale = dtSec * 60;
    const panAlpha = 1 - Math.pow(1 - this.options.panLerp, frameScale);
    const zoomAlpha = 1 - Math.pow(1 - this.options.zoomLerp, frameScale);

    this.currentCenterX += (this.targetCenterX - this.currentCenterX) * panAlpha;
    this.currentCenterY += (this.targetCenterY - this.currentCenterY) * panAlpha;
    this.currentZoom += (this.targetZoom - this.currentZoom) * zoomAlpha;

    if (Math.abs(this.targetCenterX - this.currentCenterX) < 0.05) {
      this.currentCenterX = this.targetCenterX;
    }
    if (Math.abs(this.targetCenterY - this.currentCenterY) < 0.05) {
      this.currentCenterY = this.targetCenterY;
    }
    if (Math.abs(this.targetZoom - this.currentZoom) < 0.0005) {
      this.currentZoom = this.targetZoom;
    }

    this.clampCurrent();
    this.applyCameraTransform();
  }

  public destroy(): void {
    if (this.destroyed) {
      return;
    }
    this.destroyed = true;

    this.scene.input.off('pointerdown', this.onPointerDownBound);
    this.scene.input.off('pointermove', this.onPointerMoveBound);
    this.scene.input.off('pointerup', this.onPointerUpBound);
    this.scene.input.off('pointerupoutside', this.onPointerUpBound);
    this.scene.input.off('wheel', this.onWheelBound);
    this.scene.scale.off('resize', this.onResizeBound);

    if (this.keys && this.scene.input.keyboard) {
      this.scene.input.keyboard.removeKey(this.keys.up, false);
      this.scene.input.keyboard.removeKey(this.keys.down, false);
      this.scene.input.keyboard.removeKey(this.keys.left, false);
      this.scene.input.keyboard.removeKey(this.keys.right, false);
      this.scene.input.keyboard.removeKey(this.keys.w, false);
      this.scene.input.keyboard.removeKey(this.keys.a, false);
      this.scene.input.keyboard.removeKey(this.keys.s, false);
      this.scene.input.keyboard.removeKey(this.keys.d, false);
      this.scene.input.keyboard.removeKey(this.keys.zoomIn, false);
      this.scene.input.keyboard.removeKey(this.keys.zoomOut, false);
    }
    this.keys = null;
  }

  private bindInput(): void {
    this.scene.input.on('pointerdown', this.onPointerDownBound);
    this.scene.input.on('pointermove', this.onPointerMoveBound);
    this.scene.input.on('pointerup', this.onPointerUpBound);
    this.scene.input.on('pointerupoutside', this.onPointerUpBound);
    this.scene.input.on('wheel', this.onWheelBound);
    this.scene.scale.on('resize', this.onResizeBound);

    const kb = this.scene.input.keyboard;
    if (kb) {
      this.keys = {
        up: kb.addKey(Phaser.Input.Keyboard.KeyCodes.UP, false),
        down: kb.addKey(Phaser.Input.Keyboard.KeyCodes.DOWN, false),
        left: kb.addKey(Phaser.Input.Keyboard.KeyCodes.LEFT, false),
        right: kb.addKey(Phaser.Input.Keyboard.KeyCodes.RIGHT, false),
        w: kb.addKey(Phaser.Input.Keyboard.KeyCodes.W, false),
        a: kb.addKey(Phaser.Input.Keyboard.KeyCodes.A, false),
        s: kb.addKey(Phaser.Input.Keyboard.KeyCodes.S, false),
        d: kb.addKey(Phaser.Input.Keyboard.KeyCodes.D, false),
        zoomIn: kb.addKey(Phaser.Input.Keyboard.KeyCodes.PLUS, false),
        zoomOut: kb.addKey(Phaser.Input.Keyboard.KeyCodes.MINUS, false),
      };
    }
  }

  private handlePointerDown(pointer: Phaser.Input.Pointer): void {
    if (!this.inputEnabled || this.destroyed) {
      return;
    }
    if (!pointer.leftButtonDown() && !pointer.middleButtonDown() && !pointer.rightButtonDown()) {
      return;
    }
    this.isPointerDown = true;
    this.activePointerId = pointer.id;
    this.pointerDownX = pointer.x;
    this.pointerDownY = pointer.y;
    this.lastPointerX = pointer.x;
    this.lastPointerY = pointer.y;
    this.dragging = false;
    this.lastGestureWasDrag = false;
  }

  private handlePointerMove(pointer: Phaser.Input.Pointer): void {
    if (!this.inputEnabled || !this.isPointerDown || pointer.id !== this.activePointerId) {
      return;
    }
    if (!pointer.isDown) {
      this.handlePointerUp(pointer);
      return;
    }

    const totalDx = pointer.x - this.pointerDownX;
    const totalDy = pointer.y - this.pointerDownY;
    if (!this.dragging) {
      if (Math.hypot(totalDx, totalDy) < this.options.dragThreshold) {
        return;
      }
      this.dragging = true;
      this.lastGestureWasDrag = true;
    }

    const deltaX = (pointer.x - this.lastPointerX) / Math.max(0.01, this.currentZoom);
    const deltaY = (pointer.y - this.lastPointerY) / Math.max(0.01, this.currentZoom);
    this.lastPointerX = pointer.x;
    this.lastPointerY = pointer.y;

    this.targetCenterX -= deltaX;
    this.targetCenterY -= deltaY;
    this.currentCenterX -= deltaX;
    this.currentCenterY -= deltaY;
    this.clampTargets();
    this.clampCurrent();
    this.applyCameraTransform();
  }

  private handlePointerUp(pointer: Phaser.Input.Pointer): void {
    if (pointer.id !== this.activePointerId) {
      return;
    }
    this.isPointerDown = false;
    this.activePointerId = -1;
    this.dragging = false;
  }

  private handleWheel(
    pointer: Phaser.Input.Pointer,
    _currentlyOver: Phaser.GameObjects.GameObject[],
    _deltaX: number,
    deltaY: number,
  ): void {
    if (!this.inputEnabled || this.destroyed || deltaY === 0) {
      return;
    }
    const direction = deltaY > 0 ? -1 : 1;
    const factor = direction > 0 ? 1 + this.options.zoomStep : 1 / (1 + this.options.zoomStep);
    this.setZoom(this.targetZoom * factor, false, pointer.x, pointer.y);
  }

  private handleResize(): void {
    if (this.destroyed) {
      return;
    }
    this.clampTargets();
    this.clampCurrent();
    this.applyCameraTransform();
  }

  private clampTargets(): void {
    const minX = this.bounds.minX - this.boundsPadding;
    const maxX = this.bounds.maxX + this.boundsPadding;
    const minY = this.bounds.minY - this.boundsPadding;
    const maxY = this.bounds.maxY + this.boundsPadding;
    this.targetCenterX = Phaser.Math.Clamp(this.targetCenterX, minX, maxX);
    this.targetCenterY = Phaser.Math.Clamp(this.targetCenterY, minY, maxY);
  }

  private clampCurrent(): void {
    const minX = this.bounds.minX - this.boundsPadding;
    const maxX = this.bounds.maxX + this.boundsPadding;
    const minY = this.bounds.minY - this.boundsPadding;
    const maxY = this.bounds.maxY + this.boundsPadding;
    this.currentCenterX = Phaser.Math.Clamp(this.currentCenterX, minX, maxX);
    this.currentCenterY = Phaser.Math.Clamp(this.currentCenterY, minY, maxY);
  }

  private applyCameraTransform(): void {
    this.camera.setZoom(this.currentZoom);
    this.camera.scrollX = this.currentCenterX - this.camera.width * 0.5;
    this.camera.scrollY = this.currentCenterY - this.camera.height * 0.5;
  }

  private isDomInputFocused(): boolean {
    if (typeof document === 'undefined') {
      return false;
    }
    const active = document.activeElement;
    if (!active) {
      return false;
    }
    const tag = active.tagName.toUpperCase();
    return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT';
  }
}

