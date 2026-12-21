# Architecture Guide — Sovereigns of the Arcane

## 1. Architectural Principles

Sovereigns of the Arcane is engineered around four strict invariants:

1. **Headless Simulation Isolation**: All hexagonal math, A* pathfinding, Fog of War, economy, combat, spell resolution, evolution, and AI decision-making live under `src/core/`, `src/data/`, `src/engine/`, and `src/ai/`. None of these modules import Phaser 3 or browser DOM APIs, allowing the entire game loop to execute headlessly in Node.js via Vitest.
2. **Deterministic Reproducibility**: Every stochastic decision (combat variance, critical hits, AI tie-breaking) flows through `SeededRng` (`src/core/rng.ts`). Given an identical initial `GameState` and action sequence, the engine produces bit-for-bit identical outcomes.
3. **Data-Driven Content Catalogs**: Factions, Sovereigns, creatures, spells, terrains, structures, maps, campaign stages, and tutorial steps are declared as typed immutable definitions in `src/data/` conforming to Wave 0 contracts in `src/types/content.ts`.
4. **Zero External Runtime Dependencies**: All 2D visuals are procedurally baked into Phaser textures at boot, and all music/SFX are synthesized offline via the Web Audio API.

---

## 2. Layered System Diagram

```text
┌─────────────────────────────────────────────────────────────────────────┐
│                        Presentation & I/O Layer                         │
│  src/scenes/BattleScene.ts (Phaser 3)   src/ui/HudOverlay.ts (DOM HUD)  │
│  src/audio/audioManager.ts (Web Audio)  electron/main.cjs (Desktop)     │
└──────────────────────────────────┬──────────────────────────────────────┘
                                   │ Actions / State Snapshots / Events
┌──────────────────────────────────▼──────────────────────────────────────┐
│                      Application Orchestration                          │
│                        src/AppController.ts                             │
│   (Screen routing, Save/Load, Campaign persistence, AI turn timer)      │
└──────────────────────────────────┬──────────────────────────────────────┘
                                   │ Pure State Transitions
┌──────────────────────────────────▼──────────────────────────────────────┐
│                    Headless Simulation & AI Core                        │
│  src/engine/gameState.ts    src/engine/combat.ts    src/ai/tacticalAi.ts│
│  src/engine/hexMath.ts      src/engine/economy.ts   src/ai/evaluator.ts │
│  src/engine/fogOfWar.ts     src/engine/evolution.ts src/ai/aiProfiles.ts│
│  src/core/rng.ts                                                        │
└──────────────────────────────────┬──────────────────────────────────────┘
                                   │ Read-Only Definitions
┌──────────────────────────────────▼──────────────────────────────────────┐
│                    Static Data & Type Contracts                         │
│  src/types/content.ts  src/types/game.ts  src/data/*.ts                 │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Core Subsystems

### 3.1 Seeded PRNG (`src/core/rng.ts`)
- `SeededRng` provides deterministic `next()`, `nextFloat()`, `nextInt()`, `chance()`, `pick()`, `shuffle()`, and `fork()` operations.
- Serializes and restores internal state cleanly so mid-match Save/Load preserves exact RNG continuity.

### 3.2 Hex Grid, Pathfinding & Fog of War (`src/engine/hexMath.ts`, `src/engine/fogOfWar.ts`)
- Uses axial coordinates (`q, r`) with cube-coordinate distance, neighbor enumeration, and range queries.
- Movement-typed A* pathfinding evaluates terrain costs and passability for `ground`, `flying`, and `aquatic` units while respecting occupied-tile restrictions.
- Optional Fog of War computes per-player visibility from living units and owned structures.

### 3.3 Economy, Combat & Evolution (`src/engine/economy.ts`, `src/engine/combat.ts`, `src/engine/evolution.ts`)
- **Economy**: Calculates per-turn mana income from base Sovereign generation plus captured Mana Conduits/Citadels, subtracts creature upkeep, enforces army size caps, and validates summoning coordinates adjacent to a Sovereign or owned Citadel.
- **Combat**: `predictCombat()` computes deterministic expected damage, counterattack eligibility, terrain defense bonuses, and elemental multipliers (`ELEMENTAL_MATRIX`) without mutating state. `resolveCombat()` executes the attack using the match's `SeededRng`, applies status effects, awards XP, and emits structured `GameEvent` records.
- **Evolution**: Tracks unit XP from combat and battlefield actions. When a base creature reaches its evolution threshold, `evolveUnit()` promotes it into its evolved form, upgrading stats, abilities, and visual tier.

### 3.4 Central State Machine (`src/engine/gameState.ts`)
- `dispatchAction()` is the single entry point for all state mutations (`MOVE`, `ATTACK`, `SUMMON`, `CAST_SPELL`, `CAPTURE`, `DEFEND`, `EVOLVE`, `END_TURN`).
- Validates action legality, updates immutable/cloned state snapshots, checks victory/defeat conditions (Sovereign elimination), and returns structured `GameEvent` arrays for UI, animation, and audio playback.

### 3.5 Three-Tier Local Tactical AI (`src/ai/`)
- `aiProfiles.ts`: Defines *Easy*, *Normal*, and *Hard* difficulty profiles with distinct scoring weights, lookahead depth, and per-turn action budgets. No difficulty receives hidden mana or stat cheats.
- `evaluator.ts`: Scores candidate moves, attacks, captures, summons, spells, retreats, and evolutions using board-state heuristics (Sovereign safety, focus-fire kills, terrain defense, elemental advantage, mana reserve).
- `tacticalAi.ts`: Executes bounded-step turns (`executeAiTurn` / `planAiTurn`) with deterministic tie-breaking via `SeededRng` and strict deadlock protection.

### 3.6 Procedural 2D Rendering (`src/scenes/BattleScene.ts`)
- Bakes layered procedural Canvas textures at boot for all 9 terrain biomes, capturable structures, faction crests, and animated unit sprites—zero external raster assets and zero flat debug rectangles.
- Supports smooth camera pan/zoom, reachable movement highlights (cyan), valid attack highlights (crimson), hover combat previews, floating damage numbers, and spell/evolution particle VFX.

### 3.7 Dark-Fantasy HUD & Application Controller (`src/ui/HudOverlay.ts`, `src/AppController.ts`)
- Full-bleed Phaser canvas (`#game-container`) overlaid by a pointer-event-passthrough HTML/CSS HUD (`#hud-root`) with obsidian glassmorphic panels and gilded arcane borders.
- `AppController` coordinates Title Sanctum, Skirmish Setup, Campaign Map, Tutorial, Hotseat handoff, Save/Load slots (`localStorage`), and asynchronous AI turn pacing.

### 3.8 Offline Procedural Web Audio (`src/audio/`)
- `ArcaneAudioEngine` (`audioManager.ts`) manages a single `AudioContext` with `masterBus`, `musicBus`, `sfxBus`, `ambientBus`, and a procedural stereo `ConvolverNode` reverb.
- Autoplay unlock attaches one-time capture listeners (`pointerdown`, `keydown`, `touchstart`) to resume audio safely without browser console errors.
- `ProceduralMusicEngine` (`music.ts`) uses a 25ms lookahead scheduler for jitter-free adaptive fantasy music (Menu, Battlefield, Combat Intensity, Victory/Defeat stingers).
- `ProceduralSynth` (`synth.ts`) synthesizes all UI, movement, summoning, combat, capture, spell, and evolution cues.

---

## 4. Verification & Testing Strategy

- **Unit Tests (`tests/`)**: Verify hex math, A* pathfinding across movement types, terrain/elemental modifiers, combat prediction vs. seeded resolution, status effects, economy/upkeep, summoning, spells, XP/evolution, turn order, victory/defeat, and Save/Load serialization.
- **20-Seed AI Soak Suite (`tests/aiSoak20Seeds.test.ts`)**: Runs 20 deterministic AI-vs-AI matches across distinct seeds under a bounded turn limit, asserting zero crashes, zero deadlocks, and zero illegal moves.

---

## 5. Security & Known Limitations

- **Electron Sandboxing**: `electron/main.cjs` disables Node integration in the renderer and exposes only minimal, validated IPC bridges through `electron/preload.cjs`.
- **Persistence Scope**: Browser saves use `localStorage` (subject to browser storage quotas and per-origin isolation); clearing browser site data removes saved matches and campaign progress.
- **Target Viewport**: Designed for desktop mouse-and-keyboard play from `1280x720` to `4K`; mobile touchscreens are out of scope.

