# P24-13 · Select Section 508 testing baselines by content type

**Suggested agent IDs** 52, 10, 60

**Deliverable** Web and document test receipts

## Quick guidance

Select a published ICT testing baseline for each type of content. Record the exact baseline edition, interaction, reviewer, tools and manual observations. Keep native software beyond the selected baseline in a separate test plan.

## Acceptance criteria library
A procurement reviewer uses a synthetic request form, downloadable notice and native file chooser.

| Setup and action | Expected result | Evidence |
|---|---|---|
| Web baseline, submit an incomplete form by keyboard | Reviewer can identify and reach the error | Focus sequence and announced error |
| Document baseline, open the exported notice | Heading order and table relationships remain understandable | Structure inspection and reading trace |
| Native chooser, cancel the operation | Focus returns predictably | Separate platform test record |

The examples exercise selected interactions only. Link each result to a specific baseline test and keep coverage gaps explicit.

## Acceptance check

Introduce a notice with scrambled reading order. Verify the web result stays unchanged and the document review fails. Assign a reviewer to the native dialog. A scanner summary alone cannot close these tasks.

## Reference

[Section508.gov ICT Testing Baseline Portfolio](https://www.section508.gov/test/ict-testing-baseline-portfolio/)
