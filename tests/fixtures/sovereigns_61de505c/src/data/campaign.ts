import type { CampaignStageDefinition } from '../types/content.ts';

export const CAMPAIGN_STAGES: readonly CampaignStageDefinition[] = [
  {
    id: 'stage_1_shattered_leylines',
    stageNumber: 1,
    title: 'Spark of the Shattered Leylines',
    subtitle: 'Act I — First Summoning',
    description:
      'Claim the ancient Mana Conduits along the Shattered Leylines and break the Verdant vanguard before they entrench in the forests.',
    mapId: 'shattered_leylines',
    playerFaction: 'ember_dominion',
    opponents: [
      {
        factionId: 'verdant_covenant',
        difficulty: 'easy',
        name: 'Archdruid Sylvara',
      },
    ],
    fogOfWar: false,
    briefing:
      'The leyline pillars have fractured across the border valley. Summon your Ember vanguard beside your Citadel, seize the neutral Mana Conduits to fund your host, and topple the Verdant Sovereign.',
    victoryQuote:
      'The valley conduits burn with Ember light. Yet deeper within the emerald fens, the Covenant gathers its elder beasts.',
    defeatQuote:
      'Your flame flickered beneath the canopy. Regroup, secure the mana conduits early, and strike with elemental advantage.',
    objectives: [
      'Summon creatures adjacent to your Sovereign or Citadel',
      'Capture at least 2 neutral Mana Conduits',
      'Defeat the Verdant Covenant Sovereign',
    ],
    recommendedStrategy:
      'Use Fire-aligned Ember summons to punish Verdant forest defenders and control the central stone roads.',
  },
  {
    id: 'stage_2_emerald_marshlands',
    stageNumber: 2,
    title: 'Ash and Canopy',
    subtitle: 'Act II — Mire of the Covenant',
    description:
      'Cross the flooded timberlands of the Emerald Marshlands where swamps slow heavy infantry and waterways shelter aquatic ambushes.',
    mapId: 'emerald_marshlands',
    playerFaction: 'ember_dominion',
    opponents: [
      {
        factionId: 'verdant_covenant',
        difficulty: 'easy',
        name: 'Warden Thornveil',
      },
    ],
    fogOfWar: false,
    briefing:
      'Warden Thornveil has flooded the causeways to trap your march. Leverage flying wyverns to bypass swamps, hold the stone bridges, and evolve your veteran units into apex forms.',
    victoryQuote:
      'The marshland shrines fall silent. Beyond the timberline, the Astral Conclave descends upon the volcanic caldera.',
    defeatQuote:
      'The mire swallowed your advance. Keep grounded units on roads and let flying creatures flank over water and swamp hexes.',
    objectives: [
      'Secure the central causeway across the marsh',
      'Evolve a veteran creature on the battlefield',
      'Defeat Warden Thornveil',
    ],
    recommendedStrategy:
      'Avoid trading blows in deep swamps; deploy flying units to snipe enemy conduits and protect your Sovereign.',
  },
  {
    id: 'stage_3_ashen_caldera',
    stageNumber: 3,
    title: 'Crucible of the Caldera',
    subtitle: 'Act III — Starlight Over Magma',
    description:
      'Enter the Fog-shrouded Ashen Caldera where the Astral Conclave channels arcane bombardment across volcanic fissures.',
    mapId: 'ashen_caldera',
    playerFaction: 'ember_dominion',
    opponents: [
      {
        factionId: 'astral_conclave',
        difficulty: 'normal',
        name: 'Archon Vaelis',
      },
    ],
    fogOfWar: true,
    briefing:
      'Thick volcanic haze obscures the caldera rim. Scout carefully through Fog of War, watch for ranged Astral volleys, and contest the central ruins before Archon Vaelis overwhelms your economy.',
    victoryQuote:
      'Starlight yields to cinders. From the basalt passes to the north, the Umbral Dynasty marches under a bloodless moon.',
    defeatQuote:
      'Astral artillery shattered your formation in the mist. Advance with scouts first and use defensive terrain.',
    objectives: [
      'Scout the volcanic crater under Fog of War',
      'Contest the central Citadel and caldera conduits',
      'Defeat Archon Vaelis of the Astral Conclave',
    ],
    recommendedStrategy:
      'Balance army upkeep against mana reserves so you always have mana ready for decisive faction spells.',
  },
  {
    id: 'stage_4_obsidian_siege',
    stageNumber: 4,
    title: 'Shadows of the Obsidian Gate',
    subtitle: 'Act IV — The Night Siege',
    description:
      'Breach the fortified basalt passes of the Obsidian Citadel while fending off cursed Umbral strikes and draining hexes.',
    mapId: 'obsidian_citadel_siege',
    playerFaction: 'ember_dominion',
    opponents: [
      {
        factionId: 'umbral_dynasty',
        difficulty: 'normal',
        name: 'Dread Sovereign Malakor',
      },
    ],
    fogOfWar: true,
    briefing:
      'Malakor commands the high ruins above the magma moat. Expect ruthless focus-fire and status curses—retreat wounded veterans to heal, hold the chokepoints, and crush the Umbral court.',
    victoryQuote:
      'The Obsidian Gate stands broken. Now all rival Sovereigns converge upon the Crown of the Four Realms for the final reckoning.',
    defeatQuote:
      'Malakor’s curse drained your vanguard. Rotate wounded units out of the front line and focus-fire evolved threats.',
    objectives: [
      'Breach the basalt road chokepoints',
      'Neutralize Umbral casters and protect your Sovereign',
      'Defeat Dread Sovereign Malakor',
    ],
    recommendedStrategy:
      'Never leave your Sovereign exposed near mountain passes; build a layered frontline and use spells to finish low-HP foes.',
  },
  {
    id: 'stage_5_crown_of_four_realms',
    stageNumber: 5,
    title: 'Sovereign of the Four Realms',
    subtitle: 'Act V — The Arcane Convergence',
    description:
      'Face all three rival factions simultaneously across the grand battlefield of the Crown of the Four Realms to claim eternal sovereignty.',
    mapId: 'crown_of_the_four_realms',
    playerFaction: 'ember_dominion',
    opponents: [
      {
        factionId: 'verdant_covenant',
        difficulty: 'hard',
        name: 'High Elder Sylvara',
      },
      {
        factionId: 'astral_conclave',
        difficulty: 'hard',
        name: 'Grand Archon Vaelis',
      },
      {
        factionId: 'umbral_dynasty',
        difficulty: 'hard',
        name: 'Eternal Lord Malakor',
      },
    ],
    fogOfWar: true,
    briefing:
      'The final convergence has begun. Three Hard-tier rival Sovereigns vie for the central Arcane Throne. Manage your mana economy with discipline, exploit rival clashes, and eliminate every opposing Sovereign.',
    victoryQuote:
      'All four realms bow before your banner. The Crown of the Arcane is yours, forged in strategy and flame.',
    defeatQuote:
      'The convergence proved unforgiving. Fortify your corner, scale evolved champions, and strike when rival armies weaken each other.',
    objectives: [
      'Survive the four-way convergence under Fog of War',
      'Capture strategic conduits without overextending upkeep',
      'Defeat all three rival Sovereigns',
    ],
    recommendedStrategy:
      'Expand methodically into adjacent conduits, maintain a defensive guard around your Sovereign, and let rival factions bleed each other before pushing the center.',
  },
];

export const CAMPAIGN_STAGES_BY_ID: Readonly<Record<string, CampaignStageDefinition>> =
  Object.freeze(
    Object.fromEntries(CAMPAIGN_STAGES.map((stage) => [stage.id, stage])),
  );

export function getCampaignStage(
  stageNumber: number,
): CampaignStageDefinition | undefined {
  return CAMPAIGN_STAGES.find((stage) => stage.stageNumber === stageNumber);
}

export function getCampaignStageById(
  id: string,
): CampaignStageDefinition | undefined {
  return CAMPAIGN_STAGES_BY_ID[id];
}

