# P32-03 · Test a business decision table for missing and overlapping rules

**Suggested agent IDs** 01, 44, 10

**Deliverable** Eligibility fixtures and hit-count report approved by the policy owner.

## Quick guidance

Test an eligibility decision independently of the workflow and expose overlapping rules or uncovered input values.

## Acceptance criteria library

Ask the policy owner to provide a decision table with rule IDs, allowed input domain, expected outcomes and hit policy. For this exercise, valid inputs are whole years from zero through 120. Under a unique hit policy, two matching rules are a defect. Add a separate business requirement that every valid age must match exactly once. Reject invalid inputs before evaluation.

## Worked example

The benefits manager sets R1 to “under 18, dependent” and R2 to “18 or older, adult”. The tester expects 17 to produce R1 and 18 to produce R2. Change R1 to include 18 and both fire. Restore R1 and change R2 to over 18 and neither fires at 18.

## Acceptance check

Run both mutations and the original table. Retain matching IDs, expected classifications and observed counts. Require both mutations to fail and the corrected table to classify every valid age once.

## Reference

[OMG • Decision Model and Notation](https://www.omg.org/dmn/)
