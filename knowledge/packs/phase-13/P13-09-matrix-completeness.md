# P13-09 · Require evidence for every supported CI configuration

**Suggested agent IDs** 10, 48, 60

**Deliverable** Expected versus executed configuration matrix

## Quick guidance

Enumerate mandatory operating system and runtime combinations before launching a CI matrix. Reconcile actual job outcomes against the declared support table. Experimental jobs, exclusions, cancellations and permitted failures need separate classifications.

## How to apply it

Expand include and exclude rules into explicit rows. Assign stable identities to each configuration. Record which failures can cancel siblings and which can be tolerated. Require matching source and test revisions across mandatory jobs.

## Worked example

The supported targets are Windows and Linux on two runtime versions. A matrix exclusion leaves three jobs, all passing. The missing Linux row remains unverified even when the overall workflow displays green.

## Acceptance check

Test all four rows, then simulate an exclusion, cancellation and tolerated experimental failure. The gate cannot claim coverage for a missing mandatory row.

## Reference

[GitHub Actions • Job matrices](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/run-job-variations)

Original theFactory guidance prepared 2026-12-21. Confirm the applicable tool version and approved project policy. See the [pack guide](README.md).
