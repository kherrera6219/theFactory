# P13-06 · Distinguish a surviving mutant from missing test coverage

**Suggested agent IDs** 10, 60, 15

**Deliverable** Mutation disposition ledger

## Quick guidance

Mutation testing checks whether controlled behavioral changes are detected. Separate surviving mutants from uncovered code, invalid mutations, timeouts and tooling errors. Prioritize mutations in business decisions with meaningful observable effects.

## How to apply it

Run the unmodified suite first in an isolated runner. Select a bounded set of changed logic and record the tool version, operators and scope. For each survivor identify an input that distinguishes the behaviors. Document apparent equivalence for independent review.

## Worked example

An eligibility rule uses age greater than or equal to 18. A mutant changes it to greater than 18. Cases 17 and 19 can still pass. A case at exactly 18 distinguishes the two versions.

## Acceptance check

Confirm the baseline passes and the boundary assertion rejects the altered behavior. A test timeout needs its own explanation. Never interpret an undetected mutation as proof of a production defect.

## Reference

[Stryker • Mutant states and metrics](https://stryker-mutator.io/docs/mutation-testing-elements/mutant-states-and-metrics/)

Original theFactory guidance prepared 2026-12-21. Confirm the applicable tool version and approved project policy. See the [pack guide](README.md).
