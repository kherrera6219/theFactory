# P15-09 · Minimize private context sent to a remote model

**Suggested agent IDs** 56, 06, 03

**Deliverable** Purpose and minimum-context decision

## Quick guidance

Define the purpose of a remote request and the smallest data selection that can satisfy it. Distinguish permission to search locally from permission to transmit text to another destination. Apply minimization to attachments, summaries and derived context.

## How to apply it

1. Map each requested field to a concrete decision. Consider an interface summary, synthetic example or local lookup before sending customer records. Confirm the deployment policy permits the selected model destination and data category.
2. Review the assembled request after retrieval, tool formatting and attachment resolution. Respect destination restrictions during retries and provider fallback. If required context cannot be shared, report the limitation and retain the local evidence.

## Worked example

A specialist needs a function signature and expected return type. Send an approved interface description when allowed, omitting customer names and unrelated files. A policy requiring local-only handling blocks the remote request entirely.

## Acceptance check

Compare synthetic outbound fixtures with the approved field list. A restricted document stays local even when the primary model fails and a different provider is available.

## Reference

[W3C • Privacy principles](https://www.w3.org/TR/privacy-principles/)

Original theFactory guidance prepared 2026-12-21. Verify the target platform, authorized policy and applicable version. See the [pack guide](README.md).
