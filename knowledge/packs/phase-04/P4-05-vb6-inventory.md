# P4-05 · Inventory VB6 forms and COM dependencies

**Suggested agent IDs** 65, 46, 48

**Deliverable** Component replacement matrix and form event timeline

## Quick guidance

For VB6 discovery, inventory VBP projects, FRM forms, FRX resources, BAS modules, CLS classes, COM references and OCX controls. Distinguish runtime availability from development tools and third-party support. Map event order and persisted behavior before choosing replacements.

## How to apply it

1. Inspect project references and form definitions as text or inert resources. Record component identifiers, versions, bitness, data bindings, licensing dependencies and external calls. Never register or execute unknown controls on the workstation.
2. Separate business rules from control callbacks. Trace initial values, validation, focus changes, cancel behavior and database writes. Record Variant cases such as Empty, Null and empty text independently. Flag undocumented behavior for an approved legacy observation.

## Worked example

A VB6 form recalculates a total on leaving a field. Its replacement recalculates only on Save. A user who previews before saving sees different totals. Capture that workflow before choosing a new UI event.

## Acceptance check

Cover initialization, edit, cancel and save. Every unavailable control has a replacement decision or an explicit blocker. VBA documentation alone cannot establish VB6 behavior.

## References

- [Microsoft • VB6 support statement](https://learn.microsoft.com/en-us/previous-versions/visualstudio/visual-basic-6/visual-basic-6-support-policy)

Original theFactory guidance prepared 2026-12-20. Use the [pack review rules](README.md) before applying it.
