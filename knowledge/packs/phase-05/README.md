# Phase 5 · Enterprise engineering and release evidence

The [manifest](manifest.json) lists 15 draft playbooks. This guide and the [retrieval fixtures](acceptance.json) support review and stay outside the indexed corpus. These examples express local engineering practices. They cannot certify compliance or authorize publication.

## Review rules

- Identify the applicable specification edition, target deployment, accountable reviewer and contractual scope. Verify current requirements against the publisher before adoption. The SLSA example deliberately uses the planned v1.1 reference.
- Keep evidence tied to the tested revision and actual artifact digest. Distinguish observed results, assumptions, gaps and decisions. Keep sensitive raw records outside shared knowledge.
- Record each check as passed, failed, unverified or inapplicable with justification. A missing required check stays unresolved. Require an authorized release decision and repeat affected checks after changes.

## Playbook index

| ID | Decision | Suggested agents |
|---|---|---|
| [P5-01](P5-01-ssdf-release.md) | Assign secure development responsibilities before release | 05, 08, 11 |
| [P5-02](P5-02-privacy-flows.md) | Map personal data from collection through deletion | 56, 01, 08 |
| [P5-03](P5-03-identity-recovery.md) | Review authentication assurance and account recovery | 05, 08 |
| [P5-04](P5-04-key-lifecycle.md) | Plan key rotation without losing archived data | 05, 08, 11 |
| [P5-05](P5-05-openapi-contract.md) | Freeze a versioned OpenAPI contract for parallel work | 44, 59, 10 |
| [P5-06](P5-06-problem-details.md) | Keep HTTP problem details useful and safe | 44, 59, 10 |
| [P5-07](P5-07-http-retries.md) | Handle ambiguous HTTP outcomes without duplicate writes | 54, 59, 10 |
| [P5-08](P5-08-spdx-licenses.md) | Reconcile SPDX license declarations with shipped components | 08, 39, 07 |
| [P5-09](P5-09-cyclonedx-sbom.md) | Bind a CycloneDX SBOM to the delivered artifact | 08, 39, 11 |
| [P5-10](P5-10-slsa-evidence.md) | Verify build provenance before claiming a SLSA level | 07, 11, 08 |
| [P5-11](P5-11-sre-objectives.md) | Define a measurable service objective and recovery drill | 55, 02, 11 |
| [P5-12](P5-12-diataxis-docs.md) | Organize documentation by the reader’s task | 51, 01 |
| [P5-13](P5-13-semantic-versioning.md) | Classify release changes against the public API | 07, 11 |
| [P5-14](P5-14-release-notes.md) | Write a changelog operators can act on | 07, 51 |
| [P5-15](P5-15-ai-risk.md) | Gate AI-assisted changes on observable outcomes | 06, 08, 60 |

## Example release review

A hypothetical ledger preview service is packaged for a customer. The reviewer records the candidate ID, source revision, artifact digest, environment, check owner, evidence link and decision for every row.

| Review | Evidence required | Example reason to hold |
|---|---|---|
| P5-01 through P5-04 | Secure development register, data flow, recovery and key lifecycle results | A restored backup still depends on an unavailable key |
| P5-05 through P5-07 | Versioned contract, safe error fixture and interrupted submission rehearsal | A retry creates a second report |
| P5-08 through P5-10 | License review, inventory and verified provenance for the same artifact | Installer changed after inventory generation |
| P5-11 through P5-14 | Recovery drill, validated operator guide, version decision and release notes | Removed public field has no migration instructions |
| P5-15 | Model and knowledge snapshot, held-out cases and named reviewer where AI is used | Agent claims parity without baseline evidence |

## Offline validation

From the project root with the Python environment active, run the following command.

```powershell
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-05 --check-acceptance knowledge/packs/phase-05/acceptance.json
```

The preview checks the pack and its search questions. It does not test the example service or publish a release.
