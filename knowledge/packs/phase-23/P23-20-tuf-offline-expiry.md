# P23-20 · Handle expired trust metadata during offline upgrades

**Suggested agent IDs** 48, 11, 05

**Deliverable** Offline TUF expiry diagnosis and recovery rehearsal

## Quick guidance

Diagnose expired TUF update metadata in disconnected environments while preserving the installed application and requesting a fresh bundle.

## Troubleshooting tree

The updater reports expired metadata during offline import. Record the maintained TUF client release, adopted specification revision, provisioned trust root and approved repository source. Compare the fixed update start time with an authorized time reference. If the device clock is unreliable, stop and involve the platform owner. If time is reliable, identify the expired metadata role from client diagnostics.

## Worked example

A disconnected workstation runs release 7. The test client follows specification 1.0.37. At the fixture start time a valid repository snapshot and accompanying metadata allow verified release 8 to reach staging. In a separate clean run, supply a synthetic repository with expired timestamp metadata. The client must halt before installation.

## Acceptance check

Confirm release 7 remains operational after failure. Record metadata role, expiry, start time and decision. Request refreshed repository metadata from the publisher and repeat normal verification. Keep expiration checks active throughout the exercise.

## Reference

[The Update Framework Specification 1.0.37](https://theupdateframework.github.io/specification/latest/)
