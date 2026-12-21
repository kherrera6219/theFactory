# Getting Started

Document version: 2026.12.20
Last updated: 2026-12-20
Status: Canonical  
Audience: Operators and developers

[Choose an installation path](../engineering-drafts/INSTALL.md) · [Run a worked example](../engineering-drafts/OPERATE.md)

> **Full Step-by-Step GitHub Setup Guide:** If setting up from a fresh clone, start at [`../setup/README.md`](../setup/README.md).

## Who This Is For

This guide is for operators and developers using Mission Control to submit, review, and monitor missions in `theFactory`.

## Prerequisites

- Docker Desktop with Compose support
- Python 3.11 or newer
- Node.js 20 or newer
- a populated `.env` file derived from [`.env.example`](../../.env.example)

## Start The Stack

From the repository root:

```powershell
docker compose -f deploy/docker-compose.yaml up -d
```

Mission Control runs at `http://localhost:3100` in the Docker stack.

If you run the Next.js app directly with `npm run dev`, Mission Control runs at `http://localhost:3000`.

The API Gateway runs at `http://localhost:8100`.

## First Success Path

1. Open Mission Control at `http://localhost:3100`.
2. Unlock Mission Control with `MISSION_CONTROL_ADMIN_KEY`.
3. Visit `Settings` to choose your routing mode (`Gemini 4 Tiered` default across `Carbon` / `Neon` / `Hydrogen`, or single-model pins) and load/test provider credentials.
4. Open `Chat`. Describe new work, or attach a ZIP / image diagram / PDF to create, import, port, or update software.
5. Review the Statement of Work: out of scope, deliverables, maturity tier badge, and the factory token-spend range + 4× cap. Accept the SOW before the factory starts.
6. `Repo Import` (`/repo`) accepts ZIP upload, Local Folder, or Git URL with signed approval handoff into PM SOW (`Draft SOW with PM`).
7. Watch `Missions`. `COMPLETE` means QC passed. If a build stops in `VERIFIED` requiring operator input, click **Resolve in PM Chat (Choose Options)** (`/chat?resolveBlockedMissionId=<id>`) or **Auto-Research & Fix Now**.
8. Download deliverables (`.zip`, `.patch`, or `ECDSA-P256-SHA256`-signed CycloneDX SBOM) or open the exported workspace under `output/<mission_id>/` (or `%APPDATA%\theFactory Mission Control\output\<mission_id>\` on desktop).

## Main Screens

LogicNodes and Builder are no longer in the sidebar: LogicNodes opens from a mission's detail page when that mission has extracted nodes, and Chat replaces Builder.


- `Home`: mission counts, missions that need attention (blocked or failed, with the reason), and runtime health
- `Chat`: PM-driven SOW — create, import, port, or update; accept the bid before start
- `Missions`: recent missions and mission state transitions
- `Agents`: live roster, workload, and heartbeat telemetry
- `Mission History`: every mission, filterable by In progress / Blocked / Complete / Failed
- `Performance`: delivery rate, durations, slowest steps, and LLM spend
- `Protocol Bus`: protocol traffic and live event inspection
- `Databases`: optional data-plane adapter health and summary
- `Repo Import`: grounded GitHub review and launch flow
- `Settings`: preferences, vault slots, and integration state

## Grounded Review Flows

The repository review flow is gated before mission execution (Chat's SOW acceptance is the gate for new work):

- `Repo review`: fetches selected GitHub files, builds a grounded source bundle, and produces a review fingerprint

It requires an active operator session and a durable approval record before the final mission launch step. Mission Control re-validates the stored approval receipt immediately before launch and rejects expired or tampered approvals.

## Troubleshooting

- If Mission Control loads but data panels fail, check `http://localhost:8100/health`.
- If agent or mission live updates stall, verify the gateway SSE endpoint at `http://localhost:8100/v1/stream/state`.
- If review flows fail, confirm required API keys are present in `Settings`.
- If Mission Control cannot be unlocked, confirm `MISSION_CONTROL_ADMIN_KEY` and `MISSION_CONTROL_SESSION_SECRET` are set for the Mission Control process.
- If review approvals fail, confirm `ORCHESTRATOR_INTERNAL_BASE_URL`, `INTERNAL_SERVICE_API_KEY`, and `APPROVAL_HMAC_SECRET` are set for Mission Control.
- If scripted vault access fails, confirm the request includes `x-vault-admin-key` and that `VAULT_ADMIN_KEY` is configured.
- If startup fails after the recent auth hardening changes, confirm service API keys are explicitly set in your environment instead of relying on Compose fallbacks.
- If a source-bundle mission remains `VERIFIED` and does not advance to `COMPLETE`, inspect the mission detail `Build Artifacts` section or call `GET /v1/missions/{mission_id}/build-artifacts` to confirm packaging status.

## Next References

- Architecture overview: [../ARCHITECTURE.md](../ARCHITECTURE.md)
- Runtime status: [../IMPLEMENTATION_STATUS.md](../IMPLEMENTATION_STATUS.md)
- Developer onboarding: [../DEVELOPER_ONBOARDING_GUIDE.md](../DEVELOPER_ONBOARDING_GUIDE.md)
- Operations runbook: [../OPERATIONS_RUNBOOK.md](../OPERATIONS_RUNBOOK.md)
