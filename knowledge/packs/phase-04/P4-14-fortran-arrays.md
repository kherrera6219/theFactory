# P4-14 · Preserve Fortran array layout and numerical intent

**Suggested agent IDs** 64, 46

**Deliverable** Array layout and numerical equivalence plan

## Quick guidance

For Fortran modernization, identify source form, compiler flags, implicit typing, kinds, array bounds and column-major layout. Capture COMMON block declarations and external file formats separately. Derive comparison tolerances from the domain before changing numerical algorithms.

## How to apply it

1. Inventory fixed and free source forms, include files, implicit declarations and shared storage. Record actual lower bounds, dimensions, precision and binary record conventions. Confirm legacy extensions using the source compiler documentation.
2. Map each logical index to the target explicitly. Check scalar and array results before enabling parallel reductions. Compare integers and shapes exactly. For approximate finite results specify absolute and relative tolerances, plus separate rules for NaNs and infinities.

## Worked example

For an array of shape (2,3) with bounds starting at 1 and storage sequence 1 through 6, A(2,1) is 2 and A(1,2) is 3. A row-major interpretation of the same bytes exchanges the intended positions.

## Acceptance check

Check a nonsquare matrix, a nondefault lower bound, near-zero values and a large magnitude. A transposed result must fail even when its sum matches.

## References

- [Fortran-lang • Quickstart](https://fortran-lang.org/learn/quickstart/)
- [Fortran • Arrays and strings](https://fortran-lang.org/learn/quickstart/arrays_strings/)

Original theFactory guidance prepared 2026-12-20. Use the [pack review rules](README.md) before applying it.
