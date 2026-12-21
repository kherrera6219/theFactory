# P9-07 · Recover Fortran form and build flags

**Suggested agent IDs** 64, 61, 46

**Deliverable** Fortran compilation profile and module prerequisites

## Quick guidance

Inventory Fortran source form, significant line length, default kind flags and accepted extensions from original compiler records. File extensions offer clues but flags can override source form. Identify modules and include dependencies before proposing numerical translation.

## How to apply it

1. Record the compiler release, fixed or free form settings and relevant preprocessor symbols for each target. Inspect continuation columns and long lines without wrapping them. Keep generated include files distinct from source-controlled ones.
2. Compare flags affecting integer or real kinds across linked objects. Treat inconsistencies as interface questions. Check the correct compiler family manual and preserve uncertain defaults as unknown rather than silently selecting current GNU behavior.

## Worked example

Two targets share an older source file. One build extends the fixed-form line limit, the other uses defaults. A trailing argument can therefore require different interpretation. Preserve both build profiles.

## Acceptance check

The report distinguishes source variants, identifies a missing include and flags a conflicting kind policy. Numerical parity remains a separate execution test.

## Reference

[GNU Fortran • Dialect options](https://gcc.gnu.org/onlinedocs/gfortran/Fortran-Dialect-Options.html)

Original theFactory guidance prepared 2026-12-21. Verify the source toolchain version before applying these local recommendations. See the [pack guide](README.md).
