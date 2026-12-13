# Implementation Status

Document version: 2026.12.12  
Last updated: 2026-12-12  
Status: Canonical  
Audience: Operators, developers, maintainers, and auditors

This document is the current-state snapshot for theFactory. When older phase
plans, ADRs, evidence files, or archived documents conflict with this file, this
file wins.

> ### Scope of the completeness claims (corrected 2026-08-01, UPG-12)
>
> Completeness in this document means **complete against the v1.3 mission-pipeline
> scope** — the mission lifecycle, agent registry, protocol bus, data plane,
> security controls, operator UI, and packaging path. It does **not** mean the
> Feb–Mar 2026 design corpus was implemented in full.
>
> Specifically out of scope, by recorded decision rather than omission:
> semantic Refined-IR depth (the projection is templated — see
> [LOGICNODE_SCHEMA.md](LOGICNODE_SCHEMA.md)), behavioural equivalence
> verification (shipped verification is contract conformance), the four-pod
> parallel comprehension model, the LogicNode Registry, and binary/LLVM output.
>
> Each of those carries an Implemented / Superseded / Deferred verdict in
> [ADR_DESIGN_RECONCILIATION_2026-08-01.md](ADR_DESIGN_RECONCILIATION_2026-08-01.md).
> Evidence: [DESIGN_VS_BUILD_AUDIT_2026-08-01.md](DESIGN_VS_BUILD_AUDIT_2026-08-01.md) §4.2–§4.4.

---

## Product Status

theFactory is a local-first AI software factory (Version 1.3.0), **feature-complete
against the v1.3 mission-pipeline scope** defined in
[ADR_DESIGN_RECONCILIATION_2026-08-01.md](ADR_DESIGN_RECONCILIATION_2026-08-01.md).
It is active development, not a production-ready release.

The application currently includes:

- Mission Control Next.js operator UI with Electron desktop packaging and decomposed, modular Chat intake components
- API gateway decomposed into modular APIRouters (`system.py`, `operations.py`, `missions.py`) with dual-mode auth (API Key + OIDC) and rate limiting
- Hardened sandbox execution runner with non-root UID 65534, PID limits, ulimits, and `tecnativa/docker-socket-proxy` daemon mediation
- Full-spectrum LLM provider integration: role-tiered **Gemini 4** (`gemini-4-tiered`: `4 Carbon` / `26 Neon` / `11 Hydrogen` with per-model output caps and blended SOW estimation, replacing deprecated `gemini-4-argon`), Anthropic Claude (`claude-opus-5-5`, with `claude-ops-5.5` / `claude-opus-5.5` compatibility aliases), OpenAI (`gpt-6.1-terrea`), and native air-gapped local models via `OllamaProvider` and vLLM with fail-closed unknown provider rejection
- Autonomous QC blocker research & PM Chat escalation: cross-slice TS/JS symbol/export/method indexing (`cross_file_check.py`), vendored sandbox `tsc --noEmit` checking (`rqca_agent.py`), `AGENT-41-RQCA` blocker diagnosis + bidirectional repair dossiers (`rqca_repair.py`), `fault in {"test", "both"}` test self-correction, post-repair artifact re-export, and automatic PM Chat option cards (`/chat?resolveBlockedMissionId=<id>`, `POST /v1/missions/{id}/resolve-qc-block`)
- Centralized language and paradigm pod taxonomy under `thefactory_common.taxonomy` with strict static typing
- Orchestrator state engine on MissionFlow v2 (LangGraph ships disabled; see ADR row 13)
- Protocol bus MCP (6-protocol typed Redis message bus with DLQ, 409 replay protection, and 503 backpressure)
- Pod workers with real AST extractors for Python, JavaScript/TypeScript, and Java. Go, Haskell, OCaml, and Julia extractors are named AST but implemented as regex. Pre-flight toolchain checkers exist for all four pods.
- LogicNode schema v2 — descriptive fields promoted to first-class optional properties; `types.in`/`types.out` populated from real AST signatures for Python, Java, and Haskell (see [LOGICNODE_SCHEMA.md](LOGICNODE_SCHEMA.md)). BUILD_NEW missions produce source artifacts; LogicNodes earn their keep on PORT/transform, not as a parallel semantic engine under every new app.
- Refined-IR with a self-describing `projection_method` (`ast_v1` / `templated_v1` / `mixed_v1`). `ast_v1` requires recovered types; otherwise the projection is `templated_v1`.
- Behavioural equivalence verification — Refined-IR vectors (opt-in, Python) plus BUILD_NEW implementation-blind contract-oracle vectors (`contract_oracle.py`, default on) across all 19 routed languages (`call` vectors for Python, `cli` vectors for every language). Advisory until ≥20 missions are measured; see [SUPPORTING_MODULES.md](SUPPORTING_MODULES.md)
- Audit worker for verification stream processing
- Dedicated single-agent runtime containers (supporting condensed, dedicated, and full-dedicated topologies)
- Integrated data plane: PostgreSQL, Redis, Qdrant, Milvus, Neo4j, and SeaweedFS (`object-store`)
- Prometheus/Grafana/Loki/Jaeger observability stack
- Documentation validation, OpenAPI drift checks, and production review audit suite

---

## Current Proof Points

| Area | Current state |
|---|---|
| Runtime validation | Full-dedicated stack evidence refreshed on 2026-07-25 |
| Rebuild readiness | API gateway and orchestrator readiness passed in current smoke evidence |
| Backend/API mission path | Phase 13 smoke passed |
| Multi-Language AST Extractors | Real AST: Python (`ast`), JS/TS (`esprima`), Java (`javalang`). Go/Haskell/OCaml/Julia files are regex under an AST name. Regex concept catalog still runs for every language. |
| Pod Toolchain Checkers | Pre-flight syntax and compiler checkers live (`toolchains.py`) covering Pods A/B/C/D (`py_compile`, `node --check`, `go vet`, `rustc --parse-only`, `gcc -fsyntax-only`, `javac`, `ghc -fno-code`, `ocamlc -c`) |
| Deployment Handshake Exporters | Downstream deployment exporter engine live (`deploy_exporter.py`), producing gzipped Helm Charts & GitHub Actions workflows via REST endpoints |
| Desktop Electron Build | Electron desktop packaging build passed (`npm run electron:build`), standalone Next.js server bundle assembled, and Docker Desktop/WSL2 daemon preflight active |
| Production Review Audit | Static config/string checks in `scripts/production_review_audit.py`. Useful as a hygiene gate, not as proof the runtime works. |
| Documentation Validation | **100% Passed** (`scripts/validate_documentation.py`) |
| Mission Control Unit Suite | Vitest unit suite + `npm run test:coverage` on `app/lib/**` (60% line floor) |
| Pytest Backend Suite | Coverage gates: line ≥80%, branch ≥70%, mixed ≥80%, plus privilege-path floors |
| Semantic engine (Phases 3–5) | LogicNode v2, real Refined-IR projection, and behavioural equivalence all landed 2026-08-01→02. Verdicts per design area in [ADR_DESIGN_RECONCILIATION_2026-08-01.md](ADR_DESIGN_RECONCILIATION_2026-08-01.md) |
| Sandbox isolation | RQCA runtime QC and behavioural equivalence share **one** hardened Docker invocation (`sandbox_exec.py`); a test fails if either builds its own command line or drops a security flag |
| Stack operations safety | Teardown preserves volumes by default; `start_app.bat` refuses a compose topology that conflicts with what is running |

| Documentation controls | Validated cleanly via `scripts/validate_documentation.py` (enforced in CI) |
| Tier 1 Specialist Validation (2026-12-09..10) | **11/11 `COMPLETE`** (`generation_source: llm`) + **11/11 `contract_oracle` equivalence `passed`** (`9/11` also passing Runtime QC unit tests; `rust`/`go` passing compiled sandbox + equivalence; `#759`–`#760`) |
| Tier 2/3 Specialist Validation (2026-12-10) | **9/9 `COMPLETE`** (`generation_source: llm`) + **9/9 `contract_oracle` equivalence `passed`** (`r` `12/12`, `julia` `8/8`, `matlab` `7/7`, `cpp` `7/7`, `zig` `8/8`, `mathematica` `11/11`, `ocaml` `8/8`, `c` `7/7`, `haskell` `12/12`), completing **20/20** supported languages |
| Autonomous QC & Live Multi-Slice Validation (2026-12-11..12) | Multi-slice **Lunar Tactics** (`mission-8b072857`, 12 TS/Vite/Canvas files) autonomously repaired across 3 turns to **`COMPLETE`** (`tsc --noEmit` / `vitest` `6/6` / `vite build` exit `0`, live Chromium playtest `0` console/page errors); **Dungeon Chomp** + brownfield `/repo` ZIP flows (`c_buffer_lib`, `flask_legacy_py`, `port_cli_py_to_go`, `maven_legacy_java8`) live-validated; full 22-route UI QC passed |
| Production audit | Hygiene script, not a live-mission gate. Do not treat a green run as release evidence. |

---

## Remaining Release Gaps

| Area | Status | Notes |
|---|---|---|
| Core Software Engine | **Complete for v1.3 scope** | 11-phase Smelt cycle, 41-agent registry, 6 Redis protocols, AST parsers for all 4 pods, and Deployment Exporters are operational. Refined-IR now carries **real** typed signatures, statement-level op streams, and side-effect-derived purity for AST-backed languages, and labels itself `ast_v1` vs `templated_v1` ([LOGICNODE_SCHEMA.md](LOGICNODE_SCHEMA.md)) |
| Semantic depth | **Partially reinstated; remainder scoped out** | Type recovery is real for Python, Java, and Haskell. Behavioural execution is **Python only**. Other languages produce honestly-empty types and a `templated_v1` projection. Still Superseded or Deferred: the four-pod comprehension model, the LogicNode Registry (Doc 30), binary/LLVM output, and the 0.0001% tolerance. Verdicts in [ADR_DESIGN_RECONCILIATION_2026-08-01.md](ADR_DESIGN_RECONCILIATION_2026-08-01.md) |
| Behavioural equivalence | **Shipped, advisory.** Refined-IR vectors: opt-in, Python only. **BUILD_NEW contract oracle (WQ7, 2026-09-27): on by default, all runtime-table languages via CLI vectors, Python also via call vectors** | Refined-IR path gated on `MISSION_EQUIVALENCE_PYTHON_EXECUTION_ENABLED` (default `false`). Contract path gated on `MISSION_EQUIVALENCE_CONTRACT_ORACLE_ENABLED` (default `true`); its oracle never sees the implementation, every vector carries a falsifiable expectation, and no model means `skipped`. A vector that merely *ran* is never `passed`. Neither path flips top-level `passed` unless `MISSION_BEHAVIOURAL_ENFORCEMENT_ENABLED` is on. |
| Live mission evidence | **Sprint 1.1 + EDCP + 20/20 All-Language Specialists** | Go S1-01 `mission-f8a5accf`, PyQt6 `mission-e42fd7e2`, Snake `mission-911a6b3f`. PORT-through-SOW `mission-dc0c8c4e`. Fail-QC `mission-8db1af71`. Failure injection `mission-6ee8b1fe`. Fallback `mission-db901d98`. EDCP consume `mission-56bfd2dc`. Spend-cap `mission-c1aedfbd`. Chat ZIP import 200. All 11 Tier 1 specialists (`docs/evidence/tier1_specialist_*_20261209.json`) and all 9 Tier 2/3 specialists (`docs/evidence/tier23_specialist_*_20261210.json`) verified `COMPLETE` + `contract_oracle` equivalence `passed` (`20/20`). |
| Audit & Quality Standards | **Hygiene green, not a release certificate** | `production_review_audit.py` is a static file/string check. Backend gates: line ≥80%, branch ≥70%, mixed ≥80%, plus sandbox/SOW/PORT/RQCA floors. Every critical file is floored at **at least 80%** (`rqca_agent` included). Mixed cannot hide a line score below 80% (`test_line_floor_fails_when_mixed_still_passes`). Makefile/CI keep `--line-threshold 80`. Mission Control measures `app/lib/**` via `npm run test:coverage`. Do not cite 23/23 as the release gate. |
| Knowledge Lake / FETCH | **Bootstrap seed, not a lake** | `is_agent._BOOTSTRAP_DOCS` is 42 one-liners for Python, JavaScript, TypeScript, and Java. Other routed languages get no context. No crawler. Retrieval plumbing (`knowledge_lake.get_language_context` → codegen) is real. |
| Orchestrator docker.sock | **Moved to sandbox-runner (2026-08-17)** | Condensed compose mounts `/var/run/docker.sock` on `sandbox-runner` only. Orchestrator calls `SANDBOX_EXECUTOR_URL`. AGENT-41-RQCA still owns the verdict. |
| BUILD_NEW agent honesty (2026-08-16/17) | **Shipped on `main` (PR #460)** | Snake `mission-911a6b3f` showed a working prompt-chain and four role failures. Specialist plans derive from the contract when the LLM emits IR/PEP boilerplate; pod-audit is WARN/unscored without extracted nodes; specified CLI/stdlib games no longer get generic product questions. Follow-up: generated tests run **as** the sandbox command (not after QC, not overwritten by a testdata default `run_command`); syntax-only success is ADVISORY; Tester `source=fallback` stubs (`assert True`) are ADVISORY, not PASS; `while True` / bare `.listen(` no longer force compile-only; cached `started_only` PASS reports are re-assessed. |
| Mission Control localhost & desktop auth | **Hardened 2026-11-23 (#705) & 2026-12-09 (#756)** | `apps/mission-control/proxy.ts` refuses non-loopback `Host` (`421`) and cross-site / foreign-`Origin` requests (`403`). Embedded desktop server replaced blanket `OPERATOR_SESSION_BYPASS` with per-launch `MISSION_CONTROL_DESKTOP_TOKEN` (`X-Desktop-Auth`); open npm Dependabot alerts = `0` (`#757`–`#758`). |
| Live gates | **Red** | `live-stack-gate.yml` (daily) and `qualification.yml` (weekly) fail; both need staging / `QUALIFICATION_*_API_KEY` provider secrets. The brownfield benchmark has only run offline (`0/7` honest pass). |
| Desktop Packaging Path | **Windows installer built, installed, and validated (#541, #542, 2026-10-26)** | `theFactory-MissionControl-Setup-0.1.0.exe` provides per-user NSIS install, prerequisites check, startup progress window, tray lifecycle, and keep-data uninstall ([ELECTRON_INSTALLER.md](ELECTRON_INSTALLER.md)). `npm run electron:dev` bundles preloads via `--electron-only`. Remaining: first `v*` release, public GHCR packages, optional code signing. |


---

## Shipped Defaults

| Setting | Default | Notes |
|---|---|---|
| `MISSION_FLOW_V2_ENABLED` | `true` | Primary runtime path |
| `LANGGRAPH_ENABLED` | `false` | Optional alternative lifecycle engine |
| `LANGGRAPH_CHECKPOINTER` | `none` | Postgres checkpointer requires explicit direct Postgres URL |
| `TESTDATA_AGENT_ENABLED` | `false` | Extra fixtures/deps for richer QC. RQCA no longer depends on this flag to run. |
| `RQCA_AGENT_ENABLED` | `true` | Runtime QC runs on the completion path. Docker missing → honest `DRY_RUN` / `ADVISORY`. |
| `RQCA_ENFORCEMENT_ENABLED` | `true` | Blocks only `qc_verdict == FAIL`. `started_only`, syntax-only, Tester `source=fallback` stubs, `DRY_RUN`, `SKIPPED`, and `ADVISORY` do not block. A local `.env` `false` is an operator override (`check_env` warns). Production fails fast if this is false. |
| `PORT_TWO_PHASE_ENABLED` | `true` | Extract-then-generate PORT. Python default matches compose. |
| `MISSION_SECURITY_COMPLIANCE_ENFORCEMENT_ENABLED` | `true` | Blocking by default — a detected hardcoded secret blocks delivery (`settings.py:92`) |
| `MISSION_EQUIVALENCE_ENFORCEMENT_ENABLED` | `false` | Contract-conformance findings are advisory until pass rates are measured |
| `DEPABS_EXECUTION_ENABLED` | `false` | Dependency absorption execution remains opt-in |
| `LLM_PROVIDER` | `gemini` | Default provider route |
| `GEMINI_MODEL` | `gemini-4-tiered` | Role-tiered Gemini 4 default across all 41 agents (`4 Carbon` / `26 Neon` / `11 Hydrogen`; compose / gateway / vault). |
| `OPENAI_MODEL` | `gpt-6.1-terrea` | Selectable non-default route |
| `ANTHROPIC_MODEL` | `claude-opus-5-5` | Selectable non-default route (`claude-ops-5.5` / `claude-opus-5.5` aliases) |
| `MILVUS_ENABLED` | `true` | Extended vector store enabled in base stack |
| `NEO4J_ENABLED` | `true` | Knowledge graph adapter enabled in base stack |
| `OBJECT_STORAGE_ENABLED` | `true` | SeaweedFS/S3 artifact storage (`object-store`) enabled in base stack |

---

## Recent Phase Summary

### Autonomous QC Research/Escalation, Lunar Tactics Validation & Gemini 4 Tiered Fleet (2026-12-12)

Completed end-to-end autonomous QC blocker diagnosis and multi-file remediation (`cross_file_check.py`, sandbox `tsc --noEmit` in `rqca_agent.py`, `research_qc_blocker` & `build_pm_qc_escalation` in `generators_artifacts.py`, bidirectional dossiers in `rqca_repair.py`, `phases_runtime.py`, `lifecycle.py`, `POST /v1/missions/{id}/resolve-qc-block`, `/chat?resolveBlockedMissionId=<id>`) — live-verified on **Lunar Tactics** (`mission-8b072857` -> `COMPLETE` in 3 agent turns, `tsc`/`vitest`/`vite build` exit `0`, live browser playtest `0` errors) and preservation-blocked `mission-46132fb2`. Migrated off deprecated `gemini-4-argon` onto role-tiered **Gemini 4** (`gemini-4-tiered`: `4 Carbon` / `26 Neon` / `11 Hydrogen`), clamped `maxOutputTokens` by model capability, updated ledger pricing & blended SOW estimates, rebuilt/reinstalled `theFactory-MissionControl-Setup-0.1.0.exe`, and added the sequential [`docs/setup/`](setup/README.md) GitHub-to-live guide suite.

### Mission Control Review Fixes & PM Chat Timeout (2026-11-23, later)

PM chat fallback traced to a 30 s browser timeout (fixed); completion-blocked missions surfaced everywhere; spend-cap blocks no longer mislabelled as QC failures; `main.py` stopped running stale heartbeat copies; desktop output moved to `%APPDATA%`; stable embedded port; Builder and LogicNodes out of the sidebar. Details in [CURRENT_TODO.md](CURRENT_TODO.md).

### Full App Review Remediation & Localhost Guard (2026-11-23)

PRs #693, #694, #705. Mission Control `proxy.ts` DNS-rebinding / CSRF guard; `research.fetch` dials the validated IP for http and https; the language maturity badge reads the generated `language-maturity.generated.json`; sliced codegen gets AIM / Knowledge Lake context and language-correct entry filenames; red `main` CI fixed. Desktop app rebuilt, reinstalled and re-probed. Details in [CURRENT_TODO.md](CURRENT_TODO.md).

### Next-Generation Model Fleet, Desktop App Auto-Refresh & Dependency Security Hardening (2026-11-13)

Completed on `main` through `3733489` and the subsequent review remediation (`F1`–`F11`). Upgraded default LLM routes across all 41 agents, gateway allowlists, cost ledger, and Mission Control vault/settings to **Gemini 4 Argon** (`gemini-4-argon`), **ChatGPT 6.1 Terrea** (`gpt-6.1-terrea`), and **Claude Opus 5.5** (`claude-opus-5-5`, with `claude-ops-5.5` and `claude-opus-5.5` compatibility aliases). Added `releaseModelDefaults(templatePath)` in `apps/mission-control/electron/env-generator.ts` (wired into `ensureBackendConfigured()`) and fixed inline script CSP (`script-src 'self' 'unsafe-inline'`) in `starting.html` and `setup-wizard.html`. Upgraded `opentelemetry-api`, `opentelemetry-sdk`, and `opentelemetry-exporter-otlp` to `1.45.2` (plus instrumentation packages to `0.66b2`) in `services/api-gateway/requirements.txt` and `services/orchestrator/requirements.txt` to resolve `CVE-2026-126360`, rebuilt service images and `theFactory-MissionControl-Setup-0.1.0.exe`, and verified `CI`, `Security Checks`, and `CodeQL` green on `main`.

### Enterprise Audit, Installer Rebuild & CI/Security Remediation (2026-10-26)

Completed on `main` (`7810ed7`..`a983a11`). Aligned `deploy/docker-compose.prod.yaml` and `deploy/docker-compose.staging.yaml` with ADR decision `UPG-71` (`MISSION_FLOW_V2_ENABLED=true`, `LANGGRAPH_ENABLED=false`). Restored dedicated pod-manager language routing (`go` on Pod B, `haskell,ocaml` on Pod D) and `PYTHON_AST_EXTRACTOR_ENABLED=true` across full-dedicated overlays. Added `--electron-only` fast preload bundling (`npm run electron:dev`), bundled `electron/tls-certs.ts` via `esbuild`, uninstalled/rebuilt/reinstalled `theFactory-MissionControl-Setup-0.1.0.exe`, and fixed `release.yml` to wait on `publish-images`. Wired `scripts/validate_documentation.py` (0 errors) and 80% per-module coverage floors on `contract_oracle.py`, `equivalence_execution.py`, and `storage_projects.py` (at 100%) into CI, and patched all Python and Node dependencies to 0 advisories (`CI`, `Security Checks`, and `CodeQL` all green).

### Mission Control UX Lock-In

Completed for the current pass. Mission Control now displays PM clarification
questions as actionable cards with recommended defaults, exposes clearer
mission-progress states and next actions, shows local output-folder path/status
with Copy Path / Open Folder / VS Code actions, and preloads prior mission
output/artifact context when continuing with PM. Orchestrator PM contract
normalization now asks clarifying questions for underspecified interactive
apps/games, and expected generated-output missions cannot complete without a
durable generated output artifact. Focused frontend/backend tests, Mission
Control build/lint, compose service graph resolution, and Docker rebuilds for
`mission-control` and `orchestrator` passed. Evidence:
`docs/evidence/mission_control_ux_lockin_2026-07-02.md`.

### Repository ZIP Import Hardening

Completed for the current pass. Mission Control removed committed pytest temp
artifacts, hardened ZIP upload/review validation, requires archive-hash binding
for reviews, preserves selected files outside the display slice, and migrated
the `/repo` page plus e2e coverage to local ZIP FormData import/review.

### Security Alert Remediation

Completed for the current pass. RQCA HTML smoke now uses parser-based extraction
instead of a filtering regexp, Mission Control file previews are raster-only
with sanitized filenames, and Python service Dockerfiles are pinned to a current
`python:3.11-slim-bookworm` digest whose rebuilt orchestrator image reports
OpenSSL `3.0.20-1~deb12u2`.

### Phase 13 Backend/API Smoke

Completed for the current pass. Smoke automation exists, runtime-QC event
literal drift is fixed, and current evidence is committed at
`docs/evidence/phase13_smoke_latest.json` for mission
`mission-ac933664-bda8-4acf-b265-10171c2ccdf6`.

### Phase 12 Documentation Drift

Completed. Documentation validation, OpenAPI drift checks, public docstring
checks, migration-guide checks, and architecture diagram drift checks are wired.

### Phase 11 Mission Control E2E

Completed. Mission Control lint, unit tests, build, and 23 Playwright E2E tests
passed against the running backend stack in that review.

### Phase 10 Reliability

Completed for this pass. Baseline reliability evidence passed with 600 mission
requests, 99.00% success, and zero readiness failures.

### Phase 9 Security

Completed for tracked security-audit items. The latest production audit passes
23/23 checks; `INF-008` is closed.

### Phase 8 Coverage

Partially closed. New Mission Flow v2 strict-mode tests raise package line
coverage above the older 90% target: the isolated suite passed 81 tests at
91.56% line / 71.69% branch, and the broader related suite passed 170 tests
at 92.43% line / 74.70% branch. The remaining carry-forward is branch
coverage or explicit deferral of the old 85% branch target.

---

## Source Of Truth

- Current app status: this file (subject to the contested-claims note at the top)
- **Active initiative: `docs/UPGRADE_RECONCILIATION_PLAN_2026-08-01.md` (Phases 1–7)**
- **Design-vs-build gap analysis: `docs/DESIGN_VS_BUILD_AUDIT_2026-08-01.md`**
- Active work: `docs/CURRENT_TODO.md`
- Handoff: `docs/HANDOFF_CURRENT.md`
- Docs landing page: `docs/README.md`
- Full doc map: `docs/DOCUMENTATION_INDEX.md`
- Historical material: `docs/archive/`
- Qualification evidence: `docs/evidence/`
