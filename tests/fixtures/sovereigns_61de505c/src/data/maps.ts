import type {
  MapDefinition,
  MapSpawnPoint,
  MapTileDefinition,
  StructureType,
  TerrainType,
} from '../types/content.ts';

const TERRAIN_GLYPHS: Readonly<Record<string, TerrainType>> = {
  G: 'grassland',
  F: 'forest',
  M: 'mountains',
  D: 'desert',
  S: 'swamp',
  W: 'water',
  L: 'lava',
  R: 'roads',
  U: 'magical_ruins',
};

interface AsciiMapBlueprint {
  id: string;
  name: string;
  description: string;
  minPlayers: number;
  maxPlayers: number;
  recommendedPlayers: number;
  defaultFogOfWar: boolean;
  rows: readonly string[];
}

/**
 * Converts a compact 2-character-per-hex ASCII layout into a validated axial MapDefinition.
 * Token format: <TerrainGlyph><FeatureGlyph>
 * - Terrain: G=grassland, F=forest, M=mountains, D=desert, S=swamp, W=water, L=lava, R=roads, U=magical_ruins
 * - Feature: .=none, N=neutral mana_conduit, C=neutral citadel, 1..4=player spawn citadel (slot 0..3)
 */
function buildMapFromBlueprint(blueprint: AsciiMapBlueprint): MapDefinition {
  const tiles: MapTileDefinition[] = [];
  const spawnPoints: MapSpawnPoint[] = [];
  const height = blueprint.rows.length;
  let width = 0;

  for (let row = 0; row < height; row += 1) {
    const tokens = blueprint.rows[row].trim().split(/\s+/);
    if (row === 0) {
      width = tokens.length;
    } else if (tokens.length !== width) {
      throw new Error(
        `Map "${blueprint.id}" row ${row} has ${tokens.length} tiles; expected ${width}.`,
      );
    }

    for (let col = 0; col < tokens.length; col += 1) {
      const token = tokens[col];
      if (token.length !== 2) {
        throw new Error(
          `Map "${blueprint.id}" invalid token "${token}" at (${col}, ${row}).`,
        );
      }

      const terrain = TERRAIN_GLYPHS[token[0]];
      if (!terrain) {
        throw new Error(
          `Map "${blueprint.id}" unknown terrain glyph "${token[0]}" at (${col}, ${row}).`,
        );
      }

      const q = col - Math.floor(row / 2);
      const r = row;
      const feature = token[1];

      let structure: StructureType | undefined;
      let initialOwnerSlot: number | undefined;

      if (feature === 'N') {
        structure = 'mana_conduit';
      } else if (feature === 'C') {
        structure = 'citadel';
      } else if (feature >= '1' && feature <= '4') {
        const slot = Number(feature) - 1;
        structure = 'citadel';
        initialOwnerSlot = slot;
        spawnPoints.push({ slot, q, r });
      } else if (feature !== '.') {
        throw new Error(
          `Map "${blueprint.id}" unknown feature glyph "${feature}" at (${col}, ${row}).`,
        );
      }

      const tile: MapTileDefinition = {
        q,
        r,
        terrain,
        ...(structure !== undefined ? { structure } : {}),
        ...(initialOwnerSlot !== undefined ? { initialOwnerSlot } : {}),
      };
      tiles.push(tile);
    }
  }

  spawnPoints.sort((a, b) => a.slot - b.slot);

  return {
    id: blueprint.id,
    name: blueprint.name,
    description: blueprint.description,
    width,
    height,
    minPlayers: blueprint.minPlayers,
    maxPlayers: blueprint.maxPlayers,
    recommendedPlayers: blueprint.recommendedPlayers,
    defaultFogOfWar: blueprint.defaultFogOfWar,
    tiles,
    spawnPoints,
  };
}

const MAP_BLUEPRINTS: readonly AsciiMapBlueprint[] = [
  {
    id: 'shattered_leylines',
    name: 'Shattered Leylines',
    description:
      'A symmetric arcane valley bisected by ancient stone causeways and crystal rivers. Ideal for balanced 1v1 duels and tactical openings.',
    minPlayers: 2,
    maxPlayers: 2,
    recommendedPlayers: 2,
    defaultFogOfWar: false,
    rows: [
      'M. M. F. G. W. W. G. F. M. M. M.',
      'F. G. G. GN W. U. G. G. F. F. M.',
      'G. R1 R. G. R. R. R. G. G. FN G.',
      'G. G. F. R. F. UN F. R. G. G. G.',
      'W. GN G. R. G. UC G. R. G. GN W.',
      'G. G. G. R. F. UN F. R. F. G. G.',
      'G. FN G. G. R. R. R. G. R. R2 G.',
      'M. F. F. G. G. U. W. GN G. G. F.',
      'M. M. M. F. G. W. W. G. F. M. M.',
    ],
  },
  {
    id: 'emerald_marshlands',
    name: 'Emerald Marshlands',
    description:
      'Misty fens and ancient timberlands laced with sunken waterways. Roads offer rapid transit while forests and swamps reward defensive positioning.',
    minPlayers: 2,
    maxPlayers: 2,
    recommendedPlayers: 2,
    defaultFogOfWar: false,
    rows: [
      'F. F. S. S. W. W. W. S. F. F. F. M.',
      'F. G. G. SN W. G. W. S. G. FN F. F.',
      'G. R1 R. F. W. R. R. R. G. G. S. F.',
      'G. F. R. S. S. R. F. R. S. W. W. S.',
      'S. GN R. F. U. UN G. R. F. W. GN S.',
      'S. W. W. S. R. G. UN U. F. R. GN S.',
      'S. S. G. G. R. R. R. W. F. R. R2 G.',
      'F. F. FN G. S. W. G. W. SN G. G. F.',
      'M. F. F. F. S. W. W. W. S. S. F. F.',
    ],
  },
  {
    id: 'ashen_caldera',
    name: 'Ashen Caldera',
    description:
      'A scorched volcanic crater ring where molten fissures split arid ash flats. Flying scouts and ranged volleys dominate the central caldera.',
    minPlayers: 2,
    maxPlayers: 2,
    recommendedPlayers: 2,
    defaultFogOfWar: true,
    rows: [
      'M. M. M. D. L. L. L. D. M. M. M. M.',
      'M. D. G. D. L. UN L. D. D. G. D. M.',
      'D. R1 R. G. D. R. D. G. R. R. DN M.',
      'D. G. D. R. M. R. M. R. D. L. L. D.',
      'L. DN D. R. U. UC U. R. D. L. DN L.',
      'D. L. L. D. R. M. R. M. R. D. G. D.',
      'M. DN R. R. G. D. R. D. G. R. R2 D.',
      'M. D. G. D. D. L. UN L. D. G. D. M.',
      'M. M. M. M. D. L. L. L. D. M. M. M.',
    ],
  },
  {
    id: 'obsidian_citadel_siege',
    name: 'Obsidian Citadel Siege',
    description:
      'Fortified basalt cliffs guard an ancient runic sanctum surrounded by magma moats and narrow road approaches built for high-stakes sieges.',
    minPlayers: 2,
    maxPlayers: 3,
    recommendedPlayers: 2,
    defaultFogOfWar: true,
    rows: [
      'M. M. L. D. G. R3 G. D. L. M. M. M. M.',
      'M. D. D. G. G. R. G. G. D. D. M. M. M.',
      'D. G. FN D. M. R. M. D. FN G. D. L. M.',
      'G. R1 R. R. R. UN R. R. R. R. G. D. D.',
      'G. G. F. S. L. R. L. S. F. G. R. R2 G.',
      'D. GN S. U. U. UC U. U. S. GN G. G. G.',
      'D. L. D. S. M. R. M. S. D. L. F. GN D.',
      'M. L. D. G. G. R. G. G. D. D. D. G. M.',
      'M. M. M. F. GN R. GN F. M. M. M. M. M.',
    ],
  },
  {
    id: 'astral_crossroads',
    name: 'Astral Crossroads',
    description:
      'Four imperial highways converge upon a ruined star-observatory. Supports 2 to 4 Sovereigns vying for central conduits and flanking passes.',
    minPlayers: 2,
    maxPlayers: 4,
    recommendedPlayers: 4,
    defaultFogOfWar: false,
    rows: [
      'M. F. G. G. W. W. W. W. G. G. F. M. M.',
      'F. R1 R. G. F. GN F. G. G. R. R2 F. M.',
      'G. G. R. F. G. R. G. F. R. G. G. G. F.',
      'G. FN G. R. M. R. M. R. G. FN G. G. G.',
      'W. W. G. R. U. UN U. R. G. W. W. W. W.',
      'W. G. R. R. UN UC UN R. R. G. W. W. W.',
      'W. W. G. R. U. UN U. R. G. W. W. W. W.',
      'G. FN G. R. M. R. M. R. G. FN G. G. G.',
      'G. G. R. F. G. R. G. F. R. G. G. G. F.',
      'F. R3 R. G. F. GN F. G. G. R. R4 F. M.',
      'M. F. G. G. W. W. W. W. G. G. F. M. M.',
    ],
  },
  {
    id: 'crown_of_the_four_realms',
    name: 'Crown of the Four Realms',
    description:
      'The grand convergence of all nine terrains—volcanic wastes, emerald fens, astral ruins, and coastal straits—around the Sovereign Throne.',
    minPlayers: 2,
    maxPlayers: 4,
    recommendedPlayers: 4,
    defaultFogOfWar: true,
    rows: [
      'M. M. L. D. D. G. W. W. G. F. F. S. M. M.',
      'M. R1 R. D. L. G. WN G. F. F. R. R2 S. M.',
      'L. D. R. G. D. R. G. R. S. F. R. F. S. M.',
      'D. GN G. R. M. R. UN R. M. R. G. FN W. S.',
      'D. L. M. R. U. G. R. G. U. R. S. W. W. W.',
      'G. G. R. R. G. R. UC R. G. R. R. G. G. G.',
      'W. W. W. S. R. U. G. R. G. U. R. M. L. D.',
      'S. W. FN G. R. M. R. UN R. M. R. G. GN D.',
      'M. S. F. R. F. S. R. G. R. D. G. R. D. L.',
      'M. S. R3 R. F. F. G. WN G. L. D. R. R4 M.',
      'M. M. S. F. F. G. W. W. G. D. D. L. M. M.',
    ],
  },
];

export const DEFAULT_MAP_ID = 'shattered_leylines';

export const MAPS: readonly MapDefinition[] = MAP_BLUEPRINTS.map(buildMapFromBlueprint);

export const MAPS_BY_ID: Readonly<Record<string, MapDefinition>> = Object.freeze(
  Object.fromEntries(MAPS.map((map) => [map.id, map])),
);

export function getMapById(id: string): MapDefinition | undefined {
  return MAPS_BY_ID[id];
}

export function getMapsForPlayerCount(playerCount: number): MapDefinition[] {
  return MAPS.filter(
    (map) => playerCount >= map.minPlayers && playerCount <= map.maxPlayers,
  );
}

