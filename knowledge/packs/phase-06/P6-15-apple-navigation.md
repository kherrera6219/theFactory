# P6-15 · Adapt navigation to Apple device and window contexts

**Suggested agent IDs** 42, 58

**Deliverable** Platform navigation and restoration matrix

## Quick guidance

Use Apple Human Interface Guidelines for the target platform. Model navigation as selection, hierarchy and presentation state. Preserve the current task as available space changes. Match controls to supported touch, pointer, keyboard and accessibility inputs.

## How to apply it

Decide which destinations are peers, which belong in a hierarchy and which temporarily interrupt work. Adapt the presentation to usable space. Keep an accessible alternative to gesture-only commands. Validate safe areas, text scaling and return behavior on the actual target.

For an iPhone detail view that must adapt to an iPad split view, model the selection once. Map it to a pushed screen in compact space or a visible detail column in expanded space. Test resizing while a sheet is open so the app does not present the same editor twice.

## Worked example

A narrow phone shows a unit roster followed by details. A wider tablet shows both panes. When the window narrows, retain the selected unit and provide a predictable way back to the same roster position.

## Acceptance check

Resize, rotate, leave the app and return. Verify selection, focus, reading order, large text and cancellation without data loss. Record unsupported device configurations as untested.

## References

- [Apple • Human Interface Guidelines](https://developer.apple.com/design/human-interface-guidelines/)
- [Focused reference](https://developer.apple.com/design/human-interface-guidelines/navigation-and-search)

Original theFactory guidance prepared 2026-12-21. Verify the applicable platform and version. See the [pack guide](README.md).
