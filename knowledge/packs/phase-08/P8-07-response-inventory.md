# P8-07 · Recover useful files from an incomplete generation

**Suggested agent IDs** 41, 12, 50, 10

**Deliverable** File inventory and recovery decision

## Quick guidance

Validate the response structure and the requested file inventory as separate checks. In JSON Schema, declaring properties does not require them. Compare expected and returned canonical paths, reject duplicates and isolate unverified fragments before deciding which files to regenerate.

## How to apply it

1. Use a versioned response schema with explicit required fields and value types. Detect duplicate keys before a permissive parser can discard them. Reject absolute paths, traversal and collisions after normalization. Verify that each target belongs to the assigned slice.
2. For malformed output, hold the original under the authorized retention policy. Recover only unambiguous complete files into isolated staging. Check syntax and interfaces. Request only missing or invalid files when independent. Validate the entire integrated candidate before promotion.

**Salvage earlier files after a cutoff.** When the model stops halfway through writing the last component, use the boundaries of the earlier complete entries. If string quoting or encoding makes the boundary uncertain, quarantine the ambiguous region. Never guess the missing tail or infer completion from balanced braces alone.

## Worked example

A slice requests three modules. Two files parse and compile independently. The response lacks CombatResolver.ts. Preserve the two validated candidates, request the missing module and run the complete import graph check before marking the slice integrated.

## Acceptance check

Exercise an omitted file, a duplicate path, an empty response and a syntactically valid but incomplete module. A valid JSON envelope alone cannot pass the gate.

## Reference

[JSON Schema • Object](https://json-schema.org/understanding-json-schema/reference/object)

Original theFactory guidance prepared 2026-12-21. The example and review criteria are local recommendations. See the [pack guide](README.md).
