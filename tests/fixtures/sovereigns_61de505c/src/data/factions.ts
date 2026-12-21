import type { FactionDefinition, FactionId } from '../types/content';

export const FACTIONS: Record<FactionId, FactionDefinition> = {
  ember: {
    id: 'ember',
    name: 'The Ember Dominion',
    tagline: 'Forged in ash, crowned in sovereign flame.',
    description:
      'An imperial order of pyromancers and volcanic beasts that overwhelms foes with aggressive burst damage, burning afflictions, and fiery aerial dominance.',
    element: 'fire',
    sovereignId: 'ember_sovereign',
    baseCreatureIds: [
      'ember_cinder_wyvern',
      'ember_ash_vanguard',
      'ember_pyre_acolyte',
      'ember_magma_hound',
    ],
    evolvedCreatureIds: [
      'ember_inferno_drake',
      'ember_obsidian_juggernaut',
      'ember_solar_archon',
      'ember_hellfire_cerberus',
    ],
    spellIds: [
      'ember_cinder_bolt',
      'ember_volcanic_fury',
      'ember_cinder_shield',
      'ember_meteor_storm',
    ],
    visuals: {
      primaryColor: '#E11D48',
      secondaryColor: '#F97316',
      accentColor: '#FBBF24',
      glowColor: '#FB7185',
      bannerBg: '#2A0E16',
      crestSymbol: 'ember_crown',
    },
  },
  verdant: {
    id: 'verdant',
    name: 'The Verdant Covenant',
    tagline: 'Roots unbroken, wilds eternal.',
    description:
      'An ancient circle of druids, living treants, and river spirits that excels at battlefield sustain, terrain mastery, aquatic flanking, and resilient defensive formations.',
    element: 'nature',
    sovereignId: 'verdant_sovereign',
    baseCreatureIds: [
      'verdant_thorn_warden',
      'verdant_glade_archer',
      'verdant_river_naiad',
      'verdant_canopy_hawk',
    ],
    evolvedCreatureIds: [
      'verdant_ancient_treant',
      'verdant_sylvan_sentinel',
      'verdant_tide_oracle',
      'verdant_storm_griffin',
    ],
    spellIds: [
      'verdant_natures_mend',
      'verdant_entangling_roots',
      'verdant_barkskin_blessing',
      'verdant_thorn_tempest',
    ],
    visuals: {
      primaryColor: '#10B981',
      secondaryColor: '#34D399',
      accentColor: '#A3E635',
      glowColor: '#6EE7B7',
      bannerBg: '#0B241C',
      crestSymbol: 'verdant_stag',
    },
  },
  astral: {
    id: 'astral',
    name: 'The Astral Conclave',
    tagline: 'By starlight measured, by aether bound.',
    description:
      'A scholarly cabal of chronomancers and runic constructs commanding long-range arcane precision, haste manipulation, and disciplined shield wards.',
    element: 'arcane',
    sovereignId: 'astral_sovereign',
    baseCreatureIds: [
      'astral_rune_golem',
      'astral_star_weaver',
      'astral_prism_wisp',
      'astral_chrono_blade',
    ],
    evolvedCreatureIds: [
      'astral_aether_colossus',
      'astral_celestial_magus',
      'astral_nova_seraph',
      'astral_temporal_knight',
    ],
    spellIds: [
      'astral_arcane_lance',
      'astral_aether_haste',
      'astral_starlight_ward',
      'astral_celestial_nova',
    ],
    visuals: {
      primaryColor: '#38BDF8',
      secondaryColor: '#818CF8',
      accentColor: '#E0F2FE',
      glowColor: '#7DD3FC',
      bannerBg: '#0D1B32',
      crestSymbol: 'astral_orrery',
    },
  },
  umbral: {
    id: 'umbral',
    name: 'The Umbral Dynasty',
    tagline: 'Beneath the eclipse, all crowns kneel.',
    description:
      'A ruthless nocturnal court of dusk knights, venom-borne serpents, and soul-wraiths specializing in attrition curses, poison, life drain, and lethal ambushes.',
    element: 'shadow',
    sovereignId: 'umbral_sovereign',
    baseCreatureIds: [
      'umbral_crypt_knight',
      'umbral_night_stalker',
      'umbral_plague_wraith',
      'umbral_mire_serpent',
    ],
    evolvedCreatureIds: [
      'umbral_dread_lord',
      'umbral_abyssal_reaper',
      'umbral_lich_archon',
      'umbral_leviathan_shade',
    ],
    spellIds: [
      'umbral_soul_siphon',
      'umbral_curse_of_frailty',
      'umbral_shadow_plague',
      'umbral_dark_mending',
    ],
    visuals: {
      primaryColor: '#A855F7',
      secondaryColor: '#C084FC',
      accentColor: '#E879F9',
      glowColor: '#D8B4FE',
      bannerBg: '#1E102E',
      crestSymbol: 'umbral_eclipse',
    },
  },
};

export const FACTION_LIST: readonly FactionDefinition[] = [
  FACTIONS.ember,
  FACTIONS.verdant,
  FACTIONS.astral,
  FACTIONS.umbral,
];

export const FACTION_IDS: readonly FactionId[] = [
  'ember',
  'verdant',
  'astral',
  'umbral',
];

export function getFactionById(id: FactionId): FactionDefinition {
  return FACTIONS[id];
}

