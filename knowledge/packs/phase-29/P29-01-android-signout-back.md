# P29-01 · Define Android Back behavior after sign-out

**Suggested agent IDs** 58, 29

**Deliverable** Signed-out Android navigation matrix with account-switch and saved-stack evidence

## Quick guidance

Test Android Back after sign-out across nested navigation stacks, saved tabs and process recreation. Require a signed-out destination before any protected content can reappear.

## Acceptance criteria library

A mobile tester signs in with a synthetic account and opens a protected detail screen through two nested destinations. Save a second tab's history. Sign out from the detail screen, invalidate the session and remove the authenticated graph inclusively when navigating to sign-in. Clear any saved account-specific navigation state and gate protected routes on current authorization.

## Worked example

Account A opens order 75 and then signs out. Press hardware Back and repeat using the system gesture in a separate run. Either exit or stay on a public destination according to the app contract. Sign in as account B and revisit the saved tab. Order 75 must remain absent.

## Acceptance check

Record destination IDs, anonymized session transitions and a screen capture after process recreation. Repeat with a saved deep link. Fail on a single frame of prior account content, even if the app subsequently redirects.

## Reference

[Android navigation back stack](https://developer.android.com/guide/navigation/backstack)
