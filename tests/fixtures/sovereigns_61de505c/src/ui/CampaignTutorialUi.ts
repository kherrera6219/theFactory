import type { AiDifficulty } from '../ai/aiProfiles';
import { audioManager, type SfxCueId } from '../audio/audioManager';
import { CAMPAIGN_STAGES } from '../data/campaign';
import { getFactionById } from '../data/factions';
import { getMapById } from '../data/maps';
import { TUTORIAL_STEPS } from '../data/tutorial';
import type { FactionId } from '../types/content';
import type { GameEvent, GameState } from '../types/game';

export const CAMPAIGN_STORAGE_KEY = 'sota_campaign_progress_v1';
const STYLE_ELEMENT_ID = 'sota-campaign-tutorial-styles';

export interface CampaignProgress {
  version: 1;
  completedStageIds: string[];
  unlockedStageIndex: number;
  lastPlayedStageId: string | null;
  updatedAt: string;
}

export interface NormalizedCampaignStage {
  id: string;
  stageNumber: number;
  title: string;
  subtitle: string;
  description: string;
  objective: string;
  mapId: string;
  playerFaction: FactionId;
  enemyFactions: FactionId[];
  aiDifficulty: AiDifficulty;
  fogOfWar: boolean;
  startingMana: number;
}

export interface NormalizedTutorialStep {
  id: string;
  index: number;
  title: string;
  instruction: string;
  hint: string;
  expectedAction: string;
  highlightSelector: string;
}

export interface CampaignLaunchConfig {
  stageId: string;
  stageIndex: number;
  title: string;
  mapId: string;
  playerFaction: FactionId;
  enemyFactions: FactionId[];
  aiDifficulty: AiDifficulty;
  fogOfWar: boolean;
  startingMana: number;
}

export interface CampaignTutorialUiCallbacks {
  onLaunchCampaignStage?: (config: CampaignLaunchConfig) => void;
  onCloseCampaignMap?: () => void;
  onTutorialStepChange?: (stepIndex: number, step: NormalizedTutorialStep) => void;
  onTutorialComplete?: () => void;
  onTutorialSkip?: () => void;
}

function asRecord(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' ? (value as Record<string, unknown>) : {};
}

function readStr(rec: Record<string, unknown>, keys: string[], fallback: string): string {
  for (const key of keys) {
    const val = rec[key];
    if (typeof val === 'string' && val.trim().length > 0) return val.trim();
  }
  return fallback;
}

function readNum(rec: Record<string, unknown>, keys: string[], fallback: number): number {
  for (const key of keys) {
    const val = rec[key];
    if (typeof val === 'number' && Number.isFinite(val)) return val;
  }
  return fallback;
}

function readBool(rec: Record<string, unknown>, keys: string[], fallback: boolean): boolean {
  for (const key of keys) {
    const val = rec[key];
    if (typeof val === 'boolean') return val;
  }
  return fallback;
}

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function playUiSfx(cue: SfxCueId): void {
  try {
    const engine = audioManager as unknown as { playSfx?: (id: SfxCueId) => void; play?: (id: SfxCueId) => void };
    if (typeof engine.playSfx === 'function') engine.playSfx(cue);
    else if (typeof engine.play === 'function') engine.play(cue);
  } catch {
    // Non-critical in headless or locked audio contexts.
  }
}

function normalizeCampaignStages(): NormalizedCampaignStage[] {
  return CAMPAIGN_STAGES.map((raw, idx) => {
    const r = asRecord(raw);
    const enemyListRaw = r['enemyFactions'] ?? r['opponents'] ?? r['aiFactions'];
    const enemyFactions: FactionId[] = [];
    if (Array.isArray(enemyListRaw)) {
      for (const item of enemyListRaw) {
        if (typeof item === 'string' && item.trim()) enemyFactions.push(item.trim() as FactionId);
        else if (item && typeof item === 'object') {
          const f = readStr(asRecord(item), ['factionId', 'faction', 'id'], '');
          if (f) enemyFactions.push(f as FactionId);
        }
      }
    }
    if (enemyFactions.length === 0) {
      enemyFactions.push(readStr(r, ['enemyFaction', 'enemyFactionId'], 'astral_conclave') as FactionId);
    }
    return {
      id: readStr(r, ['id', 'stageId'], `stage-${idx + 1}`),
      stageNumber: readNum(r, ['stageNumber', 'order', 'number'], idx + 1),
      title: readStr(r, ['title', 'name'], `Stage ${idx + 1}`),
      subtitle: readStr(r, ['subtitle', 'chapter', 'act'], `Chronicle ${idx + 1}`),
      description: readStr(r, ['description', 'briefing', 'lore', 'narrative'], 'Defeat the rival Sovereign to secure the leyline nexus.'),
      objective: readStr(r, ['objective', 'victoryCondition', 'goal'], 'Defeat all enemy Sovereigns.'),
      mapId: readStr(r, ['mapId', 'map'], 'shattered-leylines'),
      playerFaction: readStr(r, ['playerFaction', 'playerFactionId', 'factionId'], 'ember_dominion') as FactionId,
      enemyFactions,
      aiDifficulty: readStr(r, ['aiDifficulty', 'difficulty'], 'normal') as AiDifficulty,
      fogOfWar: readBool(r, ['fogOfWar', 'enableFogOfWar'], false),
      startingMana: readNum(r, ['startingMana', 'playerStartingMana'], 120),
    };
  });
}

function normalizeTutorialSteps(): NormalizedTutorialStep[] {
  return TUTORIAL_STEPS.map((raw, index) => {
    const r = asRecord(raw);
    return {
      id: readStr(r, ['id', 'stepId'], `tutorial-step-${index + 1}`),
      index,
      title: readStr(r, ['title', 'heading', 'name'], `Lesson ${index + 1}`),
      instruction: readStr(r, ['instruction', 'description', 'body', 'text'], 'Follow the arcane guidance on the battlefield.'),
      hint: readStr(r, ['hint', 'tip', 'objective'], ''),
      expectedAction: readStr(r, ['expectedAction', 'triggerEvent', 'actionType', 'completeOn'], ''),
      highlightSelector: readStr(r, ['highlightSelector', 'targetSelector', 'uiTarget'], ''),
    };
  });
}

export function createDefaultCampaignProgress(): CampaignProgress {
  return {
    version: 1,
    completedStageIds: [],
    unlockedStageIndex: 0,
    lastPlayedStageId: null,
    updatedAt: new Date().toISOString(),
  };
}

export function sanitizeCampaignProgress(input: unknown): CampaignProgress {
  const stages = normalizeCampaignStages();
  const validIds = new Set(stages.map((s) => s.id));
  const maxIndex = Math.max(0, stages.length - 1);
  const rec = asRecord(input);
  const rawCompleted = Array.isArray(rec['completedStageIds']) ? rec['completedStageIds'] : [];
  const completedStageIds = Array.from(
    new Set(rawCompleted.filter((id): id is string => typeof id === 'string' && validIds.has(id)))
  );
  let highestCompletedIdx = -1;
  stages.forEach((stage, idx) => {
    if (completedStageIds.includes(stage.id)) highestCompletedIdx = Math.max(highestCompletedIdx, idx);
  });
  const storedUnlocked = readNum(rec, ['unlockedStageIndex'], 0);
  const unlockedStageIndex = Math.min(maxIndex, Math.max(0, storedUnlocked, Math.min(maxIndex, highestCompletedIdx + 1)));
  const rawLast = rec['lastPlayedStageId'];
  const lastPlayedStageId = typeof rawLast === 'string' && validIds.has(rawLast) ? rawLast : null;
  return {
    version: 1,
    completedStageIds,
    unlockedStageIndex,
    lastPlayedStageId,
    updatedAt: readStr(rec, ['updatedAt'], new Date().toISOString()),
  };
}

export function loadCampaignProgress(storage?: Storage): CampaignProgress {
  try {
    const store = storage ?? (typeof globalThis !== 'undefined' && 'localStorage' in globalThis ? globalThis.localStorage : undefined);
    if (!store) return createDefaultCampaignProgress();
    const raw = store.getItem(CAMPAIGN_STORAGE_KEY);
    if (!raw) return createDefaultCampaignProgress();
    return sanitizeCampaignProgress(JSON.parse(raw));
  } catch {
    return createDefaultCampaignProgress();
  }
}

export function saveCampaignProgress(progress: CampaignProgress, storage?: Storage): CampaignProgress {
  const sanitized = sanitizeCampaignProgress({ ...progress, updatedAt: new Date().toISOString() });
  try {
    const store = storage ?? (typeof globalThis !== 'undefined' && 'localStorage' in globalThis ? globalThis.localStorage : undefined);
    store?.setItem(CAMPAIGN_STORAGE_KEY, JSON.stringify(sanitized));
  } catch {
    // Ignore storage quota or sandbox errors.
  }
  return sanitized;
}

export function markCampaignStageCompleted(stageId: string, storage?: Storage): CampaignProgress {
  const stages = normalizeCampaignStages();
  const idx = stages.findIndex((s) => s.id === stageId);
  const current = loadCampaignProgress(storage);
  if (idx < 0) return current;
  const completedStageIds = Array.from(new Set([...current.completedStageIds, stageId]));
  const unlockedStageIndex = Math.min(Math.max(0, stages.length - 1), Math.max(current.unlockedStageIndex, idx + 1));
  return saveCampaignProgress({ ...current, completedStageIds, unlockedStageIndex, lastPlayedStageId: stageId }, storage);
}

export function isCampaignStageUnlocked(stageIndex: number, progress: CampaignProgress): boolean {
  return stageIndex === 0 || stageIndex <= progress.unlockedStageIndex;
}

function getFactionPresentation(factionId: FactionId): { name: string; color: string } {
  const faction = asRecord(getFactionById(factionId));
  const colors = asRecord(faction['colors']);
  return {
    name: readStr(faction, ['name', 'displayName'], String(factionId)),
    color: readStr(colors, ['primary', 'accent'], readStr(faction, ['primaryColor', 'color'], '#d4af37')),
  };
}

function getMapName(mapId: string): string {
  const mapDef = asRecord(getMapById(mapId));
  return readStr(mapDef, ['name', 'title'], mapId);
}

function injectStyles(): void {
  if (typeof document === 'undefined' || document.getElementById(STYLE_ELEMENT_ID)) return;
  const style = document.createElement('style');
  style.id = STYLE_ELEMENT_ID;
  style.textContent = `
.sota-ct-backdrop{position:fixed;inset:0;z-index:45;display:flex;align-items:center;justify-content:center;padding:24px;background:radial-gradient(circle at 50% 35%,rgba(16,23,40,.84),rgba(7,10,18,.94));backdrop-filter:blur(8px);pointer-events:auto}
.sota-ct-modal{width:min(1040px,95vw);max-height:90vh;display:flex;flex-direction:column;background:var(--bg-panel-elevated,rgba(20,27,46,.95));border:1px solid var(--border-arcane-gold,#d4af37);border-radius:12px;box-shadow:0 24px 64px rgba(0,0,0,.7),inset 0 1px 0 rgba(212,175,55,.35);color:var(--text-primary,#f4f6fb);overflow:hidden}
.sota-ct-header{display:flex;align-items:center;justify-content:space-between;gap:16px;padding:18px 24px;border-bottom:1px solid var(--border-subtle,rgba(212,175,55,.28));background:linear-gradient(180deg,rgba(212,175,55,.12),rgba(11,14,23,.2))}
.sota-ct-title{margin:0;font-family:var(--font-display,Georgia,serif);font-size:clamp(1.2rem,2vw,1.65rem);letter-spacing:.05em;color:#f6e2a1;text-transform:uppercase}
.sota-ct-sub{margin:4px 0 0;font-size:.86rem;color:var(--text-secondary,#b4c0d9)}
.sota-ct-body{display:grid;grid-template-columns:minmax(290px,1.05fr) minmax(320px,1.25fr);gap:20px;padding:22px 24px;overflow-y:auto}
.sota-ct-path{display:flex;flex-direction:column;gap:12px}
.sota-ct-node{display:flex;align-items:center;gap:14px;width:100%;padding:12px 14px;text-align:left;border-radius:10px;border:1px solid var(--border-subtle,rgba(212,175,55,.28));background:rgba(12,17,30,.82);color:var(--text-primary,#f4f6fb);cursor:pointer;transition:transform .15s ease,border-color .15s ease,background .15s ease}
.sota-ct-node:hover:not(:disabled){border-color:var(--border-arcane-gold,#d4af37);background:rgba(28,37,62,.92);transform:translateX(3px)}
.sota-ct-node.is-selected{border-color:#f6d578;background:rgba(37,48,78,.95);box-shadow:0 0 18px rgba(212,175,55,.25)}
.sota-ct-node.is-locked{opacity:.52;cursor:not-allowed;filter:grayscale(.45)}
.sota-ct-sigil{width:38px;height:38px;flex:0 0 38px;border-radius:50%;display:grid;place-items:center;font-family:var(--font-display,Georgia,serif);font-weight:700;border:1px solid rgba(212,175,55,.55);background:rgba(212,175,55,.12);color:#f6e2a1}
.sota-ct-node.is-completed .sota-ct-sigil{background:rgba(56,189,248,.18);border-color:#38bdf8;color:#7dd3fc}
.sota-ct-briefing{display:flex;flex-direction:column;justify-content:space-between;gap:16px;padding:20px;border-radius:10px;border:1px solid var(--border-subtle,rgba(212,175,55,.28));background:rgba(11,15,26,.85)}
.sota-ct-meta{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
.sota-ct-pill{padding:9px 11px;border-radius:8px;background:rgba(26,34,56,.75);border:1px solid rgba(180,192,217,.16);font-size:.82rem}
.sota-ct-pill strong{display:block;font-size:.7rem;text-transform:uppercase;letter-spacing:.06em;color:var(--text-muted,#7e8ba8);margin-bottom:3px}
.sota-ct-actions{display:flex;align-items:center;justify-content:space-between;gap:12px;padding-top:12px;border-top:1px solid rgba(212,175,55,.2)}
.sota-ct-btn{padding:10px 18px;border-radius:8px;border:1px solid var(--border-subtle,rgba(212,175,55,.35));background:rgba(26,34,56,.92);color:var(--text-primary,#f4f6fb);font-family:var(--font-display,Georgia,serif);font-size:.88rem;letter-spacing:.04em;cursor:pointer;transition:background .15s ease,border-color .15s ease}
.sota-ct-btn:hover:not(:disabled){border-color:#d4af37;background:rgba(42,54,86,.98)}
.sota-ct-btn:disabled{opacity:.45;cursor:not-allowed}
.sota-ct-btn-primary{background:linear-gradient(135deg,#b88928,#e4be58);border-color:#f6df96;color:#0b0e17;font-weight:700}
.sota-ct-btn-primary:hover:not(:disabled){background:linear-gradient(135deg,#c99a32,#f2cf6d)}
.sota-tut-card{position:fixed;left:50%;bottom:20px;transform:translateX(-50%);z-index:40;width:min(620px,92vw);padding:16px 20px;border-radius:12px;background:var(--bg-panel-glass,rgba(17,23,38,.92));border:1px solid var(--border-arcane-gold,#d4af37);box-shadow:0 16px 40px rgba(0,0,0,.65);backdrop-filter:blur(8px);pointer-events:auto;color:var(--text-primary,#f4f6fb)}
.sota-tut-top{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:8px}
.sota-tut-badge{font-size:.75rem;font-weight:600;letter-spacing:.08em;text-transform:uppercase;color:var(--accent-mana-cyan,#38bdf8)}
.sota-tut-title{margin:0 0 6px;font-family:var(--font-display,Georgia,serif);font-size:1.08rem;color:#f6e2a1}
.sota-tut-text{margin:0;font-size:.9rem;line-height:1.45;color:var(--text-secondary,#b4c0d9)}
.sota-tut-hint{margin:10px 0 0;padding:8px 10px;border-radius:6px;background:rgba(56,189,248,.12);border-left:3px solid #38bdf8;font-size:.82rem;color:#d6f1ff}
.sota-tut-footer{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-top:14px}
.sota-tut-highlight{outline:2px solid #fbbf24 !important;box-shadow:0 0 0 4px rgba(251,191,36,.35) !important}
@media (max-width:860px){.sota-ct-body{grid-template-columns:1fr}}
`;
  document.head.appendChild(style);
}

export class CampaignTutorialUi {
  private readonly container: HTMLElement;
  private readonly callbacks: CampaignTutorialUiCallbacks;
  private readonly stages: NormalizedCampaignStage[];
  private readonly tutorialSteps: NormalizedTutorialStep[];
  private campaignEl: HTMLElement | null = null;
  private tutorialEl: HTMLElement | null = null;
  private progress: CampaignProgress;
  private selectedStageIndex = 0;
  private tutorialStepIndex = 0;
  private highlightedEl: Element | null = null;
  private readonly boundKeydown: (ev: KeyboardEvent) => void;

  constructor(container: HTMLElement, callbacks: CampaignTutorialUiCallbacks = {}) {
    this.container = container;
    this.callbacks = callbacks;
    this.stages = normalizeCampaignStages();
    this.tutorialSteps = normalizeTutorialSteps();
    this.progress = loadCampaignProgress();
    this.selectedStageIndex = this.progress.unlockedStageIndex;
    injectStyles();
    this.boundKeydown = (ev: KeyboardEvent) => this.onKeydown(ev);
    if (typeof window !== 'undefined') window.addEventListener('keydown', this.boundKeydown);
  }

  public getCampaignProgress(): CampaignProgress {
    return { ...this.progress, completedStageIds: [...this.progress.completedStageIds] };
  }

  public markStageCompleted(stageId: string): CampaignProgress {
    this.progress = markCampaignStageCompleted(stageId);
    if (this.campaignEl) this.renderCampaignModal();
    return this.getCampaignProgress();
  }

  public resetProgress(): CampaignProgress {
    this.progress = saveCampaignProgress(createDefaultCampaignProgress());
    this.selectedStageIndex = 0;
    if (this.campaignEl) this.renderCampaignModal();
    return this.getCampaignProgress();
  }

  public showCampaignMap(stageIndex?: number): void {
    this.progress = loadCampaignProgress();
    if (typeof stageIndex === 'number' && stageIndex >= 0 && stageIndex < this.stages.length) {
      this.selectedStageIndex = stageIndex;
    } else {
      this.selectedStageIndex = Math.min(this.progress.unlockedStageIndex, Math.max(0, this.stages.length - 1));
    }
    playUiSfx('ui_grimoire_open');
    this.renderCampaignModal();
  }

  public hideCampaignMap(): void {
    if (this.campaignEl) {
      this.campaignEl.remove();
      this.campaignEl = null;
    }
  }

  public isCampaignMapVisible(): boolean {
    return this.campaignEl !== null;
  }

  public startTutorial(startIndex = 0): void {
    if (this.tutorialSteps.length === 0) return;
    this.tutorialStepIndex = Math.max(0, Math.min(startIndex, this.tutorialSteps.length - 1));
    playUiSfx('ui_grimoire_open');
    this.renderTutorialOverlay();
    this.callbacks.onTutorialStepChange?.(this.tutorialStepIndex, this.tutorialSteps[this.tutorialStepIndex]);
  }

  public stopTutorial(): void {
    this.clearHighlight();
    if (this.tutorialEl) {
      this.tutorialEl.remove();
      this.tutorialEl = null;
    }
  }

  public isTutorialVisible(): boolean {
    return this.tutorialEl !== null;
  }

  public getTutorialStepIndex(): number {
    return this.tutorialStepIndex;
  }

  public setTutorialStep(index: number): void {
    if (this.tutorialSteps.length === 0) return;
    if (index >= this.tutorialSteps.length) {
      this.stopTutorial();
      this.callbacks.onTutorialComplete?.();
      return;
    }
    this.tutorialStepIndex = Math.max(0, index);
    this.renderTutorialOverlay();
    this.callbacks.onTutorialStepChange?.(this.tutorialStepIndex, this.tutorialSteps[this.tutorialStepIndex]);
  }

  public advanceTutorialStep(): void {
    this.setTutorialStep(this.tutorialStepIndex + 1);
  }

  public handleGameEvent(event: GameEvent | { type?: string }, _state?: GameState): void {
    if (!this.tutorialEl || this.tutorialSteps.length === 0) return;
    const step = this.tutorialSteps[this.tutorialStepIndex];
    const evType = typeof event?.type === 'string' ? event.type.toLowerCase() : '';
    const expected = step.expectedAction.toLowerCase();
    if (expected && evType && (evType === expected || evType.includes(expected))) {
      this.advanceTutorialStep();
    }
  }

  public dispose(): void {
    this.hideCampaignMap();
    this.stopTutorial();
    if (typeof window !== 'undefined') window.removeEventListener('keydown', this.boundKeydown);
  }

  private onKeydown(ev: KeyboardEvent): void {
    if (ev.key === 'Escape' && this.campaignEl) {
      this.hideCampaignMap();
      this.callbacks.onCloseCampaignMap?.();
    } else if (this.tutorialEl && ev.key === 'ArrowRight') {
      this.advanceTutorialStep();
    } else if (this.tutorialEl && ev.key === 'ArrowLeft' && this.tutorialStepIndex > 0) {
      this.setTutorialStep(this.tutorialStepIndex - 1);
    }
  }

  private renderCampaignModal(): void {
    this.hideCampaignMap();
    const stage = this.stages[this.selectedStageIndex] ?? this.stages[0];
    if (!stage) return;
    const completedCount = this.progress.completedStageIds.length;
    const unlocked = isCampaignStageUnlocked(this.selectedStageIndex, this.progress);
    const playerFac = getFactionPresentation(stage.playerFaction);
    const enemyNames = stage.enemyFactions.map((f) => getFactionPresentation(f).name).join(', ');

    const backdrop = document.createElement('div');
    backdrop.id = 'campaign-modal';
    backdrop.dataset.testid = 'campaign-modal';
    backdrop.className = 'sota-ct-backdrop';
    backdrop.setAttribute('role', 'dialog');
    backdrop.setAttribute('aria-modal', 'true');
    backdrop.setAttribute('aria-label', 'Campaign Chronicle');

    const nodesHtml = this.stages
      .map((s, idx) => {
        const isCompleted = this.progress.completedStageIds.includes(s.id);
        const isUnlocked = isCampaignStageUnlocked(idx, this.progress);
        const status = isCompleted ? 'completed' : isUnlocked ? 'unlocked' : 'locked';
        const cls = ['sota-ct-node', idx === this.selectedStageIndex ? 'is-selected' : '', isCompleted ? 'is-completed' : '', !isUnlocked ? 'is-locked' : ''].filter(Boolean).join(' ');
        return `<button type="button" class="${cls}" data-stage-index="${idx}" data-stage-id="${escapeHtml(s.id)}" data-stage-status="${status}" ${!isUnlocked ? 'disabled' : ''}>
          <span class="sota-ct-sigil">${isCompleted ? '&#10003;' : s.stageNumber}</span>
          <span><strong>${escapeHtml(s.title)}</strong><br/><small style="color:var(--text-secondary)">${escapeHtml(s.subtitle)} &middot; ${status.toUpperCase()}</small></span>
        </button>`;
      })
      .join('');

    backdrop.innerHTML = `<div class="sota-ct-modal">
      <header class="sota-ct-header">
        <div>
          <h2 class="sota-ct-title">Chronicles of the Arcane</h2>
          <p class="sota-ct-sub">Campaign Progress: ${completedCount} / ${this.stages.length} Realms Conquered</p>
        </div>
        <button type="button" id="campaign-back-btn" data-testid="campaign-back-btn" class="sota-ct-btn">Return to Sanctum</button>
      </header>
      <div class="sota-ct-body">
        <nav class="sota-ct-path" aria-label="Campaign stages">${nodesHtml}</nav>
        <section class="sota-ct-briefing">
          <div>
            <p class="sota-tut-badge">Stage ${stage.stageNumber} &middot; ${escapeHtml(stage.subtitle)}</p>
            <h3 class="sota-ct-title" style="font-size:1.3rem;margin:6px 0 10px">${escapeHtml(stage.title)}</h3>
            <p class="sota-tut-text">${escapeHtml(stage.description)}</p>
            <p class="sota-tut-hint"><strong>Objective:</strong> ${escapeHtml(stage.objective)}</p>
          </div>
          <div class="sota-ct-meta">
            <div class="sota-ct-pill"><strong>Battlefield</strong>${escapeHtml(getMapName(stage.mapId))}</div>
            <div class="sota-ct-pill"><strong>Difficulty</strong>${escapeHtml(stage.aiDifficulty.toUpperCase())}</div>
            <div class="sota-ct-pill"><strong>Your Faction</strong><span style="color:${escapeHtml(playerFac.color)}">${escapeHtml(playerFac.name)}</span></div>
            <div class="sota-ct-pill"><strong>Opposing Host</strong>${escapeHtml(enemyNames)}</div>
          </div>
          <div class="sota-ct-actions">
            <button type="button" id="campaign-reset-btn" class="sota-ct-btn">Reset Progress</button>
            <button type="button" id="campaign-launch-btn" data-testid="campaign-launch-btn" class="sota-ct-btn sota-ct-btn-primary" ${!unlocked ? 'disabled' : ''}>Forge Campaign Battle</button>
          </div>
        </section>
      </div>
    </div>`;

    backdrop.querySelectorAll<HTMLButtonElement>('[data-stage-index]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const idx = Number(btn.dataset.stageIndex);
        if (Number.isInteger(idx) && isCampaignStageUnlocked(idx, this.progress)) {
          playUiSfx('ui_hex_select');
          this.selectedStageIndex = idx;
          this.renderCampaignModal();
        }
      });
    });

    backdrop.querySelector('#campaign-back-btn')?.addEventListener('click', () => {
      playUiSfx('ui_hex_select');
      this.hideCampaignMap();
      this.callbacks.onCloseCampaignMap?.();
    });

    backdrop.querySelector('#campaign-reset-btn')?.addEventListener('click', () => {
      playUiSfx('ui_hex_select');
      this.resetProgress();
    });

    backdrop.querySelector('#campaign-launch-btn')?.addEventListener('click', () => {
      if (!unlocked) return;
      playUiSfx('match_horn_commence');
      this.hideCampaignMap();
      this.callbacks.onLaunchCampaignStage?.({
        stageId: stage.id,
        stageIndex: this.selectedStageIndex,
        title: stage.title,
        mapId: stage.mapId,
        playerFaction: stage.playerFaction,
        enemyFactions: [...stage.enemyFactions],
        aiDifficulty: stage.aiDifficulty,
        fogOfWar: stage.fogOfWar,
        startingMana: stage.startingMana,
      });
    });

    this.container.appendChild(backdrop);
    this.campaignEl = backdrop;
  }

  private renderTutorialOverlay(): void {
    this.clearHighlight();
    if (this.tutorialEl) this.tutorialEl.remove();
    const step = this.tutorialSteps[this.tutorialStepIndex];
    if (!step) return;
    const isLast = this.tutorialStepIndex >= this.tutorialSteps.length - 1;

    const card = document.createElement('aside');
    card.id = 'tutorial-overlay';
    card.dataset.testid = 'tutorial-overlay';
    card.className = 'sota-tut-card';
    card.setAttribute('role', 'region');
    card.setAttribute('aria-label', 'Interactive Tutorial');
    card.innerHTML = `<div class="sota-tut-top">
      <span class="sota-tut-badge" data-testid="tutorial-step-counter">Arcane Tutorial &middot; Step ${this.tutorialStepIndex + 1} / ${this.tutorialSteps.length}</span>
      <button type="button" id="tutorial-skip-btn" data-testid="tutorial-skip-btn" class="sota-ct-btn" style="padding:5px 10px;font-size:.75rem">Skip</button>
    </div>
    <h3 class="sota-tut-title">${escapeHtml(step.title)}</h3>
    <p class="sota-tut-text">${escapeHtml(step.instruction)}</p>
    ${step.hint ? `<p class="sota-tut-hint">${escapeHtml(step.hint)}</p>` : ''}
    <div class="sota-tut-footer">
      <button type="button" id="tutorial-prev-btn" data-testid="tutorial-prev-btn" class="sota-ct-btn" ${this.tutorialStepIndex === 0 ? 'disabled' : ''}>Previous</button>
      <button type="button" id="tutorial-next-btn" data-testid="tutorial-next-btn" class="sota-ct-btn sota-ct-btn-primary">${isLast ? 'Finish Tutorial' : 'Next Step'}</button>
    </div>`;

    card.querySelector('#tutorial-prev-btn')?.addEventListener('click', () => {
      playUiSfx('ui_hex_select');
      this.setTutorialStep(this.tutorialStepIndex - 1);
    });
    card.querySelector('#tutorial-next-btn')?.addEventListener('click', () => {
      playUiSfx('ui_hex_select');
      this.advanceTutorialStep();
    });
    card.querySelector('#tutorial-skip-btn')?.addEventListener('click', () => {
      playUiSfx('ui_hex_select');
      this.stopTutorial();
      this.callbacks.onTutorialSkip?.();
    });

    this.container.appendChild(card);
    this.tutorialEl = card;
    this.applyHighlight(step.highlightSelector);
  }

  private applyHighlight(selector: string): void {
    if (!selector || typeof document === 'undefined') return;
    try {
      const target = document.querySelector(selector);
      if (target) {
        target.classList.add('sota-tut-highlight');
        this.highlightedEl = target;
      }
    } catch {
      // Ignore invalid CSS selectors in data.
    }
  }

  private clearHighlight(): void {
    if (this.highlightedEl) {
      this.highlightedEl.classList.remove('sota-tut-highlight');
      this.highlightedEl = null;
    }
  }
}

