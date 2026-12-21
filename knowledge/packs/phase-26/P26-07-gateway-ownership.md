# P26-07 · Assign gateway listener and route ownership

**Suggested agent IDs** 54, 48, 44

**Deliverable** Gateway attachment ownership and status map

## Quick guidance

Separate GatewayClass implementation, Gateway listeners and application routes. Explicitly assign attachment permissions, backend ownership and cross-namespace references. A route being accepted does not by itself prove traffic reaches the intended service.

## Reference architecture

The platform team selects an installed Gateway API controller and records the supported version. The network team owns listeners and permitted route namespaces. Application teams own host and path rules. Use separate approval for a backend reference crossing namespaces where required. Reject giving every application administrative access to shared listeners.

## Worked example

A shared reporting listener permits routes from the inventory namespace. Inventory attaches its report path to a local backend. A draft route in an unrelated namespace requests the same listener. The controller should refuse that attachment under the chosen policy.

## Acceptance check

Record the relevant parent status, accepted condition and reference resolution for each route. Send a synthetic request through the approved listener and verify the intended backend identity. Confirm the denied route cannot receive that traffic. Escalate an unsupported controller feature before changing application code.

## Reference

[Kubernetes • Gateway API](https://kubernetes.io/docs/concepts/services-networking/gateway/)
