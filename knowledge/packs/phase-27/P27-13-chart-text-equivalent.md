# P27-13 · Give a complex chart an equivalent textual reading

**Suggested agent IDs** 42, 52, 51

**Deliverable** Filtered chart text and table template

## Quick guidance

Provide a short chart summary, long description and accessible table that preserve missing periods, units and filter context.

## Engineering template

The analytics editor records chart identity, current filters, period, units, short alternative, long description, table headers and missing-value convention. Update all representations from the same filtered dataset. Recheck when aggregation, filters or the gap policy changes. Place the detailed description and table near the chart with a clear path to each.

## Worked example

Short alternative for an East depot chart reads "East shipments peaked in April. Monthly figures follow." The longer reading reports an increase from 40 pallets in January to 55 in February, unavailable March data and 70 pallets in April. There is no evidence of uninterrupted growth.

| Month | East shipments in pallets |
|---|---|
| January | 40 |
| February | 55 |
| March | Unavailable |
| April | 70 |

## Acceptance check

Compare visual and screen reader answers for the peak, trend, missing month and units. Switch depots and repeat. Fail if March becomes zero or the old depot remains in any representation.

## Reference

[W3C WAI Complex Images](https://www.w3.org/WAI/tutorials/images/complex/)
