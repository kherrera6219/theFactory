# P7-09 · Check MATLAB shape and precision before arithmetic

**Suggested agent IDs** 32

**Deliverable** Shape assertions and toolbox inventory

## Quick guidance

Record MATLAB release, required toolboxes, numeric classes and expected dimensions. Check orientations before element-wise arithmetic. Distinguish matrix multiplication from element-wise multiplication and deliberate implicit expansion. Verify one-based indexing and column-major linear access.

## How to apply it

Write expected sizes at module boundaries. Use size checks before reshaping. Normalize a vector orientation only when the original axes carry no distinct meaning. Define tolerances from the application and state whether a transpose should conjugate complex data.

## Worked example

On a release supporting implicit expansion, a 3-by-1 column plus a 1-by-3 row yields a 3-by-3 result. A paired sum needs equal orientations. A scalar total can hide the extra dimension.

## Acceptance check

Exercise row, column, singleton and nonsquare inputs. Compare output size before values. Record unavailable toolboxes or an alternative runtime as separate qualification evidence.

## References

- [MathWorks • MATLAB](https://www.mathworks.com/help/matlab/)
- [Focused reference](https://www.mathworks.com/help/matlab/matlab_prog/compatible-array-sizes-for-basic-operations.html)

Original theFactory guidance prepared 2026-12-21. Verify the applicable platform and version. See the [pack guide](README.md).
