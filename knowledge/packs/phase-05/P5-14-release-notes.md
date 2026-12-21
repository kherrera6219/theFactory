# P5-14 · Write a changelog operators can act on

**Suggested agent IDs** 07, 51

**Deliverable** Changelog entry and upgrade checklist

## Quick guidance

Use Keep a Changelog to summarize meaningful changes by version and date. Group added, changed, deprecated, removed, fixed and security items as applicable. Identify affected users, required actions, compatibility and migration guidance. Keep unreleased work distinct from shipped behavior.

## How to apply it

1. Review the actual diff, release manifest, linked decisions and test receipts. Translate implementation work into a concrete user effect. Exclude internal churn unless it changes installation, operation or compatibility. Separate announced deprecations from removals.
2. For an operator action, specify the prior behavior, replacement, transition window and verification step. Link tested migration and rollback instructions. Confirm the published version, date and comparison link. Keep sensitive incident details in the appropriate restricted record.

## Worked example

An illustrative release accepts a replacement configuration key and still honors the old one. Document the old key as deprecated, show the replacement and explain how to verify the effective setting. Do not announce removal until it occurs.

## Acceptance check

Each shipped claim has evidence in the release. A reviewer can identify affected installations and required actions. An unshipped change remains under Unreleased.

## References

- [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)

Original theFactory guidance prepared 2026-12-21. Check the applicable edition and the [pack review rules](README.md) before use.
