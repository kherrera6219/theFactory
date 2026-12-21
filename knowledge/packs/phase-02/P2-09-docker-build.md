# P2-09 · Build a reproducible runtime image

**Suggested agent IDs** 11, 48, 39

**Deliverable** Image input inventory and runtime check

## Quick guidance

For Docker packaging, record the target platform, pin approved inputs, minimize build context and separate builder tools from runtime artifacts. Verify a clean build and exercise the final runtime image through the approved sandbox. A warm cache can hide missing inputs.

## How to apply it

1. Identify the delivery target and supported architectures. Resolve base image digests from an approved inventory and schedule updates. Exclude credentials, local dependencies, editor caches and unrelated repositories from the build context.
2. Copy lockfiles before frequently changing application files where appropriate. Keep build tools in a separate stage. Carry required runtime libraries, assets and permissions into the final stage. Use the approved secret mechanism for private build inputs.
3. Compare cached and clean builds in an authorized environment. Verify startup as the intended user, health behavior and access to expected read-only paths. Preserve theFactory sandbox controls and route generated-code execution through the existing sandbox executor.

## Worked example

A build succeeds in the builder stage because a tool is installed globally. The runtime fails because the application needs a library that was never copied. Add the declared runtime dependency and retest the final stage.

## Acceptance check

A clean final image starts under the target policy and includes required assets without the builder toolchain or local secrets. Record image digest and platform.

## References

- [Docker • Build best practices](https://docs.docker.com/build/building/best-practices/)

Original theFactory guidance reviewed 2026-12-20. Check the target version before applying these recommendations. See the [pack index](README.md).
