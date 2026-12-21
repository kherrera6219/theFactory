import { getCampaignStageById } from '../data/campaign';
import { getFactionById } from '../data/factions';
import { getMapById } from '../data/maps';
import { getAllTiles, getAllUnits, getPlayers } from '../engine/gameState';
import type { FactionId } from '../types/content';
import type { GameState, PlayerId } from '../types/game';

export type EndScreenOutcome = 'victory' | 'defeat' | 'draw';

export interface PlayerMatchSummary {
  playerId: PlayerId;
  name: string;
  factionId: FactionId;
  factionName: string;
  factionColor: string;
  isHuman: boolean;
  aiDifficulty?: string;
  isWinner: boolean;
  eliminated: boolean;
  survivingUnits: number;
  sovereignHp: number;
  sovereignMaxHp: number;
  structuresOwned: number;
  manaRemaining: number;
  unitsSummoned: number;
  enemiesDefeated: number;
  spellsCast: number;
  evolutions: number;
}

export interface EndScreenStats {
  turnsPlayed: number;
  totalUnitsDefeated: number;
  totalSummons: number;
  totalSpellsCast: number;
  totalEvolutions: number;
  structuresCaptured: number;
}

export interface EndScreenData {
  outcome: EndScreenOutcome;
  title?: string;
  subtitle?: string;
  mode: string;
  mapName: string;
  seed?: number;
  winnerName?: string;
  winnerFactionName?: string;
  winnerColor?: string;
  campaignStageId?: string;
  nextCampaignStageId?: string;
  nextCampaignStageName?: string;
  stats: EndScreenStats;
  players: PlayerMatchSummary[];
}

export interface EndScreenCallbacks {
  onRematch?: () => void;
  onMainMenu?: () => void;
  onNextStage?: (nextStageId: string) => void;
  onReviewBoard?: () => void;
  onButtonClickSfx?: () => void;
}

export interface BuildEndScreenOptions {
  viewerPlayerId?: PlayerId;
  outcome?: EndScreenOutcome;
  campaignStageId?: string;
  nextCampaignStageId?: string;
  subtitle?: string;
}

type AnyRecord = Record<string, unknown>;

const STYLE_ELEMENT_ID = 'end-screen-modal-styles';
const MODAL_ROOT_ID = 'end-screen-modal';

const FACTION_FALLBACK_COLORS: Record<string, string> = {
  ember_dominion: '#ef4444',
  verdant_covenant: '#22c55e',
  astral_conclave: '#38bdf8',
  umbral_dynasty: '#a855f7',
};

function asRecord(value: unknown): AnyRecord {
  return value !== null && typeof value === 'object' ? (value as AnyRecord) : {};
}

function readStr(rec: AnyRecord, keys: readonly string[], fallback = ''): string {
  for (const key of keys) {
    const val = rec[key];
    if (typeof val === 'string' && val.length > 0) {
      return val;
    }
  }
  return fallback;
}

function readNum(rec: AnyRecord, keys: readonly string[], fallback = 0): number {
  for (const key of keys) {
    const val = rec[key];
    if (typeof val === 'number' && Number.isFinite(val)) {
      return val;
    }
  }
  return fallback;
}

function readBool(rec: AnyRecord, keys: readonly string[], fallback = false): boolean {
  for (const key of keys) {
    const val = rec[key];
    if (typeof val === 'boolean') {
      return val;
    }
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

function formatModeLabel(mode: string): string {
  const normalized = mode.trim().toLowerCase();
  if (normalized === 'campaign') return 'Campaign';
  if (normalized === 'hotseat') return 'Local Hotseat';
  if (normalized === 'tutorial') return 'Tutorial';
  if (normalized === 'ai_vs_ai') return 'AI Skirmish';
  return 'Skirmish';
}

function getOutcomeCrestSvg(outcome: EndScreenOutcome, accent: string): string {
  if (outcome === 'victory') {
    return `<svg viewBox="0 0 64 64" width="56" height="56" aria-hidden="true">
      <circle cx="32" cy="32" r="29" fill="rgba(212,175,55,0.12)" stroke="${accent}" stroke-width="2"/>
      <path d="M16 42L12 22L24 30L32 15L40 30L52 22L48 42Z" fill="${accent}" fill-opacity="0.24" stroke="${accent}" stroke-width="2.2" stroke-linejoin="round"/>
      <rect x="18" y="45" width="28" height="4" rx="2" fill="${accent}"/>
      <circle cx="32" cy="13" r="2.5" fill="#fef08a"/>
    </svg>`;
  }
  if (outcome === 'defeat') {
    return `<svg viewBox="0 0 64 64" width="56" height="56" aria-hidden="true">
      <circle cx="32" cy="32" r="29" fill="rgba(239,68,68,0.12)" stroke="${accent}" stroke-width="2"/>
      <path d="M20 18L44 46M44 18L20 46" stroke="${accent}" stroke-width="3" stroke-linecap="round"/>
      <polygon points="32,12 46,32 32,52 18,32" fill="none" stroke="${accent}" stroke-width="1.8" stroke-dasharray="5 3"/>
    </svg>`;
  }
  return `<svg viewBox="0 0 64 64" width="56" height="56" aria-hidden="true">
    <circle cx="32" cy="32" r="29" fill="rgba(148,163,184,0.12)" stroke="${accent}" stroke-width="2"/>
    <path d="M21 16H43L34 32L43 48H21L30 32Z" fill="${accent}" fill-opacity="0.2" stroke="${accent}" stroke-width="2" stroke-linejoin="round"/>
  </svg>`;
}

export function buildEndScreenDataFromState(
  state: GameState,
  options: BuildEndScreenOptions = {}
): EndScreenData {
  const stateRec = asRecord(state);
  const winnerId = readStr(stateRec, ['winnerId', 'winnerPlayerId', 'winner']) || undefined;
  const turn = readNum(stateRec, ['turn', 'turnNumber', 'currentTurn'], 1);
  const mode = readStr(stateRec, ['mode', 'gameMode'], 'skirmish');
  const mapId = readStr(stateRec, ['mapId'], '');
  const seed = readNum(stateRec, ['seed', 'initialSeed'], 0);
  const mapDef = mapId ? getMapById(mapId) : undefined;
  const mapName = mapDef?.name ?? (readStr(stateRec, ['mapName']) || 'Arcane Battlefield');

  const allUnits = getAllUnits(state);
  const allTiles = getAllTiles(state);
  const rawPlayers = getPlayers(state);

  const playerSummaries: PlayerMatchSummary[] = rawPlayers.map((player, index) => {
    const pr = asRecord(player);
    const statsRec = asRecord(pr.stats ?? pr.matchStats);
    const playerId = readStr(pr, ['id', 'playerId'], `player-${index + 1}`) as PlayerId;
    const factionId = readStr(pr, ['factionId', 'faction'], 'ember_dominion') as FactionId;
    const factionDef = getFactionById(factionId);
    const factionRec = asRecord(factionDef);
    const factionColor =
      readStr(factionRec, ['primaryColor', 'color', 'accentColor']) ||
      FACTION_FALLBACK_COLORS[factionId] ||
      '#d4af37';
    const factionName = factionDef?.name ?? factionId;
    const isHuman = readBool(
      pr,
      ['isHuman'],
      readStr(pr, ['controller', 'controlType', 'type'], 'human').toLowerCase() === 'human'
    );
    const aiDifficulty = isHuman
      ? undefined
      : readStr(pr, ['aiDifficulty', 'difficulty'], 'normal');
    const name = readStr(pr, ['name', 'displayName'], factionName);
    const eliminated = readBool(pr, ['eliminated', 'isEliminated', 'defeated'], false);
    const manaRemaining = readNum(pr, ['mana', 'currentMana'], 0);

    let survivingUnits = 0;
    let sovereignHp = 0;
    let sovereignMaxHp = 0;
    let evolvedCount = 0;

    for (const unit of allUnits) {
      const ur = asRecord(unit);
      const ownerId = readStr(ur, ['ownerId', 'playerId']);
      const hp = readNum(ur, ['hp', 'currentHp'], 0);
      const maxHp = readNum(ur, ['maxHp'], hp);
      const alive = readBool(ur, ['alive', 'isAlive'], hp > 0);
      if (ownerId !== playerId || !alive) continue;
      survivingUnits += 1;
      if (readBool(ur, ['isSovereign'], false)) {
        sovereignHp = Math.max(0, Math.round(hp));
        sovereignMaxHp = Math.max(1, Math.round(maxHp));
      }
      if (readBool(ur, ['isEvolved', 'hasEvolved'], false) || readNum(ur, ['level'], 1) > 1) {
        evolvedCount += 1;
      }
    }

    let structuresOwned = 0;
    for (const tile of allTiles) {
      const tr = asRecord(tile);
      const structRec = asRecord(tr.structure);
      const structOwner = readStr(structRec, ['ownerId', 'playerId']) || readStr(tr, ['structureOwnerId', 'ownerId']);
      const hasStructure = Boolean(tr.structure || readStr(tr, ['structureType']));
      if (hasStructure && structOwner === playerId) {
        structuresOwned += 1;
      }
    }

    return {
      playerId,
      name,
      factionId,
      factionName,
      factionColor,
      isHuman,
      aiDifficulty,
      isWinner: winnerId === playerId,
      eliminated: eliminated || (sovereignHp === 0 && survivingUnits === 0),
      survivingUnits,
      sovereignHp,
      sovereignMaxHp,
      structuresOwned,
      manaRemaining: Math.round(manaRemaining),
      unitsSummoned: readNum(statsRec, ['unitsSummoned', 'summons'], survivingUnits),
      enemiesDefeated: readNum(statsRec, ['enemiesDefeated', 'kills', 'unitsDefeated'], 0),
      spellsCast: readNum(statsRec, ['spellsCast', 'casts'], 0),
      evolutions: readNum(statsRec, ['evolutions', 'unitsEvolved'], evolvedCount),
    };
  });

  const winner = playerSummaries.find((p) => p.isWinner);
  const humanPlayers = playerSummaries.filter((p) => p.isHuman);

  let outcome: EndScreenOutcome = options.outcome ?? 'draw';
  if (!options.outcome) {
    if (!winner) {
      outcome = 'draw';
    } else if (options.viewerPlayerId) {
      outcome = winner.playerId === options.viewerPlayerId ? 'victory' : 'defeat';
    } else if (humanPlayers.length === 1) {
      outcome = winner.isHuman ? 'victory' : 'defeat';
    } else {
      outcome = 'victory';
    }
  }

  const nextStage = options.nextCampaignStageId
    ? getCampaignStageById(options.nextCampaignStageId)
    : undefined;

  const stats: EndScreenStats = {
    turnsPlayed: Math.max(1, Math.round(turn)),
    totalUnitsDefeated: playerSummaries.reduce((sum, p) => sum + p.enemiesDefeated, 0),
    totalSummons: playerSummaries.reduce((sum, p) => sum + p.unitsSummoned, 0),
    totalSpellsCast: playerSummaries.reduce((sum, p) => sum + p.spellsCast, 0),
    totalEvolutions: playerSummaries.reduce((sum, p) => sum + p.evolutions, 0),
    structuresCaptured: playerSummaries.reduce((sum, p) => sum + p.structuresOwned, 0),
  };

  return {
    outcome,
    subtitle: options.subtitle,
    mode,
    mapName,
    seed: seed > 0 ? seed : undefined,
    winnerName: winner?.name,
    winnerFactionName: winner?.factionName,
    winnerColor: winner?.factionColor,
    campaignStageId: options.campaignStageId,
    nextCampaignStageId: nextStage?.id ?? options.nextCampaignStageId,
    nextCampaignStageName: nextStage?.title,
    stats,
    players: playerSummaries,
  };
}

export class EndScreenModal {
  private readonly host: HTMLElement;
  private readonly root: HTMLDivElement;
  private callbacks: EndScreenCallbacks;
  private currentData: EndScreenData | null = null;
  private visible = false;
  private readonly handleKeyDownBound: (event: KeyboardEvent) => void;

  constructor(host?: HTMLElement, callbacks: EndScreenCallbacks = {}) {
    this.host = host ?? document.getElementById('hud-root') ?? document.body;
    this.callbacks = { ...callbacks };
    this.injectStyles();

    this.root = document.createElement('div');
    this.root.id = MODAL_ROOT_ID;
    this.root.className = 'esm-backdrop';
    this.root.setAttribute('role', 'dialog');
    this.root.setAttribute('aria-modal', 'true');
    this.root.setAttribute('aria-labelledby', 'end-screen-title');
    this.root.hidden = true;
    this.host.appendChild(this.root);

    this.handleKeyDownBound = (event: KeyboardEvent) => this.handleKeyDown(event);
    window.addEventListener('keydown', this.handleKeyDownBound);
  }

  public setCallbacks(callbacks: EndScreenCallbacks): void {
    this.callbacks = { ...this.callbacks, ...callbacks };
  }

  public show(data: EndScreenData): void {
    this.currentData = data;
    this.visible = true;
    this.render(data);
    this.root.hidden = false;
    this.root.classList.add('is-visible');

    const primaryBtn = this.root.querySelector<HTMLButtonElement>('[data-esm-primary="true"]');
    primaryBtn?.focus();
  }

  public showFromGameState(state: GameState, options: BuildEndScreenOptions = {}): EndScreenData {
    const data = buildEndScreenDataFromState(state, options);
    this.show(data);
    return data;
  }

  public hide(): void {
    this.visible = false;
    this.root.classList.remove('is-visible');
    this.root.hidden = true;
  }

  public isVisible(): boolean {
    return this.visible;
  }

  public getElement(): HTMLDivElement {
    return this.root;
  }

  public destroy(): void {
    window.removeEventListener('keydown', this.handleKeyDownBound);
    this.root.remove();
  }

  private handleKeyDown(event: KeyboardEvent): void {
    if (!this.visible) return;
    if (event.key === 'Escape') {
      if (this.callbacks.onReviewBoard) {
        event.preventDefault();
        this.callbacks.onButtonClickSfx?.();
        this.hide();
        this.callbacks.onReviewBoard();
      }
    }
  }

  private render(data: EndScreenData): void {
    const accent =
      data.outcome === 'victory'
        ? '#d4af37'
        : data.outcome === 'defeat'
          ? '#ef4444'
          : '#94a3b8';

    const headline =
      data.title ??
      (data.outcome === 'victory'
        ? 'Sovereign Victory'
        : data.outcome === 'defeat'
          ? 'Sovereign Fallen'
          : 'Arcane Stalemate');

    const subtitle =
      data.subtitle ??
      (data.outcome === 'victory' && data.winnerFactionName
        ? `${data.winnerFactionName} claims dominion over ${data.mapName}.`
        : data.outcome === 'defeat' && data.winnerFactionName
          ? `${data.winnerFactionName} seized control of ${data.mapName}.`
          : `The battle for ${data.mapName} concluded in a contested draw.`);

    const hasNextStage = Boolean(
      data.outcome === 'victory' && data.nextCampaignStageId && this.callbacks.onNextStage
    );

    const playerRows = data.players
      .map((player) => {
        const roleTag = player.isHuman
          ? 'Human'
          : `AI (${escapeHtml((player.aiDifficulty ?? 'Normal').toUpperCase())})`;
        const statusLabel = player.isWinner
          ? 'Victorious'
          : player.eliminated
            ? 'Defeated'
            : 'Active';
        const statusClass = player.isWinner
          ? 'is-winner'
          : player.eliminated
            ? 'is-defeated'
            : 'is-active';
        const sovText =
          player.sovereignMaxHp > 0
            ? `${player.sovereignHp}/${player.sovereignMaxHp}`
            : player.eliminated
              ? '0'
              : '—';

        return `<tr class="${player.isWinner ? 'esm-row-winner' : ''}">
          <td>
            <div class="esm-faction-cell">
              <span class="esm-faction-dot" style="background:${escapeHtml(player.factionColor)}"></span>
              <div>
                <div class="esm-player-name">${escapeHtml(player.name)}</div>
                <div class="esm-player-meta">${escapeHtml(player.factionName)} · ${roleTag}</div>
              </div>
            </div>
          </td>
          <td><span class="esm-badge ${statusClass}">${statusLabel}</span></td>
          <td class="esm-num">${sovText}</td>
          <td class="esm-num">${player.survivingUnits}</td>
          <td class="esm-num">${player.structuresOwned}</td>
          <td class="esm-num">${player.manaRemaining}</td>
          <td class="esm-num">${player.enemiesDefeated}</td>
          <td class="esm-num">${player.spellsCast}</td>
        </tr>`;
      })
      .join('');

    const campaignBanner = hasNextStage
      ? `<div class="esm-campaign-unlock">
          <span class="esm-unlock-label">Campaign Progression Unlocked</span>
          <span class="esm-unlock-stage">${escapeHtml(data.nextCampaignStageName ?? 'Next Stage')}</span>
        </div>`
      : '';

    this.root.innerHTML = `
      <div class="esm-card esm-outcome-${data.outcome}" style="--esm-accent:${accent}">
        <header class="esm-header">
          <div class="esm-crest">${getOutcomeCrestSvg(data.outcome, accent)}</div>
          <div class="esm-heading-group">
            <div class="esm-mode-pill">${escapeHtml(formatModeLabel(data.mode))} · ${escapeHtml(data.mapName)}${data.seed ? ` · Seed #${data.seed}` : ''}</div>
            <h2 id="end-screen-title" class="esm-title">${escapeHtml(headline)}</h2>
            <p class="esm-subtitle">${escapeHtml(subtitle)}</p>
          </div>
        </header>

        ${campaignBanner}

        <section class="esm-kpi-grid" aria-label="Match summary statistics">
          <div class="esm-kpi">
            <span class="esm-kpi-label">Turns Elapsed</span>
            <span class="esm-kpi-value">${data.stats.turnsPlayed}</span>
          </div>
          <div class="esm-kpi">
            <span class="esm-kpi-label">Units Defeated</span>
            <span class="esm-kpi-value">${data.stats.totalUnitsDefeated}</span>
          </div>
          <div class="esm-kpi">
            <span class="esm-kpi-label">Creatures Summoned</span>
            <span class="esm-kpi-value">${data.stats.totalSummons}</span>
          </div>
          <div class="esm-kpi">
            <span class="esm-kpi-label">Spells Cast</span>
            <span class="esm-kpi-value">${data.stats.totalSpellsCast}</span>
          </div>
          <div class="esm-kpi">
            <span class="esm-kpi-label">Evolutions</span>
            <span class="esm-kpi-value">${data.stats.totalEvolutions}</span>
          </div>
          <div class="esm-kpi">
            <span class="esm-kpi-label">Structures Held</span>
            <span class="esm-kpi-value">${data.stats.structuresCaptured}</span>
          </div>
        </section>

        <section class="esm-table-wrap" aria-label="Faction battle ledger">
          <table class="esm-table">
            <thead>
              <tr>
                <th>Faction &amp; Commander</th>
                <th>Status</th>
                <th class="esm-num">Sovereign HP</th>
                <th class="esm-num">Army</th>
                <th class="esm-num">Citadels</th>
                <th class="esm-num">Mana</th>
                <th class="esm-num">Defeated</th>
                <th class="esm-num">Spells</th>
              </tr>
            </thead>
            <tbody>${playerRows}</tbody>
          </table>
        </section>

        <footer class="esm-actions">
          ${
            hasNextStage
              ? `<button id="end-screen-next-stage-btn" type="button" class="esm-btn esm-btn-primary" data-esm-primary="true">Continue Campaign</button>`
              : ''
          }
          ${
            this.callbacks.onRematch
              ? `<button id="end-screen-rematch-btn" type="button" class="esm-btn ${hasNextStage ? 'esm-btn-secondary' : 'esm-btn-primary'}" ${hasNextStage ? '' : 'data-esm-primary="true"'}>Play Again</button>`
              : ''
          }
          ${
            this.callbacks.onReviewBoard
              ? `<button id="end-screen-review-btn" type="button" class="esm-btn esm-btn-ghost">Inspect Battlefield</button>`
              : ''
          }
          <button id="end-screen-menu-btn" type="button" class="esm-btn esm-btn-secondary">Return to Main Menu</button>
        </footer>
      </div>
    `;

    this.bindActionHandlers(data);
  }

  private bindActionHandlers(data: EndScreenData): void {
    const nextBtn = this.root.querySelector<HTMLButtonElement>('#end-screen-next-stage-btn');
    nextBtn?.addEventListener('click', () => {
      this.callbacks.onButtonClickSfx?.();
      if (data.nextCampaignStageId) {
        this.hide();
        this.callbacks.onNextStage?.(data.nextCampaignStageId);
      }
    });

    const rematchBtn = this.root.querySelector<HTMLButtonElement>('#end-screen-rematch-btn');
    rematchBtn?.addEventListener('click', () => {
      this.callbacks.onButtonClickSfx?.();
      this.hide();
      this.callbacks.onRematch?.();
    });

    const reviewBtn = this.root.querySelector<HTMLButtonElement>('#end-screen-review-btn');
    reviewBtn?.addEventListener('click', () => {
      this.callbacks.onButtonClickSfx?.();
      this.hide();
      this.callbacks.onReviewBoard?.();
    });

    const menuBtn = this.root.querySelector<HTMLButtonElement>('#end-screen-menu-btn');
    menuBtn?.addEventListener('click', () => {
      this.callbacks.onButtonClickSfx?.();
      this.hide();
      this.callbacks.onMainMenu?.();
    });
  }

  public getCurrentData(): EndScreenData | null {
    return this.currentData;
  }

  private injectStyles(): void {
    if (document.getElementById(STYLE_ELEMENT_ID)) return;
    const style = document.createElement('style');
    style.id = STYLE_ELEMENT_ID;
    style.textContent = `
      .esm-backdrop {
        position: fixed;
        inset: 0;
        z-index: 950;
        display: none;
        align-items: center;
        justify-content: center;
        padding: 24px;
        background: radial-gradient(circle at 50% 30%, rgba(20, 28, 48, 0.84), rgba(7, 10, 18, 0.92));
        backdrop-filter: blur(10px);
        pointer-events: none;
      }
      .esm-backdrop.is-visible {
        display: flex;
        pointer-events: auto;
        animation: esmFadeIn 220ms ease-out;
      }
      @keyframes esmFadeIn {
        from { opacity: 0; transform: scale(0.98); }
        to { opacity: 1; transform: scale(1); }
      }
      .esm-card {
        width: min(880px, 94vw);
        max-height: 90vh;
        overflow-y: auto;
        background: var(--bg-panel-elevated, rgba(22, 29, 48, 0.96));
        border: 1px solid var(--esm-accent, #d4af37);
        border-radius: 12px;
        box-shadow: 0 24px 64px rgba(0, 0, 0, 0.65), inset 0 0 0 1px rgba(255, 255, 255, 0.05);
        padding: 24px 28px;
        color: var(--text-primary, #f4f6fb);
        display: flex;
        flex-direction: column;
        gap: 18px;
      }
      .esm-header {
        display: flex;
        align-items: center;
        gap: 18px;
        border-bottom: 1px solid var(--border-subtle, rgba(212, 175, 55, 0.28));
        padding-bottom: 16px;
      }
      .esm-crest { flex-shrink: 0; }
      .esm-mode-pill {
        font-size: 12px;
        letter-spacing: 0.08em;
        text-transform: uppercase;
        color: var(--text-secondary, #b4c0d9);
        margin-bottom: 4px;
      }
      .esm-title {
        margin: 0;
        font-family: var(--font-display, Georgia, serif);
        font-size: clamp(24px, 2.8vw, 34px);
        letter-spacing: 0.05em;
        color: var(--esm-accent, #d4af37);
        text-shadow: 0 2px 12px rgba(0, 0, 0, 0.65);
      }
      .esm-subtitle {
        margin: 4px 0 0;
        color: var(--text-secondary, #b4c0d9);
        font-size: 14px;
      }
      .esm-campaign-unlock {
        display: flex;
        justify-content: space-between;
        align-items: center;
        padding: 10px 14px;
        border-radius: 8px;
        background: rgba(212, 175, 55, 0.12);
        border: 1px solid rgba(212, 175, 55, 0.45);
      }
      .esm-unlock-label {
        font-size: 12px;
        text-transform: uppercase;
        letter-spacing: 0.08em;
        color: #fbbf24;
        font-weight: 700;
      }
      .esm-unlock-stage {
        font-family: var(--font-display, Georgia, serif);
        font-size: 15px;
        color: var(--text-primary, #f4f6fb);
      }
      .esm-kpi-grid {
        display: grid;
        grid-template-columns: repeat(6, minmax(0, 1fr));
        gap: 10px;
      }
      @media (max-width: 900px) {
        .esm-kpi-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
      }
      .esm-kpi {
        background: rgba(11, 14, 23, 0.65);
        border: 1px solid var(--border-subtle, rgba(212, 175, 55, 0.22));
        border-radius: 8px;
        padding: 10px 12px;
        display: flex;
        flex-direction: column;
        gap: 4px;
      }
      .esm-kpi-label {
        font-size: 11px;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: var(--text-secondary, #b4c0d9);
      }
      .esm-kpi-value {
        font-family: var(--font-display, Georgia, serif);
        font-size: 22px;
        font-weight: 700;
        color: var(--text-primary, #f4f6fb);
      }
      .esm-table-wrap {
        overflow-x: auto;
        border: 1px solid var(--border-subtle, rgba(212, 175, 55, 0.22));
        border-radius: 8px;
        background: rgba(11, 14, 23, 0.55);
      }
      .esm-table {
        width: 100%;
        border-collapse: collapse;
        font-size: 13px;
      }
      .esm-table th, .esm-table td {
        padding: 10px 12px;
        text-align: left;
        border-bottom: 1px solid rgba(148, 163, 184, 0.14);
      }
      .esm-table th {
        font-size: 11px;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: var(--text-secondary, #b4c0d9);
        background: rgba(17, 23, 38, 0.85);
      }
      .esm-table tr:last-child td { border-bottom: none; }
      .esm-row-winner { background: rgba(212, 175, 55, 0.09); }
      .esm-num { text-align: right; font-variant-numeric: tabular-nums; }
      .esm-faction-cell { display: flex; align-items: center; gap: 10px; }
      .esm-faction-dot {
        width: 10px;
        height: 10px;
        border-radius: 50%;
        flex-shrink: 0;
        box-shadow: 0 0 8px currentColor;
      }
      .esm-player-name { font-weight: 600; color: var(--text-primary, #f4f6fb); }
      .esm-player-meta { font-size: 11px; color: var(--text-secondary, #b4c0d9); }
      .esm-badge {
        display: inline-block;
        padding: 2px 8px;
        border-radius: 999px;
        font-size: 11px;
        font-weight: 600;
      }
      .esm-badge.is-winner { background: rgba(212, 175, 55, 0.2); color: #fde68a; border: 1px solid rgba(212, 175, 55, 0.5); }
      .esm-badge.is-defeated { background: rgba(239, 68, 68, 0.18); color: #fca5a5; border: 1px solid rgba(239, 68, 68, 0.45); }
      .esm-badge.is-active { background: rgba(56, 189, 248, 0.18); color: #bae6fd; border: 1px solid rgba(56, 189, 248, 0.45); }
      .esm-actions {
        display: flex;
        flex-wrap: wrap;
        justify-content: flex-end;
        gap: 10px;
        padding-top: 4px;
      }
      .esm-btn {
        font-family: var(--font-display, Georgia, serif);
        font-size: 13px;
        letter-spacing: 0.05em;
        padding: 10px 18px;
        border-radius: 8px;
        cursor: pointer;
        transition: transform 120ms ease, filter 120ms ease, border-color 120ms ease;
      }
      .esm-btn:hover { transform: translateY(-1px); filter: brightness(1.08); }
      .esm-btn:focus-visible { outline: 2px solid #38bdf8; outline-offset: 2px; }
      .esm-btn-primary {
        background: linear-gradient(180deg, #e5c454 0%, #b98f22 100%);
        color: #0b0e17;
        font-weight: 700;
        border: 1px solid #f7df87;
      }
      .esm-btn-secondary {
        background: rgba(26, 34, 56, 0.92);
        color: var(--text-primary, #f4f6fb);
        border: 1px solid var(--border-arcane-gold, #d4af37);
      }
      .esm-btn-ghost {
        background: transparent;
        color: var(--text-secondary, #b4c0d9);
        border: 1px solid rgba(148, 163, 184, 0.35);
      }
    `;
    document.head.appendChild(style);
  }
}

