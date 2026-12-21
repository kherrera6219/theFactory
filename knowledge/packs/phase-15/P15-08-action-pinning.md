# P15-08 · Review third-party actions before granting workflow access

**Suggested agent IDs** 07, 39, 05

**Deliverable** Action dependency and permission register

## Quick guidance

Inventory reusable workflows and third-party actions by source, resolved revision and required permissions. For external actions use a reviewed full commit SHA under organizational policy. Check job-level access independently of the revision pin.

## How to apply it

1. Identify the owner, review evidence and reason for each action. Inspect nested actions and downloaded inputs separately. A fixed top-level reference alone cannot guarantee that downstream content is immutable.
2. Check which job receives repository write access, cloud permissions or sensitive inputs. Keep untrusted build work separate from publishing. For updates compare the proposed revision to the reviewed one and repeat representative tests.

## Worked example

A formatter needs read access to source but no deployment permission. A separate approved release job publishes the output. Review the pinned formatter revision without inheriting the release job’s access.

## Acceptance check

Each external step has a verifiable source and reviewed revision. An update with missing evidence or unexplained write access stays pending.

## Reference

[GitHub Docs • Secure use reference](https://docs.github.com/en/actions/security-for-github-actions/security-guides/security-hardening-for-github-actions)

Original theFactory guidance prepared 2026-12-21. Verify the target platform, authorized policy and applicable version. See the [pack guide](README.md).
