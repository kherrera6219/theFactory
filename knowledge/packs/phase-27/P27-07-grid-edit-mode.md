# P27-07 · Separate grid navigation from cell editing

**Suggested agent IDs** 42, 52, 10

**Deliverable** Editable grid keyboard test

## Quick guidance

Define keyboard transitions between grid navigation and editing and preserve the active record after a sort.

## Acceptance criteria library

Give a reviewer a native table for reading and ordinary links. Choose an interactive grid when the reviewer repeatedly moves between editable cells using arrow keys. Document which keys the editor consumes and how to resume navigation.

Set up two records with different quantities. Use stable record and column identifiers to restore focus. Start with a single tab stop into the grid and expose the focused cell and column label.

## Worked example

Tab into the grid and arrow to order R17, Quantity 12. Press F2 and use Left to move the caret. Type 9 and press Escape. Expect 12 and navigation mode. Reenter, replace 12 with 90 and press Enter. The active sort moves R17 below R18. Keep focus on R17 Quantity.

## Acceptance check

Record the keystrokes, announced row identity, value and focused cell before and after sorting. Fail if caret movement changes rows, cancellation saves an edit or the next arrow starts from R18.

## Reference

[W3C ARIA Authoring Practices Grid Pattern](https://www.w3.org/WAI/ARIA/apg/patterns/grid/)
