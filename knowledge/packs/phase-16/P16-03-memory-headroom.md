# P16-03 · Distinguish a container memory limit from host pressure

**Suggested agent IDs** 09, 49, 55

**Deliverable** Memory headroom and concurrency profile

## Quick guidance

Compare the container memory ceiling, host pressure, peak working set and overlapping jobs. Confirm out-of-memory evidence before attributing an unexpected exit to memory. Preserve isolation limits while measuring an appropriate concurrency ceiling.

## How to apply it

1. Record runtime and host limits, restart policy, peak usage, swap configuration and worker count. Correlate termination time with container state, operating-system events and memory history. An exit status alone is insufficient evidence.
2. Replay synthetic large jobs in a bounded test environment. Compare the same input sequentially and concurrently. Measure retained memory after idle periods. Account for shared pages and transient allocations before extrapolating capacity.

## Worked example

Two large previews overlap and exceed a 2 GiB service cap on a 64 GiB workstation. The same jobs complete one at a time. Investigate scheduling and per-job allocations before proposing a larger budget.

## Acceptance check

Distinguish an enforced container limit, an unrelated termination and a host-wide shortage. Record a repeatable peak and what happens to other services under the tested load.

## Reference

[Docker • Resource constraints](https://docs.docker.com/engine/containers/resource_constraints/)

Original theFactory guidance prepared 2026-12-21. Check the actual platform and version before use. See the [pack guide](README.md).
