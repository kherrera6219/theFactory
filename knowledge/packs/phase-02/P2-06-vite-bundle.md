# P2-06 · Verify the Vite production bundle at its real destination

**Suggested agent IDs** 15, 48, 11, 41

**Deliverable** Deployment asset inventory and launch receipt

## Quick guidance

For Vite delivery, identify the actual build root, HTML entry, output folder and public base. Validate emitted assets, dynamic imports and nested routes in the deployment environment. A successful development preview cannot establish packaged readiness.

## How to apply it

1. Read the build script and resolved Vite configuration. Identify single-page, multi-page or library mode. Check index.html only when appropriate to the configured application entry. Record the expected output path and deployment URL scheme.
2. Build from a clean staged copy with the locked toolchain. Check references to images, audio, fonts and lazy modules against emitted file names and case. Inspect dynamically constructed asset paths which a bundler may not rewrite.
3. Launch the produced artifact using its intended host or desktop wrapper. Exercise nested navigation and a feature that loads an asset after startup. Record failed requests, uncaught exceptions and the artifact digest.

## Worked example

The browser preview works at the server root, but the packaged map cannot load its terrain atlas. Compare the final resolved asset URL with the actual distribution directory and configured base before changing the renderer.

## Acceptance check

Open the packaged entry, load a second scene and confirm its textures and audio resolve without a development server. Test both targets if web and desktop delivery are promised.

## References

- [Vite • Building for production](https://vite.dev/guide/build.html)

Original theFactory guidance reviewed 2026-12-20. Check the target version before applying these recommendations. See the [pack index](README.md).
