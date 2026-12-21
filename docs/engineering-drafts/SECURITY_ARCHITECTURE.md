# Security architecture and deployment review

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Draft
Audience: Technical evaluators, platform operators and application engineers

[Document ID TF-13-005](../MASTER_INDEX.md#section-13)

[Reader guide](README.md) · [Work plan](../ENTERPRISE_DOCUMENTATION_PLAN.md) | Applies to 2.5.0 at `4af89844`

## Decide whether a project belongs on this installation

Before importing source, identify the operator, deployment profile, allowed network destinations and where the project can be stored. For an initial evaluation, use a disposable repository with synthetic data. Defer private source until the owner has verified those four boundaries. This review describes the checked-in implementation. It does not attest to the settings of an installed machine.

| Decision | Evidence to obtain | If evidence is missing |
|---|---|---|
| Who can access the console? | Effective host binding, session mode, desktop identity path and gateway authorization mode | Keep the deployment local and restrict the evaluation to synthetic input. |
| Where can content go? | Approved provider, embedding, research, repository and update destinations plus a network observation for the candidate | Do not describe the workflow as offline. |
| Who can read credentials? | Vault backend, service identities, Redis access and backup access policy | Resolve storage ownership before adding shared keys. |
| What can execute? | Runner image, mount policy, resource limits and a recorded test outcome | Mark execution coverage unknown. |
| Can the export be used? | Final workspace revision, tested artifact digest, exception list and reviewed archive contents | Hold the export for review. |

## Entry points and authority

The [source Compose file](../../deploy/docker-compose.yaml) defaults the Mission Control host binding to loopback and supplies `OPERATOR_SESSION_BYPASS` with a fallback of true. A sign-in prompt is therefore not guaranteed. The [session helper](../../apps/mission-control/app/lib/server/operator-session.ts) recognizes both `MISSION_CONTROL_BYPASS_AUTH` and `OPERATOR_SESSION_BYPASS`. The [request proxy](../../apps/mission-control/proxy.ts) also considers the desktop token when applying host checks. Review each effective mode separately.

For shared deployments, explicitly disable both session bypass flags. Verify the intended authentication policy in the deployed environment before onboarding users. Document the expected behavior of signed-out and authorized sessions using a test profile. Include the gateway in that review. For example, the [PM route](../../apps/mission-control/app/api/pm/feature-contract/route.ts) checks a session and the [gateway router](../../services/api-gateway/api_gateway/routers/missions.py) separately requires mutation access. A working browser session alone says little about other integrations.

## Two credential lifetimes

| Layer | Source behavior | Operational consequence |
|---|---|---|
| Saved Mission Control slots | [Vault selection](../../apps/mission-control/app/lib/server/vault.ts) prefers configured HashiCorp Vault, then local encrypted storage with a valid key, then volatile memory. | Record the backend name. Verify persistence with a disposable credential in a separate profile. A successful save can be temporary. |
| Mission-scoped provider values | [Gateway intake](../../services/api-gateway/api_gateway/main.py) separates the vault field from ordinary metadata. [Mission vault](../../shared_runtime/mission_vault.py) serializes the credential dictionary to Redis and sets a 72-hour expiry. Reading an existing record refreshes the timer. | Treat Redis and its copies as sensitive. The timer measures time since refresh. It is not a guaranteed deletion deadline after launch or completion. |

The slot backend and the mission store are separate. Do not infer that a Redis value has the same storage protection as a local encrypted slot. The mission loader can return an empty dictionary on absence or a read error. If a resumed task lacks credentials, check store availability and the intended provider before authorizing another call. Never copy a key into a project file, prompt, screenshot or diagnostic ticket.

For a suspected exposure, stop sharing the affected artifacts, inform the credential owner, rotate the affected credential through the provider's approved process and review saved slots, active missions and retained copies. A provider-side rotation and removal of local material are separate actions.

## Transport and service boundaries

The [base Compose configuration](../../deploy/docker-compose.yaml) defines separate database connections. Record the effective routing and certificate mounts for the selected overlays.

| Connection | Source configuration | What to confirm before accepting a deployment |
|---|---|---|
| Orchestrator to PgBouncer | `POSTGRES_URL` selects `sslmode=disable` on the internal network. | This segment uses plaintext. Assess who can access the network and whether policy permits this hop. |
| PgBouncer to PostgreSQL | `SERVER_TLS_SSLMODE=verify-full` with the mounted CA. | Verify the upstream server identity and current certificate chain. This setting covers only the upstream hop. |
| Migration client to PostgreSQL | `MIGRATION_POSTGRES_URL` goes directly to PostgreSQL with `sslmode=verify-full`. | Check the migration identity and mount independently of the pool. |
| Redis clients | The base orchestrator URL uses `rediss` and requires the mounted CA. | Verify the effective URL and trust material for each enabled client. |

The [vault test route](../../apps/mission-control/app/api/vault/test/route.ts) performs a format check before provider verification. A provider test can initiate a real outbound request and incur charges. Review the result label. Format-only and unavailable outcomes leave provider acceptance unverified.

## Generated-code execution

```mermaid
flowchart TD
  O["Orchestrator"] -->|"Execution request"| R["Sandbox runner"]
  R -->|"Docker client"| P["Docker socket proxy"]
  P -->|"Host socket"| D["Docker daemon"]
  D --> T["Temporary test container"]
  W["Staged workspace"] -->|"Read-only source"| T
  T -->|"Test result via runner"| O
```

In the reviewed [Compose service definitions](../../deploy/docker-compose.yaml), **docker-proxy** mounts the host socket. **sandbox-runner** points its Docker client at the proxy on the internal network. The orchestrator is configured to use the runner endpoint. Some nearby comments describe a direct runner mount. Use the effective service definitions when drawing a deployment diagram, and check overrides before making claims about a running installation.

The [runner](../../services/orchestrator/orchestrator/sandbox_runner.py) handles internal authorization. The [execution policy](../../services/orchestrator/orchestrator/sandbox_exec.py) specifies a non-root user, no container networking, dropped capabilities, no new privileges, CPU and process limits, a read-only filesystem and temporary writable space. Review the actual runner and image used for each test. A network restriction on the test container does not cover the orchestrator, dependency preparation, image pulls or other services.

## Input, output and assurance

- **Incoming source.** The [ZIP workspace reader](../../services/orchestrator/orchestrator/workspace.py) checks archive entries, validates names, rejects symbolic links and applies size limits. Separately review which files are in scope. A valid archive may contain data the operator did not intend to submit.
- **Model requests.** The [provider wrapper](../../services/orchestrator/orchestrator/llm_delegation/providers.py) calls [PII filtering](../../shared_runtime/pii_guard.py) on prompt text. This is a specific processing step. Attachments, source archives, stored outputs, telemetry and every other outbound channel require their own review.
- **Generated software.** An agent's security analysis concerns the generated project. It cannot certify the host platform. The privacy reviewer returns `NOT_EXECUTED` on an empty file set. For a partial set, identify which files the reviewer actually inspected. See [agent report interpretation](ACTIVATION.md#empty-input-control).
- **Release.** Compare the downloaded ZIP with the tested revision and inspect the actual content before circulating it. Keep reports, workspace backups and screenshots within the same handling boundary as the source until reviewed.

## Release integrity and retained audit evidence

The [release workflow](../../.github/workflows/ci.yml) includes Cosign signing and verification of a release manifest and software bill of materials (SBOM). Check the actual run, signing identity and matching artifacts for the release under review. A signature on theFactory's release SBOM does not attest to an individual generated project. Request project-specific evidence tied to the delivered revision.

The [audit migration](../../services/orchestrator/orchestrator/migrations/V009_immutable_audit.sql) attempts to revoke DELETE on three audit tables from the migration's current user. Insufficient permissions can leave this change unapplied. Confirm effective application grants with the database administrator and review privileged retention separately. Verify the recorded event chain for the selected mission before relying on it as evidence.

## Evidence for a technical evaluation

Record candidate version, deployment profile, reviewer, date and sanitized observations. Include the [data-flow inventory](DATA_FLOWS.md), [health and recovery checks](OPERATIONS.md) and [qualification worksheet](QUALIFICATION.md). Existing test sources include [mission credentials](../../tests/services/test_mission_vault.py), [PII handling](../../tests/services/test_pii_guard.py), [remote sandbox execution](../../tests/services/test_sandbox_remote_unit.py) and [workspace containment](../../tests/services/test_sandbox_workspace_containment.py). These references describe where to obtain evidence. They do not record a test run.
