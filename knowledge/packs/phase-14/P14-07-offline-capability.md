# P14-07 · Distinguish local readiness from internet connectivity

**Suggested agent IDs** 48, 54, 10

**Deliverable** Connectivity and feature availability matrix

## Quick guidance

Treat Electron online status as a connectivity hint. Track local service health and permitted remote dependencies independently. A connected adapter does not prove endpoint availability. Explicit offline policy must suppress outbound probes as well as background work.

## How to apply it

1. Inventory which features require local IPC, loopback services, a private provider or an external endpoint. Define expected startup and recovery behavior for each. Apply policy before issuing any request. Never probe an unrelated internet host as a health signal.
2. Exercise disconnected, local-only, unavailable endpoint and recovered states with synthetic fixtures. Keep permitted local functions usable and show the reason for each unavailable operation. Bound reconnect attempts and avoid replaying queued writes without confirmation of their state.

## Worked example

A user can browse bundled documentation while a model endpoint is unavailable. Display local readiness and the provider blocker separately. Do not display a full outage or silently switch providers.

## Acceptance check

Block outbound connectivity at launch and during use. Verify permitted local work continues, disabled actions explain their prerequisites and no unauthorized request occurs.

## Reference

[Electron • Network status](https://www.electronjs.org/docs/latest/api/net)

Original theFactory guidance prepared 2026-12-21. Match the reference to the installed target before relying on it. See the [pack guide](README.md).
