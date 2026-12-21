# P26-08 · Spread replicas across independent failure domains

**Suggested agent IDs** 48, 55, 49

**Deliverable** Replica placement and capacity matrix

## Quick guidance

Choose hard or preferred Kubernetes topology spread constraints by balancing domain separation against scheduling during capacity shortages. Measure eligible zones, placement skew and useful ready replicas together.

## Decision matrix

| Scheduling choice | Favors | Failure cost |
|---|---|---|
| DoNotSchedule | Maintaining the configured spread bound | Pending replicas when placement would exceed the bound |
| ScheduleAnyway | Finding capacity under uneven placement | More replicas can share a failure domain |

## Worked example

Six replicas occupy three eligible zones with two replicas each. One zone cannot fit more pods. Under a strict maximum skew of one, the other zones can each reach three. A ninth pod may remain pending. A preferred rule can accept a less balanced placement if other scheduling constraints allow it.

## Acceptance check

Record domain labels, selector matches, resource availability and scheduling events. Repeat with a zone excluded from eligibility and inspect the actual domain calculation. Select the strict rule only when the workload owner accepts reduced ready capacity in exchange for the placement guarantee.

## Reference

[Kubernetes • Pod topology spread constraints](https://kubernetes.io/docs/concepts/scheduling-eviction/topology-spread-constraints/)
