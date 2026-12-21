# P10-13 · Find the first divergent state transition

**Suggested agent IDs** 40, 10, 46

**Deliverable** Minimal transition trace and first mismatch

## Quick guidance

Compare action sequences using the same initial state and observable checkpoints. Declare preconditions, expected failures and invariants. Capture the first divergent transition even when later events restore the same final state.

## How to apply it

1. Represent actions by intent and map generated identifiers through approved aliases. Record outputs, visible state and independently observed effects after every step.
2. Shorten a failing sequence while preserving preconditions and the observed failure. Replay from clean state. Keep the original sequence and smallest confirmed reproducer. Distinguish harness mapping errors from behavioral differences.

## Worked example

Create a draft, reject it and reopen it. Both systems finish editable. The replacement briefly exposes the rejected draft as published. A final-state-only assertion misses the intermediate error.

## Acceptance check

Verify that an invalid transition leaves state unchanged. Confirm the shorter sequence reproduces the same mismatch without earlier test residue.

## Reference

[Hypothesis • Stateful testing](https://hypothesis.readthedocs.io/en/latest/stateful.html)

Original theFactory guidance prepared 2026-12-21. Comparison policies and examples are local recommendations. See the [pack guide](README.md).
