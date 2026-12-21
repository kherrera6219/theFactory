# P5-13 · Classify release changes against the public API

**Suggested agent IDs** 07, 11

**Deliverable** Release classification and consumer evidence

## Quick guidance

Under Semantic Versioning 2.0.0, identify the declared public API and compare it to the previous release. For stable releases classify incompatible changes, compatible additions and compatible fixes separately. Select the highest required increment and keep published versions immutable.

## How to apply it

1. Inventory external behavior including command flags, schemas, exit codes, documented file formats and supported integration contracts. Review changes against representative existing consumers. For 0.y.z development versions, document the project stability policy explicitly.
2. For versions from 1.0.0 onward, incompatible changes require a major increment. Compatible features or public deprecations require a minor increment. Compatible fixes alone warrant a patch increment. Reset lower fields as appropriate. Review prerelease precedence separately.

## Worked example

From 2.4.0, a compatible correction yields 2.4.1. A new optional endpoint yields 2.5.0. Removing a documented required response field yields 3.0.0. If combined, the incompatible change governs.

## Acceptance check

Show the previous contract, the compatibility result and the proposed release number. If an already published artifact is wrong, issue a new version rather than replacing it silently.

## References

- [Semantic Versioning](https://semver.org/)

Original theFactory guidance prepared 2026-12-21. Check the applicable edition and the [pack review rules](README.md) before use.
