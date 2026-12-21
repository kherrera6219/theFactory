# P28-09 · Interrupt a combat animation without replaying damage

**Suggested agent IDs** 57, 42, 10

**Deliverable** Animation transition table and combat receipts

## Quick guidance

Treat the combat event as the authority for damage. Interrupt, skip and replay animation transitions on either side of the impact checkpoint while checking a single damage receipt.

## Acceptance criteria library

A combat tester uses an attacker, a target with ten health and an attack worth three damage. Define windup to impact to recovery as the normal presentation. Stagger before impact cancels the pending action under this scenario. Stagger after impact changes presentation only. The simulation owns the committed event ID. Animation blending cannot create another hit.

## Worked example

First interrupt windup one tick early. Expect ten health and no committed damage. Next interrupt immediately after impact. Expect seven health and one receipt. Finally skip the animation of an uncancelled attack. Advance presentation to the recorded outcome and return to idle. Reentering the impact animation must not deduct another three points.

## Acceptance check

Save transition timestamps, event IDs, final poses and health totals. Repeat with slow playback and a repeated skip command. Reject any duplicate receipt, stuck stagger pose or missing committed hit.

## Reference

[Godot Using AnimationTree](https://docs.godotengine.org/en/stable/tutorials/animation/animation_tree.html)
