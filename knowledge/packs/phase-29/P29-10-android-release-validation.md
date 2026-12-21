# P29-10 · Qualify the Android release artifact on a clean device

**Suggested agent IDs** 58, 11, 10

**Deliverable** Android installed release identity and clean-install versus upgrade evidence

## Quick guidance

Qualify an Android release build through both clean installation and supported upgrade. Verify delivered package identity, production settings, startup and continuity of existing user data.

## Acceptance criteria library

A release tester obtains the signed candidate through its intended distribution path. Record application ID, version code, installed signing identity, device model, Android version and artifact provenance. For a bundle, test the delivered package set on the target device. Confirm release configuration and absence of debug-only entry points before exercising the app.

## Worked example

Install the candidate on a clean device and open a new draft. On a second supported device, install the previous distributed version and save draft 81 with two attachments. Upgrade in place without clearing data. Launch offline, inspect both attachments and reconnect to complete synchronization.

## Acceptance check

Repeat cold startup after stopping the process. Compare expected package identity, draft IDs, attachment contents, migration logs and sync counts. Reject a candidate requiring uninstall, losing data, duplicating sync or starting only when a development server is reachable.

## Reference

[Android release preparation](https://developer.android.com/studio/publish/preparing)
