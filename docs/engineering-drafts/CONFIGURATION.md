# Configuration guide for operators

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Draft
Audience: Installers, deployment engineers and support teams

[Document ID TF-23-002](../MASTER_INDEX.md#section-23)

[Reader guide](README.md) · [Work plan](../ENTERPRISE_DOCUMENTATION_PLAN.md) | Applies to 2.5.0 at `4af89844`

Choose the deployment first. A checkout, an installed Windows app and a developer web server can each read different settings. If a change appears to have no effect, identify the process that owns the setting before editing another file.

[Variable index](ENVIRONMENT.md) · [Settings reference](../SETTINGS_REFERENCE.md) · [Symptoms and fixes](TROUBLESHOOTING.md)

## Find the source of a value

| Question | Read first | Verify without disclosing values |
|---|---|---|
| Which desktop instance? | [Desktop startup](../../apps/mission-control/electron/main.ts) selects a user profile, backend environment and embedded port. | Match the OS account, application version and tray instance. The installed stack uses project `thefactory-app`. |
| Which Compose project? | [Launch guide](../setup/04-launch-and-verify-stack.md) and the actual project name, environment file and overlays used to start it. | Compare the project and published ports. A working source checkout does not identify the installed app. |
| Does the service receive the value? | [Base Compose](../../deploy/docker-compose.yaml) and the selected override files. | A substitution in a port mapping affects the host. An environment entry affects the named service. Some build parameters apply only during packaging. |
| Which model is used? | **Settings → Primary LLM Provider** and **API Key Vault Slots**. | Compare the requested preset, saved overrides and the model reported on a new approved request. Deterministic work has no model charge. |
| Is this a program fallback? | [Orchestrator settings](../../services/orchestrator/orchestrator/settings.py) and [provider config](../../services/orchestrator/orchestrator/llm_delegation/config.py). | Check whether the value is absent, explicitly empty or supplied by deployment configuration. |

For a source deployment, validate the checkout from its root after following [secret initialization](../setup/02-environment-and-secrets.md). Run the commands locally. Do not share the environment file, rendered Compose configuration or unfiltered diagnostic output.

```powershell
.\.venv\Scripts\python.exe scripts/check_env.py
docker compose --env-file .env -f deploy/docker-compose.yaml config --quiet
docker compose --env-file .env -f deploy/docker-compose.yaml config --services
```

Stop on a nonzero exit. Include the same override files and profile used at launch when checking a dedicated stack. These checks validate inputs and list service names. They do not test credentials or confirm that containers are running.

## High-impact settings

| Setting | Reviewed behavior | Operator decision |
|---|---|---|
| `MISSION_CONTROL_HOST_BIND`, `MISSION_CONTROL_HOST_PORT` | Example web binding is 127.0.0.1 on 3100. The desktop shell selects a separate port. | Confirm which console you are using. Keep a local evaluation on loopback. |
| `OPERATOR_SESSION_BYPASS`, `MISSION_CONTROL_BYPASS_AUTH` | Base Compose supplies the former with a true fallback. The session helper recognizes both. | Establish the intended sign-in policy and test it separately from gateway access. |
| `AUTH_MODE`, `GATEWAY_ADMIN_BYPASS` | The sample uses api_key and false. | Verify actual authorization before adding another user or integration. |
| `PGBOUNCER_HOST_PORT` | Example 5432, base fallback 5434. Direct PostgreSQL host port is normally 5433. | Check whether a client expects pooled or direct database access. |
| `LLM_PROVIDER`, `GEMINI_MODEL` | The sample selects Gemini with the tiered preset. | Compare actual calls with the role plan. Confirm provider availability and pricing independently. |
| `KNOWLEDGE_EMBEDDING_PROVIDER` | Example selects Gemini. Base Compose falls back to deterministic without an override. | Decide independently where indexed text can go. Confirm model and vector dimensions before changing an existing index. |
| `MAX_PARALLEL_SLICE_WORKERS` | Example cap is 3. Ready work, dependencies and throttling can reduce concurrency. | Diagnose the critical path before raising a limit. A cap is not a target. |
| `RQCA_AGENT_ENABLED`, `RQCA_ENFORCEMENT_ENABLED` | Both true in the example. | Identify whether the check ran and whether the verdict blocked delivery. Preserve failed evidence. |
| `VISUAL_QC_ENABLED`, `VISUAL_QC_ENFORCEMENT_ENABLED` | Example enables visual QC and leaves separate enforcement false. | Inspect the report and actual build-tier behavior before accepting the visual result. |
| `SECURITY_ENGINEERING_ENABLED`, `SECURITY_QC_ENFORCEMENT_ENABLED` | Example enables security engineering and leaves separate QC enforcement false. | Identify the controlling gate and open findings. A generated spec alone cannot approve delivery. |
| `EVENT_DRIVEN_CONTROL_PLANE_ENABLED` | Example false. The consumed Delta verdict requirement depends on this switch. | Check the deployed value before diagnosing a missing audit event. |
| `FACTORY_POSTGRES_CERTS`, `FACTORY_REDIS_CERTS` | The CLI defaults to the respective `deploy/.local` subdirectories. [Electron](../../apps/mission-control/electron/tls-certs.ts) supplies paths below the user profile's `tls` directory. | Check both read-only mounts and the active Compose project. Preserve private keys outside support bundles. |
| `KNOWLEDGE_PACKS_ENABLED`, `KNOWLEDGE_PACKS_DIR` | The [settings reader](../../services/orchestrator/orchestrator/settings.py) defaults to true and `knowledge/packs`. Base Compose does not forward these names. | Confirm contents in the running image and check approval and publication status. |
| `KNOWLEDGE_PACKS_EXTRA_DIR` | Base Compose supplies `/data/knowledge-packs`. The settings reader outside Compose defaults to an empty path. | Verify the mounted directory, permissions and backup plan before staging an import. |

## Settings that need an explicit deployment check

The [index](ENVIRONMENT.md) distinguishes code lookups from Compose substitutions. The base stack forwards research mode and grounding settings. Expanded-role switches, requirement enforcement, fallback policy and the local inference endpoint require checking how the consuming process receives them.

- **Expanded roles.** `EXPANDED_ROSTER_ENABLED` and `POD_E_LEGACY_ANALYSIS_ENABLED` default to true in the reader. `EXPANDED_ROLES_LLM_ENABLED` defaults to false. Enterprise planning can request model assistance independently. Check [actual activation](ACTIVATION.md).
- **Validation.** `REQUIREMENT_VALIDATION_ENFORCEMENT_ENABLED` defaults to false. The enterprise tier can still block a failing validation report. Warnings and missing criteria need separate review.
- **Research.** The example sets `RESEARCH_MODE=offline`. Base Compose forwards the mode with a blank fallback and `GEMINI_GROUNDING_ENABLED` with a true fallback. Explicit `RESEARCH_MODE=offline` disables standards web fetches and Gemini search grounding. Invalid nonempty modes also disable both. Restricted, standard and enterprise permit catalog reference fetches. If the mode is absent or blank, `STANDARDS_WEB_RESEARCH_ENABLED` selects restricted or offline for standards, and Gemini retains its separate per-call setting. `GEMINI_GROUNDING_ENABLED=false` always disables Gemini search. These controls do not disable model API calls.
- **Fallback.** `MISSION_FALLBACK_POLICY` accepts auto, block, warn or allow. Auto resolves to block for production, prod and staging, and warn otherwise. Review the result source before claiming a provider succeeded.
- **Local inference.** `OLLAMA_BASE_URL` falls back to localhost on port 11434 in the provider reader. Inside a container, localhost refers to that container. Verify endpoint reachability from the actual caller and review [other outbound paths](DATA_FLOWS.md#network-destinations-to-inventory). The installer wizard currently asks for a supported provider key.

## Change and rollback record

For each change record the deployment identity, key name, previous source, intended behavior, affected services and verification method. Keep any secret value in its approved store. On a separate profile, compare readiness, a relevant workflow and its evidence with the prior behavior. Restore the previous configuration through the same source if verification fails. Do not recreate services or rotate credentials during an active mission merely to test a theory.
