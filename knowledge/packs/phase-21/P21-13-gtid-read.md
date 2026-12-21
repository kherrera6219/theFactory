# P21-13 · Gate MySQL replica reads on an executed GTID

**Suggested agent IDs** 45, 55, 59

**Deliverable** Read-after-write routing contract

## Quick guidance

Use a committed MySQL GTID as a read-after-write barrier when the deployment supports it. A bounded WAIT_FOR_EXECUTED_GTID_SET result distinguishes replica readiness from timeout. Start the subsequent read on the confirmed replica under a fresh snapshot.

## How to apply it

Identify the transaction that generated the client result. Verify replication scope includes the relevant table. Use an explicit positive timeout within the request budget and keep the read bound to the same confirmed server. A GTID wait observes execution across channels.

## Implementation pattern

| Condition | Rule |
|---|---|
| Precondition | Exact transaction identity, correct replication scope and replica routing |
| Expected result | Return code zero permits a fresh read on that replica |
| Fallback | Return code one means timeout. Use an authorized primary read or report pending |
| Counterexample | An old transaction snapshot or a second replica can still show older data |

## Worked example

A customer changes a shipping label and refreshes immediately. The designated replica does not reach the GTID in time. Display a pending state rather than silently presenting the former label as current.

## Acceptance check

Rehearse success, timeout, a wait error and routing to a different replica. Verify that an unavailable primary cannot silently turn a stale result into a confirmed one.

## Reference

[MySQL 8.4 • GTID functions](https://dev.mysql.com/doc/refman/8.4/en/gtid-functions.html)

Original theFactory guidance prepared 2026-12-21. Confirm the deployed engine version and [pack review conditions](README.md) before applying it.
