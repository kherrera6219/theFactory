import Phaser from 'phaser';
import { normalizeAiDifficulty, type AiDifficulty } from './ai/aiProfiles';
import * as TacticalAiModule from './ai/tacticalAi';
import { audioManager, DEFAULT_AUDIO_MIX, type AudioMixSettings, type MusicTrack, type SfxCueId } from './audio/audioManager';
import { CAMPAIGN_STAGES, getCampaignStage } from './data/campaign';
import { FACTION_LIST } from './data/factions';
import { DEFAULT_MAP_ID, getMapById } from './data/maps';
import { TUTORIAL_MAP_ID, TUTORIAL_STEPS } from './data/tutorial';
import * as GameStateModule from './engine/gameState';
import * as BattleSceneModule from './scenes/BattleScene';
import type { FactionId } from './types/content';
import type { GameAction, GameEvent, GameState, PlayerId } from './types/game';
import * as HudOverlayModule from './ui/HudOverlay';

export type AppScreen = 'menu' | 'battle' | 'victory' | 'defeat';
export type MatchMode = 'skirmish' | 'campaign' | 'tutorial' | 'hotseat';

export interface PlayerSetupOption {
  name?: string;
  factionId: FactionId;
  isAi: boolean;
  aiDifficulty?: AiDifficulty;
}

export interface SkirmishConfig {
  mapId: string;
  players: PlayerSetupOption[];
  fogOfWar?: boolean;
  seed?: number;
}

export interface SaveSlotMeta {
  slotId: string;
  label: string;
  savedAt: string;
  mode: MatchMode;
  turnNumber: number;
  mapId: string;
}

interface SaveSlotPayload {
  schemaVersion: 1;
  slotId: string;
  label: string;
  savedAt: string;
  mode: MatchMode;
  campaignStageIndex: number | null;
  state: GameState;
}

export interface CampaignProgress {
  schemaVersion: 1;
  unlockedStageIndex: number;
  completedStages: number[];
}

interface DesktopIpcResult<T = unknown> {
  ok: boolean;
  data?: T;
  error?: string;
}

interface DesktopSlotFileMeta {
  slotId: string;
  modifiedAt: string;
  sizeBytes: number;
}

interface DesktopBridge {
  isDesktop: boolean;
  getAppInfo(): Promise<{ name: string; version: string; platform: string; isDesktop: boolean }>;
  saveSlot(slotId: string, payloadJson: string): Promise<DesktopIpcResult>;
  loadSlot(slotId: string): Promise<DesktopIpcResult<string>>;
  deleteSlot(slotId: string): Promise<DesktopIpcResult>;
  listSlots(): Promise<DesktopIpcResult<DesktopSlotFileMeta[]>>;
  toggleFullscreen(): Promise<boolean>;
  quitApp(): Promise<void>;
}

declare global {
  interface Window {
    sovereignsDesktop?: DesktopBridge;
  }
}

type AnyRecord = Record<string, unknown>;

const STORAGE_PREFIX = 'sovereigns_arcane_save_';
const CAMPAIGN_STORAGE_KEY = 'sovereigns_arcane_campaign_v1';
const SLOT_ID_PATTERN = /^[a-zA-Z0-9_-]{1,48}$/;
const AI_STEP_DELAY_MS = 260;
const AI_MAX_ACTIONS_PER_TURN = 40;

function isRecord(value: unknown): value is AnyRecord {
  return typeof value === 'object' && value !== null;
}

function invokeOptional(target: unknown, methodNames: string[], ...args: unknown[]): unknown {
  if (!isRecord(target)) {
    return undefined;
  }
  for (const name of methodNames) {
    const fn = target[name];
    if (typeof fn === 'function') {
      return (fn as (...a: unknown[]) => unknown).apply(target, args);
    }
  }
  return undefined;
}

function resolveConstructor(mod: unknown, names: string[]): (new (...args: unknown[]) => unknown) | null {
  if (!isRecord(mod)) {
    return null;
  }
  for (const name of names) {
    const candidate = mod[name];
    if (typeof candidate === 'function') {
      return candidate as new (...args: unknown[]) => unknown;
    }
  }
  return null;
}

export class AppController {
  private readonly gameContainer: HTMLElement;
  private readonly hudRoot: HTMLElement;
  private phaserGame: Phaser.Game | null = null;
  private battleScene: unknown = null;
  private hudOverlay: unknown = null;

  private screen: AppScreen = 'menu';
  private mode: MatchMode = 'skirmish';
  private state: GameState | null = null;
  private lastConfig: SkirmishConfig | null = null;
  private campaignStageIndex: number | null = null;
  private campaignProgress: CampaignProgress = {
    schemaVersion: 1,
    unlockedStageIndex: 0,
    completedStages: [],
  };

  private aiTimerId: number | null = null;
  private aiTurnActionCount = 0;
  private disposed = false;

  private readonly boundKeyDown: (event: KeyboardEvent) => void;
  private readonly boundResize: () => void;

  constructor(gameContainer: HTMLElement, hudRoot: HTMLElement) {
    this.gameContainer = gameContainer;
    this.hudRoot = hudRoot;
    this.boundKeyDown = this.handleKeyDown.bind(this);
    this.boundResize = this.handleWindowResize.bind(this);
  }

  public boot(): void {
    this.campaignProgress = this.loadCampaignProgress();
    this.mountPhaserGame();
    this.mountHudOverlay();
    window.addEventListener('keydown', this.boundKeyDown);
    window.addEventListener('resize', this.boundResize);
    this.setAudioMusicTrack('menu');
    this.syncViews([]);
  }

  public dispose(): void {
    if (this.disposed) {
      return;
    }
    this.disposed = true;
    this.clearAiTimer();
    window.removeEventListener('keydown', this.boundKeyDown);
    window.removeEventListener('resize', this.boundResize);
    invokeOptional(this.hudOverlay, ['destroy', 'dispose', 'unmount']);
    this.hudOverlay = null;
    if (this.phaserGame) {
      this.phaserGame.destroy(true);
      this.phaserGame = null;
    }
    this.battleScene = null;
  }

  public getState(): GameState | null {
    return this.state;
  }

  public getScreen(): AppScreen {
    return this.screen;
  }

  public getMode(): MatchMode {
    return this.mode;
  }

  public isDesktopApp(): boolean {
    return Boolean(window.sovereignsDesktop?.isDesktop);
  }

  public getCampaignProgress(): CampaignProgress {
    return { ...this.campaignProgress, completedStages: [...this.campaignProgress.completedStages] };
  }

  public startSkirmish(config: SkirmishConfig): GameState | null {
    this.clearAiTimer();
    this.mode = 'skirmish';
    this.campaignStageIndex = null;
    this.lastConfig = config;
    return this.initializeMatch(config);
  }

  public startHotseat(config: SkirmishConfig): GameState | null {
    this.clearAiTimer();
    this.mode = 'hotseat';
    this.campaignStageIndex = null;
    const hotseatConfig: SkirmishConfig = {
      ...config,
      players: config.players.map((p, idx) => ({
        ...p,
        name: p.name ?? `Sovereign ${idx + 1}`,
        isAi: false,
      })),
    };
    this.lastConfig = hotseatConfig;
    return this.initializeMatch(hotseatConfig);
  }

  public startTutorial(): GameState | null {
    this.clearAiTimer();
    this.mode = 'tutorial';
    this.campaignStageIndex = null;
    const config: SkirmishConfig = {
      mapId: TUTORIAL_MAP_ID,
      fogOfWar: false,
      seed: 1001,
      players: [
        { name: 'Initiate Sovereign', factionId: FACTION_LIST[0].id, isAi: false },
        { name: 'Training Construct', factionId: FACTION_LIST[1].id, isAi: true, aiDifficulty: 'easy' },
      ],
    };
    this.lastConfig = config;
    const created = this.initializeMatch(config);
    invokeOptional(this.hudOverlay, ['setTutorialSteps', 'startTutorial'], TUTORIAL_STEPS);
    return created;
  }

  public startCampaignStage(stageIndex: number): GameState | null {
    this.clearAiTimer();
    const clamped = Math.max(0, Math.min(stageIndex, CAMPAIGN_STAGES.length - 1));
    const stage = getCampaignStage(clamped) ?? CAMPAIGN_STAGES[clamped];
    if (!stage) {
      return null;
    }
    this.mode = 'campaign';
    this.campaignStageIndex = clamped;
    const stageRec = stage as unknown as AnyRecord;
    const mapId = typeof stageRec.mapId === 'string' ? stageRec.mapId : DEFAULT_MAP_ID;
    const playerFaction = (stageRec.playerFactionId as FactionId | undefined) ?? FACTION_LIST[0].id;
    const enemyFaction = (stageRec.enemyFactionId as FactionId | undefined) ?? FACTION_LIST[(clamped + 1) % FACTION_LIST.length].id;
    const difficulty = normalizeAiDifficulty(typeof stageRec.aiDifficulty === 'string' ? stageRec.aiDifficulty : 'normal');
    const config: SkirmishConfig = {
      mapId,
      fogOfWar: Boolean(stageRec.fogOfWar ?? false),
      seed: typeof stageRec.seed === 'number' ? stageRec.seed : 5000 + clamped * 137,
      players: [
        { name: 'Campaign Sovereign', factionId: playerFaction, isAi: false },
        { name: typeof stageRec.enemyName === 'string' ? stageRec.enemyName : 'Rival Sovereign', factionId: enemyFaction, isAi: true, aiDifficulty: difficulty },
      ],
    };
    this.lastConfig = config;
    return this.initializeMatch(config);
  }

  public restartMatch(): GameState | null {
    if (this.mode === 'campaign' && this.campaignStageIndex !== null) {
      return this.startCampaignStage(this.campaignStageIndex);
    }
    if (this.mode === 'tutorial') {
      return this.startTutorial();
    }
    if (this.lastConfig) {
      return this.mode === 'hotseat' ? this.startHotseat(this.lastConfig) : this.startSkirmish(this.lastConfig);
    }
    return null;
  }

  public returnToMenu(): void {
    this.clearAiTimer();
    this.screen = 'menu';
    this.setAudioMusicTrack('menu');
    this.playSfx('ui_grimoire_open');
    this.syncViews([]);
  }

  public dispatchPlayerAction(action: GameAction): boolean {
    if (!this.state || this.screen !== 'battle') {
      return false;
    }
    return this.applyAction(action);
  }

  public endTurn(): boolean {
    if (!this.state || this.screen !== 'battle') {
      return false;
    }
    const activeId = this.getActivePlayerId(this.state);
    if (!activeId) {
      return false;
    }
    return this.applyAction({ type: 'END_TURN', playerId: activeId } as unknown as GameAction);
  }

  public async saveMatch(slotId: string, label?: string): Promise<boolean> {
    if (!this.state || !SLOT_ID_PATTERN.test(slotId)) {
      return false;
    }
    const stateRec = this.state as unknown as AnyRecord;
    const payload: SaveSlotPayload = {
      schemaVersion: 1,
      slotId,
      label: (label?.trim() || `Turn ${Number(stateRec.turnNumber ?? 1)}`).slice(0, 64),
      savedAt: new Date().toISOString(),
      mode: this.mode,
      campaignStageIndex: this.campaignStageIndex,
      state: GameStateModule.cloneGameState(this.state),
    };
    const serialized = JSON.stringify(payload);
    const desktop = window.sovereignsDesktop;
    if (desktop?.isDesktop) {
      const res = await desktop.saveSlot(slotId, serialized);
      return res.ok;
    }
    try {
      window.localStorage.setItem(`${STORAGE_PREFIX}${slotId}`, serialized);
      return true;
    } catch {
      return false;
    }
  }

  public async loadMatch(slotId: string): Promise<boolean> {
    if (!SLOT_ID_PATTERN.test(slotId)) {
      return false;
    }
    let raw: string | null = null;
    const desktop = window.sovereignsDesktop;
    if (desktop?.isDesktop) {
      const res = await desktop.loadSlot(slotId);
      if (res.ok && typeof res.data === 'string') {
        raw = res.data;
      }
    } else {
      try {
        raw = window.localStorage.getItem(`${STORAGE_PREFIX}${slotId}`);
      } catch {
        raw = null;
      }
    }
    if (!raw) {
      return false;
    }
    const parsed = this.validateSavePayload(raw);
    if (!parsed) {
      return false;
    }
    this.clearAiTimer();
    this.mode = parsed.mode;
    this.campaignStageIndex = parsed.campaignStageIndex;
    this.state = GameStateModule.cloneGameState(parsed.state);
    this.screen = 'battle';
    this.setAudioMusicTrack('battle');
    this.playSfx('ui_grimoire_open');
    this.syncViews([]);
    this.scheduleAiTurnIfNeeded();
    return true;
  }

  public async deleteSaveSlot(slotId: string): Promise<boolean> {
    if (!SLOT_ID_PATTERN.test(slotId)) {
      return false;
    }
    const desktop = window.sovereignsDesktop;
    if (desktop?.isDesktop) {
      const res = await desktop.deleteSlot(slotId);
      return res.ok;
    }
    try {
      window.localStorage.removeItem(`${STORAGE_PREFIX}${slotId}`);
      return true;
    } catch {
      return false;
    }
  }

  public async listSaveSlots(): Promise<SaveSlotMeta[]> {
    const metas: SaveSlotMeta[] = [];
    const desktop = window.sovereignsDesktop;
    if (desktop?.isDesktop) {
      const listRes = await desktop.listSlots();
      if (listRes.ok && Array.isArray(listRes.data)) {
        for (const item of listRes.data) {
          const loaded = await desktop.loadSlot(item.slotId);
          const parsed = loaded.ok && typeof loaded.data === 'string' ? this.validateSavePayload(loaded.data) : null;
          if (parsed) {
            metas.push(this.extractSaveMeta(parsed));
          }
        }
      }
      return metas.sort((a, b) => b.savedAt.localeCompare(a.savedAt));
    }
    try {
      for (let i = 0; i < window.localStorage.length; i += 1) {
        const key = window.localStorage.key(i);
        if (!key || !key.startsWith(STORAGE_PREFIX)) {
          continue;
        }
        const raw = window.localStorage.getItem(key);
        const parsed = raw ? this.validateSavePayload(raw) : null;
        if (parsed) {
          metas.push(this.extractSaveMeta(parsed));
        }
      }
    } catch {
      return [];
    }
    return metas.sort((a, b) => b.savedAt.localeCompare(a.savedAt));
  }

  public getAudioSettings(): AudioMixSettings {
    const current = invokeOptional(audioManager, ['getSettings']);
    return isRecord(current) ? (current as unknown as AudioMixSettings) : { ...DEFAULT_AUDIO_MIX };
  }

  public updateAudioSettings(partial: Partial<AudioMixSettings>): AudioMixSettings {
    invokeOptional(audioManager, ['applySettings', 'updateSettings'], partial);
    return this.getAudioSettings();
  }

  public toggleMute(): boolean {
    const current = this.getAudioSettings();
    const nextMuted = !current.muted;
    invokeOptional(audioManager, ['setMuted', 'applySettings'], nextMuted ? { muted: true } : { muted: false });
    return nextMuted;
  }

  public async toggleFullscreen(): Promise<void> {
    if (window.sovereignsDesktop?.isDesktop) {
      await window.sovereignsDesktop.toggleFullscreen();
      return;
    }
    if (document.fullscreenElement) {
      await document.exitFullscreen().catch(() => undefined);
    } else {
      await document.documentElement.requestFullscreen?.().catch(() => undefined);
    }
  }

  public async quitDesktopApp(): Promise<void> {
    if (window.sovereignsDesktop?.isDesktop) {
      await window.sovereignsDesktop.quitApp();
    }
  }

  private mountPhaserGame(): void {
    const SceneCtor = resolveConstructor(BattleSceneModule, ['BattleScene', 'default']);
    const sceneInstance = SceneCtor ? new SceneCtor() : undefined;
    this.battleScene = sceneInstance ?? null;
    invokeOptional(this.battleScene, ['setActionCallback', 'onAction', 'setController'], (action: GameAction) => {
      this.dispatchPlayerAction(action);
    });
    const width = Math.max(320, this.gameContainer.clientWidth || window.innerWidth);
    const height = Math.max(240, this.gameContainer.clientHeight || window.innerHeight);
    this.phaserGame = new Phaser.Game({
      type: Phaser.AUTO,
      parent: this.gameContainer,
      width,
      height,
      backgroundColor: '#0b0e17',
      antialias: true,
      scale: {
        mode: Phaser.Scale.RESIZE,
        autoCenter: Phaser.Scale.CENTER_BOTH,
      },
      scene: sceneInstance ? [sceneInstance as Phaser.Scene] : [],
    });
  }

  private mountHudOverlay(): void {
    const HudCtor = resolveConstructor(HudOverlayModule, ['HudOverlay', 'default']);
    if (!HudCtor) {
      return;
    }
    this.hudOverlay = new HudCtor(this.hudRoot, {
      onStartSkirmish: (cfg: SkirmishConfig) => this.startSkirmish(cfg),
      onStartHotseat: (cfg: SkirmishConfig) => this.startHotseat(cfg),
      onStartTutorial: () => this.startTutorial(),
      onStartCampaignStage: (stageIdx: number) => this.startCampaignStage(stageIdx),
      onDispatchAction: (action: GameAction) => this.dispatchPlayerAction(action),
      onEndTurn: () => this.endTurn(),
      onRestartMatch: () => this.restartMatch(),
      onReturnToMenu: () => this.returnToMenu(),
      onSaveMatch: (slotId: string, label?: string) => this.saveMatch(slotId, label),
      onLoadMatch: (slotId: string) => this.loadMatch(slotId),
      onDeleteSave: (slotId: string) => this.deleteSaveSlot(slotId),
      onListSaves: () => this.listSaveSlots(),
      onUpdateAudio: (partial: Partial<AudioMixSettings>) => this.updateAudioSettings(partial),
      onToggleMute: () => this.toggleMute(),
      onToggleFullscreen: () => this.toggleFullscreen(),
      onQuitApp: () => this.quitDesktopApp(),
    });
  }

  private initializeMatch(config: SkirmishConfig): GameState | null {
    const mapDef = getMapById(config.mapId) ?? getMapById(DEFAULT_MAP_ID);
    const seed = typeof config.seed === 'number' ? config.seed : Date.now() & 0x7fffffff;
    const created = invokeOptional(GameStateModule, ['createGameState', 'createInitialGameState', 'initGameState'], {
      mapId: mapDef?.id ?? config.mapId,
      map: mapDef,
      players: config.players,
      fogOfWar: Boolean(config.fogOfWar),
      seed,
    });
    if (!isRecord(created)) {
      return null;
    }
    this.state = created as unknown as GameState;
    this.screen = 'battle';
    this.aiTurnActionCount = 0;
    this.setAudioMusicTrack('battle');
    this.playSfx('match_horn_commence');
    this.syncViews([]);
    this.scheduleAiTurnIfNeeded();
    return this.state;
  }

  private applyAction(action: GameAction): boolean {
    if (!this.state) {
      return false;
    }
    const result = GameStateModule.dispatchAction(this.state, action) as unknown;
    if (!isRecord(result) || result.ok === false) {
      return false;
    }
    if (isRecord(result.state)) {
      this.state = result.state as unknown as GameState;
    }
    const events = Array.isArray(result.events) ? (result.events as GameEvent[]) : [];
    this.playAudioForEvents(events);
    this.evaluateMatchOutcome();
    this.syncViews(events);
    if (this.screen === 'battle') {
      this.scheduleAiTurnIfNeeded();
    }
    return true;
  }

  private evaluateMatchOutcome(): void {
    if (!this.state || this.screen !== 'battle') {
      return;
    }
    const outcome = GameStateModule.checkVictoryConditions(this.state) as unknown;
    if (!isRecord(outcome) || !outcome.winnerId) {
      return;
    }
    const winnerId = String(outcome.winnerId);
    const players = GameStateModule.getPlayers(this.state);
    const winner = players.find((p) => String((p as unknown as AnyRecord).id) === winnerId);
    const winnerIsHuman = Boolean(winner && !(winner as unknown as AnyRecord).isAi);
    this.clearAiTimer();
    this.screen = winnerIsHuman || this.mode === 'hotseat' ? 'victory' : 'defeat';
    this.setAudioMusicTrack(this.screen === 'victory' ? 'victory' : 'defeat');
    if (this.screen === 'victory' && this.mode === 'campaign' && this.campaignStageIndex !== null) {
      this.markCampaignStageCompleted(this.campaignStageIndex);
    }
  }

  private scheduleAiTurnIfNeeded(): void {
    this.clearAiTimer();
    if (this.disposed || !this.state || this.screen !== 'battle') {
      return;
    }
    const activePlayer = this.getActivePlayer(this.state);
    if (!activePlayer || !activePlayer.isAi) {
      this.aiTurnActionCount = 0;
      return;
    }
    const activeId = String(activePlayer.id) as PlayerId;
    this.aiTimerId = window.setTimeout(() => {
      this.aiTimerId = null;
      if (this.disposed || !this.state || this.screen !== 'battle') {
        return;
      }
      if (this.aiTurnActionCount >= AI_MAX_ACTIONS_PER_TURN) {
        this.aiTurnActionCount = 0;
        this.applyAction({ type: 'END_TURN', playerId: activeId } as unknown as GameAction);
        return;
      }
      const difficulty = normalizeAiDifficulty(typeof activePlayer.aiDifficulty === 'string' ? activePlayer.aiDifficulty : 'normal');
      const nextAction = TacticalAiModule.chooseNextAiAction(this.state, activeId, { difficulty });
      this.aiTurnActionCount += 1;
      if (!nextAction) {
        this.aiTurnActionCount = 0;
        this.applyAction({ type: 'END_TURN', playerId: activeId } as unknown as GameAction);
        return;
      }
      const applied = this.applyAction(nextAction);
      if (!applied) {
        this.aiTurnActionCount = 0;
        this.applyAction({ type: 'END_TURN', playerId: activeId } as unknown as GameAction);
      }
    }, AI_STEP_DELAY_MS);
  }

  private clearAiTimer(): void {
    if (this.aiTimerId !== null) {
      window.clearTimeout(this.aiTimerId);
      this.aiTimerId = null;
    }
  }

  private syncViews(events: GameEvent[]): void {
    const snapshot = {
      screen: this.screen,
      mode: this.mode,
      state: this.state,
      campaignStageIndex: this.campaignStageIndex,
      campaignProgress: this.getCampaignProgress(),
      audioSettings: this.getAudioSettings(),
      isDesktop: this.isDesktopApp(),
      events,
    };
    invokeOptional(this.battleScene, ['syncState', 'setGameState', 'updateState'], this.state, events);
    invokeOptional(this.hudOverlay, ['render', 'update', 'syncState'], snapshot);
  }

  private playAudioForEvents(events: GameEvent[]): void {
    for (const evt of events) {
      const type = String((evt as unknown as AnyRecord).type ?? '');
      if (type.includes('SUMMON')) {
        this.playSfx('vfx_summon_ember');
      } else if (type.includes('CAPTURE')) {
        this.playSfx('vfx_conduit_capture');
      } else if (type.includes('EVOLV')) {
        this.playSfx('vfx_creature_evolve');
      } else if (type.includes('SPELL')) {
        this.playSfx('vfx_spell_detonate_fatal');
      } else if (type.includes('COMBAT') || type.includes('ATTACK')) {
        this.playSfx('combat_melee_strike');
      } else if (type.includes('MOVE')) {
        this.playSfx('unit_move_step');
      }
    }
  }

  private setAudioMusicTrack(track: MusicTrack): void {
    invokeOptional(audioManager, ['setMusicTrack', 'playMusic'], track);
  }

  private playSfx(cue: SfxCueId): void {
    invokeOptional(audioManager, ['playSfx', 'play'], cue);
  }

  private handleKeyDown(event: KeyboardEvent): void {
    const target = event.target as HTMLElement | null;
    const tag = target?.tagName?.toLowerCase();
    if (tag === 'input' || tag === 'textarea' || tag === 'select') {
      return;
    }
    if (event.key === 'm' || event.key === 'M') {
      this.toggleMute();
      this.syncViews([]);
    } else if (event.key === 'Escape' && this.screen === 'battle') {
      invokeOptional(this.battleScene, ['clearSelection', 'cancelAction']);
      invokeOptional(this.hudOverlay, ['closeDrawers', 'cancelSelection']);
    } else if ((event.key === 'e' || event.key === 'E') && this.screen === 'battle' && this.state) {
      const active = this.getActivePlayer(this.state);
      if (active && !active.isAi) {
        this.endTurn();
      }
    } else if (event.key === 'F11') {
      event.preventDefault();
      void this.toggleFullscreen();
    }
  }

  private handleWindowResize(): void {
    if (!this.phaserGame) {
      return;
    }
    const width = Math.max(320, this.gameContainer.clientWidth || window.innerWidth);
    const height = Math.max(240, this.gameContainer.clientHeight || window.innerHeight);
    this.phaserGame.scale.resize(width, height);
  }

  private getActivePlayerId(state: GameState): PlayerId | null {
    const rec = state as unknown as AnyRecord;
    const activeId = rec.activePlayerId ?? rec.currentPlayerId;
    return typeof activeId === 'string' ? (activeId as PlayerId) : null;
  }

  private getActivePlayer(state: GameState): AnyRecord | null {
    const activeId = this.getActivePlayerId(state);
    if (!activeId) {
      return null;
    }
    const players = GameStateModule.getPlayers(state);
    const found = players.find((p) => String((p as unknown as AnyRecord).id) === activeId);
    return isRecord(found) ? found : null;
  }

  private validateSavePayload(raw: string): SaveSlotPayload | null {
    try {
      const parsed: unknown = JSON.parse(raw);
      if (!isRecord(parsed) || parsed.schemaVersion !== 1) {
        return null;
      }
      if (typeof parsed.slotId !== 'string' || !SLOT_ID_PATTERN.test(parsed.slotId)) {
        return null;
      }
      if (typeof parsed.label !== 'string' || typeof parsed.savedAt !== 'string') {
        return null;
      }
      if (!['skirmish', 'campaign', 'tutorial', 'hotseat'].includes(String(parsed.mode))) {
        return null;
      }
      if (!isRecord(parsed.state) || !Array.isArray((parsed.state as AnyRecord).players)) {
        return null;
      }
      return parsed as unknown as SaveSlotPayload;
    } catch {
      return null;
    }
  }

  private extractSaveMeta(payload: SaveSlotPayload): SaveSlotMeta {
    const stateRec = payload.state as unknown as AnyRecord;
    return {
      slotId: payload.slotId,
      label: payload.label,
      savedAt: payload.savedAt,
      mode: payload.mode,
      turnNumber: Number(stateRec.turnNumber ?? 1),
      mapId: typeof stateRec.mapId === 'string' ? stateRec.mapId : DEFAULT_MAP_ID,
    };
  }

  private loadCampaignProgress(): CampaignProgress {
    try {
      const raw = window.localStorage.getItem(CAMPAIGN_STORAGE_KEY);
      if (!raw) {
        return { schemaVersion: 1, unlockedStageIndex: 0, completedStages: [] };
      }
      const parsed: unknown = JSON.parse(raw);
      if (!isRecord(parsed) || parsed.schemaVersion !== 1) {
        return { schemaVersion: 1, unlockedStageIndex: 0, completedStages: [] };
      }
      const completed = Array.isArray(parsed.completedStages)
        ? parsed.completedStages.filter((n): n is number => typeof n === 'number' && Number.isInteger(n) && n >= 0)
        : [];
      const unlocked = typeof parsed.unlockedStageIndex === 'number' && Number.isInteger(parsed.unlockedStageIndex)
        ? Math.max(0, Math.min(parsed.unlockedStageIndex, CAMPAIGN_STAGES.length - 1))
        : 0;
      return { schemaVersion: 1, unlockedStageIndex: unlocked, completedStages: Array.from(new Set(completed)) };
    } catch {
      return { schemaVersion: 1, unlockedStageIndex: 0, completedStages: [] };
    }
  }

  private markCampaignStageCompleted(stageIndex: number): void {
    if (!this.campaignProgress.completedStages.includes(stageIndex)) {
      this.campaignProgress.completedStages.push(stageIndex);
    }
    const nextUnlocked = Math.min(CAMPAIGN_STAGES.length - 1, Math.max(this.campaignProgress.unlockedStageIndex, stageIndex + 1));
    this.campaignProgress.unlockedStageIndex = nextUnlocked;
    try {
      window.localStorage.setItem(CAMPAIGN_STORAGE_KEY, JSON.stringify(this.campaignProgress));
    } catch {
      // Storage quota or restricted mode; keep in-memory progress.
    }
  }
}

