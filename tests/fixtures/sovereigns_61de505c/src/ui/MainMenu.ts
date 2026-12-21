import { AI_DIFFICULTY_LIST, getAiDifficultyDisplayName, type AiDifficulty } from '../ai/aiProfiles.ts';
import { DEFAULT_AUDIO_MIX, audioManager, type AudioMixSettings, type SfxCueId } from '../audio/audioManager.ts';
import { FACTION_LIST } from '../data/factions.ts';
import { DEFAULT_MAP_ID, MAPS, getMapsForPlayerCount } from '../data/maps.ts';
import type { FactionId } from '../types/content.ts';

export type MenuView = 'title' | 'skirmish' | 'hotseat' | 'settings' | 'load';

export interface PlayerSlotSetup {
  name: string;
  factionId: FactionId;
  controller: 'human' | 'ai';
  aiDifficulty: AiDifficulty;
}

export interface SkirmishLaunchConfig {
  mode: 'skirmish' | 'hotseat';
  mapId: string;
  fogOfWar: boolean;
  seed: number;
  players: PlayerSlotSetup[];
}

export interface DisplaySettings {
  highContrast: boolean;
  reducedMotion: boolean;
  showGridCoords: boolean;
  uiScale: number;
}

export interface SaveSlotSummary {
  slotId: string;
  label: string;
  mapName: string;
  turn: number;
  factionName: string;
  savedAt: string;
  isEmpty?: boolean;
}

export interface MainMenuCallbacks {
  onStartSkirmish: (config: SkirmishLaunchConfig) => void;
  onOpenCampaign: () => void;
  onStartTutorial: () => void;
  onLoadSaveSlot?: (slotId: string) => void;
  onDeleteSaveSlot?: (slotId: string) => void;
  onRequestSaveSlots?: () => SaveSlotSummary[];
  onDisplaySettingsChange?: (settings: DisplaySettings) => void;
  onAudioSettingsChange?: (settings: AudioMixSettings) => void;
}

interface AudioControlState {
  master: number;
  music: number;
  sfx: number;
  ambient: number;
  muted: boolean;
}

const DISPLAY_STORAGE_KEY = 'sota_display_settings_v1';
const STYLE_ELEMENT_ID = 'sota-main-menu-styles';
const FACTION_ACCENTS: Record<string, string> = {
  ember_dominion: '#ef4444',
  verdant_covenant: '#10b981',
  astral_conclave: '#38bdf8',
  umbral_dynasty: '#a855f7',
};

function asRec(val: unknown): Record<string, unknown> {
  return val !== null && typeof val === 'object' ? (val as Record<string, unknown>) : {};
}

function strField(obj: unknown, key: string, fallback = ''): string {
  const v = asRec(obj)[key];
  return typeof v === 'string' && v.length > 0 ? v : fallback;
}

function numField(obj: unknown, key: string, fallback = 0): number {
  const v = asRec(obj)[key];
  return typeof v === 'number' && Number.isFinite(v) ? v : fallback;
}

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function getFactionAccent(faction: unknown): string {
  const rec = asRec(faction);
  const id = strField(rec, 'id');
  const direct = strField(rec, 'primaryColor') || strField(rec, 'color') || strField(asRec(rec.palette), 'primary');
  return direct || FACTION_ACCENTS[id] || '#d4af37';
}

function triggerSfx(cue: SfxCueId): void {
  const engine = asRec(audioManager);
  if (typeof engine.playSfx === 'function') {
    (engine.playSfx as (c: SfxCueId) => void)(cue);
  }
}

function readAudioState(): AudioControlState {
  const raw = asRec(DEFAULT_AUDIO_MIX);
  const engine = asRec(audioManager);
  const current = typeof engine.getSettings === 'function' ? asRec((engine.getSettings as () => unknown)()) : raw;
  const pick = (k1: string, k2: string, def: number): number => {
    const a = current[k1];
    if (typeof a === 'number') return a;
    const b = current[k2];
    return typeof b === 'number' ? b : def;
  };
  return {
    master: pick('masterVolume', 'master', 0.85),
    music: pick('musicVolume', 'music', 0.6),
    sfx: pick('sfxVolume', 'sfx', 0.8),
    ambient: pick('ambientVolume', 'ambient', 0.45),
    muted: Boolean(current.muted),
  };
}

function pushAudioState(state: AudioControlState, cb?: (settings: AudioMixSettings) => void): void {
  const engine = asRec(audioManager);
  if (typeof engine.setMasterVolume === 'function') (engine.setMasterVolume as (v: number) => void)(state.master);
  if (typeof engine.setMusicVolume === 'function') (engine.setMusicVolume as (v: number) => void)(state.music);
  if (typeof engine.setSfxVolume === 'function') (engine.setSfxVolume as (v: number) => void)(state.sfx);
  if (typeof engine.setAmbientVolume === 'function') (engine.setAmbientVolume as (v: number) => void)(state.ambient);
  if (typeof engine.setMuted === 'function') (engine.setMuted as (v: boolean) => void)(state.muted);
  if (cb && typeof engine.getSettings === 'function') {
    cb((engine.getSettings as () => AudioMixSettings)());
  }
}

const MENU_STYLES = `
.sota-menu-backdrop {
  position: fixed; inset: 0; z-index: 40; pointer-events: auto;
  display: flex; align-items: center; justify-content: center; padding: 24px;
  background: radial-gradient(circle at 50% 25%, rgba(28, 38, 66, 0.82) 0%, rgba(11, 14, 23, 0.96) 72%);
  backdrop-filter: blur(8px); color: var(--text-primary, #f4f6fb);
  font-family: var(--font-body, system-ui, sans-serif);
}
.sota-menu-backdrop[hidden] { display: none; }
.sota-menu-topbar {
  position: fixed; top: 16px; right: 20px; display: flex; gap: 10px; z-index: 42;
}
.sota-menu-card {
  width: min(860px, 94vw); max-height: 90vh; overflow-y: auto;
  background: var(--bg-panel-glass, rgba(17, 23, 38, 0.86));
  border: 1px solid var(--border-arcane-gold, #d4af37);
  border-radius: 12px; padding: 28px 32px;
  box-shadow: 0 24px 64px rgba(0, 0, 0, 0.65), inset 0 0 0 1px rgba(212, 175, 55, 0.18);
}
.sota-menu-card.narrow { width: min(520px, 92vw); text-align: center; }
.sota-title-crest { width: 58px; height: 58px; margin: 0 auto 10px; display: block; }
.sota-menu-title {
  margin: 0; font-family: var(--font-display, Georgia, serif); font-size: clamp(1.7rem, 3vw, 2.4rem);
  letter-spacing: 0.05em; color: #f8e7b5; text-shadow: 0 2px 14px rgba(212, 175, 55, 0.35);
}
.sota-menu-subtitle {
  margin: 6px 0 22px; color: var(--text-secondary, #b4c0d9); font-size: 0.94rem; letter-spacing: 0.03em;
}
.sota-nav-stack { display: flex; flex-direction: column; gap: 10px; }
.sota-btn {
  appearance: none; cursor: pointer; font-family: var(--font-body, system-ui, sans-serif);
  font-size: 0.96rem; font-weight: 600; letter-spacing: 0.03em;
  padding: 11px 18px; border-radius: 8px; color: var(--text-primary, #f4f6fb);
  background: rgba(26, 34, 56, 0.92); border: 1px solid var(--border-subtle, rgba(212, 175, 55, 0.28));
  transition: border-color 140ms ease, background 140ms ease, transform 100ms ease;
}
.sota-btn:hover, .sota-btn:focus-visible {
  border-color: var(--border-arcane-gold, #d4af37); background: rgba(38, 50, 82, 0.96); outline: none;
}
.sota-btn.primary {
  background: linear-gradient(135deg, #b88926 0%, #d4af37 55%, #9f7219 100%);
  color: #0b0e17; border-color: #f6dc88; font-weight: 700;
}
.sota-btn.primary:hover { filter: brightness(1.08); }
.sota-btn.danger { border-color: rgba(239, 68, 68, 0.55); color: #fecaca; }
.sota-btn.sm { padding: 7px 12px; font-size: 0.85rem; }
.sota-section-hdr {
  display: flex; align-items: center; justify-content: space-between; margin-bottom: 16px;
  border-bottom: 1px solid var(--border-subtle, rgba(212, 175, 55, 0.28)); padding-bottom: 10px;
}
.sota-section-hdr h2 {
  margin: 0; font-family: var(--font-display, Georgia, serif); font-size: 1.35rem; color: #f8e7b5;
}
.sota-grid-2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 14px; }
.sota-field { display: flex; flex-direction: column; gap: 6px; margin-bottom: 12px; text-align: left; }
.sota-field label { font-size: 0.84rem; color: var(--text-secondary, #b4c0d9); font-weight: 600; }
.sota-input, .sota-select {
  background: rgba(11, 14, 23, 0.88); color: var(--text-primary, #f4f6fb);
  border: 1px solid var(--border-subtle, rgba(212, 175, 55, 0.28)); border-radius: 6px;
  padding: 8px 10px; font-size: 0.9rem;
}
.sota-slot-row {
  display: grid; grid-template-columns: 18px 1.1fr 1.2fr 0.8fr 0.9fr; gap: 8px; align-items: center;
  padding: 8px 10px; border-radius: 8px; background: rgba(11, 14, 23, 0.58);
  border: 1px solid rgba(212, 175, 55, 0.16); margin-bottom: 8px;
}
.sota-swatch { width: 12px; height: 12px; border-radius: 50%; display: inline-block; }
.sota-slider-row {
  display: grid; grid-template-columns: 130px 1fr 48px; gap: 12px; align-items: center; margin-bottom: 10px;
}
.sota-slider-row input[type='range'] { accent-color: #d4af37; width: 100%; }
.sota-save-item {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  padding: 12px 14px; border-radius: 8px; background: rgba(11, 14, 23, 0.65);
  border: 1px solid rgba(212, 175, 55, 0.2); margin-bottom: 10px;
}
.sota-actions { display: flex; justify-content: flex-end; gap: 10px; margin-top: 18px; }
.sota-meta { font-size: 0.8rem; color: var(--text-muted, #7e8ba8); margin-top: 16px; }
.sota-check { display: flex; align-items: center; gap: 8px; font-size: 0.9rem; cursor: pointer; }
`;

export class MainMenu {
  private readonly root: HTMLElement;
  private readonly callbacks: MainMenuCallbacks;
  private view: MenuView = 'title';
  private visible = true;
  private playerCount = 2;
  private selectedMapId: string = DEFAULT_MAP_ID;
  private fogOfWar = false;
  private seed: number = Math.floor(Date.now() % 1000000);
  private slots: PlayerSlotSetup[] = [];
  private saveSlots: SaveSlotSummary[] = [];
  private audioState: AudioControlState;
  private displaySettings: DisplaySettings;
  private readonly keyHandler: (ev: KeyboardEvent) => void;

  constructor(container: HTMLElement, callbacks: MainMenuCallbacks) {
    this.callbacks = callbacks;
    this.audioState = readAudioState();
    this.displaySettings = this.loadDisplaySettings();
    this.injectStyles();

    this.root = document.createElement('div');
    this.root.className = 'sota-menu-backdrop';
    this.root.setAttribute('role', 'dialog');
    this.root.setAttribute('aria-label', 'Sovereigns of the Arcane Main Menu');
    container.appendChild(this.root);

    this.resetSlots('skirmish');
    this.root.addEventListener('click', (ev) => this.handleClick(ev));
    this.root.addEventListener('input', (ev) => this.handleInput(ev));
    this.root.addEventListener('change', (ev) => this.handleChange(ev));

    this.keyHandler = (ev: KeyboardEvent) => this.handleKeydown(ev);
    window.addEventListener('keydown', this.keyHandler);
    this.render();
  }

  public show(view: MenuView = 'title'): void {
    this.visible = true;
    this.root.hidden = false;
    this.setView(view);
  }

  public hide(): void {
    this.visible = false;
    this.root.hidden = true;
  }

  public isVisible(): boolean {
    return this.visible;
  }

  public setView(view: MenuView): void {
    this.view = view;
    if (view === 'skirmish' || view === 'hotseat') {
      this.resetSlots(view);
    } else if (view === 'load') {
      this.saveSlots = this.callbacks.onRequestSaveSlots ? this.callbacks.onRequestSaveSlots() : this.saveSlots;
    } else if (view === 'settings') {
      this.audioState = readAudioState();
    }
    this.render();
  }

  public refreshSaveSlots(slots?: SaveSlotSummary[]): void {
    this.saveSlots = slots ?? (this.callbacks.onRequestSaveSlots ? this.callbacks.onRequestSaveSlots() : []);
    if (this.view === 'load') this.render();
  }

  public getDisplaySettings(): DisplaySettings {
    return { ...this.displaySettings };
  }

  public destroy(): void {
    window.removeEventListener('keydown', this.keyHandler);
    this.root.remove();
  }

  private injectStyles(): void {
    if (document.getElementById(STYLE_ELEMENT_ID)) return;
    const style = document.createElement('style');
    style.id = STYLE_ELEMENT_ID;
    style.textContent = MENU_STYLES;
    document.head.appendChild(style);
  }

  private loadDisplaySettings(): DisplaySettings {
    const defaults: DisplaySettings = { highContrast: false, reducedMotion: false, showGridCoords: false, uiScale: 1 };
    try {
      const raw = window.localStorage.getItem(DISPLAY_STORAGE_KEY);
      if (!raw) return defaults;
      const parsed = asRec(JSON.parse(raw));
      return {
        highContrast: Boolean(parsed.highContrast),
        reducedMotion: Boolean(parsed.reducedMotion),
        showGridCoords: Boolean(parsed.showGridCoords),
        uiScale: numField(parsed, 'uiScale', 1),
      };
    } catch {
      return defaults;
    }
  }

  private saveDisplaySettings(): void {
    try {
      window.localStorage.setItem(DISPLAY_STORAGE_KEY, JSON.stringify(this.displaySettings));
    } catch {
      // Ignore storage quota errors in private browsing
    }
    this.callbacks.onDisplaySettingsChange?.({ ...this.displaySettings });
  }

  private resetSlots(mode: 'skirmish' | 'hotseat'): void {
    const factions = FACTION_LIST;
    this.slots = Array.from({ length: this.playerCount }, (_, i) => {
      const fac = factions[i % factions.length];
      const factionId = (strField(fac, 'id', 'ember_dominion') as FactionId);
      const isHuman = mode === 'hotseat' ? true : i === 0;
      return {
        name: isHuman ? `Sovereign ${i + 1}` : `AI Sovereign ${i + 1}`,
        factionId,
        controller: isHuman ? 'human' : 'ai',
        aiDifficulty: 'normal',
      };
    });
    const validMaps = getMapsForPlayerCount(this.playerCount);
    if (validMaps.length > 0 && !validMaps.some((m) => strField(m, 'id') === this.selectedMapId)) {
      this.selectedMapId = strField(validMaps[0], 'id', DEFAULT_MAP_ID);
    }
  }

  private handleKeydown(ev: KeyboardEvent): void {
    if (!this.visible) return;
    const tag = (ev.target as HTMLElement | null)?.tagName;
    if (tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA') return;
    if (ev.key === 'Escape' && this.view !== 'title') {
      this.setView('title');
    } else if (ev.key.toLowerCase() === 'm') {
      this.audioState.muted = !this.audioState.muted;
      pushAudioState(this.audioState, this.callbacks.onAudioSettingsChange);
      this.render();
    }
  }

  private handleClick(ev: MouseEvent): void {
    const btn = (ev.target as HTMLElement | null)?.closest<HTMLElement>('[data-action]');
    if (!btn) return;
    const action = btn.dataset.action;
    if (action === 'toggle-mute') {
      this.audioState.muted = !this.audioState.muted;
      pushAudioState(this.audioState, this.callbacks.onAudioSettingsChange);
      this.render();
    } else if (action === 'open-campaign') {
      triggerSfx('ui_grimoire_open');
      this.callbacks.onOpenCampaign();
    } else if (action === 'open-skirmish') {
      triggerSfx('ui_grimoire_open');
      this.setView('skirmish');
    } else if (action === 'open-hotseat') {
      triggerSfx('ui_grimoire_open');
      this.setView('hotseat');
    } else if (action === 'start-tutorial') {
      triggerSfx('ui_grimoire_open');
      this.callbacks.onStartTutorial();
    } else if (action === 'open-load') {
      triggerSfx('ui_grimoire_open');
      this.setView('load');
    } else if (action === 'open-settings') {
      triggerSfx('ui_grimoire_open');
      this.setView('settings');
    } else if (action === 'back-title') {
      triggerSfx('ui_hex_select');
      this.setView('title');
    } else if (action === 'randomize-seed') {
      triggerSfx('ui_hex_select');
      this.seed = Math.floor(Math.random() * 999999) + 1;
      this.render();
    } else if (action === 'forge-battle') {
      triggerSfx('match_horn_commence');
      const mode = this.view === 'hotseat' ? 'hotseat' : 'skirmish';
      this.callbacks.onStartSkirmish({
        mode,
        mapId: this.selectedMapId,
        fogOfWar: this.fogOfWar,
        seed: this.seed,
        players: this.slots.map((s) => ({ ...s })),
      });
    } else if (action === 'load-slot' && btn.dataset.slotId) {
      triggerSfx('match_horn_commence');
      this.callbacks.onLoadSaveSlot?.(btn.dataset.slotId);
    } else if (action === 'delete-slot' && btn.dataset.slotId) {
      triggerSfx('ui_hex_select');
      this.callbacks.onDeleteSaveSlot?.(btn.dataset.slotId);
      this.refreshSaveSlots();
    }
  }

  private handleInput(ev: Event): void {
    const el = ev.target as HTMLInputElement | null;
    if (!el || !el.dataset.audioSlider) return;
    const val = Math.max(0, Math.min(1, Number(el.value) / 100));
    const key = el.dataset.audioSlider as keyof Omit<AudioControlState, 'muted'>;
    this.audioState[key] = val;
    pushAudioState(this.audioState, this.callbacks.onAudioSettingsChange);
    const label = this.root.querySelector<HTMLElement>(`[data-audio-val="${key}"]`);
    if (label) label.textContent = `${Math.round(val * 100)}%`;
  }

  private handleChange(ev: Event): void {
    const el = ev.target as HTMLInputElement | HTMLSelectElement | null;
    if (!el) return;
    const role = el.dataset.role;
    if (role === 'player-count') {
      this.playerCount = Math.max(2, Math.min(4, Number(el.value) || 2));
      this.resetSlots(this.view === 'hotseat' ? 'hotseat' : 'skirmish');
      this.render();
    } else if (role === 'map-select') {
      this.selectedMapId = el.value;
      this.render();
    } else if (role === 'fog-toggle') {
      this.fogOfWar = (el as HTMLInputElement).checked;
    } else if (role === 'seed-input') {
      const parsed = Number.parseInt(el.value, 10);
      if (Number.isFinite(parsed) && parsed > 0) this.seed = parsed;
    } else if (role === 'slot-name' || role === 'slot-faction' || role === 'slot-ctrl' || role === 'slot-diff') {
      const idx = Number(el.dataset.idx);
      const slot = this.slots[idx];
      if (!slot) return;
      if (role === 'slot-name') slot.name = el.value.trim() || `Sovereign ${idx + 1}`;
      if (role === 'slot-faction') { slot.factionId = el.value as FactionId; this.render(); }
      if (role === 'slot-ctrl') { slot.controller = el.value === 'human' ? 'human' : 'ai'; this.render(); }
      if (role === 'slot-diff') slot.aiDifficulty = el.value as AiDifficulty;
    } else if (role === 'display-hc' || role === 'display-rm' || role === 'display-coords' || role === 'display-scale') {
      if (role === 'display-hc') this.displaySettings.highContrast = (el as HTMLInputElement).checked;
      if (role === 'display-rm') this.displaySettings.reducedMotion = (el as HTMLInputElement).checked;
      if (role === 'display-coords') this.displaySettings.showGridCoords = (el as HTMLInputElement).checked;
      if (role === 'display-scale') this.displaySettings.uiScale = Number(el.value) || 1;
      this.saveDisplaySettings();
    }
  }

  private render(): void {
    const muteLabel = this.audioState.muted ? 'Audio: Muted (M)' : 'Audio: On (M)';
    const topbar = `<div class="sota-menu-topbar">
      <button type="button" class="sota-btn sm" data-action="toggle-mute" data-testid="audio-mute-btn" aria-pressed="${this.audioState.muted}">${muteLabel}</button>
    </div>`;
    let body = '';
    if (this.view === 'title') body = this.renderTitleView();
    else if (this.view === 'skirmish' || this.view === 'hotseat') body = this.renderSetupView(this.view);
    else if (this.view === 'settings') body = this.renderSettingsView();
    else body = this.renderLoadView();
    this.root.innerHTML = `${topbar}${body}`;
  }

  private renderTitleView(): string {
    return `<div class="sota-menu-card narrow">
      <svg class="sota-title-crest" viewBox="0 0 64 64" aria-hidden="true">
        <polygon points="32,4 58,18 58,46 32,60 6,46 6,18" fill="rgba(212,175,55,0.12)" stroke="#d4af37" stroke-width="2"/>
        <polygon points="32,14 48,32 32,50 16,32" fill="rgba(56,189,248,0.22)" stroke="#f8e7b5" stroke-width="1.6"/>
        <circle cx="32" cy="32" r="5" fill="#d4af37"/>
      </svg>
      <h1 class="sota-menu-title">Sovereigns of the Arcane</h1>
      <p class="sota-menu-subtitle">Turn-Based Hexagonal Dark-Fantasy Strategy</p>
      <div class="sota-nav-stack">
        <button type="button" class="sota-btn primary" data-action="open-campaign" data-testid="menu-btn-campaign">Campaign (5 Realms)</button>
        <button type="button" class="sota-btn" data-action="open-skirmish" data-testid="menu-btn-skirmish">Skirmish</button>
        <button type="button" class="sota-btn" data-action="open-hotseat" data-testid="menu-btn-hotseat">Local Hotseat</button>
        <button type="button" class="sota-btn" data-action="start-tutorial" data-testid="menu-btn-tutorial">Interactive Tutorial</button>
        <button type="button" class="sota-btn" data-action="open-load" data-testid="menu-btn-load">Load Chronicle</button>
        <button type="button" class="sota-btn" data-action="open-settings" data-testid="menu-btn-settings">Settings &amp; Audio</button>
      </div>
      <div class="sota-meta">Offline Arcane Engine &middot; 4 Factions &middot; 32 Creatures &middot; 16 Spells</div>
    </div>`;
  }

  private renderSetupView(mode: 'skirmish' | 'hotseat'): string {
    const availableMaps = getMapsForPlayerCount(this.playerCount);
    const maps = availableMaps.length > 0 ? availableMaps : MAPS;
    const activeMap = maps.find((m) => strField(m, 'id') === this.selectedMapId) ?? maps[0];
    const mapDesc = strField(activeMap, 'description', 'Tactical hexagonal battleground.');

    const mapOptions = maps.map((m) => {
      const id = strField(m, 'id');
      const name = strField(m, 'name', id);
      const w = numField(m, 'width', 12);
      const h = numField(m, 'height', 10);
      return `<option value="${escapeHtml(id)}" ${id === this.selectedMapId ? 'selected' : ''}>${escapeHtml(name)} (${w}x${h})</option>`;
    }).join('');

    const slotRows = this.slots.map((slot, idx) => {
      const facObj = FACTION_LIST.find((f) => strField(f, 'id') === slot.factionId) ?? FACTION_LIST[0];
      const accent = getFactionAccent(facObj);
      const factionOpts = FACTION_LIST.map((f) => {
        const fid = strField(f, 'id');
        return `<option value="${escapeHtml(fid)}" ${fid === slot.factionId ? 'selected' : ''}>${escapeHtml(strField(f, 'name', fid))}</option>`;
      }).join('');
      const diffOpts = AI_DIFFICULTY_LIST.map((d) =>
        `<option value="${d}" ${d === slot.aiDifficulty ? 'selected' : ''}>${escapeHtml(getAiDifficultyDisplayName(d))}</option>`,
      ).join('');
      return `<div class="sota-slot-row">
        <span class="sota-swatch" style="background:${accent}"></span>
        <input class="sota-input" type="text" value="${escapeHtml(slot.name)}" data-role="slot-name" data-idx="${idx}" aria-label="Player ${idx + 1} name" />
        <select class="sota-select" data-role="slot-faction" data-idx="${idx}" aria-label="Player ${idx + 1} faction">${factionOpts}</select>
        <select class="sota-select" data-role="slot-ctrl" data-idx="${idx}" aria-label="Player ${idx + 1} controller">
          <option value="human" ${slot.controller === 'human' ? 'selected' : ''}>Human</option>
          <option value="ai" ${slot.controller === 'ai' ? 'selected' : ''}>AI</option>
        </select>
        <select class="sota-select" data-role="slot-diff" data-idx="${idx}" ${slot.controller === 'human' ? 'disabled' : ''} aria-label="Player ${idx + 1} AI difficulty">${diffOpts}</select>
      </div>`;
    }).join('');

    const heading = mode === 'hotseat' ? 'Local Hotseat Chamber' : 'Skirmish Setup Chamber';
    return `<div class="sota-menu-card">
      <div class="sota-section-hdr"><h2>${heading}</h2><button type="button" class="sota-btn sm" data-action="back-title">Back</button></div>
      <div class="sota-grid-2">
        <div class="sota-field">
          <label for="sota-map-select">Battleground Map</label>
          <select id="sota-map-select" class="sota-select" data-role="map-select" data-testid="setup-map-select">${mapOptions}</select>
          <span class="sota-meta" style="margin-top:4px">${escapeHtml(mapDesc)}</span>
        </div>
        <div class="sota-field">
          <label for="sota-player-count">Competing Sovereigns</label>
          <select id="sota-player-count" class="sota-select" data-role="player-count">
            <option value="2" ${this.playerCount === 2 ? 'selected' : ''}>2 Sovereigns</option>
            <option value="3" ${this.playerCount === 3 ? 'selected' : ''}>3 Sovereigns</option>
            <option value="4" ${this.playerCount === 4 ? 'selected' : ''}>4 Sovereigns</option>
          </select>
        </div>
      </div>
      <div class="sota-field"><label>Sovereign Roster</label>${slotRows}</div>
      <div class="sota-grid-2">
        <label class="sota-check"><input type="checkbox" data-role="fog-toggle" ${this.fogOfWar ? 'checked' : ''}/> Enable Fog of War</label>
        <div class="sota-field" style="margin:0">
          <label for="sota-seed-input">Deterministic Match Seed</label>
          <div style="display:flex;gap:8px">
            <input id="sota-seed-input" class="sota-input" type="number" min="1" value="${this.seed}" data-role="seed-input" style="flex:1"/>
            <button type="button" class="sota-btn sm" data-action="randomize-seed">Roll</button>
          </div>
        </div>
      </div>
      <div class="sota-actions">
        <button type="button" class="sota-btn" data-action="back-title">Cancel</button>
        <button type="button" class="sota-btn primary" data-action="forge-battle" data-testid="setup-btn-forge">Forge Battle</button>
      </div>
    </div>`;
  }

  private renderSettingsView(): string {
    const slider = (label: string, key: keyof Omit<AudioControlState, 'muted'>, testId: string): string => {
      const pct = Math.round(this.audioState[key] * 100);
      return `<div class="sota-slider-row">
        <label for="sota-${key}">${label}</label>
        <input id="sota-${key}" type="range" min="0" max="100" value="${pct}" data-audio-slider="${key}" data-testid="${testId}"/>
        <span data-audio-val="${key}">${pct}%</span>
      </div>`;
    };
    return `<div class="sota-menu-card">
      <div class="sota-section-hdr"><h2>Settings &amp; Arcane Audio</h2><button type="button" class="sota-btn sm" data-action="back-title">Back</button></div>
      <div class="sota-field"><label>Procedural Audio Mix</label>
        ${slider('Master Volume', 'master', 'slider-master')}
        ${slider('Music Volume', 'music', 'slider-music')}
        ${slider('SFX Volume', 'sfx', 'slider-sfx')}
        ${slider('Ambient Volume', 'ambient', 'slider-ambient')}
      </div>
      <div class="sota-field"><label>Display &amp; Accessibility</label>
        <label class="sota-check"><input type="checkbox" data-role="display-hc" ${this.displaySettings.highContrast ? 'checked' : ''}/> High-Contrast Gilded Borders</label>
        <label class="sota-check"><input type="checkbox" data-role="display-rm" ${this.displaySettings.reducedMotion ? 'checked' : ''}/> Reduced Motion Animations</label>
        <label class="sota-check"><input type="checkbox" data-role="display-coords" ${this.displaySettings.showGridCoords ? 'checked' : ''}/> Display Axial Hex Coordinates</label>
      </div>
      <div class="sota-field">
        <label for="sota-ui-scale">HUD Scale</label>
        <select id="sota-ui-scale" class="sota-select" data-role="display-scale">
          <option value="0.9" ${this.displaySettings.uiScale === 0.9 ? 'selected' : ''}>90% Compact</option>
          <option value="1" ${this.displaySettings.uiScale === 1 ? 'selected' : ''}>100% Standard</option>
          <option value="1.1" ${this.displaySettings.uiScale === 1.1 ? 'selected' : ''}>110% Large (4K)</option>
        </select>
      </div>
      <div class="sota-actions"><button type="button" class="sota-btn primary" data-action="back-title">Done</button></div>
    </div>`;
  }

  private renderLoadView(): string {
    const items = this.saveSlots.filter((s) => !s.isEmpty);
    const content = items.length === 0
      ? '<p class="sota-menu-subtitle">No saved chronicles found. Save during any battle to resume here.</p>'
      : items.map((slot) => `<div class="sota-save-item">
          <div>
            <strong>${escapeHtml(slot.label)}</strong>
            <div class="sota-meta" style="margin-top:4px">${escapeHtml(slot.mapName)} &middot; Turn ${slot.turn} &middot; ${escapeHtml(slot.factionName)} &middot; ${escapeHtml(slot.savedAt)}</div>
          </div>
          <div style="display:flex;gap:8px">
            <button type="button" class="sota-btn primary sm" data-action="load-slot" data-slot-id="${escapeHtml(slot.slotId)}">Load</button>
            <button type="button" class="sota-btn danger sm" data-action="delete-slot" data-slot-id="${escapeHtml(slot.slotId)}">Delete</button>
          </div>
        </div>`).join('');
    return `<div class="sota-menu-card">
      <div class="sota-section-hdr"><h2>Load Chronicle</h2><button type="button" class="sota-btn sm" data-action="back-title">Back</button></div>
      ${content}
      <div class="sota-actions"><button type="button" class="sota-btn" data-action="back-title">Return</button></div>
    </div>`;
  }
}

