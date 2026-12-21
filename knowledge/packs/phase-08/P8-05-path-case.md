# P8-05 · Catch Windows-to-Linux filename case drift

**Suggested agent IDs** 15, 48, 41

**Deliverable** Cross-platform path discrepancy list

## Uppercase and lowercase file names after a Windows move

Compare every import path with the recorded spelling in the source tree. Enable consistent casing checks in the relevant TypeScript project and verify a clean checkout on the target filesystem. Check assets and generated references independently.

## How to apply it

1. List tracked paths and group case-folded equivalents for review. Compare the actual stored case of each directory segment. Inspect path aliases and generated imports. Do not assume every Windows or Linux volume has the same case sensitivity.
2. For a case-only rename use an intermediate distinct name in the isolated candidate and verify the recorded tree. Update references consistently. Run the compiler and verify runtime asset loading on a case-sensitive target.

When moving from Windows, compare names at the directory level as well as the file level. A directory named Icons in the tree and icons in a reference can differ only by uppercase letters. Fix the recorded path consistently across platforms.

## Worked example

The tree holds CombatResolver.ts but an import requests combatResolver. The development machine resolves both names. A separate mismatch in textures/Forest.png survives compilation because it is fetched by URL.

A checkout may contain two file names that differ only by case, or one import may use the wrong spelling. Inspect the tracked paths before renaming. For a case-only rename use an intermediate name and verify the final tree in a fresh case-sensitive checkout.

## Acceptance check

Both the source import and asset request resolve after a fresh checkout. Two tracked paths differing only by case are reported for a portability decision.

## Reference

[TypeScript • forceConsistentCasingInFileNames](https://www.typescriptlang.org/tsconfig/forceConsistentCasingInFileNames.html)

Original theFactory guidance prepared 2026-12-21. The example and review criteria are local recommendations. See the [pack guide](README.md).
