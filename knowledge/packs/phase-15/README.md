# Phase 15 · Secure delivery and privacy

These 14 playbooks cover trust boundaries, role checks, delivery permissions and permitted data destinations. The [manifest](manifest.json) lists ingestion candidates. This guide and the [retrieval fixtures](acceptance.json) remain outside the indexed corpus.

## Controlled review exercise

Use synthetic documents, isolated identities and simulated destinations. No live credentials, production traffic, permission changes or external messages are needed. The guidance illustrates engineering controls and cannot establish compliance, approve a release or grant access.

1. Prepare two project fixtures with the same display name and different content markers. Define viewer, reviewer and publisher duties. Trace the scoped identity from upload through search, preview and release.
2. Hold one attachment for review. Confirm an approved file of the same name cannot confer its status on the replacement. Remove a simulated role before a queued operation runs and verify the recorded decision.
3. Inspect the deployment identity, reviewed source revision, environment approval and secret references for one synthetic package. Verify build and release jobs have different duties.
4. Review client connections, HTTP caching, model requests, audit events and telemetry. For each destination list allowed fields, omitted fields and evidence that the test marker did not cross the boundary.

Record the control owner, target platform, policy revision, observed result and unresolved risk. Review failure behavior when a required dependency is unavailable. Keep raw evidence restricted to the authorized scope.

## Playbooks

| ID | Topic | Agent IDs |
|---|---|---|
| [P15-01](P15-01-trust-boundaries.md) | Map trust changes across a delivery pipeline | 05, 44, 48 |
| [P15-02](P15-02-permission-review.md) | Verify a viewer cannot approve or publish an update | 05, 08, 10 |
| [P15-03](P15-03-tenant-isolation.md) | Preserve project scope through search and queue processing | 05, 06, 45 |
| [P15-04](P15-04-upload-quarantine.md) | Promote an uploaded document only after review | 05, 39, 06 |
| [P15-05](P15-05-secret-delivery.md) | Scope application secrets to the consuming process | 05, 03, 11 |
| [P15-06](P15-06-deployment-approval.md) | Separate build access from deployment approval | 07, 11, 08 |
| [P15-07](P15-07-federated-jobs.md) | Limit federated workflow identities to intended jobs | 05, 11, 48 |
| [P15-08](P15-08-action-pinning.md) | Review third-party actions before granting workflow access | 07, 39, 05 |
| [P15-09](P15-09-minimum-context.md) | Minimize private context sent to a remote model | 56, 06, 03 |
| [P15-10](P15-10-telemetry-redaction.md) | Filter sensitive telemetry before export | 56, 55, 49 |
| [P15-11](P15-11-audit-events.md) | Record permission decisions without copying private data | 08, 05, 56 |
| [P15-12](P15-12-http-storage.md) | Choose storage rules for sensitive HTTP responses | 54, 56, 59 |
| [P15-13](P15-13-referrer-policy.md) | Prevent private navigation details from leaving a page | 54, 56, 42 |
| [P15-14](P15-14-browser-destinations.md) | Constrain browser connection destinations by policy | 54, 05, 48 |

## Offline preview

```powershell
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-15 --check-acceptance knowledge/packs/phase-15/acceptance.json
```

This tests the local document structure and lexical retrieval. It does not execute any authorization or deployment operation.
