# P28-05 · Resolve corner ties in tactical line of sight

**Suggested agent IDs** 57, 42, 10

**Deliverable** Corner visibility fixture and ray trace

## Quick guidance

Define corner contact for line of sight independently from movement. Compare reverse rays and require the aim preview and attack resolver to use identical blockers.

## Acceptance criteria library

A targeting tester selects two identical observers on a square board with no elevation or range modifiers. Record the cells touched by a center-to-center ray and the candidate blockers at each exact corner crossing. Under this fixture a corner is opaque when either adjacent side cell contains an opaque wall. Both directions must use the same rule.

## Worked example

Aim from (0,0) to (2,2). Place a thin wall in (1,0) beside the first corner. The forecast must show blocked and the resolver must reject a confirmed shot without spending ammunition. Remove the wall and repeat. A center-only rasterizer that visits only diagonal cells incorrectly permits the first shot.

## Acceptance check

Reverse the endpoints for both cases. Compare ordered crossing groups, blocker coordinates and ammunition receipts. Check horizontal and vertical control rays. Preserve a screenshot and simulation trace for the first disagreement.

## Reference

[Red Blob Games Line drawing on a grid](https://www.redblobgames.com/grids/line-drawing/)
