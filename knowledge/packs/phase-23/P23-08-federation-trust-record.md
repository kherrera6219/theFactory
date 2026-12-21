# P23-08 · Assign responsibilities for federated assertion acceptance

**Suggested agent IDs** 05, 08, 44

**Deliverable** Completed federation assurance and responsibility record

## Quick guidance

Assign assertion acceptance responsibilities to the relying party and identity provider under a selected NIST federation assurance level.

## Engineering template

Use when the deployment adopts NIST SP 800-63C-4. Require the service owner to document the transaction, relying party, identity provider, selected federation assurance level and selection rationale, approved attributes and purposes, trust agreement revision, validation evidence and exception reviewer. Reopen the record when the provider, attributes, audience or risk assessment changes.

## Worked example

Training catalog pilot. Owner Maya, identity lead. Catalog RP accepts Campus IdP under agreement T7. Assessment R2 selected FAL1 for viewing synthetic course schedules. The subject identifies the learner and campus code selects the timetable. Campus maintains issuer configuration. Catalog validates assertions through its SDK and records the applicable assurance evidence under T7.

## Acceptance check

A valid test assertion with the agreed attributes opens the correct timetable. Remove required assurance evidence and confirm the RP withholds access pending Maya's review. Save the decision, agreement revision and fixture outcome without the assertion. Escalate unresolved assumptions before launch.

## Reference

[NIST SP 800-63C-4 Federation and Assertions](https://pages.nist.gov/800-63-4/sp800-63c.html)
