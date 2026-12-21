# P29-02 · Unify Flutter deep links and in-app navigation

**Suggested agent IDs** 58, 59

**Deliverable** Flutter cold, warm and in-app route equivalence table

## Quick guidance

Test Flutter deep links and in-app navigation against a shared destination contract. Compare cold and warm launches, duplicate link delivery, invalid IDs and the resulting Back behavior.

## Acceptance criteria library

A mobile tester installs a build with verified link handling and seeds a visible project. Map an incoming URI to a typed route using the same identifier rules as an in-app selection. Specify the desired page stack for an initial launch and for an already running session. Record both the incoming route and settled screen.

## Worked example

Open /projects/17 from a terminated app, from Settings and from the project list. In each case show project 17 once, with Back returning to the list for this fixture. Deliver the same link again while the detail page is visible. No duplicate detail page should appear.

## Acceptance check

Test on Android and iOS after routing settles. Send an unknown project and an invalid identifier. Require a recoverable message and a working list action. Attach page-stack snapshots and reject redirects that briefly show a different project's details.

## Reference

[Flutter deep linking](https://docs.flutter.dev/ui/navigation/deep-linking)
