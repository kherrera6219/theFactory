# P13-11 · Qualify native and emulated CPU targets separately

**Suggested agent IDs** 09, 48, 49

**Deliverable** Execution architecture evidence table

## Quick guidance

Distinguish the build host, target image platform and actual execution architecture. Record emulation and cross-compilation explicitly. Verify the selected image variant and native dependencies before treating a platform as qualified.

## How to apply it

For each supported target, identify the relevant image manifest, artifact digest and runner. Compare runtime architecture and native library availability. Use emulation for early compatibility checks when appropriate. Reserve timing and resource claims for controlled representative hardware.

## Worked example

An amd64 worker assembles an arm64 image and exercises it under emulation. Startup succeeds, but the recorded throughput cannot establish the production latency of an arm64 device. Request a native run of the same image variant.

## Acceptance check

Distinguish successful cross-build, emulated execution and native qualification. A correct platform label with an incompatible binary must fail the startup check.

## Reference

[Docker • Multi-platform builds](https://docs.docker.com/build/building/multi-platform/)

Original theFactory guidance prepared 2026-12-21. Confirm the applicable tool version and approved project policy. See the [pack guide](README.md).
