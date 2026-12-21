# P28-15 · Assign authority for simultaneous multiplayer commands

**Suggested agent IDs** 57, 54, 59

**Deliverable** Authoritative turn flow and conflict transcript

## Quick guidance

Resolve simultaneous move requests at one authoritative boundary. Separate local prediction from accepted commands and return consistent rejection reasons to both clients.

## Reference architecture

In a two-client tactical match, each client proposes moves for its own squad. The authority checks participant, unit ownership, turn, board revision and destination legality. It collects eligible orders until the declared turn closes, resolves conflicts by initiative and stable unit ID, then broadcasts outcomes and the new revision. Client-side prediction is temporary. Independent client commits would allow disagreement under different arrival orders.

## Worked example

Two scouts choose the same bridge. Scout Blue has higher initiative. In an isolated test, submit Red first and Blue second, then reverse delivery. Blue claims the bridge both times. Red receives the documented occupied-destination result. A duplicated Blue request returns the same decision without spending movement twice.

## Acceptance check

Record command IDs, order of receipt, rejection reasons and final board states. Confirm both clients converge after delayed delivery. A stale turn cannot change the committed position.

## Reference

[Godot High-level multiplayer](https://docs.godotengine.org/en/stable/tutorials/networking/high_level_multiplayer.html)
