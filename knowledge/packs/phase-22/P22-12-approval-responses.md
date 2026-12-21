# P22-12 · Handle approval outcomes beyond yes and no

**Suggested agent IDs** 01, 44, 59

**Deliverable** Response policy and terminal-state fixture matrix

## Quick guidance

Choose whether one authorized response or all assigned responses determine an approval. Define rejection, correction, expiry and disagreement explicitly. Record one final disposition per request revision and preserve late responses without reopening the decision.

## Decision matrix

| Mode | Choose when | Tradeoff |
|---|---|---|
| First authorized response | Reviewers have interchangeable authority | Fast, but later objections cannot alter the settled result |
| All assigned responses | Each discipline must review | Slower and needs a deadline and conflict policy |

For this workflow, a rejection ends the proposal. A correction request allows a revised submission under a fresh identifier. An incomplete review at the deadline expires.

## Worked example

Cedar East recorded 12 units of item A and counted 10. Under all-response review, operations approves the reduction and finance requests a corrected valuation. The configured result is return for correction. Preserve both responses and leave stock unchanged.

## Acceptance check

Test simultaneous conflicting responses with a documented tie rule. Under all-response review, rejection takes precedence over correction. Repeat with a missing response and late approval. Verify exactly one disposition and no additional posting for every settled revision.

## Reference

[Power Automate • Custom approval responses](https://learn.microsoft.com/en-us/power-automate/create-approval-response-options)
