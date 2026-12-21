# P17-06 · Budget wall time across planning, generation and QC

**Suggested agent IDs** 02, 03, 04, 49

**Deliverable** Deadline allocation and overrun record

## Quick guidance

Use a monotonic clock for elapsed time inside a running process. Set an overall deadline and reserve a final validation window. Recompute remaining time before each dispatch and retry. Do not reset the budget on resume.

## How to apply it

Persist start time, consumed duration and pause policy. Do not serialize a raw monotonic reading as a portable timestamp. On restart reconstruct remaining allowance conservatively. Include queueing, retries and integration. Report a missed target independently from a failed quality gate.

## Worked example

For a 30-minute target with five minutes protected for QC, minute 23 leaves two minutes of optional generation. Defer an optional refinement whose estimate is four minutes. Escalate if the remaining task is mandatory.

## Acceptance check

Test overlapping work, a wall-clock correction and a restart. Required checks stay mandatory even after the target time expires.

## Reference

[Python • monotonic clocks](https://docs.python.org/3/library/time.html)

Original theFactory guidance prepared 2026-12-21. The fixture and decision criteria are local recommendations. See the [pack guide](README.md).
