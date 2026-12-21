import { getCreatureById, getSummonableCreatures } from '../data/creatures';
import { getFactionById } from '../data/factions';
import { getFactionSpells } from '../data/spells';
import { getStructureByType, getTerrainById } from '../data/terrains';
import {
  asRec,
  canCaptureStructure,
  canSummonCreature,
  getPlayer,
  getStructureProfile,
  getTerrainProfile,
  getTile,
  getUnit,
  isUnitAlive,
  readBool,
  readNumber,
  readString,
} from '../engine/economy';
import {
  canPlayerEvolveUnit,
  getUnitDefId,
  getUnitHp,
  getUnitLevel,
  getUnitMaxHp,
  getUnitOwnerId,
  getUnitProgressionInfo,
  getUnitStatuses,
  isUnitSovereign,
} from '../engine/evolution';
import type { FactionId, StructureType, TerrainType } from '../types/content';
import type {
  CombatPrediction,
  GameEvent,
  GameState,
  HexCoord,
  PlayerId,
  UnitId,
} from '../types/game';

export type DrawerMode = 'none' | 'summon' | 'spellbook';

export interface BattleLogEntry {
  id: string;
  turn: number;
  message: string;
  category?: 'combat' | 'summon' | 'spell' | 'capture' | 'evolution' | 'turn' | 'info';
}

export interface ActionPanelsElements {
  unitCard: HTMLElement;
  terrainCard: HTMLElement;
  drawerHost: HTMLElement;
  logList: HTMLElement;
  combatPreview: HTMLElement;
}

export interface ActionPanelsCallbacks {
  onSelectSummon?: (creatureId: string) => void;
  onSelectSpell?: (spellId: string) => void;
  onDefendUnit?: (unitId: UnitId) => void;
  onCaptureStructure?: (unitId: UnitId) => void;
  onEvolveUnit?: (unitId: UnitId) => void;
  onOpenSummonFromSovereign?: () => void;
  onCloseDrawer?: () => void;
}

export interface ActionPanelsRenderState {
  selectedUnitId: UnitId | null;
  hoveredCoord: HexCoord | null;
  drawerMode: DrawerMode;
  activeSummonId: string | null;
  activeSpellId: string | null;
  combatPrediction: CombatPrediction | null;
  combatPreviewPos?: { x: number; y: number };
}

const MAX_LOG_ENTRIES = 80;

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

function statCell(label: string, value: string): HTMLDivElement {
  const cell = el('div', 'hud-stat-cell');
  cell.append(el('span', 'hud-label', label), el('span', 'hud-num', value));
  return cell;
}

function resolveActivePlayerId(state: GameState): PlayerId {
  const rec = asRec(state);
  const direct = readString(rec, ['activePlayerId', 'currentPlayerId']);
  if (direct) return direct;
  const players = Array.isArray(rec.players) ? rec.players : [];
  const idx = readNumber(rec, ['activePlayerIndex', 'currentPlayerIndex'], 0);
  return readString(asRec(players[idx]), ['id', 'playerId']) || '';
}

function formatSigned(val: number): string {
  if (val > 0) return `+${val}`;
  return `${val}`;
}

export class ActionPanels {
  private readonly els: ActionPanelsElements;
  private readonly callbacks: ActionPanelsCallbacks;
  private readonly logEntries: BattleLogEntry[] = [];
  private logCounter = 0;

  constructor(elements: ActionPanelsElements, callbacks: ActionPanelsCallbacks = {}) {
    this.els = elements;
    this.callbacks = callbacks;
    this.renderUnitInspector(null, null);
    this.renderTerrainInspector(null, null);
    this.renderBattleLog();
  }

  public update(state: GameState | null, view: ActionPanelsRenderState): void {
    const activePlayerId = state ? resolveActivePlayerId(state) : '';
    this.renderUnitInspector(state, view.selectedUnitId, activePlayerId);
    this.renderTerrainInspector(state, view.hoveredCoord);
    this.renderDrawer(
      state,
      view.drawerMode,
      view.activeSummonId,
      view.activeSpellId,
      activePlayerId
    );
    this.renderCombatPreview(view.combatPrediction, view.combatPreviewPos, state);
  }

  public renderUnitInspector(
    state: GameState | null,
    unitId: UnitId | null,
    activePlayerId?: PlayerId
  ): void {
    const container = this.els.unitCard;
    container.replaceChildren();

    const hdr = el('div', 'hud-card-header');
    hdr.appendChild(el('h3', 'hud-title hud-card-title', 'Unit Inspector'));
    container.appendChild(hdr);

    const unit = state && unitId ? getUnit(state, unitId) : undefined;
    if (!state || !unit || !isUnitAlive(unit)) {
      container.appendChild(
        el('div', 'hud-unit-sub', 'Select a unit on the battlefield to inspect stats and issue commands.')
      );
      return;
    }

    const unitRec = asRec(unit);
    const defId = getUnitDefId(unit);
    const def = getCreatureById(defId);
    const defRec = asRec(def);
    const ownerId = getUnitOwnerId(unit);
    const owner = getPlayer(state, ownerId);
    const factionId = readString(asRec(owner), ['factionId', 'faction']) as FactionId;
    const faction = factionId ? getFactionById(factionId) : undefined;

    const hp = getUnitHp(unit);
    const maxHp = Math.max(1, getUnitMaxHp(unit));
    const level = getUnitLevel(unit);
    const prog = getUnitProgressionInfo(unit);
    const sovereign = isUnitSovereign(unit);

    const titleRow = el('div', 'hud-unit-header');
    const unitName = readString(unitRec, ['name']) || readString(defRec, ['name']) || defId;
    titleRow.append(
      el('span', 'hud-unit-name', sovereign ? `${unitName} (Sovereign)` : unitName),
      el('span', 'hud-unit-sub hud-num', `Lv ${level}`)
    );
    container.appendChild(titleRow);

    const moveType = readString(defRec, ['movementType', 'moveType']) || 'ground';
    const element = readString(defRec, ['element']) || 'arcane';
    const subLine = `${faction?.name ?? ownerId} • ${element} • ${moveType}`;
    container.appendChild(el('div', 'hud-unit-sub', subLine));

    // HP Bar
    const hpPct = Math.max(0, Math.min(100, Math.round((hp / maxHp) * 100)));
    const hpLabel = el('div', 'hud-econ-row');
    hpLabel.append(el('span', 'hud-label', 'HP'), el('span', 'hud-num', `${hp} / ${maxHp}`));
    const hpBar = el('div', 'hud-stat-bar');
    const hpFill = el('div', 'hud-stat-bar-fill hud-stat-bar-fill--hp');
    hpFill.style.width = `${hpPct}%`;
    hpBar.appendChild(hpFill);
    container.append(hpLabel, hpBar);

    // XP Bar
    const xpNext = prog.nextLevelXp > 0 ? prog.nextLevelXp : Math.max(1, prog.xp);
    const xpPct = Math.max(0, Math.min(100, Math.round((prog.xp / xpNext) * 100)));
    const xpLabel = el('div', 'hud-econ-row');
    xpLabel.append(
      el('span', 'hud-label', 'XP'),
      el('span', 'hud-num', prog.evolutionTargetId ? `${prog.xp} / ${prog.evolutionRequiredXp}` : `${prog.xp}`)
    );
    const xpBar = el('div', 'hud-stat-bar');
    const xpFill = el('div', 'hud-stat-bar-fill hud-stat-bar-fill--xp');
    xpFill.style.width = `${xpPct}%`;
    xpBar.appendChild(xpFill);
    container.append(xpLabel, xpBar);

    // Stats Grid
    const atk = readNumber(unitRec, ['attack'], readNumber(defRec, ['attack'], 0));
    const defStat = readNumber(unitRec, ['defense'], readNumber(defRec, ['defense'], 0));
    const mov = readNumber(unitRec, ['movement', 'moveRange'], readNumber(defRec, ['movement', 'moveRange'], 3));
    const rng = readNumber(unitRec, ['attackRange', 'range'], readNumber(defRec, ['attackRange', 'range'], 1));
    const upkeep = readNumber(defRec, ['upkeep', 'upkeepCost'], 0);
    const atkType = readString(defRec, ['attackType']) || 'melee';

    const grid = el('div', 'hud-stat-grid');
    grid.append(
      statCell('ATK', `${atk}`),
      statCell('DEF', `${defStat}`),
      statCell('MOV', `${mov}`),
      statCell('RNG', `${rng}`),
      statCell('TYPE', atkType.slice(0, 5).toUpperCase()),
      statCell('UPK', `${upkeep}/t`)
    );
    container.appendChild(grid);

    // Status effects
    const statuses = getUnitStatuses(unit);
    const isDefending = readBool(unitRec, ['isDefending', 'defending'], false);
    if (statuses.length > 0 || isDefending) {
      const pillRow = el('div', 'hud-status-list');
      if (isDefending) {
        pillRow.appendChild(el('span', 'hud-status-pill', 'Defending'));
      }
      for (const st of statuses) {
        const stRec = asRec(st);
        const stType = readString(stRec, ['type', 'id', 'name']) || 'effect';
        const dur = readNumber(stRec, ['remainingTurns', 'duration'], 0);
        pillRow.appendChild(el('span', 'hud-status-pill', dur > 0 ? `${stType} (${dur})` : stType));
      }
      container.appendChild(pillRow);
    }

    // Action Buttons for active player's unit
    const currentPlayerId = activePlayerId || resolveActivePlayerId(state);
    if (ownerId === currentPlayerId) {
      const actions = el('div', 'hud-unit-actions');
      const hasActed = readBool(unitRec, ['hasActed'], false);

      if (sovereign) {
        const summonBtn = el('button', 'hud-action-btn', 'Summon');
        summonBtn.type = 'button';
        summonBtn.addEventListener('click', () => this.callbacks.onOpenSummonFromSovereign?.());
        actions.appendChild(summonBtn);
      }

      const defendBtn = el('button', 'hud-action-btn', 'Defend');
      defendBtn.type = 'button';
      defendBtn.disabled = hasActed || isDefending;
      defendBtn.addEventListener('click', () => this.callbacks.onDefendUnit?.(unitId!));
      actions.appendChild(defendBtn);

      const captureCheck = canCaptureStructure(state, unitId!);
      if (captureCheck.valid) {
        const capBtn = el('button', 'hud-action-btn', 'Capture');
        capBtn.type = 'button';
        capBtn.addEventListener('click', () => this.callbacks.onCaptureStructure?.(unitId!));
        actions.appendChild(capBtn);
      }

      const evoCheck = canPlayerEvolveUnit(state, currentPlayerId, unitId!);
      if (evoCheck.canEvolve) {
        const evoBtn = el('button', 'hud-action-btn hud-action-btn--evolve', 'Evolve');
        evoBtn.type = 'button';
        evoBtn.addEventListener('click', () => this.callbacks.onEvolveUnit?.(unitId!));
        actions.appendChild(evoBtn);
      }

      container.appendChild(actions);
    }
  }

  public renderTerrainInspector(state: GameState | null, coord: HexCoord | null): void {
    const container = this.els.terrainCard;
    container.replaceChildren();

    const hdr = el('div', 'hud-card-header');
    hdr.appendChild(el('h3', 'hud-title hud-card-title', 'Terrain Inspector'));
    if (coord) {
      hdr.appendChild(el('span', 'hud-unit-sub hud-num', `(${coord.q}, ${coord.r})`));
    }
    container.appendChild(hdr);

    const tile = state && coord ? getTile(state, coord) : undefined;
    if (!state || !tile) {
      container.appendChild(
        el('div', 'hud-unit-sub', 'Hover any hex tile to inspect terrain modifiers and structures.')
      );
      return;
    }

    const tileRec = asRec(tile);
    const terrainId = (readString(tileRec, ['terrain', 'terrainType']) || 'grassland') as TerrainType;
    const terrainDef = getTerrainById(terrainId);
    const profile = getTerrainProfile(terrainId);

    const nameRow = el('div', 'hud-unit-header');
    nameRow.appendChild(el('span', 'hud-unit-name', terrainDef?.name ?? terrainId));
    container.appendChild(nameRow);

    const grid = el('div', 'hud-stat-grid');
    const defBonus = readNumber(asRec(terrainDef), ['defenseBonus', 'defenseModifier'], profile.defenseBonus);
    const atkMod = readNumber(asRec(terrainDef), ['attackModifier', 'attackBonus'], 0);
    const moveCost = Number.isFinite(profile.moveCost) ? `${profile.moveCost}` : 'Blocked';
    grid.append(
      statCell('DEF', formatSigned(defBonus)),
      statCell('ATK', formatSigned(atkMod)),
      statCell('MOVE', moveCost)
    );
    container.appendChild(grid);

    const structureRec = asRec(tileRec.structure);
    const structType = (readString(structureRec, ['type', 'structureType']) ||
      readString(tileRec, ['structureType'])) as StructureType | '';
    if (structType) {
      const structDef = getStructureByType(structType as StructureType);
      const structProfile = getStructureProfile(structType as StructureType);
      const ownerId = readString(structureRec, ['ownerId', 'ownerPlayerId']);
      const owner = ownerId ? getPlayer(state, ownerId) : undefined;
      const factionId = readString(asRec(owner), ['factionId', 'faction']) as FactionId;
      const faction = factionId ? getFactionById(factionId) : undefined;
      const ownerLabel = faction?.name ?? (ownerId ? ownerId : 'Neutral');

      const sRow = el('div', 'hud-econ-row');
      sRow.append(
        el('span', 'hud-label', structDef?.name ?? structType),
        el('span', 'hud-unit-sub', `${ownerLabel} (+${structProfile.manaIncome}/t)`)
      );
      container.appendChild(sRow);
    }
  }

  public renderDrawer(
    state: GameState | null,
    mode: DrawerMode,
    activeSummonId: string | null,
    activeSpellId: string | null,
    activePlayerId?: PlayerId
  ): void {
    const host = this.els.drawerHost;
    host.replaceChildren();

    if (!state || mode === 'none') {
      host.classList.remove('is-open');
      return;
    }

    const playerId = activePlayerId || resolveActivePlayerId(state);
    const player = getPlayer(state, playerId);
    if (!player) {
      host.classList.remove('is-open');
      return;
    }

    const playerRec = asRec(player);
    const factionId = readString(playerRec, ['factionId', 'faction']) as FactionId;
    const mana = readNumber(playerRec, ['mana'], 0);

    host.classList.add('is-open');

    const header = el('div', 'hud-drawer-header');
    header.appendChild(
      el('h3', 'hud-title hud-card-title', mode === 'summon' ? 'Summoning Grimoire' : 'Arcane Spellbook')
    );
    const closeBtn = el('button', 'hud-icon-btn', 'Close');
    closeBtn.type = 'button';
    closeBtn.addEventListener('click', () => this.callbacks.onCloseDrawer?.());
    header.appendChild(closeBtn);
    host.appendChild(header);

    const grid = el('div', 'hud-drawer-grid');

    if (mode === 'summon') {
      const creatures = getSummonableCreatures(factionId);
      for (const creature of creatures) {
        const cRec = asRec(creature);
        const cost = readNumber(cRec, ['summonCost', 'manaCost', 'cost'], 0);
        const upkeep = readNumber(cRec, ['upkeep', 'upkeepCost'], 0);
        const check = canSummonCreature(state, playerId, creature.id);
        const disabled = !check.valid;

        const btn = el('button', 'hud-drawer-item');
        btn.type = 'button';
        if (creature.id === activeSummonId) btn.classList.add('is-selected');
        if (disabled) {
          btn.classList.add('is-disabled');
          btn.disabled = true;
          if (check.reason) btn.title = check.reason;
        }

        const top = el('div', 'hud-unit-header');
        top.append(
          el('span', 'hud-unit-name', creature.name),
          el('span', 'hud-cost-badge hud-num', `${cost} Mana`)
        );
        const stats = el(
          'div',
          'hud-unit-sub hud-num',
          `HP ${creature.maxHp} • ATK ${creature.attack} • DEF ${creature.defense} • UPK ${upkeep}`
        );
        btn.append(top, stats);
        btn.addEventListener('click', () => {
          if (!disabled) this.callbacks.onSelectSummon?.(creature.id);
        });
        grid.appendChild(btn);
      }
    } else {
      const spells = getFactionSpells(factionId);
      const castUsed = readBool(playerRec, ['hasCastSpellThisTurn', 'spellCastThisTurn'], false);
      for (const spell of spells) {
        const sRec = asRec(spell);
        const cost = readNumber(sRec, ['manaCost', 'cost'], 0);
        const disabled = mana < cost || castUsed;

        const btn = el('button', 'hud-drawer-item');
        btn.type = 'button';
        if (spell.id === activeSpellId) btn.classList.add('is-selected');
        if (disabled) {
          btn.classList.add('is-disabled');
          btn.disabled = true;
          btn.title = castUsed ? 'Already cast a spell this turn' : 'Insufficient mana';
        }

        const top = el('div', 'hud-unit-header');
        top.append(
          el('span', 'hud-unit-name', spell.name),
          el('span', 'hud-cost-badge hud-num', `${cost} Mana`)
        );
        const desc = el('div', 'hud-unit-sub', spell.description);
        btn.append(top, desc);
        btn.addEventListener('click', () => {
          if (!disabled) this.callbacks.onSelectSpell?.(spell.id);
        });
        grid.appendChild(btn);
      }
    }

    host.appendChild(grid);
  }

  public renderCombatPreview(
    prediction: CombatPrediction | null,
    pos?: { x: number; y: number },
    state?: GameState | null
  ): void {
    const box = this.els.combatPreview;
    box.replaceChildren();

    if (!prediction) {
      box.classList.remove('is-visible');
      return;
    }

    const pRec = asRec(prediction);
    const dmg = readNumber(pRec, ['expectedDamage', 'attackerDamage', 'damage'], 0);
    const counter = readNumber(pRec, ['counterDamage', 'expectedCounterDamage', 'defenderDamage'], 0);
    const canCounter = readBool(pRec, ['canCounterattack', 'defenderCanCounter'], counter > 0);
    const critChance = readNumber(pRec, ['critChance', 'attackerCritChance'], 0);
    const elemMult = readNumber(pRec, ['elementalMultiplier'], 1);
    const terrainDef = readNumber(pRec, ['terrainDefenseBonus', 'defenderTerrainBonus'], 0);
    const lethal = readBool(pRec, ['isLethal', 'willKillDefender'], false);

    box.appendChild(el('div', 'hud-title hud-card-title', 'Combat Prediction'));

    const atkRow = el('div', 'hud-combat-row');
    atkRow.append(
      el('span', undefined, 'Strike Damage'),
      el('span', 'hud-combat-dmg hud-num', lethal ? `${dmg} (LETHAL)` : `${dmg}`)
    );
    box.appendChild(atkRow);

    const ctrRow = el('div', 'hud-combat-row');
    ctrRow.append(
      el('span', undefined, 'Counterattack'),
      el('span', 'hud-num', canCounter ? `${counter}` : 'None')
    );
    box.appendChild(ctrRow);

    const mods: string[] = [];
    if (critChance > 0) mods.push(`Crit ${Math.round(critChance * 100)}%`);
    if (elemMult > 1) mods.push(`Elemental +${Math.round((elemMult - 1) * 100)}%`);
    else if (elemMult < 1) mods.push(`Resisted ${Math.round((elemMult - 1) * 100)}%`);
    if (terrainDef !== 0) mods.push(`Terrain DEF ${formatSigned(terrainDef)}`);

    if (mods.length > 0) {
      box.appendChild(el('div', 'hud-combat-mod', mods.join(' • ')));
    }

    if (state) {
      const defId = readString(pRec, ['defenderId', 'defenderUnitId']);
      const defUnit = defId ? getUnit(state, defId) : undefined;
      if (defUnit) {
        const remHp = Math.max(0, getUnitHp(defUnit) - dmg);
        const hpRow = el('div', 'hud-combat-row');
        hpRow.append(
          el('span', 'hud-unit-sub', 'Target HP After'),
          el('span', 'hud-num', `${remHp} / ${getUnitMaxHp(defUnit)}`)
        );
        box.appendChild(hpRow);
      }
    }

    const x = pos ? Math.min(window.innerWidth - 260, Math.max(12, pos.x + 18)) : Math.round(window.innerWidth / 2 - 120);
    const y = pos ? Math.min(window.innerHeight - 160, Math.max(72, pos.y - 24)) : 110;
    box.style.left = `${x}px`;
    box.style.top = `${y}px`;
    box.classList.add('is-visible');
  }

  public pushLog(
    message: string,
    turn = 1,
    category: BattleLogEntry['category'] = 'info'
  ): void {
    this.addLogEntry({
      id: `log_${++this.logCounter}`,
      turn,
      message,
      category,
    });
  }

  public addLogEntry(entry: BattleLogEntry): void {
    this.logEntries.unshift(entry);
    if (this.logEntries.length > MAX_LOG_ENTRIES) {
      this.logEntries.length = MAX_LOG_ENTRIES;
    }
    this.renderBattleLog();
  }

  public appendEvents(events: readonly GameEvent[], turn = 1): void {
    for (const ev of events) {
      const rec = asRec(ev);
      const type = readString(rec, ['type']) || 'event';
      const msg = readString(rec, ['message', 'summary', 'description']);
      if (msg) {
        this.pushLog(msg, turn, this.mapEventCategory(type));
        continue;
      }
      const formatted = this.formatGameEvent(type, rec);
      if (formatted) {
        this.pushLog(formatted, turn, this.mapEventCategory(type));
      }
    }
  }

  public clearLog(): void {
    this.logEntries.length = 0;
    this.renderBattleLog();
  }

  public getLogEntries(): readonly BattleLogEntry[] {
    return this.logEntries;
  }

  public renderBattleLog(entries?: readonly BattleLogEntry[]): void {
    const list = this.els.logList;
    list.replaceChildren();
    const source = entries ?? this.logEntries;
    if (source.length === 0) {
      list.appendChild(el('li', 'hud-log-item', 'The battlefield chronicle awaits your first command.'));
      return;
    }
    for (const entry of source) {
      const item = el('li', 'hud-log-item', `[T${entry.turn}] ${entry.message}`);
      list.appendChild(item);
    }
  }

  private mapEventCategory(type: string): BattleLogEntry['category'] {
    if (type.includes('combat') || type.includes('attack') || type.includes('damage') || type.includes('defeat')) return 'combat';
    if (type.includes('summon')) return 'summon';
    if (type.includes('spell')) return 'spell';
    if (type.includes('capture')) return 'capture';
    if (type.includes('evolv') || type.includes('level')) return 'evolution';
    if (type.includes('turn')) return 'turn';
    return 'info';
  }

  private formatGameEvent(type: string, rec: Record<string, unknown>): string | null {
    const payload = asRec(rec.payload ?? rec.data ?? rec);
    switch (type) {
      case 'unit_summoned':
      case 'summon': {
        const name = readString(payload, ['creatureName', 'creatureId', 'unitId']) || 'Creature';
        return `Summoned ${name} onto the battlefield.`;
      }
      case 'spell_cast': {
        const name = readString(payload, ['spellName', 'spellId']) || 'Arcane Spell';
        return `Cast ${name}.`;
      }
      case 'structure_captured': {
        const st = readString(payload, ['structureType', 'structureName']) || 'Structure';
        return `Captured ${st}.`;
      }
      case 'unit_evolved': {
        const toName = readString(payload, ['toCreatureName', 'toCreatureId', 'newCreatureId']) || 'Evolved Form';
        return `Unit evolved into ${toName}!`;
      }
      case 'combat_resolved': {
        const dmg = readNumber(payload, ['damage', 'attackerDamage'], 0);
        return `Combat clash dealt ${dmg} damage.`;
      }
      case 'unit_defeated': {
        const id = readString(payload, ['unitName', 'unitId']) || 'A unit';
        return `${id} was defeated.`;
      }
      case 'turn_started': {
        const t = readNumber(payload, ['turn', 'turnNumber'], 1);
        return `Turn ${t} commenced.`;
      }
      default:
        return null;
    }
  }
}

