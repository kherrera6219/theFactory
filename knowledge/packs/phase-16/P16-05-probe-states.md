# P16-05 · Prevent pods restarting during a database outage

**Suggested agent IDs** 48, 55, 11

**Deliverable** Probe state and expected transition matrix

## Quick guidance

Use startup probes to protect slow initialization, readiness to indicate traffic eligibility and liveness for failures a restart can resolve. Keep shared dependency outages from causing synchronized restarts. Match probe behavior to the deployment platform.

## How to apply it

1. Define the minimum local check for each state. Budget startup retries from measured initialization time. Determine which unavailable dependencies block every request and which support only optional features. Document any degraded mode explicitly.
2. In a Kubernetes test deployment, compare endpoint eligibility and restart count during cold start, dependency interruption and local deadlock. Keep probes inexpensive and free of state changes. Translate these intentions to the actual supervisor on non-Kubernetes targets.

## Worked example

The service takes time to load its catalog. Once loaded, it can answer basic queries despite a missing optional graph index. A required database interruption removes readiness. A healthy local process remains alive.

## Acceptance check

A slow healthy startup completes, an unavailable required dependency does not trigger repeated restarts and a simulated local hang follows the agreed liveness policy.

## Reference

[Kubernetes • Liveness, readiness and startup probes](https://kubernetes.io/docs/concepts/configuration/liveness-readiness-startup-probes/)

Original theFactory guidance prepared 2026-12-21. Check the actual platform and version before use. See the [pack guide](README.md).
