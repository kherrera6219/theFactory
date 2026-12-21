# P26-02 · Document hub and spoke traffic paths

**Suggested agent IDs** 54, 48, 05

**Deliverable** Hub transit and return-path inventory

## Quick guidance

Trace each hub-and-spoke connection in both directions. Document route ownership, names resolved, forwarding boundaries and the business effect of losing shared network services. A peering diagram alone cannot establish reachability.

## Reference architecture

The infrastructure team owns a hub providing private DNS and inspected routing. Application teams own one spoke each. Define the expected destination, source identity, next hop, return path and policy owner for each permitted flow. Treat management traffic separately. Reject a full mesh when it would bypass the approved inspection boundary.

## Worked example

A warehouse application in spoke A reads a catalog in spoke B through the hub. A local stock lookup stays inside A. Trace the catalog request and its reply. A valid forward route with a missing return route can still yield a timeout.

## Acceptance check

Use authorized synthetic requests and route observations. Verify the intended path in each direction and confirm an unrelated spoke has no catalog access. In an isolated rehearsal, withdraw the shared catalog route. Record the catalog failure, continuing local lookups and the operator responsible for restoration.

## Reference

[Azure Architecture Center • Hub-spoke topology](https://learn.microsoft.com/en-us/azure/architecture/networking/architecture/hub-spoke)
