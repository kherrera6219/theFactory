export type FactionId =
  | 'ember_dominion'
  | 'verdant_covenant'
  | 'astral_conclave'
  | 'umbral_dynasty';

export type ElementType =
  | 'fire'
  | 'nature'
  | 'astral'
  | 'shadow'
  | 'physical';

export type TerrainType =
  | 'grassland'
  | 'forest'
  | 'mountains'
  | 'desert'
  | 'swamp'
  | 'water'
  | 'lava'
  | 'roads'
  | 'magical_ruins';

export type MovementType = 'ground' | 'flying' | 'aquatic';

export type AttackType = 'melee' | 'ranged' | 'magic';

export type StatusEffectType =
  | 'burn'
  | 'poison'
  | 'shield'
  | 'haste'
  | 'slow'
  | 'regen'
  | 'curse'
  | 'stun'
  | 'arcane_ward';

export type StructureType =
  | 'citadel'
  | 'mana_conduit'
  | 'arcane_shrine'
  | 'summoning_gate';

export type UnitAbilityId =
  | 'sovereign_aura'
  | 'first_strike'
  | 'lifesteal'
  | 'cleave'
  | 'fire_aura'
  | 'forest_stride'
  | 'regeneration'
  | 'thorns'
  | 'arcane_pierce'
  | 'blink_step'
  | 'mana_siphon'
  | 'shadow_veil'
  | 'soul_harvest'
  | 'frost_chill'
  | 'siege_breaker'
  | 'guardian_ward';

export type SpellTargetType =
  | 'enemy_unit'
  | 'ally_unit'
  | 'any_unit'
  | 'empty_hex'
  | 'any_hex'
  | 'area_hex'
  | 'self_sovereign';

export type SpellEffectKind =
  | 'damage'
  | 'heal'
  | 'apply_status'
  | 'dispel'
  | 'buff_mana'
  | 'teleport'
  | 'summon_temp';

export interface FactionVisuals {
  readonly primaryColor: string;
  readonly secondaryColor: string;
  readonly glowColor: string;
  readonly accentColor: string;
  readonly crestKey: string;
}

export interface FactionDefinition {
  readonly id: FactionId;
  readonly name: string;
  readonly title: string;
  readonly element: ElementType;
  readonly description: string;
  readonly lore: string;
  readonly passiveName: string;
  readonly passiveDescription: string;
  readonly sovereignId: string;
  readonly baseCreatureIds: readonly [string, string, string, string];
  readonly evolvedCreatureIds: readonly [string, string, string, string];
  readonly spellIds: readonly [string, string, string, string];
  readonly visuals: FactionVisuals;
}

export interface UnitAbilityDefinition {
  readonly id: UnitAbilityId;
  readonly name: string;
  readonly description: string;
}

export interface CreatureStats {
  readonly maxHp: number;
  readonly attack: number;
  readonly defense: number;
  readonly movement: number;
  readonly range: number;
  readonly vision: number;
  readonly critChance: number;
}

export interface CreatureDefinition {
  readonly id: string;
  readonly name: string;
  readonly factionId: FactionId;
  readonly role: 'sovereign' | 'vanguard' | 'skirmisher' | 'caster' | 'flyer' | 'aquatic' | 'titan';
  readonly tier: 0 | 1 | 2;
  readonly isSovereign: boolean;
  readonly isEvolved: boolean;
  readonly element: ElementType;
  readonly movementType: MovementType;
  readonly attackType: AttackType;
  readonly manaCost: number;
  readonly upkeep: number;
  readonly stats: CreatureStats;
  readonly abilities: readonly UnitAbilityId[];
  readonly onHitStatus?: {
    readonly type: StatusEffectType;
    readonly duration: number;
    readonly magnitude: number;
    readonly chance: number;
  };
  readonly evolvesFromId?: string;
  readonly evolvesToId?: string;
  readonly evolutionXpCost?: number;
  readonly spriteArchetype: string;
  readonly description: string;
}

export interface SpellEffectDefinition {
  readonly kind: SpellEffectKind;
  readonly power: number;
  readonly element?: ElementType;
  readonly statusType?: StatusEffectType;
  readonly statusDuration?: number;
  readonly statusMagnitude?: number;
  readonly summonCreatureId?: string;
}

export interface SpellDefinition {
  readonly id: string;
  readonly name: string;
  readonly factionId: FactionId;
  readonly element: ElementType;
  readonly manaCost: number;
  readonly cooldownTurns: number;
  readonly range: number;
  readonly radius: number;
  readonly targetType: SpellTargetType;
  readonly effects: readonly SpellEffectDefinition[];
  readonly vfxKey: string;
  readonly sfxKey: string;
  readonly description: string;
}

export interface TerrainDefinition {
  readonly id: TerrainType;
  readonly name: string;
  readonly description: string;
  readonly defenseBonus: number;
  readonly attackModifier: number;
  readonly movementCost: Readonly<Record<MovementType, number | null>>;
  readonly blocksVision: boolean;
  readonly turnDamage: number;
  readonly turnHeal: number;
  readonly manaBonus: number;
  readonly palette: {
    readonly base: string;
    readonly highlight: string;
    readonly shadow: string;
    readonly accent: string;
  };
}

export interface StructureDefinition {
  readonly id: StructureType;
  readonly name: string;
  readonly description: string;
  readonly manaPerTurn: number;
  readonly defenseBonus: number;
  readonly healPerTurn: number;
  readonly allowsSummon: boolean;
  readonly capturable: boolean;
}

export interface MapTileDefinition {
  readonly q: number;
  readonly r: number;
  readonly terrain: TerrainType;
  readonly structure?: StructureType;
  readonly ownerSlot?: number;
}

export interface MapSpawnPoint {
  readonly slot: number;
  readonly q: number;
  readonly r: number;
}

export interface MapDefinition {
  readonly id: string;
  readonly name: string;
  readonly subtitle: string;
  readonly description: string;
  readonly width: number;
  readonly height: number;
  readonly minPlayers: number;
  readonly maxPlayers: number;
  readonly recommendedDifficulty: 'easy' | 'normal' | 'hard';
  readonly spawns: readonly MapSpawnPoint[];
  readonly tiles: readonly MapTileDefinition[];
}

export interface CampaignStageDefinition {
  readonly stageNumber: number;
  readonly id: string;
  readonly title: string;
  readonly subtitle: string;
  readonly briefing: string;
  readonly victoryText: string;
  readonly mapId: string;
  readonly playerFactionId: FactionId;
  readonly opponents: readonly {
    readonly factionId: FactionId;
    readonly difficulty: 'easy' | 'normal' | 'hard';
    readonly name: string;
  }[];
  readonly fogOfWar: boolean;
  readonly startingManaBonus: number;
  readonly seed: number;
}

export interface TutorialStepDefinition {
  readonly id: string;
  readonly title: string;
  readonly instruction: string;
  readonly highlightTarget: 'sovereign' | 'summon_btn' | 'conduit' | 'enemy_unit' | 'spellbook_btn' | 'end_turn_btn' | 'evolve_btn' | 'none';
  readonly requiredAction: 'SELECT_UNIT' | 'SUMMON_UNIT' | 'MOVE_UNIT' | 'CAPTURE_STRUCTURE' | 'ATTACK_UNIT' | 'CAST_SPELL' | 'END_TURN' | 'ANY';
}

export const ELEMENTAL_ADVANTAGE_MULTIPLIER = 1.25;
export const ELEMENTAL_RESISTANCE_MULTIPLIER = 0.8;

export const ELEMENTAL_MATRIX: Readonly<Record<ElementType, Readonly<Record<ElementType, number>>>> = {
  fire: { fire: 0.85, nature: 1.25, astral: 1.0, shadow: 1.0, physical: 1.0 },
  nature: { fire: 0.8, nature: 0.85, astral: 1.0, shadow: 1.25, physical: 1.0 },
  astral: { fire: 1.25, nature: 1.0, astral: 0.85, shadow: 1.2, physical: 1.0 },
  shadow: { fire: 1.0, nature: 0.8, astral: 1.2, shadow: 0.85, physical: 1.0 },
  physical: { fire: 1.0, nature: 1.0, astral: 1.0, shadow: 1.0, physical: 1.0 },
};

export const GAME_CONSTANTS = {
  DEFAULT_STARTING_MANA: 120,
  BASE_MANA_INCOME: 30,
  DEFAULT_MAX_ARMY_SIZE: 10,
  MAX_UNIT_LEVEL: 5,
  XP_PER_LEVEL: 100,
  XP_COMBAT_ATTACK: 35,
  XP_COMBAT_DEFEND: 20,
  XP_KILL_BONUS: 50,
  XP_CAPTURE_BONUS: 30,
  CRIT_DAMAGE_MULTIPLIER: 1.5,
  DEFEND_STANCE_DEFENSE_BONUS: 4,
  COUNTERATTACK_DAMAGE_FACTOR: 0.75,
  SOVEREIGN_AURA_RANGE: 2,
  SOVEREIGN_AURA_ATTACK_BONUS: 2,
  LEVEL_UP_HP_GAIN: 6,
  LEVEL_UP_ATTACK_GAIN: 2,
  LEVEL_UP_DEFENSE_GAIN: 1,
  DEFAULT_MAX_TURNS: 80,
  MIN_DAMAGE: 2,
  MAX_BATTLE_LOG_ENTRIES: 120,
} as const;

