# P6-03 · Define reusable visual roles and component states

**Suggested agent IDs** 42, 51

**Deliverable** Token table with state examples

## Quick guidance

Define shared design tokens for spacing, type and color. Map values to semantic roles, then bind components to those roles. Document allowed exceptions and test complete state combinations across themes.

## How to apply it

Inventory repeated values and assign names by purpose. Separate the base palette from meanings such as selected, warning and disabled. Record text size, line height and spacing relationships. Review actual foreground and background combinations in each theme.

## Worked example

The tile inspector and unit roster share a selected-outline role. A dark theme changes the shared value. Add an icon and label so selection remains recognizable without color.

## Acceptance check

Change one theme value and check both components. Verify selected plus focused, disabled and high-contrast states. Document any hardcoded override that remains.

## References

- [US Web Design System • Design tokens](https://designsystem.digital.gov/design-tokens/)

Original theFactory guidance prepared 2026-12-21. Verify the applicable platform and version. See the [pack guide](README.md).
