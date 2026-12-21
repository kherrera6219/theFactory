# P25-05 · Stabilize a Fortran kernel behind a C interface

**Suggested agent IDs** 64, 20, 46

**Deliverable** Fortran wrapper and C prototype contract with native comparison fixtures

## Quick guidance

Expose a Fortran numerical kernel to C with BIND(C), interoperable scalar kinds and explicit copy versus mutation behavior. Verify the wrapper with native results and guarded buffers.

## Implementation pattern

Use a thin wrapper when a proven Fortran kernel must serve a C caller. Pin compiler versions, integer widths and the ownership of each argument. Declare the exported wrapper with BIND(C) and ISO_C_BINDING kinds. Pass scalar lengths by VALUE when the C prototype expects an integer. Keep writable arrays in caller-owned contiguous storage and specify their bounds.

## Worked example

Expose void twice(int n, double *x) through integer(c_int), value for n and real(c_double), intent(inout) for x(*). The caller validates n against capacity before entering Fortran. With n equal to two and storage [3, -2, 99], the first two entries become [6, -4] and the guard remains 99.

## Acceptance check

Compare native and C-driven runs for zero length, one element and a full buffer. Reject an interface that omits VALUE while declaring n by value in C. Record symbol name, prototype, compiler flags and observed mutations.

## Reference

[GNU Fortran • Interoperability with C](https://gcc.gnu.org/onlinedocs/gfortran/Interoperability-with-C.html)
