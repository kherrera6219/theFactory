# P27-05 · Confine horizontal scrolling to the comparison matrix

**Suggested agent IDs** 42, 52, 48

**Deliverable** Comparison matrix reflow record

## Quick guidance

Confine two-dimensional comparison scrolling to a table and test surrounding controls for reflow at 320 CSS pixels.

## Implementation pattern

Use a local scroll region when meaningful comparison requires reading across rows and columns simultaneously. First try wrapping headings and removing optional duplication. Preserve column associations and ensure individual text cells can wrap wherever the content allows.

Give the matrix a constrained parent that can shrink. Enable horizontal overflow inside that container and provide a keyboard path for scrolling it. Keep filters, explanatory text and pagination in separate flexible rows.

## Worked example

A buyer compares six suppliers against eight requirements. At 320 CSS pixels the buyer scrolls within the comparison to reach the sixth supplier. The filter summary wraps above the matrix, and Next page remains visible below. A fixed minimum width on the entire dashboard would push both controls offscreen.

## Acceptance check

Test touch and keyboard at 320 CSS pixels and repeat from a 1280 CSS pixel viewport at 400% zoom. Record scroll widths for page and matrix. Reject any extra page width or unreachable supplier data.

## Reference

[W3C WCAG 2.2 Understanding Reflow](https://www.w3.org/WAI/WCAG22/Understanding/reflow.html)
