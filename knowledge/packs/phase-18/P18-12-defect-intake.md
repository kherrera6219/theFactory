# P18-12 · Design bug report fields for support to reproduce failures safely

**Suggested agent IDs** 10, 51, 56

**Deliverable** Defect intake template and triage rubric

## Quick guidance

Use a structured defect intake form with product version, environment, reproducible steps, expected result, actual outcome and impact. Avoid mandatory private attachments. Include a clear path for reports that require confidential handling.

## How to apply it

Mark essential fields and provide short examples. Obtain a minimal synthetic reproduction before requesting more material. Treat screenshots and logs as potentially sensitive. Use approved restricted channels for authorized diagnostics and keep secrets out of routine reports.

## Worked example

A user reports a blank export. A useful report names the release, selected format, synthetic two-row input, expected record count and observed empty file. A customer database export is unnecessary.

## Acceptance check

A second reviewer can reproduce or identify the next missing fact from a sample submission. An incomplete report requests only the necessary clarification. Restricted cases avoid the public form.

## Reference

[GitHub Docs • Issue form syntax](https://docs.github.com/en/communities/using-templates-to-encourage-useful-issues-and-pull-requests/syntax-for-issue-forms)

Original theFactory guidance prepared 2026-12-21. Confirm local operating requirements and the [pack guide](README.md) before use.
