# P14-06 · Verify transported container images before offline startup

**Suggested agent IDs** 11, 48, 55

**Deliverable** Offline image and service readiness inventory

## Quick guidance

For a desktop release that depends on containers, inventory every approved image reference and platform. Docker image load restores images and tags from an archive. It does not supply database volumes, runtime configuration or an installed container engine.

## How to apply it

1. Preflight the engine, storage budget, CPU architecture and exact release references. Compare transport checksums against the approved release inventory before loading into a disposable test engine. Record which platform variants are present.
2. Compare the local image inventory and selected platform with each resolved service reference, including optional profiles selected for this installation. Test the documented offline startup with pulls disabled and outbound access denied. Keep persistent data recovery separate.

## Worked example

A service expects a versioned helper image but the transfer contains only an unrelated tag. An earlier test passed because its host retained the helper. Classify the archive as incomplete.

## Acceptance check

Every required service resolves locally on the target. A missing image or wrong platform is identified before startup. Loading images alone cannot count as a restore rehearsal.

## Reference

[Docker • Image load](https://docs.docker.com/reference/cli/docker/image/load/)

Original theFactory guidance prepared 2026-12-21. Match the reference to the installed target before relying on it. See the [pack guide](README.md).
