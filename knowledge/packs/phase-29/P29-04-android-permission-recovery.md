# P29-04 · Handle Android permission refusal and revocation

**Suggested agent IDs** 58, 56

**Deliverable** Camera permission transition matrix and inspection draft continuity evidence

## Quick guidance

Verify Android runtime permission refusal and revocation at feature use. Protect draft work, provide an alternative action and require a fresh grant check before camera access.

## Acceptance criteria library

A field tester starts with camera permission ungranted and opens a partially completed inspection. Confirm that typing notes does not trigger a prompt. Request access when the tester chooses Capture photo. Explain the feature need when appropriate, and provide manual entry if permission is unavailable. Check permission again before each use, including after returning from Settings.

## Worked example

Deny the first request and finish the text portion. Reopen the draft, grant permission and capture a sample. Revoke access in system settings while the application is away. On return, reload the draft and try another capture. Keep the earlier attachment and offer an explicit recovery path.

## Acceptance check

Repeat where Android suppresses further prompts. Require a usable alternative without repeated requests or a crash. Record device version, grant state, camera invocation count and saved field values. Reject any lost edit or unauthorized camera attempt.

## Reference

[Android runtime permissions](https://developer.android.com/training/permissions/requesting)
