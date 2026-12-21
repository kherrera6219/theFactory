# P32-10 · Define completion when a business transaction spans sessions

**Suggested agent IDs** 01, 42, 49

**Deliverable** Application-level event ledger and reconciled cohort completion rate.

## Quick guidance

Count completed applications across visits using durable transaction identity and explicit terminal events.

## Acceptance criteria library

The service analyst defines a cohort by the first eligible application start within a week. Exclude labeled test traffic and count each application ID once. Link saved returns to the original start across sessions. Allow 14 days per start for completion. The policy counts accepted submissions and confirmed ineligibility as completed journeys. Treat save, retry and page refresh as intermediate activity.

## Worked example

An applicant starts A, returns on another device and submits twice. B reaches confirmed ineligibility. C saves and never returns. D starts on the final day and submits the following week within its observation window. A test application and repeated confirmation views also appear.

## Acceptance check

After every window closes, reconcile event IDs to four eligible starts, three completions and one abandonment. Expect 75% completion. Replay the duplicate submission and verify totals stay fixed. Flag any terminal event without a matching start for review.

## Reference

[GOV.UK • Measuring completion rate](https://www.gov.uk/service-manual/measuring-success/measuring-completion-rate)
