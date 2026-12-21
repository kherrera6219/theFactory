# P4-13 · Compare a Python CLI with its Go replacement

**Suggested agent IDs** 14, 36, 46

**Deliverable** CLI parity matrix and first divergent fixture

## Quick guidance

For a Python-to-Go command-line port, run both programs against identical immutable fixtures in authorized isolated environments. Compare exit codes, stdout, stderr and output files separately. Pin locale, time zone, encoding and timeouts. Record every allowed difference before scoring.

## How to apply it

1. Build a fixture table for normal input, empty files, malformed records, Unicode paths and missing arguments. Capture the source revision and reference result. Use separate disposable output directories. Never execute an imported program on the host.
2. Use table-driven Go tests for local behavior and a separate comparison harness for both artifacts. Preserve raw outputs. Normalize only explicitly variable fields, such as temporary directory names. Treat timeouts and absent runtimes as distinct from application exit codes.

## Worked example

A synthetic Python converter returns exit 2 for a bad row, writes a diagnostic to stderr and produces no report. The Go candidate returns 0 and writes an empty file. Matching empty stdout alone would have concealed two regressions.

## Acceptance check

The harness flags the changed exit code and extra file independently. It reports missing baseline evidence as unverified. Preserve input digests before and after each run.

## References

- [Go • Testing](https://pkg.go.dev/testing)

Original theFactory guidance prepared 2026-12-20. Use the [pack review rules](README.md) before applying it.
