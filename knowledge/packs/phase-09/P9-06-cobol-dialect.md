# P9-06 · Identify COBOL source form and compiler assumptions

**Suggested agent IDs** 63, 61, 46

**Deliverable** COBOL dialect confidence and copybook inventory

## Quick guidance

Identify the COBOL compiler family, source form, in-file directives and copybook search assumptions before interpreting a program. Preserve original column positions. Fixed-format and free-format sources may coexist. A compatible parser does not prove the original vendor dialect.

## How to apply it

1. Inspect original lines, tab placement, continuation indicators and format directives. Record per-file evidence of fixed or free form and any switches. Compare copybook extensions, COPY names and conditional compilation settings with available build records.
2. Note conflicts between source conventions and compiler options. Use GnuCOBOL documentation only for its own supported behavior. For vendor-specific features request the original build listing and matching dialect manual before assigning semantics.

## Worked example

A column-seven comment marker looks like an operator after indentation was stripped by an earlier conversion. Keep the original bytes and compare formatting against the supplied compiler listing before parsing.

## Acceptance check

Classify a fixed-form fixture and a free-form fixture independently. A missing COPY member or unclear source switch stays unresolved rather than being silently synthesized.

## Reference

[GnuCOBOL • Compiler manual](https://gnucobol.sourceforge.io/doc/gnucobol.html)

Original theFactory guidance prepared 2026-12-21. Verify the source toolchain version before applying these local recommendations. See the [pack guide](README.md).
