# P22-18 · Test tenant isolation on published analytics

**Suggested agent IDs** 05, 56, 60

**Deliverable** Published report isolation evidence by identity

## Quick guidance

Test Power BI row-level security in the published workspace under real test identities. Separate reports viewed by restricted users from sessions with edit privileges. Verify aggregates as well as detail rows.

## Acceptance criteria library

Publish a disposable semantic model with one Cedar order worth 12 and one Birch order worth 30. Give both orders the same local number. Configure tenant-aware relationships and role membership. The reviewer records effective workspace permissions and model roles for every test identity.

| Actor | Action | Required evidence |
|---|---|---|
| Cedar Viewer | Clear report filters and drill to detail | Only Cedar, one order, total 12 |
| Birch Viewer | Open the same saved page | Only Birch, one order, total 30 |
| Viewer with no authorized tenant | Request the page | Denied or no protected rows under the chosen contract |
| Workspace editor | Inspect the model | Record as privileged, exclude from Viewer proof |

Power BI workspace Admin, Member and Contributor roles are outside the Viewer restriction. Treat assignment of a restricted customer to an elevated role as a release blocker.

## Acceptance check

Repeat with a direct page link and an allowed export. Fail if a restricted viewer sees the combined 42, an unauthorized order or an unexplained subtotal. Retain synthetic outputs and role assignments together.

## Reference

[Microsoft Fabric • Row-level security](https://learn.microsoft.com/en-us/fabric/security/service-admin-row-level-security)
