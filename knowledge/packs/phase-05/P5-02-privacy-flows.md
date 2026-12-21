# P5-02 · Map personal data from collection through deletion

**Suggested agent IDs** 56, 01, 08

**Deliverable** Data flow inventory and retention test

## Quick guidance

Use the NIST Privacy Framework to record why personal data is processed, who handles it, where it travels and how long it remains. Include derived text, search indexes, logs and backups. Evaluate the effects on individuals and assign an owner to each unresolved risk.

## How to apply it

1. Trace one synthetic record through import, extraction, model requests, support logs, caches and exports. Record purpose, fields, recipients, deployment boundaries, access and retention rules. Mark unknown destinations for review before enabling processing.
2. Remove unnecessary fields before transfer. Describe how correction, withdrawal or deletion propagates to derived copies. Separate immediate access removal from scheduled backup expiration. Verify both with the responsible operator.

## Worked example

A knowledge pack includes a customer email in a worked example. A private original stays under project permissions. An editor replaces the example with synthetic data and reviews the searchable text before any shared publication.

## Acceptance check

A synthetic identifier appears only at approved destinations. After withdrawal, user search cannot retrieve it. Record separately any retained backup, expiration date and restoration controls.

## References

- [NIST • Privacy Framework](https://www.nist.gov/privacy-framework)

Original theFactory guidance prepared 2026-12-21. Check the applicable edition and the [pack review rules](README.md) before use.
