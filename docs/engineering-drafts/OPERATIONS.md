# Check service health and protect project data

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Draft
Audience: Desktop operators, deployment engineers and support staff

[Document ID TF-17-005](../MASTER_INDEX.md#section-17)

[Reader guide](README.md) · [Work plan](../ENTERPRISE_DOCUMENTATION_PLAN.md) | Applies to 2.5.0 at `4af89844`

## First response

Identify the deployment before changing anything. An installed desktop stack uses the Compose project `thefactory-app` in [factory-stack.ts](../../apps/mission-control/electron/factory-stack.ts). A source checkout can use another project. A healthy source installation can coexist with a broken desktop deployment. Match the project, port and mission ID.

The following PowerShell checks only request status. Use the mapped host ports for the deployment you are diagnosing. The Electron shell can run its own web server on a selected port. The web console examples use the default source-stack port.

```powershell
curl.exe --noproxy "*" -sS -o NUL -w "%{http_code}\n" http://127.0.0.1:3100/
Invoke-RestMethod http://127.0.0.1:3100/api/health
Invoke-RestMethod http://127.0.0.1:8100/readyz
Invoke-RestMethod http://127.0.0.1:8101/livez
Invoke-RestMethod http://127.0.0.1:8101/readyz
```

| Probe | Expected response | Interpretation |
|---|---|---|
| Console root | HTTP 200, HTML | Confirm the intended console and exercise a session separately. |
| [Console health](../../apps/mission-control/app/api/health/route.ts) | HTTP 200 with `ok=true` and `service=mission-control` | A static application response. It makes no downstream readiness check. |
| Gateway readiness | HTTP 200 and `ready=true` | Review reported dependency status, especially Redis and orchestrator connectivity. |
| Orchestrator liveness | HTTP 200 | The process answered. Check readiness and actual mission progress separately. |
| Orchestrator readiness | HTTP 200 and `ready=true` | Inspect each enabled store and protocol consumer. Verify an actual read or workflow before relying on a particular feature. |

The 20 December observation of HTTP 404 on the console health route predates the current handler. A 21 December local recheck on port 3100 returned HTTP 200. Verify the actual listener, image and release before attributing a historical failure to a current installation.

## Decide what to do next

| Symptom | Check next | Stop condition |
|---|---|---|
| Desktop unavailable, web console responds | Review startup stage, tray state and desktop logs. Confirm which installation owns the listener. | Do not recreate the stack to fix a window problem. |
| Gateway unready, orchestrator alive | Inspect the gateway dependency message and effective port mappings. | Do not submit another copy of the task. |
| All probes respond, progress looks frozen | Compare timestamps in Mission Detail and the latest activity. Resume local monitoring if paused. | Do not infer that another paid repair is necessary. |
| Same QC diagnostic repeats | Compare workspace revision, dependency provisioning and runner image with the prior attempt. | Pause when the failing input and environment are unchanged. |
| Data missing after upgrade | Verify user profile, Compose project, mounted volumes and workspace location. | Avoid initializing replacement data until the old deployment has been identified. |

For support, retain the revision, mission ID, UTC timestamps, step name, HTTP status and first redacted error. Never include a full environment dump, vault contents or unfiltered source. See [operator decisions](OPERATE.md#when-progress-stops).

## Backup coverage

The [desktop main process](../../apps/mission-control/electron/main.ts) points its user data at the product folder under the user's application data directory. It references `backend.env`, the `vault` directory and `Logs`. Handle credentials through the deployment's approved recovery procedure. Do not attach those files to an issue.

| Material | Recovery check |
|---|---|
| PostgreSQL | Verify a known mission, state history and audit reference after a test restore. |
| Redis | Determine which queues, pending work and operational keys must be recovered. Review pending deliveries before enabling consumers to avoid duplicated work. |
| Qdrant and Milvus | Verify expected collections, embedding configuration and retrieval of a known record in each enabled index. |
| Neo4j | Retrieve a known mission and check its dependency relationships. |
| SeaweedFS and local workspaces | Retrieve a known artifact and compare its content digest with the export. Verify referenced files and project history separately. |
| Configuration and credentials | Verify that the intended operator can reopen the restored deployment without placing secrets in the recovery report. |

The [PostgreSQL backup script](../../scripts/backup_postgres.ps1) invokes Compose against the checkout configuration and dumps the `ulr` database. It does not explicitly select the desktop project. Confirm the resolved target first. Its `-DryRun` creates synthetic SQL. A valid checksum on that file cannot establish coverage of a real installation.

## Rehearse restoration separately

1. Use a disposable isolated environment. Record the source project and intended restore project. If either is ambiguous, stop.
2. Verify the SQL backup and matching manifest with [the artifact verifier](../../scripts/verify_backup_artifacts.py). Record whether the backup was simulated. Review [restore behavior](../../scripts/restore_postgres.ps1) before any write.
3. Restore only to the isolated target with external delivery and paid inference disabled. Apply the [recovery runbook](../runbooks/dr_validation_runbook.md) and validate each relevant row above. A checksum or process exit alone cannot demonstrate successful recovery.
4. Compare the restored mission, exported files and evidence with the source record. Report elapsed time, missing records and the newest recovered timestamp. Keep the original deployment intact until the reviewer accepts the rehearsal.

## Uninstall choices

The [Windows installer](../../apps/mission-control/build/installer.nsh) defaults to **Keep my data (recommended)**. The normal removal path removes containers while keeping volumes. **Remove everything** requests a purge of volumes and application data. Treat this as destructive. The [maintenance helper](../../apps/mission-control/electron/maintenance.ts) can report incomplete cleanup even when the shell is removed. Confirm retained data on a separate profile before relying on reinstall behavior. No restore or uninstall was performed for this review.
