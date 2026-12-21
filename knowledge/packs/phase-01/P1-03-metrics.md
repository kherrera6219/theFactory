# P1-03 · Define evidence for success

**Suggested agent IDs**  01, 02, 04, 41  
**Deliverable**  Measurement plan

## Cost per accepted output and blocked work

Set a measurable outcome, owner, time window and correctness gate. Calculate acceptance rate as accepted outputs divided by all comparable attempts, including blocked attempts. Calculate spend per accepted output as total spending on those attempts divided by accepted outputs. With zero acceptances the unit cost is undefined.

## How to apply it

1. Define when the clock starts and stops. Record the source revision, fixture, environment, model and cache state. Distinguish active processing from approvals and elapsed time.
2. Keep all comparable runs. Count success only when required checks pass. Divide total spend across all attempts by accepted outputs. If none pass, report that fact and leave cost per success undefined.
3. Choose the target before comparing alternatives. Record raw observations and sample size. Treat a small pilot as preliminary evidence and disclose any changed inputs.

## Worked example

Illustrative target for a fixed migration fixture. Finish within 30 minutes with exact cent totals and an unchanged input digest. If two of three attempts pass and total spend is $9, report 2/3 accepted and $4.50 per accepted output.

For a second fixture, two blocked attempts cost $3 in total. Report 0/2 accepted and $3 spent. Leave unit cost unavailable. Reporting zero would incorrectly reward the unsuccessful run.

## Acceptance check

A second reviewer can reconstruct each metric from the run records. A faster run with a wrong total fails acceptance.

## Reference

[GOV.UK • Performance metrics](https://www.gov.uk/service-manual/measuring-success/how-to-set-performance-metrics-for-your-service)

Original theFactory guidance, reviewed 2026-12-20. The example is fictional. See the [pack index](README.md) for review and scope.
