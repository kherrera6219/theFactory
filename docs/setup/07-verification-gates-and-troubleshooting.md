# Step 07 — Verification Gates, CI Checks and Troubleshooting

Document version: 2026.12.20
Last updated: 2026-12-20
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

### Backend test discovery and execution

Use an isolated checkout with no live credentials or connections to an active deployment. First collect both test roots. Review live markers, external dependencies and any integration tests before choosing suites to execute. A collection result is not a test pass.

```powershell
.\.venv\Scripts\python.exe -m pytest --collect-only -q tests services/orchestrator/tests
```

For the full suite in a prepared test environment, use both paths explicitly. Review the [contributor checks](../engineering-drafts/DEVELOP.md#choose-checks-by-scope) for smaller runs.

```powershell
.\.venv\Scripts\python.exe -m pytest tests services/orchestrator/tests --cov=services --cov=shared_runtime --cov-fail-under=80 -q --tb=short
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

For additional cases and evidence to collect, see the [troubleshooting manual](../engineering-drafts/TROUBLESHOOTING.md).

| Symptom | Possible cause | Next check |
|---|---|---|
| `scripts/check_env.py` fails on `#` comment | Inline `#` comment on a `.env` value line | Move the `#` comment onto its own line **above** the `KEY=value` assignment |
| TLS handshake fails | Certificate, address or trust configuration mismatch | Check the failing service, configured hostname and certificate paths before any rotation. Preserve recovery material. |
| Saved slots vanish on restart | Volatile backend or different profile | Verify user profile and backend in the [credential guide](../engineering-drafts/SECURITY_ARCHITECTURE.md#two-credential-lifetimes). Do not replace an existing encryption key as a diagnostic. |
| Runtime QC returns `DRY_RUN: Docker not available` | Sandbox images missing or `SANDBOX_WORKSPACE_HOST_ROOT=` set empty | Build all 12 images (Step 03) and ensure `SANDBOX_WORKSPACE_HOST_ROOT` is **commented out** in `.env` unless set to an absolute host path |
| API calls return `HTTP 421` or `403` on non-localhost hostname | DNS-rebinding & CSRF guard in `apps/mission-control/proxy.ts` | Access via `http://localhost:3100` / `127.0.0.1:3100` or add your hostname to `MISSION_CONTROL_ALLOWED_HOSTS` |
| Spend cap reached | Mission spend needs a decision | Review the remaining scope and authorize any extension explicitly. |
| Mission stalls in `VERIFIED` (`Blocked: Runtime QC` / `Preservation`) | Genuine operator decision or exhausted repairs | Open `/missions/detail` and click **Resolve in PM Chat (Choose Options)** (routes to `/chat?resolveBlockedMissionId=<id>`) or **Auto-Research & Fix Now** |
| Provider returns HTTP 429 | Rate limit or quota | Check the response category, cooldown and authorized spend before retrying. |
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
| `make sandbox-images` | Rebuild the 12 sandbox images |

---

**Back to:** [theFactory Enterprise Setup Overview](README.md) · [Documentation Index](../DOCUMENTATION_INDEX.md)
