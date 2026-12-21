# P16-06 · Group alert storms without suppressing unrelated incidents

**Suggested agent IDs** 55, 48

**Deliverable** Alert routing and suppression rehearsal

## Hundreds of duplicate pages during one outage

Use grouping for related alerts, inhibition for a known parent failure and time-bounded silences for approved maintenance. Scope each rule tightly enough to preserve independent failures. Test both firing and resolved notifications with synthetic events.

## How to apply it

1. Choose stable grouping labels such as service, environment and region. Preserve individual affected instances in the notification details. Keep unique request identifiers out of grouping keys. Document the intended recipient and escalation route.
2. For an inhibition rule, specify source and target alerts with matching scope labels. Confirm labels are present and consistent. Give each silence an owner and expiration. Check behavior when the parent clears while a dependent alert continues.

## Worked example

A shared storage outage produces one parent alert and 40 worker alerts in region A. Region B has an unrelated service failure. The on-call view should surface both distinct incidents and retain the worker details.

Group duplicate pages by service, environment and incident cause. Inject an unrelated outage while the first incident is active. Confirm it still pages its owner and that resolving the initial fault does not silence the second incident.

## Acceptance check

Replay a missing label, unrelated region and expired maintenance window. Verify that unresolved child alerts become eligible when inhibition ends and that no unrelated event disappears.

## Reference

[Prometheus • Alertmanager](https://prometheus.io/docs/alerting/latest/alertmanager/)

Original theFactory guidance prepared 2026-12-21. Check the actual platform and version before use. See the [pack guide](README.md).
