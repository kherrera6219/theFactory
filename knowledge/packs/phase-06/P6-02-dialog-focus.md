# P6-02 · Make keyboard focus predictable through a modal dialog

**Suggested agent IDs** 42, 52

**Deliverable** Keyboard interaction and focus-return map

## Quick guidance

Prefer native controls. For a modal dialog, provide an accessible name, intentional initial focus, contained Tab navigation and a reachable dismissal action. Return focus to the opener or the next logical task when it closes.

## How to apply it

Mark a dialog modal only when the background really is unavailable. For complex text consider focusing a heading. For an irreversible decision consider the safer action. Check Escape, reverse tab order, visible focus and a screen reader announcement.

## Worked example

A player opens Retire Unit. Focus starts on Cancel. Cancel restores the triggering button. After confirmed retirement removes that button, move focus to the next selectable unit or the roster heading.

## Acceptance check

Complete both branches without a pointer. No background action can fire while the modal is active. Check the return target after the opener disappears.

## References

- [WAI • ARIA Authoring Practices](https://www.w3.org/WAI/ARIA/apg/)
- [Focused reference](https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/)

Original theFactory guidance prepared 2026-12-21. Verify the applicable platform and version. See the [pack guide](README.md).
