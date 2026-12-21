# P28-17 · Choose a tactical AI search budget for a visible board

**Suggested agent IDs** 57, 49, 10

**Deliverable** AI decision matrix and expansion log

## Quick guidance

Compare greedy tactical choices and bounded minimax on a visible deterministic board. Set a reproducible node budget and explicit tie order before timing either strategy.

## Decision matrix

Use a two-player zero-sum fixture with complete information and alternating turns. Compare immediate evaluation against a two-ply search with the same legal move generator and scoring rules. Greedy evaluation costs fewer expansions. Minimax considers the opponent’s strongest reply. Define terminal losses before material bonuses, a fixed move order and a fallback to the last fully evaluated depth.

## Worked example

A guard may capture a courier for three points or hold a beacon for one. Capturing opens a guaranteed enemy win worth negative 100 on the next move. Holding yields a worst reply of zero. Set the trial cap at 64 expanded positions. Choose minimax if it completes the second ply inside budget and holds the beacon.

## Acceptance check

Record the chosen move, worst reply, expanded nodes and elapsed time. Repeat equal-score choices with the declared tie breaker. Report an incomplete search separately.

## Reference

[UC Berkeley CS188 Minimax](https://inst.eecs.berkeley.edu/~cs188/textbook/games/minimax.html)
