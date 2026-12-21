# P16-13 · Measure recovery time and recovered data age independently

**Suggested agent IDs** 55, 45, 60

**Deliverable** Timed restore drill and objective comparison

## Quick guidance

Run a timed isolated restore drill against agreed recovery time and recovery point objectives. Measure elapsed time through user-visible verification. Compare the last consistent recovered business event with the simulated disruption. Report the two objectives independently.

## How to apply it

1. Define start and stop conditions, baseline event IDs, acceptable data age, dependencies and isolation controls. Include access approval, infrastructure startup and verification in elapsed time when they are part of the service commitment. Block outbound side effects.
2. Recover the required stores from authorized copies. Verify a known workflow across them and use a sequence of marker records to detect gaps. The newest timestamp alone can hide missing earlier records. Record the earliest time the service passes all required checks.

## Worked example

A simulated disruption at 12:00 recovers consistent records through 11:54. User checks finish at 12:22. Against a 30-minute RTO and five-minute RPO, recovery time passes and the six-minute data gap fails.

## Acceptance check

Recompute both outcomes from event evidence. A running database with a broken user workflow cannot stop the clock. Assign corrective work and a repeat drill for every missed objective.

## Reference

[AWS Well-Architected • Periodic recovery testing](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_backing_up_data_periodic_recovery_testing_data.html)

Original theFactory guidance prepared 2026-12-21. Check the actual platform and version before use. See the [pack guide](README.md).
