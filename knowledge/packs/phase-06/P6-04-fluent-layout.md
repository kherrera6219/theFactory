# P6-04 · Keep Windows commands usable when the window shrinks

**Suggested agent IDs** 42, 48

**Deliverable** Window size and display-scale matrix

## Quick guidance

For a Fluent 2 desktop layout, preserve task hierarchy under resizing, display scaling and longer labels. Decide which panes collapse, which controls remain available and which region scrolls. Use consistent alignment and spacing.

## How to apply it

Measure the minimum usable width of navigation, work area and detail panes. Let text tracks shrink, wrap important metadata and expose full labels. Choose deliberate scrolling regions. Check keyboard order when content moves into overflow menus.

When a desktop sidebar starts clipping the main workspace, inspect long unbroken titles, minimum content widths and nested scroll regions. A layout can stop shrinking because a child has an intrinsic minimum width. Permit the content track to shrink before hiding the user’s active task.

## Worked example

Mission history titles push the work area outside the window. Constrain the navigation track, wrap previews and collapse to a labeled navigation control when the editor needs the remaining width.

## Acceptance check

At the smallest supported size and enlarged text, reach navigation, primary action and footer by keyboard. Confirm there is no accidental outer scrollbar or clipped command.

## References

- [Microsoft • Fluent 2](https://fluent2.microsoft.design/)
- [Focused reference](https://fluent2.microsoft.design/layout)

Original theFactory guidance prepared 2026-12-21. Verify the applicable platform and version. See the [pack guide](README.md).
