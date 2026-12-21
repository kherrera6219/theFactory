# P16-08 · Distinguish a deployment regression from an upstream outage

**Suggested agent IDs** 55, 49, 60

**Deliverable** Evidence timeline and hypothesis register

## Quick guidance

Build an incident timeline from timestamped observations and competing hypotheses. Compare affected and unaffected cohorts. Record a falsifiable prediction before each diagnostic check. Preserve uncertainty when clocks, sample coverage or release markers disagree.

## How to apply it

1. Normalize event times to a shared zone while retaining originals and known clock offsets. Separate first user impact, first detection, first deployment change and first operator action. Capture missing observations as gaps.
2. For each plausible cause, name a distinguishing signal and a low-impact check. Compare equivalent populations and one changed condition at a time. Record contradictory evidence even when mitigation is already working.

## Worked example

A new worker version rolls out when export latency doubles. Unchanged workers sharing the same storage also slow down. Compare storage timing across both groups before labeling the release the sole cause.

## Acceptance check

The report distinguishes correlation from a verified mechanism. Each proposed cause has supporting and conflicting evidence, a next test or an explicit reason it remains unresolved.

## Reference

[Google SRE • Effective troubleshooting](https://sre.google/sre-book/effective-troubleshooting/)

Original theFactory guidance prepared 2026-12-21. Check the actual platform and version before use. See the [pack guide](README.md).
