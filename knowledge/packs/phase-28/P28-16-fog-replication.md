# P28-16 · Keep hidden units outside a peer visibility set

**Suggested agent IDs** 57, 54, 10

**Deliverable** Visibility transition matrix and peer traces

## Quick guidance

Define peer-specific replication for hidden units, visible units and last-seen markers. Inspect authorized synthetic traces rather than relying on a hidden sprite.

## Acceptance criteria library

A multiplayer tester controls two synthetic peers and a referee fixture. Define a hidden unit as absent from the opposing peer’s live data. A remembered marker may retain only its last observed cell and turn. Apply the same boundary to spawn snapshots, updates, combat summaries and late-join state. Drawing a fog overlay alone is insufficient.

## Worked example

A patrol becomes visible at D4 on turn three. The observer then loses sight. The patrol moves to E5 behind a ridge. The original observer may retain a D4 marker, but must receive no live E5 position. A fresh observer with no discovery history receives neither marker nor patrol details.

## Acceptance check

Compare permitted outbound field inventories and screen captures for each transition. Reacquire sight and verify exactly one current unit replaces the stale marker. Fail on a live hidden coordinate in any inspected message.

## Reference

[Godot MultiplayerSynchronizer](https://docs.godotengine.org/en/stable/classes/class_multiplayersynchronizer.html)
