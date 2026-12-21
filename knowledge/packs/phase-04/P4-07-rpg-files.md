# P4-07 · Preserve IBM i RPG keyed record behavior

**Suggested agent IDs** 67, 47

**Deliverable** Record access and indicator decision table

## Quick guidance

For IBM i ILE RPG, capture source form, external file descriptions, key order, indicators, decimal fields and commitment control. Map CHAIN and sequential reads to explicit outcomes. Preserve not-found, error and locking behavior independently.

## How to apply it

1. Collect externally described formats, logical file selection rules, library list, overrides and actual runtime file bindings. Record key lengths, padding, code page and collation. Inspect fixed-form indicators and free-form conditions together.
2. Trace found and not-found branches, file status, record buffer reuse, lock intent and transaction boundaries. Derive behavior from the actual operation, extenders and file configuration. Do not assume a SQL query has the same ordering or lock lifetime.

## Worked example

An account lookup succeeds for 0007, then misses for 0008. The replacement must follow the intended missing-key branch without returning the previous customer. If the source itself leaks stale data, log that as a proposed correction for approval.

## Acceptance check

Compare a hit followed by a miss, duplicate alternate keys, end of file and a simulated locked record. Document any difference in retry or commit behavior.

## References

- [IBM i • ILE RPG reference](https://www.ibm.com/docs/it/ssw_ibm_i_76/pdf/sc092508.pdf)
- [IBM • ILE RPG programmer guide](https://www.ibm.com/docs/en/ssw_ibm_i_76/pdf/sc092507.pdf)

IBM references located through search excerpts only. Confirm the full manuals against the installed release before approving dialect-specific guidance. Original theFactory guidance prepared 2026-12-20. Use the [pack review rules](README.md) before applying it.
