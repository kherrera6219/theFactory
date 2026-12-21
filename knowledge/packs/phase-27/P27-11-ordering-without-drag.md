# P27-11 · Offer a pointer alternative to drag-only ordering

**Suggested agent IDs** 42, 52, 10

**Deliverable** Task reorder parity fixture

## Quick guidance

Test a destination picker against drag ordering, keyboard reordering and cancellation using the same stable record IDs.

## Acceptance criteria library

A dispatcher changes task priority. Give short queues Move up and Move down controls. For long queues offer a Move before picker that names the destination and includes a final position. Use the same ordering operation for every input path.

Seed four tasks A, B, C and D in a manual priority view. Disable automatic sorting during this fixture. Start each path from identical saved state.

## Worked example

Drag D before B. Reset, click Move on D, choose B and click Apply with one pointer and no sustained press. Repeat by keyboard using Tab, arrow keys and Enter. All three paths must persist A, D, B, C. Repeat the picker flow but cancel before applying.

## Acceptance check

Capture saved IDs after reload and focus after dismissal. Cancellation leaves A, B, C, D with focus back on D's Move control. Fail if keyboard works but pointer users still need dragging or if duplicate labels move the wrong record.

## Reference

[W3C WCAG 2.2 Understanding Dragging Movements](https://www.w3.org/WAI/WCAG22/Understanding/dragging-movements.html)
