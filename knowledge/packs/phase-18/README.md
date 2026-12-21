# Phase 18 · Production readiness and handover

These 14 playbooks cover release decisions, accountable ownership, user acceptance, training, ongoing support and retirement. The [manifest](manifest.json) lists ingestion candidates. This guide and the [search fixtures](acceptance.json) support review.

## Handover exercise

Use a synthetic desktop release for a disconnected customer. Record the candidate identity, edition, observation date, evaluator and evidence reference for each decision.

1. Have a representative operator import a sample, review findings and deliver a report to a second user. Record the recipient’s result and any coaching.
2. Ask the receiving team to find support offline, follow a runbook and route a case beyond its authority. Identify unowned duties and missing permissions.
3. Simulate a confidential report and a failed user journey. Verify that the team can provide assistance and obtain feedback without exposing restricted information.
4. Present a successful end-to-end result alongside a missing accessibility check. Record the decision, unresolved evidence and person responsible for reconsideration.
5. Leave one legacy consumer active in the exercise. Verify that retiring the old route remains a separate decision.

These rehearsals require no customer data, live deployment, support messages or service shutdown.

## Index

| ID | Topic | Agent IDs |
|---|---|---|
| [P18-01](P18-01-launch-scope.md) | Define the production launch boundary | 02, 44, 55 |
| [P18-02](P18-02-ownership-transfer.md) | Confirm who owns the live service after handover | 55, 02, 11 |
| [P18-03](P18-03-journey-qualification.md) | Qualify the whole service journey before going live | 01, 10, 60 |
| [P18-04](P18-04-operator-observation.md) | Observe unassisted operator acceptance | 01, 42, 10 |
| [P18-05](P18-05-accessibility-scope.md) | Document accessibility evaluation scope and exclusions | 52, 42, 60 |
| [P18-06](P18-06-assisted-service.md) | Help someone complete a digital task without sharing a password | 01, 52, 56 |
| [P18-07](P18-07-feedback-baseline.md) | Capture feedback from failed and completed journeys | 01, 42, 56 |
| [P18-08](P18-08-training-audience.md) | Tailor training to each operational role | 51, 01, 55 |
| [P18-09](P18-09-runbook-rehearsal.md) | Validate an operator runbook with a cold reader | 51, 55, 10 |
| [P18-10](P18-10-support-readiness.md) | Qualify a trainee for independent support duty | 55, 51, 02 |
| [P18-11](P18-11-support-entry.md) | Make help channels discoverable from the delivered product | 51, 01, 07 |
| [P18-12](P18-12-defect-intake.md) | Design bug report fields for support to reproduce failures safely | 10, 51, 56 |
| [P18-13](P18-13-go-no-go.md) | Record a release decision when evidence disagrees | 02, 11, 60 |
| [P18-14](P18-14-retirement.md) | Plan retirement and handover of a superseded service | 01, 46, 55, 56 |

## Offline preview

```powershell
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-18 --check-acceptance knowledge/packs/phase-18/acceptance.json
```

A passing preview checks lexical retrieval. It does not establish readiness or authorize publication.
