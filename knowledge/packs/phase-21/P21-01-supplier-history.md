# P21-01 · Normalize supplier facts without rewriting invoice history

**Suggested agent IDs** 45, 44

**Deliverable** Fact ownership and history matrix

## Quick guidance

Normalize current supplier facts where one authority should own updates. Preserve issued names and addresses as historical facts when the invoice contract requires them. Decide whether edits propagate by field and time, then verify both current and historical reports.

## How to apply it

Identify the key and effective time for each fact. Confirm whether historical corrections require a new version or an authorized amendment. Separate display labels from the persistent supplier ID.

## Decision matrix

| Option | Best fit | Tradeoff |
|---|---|---|
| Live join to supplier master | Current directory | Small updates, but history changes with edits |
| Issuance snapshot on invoice | Document must reproduce exactly | More storage and a separate amendment policy |
| Versioned supplier reference | Many documents share one effective version | Requires immutable versions and explicit retention |

## Worked example

A January invoice names Pine Tools. The supplier changes its name in May. Keep the January snapshot while joining the current directory for purchasing. The two names answer different questions.

## Acceptance check

A rename changes the purchasing view and a newly issued invoice. The original document still renders Pine Tools. Check address changes and supplier retirement too.

## Reference

[Microsoft • Database normalization](https://learn.microsoft.com/en-us/office/troubleshoot/access/database-normalization-description)

Original theFactory guidance prepared 2026-12-21. Confirm the deployed engine version and [pack review conditions](README.md) before applying it.
