# P8-09 · Isolate parallel repairs and reconcile their changes

**Suggested agent IDs** 07, 12, 44, 41

**Deliverable** Worker ownership and integration log

## Two simultaneous workers changed a shared contract

Use separate Git worktrees or equivalent isolated candidate directories for independent repairs. Pin the same starting commit, assign file ownership and serialize integration. Linked worktrees share repository state and are not a security sandbox.

## How to apply it

1. Record the interface revision and allowed paths before dispatch. Give each worker its own branch or detached candidate, temporary outputs and test receipts. Never use a shared checkout for concurrent edits. Keep execution within the approved sandbox.
2. Compare actual diffs to claimed ownership. If a shared contract changed, revalidate downstream candidates against the new base. Integrate one change at a time in dependency order and run the joint tests before dropping checkpoints.

Parallel workers can avoid overwriting the same files by checking both planned ownership and the actual write set. Look for implicit writes to shared lockfiles, generated schemas and output folders even when the assigned source files differ.

## Worked example

A renderer fix and a simulation fix use separate directories. Both also change types.ts. Stop automatic integration, designate the contract owner and retest both consumers after one agreed type change.

If workers edited the same interface from different branches, preserve both candidates. Assign the contract to one owner, compare against the common base, reconcile signatures and rerun both consumers. A clean text merge can still break a caller.

## Acceptance check

Two disjoint edits survive integration. Two edits to one shared declaration trigger a conflict decision. An interrupted worker cannot modify the accepted workspace.

## Reference

[Git • git worktree](https://git-scm.com/docs/git-worktree)

Original theFactory guidance prepared 2026-12-21. The example and review criteria are local recommendations. See the [pack guide](README.md).
