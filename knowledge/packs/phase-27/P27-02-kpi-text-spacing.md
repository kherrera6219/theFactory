# P27-02 · Preserve labels when users override text spacing

**Suggested agent IDs** 52, 42, 10

**Deliverable** KPI spacing override test record

## Quick guidance

Exercise simultaneous WCAG text spacing overrides on long KPI labels, units and actions in responsive dashboard cards.

## Acceptance criteria library

A shift supervisor reads a metric and opens its breakdown. Populate the card with the longest localized label, a negative value, units and two controls. Start with the ordinary layout at 360 and 1280 CSS pixels.

Apply a user stylesheet with line height 1.5 times the font size, paragraph spacing after each paragraph of 2em, letter spacing of 0.12em and word spacing of 0.16em together. Confirm the overrides actually reached nested elements in the test language.

## Worked example

Set the label to "Unallocated warehouse capacity" and the value to "-125 pallets". Allow the label to wrap and the card to grow. Keep the minus sign visible. At narrow widths stack the actions below the value.

## Acceptance check

Read the metric and activate Breakdown by keyboard at both widths. Fail on overlap, omitted units, obscured actions or a clipped sign. Save paired screenshots, computed spacing and the destination reached.

## Reference

[W3C WCAG 2.2 Understanding Text Spacing](https://www.w3.org/WAI/WCAG22/Understanding/text-spacing.html)
