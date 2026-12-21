# P28-01 · Generate replayable elevation bands from noise

**Suggested agent IDs** 57, 42, 10

**Deliverable** Elevation profile and replay comparison

## Quick guidance

Classify seeded elevation samples into terrain using explicit threshold ties and a recorded noise profile. Verify cell identities as well as terrain counts.

## Implementation pattern

Use this pattern for procedural battlefields where an identical build must regenerate a map. Pin the engine and generator revisions, seed, noise algorithm, frequency, octaves, sampling origin and cell spacing. Sample absolute map coordinates before drawing any chunk. Keep the gameplay classification separate from cosmetic jitter.

## Worked example

For Salt Basin, evaluate a 32 by 24 board using seed 731. Values below -0.20 become marsh. Values from -0.20 through values strictly below 0.40 become plain. Values at or above 0.40 become ridge. Test each boundary directly with injected samples. Two maps can have the same ridge count while swapping strategically important cells.

## Acceptance check

Regenerate in reverse chunk order. Compare all 768 terrain IDs by coordinate and compare the histogram. Report the first mismatch, both raw samples and the profile revision. Two matching totals alone cannot establish replayability.

## Reference

[Godot FastNoiseLite](https://docs.godotengine.org/en/stable/classes/class_fastnoiselite.html)
