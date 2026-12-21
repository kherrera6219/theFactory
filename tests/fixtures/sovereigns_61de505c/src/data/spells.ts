import type { FactionId, SpellDefinition } from '../types/content';

export const SPELLS: Record<string, SpellDefinition> = {
  // ===================== EMBER DOMINION (4) =====================
  ember_cinder_bolt: {
    id: 'ember_cinder_bolt',
    name: 'Cinder Bolt',
    factionId: 'ember',
    element: 'fire',
    manaCost: 22,
    range: 4,
    aoeRadius: 0,
    targetType: 'enemy_unit',
    effects: [
      { kind: 'damage', value: 14, element: 'fire' },
      { kind: 'apply_status', status: 'burn', duration: 2, value: 4 },
    ],
    description: 'Hurls a concentrated lance of molten fire, dealing 14 Fire damage and inflicting Burn.',
    vfxKey: 'vfx_fire_bolt',
    sfxKey: 'vfx_summon_ember',
  },
  ember_volcanic_fury: {
    id: 'ember_volcanic_fury',
    name: 'Volcanic Fury',
    factionId: 'ember',
    element: 'fire',
    manaCost: 25,
    range: 4,
    aoeRadius: 0,
    targetType: 'ally_unit',
    effects: [
      { kind: 'apply_status', status: 'haste', duration: 2, value: 2 },
      { kind: 'buff_attack', value: 4, duration: 2 },
    ],
    description: 'Ignites an allied creature with battle frenzy, granting Haste and +4 Attack for 2 turns.',
    vfxKey: 'vfx_fire_buff',
    sfxKey: 'vfx_summon_ember',
  },
  ember_cinder_shield: {
    id: 'ember_cinder_shield',
    name: 'Cinder Shield',
    factionId: 'ember',
    element: 'fire',
    manaCost: 20,
    range: 4,
    aoeRadius: 0,
    targetType: 'ally_unit',
    effects: [
      { kind: 'apply_status', status: 'shield', duration: 2, value: 4 },
    ],
    description: 'Surrounds an ally in hardened slag armor, granting Shield (+4 Defense) for 2 turns.',
    vfxKey: 'vfx_fire_ward',
    sfxKey: 'vfx_conduit_capture',
  },
  ember_meteor_storm: {
    id: 'ember_meteor_storm',
    name: 'Meteor Storm',
    factionId: 'ember',
    element: 'fire',
    manaCost: 42,
    range: 4,
    aoeRadius: 1,
    targetType: 'any_hex',
    effects: [
      { kind: 'damage', value: 12, element: 'fire' },
      { kind: 'apply_status', status: 'burn', duration: 2, value: 3 },
    ],
    description: 'Calls down blazing meteors across a 1-hex radius, dealing 12 Fire damage and Burning all enemies hit.',
    vfxKey: 'vfx_meteor_storm',
    sfxKey: 'vfx_summon_ember',
  },

  // ===================== VERDANT COVENANT (4) =====================
  verdant_natures_mend: {
    id: 'verdant_natures_mend',
    name: "Nature's Mend",
    factionId: 'verdant',
    element: 'nature',
    manaCost: 22,
    range: 4,
    aoeRadius: 0,
    targetType: 'ally_unit',
    effects: [
      { kind: 'heal', value: 16 },
      { kind: 'apply_status', status: 'regen', duration: 2, value: 4 },
    ],
    description: 'Restores 16 HP to an allied unit and bestows Regeneration for 2 turns.',
    vfxKey: 'vfx_nature_heal',
    sfxKey: 'vfx_conduit_capture',
  },
  verdant_entangling_roots: {
    id: 'verdant_entangling_roots',
    name: 'Entangling Roots',
    factionId: 'verdant',
    element: 'nature',
    manaCost: 26,
    range: 4,
    aoeRadius: 0,
    targetType: 'enemy_unit',
    effects: [
      { kind: 'damage', value: 9, element: 'nature' },
      { kind: 'apply_status', status: 'stun', duration: 1, value: 1 },
    ],
    description: 'Erupts iron-tough vines beneath an enemy, dealing 9 Nature damage and Stunning them for 1 turn.',
    vfxKey: 'vfx_nature_roots',
    sfxKey: 'combat_melee_strike',
  },
  verdant_barkskin_blessing: {
    id: 'verdant_barkskin_blessing',
    name: 'Barkskin Blessing',
    factionId: 'verdant',
    element: 'nature',
    manaCost: 24,
    range: 4,
    aoeRadius: 1,
    targetType: 'ally_unit',
    effects: [
      { kind: 'apply_status', status: 'shield', duration: 2, value: 3 },
    ],
    description: 'Hardens the hides of the target and adjacent allies, granting Shield (+3 Defense) for 2 turns.',
    vfxKey: 'vfx_nature_ward',
    sfxKey: 'vfx_conduit_capture',
  },
  verdant_thorn_tempest: {
    id: 'verdant_thorn_tempest',
    name: 'Thorn Tempest',
    factionId: 'verdant',
    element: 'nature',
    manaCost: 38,
    range: 4,
    aoeRadius: 1,
    targetType: 'any_hex',
    effects: [
      { kind: 'damage', value: 10, element: 'nature' },
      { kind: 'apply_status', status: 'poison', duration: 2, value: 4 },
    ],
    description: 'Whips razor briars across a 1-hex area, dealing 10 Nature damage and Poisoning enemies.',
    vfxKey: 'vfx_thorn_tempest',
    sfxKey: 'combat_melee_strike',
  },

  // ===================== ASTRAL CONCLAVE (4) =====================
  astral_arcane_lance: {
    id: 'astral_arcane_lance',
    name: 'Arcane Lance',
    factionId: 'astral',
    element: 'arcane',
    manaCost: 24,
    range: 5,
    aoeRadius: 0,
    targetType: 'enemy_unit',
    effects: [
      { kind: 'damage', value: 17, element: 'arcane' },
    ],
    description: 'Fires a long-range spear of condensed starlight dealing 17 Arcane damage.',
    vfxKey: 'vfx_arcane_lance',
    sfxKey: 'vfx_conduit_capture',
  },
  astral_aether_haste: {
    id: 'astral_aether_haste',
    name: 'Aether Haste',
    factionId: 'astral',
    element: 'arcane',
    manaCost: 20,
    range: 5,
    aoeRadius: 0,
    targetType: 'ally_unit',
    effects: [
      { kind: 'apply_status', status: 'haste', duration: 2, value: 2 },
    ],
    description: 'Accelerates time around an ally, granting +2 Movement for 2 turns.',
    vfxKey: 'vfx_arcane_haste',
    sfxKey: 'ui_summon_drawer',
  },
  astral_starlight_ward: {
    id: 'astral_starlight_ward',
    name: 'Starlight Ward',
    factionId: 'astral',
    element: 'arcane',
    manaCost: 26,
    range: 4,
    aoeRadius: 0,
    targetType: 'ally_unit',
    effects: [
      { kind: 'heal', value: 10 },
      { kind: 'apply_status', status: 'shield', duration: 2, value: 4 },
    ],
    description: 'Mends 10 HP and weaves a shimmering astral barrier (+4 Defense) for 2 turns.',
    vfxKey: 'vfx_arcane_ward',
    sfxKey: 'vfx_conduit_capture',
  },
  astral_celestial_nova: {
    id: 'astral_celestial_nova',
    name: 'Celestial Nova',
    factionId: 'astral',
    element: 'arcane',
    manaCost: 44,
    range: 4,
    aoeRadius: 1,
    targetType: 'any_hex',
    effects: [
      { kind: 'damage', value: 14, element: 'arcane' },
    ],
    description: 'Detonates a miniature star over a 1-hex zone, dealing 14 Arcane damage to all enemies inside.',
    vfxKey: 'vfx_celestial_nova',
    sfxKey: 'match_horn_commence',
  },

  // ===================== UMBRAL DYNASTY (4) =====================
  umbral_soul_siphon: {
    id: 'umbral_soul_siphon',
    name: 'Soul Siphon',
    factionId: 'umbral',
    element: 'shadow',
    manaCost: 24,
    range: 4,
    aoeRadius: 0,
    targetType: 'enemy_unit',
    effects: [
      { kind: 'damage', value: 13, element: 'shadow' },
      { kind: 'heal', value: 8 },
    ],
    description: 'Tears 13 Shadow damage from an enemy and channels 8 HP back to your Sovereign.',
    vfxKey: 'vfx_shadow_siphon',
    sfxKey: 'combat_melee_strike',
  },
  umbral_curse_of_frailty: {
    id: 'umbral_curse_of_frailty',
    name: 'Curse of Frailty',
    factionId: 'umbral',
    element: 'shadow',
    manaCost: 20,
    range: 5,
    aoeRadius: 0,
    targetType: 'enemy_unit',
    effects: [
      { kind: 'apply_status', status: 'curse', duration: 3, value: 3 },
    ],
    description: 'Afflicts an enemy with a weakening hex (-3 Attack and -3 Defense) for 3 turns.',
    vfxKey: 'vfx_shadow_curse',
    sfxKey: 'ui_grimoire_open',
  },
  umbral_shadow_plague: {
    id: 'umbral_shadow_plague',
    name: 'Shadow Plague',
    factionId: 'umbral',
    element: 'shadow',
    manaCost: 38,
    range: 4,
    aoeRadius: 1,
    targetType: 'any_hex',
    effects: [
      { kind: 'damage', value: 10, element: 'shadow' },
      { kind: 'apply_status', status: 'poison', duration: 3, value: 4 },
    ],
    description: 'Unleashes a creeping blight over a 1-hex zone, dealing 10 Shadow damage and Poisoning foes.',
    vfxKey: 'vfx_shadow_plague',
    sfxKey: 'vfx_summon_ember',
  },
  umbral_dark_mending: {
    id: 'umbral_dark_mending',
    name: 'Dark Mending',
    factionId: 'umbral',
    element: 'shadow',
    manaCost: 22,
    range: 4,
    aoeRadius: 0,
    targetType: 'ally_unit',
    effects: [
      { kind: 'heal', value: 14 },
      { kind: 'apply_status', status: 'shield', duration: 2, value: 2 },
    ],
    description: 'Knit shattered flesh with shadow-thread, restoring 14 HP and granting Shield (+2 Defense).',
    vfxKey: 'vfx_shadow_heal',
    sfxKey: 'vfx_conduit_capture',
  },
};

export const SPELL_LIST: readonly SpellDefinition[] = Object.values(SPELLS);

export function getSpellById(id: string): SpellDefinition {
  const found = SPELLS[id];
  if (!found) {
    throw new Error(`Unknown spell definition id: ${id}`);
  }
  return found;
}

export function getFactionSpells(factionId: FactionId): SpellDefinition[] {
  return SPELL_LIST.filter((s) => s.factionId === factionId);
}

