# P15-02 · Verify a viewer cannot approve or publish an update

**Suggested agent IDs** 05, 08, 10

**Deliverable** Role, resource and action coverage table

## Quick guidance

Build an authorization matrix with actors, actions, resource relationships and expected outcomes. Deny unspecified combinations. Enforce each decision in the trusted service, including background and alternate entry points.

## How to apply it

1. Start from approved duties. Identify which permissions are read-only, state-changing or sensitive. Include a user with no role and one whose temporary assignment expired. List explicit exceptions separately with owner and expiry.
2. Use synthetic identities and owned fixtures to compare permitted and denied actions at the service boundary. Verify the resulting state, not only the response. Perform a second review when a role changes or a new command appears.

## Worked example

A viewer can inspect a draft. A reviewer can recommend it. Only a publisher with access to that project can activate it. A new bulk publication operation requires the same policy review as the individual action.

## Acceptance check

All permitted combinations succeed on the authorized fixture. All denied actions leave the active revision unchanged and generate only the approved audit metadata.

## Reference

[OWASP • Authorization](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html)

Original theFactory guidance prepared 2026-12-21. Verify the target platform, authorized policy and applicable version. See the [pack guide](README.md).
