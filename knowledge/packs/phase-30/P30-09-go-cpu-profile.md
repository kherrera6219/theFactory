# P30-09 · Validate a Go CPU profile against an end-to-end benchmark

**Suggested agent IDs** 36, 49, 10

**Deliverable** Annotated Go call path and throughput comparison

## Quick guidance

Separate expensive callers from CPU-intensive leaves in a Go profile. Validate the proposed improvement with an unprofiled workload and an independent correctness check.

## Implementation pattern

Use CPU sampling when a reproducible workload keeps processors busy. Save the executable, build settings, Go version and input seed for each profile. Compare flat samples attributed directly to a function with cumulative samples that include its callees. A frequently sampled dispatcher can point to expensive descendants even when its own instructions cost little.

## Worked example

On a four-core Linux host with GOMAXPROCS set to four, profile a minute of processing 100,000 synthetic invoices in a loop. Inspect the call graph in pprof. If repeated date parsing dominates cumulative time under invoice formatting, parse the shared report date once per report. Keep per-invoice dates distinct.

## Acceptance check

Run five alternating pairs of unprofiled builds on the same fixture. Record correct invoices per second, elapsed times and output differences. Reject faster results if any timezone boundary case changes or if the gain disappears without profiling.

## Reference

[Go • Profiling with pprof](https://go.dev/blog/pprof)
