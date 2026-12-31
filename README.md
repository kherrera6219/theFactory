<div align="center">

# theFactory

**Build, change and port software from a reviewed statement of work.**

Start with a request or import an existing repository. Agree on the scope, choose a provider and inspect the proposed changes, live verification evidence and delivery receipts before accepting delivery.

[![Source version](https://img.shields.io/badge/release-v3.1.1-7c3aed)](CHANGELOG.md)
[![CI](https://github.com/kherrera6219/theFactory/actions/workflows/ci.yml/badge.svg)](https://github.com/kherrera6219/theFactory/actions/workflows/ci.yml)
[![Security](https://github.com/kherrera6219/theFactory/actions/workflows/security.yml/badge.svg)](https://github.com/kherrera6219/theFactory/actions/workflows/security.yml)
[![Coverage](https://img.shields.io/badge/coverage%20gate-80%25%2B-2563eb)](docs/TESTING_QUALITY_GATES.md)
[![Agents](https://img.shields.io/badge/agents-70%20roles-0d9488)](#the-70-agent-fleet--4-tier-model-routing)
[![Languages](https://img.shields.io/badge/languages-20%20targets-0d9488)](docs/LANGUAGE_MATURITY.md)
[![Knowledge Lake](https://img.shields.io/badge/Knowledge%20Lake-500%20playbooks%20%C2%B7%2033%20draft%20packs-0284c7)](#governed-knowledge-lake--500-playbook-library)
[![Python](https://img.shields.io/badge/python-3.11%2B-3776ab)](pyproject.toml)
[![Next.js](https://img.shields.io/badge/Next.js-16-000000)](apps/mission-control/package.json)
[![License](https://img.shields.io/badge/license-PolyForm%20Noncommercial%201.0.0-blue)](LICENSE)

**[Windows installer and checksums](https://github.com/kherrera6219/theFactory/releases/latest)** · **[Master index](docs/MASTER_INDEX.md)** · **[Architecture atlas](docs/atlas/index.html)** · **[Install](docs/setup/README.md)** · **[First mission](docs/user/GETTING_STARTED.md)** · **[Implementation status](docs/IMPLEMENTATION_STATUS.md)**

**[Quick Start](#quick-start)** · **[What's New](#whats-new-in-v311)** · **[Benchmarks](#benchmarks-and-verification)** · **[Knowledge Lake](#governed-knowledge-lake--500-playbook-library)** · **[Architecture](#architecture--execution-pipeline)** · **[70 roles](#the-70-agent-fleet--4-tier-model-routing)** · **[20 Languages](#20-languages--sandbox-security)** · **[Mission Control](#mission-control-operator-console)** · **[Security](#enterprise-security-resilience--topologies)** · **[Docs](#documentation-index)**

<br/>

<img src="docs/screenshots/16-mission-detail.png" alt="theFactory Mission Control showing a delivered C brownfield repair mission with live token ticker, expanded role activation, and honest verification status" width="920">

<sub>Mission Control displays mission state, checks, and delivery evidence. Screenshots were captured on v2.4.0; see <a href="#mission-control-operator-console">Mission Control</a> for v2.5.0–v3.1.1 additions.</sub>

</div>

## Why theFactory

Use theFactory when a reviewer needs to see what changed, which checks ran, and what still needs a decision.

| Goal | Start here | Review before accepting |
|---|---|---|
| Build a new application | Open **Chat**, specify the target language and choose Prototype / MVP, Full Working v1 or Enterprise-Grade. | Review the statement of work (SOW), acceptance criteria, spend estimate and cap. Build tiers select workflows. They carry no compliance certification. |
| Repair or extend an existing application | Open **Repository Intake**, select the source and review the proposed file scope. | Compare the patch with the Git baseline. Identify which baseline tests passed and whether those tests still pass. |
| Port software | Identify the source language, target and representative inputs. | Check whether both implementations actually ran. A test against expected answers and a direct comparison of two programs answer different questions. |
| Resolve a blocked mission | Inspect the last gate, gap report and attempted repairs in Mission Detail. | Look for missing dependencies, an unresolved requirement, a failed check or a budget decision before resuming. |

The Windows desktop app manages a local Docker stack. Selected source, attachments and prompts can leave the machine when using remote services. Model calls and embeddings can incur charges, including during planning. Review the [data flows](docs/engineering-drafts/DATA_FLOWS.md) before importing sensitive code.

## What's New in v3.1.1

`v3.1.1` (`cafc320e`) ships a five-phase security, data, reliability, UX, and observability hardening pass (`c5e91d53`–`81cea1d3`, migration `V021`) on top of the seven additive `v3.1.0` **Local-First Internal Coding Company** pillars (`V018`–`V020`), with zero lost capabilities and zero weakened security/quality gates:

- **v3.1.1 Five-Phase Remediation & Hardening (`V021`):** Landed security & isolation hardening (`c5e91d53`: tenant ABAC in `routes/_deps.py`, strict `RepoBindingSyncBody`, gateway proxy redirect/role/header/SSE hardening, `DEPENDENCY_PROVISIONER_API_KEY`, `GIT_BRIDGE_ALLOWED_ROOTS`, fail-closed Night Shift HMAC), data/migrations/AI loops (`6748d518`: transactional `migrations.py`, additive `V021_v310_integrity_indexes_and_constraints.sql`, GDPR DSAR across `V018`–`V020` & `.artifact-store/`, Neo4j/Milvus/Qdrant backups + `--seed-canary` DR drill, tenant-scoped `knowledge_lake_scope.py`), reliability & recovery (`b45035fc`: intake PEL/DLQ isolation, OS advisory git locks & `KeyedThreadLockPool`, fail-closed Epics/Merge Queue/CTO review, `DOCKER_PROXY_ALLOW_NETWORKS`, `POST /missions/{id}/push-local-branch/confirm` split audit), UX/a11y honesty (`6d7994f4`: `NightShiftConsolePane.tsx` in `/alerts?tab=nightshift`, honest HTTP `409` notices, inline approval confirmation, focus traps, RFC 9457 `parseError`, 60s SSE recovery probe, Command Palette deep links), and observability/perf/CI gates (`81cea1d3`: `metrics_v310.py`, batched `git cat-file --batch`, streaming archives, cached `tree-sitter` lookups, **115** CI module floors, **14** mutation targets, `e2e/v310-coding-company.spec.ts`).
- **Pillar 1 — Direct Local Git Repo Binding & Branch Push (`V018`):** Bind any local Git repository to a project via a bare-hub mirror (`workspace_binding_api.py`, `host-git-bridge.ts`), keep `workspace_git.py` root-contained (`allow_file_uri=False`), and push mission branches back to the host repo through an explicit gated modal (`PushLocalBranchModal.tsx`, `ProjectRepoBindingCard.tsx`).
- **Pillar 2 — CEO Sprint Board, Parallel `git worktree` Squads & Merge Queue (`V018`):** Decompose goals into dependency-ordered sprint waves (`sprint_planner.py`, `sprint_dispatcher.py`), isolate concurrent missions in `git worktree` checkouts sharing `.git/objects` (`workspace_git_worktree.py`, shared-by-manifest `dependency_provisioner_shared_cache.py`), and serialize validated merges with automatic conflict escalation (`merge_queue.py`, `SprintBoardView.tsx`, `SprintPlannerModal.tsx`, `MergeQueuePanel.tsx`).
- **Pillar 3 — Contract-Locked Full-Stack Epics & Hardened Compose Sandbox (`V019`):** Pin OpenAPI/TypeScript/JSON contracts across multi-department Frontend/Backend/Database epics (`epic_contracts.py`, `epic_orchestrator.py`, `storage_epics.py`, `ProjectEpicsTab.tsx`) and verify integrated services inside the single hardened `sandbox-runner` path (`sandbox_runner_compose.py`, `sandbox_compose.py`).
- **Pillar 4 — CTO Inline PR Diff Review & Live Preview Point-and-Direct / Playwright Recorder (`V019`):** Attach line-anchored review comments directly on mission diffs to trigger bounded surgical repair (`cto_review_repair.py`, `routes/missions_review.py`, `CtoDiffReviewPane.tsx`), and inspect/record live preview DOM journeys into replayable Playwright specs without relaxing `CSP: sandbox` (`workflow_playwright.py`, `LivePreviewPane.tsx`).
- **Pillar 5 — Precision Harness Editing, 20-Language Indexing & Sandbox Diagnostics:** Add exact anchor-based `workspace.edit_hunks` (`tools_edit_hunks.py`), 20-language structural + delta-synced workspace indexing (it uses `tree-sitter` only if grammar packages are installed, and none ship) (`indexer_treesitter.py`, `indexer_delta_sync.py`), and structured `sandbox.diagnostics` (`tools_diagnostics.py`) for `AGENT-50-REVIEWER` and `AGENT-60-VALIDATOR`.
- **Pillar 6 — Local DeepWiki, Pod E Business-Rule Atlas, Safe `AGENTS.md` Staging & House Playbooks:** Generate deterministic architectural DeepWiki modules in Neo4j (`deepwiki_atlas.py`, `DeepWikiTab.tsx`), extract legacy business-rule atlases in Pod E (`pod_e_business_atlas.py`), safely stage repository `AGENTS.md`/cursor rules behind operator approval (`repo_rules_ingestor.py`), and draft postmortem House Playbooks (`knowledge_postmortem.py`, `routes/knowledge_postmortem.py`).
- **Pillar 7 — CFO-Capped Night Shift, Executive Decision Inbox, `company-lite` Overlay & Electron `RuntimeProvider` (`V020`):** Schedule opt-in off-hours maintenance jobs under strict CFO USD caps and active-mission yield (`nightshift_budget.py`, `nightshift_jobs.py`, `nightshift_scheduler.py`, `storage_nightshift.py`), triage executive approvals in the Decision Inbox (`DecisionInboxPanel.tsx`, `ExecutiveDecisionInboxCard.tsx`, `NightShiftConsolePane.tsx` mounted in `/alerts?tab=nightshift`), run lightweight local topologies (`deploy/docker-compose.company-lite.yaml`, `local_artifact_store.py`), and abstract desktop container runtimes (`electron/runtime-provider.ts`, `electron/runtime-embedded-wsl2.ts`).

## Earlier in v3.0.0

- **Full-Stack Security, Sovereignty & Auth Remediation (PRs #824, #827, #844, #845):** Distributed Redis operator-session and JWT revocation wired end-to-end; fail-closed production vault with AES-GCM `slotId` AAD and shared Redis TOTP replay protection; gateway caller-identity propagation, tenant-filtered SSE, HMAC-keyed rate-limit buckets, intake `PII_GUARD_MODE` + `source_code` injection scans, and bounded idempotency; Protocol Bus auth/size caps before buffering and prod HMAC envelope signing; LLM `current_data_classification` sovereignty enforcement, system+user prompt redaction, recursive tool-result scrubbing, and pinned HTTPS MCP/research egress; fail-closed tenant ABAC, admin-only DSAR erasure, and `V017` PostgreSQL audit-table immutability triggers with `CHAIN_PRUNE_ANCHOR` checkpoints.
- **Resilience, Sandbox, Pipeline & RAG Hardening (PRs #825, #826, #827, #844, #845, #847):** Decoupled optional mirror stores from orchestrator `/readyz` 503; single-pass PEL drain + cursor-advancing `XAUTOCLAIM` + `XPENDING` DLQ caps across intake, bus, and workers; bounded graceful shutdown and real task cancellation; pooled async `httpx` remote `sandbox-runner` with 4 MiB output cap, 15s semaphore timeout, and age/state-gated orphan reaper; 6-ecosystem registry allowlists in `dependency-provisioner`; runtime `RoleContract` enforcement, blocking `AGENT-60-VALIDATOR`, real vendored `entrypoint_sweep.py` images, and rollback-safe RQCA/polish pipelines; tenant-partitioned Knowledge Lake lessons and fail-closed embeddings (no hash-noise fallback, `x-goog-api-key` header).
- **Mission Control UX, Prod Infrastructure & Expanded Gates (PRs #824, #846, #847):** Removed surprise auto-redirect on QC-blocked missions in favor of an actionable CTA banner, adopted `SkeletonLoader`/`ErrorRecoveryCard` and server-side review receipts, and switched Docker runtime to Next.js `standalone` (`node server.js` PID 1); wired real orchestrator mTLS, WAL archiving (`postgresql.prod.conf`), complete Helm templates (`sandbox-runner`, `dependency-provisioner`, `protocol-bus-mcp`, `audit-retention-cronjob`), Loki↔Jaeger correlation, ECDSA-signed compliance bundles, and 10-target AST mutation gates (**3,772** backend pytest passed, **688** Vitest tests, **49** Playwright E2E tests, **298** `mypy` files clean).

## Earlier in v2.9.0

- **Phase 1 — Zero-Trust Auth, Session & Browser Security (`91d266b8`, `d715a7f9`):** Enforced OIDC/JWT + RBAC/ABAC tenant isolation, Redis-backed token/session revocation ([`token_revocation.py`](services/api-gateway/api_gateway/token_revocation.py)), TOTP MFA ([`totp.ts`](apps/mission-control/app/lib/server/totp.ts)), CSP violation reporting ([`csp-report/route.ts`](apps/mission-control/app/api/security/csp-report/route.ts)), internal mTLS / PgBouncer TLS production overlays, and secret/certificate rotation checks ([`check_secret_rotation.py`](scripts/check_secret_rotation.py)).
- **Phase 2 — Scale, Distributed Leases & DR Drills (`7c61577a`):** Added Redis distributed leases with fencing tokens ([`distributed_lock.py`](shared_runtime/distributed_lock.py)), PostgreSQL read-replica routing, shared Mission Control state ([`shared-state-store.ts`](apps/mission-control/app/lib/server/shared-state-store.ts)), and automated PITR/DR drill workflows ([`run_dr_drill.py`](scripts/run_dr_drill.py), [`.github/workflows/dr-drill.yml`](.github/workflows/dr-drill.yml)).
- **Phase 3 — API Contracts, Pagination & Universal Idempotency (`164797b9`):** Standardized RFC 9457 Problem Details, cursor pagination/filtering ([`pagination.py`](shared_runtime/pagination.py)), universal `Idempotency-Key` middleware, API versioning ([`API_VERSIONING.md`](docs/API_VERSIONING.md)), and static/fuzz OpenAPI contract verification ([`verify_openapi_contract.py`](scripts/verify_openapi_contract.py)).
- **Phase 4 — W3C Tracing, SRE SLOs & Progressive Delivery (`ffcfbec4`):** Propagated W3C `traceparent`/`tracestate` across Redis Streams, Protocol Bus, and `sandbox-runner`; shipped SRE golden-signal and LLM/data-plane Grafana dashboards plus multi-window burn-rate SLO alerts; and added a Helm PSS `restricted` / Argo Rollouts canary / ExternalSecrets CI gate ([`validate_helm_chart.py`](scripts/validate_helm_chart.py)).
- **Phase 5 — 4-Locale i18n/RTL, UX & Lighthouse CI (`eee9378e`):** Added full 4-locale (`en`, `es`, `fr`, `ar`) i18n and RTL switching (`LocaleSwitcher`), accessible `SkeletonLoader` and `ErrorRecoveryCard` components, Lighthouse CI `>= 95` desktop accessibility/best-practices gates, and a keyboard/RTL/reduced-motion Playwright E2E matrix (**49** E2E tests, **642** Vitest tests).
- **Phase 6 — Chaos, Mutation, Sustained Load & Signed Evidence (`409c69df`):** Added the chaos resilience matrix ([`test_chaos_resilience_matrix.py`](tests/chaos/test_chaos_resilience_matrix.py)), stdlib AST mutation gate `>= 80%` (**24/30**, [`run_mutation_check.py`](scripts/run_mutation_check.py)), sustained load harness ([`run_sustained_load_test.py`](scripts/run_sustained_load_test.py), [`.github/workflows/load-test.yml`](.github/workflows/load-test.yml)), and SHA-256 manifest-verified compliance bundle exporter ([`export_compliance_bundle.py`](scripts/export_compliance_bundle.py)).
- **GitHub Security & CodeQL Closure (`52781c92`, `a19f4c3f`):** Closed GitHub Security/CodeQL alerts (**1,773 → 0** target, **0** Dependabot alerts), unified domain-separated HMAC-SHA256 Gemini cache key fingerprinting (`_gemini_key_fingerprint()`), and upgraded `sandbox-browser` to digest-pinned `playwright:v1.66.1-noble` + `esbuild@0.28.2` with runtime `npm`/`npx` removed and offline OS SARIF routed to CI artifacts while all **7** production service images stay blocking and SARIF-uploaded.

## Earlier in v2.8.0

- **Default-Deny Sandbox Seccomp & Container Isolation (`46403383`):** Replaced [`sandbox-seccomp.json`](deploy/sandbox-seccomp.json) with a default-deny (`SCMP_ACT_ERRNO`) Moby-derived allowlist blocking `io_uring_*`, `userfaultfd`, `ptrace`, `bpf`, `mount`/`fsopen`/`move_mount`, `open_by_handle_at`, `unshare`/`setns`, `kcmp`, `pidfd_getfd`, and kernel-module syscalls (with namespace-masked `clone` and `clone3` `ENOSYS` glibc fallback, live-verified across Python, Node, and Go, and enabled by default on `sandbox-runner`). Enforced fail-closed mount containment (including symlink ancestors), `validate_sandbox_base_image` allowlists, `SANDBOX_ALLOW_IMAGE_PULL=false`, LLM `base_image` removal, `provisioner-net` isolation, sanitized package-manager env & manifest/`.npmrc` hardening, wheel zip-bomb caps, workspace git root containment/SSRF/`http.followRedirects=false`, Redis `0600` tmpfs config + `REDISCLI_AUTH`, prod `QDRANT_API_KEY`/`MILVUS_TOKEN` requirements, `RS256`-only base OIDC, and `read_only` hardening on `docker-proxy` and `mission-control`.
- **Per-Request Nonce CSP, Sandboxed Preview & Electron Hardening (`46403383`):** Upgraded production Mission Control CSP to a per-request cryptographic nonce + `'strict-dynamic'` ([`proxy.ts`](apps/mission-control/proxy.ts), dynamic [`app/layout.tsx`](apps/mission-control/app/layout.tsx), removing `'unsafe-inline'`/`'unsafe-eval'` from prod `script-src`); added `CSP: sandbox` + `Sec-Fetch-Dest: iframe` + Electron exclusion on Live App Preview; added `vault.ts` anti-wipe corruption guards, strict `slot_id` regex, and HashiCorp timeouts; hardened Electron navigation, global `web-contents-created`, `resolveAllowedArtifactDir`, `generateEnvFile` CR/LF/NUL rejection, `open-vscode`, and `node22` build target.
- **Resilient Workers, Unified Redacted Logging & Error Hygiene (`46403383`):** Added exception backoff, crash-logging `done_callback`, `/health`/`/readyz` `consumer_running` checks, single-pass `"0"` PEL drain with backoff, and 30s `xautoclaim` across `pod-worker`, `agent-runtime`, and `audit-worker`; unified PII-redacted JSON logging + `mission_log_context` across all services; added `exc_info=exc` to the global FastAPI 500 handler; fixed `ProtocolBusConsumer` empty-pending truthiness; added explicit Redis/Postgres timeouts; wired `check_inbound_response()`, `TIER_3_REGULATED`, and `PROMPT_GUARD_MODE=block` on PM/Builder routes; and fixed `slice_quality_gate.py`, `security_engineering.py`, gap-analysis error markers, and `AbortSignal` forwarding + bounded SSE retry in Mission Control hooks.
- **Code Standards, Supply Chain & Expanded Gates (`46403383`):** Eliminated the 12-module `orchestrator/routes/*` circular import (all `internal_*` modules cold-import cleanly); added ESLint (`react-hooks`, `jsx-a11y`, `typescript-eslint`, **0 errors / 0 warnings**); fixed all 166 undefined CSS tokens with [`design-tokens.test.ts`](apps/mission-control/app/lib/design-tokens.test.ts); consolidated [`shared_runtime/{tracing,agent_auth,project_identity}.py`](shared_runtime/tracing.py); expanded CI `mypy` to **285 source files** (entire `services/orchestrator/orchestrator` + all services, `0` errors) and **42** module coverage floors; enforced Ruff `C901` (`max-complexity = 10`, `0` violations); expanded Vitest to `*.test.{ts,tsx}` with **8/8** hook coverage (**383** tests) and **16/16** WCAG 2.1 AA Playwright E2E routes blocking `moderate`, `serious`, and `critical` (`0` violations); and pinned `docker:29-cli@sha256:`, `sandbox-browser` `package-lock.json`, `restore-full-readme.yml` SHA, CI security tools, and blocking Trivy scans across all 7 production service images (non-blocking on offline `sandbox-browser`).
- **Full Structural Refactoring & Post-Audit Hardening (`838cddc2`, `92f322fe`, `c4dc5066`):** Decomposed all **18** Python and **8** Mission Control/Electron monoliths under `1,000` lines ([`globals.css`](apps/mission-control/app/globals.css) `3,983L → 9L` manifest + 8 `< 800L` partials + 2 panel partials; thin façades for `types.ts`, `api-client.ts`, `vault.ts`, `electron/main.ts`, `repo/review/route.ts`, `repo/page.tsx`, and `settings/page.tsx`); eliminated all **`46` `importlib.import_module(` shims** (`→ 0`), **`196` prod `C901 > 10` functions** (`→ 0`, `0` `# noqa: C901`), **`7` CSS `!important` rules** (`→ 0`), and **`88` hardcoded CSS hex/`rgba()` values** (`→ 0`); reduced TSX inline `style={{...}}` sprawl **429 → 94** (`0` inline hex/`rgb`/`rgba`); purged Stage-2 build tools from the 6 lean Python images and fixed Redis TLS `umask 022` permissions; and closed all post-audit findings (standalone CSS imports & guarded `error?.digest` in [`global-error.tsx`](apps/mission-control/app/global-error.tsx), single-pass `"0"` PEL drain + `xautoclaim` in [`protocol_bus_consumer.py`](services/orchestrator/orchestrator/protocol_bus_consumer.py), Electron wizard close cleanup & single-flight health polling, shutdown isolation in [`app_lifecycle.py`](services/orchestrator/orchestrator/app_lifecycle.py), `exc_info=True` across all 6 hotspot Python files, fail-closed `SANDBOX_ALLOW_IMAGE_PULL=false` & default bundled seccomp, hardened RQCA compose & `package-lock.json` validation, ZIP symlink skipping in [`archive.ts`](apps/mission-control/app/api/repo/archive.ts), and explicit `force-dynamic` on [`app/layout.tsx`](apps/mission-control/app/layout.tsx)).

## Earlier in v2.7.0

- **Desktop, Web & OWASP LLM Security:** Strict `URL` origin/scheme navigation allowlist and OS `safeStorage` (DPAPI / Keychain / Secret Service) protection with automatic migration for `MISSION_CONTROL_ADMIN_KEY` ([`electron/security.ts`](apps/mission-control/electron/security.ts)); baseline Next.js `Content-Security-Policy` ([`next.config.mjs`](apps/mission-control/next.config.mjs)); expanded outbound secret detection ([`llm_safety.py`](services/orchestrator/orchestrator/llm_safety.py), [`pii_guard.py`](shared_runtime/pii_guard.py)), universal `<untrusted_external_content>` wrapping across `workspace.read`/`workspace.search`, and [`test_llm_adversarial_safety.py`](tests/eval/test_llm_adversarial_safety.py).
- **Post-Build Gap Analysis, Live Error Sweep & Styled App Preview:** Cross-slice gap analysis ([`gap_analysis.py`](services/orchestrator/orchestrator/gap_analysis.py)), multi-control Chromium click/error sweeps (`visual-qc` with compact metadata framing ahead of screenshot payloads) and non-UI entrypoint sweeps ([`entrypoint_sweep.py`](services/orchestrator/orchestrator/entrypoint_sweep.py)), plus opt-in token-gated **Live App Preview** with on-the-fly `esbuild` TS/TSX/JSX bundling, `<style>` CSS import injection with `serveRoot` containment, CORS headers, and a live runtime console drawer.
- **Large-Scale Modularization & Slim Installer:** Decomposed 16 oversized backend and frontend modules (`api-gateway/main.py`, `phases_build.py`, `phases_runtime.py`, `knowledge_pack_service.py`, `rqca_agent.py`, `pod-worker/main.py`, `generators_artifacts.py`, `providers.py`, `adapters.py`, `agent_tools.py`, `workspace.py`, `workspace_indexer.py`, `routes/internal.py`, `phases_delivery.py`, `chat/page.tsx`, and `missions/detail/page.tsx`) by **57%–92%** behind dynamic façades with byte-for-byte OpenAPI parity, and shrank the Windows installer to **`~191 MB`** (`outputFileTracingExcludes`).

## Benchmarks and verification

| Evidence | What the records show |
|---|---|
| [Specialist runs and reruns](docs/IMPLEMENTATION_STATUS.md#current-proof-points) | All 20 target languages eventually passed the integer-sum contract oracle. Of those, 11 also recorded runtime test `PASS`. Nine recorded `DRY_RUN` with `started_only` scope on the oracle-passing run. |
| [Brownfield scorecard, 2026-12-21](docs/evidence/brownfield_benchmark_2026-12-21.json) | The live evaluator counted 7/7 fixture passes. Six missions were `COMPLETE` and one was `VERIFIED` at capture. |
| [Complex multi-file regression](tests/fixtures/sovereigns_61de505c/README.md) | A blocked 58-file TypeScript/Phaser mission supplies a regression fixture. Successful fixture checks alone cannot establish playability. |
| [Automated CI & security suite (`v3.1.1`)](docs/TESTING_QUALITY_GATES.md) | **Enterprise 80%+ coverage across every layer:** **3,939** backend pytest passed (`9` skipped, `0` failed), **93.13%** line / **81.76%** branch / **90.48%** mixed (**8/8** package floors `>= 80%`, **115/115** per-module floors passing, CI floors `85/80/85`); **14** AST mutation targets (`scripts/run_mutation_check.py`); **783** Vitest tests (**129** files, **91.49%** stmts / **80.57%** branch / **92.92%** funcs / **92.93%** lines, enforced `80/80/80/80`); **53/53** Playwright E2E tests (including `e2e/v310-coding-company.spec.ts` WCAG 2.1 AA checks); Lighthouse CI `>= 95` desktop accessibility/best-practices; **341** service/shared `mypy = 0`; ESLint/TSC (`0` errors/warnings); Ruff (`E, F, I, B, S110, S112, TRY400, PERF102, C901 <= 10`); `production_review_audit.py` **23/23**; Bandit (`0` medium/high); CodeQL (Default Setup, 9 languages); weekly OWASP ZAP DAST (`dast.yml`); blocking Trivy scans across all **7** production service images (offline `sandbox-browser` OS SARIF routed to CI artifacts); gitleaks; and SPDX/CycloneDX SBOMs. **0** open Dependabot alerts on `main` (commit `e571073b` patched `js-yaml@4.3.3`, `glob@15.0.20`, `minimatch@11.0.31`, and `tar@8.2.3`). |
| [Quality gates](docs/TESTING_QUALITY_GATES.md) | Coverage thresholds and test procedures define what to check. Review results tied to the commit you intend to deploy. |

Treat `ADVISORY`, `DRY_RUN`, `SKIPPED` and `NOT_EXECUTED` separately from `PASS`. A successful check applies to the named files, inputs and environment.

**Reading a requirement receipt.** A Verified row identifies a passing assertion for that requirement on the tested revision. A successful build can still have unverified requirements. Review those separately before accepting delivery. See [mission checks](docs/MISSION_FLOW_V2.md#fusion-and-completion-checks).

## Quick Start

### Option A — Windows Desktop App (Recommended)

1. Start Docker Desktop with Linux containers. Open [GitHub Releases](https://github.com/kherrera6219/theFactory/releases/latest) and check the published tag. The badge above tracks the source version. To run changes that have not shipped in an installer, use the [Windows build guide](docs/setup/06-windows-desktop-build-and-install.md).
2. Download the matching `theFactory-MissionControl-Setup-<version>.exe` and `SHA256SUMS.txt` from the same release. Verify the installer checksum before opening it. Complete first-run setup with an approved provider key.
3. On launch, the desktop app encrypts `MISSION_CONTROL_ADMIN_KEY` via OS `safeStorage` (Windows DPAPI) alongside your AES-256-GCM `vault.json` and exposes an **opt-in, read-only release update check** (GitHub Releases only; zero background auto-downloads or auto-installs).
4. In **Settings**, verify the provider and any slot overrides. Open **Chat** and follow the [first mission example](docs/user/GETTING_STARTED.md).
5. **Uninstalling:** Use the **Uninstall theFactory Mission Control** shortcut on your Desktop, run `Uninstall theFactory Mission Control.exe` in the install folder, or open Windows **Settings → Apps → Installed apps** (with an option to keep or remove your local app data and vault).

> [!TIP]
> See [`docs/ELECTRON_INSTALLER.md`](docs/ELECTRON_INSTALLER.md) for installer options, certificate preservation, and upgrade behavior.

### Option B — Docker Compose Stack (From Source)

1. Follow [prerequisites and clone](docs/setup/01-prerequisites-and-clone.md), [environment and secrets](docs/setup/02-environment-and-secrets.md) and [TLS and sandbox image setup](docs/setup/03-tls-certificates-and-sandbox-images.md).
2. Choose **one** topology. The base Compose file (all third-party images `@sha256:` digest-pinned with explicit `mem_limit` ceilings) and desktop app use shared workers. With the repository Makefile, `make up-condensed` selects those shared workers, while `make up` and `make up-full-dedicated` select the dedicated overlay. These Make targets call PowerShell for TLS setup.
3. [Verify the stack](docs/setup/04-launch-and-verify-stack.md) before opening [Mission Control](http://localhost:3100). A successful console response alone cannot establish backend readiness.

## Governed Knowledge Lake & 500-Playbook Library

The [repository inventory](docs/knowledge/README.md) contains **500 playbooks across 33 draft packs**. The count describes files in this checkout. Check publication records in **Databases** to determine what a deployment can retrieve.

| Series | Packs | Focus | Playbooks |
|---|---:|---|---:|
| **V1 · Core Foundations** | `phase-01`–`phase-07` | Planning, build reliability, vector retrieval & caching, legacy modernization, enterprise security/compliance, UX/game dev, specialist languages | `96` |
| **V2 · Operations, Legacy & Governance** | `phase-08`–`phase-18` | Expanded operational, migration, equivalence, cutover, integration, governance, and orchestration guides | `154` |
| **V3 · Enterprise Engineering** | `phase-19`–`phase-33` | Architecture patterns, frameworks/SDKs, DB optimization, enterprise apps (ERP/CRM/multitenancy), cybersecurity, NIST/FedRAMP/STIGs, COBOL/Fortran modernization, cloud/networking, UI/UX, game dev, mobile, performance, AI orchestration, PM/BA, enterprise docs | `250` |
| **Total catalog** | **33 draft packs** | Source material for review | **500** |

The `V015` Knowledge Lake enforces an explicit governance lifecycle (`stage` → `approve` exact digest → `publish` with generation locking → `rollback` / `revoke`) and serves hybrid retrieval across Qdrant → Milvus → PostgreSQL (RRF). Preview a pack locally with `python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-01`, manage packs via the [pack API](services/orchestrator/orchestrator/routes/knowledge_packs.py), or inspect `python scripts/manage_knowledge_packs.py --help`.

[Planning retrieval](services/orchestrator/orchestrator/knowledge_pack_planning.py) uses a snapshot and a context budget. A playbook may be included, summarized or omitted. A failed optional lookup can return no context. Online research requires its own configuration.

## Architecture & Execution Pipeline

```mermaid
flowchart LR
    UI["Mission Control (+ Live Preview)"] --> API["API Gateway"]
    API --> ORCH["Orchestrator"]
    ORCH --> ROUTE["Selected Specialist / Expanded Roles"]
    ORCH --> QC["Sandbox Runner (Seccomp + Visual/Entrypoint Sweep)"]
    ORCH --> DATA["6-Store Data Plane & Artifacts"]
```

### The 7-Phase Smelt Cycle

The Smelt Cycle is a product overview. Its seven labels (intake, fetch, smelt, gating, fusion, squeeze and delivery) summarize work that can overlap or repeat. For progress, recovery, post-build gap analysis and bounded repair loops, use the [Mission Flow v2 reference](docs/MISSION_FLOW_V2.md) and [state transitions](services/orchestrator/orchestrator/mission_flow_v2/transitions.py).

### The Six Redis Protocol Lanes

The Protocol Bus carries Alpha, Beta, Delta, Sigma, Omega and Rho messages with optional per-agent `X-Agent-Signature` HMAC signing (`AGENT_HMAC_SECRET_<NORM>`). Mission intake and persisted state changes have their own streams. Follow [protocol envelopes](docs/PROTOCOL_ENVELOPES.md) for producers, consumers, message identifiers and routing rules.

### 6-Store Data Plane & Observability

The [base stack](deploy/docker-compose.yaml) runs all **6 databases always-on** with explicit `mem_limit` ceilings and engine caps: **PostgreSQL** (`4g` + PgBouncer `256m`) for durable records, **Redis** (`3g`, TLS) for streams, **Qdrant** (`1g`) and **Milvus** (`1536m`) for vector retrieval, **Neo4j** (`1g`, bounded heap/pagecache) for graph data, and **SeaweedFS** (`512m`) for S3-compatible object storage. **Jaeger** (`512m`, `--memory.max-traces=5000`) collects OpenTelemetry traces, and [`shared_runtime/structured_logging.py`](shared_runtime/structured_logging.py) provides opt-in single-line JSON logging (`STRUCTURED_JSON_LOGS=true`) correlated with `mission_id`, `trace_id`, and `span_id` across all 6 services. Check the [architecture guide](docs/ARCHITECTURE.md) and [offline architecture atlas](docs/atlas/index.html) for full topology details.

## The 70-Agent Fleet & 4-Tier Model Routing

The [registry](services/orchestrator/orchestrator/agent_registry.py) defines **70 roles**. A mission selects one target-language specialist; independent slices can execute concurrently under that assignment, while deterministic zero-idle activation ([`expanded_roles.py`](services/orchestrator/orchestrator/expanded_roles.py)) invokes specialty roles only when mission scope requires them. Roles can share workers and the orchestrator can synthesize heartbeats. Use mission events and model-call records to identify actual work and spend.

| Responsibility | Roles | Scope |
|---|---:|---|
| Executive and interface | 2 | Intake and planning |
| Pod managers and auditors A–D | 8 | Assignment and review |
| Language specialists A–D | 19 | 20 target languages, with JavaScript and TypeScript sharing one specialist |
| Support and expanded specialties | 31 | Testing, design, audio, security, compliance, migration and other scope-selected roles |
| Pod E | 10 | Read-only legacy discovery, including a manager, auditor and eight analysts |

Four model tiers (`T1`–`T4`) act as routing presets across Gemini 4, OpenAI and Anthropic, with cache-aware token and cost accounting (`V014`). Provider availability and per-slot overrides determine the effective selection. See the [role directory](docs/engineering-drafts/ROLES.md) and [routing guide](docs/engineering-drafts/ROUTING.md) for details.

## 20 Languages & Sandbox Security

Consult the [language maturity matrix](docs/LANGUAGE_MATURITY.md) for per-language extraction, dependency caches, test runners and comparison methods. All untrusted generated-code execution routes through one hardened path ([`sandbox_exec.py`](services/orchestrator/orchestrator/sandbox_exec.py) → [`sandbox_runner.py`](services/orchestrator/orchestrator/sandbox_runner.py) → `docker-socket-proxy`):

- **Container isolation:** non-root UID `65534:65534`, `--network=none`, `--read-only` root filesystem with read-only `/workspace:ro`, `--cap-drop=ALL`, `--security-opt=no-new-privileges:true`, `--pids-limit=256`, `--memory-swap=0`, `--cpus=1`, and bounded `/tmp` tmpfs.
- **Additional kernel-surface controls:** default-deny Moby-derived allowlist ([`deploy/sandbox-seccomp.json`](deploy/sandbox-seccomp.json), `SCMP_ACT_ERRNO`, enabled by default via `SANDBOX_SECCOMP_ENABLED=true` on `sandbox-runner`, namespace-masked `clone`, `clone3` `ENOSYS` glibc fallback), `SANDBOX_ALLOW_IMAGE_PULL=false`, strict image-prefix allowlisting, fail-closed mount containment, and allowlisted `SANDBOX_RUNTIME` (`runc`, `runsc`, `kata-runtime`, `kata`) inside the same execution path.
- **Digest-pinned runners & verification:** vendored per-language sandbox images are pinned by base digest and download checksum. Offline `dependency-provisioner` populates `/deps:ro`; web bundles run through multi-control Chromium `visual-qc` (with Web Audio, canvas, and WCAG contrast checks) and non-UI bundles run through [`entrypoint_sweep.py`](services/orchestrator/orchestrator/entrypoint_sweep.py). Post-repair equivalence and security-compliance gates fail closed before `COMPLETE`.

Dependency provisioning and provider calls are separate operations. Verify the actual runner, verdict and scope in the mission record.

## Mission Control Operator Console

Available as both the Windows desktop app and the Compose web console at `http://localhost:3100`. Recent releases added:

- **`v2.5.0`:** **Knowledge Lake Packs** management console on `/databases` (stage, preview diff, approve, publish, rollback).
- **`v2.6.0`:** **Gap & Live Error Sweep** scorecard on `/missions/output`, opt-in token-gated **Live App Preview** (sandboxed iframe without `allow-same-origin`, live runtime console drawer, **Open Folder** action), and automatic prior-workspace resume in **Chat**.
- **`v2.7.0`:** On-the-fly `esbuild` TS/TSX/JSX bundling with `<style>` CSS import injection & `serveRoot` containment inside Live App Preview; bounded upstream API timeouts with sanitized `504`/`502` responses across 6 API routes; modularized `/chat` & `/missions/detail` pages with unmount cancellation; baseline CSP; and automated **WCAG 2.1 AA** `@axe-core/playwright` E2E verification across 7 primary routes (`0` serious/critical violations).
- **`v2.8.0`:** Per-request cryptographic nonce CSP (`proxy.ts` + explicit `force-dynamic` `app/layout.tsx`), sandboxed Live Preview (`CSP: sandbox`, `Sec-Fetch-Dest: iframe`, `event.source` verification), `vault.ts` anti-wipe corruption guard & HashiCorp timeouts, all 8 hand-written TS/TSX/CSS/Electron monoliths split `< 1,000L`, modular CSS partials (`globals.css` `3,983L → 9L` manifest, `0` `!important`, `0` hardcoded CSS hex/`rgba()`), inline `style={{...}}` reduced **429 → 94** (`0` inline hex/`rgb`/`rgba`), standalone `global-error.tsx` styling, ESLint (`0` errors/warnings), 166 undefined CSS tokens resolved + `design-tokens.test.ts`, Vitest `*.test.{ts,tsx}` with 8/8 hook coverage (**383** tests), and **16/16** WCAG 2.1 AA routes blocking `moderate`, `serious`, and `critical` (`0` violations).
- **`v2.9.0`:** Full 4-locale i18n/RTL switcher (`en`, `es`, `fr`, `ar`), TOTP MFA (`totp.ts`), CSP violation reporting (`/api/security/csp-report`), shared state store (`shared-state-store.ts`), accessible `SkeletonLoader` and `ErrorRecoveryCard`, Lighthouse CI `>= 95` desktop accessibility/best-practices gates, **642** Vitest tests (**94** files), and **49** Playwright E2E tests (**18** WCAG 2.1 AA routes + keyboard/RTL/reduced-motion matrix).
- **`v3.0.0`:** Distributed Redis operator-session revocation across all 16 protected API routes, fail-closed production vault with `slotId` AES-GCM AAD, pooled Redis shared state with atomic Lua rate limits & shared TOTP replay protection, QC-blocked top CTA banner (removing surprise auto-redirect), `SkeletonLoader`/`ErrorRecoveryCard` adoption, server-side review acceptance receipts, `Open in VS Code`, Electron IPC sender-origin verification & 10 MB log rotation, Next.js `standalone` Docker runtime (`node server.js` PID 1), and **688** Vitest tests (**101** files).
- **`v3.1.0` / `v3.1.1`:** **Sprint Board** (`SprintBoardView.tsx`), **Merge Queue** (`MergeQueuePanel.tsx`), **Full-Stack Epics** (`ProjectEpicsTab.tsx`), **CTO Inline PR Diff Review** (`CtoDiffReviewPane.tsx`), sandbox-safe **Live Preview** element picker & Playwright recorder (`LivePreviewPane.tsx`), **DeepWiki** (`DeepWikiTab.tsx`), `NightShiftConsolePane.tsx` mounted in `/alerts?tab=nightshift`, inline Decision Inbox confirmation dialogs (`DecisionInboxPanel.tsx`, `ExecutiveDecisionInboxCard.tsx`), honest HTTP `409` notices, read-only web `RuntimeEnginePanel.tsx`, modal focus traps + 20 languages (`PushLocalBranchModal.tsx`, `SprintPlannerModal.tsx`), RFC 9457 `parseError`, 60s SSE recovery probe, Command Palette deep links, **783** Vitest tests (**129** files), and **53/53** Playwright E2E tests (`e2e/v310-coding-company.spec.ts`).

Screenshots below were captured on `v2.4.0`.

<table>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/02-chat.png" alt="PM Studio Chat and SOW Intake">
      <p align="center"><sub><b>PM Studio Chat</b> (<code>/chat</code>) — Requirements intake, ZIP/folder/Git attach &amp; live SOW editor</sub></p>
    </td>
    <td width="50%">
      <img src="docs/screenshots/17-mission-output.png" alt="Mission Output Code Tree and Requirement Receipts">
      <p align="center"><sub><b>Mission Output</b> (<code>/missions/output</code>) — Multi-file tree, diffs, ZIP/patch/SBOM, Gap Sweep &amp; Live Preview</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/07-agents.png" alt="Agent roles Control Grid">
      <p align="center"><sub><b>Agent roles</b> (<code>/agents</code>) — Active runtime dependencies, pod filters &amp; live health grid</sub></p>
    </td>
    <td width="50%">
      <img src="docs/screenshots/15-settings.png" alt="Settings and Encrypted API Key Vault">
      <p align="center"><sub><b>Settings &amp; Vault</b> (<code>/settings</code>) — Provider slots, 4-tier presets &amp; topology controls</sub></p>
    </td>
  </tr>
</table>

<details>
<summary><b>Explore all remaining Mission Control views (10 screenshots + route index)</b></summary>

<br/>

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/01-home.png" alt="Launch Pad"><p align="center"><sub><b>Home</b> (<code>/</code>) — Health snapshot &amp; Needs Attention</sub></p></td>
    <td width="50%"><img src="docs/screenshots/04-missions.png" alt="Missions"><p align="center"><sub><b>Missions</b> (<code>/missions</code>) — Launch form &amp; active queue</sub></p></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/05-mission-history.png" alt="Mission History"><p align="center"><sub><b>Mission History</b> (<code>/missions/history</code>) — Filters, search &amp; CSV/JSON export</sub></p></td>
    <td width="50%"><img src="docs/screenshots/06-projects.png" alt="Projects"><p align="center"><sub><b>Projects</b> (<code>/projects</code>) — Decisions, accepted versions &amp; audit trail</sub></p></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/09-protocol-bus.png" alt="Protocol Bus"><p align="center"><sub><b>Protocol Bus</b> (<code>/protocol-bus</code>) — 6-lane Redis stream inspector</sub></p></td>
    <td width="50%"><img src="docs/screenshots/10-alerts.png" alt="Alerts"><p align="center"><sub><b>Alerts</b> (<code>/alerts</code>) — Guardrails &amp; blocked-mission links</sub></p></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/11-performance.png" alt="Performance"><p align="center"><sub><b>Performance</b> (<code>/performance</code>) — Delivery rate, latency &amp; spend</sub></p></td>
    <td width="50%"><img src="docs/screenshots/12-databases.png" alt="Databases"><p align="center"><sub><b>Databases</b> (<code>/databases</code>) — 6-store health, row counts &amp; Knowledge Lake Packs</sub></p></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/13-repo-import.png" alt="Repo Import"><p align="center"><sub><b>Repo Import</b> (<code>/repo</code>) — ZIP/folder/Git baseline import</sub></p></td>
    <td width="50%"><img src="docs/screenshots/14-audit-log.png" alt="Audit Log"><p align="center"><sub><b>Audit Log</b> (<code>/audit</code>) — Hash-chained activity log</sub></p></td>
  </tr>
</table>

<sub>Legacy/contextual routes retained off the sidebar: <code>/logicnodes</code> (linked from Mission Detail when LogicNodes exist) and <code>/builder</code>.</sub>

</details>

## Enterprise Security, Resilience & Topologies

- **Identity, desktop and network access.** Base Compose defaults include API-key gateway authentication and a local operator session bypass protected by loopback `Host` pinning and `Sec-Fetch-Site` DNS-rebinding/CSRF guards ([`proxy.ts`](apps/mission-control/proxy.ts)). Disable the bypass before configuring shared access. Mission Control enforces a per-request cryptographic nonce CSP ([`proxy.ts`](apps/mission-control/proxy.ts) + `force-dynamic` [`app/layout.tsx`](apps/mission-control/app/layout.tsx)), strict Electron URL/scheme allowlists, and OS `safeStorage` (DPAPI) vault-key wrapping ([`electron/security.ts`](apps/mission-control/electron/security.ts)).
- **LLM and agentic AI guardrails.** Outbound prompt scanning ([`llm_safety.py`](services/orchestrator/orchestrator/llm_safety.py)) and API-boundary PII/secret detection ([`shared_runtime/pii_guard.py`](shared_runtime/pii_guard.py)) block/redact modern cloud, repository, and private-key secrets; all `workspace.read`, `workspace.search`, and `research.fetch` outputs are wrapped in `<untrusted_external_content>` with case/whitespace-tolerant delimiter neutralization; and `research.fetch` enforces DNS-pinned SSRF protection.
- **Supply chain and artifact verification.** All third-party Compose images are `@sha256:` digest-pinned ([`deploy/docker-compose.yaml`](deploy/docker-compose.yaml), enforced by [`test_compose_hardening.py`](tests/services/test_compose_hardening.py)). GitHub Actions workflows pin third-party actions by 40-char SHA, run `pip-audit`, Bandit, Trivy, full-history gitleaks, CodeQL, copyleft license blocking, dual SPDX/CycloneDX SBOMs, and SLSA build provenance (`actions/attest-build-provenance` v4.2.2 in [`release.yml`](.github/workflows/release.yml)). Inspect exported SBOMs from [`deploy_exporter.py`](services/orchestrator/orchestrator/deploy_exporter.py) and verify signatures against your trusted key when required.
- **Observability and deployment readiness.** Structured JSON logging with `mission_id` and OpenTelemetry `trace_id`/`span_id` correlation ([`structured_logging.py`](shared_runtime/structured_logging.py)) is wired across all 6 services, with W3C `traceparent`/`tracestate` propagation across Redis streams and `sandbox_runner`, SRE golden-signal and data-plane Grafana dashboards, multi-window burn-rate SLO alerts, and Helm PSS `restricted` / canary / ExternalSecrets validation ([`validate_helm_chart.py`](scripts/validate_helm_chart.py)). Check the [operations runbook](docs/OPERATIONS_RUNBOOK.md), [recovery playbook](docs/DEPLOYMENT_DR_PLAYBOOK.md) and [release gate](docs/RELEASE_TRUST_PROMOTION_GATE.md). Retain evidence from your environment and exact revision evaluated.
- **`v3.1.1` five-phase security, data & reliability hardening.** Enforced tenant ABAC across `v3.1.x` routes (`routes/_deps.py`), strict `RepoBindingSyncBody`, gateway proxy redirect/role/header/SSE hardening, dedicated `DEPENDENCY_PROVISIONER_API_KEY`, `DOCKER_PROXY_ALLOW_NETWORKS` + orphan network reaper, `GIT_BRIDGE_ALLOWED_ROOTS` + hardened async git bridge, and fail-closed Night Shift HMAC (`c5e91d53`); added transactional `migrations.py` + `V021_v310_integrity_indexes_and_constraints.sql`, GDPR DSAR across `V018`–`V020` & `.artifact-store/`, Neo4j/Milvus/Qdrant backups + `--seed-canary` DR drill, and tenant-scoped `knowledge_lake_scope.py` (`6748d518`); hardened intake PEL/DLQ isolation, OS advisory git locks & `KeyedThreadLockPool`, fail-closed Epics/Merge Queue/CTO review, and `POST /missions/{id}/push-local-branch/confirm` split audit (`b45035fc`); wired `metrics_v310.py`, **115** CI module coverage floors, and **14** mutation targets (`81cea1d3`).
- **`v3.0.0` full-stack security, sovereignty & infrastructure hardening.** Added `V017` PostgreSQL audit-table immutability triggers (`BEFORE UPDATE OR DELETE`, gated by `thefactory.allow_audit_prune`) with `CHAIN_PRUNE_ANCHOR` checkpoints and `ON DELETE RESTRICT`; fail-closed tenant ABAC and admin-only GDPR DSAR erasure with verified actor binding; `current_data_classification` LLM sovereignty enforcement across `providers.py` and `ProviderAdapter.send()`, system+user prompt redaction, recursive tool-result scrubbing, and pinned HTTPS MCP/research egress; real orchestrator mTLS (`sslmode=verify-full`, PgBouncer `verify-ca`), `postgresql.prod.conf` WAL archiving, and complete Helm templates (`sandbox-runner`, `dependency-provisioner`, `protocol-bus-mcp`, `audit-retention-cronjob`); ECDSA-signed compliance bundles ([`export_compliance_bundle.py`](scripts/export_compliance_bundle.py)); and closed `GHSA-f4wf-2j4g-3fh3`.
- **Phases 1–6 enterprise hardening (`v2.9.0`).** Zero-trust OIDC/JWT, RBAC/ABAC tenant isolation, token revocation, TOTP MFA, CSP reporting, and secret/cert rotation checks ([`check_secret_rotation.py`](scripts/check_secret_rotation.py)); Redis distributed leases ([`distributed_lock.py`](shared_runtime/distributed_lock.py)), PostgreSQL read-replica routing, shared Mission Control state, and automated PITR/DR drills ([`run_dr_drill.py`](scripts/run_dr_drill.py)); RFC 9457 Problem Details, cursor pagination, universal `Idempotency-Key` middleware, API versioning ([`API_VERSIONING.md`](docs/API_VERSIONING.md)), and OpenAPI contract verification ([`verify_openapi_contract.py`](scripts/verify_openapi_contract.py)); W3C trace propagation across Redis Streams, Protocol Bus, and `sandbox-runner`, Grafana SRE/LLM dashboards, multi-window burn-rate SLOs, and Helm PSS/canary/ExternalSecrets CI gate; 4-locale i18n/RTL (`en`, `es`, `fr`, `ar`), Lighthouse CI `>= 95` gates, and keyboard/RTL/reduced-motion E2E checks; chaos resilience suite, AST mutation gate `>= 80%` ([`run_mutation_check.py`](scripts/run_mutation_check.py)), sustained load harness ([`run_sustained_load_test.py`](scripts/run_sustained_load_test.py)), and tamper-evident compliance bundle exporter/verifier ([`export_compliance_bundle.py`](scripts/export_compliance_bundle.py)). Closed GitHub Security/CodeQL alerts (**1,773 → 0** target, **0** Dependabot alerts), upgraded `sandbox-browser` to digest-pinned `playwright:v1.66.1-noble` + `esbuild@0.28.2` with runtime `npm`/`npx` removed, and routed offline OS SARIF to CI artifacts while all **7** production service images stay blocking and SARIF-uploaded.

<details>
<summary>Source checkout commands</summary>

Run the following from the repository root after completing setup. Check the [Makefile](Makefile) for prerequisites and platform requirements.

| Command | Action |
|---|---|
| `make up-condensed` | Build and start the shared-worker stack. |
| `make up-full-dedicated` | Build and start the dedicated services listed in the Makefile. |
| `python scripts/manage_topology.py --status` | Inspect the selected topology and running containers. |
| `make sandbox-images` | Build the vendored test runners and browser image. |
| `python scripts/export_openapi.py --check` | Identify differences between the gateway and orchestrator APIs and their checked-in specifications. |
| `python scripts/validate_documentation.py` | Check documentation metadata, links and diagram sets. |
| `python scripts/validate_documentation_facts.py` | Verify docs match release version, 70 roles, protocols, transitions, environment variables and playbooks. |
| `python scripts/architecture_atlas.py --check` | Confirm the offline architecture atlas is up to date. |
| `ruff check services shared_runtime tests scripts` | Run Python lint including error-handling and complexity rules (`S110`, `S112`, `TRY400`, `PERF102`, `C901 <= 10` on prod). |
| `npm --prefix apps/mission-control run test:e2e` | Run Playwright E2E and WCAG 2.1 AA `@axe-core/playwright` checks. |
| `python scripts/run_brownfield_benchmark.py --mode offline` | Check fixture integrity without submitting live missions. |
| `make audit` | Run the repository production review checks. |

Run integration tests only against a dedicated test environment. A configured live stack can launch real missions and incur provider charges.

</details>

## Documentation Index

Start with the **[numbered master index](docs/MASTER_INDEX.md)** for document identifiers and revisions. The [handbook](docs/HANDBOOK.md) provides task-based navigation. The [implementation status](docs/IMPLEMENTATION_STATUS.md) distinguishes implemented capabilities, measured results and open release checks.

| Task | Reference |
|---|---|
| Browse architecture visually | [Offline architecture atlas](docs/atlas/index.html) |
| Run a mission | [Operator guide](docs/user/OPERATOR_GUIDE.md) |
| Contribute or verify changes | [Development guide](docs/engineering-drafts/DEVELOP.md) and [quality gates](docs/TESTING_QUALITY_GATES.md) |
| Understand a design decision | [Design reconciliation](docs/ADR_DESIGN_RECONCILIATION_2026-08-01.md) |
| Review release changes | [Changelog](CHANGELOG.md) |

## License

theFactory is **source-available** under the [PolyForm Noncommercial License 1.0.0](LICENSE). Public inspection, noncommercial use, modification, and distribution are welcome within the license terms. Uses outside those permissions require a separate written license from the copyright holder.

For commercial evaluation, licensing, enterprise integration, OEM or partnership inquiries, contact [Kevin Herrera](mailto:kherrera3250@gmail.com). See the [licensing strategy](docs/LICENSE_STRATEGY.md) for scope, permitted organizations, and earlier releases. Third-party components retain their own licenses.

<div align="center">
<sub>Built by the Holy Grail Refinery Team · 2026</sub>
</div>
