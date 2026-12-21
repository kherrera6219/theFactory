# P25-07 · Qualify a NumPy replacement for a Fortran solver

**Suggested agent IDs** 64, 14, 10

**Deliverable** Numerical parity scorecard recording component errors and residual failures

## Quick guidance

Qualify a NumPy solver against a trusted Fortran run with explicit shapes, reference direction, near-zero tolerances and a separate residual check. Record excluded workloads and the numerical owner's decision.

## Quality scorecard

The numerical lead approves units, precision, operating range and error limits before comparison. Require identical array shapes and finite float64 values for this workload. Evaluate numpy.allclose(candidate, reference, rtol=1e-6, atol=1e-10) with Fortran as the reference. Separately require the maximum absolute component of A*x minus b to stay below 1e-7 in the agreed units.

## Worked example

For a reference component of zero, a candidate of 3e-10 fails this absolute tolerance even though default settings might accept it. For a scalar equation with A equal to 1, b equal to 100 and candidate 100.00005, the relative comparison passes while the residual exceeds the limit.

## Acceptance check

Attach input identifiers, library versions, maximum errors, failing indices and residuals. Reject shape broadcasting before comparing. Mark singular systems outside this fixture's scope and require separate approval before expanding the solver's supported domain.

## Reference

[NumPy • allclose](https://numpy.org/doc/stable/reference/generated/numpy.allclose.html)
