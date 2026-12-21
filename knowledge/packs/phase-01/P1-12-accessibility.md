# P1-12 · Specify accessible interactions and evidence

**Suggested agent IDs**  01, 42, 52, 10  
**Deliverable**  Accessibility acceptance checklist

## Quick guidance

For accessible web interfaces, identify critical tasks and the agreed WCAG target. Test keyboard access, visible focus, error identification and status messages. Record manual and automated evidence per screen. Include failure and recovery states.

## How to apply it

1. Identify the complete process including dialogs, loading and errors. Record the target platform and relevant criteria. For a native interface confirm platform requirements separately.
2. For a web preview, map keyboard operation to 2.1.1, visible focus to 2.4.7, error identification to 3.3.1 and status messages to 4.1.3. Link each check to a screen and user action.
3. Walk the task with keyboard alone, then verify announcements using supported assistive technology. Record environment and results. Automated checks alone cannot establish full conformance.

## Worked example

AC-03. A keyboard user selects an export, finds the invalid row by its text label, corrects the selection and receives a preview-ready status without needing to infer success from color.

## Acceptance check

The tester can repeat the main flow and recovery without a pointer. Record any missing assistive technology check as unverified.

## Reference

[W3C • WCAG 2.2](https://www.w3.org/TR/WCAG22/)

Original theFactory guidance, reviewed 2026-12-20. The example is fictional. See the [pack index](README.md) for review and scope.
