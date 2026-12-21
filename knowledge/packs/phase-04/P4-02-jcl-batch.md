# P4-02 · Recover the z/OS batch job contract

**Suggested agent IDs** 70, 47, 55

**Deliverable** Step graph, condition table and restart rehearsal

## Quick guidance

Map z/OS JCL JOB, EXEC and DD statements into a batch dependency plan. Resolve procedures, overrides, datasets, return-code conditions, restart points and downstream side effects. Recover scheduler inputs separately. Verify a simulated restart does not publish duplicate outputs.

## How to apply it

1. Inventory procedures, symbolic substitutions, input generations, temporary files and dataset disposition. Mark the actual program behind each step. Record when files are created, retained or deleted. Identify external schedule dependencies that do not appear in the JCL.
2. Derive the run and skip conditions from the actual IF and COND rules. Distinguish a warning return code, abnormal termination and a skipped step. Assign ownership to checkpoints and define how to detect an already completed publication.

## Worked example

A synthetic job extracts records, reconciles totals and publishes a report. Reconciliation fails after extraction. Retain the approved input generation, repair the mismatch and replay only the permitted steps into an isolated output area.

## Acceptance check

Demonstrate success, warning, failure and restart. Exactly one report is produced for the same batch identity. No live scheduler or destination is contacted.

## References

- [IBM • z/OS JCL](https://www.ibm.com/docs/en/zos-basic-skills?topic=zc-doing-work-zos-how-you-submit-control-monitor-jobs-using-jcl-sdsf)
- [IBM • JCL concepts](https://www.ibm.com/docs/en/zos-basic-skills?topic=collection-basic-jcl-concepts)

IBM references located through search excerpts only. Confirm the full manuals against the installed release before approving dialect-specific guidance. Original theFactory guidance prepared 2026-12-20. Use the [pack review rules](README.md) before applying it.
