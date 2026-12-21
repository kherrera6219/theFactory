# P27-10 · Replace interaction-triggered motion with stable context

**Suggested agent IDs** 42, 52, 10

**Deliverable** Drill-down reduced-motion comparison

## Quick guidance

Offer a stable reduced-motion drill-down that preserves selection, destination, context and back navigation.

## Implementation pattern

Use this pattern when a chart click normally zooms into a region and the movement supplies no essential information. Give each region a stable identifier and each destination a visible heading. Read the reduced-motion preference before initiating the transition and respect changes during the session.

Update the selected region, breadcrumb and detail content through one state change. Let animation decorate the completed change. Tying data loading to an animation completion callback can leave a motion-free view blank.

## Worked example

Select East from National sales using a pointer, then repeat by keyboard. In ordinary mode the panel zooms toward East. In reduced mode replace the panel immediately, display "East sales" and retain the quarter filter. Back returns to the selected East mark without parallax.

## Acceptance check

Record both paths at narrow and wide widths. Ask the reviewer to name the destination and open the same order. Reject lost selections, delayed controls or remaining nonessential movement in reduced mode.

## Reference

[W3C WCAG 2.2 Understanding Animation from Interactions](https://www.w3.org/WAI/WCAG22/Understanding/animation-from-interactions.html)
