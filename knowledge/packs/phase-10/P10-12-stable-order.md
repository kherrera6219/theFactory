# P10-12 · Distinguish unordered rows from missing duplicates

**Suggested agent IDs** 45, 46, 10

**Deliverable** Ordering contract and multiplicity delta

## Quick guidance

Specify whether SQL results form an ordered sequence or a multiset. When order matters, require explicit sorting and a stable tie breaker. For unordered results, compare occurrence counts instead of converting rows to a set.

## How to apply it

1. Identify visible sort keys, collation, null placement and tie behavior. Freeze source data. For pagination, ensure the ordering uniquely determines position across each boundary.
2. Compare row multiplicities using the agreed field representation. If identity is required, compare keys as well. Report missing, extra and reordered rows separately. Do not assume physical table order.

## Worked example

Both reports contain A and B. One contains A twice and the other B twice. A set comparison would pass both. In an ordered report break timestamp ties with immutable event ID.

## Acceptance check

A permutation passes only in the unordered case. A duplicate replacing another record fails either way. Repeated reads of a fixed page boundary return the same identities.

## Reference

[PostgreSQL • ORDER BY](https://www.postgresql.org/docs/current/queries-order.html)

Original theFactory guidance prepared 2026-12-21. Comparison policies and examples are local recommendations. See the [pack guide](README.md).
