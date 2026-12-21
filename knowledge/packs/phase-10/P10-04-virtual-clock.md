# P10-04 · Compare timeouts at exact virtual clock boundaries

**Suggested agent IDs** 10, 15, 46

**Deliverable** Timer boundary trace

## Quick guidance

Control wall time and timer progression independently when comparing timed browser behavior. Install the test clock before application timers start. Record which clocks are actually controlled, including any external service time.

## How to apply it

1. Specify the triggering event, timeout interval, inclusive or exclusive boundary and reset behavior. Use the same initial instant and time zone in both runners. A fixed date display alone does not advance scheduled callbacks.
2. Advance virtual time in steps to just before, at and after the threshold. Record state and callback count. Run a separate interrupted or resumed case. If only the browser clock is controlled, avoid claiming synchronization of server-side expiry.

## Worked example

A draft expires after 30 seconds. At 29,999 milliseconds it remains editable. At 30,000 the agreed behavior is read-only. Refresh at 20 seconds in another run and verify the revised deadline.

## Acceptance check

Both implementations switch at the specified instant and notify exactly once. An uncontrolled server response leaves the combined timing case open.

## Reference

[Playwright • Clock](https://playwright.dev/docs/clock)

Original theFactory guidance prepared 2026-12-21. Comparison policies and examples are local recommendations. See the [pack guide](README.md).
