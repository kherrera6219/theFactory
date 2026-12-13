# Step 07 — Verification Gates, CI Checks and Troubleshooting

Document version: 2026.12.12  
Last updated: 2026-12-12  
Status: Canonical  
Audience: Developers, QA engineers, DevOps, and release reviewers

Use this reference after completing setup (or before opening any Pull Request) to run every repository quality gate cleanly and resolve common setup or runtime issues.

---

## 1. Complete Enterprise Verification Suite

Run all checks from the repository root with `.venv` active (all commands below must exit `0`):

### Backend Lint, Documentation, Schema & OpenAPI Checks
```powershell
.\.venv\Scripts\python -m ruff check services shared_runtime tests scripts
.\.venv\Scripts\python scripts/validate_documentation.py
.\.venv\Scripts\python scripts/generate_language_maturity.py --check
.\.venv\Scripts\python scripts/export_openapi.py --check
.\.venv\Scripts\python scripts/validate_schemas.py
.\.venv\Scripts\python scripts/verify_sandbox_images.py
.\.venv\Scripts\python scripts/production_review_audit.py
```

### Offline Unit & Contract Test Suite (`pytest`)
> **Important:** When running offline unit tests on a workstation where the desktop or Docker stack is also running, set `LIVE_GATEWAY_URL=http://127.0.0.1:1` and `LIVE_ORCHESTRATOR_URL=http://127.0.0.1:1` so live-stack smoke tests skip safely instead of triggering real paid missions against your local containers:

```powershell
$env:LIVE_GATEWAY_URL = "http://127.0.0.1:1"
$env:LIVE_ORCHESTRATOR_URL = "http://127.0.0.1:1"
$env:KNOWLEDGE_EMBEDDING_PROVIDER = "none"
$env:GEMINI_API_KEY = ""
.\.venv\Scripts\python -m pytest --cov=services --cov=shared_runtime --cov-fail-under=80 -q --tb=short
```

### Mission Control UI Type Check, Unit Tests & Playwright E2E
```powershell
npm --prefix apps/mission-control run lint
npm --prefix apps/mission-control run test
npm --prefix apps/mission-control run test:e2e
```

See [`../TESTING_QUALITY_GATES.md`](../TESTING_QUALITY_GATES.md) for per-module coverage floors (`80%` global, `90%`–`100%` critical security/protocol modules) and Playwright Electron E2E instructions.

---

## 2. Troubleshooting Matrix

| Symptom | Root Cause | Resolution |
|---|---|---|
| `scripts/check_env.py` fails on `#` comment | Inline `#` comment on a `.env` value line | Move the `#` comment onto its own line **above** the `KEY=value` assignment |
| `orchestrator` or `postgres` fails TLS handshake | Missing or stale `deploy/.local/{postgres,redis}-certs` | Re-run `.\scripts\generate_dev_tls_certs.ps1 -Force` (or `make tls-certs`) and restart `postgres`, `pgbouncer`, `redis` |
| Mission Control Settings vault keys vanish on restart | `MISSION_CONTROL_ADMIN_KEY` is not 64 hex chars | Replace with `New-Hex32` / `openssl rand -hex 32` (exact 64 hex chars required for AES-256-GCM persistence) |
| Runtime QC returns `DRY_RUN: Docker not available` | Sandbox images missing or `SANDBOX_WORKSPACE_HOST_ROOT=` set empty | Build all 10 images (Step 03) and ensure `SANDBOX_WORKSPACE_HOST_ROOT` is **commented out** in `.env` unless set to an absolute host path |
| API calls return `HTTP 421` or `403` on non-localhost hostname | DNS-rebinding & CSRF guard in `apps/mission-control/proxy.ts` | Access via `http://localhost:3100` / `127.0.0.1:3100` or add your hostname to `MISSION_CONTROL_ALLOWED_HOSTS` |
| Mission stalls in `VERIFIED` (`Blocked: Spend cap`) | Multi-slice build exceeded initial 4× quote | Open Mission Detail and click **Continue mission** in `CostPanel` (`POST /v1/missions/{id}/continue-spend`) |
| Mission stalls in `VERIFIED` (`Blocked: Runtime QC` / `Preservation`) | Genuine operator decision or exhausted repairs | Open `/missions/detail` and click **Resolve in PM Chat (Choose Options)** (routes to `/chat?resolveBlockedMissionId=<id>`) or **Auto-Research & Fix Now** |
| Hard `429` Quota failure (`exceeded its monthly spending cap`) | Provider billing/project cap reached | Raise the cap in Google AI Studio / OpenAI / Anthropic, or switch to another provider / local Ollama in Settings |
| Need an offline bundle for support diagnostics | Gather logs/health cleanly | Click **Generate Diagnostics Bundle** in Settings (`POST /v1/maintenance/diagnostics` or offline Electron diagnostics in `%APPDATA%`) |

---

## 3. Useful Everyday Shortcuts (`Makefile`)

| Command | Action |
|---|---|
| `make up-condensed` | Check `.env`, verify TLS & sandbox images, start Condensed stack |
| `make down-condensed` | Stop Condensed stack safely (preserves all DB & vault volumes) |
| `make topology` | Inspect active topology and matching commands |
| `make validate` | Run full Ruff + docs + OpenAPI + schema + pytest + Mission Control gate |
| `make openapi` | Regenerate `docs/openapi/{api-gateway,orchestrator}.v1.json` after route edits |
| `make sandbox-images` | Rebuild all 10 digest-pinned offline test runner images |

---

**Back to:** [theFactory Enterprise Setup Overview](README.md) · [Documentation Index](../DOCUMENTATION_INDEX.md)
