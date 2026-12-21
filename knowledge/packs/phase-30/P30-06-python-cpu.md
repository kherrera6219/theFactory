# P30-06 · Identify Python CPU hotspots with deterministic profiling

**Suggested agent IDs** 14, 49

**Deliverable** Python hotspot attribution report

## Quick guidance

Compare Python profiler self time with cumulative call time before assigning an optimization. Verify the proposed change without profiling under the same workload. A high cumulative caller may simply coordinate costly children.

## Troubleshooting tree

If cumulative time dominates, follow the callers and callees to the expensive branch. If internal time dominates, inspect the routine’s own computation. Compare call counts to identify repeated work. If elapsed time is high while process CPU is low, ask the integration owner to investigate waiting before rewriting compute logic.

## Worked example

On a two-vCPU Linux runner with 4 GiB RAM and a pinned Python release, process 20,000 synthetic rows. A reporting function takes eight cumulative seconds but spends most of that time in a conversion function invoked repeatedly. Test converting each field once.

## Acceptance check

Record the profile and compare five uninstrumented runs per version. Check row order, exact amounts and rejection counts. Stop when the speed difference is within observed variability or the candidate changes any required result.

## Reference

[Python • Profiling](https://docs.python.org/3/library/profile.html)
