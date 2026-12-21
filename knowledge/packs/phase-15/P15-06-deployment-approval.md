# P15-06 · Separate build access from deployment approval

**Suggested agent IDs** 07, 11, 08

**Deliverable** Deployment permission and approval record

## Quick guidance

Use a protected deployment environment to separate building an artifact from releasing it. Record eligible branches or tags, required reviewers, actor restrictions and the exact release candidate. Check that protections are available for the repository and plan.

## How to apply it

1. Inspect which job actually references the environment. Verify build jobs cannot obtain equivalent production access through independent credentials. Record whether self-review or administrative overrides are permitted and how those decisions are audited.
2. Bind the deployment decision to the artifact identity in the release workflow. Check that replaced artifacts require review under the chosen process. If the site needs multiple approvals, confirm the configured controls actually enforce that threshold.

## Worked example

A release workflow creates an installer but waits for an independent reviewer in a test environment. Rejection leaves the previous version active. The build job still completes without production secrets.

## Acceptance check

Rehearse approval, rejection and an ineligible branch with a simulated destination. No deployment or access to restricted environment credentials occurs before the applicable controls pass.

## Reference

[GitHub Docs • Deployments and environments](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments)

Original theFactory guidance prepared 2026-12-21. Verify the target platform, authorized policy and applicable version. See the [pack guide](README.md).
