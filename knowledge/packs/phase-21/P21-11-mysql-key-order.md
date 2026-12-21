# P21-11 · Order MySQL composite index columns for mixed queries

**Suggested agent IDs** 45, 49

**Deliverable** Composite index workload matrix

## Quick guidance

For MySQL composite indexes, compare the access paths supported by the leading columns. Match equality filters, range bounds and ordering to actual queries. A useful account-first index may still leave a date-only report expensive.

## How to apply it

Collect query frequencies, data skew, date ranges and write volume. Test common and unusually large accounts. Check the selected key and rows examined in the deployed MySQL version. Treat optimizer-specific alternatives as observed behavior.

## Decision matrix

| Option | Best fit | Tradeoff |
|---|---|---|
| Account then date | Account equality plus date interval | Good leading account restriction |
| Date then account | Narrow interval across all accounts | Later columns may only refine matches |
| Separate indexes | Both patterns are frequent | Additional write and storage cost |

## Worked example

A support page requests one customer’s last week. A finance job requests all customers yesterday. Benchmark both paths independently before deciding whether maintaining a second index is worthwhile.

## Acceptance check

Compare rows examined, latency and insert throughput with identical outputs. Record the chosen workload weights. A fast point lookup cannot qualify the periodic report.

## Reference

[MySQL 8.4 • Multiple-column indexes](https://dev.mysql.com/doc/refman/8.4/en/multiple-column-indexes.html)

Original theFactory guidance prepared 2026-12-21. Confirm the deployed engine version and [pack review conditions](README.md) before applying it.
