# Changelog

All notable changes to this project are documented in this file.

The format is based on Keep a Changelog and this project follows Semantic Versioning.

## [Unreleased]

### Fixed
- **CTO inline review and push gate (review findings H2-H8):**
  - A revision that fails runtime QC, regresses existing behaviour or trips a blocking gate no longer replaces the code of a COMPLETE mission.
  - A revision that changes nothing is rejected with a reason instead of being reported as applied.
  - Reverting a file the mission added now deletes it, and empty files survive a revision.
  - Reviewing a blocked mission no longer hides its completion block.
  - Review model calls now run under the mission's spend cap, provider keys and data classification.
  - Equivalence is rechecked for the revised code, and a branch push requires that report.
  - Browser, proxy and gateway timeouts are raised to 290, 280 and 270 seconds. A second review is refused while one is running, and retrying after a timeout does not start a second revision.
- **Remaining review findings (sprints, merge queue, epics, Night Shift, data, UI):**
  - Sprints, the merge queue, epics and Night Shift now finish their work, check project and tenant ownership, and report failures instead of hiding them.
  - A mission's later audit reports are kept, and the raw download, patch and diff return the real code.
  - Data erasure removes mission workspaces. The Postgres restore works on a database that already has the schema.
  - A disaster-recovery drill stops when its new backup is empty instead of testing an older one.
  - CTO review reads the stored code, and refuses to start when that code cannot be read.
  - Approved project playbooks and repository rules now reach planning and code generation.
  - Compose and Helm forward all 23 coding-company feature flags.
  - The new screens are translated into Spanish, French and Arabic.
  - See the [review report](docs/reviews/findings-2026-12-30.md) for each item and the known limits.

### Changed
- The Night Shift approval body no longer requires `target_language`.
- CI runs the storage SQL on a real PostgreSQL server, and 11 new modules have an 80% coverage floor.
- Documentation no longer says tree-sitter parsing is active by default. No grammar is installed, so the structural fallback runs.

### Security
- The orchestrator's `apply-review-comments` route accepts an optional `vault` field, filled in by the Mission Control proxy and never stored. Validation errors now redact any `vault` value.
- The static security audit no longer mistakes code for a comment after an apostrophe, a regex literal or a URL in JSX text, which could hide calls such as `eval`. When a comment is ambiguous, its text is scanned.

## [3.1.1] - 2026-12-30

### Added
- **Phase 5 — Observability, Performance & CI Gates (`81cea1d3`):** Added `metrics_v310.py` Prometheus counters with spans/log context across `v3.1.0` workflows; extended `shared_runtime/structured_logging.py` to extract `project_id`/`sprint_id`/`epic_id`; added Promtail `correlation_id`/`agent_id` metadata; aligned Grafana `mission-lifecycle.json` `"prometheus"` UID; switched `deepwiki_atlas.py` to batched `git cat-file --batch` with 25 MB cap; streamed `workspace_archive.py` and `local_artifact_store.py`; cached `indexer_treesitter.py` parser lookups; added **33** `v3.1.0` CI `--module-threshold` floors (**115** total); expanded `scripts/run_mutation_check.py` to **14** targets (`+4`: `nightshift_budget`, `workspace_git_worktree`, `merge_queue`, `local_artifact_store`); added **18** `v3.1.0` UI components to `apps/mission-control/vitest.config.mts`; hardened mocks with `create_autospec` in `test_pillar{3,4}`; and added `apps/mission-control/e2e/v310-coding-company.spec.ts`.
- **Phase 4 — UX, Error Honesty & Accessibility (`6d7994f4`):** Added `NightShiftConsolePane.tsx` mounted in `/alerts?tab=nightshift`, honest HTTP `409` disabled notices in `SprintBoardView.tsx`/`MergeQueuePanel.tsx`/`ProjectEpicsTab.tsx`, inline approval confirmation & removed hardcoded `decided_by` in `DecisionInboxPanel.tsx`/`ExecutiveDecisionInboxCard.tsx`, read-only web `RuntimeEnginePanel.tsx` honesty, `/projects` `try/catch` + `useConfirm(dangerous:true)` + `?tab=` sync + keyboard row buttons, `RepoRulesSuggestionBanner.tsx` error honesty, `PushLocalBranchModal.tsx`/`SprintPlannerModal.tsx` focus traps + 20 languages, RFC 9457 `parseError`, 60s SSE recovery probe, Command Palette `v3.1.0` deep links, `setup-wizard.html` contrast/alert/form/Ollama note, and 4 previously uncovered Pillar 4 UI unit test suites.
- **Verified Live Quality Gates (`v3.1.1`):** Backend pytest **3,939 passed, 9 skipped, 0 failed** (**93.13%** line / **81.76%** branch / **90.48%** mixed, **8/8** package floors, **115/115** CI module floors passing); **14** AST mutation targets (`scripts/run_mutation_check.py`); Mission Control Vitest **783 tests** (**129** files; **91.49%** stmts / **80.57%** branch / **92.92%** funcs / **92.93%** lines); Playwright E2E **53/53** (including `e2e/v310-coding-company.spec.ts` WCAG 2.1 AA checks); CI `mypy` clean across **341** service/shared source files (`0` errors); `ruff` clean (`0` issues); Mission Control ESLint/TSC (`0` errors/warnings); `production_review_audit.py` **23/23**. Migrations: `V001`–`V021`.

### Security
- **Phase 1 — Security & Isolation Hardening (`c5e91d53`):** Enforced tenant ABAC across `v3.1.0` routes (`routes/_deps.py`), strict Pydantic `RepoBindingSyncBody` mass-assignment fix, Mission Control gateway proxy `redirect: "manual"` / `session.role` / header stripping / path decode / SSE timeout scope, dedicated `DEPENDENCY_PROVISIONER_API_KEY` + prod `SANDBOX_RUNNER_API_KEY:?` & `MISSION_VAULT_ENCRYPTION_KEY:?`, `GIT_BRIDGE_ALLOWED_ROOTS` + hardened flags + async `execFile`, Night Shift fail-closed HMAC + audit events, and `ruff I001` fixes.

### Fixed
- **Phase 2 — Data, Migrations (`V021`) & AI Loops (`6748d518`):** Made `migrations.py` transactional (`-- notx` opt-out for `CONCURRENTLY`), added additive `V021_v310_integrity_indexes_and_constraints.sql` (`NUMERIC(12,6)`, FKs, CHECKs, `BEFORE TRUNCATE` trigger, JSONB expression indexes), switched `upsert_audit_report` to `DO NOTHING` + re-select, fixed GDPR DSAR across `V018`–`V020` & `.artifact-store/`, added real Neo4j/Milvus/Qdrant backups + safe `--seed-canary` DR drill and atomic WAL `archive_command`, fixed DeepWiki & Postmortem `MissionRecord` handling, added tenant-scoped Knowledge Lake lesson retrieval (`knowledge_lake.py` + `knowledge_lake_scope.py`) with `check_prompt`/`redact_pii` on writes, and hardened primary-read cost ledger & AI safety gates.
- **Phase 3 — Reliability, Recovery & Locks (`b45035fc`):** Added intake PEL/DLQ isolation (`runtime.py` + `runtime_intake_helpers.py`), delayed terminal marker/vault deletion, OS advisory git locks (`fcntl.flock`/`msvcrt.locking`) + refcounted `KeyedThreadLockPool`, unified `lifecycle.py` block recorders, atomic `support_delta_verdicts`, non-blocking Redis breaker snapshot cache, sprint dispatch event-loop fix + worktree rollback + lease, `docker-proxy` `DOCKER_PROXY_ALLOW_NETWORKS` + orphan network reaper, fail-closed Epic E2E + `BLOCKED` deadlock fix + `persist_intake_mission`, fail-closed rebased Merge Queue + lease renewal + stale recovery, CTO review verdict/lock/rollback, and Night Shift real `record_support_agent_action` signature + exception `spent_usd` + leader lease renewal + atomic proposal claim + `POST /missions/{id}/push-local-branch/confirm` split audit.

## [3.1.0] - 2026-12-28

### Added
- **Stage 0 Structural Headroom & Additive Spine (`aa7627ea`):** Extracted `api_gateway/routers/registry.py`, modularized 4-locale i18n catalogs into `apps/mission-control/app/lib/i18n-catalogs/{en,es,fr,ar}.ts`, upgraded `workspace_git.py` `_write_git_exclude` to support `git worktree` `.git` pointer files, and registered 16 additive `EventType` values and opt-in `v3.1.0` feature flags.
- **Pillar 1 — Direct Local Git Repo Binding & Branch Push (`V018`, `c8870389`):** Added bare-hub local Git binding (`workspace_binding_api.py`, `host-git-bridge.ts`) and explicit host branch push workflow (`PushLocalBranchModal.tsx`, `ProjectRepoBindingCard.tsx`) preserving root containment and `allow_file_uri=False`.
- **Pillar 2 — CEO Sprint Board, Parallel `git worktree` Squads & Merge Queue (`V018`, `c8870389`):** Added sprint wave planning & dispatch (`sprint_planner.py`, `sprint_dispatcher.py`, `storage_sprints.py`, `routes/sprints.py`), `git worktree` squad isolation (`workspace_git_worktree.py`), shared-by-manifest dependency cache (`dependency_provisioner_shared_cache.py`), serialized validated merge queue (`merge_queue.py`), and `SprintBoardView.tsx`, `SprintPlannerModal.tsx`, `MergeQueuePanel.tsx`.
- **Pillar 3 — Contract-Locked Full-Stack Epics & Hardened Compose Sandbox (`V019`, `b02b96b7`):** Added contract pinning and multi-department epic orchestration (`epic_contracts.py`, `epic_orchestrator.py`, `storage_epics.py`, `routes/epics.py`, `ProjectEpicsTab.tsx`) plus hardened compose execution routed exclusively through `sandbox-runner` (`sandbox_runner_compose.py`, `sandbox_compose.py`).
- **Pillar 4 — CTO Inline PR Diff Review & Live Preview Point-and-Direct / Playwright Recorder (`V019`, `b02b96b7`):** Added line-anchored diff review comments with bounded surgical repair (`cto_review_repair.py`, `routes/missions_review.py`, `CtoDiffReviewPane.tsx`) and sandbox-safe DOM picker / Playwright workflow recorder (`workflow_playwright.py`, `routes/workflows.py`, `LivePreviewPane.tsx`).
- **Pillar 5 — Precision Editing, 20-Language `tree-sitter` & Sandbox Diagnostics (`d7768b01`):** Added anchor-based `workspace.edit_hunks` (`tools_edit_hunks.py`), 20-language `tree-sitter` + delta-sync workspace indexing (`indexer_treesitter.py`, `indexer_delta_sync.py`), and structured `sandbox.diagnostics` (`tools_diagnostics.py`).
- **Pillar 6 — Local DeepWiki, Pod E Business-Rule Atlas, Safe `AGENTS.md` Staging & House Playbooks (`d7768b01`):** Added Neo4j `CodeModule` DeepWiki generation (`deepwiki_atlas.py`, `routes/deepwiki.py`, `DeepWikiTab.tsx`), Pod E business-rule extraction (`pod_e_business_atlas.py`), approval-gated repository rule ingestion (`repo_rules_ingestor.py`), and postmortem House Playbook drafting (`knowledge_postmortem.py`, `routes/knowledge_postmortem.py`).
- **Pillar 7 — CFO-Capped Night Shift, Executive Decision Inbox, `company-lite` Overlay & Electron `RuntimeProvider` (`V020`, `9b4ff3b0`):** Added opt-in off-hours Night Shift scheduler with strict USD budgets and active-mission yield (`nightshift_budget.py`, `nightshift_jobs.py`, `nightshift_scheduler.py`, `storage_nightshift.py`, `routes/nightshift.py`), Executive Decision Inbox & Night Shift Console (`DecisionInboxPanel.tsx`, `ExecutiveDecisionInboxCard.tsx`, `NightShiftConsolePane.tsx` mounted in `/alerts?tab=nightshift`), `deploy/docker-compose.company-lite.yaml` + `local_artifact_store.py`, and Electron `RuntimeProvider` / embedded WSL2 abstraction (`electron/runtime-provider.ts`, `electron/runtime-embedded-wsl2.ts`).
- **Verified Quality Gates:** Backend pytest reached **3,823 passed, 9 skipped, 0 failed** (**92.50%** line / **81.38%** branch / **89.74%** mixed, **8/8** package floors, **82/82** CI module floors passing); Mission Control Vitest reached **730 tests** (**112** files); Playwright E2E **49/49** (**18** WCAG 2.1 AA routes); CI `mypy` clean across **338** source files (`0` errors); `ruff` clean (`0` issues); `production_review_audit.py` **23/23**.

### Fixed
- **Stage A Verification Fixes (`8b8e0246`):** Fixed `entrypoint_sweep.py` to set `PYTHONPYCACHEPREFIX=/tmp/pycache` inside `--read-only` Docker sandboxes, prevented broken Python files from falling through to generic AST projection in `indexer_ast_extractors.py`, isolated `test_phase6_sustained_load.py` gateway rate-limit mutations under `pytest-xdist`, updated Neo4j schema constraint test for `codemodule_composite_unique`, and made `CommandPalette` open-focus deterministic under parallel Playwright load.

### Changed
- Bumped release version to **`3.1.0`** across `pyproject.toml`, `apps/mission-control/package.json`, `apps/mission-control/package-lock.json`, `shell-footer.tsx`, `deploy/helm/thefactory/Chart.yaml`, `deploy/helm/thefactory/values.yaml`, `api-gateway`, OpenAPI specs, generated Mission Control API types, architecture atlas, and canonical documentation.

## [3.0.0] - 2026-12-27

### Added
- **Audit Immutability & Retention Hardening (`V017_audit_immutability_and_retention_hardening.sql`):** Added `BEFORE UPDATE OR DELETE` immutability triggers on `agent_action_events`, `mission_audit_reports`, and `llm_usage_events` (gated by transaction-local `thefactory.allow_audit_prune`), revoked `PUBLIC` execute on `prune_audit_tables`, added `CHAIN_PRUNE_ANCHOR` checkpoint rows preserving digest continuity across pruning, aligned `llm_usage_events.uncached_cost_usd` to `NUMERIC(12, 8)`, and converted audit FKs to `ON DELETE RESTRICT`.
- **Helm & Observability Completeness (PR #846):** Added Helm templates for `sandbox-runner`, `dependency-provisioner`, `protocol-bus-mcp`, and `audit-retention-cronjob`, plus dedicated-agent Prometheus split (`prometheus.dedicated.yml`), Qdrant/Milvus/exporter scrapes, Loki↔Jaeger trace correlation, and `deploy/postgres/postgresql.prod.conf` WAL archiving overlay.
- **Deterministic LLM Behavioral Cassettes & Expanded Eval/Mutation Gates (PRs #844, #846):** Expanded `tests/eval/` to all 20 languages and current models with deterministic cassette/replay tests (`test_llm_behavioral_cassettes.py`); expanded `scripts/run_mutation_check.py` to 10 critical modules with arithmetic/boundary operators and timeout gating; added ECDSA signing and trusted-key verification to `scripts/export_compliance_bundle.py`.
- **70-Agent Spec Honesty & Runtime `RoleContract` Enforcement (PR #825):** Added explicit `execution_mode` on `AgentDefinition`, normalized `RoleContract.allowed_tools` to real `ToolRegistry` names with runtime precondition/budget/timeout/output enforcement, upgraded `AGENT-44-ARCHITECT` to emit structured `architecture_blueprint.v1`, and made `AGENT-60-VALIDATOR` block on unverified mandatory requirements under `enterprise_grade` or `REQUIREMENT_VALIDATION_ENFORCEMENT_ENABLED=true`.
- **Expanded Quality Gates:** Backend pytest reached **3,772 passed, 9 skipped, 0 failed** (**93.20%** line / **82.08%** branch / **90.59%** mixed, **8/8** package floors, **82/82** CI module floors passing); Mission Control Vitest reached **688 tests** (**101** files, **94.52%** lines / **93.23%** stmts / **96.18%** funcs / **84.40%** branches); Playwright E2E **49/49** (**18** WCAG 2.1 AA routes); CI `mypy` clean across **298** source files (`0` errors); `ruff` clean (`0` issues); `production_review_audit.py` **23/23**.

### Security
- **Mission Control Auth, Vault, TOTP, Proxy & Electron Hardening (PR #824):** Wired distributed Redis operator-session revocation (`isOperatorSessionRevokedAsync`) across all 16 protected API routes; failed closed (`VaultUnavailableError`) in production without HashiCorp/admin key; bound `slotId` as AES-GCM AAD; moved TOTP replay keys to shared Redis state with pooled connections and atomic Lua `INCR+EXPIRE`; gated `X-Forwarded-For` behind `MISSION_CONTROL_TRUST_PROXY_HEADERS`; prevented 403→internal-key escalation in gateway proxy; stripped localhost from prod CSP `connect-src`; added Electron IPC sender-origin verification, tighter artifact roots, 10 MB log rotation, and SHA-256 release verification helpers; switched Docker runtime to Next.js `standalone` (`node server.js` PID 1).
- **Gateway, Protocol Bus, Workers & Shared Runtime Hardening (PR #845):** Forwarded caller identity headers on all mission/mutation/operations/erasure routes and tenant-filtered SSE; wired async Redis JWT revocation; rejected `HS*`/`none` OIDC algorithms and extended prod startup guards to `staging`; implemented `PII_GUARD_MODE` at intake and `source_code` prompt-injection scanning; enforced `LOCAL_ONLY_LLM_ENFORCED`/`TIER_3_REGULATED` in builder; switched IP rate-limit buckets to keyed HMAC-SHA256 + OIDC `sub`; capped idempotency body reads (413) and excluded `401`/`403`/`429` from caching; enforced Protocol Bus auth + bounded body before buffering, backpressure before replay/dedup, prod HMAC signing with routing fields, and `schema_version` allowlist; pinned trusted keystore public keys in `crypto_signing.py`; added optional AES-256-GCM envelope encryption + `delete_vault()` in `mission_vault.py`; hardened `pii_guard.py` (multi-line PEM, `Authorization`, Luhn) and `prompt_guard.py` (NFKC, zero-width, Base64).
- **LLM Sovereignty, Prompt Isolation & Tool Egress Hardening (PR #844):** Enforced `current_data_classification` and `_enforce_local_only_policy()` across both `providers.py` and `ProviderAdapter.send()`; applied PII redaction and outbound checks to both `system_prompt` and `prompt`; wrapped untrusted external content in `<untrusted_external_content>`; added recursive Gemini/OpenAI tool-result scrubbing and inbound hijack/exfil blocking; gated `research.fetch` and MCP on sovereignty/research flags with pinned HTTPS transport and 3xx refusal; made `normalize_agent_role()` fail closed (`readonly`).
- **Orchestrator ABAC, DSAR, Sandbox & Provisioner Hardening (PRs #826, #827, #847):** Failed closed on empty mission `tenant_id` when tenant isolation is enabled; restricted DSAR erasure to `admin` with verified actor binding and tenant-filtered exports across all mission/project keys; fixed GDPR DSAR PostgreSQL tables/savepoints, paginated object-store erasure with honest legal-hold reporting, and full filesystem erasure; enforced tenant/project partitioning, PII redaction, and sovereignty checks in Knowledge Lake & embeddings (removing hash-noise fallback and moving Gemini key to `x-goog-api-key` header); upgraded `sandbox-runner` to pooled async `httpx` with trace propagation, 4 MiB output cap, fail-closed prod seccomp, 15s semaphore timeout (503), and age/state-gated orphan reaper; enforced registry allowlists/internal mirrors across 6 ecosystems in `dependency-provisioner`; moved `workspace_git.py` cross-process lock outside workspace trees.
- **Production Compose & Helm Security (PR #846):** Wired real orchestrator mTLS uvicorn args + `https://` gateway URL, `sslmode=verify-full`, PgBouncer `verify-ca`, active `PROMPT_GUARD_BLOCK_ENABLED`/`LLM_SAFETY_BLOCK_ENABLED`/`PROMPT_INTEGRITY_ENFORCED`, bus HMAC signing, explicit `NEXT_PUBLIC_API_BASE_URL`, mutually exclusive Deployment/Rollout, `sizeLimit` on all `emptyDir`s, tightened NetworkPolicy egress, and full `ExternalSecrets` key coverage.

### Fixed
- **Resilience, Concurrency & Rollback Integrity (PRs #824, #825, #826, #827, #844, #845, #847):** Decoupled optional mirror stores from orchestrator `/readyz` 503 gate; fixed intake and bus consumers with single-pass PEL drain, cursor-advancing `XAUTOCLAIM`, `XPENDING` delivery-cap DLQ, and non-fatal `ResponseError` backoff; implemented bounded graceful shutdown and real task cancellation on `POST /missions/{id}/state`; switched Delta verdict and partial metadata writes to row-locked `merge_mission_metadata_fields` (preserving `testdata_manifest` on QC skip); isolated non-provider failures from LLM circuit breakers and released half-open probes in `try/finally`; pooled `llm_cost_ledger` DB access with single-query spend sums; fixed `entrypoint_sweep.py` vendored images and removed crash-swallowing Python fallback; fixed RQCA/polish rollbacks and `PodAuditAgent` non-rubber-stamp verdicts; removed surprise auto-redirect on QC-blocked missions in Mission Control (replaced with explicit CTA banner), adopted `SkeletonLoader`/`ErrorRecoveryCard` across primary views, and persisted server-side review acceptance receipts; canonicalized `gpt-6.1-terrea` → `gpt-6.1-terra`.

### Changed
- Bumped release version to **`3.0.0`** across `pyproject.toml`, `apps/mission-control/package.json`, `apps/mission-control/package-lock.json`, `shell-footer.tsx`, `deploy/helm/thefactory/Chart.yaml`, `deploy/helm/thefactory/values.yaml`, `api-gateway`, OpenAPI specs, generated Mission Control API types, architecture atlas, and canonical documentation.

## [2.9.0] - 2026-12-26

### Added
- **Phases 1–6 Enterprise 10/10 Hardening:**
  - **Phase 1 — Zero-Trust Auth, Session & Browser Security (`91d266b8`, `d715a7f9`):** Added OIDC/JWT + RBAC/ABAC tenant isolation, Redis-backed token/session revocation (`services/api-gateway/api_gateway/token_revocation.py`), TOTP MFA (`apps/mission-control/app/lib/server/totp.ts`), CSP violation reporting (`apps/mission-control/app/api/security/csp-report/route.ts`), internal mTLS / PgBouncer TLS overlays (`deploy/docker-compose.prod.yaml`), and secret/certificate rotation checks (`scripts/check_secret_rotation.py`).
  - **Phase 2 — Scale, Distributed Leases & DR Drills (`7c61577a`):** Added Redis distributed leases with fencing tokens (`shared_runtime/distributed_lock.py`), PostgreSQL read-replica routing, shared Mission Control state (`apps/mission-control/app/lib/server/shared-state-store.ts`), and automated PITR/DR drill workflows (`scripts/run_dr_drill.py`, `.github/workflows/dr-drill.yml`).
  - **Phase 3 — API Contracts, Pagination & Universal Idempotency (`164797b9`):** Standardized RFC 9457 Problem Details (`shared_runtime/http_errors.py`), cursor pagination/filtering (`shared_runtime/pagination.py`), universal `Idempotency-Key` middleware (`services/api-gateway/api_gateway/idempotency.py`), API versioning (`services/api-gateway/api_gateway/versioning.py`, `docs/API_VERSIONING.md`), and OpenAPI contract verification/fuzzing (`scripts/verify_openapi_contract.py`).
  - **Phase 4 — W3C Tracing, SRE SLOs & Progressive Delivery (`ffcfbec4`):** Propagated W3C `traceparent`/`tracestate` across Redis Streams, Protocol Bus, and `sandbox-runner`; shipped SRE golden-signal and LLM/data-plane Grafana dashboards plus multi-window burn-rate SLO alerts; and added Helm PSS `restricted` / Argo Rollouts canary / ExternalSecrets CI validation (`scripts/validate_helm_chart.py`).
  - **Phase 5 — 4-Locale i18n/RTL, UX & Lighthouse CI (`eee9378e`):** Added full 4-locale (`en`, `es`, `fr`, `ar`) i18n and RTL switcher (`LocaleSwitcher`), `SkeletonLoader` and `ErrorRecoveryCard` components, Lighthouse CI `>= 95` desktop accessibility/best-practices gates (`apps/mission-control/lighthouserc.json`), and keyboard/RTL/reduced-motion Playwright E2E matrix (`apps/mission-control/e2e/ux-a11y-matrix.spec.ts`).
  - **Phase 6 — Chaos, Mutation, Sustained Load & Signed Evidence (`409c69df`):** Added chaos resilience matrix (`tests/chaos/test_chaos_resilience_matrix.py`), stdlib AST mutation gate `>= 80%` (`24/30`, `scripts/run_mutation_check.py`), sustained load harness & CI workflow (`scripts/run_sustained_load_test.py`, `.github/workflows/load-test.yml`, `docs/evidence/sustained_load_latest.json`), and SHA-256 manifest-verified compliance bundle exporter (`scripts/export_compliance_bundle.py`).
- **Expanded Quality Gates:** Backend pytest reached **3,530 passed, 9 skipped** (**93.42%** line / **82.48%** branch / **90.81%** mixed, **8/8** package floors, **82/82** module floors `>= 80%`, CI `85/80/85`); Mission Control Vitest reached **642 tests** (**94** files, **94.73%** lines / **83.92%** branches / **93.35%** stmts / **97.32%** funcs); Playwright E2E reached **49 tests** (**18** WCAG 2.1 AA routes + keyboard/RTL/reduced-motion matrix); Lighthouse CI `>= 95`; `mypy` clean across **293** service/shared + script files (`0` errors); `production_review_audit.py` **23/23** checks passing.

### Security
- **GitHub Security, CodeQL & Container Closure (`52781c92`, `a19f4c3f`):** Closed CodeQL and Security alerts (**1,773 → 0** target, **0** Dependabot alerts) across `sandbox_validators.py`, `providers_gemini.py` (extracted shared `_gemini_key_fingerprint()` using domain-separated HMAC-SHA256 for consistent explicit-cache lookup and eviction), and `check_secret_rotation.py` taint hygiene.
- **Hardened `sandbox-browser` Image & Trivy Posture (`52781c92`):** Upgraded `sandbox-browser` to digest-pinned `playwright:v1.66.1-noble` + `esbuild@0.28.2`, removed runtime `npm`/`npx`, and routed offline OS SARIF to CI artifacts while all **7** production service images remain blocking and SARIF-uploaded with **`0` alerts**.

### Changed
- Bumped release version to **`2.9.0`** across `pyproject.toml`, `apps/mission-control/package.json`, `apps/mission-control/package-lock.json`, `shell-footer.tsx`, `deploy/helm/thefactory/Chart.yaml`, `api-gateway`, OpenAPI specs, and canonical documentation.

## [2.8.0] - 2026-12-25

### Added
- **Default-Deny Sandbox Seccomp & Container Hardening (`46403383`):**
  - Replaced `deploy/sandbox-seccomp.json` with a default-deny (`SCMP_ACT_ERRNO`) Moby-derived allowlist blocking `io_uring_*`, `userfaultfd`, `ptrace`, `bpf`, `mount`/`fsopen`/`move_mount`, `open_by_handle_at`, `unshare`/`setns`, `kcmp`, `pidfd_getfd`, and kernel-module syscalls, with namespace-masked `clone` and `clone3` `ENOSYS` glibc fallback; live-verified across Python, Node, and Go, and enabled by default on `sandbox-runner`.
  - Added dedicated `provisioner-net` isolating `dependency-provisioner` from internal databases and `docker-proxy`, Redis `0600` tmpfs config + `REDISCLI_AUTH` healthcheck hygiene, prod `QDRANT_API_KEY`/`MILVUS_TOKEN` auth requirements, `RS256`-only base `OIDC_ALLOWED_ALGORITHMS`, `LLM_SAFETY_BLOCK_ENABLED=true` default in `docker-compose.prod.yaml`, and `read_only` hardening on `docker-proxy` and `mission-control`.
  - Added `deploy/sandbox-images/browser/package.json` + `package-lock.json` (`npm ci`), digest-pinned `docker:29-cli@sha256:...` in `services/orchestrator/Dockerfile`, SHA-pinned `restore-full-readme.yml`, `FORCE_JAVASCRIPT_ACTIONS_TO_NODE24: "true"` across all 6 workflows, blocking Trivy scans on all 7 production service images (non-blocking on offline `sandbox-browser`; `838cddc2`), pinned CI security tools, and `env:`-safe `github.ref` script handling.
- **Mission Control ESLint, Per-Request Nonce CSP & Expanded Test Gates (`46403383`):**
  - Added `apps/mission-control/eslint.config.mjs` (`@eslint/js`, `typescript-eslint`, `react-hooks`, `jsx-a11y`) wired into `npm run lint` alongside `tsc --noEmit` and `tsc -p electron/tsconfig.json --noEmit` (**0 errors, 0 warnings**).
  - Implemented per-request cryptographic nonce CSP (`proxy.ts` + dynamic `app/layout.tsx`, removing `'unsafe-inline'`/`'unsafe-eval'` from production `script-src` and static CSP from `next.config.mjs`) with `proxy-csp.test.ts`.
  - Expanded Vitest to `*.test.{ts,tsx}` and measured **8/8** hook files (`68` files / `383` tests), expanded `@axe-core/playwright` WCAG 2.1 AA E2E coverage to **16/16** routes blocking `moderate`, `serious`, and `critical` violations (`0` violations), and expanded CI `mypy` to **285 source files** (entire `services/orchestrator/orchestrator` + all services, `0` errors; `92f322fe`) with permanent Ruff `C901` (`max-complexity = 10`) enforcement on all production Python code and **42** per-module coverage floors.
  - Added `shared_runtime/{tracing,agent_auth,project_identity}.py` consolidating duplicated tracing (`OTEL_SAMPLING_RATIO` sampling parity across all 7 services), HMAC secret lookup, and project ID normalization.

### Fixed
- **Critical & High Security Closures (`46403383`):**
  - Enforced fail-closed `_normalize_and_contain` mount containment (including non-existent children of symlink parents), `validate_sandbox_base_image` allowlist, `SANDBOX_ALLOW_IMAGE_PULL=false` default on `sandbox-runner`, removed `base_image` from LLM tool schemas, and added `_validate_rqca_compose_file` parity (image, host-namespace, `cap_add`, `devices`, external-network checks).
  - Sandboxed Live Preview HTTP responses (`CSP: sandbox`, `Sec-Fetch-Dest: iframe` gate on HTML, Electron navigation & `X-Desktop-Auth` exclusion with duplicate-slash normalization, and `LivePreviewPane` `event.source` verification).
  - Hardened `dependency-provisioner` with `_sanitized_pm_env` (stripping `INTERNAL_SERVICE_API_KEY`), `requirements.txt` staging validation, `package.json` `ssh://`/shorthand rejection, `.npmrc`-free staging + `NPM_CONFIG_USERCONFIG=devnull`, streaming wheel zip-bomb caps (`64 MiB`/`256 MiB`), and `realpath` containment.
  - Hardened `workspace_git.py`/`workspace.py`/`workspace_api.py`/`workspace_archive.py` with `WORKSPACE_LOCAL_IMPORT_ALLOWED_ROOTS` (default-deny in container/prod), `-c core.fsmonitor=false -c protocol.ext.allow=never -c http.followRedirects=false`, SSRF global-IP checks, `allow_file_uri=False` in `create_from_git`, and symlink/pre-read size checks.
  - Fixed `api-gateway` `pack_name` path traversal, unauthenticated `X-API-Key` rate-limit bypass, `TIER_3_REGULATED` web-search enum mismatch, `PROMPT_GUARD_MODE=block` on PM/Builder routes, `check_inbound_response()` wiring, untrusted tool output wrapping, and streaming byte caps on `research.fetch`/MCP.
  - Hardened Electron `statusWindow`/`wizardWindow` pinned navigation, global `web-contents-created` guard, `resolveAllowedArtifactDir` (UNC/ordering/`realpath`/`userData/output`), `FS_SHOW_OPEN`/`FS_SHOW_SAVE` sanitization, `generateEnvFile` CR/LF/NUL rejection, `open-vscode` `cmd.exe` removal, `gateway` `cookie`/`x-desktop-auth` stripping, and `node22` build target.
- **Error Handling, Reliability & Frontend Quality (`46403383`):**
  - Hardened Redis consumer loops in `pod-worker`, `agent-runtime`, and `audit-worker` with exception backoff, crash-logging `done_callback`, `/health`/`/readyz` `consumer_running` checks, single-pass `"0"` PEL drain (with `1.0s` failure backoff), and 30s `xautoclaim`.
  - Unified PII-redacted JSON logging (`STRUCTURED_JSON_LOGS` + `LOG_FORMAT=json`), wired `mission_log_context` middleware/bindings across all services, added `exc_info=exc` to global FastAPI 500 handler, fixed `ProtocolBusConsumer._consume_lane_grouped` empty-pending truthiness bug, and added explicit Redis/Postgres timeouts.
  - Added `vault.ts` anti-wipe `VaultCorruptError` + undecryptable entry preservation, strict `slot_id` regex, HashiCorp Vault timeouts, and typed `/api/vault` status codes; migrated `pm/feature-contract` to `upstream-fetch.ts`; fixed `slice_quality_gate.py`, `create_task` tracking (`RUF006`), `runtime_polish_helpers.py` precedence (`RUF021`), `security_engineering.py` `llm_review_error`, gap-analysis error report, and `sandbox_exec.py` reaping/`CancelledError` cleanup.
  - Eliminated the 12-module `orchestrator/routes/*` circular import (all `internal_*` modules cold-import cleanly); fixed `DialogProvider` ref/memoization/focus-trap, `chat/page.tsx` `useLayoutEffect`, `ErrorBoundary` sanitization, `useChatWorkflow`/`useMissionDetailStream` `AbortSignal` forwarding & bounded SSE retry, and all 166 undefined CSS custom properties (`design-tokens.test.ts`).

### Changed
- **Full Structural Refactoring & Post-Audit Hardening (`838cddc2`, `92f322fe`, `c4dc5066`):**
  - **CI & Container Fixes (`838cddc2`):** Moved `import yaml` lazy inside `_validate_rqca_compose_file()`, reset `umask 022` / `chmod 755` for Redis TLS runtime certs, purged Stage-2 `pip`/`setuptools`/`wheel` from all 6 lean runtime Python images, upgraded `wheel>=0.46.2` + narrow `deploy/trivyignore-orchestrator.txt` for `orchestrator`, kept Trivy blocking on all 7 production service images (non-blocking on offline `sandbox-browser`), and restored coverage floors.
  - **Python Decomposition & Typing (`92f322fe`):** Decomposed all **18** production Python monoliths under `1,000L` (largest: `agent_runtime/main.py` at `935L`) behind thin façades preserving `AGENT_REGISTRY` AST literal, single `docker run` path, and `SANDBOX_SECURITY_FLAGS`; eliminated all **46** `importlib.import_module(` shims (`→ 0`), all **196** prod `C901 > 10` functions (`→ 0`, `0` `# noqa: C901`), and all **326** `orchestrator` `mypy` errors (`→ 0` across **285** files); permanently enabled `C901` in `pyproject.toml` and full `services/orchestrator/orchestrator` `mypy` in `.github/workflows/ci.yml` (`3,182` passed, `9` skipped, all `42` module floors passing).
  - **Mission Control, CSS & Electron Decomposition (`c4dc5066`):** Decomposed all **8** hand-written TS/TSX/CSS/Electron monoliths under `1,000L` (`globals.css` `3,983L → 9L` manifest + 8 `< 800L` partials + `panel-components.css`/`panel-pages.css`; thin façades for `types.ts`, `api-client.ts`, `vault.ts`, `electron/main.ts`, `api/repo/review/route.ts`, `repo/page.tsx`, `settings/page.tsx`); eliminated all **7** CSS `!important` rules (`→ 0`) and **88** hardcoded CSS hex/`rgba()` values (`→ 0`); reduced TSX inline `style={{...}}` sprawl **429 → 94** (`0` inline hex/`rgb`/`rgba`).
  - **Post-Audit Security & Error-Handling Polish (`c4dc5066`):** Restored standalone CSS imports, narrowed `toDisplayError` import, and guarded `error?.digest` in `global-error.tsx`; added explicit `export const dynamic = "force-dynamic";` in `app/layout.tsx`; converted `ProtocolBusConsumer` grouped mode to single-pass `"0"` PEL drain + 30s `xautoclaim`; added `closed` listener cleanup in `electron/window-lifecycle.ts`, single-flight health polling, and early-exit racing in `preview-auth.ts` (plus exact `/api/local/preview` + `frame.parent` auth exclusion); skipped ZIP symlinks in `app/api/repo/archive.ts`; isolated `shutdown_app_tasks` cleanup in `app_lifecycle.py`; logged probe/retry failures with `exc_info=True` across all 6 hotspot Python files; and defaulted `SANDBOX_ALLOW_IMAGE_PULL=false` + bundled seccomp on in `sandbox_validators.py`/`sandbox_exec.py` alongside hardened RQCA compose validation, `package-lock.json` `resolved` URL validation, symlink-safe npm staging, and `workspace_api.py` containment.
  - **Enterprise Testing & 80%+ Coverage Across the Board (`2a80a223`):** Added real behavioral regression tests for all `c4dc5066` post-audit fixes (`test_v280_post_audit_hardening.py`), permanent structural-invariant guards (`test_enterprise_structural_guards.py`, `app/lib/structural-guards.test.ts`), and full unit tests covering all 4 new Electron modules, `tray.ts`, all 8 React hooks, API modules, `vault-hashicorp.ts`, low-coverage API routes, `archive.ts` ZIP symlinks, `global-error.tsx`, and all 55 previously `< 80%` Python modules. Python reached **93.13%** line / **81.96%** branch / **90.46%** mixed (**0** prod files `< 80%` line rate, **73** files at 100%); added `--package-threshold` to `scripts/check_coverage_thresholds.py` (`8/8` packages `>= 80%`), raised CI floors to `85/80/85` with **72** per-module floors (all 30 newly split submodules included), expanded `vitest.config.mts` to all 10 Electron modules + `global-error.tsx`, and raised Vitest thresholds to **`80/80/80/80`** (**85** files / **575** tests: **95.40%** lines / **93.97%** stmts / **97.25%** funcs / **84.33%** branches).
  - **14-Area Enterprise Hardening Upgrade:** Added shared `shared_runtime/redis_stream_consumer.py` (`100%` coverage), retry jitter across all workers/LLM/SSE, `audit_worker` `_write_dlq` ack-only-on-success fix, `ProtocolBusConsumer` durable consumer-group default, thread-safe single-probe LLM circuit breakers, reused `httpx.AsyncClient` in both `providers_http.py` and `api-gateway`, unified JSON `"exception"` logging & semantic HTTP / content-negotiated RFC 9457 `problem+json` errors; added `V016_integrity_and_audit_immutability.sql` (`UPDATE`/`DELETE`/`TRUNCATE` revokes, `SET search_path` batched prune, `NULLS NOT DISTINCT`), `storage_projects.py` `conn.transaction()` + `FOR UPDATE`, pooled `_locked_mission_metadata_update` + `statement_timeout`/`lock_timeout`, LRU/TTL caches, `verify_audit_chain()` + CLI, `compliance_dsar.py` GDPR Art. 15/17 export & cross-store erasure (`86.97%`), `feature_flags.py` (`100%`), admin-only `prune-audit` with min retention floor, hard `TIER_3_REGULATED` local-only Ollama LLM block, `sandbox-runner` concurrency semaphore, `backup_full_stack.py`, and hardened `restore_postgres.ps1`; upgraded `api-gateway` to 13 Pydantic v2 mutating models, caller-scoped `Idempotency-Key`, 12-model `ALLOWED_LLM_MODELS`, OpenAPI `2.8.0` & `"knowledge-packs"` tag, bounded SSE cap, and in-memory rate-limit fallback; fixed `MissionFailureRateHigh` ratio PromQL, Alertmanager webhook, Promtail proxy URL, Loki loopback/volume/168h retention, Redis `noeviction` (base + prod), tuned `postgresql.conf`, Compose `cpus:`/`stop_grace_period: 30s`/healthchecks (`qdrant`, `milvus`, `jaeger`), added Kubernetes/Helm chart (`deploy/helm/thefactory/`), authenticated Locust harness, GitHub CodeQL Default Setup (9 languages) + `.github/workflows/dast.yml` (OWASP ZAP), honest `--attestation-verified`, **75/75** Python module floors all `>= 80%`, PR `electron-e2e`, prod bypass guard in `operator-session.ts`, unlock brute-force rate limit (`429`), fixed `ErrorBoundary` CSS & `CostPanel.tsx` null guard, `CommandPalette` focus trap/restoration/ARIA, light & `forced-colors` themes, `app/lib/i18n.ts`, `/performance` Refresh button, and real **18/18** WCAG 2.1 AA routes + open `CommandPalette` Playwright E2E (**44/44** passed). Updated `PRIVACY_POLICY.md`, `COMPLIANCE_EVIDENCE_MAPPING.md`, `ARCHITECTURE.md`, `ADR_DESIGN_RECONCILIATION_2026-08-01.md`, and `DEPLOYMENT_DR_PLAYBOOK.md`.
  - **Phases 1–6 Enterprise Hardening:** Added zero-trust OIDC/JWT + RBAC/ABAC tenant isolation, `token_revocation.py`, TOTP MFA (`totp.ts`), CSP violation reporting, prod mTLS/PgBouncer TLS overlays, and `scripts/check_secret_rotation.py` (`91d266b8`, `d715a7f9`); Redis distributed leases (`shared_runtime/distributed_lock.py`), Postgres read-replica routing, shared Mission Control state store (`shared-state-store.ts`), and PITR/DR drill workflow (`scripts/run_dr_drill.py`, `.github/workflows/dr-drill.yml`; `7c61577a`); RFC 9457 Problem Details, cursor pagination/filtering (`shared_runtime/pagination.py`), universal `Idempotency-Key` middleware, API versioning (`docs/API_VERSIONING.md`), and OpenAPI contract verifier/fuzzer (`scripts/verify_openapi_contract.py`; `164797b9`); W3C `traceparent`/`tracestate` propagation across Redis streams & `sandbox_runner`, SRE golden-signal & LLM/data-plane Grafana dashboards, multi-window burn-rate SLO alerts, and Helm ExternalSecrets/Argo Rollouts canary PSS `restricted` validation (`scripts/validate_helm_chart.py`; `ffcfbec4`); full 4-locale i18n/RTL (`en`, `es`, `fr`, `ar`) + `LocaleSwitcher`, `SkeletonLoader`/`ErrorRecoveryCard`, Lighthouse CI `>=95` gates, and keyboard/RTL/reduced-motion Playwright E2E matrix (`49/49` E2E, `642/642` Vitest; `eee9378e`); plus chaos resilience matrix (`tests/chaos/test_chaos_resilience_matrix.py`), stdlib AST mutation gate (`scripts/run_mutation_check.py`), sustained load harness (`.github/workflows/load-test.yml`, `scripts/run_sustained_load_test.py`, `docs/evidence/sustained_load_latest.json`), and tamper-evident compliance bundle exporter/verifier (`scripts/export_compliance_bundle.py`).

## [2.7.0] - 2026-12-25

### Added
- **Desktop, Web & OWASP LLM Security Hardening (`0494d054`):**
  - Added strict URL origin/scheme validation (`classifyNavigationUrl`) and Electron `safeStorage` (Windows DPAPI / Keychain / Secret Service) protection with automatic migration for `MISSION_CONTROL_ADMIN_KEY` (`apps/mission-control/electron/security.ts`, `electron/security.test.ts`, wired across `mainWindow`, `statusWindow`, and `wizardWindow`).
  - Upgraded global Next.js `Content-Security-Policy` in `apps/mission-control/next.config.mjs` to full baseline directives (`default-src`, `script-src`, `style-src`, `img-src`, `font-src`, `connect-src`, `media-src`, `frame-src`, `object-src 'none'`, `base-uri`, `form-action`, `frame-ancestors 'none'`) with automated verification (`security-headers.test.ts`).
  - Expanded outbound secret detection in `llm_safety.py` and `shared_runtime/pii_guard.py` (AWS, GCP, OpenAI/Anthropic `sk-*`, Stripe, Slack, PEM private keys, JWTs, GitHub tokens), expanded inbound injection indicators, wrapped **all** `workspace.read` and `workspace.search` outputs inside `<untrusted_external_content>` with case/whitespace-tolerant closing-tag neutralization, and added `tests/eval/test_llm_adversarial_safety.py`.
- **Infrastructure, Sandbox & Observability Hardening (`31502cda`):**
  - Digest-pinned all 8 remaining third-party Compose images to live multi-arch `@sha256:` digests, added explicit `mem_limit` ceilings and Neo4j/Jaeger engine caps on every always-on service (keeping all 6 databases always-on without profiles), and locked with `tests/services/test_compose_hardening.py`.
  - Added `deploy/sandbox-seccomp.json` (25-syscall kernel-escape denylist) and allowlisted opt-in `SANDBOX_RUNTIME` / `SANDBOX_SECCOMP_PROFILE` inside the single `sandbox_exec.py`/`sandbox_runner.py` path without relaxing `SANDBOX_SECURITY_FLAGS` (`test_sandbox_hardening.py`).
  - Added SHA-pinned SLSA build provenance attestation (`actions/attest-build-provenance` v4.2.2) to `.github/workflows/release.yml` with scoped `id-token: write` and `attestations: write` permissions.
  - Added `shared_runtime/structured_logging.py` (`JsonLogFormatter`, `mission_log_context`, `configure_structured_logging` with OpenTelemetry trace/span correlation, `test_structured_logging.py`) and wired it across all 6 services plus `mission_log_context(mission_id)` in `orchestrator/runtime.py`.
- **Automated Quality Gates & Opt-In Release Checker (`e338130e`, `b8fc6feb`):**
  - Wired `mypy` into `.github/workflows/ci.yml` and expanded it to **53 source files** across `shared_runtime`, `protocol-bus-mcp`, `audit-worker`, `agent-runtime`, `pod-worker`, and hardened orchestrator modules (0 issues on Win32 & Linux).
  - Enabled Ruff error-handling rules (`S110`, `S112`, `TRY400`, `PERF102`) in `pyproject.toml` across `services/**`, `shared_runtime/**`, and `tests/**`.
  - Added `@axe-core/playwright` WCAG 2.1 AA E2E suite (`apps/mission-control/e2e/accessibility.spec.ts`, `7/7` routes, `0` serious/critical violations) and an opt-in, read-only GitHub Releases update checker (`electron/updater.ts`, `updater.test.ts`, strict GitHub URL + SemVer validation, zero background auto-downloads).

### Fixed
- **Live App Preview, `visual-qc` & Installer Size (`e34870db`, `9da50ab6`):** Fixed `sandbox_exec` 64 KiB stdout JSON truncation by emitting compact `VISUAL_QC_RESULT` metadata ahead of separate `VISUAL_QC_SCREENSHOT` lines; added `Access-Control-Allow-Origin: *`, `X-Frame-Options: SAMEORIGIN`, on-the-fly `esbuild` TS/TSX/JSX bundling with `<style>` CSS import injection and `serveRoot` containment, and `/app/output:ro` mount; added `outputFileTracingExcludes` for `dist/**` and stripped traced `.next/standalone/dist` to shrink the Windows installer from `1.29 GB` → `191 MB`.
- **Deep QC Bugs & Error-Handling Hygiene (`d431e1bd`, `b8fc6feb`, `65bd8611`):**
  - Added shared `upstream-fetch.ts` (`AbortController` timeout, sanitized `504`/`502` responses) across 6 previously unbounded Mission Control API routes (`operator/mission-state`, `repo/import`, `repo/index`, `repo/review`, `review/approve`, `review/verify`).
  - Added `GIT_COMMAND_TIMEOUT_SECONDS = 60.0` (`WORKSPACE_GIT_TIMEOUT_SECONDS` override) and `TimeoutExpired` → `WorkspaceError` handling in `workspace_git.py`.
  - Replaced brittle positional `router.routes[0..2].endpoint` dispatch in `pod-worker` with named handlers (`pod_worker/routes.py`) and deduplicated `summarize_value()` into `shared_runtime/payload_summary.py`.
  - Eliminated all 17 `S110`/`S112` silent catches (`llm_cost_ledger.py` warnings, explicit `cross_file_audit_error`/`security_audit_error` in `build_merge_helpers.py`, HTTP 409-aware `qdrant_store.py`, debug-logged cleanup blocks in `sandbox_exec.py`, `visual_qc.py`, etc.), fixed all 12 `TRY400` traceback drops (`LOGGER.exception`), `TRY004`, and `PERF102`.

### Changed
- **Modularization Behind Clean Dynamic Façades (`02048610`, `d431e1bd`, `b8fc6feb`, `65bd8611`):** Decomposed 16 oversized source files by **57%–92%** with byte-for-byte OpenAPI parity and zero regression: `api-gateway/main.py` (`2,811 → 757`), `phases_build.py` (`3,529 → 443`), `phases_runtime.py` (`3,017 → 787`), `knowledge_pack_service.py` (`2,712 → 353`), `rqca_agent.py` (`2,169 → 873`), `pod-worker/main.py` (`2,113 → 588`), `generators_artifacts.py` (`1,986 → 149`), `providers.py` (`1,433 → 519`), `adapters.py` (`1,362 → 111`), `agent_tools.py` (`1,490 → 159`), `workspace.py` (`1,434 → 605`), `workspace_indexer.py` (`1,342 → 321`), `routes/internal.py` (`1,352 → 115`), `phases_delivery.py` (`1,297 → 555`), `chat/page.tsx` (`1,248 → 237`), and `missions/detail/page.tsx` (`1,176 → 261`).

## [2.6.0] - 2026-12-24

### Added
- **Post-Build Cross-Slice Gap Analysis (`docs/POST_BUILD_PREVIEW_PLAN.md`):** Added `services/orchestrator/orchestrator/gap_analysis.py` (`AGENT-59-INTEGRATION`, `AGENT-60-VALIDATOR`, `AGENT-50-REVIEWER`) combining universal truncation scans, cross-slice browser wiring checks, speculative `import.meta.glob` dynamic-discovery warnings, requirement-to-evidence validation, and live sweep defects into `gap_analysis_report.v1` with digest-chained `MISSION_GAP_ANALYSIS_COMPLETED` audit events.
- **Dedicated Live Error & Debugging Sweep (UI + Non-UI):**
  - Upgraded `deploy/sandbox-images/browser/visual-qc` and `visual_qc.py` to sweep up to 6 visible enabled UI controls (`interactionSweep`), record `deadClicks` and `errorSweepVerdict`, exit non-zero on uncaught sweep errors, and flag `needs_visual_repair` on `pageErrors`, `consoleErrors`, or `deadClicks`.
  - Added `services/orchestrator/orchestrator/entrypoint_sweep.py` (`AGENT-10-TESTER`) running sandboxed boot/syntax smoke checks for non-UI Python, Node, Go, and Rust entrypoints strictly through `sandbox_exec.run_in_sandbox()`.
  - Added 1 bounded automatic gap/sweep surgical repair pass in `phases_runtime.py` with functional-QC rollback and `MISSION_GAP_SWEEP_REPAIRED` audit events.
- **Opt-In Post-Build Live App Preview & Gap Scorecard in Mission Control:**
  - Added token-gated local preview session manager and API routes (`/api/local/preview`, `/api/local/preview/[token]/[missionId]/[[...asset]]`) with strict path traversal/dotfile blocking, root-relative HTML rewriting, runtime console bridge, and read-only opaque-iframe `Sec-Fetch-Site` exemption in `request-origin-guard.ts`.
  - Added `LivePreviewPane.tsx` (sandboxed iframe without `allow-same-origin`, live runtime console drawer, reload/stop controls, and non-UI entrypoint sweep summary), **Preview App** / **Open Folder** buttons in `OutputHeader.tsx` & `/missions/output`, and the **Gap & Live Error Sweep** scorecard in `RequirementReceiptsPane.tsx`.

### Fixed
- **Universal truncation guard & full-workspace repair merge:** Extended `file_tree.detect_truncated_source()` with cross-format truncation-marker detection (`...[truncated]`, `[truncated at N]`), HTML `<style>`/`<script>`/`</html>` checks, CSS brace/comment checks, and `scan_bundle_truncation()`; extended `cross_file_check.check_browser_bundle()` to flag `truncated_file` and `missing_stylesheet_href`; hardened `rqca_repair.merge_repaired_files()` with `original_files`, `fallback_target_path`, headerless-reply refusal on multi-file trees, and truncated-replacement rejection across all 3 call sites in `phases_runtime.py`.
- **Previous `v2.5.0` stabilization commits (`a7c9a197`):** NSIS `customUnInstall` `SetShellVarContext all` fix, single-file raw-slice recovery + loose JSON unescaping, explicit Gemini context-caching deduplication + unsupported-model backoff, automatic prior Git workspace resume on `?continueMissionId=<id>`, and PostgreSQL `jsonb` `safe_pg_json_dumps()` NUL stripping across all 10 write sites.
- **CI, Release & Dependency Maintenance:** Fixed `ci.yml` SBOM `upload-release-assets: false` (`403` on tag pushes), switched `restore-full-readme.yml` to manual `workflow_dispatch` only, added `repository` metadata in `apps/mission-control/package.json` (fixes `electron-builder` `Cannot read properties of null (reading 'channel')`), excluded `dist` in `apps/mission-control/.dockerignore`, and applied Dependabot upgrade `electron` `42.11.16` → `^45.8.2` (#819). Kept `typescript` pinned at `6.0.2` (#821) because `openapi-typescript@7.13.0` requires the JS compiler AST API (`ts.factory.createKeywordTypeNode`) removed in TypeScript 7.

### Changed
- **First-party licensing:** transitioned prospectively from MIT to PolyForm Noncommercial 1.0.0 (source-available), with separate commercial licensing available. Prior MIT grants and independent third-party licenses remain unchanged. Updated contributor agreement, package metadata, installer license source, and legal documentation.

### Added
- **Live Knowledge Lake verification (`v2.5.0`):** verified all `33/33` active Knowledge Lake packs (`500` playbooks) on the deployed stack at `$0.00` — `12/12` `knowledge/ingestion-acceptance.json` queries (`10` rank #1, `2` rank #2), `KL-01` offline preview (`12` docs), `KL-02` draft isolation (`ordinary_hits=0`), `KL-11` >200-row legacy keyword fallback (`294` rows, rank #1 hit), and `KL-12` language-neutral Go query.
- **Per-agent Protocol Bus HMAC signing (`dbf115c5`):** `protocol_bus_producer.py` now signs the JSON payload and sends `X-Agent-Signature` whenever `AGENT_HMAC_SECRET_<NORM>` is configured, matching `protocol_bus.mcp_server` verification.

### Fixed
- **8 live-test bugs (`19bf0333`, re-verified live at `$2.02`):** preserved explicit `build_tier` (`enterprise_grade` gates and docs), fixed `/data/knowledge-packs` ownership (`appuser`), enforced `POST /missions` enum validation (`422` on invalid `metadata.mission_type`), ran deterministic Pod E on two-phase `PORT` and honored inline `source_code`/`source_filename`, synced completed missions to Neo4j (`HAS_AUDIT_REPORT`, `HAS_KNOWLEDGE`), emitted hyphenated UUIDv4 `correlation_id` values with `pii_guard.py` exemption, honored caller `spend_cap_usd` overrides before build LLM calls, and fixed a bonus `NameError` in `lifecycle.py`.
- **Fail-closed post-repair gates (`dbf115c5`):** `_advance_verified_to_complete` now forces fresh post-repair equivalence and security-compliance reports (`force_refresh=True` on `_prepare_security_compliance_report`) and enforces both readiness flags via `_record_verified_gate_block()`.
- **Spend-cap visibility & security hardening (`5bec038a`, `2372cf77`, `29fe738b`):** surfaced exact `spend_cap_exceeded` spend vs cap on empty-codegen failure, upgraded `pypdf` `6.21.4` → `7.2.0` (`CVE-2026-150312` / Dependabot `#285`), switched `scripts/architecture_atlas.py` to `defusedxml` (Bandit B314), and narrowly ignored unfixed `pillow 13.0.0` `CVE-2026-137940` until `13.1.0` releases.
- **CI test isolation:** set `redis_ready=True` in `test_protocol_bus_producer_signs_with_per_agent_hmac_and_verifies` so fresh `pytest -n auto` workers do not return `HTTP 503`.

## [2.5.0] - 2026-12-21

### Added
- **Governed Knowledge Lake Ingestion & 96-Playbook Library (`V015`):**
  - Additive PostgreSQL schema (`services/orchestrator/orchestrator/migrations/V015_knowledge_packs.sql`) with immutable `knowledge_*` tables preserving all legacy `mission_knowledge` rows and readers untouched.
  - Curated 7-pack library (`knowledge/packs/phase-01`..`phase-07`, **96 playbooks**) cataloged in `docs/knowledge/README.md`, with offline previewer and acceptance verification (`scripts/preview_knowledge_pack.py`, `scripts/manage_knowledge_packs.py`).
  - Full governance lifecycle (`stage` → `approve` exact digest → `publish` with generation locking → `rollback` / `revoke`), atomic `FOR UPDATE SKIP LOCKED` job leases (`state='leased'`) with expired-lease reclamation, and background `knowledge_pack_worker_loop` in `orchestrator/main.py`.
  - Precomputed vector reuse (`EmbeddingReuseCache`) across Qdrant and Milvus with dimension fitting and read-back verification (`qdrant_store.point_exists`, `milvus_store.point_exists`), `qdrant_store.search_knowledge`, `ScopedResultCache`, and Qdrant → Milvus → PostgreSQL RRF hybrid retrieval via `POST /internal/knowledge-packs/query`.
  - Snapshot-pinned planning context (`knowledge_pack_planning.py`) propagated end-to-end through `phases_intake.py`, `routes/internal.py`, PM intake, and CEO delegation before `FETCH`, plus Mission Control `/databases` **Knowledge Lake Packs** console (`KnowledgePacksPanel.tsx`) with scope/owner selectors, preview diff counts (`added`/`changed`/`unchanged`/`removed`), local-first cost disclosure, and sanitized `x-operator-id` forwarding from `api-gateway`.
- **New Structured Documentation Framework:**
  - Introduced task-oriented [`docs/HANDBOOK.md`](docs/HANDBOOK.md) as the primary navigation entry point, the 16-area [`docs/engineering-drafts/`](docs/engineering-drafts/) engineering reference set, the 7-guide [`docs/setup/`](docs/setup/README.md) source onboarding path, the [`docs/knowledge/README.md`](docs/knowledge/README.md) 96-playbook catalog, and CI-enforced metadata/link checks via `scripts/validate_documentation.py`.
- **Verified Brownfield `7/7` & Gemini 4 Prompt Caching Proof:**
  - Live strict brownfield modernization scorecard reached **`7/7` honest passes** (`docs/evidence/brownfield_benchmark_2026-12-21.json`).
  - Confirmed Gemini 4 `systemInstruction` implicit prompt caching (`~80%–88.8%` cache hit rate) in live runs.

### Fixed
- **Knowledge Lake Worker, Sigma Handler & Intake Gaps (`GAP-KL-01`–`GAP-KL-05`):** Resolved `TypeError` when passing precomputed vectors to `qdrant_store.upsert_knowledge` and `milvus_store.upsert_knowledge`, replaced blocking `asyncio.run` inside active event loops with synchronous `vector_for_content`, prevented false divergence warnings on `pack-rev:*` Sigma events, fixed `workspace_indexer.py` scoped upsert, and aligned `KnowledgePacksPanel.tsx` preview diff count to `diff.changed`.
- **Security, Dependency & CI Hardening:** Resolved CodeQL alerts `#652`–`#655`, applied 21 Dependabot upgrades (harmonized Python services, Next.js `16.5.3` / React `19.3.1` / Vitest `5.1.2`, and GitHub Actions), fixed documentation link/metadata validation, resolved `.cmd-palette-trigger` WCAG `label-content-name-mismatch` (`command-palette.tsx`), and aligned `tests/services/test_api_gateway_helpers_unit.py` with `_VAULT_MAX_BYTES = 24576`.

## [2.4.0] - 2026-12-20

### Added
- **43 → 70 Agent Expansion (Phases 0–6 of `docs/EXPANDED_AGENT_ROSTER_PLAN.md`):** Registered 27 new roles (`AGENT-44-ARCHITECT`..`AGENT-60-VALIDATOR` plus read-only Pod E `AGENT-61-PODE-MGR`, `AGENT-62-PODE-AUDIT`, and 8 legacy dialect analysts `AGENT-63-COBOL`..`AGENT-70-MAINFRAME`) with frozen `RoleContract` dataclasses, `LegacyAnalystAgent`, heartbeat synthesis, `EXPANDED_ROSTER_ENABLED` / `POD_E_LEGACY_ANALYSIS_ENABLED` flags, and `_VAULT_MAX_BYTES = 24576`.
- **Deterministic zero-idle activation (`services/orchestrator/orchestrator/expanded_roles.py`):** Routes purely deterministically with zero LLM tokens for unselected roles (simple single-file CLI/calculator controls activate 0 expanded roles); wired into `phases_build.py`, `prompts.py` (stable prefix for prompt caching), and `phases_runtime.py` (`AGENT-60-VALIDATOR` digest-bound requirement-to-evidence matrix with stale-digest invalidation).
- **Full 8-part persona, protocol & 4-tier Gemini 4 parity (`08b9aa4f`):** Added bespoke education/traits/methods/tools/cache hints/standards/`master_instruction` for all 27 new agents + `"legacy_analyst"` category, role-specific protocols and concrete pub/sub topics, Knowledge Lake bindings (`qdrant` + `milvus`, selective `neo4j` / `object_storage`), generalized `support_delta_verdicts` isolation in `main.py`, live non-blocking audit/bus/Knowledge Lake emissions, and **4-tier Gemini 4 routing (`13 gemini-4-carbon / 38 gemini-4-neon / 7 gemini-4-helium / 12 gemini-4-hydrogen`)** with matched OpenAI/Claude catalog presets.

### Fixed
- **Dark-theme KPI text contrast (`CostPanel.tsx`):** Updated non-accent KPI headings to `var(--color-text-primary, #f8fafc)` for crisp readability on dark cards.
- **Missing primary protocols on 6 original support agents (`agent_integrations.py`):** Added `"delta"` to `SECURITY`, `COMPLIANCE`, `TESTER`, `DEPABS`, `RQCA` and `"beta"` to `AUDIO` so all 70 agents satisfy `primary in protocols`.
- **Full `v2.4.0` Bug Sweep & Gap Remediation (`BUG-01`–`BUG-10`):**
  - Wired `AGENT-60-VALIDATOR` `requirement_validation_blocked` into the completion gate and cached-QC guard (`phases_runtime.py`, `REQUIREMENT_VALIDATION_ENFORCEMENT_ENABLED`, always enforced on `enterprise_grade`).
  - Added `CONDENSED_POD_AGENT_IDS` live heartbeat loop in `services/pod-worker/pod_worker/main.py` so all **27 `shared_worker` agents** report genuine live `IDLE` heartbeats (`70/70` visible & live on `/agents`).
  - Upgraded `expanded_roles.py` post-build verification with concrete deterministic static analyzers (`AGENT-47`, `49`, `50` stub/size/empty-catch + dedup, `52` WCAG `alt`/keyboard/`outline`, `55` health probes/shutdown/logging/timeouts, `56` PII/secret log leaks) and enabled `use_llm` on `enterprise_grade` or `EXPANDED_ROLES_LLM_ENABLED=true` (`phases_build.py`).
  - Added **Expanded Roster & Requirement Validation** card (`RequirementReceiptsPane.tsx`) and active expanded-role pills (`MissionProgressPanel.tsx`).
  - Added 8 realistic sanitized Pod E legacy fixtures under `tests/fixtures/pod_e_legacy/` (`payroll.cob`, `solver.f90`, `billing.vb`, `ledger.pas`, `orders.rpgle`, `checksum.asm`, `controller.adb`, `nightly.jcl`).
  - Polished Mission Control UI: `.dockerignore` trailing-newline line count (`file-tree.ts`), mission detail loading stepper guard + `✓` on `COMPLETE` + `H1` spacing + word-boundary delivery summary trim + QC failure banner, `/missions/history` horizontal overflow/compact table at `1280×800`, `/performance` acronym casing (`QC`, `SOW`, `API`, etc.), `/settings` 4-tier preset count labels & T1–T4 prose, `/protocol-bus` filter spacing, and `launch-pad.tsx` non-wrapping mission IDs.
- **Post-Benchmark `mission-61de505c` & Astra Review Hardening (`84f604eb` + follow-up):**
  - Verbatim directory-level contract propagation (`/types/`, `/contracts/`, `/interfaces/`, `/models/`, `/schemas/`, `.d.ts`) prioritized first in `_earlier_slice_files_for_prompt()` (`phases_build.py`, `16k`/`56k` chars).
  - Offline Node sandbox `/deps/node_modules` linking + `tsconfig.json`-extending `__thefactory_tsconfig.json` including `__thefactory_external_deps.d.ts` (zero POSIX `${...}` substitution, verified `$0.00` live against `ws-mission-61de505c`: `0` `phaser` `TS2307` errors), emitting honest `external_deps_stubbed` and `verified_scope_detail="typecheck_with_external_stubs"` (`rqca_agent.py`).
  - Untruncated diagnostic error counting (`summarize_diagnostics()` + `execution_error_count()` computed on full stdout/stderr before preview slicing; exact `318` errors / `37,855` chars verified on `ws-mission-61de505c`), monotonic partial repair retention (`phases_runtime.py`), expanded surgical focus (`90k` / 4 files + referenced contracts), and `qc_diagnose` / `qc_repair` / `qc_escalation` phase tagging.
  - Eliminated root `generated.<lang>` leaks in multi-file slices and purged stale placeholders in `sync_generated_output_to_workspace()` (`phases_build.py`, `workspace.py`).
  - Direct parallel per-file execution for heavy `>=3`-file slices (`_should_direct_parallel_slice()`) and explicit wave-boundary TypeScript gate verdicts (`PASS` / `FAIL` / `BLOCKED` / `NOT_EXECUTED`) persisted in `metadata["slice_wave_gates"]` with `MISSION_WAVE_GATE_EVALUATED` audit/chain events (`sliced_execution.py`, `phases_build.py`).
  - Moved immutable mission dossiers into canonical camelCase `systemInstruction` (`_build_codegen_prompt_parts()` + `"role": "user"` + defensive `_extract_gemini_cached_tokens()` + `usageMetadata` diagnostic log).
- **Gap Analysis Remediation (`GAP-01`–`GAP-06` + `Extra-1`–`Extra-3`):**
  - `GAP-01` (`workspace.py`): Narrowed `_SYNTHETIC_GENERATED_RE` to non-extension fallback names (`generated.typescript`, etc., never `generated.go`/`.ts`/`.json`/`.py`/`.js`), added `_baseline_file_set()` protection so imported customer files are never deleted, and tracked synthetic placeholders in `metadata["synthetic_placeholder_files"]`.
  - `GAP-02` (`expanded_roles.py`): Hardened `AGENT-60-VALIDATOR` to exclude docs/README from code coverage, evaluate all criteria (no `[:20]` cap), return `NOT_EXECUTED` (`passed=False`) on 0 criteria, require `verified_scope_detail == "tests"` + non-stubbed execution + test-file coverage for testing criteria, and never certify stubbed builds.
  - `GAP-03` (`port_coordinator.py`): Unified PORT source detection with Pod E `detect_legacy_source_dialects()`, added Pod E legacy mappings (`AGENT-61..70`), and replaced substring prompt checks with word-boundary regex so `COBOL`, `Delphi`, `Fortran`, and `VB6` route accurately.
  - `GAP-04` & `Extra-1` (`rqca_agent.py`, `phases_build.py`): Added explicit `run_typescript_compile_check()` returning `PASS`/`FAIL`/`BLOCKED`/`NOT_EXECUTED` (Docker unavailable is never `PASS`), and aligned wave repair evaluation and commit dicts 1:1.
  - `GAP-05` (`equivalence_verifier.py`, `phases_delivery.py`): Failed behavioral equivalence never reports overall `passed=True` and automatically blocks `PORT`/`IMPORT_MODERNIZE` delivery.
  - `Extra-2` & `Extra-3` (`phases_runtime.py`, `llm_delegation/{config,providers}.py`, `routes/missions.py`): Persisted `runtime_qc_seen_signatures` across resumes and added `mark_mission_terminal()` + active task cancellation to abort post-terminal LLM calls.
  - `GAP-06` (`services/orchestrator/Dockerfile`, `dependency_provisioner.py`, `deploy/sandbox-images/browser/visual-qc`, `visual_qc.py`, `rqca_agent.py`): Installed `nodejs`/`npm` in `orchestrator`/`dependency-provisioner`, added zero-script `_unpack_npm_packages()`, updated vendored node package list, wired `nodePaths: ['/deps/node_modules', ...]` into `visual-qc`, and forwarded `provisioning_manifest` into browser smoke & visual QC.
  - UI surfacing (`RequirementReceiptsPane.tsx`, `detail/page.tsx`, `history/page.tsx`, `settings/page.tsx`): Surfaced `slice_wave_gates`, `external_deps_stubbed`, `repair_partial_progress`, behavioral failure/`DRY_RUN` warnings, eliminated the `18px` `/missions/history` table overflow at `1280×800`, and added the standalone-browser vault note on `/settings`.

## [2.3.0] - 2026-12-20

### Added
- **Unified Prompt Caching & Cache-Aware Accounting (`V014_llm_prompt_cache_telemetry.sql`):** Tracked `cached_input_tokens`, `cache_write_tokens`, and `uncached_cost_usd` across Gemini/OpenAI/Anthropic; added `_CACHE_MULTIPLIERS` & `estimate_cost_with_cache_breakdown()` (`llm_cost_ledger.py`), stable-prefix-first `_build_codegen_prompt` ordering, and **Prompt Cache Savings** KPI card (`CostPanel.tsx`).
- **12-Model 4-Tier Catalog, Tiered Presets & Pod Auditor Auto-Escalation:** Added Gemini 4 (`carbon`, `neon`, `helium`, `hydrogen`), OpenAI GPT-6 (`6.3-astra`, `6.2-sol`, `6.1-terra`, `6-luna`), and Anthropic Claude 5 (`fable-5-2`, `opus-5-5`, `sonnet-5-5`, `haiku-5-5`) plus `Gemini / OpenAI / Claude Tiered` + `Custom` presets and automatic economy→flagship audit escalation.

### Fixed
- **6 live `mission-ea92df3e` bundle defects:** Raised security audit inspection `4K → 64K` chars, fixed Vite/TS `Dockerfile` generation, skipped stray root `generated.<ext>` placeholders, added pinned `esbuild@0.25.0` TS bundling & WCAG `<3:1` contrast detection in `thefactory/sandbox-browser:1`, added surgical polish diff prompts & phase category tags, guarded empty-baseline recovery in PM Chat, and compacted Milvus dynamic payloads `< 48 KB`.

## [2.2.0] - 2026-12-19

### Added
- **Zero-Truncation, Deterministic Slice Gates & Live Telemetry (`85a9129b`):** Raised PM prompt cap `12k → 64k` / attachment `12k → 32k`, eliminated `200,000`-char silent truncation in `file_tree.py`, added `slice_quality_gate.py`, branching DAG / `auto_subdivide_oversized_slices(max_files_per_slice=4)`, parallel per-file recovery, `V013_llm_usage_telemetry.sql`, live `live_execution` progress/token ticker + `Refresh` button, `select_adaptive_thinking_level()`, `RESEARCH_MODE`, and `gemini-embedding-2` Knowledge Lake upgrade.

### Fixed
- Qdrant UUID v5 `_point_id()` fix + live backfill (`238/238`), Chat history sidebar clipping & pinned-footer layout, cached-QC/security-audit fail-closed hardening, per-agent vault overrides (`PATCH /api/vault`), and `api-gateway` `302` internal object-store redirects.

### Live Human-User Browser & Brownfield UI Validation + Remediation (2026-12-11)

#### Added
- **Live human-operator desktop & `/repo` validation evidence:** Verified multi-slice HTML5 **Dungeon Chomp** (`mission-7f75d04d-054a-4a55-a2da-7cf5cba6c534` → `COMPLETE`, `browser-smoke PASS` with 291 frames / 7 clicks / 793,311 draw calls after 1-attempt surgical repair, `$0.3121` vs `$0.2499` quote / `$0.9996` cap with `Keep going`) plus three live `/repo` ZIP brownfield flows: `c_buffer_lib` (`mission-fcaa17f0` → `COMPLETE`, `PRESERVED`, off-by-one `needed + 1 > sb->cap` fixed in `src/strbuf.c`), `flask_legacy_py` (`mission-46132fb2` → `VERIFIED` / `Blocked: Preservation`, 2 repair attempts rolled back safely), and `port_cli_py_to_go` (`mission-9eb751fd` → `COMPLETE`, Python → Go `10/10` behavioural equivalence `passed`).
- **`PORT` target-language selector in Mission Control `/repo` (`apps/mission-control/app/(shell)/repo/page.tsx`, `apps/mission-control/app/api/repo/review/route.ts`, `apps/mission-control/app/lib/api-client.ts`):** Added `#repo-target-language` selector across all 20 supported languages for `port` mode, forwarded `targetLanguage` / `target_language` through `reviewRepo`, and honored explicit `target_language` in `/api/repo/review`.

#### Fixed
- **Signed approval HMAC timestamp normalization (`apps/mission-control/app/lib/server/review-approvals.ts`):** Added `normalizeApprovedAt()` inside `computeApprovalHmacDigest` so JS ISO timestamps (`...Z`) match orchestrator/Postgres `+00:00` / microsecond serialization without signature mismatch.
- **Global keyboard shortcuts capturing form inputs (`apps/mission-control/app/components/keyboard-shortcuts.tsx`):** Added `isEditableTarget()` guard so shortcuts (`Ctrl+A`, `c`, `r`, etc.) do not fire inside `INPUT`, `TEXTAREA`, `SELECT`, or `contentEditable` elements.
- **Brownfield sliced codegen bundle assembly & `__pycache__` filtering (`services/orchestrator/orchestrator/mission_flow_v2/phases_build.py`, `services/orchestrator/orchestrator/workspace.py`, `apps/mission-control/app/api/repo/archive.ts`):** Populated `merged_fields["generated_code"]`, `files`, and `file_count` from `bound_ws.build_source_bundle_excerpt()` when `generated_output` omits files, and excluded `__pycache__` / `.pyc` / `.pyo` artifacts from both workspace excerpts and `.zip` ingestion.
- **Headless PM clarifying questions on backend/CLI filenames (`services/orchestrator/orchestrator/llm_delegation/text.py`):** Stripped source filenames (such as `app.py`) before checking UI tokens and skipped web UI questions on headless backend/CLI/library requests without explicit UI keywords.
- **`MIGRATION_NOTES.md` language & preservation resolution (`services/orchestrator/orchestrator/sliced_execution.py`):** Resolved `target_language` across `port_target_language`, `generated_output.language`, `requested_target_language`, `inferred_requested_target_language`, contract/feature fields, and `preservation` across `preservation_report`, `runtime_qc_report.preservation_gate`, and `runtime_qc_report.preservation`.
- **Multi-file non-Python `PORT` signature verification (`services/orchestrator/orchestrator/equivalence_verifier.py`):** Parsed multi-file `## FILE ` bundles via `parse_file_tree` in `_check_language_content_signature` and inspected non-`.py` source files (when present) for non-Python target languages instead of matching leftover Python files in the bundle.
- **Mission Output & Slice UI polish (`apps/mission-control/app/lib/mission-status.ts`, `OutputHeader.tsx`, `lib/slice-delivery.ts`, `DeliveryPanel.tsx`, `MissionProgressPanel.tsx`, `missions/detail/page.tsx`, `app/globals.css`):** Improved `missionTitle()` fallbacks, wired `OutputHeader` `Accept Code` disabled state to `isCompletionBlocked(mission)`, marked single-shot `COMPLETE` planned slices as `DELIVERED`, distinguished `delivered` vs `committed` slice counts, and allowed `.phase-step` pill text wrapping on narrow cards.
- **Live brownfield benchmark script schema & polling alignment (`scripts/run_brownfield_benchmark.py`):** Sent `prompt`, `mission_type`, `source_code`, compact `<4096B` `metadata`, and `Idempotency-Key`, polled `state` (recognizing `VERIFIED` + `MISSION_COMPLETION_BLOCKED`), read `runtime_qc_report` from `chain-trace`, and fell back to `resolve_internal_service_api_key()`.
- **Full-page Mission Control QC remediation pass (`services/orchestrator/orchestrator/routes/missions.py`, `services/orchestrator/orchestrator/workspace_api.py`, `services/api-gateway/api_gateway/routers/missions.py`, `apps/mission-control/app/`):** Added whitelisted `PATCH /missions/{mission_id}` / `PATCH /v1/missions/{mission_id}` for inline mission rename (with `operator_name` precedence and cancel `onMouseDown` fix), filtered `__pycache__`/`.pyc`/`.pyo` out of `workspace/tree` and `useArtifactData.ts`, added `extractStatusLabel()` in `status.tsx` to strip boolean JSX children from `StatusBadge` and fixed `.mission-item` overflow wrapping on `/missions`, demoted `OperatorUnlockForm` heading to `<h2>` on `/settings`, fixed swapped table `aria-label`s on `/projects`, added `Blocked: <gate>` + `Download .patch` + `Download SBOM` + `← Back` nowrap in `OutputHeader.tsx`, added `Orchestrator / Unassigned` fallback in `CostPanel.tsx`, and rendered `ShellFooter` on `/_not-found`.
- **Live mutation, multimodal chat & brownfield benchmark sweep fixes (`shared_runtime/pii_guard.py`, `shared_runtime/mission_types.py`, `scripts/run_brownfield_benchmark.py`, `deploy/docker-compose.yaml`, `services/orchestrator/orchestrator/system_maintenance.py`, `services/orchestrator/orchestrator/llm_delegation/text.py`, `apps/mission-control/`):** Exempted multimodal `data:(image|application|text|audio|video)/...;base64,...` URIs from raw-key/network false-positive redaction in `pii_guard.py`, tightened `_SECRET_LIKE_PATTERN` in `llm_delegation/text.py` with a leading `(?<![A-Za-z0-9_-])` lookbehind so hyphenated identifiers such as `task-input-row` are not redacted, added `BUG_FIX`/`BUGFIX`/`FEATURE_ADD`/`MODERNIZATION` aliases to `MISSION_TYPE_ALIASES`, tightened `DRY_RUN` / `dry_run_reason` rejection in `run_brownfield_benchmark.py` (with `420s` default poll timeout and language fields preserved on errors), forwarded `ORCHESTRATOR_ADMIN_API_KEY` into `mission-control` / `EMBEDDED_SERVER_SECRETS` and `/api/gateway/v1/maintenance/*` plus added a writable temp fallback (`_resolve_writable_root`) in `system_maintenance.py` so `Export diagnostic bundle` returns `HTTP 200` even under read-only `/data`, and stopped `.contract-edit-field--grow` overlap in the `Edit Feature Contract` modal.

### Tier 2/3 Specialist Validation & 20/20 All-Language Equivalence (2026-12-10)

#### Added
- **Pinned Zig 0.13.0 & Mathics3 sandbox images (`deploy/sandbox-images/zig/`, `deploy/sandbox-images/mathematica/`, `deploy/docker-compose.yaml`, `Makefile`, `apps/mission-control/electron/factory-stack.ts`, `.github/workflows/ci.yml`, `.github/workflows/release.yml`, `scripts/verify_sandbox_images.py`):** Replaced floating `euantorano/zig:master` (whose stdlib drifted) with SHA-256-pinned `thefactory/sandbox-zig:1` (Zig `0.13.0`), and wrapped `mathicsorg/mathics:latest` in `thefactory/sandbox-mathematica:1` with `chmod a+rX /home/ubuntu` so `mathics` imports cleanly under the hardened `--user=65534:65534` sandbox. Added Zig `0.13.0` and Mathics3 (`ReadList["/dev/stdin", String]`) codegen rules in `services/orchestrator/orchestrator/llm_delegation/prompts.py`.
- **Live Tier 2/3 specialist validation evidence (`docs/evidence/tier23_specialist_validation_20261210.json`, `tier23_specialist_rerun_20261210.json`, `tier23_specialist_rerun2_20261210.json`, `tier23_specialist_rerun3_20261210.json`):** Validated all 9 remaining languages (`r` `12/12`, `julia` `8/8`, `matlab` `7/7`, `cpp` `7/7`, `zig` `8/8`, `mathematica` `11/11`, `ocaml` `8/8`, `c` `7/7`, `haskell` `12/12`), completing **20/20** live specialist languages (`COMPLETE` + `contract_oracle` behavioural equivalence `passed`) and clearing all historical completion-blocked missions (`0` open `missions-completion-blocked` alerts).

#### Fixed
- **Native build-file & PascalCase test filtering + Tier 2/3 entrypoint scoring (`services/orchestrator/orchestrator/file_tree.py`, `llm_delegation/normalizers.py`, `mission_flow_v2/phases_build.py`):** Added `Makefile`, `CMakeLists.txt`, `meson.build`, `build.zig`, `build.zig.zon`, `dune`, `dune-project`, `package.yaml`, `stack.yaml`, `cabal.project`, `.cabal`, `.mk`, `.cmake`, and PascalCase `Test*` / `test/` bundle-item checks (`resolve_primary_filename`) plus C/C++, Haskell, OCaml, and `.wls` entrypoint scoring.
- **Multi-file C/C++/Haskell/OCaml runtime execution (`services/orchestrator/orchestrator/rqca_agent.py`):** Compiled and linked non-test sibling `.c` / `.cpp` files (`-I/workspace`), added `ghc -v0 -i/workspace` so Haskell compiler progress banners do not pollute CLI stdout, and compiled staged non-test `.ml`/`.mli` OCaml modules via `ocamlc -I /tmp/oc`.
- **C/C++ stdlib & self-declared local package filtering (`services/orchestrator/orchestrator/rqca_classification.py`, `equivalence_execution.py`):** Added `libc`, `stdc`, etc. to `_STDLIB_PREFIXES["c"]`/`"cpp"` and filtered local bundle package names declared in `.cabal`, `package.yaml`, `Cargo.toml`, `pyproject.toml`, and `package.json` (`strip_local_bundle_dependencies`).
- **Cross-file `_SECRET_PATTERNS` false positive (`services/orchestrator/orchestrator/security_compliance.py`):** Restricted secret pattern matches to single lines (`[^\r\n]`) and matching quotes so strings like `"Invalid integer token: " ++ token` never match across multi-file bundles.

### Tier 1 Specialist Equivalence Runners & Prompts (2026-12-09 — 11/11 Complete & Equivalence Passed)

#### Added
- **Live Tier 1 equivalence re-verification (`docs/evidence/tier1_specialist_rerun3_20261209.json`, `tier1_specialist_rerun4_20261209.json`, `tier1_specialist_rerun5_20261209.json`, `tier1_specialist_rerun6_20261209.json`):** Closed the final Scala, Kotlin, and TypeScript equivalence edge cases, bringing all 11 Tier 1 specialist languages (`python`, `javascript`, `typescript`, `ruby`, `php`, `rust`, `go`, `java`, `csharp`, `kotlin`, `scala`) to `COMPLETE` and `behavioural_status: passed` (`9/11` also passing Runtime QC unit tests; `rust` and `go` passing compiled build + contract-oracle equivalence).

#### Fixed
- **Scala 3 entrypoint detection, Kotlin test-dep filtering & TypeScript sibling staging (`services/orchestrator/orchestrator/equivalence_execution.py`):** Added `_resolve_scala_main_class` to resolve `package` + `object` / `@main def` names instead of assuming filename stem == main class (`scala` `7/7`), filtered `_unmet_dependencies` via `_split_test_dependencies` in `run_contract_equivalence` so test-only frameworks (`kotlin-test`) do not skip program equivalence, and staged safe relative sibling subdirectories with path-containment validation (`is_relative_to`).
- **Bare Kotlin/Scala stdlib names (`services/orchestrator/orchestrator/rqca_classification.py`):** Treated bare hyphenated `kotlin-stdlib*`, `scala-library*`, and `scala3-library*` alongside Maven coordinates as offline stdlib (`kotlin` `7/7`).
- **Entrypoint scoring over helper modules (`services/orchestrator/orchestrator/file_tree.py`, `mission_flow_v2/phases_build.py`):** Added `_entrypoint_score` in `primary_source_filename` so multi-file bundles pick executable CLI entrypoints (`sum_integers.ts`) over helper library modules (`sum.ts`).
- **TypeScript ESM & Deno/Vitest alignment (`services/orchestrator/orchestrator/rqca_agent.py`, `llm_delegation/prompts.py`, `llm_delegation/generators_artifacts.py`):** Added `--sloppy-imports` to TypeScript's Deno equivalence command, instructed TypeScript codegen to emit standard ESM with default imports and `process.exit(...)` (avoiding `TypeError: Cannot assign to property 'exitCode' of [object Module]`), and instructed Vitest generation never to `vi.spyOn` `node:fs` or call synchronous `fs.readFileSync(0)` without explicit input/reader injection (`typescript` `11/11`).

### Tier 1 Specialist Validation & Language Fixes (2026-12-09)

#### Added
- **Live Tier 1 specialist validation evidence (`docs/evidence/tier1_specialist_validation_20261209.json`, `tier1_specialist_rerun_20261209.json`, `tier1_specialist_rerun2_20261209.json`, `scripts/language_coverage_batch.py`):** Ran live `sum_integers` CLI + unit test missions across all 11 Tier 1 specialist languages (`python`, `javascript`, `typescript`, `ruby`, `php`, `rust`, `go`, `java`, `csharp`, `kotlin`, `scala`), adding `--languages`, structured block/failure reporting, `limit=200`, and `MISSION_COMPLETION_BLOCKED` settling to `language_coverage_batch.py`. Verified **11/11 `COMPLETE`** after two rounds of fixes and rebuilt/reinstalled desktop + container verification.
- **Refreshed Mission Control README screenshots (`docs/screenshots/01-home.png`–`16-mission-detail.png`):** Re-captured all 16 operator console views against the live desktop-managed stack showing delivered `sum_integers` missions, `ShellFooter`, and updated status badges.

#### Fixed
- **Primary source filename selection across single-shot and sliced codegen (`services/orchestrator/orchestrator/file_tree.py`, `llm_delegation/normalizers.py`, `mission_flow_v2/phases_build.py`):** Added `is_test_or_config_path` and `primary_source_filename` so multi-file bundles and multi-slice builds (where later slices write tests/configs) preserve the primary deliverable entrypoint rather than overwriting `filename` with a test or manifest path (fixed TypeScript, PHP, Ruby, and C# execution targets).
- **Security scan false positive (`services/orchestrator/orchestrator/security_compliance.py`):** Tightened `_SECRET_PATTERNS` so long numeric literals (e.g. `let huge_token = "99999999999999999999999999999";` in Rust) do not trigger `secret_pattern_scan` delivery blocks.
- **Kotlin & Scala Maven stdlib recognition (`services/orchestrator/orchestrator/rqca_classification.py`):** Recognized `org.jetbrains.kotlin:kotlin-stdlib*` and `org.scala-lang:scala{,3}-library*` as offline stdlib dependencies so Kotlin unit tests execute inside `thefactory/sandbox-test-kotlin:1`.
- **Test prompt & Go sandbox alignment (`services/orchestrator/orchestrator/llm_delegation/generators_artifacts.py`, `rqca_agent.py`):** Added Vitest ESM/`process.exit` guidance, Go/Ruby framework hints, no build-metadata disk assertions, and removed `go test` from `_DEFAULT_TEST_COMMAND_TEMPLATES` (exceeds hardened 64MB `/tmp` tmpfs without a pre-warmed `GOCACHE`) so Go validates via `go build` + contract-oracle equivalence (`12/12` passed).
- **Docker build fix (`apps/mission-control/Dockerfile`):** Removed the obsolete `COPY patches ./patches` step after `@lhci/cli` upgrade deleted `apps/mission-control/patches/`.

### Missions Live Progress, Shell Footer, RQCA Repair & Desktop Hardening (2026-12-09)

#### Added
- **Missions live "still working" indicator (`apps/mission-control/app/lib/mission-progress.ts`, `MissionProgressPanel.tsx`, `missions/page.tsx`, `missions/history/page.tsx`):** Added intra-phase estimated progress capped below the next milestone, pulsing live indicators, total elapsed time, time in phase, slow-phase warnings, and compact live elapsed badges on in-progress rows in Recent Missions and Mission History (static when terminal or completion-blocked).
- **App-wide shell footer (`apps/mission-control/app/components/shell-footer.tsx`, `app/(shell)/layout.tsx`):** Added a viewport-pinned footer displaying Mission Control version, runtime connection status, and quick links to Settings, Mission History, and Audit & Compliance.

#### Fixed
- **RQCA surgical repair no longer degrades partial browser repairs to `DRY_RUN` (`services/orchestrator/orchestrator/mission_flow_v2/phases_runtime.py`):** Partial repair replies (e.g., returning only `index.html`) now preserve `original_generated_output`'s primary `filename`, `dependencies`, `usage_example`, and `provisioning_manifest` and recompute `code_length_chars` before re-running runtime QC.
- **`GENERATED_OUTPUT_CREATED` length reporting (`services/orchestrator/orchestrator/mission_flow_v2/phases_build.py`):** Falls back to `len(generated_code or code)` when `code_length_chars` is unset.
- **NSIS uninstaller `route-cache` cleanup (`apps/mission-control/build/installer.nsh`):** Removes `resources\app.asar.unpacked\.next\standalone\.next\server\route-cache` on uninstall.

#### Security
- **Mission Control npm dependency remediation (`apps/mission-control/package.json`, `package-lock.json`):** Updated `overrides` for `cross-spawn` (`^7.1.2`), `minimatch` (`^11.0.8`), `tar` (`^8.0.0`), `ws` (`^8.23.2`), `@electron/asar` (`^4.3.4`), and `glob` (`^14.0.9`), upgraded `@lhci/cli` to `^0.17.0` (removing the obsolete `@lhci+utils+0.15.1.patch`), and brought `npm audit` and open Dependabot alerts to `0`.
- **Per-launch desktop auth secret (`apps/mission-control/electron/main.ts`, `electron/factory-stack.ts`, `app/lib/server/operator-session.ts`, `proxy.ts`):** Replaced the embedded server's blanket `OPERATOR_SESSION_BYPASS` with a per-launch random `MISSION_CONTROL_DESKTOP_TOKEN` attached by Electron's `webRequest` hook as `X-Desktop-Auth`, keeping the DNS-rebinding and CSRF origin guard in `proxy.ts` active.

### Runtime QC Foundations: Workspaces, Browser Smoke Gate, Spend Policy (2026-11-30)

#### Changed
- **Sliced builds always run in a mission workspace.** `workspace.ensure_mission_workspace` creates an empty git workspace for a greenfield mission; every slice commits into it (real `commit_sha` / `diff_stat`), and the delivered bundle is every slice's files. Later slices are still handed the earlier slices' files, since plain browser scripts have no imports for the context pack to follow.
- **Browser apps are gated by a deterministic smoke check, not model-written tests.** The node sandbox image ships `/opt/factory/browser-smoke`: it loads the bundle's page in jsdom with its local scripts inlined in document order, drives ~4 s of frames with clicks and keys, and fails on any uncaught error (with `file:line` stack traces), a missing local script, or a canvas never drawn on. For a JS/TS bundle with a page, a smoke failure fails runtime QC; when it passes, the generated tests still run but are recorded as `advisory_tests` and do not decide the verdict.
- **Cross-file consistency check** (`cross_file_check.py`) runs before anything executes on a browser bundle: missing `<script src>` files, calls whose name differs only in case from a definition (`gainXP` vs `gainXp`), and element ids looked up but defined nowhere. A finding fails runtime QC with the file and line, which goes to repair.
- **Failing generated tests are triaged before repair.** `triage_test_failure` asks whether the tests or the artifact are at fault; when the tests are, the Tester gets one corrected attempt with the failure as feedback and QC reruns, instead of repairing correct code against wrong tests.
- **Spend cap is 4x the likely quote**, and the quote scales with the number of deliverable files (calibrated on Dungeon Chomp: 7 files, $0.29-$0.44 actual, was quoted $0.056). The SOW has a choice **"If spend passes the cap: Stop and ask me / Keep going"** (`feature_contract.on_spend_cap`); "keep going" records `over_cap_continue` and does not stop the mission.
- **An exhausted provider account is named, not retried.** A 429 whose body says the account is out of money (a spend cap, `insufficient_quota`, no credit) is not retried, opens that provider's circuit for 15 minutes at once, and a mission whose codegen then fails says so in its failure reason and hint. Ordinary rate-limit 429s are unchanged.

### Sandbox DOM for Browser-Code Tests (2026-11-30)

#### Fixed
- The JavaScript/TypeScript sandbox image (`thefactory/sandbox-test-node:1`) now vendors **jsdom 29.1.1** (the newest release supporting the image's Node 20) from the committed lockfile; new transitive packages were resolved with `npm install --package-lock-only --before=2026-11-15` so none is under two weeks old.
- `run-tests` runs a test in vitest's `jsdom` environment when it touches `document`, `window`, `localStorage`, `sessionStorage`, `HTMLElement` or `requestAnimationFrame`; other tests stay in `node`. A per-file `@vitest-environment` docblock still wins.
- The Tester is told the DOM is real and not to hand-write `document`/`window` stubs (only `getContext` for canvas, which jsdom lacks). Dungeon Chomp's 8 tests had all failed inside an incomplete stub (`card.style.setProperty is not a function`).
- **Sliced greenfield missions keep every slice's files.** Without a bound workspace, `generated_output` was the last slice's reply only, so Dungeon Chomp delivered `js/game.js` + `README.md` and lost `index.html`, `styles.css` and three scripts. All slice files are now merged into `generated_code` / `files`.
- Runtime QC picks the bundle's primary file by codegen's flattened filename too (`js/game.js` → `js_game.js`), so a multi-file bundle no longer promotes its first file to the artifact under test.
- The Tester sees the whole bundle (up to 40,000 chars per file, 120,000 total; was the first 8,000 chars) under the names the sandbox stages, is told to load those real files, and its test code is kept up to 48,000 chars (was 10,000, which cut Dungeon Chomp's tests mid-statement so vite could not parse them). Over-long test code is flagged `test_code_truncated`.
- Later slices of a greenfield mission are shown the files earlier slices wrote (bounded: 20,000 chars per file, 90,000 total). Without them slice 3 guessed slice 2's interface (`game.js` called `hero.gainXP()`, `entities.js` defined `gainXp()`).
- Runtime QC also stages bundle files that live in a subdirectory at their real relative path (`js/config.js`), alongside the existing flat copies; only plain relative segments are accepted.
- The Tester is told jsdom has already fired `DOMContentLoaded`/`load`, and to re-dispatch them (`bubbles: true`) after evaluating page scripts — the game's `window` listener never ran, so every game-object test saw `undefined`.
- Runtime QC self-repair of a multi-file artifact asks for only the files it changes (they are merged file by file) and sees up to 120,000 chars of the bundle (was 32,000). A whole-tree repair reply hit the 32,768-token cap and the repair produced nothing.

### Code Generation Timeouts (2026-11-25)

#### Fixed
- Specialist codegen uses `LLM_CODEGEN_TIMEOUT_SECONDS` (default 600 s) instead of the 180 s provider timeout; read timeouts are not retried and LLM network errors are logged with their exception type.
- Gemini codegen requests `maxOutputTokens` (`LLM_CODEGEN_MAX_OUTPUT_TOKENS`, 65536) with `LLM_CODEGEN_THINKING_LEVEL` (`medium`); a 4-file slice had stopped at `MAX_TOKENS` mid-JSON. Multi-file slices that come back empty are retried one file per reply.
- The codegen prompt honours the active slice (it asked every slice for the whole SOW tree, twice) and requests each file once; truncated codegen replies (`CONTINUATION`/`MAX_TOKENS`, the model caps one reply at 32,768 tokens) are continued and joined; truncation no longer opens the provider circuit breaker.
- A slice whose codegen returns no files stops with `NO_OUTPUT` instead of being recorded as verified.
- Empty codegen fails the mission immediately with `MISSION_FAILED` and `failure_reason`, instead of running audits on nothing and parking it behind a completion block.
- The specialist planner receives the feature and mission contracts (it previously saw only the prompt).
- Home shows the reason a mission failed.
- The Tester is told which test framework the sandbox runner executes (Vitest for JavaScript/TypeScript, pytest, JUnit 5, xUnit, ...); it had written Jest tests that all failed under the Vitest runner. The fallback JS test framework is `vitest`.

### Mission Control Review Fixes & PM Chat Timeout (2026-11-23)

#### Fixed
- PM chat no longer falls back on slow SOWs: browser/Next/gateway timeouts raised above Gemini's 180 s, no silent Builder substitution, unparseable Gemini replies are logged.
- Spend-cap completion blocks are recorded as `gate: spend_cap`, not as runtime-QC failures.
- `main.py` re-exports `heartbeat_service`'s heartbeat functions instead of running stale copies; synthesized agents ignore completion-blocked and Knowledge Lake missions.
- Operations summary/alerts exclude internal Knowledge Lake missions; the blocked alert lists its missions and a real first-seen time.
- Database diagnostics use exact row counts below 200k rows.
- Desktop: mission output lives in `%APPDATA%`, and the embedded server keeps a stable port across launches.
- Mission Control: blocked missions shown as Blocked with the reason; readable mission titles and search; fixed History filters; 1024 px layout; real Performance metrics; live Settings values; Prune confirmation; Builder and LogicNodes removed from the sidebar.

#### Added
- Chat shows a live PM progress indicator (elapsed timer, typical stage, estimated progress bar, slow-draft notice) so a 30–60 s Statement of Work no longer looks like a hang.
- `orchestrator/mission_attention.py`, `app/lib/mission-status.ts`, `app/lib/mission-performance.ts`, `app/lib/pm-progress.ts`.
- `blocked_mission_ids` and `knowledge_embedding_provider` in `/v1/operations/summary`; `mission_ids` on the blocked alert; `mission_backlog.blocked` in the agents snapshot (all additive).

### Full App Review Remediation & Mission Control Localhost Guard (2026-11-23)

#### Security
- **Mission Control DNS-rebinding / CSRF guard (`apps/mission-control/proxy.ts`, `app/lib/server/request-origin-guard.ts`)**: While `OPERATOR_SESSION_BYPASS=true`, requests whose `Host` is not loopback are refused with `421` (`MISSION_CONTROL_ALLOWED_HOSTS` adds names); requests marked `cross-site`/`same-site` by Fetch Metadata, or unsafe methods with a foreign `Origin`, are refused with `403`. Previously any web page could read mission data via DNS rebinding and POST to `/api/vault` on the desktop embedded server and `127.0.0.1:3100`.
- **`research.fetch` pinned to the validated IP for HTTPS too (`orchestrator/agent_tools.py`)**: custom httpcore network backend dials the validated address while keeping SNI/certificate checks on the hostname; DNS failure fails closed; all non-global ranges rejected.

#### Added
- `MISSION_CONTROL_ALLOWED_HOSTS` (`.env.example`, `deploy/docker-compose.yaml`).
- `apps/mission-control/app/lib/language-maturity.generated.json`, written and `--check`ed by `scripts/generate_language_maturity.py`.

#### Fixed
- Blank `MISSION_CONTROL_ADMIN_KEY` / `MISSION_CONTROL_SESSION_SECRET` now fall back to `VAULT_ADMIN_KEY` (`??` -> `||`).
- Language maturity badge reads the generated matrix: unknown languages show no badge and regex-backed languages are no longer labelled AST.
- Sliced codegen receives AIM and Knowledge Lake context and names header-less output by language instead of `inline_source.txt`.
- `test_sow_document_unit.py` follows the `_prepare_specialist_plan` split (red `main` CI).
- Restored comments/docstrings lost in the 2026-11-16 module extractions; clarified `storage_core.py` / `llm_delegation/config.py` log messages and closed the unscheduled cost-ledger coroutine.

### Architecture Modularization, Observability & Dev-Tooling Hardening (2026-11-16)

#### Added
- **PM Studio Language Maturity Badge & Agent Harness Panel (`apps/mission-control/`)**: Added `languageMaturityTier` aligned with `docs/LANGUAGE_MATURITY.md` (Tier 1/2/3 badges in `ChatSowSection.tsx`) and `AgentHarnessPanel` in `/missions/detail` surfacing multi-turn tool runs, modified files, PM escalations, and `ask.user` questions.
- **Windows Desktop CI Job (`.github/workflows/ci.yml`)**: Added `windows-desktop` job on `windows-latest` running Mission Control lint/tests, `npm run electron:build`, and Windows workspace/vault pytest checks.

#### Changed
- **Backend & UI Modularization**: Extracted [`api_gateway/schemas.py`](services/api-gateway/api_gateway/schemas.py), [`api_gateway/security_scans.py`](services/api-gateway/api_gateway/security_scans.py), and [`api_gateway/stream_helpers.py`](services/api-gateway/api_gateway/stream_helpers.py) from `api_gateway/main.py`; extracted [`rqca_classification.py`](services/orchestrator/orchestrator/rqca_classification.py) from `rqca_agent.py`; extracted [`routes/internal_helpers.py`](services/orchestrator/orchestrator/routes/internal_helpers.py) and [`routes/internal_logicnodes.py`](services/orchestrator/orchestrator/routes/internal_logicnodes.py) from `routes/internal.py`; extracted [`pod_worker/logicnode_helpers.py`](services/pod-worker/pod_worker/logicnode_helpers.py) from `pod_worker/main.py`; decomposed `_prepare_specialist_plan` in `phases_build.py`; extracted [`model-options.ts`](apps/mission-control/app/(shell)/settings/model-options.ts) from `settings/page.tsx`; and moved `groupChatSessions` into [`chat-helpers.ts`](apps/mission-control/app/(shell)/chat/chat-helpers.ts).
- **Documentation, CI & Installer (`AGENTS.md`, `conftest.py`, `requirements-dev.txt`, `scripts/check_env.py`, `.github/workflows/ci.yml`, `installer.nsh`)**: Reconciled `AGENTS.md` §5/§6 (`GATEWAY_ADMIN_BYPASS=false` default and `UPG-22` envelope priority resolution), disabled background OpenTelemetry OTLP export during unit tests in `conftest.py`, enabled `pytest -n auto` (`pytest-xdist==3.8.0`) in CI, added `--check-deps` to `scripts/check_env.py`, and cleaned up orphaned all-users uninstall registry keys in `installer.nsh`.

#### Fixed
- **SSRF, XML, Rate-Limit, Logging & Compose Hardening**: Pinned resolved public IPs for HTTP `research.fetch` in `agent_tools.py` with unified `_is_non_public_ip` checks; switched JUnit XML parsing in `baseline_verification.py` to `defusedxml.ElementTree`; made `_check_rate_limit` atomic via Redis pipelines (`INCR` + `EXPIRE NX`); replaced silent `except Exception: pass` blocks in `storage_core.py`, `agent_harness.py`, `heartbeat_service.py`, `llm_delegation/config.py`, and `api_gateway/main.py` with structured `debug` logging; and routed `promtail` through `monitoring-docker-proxy` (`tecnativa/docker-socket-proxy:0.1.1`) in `deploy/docker-compose.monitoring.yaml`.

### Full-Stack Code Review, Security Hardening & Bug Remediation (2026-11-16)

#### Fixed
- **API Gateway Auth, SSRF & Header Hygiene (`services/api-gateway/api_gateway/main.py`, `routers/missions.py`, `routers/operations.py`)**: Enforced `enforce_oidc_regardless_of_operator_flag=True` on `/v1/stream/state`, switched `POST /v1/sows`, `POST /v1/pm/feature-contract`, and `POST /v1/operations/alerts/{alert_id}/state` to `_require_mutation_access`, added `_validate_path_identifier` across gateway path parameters, moved Gemini key transmission in `_gemini_builder_preview` from `?key=` query params to `x-goog-api-key` headers, preserved upstream `4xx` status codes in internal proxies, cleaned up `vault_key(mission_id)` on failed non-idempotent creates, prevented idempotency replays from clobbering existing vaults, shortened `processing` idempotency TTL, and wired internal mTLS verification consistently in `update_mission_state`.
- **Shared Runtime, Pod Worker & Protocol Bus Reliability (`shared_runtime/atomic_io.py`, `pod_worker/{main,refined_ir,toolchains}.py`, `protocol_bus/mcp_server.py`)**: Added cross-process advisory `file_lock` (`msvcrt.locking` on Windows, `fcntl.flock` on POSIX) around `update_catalog_index` plus subprocess timeout on git lookup; enforced `_safe_temp_filename` containment and `TOOLCHAIN_TIMEOUT_SECONDS` in `toolchains.py`; added `xautoclaim` pending-entry recovery (`_reclaim_pending_entries`) and production service-key guards in `pod-worker`; and added `_require_mcp_api_key` (`401`/`403`) on `/send`, `/dlq`, and `/lane-stats`, bounded `REPLAY_TTL_SECONDS`, and pipelined multi-recipient Redis stream writes in `protocol-bus-mcp`.
- **Orchestrator Sandbox, Async Bugs & Windows Workspace Cleanup (`orchestrator/{sandbox_exec,rqca_agent,sliced_execution,workspace,workspace_indexer,context_pack,runtime,main}.py`, `routes/{missions,operations}.py`, `mission_flow_v2/phases_{build,runtime}.py`)**: Enforced `validate_docker_bin` across sandbox helpers, routed RQCA multi-container compose execution through `run_compose_in_sandbox` (blocking remote bypass when `SANDBOX_EXECUTOR_URL` is configured), and hardened `_build_rqca_compose_yml` (`user: "65534:65534"`, `pids_limit: 64`, `memswap_limit`, bounded `tmpfs`, `internal: true` network). Fixed `asyncio.to_thread` misuse on async `evaluate_preservation_gate`, normalized `parse_file_bundle` list results in sliced/build flows, preserved `"content"` in repaired output bundles, made `create_mission` fail closed (`503`) if vault storage is unavailable, offloaded synchronous Jaeger probes and workspace lookup from async loops, batched Knowledge Lake mirroring, logged unhandled lifecycle task exceptions safely, and added `_rmtree_force` + incomplete `.git` guards in `workspace.py`.
- **Mission Control Security, Workspace Header Sync & Electron Hardening (`apps/mission-control/`)**: Fixed orchestrator auth header mismatch (`x-internal-api-key` -> `x-api-key`) in `api/repo/import` and `api/repo/review`; guarded proxy SSRF/traversal/JSON errors in `api/gateway/[...path]`; hardened `branchLooksValid` in `api/repo/shared.ts` and size-guarded inline base64 archive sync; added [request-validation.ts](apps/mission-control/app/lib/server/request-validation.ts) across API routes; moved Gemini preflight key to `x-goog-api-key` with secret redaction and restricted `VAULT_DATA_FILE` permissions (`0o600` / `0o700` dir) in `vault.ts`; replaced `cmd.exe /c code` shell interpolation with direct `Code.exe` binary resolution (`shell: false`) in `api/local/open-vscode`; restricted `SHELL_OPEN_ARTIFACT_DIR` IPC containment in `electron/main.ts`; added Chromium CSP & security headers (`layout.tsx`, `next.config.mjs`); lazy-loaded `CommandPalette`; sanitized error boundaries; bounded chat attachment sizes & compacted `localStorage` sessions; removed unsafe `as unknown as Record<string, unknown>` casts; and upgraded `next` from `16.4.3` to `16.4.6` (`GHSA-mfr8-8qww-v76h`, `npm audit --audit-level=moderate`: `0 vulnerabilities`).
- **Docker Images & Windows Installer Refresh**: Rebuilt updated service Docker images (`orchestrator`, `api-gateway`, `pod-worker`, `protocol-bus-mcp`, `mission-control` tagged `:v0.1.0` and `:latest`) and rebuilt/reinstalled `theFactory-MissionControl-Setup-0.1.0.exe` per-user while preserving `%APPDATA%\theFactory Mission Control\backend.env` and factory volumes.

### Engineering & Security Review Remediation (`F1`–`F11`, 2026-11-13)

#### Fixed
- **Orchestrator Export Authentication & SBOM Signing (`services/orchestrator/orchestrator/routes/missions.py`, `deploy_exporter.py`, `requirements.txt`, `shared_runtime/crypto_signing.py`)**: Protected `/missions/{mission_id}/export/patch` and `/missions/{mission_id}/export/sbom` with `INTERNAL_AUTH_DEP` and handled Pydantic `MissionRecord` access (`F1`). Replaced the hardcoded HMAC secret fallback in `generate_cyclonedx_sbom` with ECDSA P-256 keystore signing (`crypto_signing.sign_payload` / `ECDSA-P256-SHA256`) backed by `cryptography==50.0.2`, failing closed when unavailable (`F2`), and added a writable tempdir fallback in `_keystore_path()` (`<tempdir>/thefactory-secrets/artifact-signing-key.pem`) when `/app/secrets` is read-only inside hardened containers or on Windows (`6fe77d2`). Verified live with `mission-5b6e6a8e-7de9-4bc5-874e-cc72bf4720d2` (`VERIFIED`, `ECDSA-P256-SHA256` SBOM signature, and HTTP `401` on direct unauthenticated `:8101` export requests).
- **Sandbox Timeout Cleanup & Image-Tag Cache Wording (`sandbox_exec.py`, `sandbox_runner.py`)**: Named spawned containers `--name=sbx-<id>` and executed `docker kill` + `rm -f` on timeout (`F3`). Documented `/internal/sandbox/warm-pool` and `warm_pool_hit` accurately as an in-process local image-tag cache (`mode="image_tag_cache"`) rather than persistent warm containers (`F7`).
- **Anthropic Codegen Budget & Gateway RBAC Hardening (`providers.py`, `generators.py`, `api_gateway/main.py`, `api_gateway/routers/missions.py`)**: Promoted `ANTHROPIC_MODEL` default to `claude-opus-5-5` (preserving `claude-ops-5.5` and `claude-opus.5.5` compatibility aliases) and passed `max_tokens=16384` for `generate_code_from_contract` (`F4`). Enforced `mutate` role on `POST /v1/missions` and `POST /v1/builder/preview`, `admin` role on `POST /v1/maintenance/diagnostics` and `/v1/maintenance/backup`, and rejected `OIDC_ENFORCE_OPERATOR_ROUTES=false` in production `hybrid`/`oidc` modes (`F5`). Fixed `/v1/missions/{id}/knowledge-graph` list response typing and decoupled extended data-plane integration assertions (`F11`).
- **Heartbeat Honesty, Self-Repair Guard & Workspace Hygiene (`heartbeat_service.py`, `routes/operations.py`, `agents/page.tsx`, `rqca_repair.py`, `phases_runtime.py`, `sow_store.py`, `phases_build.py`)**: Marked `synthesized_heartbeat` agents with `live_health_probe=False`, `latency_ms=None`, `rss_bytes=None`, and UI label `"Synthesized"` (`F6`). Prevented `merge_repaired_files` from overwriting existing test files and rolled back `generated_output`/`execution` when self-repair ends non-`PASS` (`F8`). Fixed UTF-8 mojibake and subjective self-scores in active documentation (`F9`), moved `test-keys/keys.txt` to `%APPDATA%`, cleaned backup test sidecars, and guarded `_sow_root` / `_write_artifact_to_disk` against mock settings (`F10`).

### Next-Generation Model Fleet Upgrade, Desktop App Auto-Refresh & OpenTelemetry Security Hardening (2026-11-13)

#### Changed
- **Default 41-Agent Model Fleet Upgrade (`gemini-4-argon`, `gpt-6.1-terrea`, `claude-opus-5-5`)**: Promoted **Gemini 4 Argon** (`gemini-4-argon`), **ChatGPT 6.1 Terrea** (`gpt-6.1-terrea`), and **Claude Opus 5.5** (`claude-opus-5-5`, with backward-compatible aliases `claude-ops-5.5` and `claude-opus.5.5`) across all 41 agents, `services/orchestrator`, `services/api-gateway` allowlists, `llm_cost_ledger.py` pricing, `.env`/`.env.example`, `deploy/docker-compose.yaml`, `docs/evidence/agent_model_inventory_latest.json`, and Mission Control Vault & Settings UI (`vault.ts`, `settings/page.tsx`, `vault.preflight.test.ts`).
- **Desktop Installer & Automatic `backend.env` Model Refresh (`apps/mission-control/electron/`)**: Added `releaseModelDefaults(templatePath)` in `env-generator.ts` wired into `ensureBackendConfigured()` in `main.ts` so upgrades refresh `GEMINI_MODEL`, `OPENAI_MODEL`, `ANTHROPIC_MODEL`, and `GEMINI_TIMEOUT_SECONDS` (`180`) from the bundled `.env.example` without overwriting existing operator secrets or API keys; rebuilt and validated `theFactory-MissionControl-Setup-0.1.0.exe`.

#### Fixed
- **PostgreSQL JSONB NUL-Byte Sanitization & Synthetic Malformed Fixtures (`testdata_agent.py`, `storage_missions.py`, `storage_artifacts.py`)**: Replaced literal `\x00` bytes in `AGENT-40-TESTDATA` `malformed_adversarial` fixture strings (`testdata_agent.py`) and sanitized `\u0000` escape sequences across Postgres JSONB serialization paths (`_mission_upsert_params`, `update_mission_metadata`, `update_mission_metadata_locked`, `upsert_audit_report`, `upsert_approval`, `insert_build_artifact`, `insert_testdata_manifest`, `insert_runtime_qc_report`) to prevent `psycopg.errors.UntranslatableCharacter` failures during runtime QC persistence.
- **OpenTelemetry Security Advisory (`CVE-2026-126360`)**: Upgraded `opentelemetry-api`, `opentelemetry-sdk`, and `opentelemetry-exporter-otlp` to `1.45.2` and `opentelemetry-instrumentation-fastapi`/`opentelemetry-instrumentation-httpx` to `0.66b2` in `services/api-gateway/requirements.txt` and `services/orchestrator/requirements.txt`, restoring a green `Security Checks` (`pip-audit`) run on `main`.
- **Electron Startup & Setup Wizard CSP**: Updated Content-Security-Policy in `apps/mission-control/electron/starting.html` and `setup-wizard.html` (`script-src 'self' 'unsafe-inline'`) so inline IPC status/wizard scripts execute cleanly under Chromium.

### 8-Phase Master Review & Upgrade Plan: Architecture, PM Studio, Multi-File IDE & Polyglot Verification (2026-11-07)

#### Added
- **Phase 1 — Out-of-Band Vault Transit & Multi-Format Artifact/Evidence Routes**: Promoted `mission_vault.py` to `shared_runtime/mission_vault.py` (`split_vault`, `store_vault`, `load_vault`, `strip_vault`, `scrub_intake_payload_raw`). `POST /v1/missions` on `api-gateway` now extracts `metadata.vault` directly into `mission-vault:<mission_id>` (72h TTL) before idempotency hashing, Postgres persistence, or `INTAKE_STREAM` publishing. Added `GET /missions/{mission_id}/artifact?format=json|raw|zip` (packaging `## FILE` bundles into downloadable `.zip` archives with `manifest.json`) and connected all 8 `/v1/missions/{id}/...` evidence proxy routes.
- **Phase 2 — Conversational PM Agent (`AGENT-01-PM`) & Loss-Free SOW-to-Codegen Pipeline**: Added `conversational_reply` and `clarifying_questions_structured` (`{id, question, recommended_default, options, impact}`) to `feature_contract.v1`, raised per-attachment reference document cap from 2,000 to 12,000 characters, restricted regex clarification heuristics to Turn-1 discovery, and carried full `functional_requirements`, `non_functional_requirements`, `deliverables`, `out_of_scope`, `acceptance_criteria`, and `specialist_plan` into `_build_codegen_prompt`.
- **Phase 3 — Fast-Path SOW Routing & Verification/Support Ring Upgrades**: Added `_can_use_sow_fast_path` to short-circuit `generate_pod_manager_delegation` when an approved SOW locks a single known target language on `BUILD_NEW`; upgraded `AGENT-40-TESTDATA` (`_synthesize_contract_inputs`) to synthesize 4 structured test categories (`nominal`, `boundary`, `empty_null`, `malformed_adversarial`); added vacuous-assertion detection (`_has_meaningful_assertions`) in `AGENT-10-TESTER`; and added `_check_deliverable_completeness` in `security_compliance.py`.
- **Phase 4 — Surgical File-Level Self-Repair & Multi-Turn Runtime QC**: Created `services/orchestrator/orchestrator/rqca_repair.py` (`extract_failing_files`, `build_surgical_repair_context`, `merge_repaired_files`, `is_duplicate_error_signature`) and upgraded `_prepare_runtime_qc` to execute bounded multi-turn self-repair (`runtime_qc_max_repair_attempts`, default 2) with duplicate error signature circuit breaking.
- **Phase 5 — Split-Screen PM Studio, Interactive Clarification Pills & Full SOW Editor**: Upgraded `/chat` (`chat/page.tsx`, `globals.css`) into a responsive 2-column desktop studio (`.chat-studio-grid`), added clickable option pills and custom answer inputs in `ChatClarificationPanel.tsx`, expanded the SOW Edit Modal in `ChatSowSection.tsx` to edit all SOW arrays, and pinned `"minimatch": "^11.0.1"` in `apps/mission-control/package.json` (`0` open Dependabot alerts).
- **Phase 6 — Multi-File IDE Workspace & File-Tab Diff Viewer**: Created `apps/mission-control/app/lib/file-tree.ts` (`parseMultiFileBundle` & `computeLineDiff`) and upgraded `/missions/output` and `GeneratedOutputPanel.tsx` with multi-file tree navigation, file tabs, **Code / Diff vs Source** toggle, and `.zip` archive download.
- **Phase 7 — Mission Detail Taming, Terminal-State Stream Stop & Navigation Cleanup**: Automatically closed SSE/polling timers on `COMPLETE`/`FAILED` in `missions/detail/page.tsx`, replaced the blocking `Pause Monitor` confirmation modal with an instant toggle, added `.phase-elapsed-badge` on the active Phase Stepper step, promoted `RuntimeQcPanel` & `EquivalenceReportPanel` to the top of the Artifacts tab with `.skipped-stages-drawer`, and added longest-prefix active-path matching (`isNavItemActive`) in `navigation.ts`.
- **Phase 8 — Polyglot Behavioral Equivalence, `tree-sitter` AST & Signed SBOM/Patch Export**: Expanded `CALL_LANGUAGES` (`contract_oracle.py`) and `SUPPORTED_LANGUAGES` (`equivalence_execution.py`) to `{"python", "javascript", "typescript"}`; created `services/pod-worker/pod_worker/treesitter_extractor.py` (`extract_treesitter_ast`, `extract_treesitter_symbols`, `strip_comments_preserving_lines`); and added `generate_unified_patch_bundle` and `generate_cyclonedx_sbom` in `deploy_exporter.py` exposed at `/v1/missions/{mission_id}/export/patch` and `/v1/missions/{mission_id}/export/sbom`.

### PM Agent Delegation Fixes, SOW Clarity, Dependency Hardening & Desktop Packaging (2026-11-01)

#### Fixed
- **PM Agent Prompt & Response Truncation**: Raised prompt sanitization character limit from 1,200 to 12,000 and context JSON from 5,000 to 16,000 chars in `prompts.py`; expanded summary length to 4,000 chars, individual functional requirements and acceptance criteria to 1,000 chars in `normalizers.py` and `fallbacks.py`; preserved newlines in `text.py`.
- **False-Positive Role Override Detection**: Tuned `ROLE_OVERRIDE` regex pattern in `shared_runtime/prompt_guard.py` to prevent legitimate prompts (e.g. 'Act as the PM', 'ghosts act as hunters') from triggering adversarial prompt injection flags and degrading to stub contracts.
- **Mission Control SOW Visibility During Clarification**: Preserved Statement of Work visibility in `chat/page.tsx` during clarification steps by maintaining state instead of resetting to `null`; updated `ChatSowSection.tsx` to render complete lists for Deliverables, Acceptance Criteria, Functional Requirements, Assumptions, and Risks.
- **Dependency Security Alerts**: Upgraded `pypdf` from `6.21.2` to `6.21.4` in `services/orchestrator/requirements.txt`, resolving CVE-2026-119203 through CVE-2026-119209.

#### Added
- **GitHub README Expansion**: Restored detailed architectural documentation, removed subjective internal scores, and added 14 annotated interface screenshots illustrating the end-to-end user workflow.
- **Desktop Application Packaging**: Built and signed `theFactory-MissionControl-Setup-0.1.0.exe` and reinstalled into `%LOCALAPPDATA%\Programs\theFactory Mission Control`.

### Enterprise Roadmap Phase 7: Sandbox Build Optimization & Image-Tag Cache (2026-10-29)

#### Added
- **Image-Tag Cache & Latency Telemetry**: Added locally verified image-tag cache tracking (`_PRESENT_IMAGES`), `duration_ms` profiling, and `warm_pool_hit` flags to `SandboxResult` and payload in `services/orchestrator/orchestrator/sandbox_exec.py` and `services/orchestrator/orchestrator/sandbox_runner.py`.
- **Sandbox Runner Cache Inspection**: Implemented `get_warm_pool_status()` (`mode="image_tag_cache"`) and HTTP endpoint `GET /internal/sandbox/warm-pool` in `sandbox_runner.py` for monitoring cached local image tags and runner readiness.
- **Runner Unit Verification**: Added runner unit coverage for cache status and payload forwarding in `tests/services/test_sandbox_remote_unit.py`.

### Enterprise Roadmap Phase 6: Dynamic Deployment Topology Orchestrator (2026-10-29)

#### Added
- **Dynamic Topology Orchestration CLI**: Created `scripts/manage_topology.py` enabling one-command switching between `condensed` (shared pod workers, lightweight) and `dedicated` (41 isolated containers) topologies (`--mode [condensed|dedicated]`, `--status`, `--dry-run`), synchronizing `.env` (`AGENT_AUTOFILL_NON_POD_HEARTBEATS`) and preventing desynchronization incidents without touching persistent data volumes.
- **Mission Control Topology Configuration UX**: Added an Agent Deployment Topology Mode selector to Section 1 ("Runtime Preferences") in `apps/mission-control/app/(shell)/settings/page.tsx`, allowing operators to configure condensed or dedicated runtime topology directly from the UI.
- **Topology Orchestration Test Suite**: Added `tests/scripts/test_manage_topology.py` (6 passed in 0.12s) testing topology status queries, dry-run mutations, and environment variable synchronizations.

### Enterprise Roadmap Phase 5: Zero-Trust Multi-Tenant OIDC & Gateway Hardening (2026-10-29)

#### Added
- **Strict OIDC Claim Enforcement**: Added `services/api-gateway/api_gateway/middleware.py` with `validate_strict_oidc_claims()` strictly validating standard RFC 7519 / NIST SP 800-218 claims (`sub`, `iss`, `aud`, multi-tenant `tenant_id`/`tid`, and roles across Keycloak `realm_access`, Azure AD `groups`, and OAuth `scope`).
- **Inter-Service Mutual TLS (mTLS) Mesh**: Implemented `build_mtls_ssl_context()` and `_create_internal_client()` in `api-gateway`, enabling mutual certificate verification when communicating between internal services (`INTERNAL_MTLS_ENABLED=true`).
- **Enterprise Configuration Template**: Added `.env.enterprise.example` documenting hardened production configurations for Keycloak, Okta, and Azure AD alongside internal mTLS cert paths.
- **Dedicated Auth Modes Verification Suite**: Created `tests/services/test_auth_modes.py` (8 tests passing in 0.83s) validating token rejections for missing subjects, issuer/audience mismatches, cross-tenant isolation, and certificate errors.

### Enterprise Roadmap Phase 4: Desktop Local Image Cache & Real-Time Throughput UX (2026-10-29)

#### Added
- **Local Pre-Cached Container Image Detection**: Added `localImageCandidates()` to `apps/mission-control/electron/factory-stack.ts` and integrated into `ensureImages()` in `main.ts`, automatically detecting locally built or tagged images in Docker Desktop and skipping redundant multi-gigabyte downloads.
- **Real-Time Throughput & Byte Progress UX**: Added `parsePullProgress()`, `formatBytes()`, and `formatThroughput()` to calculate and stream instantaneous MB/s download speed and byte progress to `starting.html` and `starting-preload.ts`.
- **Standalone Image Preload CLI Tool**: Created `scripts/preload_desktop_images.py` with `--check`, `--dry-run`, `--registry`, and `--tag` support, scanning local Docker cache, reporting cached vs missing images, and downloading/retagging them ahead of time.
- **Comprehensive Unit Tests**: Added 5 new tests in `apps/mission-control/electron/factory-stack.test.ts` (23 passed) and 8 tests in `tests/scripts/test_preload_desktop_images.py` (8 passed in 0.12s).

### Enterprise Roadmap Phase 3: Dynamic Live Health Probes & Resource Telemetry for All 41 Agents (2026-10-29)

#### Added
- **Dynamic Live Health Probes & RSS Measurement**: Implemented `probe_agent_health(agent)` and cross-platform native `get_process_rss_bytes()` (Windows via `ctypes.windll.psapi` / Linux & macOS via `resource`) in `services/orchestrator/orchestrator/heartbeat_service.py`, verifying contract integrity and measuring process memory and round-trip probe latency.
- **Agent Telemetry Stream Propagation**: Emitted telemetry fields across Redis streams via `_emit_agent_telemetry_event` and `_build_non_pod_heartbeat_payloads` (real `shared_worker` probes report `live_health_probe=True`, while `synthesized_heartbeat` agents report `live_health_probe=False` with `None` metrics).
- **Unified Operations Endpoint**: Updated `_build_operations_agents_snapshot` in `services/orchestrator/orchestrator/routes/operations.py` to annotate all 41 agents with live health status, latency, and RSS memory usage; deduplicated orchestrator routes to reference the single canonical implementation.
- **Shared Runtime Path Registration**: Registered `shared_runtime` in root `conftest.py` so that all microservices and tests cleanly resolve `thefactory_common` without path collisions.
- **Comprehensive Agent Telemetry & Heartbeat Test Suites**: Added `test_all_41_agents_live_health_probes_and_telemetry` to `tests/services/test_all_41_agents_functional.py` and 5 unit tests to `tests/services/test_orchestrator_main_helpers_unit.py` (67 passed in 5.88s), pushing heartbeat service module coverage to 86.8%.


### Enterprise Roadmap Phase 2: W3C Distributed Tracing across Redis Protocol Envelopes (2026-10-29)

#### Added
- **W3C Distributed Tracing in Protocol Envelopes**: Extended `schemas/event.envelope.schema.json` with W3C `traceparent` and `tracestate` properties, enabling end-to-end trace propagation across asynchronous Redis stream events.
- **Shared Tracing Context Engine**: Added `shared_runtime/thefactory_common/tracing.py` with `inject_w3c_trace_context()`, `extract_w3c_trace_context()`, `inject_envelope_trace_context()`, and `extract_envelope_trace_context()`.
- **Protocol Bus & Gateway Trace Injection**: Updated `EventEnvelope`, `MessageEnvelope`, and `SendMessageRequest` in `services/protocol-bus-mcp/protocol_bus/mcp_server.py` and `_build_envelope` in `services/api-gateway/api_gateway/main.py` to accept, validate, and inject trace headers.
- **Orchestrator Remote Span Continuation**: Enhanced `services/orchestrator/orchestrator/tracing.py` with `trace_from_carrier()` context manager to start child spans linked directly to remote upstream parents extracted from Redis messages.
- **Comprehensive Tracing Test Suite**: Created `tests/services/test_distributed_tracing.py` (12 tests passing in 1.04s, 83.9% line coverage) validating traceparent injection, remote parent span linking, and envelope contract synchronization.

### Enterprise Roadmap Phase 1: Reciprocal Rank Fusion Hybrid Search (2026-10-29)

#### Added
- **Reciprocal Rank Fusion (RRF) Hybrid Search**: Implemented `reciprocal_rank_fusion` and `search_hybrid` in `services/orchestrator/orchestrator/knowledge_lake.py`, combining dense vector embeddings (Qdrant) and sparse token overlap (PostgreSQL) using $RRF(d) = \sum \frac{1}{k + r_i(d)}$ to boost documents retrieved across both modalities.
- **Exact Symbol Retrieval Boost**: Enhanced `_keyword_search` with an exact substring bonus for strict code identifiers, standards (e.g. `MISRA-C:Rule-10.1`), and symbol lookups.
- **Targeted Codegen Context Enrichment**: Updated `get_language_context` and `services/orchestrator/orchestrator/mission_flow_v2/phases_build.py` to accept query hints from mission contracts and inject targeted hybrid snippets alongside bootstrap docs into specialist codegen prompts.
- **Comprehensive Hybrid Test Suite**: Added 12 new unit tests in `tests/services/test_knowledge_lake_unit.py` covering multi-rank fusion, hybrid fallback modalities, exact symbol bonuses, and exception safety, achieving 87.2% standalone coverage and 92.4% module coverage.

### 20-Language Functional Verification, 41-Agent Operational Lifecycle, and Zero-Hang Windows Installer (2026-10-29)

#### Added
- Added automated functional verification suite for all 20 supported languages and their specialist agents in `tests/services/test_20_languages_functional.py` and standalone script `scripts/test_20_languages_verification.py`.
- Added operational lifecycle verification suite for all 41 registered agents across all tiers (Executive, Interface, Pod Managers, Pod Audit/QC, Support Ring, and Specialists) in `tests/services/test_all_41_agents_functional.py` and standalone script `scripts/test_all_agents_validation.py`.
- Generated execution evidence artifacts: `docs/evidence/language_verification_20_languages.json` (20/20 PASS) and `docs/evidence/agent_validation_all_41_agents.json` (41/41 PASS).
- Added `theFactory-MissionControl-Setup-0.1.0.exe` and `theFactory-Setup.exe` directly in the project root directory for immediate double-click desktop installation.

#### Fixed
- **Zero-Hang NSIS Installer**: Replaced blocking external child process calls (`docker version` and `wsl.exe --status` inside 32-bit SysWOW64) in `apps/mission-control/build/installer.nsh` with instant, pure-native NSIS `FileExists` checks, completely eliminating installer freezes during prerequisite checks.
- **Silent Install & Uninstall Support**: Added `${If} ${Silent} Abort ${EndIf}` in `FactoryPrereqPage` and `un.FactoryDataPage` so headless/silent installs (`/S`) run without hanging on modal GUI dialogs.
- **Desktop Shortcut Reliability**: Added `customInstall` hook in `installer.nsh` ensuring launcher shortcut (`theFactory Mission Control.lnk`) is registered on both the active Windows desktop and user profile desktop, with clean removal upon uninstallation.
- **TypeScript Toolchain Check**: Fixed TypeScript syntax preflight check in `services/pod-worker/pod_worker/toolchains.py` to check `tsc --noEmit` instead of running Node's JavaScript-only `--check` flag on TypeScript files with explicit type annotations.

### Live Synthesis Timeout Governance & Real-Time Telemetry Dashboard (2026-10-28)

#### Added
- Integrated `getOperationsSummary()` into `apps/mission-control/app/(shell)/dashboard/page.tsx` to display true database-wide mission counts across all statuses (109+ missions: Complete, Verified, Clarifying) instead of a hard-capped 30-item sample.
- Added automated 5-second polling interval and an on-demand manual "Refresh" button in Mission Control System Health Snapshot header.
- Added `internal-net` network bridge in `deploy/docker-compose.yaml` ensuring clean internal communication between `sandbox-runner` and `docker-proxy`.

#### Changed
- Extended LLM provider HTTP client timeouts from 20s/60s to 180s across `.env.example`, `deploy/docker-compose.yaml`, and `services/orchestrator/orchestrator/llm_delegation/config.py` preventing premature timeouts during large-scale modular code synthesis with high thinking effort.
- Extended PM Agent feature-contract timeout to 120s across `apps/mission-control/app/api/pm/feature-contract/route.ts` and `services/api-gateway/api_gateway/routers/missions.py` ensuring deep SOW intake completes smoothly without UI abort triggers.
- Re-packaged and re-installed Windows native desktop application (`theFactory-MissionControl-Setup-0.1.0.exe`).

#### Fixed
- Fixed UTF-8 console output encoding in `scripts/run_demo_mission.py` preventing Windows `charmap` UnicodeEncodeErrors.
- Fixed `run_demo_mission.py` to poll server-assigned `mission_id` rather than client provisional ID.


### Enterprise Hardening and Architecture Modernization (2026-10-27)

#### Security & Sandbox Isolation
- Hardened `services/orchestrator/orchestrator/sandbox_exec.py` with non-root UID enforcement (`--user=65534:65534`), process limit (`--pids-limit=256`), and strict file/process ulimits (`--ulimit nofile=1024:2048`, `--ulimit nproc=512:512`).
- Integrated `tecnativa/docker-socket-proxy:edge` in `deploy/docker-compose.yaml` to mediate sandbox runner access without mounting `/var/run/docker.sock` directly or granting root group membership.
- Gated `sandbox-runner` against missing or placeholder `INTERNAL_SERVICE_API_KEY` configurations.
- Upgraded Trivy container scanning in `.github/workflows/ci.yml` to blocking `exit-code: 1` with managed `.trivyignore`.

#### Architecture, Taxonomy & Monolith Decomposition
- Centralized language and paradigm pod domain models into `shared_runtime/thefactory_common/taxonomy.py` with strict static typing.
- Decomposed monolithic `api-gateway/main.py` into modular, typed routers (`system.py`, `operations.py`, `missions.py`).
- Extracted `pod_worker/routes.py` from `pod_worker/main.py`.
- Decomposed Mission Control `chat/page.tsx` into modular domain subcomponents (`ChatConversationList`, `ChatInputArea`, `ChatClarificationPanel`, `ChatSowSection`, `ChatSidebar`) and dedicated helper modules.

#### Local LLM & Egress Protection
- Added first-class local LLM provider support (`OllamaProvider` and vLLM `/v1/chat/completions`) in `services/orchestrator/orchestrator/llm_delegation/providers.py`.
- Replaced silent fallback to external providers with explicit fail-closed `ValueError` rejection on unrecognized LLM providers.
- Added pytest root-pollution session guard in `conftest.py` preventing test artifacts from leaking to repository root.

### Full-repository audit and remediation pass (2026-10-26)

#### Fixed
- `deploy/docker-compose.prod.yaml` and `deploy/docker-compose.staging.yaml` set `MISSION_FLOW_V2_ENABLED: "true"` and `LANGGRAPH_ENABLED: "false"` (plus `LANGGRAPH_CHECKPOINTER_SETUP: "false"` in prod) so production and staging overlays match the canonical `MissionFlowV2Engine` decision (`UPG-71`).
- `deploy/docker-compose.yaml` dedicated manager workers now match the shared pod workers' language lists (`go` added to `pod-b-dedicated-mgr-worker`; `haskell,ocaml` added to `pod-d-dedicated-mgr-worker`), and `deploy/docker-compose.full-dedicated-agents.yaml` now sets `PYTHON_AST_EXTRACTOR_ENABLED: ${PYTHON_AST_EXTRACTOR_ENABLED:-true}` in `x-dedicated-pod-worker-env`.
- `apps/mission-control/scripts/build-electron.mjs` supports `--electron-only` and `apps/mission-control/package.json` wires `electron:dev` through it so sandboxed preload scripts stay `esbuild`-bundled during local Electron development.
- `.github/workflows/release.yml` orders `release` after `publish-images` (`needs: [staging-validation, publish-images]`) so the Windows installer and GitHub Release never publish before all 16 GHCR images exist.
- Restored `scripts/validate_documentation.py` to 0 errors (added required header metadata to 7 docs and public docstrings to 4 functions in `services/orchestrator/orchestrator/storage_projects.py`) and wired `validate_documentation.py`, `ruff check ... shared_runtime`, and 80% per-module coverage floors for `contract_oracle.py`, `equivalence_execution.py`, and `storage_projects.py` into `.github/workflows/ci.yml` and `Makefile`.
- Added `mathematica` to `SUPPORTED_LANGUAGES` in `.env.example`, removed duplicate header comments, regenerated `docs/evidence/agent_model_inventory_latest.json` on `gemini-3.8-flash`, and updated image counts (`15` pulled by desktop app, `16` published by `release.yml`) across `README.md`, `docs/ELECTRON_INSTALLER.md`, and `apps/mission-control/electron/main.ts`.

### A working game, blocked — and the model nobody was running (2026-08-20)

Review of mission-128c77fd ("Mega Bonk Clone"), which produced a genuinely
playable single-file HTML5 Canvas game and was blocked at
`MISSION_SECURITY_COMPLIANCE_BLOCKED` anyway. Findings verified against the
mission's stored metadata and by running the delivered artifact in a browser.

#### Fixed
- Equivalence failed `language_alignment` for a browser game requested as
  `javascript` and delivered as `html`, even though the CEO's own contract
  listed `["javascript", "html", "css"]`. `_target_language` returned the
  intake scalar whenever codegen reported a language, so the contract's list
  was only reachable in the dead branch where the language is unknown.
  Enforcement now uses the accepted set, published as `accepted_languages`.
- Compliance re-armed equivalence's disabled enforcement switch.
  `_check_equivalence_presence` read `.passed` rather than `.blocking`, turning
  an advisory finding into a required failure one stage later. A missing report
  still hard-fails; one that declared itself non-blocking no longer does.
- Single-file bundles were delivered with their `## FILE` envelope attached.
  The `len(tree_files) > 1` guard in `_write_artifact_to_disk` sent them down
  the raw-write path, so `index.html` began with a stray line before
  `<!DOCTYPE html>` — confirmed in a browser as quirks mode with `<head>`
  content hoisted into `<body>`.
- `GENERATED_OUTPUT_CREATED` permanently advertised a 0-char fallback for a
  mission that delivered 14 KB of real code. The `_chain_event_exists` guard is
  right for phase markers and wrong for outcome records; these now restate in
  place via `_restate_chain_event`.
- Equivalence reported "No explicit deliverable format was specified" while the
  contract named `index.html`, `game.js`, `style.css` and `README.md`.
  `_is_filename_literal` correctly ignores dotted tokens in prose, but
  `deliverables` is structured data and was being skipped by the same guard.
  Declared deliverables are now read separately and the delivered file count is
  reported — advisory only, since one self-contained file can legitimately beat
  four.
- The pod audit verdict — the run's only quality gate — reached neither audit
  store. Every neighbouring stage records an audit event; this one only
  appended a chain event, so `/audit-events` listed 13 events for the mission
  with `MISSION_POD_AUDIT_COMPLETE` absent.
- A stale `ACTIVE-LLM-ROUTE` vault slot routed every agent on every mission to
  `gemini-3.5-flash` while Settings displayed "Gemini 3.7 Flash".
  `MODEL_OPTIONS` had stopped offering 3.5, but `normalizeModel` preserved the
  stored pin, `ALLOWED_LLM_MODELS` still validated it, and `modelOptionFor`
  falls back to the default for any unlisted model. Superseded revisions are
  now migrated forward on read and removed from both allowlists.
- The OpenAI route silently substituted `gpt-4o` whenever the resolved model
  was the profile default, so it ran a much older model than Settings offered
  and `.env` named. The configured model is now honoured.
- `pytest tests/` could not collect 73 modules while each passed when run
  alone. Under the default `prepend` import mode, test directories named after
  real packages (`tests/services/orchestrator`, `tests/services/pod_worker`,
  `tests/shared_runtime`) are importable *as* those packages, so `orchestrator`
  resolved to an empty namespace package for every module collected after them.
  Switched to `importmode = "importlib"` and registered the service roots in
  `conftest.py`. Suite now collects clean.

#### Added
- AGENT-01-PM can look up a product it does not recognise instead of inferring
  from the name. Asked for a "Mega Bonk Clone", the PM had no retrieval path,
  guessed from the name, offered "like Bonk's Adventure" as a clarification
  option, and four agents executed that premise faithfully. Grounding is
  enabled for the feature-contract call only — that is where an unidentified
  name becomes an authoritative premise — via Gemini's server-side search tool,
  so there is no crawler and no new egress host. Grounded text is screened with
  the same detector the gateway uses at intake, a hit downgrades the contract to
  `needs_clarification`, and sources are recorded so a looked-up fact is
  distinguishable from an invented one.

#### Changed
- OpenAI model routes updated to `gpt-5.6` across profiles, allowlists, vault,
  Settings, compose and docs. Superseded `gpt-5.5` pins migrate forward like the
  Gemini ones. The cost ledger carries a **placeholder** `gpt-5.6` rate mirroring
  `gpt-5.5`; replace it with the published rate before running OpenAI spend.
  Historical pricing entries are retained so past missions still price.

### CI restored, and the gates that were not running (2026-08-19)

Pass-3 re-review of `docs/reviews/theFactory_Deep_Code_Review_2026-08-18.md`,
re-deriving every pass-2 disposition from source, a live stack, and mutation
rather than from the disposition table. All of N1–N4 and C4 confirmed fixed.
Then the same treatment applied to GitHub, which no previous pass had looked at.

#### Fixed
- `phases_runtime` read `rqca_enforcement_enabled` three ways; two sites used
  `bool(getattr(...))`, which returns `True` for the string `"false"`. Both were
  on blocking paths — the gate deciding whether a `FAIL` stops `COMPLETE`, and
  the cached-verdict path. All three now use `_setting_bool`.
- `validate_documentation` exited 1 on `main`: three `normalize_*` functions in
  `shared_runtime/mission_types.py` had no docstrings, and the review file itself
  had no metadata header.
- Mission Control E2E asserted the pre-SOW repo flow. `/repo` hands off to the PM
  (`Draft SOW with PM` → `/chat?fromRepo=1`); the test waited 30s for a
  `Launch Mission` button that no longer exists. A second test used a four-way
  `getByText` alternation that matched four nodes and failed strict mode.
  **CI had been red on `main` for five consecutive pushes on these two.**
- Weekly Qualification, red every scheduled run since at least 2026-08-03, had
  three stacked defects — each invisible until the one before it was cleared:
  1. No TLS certs. `deploy/postgres/entrypoint.sh` copies
     `/run/postgres-certs/server.{crt,key}` under `set -e`; the certs live in
     gitignored `deploy/.local`, so on a fresh runner the bind mount was an empty
     directory and postgres exited ~0.5s after start. Compose reported that as
     "unhealthy", which reads like a slow boot.
  2. The stack omitted neo4j, minio and milvus while the env had
     `NEO4J_ENABLED`, `OBJECT_STORAGE_ENABLED` and `MILVUS_ENABLED` true. The
     orchestrator's `/readyz` ANDs in each enabled backend, so readiness was
     unsatisfiable by construction and the gateway returned 502.
  3. `dedicated_agent_canary_rollout.py` sent only an `Idempotency-Key` and **no
     credential at all**, so every mission creation was a 401 — the exact bug
     `tests/services/live_stack_auth.py` was written to prevent. It now resolves
     the key the same way the other live scripts do.

#### Added
- `scripts/write_ci_env.sh` — the CI `.env` recipe, previously inlined in
  `ci.yml`, now shared with `qualification.yml` so the two cannot drift. Every
  override keeps the comment naming the failure that earned it.
- `scripts/wait_for_stack_ready.sh` — polls the gateway **and** the orchestrator
  `/readyz`, and dumps compose state, both readiness bodies and recent service
  logs on timeout. Used twice in qualification: after the initial start, and
  after the auth matrix restores the gateway's `AUTH_MODE` with `up -d`, which
  returns before the container answers.
- `test_rqca_assessment_real_tests_still_pass` — the over-trigger control for the
  fallback→ADVISORY rule. The two existing tests would both pass if the rule
  ignored `source` and downgraded everything; this one fails when the rule is
  mutated to always fire.

#### Notes
- The coverage floors added 2026-08-17 sit after the E2E step in the same job, so
  for five pushes they **never executed on `main`**. A gate an earlier failing
  step prevents from running is indistinguishable from a gate that passes. Both
  run and pass now.
- Item 11 (sandbox out of the orchestrator) closed with live evidence from
  **full-dedicated**, not only condensed: the orchestrator has no `docker.sock`,
  `sandbox-runner` holds it, and execution through it returns exit 0 with real
  stdout for a valid file and exit 1 with a real `SyntaxError` for a broken one.
- Still open and now a decision rather than a defect: `ADVISORY` does not block.
  An LLM outage yields a `COMPLETE` mission labelled `deployment_safe: False`
  instead of a false green. Whether that should block under
  `RQCA_ENFORCEMENT_ENABLED=true` is unresolved.

### Dependabot highs (2026-08-18)

#### Fixed
- Mission Control `js-yaml` override `4.3.0` → `4.3.1` (GHSA-5p4m-2wfm-xmqj).
- Dropped unmaintained `extract-zip` 2.0.1 (CVE-2026-56876 / GHSA-jmr9-qjv8-65gv)
  by overriding `@puppeteer/browsers` to `3.2.1`, which uses OS unzip /
  `modern-tar` instead. No official extract-zip patch exists. Production ZIP
  import still uses `yauzl`. `@electron-internal/extract-zip` (different
  package, electron-builder only) is unchanged.

### Docs — deep-review disposition (2026-08-18)

- Filed `docs/reviews/theFactory_Deep_Code_Review_2026-08-18.md` with
  N1–N4 disposition. Electron is deferred until production, not a defect.

### Honesty pass — fallback QC and review drift (2026-08-18)

#### Fixed
- Tester fallback tests (`source=fallback`, `assert True`) no longer
  produce `qc_verdict=PASS`. Assessment is ADVISORY / `deployment_safe=False`.
- `PORT_TWO_PHASE_ENABLED` Python default is `true`, matching compose.
- Extractor modules for Go / Haskell / Julia / OCaml no longer claim AST
  in their docstrings.

#### Changed
- Knowledge Lake documented as a 42-entry bootstrap seed for four
  languages. ADR row 17: LogicNode graph is Implemented.
- `check_env` warns when `.env` sets `RQCA_ENFORCEMENT_ENABLED=false`.

### Remaining live proofs (2026-08-17)

#### Added
- `scripts/prove_remaining_live.py` plus contract tests.
- Evidence `docs/evidence/remaining_live_proof_20260817.json`: failure
  injection, provider fallback, EDCP consumed Delta, spend-cap pause,
  Chat ZIP import.

#### Fixed
- Delta consumer reads the producer payload (not nested `content`) and
  Redis bytes keys. `LLM_PROVIDER=auto` is unpinned so fallback can run.
- Token usage API includes `routing_sources`.

### Critical-file coverage floors at 80% (2026-08-17)

#### Changed
- `rqca_agent.py` floor raised from 70% to 80%. `sow_estimator.py` and
  `file_tree.py` now have 80% floors. Every gated critical file is at
  least 80%.
- Added RQCA unit tests for docker-unavailable, GUI/library/unmet-dep
  paths, and `_execute_in_sandbox` pass/timeout/compose-missing.

### Live PORT / fail-QC proof and 80% line floor (2026-08-17)

#### Added
- Proof helpers in `scripts/prove_end_state_live.py`: `sow_contract`,
  `port_proof_passed`, `fail_qc_proof_passed`. Tests in
  `tests/scripts/test_prove_end_state_live.py` lock PORT must COMPLETE with
  output files, FAIL QC must not COMPLETE, Python QC uses stdlib
  `unittest`, and a SOW is acceptable without `unpriced_ack`.
- Coverage-gate tests: line 79% fails even when mixed is above 80%;
  Makefile and CI must keep `--line-threshold 80`.

#### Changed
- Docs record live PORT `mission-dc0c8c4e` COMPLETE (`go.mod` + `main.go`)
  and fail-QC `mission-8db1af71` VERIFIED / `MISSION_RUNTIME_QC_BLOCKED`.
  Next work is failure injection, provider fallback, and EDCP live-bus.

### Mission Control UX Lock-In (2026-07-02)

#### Added
- Added actionable PM clarification UI for ambiguous app/game missions with
  recommended defaults, editable answers, and a proceed-with-defaults path.
- Added Mission Detail live-progress indicators that separate working, waiting,
  blocked, retrying, stale, and finished states.
- Added local output-folder status, Open Folder, Copy Path, and VS Code actions
  for generated output and build artifact panels.
- Added follow-up mission context loading so Continue with PM carries prior
  mission summary, output-folder status, build artifacts, and delivery summary.

#### Fixed
- PM feature-contract normalization now asks clarifying questions for
  underspecified interactive apps/games rather than silently making launchable
  assumptions.
- Build-artifact completion gating now blocks expected generated-output missions
  from completing without a durable generated output artifact.
- Mission phase mapping no longer treats unknown delivery/audit event names as
  the intake phase.

#### Validation
- Mission Control focused Vitest passed 36/36 tests.
- Mission Control `npm run build` and `npm run lint` passed.
- Focused orchestrator PM/build-artifact pytest passed 19/19 tests.
- Docker rebuild passed for `deploy-mission-control:latest` and
  `deploy-orchestrator:latest`.

### Repository ZIP Import Hardening (2026-07-02)

#### Fixed
- Removed committed `.pytest-tmp/` test artifacts and ignored future pytest temp
  output.
- Hardened Mission Control repo ZIP import/review with shared upload validation,
  required review `archive_sha256`, selected-path inclusion outside the display
  slice, authoritative zero-byte metadata, stricter root-prefix matching, and
  typed review errors.
- Migrated `/repo` from stale GitHub JSON intake to local ZIP FormData import and
  review, with archive metadata summaries and updated e2e coverage.

#### Validation
- Mission Control `npm run lint`.
- Mission Control `npm run test` passed 87/87 tests.
- Mission Control `npm run test -- app/api/repo` passed 22/22 tests.
- Targeted Playwright repo-intake e2e passed.

### Security Alert Remediation (2026-06-30)

#### Fixed
- Replaced RQCA HTML artifact smoke regex parsing with `HTMLParser`-based
  extraction and metadata collection for CodeQL alert #338.
- Restricted Mission Control file previews to raster image types and normalized
  attachment filenames before UI display and source-bundle metadata use for
  CodeQL alert #337.
- Refreshed Python service base-image digests across orchestrator, gateway,
  worker, dashboard, protocol-bus, and agent-runtime Dockerfiles so rebuilt
  images consume the fixed Debian OpenSSL package for Trivy alerts #330-#336.

#### Validation
- `python -m ruff check services\orchestrator\orchestrator\rqca_agent.py tests\services\test_runtime_qc_unit.py`
- `python -m pytest -o addopts= tests/services/test_runtime_qc_unit.py --basetemp .pytest-tmp`
- Mission Control `npm run lint`.
- Orchestrator Docker image rebuild passed, and `dpkg-query` inside the rebuilt
  image reported `openssl` version `3.0.20-1~deb12u2`.

### Phase 8 Coverage and INF-008 Audit Closure (2026-06-30)

#### Added
- Mission Flow v2 strict-mode tests for attachment parsing/degradation, PM
  clarification emit failures, FETCH knowledge-ready broadcast, CEO delegation
  with PORT setup, pod-standard thin coverage and audit, artifact disk writing,
  runtime QC, DEPABS execution, fusion ordering, and completion gates.
- Failure-injection regression coverage for storage fallback/readback behavior,
  protocol-bus Redis failure/backpressure paths, worker auth/emit/runtime failure
  handling, and provider fallback/degraded-result paths.

#### Fixed
- Mission Flow v2 fusion now imports the real `orchestrator.neo4j_store` adapter
  for Neo4j depth sorting.
- `INF-008` is closed: compose internal service-key defaults fail closed, and the
  production audit now verifies operations/observability evidence correlation for
  full-dedicated strict mission evidence and DORA metrics.

#### Validation
- `tests/services/test_mission_flow_v2.py` passed with 81 tests and
  91.56% line / 71.69% branch coverage for `mission_flow_v2/`.
- The broader related Phase 8 suite passed with 170 tests and 92.43% line /
  74.70% branch coverage.
- `python scripts/production_review_audit.py --json` passed 23/23 checks.


### Verification & Reporting Hardening — Phase 1 (2026-06-29)

#### Added
- `UPDATE_PLAN_VERIFICATION_HARDENING_2026-06-29.md` — phased plan to make
  artifact verification enforce correctness, not just digest integrity. Surfaced
  by a live "Modern Neon Pong" chat-intake mission that reached `COMPLETE` while
  delivering a `.js` file against a "single self-contained HTML file" contract,
  corrupting non-ASCII characters, and mislabeling the run as `LEGACY V1`.
- Artifact-format gate in `equivalence_verifier.py`
  (`_check_artifact_format`): when the feature contract names a deliverable
  format, the packaged artifact extension must match. Required check — a
  mismatched format now fails verification and blocks under RQCA enforcement.

#### Changed
- `equivalence_verifier.py` acceptance-criteria check now evaluates per-criterion
  keyword coverage against the generated code and description and reports which
  criteria are unaddressed, instead of always returning `manual_review`.
- Separated integrity from correctness (Phase 1c): the artifact `verification`
  block is tagged `verification_scope="integrity"` (digest/signature only), the
  equivalence report is tagged `verification_scope="correctness"`, the integrity
  check copy clarifies it attests bytes-intact rather than runnable, and the
  Mission Control `EquivalenceReportPanel` explains that a passing integrity
  check does not mean the artifact runs or meets the contract.
- Tracked the plan in `CURRENT_TODO.md`, `HANDOFF_CURRENT.md`,
  `IMPLEMENTATION_STATUS.md`, and the documentation index.

#### Validation
- `tests/services/test_equivalence_verifier_unit.py` and
  `tests/services/test_build_artifacts_unit.py` pass, including a Neon Pong
  regression (HTML contract + `.js` artifact → required failure + block) and
  integrity-scope assertions.
- Equivalence-touching integration suites, `ruff check services tests scripts`,
  Mission Control `tsc` lint and 74 vitest tests, and
  `scripts/validate_documentation.py` all pass.

### Final Audit Rebuild Lock-In (2026-06-27)

#### Changed
- Rebuilt the full dedicated-agent Docker stack after the Phase 13 smoke fix and
  refreshed the active docs to make that rebuilt runtime the current status
  baseline.
- Updated `docs/evidence/phase13_smoke_latest.json` with the rebuilt-stack
  smoke mission `mission-b95ea912-94f8-4be8-8f7e-3cdce61cb7a7`, which reached
  `COMPLETE`, returned events and chain trace, retrieved one build artifact, and
  passed Python artifact syntax validation.

#### Validation
- `docker compose --env-file .env -f deploy\docker-compose.yaml -f deploy\docker-compose.full-dedicated-agents.yaml --profile full-dedicated-agents up -d --build ...`
- API gateway `/readyz`, orchestrator `/readyz`, and Mission Control shell
  checks passed after rebuild.
- `python scripts\phase13_smoke.py --gateway-base-url http://127.0.0.1:8100 --orchestrator-base-url http://127.0.0.1:8101 --timeout-seconds 240 --poll-seconds 5 --output-file docs\evidence\phase13_smoke_latest.json`

### Active Docs Reconciliation (2026-06-27)

#### Changed
- Rewrote the active current-state docs (`CURRENT_TODO.md`,
  `HANDOFF_CURRENT.md`, and `IMPLEMENTATION_STATUS.md`) so older phase notes
  no longer appear as active priorities.
- Kept Phase 13 backend/API smoke as the current proof point at that time and
  moved the remaining UI, failure-injection, provider-fallback, `make validate`,
  then-open `INF-008`, and Phase 8 coverage items into explicit gaps.
- Archived superseded phase, legacy, and duplicate enterprise documents under `docs/archive/2026-06-27/` and removed them from the active docs index.

### Documentation Current-State Cleanup (2026-06-27)

#### Changed
- Added `docs/README.md` as the GitHub docs landing page with current
  application status, proof points, remaining gaps, and navigation.
- Updated the root README and documentation index to reflect the Phase 13
  backend/API smoke proof, the remaining UI/failure/fallback validation gaps,
  and the then-current `22/23` production-audit baseline.

### Audit Phase 13 End-to-End Smoke (2026-06-27)

#### Fixed
- Added `MISSION_RUNTIME_QC_SKIPPED` and `MISSION_RUNTIME_QC_BLOCKED` to the
  orchestrator `MissionEvent` type so persisted runtime-QC lifecycle events do
  not crash mission event and chain-trace readers.

#### Added
- Added `scripts/phase13_smoke.py` and `make phase13-smoke` for the backend
  Phase 13 smoke path: readiness probes, mission creation, authenticated mission
  polling, event/chain-trace validation, build-artifact retrieval, and Python
  syntax validation with `ast.parse()`.
- Committed the latest Phase 13 smoke evidence at
  `docs/evidence/phase13_smoke_latest.json`.

#### Validation
- `python scripts\phase13_smoke.py --timeout-seconds 240 --poll-seconds 5 --output-file docs\evidence\phase13_smoke_latest.json`
- `python -m pytest -o addopts= tests\scripts\test_phase13_smoke.py tests\services\test_type_annotations.py --basetemp .pytest-tmp`
- `python -m ruff check scripts\phase13_smoke.py tests\scripts\test_phase13_smoke.py services\orchestrator\orchestrator\models.py tests\services\test_type_annotations.py`

### Audit Phase 12 Documentation Drift (2026-06-26)

#### Changed
- `make validate` now runs current-source documentation validation and a
  non-mutating OpenAPI drift check before schema/catalog/test gates.
- `scripts/export_openapi.py` now supports `--check`, which fails when committed
  OpenAPI snapshots differ from the current FastAPI apps and tells maintainers to
  regenerate the specs.
- Refreshed `docs/openapi/orchestrator.v1.json` after the new check identified
  drift from the current orchestrator app.
- Production audit check `DOC-006` now verifies Phase 12 documentation drift
  controls: current top-level docs, Codex standards, OpenAPI snapshots, and
  validation wiring.
- Added public-docstring validation for `shared_runtime/*.py` and
  `services/orchestrator/orchestrator/storage_*.py`, then documented the public
  storage/shared-runtime functions covered by that gate.
- Reconciled architecture diagrams to the live `MISSION_FLOW_V2_ENABLED=true`
  default and the current 41-agent registry, including AGENT-36-GO,
  AGENT-37-HASKELL, AGENT-38-OCAML, and AGENT-39 through AGENT-41 support
  capabilities.
- Added current metadata, validation commands, and active breaking-change
  coverage to `MIGRATION.md`.

#### Validation
- `python scripts/validate_documentation.py`
- `python scripts/export_openapi.py --check`
- `python scripts/production_review_audit.py`
- `python -m pytest -o addopts= tests\scripts\test_production_review_audit.py --basetemp .pytest-tmp`
- `python -m ruff check scripts\export_openapi.py scripts\production_review_audit.py tests\scripts\test_production_review_audit.py`

### Application Scope Cleanup and Fallback Visibility (2026-06-21)

#### Changed
- Removed the tracked `sites/thefactory-site` marketing website package from the
  application worktree so current development stays focused on Mission Control
  and runtime services.
- Mission Control chat now preserves PM feature-contract degraded/fallback
  metadata and displays a warning in the Feature Contract panel when planning
  output is fallback/degraded instead of confirmed live LLM output.

#### Notes
- The removed site was not part of the application runtime.
- A fresh app run is still required to verify PM launch behavior from `/chat`.

#### Validation
- `npm --prefix apps\mission-control run lint`
- `npm --prefix apps\mission-control run build`
- `python -m pytest tests\services\test_mission_flow_v2.py tests\services\test_runtime_unit.py -q`
- `git diff --check`

### MissionFlow V2 Clarification and Artifact Visibility Rebuild (2026-06-18)

#### Fixed
- Normal ready-path MissionFlow V2 no longer emits `MISSION_CLARIFYING`; ready missions now proceed directly from `PM_INTAKE` to `MISSION_FETCH`.
- Runtime QC skipped paths now persist `runtime_qc_report` plus `MISSION_RUNTIME_QC_SKIPPED`, making disabled TESTDATA/RQCA behavior visible in mission detail and event history.
- Mission Detail generated-output panel now fetches build artifact detail records, displays filename/storage/status/size/digest, and clarifies that generated code is database-backed unless explicitly exported.
- Runtime QC panel now displays skipped QC with the configured reason.

#### Validation
- `python -m pytest tests\services\test_mission_flow_v2.py tests\services\test_runtime_unit.py -q`
- `python -m ruff check ...`
- `npm --prefix apps\mission-control run lint`
- `npm --prefix apps\mission-control run build`
- `git diff --check`
- Full-dedicated Docker images rebuilt for orchestrator, API gateway, Mission Control, pod workers, and dedicated agents.

### Public README Development Status Correction (2026-06-18)

#### Changed
- Updated the public README to state that theFactory is still in active
  development and is not production-ready.
- Replaced production-readiness language with the current application status:
  PM/LLM routing is partially proven, but the PM chat to completed mission path
  still needs a fresh end-to-end run to `COMPLETE` with non-empty generated
  artifacts.
- Added the current highest-priority issues directly to the README so public
  readers see the active blockers before interpreting architecture sections as
  release claims.

### PM Launch Gate and Mission Control Report Fixes (2026-06-18)

#### Fixed
- **PM clarification responses could still be launched** — Mission Control now
  withholds the launchable Feature Contract when the PM route returns clarifying
  questions, preventing an operator from confirming a mission that PM already
  marked as not ready.
- **Confirmed launches still looked like drafts to mission intake** — explicit
  Feature Contract launch now compacts the PM conversation context and persists
  `user_intent: finalize_plan`, `launch_confirmed_at`, and
  `launch_source: feature-contract-confirmation` in mission metadata.
- **FastAPI validation failures surfaced as opaque 422s** — the Mission Control
  API client now converts FastAPI validation arrays into actionable messages and
  tests cover mission creation idempotency plus readable 422 errors.
- **Mission Control report findings** — the global 404 now renders inside the
  Mission Control shell; stale `/history`, `/logic-nodes`, and `/repo-import`
  paths redirect to the canonical shell routes; the header action now says `View
  Missions`; PM chat history rows now include persisted preview/timestamp
  metadata.

#### Validation
- `npm --prefix apps\mission-control run lint`
- `npm --prefix apps\mission-control test -- app/api/gateway/[...path]/route.test.ts app/lib/api-client.test.ts`
- `npm --prefix apps\mission-control run build`
- `git diff --check`
- Docker image rebuilt: `deploy-mission-control:latest`

### PM Chat Launch Confirmation Attempt (2026-06-18)

#### Changed
- `edb7846` attempts to treat proceed-style replies, including `procced` and
  `procede`, as mission launch confirmation when a Feature Contract already
  exists, instead of sending another PM/preview request.

#### Notes
- The change passed `npm --prefix apps\mission-control run lint`,
  `npm --prefix apps\mission-control run build`, and `git diff --check`, but the
  operator reported the live retest still did not work. Treat this as an
  attempted fix that needs request/response capture on the next run.
- After the failed retest, the app was stopped and rebuilt: local Mission Control
  production output plus Docker images for `orchestrator`, `api-gateway`, and
  `mission-control` were rebuilt. The stack was left stopped.

### PM Chat Context and Mission Launch Handoff (2026-06-18)

#### Fixed
- **PM chat had useful context, but mission launch lost it** — Mission Control
  now sends compact PM conversation context, decision memory, working contract,
  attachment labels, and finalize intent into PM feature-contract generation
  (`525b930`).
- **Long mission briefs were truncated before mission intake** — mission launch
  now builds the launch prompt from full user-authored messages with a larger cap
  and stores `conversation_context` plus `user_intent` in mission metadata.
  Mission-flow v2 intake forwards those fields to PM contract generation
  (`37f0779`).
- **Operations status false negative** — Mission Control operations callers now
  use gateway-accepted minimum limits instead of `0`, removing the `422` that
  mislabeled a healthy runtime as offline (`525b930`).

#### Notes
- The live Iron Meridian mission
  `mission-c228332b-4f4e-4941-8e52-eb7494627045` paused in `CLARIFYING` because
  the pre-fix prompt was truncated at `Defeat c`. Use a fresh mission after
  restart to verify the new launch path.

### PM/LLM Delegation Workflow Fixes (2026-06-17)

#### Fixed
- **PM agent / missions produced canned 1 KB stubs** — root-caused to a chain of
  LLM-delegation defects, not the data plane:
  - `LLM_PROVIDER=gemini` was overridden for OpenAI-pinned agent profiles whenever
    an OpenAI key was present, forcing `gpt-5.5` → 400 → circuit breaker → fallback
    (`4fdab0a`).
  - `providers.py` ignored Mission Control vault keys (read a non-existent package
    export); now reads `current_vault_secrets` from `.config` (`44f557f`).
  - Gemini payload used `generationConfig.thinking_level`; corrected to
    `generationConfig.thinkingConfig.thinkingLevel` (camelCase), the cause of the
    final Gemini 400 (`b6d0848`).
  - Delegation hardening (`664a5cd`): no cross-provider cascade when `LLM_PROVIDER`
    is pinned (prevents the gpt-5.5 breaker storm); deterministic PM fallback now
    flagged `degraded=True`; Gemini key sent via `x-goog-api-key` header (kept out
    of URL logs) with 4xx bodies logged for diagnosis.
- `.env` `LLM_PROVIDER` switched `openai` → `gemini`.

#### Notes
- PM feature-contract API happy path is now observed green (`source: llm`,
  `model_provider: gemini`, `model: gemini-3.5-flash`). A fresh full mission to
  COMPLETE is still required before EDCP-02+. UI surfacing of degraded mode, a
  provider preflight test, and app-driven provider/model selection remain (see
  CURRENT_TODO).

### Mission Control Vault Auth Self-Heal + Full CI Remediation (2026-06-16)

#### Fixed
- **Standalone Mission Control databases page "not authorized"** — the standalone
  UI (port 3000) sent a stale `OPERATOR-API-KEY` from the host vault, which the
  gateway rejected (401). Removed the stale vault slot and added a self-heal in the
  Next.js gateway proxy (`api/gateway/[...path]/route.ts`): on a 401/403 from a
  vault operator key it now retries with `INTERNAL_SERVICE_API_KEY`.
- **CI green again** after a multi-layer cascade of pre-existing failures:
  - Dependabot: `vite 8.0.10 → 8.0.16`, `tmp 0.2.6 → 0.2.7`.
  - E2E: 4 Playwright specs updated for the Phase 2B tabbed mission-detail layout
    (click the owning tab before asserting `hidden`-tab panels).
  - Python: `runtime.py` imports `current_vault_secrets` from
    `llm_delegation.config` (consistent with `agent_integrations.py` /
    `routes/internal.py`), fixing 7 ImportErrors.
  - Lint: ruff I001 import-block ordering in `runtime.py`.
  - Coverage: new `_llm_recommendation_for_agent` branch test restores
    `agent_integrations.py` to its 100% module threshold.
  - Release Trust: build-provenance attestation skipped on private repos (the
    feature is unavailable there) and run normally on public/org repos.

#### Known
- Historical note: `js-yaml` was later pinned to `4.3.1` (see Unreleased
  Dependabot highs). The old `≤4.1.1` medium is no longer the open finding.

### Extended Data Stores Enabled by Default (2026-06-13)

#### Changed
- **Milvus, Neo4j, and MinIO/object storage now on by default** — all three
  containers already started automatically in the base compose stack; the
  application-level integration flags now match:
  - `settings.py`: `milvus_enabled`, `neo4j_enabled`, `object_storage_enabled`
    dataclass defaults and `from_env()` fallbacks changed `False → True`.
  - `docker-compose.yaml`: `MILVUS_ENABLED` default changed `false → true`.
  - `docker-compose.dev.yaml`: removed hard `NEO4J_ENABLED: "false"` and
    `OBJECT_STORAGE_ENABLED: "false"` overrides so the dev stack now runs all
    three stores by default (same as staging/prod).
- **Documentation updated** — `README.md` data systems table, `SETTINGS_REFERENCE.md`,
  `DEVELOPER_ONBOARDING_GUIDE.md`, `ARCHITECTURE.md`, `COMPOSE_ENVIRONMENT_PROFILES.md`,
  and `IMPLEMENTATION_STATUS.md` all updated to reflect new defaults.

### Multiagent Audit — Remaining HIGH Items (2026-06-13)

#### Fixed / Resolved
- **LangGraph thread ID design clarified** (`langgraph_lifecycle.py`) — Added code comment
  explaining the stable `prefix:mission_id` format is intentional for stateful resumption
  (same mission_id must re-use the same thread to continue from the last checkpoint).
  Added DEBUG log of the thread_id for traceability. Safety relies on UUID-v4 mission IDs
  never being reused — enforced by the `missions` table PRIMARY KEY constraint.
- **Heartbeat interval mismatch guard** (`heartbeat_service.py`) — Added module-level
  warning when `AGENT_HEARTBEAT_STALE_SECONDS < 3 × AGENT_HEARTBEAT_INTERVAL_SECONDS`.
  Catches operator misconfiguration before it causes agents to appear spuriously stale
  (pod/specialist agents default to 15 s intervals vs the orchestrator's 5 s default).
- **Agent health coverage in `/health` endpoint** (`main.py`) — The `/health` response now
  includes `agents_total`, `agents_with_heartbeat`, `agents_missing_heartbeat`, and
  `agents_missing_ids`. Also logs a WARNING at health-check time for any registered agent
  with no recent heartbeat, making it visible when `agent-runtime` or `pod-worker` is down.
- **Sigma lane handler verified** (`main.py:505`) — Confirmed `handlers = {"sigma":
  _handle_sigma_knowledge_ready}` is correctly wired at startup. Handler re-checks
  PostgreSQL `is_stocked` on receipt and logs a WARNING on write/broadcast divergence.
  Removed from open issues — no code change needed.

### Multiagent System Bug Fixes (2026-06-13)

#### Fixed
- **Silent exception swallowing** — four locations where `except Exception: pass` or bare
  `except Exception:` gave operators zero visibility into failures:
  - `is_agent.py` — `_knowledge_is_indexed` and `_knowledge_is_current` now log at DEBUG
    when a storage error forces a `False` fallback (was silent, causing repeated re-indexing).
  - `dependency_absorption.py` — DEPABS LLM replacement failure now logs at WARNING with
    language/library context and returns `{"error": str(exc)}` so callers can detect it.
    Also added missing `logging` module + `LOGGER` to this file.
  - `knowledge_embeddings.py` — outer `except Exception` in `_record_embedding_usage` now
    logs at DEBUG (cost-ledger failures are non-fatal but should be observable).
  - `port_coordinator.py` — AIM extraction and specialist plan failures now log at WARNING
    with mission_id instead of silently degrading.
- **Port extraction degradation flag** — `coordinate_port_extraction()` now returns
  `"extraction_degraded": True` when either the AIM extraction or specialist plan fell
  back to an error stub, so RQCA and downstream agents know to expect reduced fidelity.

### Knowledge Lake Unit Tests (2026-06-13)

#### Added
- **`tests/services/test_knowledge_lake_unit.py`** — 37 new tests covering the entire
  `knowledge_lake.py` module (previously zero coverage): `_embedding_key_available`,
  `_semantic_search_enabled`, `is_stocked`, `index_documentation`, `_mirror_to_qdrant`,
  `query_documentation` routing, `_vector_search` (including a regression test confirming
  `content={"combined_text": concept_key}` and `task_type="RETRIEVAL_QUERY"` are passed),
  `_keyword_search`, and `get_language_context`.
- **Embeddings tests** — 5 new tests appended to `test_knowledge_embeddings_unit.py`:
  Gemini happy path, `task_type` forwarding to the Gemini API body, `RETRIEVAL_QUERY`
  correctly propagated, and `KNOWLEDGE_EMBEDDING_API_KEY` overriding both `GEMINI_API_KEY`
  and `OPENAI_API_KEY`.
- **LangGraph PgBouncer guard test** — 1 new test in `test_langgraph_lifecycle_unit.py`
  asserting that an empty `LANGGRAPH_CHECKPOINTER_POSTGRES_URL` returns False (rather than
  silently falling back to the PgBouncer URL and corrupting checkpoint state).

### Knowledge Embedding Key + Semantic Search Gate (2026-06-13)

#### Added
- **Dedicated Embedding API Key**: New `KNOWLEDGE_EMBEDDING_API_KEY` env var (wired through
  `settings.py` and `docker-compose.yaml`) lets operators use a separate API key for embedding
  calls, independent of the global `GEMINI_API_KEY` / `OPENAI_API_KEY` used for LLM generation.
  Both `_gemini_embedding` and `_openai_embedding` prefer this dedicated key when set.
- **Embedding Key Gate in Semantic Search**: `_semantic_search_enabled()` in `knowledge_lake.py`
  now also checks that a real API key is actually available (via the new dedicated key or the
  matching provider env var) before enabling Qdrant indexing. Previously it only checked provider
  name and Qdrant enabled-flag, so deterministic hash vectors were being silently written to Qdrant
  even with no provider key configured.
- **Settings UI — Knowledge Embeddings Panel**: A new "3. Knowledge Embeddings" section in the
  Settings page explains the embedding configuration, the `deterministic` compose default, the
  `KNOWLEDGE_EMBEDDING_API_KEY` env var, and how to enable real semantic search.

#### Changed
- **Qdrant Vector Size Default**: Raised `qdrant_vector_size` default from 64 to 256 in
  `settings.py` and `docker-compose.yaml`. 64 dimensions is too low for meaningful semantic
  separation between code documentation chunks; 256 is the practical floor for cosine similarity.

### PM Chat Intake & Gateway Auth Fixes (2026-06-13)

#### Added
- **Chat Session Auto-Save**: PM Agent Chat now persists the active conversation
  to `localStorage` as messages arrive (capped at `MAX_HISTORY_SESSIONS`), so a
  reload no longer loses in-progress sessions.

#### Changed
- **Resilient Contract Fallback**: When the PM feature-contract call fails and
  the builder-preview fallback also fails, the chat surfaces a combined error
  message instead of masking the original failure with the fallback error.

#### Fixed
- **Dropped Request Fields**: `createBuilderPreview` and `createPmFeatureContract`
  now normalize camelCase request fields (`viewMode`, `requestedTargetLanguage`)
  to the snake_case keys the API gateway expects. Previously the index signature
  on the request types let camelCase keys serialize silently, so the requested
  target language was discarded before reaching the backend.
- **Gateway Operator-Route Auth**: `deploy/docker-compose.yaml` now passes
  `ORCHESTRATOR_ADMIN_API_KEY`, `ORCHESTRATOR_READONLY_API_KEY`, and
  `ORCHESTRATOR_API_KEYS` to the `api-gateway` service so operator-route auth has
  the same key environment as its role map.
- **Lint Gate**: Split the aliased `redis.exceptions` import in
  `services/orchestrator/orchestrator/runtime.py` onto its own line to satisfy
  the `ruff` import-sorting rule (I001) that was failing the Lint and Test gate.

## [1.1.0] - 2026-05-23

### Enterprise Hardening & Native Windows Conversion

#### Added
- **Multi-Modal Context Ingestion**: PM Agent now accepts PDF, Word, Markdown, and PowerPoint documents. IS Agent indexes these into the Qdrant Knowledge Lake for specialist consumption.
- **Certified Specialist Army**: All 41 agents professionally grounded with industry standards (MISRA C, PEP 8/604, OWASP, etc.) and senior-level expert personas.
- **Enterprise Diagnostics**: New system_maintenance.py utility in Orchestrator for generating sanitized diagnostic bundles and full stateful database backups.
- **Native Windows Build Chain**: Configured Electron and NSIS for professional .exe installer generation with location selection, progress bars, and uninstallation support.
- **GitHub Actions Release Pipeline**: .github/workflows/release.yml for automated building, signing, and publishing of Windows releases on version tags.
- **Infrastructure Probes**: Electron app now checks for Docker availability on startup; Orchestrator health now includes Jaeger reachability.

#### Changed
- **Admin Mode Enabled**: Removed redundant Operator Key/Unlock systems. The application is now fully unlocked by default for local-first Windows usage.
- **Refactored API Gateway**: Decomposed massive create_mission route into specialized handlers; unified LLM builder previews behind a single dispatcher.
- **Security Hardening**: Integrated PII redaction middleware into the LLM delegation chain; injected strict enterprise security headers (HSTS, CSP, etc.).
- **Observability Upgrade**: Correlated OTEL trace IDs across API Gateway, Orchestrator, and database stores (Qdrant, Neo4j) for unified agent diagnostics.
- **UI Architecture**: Migrated mission detail pages from dynamic routes (/missions/[id]) to static Electron-compatible routes (/missions/detail?id=...).

#### Fixed
- **LLM Validations (CR-01)**: Updated model profiles to valid 2026 routes (gpt-5.5, gemini-3.5-flash).
- **God Function Factor (CR-02)**: Decomposed dvance_mission_lifecycle_v2 into maintainable state handlers.
- **Docker Build Integrity (H-03/H-06)**: Pinned all base image digests; resolved credsStore pull failures.
- **Database Resilience**: Fixed foreign key violations in Knowledge Lake indexing; added automatic system-mission record creation on startup.
- **Indentation & Syntax**: Resolved several critical Python syntax errors in mission_flow_v2.py and pi_gateway/main.py introduced during refactoring.

---


### Demo Mission Infrastructure (2026-05-22)

#### Added
- `scripts/run_demo_mission.py` (new, 467 lines) — end-to-end demo mission runner:
  - Pre-flight connectivity and LLM provider checks before submission
  - Submits a `BUILD_NEW` mission with a built-in prompt for Python, JavaScript, or TypeScript
  - Polls state to terminal, prints live phase progression, reports chain trace summary
  - Reports: PM Feature Contract, CEO Refined-IR Contract, generated output (with source=llm/fallback), PM Delivery Summary, FETCH result, build artifacts, generated code preview
  - Writes timestamped evidence JSON to `docs/evidence/demo_mission_<ts>.json`
  - Custom prompt via `--prompt`, language via `--language`, connectivity-only via `--dry-run`
- `docs/DEMO_MISSION_SETUP.md` (new) — step-by-step setup guide: TLS cert generation, `.env` creation, secret generation, LLM provider configuration, stack startup, result interpretation

#### Changed
- `Makefile` — added `demo`, `demo-js`, `demo-ts`, `demo-check` targets

---

### Phase 8 — FETCH Phase Completion (2026-05-22)

#### Added
- `services/orchestrator/orchestrator/knowledge_lake.py` (new, 369 lines) — Qdrant-backed semantic query layer for the Knowledge Lake:
  - `is_stocked(language)` — checks whether bootstrap docs for a language are indexed
  - `query_documentation(language, concept, top_k)` — vector similarity search with keyword-overlap fallback
  - `index_documentation(language, library, content)` — upserts a documentation chunk with deterministic embedding
  - `get_language_context(language)` — merged documentation text for prompt injection, capped at 8,000 chars
  - `broadcast_knowledge_ready(languages, mission_id)` — publishes Protocol Sigma `knowledge_ready` event to the protocol bus; fire-and-forget, never blocks mission progression
- `tests/services/test_is_agent_fetch_unit.py` (new, 465 lines) — 30 unit tests covering:
  - `detect_required_languages`: explicit target, TypeScript → js+ts expansion, source-code sniffing, unsupported language fallback
  - `run_fetch_phase`: per-language indexing, skip/error capture, result schema, storage-failure isolation, empty-language handling
  - `is_stocked`, `get_language_context`, `index_documentation`, `broadcast_knowledge_ready`, `query_documentation` — all patched offline, no Qdrant required

#### Changed
- `services/orchestrator/orchestrator/mission_flow_v2.py` — `_prepare_fetch_phase` now imports and calls `broadcast_knowledge_ready` after IS Agent indexing completes; Sigma event fires when `knowledge_ready=True` and indexed languages are non-empty

---

### Production Remediation (2026-04-17)

Executed the full 8-finding remediation plan from `docs/reviews/production-remediation-plan-2026-04-17.md`. One finding (pod-d-worker hardening) was a false positive — the service already inherits `*readonly-service-hardening` via YAML anchor.

#### Security
- **OIDC alg-confusion surface removed:** `OIDC_ALLOWED_ALGORITHMS` default flipped from `RS256,HS256` → `RS256` so a forged HS256 token signed with the JWKS public key can never be accepted (api-gateway/main.py:77).
- **Constant-time API-key compare:** `orchestrator/auth.py` now uses `_match_api_key()` with `hmac.compare_digest`; `protocol-bus-mcp/mcp_server.py:410` flipped from `!=` to `hmac.compare_digest`. Eliminates the timing-side-channel on API-key validation.
- **JWT error no longer leaks token fragments:** `api-gateway/main.py:716` logs the exception *class name* only. PyJWT's message can include decoded header/claims.
- **MCP port no longer exposed on 0.0.0.0:** `deploy/docker-compose.yaml` now uses `${MCP_HOST_BIND:-0.0.0.0}:${MCP_HOST_PORT:-8102}:8090`. Prod `.env` must set `MCP_HOST_BIND=127.0.0.1` (documented in `.env.example`).
- **LangGraph fail-open disabled in prod:** `deploy/docker-compose.prod.yaml` sets `LANGGRAPH_FAIL_OPEN: "false"` so checkpointer outages surface instead of silently masking state loss.

#### Observability
- **Structured JSON logging:** new `shared_runtime/logging_config.py` with stdlib-only `JsonFormatter` and `configure_logging(service_name)`. Gated by `LOG_FORMAT` (plain|json, default plain). Wired into all 7 services: api-gateway, orchestrator, pod-worker, audit-worker, agent-runtime, dashboard, protocol-bus-mcp. Prod overlay now sets `LOG_FORMAT: json` for every service.

#### Build
- **Base images pinned to minor+patch+OS release:** all 7 Python Dockerfiles use `python:3.11-slim-bookworm`; mission-control uses `node:22-alpine3.20`. Digest-pinning deferred (tracked in the plan doc).
- **Healthcheck URLs aligned:** 13 Dockerfile HEALTHCHECK and compose healthcheck entries flipped from `/health` to `/readyz` so liveness no longer races startup (`/readyz` is deterministically gated on upstream readiness).
- **`start_app.bat` prod parity:** default path now runs `npm run build && npm run start`; `--dev` flag falls back to `npm run dev` for local iteration.

#### Verification
- `ruff check shared_runtime services tests` → clean.
- `pytest tests` → 999 passed, 5 skipped.

---

### Settings & Vault — Offline Resilience (2026-04-16)

#### Fixed
- **Settings page: agent API key slots invisible when orchestrator offline (Critical):** `loadVaultAndAgents` previously used `Promise.all` causing both the agent-integrations fetch and the vault fetch to fail atomically when port 8100 is unreachable. Replaced with `Promise.allSettled` so the vault API loads independently. All 35 agent vault slots now appear even when the orchestrator is not running.
- **Settings page: vault table only showed 2 rows offline:** Added `STATIC_AGENT_SLOTS` constant (all 35 agents with provider/model from `config/agent_api_keys.yaml`) used as fallback when `snapshot` is null. Agent rows are now built from the live orchestrator snapshot when available, or the static roster otherwise.
- **Settings page: opaque "Failed to fetch" error:** Error banner now clearly distinguishes orchestrator-offline vs actual vault API failures. An amber warning banner reads: *"Orchestrator offline (port 8100 unreachable) — showing static agent roster. Vault keys can still be saved."*
- **Databases page: "Failed to fetch" with no context (High):** Health Overview panel previously surfaced the raw browser `TypeError` when port 8100 was unreachable. Now detects network errors specifically and shows an actionable amber banner: *"Orchestrator unreachable at port 8100. Start the Docker stack to see live database health."*
- **Vault persistence lost on every server restart (High):** No `.env.local` existed, so `MISSION_CONTROL_ADMIN_KEY` was unset and the vault fell back to ephemeral in-memory mode. Created `apps/mission-control/.env.local` with freshly generated AES-256-GCM keys (`MISSION_CONTROL_ADMIN_KEY`, `APPROVAL_HMAC_SECRET`, `MISSION_CONTROL_SESSION_SECRET`, `VAULT_ADMIN_KEY`). After a server restart the vault persists to `~/.thefactory/vault.json`.

---

### Phase 7 — Extractor Provenance and Tooling (2026-04-14)

#### Added
- `services/pod-worker/pod_worker/js_ast_extractor.py` — JS/TypeScript AST extractor using `ast_grep`/`tree-sitter` fallback; extracts functions, classes, imports with `is_async` and return-type metadata
- `services/pod-worker/pod_worker/java_ast_extractor.py` — Java AST extractor; method/class/import extraction with modifier and annotation capture
- `tests/fixtures/extractors/` — externalized fixture corpus with `python_sample.py`, `js_sample.js`, and `java_sample.java` for cross-extractor golden tests
- `tests/services/test_language_extractor_golden.py` — golden regression tests locking function/class/concept extraction output for Python, JS, and Java fixtures
- `reports/ast_vs_regex_comparison.json` — static comparison report: `PythonExtractor` (regex) vs `extract_python_ast` (AST) on Python fixture; both agree on all 6 functions and 2 classes; documents AST-exclusive (`is_async`, return types) and regex-exclusive (concept catalog, parse-resilience) capabilities
- `TestEventSchemaEquivalence` in `tests/services/test_lifecycle_interface_unit.py` — 5 new AST-inspection tests asserting identical event-emission schema across all three lifecycle engine adapters: direct `emit_state_event` call (LegacyV1), `emit_state_event_fn=` kwarg delegation (V2 + LangGraph), locked-down function signature, and canonical `EventType` membership for all inline event-type literals

#### Changed
- `ExtractedConcept` dataclass — added `extraction_method: Literal["ast", "regex"]` and `source_range: dict[str, int] | None` provenance fields
- `pod_worker/main.py` `_handle_running_mission` — LogicNode payloads now include `extraction_method` and `source_range` from `ExtractedConcept`

---

### Phase 6 — Mission Control UI Enhancements (2026-04-14)

#### Added
- **Active Runtime vs Conceptual Architecture toggle** (`agents/page.tsx`): `viewMode` state with toggle buttons in the Filters panel; Runtime mode filters agents to `heartbeat_source === "live"` (falls back to `runtime_class === "shared_worker"`); Conceptual mode shows the full 38-agent registry
- **Lifecycle engine badge** (`missions/[id]/page.tsx`): `lifecycleEngine` derived value maps `phaseDescriptor.model === "v2"` → MissionFlow V2, `routing_version.includes("langgraph")` → LangGraph, else → Legacy V1; rendered as a color-coded `.connection-chip` in Mission Signals panel
- **Audit Evidence panel** (`missions/[id]/page.tsx`): fetches `/internal/missions/{id}/audit-reports` via new `listMissionAuditReports` API client function; renders status chip, score, summary, and findings list; `.catch(() => [])` ensures page loads even on auth failure
- **Feature flag warning banners** (`agents/page.tsx`): `role="alert"` warning block in Runtime Dependencies panel; warns when `consumer_running`, `protocol_ready`, `redis_ready`, or `db_ready` are falsy; error-level banner when `db_ready` is false; info banner when `langgraph_enabled === false`

#### Changed
- `apps/mission-control/app/lib/types.ts` — added `AgentHeartbeatSource` type; added `heartbeat_age_seconds` and `heartbeat_source` to `OperationsAgentRecord`; extended `OperationsAgentsSnapshot.runtime` with `langgraph_enabled`, `langgraph_fail_open`, `langgraph_checkpointer`; added `OperationsAuditReportRecord` type
- `apps/mission-control/app/lib/api-client.ts` — added `listMissionAuditReports(missionId, limit)` function

---

### Phase 5 — Orchestrator Decomposition (2026-04-14)

#### Added
- `services/orchestrator/orchestrator/lifecycle_interface.py` — `LifecycleEngine` Protocol; `MissionFlowV2Engine`, `LangGraphEngine`, `LegacyV1Engine` adapters; `get_lifecycle_engine(settings)` factory replacing inline `if/elif/else` branch in `runtime.py`
- `services/orchestrator/orchestrator/heartbeat_service.py` — extracted `_build_non_pod_heartbeat_payloads`, `_emit_agent_telemetry_event`, `agent_heartbeat_loop`, `AGENT_HEARTBEAT_STALE_SECONDS`
- `services/orchestrator/orchestrator/review_policy.py` — extracted all review approval validation, HMAC-verification, and TTL-check logic
- `services/orchestrator/orchestrator/lifecycle_recovery.py` — extracted `_recover_inflight_lifecycle_tasks`
- `services/orchestrator/orchestrator/storage/` — 6-module façade package: `missions.py`, `agents.py`, `artifacts.py`, `knowledge.py`, `audit.py`, `scaling.py`; `storage.py` becomes a thin re-export shim for backward compatibility
- `tests/services/test_lifecycle_interface_unit.py` — 14 unit tests for `LifecycleEngine` protocol satisfaction, `get_lifecycle_engine` factory flag logic, `MissionFlowV2Engine` delegation, `LangGraphEngine` fall-through, `LegacyV1Engine` event-type regression guard

#### Changed
- `services/orchestrator/orchestrator/main.py` — reduced from **1250 to 423 lines**; retains lifespan, middleware, router wiring, and health/readyz/metrics only
- `services/orchestrator/orchestrator/models.py` — now the single source of truth for `VALID_TRANSITIONS`; duplicate copy removed from `mission_flow_v2.py`
- `tests/services/test_orchestrator_lifecycle_recovery_unit.py` — updated to import from `orchestrator.lifecycle_recovery` (moved from `main.py`)
- `tests/services/test_orchestrator_main_helpers_unit.py` — updated to import from `orchestrator.heartbeat_service`, `orchestrator.routes.internal`, and `orchestrator.routes.operations` (functions moved from `main.py`)
- `tests/services/test_orchestrator_endpoints_extra.py` — updated to import `_build_mission_chain_trace` from `orchestrator.routes.internal`

---

### Mission Control UI — Enterprise Hardening (2026-04-14)

#### Fixed
- **Scroll layout (Critical):** Shell grid container now sets `height: 100vh; overflow: hidden` and the main column sets `overflow-y: auto; height: 100vh` — eliminating the dead-space-on-scroll bug where the sticky sidebar created a phantom document scroll offset
- **Horizontal overflow (High):** Added `flex-wrap: wrap` to `.shell-header-actions`; `flex-shrink: 0; white-space: nowrap` to `.summary-list li` value spans and `.pill` badges; `overflow-x: hidden` to `.shell-main`; prevents button/badge/status text clipping at viewport edge
- **404 not-found renders in shell (High):** Moved `app/not-found.tsx` → `app/(shell)/not-found.tsx` so Next.js wraps 404 pages inside the sidebar/header shell chrome. Changed `<main>` → `<div>` to avoid duplicate landmark; demoted `<h1>` → `<h2>`
- **KPI cards blank on error (High):** Removed `{!error && ...}` guard around `.kpi-grid`; metric cards now render with `0` values when the API errors rather than disappearing entirely
- **Duplicate nav actions (Medium):** Removed redundant "New Mission / Mission Center" buttons from `dashboard/page.tsx` `PageHeader` — they already exist in the persistent shell header on every page
- **File input unstyled (Medium):** Chat page `<input type="file">` now wrapped in a styled `<label className="file-input-label">` with full dark-theme styling, hover state, and proper `:focus-within` ring; native input visually hidden but accessible
- **Root error.tsx `<main>` duplicate (Low):** Changed `app/error.tsx` wrapper from `<main>` to `<div>` for consistency with `(shell)/error.tsx`
- **Temp file removed:** Deleted `apps/mission-control/temp_extract.py` and added `temp_*.py / *.pyc / __pycache__/` to `.gitignore`

#### Added
- **Color-coded status badges (High):** Runtime Health rows in `dashboard/page.tsx` and Runtime Dependencies in `agents/page.tsx` now use existing `.connection-chip.live/.stale/.retrying` classes with `role="status"` and `aria-label` attributes instead of plain text
- **Compact PageHeader variant (Medium):** `PageHeader` component now accepts a `compact` boolean prop; renders a slim border-bottom bar (1.3rem h1, no panel chrome) on all operational pages (Agents, Chat, Missions, LogicNodes, Protocol Bus, Databases, Repo, Settings, Alerts, Builder, Performance, Projects). Home/Launch Pad keeps the full hero panel
- **Dynamic shell header title (Medium):** New `ShellHeaderMeta` client component uses `usePathname()` + `NAV_ITEMS` lookup to display the active page name in the header (e.g., "Local Runtime — Agents") instead of the hardcoded static subtitle
- **HTTPS warning in Settings (Low-Medium):** API base URL input now shows a `.warning-box` when the configured value is non-HTTPS and non-localhost
- **Actionable empty states (Medium):** "Top Mission States" (dashboard) shows "Launch your first mission →" link; Agents Grid distinguishes "no agents found" (backend link to Settings) vs "no agents match filters" (filter hint); Alerts "Active and Recent Alerts" shows "All systems operating normally" when empty

#### Changed
- **Performance page KPI grid semantic HTML:** Changed from `<div role="list"><article role="listitem">` to `<ul><li>` (correct semantic list markup); `.kpi-grid` CSS updated with `list-style: none; margin: 0; padding: 0`
- **Alerts and other pages:** Added `compact` to all PageHeader uses that were missing it (alerts, builder, performance, projects)

---

### Phase 3 (continued) — Orchestrator Decomposition (2026-03-31)

#### Added
- `services/orchestrator/orchestrator/routes/` — new routes package splitting the 2065-line `main.py` into focused modules:
  - `routes/missions.py` (147 lines) — mission CRUD and state transition routes
  - `routes/internal.py` (605 lines) — all `/internal/*` routes: pod assignment, chain trace, logicnodes, knowledge, audit reports, review approvals, build artifacts, partition results, agent heartbeat
  - `routes/operations.py` (263 lines) — all `/internal/operations/*` routes: summary, agents snapshot, events, alerts, projects
  - `routes/_deps.py` (16 lines) — shared `INTERNAL_AUTH_DEP` / `MUTATION_AUTH_DEP` Depends wrappers

#### Changed
- `services/orchestrator/orchestrator/main.py` — reduced from 2065 to 1250 lines via extraction; retains all helpers, lifespan, background tasks, middleware, health/readyz/metrics, and `app.include_router()` wiring. No functional changes.

### Phase 4 — Production Hardening (2026-03-31)

#### Changed
- `deploy/docker-compose.prod.yaml` — comprehensive production overlay: activates `PII_GUARD_MODE=redact` and `PROMPT_GUARD_MODE=block` for api-gateway and orchestrator; tightens circuit breaker to 3 failures / 60s recovery for all dedicated agent workers; reduces protocol bus backpressure limit to 5 000 and extends dedup TTL to 600s; sets `LOG_LEVEL=WARNING` across all services; adds `AUDIT_LOG_ENABLED=true`
- `.github/workflows/ci.yml` — added CycloneDX JSON SBOM generation alongside existing SPDX JSON (both formats uploaded as CI artifacts); SLSA provenance already generated via `actions/attest-build-provenance@v2`

### Phase 3 — Intelligence Layer Upgrade (2026-03-31)

#### Added
- `services/pod-worker/pod_worker/ast_extractor.py` — AST-based Python extraction using the built-in `ast` module; provides `AstFunctionInfo`, `AstClassInfo`, `AstImportInfo`, and `AstExtractionResult` with accurate function/class/import detection, type annotation extraction, decorator capture, and docstring harvesting; graceful fallback on SyntaxError
- `tests/services/test_ast_extractor.py` — 36 unit tests covering function/class/import extraction, async detection, decorator capture, edge cases, and frozen-dataclass immutability
- `tests/services/test_circuit_breaker.py` — 18 unit tests for the CLOSED→OPEN→HALF-OPEN circuit breaker state machine in agent-runtime
- `tests/services/test_protocol_bus_dedup.py` — 8 integration tests for message deduplication (Redis SET NX EX on `correlation_id`) and backpressure (503 + `Retry-After: 5` when queue > limit), including graceful-degradation coverage

#### Changed
- `services/agent-runtime/agent_runtime/main.py` — added `_CircuitBreaker` class (CLOSED/OPEN/HALF states, configurable `CIRCUIT_FAILURE_THRESHOLD` and `CIRCUIT_RECOVERY_SECONDS`); integrated into `_request()` to fail-fast when orchestrator is unreachable; added `AGENT_CIRCUIT_OPEN` Prometheus counter
- `services/protocol-bus-mcp/protocol_bus/mcp_server.py` — added message deduplication via Redis SET NX EX keyed on `correlation_id` (idempotent 200 response with `"deduplicated": true`); added backpressure check via `xlen` against `BACKPRESSURE_QUEUE_LIMIT` (default 10 000) with `Retry-After: 5` header; added `MESSAGES_DEDUPLICATED` Prometheus counter

### Phase 2 — Security Hardening (2026-03-31)

#### Added
- `shared_runtime/pii_guard.py` — PII detection and redaction module; patterns for SSN, credit card, email, phone (US + intl), JWT tokens, hex/base64 API keys, password KV pairs, IP addresses; overlap-aware deduplication; `detect_pii`, `redact_pii`, `has_pii`, `scan_dict_for_pii`, `safe_context_json_redact`
- `shared_runtime/prompt_guard.py` — prompt injection detection and sanitization; patterns for system-tag delimiter smuggling, INST-tag injection, human-turn injection, role override, jailbreak keywords, agent-ID injection, prompt extraction, and base64 content; `check_prompt` returns `InjectionResult` with risk level; `sanitize_prompt` strips known attack vectors
- `tests/services/test_pii_guard.py` — 22 unit tests for all PII detection, redaction, and dict-scanning paths
- `tests/services/test_prompt_guard.py` — 17 unit tests covering all injection patterns, sanitization, and risk-level escalation
- `apps/mission-control/e2e/mission-control-extended.spec.ts` — 13 Playwright E2E tests covering mission failure path, full v2 lifecycle, vault/settings, agents grid, protocol bus monitor, accessibility, and databases page
- `tests/eval/golden_delegation_cases.json` — expanded from 6 to 30 golden delegation cases including all language specialists, 6 adversarial injection cases, and 3 regression/isolation cases
- `docs/runbooks/dr_validation_runbook.md` — DR drill runbook for PostgreSQL backup/restore, full cold-start, orchestrator failure + LangGraph checkpoint recovery, and Redis stream recovery

#### Changed
- `shared_runtime/protocol.py` — added `ReplayDetectedError`, in-process `_InProcessReplayGuard` with lazy-eviction TTL, and `check_replay()` public function for event replay detection
- `services/api-gateway/api_gateway/main.py` — added structured audit log middleware emitting `{audit, method, path, status, duration_ms, trace_id, client_ip_hash}` as structured JSON on every request
- `apps/mission-control/app/api/review/approve/route.ts` — HMAC-SHA256 signature on approval records; `issued_at` / `expires_at` / `hmac_digest` fields sent to orchestrator; configurable `APPROVAL_HMAC_SECRET` and `APPROVAL_TTL_SECONDS`
- `.env.example` — added `APPROVAL_HMAC_SECRET`, `APPROVAL_TTL_SECONDS`, `PII_GUARD_MODE`, `PROMPT_GUARD_MODE`

### Phase 0 — Secret Hygiene & Supply Chain Baseline (2026-03-31)

#### Added
- `.gitleaks.toml` — custom gitleaks config with theFactory-specific API key patterns and CHANGE_ME allowlist
- `.pre-commit-config.yaml` — pre-commit hooks: gitleaks (staged secret scan), ruff lint+format, YAML/JSON validation, large-file guard, private-key detection, no-commit-to-main
- `scripts/rotate_secrets.sh` — secret rotation helper: generates 32-char hex keys for all rotatable env vars, validates .env.example is clean, checks git history via gitleaks
- `shared_runtime/agent_keys.py` — Shannon entropy validation (`validate_key_strength`) and structured key-access logging; keys below 16 chars or 3.0 bits/char emit warnings

#### Changed
- `.github/workflows/security.yml` — added Python + Node license scanning (blocks GPL/AGPL in transitive deps), hardened gitleaks to full history scan with custom `.gitleaks.toml`, added `.env.example` real-secret verification step

### Added
- Documentation governance and archive package:
  - canonical documentation standard in `docs/DOCUMENTATION_STANDARDS.md`
  - canonical data-flow coverage in `docs/ARCHITECTURE_DATA_FLOWS.md`
  - developer and operator guides in `docs/DEVELOPER_GUIDE.md` and `docs/user/OPERATOR_GUIDE.md`
  - archive index in `docs/archive/README.md`
  - repository-tree generator in `scripts/generate_build_map.py` with generated output in `docs/REPOSITORY_BUILD_MAP_2026-03-29.md`
  - documentation maintenance tooling:
    - `scripts/normalize_document_headers.py`
    - `scripts/validate_documentation.py`
- Strategic and mission-flow governance ADR package:
  - `docs/ADR_STRATEGIC_DEFERRED_SCOPE_DECISIONS_2026-03-08.md`
  - `docs/ADR_V2_MISSION_FLOW_ADOPTION_DESIGN_2026-03-08.md`
- Dedicated-agent canary rollout qualification tooling:
  - `scripts/dedicated_agent_canary_rollout.py`
  - `scripts/dedicated_agent_canary_rollout.ps1`
  - `tests/scripts/test_dedicated_agent_canary_rollout.py`
  - `docs/runbooks/dedicated_agent_canary_runbook.md`
  - `docs/evidence/phase37_strategy_auth_canary_2026-03-08.md`
- Qualification matrix automation tooling:
  - `scripts/operator_route_auth_matrix_qualification.py`
  - `scripts/operator_route_auth_matrix_qualification.ps1`
  - `scripts/dedicated_agent_canary_trend.py`
  - `scripts/dedicated_agent_canary_trend.ps1`
  - `scripts/langgraph_v2_prototype_matrix.py`
  - `scripts/langgraph_v2_prototype_matrix.ps1`
  - script unit coverage:
    - `tests/scripts/test_operator_route_auth_matrix_qualification.py`
    - `tests/scripts/test_dedicated_agent_canary_trend.py`
    - `tests/scripts/test_langgraph_v2_prototype_matrix.py`
  - runbook/evidence:
    - `docs/runbooks/qualification_matrix_runbook.md`
    - `docs/evidence/phase38_qualification_matrix_automation_2026-03-08.md`
    - `docs/evidence/operator_route_oidc_matrix_2026-03-08.json`
    - `docs/evidence/dedicated_agent_canary_trend_2026-03-08.json`
    - `docs/evidence/langgraph_v2_prototype_matrix_2026-03-08.json`
- LangGraph LLM node-depth wiring package:
  - pod-manager and specialist provider-backed delegation/planning calls in
    `services/orchestrator/orchestrator/llm_delegation.py`
  - specialist planning LangGraph node and chain event wiring in
    `services/orchestrator/orchestrator/langgraph_lifecycle.py`
  - unit coverage updates:
    - `tests/services/test_llm_delegation_unit.py`
    - `tests/services/test_langgraph_lifecycle_unit.py`
  - validation evidence:
    - `docs/evidence/phase39_llm_node_wiring_hardening_2026-03-08.md`
- Tracing entrypoint wiring regression test:
  - `tests/services/test_tracing_wiring_unit.py`
- Mission-flow runtime enforcement package:
  - canonical PM intake normalization and routing metadata at gateway intake
  - orchestrator chain trace persistence and endpoints for per-mission PM -> CEO -> pod/specialist visibility
  - LangGraph CEO delegation engine with provider-aware LLM calls plus deterministic fallback routing
  - completion-integrity guardrails preventing `COMPLETE` without required execution artifacts
- Mission artifact qualification tooling:
  - `scripts/mission_artifact_qualification.py`
  - `scripts/mission_artifact_qualification.ps1`
  - `tests/scripts/test_mission_artifact_qualification.py`
  - evidence artifacts for both shared and dedicated profiles:
    - `docs/evidence/mission_artifact_qualification_shared_2026-03-08.json`
    - `docs/evidence/mission_artifact_qualification_dedicated_2026-03-08.json`
- Mission-flow status ADR and phase evidence/docs:
  - `docs/ADR_MISSION_FLOW_V2_STATUS_2026-03-08.md`
  - `docs/evidence/phase35_mission_artifact_runtime_integrity_validation_2026-03-08.md`
- Additional distributed tracing wiring modules:
  - `services/pod-worker/pod_worker/tracing.py`
  - `services/audit-worker/audit_worker/tracing.py`
  - `services/protocol-bus-mcp/protocol_bus/tracing.py`
  - `services/dashboard/dashboard/tracing.py`
- Mission Control token sync helper for container-safe styling:
  - `apps/mission-control/scripts/sync-design-tokens.mjs`
  - generated `apps/mission-control/app/generated-tokens.css`

- Frontend Style Guide compliance pass:
  - Typography: `layout.tsx` updated to use Style Guide-specified `Inter` (display) and `JetBrains_Mono` (code) fonts.
  - Dark mode: `globals.css` rewritten with 31-token CSS variable system — SLATE `#0F172A` background, Refinery Violet `#8B5CF6` accent, SLATE-400 muted text, SLATE-700 borders throughout.
  - Reconnect banner: new `components/reconnect-banner.tsx` — accessible `role="alert"` component with retrying/stale states, pre-wired into shell layout ready for SSE connection state.
  - Responsive breakpoints: `globals.css` now includes 1440px (wide desktop) and 1024px (standard desktop) breakpoints per Frontend Design §12.
  - Safari: `-webkit-backdrop-filter` added alongside `backdrop-filter` on shell header.
  - Evidence: `docs/evidence/frontend_style_guide_compliance_2026-03-03.md`

- Pod A/B/C/D language extraction engine:
  - `concept_catalog.py`: 232 regex patterns across 16 routable languages (DYN/SYS/ENT/MATH concept IDs)
  - `language_extractor.py`: base class + 16 per-language extractors (Python, JS/TS, Ruby, PHP, C, C++, Rust, Zig, Java, C#, Scala, Kotlin, MATLAB, R, Julia, Mathematica)
  - Pod-worker `main.py`: wired extraction into `_handle_running_mission` — creates per-concept LogicNodes with confidence scores and source evidence
  - Prometheus metrics: `pod_worker_concepts_extracted_total`, `pod_worker_extraction_latency_seconds`
  - Tests: 38 new tests (extractor accuracy + catalog validation), 32 existing tests pass with no regressions
  - Evidence: `docs/evidence/pod_language_extraction_2026-03-03.md`

- Versioned orchestrator migration framework:
  - `services/orchestrator/orchestrator/migrations.py`
  - `services/orchestrator/orchestrator/migrations/V001_initial_runtime_schema.sql`
  - checksum-tracked `schema_migrations` table enforcement
- Mission Control frontend unit test baseline:
  - Vitest + jsdom test tooling in `apps/mission-control`
  - initial API client tests in `apps/mission-control/app/lib/api-client.test.ts`
- Release trust and promotion controls:
  - promotion policy in `deploy/promotion-policy.json`
  - policy evaluator in `scripts/promotion_gate.py`
  - CI release-trust job with provenance attestation and verification
  - release trust documentation in `docs/RELEASE_TRUST_PROMOTION_GATE.md`
- Long-duration reliability qualification tooling:
  - `scripts/reliability_qualification.py`
  - `scripts/reliability_qualification.ps1`
  - baseline evidence in `docs/evidence/reliability_qualification_baseline_2026-03-03.json`
  - reliability runbook in `docs/LONG_DURATION_RELIABILITY_QUALIFICATION.md`
- Mission Control e2e regression tooling:
  - Playwright config in `apps/mission-control/playwright.config.ts`
  - critical-path e2e suite in `apps/mission-control/e2e/mission-control.spec.ts`
- Protocol Bus MCP service (`services/protocol-bus-mcp`) with:
  - six-protocol payload validation (alpha/beta/delta/sigma/omega/rho)
  - `/send`, `/health`, `/readyz`, `/metrics`, and `/dlq` endpoints
  - payload size enforcement and sender identity checks
- Infrastructure hardening updates in `deploy/docker-compose.yaml`:
  - restart policies, log rotation, healthchecks, resource controls
  - dedicated `hgr-network`
  - optional extended data plane services (MinIO/Milvus profile)
  - Jaeger and protocol-bus-mcp service definitions
- Redis runtime config at `deploy/redis/redis.conf`.
- Worker metrics endpoints in pod-worker and audit-worker.
- Worker readiness endpoints:
  - `services/pod-worker`: `/readyz`
  - `services/audit-worker`: `/readyz`
- Monitoring scrape and alert expansions for MCP and workers.
- New governance and onboarding docs:
  - `docs/DATA_CLASSIFICATION_POLICY.md`
  - `docs/DEVELOPER_ONBOARDING_GUIDE.md`
  - `docs/API_INTEGRATION_GUIDE.md`
  - `docs/runbooks/protocol_bus_incident_runbook.md`
- Core coverage validation utility:
  - `scripts/check_coverage_thresholds.py`
- Core agent/runtime test suite expansion:
  - `tests/services/test_agent_core_unit.py`
  - targeted branch tests for protocol/runtime, protocol-bus, pod-worker, and audit-worker paths
- Testing policy documentation:
  - `docs/TESTING_QUALITY_GATES.md`
- Qdrant knowledge integration baseline:
  - `services/orchestrator/orchestrator/qdrant_store.py`
  - `tests/services/test_qdrant_store_unit.py`
  - phase evidence in `docs/evidence/phase16_data_system_activation_validation_2026-03-03.md`
- Neo4j optional graph integration baseline:
  - `services/orchestrator/orchestrator/neo4j_store.py`
  - `tests/services/test_neo4j_store_unit.py`
  - phase evidence in `docs/evidence/phase17_neo4j_feature_flag_validation_2026-03-03.md`
- Object-storage retention/legal-hold baseline:
  - `services/orchestrator/orchestrator/object_store.py`
  - `tests/services/test_object_store_unit.py`
  - phase evidence in `docs/evidence/phase18_object_storage_validation_2026-03-03.md`
- Post-Phase-18 planning refresh:
  - `docs/UPDATED_PHASE_PLAN_2026-03-03.md`
- Mission Control live transport baseline:
  - API Gateway SSE endpoint `GET /v1/stream/state` with mission filtering, keepalive, and `Last-Event-ID` resume support
  - frontend EventSource transport integration for mission detail, Protocol Bus, and agent operations views
  - `tests/services/test_api_gateway_live_stream_unit.py`
  - phase evidence in `docs/evidence/phase27_mission_control_live_transport_validation_2026-03-04.md`
- Smelt-cycle runtime reconciliation baseline:
  - deterministic lifecycle checkpoint events `MISSION_GATING` and `MISSION_FUSION`
  - canonical phase mapping policy in `docs/SMELT_CYCLE_RUNTIME_MAPPING_2026-03-04.md`
  - frontend mapping helper/tests in `apps/mission-control/app/lib/smelt-cycle.ts` and `smelt-cycle.test.ts`
  - phase evidence in `docs/evidence/phase28_smelt_cycle_runtime_reconciliation_validation_2026-03-04.md`
- Phase 29 decision package:
  - topology ADR in `docs/ADR_35_AGENT_RUNTIME_TOPOLOGY_2026-03-04.md`
  - security-model ADR in `docs/ADR_SECURITY_MODEL_API_KEY_VS_OIDC_2026-03-04.md`
  - decision validation evidence in `docs/evidence/phase29_topology_and_security_adr_validation_2026-03-04.md`
- Phase 30 ADR execution baseline:
  - gateway auth mode controls (`AUTH_MODE=api_key|hybrid|oidc`) with OIDC bearer validation path for mutation endpoint authorization
  - dedicated topology compose scaffolding profile (`--profile dedicated-agents`)
  - auth-mode regression suite `tests/services/test_api_gateway_auth_mode_unit.py`
  - validation evidence in `docs/evidence/phase30_auth_mode_and_dedicated_profile_validation_2026-03-04.md`
- Phase 31 dedicated-agent binding scheduler enforcement:
  - pod-worker runtime now enforces `AGENT_BINDING` policy for dedicated workers
  - mission agent resolution supports payload fields, payload metadata, and orchestrator mission metadata fallback
  - new metric `pod_worker_binding_skips_total{pod_name,reason}` and `/health` visibility for active bindings
  - regression coverage updates in `tests/services/test_pod_worker_unit.py` and `tests/services/test_runtime_unit.py`
  - validation evidence in `docs/evidence/phase31_dedicated_agent_binding_scheduler_validation_2026-03-04.md`
- Phase 32 optional data-plane observability and SLO controls:
  - added optional adapter metrics for Neo4j/object-storage readiness, operations, and mirror writes
  - added mirror-write telemetry in orchestrator routes for Neo4j/object-storage paths
  - added Prometheus alert rules and Grafana panels for optional data-plane readiness, error-rate, and p95 latency
  - added incident runbook `docs/runbooks/optional_data_plane_incident_runbook.md`
  - validation evidence in `docs/evidence/phase32_optional_data_plane_observability_validation_2026-03-04.md`
- Phase 33 extended data-plane live qualification:
  - added live integration suite `tests/services/test_live_extended_data_plane_integration.py`
  - added skip-safe disruption/recovery qualification flow for temporary Neo4j/MinIO outages
  - added `make test-live-extended` for local execution
  - validation evidence in `docs/evidence/phase33_extended_data_plane_live_qualification_validation_2026-03-04.md`

### Changed
- API Gateway OIDC policy now extends to operator telemetry routes and live stream route:
  - `/v1/operations/*`
  - `/v1/stream/state`
  - new auth controls: `OIDC_OPERATOR_ROLE`, `OIDC_ENFORCE_OPERATOR_ROUTES`
- Production audit coverage expanded to `14/14` checks with compliance evidence mapping control (`GRC-012`).
- Mission Control now imports generated local token CSS and syncs tokens during `dev`/`build`.
- Docker runtime stack rebuilt and validated with Redis TLS port wiring and updated mission-flow enforcement paths.
- Word-doc audit backlog and phase plan documentation updated to mark phase-35 artifact integrity validation complete.
- Makefile now exposes recurring qualification targets:
  - `make oidc-matrix`
  - `make dedicated-canary-trend`
  - `make langgraph-v2-prototype`
- Compose shared service baseline now enforces `security_opt: [no-new-privileges:true]`.

- `.env.example` expanded with Redis password, MCP, MinIO, Milvus, Jaeger, and per-worker service key variables.
- `deploy/docker-compose.yaml` healthchecks migrated from `wget` to runtime-native probes (`python`/`node`) for slim images.
- `scripts/debug_sweep.ps1` expanded to validate MCP (`/health`, `/readyz`, `/metrics`) in addition to core services.
- Worker and MCP shutdown paths hardened for both async and sync Redis client close semantics.
- `docs/DOCUMENTATION_INDEX.md` updated with new operations/compliance docs.
- `Makefile` and `.github/workflows/ci.yml` now enforce 100% coverage for core multi-agent communication/runtime modules while preserving global `>= 80%` coverage.
- `services/orchestrator/orchestrator/storage.py` now applies versioned SQL migrations instead of inline table DDL.
- Added migration unit coverage in `tests/services/test_migrations_unit.py` and updated schema bootstrap tests.
- `.github/workflows/ci.yml` now runs Mission Control `npm run lint` and `npm run test` as part of CI validation.
- `Makefile` now exposes `make test-ui` for Mission Control lint/test execution.
- `README.md` now explicitly distinguishes Mission Control Docker host port (`3100`) from direct Next.js dev port (`3000`).
- Added operational script unit tests in `tests/scripts/test_production_review_audit.py`.
- Added performance-smoke script unit tests in `tests/scripts/test_perf_smoke.py`.
- Added promotion gate unit tests in `tests/scripts/test_promotion_gate.py`.
- `scripts/production_review_audit.py` now includes critical check `REL-001` for release trust controls.
- `scripts/production_review_audit.py` now includes reliability evidence check `PERF-010`.
- `scripts/production_review_audit.py` now includes Mission Control e2e gate check `UI-011`.
- `Makefile` now exposes `make promotion-gate` for local policy evaluation.
- `Makefile` now exposes `make reliability` for sustained-load qualification.
- `Makefile` now exposes `make test-ui-e2e` for Mission Control Playwright execution.
- `.github/workflows/ci.yml` now runs Mission Control Playwright e2e tests with Chromium install.
- Orchestrator internal knowledge endpoints now mirror to and retrieve from Qdrant (with PostgreSQL fallback), and runtime readiness payloads now include Qdrant dependency state.
- `.env.example` and `deploy/docker-compose.yaml` now expose Qdrant runtime controls (`QDRANT_ENABLED`, `QDRANT_COLLECTION`, `QDRANT_VECTOR_SIZE`, `QDRANT_TIMEOUT_SECONDS`, `QDRANT_API_KEY`).
- Orchestrator now supports feature-flagged Neo4j graph mirroring/query paths with readiness reporting, plus gateway route `GET /v1/missions/{mission_id}/knowledge-graph`.
- `.env.example` and `deploy/docker-compose.yaml` now expose `NEO4J_*` runtime controls and optional profiled Neo4j service wiring.
- Orchestrator now supports feature-flagged object-storage audit-artifact mirroring/listing with retention/legal-hold policy metadata and gateway route `GET /v1/missions/{mission_id}/audit-artifacts`.
- `.env.example` and `deploy/docker-compose.yaml` now expose `OBJECT_STORAGE_*` runtime controls; orchestrator requirements now include `boto3` for S3-compatible adapters.
- Canonical planning docs refreshed to align with current baseline and identify next execution phases after optional data-plane activation.
- `deploy/docker-compose.yaml` extended data-plane MinIO image tag updated to a valid release (`RELEASE.2025-09-07T16-13-09Z`) and MinIO healthcheck now uses `curl` (runtime-available) instead of `wget`.
- `Makefile` now exposes `make test-live-extended` for optional Neo4j/MinIO live qualification.
