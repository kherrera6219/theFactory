# Phase 29 · Mobile application development

Draft for review. Examples use synthetic data and illustrative thresholds. Confirm versions, policies and operating constraints for the target deployment.

[Source register](../../../docs/knowledge/v3-sources/phase-29.csv) · [Manifest](manifest.json) · [Retrieval questions](acceptance.json)

## Review exercise

Open a draft from a deep link, interrupt it, restore it and introduce an offline edit on a second device. Apply the platform-specific entries and reconcile both versions before testing a release. Record device, OS, app build and outcome.

## Decisions

- [P29-01 · Define Android Back behavior after sign-out](P29-01-android-signout-back.md)
- [P29-02 · Unify Flutter deep links and in-app navigation](P29-02-flutter-link-routing.md)
- [P29-03 · Resolve small or overlapping Android touch targets](P29-03-android-touch-regions.md)
- [P29-04 · Handle Android permission refusal and revocation](P29-04-android-permission-recovery.md)
- [P29-05 · Recover iOS audio after a call interrupts playback](P29-05-ios-interruption-intent.md)
- [P29-06 · Restore Android state after process recreation](P29-06-android-draft-restore.md)
- [P29-07 · Resolve competing offline edits after reconnecting](P29-07-offline-edit-conflicts.md)
- [P29-08 · Verify Android assistive navigation on device](P29-08-android-assistive-journey.md)
- [P29-09 · Constrain background work to protect battery life](P29-09-android-battery-scheduling.md)
- [P29-10 · Qualify the Android release artifact on a clean device](P29-10-android-release-validation.md)
