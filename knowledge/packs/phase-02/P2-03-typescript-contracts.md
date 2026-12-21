# P2-03 · Protect public TypeScript contracts

**Suggested agent IDs** 15, 41

**Deliverable** Public API contract and consumer checks

## Quick guidance

Define TypeScript public exports before parallel work. Narrow unknown input at runtime, model mutually exclusive outcomes with a discriminated union and preserve valid zero values. Verify positive and negative consumers against the actual public entry point.

## How to apply it

1. Write down each exported name, parameter and return type, including units, omitted fields and failure variants. Decide which symbols exist at runtime and which are type-only. Keep a single owner for the shared declaration.
2. Treat parsed external data as unknown until its shape and values are checked. A type assertion does not validate incoming data. Use a discriminant to separate successful and rejected results. Require explicit handling when a variant is added.
3. Compile representative consumers through the public import path under the project’s strict configuration. Check the built runtime export separately. Do not weaken compiler settings or add broad declarations to hide missing behavior.

## Worked example

A turn result can be accepted with zero damage or rejected with a reason. Branch on the result kind. A truthiness check on damage would misclassify a valid zero.

## Acceptance check

Accept zero damage, reject missing damage in the success variant and verify a consumer that assumes all results carry damage fails type checking.

## References

- [TypeScript • Handbook](https://www.typescriptlang.org/docs/handbook/intro.html)
- [TypeScript narrowing](https://www.typescriptlang.org/docs/handbook/2/narrowing.html)

Original theFactory guidance reviewed 2026-12-20. Check the target version before applying these recommendations. See the [pack index](README.md).
