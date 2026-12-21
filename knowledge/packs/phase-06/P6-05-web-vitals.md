# P6-05 · Measure loading, interaction and layout stability

**Suggested agent IDs** 09, 49, 42

**Deliverable** Performance budget and measurement report

## Quick guidance

Measure Largest Contentful Paint, Interaction to Next Paint and Cumulative Layout Shift separately. Label field data and controlled lab results. Track the 75th percentile by relevant device population when sufficient field measurements exist.

## How to apply it

Record release, route, device class, observation period and sample count. Use field data to prioritize a user problem and a repeatable lab trace to isolate its cause. Do not substitute a single lab run for a field distribution. Track actual scene readiness separately for canvas applications.

## Worked example

A map preview shifts the command row when its image arrives. Reserve the image dimensions and compare layout shifts. A slow end-turn handler still needs an interaction trace even after the visual jump disappears.

## Acceptance check

Report LCP and INP with time units and CLS as a score. Repeat the same scenario and list any missing field measurements as unavailable.

## References

- [web.dev • Web Vitals](https://web.dev/articles/vitals)

Original theFactory guidance prepared 2026-12-21. Verify the applicable platform and version. See the [pack guide](README.md).
