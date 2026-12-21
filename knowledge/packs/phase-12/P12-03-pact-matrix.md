# P12-03 · Check deployed consumer and provider combinations

**Suggested agent IDs** 59, 10, 11

**Deliverable** Deployment compatibility matrix

## Quick guidance

Use a consumer-driven contract matrix keyed by exact application versions and destination environment. Verify the proposed provider against consumers still serving traffic. Include rollback pairs and explicitly mark missing verification results.

## How to apply it

List live and proposed versions, including older clients supported during transition. Associate each client contract with its actual provider verification. Distinguish a failed interaction from a missing result. Evaluate each intermediate deployment state and refresh the deployed-version records after rollout.

## Worked example

The newest dashboard tolerates a renamed response field but the deployed desktop client still requires its former name. A green latest-to-latest check leaves the desktop transition unverified. Support both fields or change rollout order.

## Acceptance check

A new provider that breaks the deployed client is held even if the newest client passes. An unknown combination stays unresolved. Confirm the rollback version can serve the newly deployed clients.

## Reference

[Pact • Can I Deploy](https://docs.pact.io/pact_broker/can_i_deploy)

Original theFactory guidance prepared 2026-12-21. Confirm the target technology and release before applying the example. See the [pack guide](README.md).
