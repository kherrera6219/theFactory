# P1-02 · Write a user story that can be demonstrated

**Suggested agent IDs**  01, 42, 10  
**Deliverable**  Story and acceptance ledger

## Quick guidance

For a user story, describe a specific actor, desired action and reason. Give the story a stable ID. Define observable success and failure, then link each criterion to evidence. Keep implementation tasks separate.

## How to apply it

1. Use the person who receives the benefit as the actor. If the operator and approver have different permissions, write separate stories. Refer to a journey step or discovery finding.
2. State what remains unchanged on failure. Include permission boundaries and recovery behavior when they affect the user. Split a story if its parts can deliver value independently.
3. Assign acceptance IDs and evidence owners. Keep optional improvements outside the agreed scope. Preserve identifiers through implementation, test and handoff.

## Worked example

US-01. As a reconciliation analyst I need a preview of imported totals so I can catch discrepancies before approval. AC-01 shows totals by currency. AC-02 identifies an invalid row and leaves the source unchanged. Posting transactions is excluded.

## Acceptance check

A tester can demonstrate both criteria from a known fixture. A task such as creating a parser alone cannot close US-01.

## Reference

[GOV.UK • Writing user stories](https://www.gov.uk/service-manual/agile-delivery/writing-user-stories)

Original theFactory guidance, reviewed 2026-12-20. The example is fictional. See the [pack index](README.md) for review and scope.
