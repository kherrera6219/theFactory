# P10-05 · Replay random choices across language runtimes

**Suggested agent IDs** 46, 57, 40

**Deliverable** Random-choice replay transcript

## Different combat outcomes from the same seed

A shared seed does not guarantee identical random draws across languages. Decide whether the contract requires exact sequence compatibility or equivalent behavior under controlled choices. Record generator, version, draw order and range conventions.

## How to apply it

1. For deterministic business or simulation tests, provide an explicit list of semantic choices through a test adapter. Identify each draw by event and purpose. Record unexpected consumption, missing values and inclusive versus exclusive upper bounds.
2. Compare state after each action. If historical replay must work, additionally verify the exact original generator and mapping against recorded sequences. Controlled choices isolate rule changes but do not validate the underlying distribution. Never use test randomness for credentials.

## Worked example

A port adds a cosmetic particle draw before calculating attack damage. The next shared seed value shifts. Replaying labeled combat draws reveals whether the damage rule changed or the random stream was consumed differently.

When two languages give a different combat result, capture the first turn, actor order, draw number and mapped value that diverge. Replay a fixed draw sequence through both combat engines. If damage now agrees, isolate the random stream before changing game rules.

## Acceptance check

Catch a draw outside the allowed interval and an extra rule-level draw. Report gameplay parity and historical seed compatibility separately.

## Reference

[Python • Pseudorandom numbers](https://docs.python.org/3/library/random.html)

Original theFactory guidance prepared 2026-12-21. Comparison policies and examples are local recommendations. See the [pack guide](README.md).
