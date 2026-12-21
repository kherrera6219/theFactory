# Sovereigns of the Arcane

**Sovereigns of the Arcane** is a 100% offline-capable, turn-based hexagonal dark-fantasy strategy game built with **TypeScript**, **Phaser 3**, **Vite**, and **Electron**. Command one of four original arcane factions, summon and evolve 32 distinct creatures, cast 16 faction spells across 9 terrain types, and outmaneuver a 3-tier local tactical AI or friends in local hotseat multiplayer.

---

## Key Features

- **4 Original Factions**: *The Ember Dominion*, *The Verdant Covenant*, *The Astral Conclave*, and *The Umbral Dynasty*, each led by a unique Sovereign with distinct visual identity, 4 base summonable creatures, 4 evolved apex forms, and 4 signature spells.
- **Tactical Hexagonal Battlefield**: 9 terrain types (*Grassland, Forest, Mountains, Desert, Swamp, Water, Lava, Roads, Magical Ruins*), A* pathfinding for ground, flying, and aquatic movement, optional Fog of War, capturable structures, and 5+ original maps.
- **Deterministic Combat & Evolution**: Seeded PRNG combat with pre-attack damage prediction, melee/ranged/magic attacks, counterattacks, elemental affinities, status effects, XP leveling, and creature evolution.
- **3-Tier Local Tactical AI**: Offline *Easy*, *Normal*, and *Hard* AI opponents differentiated by tactical evaluation (structure capture, mana budgeting, counter-summoning, Sovereign defense, focus-fire, retreats, and spell usage) with zero hidden resource cheats.
- **Game Modes & Persistence**: Interactive Tutorial, 5-stage persistent Single-Player Campaign, Custom Skirmish (2–4 factions), Local Hotseat Multiplayer, and mid-match Save/Load slots.
- **Procedural 2D Art & Web Audio**: Layered procedural Canvas/SVG dark-fantasy visuals and an offline Web Audio API synthesizer for adaptive music and combat/UI SFX with independent Master, Music, SFX, and Ambient volume controls.
- **Headless Simulation & Automated QA**: Simulation rules are strictly decoupled from Phaser and DOM, verified by Vitest unit tests and a deterministic 20-seed AI-vs-AI soak suite.

---

## Prerequisites

- **Node.js**: `>= 20.0.0`
- **npm**: bundled with Node.js

---

## Installation & Quick Start

```bash
# 1. Install dependencies
npm install

# 2. Launch in browser (Vite development server)
npm run dev
```

Open the local URL printed by Vite (default `http://localhost:5173`) in any modern desktop browser (1280x720 to 4K recommended).

---

## Available Scripts

| Command | Description |
| :--- | :--- |
| `npm run dev` | Starts the Vite development server for browser play. |
| `npm run build` | Runs strict TypeScript typechecking (`tsc --noEmit`) and builds the production bundle into `dist/`. |
| `npm run preview` | Serves the production `dist/` bundle locally via Vite preview. |
| `npm run typecheck` | Runs `tsc --noEmit` across `src/` and `tests/`. |
| `npm test` | Executes the full Vitest automated test suite headlessly. |
| `npm run test:watch` | Runs Vitest in interactive watch mode. |
| `npm run test:soak` | Runs the deterministic 20-seed AI-vs-AI soak test (`tests/aiSoak20Seeds.test.ts`). |
| `npm run electron` | Launches the Electron desktop wrapper against the built `dist/` bundle. |
| `npm run electron:start` | Builds the project and launches the Electron desktop application. |

---

## Project Structure

```text
sovereigns-of-the-arcane/
├── electron/                 # Sandboxed Electron desktop wrapper (main.cjs, preload.cjs)
├── src/
│   ├── ai/                   # 3-tier local tactical AI (aiProfiles.ts, evaluator.ts, tacticalAi.ts)
│   ├── audio/                # Offline Web Audio engine (audioManager.ts, music.ts, synth.ts)
│   ├── core/                 # Deterministic seeded PRNG (rng.ts)
│   ├── data/                 # Data-driven IP catalogs (factions, creatures, spells, terrains, maps, campaign, tutorial)
│   ├── engine/               # Headless simulation (gameState, hexMath, combat, economy, evolution, fogOfWar)
│   ├── scenes/               # Phaser 3 renderer & procedural 2D art pipeline (BattleScene.ts)
│   ├── types/                # Shared Wave 0 TypeScript contracts (content.ts, game.ts)
│   ├── ui/                   # Responsive dark-fantasy HUD & menus (HudOverlay.ts)
│   ├── AppController.ts      # Application lifecycle, mode routing, save/load, AI turn scheduling
│   └── main.ts               # Browser/Electron entry point
├── tests/                    # Headless unit tests & 20-seed AI soak suite
├── docs/                     # Architecture, Player Manual, and Creature & Spell Reference
├── index.html
├── package.json
├── tsconfig.json
└── vite.config.ts
```

---

## Security & Offline Guarantees

- **100% Offline**: Zero external runtime API calls, zero telemetry, zero ads, zero external fonts/images/audio fetches.
- **Electron Hardening**: `electron/main.cjs` enforces `contextIsolation: true`, `nodeIntegration: false`, and sandboxed IPC via `electron/preload.cjs`.
- **Save Integrity**: Loaded save-game payloads are validated against strict structural checks before hydrating game state.

---

## Documentation

- [Architecture Guide](docs/ARCHITECTURE.md) — System boundaries, headless simulation design, AI pipeline, and audio/rendering architecture.
- [Player Instruction Manual](docs/PLAYER_MANUAL.md) — Controls, rules, economy, combat, evolution, game modes, and tactical tips.
- [Creature & Spell Reference Guide](docs/CREATURE_AND_SPELL_GUIDE.md) — Complete catalog of all 4 factions, 4 Sovereigns, 32 creatures, 16 spells, and 9 terrains.

