# P26-13 · Verify a cloud service uses its private endpoint

**Suggested agent IDs** 54, 05, 48

**Deliverable** Private endpoint path and dependency receipt

## Quick guidance

Verify the entire AWS PrivateLink access path from the workload’s resolver to the selected service endpoint. A successful request with public internet available cannot establish which route was used.

## Acceptance criteria library

The cloud operator provisions a test VPC with an appropriate interface endpoint for a supported service. The network owner confirms the intended private DNS configuration and disables public egress for the approved fixture. Give the application a synthetic resource it is authorized to read.

## Worked example

The workload resolves the normal regional service hostname. Compare the answer with the private endpoint interfaces and perform a read. Capture the chosen destination and response. Repeat with the expected endpoint path unavailable. Confirm the client reports the dependency failure instead of silently using another destination.

## Acceptance check

Correlate DNS evidence, flow observations and a successful read under the restricted route policy. Inventory separate identity, DNS and other regional dependencies encountered during startup. A cached response without a new service request does not satisfy the check.

## Reference

[AWS • PrivateLink service access](https://docs.aws.amazon.com/vpc/latest/privatelink/privatelink-access-aws-services.html)
