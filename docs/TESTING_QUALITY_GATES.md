# Testing & Quality Gates

Document version: 2026.12.28
Last updated: 2026-12-28
Status: Canonical  
Audience: Operators, developers, maintainers, and auditors

## Table of Contents

- [Test Pyramid](#test-pyramid)
- [Running Tests](#running-tests)
- [Coverage Policy](#coverage-policy)
- [Core Module Gates (100%)](#core-module-gates-100)
- [Frontend Testing](#frontend-testing)
- [Security & SAST](#security--sast)
- [Production Audit (23 checks)](#production-audit-23-checks)
- [Release Promotion Gate](#release-promotion-gate)
- [Reliability Qualification](#reliability-qualification)
- [CI Pipeline Overview](#ci-pipeline-overview)

---

## Test Pyramid

```
        ┌──────────────────────────┐
        │   E2E (Playwright)       │  49 tests — 18 WCAG 2.1 AA routes,
        │   + Lighthouse CI >=95   │  open CommandPalette, keyboard/RTL/reduced-motion
        └──────────────────────────┘
       ┌──────────────────────────────┐
       │  Integration, Chaos & Load   │  Live mission flow, Neo4j/SeaweedFS disruption,
       │  (skip-safe when offline)    │  tests/chaos/, sustained load harness
       └──────────────────────────────┘
      ┌─────────────────────────────────┐
      │  Frontend Unit Tests (Vitest)   │  688 tests (101 files) — API routes, hooks,
      │  94.52% L / 84.40% B            │  Electron modules, i18n, vault, helpers
      └─────────────────────────────────┘
     ┌────────────────────────────────────────┐
     │  Backend Unit & Service Tests (pytest) │  3,772 passed, 9 skipped — 93.20% L /
     │  AST mutation gate >=80% (10 targets)  │  82.08% B / 90.59% M (8/8 pkg, 82/82 mod)
     └────────────────────────────────────────┘
```

---

## Running Tests

### Backend Tests

```bash
# Full suite with coverage (recommended before any commit)
make test

# Fast (no coverage)
make test-fast

# Specific service
python -m pytest tests/services/test_api_gateway_unit.py -q

# Specific test file
python -m pytest tests/services/test_language_extractor.py -v

# Live integration (skips safely when stack is offline)
python -m pytest tests/services/test_live_mission_flow_integration.py -q

# End-state live proof (requires stack; stop Mission Control first to avoid 429)
python scripts/prove_end_state_live.py

# Extended live tests (Neo4j/object-store disruption recovery)
LIVE_ENABLE_DISRUPTION_TESTS=true make test-live-extended
```

### Frontend Tests

```bash
# Lint + unit tests
make test-ui

# E2E regression suite (requires running stack at localhost:8100 + localhost:3100)
make test-ui-e2e

# Focused AI evaluation gate
make eval-ai

# Direct commands
cd apps/mission-control
npm run lint
npm run test        # Vitest
npm run test:e2e    # Playwright
```

---

## Coverage Policy

### Global Gate

```
services/ + shared_runtime
  line coverage     ≥ 85%
  branch coverage   ≥ 80%
  mixed line+branch ≥ 85%
  package floor     ≥ 80% (8/8 packages)
  module floor      ≥ 80% (82/82 gated modules)
```

The mixed number is not the only story: CI prints line, branch, mixed,
package, and per-module floors separately so a high mixed score cannot hide
weak branch or package coverage.

Enforced by:
- `make test` — `pytest --cov-fail-under=80` plus `check_coverage_thresholds.py`
- `ci.yml` — `Test with Coverage` step (`--line-threshold 85 --branch-threshold 80 --mixed-threshold 85 --package-threshold 80`)

A red suite invalidates the coverage number. `pytest` must exit 0.

**Latest `v3.0.0` sweep (2026-12-27):** line **93.20%**, branch **82.08%**,
mixed **90.59%** across **3,772 passed, 9 skipped** (`3,781` total), with
**0** production `.py` files below 80%, **8/8** package floors `>= 80%`, and
**82/82** per-module floors `>= 80%`. Critical-module mutation resistance is
guarded by the stdlib AST mutation gate (`scripts/run_mutation_check.py`,
`>= 80%` across **10** critical targets). The checker **fails line <85% or branch <80% even
when mixed is above 85%** (`test_line_floor_fails_when_mixed_still_passes`).

### Core Module Gates

The following files are individually gated by `scripts/check_coverage_thresholds.py` after pytest:

| File | Rationale |
|------|-----------|
| `services/orchestrator/orchestrator/protocol.py` | Envelope validation — must be exhaustive |
| `services/orchestrator/orchestrator/runtime.py` | Mission state machine — maintain a high-confidence baseline on the large runtime surface |
| `services/orchestrator/orchestrator/agent_personas.py` | 70-agent persona data integrity |
| `services/orchestrator/orchestrator/agent_integrations.py` | Protocol and LLM assignment logic |
| `services/orchestrator/orchestrator/agent_registry.py` | Runtime agent state management |
| `services/protocol-bus-mcp/protocol_bus/mcp_server.py` | 6-protocol routing and DLQ |
| `services/pod-worker/pod_worker/main.py` | Mission routing and agent binding enforcement |
| `services/audit-worker/audit_worker/main.py` | Verification stream processing |
| `services/orchestrator/orchestrator/sandbox_exec.py` | Privilege boundary — one hardened docker-run path |
| `services/orchestrator/orchestrator/sandbox_runner.py` | Owns `docker.sock`; orchestrator POSTs here |
| `services/orchestrator/orchestrator/sow_store.py` | Approved SOW persist / accept / spend cap |
| `services/orchestrator/orchestrator/sow_estimator.py` | Honest factory token-spend range + cap |
| `services/orchestrator/orchestrator/file_tree.py` | Multi-file delivery tree parse / write |
| `services/orchestrator/orchestrator/port_coordinator.py` | PORT two-phase extraction / generation |
| `services/orchestrator/orchestrator/rqca_agent.py` | Runtime QC verdict; FAIL blocks COMPLETE |
| `services/orchestrator/orchestrator/contract_oracle.py` | BUILD_NEW implementation-blind contract oracle (WQ7) |
| `services/orchestrator/orchestrator/equivalence_execution.py` | Sandboxed behavioural equivalence execution (`call` + `cli` vectors) |
| `services/orchestrator/orchestrator/storage_projects.py` | Project continuity bus persistence (projects, handoff, work items) |

| File | Coverage floor |
|------|----------------|
| `services/orchestrator/orchestrator/protocol.py` | `100%` |
| `services/orchestrator/orchestrator/agent_personas.py` | `100%` |
| `services/orchestrator/orchestrator/agent_integrations.py` | `100%` |
| `services/orchestrator/orchestrator/agent_registry.py` | `100%` |
| `services/protocol-bus-mcp/protocol_bus/mcp_server.py` | `100%` |
| `services/audit-worker/audit_worker/main.py` | `90%` |
| `services/pod-worker/pod_worker/main.py` | `80%` |
| `services/pod-worker/pod_worker/toolchains.py` | `80%` |
| `services/orchestrator/orchestrator/runtime.py` | `80%` (measured: 100% line / 99% branch) |
| `services/orchestrator/orchestrator/sandbox_exec.py` | `90%` |
| `services/orchestrator/orchestrator/sandbox_runner.py` | `90%` |
| `services/orchestrator/orchestrator/sow_store.py` | `90%` |
| `services/orchestrator/orchestrator/sow_estimator.py` | `80%` |
| `services/orchestrator/orchestrator/file_tree.py` | `80%` |
| `services/orchestrator/orchestrator/port_coordinator.py` | `80%` |
| `services/orchestrator/orchestrator/rqca_agent.py` | `80%` |
| `services/orchestrator/orchestrator/contract_oracle.py` | `80%` |
| `services/orchestrator/orchestrator/equivalence_execution.py` | `80%` |
| `services/orchestrator/orchestrator/storage_projects.py` | `80%` (measured: 100%) |

These floors preserve exhaustive coverage for narrow protocol/configuration modules and enforce maintained baselines for the larger runtime/worker entry points, which are covered primarily through broader service tests.

### Why Mixed Floors on Core Files

These files implement enterprise-critical runtime guarantees:

- Strict protocol and envelope validation
- Authenticated sender and API-key enforcement
- Bounded recipient routing controls
- Graceful error handling (no leaking of internal errors)
- Retry/timeout behavior for internal service calls
- Deterministic Redis lifecycle and readiness behavior

The smaller modules remain at `100%` because they are deterministic configuration and contract surfaces. The larger runtime/worker entry points keep explicit floors that reflect the current, reproducible CI baseline while still preventing silent regression. The `runtime.py` floor was raised from `60%` to `80%` after dedicated branch-coverage tests brought measured coverage to 100% line / 99% branch; the floor stays below measured to absorb minor branch noise without flaking CI.

### Recent Test Additions

**Orchestrator runtime branch coverage.** 12 new branch-coverage tests were added to `tests/services/test_runtime_*.py` covering:
- Intake DLQ paths (poison message → DLQ + `xack`)
- NOGROUP self-heal vs. re-raise on non-NOGROUP `ResponseError`
- `ConnectionError` → retry with `sleep(1.0)`
- Idempotent existing-mission skip
- Chain-prep failure paths
- Running-checkpoint insert failure

**Protocol bus MCP server.** `tests/services/test_protocol_bus_dedup.py` and `tests/services/test_protocol_bus_mcp.py` (formerly `test_semantic_bus_*`) were updated and expanded to 40 tests at 100% coverage on `mcp_server.py`, covering: replay 409, dedup → 503, backpressure → 503, and multi-channel rejection.

**Agent persona/registry drift guard.** `tests/services/test_agent_personas_registry.py` was added with 8 tests enforcing no future drift between the agent registry and persona definitions.

---

## Frontend Testing

Mission Control enforces **`80/80/80/80`** Vitest coverage floors across
`app/lib/**`, hooks, components, all **10** Electron modules, and
`global-error.tsx`. Playwright covers user journeys, WCAG 2.1 AA accessibility,
and the keyboard/RTL/reduced-motion matrix, alongside **Lighthouse CI `>= 95`**
desktop accessibility and best-practices gates (`apps/mission-control/lighthouserc.json`).

### Vitest Unit Tests (688 tests across 101 test files)

Latest `v3.0.0` sweep: **94.52% lines / 84.40% branches / 93.23% statements / 96.18% functions**.
Located in `apps/mission-control/` alongside components, hooks, and Electron helpers. Cover:
- API client request/response handling, bounded `upstream-fetch.ts` timeouts, and status propagation (`404`/`500`/`503`)
- SSE client connection, `AbortSignal` forwarding, bounded retry, and event parsing
- `smelt-cycle.ts` — 7-phase lifecycle mapping and 4-locale i18n/RTL helpers (`en`, `es`, `fr`, `ar`)
- Chat SOW, Repo ZIP import helpers (`chat-repo-import.ts`), cost panel, TOTP MFA (`totp.ts`), and shared state store
- Electron security (`safeStorage`/DPAPI, URL allowlist), diagnostics, compose preflight, and desktop lifecycle helpers
- Structural guards (`design-tokens.test.ts`, `structural-guards.test.ts`)

### Playwright E2E (49 tests across journey, WCAG 2.1 AA & UX matrices)

Located in `apps/mission-control/e2e/`.

| Journey | What is Tested |
|---------|---------------|
| Mission lifecycle | Create → poll → state transitions → completion |
| Operations views | Agent roster (70 agents), summary stats, protocol bus |
| Settings / Vault | Key storage, retrieval, vault API, 4-tier presets |
| Builder / Output preview | Diff rendering, file selection, Live Preview sandbox |
| Repository intake | GitHub metadata import, file tree selection |
| Error states | Auth failure (401/403), service unavailable (503), not found, `ErrorRecoveryCard` |
| WCAG 2.1 AA & UX matrix | **18** `@axe-core/playwright` routes + open `CommandPalette`, keyboard navigation, RTL (`ar`), reduced-motion, `0` moderate/serious/critical violations |

### AI Eval Regression

The release baseline includes a focused AI regression gate for delegation, prompt-safety, and deterministic 20-language behavioral cassette/replay checks (`tests/eval/test_llm_behavioral_cassettes.py`):

```bash
make eval-ai
# Windows fallback when make is unavailable
python -m pytest -q tests/eval/test_llm_delegation_golden.py
```

**Run in CI:** Playwright browsers installed via `playwright install --with-deps chromium` in `.github/workflows/ci.yml`.

---

## Security & SAST

Run via `security.yml` (push to `main`/`develop` + all PRs), GitHub CodeQL
Default Setup (9 languages), and weekly OWASP ZAP DAST (`.github/workflows/dast.yml`).

| Tool | Scope | Failure Condition |
|------|-------|------------------|
| **pip-audit** | Python dependency SCA | Any known CVE |
| **Bandit** | Python SAST (`services`, `shared_runtime`, `scripts`) | Medium/high/critical severity findings (`0` in `v3.0.0`) |
| **CodeQL** | Default Setup (9 languages) | Security/taint alerts (**`0` open alerts** in `v3.0.0`) |
| **Dependabot** | Ecosystem dependency alerts | **`0` open alerts** in `v3.0.0` |
| **Security Advisories** | Private Vulnerability Reports / GHSA | **`0` open advisories** (`GHSA-f4wf-2j4g-3fh3` closed) |
| **Trivy** | All **7** production service images (blocking + SARIF) & filesystem scan | Critical/high vulnerabilities (`0` alerts across 7 prod images; offline `sandbox-browser` OS SARIF routed to CI artifacts after upgrading to digest-pinned `playwright:v1.66.1-noble` + `esbuild@0.28.2` with runtime `npm`/`npx` removed) |
| **gitleaks** | Full-history secret scanning | Any credential pattern found |
| **OWASP ZAP DAST** | Weekly scheduled scan (`dast.yml`) | Dynamic security findings |
| **Compliance Bundle** | `scripts/export_compliance_bundle.py` | ECDSA-signed SHA-256 manifest verification mismatch |

```bash
# Run manually
pip install pip-audit bandit
pip-audit
bandit -r services scripts -ll

# Container scan (requires Docker)
trivy fs .

# Secret scan
gitleaks detect --source .
```

SBOM: Generated by `anchore/sbom-action` in CI → `sbom.spdx.json` and
`sbom.cdx.json`.

---

## Production Audit (23 checks)

```bash
make audit
# or
python scripts/production_review_audit.py
```

Current `v3.0.0` baseline: **23/23 passing**. If any `CRITICAL` check fails, CI returns exit code 1.

The table below lists a representative subset of the gated checks; run the audit for the full enumeration.

| Check ID | Priority | What is Verified |
|----------|----------|-----------------|
| `TST-001` | HIGH | Coverage gate ≥ 80% in CI and pyproject.toml |
| `SEC-001` | CRITICAL | Security workflow: pip-audit, bandit, trivy, gitleaks |
| `SEC-005` | HIGH | All service Dockerfiles set non-root USER |
| `INF-007` | CRITICAL | `.env.example` has all required DB and key variables |
| `COM-003` | CRITICAL | `protocol/topics.yaml` and core schemas exist |
| `DOC-005` | HIGH | Operations runbook, DR playbook, observability stack, gap analysis present |
| `API-002` | HIGH | Mission Control TypeScript strict mode + App Router tsx files |
| `UI-011` | HIGH | Mission Control `test:e2e` script + CI step + Playwright install |
| `STY-001` | MEDIUM | Design token artifacts (`tokens.json`, `tokens.css`) present |
| `REL-001` | CRITICAL | Release attestation + promotion gate controls configured |
| `OBS-009` | HIGH | Jaeger wiring + pager alert routing in Alertmanager |
| `OBS-010` | HIGH | Optional data-plane observability (alerts, runbook, Grafana dashboard) |
| `PERF-010` | HIGH | Reliability qualification scripts + evidence present |

---

## Release Promotion Gate

```bash
make promotion-gate
```

Runs `scripts/promotion_gate.py` against `deploy/promotion-policy.json`.

Writes: `reports/promotion-decision.local.json`

**Gate criteria:**
- Coverage ≥ threshold
- All production audit checks pass
- No critical security findings
- Release attestation signed

If the decision is `BLOCKED`, investigate the reasons in the output JSON before releasing.

---

## Reliability Qualification

```bash
make reliability
```

Runs sustained-load qualification. Required before major releases.
For local failure-injection evidence on Windows, run:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/reliability_qualification.ps1 `
  -InjectOrchestratorRestart `
  -OutputFile docs/evidence/reliability_qualification_baseline_YYYY-MM-DD.json
```

**What it tests:**
1. Sustained request load over configurable duration
2. Gateway and orchestrator readiness endpoint monitoring throughout
3. Controlled orchestrator restart injection
4. Recovery time measurement
5. Final state validation and capped failure diagnostics

**Pass criteria:**
- Success rate ≥ 95%
- p95 latency ≤ threshold
- Readiness failures and consecutive readiness failures stay within thresholds
- Recovery within 60 seconds
- Transient mission-create failures during injected orchestrator restart remain within
  threshold; API gateway retries `orchestrator unavailable` create attempts with
  `MISSION_CREATE_UPSTREAM_MAX_ATTEMPTS` / `MISSION_CREATE_UPSTREAM_RETRY_DELAY_SECONDS`

**Chaos, mutation & sustained load harnesses (`v2.9.0` Phase 6 / `v3.0.0` expansion):**
- Chaos resilience suite: `pytest tests/chaos/test_chaos_resilience_matrix.py -q`
- Stdlib AST mutation gate (`>= 80%`, **10** critical targets in `v3.0.0`): `python scripts/run_mutation_check.py --min-score 80`
- Sustained load harness (`.github/workflows/load-test.yml`): `python scripts/run_sustained_load_test.py --in-process --output-json docs/evidence/sustained_load_latest.json`
- Compliance bundle export & verify: `python scripts/export_compliance_bundle.py --output-dir reports/compliance-bundle --json` and `--verify`

**Evidence:** `docs/evidence/reliability_qualification_baseline_*.json` and `docs/evidence/sustained_load_latest.json`

Evidence reports must identify the target `base_url`, configured
`readiness_endpoints`, `readiness_failure_counts_by_endpoint`, and capped
`mission_error_samples` / `readiness_failure_samples` when failures occur.
Verify the current evidence shape before accepting it:

```bash
python scripts/verify_reliability_evidence.py --evidence-file docs/evidence/reliability_qualification_baseline_YYYY-MM-DD.json
```

---

## CI Pipeline Overview

`.github/workflows/ci.yml` runs on every push and PR:

Production-signal rule: on `main` pushes and release tags, production-critical
jobs should run and pass rather than appear as skipped. Dependency failures are
reported as explicit release-trust failures so the check surface sends a clear
signal to operators, reviewers, and future partners.

| Stage | Steps |
|-------|-------|
| **Lint & Typing** | `ruff check services shared_runtime scripts tests` (`C901 <= 10` on prod) + `mypy` (`298` service/shared files, `0` errors) |
| **Backend Tests** | `pytest --cov --cov-fail-under=80` + `check_coverage_thresholds.py` (`85/80/85`, `8/8` packages, `82/82` modules `>= 80%`; **3,772** passed, `9` skipped) |
| **Production Audit** | `python scripts/production_review_audit.py` (**23/23** passing) |
| **Docker Build & Trivy** | Build all service images; blocking Trivy + SARIF on all **7** production service images (offline `sandbox-browser` OS SARIF routed to CI artifacts) |
| **Helm & OpenAPI Gates** | `scripts/validate_helm_chart.py` (PSS `restricted`/canary/ExternalSecrets) + `scripts/export_openapi.py --check` + `scripts/verify_openapi_contract.py` |
| **Mission Control Lint** | `npm run lint` in `apps/mission-control` (ESLint `0` errors/warnings + `tsc --noEmit`) |
| **Mission Control Unit Tests** | `npm run test` (Vitest, **688** tests / **101** files, `80/80/80/80` floors) |
| **Playwright Install** | `playwright install --with-deps chromium` |
| **Mission Control E2E & A11y** | `npm run test:e2e` (Playwright, **49** tests incl. **18** WCAG 2.1 AA routes + keyboard/RTL/reduced-motion) + Lighthouse CI (`>= 95`) |
| **Electron E2E Smoke** | Runs on PRs, `main` pushes, release tags, and manual dispatch |
| **SBOM** | `anchore/sbom-action` → `sbom.spdx.json` + `sbom.cdx.json`; runs independently on production pushes/tags |
| **Release Trust** | Runs on `main` pushes and release tags; fails explicitly if lint/test, Docker build, or SBOM gates fail |

`security.yml` runs independently on main/develop push + all PRs:

| Stage | Steps |
|-------|-------|
| **Python SCA + SAST** | `pip-audit` + `bandit -r services scripts -ll` |
| **Container Scan** | `trivy-action` filesystem scan |
| **Secret Scan** | `gitleaks/gitleaks-action@v2` |
