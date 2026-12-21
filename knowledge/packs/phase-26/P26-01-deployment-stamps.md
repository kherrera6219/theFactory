# P26-01 · Choose deployment stamps for isolated enterprise sites

**Suggested agent IDs** 44, 48, 55

**Deliverable** Site dependency and routing diagram

## Quick guidance

Choose isolated deployment stamps when sites must continue serving their own tenants during a regional dependency failure. Map the routing directory, local state owner and every shared service that can still couple those sites.

## Reference architecture

A shared regional installation pools spare capacity but concentrates release and availability risk. A stamp groups a site’s application, data and operating capacity behind a routing boundary. Budget for duplicated services, independent upgrades and recovery of the tenant-to-stamp directory.

## Worked example

Cedar and Pine need independent inventory reporting. Route Cedar to East and Pine to West. Each stamp reads its own approved snapshot. Keep the shared directory outside the report data path after routing. Reject automatic cross-site reads because neither stamp has permission to serve the other tenant’s records. Define what happens when a route cannot be verified.

## Acceptance check

Simulate East being unavailable. Capture routing decisions and report revision IDs. West must still serve Pine. Cedar receives a clear unavailable state, never a substituted Pine report. Repeat with the directory unavailable and verify the agreed handling of unknown routes.

## Reference

[Azure Architecture Center • Deployment Stamps](https://learn.microsoft.com/en-us/azure/architecture/patterns/deployment-stamp)
