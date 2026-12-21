# P7-10 · Verify Julia dispatch and array axes in a pinned environment

**Suggested agent IDs** 34

**Deliverable** Dispatch matrix and reproducible benchmark notes

## Quick guidance

Pin Julia, Project.toml and the resolved environment. Review multiple dispatch for supported argument types and ambiguous methods. Use array axes or eachindex for generic arrays. Distinguish compilation time from steady-state execution when measuring a numerical kernel.

## How to apply it

Confirm common input combinations resolve to the intended method. Isolate hot code in functions and inspect inference where measured performance warrants it. Avoid containers with unnecessarily abstract element types. Validate matching axes when corresponding indices carry meaning.

## Worked example

A generic transform assumes every array starts at index 1. A supported custom array uses a different origin. Iterate over valid indices or reject unsupported axes explicitly. Test integer and floating inputs independently.

## Acceptance check

Check different shapes, views and a supported alternative index origin. Compare results and output type. Report first-call latency separately from warmed repeated measurements.

## References

- [Julia • Manual](https://docs.julialang.org/en/v1/)
- [Focused reference](https://docs.julialang.org/en/v1/manual/performance-tips/)

Original theFactory guidance prepared 2026-12-21. Verify the applicable platform and version. See the [pack guide](README.md).
