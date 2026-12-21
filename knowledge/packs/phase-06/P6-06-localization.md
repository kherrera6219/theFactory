# P6-06 · Exercise bidirectional text and translated layouts

**Suggested agent IDs** 42, 53

**Deliverable** Locale and bidirectional layout matrix

## Quick guidance

Keep text Unicode throughout. Declare language and direction independently, isolate mixed-direction identifiers and allow translated labels to expand. Format numbers, dates and plural messages for the selected locale while preserving canonical stored values.

## How to apply it

Use complete translatable messages with named placeholders. Apply logical layout directions where appropriate. Distinguish reading direction from spatial meaning. Check fonts, text entry, wrapping, ordering and accessible names using representative translations.

## Worked example

An Arabic battle report contains the identifier R-17 and coordinates. Isolate the identifier, verify the visual sequence and keep geographic east on the same side of the map. Mirroring the menu must not change world coordinates.

## Acceptance check

Test expanded labels, Arabic mixed with Latin IDs, combining marks and several plural counts. Confirm copied identifiers and saved coordinates round-trip unchanged.

## References

- [W3C • Internationalization quick tips](https://www.w3.org/International/quicktips/)

Original theFactory guidance prepared 2026-12-21. Verify the applicable platform and version. See the [pack guide](README.md).
