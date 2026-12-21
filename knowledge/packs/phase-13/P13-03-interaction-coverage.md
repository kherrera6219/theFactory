# P13-03 · Reduce a test matrix with pairwise coverage and targeted interactions

**Suggested agent IDs** 10, 40, 60

**Deliverable** Feasible interaction report and mandatory cases

## Quick guidance

Use combinatorial testing to cover interactions between factors under explicit constraints. Pairwise coverage includes every feasible pair of factor values. Higher-order rules need targeted combinations or higher interaction strength.

## How to apply it

List factors, representative values and forbidden combinations with reasons. Generate a covering array, then enumerate feasible pairs independently and compare them with the selected rows. Keep mandatory business scenarios even when the generator omits them.

## Worked example

For three binary factors A, B and C, rows 000, 011, 101 and 110 cover all pairs. They omit 111. If offline mode, an expired session and a pending upload matter together, add the all-three case with a specified outcome.

## Acceptance check

Verify every feasible pair occurs. Remove one row and confirm the checker detects a missing pair. Report the targeted three-way case separately and avoid claiming exhaustive coverage.

## Reference

[NIST • SP 800-142](https://csrc.nist.gov/pubs/sp/800/142/final)

Original theFactory guidance prepared 2026-12-21. Confirm the applicable tool version and approved project policy. See the [pack guide](README.md).
