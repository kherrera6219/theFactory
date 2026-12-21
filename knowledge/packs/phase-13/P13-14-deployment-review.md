# P13-14 · Prevent deployment approval reuse across different builds

**Suggested agent IDs** 11, 08, 60

**Deliverable** Release approval and candidate identity receipt

## Quick guidance

Treat deployment review as a separate decision from test completion. Link reviewer, environment, workflow run, immutable artifact identity and evidence to the decision. Block promotion if the reviewed candidate differs from the one presented for deployment.

## How to apply it

Check the environment protection settings and reviewer eligibility, including any self-review restrictions. Make the candidate digest, test summary, unresolved exceptions and rollback reference visible before review. Verify the digest again at the release boundary.

## Worked example

An operator approves candidate A for staging. A second build B uses the same label after a packaging change. A release policy comparing artifact identities requires new evidence for B. The environment approval alone does not prove identical bytes.

## Acceptance check

Use a synthetic review to exercise rejection, mismatched digest and unchanged candidate. Only the approved artifact for the intended environment can proceed. No live deployment is needed for the rehearsal.

## Reference

[GitHub Actions • Reviewing deployments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/review-deployments)

Original theFactory guidance prepared 2026-12-21. Confirm the applicable tool version and approved project policy. See the [pack guide](README.md).
