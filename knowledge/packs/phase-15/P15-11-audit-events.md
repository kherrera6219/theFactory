# P15-11 · Record permission decisions without copying private data

**Suggested agent IDs** 08, 05, 56

**Deliverable** Authorization audit event contract

## Quick guidance

Record the actor reference, action, authorized scope, outcome, time and safe reason category for significant access decisions. Preserve enough evidence to reconstruct events while excluding credentials, session contents and private document bodies.

## How to apply it

1. Define required event fields and acceptable identifiers. Use an approved schema with bounded values. Distinguish when the action occurred from when the record arrived. Keep internal evidence separate from information returned to the requesting user.
2. Review access to the audit destination, retention, delivery failure handling and tamper evidence. Test whether retries create duplicate events or mask prior denials. Apply the configured response when a required audit write is unavailable.

## Worked example

A user requests approval outside their assigned role. The restricted audit record retains the decision and correlation reference. The user-facing response omits private object details and the audit event contains no submitted file text.

## Acceptance check

An independent reviewer can reconstruct the decision from approved metadata. The event contains no raw credential or private payload. A failed audit write has a visible, policy-defined outcome.

## Reference

[OWASP • Logging](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html)

Original theFactory guidance prepared 2026-12-21. Verify the target platform, authorized policy and applicable version. See the [pack guide](README.md).
