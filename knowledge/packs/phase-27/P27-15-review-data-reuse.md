# P27-15 · Reduce repeated entry across a multistep review

**Suggested agent IDs** 01, 42, 52

**Deliverable** Review field reuse matrix

## Quick guidance

Choose editable prefill or previous-value selection to reduce redundant entry and propagate corrections through a multistep review.

## Decision matrix

Inventory every repeated field in the same process. Record its origin, validity, downstream use and whether changing it should update other steps.

| Choice | Use when | Cost |
|---|---|---|
| Editable prefill | One current value is likely | Stale copies can drift |
| Select previous value | Several entries are valid | Requires a deliberate choice |
| Fresh entry | Earlier data expired or security requires it | Record the justification |

Distinguish a shared reference from a deliberate copy.

## Worked example

A reviewer supplies a delivery address once. Prefill the confirmation page from that record. Offer a picker for billing because two addresses are available. Correct the delivery postcode and update confirmation while preserving a separately chosen billing address. Ask for a replacement temporary code only after expiry.

## Acceptance check

Count repeated keystrokes, compare both addresses after back navigation and inspect the final submitted values. Reject mandatory retyping of valid information without an applicable exception.

## Reference

[W3C WCAG 2.2 Understanding Redundant Entry](https://www.w3.org/WAI/WCAG22/Understanding/redundant-entry.html)
