# Example statement of work · Read-only ledger preview

**Status** Proposed training example. No approval or test execution is implied.

## Outcome and scope

An analyst can check a monthly export locally before asking a reviewer to confirm totals. Start with a synthetic UTF-8 CSV containing a header and USD amounts in integer cents. Produce an on-screen preview. No network transfer, automated posting, editing of inputs or scheduler is in scope.

**US-01** As an analyst I need to identify discrepancies before I share a report. The report format, real-world dataset size and supported environment still need confirmation. Obtain a representative sanitized layout before committing to production compatibility.

## Acceptance ledger

| ID | Setup and action | Observable result | Owner and intended evidence |
|---|---|---|---|
| AC-01 | Preview USD rows of 125, -25 and 0 cents | Three rows and a USD total of 100 cents | Tester records fixture, revision and exact output |
| AC-02 | Replace the second data amount with invalid text and retry | Identify data row 2, suppress final total and preserve original input | Runtime QC compares input digests before and after and records the error |
| AC-03 | Use keyboard alone to select, correct and retry in a web UI | Visible focus, text error and announced completion | Accessibility records manual walkthrough and assistive technology |
| SEC-01 | Verify the approved local preview boundary | No write to input or external transfer | Security reviews file and network evidence |

## Delivery decisions

First confirm the format and lock the preview interface. The parser and renderer can then be checked independently against shared fixtures. Integrate only after the two agree on integer cents and error semantics. Record the choice in ADR-01 and revisit for other currency scales. Retain the existing process if reconciliation fails.

The PM owns scope changes. The CEO reviews schedule and cost after the first fixture passes. Measure time and spend per accepted result, report blocked attempts, and establish a baseline before promising an improvement. The only accepted release is one with evidence for every applicable row on the same revision.
