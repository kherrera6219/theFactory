# P17-10 · Choose which legacy repository files a specialist needs for a small change

**Suggested agent IDs** 06, 44, 46

**Deliverable** Evidence selection with expansion triggers

## Quick guidance

Select evidence by the decision the agent must make. Start with the approved requirements, relevant source and interface dependencies. Expand to complete files or surrounding sections only when a missing dependency or ambiguity justifies the added context.

## How to apply it

Build a list of exact identifiers and callers. Prefer pinned revisions and deduplicate generated copies. For cross-cutting work include indirect callers and tests. Keep instructions separate from quoted project data. Compare narrow and expanded selections against the same acceptance tasks.

## Worked example

A field type changes in a billing export. Include the copybook, conversion routine, consumer schema and a boundary fixture. Add the full batch job if its step conditions change record handling. Avoid loading unrelated UI resources.

## Acceptance check

A hidden consumer fixture forces expansion. Record missed dependencies, elapsed time and accepted outputs for both selections. A bigger window alone does not establish better coverage.

## Reference

[Google • Long context](https://ai.google.dev/gemini-api/docs/long-context)

Original theFactory guidance prepared 2026-12-21. The fixture and decision criteria are local recommendations. See the [pack guide](README.md).
