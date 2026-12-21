# P4-15 · Port Delphi forms and string boundaries

**Suggested agent IDs** 66, 46

**Deliverable** Form dependency and encoding map

## Quick guidance

For Delphi or Object Pascal discovery, pair PAS units with DFM or FMX resources. Record compiler generation, string types, code pages, component ownership and callback order. Keep byte counts distinct from character counts when mapping stored fields.

## How to apply it

1. Identify project entry points, inherited forms, third-party packages and resources. Check which string type the compiler and directives select. Inventory AnsiString, UnicodeString, ShortString and pointer-based interfaces where present.
2. Map creation, loading, edit validation and destruction to target events. Determine who owns each resource. Use an approved fixture to verify text decoding, field boundaries and component defaults. Avoid assuming a visually similar widget has identical event timing.

## Worked example

An old export stores a 12-byte text field followed by a numeric status. A Unicode rewrite slices 12 characters and shifts the status. Read the declared byte field first, then decode it using the agreed encoding.

## Acceptance check

Verify one multibyte fixture, an empty field and a form reopened twice. Compare raw status offsets, callback counts and the final displayed value.

## References

- [Embarcadero • Delphi language guide](https://docwiki.embarcadero.com/RADStudio/Athens/en/Delphi_Language_Guide_Index)
- [Delphi • String types](https://docwiki.embarcadero.com/RADStudio/Athens/en/String_Types_(Delphi))

Original theFactory guidance prepared 2026-12-20. Use the [pack review rules](README.md) before applying it.
