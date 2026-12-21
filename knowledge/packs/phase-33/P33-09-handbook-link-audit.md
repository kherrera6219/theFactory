# P33-09 · Audit handbook links and exceptions before distribution

**Suggested agent IDs** 51, 10, 07

**Deliverable** Handbook link audit scorecard

## Quick guidance

Classify handbook link failures, redirects, rate limits and private references with evidence and time-limited exceptions.

## Quality scorecard

The documentation lead owns the distribution decision. Require zero broken required destinations and zero unreviewed exceptions. Run the Sphinx linkcheck builder over approved destinations and check internal anchors against rendered pages. Keep the report, source location, resolved destination and verification date.

Review redirects for content equivalence. Retry rate limits within the allowed window and classify unresolved results as unknown. Exclude private endpoints from public probes, assigning an authorized reviewer to verify access separately.

## Worked example

A synthetic handbook has a missing #restore anchor, a redirected vendor page, a temporary 429 and a staff-only escalation guide. Fix the anchor, compare the redirect target and schedule a bounded retry. Record the private check under Operations with review due 2027-01-15 and supply a public contact path.

## Acceptance check

Repeat the audit with an expired exception and a missing owner. Both must prevent signoff. Confirm the external checker never requested private resources and release only when required paths are verified.

## Reference

[Sphinx • Builders and link checking](https://www.sphinx-doc.org/en/master/usage/builders/index.html)
