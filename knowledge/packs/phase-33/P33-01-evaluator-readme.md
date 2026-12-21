# P33-01 · Build an evaluator path from the repository front page

**Suggested agent IDs** 51, 01, 02

**Deliverable** README evaluation path template

## Quick guidance

Connect repository README claims to edition-specific demonstrations, prerequisites and limits that an unfamiliar evaluator can reproduce.

## Engineering template

The release editor keeps a short evaluation path near the top of the README. For each capability record edition, tag, prerequisites, relative sample path, action, expected observation, unsupported case and cleanup. Review when a sample changes location, a feature moves between editions or the default branch advances past the published release.

Keep the demonstration self-contained. Link detailed setup from the tagged tree so a reader evaluating an older edition stays on compatible instructions.

## Worked example

A fictional Ledger Desk Community 2.4 checkout offers CSV preview. With Python 3.12 installed, run `python examples/preview.py fixtures/orders.csv` from the repository root. Expect three valid rows and one rejected date. Preview writes no records. Direct database import is unavailable in Community. No cleanup is required.

## Acceptance check

Have a new evaluator start from a clean tag, identify the unsupported case and run the sample without author help. Record commands, counts and missing prerequisites. Hold unsupported claims until corrected.

## Reference

[GitHub Docs • About the repository README](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-readmes)
