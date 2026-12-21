# P25-18 · Move a desktop background export to Android scheduled work

**Suggested agent IDs** 58, 29, 55

**Deliverable** Android export state transitions and duplicate-publication interruption test

## Quick guidance

Move a desktop export to Android WorkManager when it must survive process loss. Persist input identity, constrain scheduling and prevent duplicate files after interrupted publication.

## Implementation pattern

Choose in-process execution for a disposable preview. For a deferrable export the user expects to finish later, save an immutable input revision and destination authorization before scheduling persistent work. Derive a unique work name from the logical export ID. Keep progress in durable storage and verify existing output before retrying. Unique scheduling alone cannot prevent duplicate external effects.

## Worked example

A technician requests a report for inspection 73, revision four. Queue one job requiring connectivity for upload. Stage the completed file locally and use the export ID as the server's idempotency key. If the process dies after upload but before local confirmation, reconcile that ID on the next attempt.

## Acceptance check

Tap Export twice, disconnect, restore connectivity and interrupt after publication. Require one remote file with the correct revision and one completed local record. Report expired destination access as a recoverable user action.

## Reference

[Android Developers • Task scheduling](https://developer.android.com/develop/background-work/background-tasks/persistent)
