# P18-02 · Confirm who owns the live service after handover

**Suggested agent IDs** 55, 02, 11

**Deliverable** Responsibility matrix and acceptance receipt

## Quick guidance

Require explicit acceptance of operational ownership. Name the receiving team, maintenance responsibilities, support coverage, escalation route and effective handover time. Keep unresolved responsibilities visible until the receiving party acknowledges them.

## How to apply it

Build a responsibility matrix for ordinary requests, failed updates, service degradation and recovery decisions. Identify primary and backup authorities by role. Confirm access using authorized test accounts. Record which duties remain with development and the conditions for returning a case.

## Worked example

Operations can inspect a failed preview but cannot authorize a software correction. A simulated case moves from operations to the owning engineering team with a sanitized record and a named person responsible for customer updates.

## Acceptance check

The receiving team routes a routine request and a simulated engineering escalation without relying on the original author. Missing access or an unowned critical duty keeps transfer incomplete.

## Reference

[Google SRE • Production service practices](https://sre.google/sre-book/service-best-practices/)

Original theFactory guidance prepared 2026-12-21. Confirm local operating requirements and the [pack guide](README.md) before use.
