# P17-01 · Schedule independent slices without a wave barrier

**Suggested agent IDs** 02, 12, 18, 24, 30, 44

**Deliverable** Ready queue and dependency timeline

## Quick guidance

Distinguish graph readiness from validated completion. Release a consumer only when its required producers have passed their contract checks. Combine topological order with ownership and capacity constraints.

## How to apply it

Build a predecessor map with explicit external inputs. Reject unknown producers and cycles before dispatch. In a coordinator using TopologicalSorter, keep ready nodes that lack capacity in a pending set. Mark a node done only at the agreed integration boundary. Track failed branches separately so waiting consumers get a named blocker.

## Worked example

Types feed UI and audio. A renderer requires UI only. Once UI passes, renderer work can start while audio continues if the files do not overlap. Final integration still waits for audio.

## Acceptance check

Run a slow audio fixture, a failed UI branch and a cycle. The renderer starts early only in the first case. No dependent job waits indefinitely.

## Reference

[Python • graphlib](https://docs.python.org/3/library/graphlib.html)

Original theFactory guidance prepared 2026-12-21. The fixture and decision criteria are local recommendations. See the [pack guide](README.md).
