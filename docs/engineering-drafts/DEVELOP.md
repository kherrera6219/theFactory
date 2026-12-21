# Developer onboarding and request trace

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Draft
Audience: Contributors and API integrators

[Document ID TF-11-005](../MASTER_INDEX.md#section-11)

[Reader guide](README.md) · [Work plan](../ENTERPRISE_DOCUMENTATION_PLAN.md) | Applies to 2.5.0 at `4af89844`

## Get oriented

Start with the [contributor guide](../../CONTRIBUTING.md), [project instructions](../../AGENTS.md) and [current handoff](../HANDOFF_CURRENT.md). Keep the operator UI, gateway boundary and orchestration policy distinct when tracing behavior. Record your revision before comparing results. Avoid sharing the live benchmark environment.

For source development follow [prerequisites](../setup/01-prerequisites-and-clone.md). The [Python configuration](../../pyproject.toml) requires Python 3.11 or newer. The setup guide targets 3.11–3.13, Node 22+ and npm 10+. From a clean checkout in PowerShell, prepare the dependencies before running focused tests.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt -r services/api-gateway/requirements.txt -r services/orchestrator/requirements.txt
npm --prefix apps/mission-control ci
```

If Windows opens the Store or reports an inaccessible alias, check `Get-Command python` and `py -0p`. Choose an installed supported interpreter. Use the project interpreter for subsequent checks. For a running stack continue with [environment and startup](INSTALL.md#source-checkout).

## Trace an example without submitting a mission

Suppose a PM request contains the following JSON.

```json
{"prompt":"Build a CLI that prints minutes as hours and minutes."}
```

1. The [Mission Control POST handler](../../apps/mission-control/app/api/pm/feature-contract/route.ts) at `/api/pm/feature-contract` checks the operator session, parses the object and reads `prompt` or `request`. Invalid JSON and a trimmed prompt shorter than three characters return 400 after authorization.
2. The [gateway mission router](../../services/api-gateway/api_gateway/routers/missions.py) receives `POST /v1/pm/feature-contract`, checks mutation access and forwards the normalized prompt. Use the documented external interface for integrations. Keep internal credentials on the server.
3. The [orchestrator route](../../services/orchestrator/orchestrator/routes/internal.py) handles `POST /internal/pm/feature-contract`. Its result includes `feature_contract`, `mission_charter`, `source`, `model_provider` and `model`. A charter construction ValueError maps to 422 at this layer. Inspect the actual upstream response before attributing a client error to the model.
4. Compare the returned contract with the request. Check whether the recorded source indicates fallback. This endpoint prepares scope. The operator still approves the SOW separately.

Compare the [gateway contract](../openapi/api-gateway.v1.json) and [orchestrator contract](../openapi/orchestrator.v1.json) before changing the request. Both include PM contract creation, QC resolution and spend continuation. The browser handler adds its own session and input checks.

For a failed trace, capture route, status, revision and a redacted error. Never paste a full request containing customer source or credentials into a ticket. See the [API integration guide](../API_INTEGRATION_GUIDE.md) for authentication and other routes.

## Pick an extension point

| Proposed change | Read together | Review question |
|---|---|---|
| Add a role | [Registry](../../services/orchestrator/orchestrator/agent_registry.py), [personas](../../services/orchestrator/orchestrator/agent_personas.py), [activation](../../services/orchestrator/orchestrator/expanded_roles.py) | Can an unrelated mission finish without activating it? |
| Add a language | Registry aliases, [language maturity](../LANGUAGE_MATURITY.md), [sandbox images](../../deploy/sandbox-images/README.md) | Does a real program execute or is only syntax checked? |
| Add a provider | [Integration map](../../services/orchestrator/orchestrator/agent_integrations.py), [cost ledger](../../services/orchestrator/orchestrator/llm_cost_ledger.py), [settings](../SETTINGS_REFERENCE.md) | Do override, missing key, metering and error paths agree? |
| Change a QC decision | [Runtime phases](../../services/orchestrator/orchestrator/mission_flow_v2/phases_runtime.py), [lifecycle](../../services/orchestrator/orchestrator/mission_flow_v2/lifecycle.py) | Does a missing verdict remain distinct from a failing test and an authorized skip? |

## Choose checks by scope

Use an isolated checkout. Review test markers and configuration before running anything that can reach a provider. These are examples for future contributors, not a report of passing tests.

```powershell
.\.venv\Scripts\python.exe -m pytest --collect-only -q tests services/orchestrator/tests
.\.venv\Scripts\python.exe -m pytest -q tests/services/test_agent_personas_registry.py services/orchestrator/tests/test_v240_expanded_70_agent_roster.py
.\.venv\Scripts\python.exe -m pytest -q tests/services/test_mission_flow_v2_phases_runtime.py
npm --prefix apps/mission-control run lint
npm --prefix apps/mission-control run test
```

[Pytest configuration](../../pyproject.toml) includes both `tests` and `services/orchestrator/tests`. When supplying paths explicitly, include both roots for full discovery. The [unit fixture](../../conftest.py) clears selected provider keys and restricts Python socket resolution and connections during ordinary tests. Use an isolated credential-free environment with outbound access blocked for release checks. Collection, subprocesses and loopback services fall outside that fixture. Collection lists cases without demonstrating a pass. The frontend [lint script](../../apps/mission-control/package.json) runs `tsc --noEmit`. Record it as type checking. Consult [quality gates](../TESTING_QUALITY_GATES.md) for the full release procedure.
