# P27-01 · Set readable type measures for dashboard commentary

**Suggested agent IDs** 42, 52

**Deliverable** Incident typography comparison sheet

## Quick guidance

Choose a dashboard commentary line length and line height using deadline lookup time and error counts at two widths.

## Decision matrix

An incident lead must distinguish the response deadline from the next scheduled update in a paragraph. Keep the same 16 px typeface and vary only the paragraph settings. Measure the rendered column because a narrow panel can constrain either design.

| Candidate | Maximum measure | Line height | Tradeoff |
|---|---|---|---|
| A | 54ch | 1.6 | Easier line tracking, more vertical space |
| B | 74ch | 1.5 | Fewer wraps, longer return sweep |

Rank by correct deadlines first and median time on correct answers second.

## Worked example

At 1024 and 1440 CSS pixels respectively, a synthetic ten-trial comparison gives A zero errors at 8 and 7 seconds. B yields two errors at 7 seconds and one at 6 seconds. Choose A for incident summaries.

## Acceptance check

Alternate equivalent incidents and presentation order. Retain measured widths, answer keys, individual times and missed deadlines. Repeat after changing fonts or adding a sidebar.

## Reference

[USWDS typography](https://designsystem.digital.gov/components/typography/)
