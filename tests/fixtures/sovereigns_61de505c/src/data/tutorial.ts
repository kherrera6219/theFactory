import type { TutorialStepDefinition } from '../types/content.ts';

export const TUTORIAL_MAP_ID = 'shattered_leylines';

export const TUTORIAL_STEPS: readonly TutorialStepDefinition[] = [
  {
    id: 'tut_inspect_battlefield',
    stepNumber: 1,
    title: 'Survey the Arcane Battlefield',
    instruction:
      'Move your cursor across the hex grid to inspect terrain bonuses in the Terrain Inspector. Use WASD or click-drag to pan the camera and the scroll wheel to zoom.',
    hint:
      'Forests and Magical Ruins grant strong defense bonuses, while Roads reduce movement cost.',
    focusTarget: 'terrain_inspector',
    expectedAction: 'inspect_tile',
  },
  {
    id: 'tut_select_sovereign',
    stepNumber: 2,
    title: 'Command Your Sovereign',
    instruction:
      'Click your Sovereign on your starting Citadel. Your Sovereign is the heart of your faction—if your Sovereign falls, you lose the match; defeat all enemy Sovereigns to win.',
    hint:
      'Check the Top Arcane Bar to see your current Mana pool, per-turn income, and army upkeep.',
    focusTarget: 'sovereign_unit',
    expectedAction: 'select_unit',
  },
  {
    id: 'tut_summon_creature',
    stepNumber: 3,
    title: 'Summon a Faction Creature',
    instruction:
      'Open the Summon Grimoire drawer, choose a base creature you can afford, and click a glowing hex adjacent to your Sovereign or Citadel to summon it.',
    hint:
      'Every summoned creature costs upfront Mana and adds a small per-turn upkeep cost.',
    focusTarget: 'summon_drawer',
    expectedAction: 'summon_unit',
  },
  {
    id: 'tut_move_unit',
    stepNumber: 4,
    title: 'Tactical Hex Movement',
    instruction:
      'Select an allied unit with remaining movement. Cyan-highlighted hexes show valid destinations computed by A* pathfinding—click a tile to march there.',
    hint:
      'Flying units soar over Mountains, Water, and Lava, while Aquatic units excel in Water.',
    focusTarget: 'hex_grid',
    expectedAction: 'move_unit',
  },
  {
    id: 'tut_capture_conduit',
    stepNumber: 5,
    title: 'Capture a Mana Conduit',
    instruction:
      'Move your Sovereign or an eligible unit onto a neutral Mana Conduit hex and click Capture. Controlled conduits boost your per-turn Mana income.',
    hint:
      'Controlling more Mana Conduits than your rival lets you field larger armies and cast spells more frequently.',
    focusTarget: 'capture_button',
    expectedAction: 'capture_structure',
  },
  {
    id: 'tut_combat_preview',
    stepNumber: 6,
    title: 'Preview Odds & Engage in Combat',
    instruction:
      'Move within attack range of an enemy unit and hover over the crimson-highlighted target to inspect the Combat Prediction card, then click to attack.',
    hint:
      'Pay close attention to elemental affinities, terrain defense modifiers, and potential enemy counterattacks.',
    focusTarget: 'combat_preview',
    expectedAction: 'attack_unit',
  },
  {
    id: 'tut_cast_spell',
    stepNumber: 7,
    title: 'Channel a Faction Spell',
    instruction:
      'Open the Spellbook in the command dock, select one of your four unique faction spells, and click a valid target hex to unleash arcane power.',
    hint:
      'Spells can deal direct damage, heal wounded allies, or apply tactical status effects.',
    focusTarget: 'spellbook_drawer',
    expectedAction: 'cast_spell',
  },
  {
    id: 'tut_evolution',
    stepNumber: 8,
    title: 'Experience & Creature Evolution',
    instruction:
      'Creatures earn XP from combat and battlefield actions. Once a base creature reaches its evolution threshold, click the pulsing Evolve button to transform it into its apex form.',
    hint:
      'Evolved creatures gain higher stats and new tactical abilities, though they carry higher upkeep.',
    focusTarget: 'evolve_button',
    expectedAction: 'evolve_unit',
  },
  {
    id: 'tut_end_turn',
    stepNumber: 9,
    title: 'End Your Turn & Claim Victory',
    instruction:
      'Click End Turn (or press Space/E) when your units have acted. Watch the opponent take its turn, then press your advantage until the enemy Sovereign falls.',
    hint:
      'You can save your match at any time from the top menu and resume later with exact state fidelity.',
    focusTarget: 'end_turn_button',
    expectedAction: 'end_turn',
  },
];

export function getTutorialStep(
  index: number,
): TutorialStepDefinition | undefined {
  return TUTORIAL_STEPS[index];
}

export function getTutorialStepById(
  id: string,
): TutorialStepDefinition | undefined {
  return TUTORIAL_STEPS.find((step) => step.id === id);
}

