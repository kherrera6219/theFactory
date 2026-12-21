# Phase 6 · Product design and entertainment

These 19 playbooks cover product decisions, desktop and mobile interfaces, accessibility, games, graphics and audio. Match each role to the actual platform. A browser game does not automatically need Godot, glTF or a native UI framework.

## Review exercise for a turn-based map

1. Give a new player a goal such as finding a defensible cell. Record whether the player understands cover and flanking before committing a move.
2. Use a small map with a mountain ridge, river bend, forest edge and narrow passage. Check identical seeds at two zoom levels, with fixed lighting and the same logical cell under the pointer.
3. Compare a turn replay across rendering speeds, pause and resume. Inspect modifier explanations, terrain, health, facing and remaining movement in the final state.
4. Repeat with keyboard or controller, no sound, reduced motion and larger text. Restart twice to expose duplicate input or audio. Log missing coverage instead of inferring a pass.
5. Keep screenshots, seed, device, engine version, expected outcome and observed result together. Separate a visual defect from a rules defect and assign each to its owner.

## Playbook index

| ID | Decision | Suggested agents |
|---|---|---|
| [P6-01](P6-01-prototype.md) | Choose a prototype for one unanswered question | 42, 52, 01 |
| [P6-02](P6-02-dialog-focus.md) | Make keyboard focus predictable through a modal dialog | 42, 52 |
| [P6-03](P6-03-design-tokens.md) | Define reusable visual roles and component states | 42, 51 |
| [P6-04](P6-04-fluent-layout.md) | Keep Windows commands usable when the window shrinks | 42, 48 |
| [P6-05](P6-05-web-vitals.md) | Measure loading, interaction and layout stability | 09, 49, 42 |
| [P6-06](P6-06-localization.md) | Exercise bidirectional text and translated layouts | 42, 53 |
| [P6-07](P6-07-mda.md) | Turn a game rule into a playtest hypothesis | 57, 01, 42 |
| [P6-08](P6-08-game-clock.md) | Keep simulation independent of rendering speed | 15, 57, 49 |
| [P6-09](P6-09-hex-grid.md) | Use one coordinate convention for movement and selection | 57, 42, 10 |
| [P6-10](P6-10-terrain-art.md) | Prevent seams and inconsistent mountain lighting | 57, 42 |
| [P6-11](P6-11-accessible-combat.md) | Communicate combat outcomes through multiple channels | 52, 57, 43 |
| [P6-12](P6-12-audio-lifecycle.md) | Manage Web Audio across restarts and backgrounding | 43, 15 |
| [P6-13](P6-13-double-diamond.md) | Separate problem discovery from choosing a solution | 01, 42 |
| [P6-14](P6-14-product-goal.md) | Turn a product goal into a reviewable increment | 01, 02, 10 |
| [P6-15](P6-15-apple-navigation.md) | Adapt navigation to Apple device and window contexts | 42, 58 |
| [P6-16](P6-16-material-roles.md) | Map Material components to semantic color and type roles | 42, 58 |
| [P6-17](P6-17-godot-scenes.md) | Assign Godot match state and scene ownership | 57, 44, 49 |
| [P6-18](P6-18-godot-layers.md) | Keep Godot terrain visuals and collision aligned | 57, 42 |
| [P6-19](P6-19-gltf-assets.md) | Qualify a glTF asset for the target renderer | 42, 57, 49 |

## Offline retrieval check

Use the [manifest](manifest.json) as the ingestion list. This guide and the [query fixtures](acceptance.json) are supporting files. Run from the repository root using the project Python environment.

```powershell
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-06 --check-acceptance knowledge/packs/phase-06/acceptance.json
```

A successful preview verifies lexical retrieval only. Record actual behavior separately against the target environment before accepting a deliverable.
