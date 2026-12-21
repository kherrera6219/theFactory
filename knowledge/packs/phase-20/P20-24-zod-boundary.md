# P20-24 · Handle transformed Zod schema results

**Suggested agent IDs** 15, 10

**Deliverable** Implementation pattern for Zod basics

## Quick guidance

For Zod 4, distinguish the schema input type from its output after transformations. Use the parsed success value downstream. Select asynchronous parsing when a refinement or transformation awaits external work.

## Implementation pattern

Validate with Zod 4 and demonstrate parsed output types, rejected inputs and asynchronous refinement handling.

| Review point | Expected behavior and failure mode |
|---|---|
| Preconditions and implementation | Declare the input format and output invariant. Handle safeParse success and failure explicitly. With asynchronous schema work, await safeParseAsync. Keep operational failures separate from validation issues and avoid logging raw sensitive input. |
| Counterexample | Validating a string and then passing the original object bypasses an intended conversion. Calling a synchronous parser on an asynchronous refinement cannot produce the expected normal result. |

## Worked example

A row limit arrives as decimal text. Validate the permitted digits and range, transform to an integer and use that integer for pagination. Reject blank or out-of-range input before the query.

## Acceptance check

Verify the output type, field path on rejection and completion of the asynchronous branch. A failed validation must not trigger the downstream write.

## Reference

[Zod basics](https://zod.dev/basics)

Original theFactory guidance prepared 2026-12-21. Verify version applicability using the [pack guide](README.md) before adoption.
