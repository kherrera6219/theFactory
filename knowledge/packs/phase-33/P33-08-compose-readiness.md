# P33-08 · Document the difference between startup and service readiness

**Suggested agent IDs** 51, 55, 11

**Deliverable** Dependency readiness runbook

## Quick guidance

Distinguish a started Docker Compose dependency from a ready database using a bounded health check and a documented escalation path.

## Troubleshooting tree

When a service appears stalled after startup, inspect container state and dependency health separately. If the database exited, send its startup diagnostics to the database owner. If it runs without a health signal, ask the deployment owner to define a readiness probe and configure the dependent service with the service_healthy condition.

If a probe succeeds but the application still fails, check the application connection and required schema. A database accepting connections can still lack the required tables.

## Worked example

A test deployment allows 90 seconds for readiness. Delay a healthy database by 25 seconds. Expect the application to wait, start after health succeeds and answer a sample read. In a second run point the probe at a permanently unavailable test endpoint.

## Acceptance check

Record timestamps for running, healthy and first successful read. Escalate failed probes to the deployment owner at the first terminal failure or the wait limit. Stop retries and retain redacted diagnostics.

## Reference

[Docker Docs • Startup and shutdown order in Compose](https://docs.docker.com/compose/how-tos/startup-order/)
