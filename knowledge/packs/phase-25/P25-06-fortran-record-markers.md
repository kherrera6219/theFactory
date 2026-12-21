# P25-06 · Read sequential Fortran binary files in Python

**Suggested agent IDs** 64, 14, 47

**Deliverable** Python record framing worksheet with byte offsets and corruption fixtures

## Quick guidance

Reconstruct GNU Fortran sequential unformatted records in Python using the producer's marker width, byte order and continuation convention. Reject broken framing before unpacking any values.

## Migration mapping

Obtain a known file and its compiler options. Confirm marker size and endianness independently of the numerical payload. Read a signed leading marker, bound its absolute length against the file and configured limits, then read that many bytes and a matching trailing magnitude. A negative leading marker signals another subrecord. A negative trailing marker indicates a preceding subrecord.

## Worked example

A little-endian fixture uses four-byte markers. The bytes 04 00 00 00, 2A 00 00 00, 04 00 00 00 describe one four-byte payload decoded as integer 42. Replacing the trailing 04 with 08 must report a framing error at byte offset eight.

## Acceptance check

Compare record counts, offsets and decoded values against a native reader. Include a split record with consistent signs, an incomplete final marker and clean end of file. Never publish partial rows from a damaged logical record.

## Reference

[GNU Fortran • Unformatted sequential records](https://gcc.gnu.org/onlinedocs/gfortran/File-format-of-unformatted-sequential-files.html)
