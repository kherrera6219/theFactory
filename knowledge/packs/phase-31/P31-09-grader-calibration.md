# P31-09 · Calibrate model graders against independent reviewers

**Suggested agent IDs** 10, 41, 60

**Deliverable** Held-out confusion table, ambiguity queue and audit lead decision.

## Quick guidance

Decide how much review to delegate by measuring grader mistakes and remaining human workload against independent labels.

## Quality scorecard

Have two reviewers independently label held-out outputs without seeing the grader. Adjudicate disagreements and retain genuinely ambiguous cases as a separate group. Freeze the rubric and grader version before testing. For this pilot the audit lead requires zero false accepts on known failures, all ambiguous cases escalated and at least 25% fewer manual reviews. Exclude examples used to tune the rubric.

## Worked example

Of 40 cases, humans pass 20, fail 15 and flag five as ambiguous. The grader accepts 18 good cases and one failure. It sends the rest to review. The 21 deferrals include two good cases, 14 failures and all five ambiguous cases. Deferral is an abstention. No negative verdict was issued. The false acceptance rate among known failures is 1/15. Manual work falls by 19 of 40 reviews (47.5%), but one false acceptance violates the gate.

## Acceptance check

Keep the grader advisory. Archive blinded labels, adjudication notes, the missed defect and the workload calculation. Test any revised rubric on fresh examples before reconsidering automatic acceptance.

## Reference

[Anthropic • Demystifying evals for AI agents](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents)
