# P8-06 · Prevent stale emitted files from passing a failed build

**Suggested agent IDs** 15, 41, 11

**Deliverable** Revision-to-output verification receipt

## Quick guidance

Use noEmitOnError when the compiler must withhold output on errors. Previously emitted JavaScript can still exist. Isolate candidate output by revision, check compiler exit status and ensure the tested files were produced by that successful build.

## How to apply it

1. Trace who generates each output. A bundler may transpile independently of the type checker. Record both command results and the effective project settings. Start with an empty, disposable output location and retain the last accepted artifact elsewhere.
2. Block promotion on required typecheck failure even when a preview opens. Compare the current revision, staging path, build receipt and tested artifact digest. Never infer freshness from a timestamp or a reused directory alone.

**Yesterday’s files are still in dist.** If the build failed, QA should compare the bundle it actually ran with the expected build receipt. A browser may also show an old cached bundle even after staging is clean.

## Worked example

Revision A emits a playable game. Revision B contains an invalid call and produces no new JavaScript. Launching the old file proves only that A works. Preserve A for rollback and leave B unverified.

## Acceptance check

A deliberately failing candidate cannot inherit a previous success. After repair, a fresh build and smoke test must name the same artifact digest.

## Reference

[TypeScript • noEmitOnError](https://www.typescriptlang.org/tsconfig/noEmitOnError.html)

Original theFactory guidance prepared 2026-12-21. The example and review criteria are local recommendations. See the [pack guide](README.md).
