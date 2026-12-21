# P27-06 · Select operational table density by task accuracy

**Suggested agent IDs** 42, 01, 52

**Deliverable** Operational density trial matrix

## Quick guidance

Select operational table density using task accuracy, visible rows, completion time and batch action recognition.

## Decision matrix

Compare scanning and bulk selection separately. Hold table height, data, sort order and control hit regions constant. With a 480 CSS pixel body, 32 px rows fit fifteen records while 48 px rows fit ten. Compact density reduces scrolling. Expanded spacing makes adjacent selections easier to distinguish.

Require correct selection and recognition of the batch action first. Break ties with task time.

## Worked example

Ask operators to select three flagged dispatches. Illustrative results for ten trials per layout follow.

| Width | Compact errors / time | Expanded errors / time |
|---|---|---|
| 768 px | 2 / 16 s | 0 / 21 s |
| 1280 px | 1 / 14 s | 0 / 18 s |

Choose expanded rows for dispatch changes. Test compact scanning independently for read-only queues.

## Acceptance check

Record actual visible rows after wrapping, selected IDs, elapsed times and the batch label each operator reports. Verify the batch bar does not conceal selected records at either width.

## Reference

[IBM Carbon Design System data table usage](https://carbondesignsystem.com/components/data-table/usage/)
