# P27-14 · Keep keyboard focus visible under sticky overlays

**Suggested agent IDs** 52, 42, 48

**Deliverable** Sticky overlay focus diagnosis

## Quick guidance

Diagnose keyboard focus obscured by sticky filters, banners and overlays and distinguish partial visibility from full visibility.

## Troubleshooting tree

When Tab appears to skip a control, inspect the focused element and its rectangle. A different element indicates a focus order issue for the component owner. If the intended element sits beneath a pinned bar, ask the layout owner to adjust scroll padding on the actual scrolling container.

If a modal covers a focused background control, route focus containment and restoration to the dialog owner. Test again after dismissing the overlay.

## Worked example

At 360 CSS pixels a sticky footer hides Apply on forward Tab. At 200% zoom a wrapping filter bar covers half the first field on reverse Tab. Complete concealment by authored content breaches the minimum visibility criterion. Partial coverage misses this project's stricter full visibility target.

## Acceptance check

Record forward and reverse sequences, screenshots and overlay heights for each configuration. Stop once every focused control and indicator is fully visible under the project target. Track focus order failures independently.

## Reference

[W3C WCAG 2.2 Understanding Focus Not Obscured Minimum](https://www.w3.org/WAI/WCAG22/Understanding/focus-not-obscured-minimum.html)
