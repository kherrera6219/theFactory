import './hudStyles.css';
import { audioManager, DEFAULT_AUDIO_MIX } from '../audio/audioManager';
import type { AudioMixSettings, SfxCueId } from '../audio/audioManager';
import { getFactionById } from '../data/factions';
import {
  asRec,
  computeEconomyBreakdown,
  getPlayer,
  getPlayerLivingUnits,
  getUnit,
  readBool,
  readNumber,
  readString,
} from '../engine/economy';
import { getUnitCoord } from '../engine/evolution';
import type { FactionId } from '../types/content';
import type {
  CombatPrediction,
  GameEvent,
  GameState,
  HexCoord,
  PlayerId,
  UnitId,
} from '../types/game';
import { ActionPanels } from './ActionPanels';
import type { BattleLogEntry, DrawerMode } from './ActionPanels';
import { Minimap } from './Minimap';
import type { MinimapViewportRect } from './Minimap';

export interface HudCallbacks {
  onEndTurn?: () => void;
  onSelectSummon?: (creatureId: string) => void;
  onSelectSpell?: (spellId: string) => void;
  onDefendUnit?: (unitId: UnitId) => void;
  onCaptureStructure?: (unitId: UnitId) => void;
  onEvolveUnit?: (unitId: UnitId) => void;
  onCycleNextUnit?: () => void;
  onMinimapNavigate?: (coord: HexCoord, normalized: { x: number; y: number }) => void;
  onSaveGame?: () => void;
  onOpenMenu?: () => void;
  onCancelAction?: () => void;
}

export interface HudViewState {
  selectedUnitId: UnitId | null;
  hoveredCoord: HexCoord | null;
  drawerMode: DrawerMode;
  activeSummonId: string | null;
  activeSpellId: string | null;
  combatPrediction: CombatPrediction | null;
  combatPreviewPos?: { x: number; y: number };
  modeLabel?: string;
}

function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  className?: string,
  text?: string
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function invokeFirst(target: unknown, names: readonly string[], ...args: unknown[]): boolean {
  if (!target || typeof target !== 'object') return false;
  const rec = target as Record<string, unknown>;
  for (const name of names) {
    const fn = rec[name];
    if (typeof fn === 'function') {
      (fn as (...a: unknown[]) => unknown).apply(target, args);
      return true;
    }
  }
  return false;
}

function callAudio(method: string, ...args: unknown[]): unknown {
  const engine = audioManager as unknown as Record<string, unknown>;
  const fn = engine[method];
  if (typeof fn === 'function') {
    return (fn as (...a: unknown[]) => unknown).apply(audioManager, args);
  }
  return undefined;
}

function playSfx(cue: SfxCueId): void {
  callAudio('playSfx', cue);
}

function readAudioSettings(): AudioMixSettings {
  const result = callAudio('getSettings');
  if (result && typeof result === 'object') {
    return { ...DEFAULT_AUDIO_MIX, ...(result as Partial<AudioMixSettings>) };
  }
  return { ...DEFAULT_AUDIO_MIX };
}

function resolveActivePlayerId(state: GameState): PlayerId {
  const rec = asRec(state);
  const direct = readString(rec, ['activePlayerId', 'currentPlayerId']);
  if (direct) return direct;
  const players = Array.isArray(rec.players) ? rec.players : [];
  const idx = readNumber(rec, ['activePlayerIndex', 'currentPlayerIndex'], 0);
  return readString(asRec(players[idx]), ['id', 'playerId']) || '';
}

function formatEventSummary(event: GameEvent): BattleLogEntry {
  const rec = asRec(event);
  const type = readString(rec, ['type', 'kind']) || 'event';
  const message = readString(rec, ['message', 'summary', 'description']);
  const turn = readNumber(rec, ['turn', 'turnNumber'], 0);
  const text = message || type.replace(/_/g, ' ');
  return { text, turn, kind: type } as unknown as BattleLogEntry;
}

export class HudOverlay {
  private readonly root: HTMLElement;
  private readonly shell: HTMLDivElement;
  private readonly callbacks: HudCallbacks;
  private readonly panels: ActionPanels;
  private readonly minimap: Minimap;

  private readonly crestEl: HTMLDivElement;
  private readonly factionTitleEl: HTMLHeadingElement;
  private readonly turnSubEl: HTMLDivElement;
  private readonly manaValEl: HTMLSpanElement;
  private readonly manaNetEl: HTMLSpanElement;
  private readonly armyValEl: HTMLSpanElement;
  private readonly econPopover: HTMLDivElement;
  private readonly audioPopover: HTMLDivElement;
  private readonly muteBtn: HTMLButtonElement;
  private readonly logListEl: HTMLUListElement;

  private readonly summonBtn: HTMLButtonElement;
  private readonly spellBtn: HTMLButtonElement;
  private readonly nextUnitBtn: HTMLButtonElement;
  private readonly endTurnBtn: HTMLButtonElement;

  private readonly combatPreviewEl: HTMLDivElement;
  private readonly turnBanner: HTMLDivElement;
  private readonly toastEl: HTMLDivElement;
  private bannerTimer: number | null = null;
  private toastTimer: number | null = null;

  private lastState: GameState | null = null;
  private isActivePlayerAi = false;
  private viewState: HudViewState = {
    selectedUnitId: null,
    hoveredCoord: null,
    drawerMode: 'none',
    activeSummonId: null,
    activeSpellId: null,
    combatPrediction: null,
  };

  private readonly boundKeyDown: (ev: KeyboardEvent) => void;
  private readonly boundDocClick: (ev: MouseEvent) => void;

  constructor(callbacks: HudCallbacks = {}, mountTarget?: HTMLElement) {
    this.callbacks = callbacks;
    this.root = mountTarget ?? document.getElementById('hud-root') ?? document.body;

    this.shell = el('div', 'hud-shell is-hidden');
    this.shell.setAttribute('role', 'region');
    this.shell.setAttribute('aria-label', 'Battlefield Command HUD');

    const topBar = el('header', 'hud-panel hud-panel--gilded hud-top-bar');
    const factionBanner = el('div', 'hud-faction-banner');
    this.crestEl = el('div', 'hud-faction-crest', 'S');
    const turnMeta = el('div', 'hud-turn-meta');
    this.factionTitleEl = el('h2', 'hud-title hud-turn-faction', 'Sovereigns of the Arcane');
    this.turnSubEl = el('div', 'hud-turn-sub', 'Turn 1');
    turnMeta.append(this.factionTitleEl, this.turnSubEl);
    factionBanner.append(this.crestEl, turnMeta);

    const econWrap = el('div', 'hud-economy-wrap');
    const econTrigger = el('button', 'hud-economy-trigger');
    econTrigger.type = 'button';
    econTrigger.setAttribute('aria-label', 'Mana and army economy breakdown');
    const manaGroup = el('span', 'hud-econ-stat');
    this.manaValEl = el('span', 'hud-econ-value hud-num', '0');
    this.manaNetEl = el('span', 'hud-econ-net hud-num is-pos', '+0/t');
    manaGroup.append(el('span', 'hud-label', 'MANA'), this.manaValEl, this.manaNetEl);
    const armyGroup = el('span', 'hud-econ-stat');
    this.armyValEl = el('span', 'hud-num', '0/12');
    armyGroup.append(el('span', 'hud-label', 'ARMY'), this.armyValEl);
    econTrigger.append(manaGroup, armyGroup);

    this.econPopover = el('div', 'hud-panel hud-panel--gilded hud-econ-popover');
    econTrigger.addEventListener('click', (ev) => {
      ev.stopPropagation();
      playSfx('ui_hex_select');
      this.audioPopover.classList.remove('is-open');
      this.econPopover.classList.toggle('is-open');
    });
    econWrap.append(econTrigger, this.econPopover);

    const topUtils = el('div', 'hud-top-utils');
    this.muteBtn = el('button', 'hud-icon-btn', 'Audio');
    this.muteBtn.type = 'button';
    this.muteBtn.title = 'Toggle Mute (M)';
    this.muteBtn.setAttribute('aria-pressed', 'false');
    this.muteBtn.addEventListener('click', () => this.toggleMute());

    const mixerBtn = el('button', 'hud-icon-btn', 'Mix');
    mixerBtn.type = 'button';
    mixerBtn.title = 'Audio Volume Controls';
    this.audioPopover = this.buildAudioPopover();
    mixerBtn.addEventListener('click', (ev) => {
      ev.stopPropagation();
      playSfx('ui_hex_select');
      this.econPopover.classList.remove('is-open');
      this.audioPopover.classList.toggle('is-open');
    });

    const saveBtn = el('button', 'hud-icon-btn', 'Save');
    saveBtn.type = 'button';
    saveBtn.addEventListener('click', () => {
      playSfx('ui_hex_select');
      this.callbacks.onSaveGame?.();
    });

    const menuBtn = el('button', 'hud-icon-btn', 'Menu');
    menuBtn.type = 'button';
    menuBtn.addEventListener('click', () => {
      playSfx('ui_grimoire_open');
      this.callbacks.onOpenMenu?.();
    });

    topUtils.append(this.muteBtn, mixerBtn, saveBtn, menuBtn, this.audioPopover);
    topBar.append(factionBanner, econWrap, topUtils);

    const leftRail = el('aside', 'hud-left-rail');
    const unitCard = el('section', 'hud-panel hud-card');
    const terrainCard = el('section', 'hud-panel hud-card');
    leftRail.append(unitCard, terrainCard);

    const rightRail = el('aside', 'hud-right-rail');
    const minimapCard = el('section', 'hud-panel hud-minimap-card');
    const minimapHdr = el('div', 'hud-card-header');
    minimapHdr.appendChild(el('h3', 'hud-title hud-card-title', 'Battlefield Map'));
    const minimapWrap = el('div', 'hud-minimap-canvas-wrap');
    const minimapCanvas = el('canvas', 'hud-minimap-canvas');
    minimapCanvas.setAttribute('aria-label', 'Interactive tactical minimap');
    minimapWrap.appendChild(minimapCanvas);
    minimapCard.append(minimapHdr, minimapWrap);

    const logCard = el('section', 'hud-panel hud-log-card');
    const logHdr = el('div', 'hud-card-header');
    logHdr.appendChild(el('h3', 'hud-title hud-card-title', 'Chronicle'));
    this.logListEl = el('ul', 'hud-log-list');
    logCard.append(logHdr, this.logListEl);
    rightRail.append(minimapCard, logCard);

    const bottomZone = el('footer', 'hud-bottom-zone');
    const drawerHost = el('div', 'hud-panel hud-panel--gilded hud-drawer-host');
    const dock = el('div', 'hud-panel hud-panel--gilded hud-command-dock');

    this.summonBtn = this.makeDockButton('Summon', 'S', () => this.toggleDrawer('summon'));
    this.spellBtn = this.makeDockButton('Spellbook', 'B', () => this.toggleDrawer('spellbook'));
    this.nextUnitBtn = this.makeDockButton('Next Unit', 'Tab', () => {
      playSfx('ui_hex_select');
      this.callbacks.onCycleNextUnit?.();
    });
    this.endTurnBtn = this.makeDockButton(
      'End Turn',
      'E',
      () => {
        playSfx('ui_hex_select');
        this.setDrawerMode('none');
        this.callbacks.onEndTurn?.();
      },
      true
    );

    dock.append(this.summonBtn, this.spellBtn, this.nextUnitBtn, this.endTurnBtn);
    bottomZone.append(drawerHost, dock);

    this.combatPreviewEl = el('div', 'hud-panel hud-panel--gilded hud-combat-preview');
    this.turnBanner = el('div', 'hud-panel hud-panel--gilded hud-turn-banner');
    this.toastEl = el('div', 'hud-panel hud-toast');

    this.shell.append(topBar, leftRail, rightRail, bottomZone);
    this.root.append(this.shell, this.combatPreviewEl, this.turnBanner, this.toastEl);

    this.minimap = new Minimap({
      canvas: minimapCanvas,
      onNavigate: (coord, norm) => this.callbacks.onMinimapNavigate?.(coord, norm),
    });

    this.panels = new ActionPanels(
      {
        unitCard,
        terrainCard,
        drawerHost,
        logList: this.logListEl,
        combatPreview: this.combatPreviewEl,
      },
      {
        onSelectSummon: (id) => {
          playSfx('ui_hex_select');
          this.viewState.activeSummonId = id;
          this.viewState.activeSpellId = null;
          this.callbacks.onSelectSummon?.(id);
          this.refreshView();
        },
        onSelectSpell: (id) => {
          playSfx('ui_hex_select');
          this.viewState.activeSpellId = id;
          this.viewState.activeSummonId = null;
          this.callbacks.onSelectSpell?.(id);
          this.refreshView();
        },
        onDefendUnit: (unitId) => {
          playSfx('ui_hex_select');
          this.callbacks.onDefendUnit?.(unitId);
        },
        onCaptureStructure: (unitId) => this.callbacks.onCaptureStructure?.(unitId),
        onEvolveUnit: (unitId) => this.callbacks.onEvolveUnit?.(unitId),
        onOpenSummonFromSovereign: () => this.toggleDrawer('summon'),
        onCloseDrawer: () => this.setDrawerMode('none'),
      }
    );

    this.syncAudioButtons();

    this.boundKeyDown = (ev: KeyboardEvent) => this.handleKeyDown(ev);
    this.boundDocClick = () => {
      this.econPopover.classList.remove('is-open');
      this.audioPopover.classList.remove('is-open');
    };
    window.addEventListener('keydown', this.boundKeyDown);
    window.addEventListener('click', this.boundDocClick);
  }

  public show(): void {
    this.shell.classList.remove('is-hidden');
  }

  public hide(): void {
    this.shell.classList.add('is-hidden');
    this.setCombatPrediction(null);
  }

  public isVisible(): boolean {
    return !this.shell.classList.contains('is-hidden');
  }

  public update(state: GameState, partialView?: Partial<HudViewState>): void {
    this.lastState = state;
    if (partialView) {
      this.viewState = { ...this.viewState, ...partialView };
    }
    this.refreshView();
  }

  public setSelectedUnit(unitId: UnitId | null): void {
    this.viewState.selectedUnitId = unitId;
    this.refreshView();
  }

  public setHoveredCoord(coord: HexCoord | null): void {
    this.viewState.hoveredCoord = coord;
    this.refreshView();
  }

  public setDrawerMode(mode: DrawerMode): void {
    if (this.viewState.drawerMode === mode) return;
    this.viewState.drawerMode = mode;
    if (mode === 'none') {
      this.viewState.activeSummonId = null;
      this.viewState.activeSpellId = null;
    } else if (mode === 'summon') {
      playSfx('ui_summon_drawer');
    } else {
      playSfx('ui_grimoire_open');
    }
    this.refreshView();
  }

  public toggleDrawer(mode: Exclude<DrawerMode, 'none'>): void {
    if (this.isActivePlayerAi) return;
    this.setDrawerMode(this.viewState.drawerMode === mode ? 'none' : mode);
  }

  public setActiveSummon(creatureId: string | null): void {
    this.viewState.activeSummonId = creatureId;
    if (creatureId) this.viewState.activeSpellId = null;
    this.refreshView();
  }

  public setActiveSpell(spellId: string | null): void {
    this.viewState.activeSpellId = spellId;
    if (spellId) this.viewState.activeSummonId = null;
    this.refreshView();
  }

  public setCombatPrediction(
    prediction: CombatPrediction | null,
    pos?: { x: number; y: number }
  ): void {
    this.viewState.combatPrediction = prediction;
    this.viewState.combatPreviewPos = pos;
    invokeFirst(
      this.panels,
      ['renderCombatPreview', 'setCombatPrediction', 'updateCombatPreview'],
      prediction,
      pos
    );
    if (!prediction) {
      this.combatPreviewEl.classList.remove('is-visible');
    }
  }

  public setViewportRect(rect: MinimapViewportRect | null): void {
    invokeFirst(this.minimap, ['setViewportRect', 'setViewport'], rect);
  }

  public pushLog(entry: BattleLogEntry): void {
    const handled = invokeFirst(this.panels, ['pushLog', 'addLogEntry', 'appendLog'], entry);
    if (!handled) {
      const rec = asRec(entry);
      const text = readString(rec, ['text', 'message']) || '';
      if (!text) return;
      const li = el('li', 'hud-log-item', text);
      this.logListEl.prepend(li);
      while (this.logListEl.children.length > 40) {
        this.logListEl.lastElementChild?.remove();
      }
    }
  }

  public pushEvents(events: readonly GameEvent[]): void {
    if (!events.length) return;
    const handled = invokeFirst(this.panels, ['pushEvents', 'appendEvents'], events);
    if (!handled) {
      for (const ev of events) {
        this.pushLog(formatEventSummary(ev));
      }
    }
  }

  public clearLog(): void {
    const handled = invokeFirst(this.panels, ['clearLog', 'resetLog']);
    if (!handled) {
      this.logListEl.replaceChildren();
    }
  }

  public showTurnBanner(title: string, subtitle?: string, accentColor?: string): void {
    if (this.bannerTimer !== null) {
      window.clearTimeout(this.bannerTimer);
      this.bannerTimer = null;
    }
    this.turnBanner.replaceChildren();
    if (accentColor) {
      this.turnBanner.style.borderColor = accentColor;
    }
    this.turnBanner.appendChild(el('div', 'hud-title hud-turn-banner-title', title));
    if (subtitle) {
      this.turnBanner.appendChild(el('div', 'hud-turn-banner-sub', subtitle));
    }
    this.turnBanner.classList.add('is-visible');
    this.bannerTimer = window.setTimeout(() => {
      this.turnBanner.classList.remove('is-visible');
      this.bannerTimer = null;
    }, 1850);
  }

  public showToast(message: string, durationMs = 2400): void {
    if (this.toastTimer !== null) {
      window.clearTimeout(this.toastTimer);
      this.toastTimer = null;
    }
    this.toastEl.textContent = message;
    this.toastEl.classList.add('is-visible');
    this.toastTimer = window.setTimeout(() => {
      this.toastEl.classList.remove('is-visible');
      this.toastTimer = null;
    }, durationMs);
  }

  public destroy(): void {
    window.removeEventListener('keydown', this.boundKeyDown);
    window.removeEventListener('click', this.boundDocClick);
    if (this.bannerTimer !== null) window.clearTimeout(this.bannerTimer);
    if (this.toastTimer !== null) window.clearTimeout(this.toastTimer);
    invokeFirst(this.minimap, ['destroy', 'dispose']);
    invokeFirst(this.panels, ['destroy', 'dispose']);
    this.shell.remove();
    this.combatPreviewEl.remove();
    this.turnBanner.remove();
    this.toastEl.remove();
  }

  private refreshView(): void {
    const state = this.lastState;
    if (!state) return;

    const activePlayerId = resolveActivePlayerId(state);
    const activePlayer = activePlayerId ? getPlayer(state, activePlayerId) : undefined;
    const playerRec = asRec(activePlayer);
    const stateRec = asRec(state);

    const factionId = readString(playerRec, ['factionId', 'faction']) as FactionId;
    const faction = factionId ? getFactionById(factionId) : undefined;
    const factionRec = asRec(faction);
    const primaryColor = readString(factionRec, ['primaryColor', 'color']) || '#D4AF37';
    const factionName = readString(factionRec, ['name']) || 'Arcane Faction';
    const playerName = readString(playerRec, ['name']) || factionName;
    const turnNumber = readNumber(stateRec, ['turn', 'turnNumber', 'round'], 1);

    this.isActivePlayerAi =
      readBool(playerRec, ['isAi', 'isAI'], false) ||
      readString(playerRec, ['controller', 'type']).toLowerCase() === 'ai';

    this.crestEl.textContent = factionName.charAt(0).toUpperCase() || 'S';
    this.crestEl.style.borderColor = primaryColor;
    this.crestEl.style.color = primaryColor;
    this.factionTitleEl.textContent = playerName;
    const modeSuffix = this.viewState.modeLabel ? ` · ${this.viewState.modeLabel}` : '';
    const aiTag = this.isActivePlayerAi ? ' · AI Thinking' : '';
    this.turnSubEl.textContent = `Turn ${turnNumber} · ${factionName}${modeSuffix}${aiTag}`;

    this.renderEconomy(state, activePlayerId);
    this.syncDockButtons();

    const selectedUnit = this.viewState.selectedUnitId
      ? getUnit(state, this.viewState.selectedUnitId)
      : undefined;
    const selectedCoord = selectedUnit ? getUnitCoord(selectedUnit) : null;

    invokeFirst(this.panels, ['render', 'update'], state, activePlayerId, this.viewState);
    invokeFirst(this.minimap, ['render', 'update'], state, {
      viewerPlayerId: activePlayerId,
      selectedCoord,
      hoveredCoord: this.viewState.hoveredCoord,
    });
  }

  private renderEconomy(state: GameState, playerId: PlayerId): void {
    if (!playerId) return;
    const player = getPlayer(state, playerId);
    const pRec = asRec(player);
    const breakdown = asRec(computeEconomyBreakdown(state, playerId));
    const livingUnits = getPlayerLivingUnits(state, playerId);

    const mana = readNumber(pRec, ['mana', 'currentMana'], readNumber(breakdown, ['currentMana'], 0));
    const baseIncome = readNumber(breakdown, ['baseIncome', 'sovereignIncome'], 0);
    const structureIncome = readNumber(breakdown, ['structureIncome', 'structuresIncome'], 0);
    const totalIncome = readNumber(
      breakdown,
      ['totalIncome', 'grossIncome'],
      baseIncome + structureIncome
    );
    const upkeep = readNumber(breakdown, ['totalUpkeep', 'upkeep', 'unitUpkeep'], 0);
    const net = readNumber(breakdown, ['netIncome', 'netManaPerTurn', 'net'], totalIncome - upkeep);
    const armyCount = readNumber(breakdown, ['armySize', 'armyCount', 'unitCount'], livingUnits.length);
    const armyCap = readNumber(breakdown, ['armyCap', 'maxArmySize'], 12);

    this.manaValEl.textContent = `${mana}`;
    this.manaNetEl.textContent = `${net >= 0 ? '+' : ''}${net}/t`;
    this.manaNetEl.classList.toggle('is-pos', net >= 0);
    this.manaNetEl.classList.toggle('is-neg', net < 0);
    this.armyValEl.textContent = `${armyCount}/${armyCap}`;

    this.econPopover.replaceChildren();
    this.econPopover.appendChild(el('div', 'hud-title hud-popover-title', 'Arcane Economy'));
    const rows: Array<[string, string]> = [
      ['Base Income', `+${baseIncome}`],
      ['Structures', `+${structureIncome}`],
      ['Gross Mana', `+${totalIncome}`],
      ['Unit Upkeep', `-${upkeep}`],
      ['Net / Turn', `${net >= 0 ? '+' : ''}${net}`],
      ['Army Cap', `${armyCount} / ${armyCap}`],
    ];
    for (const [label, value] of rows) {
      const row = el('div', 'hud-econ-row');
      row.append(el('span', 'hud-label', label), el('span', 'hud-num', value));
      this.econPopover.appendChild(row);
    }
  }

  private syncDockButtons(): void {
    const disabled = this.isActivePlayerAi;
    this.summonBtn.disabled = disabled;
    this.spellBtn.disabled = disabled;
    this.nextUnitBtn.disabled = disabled;
    this.endTurnBtn.disabled = disabled;
    this.summonBtn.classList.toggle('is-active', this.viewState.drawerMode === 'summon');
    this.spellBtn.classList.toggle('is-active', this.viewState.drawerMode === 'spellbook');
  }

  private makeDockButton(
    label: string,
    hotkey: string,
    onClick: () => void,
    isPrimary = false
  ): HTMLButtonElement {
    const btn = el('button', `hud-dock-btn${isPrimary ? ' hud-dock-btn--primary' : ''}`);
    btn.type = 'button';
    btn.append(el('span', 'hud-dock-label', label), el('kbd', 'hud-hotkey', hotkey));
    btn.addEventListener('click', onClick);
    return btn;
  }

  private buildAudioPopover(): HTMLDivElement {
    const popover = el('div', 'hud-panel hud-panel--gilded hud-audio-popover');
    popover.addEventListener('click', (ev) => ev.stopPropagation());
    popover.appendChild(el('div', 'hud-title hud-popover-title', 'Audio Mix'));

    const settings = readAudioSettings();
    const sliders: Array<{ label: string; value: number; setter: string }> = [
      { label: 'Master', value: settings.masterVolume, setter: 'setMasterVolume' },
      { label: 'Music', value: settings.musicVolume, setter: 'setMusicVolume' },
      { label: 'SFX', value: settings.sfxVolume, setter: 'setSfxVolume' },
      { label: 'Ambient', value: settings.ambientVolume, setter: 'setAmbientVolume' },
    ];

    for (const cfg of sliders) {
      const row = el('label', 'hud-slider-row');
      const pct = Math.round(cfg.value * 100);
      const valEl = el('span', 'hud-num', `${pct}%`);
      const input = document.createElement('input');
      input.type = 'range';
      input.min = '0';
      input.max = '100';
      input.value = String(pct);
      input.className = 'hud-slider';
      input.setAttribute('aria-label', `${cfg.label} volume`);
      input.addEventListener('input', () => {
        const nextPct = Number(input.value);
        valEl.textContent = `${nextPct}%`;
        callAudio(cfg.setter, nextPct / 100);
      });
      row.append(el('span', 'hud-label', cfg.label), input, valEl);
      popover.appendChild(row);
    }
    return popover;
  }

  private toggleMute(): void {
    const current = readAudioSettings();
    callAudio('setMuted', !current.muted);
    this.syncAudioButtons();
  }

  private syncAudioButtons(): void {
    const { muted } = readAudioSettings();
    this.muteBtn.textContent = muted ? 'Muted' : 'Audio';
    this.muteBtn.setAttribute('aria-pressed', muted ? 'true' : 'false');
    this.muteBtn.classList.toggle('is-muted', muted);
  }

  private handleKeyDown(ev: KeyboardEvent): void {
    const target = ev.target as HTMLElement | null;
    if (
      target &&
      (target.tagName === 'TEXTAREA' ||
        target.tagName === 'SELECT' ||
        target.isContentEditable ||
        (target.tagName === 'INPUT' && (target as HTMLInputElement).type !== 'range'))
    ) {
      return;
    }

    const key = ev.key.toLowerCase();
    if (key === 'm') {
      this.toggleMute();
      return;
    }
    if (!this.isVisible()) return;

    if (key === 'escape') {
      this.econPopover.classList.remove('is-open');
      this.audioPopover.classList.remove('is-open');
      if (this.viewState.drawerMode !== 'none' || this.viewState.activeSummonId || this.viewState.activeSpellId) {
        this.setDrawerMode('none');
      }
      this.callbacks.onCancelAction?.();
      return;
    }
    if (this.isActivePlayerAi) return;

    if (key === 's') {
      this.toggleDrawer('summon');
    } else if (key === 'b') {
      this.toggleDrawer('spellbook');
    } else if (key === 'e') {
      this.setDrawerMode('none');
      this.callbacks.onEndTurn?.();
    } else if (ev.key === 'Tab') {
      ev.preventDefault();
      this.callbacks.onCycleNextUnit?.();
    }
  }
}

