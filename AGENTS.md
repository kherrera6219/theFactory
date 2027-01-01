# AGENTS.md — theFactory / Holy Grail Refinery (HGR)

> Read this file fully before touching any file. When docs and code disagree, code is truth.
> Last validated: 2026-12-30 (`v3.1.1`). **Shipped `v3.1.1` — Five-Phase Hardening on `v3.1.0` Local-First Internal Coding Company (7 Additive Pillars + `V001`–`V021`):** Built 100% additively on `v3.0.0` with zero lost capabilities and zero weakened security/quality gates: Stage 0 (`aa7627ea`: `api_gateway/routers/registry.py`, modular 4-locale `i18n-catalogs/{en,es,fr,ar}.ts`, worktree `.git` exclude support, 16 additive `EventType`s + opt-in feature flags); Pillar 1 (`c8870389`, `V018`: bare-hub local Git binding & gated host branch push); Pillar 2 (`c8870389`, `V018`: CEO Sprint Board, parallel `git worktree` squads, shared-by-manifest dep cache & serialized merge queue); Pillar 3 (`b02b96b7`, `V019`: contract-locked full-stack Epics & hardened `sandbox_runner_compose.py`); Pillar 4 (`b02b96b7`, `V019`: CTO inline PR diff review/repair & sandbox-safe Live Preview picker/Playwright recorder); Pillar 5 (`d7768b01`: `workspace.edit_hunks`, 20-language `tree-sitter` + delta-sync indexer & `sandbox.diagnostics`); Pillar 6 (`d7768b01`: Neo4j `CodeModule` DeepWiki, Pod E Business-Rule Atlas, safe `AGENTS.md` staging & postmortem House Playbooks); and Pillar 7 (`9b4ff3b0`, `V020`: CFO-capped Night Shift, Executive Decision Inbox, `company-lite` Compose overlay + `local_artifact_store.py` & Electron `RuntimeProvider`). Followed by **Phases 1–5 Remediation**: Phase 1 (`c5e91d53`, security & isolation: tenant ABAC in `routes/_deps.py`, strict `RepoBindingSyncBody`, gateway proxy `redirect: "manual"`/`session.role`/header stripping/path decode/SSE timeout, `DEPENDENCY_PROVISIONER_API_KEY`, prod `SANDBOX_RUNNER_API_KEY:?` & `MISSION_VAULT_ENCRYPTION_KEY:?`, `GIT_BRIDGE_ALLOWED_ROOTS` + async `execFile`, fail-closed Night Shift HMAC); Phase 2 (`6748d518`, data/migrations/AI: transactional `migrations.py` with `-- notx`, additive `V021_v310_integrity_indexes_and_constraints.sql` `NUMERIC(12,6)`/FKs/CHECKs/`BEFORE TRUNCATE`/JSONB expression indexes, `upsert_audit_report` `DO NOTHING` + re-select, GDPR DSAR `V018`–`V020` + `.artifact-store/`, Neo4j/Milvus/Qdrant backups + `--seed-canary` DR drill, atomic WAL `archive_command`, DeepWiki/Postmortem `MissionRecord` fixes, `knowledge_lake_scope.py`, `check_prompt`/`redact_pii` on KL writes, primary-read cost ledger & AI safety gates); Phase 3 (`b45035fc`, reliability/recovery/locks: intake PEL/DLQ isolation `runtime_intake_helpers.py`, delayed terminal marker/vault deletion, OS advisory git locks `fcntl.flock`/`msvcrt.locking` + `KeyedThreadLockPool`, unified `lifecycle.py` block recorders, atomic `support_delta_verdicts`, non-blocking Redis breaker snapshot cache, sprint dispatch event-loop/rollback/lease, `DOCKER_PROXY_ALLOW_NETWORKS` + orphan network reaper, fail-closed Epic E2E/`BLOCKED` deadlock fix/`persist_intake_mission`, rebased Merge Queue + lease renewal/stale recovery, CTO review verdict/lock/rollback, Night Shift real `record_support_agent_action` signature/exception `spent_usd`/leader lease/atomic proposal claim/`POST /missions/{id}/push-local-branch/confirm` split audit); Phase 4 (`6d7994f4`, UX/a11y: `NightShiftConsolePane.tsx` in `/alerts?tab=nightshift`, HTTP `409` notices in `SprintBoardView.tsx`/`MergeQueuePanel.tsx`/`ProjectEpicsTab.tsx`, inline approval confirmation & removed hardcoded `decided_by` in `DecisionInboxPanel.tsx`/`ExecutiveDecisionInboxCard.tsx`, read-only `RuntimeEnginePanel.tsx`, `/projects` `try/catch`+`useConfirm`+`?tab=`+keyboard rows, `RepoRulesSuggestionBanner.tsx` honesty, focus traps + 20 languages in `PushLocalBranchModal.tsx`/`SprintPlannerModal.tsx`, RFC 9457 `parseError`, 60s SSE recovery probe, Command Palette `v3.1.0` deep links, `setup-wizard.html` fixes, +4 Pillar 4 UI unit suites); and Phase 5 (pending commit, obs/perf/CI: `metrics_v310.py`, `structured_logging.py` `project_id`/`sprint_id`/`epic_id`, Promtail `correlation_id`/`agent_id`, Grafana `mission-lifecycle.json` `"prometheus"` UID, batched `git cat-file --batch` + 25 MB cap in `deepwiki_atlas.py`, streaming `workspace_archive.py`/`local_artifact_store.py`, cached `indexer_treesitter.py` parser lookups, **+33** CI `--module-threshold` floors → **115**, **14** mutation targets, **+18** UI components in `vitest.config.mts`, `create_autospec` hardening in `test_pillar{3,4}`, `e2e/v310-coding-company.spec.ts`). Live `v3.1.0` gates: **3,939** pytest passed (`9` skipped, `0` failed; **93.13%** L / **81.76%** B / **90.48%** M, **8/8** packages, **115/115** CI module floors passing), **14** mutation targets (`scripts/run_mutation_check.py`), **783** Vitest tests (**129** files; **91.49%** stmts / **80.57%** branch / **92.92%** funcs / **92.93%** lines), **53/53** Playwright E2E tests (including `e2e/v310-coding-company.spec.ts` WCAG 2.1 AA checks), **341** service/shared `mypy = 0`, `ruff = 0`, Mission Control ESLint/TSC (`0` errors/warnings), `production_review_audit.py` **23/23**. Migrations: `V001`–`V021`. Previously (`v3.0.0`, PRs #824–#827, #844–#847): Landed all 7 remediation domains plus legacy test sync: Mission Control distributed Redis session revocation across 16 routes, fail-closed vault with AES-GCM `slotId` AAD, shared TOTP replay, trusted-proxy IP gating, Electron IPC origin checks, CTA banner replacing surprise QC auto-redirect, `SkeletonLoader`/`ErrorRecoveryCard` adoption, server-side review receipts, and Next.js `standalone` Docker (`#824`); Orchestrator pipeline real vendored `entrypoint_sweep.py` images, `AgentDefinition.execution_mode`, runtime `RoleContract` enforcement, blocking `AGENT-60-VALIDATOR`, `architecture_blueprint.v1`, rollback-safe RQCA/polish pipelines, and fail-closed security QC (`#825`); GDPR Art. 15/17/20 DSAR correctness, `V017` PostgreSQL audit-table immutability triggers with `CHAIN_PRUNE_ANCHOR`, primary-only recovery reads, `list_missions_summary`, tenant-partitioned Knowledge Lake lessons, and fail-closed embeddings (`#826`); `/readyz` optional-store decoupling, resilient intake/bus consumers, bounded graceful shutdown, fail-closed tenant ABAC, admin-only DSAR erasure, pooled async `sandbox-runner` with age/state-gated orphan reaper, 6-ecosystem `dependency-provisioner` allowlists, and tempdir `workspace_git` locking (`#827`, `#847`); LLM `current_data_classification` sovereignty enforcement, system+user prompt redaction, recursive tool-result scrubbing, breaker-poisoning isolation, pooled `llm_cost_ledger`, multi-version `prompt_registry` rollback, pinned HTTPS MCP/research egress, and 20-language behavioral cassettes (`#844`); gateway caller-identity propagation, tenant-filtered SSE, async Redis JWT revocation, intake `PII_GUARD_MODE`, bounded idempotency, Protocol Bus auth/size/HMAC hardening, resilient workers, and `shared_runtime` crypto/redaction/vault-envelope hardening (`#845`); and production Compose mTLS/WAL archiving, complete Helm templates (`sandbox-runner`, `dependency-provisioner`, `protocol-bus-mcp`, `audit-retention-cronjob`), Loki↔Jaeger correlation, ECDSA-signed compliance bundles, and 10-target mutation checks (`#846`). Live `v3.0.0` gates: **3,772** pytest passed (`9` skipped, `0` failed; **93.20%** L / **82.08%** B / **90.59%** M, **8/8** packages, **82/82** CI module floors passing), **688** Vitest tests (**101** files, **94.52%** L / **84.40%** B / **93.23%** stmts / **96.18%** funcs), **49** Playwright E2E tests (**18** WCAG 2.1 AA routes), **298** service/shared `mypy = 0`, `ruff = 0`, `validate_helm_chart.py` PASS (`0` findings), `production_review_audit.py` **23/23**. Previously (`v2.9.0`): Completed **Phases 1–6 enterprise hardening**: zero-trust OIDC/JWT + RBAC/ABAC + token revocation + TOTP MFA + CSP reporting + mTLS/rotation checks (`91d266b8`, `d715a7f9`), Redis distributed leases + read-replica routing + PITR/DR drill + shared Mission Control state (`7c61577a`), RFC 9457 + cursor pagination + universal idempotency + OpenAPI contract verifier (`164797b9`), W3C trace propagation across Redis Streams/ProtocolBus/`sandbox-runner` + SRE Grafana dashboards + burn-rate SLOs + Helm PSS/canary/ExternalSecrets validator (`ffcfbec4`), 4-locale `en`/`es`/`fr`/`ar` i18n/RTL switcher + skeleton/error-recovery + Lighthouse CI `>= 95` + keyboard/RTL/reduced-motion E2E matrix (`eee9378e`), and chaos resilience suite + AST mutation gate `>= 80%` (`24/30`) + sustained load harness + `scripts/export_compliance_bundle.py` (`409c69df`). Closed **GitHub Security/CodeQL alerts (`52781c92`, `a19f4c3f`; 1,773 → 0 target, 0 Dependabot alerts)**, unified `_gemini_key_fingerprint()` domain-separated HMAC-SHA256 cache-key generation, upgraded `sandbox-browser` to digest-pinned `playwright:v1.66.1-noble` + `esbuild@0.28.2` with runtime `npm`/`npx` removed and offline OS SARIF routed to CI artifacts while all 7 production service images stay blocking + SARIF-uploaded (`0` alerts). Live `v2.9.0` gates: **3,530** pytest passed (`9` skipped; **93.42%** L / **82.48%** B / **90.81%** M, **8/8** packages, **82/82** module floors `>= 80%`, CI `85/80/85`), **642** Vitest tests (**94** files, **94.73%** L / **83.92%** B / **93.35%** stmts / **97.32%** funcs), **49** Playwright E2E tests (**18** WCAG 2.1 AA routes + keyboard/RTL/reduced-motion), Lighthouse CI `>= 95`, **293** service/shared + script `mypy = 0`, `production_review_audit.py` **23/23**. Previously (`v2.8.0`, `46403383`, plus CI/refactor/polish `838cddc2`, `92f322fe`, `c4dc5066`): **Full-stack Security, Error-Handling & Code-Standards hardening release — default-deny Moby-derived `deploy/sandbox-seccomp.json` allowlist (default-on on `sandbox-runner`, `clone3` `ENOSYS`), fail-closed sandbox mount containment + `validate_sandbox_base_image` + `SANDBOX_ALLOW_IMAGE_PULL=false`, `provisioner-net` isolation + sanitized PM env + manifest/`.npmrc`/`package-lock.json` hardening + wheel zip-bomb cap, `workspace_git.py` root allowlist/SSRF/`http.followRedirects=false` + `allow_file_uri=False`, per-request nonce CSP (`proxy.ts` + explicit `force-dynamic` `app/layout.tsx`, zero `'unsafe-inline'`/`'unsafe-eval'` in prod `script-src`), Live Preview `CSP: sandbox` + `Sec-Fetch-Dest: iframe` + Electron exclusion, `vault.ts` anti-wipe guard + `slot_id` regex + HashiCorp timeouts, Electron `web-contents-created`/`resolveAllowedArtifactDir`/`node22`/wizard-close/single-flight-health hardening, resilient worker Redis consumers (`pod-worker`, `agent-runtime`, `audit-worker`, `ProtocolBusConsumer`) w/ `/health`/`/readyz` `consumer_running` + single-pass `"0"` PEL drain + 30s `xautoclaim`, unified PII-redacted JSON logging + `mission_log_context`, global 500 `exc_info=exc` + hotspot `exc_info=True`, isolated `app_lifecycle.py` shutdown, Redis/Postgres timeouts, eliminated 12-module `orchestrator/routes/*` circular import, ESLint (`0` errors/warnings), 166 undefined CSS tokens fixed + `design-tokens.test.ts`, `shared_runtime/{tracing,agent_auth,project_identity}.py`, CI `mypy` **288** files (entire `services/orchestrator/orchestrator` + all services, `0` errors), permanent Ruff `C901 <= 10` on all prod Python (`0` violations, `0` `# noqa: C901`), **0** Python/TS/CSS/Electron monoliths `>= 1,000L` (18 Python + 8 Mission Control/Electron split; `globals.css` `3,983L → 9L` manifest + 8 `< 800L` partials + 2 panel partials), **0** `importlib.import_module(` shims, **0** CSS `!important`/hardcoded colors, TSX inline `style={{...}}` **429 → 94** (`0` inline hex/`rgb`/`rgba`), standalone `global-error.tsx`, Stage-2 build-tool purge on 6 lean Python images + Redis TLS `umask 022`, Vitest **589** tests (**87** files: **95.27%** lines / **84.33%** branches, `80/80/80/80` floors, 8/8 hooks, 10/10 Electron modules + `global-error.tsx`), **93.17%** line / **82.05%** branch / **90.52%** mixed backend pytest (**0** prod files `< 80%`, **8/8** package floors, **75/75** module floors ALL `>= 80%`, CI `85/80/85`), permanent structural guards, **18/18** real WCAG 2.1 AA E2E routes + open `CommandPalette` (**44/44** E2E) blocking `moderate`/`serious`/`critical`, `docker:29-cli@sha256:`, `sandbox-browser` lockfile, GitHub CodeQL Default Setup (9 languages) + `dast.yml`, Helm chart, `V016`/DSAR/audit-verifier/`TIER_3_REGULATED` local-only lock, blocking Trivy on all 7 prod service images (non-blocking on offline `sandbox-browser`), and SHA-pinned `restore-full-readme.yml`.** Previously (`v2.7.0`): **A+ Industry Standards Hardening (`0494d054`, `31502cda`, `e338130e`, `02048610`), Full Deep QC & Error-Handling Closure (`d431e1bd`, `b8fc6feb`, `65bd8611`), `visual-qc` 64 KiB stdout framing + Live App Preview CSS/CORS/TS bundling (`e34870db`, `9da50ab6`), and slim `191 MB` Windows installer (`outputFileTracingExcludes`): Electron strict URL/scheme guard & OS `safeStorage`/DPAPI vault-key wrapping (`electron/security.ts`), full baseline CSP (`next.config.mjs`), expanded secret scanning + universal `<untrusted_external_content>` wrapping (`test_llm_adversarial_safety.py`), all 8 remaining third-party Compose images `@sha256:` pinned + `mem_limit`/heap caps (all 6 DBs always-on, `test_compose_hardening.py`), `deploy/sandbox-seccomp.json` + allowlisted `SANDBOX_RUNTIME` inside the single `sandbox_exec.py` path, SLSA provenance (`release.yml`), `shared_runtime/structured_logging.py` wired across all 6 services + `mission_log_context`, 53-file CI `mypy` gate, Ruff `S110`/`S112`/`TRY400`/`PERF102` enforced repo-wide, WCAG 2.1 AA `@axe-core/playwright` E2E (`7/7` routes), opt-in release update checker (`electron/updater.ts`), `upstream-fetch.ts` bounded API timeouts across 6 routes, `workspace_git.py` timeout, `pod-worker` named routes, `payload_summary.py` dedup, and 16 monoliths decomposed by 57%–92% behind dynamic façades.** Previously (`v2.6.0`): **Post-Build Cross-Slice Gap Analysis (`gap_analysis.py`), universal truncation guard (`file_tree.py`), full-workspace `rqca_repair.merge_repaired_files()` hardening, dedicated Web/Non-UI Live Error & Debugging Sweep (`visual-qc` multi-control click sweep, `entrypoint_sweep.py`, bounded repair loop), Mission Control Gap & Error Sweep scorecard (`RequirementReceiptsPane.tsx`) + opt-in token-gated Live App Preview (`LivePreviewPane.tsx`, `/api/local/preview`), `a7c9a197` (`v2.5.0` stability fixes: NSIS uninstall context, raw-slice recovery, auto partial-workspace resume, Gemini caching backoff, PG `jsonb` `safe_pg_json_dumps`), CI/release fixes (`ci.yml` SBOM `upload-release-assets: false`, manual `restore-full-readme.yml`, `package.json` `repository`, `.dockerignore` `dist`), and Dependabot upgrade (`electron@^45.8.2`; `typescript` held at `6.0.2` pending `openapi-typescript` TS 7 support).** Previously (`v2.5.0`, `19bf0333`..`dbf115c5` + CI test-isolation fix): **Governed Knowledge Lake `V015` (`33/33` active packs / `500` playbooks, live-verified `$0.00` on `12/12` acceptance queries + `KL-01`/`KL-02`/`KL-11` 294-row fallback/`KL-12`)**, PolyForm Noncommercial 1.0.0 licensing transition (`69ca9f93`), numbered documentation releases (`9402910a`) & offline architecture atlas (`e8ffe072`), **8 live-test bug fixes re-verified live (`$2.02`)**, `spend_cap_exceeded` failure reporting (`5bec038a`), `pypdf==7.2.0` (`CVE-2026-150312` / Dependabot `#285`), `defusedxml` atlas (Bandit B314), **fail-closed post-repair equivalence & security-compliance gates (`_record_verified_gate_block`, `force_refresh=True`) + per-agent Protocol Bus HMAC signing (`X-Agent-Signature`)** (`dbf115c5`), fresh-worker `redis_ready=True` test fix, all 7 `:v2.5.0` Docker images running live (`21/21` healthy), and signed `theFactory-MissionControl-Setup-2.5.0.exe` rebuilt (awaiting manual UAC reinstall). Previously (`v2.4.0`): Expanded the agent registry from 43 to **70 roles** with full 8-part persona parity, role-specific protocols/topics/Knowledge Lake bindings, isolated `support_delta_verdicts`, and **4-tier model routing (`13 Carbon / 38 Neon / 7 Helium / 12 Hydrogen` — matched across OpenAI `Astra/Sol/Terra/Luna` & Claude `Fable/Opus/Sonnet/Haiku`)**, Phases 0–6 of `docs/EXPANDED_AGENT_ROSTER_PLAN.md` with frozen `RoleContract` dataclasses, read-only Pod E legacy discovery (`AGENT-61`..`AGENT-70`), deterministic zero-idle `expanded_roles.py` wired into `phases_build.py` / `prompts.py` (stable prefix) / `phases_runtime.py` (`AGENT-60-VALIDATOR` digest-bound matrix), `CostPanel.tsx` dark-theme KPI contrast fix, `v2.4.0` version bump across `pyproject.toml`, `shell-footer.tsx`, and Mission Control, `70/70` live condensed pod-worker heartbeats (`CONDENSED_POD_AGENT_IDS`), and **post-benchmark `mission-61de505c` + Astra review fixes** (verbatim `/types/` contract propagation, `tsconfig.json`-extending ephemeral external dep stubs + `typecheck_with_external_stubs`, untruncated `diagnostic_error_count`/`diagnostic_errors_by_file` + monotonic partial repair retention, `generated.<lang>` purge, direct parallel heavy slices + explicit `PASS`/`FAIL`/`BLOCKED`/`NOT_EXECUTED` wave gates, and Gemini 4 `systemInstruction` caching). Previously (`v2.3.0`, `82bae42e`): Unified Prompt Caching (`V014`), 6 live `mission-ea92df3e` bundle defect fixes, 12-model 4-tier catalog (`gemini-4-{carbon,neon,helium,hydrogen}`, `gpt-6.{3-astra,2-sol,1-terra}`, `gpt-6-luna`, `claude-{fable-5-2,opus-5-5,sonnet-5-5,haiku-5-5}`), 3 Tiered presets + `Custom`, Pod Auditor auto-escalation, and `thefactory/sandbox-browser:1` w/ `esbuild@0.25.0` & WCAG contrast check. Completed the 8-Phase Master Review & Upgrade Plan, Next-Gen Model Fleet upgrade (`gemini-4-argon`, `gpt-6.1-terrea`, `claude-opus-5-5` with `claude-ops-5.5` / `claude-opus-5.5` compatibility aliases), `F1`–`F11` engineering/security remediation, all 7 phases of `GEMINI_NEXT_PHASE_PLAN_2026-11-13.md`, and the 2026-11-16 full-stack code review & hardening passes (`api_gateway/{schemas,security_scans,stream_helpers}.py`, `rqca_classification.py`, `routes/{internal_helpers,internal_logicnodes}.py`, `pod_worker/logicnode_helpers.py`, `phases_build.py` decomposition, `baseline_verification.py` `defusedxml`, `agent_tools.py` DNS-pinned SSRF guard, `docker-compose.monitoring.yaml` `docker-socket-proxy`, `settings/model-options.ts`, `chat-helpers.ts`, `languageMaturityTier` badge, `conftest.py` OTel guard, `pytest -n auto` CI, and `check_env.py --check-deps`). 2026-11-23: Mission Control `proxy.ts` DNS-rebinding/CSRF guard (`request-origin-guard.ts`, `MISSION_CONTROL_ALLOWED_HOSTS`), DNS-pinned HTTPS `research.fetch`, generated `language-maturity.generated.json` badge source, and sliced-codegen grounding fixes; later the same day completion-blocked missions surfaced everywhere (`mission_attention.py`, `lib/mission-status.ts`), PM chat timeout + live progress indicator, `main.py` heartbeat de-duplication, desktop output in `%APPDATA%`, stable embedded port, Builder/LogicNodes out of the sidebar. 2026-11-25: e2e specs updated (#710); codegen timeout/budget fixes (`LLM_CODEGEN_TIMEOUT_SECONDS`, `LLM_CODEGEN_MAX_OUTPUT_TOKENS`, `LLM_CODEGEN_THINKING_LEVEL`, per-file slice retry, empty codegen fails the mission, planner receives the SOW). 2026-11-30..12-01: jsdom node sandbox + slice delivery fixes (#736) and runtime QC foundations + spend-cap continuation (#737: `ensure_mission_workspace`, `browser-smoke` gate, `cross_file_check.py`, test-vs-code triage, 4x spend cap with `on_spend_cap`, hard-quota 429 handling, `CostPanel` continue button). 2026-12-09: RQCA surgical repair `filename`/metadata preservation + `GENERATED_OUTPUT_CREATED` length fix, Missions live progress indicator (`mission-progress.ts`), app-wide `ShellFooter`, per-launch desktop secret (`MISSION_CONTROL_DESKTOP_TOKEN` / `X-Desktop-Auth`), NSIS `route-cache` uninstall cleanup (#756), full npm Dependabot remediation (PRs #757–#758, `0` open alerts), Tier 1 11-language live specialist validation (`11/11 COMPLETE` and `11/11` contract-oracle equivalence `passed`, `#759`–`#760`), and CI/SOW/DR polish (`#761`–`#762`). 2026-12-10: Completed Tier 2/3 9-language specialist validation (`9/9 COMPLETE` + `passed`, bringing live coverage to **20/20** languages) with native build-config filtering, multi-file C/C++/Haskell(`-v0`)/OCaml compilation, `libc` + local `.cabal` package filtering, single-line `_SECRET_PATTERNS` fix, and pinned `thefactory/sandbox-zig:1` (Zig `0.13.0`) & `thefactory/sandbox-mathematica:1` (Mathics3) images. 2026-12-11: Completed live human-user UI validation across multi-slice **Dungeon Chomp** and 3 brownfield `/repo` ZIP flows, and fixed `/repo` `approved_at` HMAC normalization (`review-approvals.ts`), editable-target shortcut capture (`keyboard-shortcuts.tsx`), brownfield sliced `generated_code` merge (`phases_build.py` + `__pycache__`/`.pyc` exclusion in `workspace.py` & `archive.ts`), headless PM clarification filtering (`llm_delegation/text.py`), `MIGRATION_NOTES.md` target-language/preservation resolution (`sliced_execution.py`), `PORT` target-language selector & multi-file equivalence signature check (`repo/page.tsx`, `repo/review/route.ts`, `equivalence_verifier.py`), `OutputHeader` blocked-delivery guard, `DeliveryPanel`/`MissionProgressPanel` slice delivery status, `.phase-step` pill wrap (`globals.css`), and `run_brownfield_benchmark.py` live API payload/polling alignment; subsequent full 22-route QC + live mutation/benchmark sweep added `PATCH /v1/missions/{id}` inline rename, `StatusBadge` label extraction, `.mission-item` overflow wrap, `/settings` `<h2>`, `/projects` `aria-label`s, `.patch`/`SBOM` export links, `CostPanel` fallback, 404 `ShellFooter`, multimodal `data:*;base64,...` preservation (`pii_guard.py`), `ORCHESTRATOR_ADMIN_API_KEY` maintenance proxy (`route.ts`, `factory-stack.ts`, `docker-compose.yaml`), `mission_types.py` brownfield aliases (`BUG_FIX`, `FEATURE_ADD`, `MODERNIZATION`), `DRY_RUN` benchmark gating, `Edit Feature Contract` modal layout, writable diagnostics root fallback (`system_maintenance.py`), and `_SECRET_LIKE_PATTERN` lookbehind (`llm_delegation/text.py`). 2026-12-12: Implemented autonomous QC blocker research, multi-file repair & PM Chat escalation (`cross_file_check.py`, `rqca_agent.py` sandbox `tsc --noEmit`, `rqca_repair.py`, `phases_runtime.py`, `lifecycle.py`, `POST /v1/missions/{id}/resolve-qc-block`, `/chat?resolveBlockedMissionId=<id>`), live-validated on 12-file **Lunar Tactics** (`mission-8b072857` autonomously repaired in 3 turns to `COMPLETE`, `tsc`/`vitest` `6/6`/`vite build` exit `0`, Chromium playtest `0` console/page errors), and migrated off deprecated `gemini-4-argon` to role-tiered **Gemini 4** routing (`gemini-4-tiered`: `4 Carbon` / `26 Neon` / `11 Hydrogen`, per-model `maxOutputTokens` clamping, updated `llm_cost_ledger.py` & blended `sow_estimator.py`, `vault.ts` migration, Settings UI tier presets), verified live and packaged in the Windows installer. 2026-12-13: Completed full-stack debugging & error sweep (Milvus timeouts, concurrent bounded probes, worker API keys, `audit-worker` telemetry ack, OTel deps, `RefResolver` -> `referencing.Registry`, `vitest.config.mts`, `MCP_HOST_BIND=127.0.0.1`). 2026-12-14..2026-12-16: Closed audit remediation `A01`–`A16` (`pii_guard.py` source-path exemption, `file_tree.py` `[REDACTED-` guard, `phases_build.py` + `lifecycle.py` blocked-output quarantine under `.blocked/`, revision-bound `OutputHeader`/`output/page.tsx` acceptance, `docker-compose.yaml` env forwarding + `WORKSPACE_ROOT=/sandbox-workspace/workspaces`, `port_cli_py_to_go` `evaluator_files` isolation + strict `run_brownfield_benchmark.py`, `url_to_path_compat` URI unquoting, Milvus 63-bit `_point_id` & post-warmup `has_collection` probe, ECDSA artifact-digest SBOM binding, row-locked `merge_mission_metadata_fields`, `A08` `/tmp/work` compiled build staging + `behavioural_evidence_state` / `require_evidence`, `A10` atomic spend reservations + cached-QC spend re-check + fail-closed `strict` caps, `A16` shared `_evaluate_runtime_qc_gate` + `ASYNC240` async staging helpers, `test_audit_a08_a10_a16.py`, live UI & 7-project brownfield benchmark evidence), closed CodeQL `#645` (`_safe_provider_log_name` allowlist) and Maven Central sandbox mirror builds (`maven-central.storage-download.googleapis.com`), and shipped Supervised Beta Phases 1–3 UI (`requirement-receipts.ts`, `RequirementReceiptsPane.tsx`, `repo-readiness.ts`, `recovery-options.ts`, Home Quick Actions & 20-language Maturity Scorecard in `launch-pad.tsx`). 2026-12-17..2026-12-18 (`v2.0.0`): Wired `dependency-provisioner` into `phases_runtime.py` (`request_workspace_provisioning`, wheel unpack to `/deps/site-packages`, bind-mounted `dep-cache`, missing-PM `127` / read-only cache graceful fallback), added pinned `thefactory/sandbox-test-go:1` (pre-warmed `GOCACHE`), added C/C++ `Makefile` `test:` sandbox execution in `rqca_agent.py`, fixed post-repair preservation refresh in `phases_runtime.py`, implemented Phases 4–8 (`V012_project_decisions_and_versions.sql`, `storage_projects.py` FK parent-row guard + decisions & accepted versions, `project_bus.py` decisions & component DAGs, `sow_store.py` change-order diff & `StaleBaseError`, `workspace.py` `restore_version_to_new_workspace`, `prototype_design.py`, `workflow_replay.py`, `equivalence_execution.py` paired port comparison, `project_integration.py`, `deploy_exporter.py` release/rollback rehearsal, `maintenance_intake.py`, `starter_kits.py`, `model_experiments.py`, plus Mission Control UI panes on `/projects`, `/chat`, `/missions/output`, and `/settings`), packaged & reinstalled `theFactory-MissionControl-Setup-2.0.0.exe`, verified live UI (`0` errors) and V012 APIs (`200`), ran live strict brownfield benchmark (`6/7` honest pass in `docs/evidence/brownfield_benchmark_latest.md`), and fixed `.github/workflows/live-stack-gate.yml` + `test_live_mission_flow_integration.py` for keyless CI fail-closed verification. Later 2026-12-18: expanded the registry from 41 to **43 agents** by adding `AGENT-42-DESIGNER` (`gemini-4-carbon`, UI/UX, User Stories, User Journeys, Graphics & Multimodal Visual QC) and `AGENT-43-AUDIO` (`gemini-4-neon`, Offline Procedural Web Audio SFX, Adaptive Music & Mix UX) with role-tiered `5 Carbon / 27 Neon / 11 Hydrogen` routing, `experience_design.py`, `visual_qc.py`, digest-pinned `thefactory/sandbox-browser:1`, Web Audio telemetry in `browser-smoke`, 1-pass polish repair with functional-QC rollback in `phases_runtime.py`, and the **Visual, UX Journey & Audio QC** scorecard inside `RequirementReceiptsPane.tsx`. Also shipped **Build Tiers, Industry Standards Research, Security/Crypto Repair, Tiered Docs Pack & DAG-Wave Parallel Sub-Agents**: `build_tiers.py` (`prototype_mvp`/`full_v1`/`enterprise_grade` PM intake choice), `standards_research.py` (`AGENT-06-IS` domain standards dossier), `security_engineering.py` (`AGENT-05-SECURITY` pre-build crypto/security spec, static vuln/crypto audit, 1-pass repair with functional-QC rollback, blocking on `enterprise_grade` or `SECURITY_QC_ENFORCEMENT_ENABLED=true`), `documentation_pack.py` (tier-matched grounded docs at delivery), `group_slices_into_waves` + bounded concurrent slice workers (`MAX_PARALLEL_SLICE_WORKERS=3`) in `sliced_execution.py` + concurrent pre-build/delivery stages (`phases_build.py`, `phases_delivery.py`), and Mission Control **Standards, Security & Documentation** card + live parallel-wave pill (`RequirementReceiptsPane.tsx`, `MissionProgressPanel.tsx`). Followed by **Support Ring, 6-Lane Protocol Bus, Shared Knowledge Lake & Full 6-Database Integration** (keeping all 6 data stores always-on: PostgreSQL, Redis, Qdrant, Milvus, Neo4j, SeaweedFS): refreshed `DESIGNER`/`AUDIO`/`HW`/`SECURITY`/`IS` personas, portable `hw_agent.py` target profiles (`HW_TARGET_PROFILE=aw1` opt-in), active `AGENT-04-ACCOUNTANT` budget warnings & efficiency reports, `record_support_agent_action` digest-chained `agent_action_events`, `broker_throttle.py` + `rho` consumer + isolated `support_delta_verdicts` + collision-free 6-lane envelopes, `knowledge_lake.py` dual-mirror Qdrant+Milvus + fallback + `index_mission_lesson`/`query_agent_context`, SeaweedFS `visual_qc` screenshot mirroring, Neo4j `load_project_graph_summary`, `deploy_exporter.generate_deploy_scaffold`, `compliance_scanner.scan_license_compliance`, `github_pr_exporter.generate_vc_changelog`, `testdata_agent.generate_boundary_test_vectors`, `dependency_absorption.run_dependency_hygiene_check`, and Pod Manager/Audit upgrades. 2026-12-19 (`v2.2.0`): Shipped zero-truncation (`prompts.py` `64k`/`32k`, `file_tree.py` `2M` chars/`250` files + `detect_truncated_source()`), deterministic `slice_quality_gate.py`, branching DAG / `auto_subdivide_oversized_slices(max_files_per_slice=4)`, parallel per-file recovery (`phases_build.py`), `V013_llm_usage_telemetry.sql` (`thinking_tokens`, `duration_ms`, `phase_category`, `reasoning_effort`), live `live_execution` progress/token ticker + `Refresh` button, `select_adaptive_thinking_level()`, Qdrant UUID v5 `_point_id()` + live backfill (`238/238`), `RESEARCH_MODE`, Chat sidebar & pinned-footer layout fixes, and cached-QC/security-audit fail-closed hardening (`85a9129b`). Post-release stabilization (`26aa9bda`, `63507ffb`, `e5f7d259`): auto-upgraded legacy `gemini-4-argon` vault overrides (`agent_integrations.py`, `vault.ts`), normalized local vault models on read (`readLocalVaultFile`), fixed Settings flicker via independent `/api/vault` loading + `Checking…` state + `502`/`503`/`504` offline handling, added `PATCH /api/vault` model-only updates + `getMissionVaultContext()` (`AGENT-*-API-KEY` fallback + `agent_routes_json`) wired end-to-end into `gateway/[...path]/route.ts`, `pm/feature-contract/route.ts`, and `agent_integrations.py`, fixed `api-gateway` `302` internal object-store redirect handling (`main.py`), and raised `orchestrator` limits to `2g` / `2.0` CPUs (`deploy/docker-compose.yaml`). **New session: read `docs/HANDOFF_CURRENT.md` → "Start here (2026-12-31)" first.**

> **After v3.1.1 (2026-12-31):** the v3.1.0 review findings are fixed; see `docs/reviews/findings-2026-12-30.md`.
> - Read artifact text through `orchestrator/artifact_content.py`. `storage.list_build_artifacts` leaves it out.
> - Write project-level audit events through `orchestrator/project_audit.py`, because `agent_action_events` needs a real mission.
> - Storage SQL is tested on real PostgreSQL by `tests/services/test_storage_sql_postgres.py` (set `STORAGE_SQL_POSTGRES_URL`).
> - No tree-sitter grammar ships. The structural fallback is what runs, whatever the release notes above say.

---

## 0. CURRENT WORK — read this before anything else

Active initiative as of **2026-08-01**. Read `docs/CURRENT_TODO.md` and
`docs/HANDOFF_CURRENT.md` first — they carry session state and point here.
Two documents are canonical for all forward work:

| Document | What it is |
|---|---|
| `docs/ADR_DESIGN_RECONCILIATION_2026-08-01.md` | **The governing verdict document.** One Implemented / Superseded / Deferred verdict per design area. **It outranks the numbered design corpus.** A Superseded verdict is a closed decision — reopening one requires an ADR amendment, not a plan edit. |
| `docs/UPGRADE_RECONCILIATION_PLAN_2026-08-01.md` | The ordered execution plan, **Phases 1–7**. Start at its §0 "Cold start" — it tells you exactly what to read, in what order. |
| `docs/DESIGN_VS_BUILD_AUDIT_2026-08-01.md` | The read-only audit behind it: 143 design documents vs live source, with file/line evidence. |
| `docs/DESIGN_TRACEABILITY.md` | Design document 01–64 → status → implementing module → evidence. Answers "where is Doc N implemented?" without re-reading the corpus. |

**Progress as of 2026-08-18:** Phases 1–5 and 7 **done**; Phase 2 **done
including UPG-20**. Phase 6 (EDCP-02a) is in code (default off) and
**live-bus proven** (`mission-56bfd2dc`). Honesty pass `af88a79`: Tester
`source=fallback` is ADVISORY; `PORT_TWO_PHASE_ENABLED` defaults true;
Knowledge Lake is a 4-language seed; ADR row 17 graph is Implemented.
Electron is later production work, not a current defect. **Next:**
brownfield import, then `docs/WORK_QUEUE.md` #7 / #8.

> **Executing generated code goes through `orchestrator/sandbox_exec.py` and
> nowhere else.** In compose the orchestrator POSTs to `SANDBOX_EXECUTOR_URL`
> (`sandbox-runner`); only that service mounts `docker.sock` and runs
> `docker`. RQCA and behavioural equivalence still share one hardened
> invocation. Do not add a second `docker run` command line, and do not relax
> any flag in `SANDBOX_SECURITY_FLAGS` — a test fails if you do.

**This plan's own premises do not always survive contact with the code — six
have failed validation so far.** Before assuming any `UPG-*` item was skipped or
done as written, read the corrections recorded in the ADR's "Corrections to the
audit and plan" section, `docs/PROTOCOL_ENVELOPES.md` §4, and the per-phase
status blocks in the plan itself. Verify against live source before trusting a
plan statement — rule 1 below is not a formality here.

**Next action:**

- **Done (2026-11-13):** Completed all 7 phases of `GEMINI_NEXT_PHASE_PLAN_2026-11-13.md` ("Make Brownfield Work Real") — brownfield MIT benchmark corpus + non-skippable live CI gates + provider preflight + `MISSION_FALLBACK_POLICY`, Git-backed `MissionWorkspace` (`workspace.py`, `WORKSPACE_ROOT`), role-scoped multi-turn `AgentHarness` (`agent_harness.py`, `agent_tools.py`), offline `dependency-provisioner` (`/deps:ro`, `dep-cache`), full-repo AST/structural `workspace_indexer.py` + `docs/LANGUAGE_MATURITY.md` + untruncated slice `context_pack.py`, `baseline_verification.py` preservation gates + `run_port_dual_equivalence`, and topological `sliced_execution.py` + PM checkpoints/change orders + `MIGRATION_NOTES.md` + opt-in vaulted `github_pr_exporter.py` + Mission Control UI views.
- **Next (2026-12-25):** Remove the narrow `pillow 13.0.0` `CVE-2026-137940` ignore in `.github/workflows/security.yml` once `pillow>=13.1.0` releases on PyPI, and run a fresh `v2.8.0` flagship *Sovereigns of the Arcane* benchmark (`docs/HANDOFF_CURRENT.md` → "Start here (2026-12-25)").
- **Before merging UI changes:** run `npm run test:e2e` as well as Vitest; Vitest alone missed the #706 e2e breakage.
- **Full backend suite:** set `LIVE_GATEWAY_URL=http://127.0.0.1:1 LIVE_ORCHESTRATOR_URL=http://127.0.0.1:1` unless live tests are wanted, or it launches real missions on a running desktop stack.
- **Later:** Run live-stack brownfield benchmarks when staging API keys are attached (`.github/workflows/live-stack-gate.yml` / `scripts/run_brownfield_benchmark.py --mode live`) and rebuild desktop installers for distribution when ready for release.
- Electron preloads run sandboxed -- they must stay esbuild-bundled (`build-electron.mjs` fails otherwise).
- **Executing tests goes through the vendored images** in
  `deploy/sandbox-images` (built by `make sandbox-images`). Pin every base by
  digest and every download by checksum; `test_factory_sandbox_images_pin_every_input`
  fails otherwise.
- **Browser apps (JS/TS bundles with a page) are gated by
  `deploy/sandbox-images/node/browser-smoke` plus `cross_file_check.py`**, not by
  the model-written tests, which are advisory once the smoke passes
  (`rqca_agent.run_runtime_qc`). Sliced builds always commit into a mission
  workspace (`workspace.ensure_mission_workspace`, empty for greenfield).

Work item IDs are `UPG-<phase><item>` — `UPG-2x` is Phase 2, `UPG-3x` is
Phase 3, and so on. Phase 6 uses the `EDCP-*` IDs from
`docs/EDCP_PHASE_PLAN.md` instead.

**Three decisions are settled. Do not reopen them, and refuse work that
contradicts them:**

| # | Decision | Chosen |
|---|---|---|
| D1 | Semantic engine | **Pragmatic middle** — enrich LogicNodes additively, make Refined-IR extraction real where AST support already exists, build execution-based equivalence for a language subset. **Keep single-specialist routing. No 4-pod fan-out.** |
| D2 | Binary synthesis / LLVM | **Formally killed.** Never implemented. Note: this retires binary *synthesis*, NOT `toolchains.py` syntax *validation*, which stays. |
| D3 | Protocol Bus | **Commit to EDCP** — make it load-bearing, starting with a Delta consumer that can gate a mission (new EDCP-02a in `docs/EDCP_PHASE_PLAN.md`). |

**Explicit non-goals** are listed in the upgrade plan §11 (four-pod fan-out, LLVM,
the 0.0001% tolerance claim, the design Doc 30 LogicNode Registry, per-agent LLM
provider keys, Agent Runtime Split, Semantic Bus). **§14 of the same plan lists
what must not be weakened.**

> **Do not treat the numbered design documents (01–64) as current specification.**
> They are the Feb–Mar 2026 design phase, archived at
> `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/` (see the
> README there) and **superseded in part as of 2026-08-01** — per-document status
> is in `docs/DESIGN_TRACEABILITY.md`. `HGR_Gap_Report.md`-style material is stale
> in its "what's missing" sections; six of its claims were verified closed.

---

## 1. Project Identity

**theFactory** is the Holy Grail Refinery (HGR): a multi-agent AI software manufacturing system.
It accepts a natural-language mission and delivers working software through a fully automated pipeline.

- **Stack**: Python (76%), TypeScript (20%), Docker monorepo
- **Core model (as designed)**: 19 language specialists → 4 paradigm pods → 1 unified output (LogicNodes / Refined-IR)
- **Core model (as built — code is truth)**: a mission resolves **one** pod manager and **one** specialist from `requested_target_language` (`mission_flow_v2/phases_build.py:328+`) and produces **source artifacts**, not a binary. Pods are routing metadata; there is no parallel four-pod fan-out and no cross-language fusion. See `docs/DESIGN_VS_BUILD_AUDIT_2026-08-01.md` §4.1. Decision D1 keeps it this way.
- **Smelt Cycle (MVP)**: INTAKE → FETCH → SMELT → GATING → FUSION → SQUEEZE → DELIVERY
- **Six Redis Protocols**: Alpha (α) Directive · Beta (β) Production · Delta (δ) Audit · Sigma (σ) Knowledge · Omega (ω) User · Rho (ρ) Traffic

## 2. Runtime Model — What Is Actually Deployed

**Default topology**: Condensed. NOT the full isolated 70-agent model.

| Agent class | Shipped state |
|---|---|
| PM Agent, CEO/Grand Manager | Real processes |
| Pod workers (A/B/C/D) | Real **shared** workers — one container per pod family, not per-language |
| Language specialists (e.g. Go, Haskell, OCaml) | Real pod assignments inside shared pod workers — **not** virtual personas. Go, Haskell, and OCaml now have concrete SpecialistAgent subclasses (GoAgent, HaskellAgent, OcamlAgent) — no longer falling back to BaseAgent. |
| Interface / Executive / Support ring / Pod E legacy analysts | Synthesized heartbeats generated by orchestrator (`heartbeat_service.py`, `_build_non_pod_heartbeat_payloads`); they ignore completion-blocked and internal Knowledge Lake missions (`mission_attention.py`). Expanded roles (44–70) are deterministically activated on demand with zero idle token spend (`expanded_roles.py`); Pod E is read-only legacy discovery only. |

The 70-agent registry exists in code. The deployed default is condensed.
The `full-dedicated-agents` Compose profile provides per-language isolated containers.

> Never assume all 70 agents are real isolated processes. Check `AGENT_AUTOFILL_NON_POD_HEARTBEATS`
> to know whether non-pod agent heartbeats are synthesized.

## 3. Lifecycle Engine

Hold the per-mission lease until execution stops, including on startup recovery. Preserve operator holds. When source changes, recompute the artifact digest using the executable bundle and file manifest. Never infer per-requirement verification from keyword overlap or a global pass. Keep blocking gap findings enforced on fresh and cached QC. See [Mission Flow v2](docs/MISSION_FLOW_V2.md) for the recovery and verification rules.


| Engine | Status | Gate |
|---|---|---|
| Mission Flow v2 | **DEFAULT** | `MISSION_FLOW_V2_ENABLED=true` (default) |
| LangGraph | Optional, not default | `LANGGRAPH_ENABLED=false` (default) |
| Legacy v1.1 | Compatibility shim only | Used when v2 disabled — not a supported production path |

Engine selection is in `services/orchestrator/orchestrator/runtime.py:539`.
All three paths emit identical lifecycle events via `emit_state_event()`.

## 4. Extraction Engine

The language-analysis layer uses **regex-based** pattern detection for 20 language keys.

**Exception**: Three languages now have AST-backed extractors alongside regex:
- **Python** (`ast_extractor.py`) — enable via `PYTHON_AST_EXTRACTOR_ENABLED=true`; uses `ast` module for structural accuracy; regex still runs for concept detection; falls back on syntax errors. **Default: true in docker-compose** (`${PYTHON_AST_EXTRACTOR_ENABLED:-true}`) across all pod workers; pod-worker Python code fallback is `false` if env var is absent outside compose.
- **JavaScript / TypeScript** (`js_ast_extractor.py`) — enable via `JS_AST_EXTRACTOR_ENABLED=true`; uses `esprima`; strips TS syntax before parsing; preserves regex concept detection and fallback. *(implemented 2026-05-17)* **Default: true in docker-compose** (`${JS_AST_EXTRACTOR_ENABLED:-true}`) and `.env.example`.
- **Java** (`java_ast_extractor.py`) — enable via `JAVA_AST_EXTRACTOR_ENABLED=true`; uses `javalang`; extracts packages, imports, classes, constructors, methods, annotations; preserves regex concept detection and fallback. *(implemented 2026-05-17)* **Default: true in docker-compose** (`${JAVA_AST_EXTRACTOR_ENABLED:-true}`) and `.env.example`.

Language routing:
- **Pod A — Dynamic**: Python, JavaScript, TypeScript, Ruby, PHP
- **Pod B — Systems**: C, C++, Rust, Go, Zig
- **Pod C — Enterprise**: Java, C#, Scala, Kotlin
- **Pod D — Mathematical & Functional**: R, MATLAB, Julia, Mathematica, Haskell, OCaml


### 5. Professional Grounding (Certified Experts)
As of v1.1.0, all agents are grounded as **Certified Experts** in their respective domains.
- **Systems (Pod B)**: Enforce MISRA C:2012, buffer-safety, and RAII rules.
- **Web (Pod A)**: Enforce PEP 8/604, ECMAScript 2024, and OWASP safety.
- **Enterprise (Pod C)**: Enforce SOLID patterns, JVM hygiene, and .NET async correctness.
- **Auth & Admin Mode**: `AUTH_MODE=api_key` and `GATEWAY_ADMIN_BYPASS=false` are the defaults (`.env.example`, `api_gateway/main.py`). Local dev may opt into `GATEWAY_ADMIN_BYPASS=true` or `MISSION_CONTROL_BYPASS_AUTH=true` explicitly, while `production` rejects `GATEWAY_ADMIN_BYPASS=true` at startup.
- **Mission Control origin guard**: `OPERATOR_SESSION_BYPASS=true` is only safe because `apps/mission-control/proxy.ts` refuses non-loopback `Host` headers (DNS rebinding) and cross-site / foreign-`Origin` requests (CSRF) before any route runs. Do not remove or loosen it, and do not add API routes that rely on the bypass without it.
- **Multimodal Assets**: The PM Agent chat intake accepts all document formats (e.g., PDF) and image types (e.g., diagrams), converting them to Base64 Data URLs that are parsed by the provider layer (`providers.py`) and sent natively to multimodal LLMs (`inlineData` for Gemini, `image_url` for OpenAI).

## 6. Known Open Gaps

| Gap | Status |
|---|---|
| DLQ on intake stream | ✅ Fixed — `_write_intake_dlq()` in `orchestrator/runtime.py:394` |
| MCP_API_KEY auto-gen instability | ✅ Fixed — production hard-fails; dev warns loudly (`mcp_server.py:32`) |
| Silent AUTH_MODE fallback | ✅ Fixed — invalid `AUTH_MODE` raises in every environment; no fallback to `api_key` |
| Cert path mismatch (.env.example vs docker-compose) | ✅ Fixed — `.env.example` now explains both paths with inline comments |
| GO/HASKELL/OCAML fall back to BaseAgent | ✅ Fixed — concrete SpecialistAgent subclasses implemented (#187) |
| MCP replay detection not wired; except/pass on Redis errors | ✅ Fixed — 409 on replay, 503 on Redis failure, all channels checked (#188) |
| Divergent envelope schemas | ✅ Fixed (`UPG-22`) — `schemas/event.envelope.schema.json` accepts both canonical uppercase (`NORMAL`, `HIGH`) and Protocol Bus `/send` lowercase (`low`, `normal`, `high`, `critical`) priority values. |
| Semantic bus routing misleadingly named | ✅ Fixed — renamed to protocol-bus-mcp throughout (#190) |
| Generated artifacts committed to VCS | ✅ Fixed — removed + `.gitignore`d (#191) |
| runtime.py coverage floor 60% | ✅ Fixed — raised to 80%, actual coverage 100% line (#192) |
| `any` types in api-client.ts; gateway 200-on-error | ✅ Fixed — OpenAPI-generated types, real HTTP status codes (#193) |
| agent_personas.py parallel dict drift | ✅ Fixed — unified `AgentPersona` dataclass per agent (#194) |
| Knowledge Lake write/read split (IS-Agent → PostgreSQL, query layer → Qdrant; zero query call sites) | ✅ Fixed (Phase 2) — `knowledge_lake.py` reads PostgreSQL (`storage.list_knowledge`) as the single source of truth; `get_language_context` injected into specialist codegen (`phases_build.py`); `is_stocked` verifies write-back in FETCH; `embed_text` adds gemini/openai/none providers with Qdrant mirror for semantic search |

> runtime.py coverage floor raised to 80% (actual: 100% line / 99% branch) via 12 new branch-coverage tests (#192).

## 6a. Mission intake clarification & 8-Phase Master Review Upgrades (2026-11-07)

- An **operator-approved SOW resolves ambiguity.** Intake must never re-gate an approved SOW on its stored `ambiguity_score` (`phases_intake.py`); doing so parks the mission in `CLARIFYING` and loops the operator back to PM chat.
- `_pm_ambiguity_score` counts only clarifying questions **without** a `Recommended default`. A circuit breaker accepts defaults after `finalize_plan` or two parks (`clarification_loop_count`).
- **Provider API keys never go in `missions.metadata_json` or Redis `INTAKE_STREAM` / `intake_dlq_stream`.** They live in Redis (`shared_runtime/mission_vault.py`, `mission-vault:<id>`); `api-gateway` extracts and stores `metadata.vault` out-of-band before idempotency, upstream persistence, or stream publishing, and `test_mission_vault.py` fails if that regresses.
- **Loss-Free SOW-to-Codegen & Surgical Self-Repair:** `_normalize_mission_contract` and `_build_codegen_prompt` preserve full `functional_requirements`, `non_functional_requirements`, `deliverables`, `out_of_scope`, `acceptance_criteria`, and `specialist_plan`. Runtime QC (`_prepare_runtime_qc`) uses `rqca_repair.py` for multi-turn file-level surgical repair with duplicate error signature circuit breaking.

## 7. Definition of Done (per task)

- [ ] No existing tests broken (`make test` + `make test-ui`)
- [ ] Docs updated to match code changes (no new drift)
- [ ] Extractor changes include fixture comparison (old vs new output)
- [ ] Orchestrator changes do not alter external API contract without explicit approval
- [ ] Runtime topology assertions in comments/docstrings remain accurate
- [ ] Security controls (replay detection, deduplication, circuit breakers) not regressed
- [ ] `AGENTS.md` updated if architecture changes

## 8. File Sensitivity

| Path | Sensitivity | Notes |
|---|---|---|
| `services/orchestrator/orchestrator/storage_*.py` | **Critical** | Storage split complete (2026-05-17): `storage.py` is now a 135-line re-export façade; domain logic is in `storage_core.py`, `storage_missions.py`, `storage_pods.py`, `storage_logicnodes.py`, `storage_artifacts.py`, `storage_agents.py`. Changes to any storage module affect all services. |
| `services/orchestrator/orchestrator/mission_flow_v2/` | **Critical** | Primary runtime path. **It is a package, not a single file** — `base.py`, `lifecycle.py`, `transitions.py`, `phases_intake.py`, `phases_build.py`, `phases_runtime.py`, `phases_delivery.py`. (`mission_flow.py` alongside it is a separate module holding the pod/specialist language maps.) |
| `services/orchestrator/orchestrator/main.py` | **High** | Routes + lifespan tasks + approvals. Heartbeat synthesis lives in `heartbeat_service.py` and is only re-exported here — do not reintroduce copies (until 2026-11-23 stale copies here were the ones running). Knowledge refresh loop added at startup. |
| `services/pod-worker/pod_worker/extractors/` | **High** | Core semantic engine. Fixture tests required for changes. |
| `shared/schemas/` | **High** | Schema changes break all services. Coordinate. |
| `services/api-gateway/` | **Medium** | Auth modes, key isolation, rate limiting |
| `services/protocol-bus-mcp/` | **Medium** | Protocol Bus MCP (`:8102`) — protocol routing. Do not rename streams without updating all consumers. |
| `apps/mission-control/` | **Medium** | UI must match actual backend behavior |

---

## Repository Structure & Module Organization
- `apps/mission-control`: Next.js operator UI (routes under `app/`, unit tests, and Playwright e2e).
- `services/`: backend services (`api-gateway`, `orchestrator`, `pod-worker`, `audit-worker`, `protocol-bus-mcp`, `dashboard`).
- `scripts/`: operational tooling (audit, perf, reliability, backup/DR, debug sweep, OpenAPI export).
- `tests/`: Python tests split by domain (`tests/services`, `tests/scripts`).
- `deploy/`: Docker Compose stacks and monitoring config.
- `docs/`: canonical plans, audits, runbooks, and roadmap status.

## Build, Test, and Development Commands
- `make up` / `make down`: start/stop the full local Docker stack.
- `make tls-certs`: generate local PostgreSQL and Redis TLS certs before first stack startup.
- `make lint`: run Ruff checks on `services`, `tests`, and `scripts`.
- `make test`: run backend pytest with coverage gates.
- `make test-ui`: run Mission Control TypeScript lint + Vitest unit tests.
- `make test-ui-e2e`: run Mission Control Playwright e2e suite.
- `make validate`: full gate — lint + schema validation + pytest + npm lint/test.
- `make audit`: run production checklist audit script.
- `make sweep`: run schema/tests/health/readiness/metrics debug sweep.
- UI local dev: `cd apps/mission-control && npm run dev`.

## Coding Style & Naming Conventions
- Python: 4-space indentation, `snake_case` for functions/files, `PascalCase` for classes.
- TypeScript/React: follow existing 2-space style, `PascalCase` components, `camelCase` helpers/hooks.
- Keep route files consistent with Next App Router conventions (`page.tsx`, `layout.tsx`, `route.ts`).
- Lint rules: Ruff (`E,F,I,B`) with max line length `100`; Mission Control uses strict TypeScript (`tsc --noEmit`).

## Testing Guidelines
- Frameworks: `pytest` (backend/scripts), `vitest` (UI unit), `playwright` (UI e2e).
- Naming: Python `test_*.py`; UI unit `*.test.ts`; e2e `*.spec.ts`.
- Coverage policy: backend **line ≥80%**, **branch ≥70%**, mixed ≥80%, plus
  per-module floors (sandbox/SOW/PORT/RQCA/toolchains and the original
  protocol/runtime files) via `scripts/check_coverage_thresholds.py`.
  Every critical file is floored at **at least 80%** (`rqca_agent` included).
  Mixed above 80% cannot hide line below 80%
  (`test_line_floor_fails_when_mixed_still_passes`). Makefile and CI must
  keep `--line-threshold 80`. Mission Control: Vitest coverage on
  `app/lib/**` (`npm run test:coverage`). A red suite invalidates the
  coverage number.
- Before merge: `make lint`, `make test`, `make test-ui`, `make test-ui-e2e`, `make audit`.

## Commit & Pull Request Guidelines
- Follow observed history style: imperative, scoped subjects like `phase11: ...` or `chore: ...`.
- Keep commits focused to one phase/change set and include matching doc updates in `docs/` when behaviour changes.
- PRs should include: problem/solution summary, linked task/issue, validation commands run, and UI screenshots for frontend changes.

## Security & Configuration Tips
- Start from `.env.example`; never commit secrets or real API keys.
- PostgreSQL and Redis private keys are generated locally with `make tls-certs` and must never be committed.
  - Docker containers use `/run/secrets/` or volume mounts for certs. Local dev uses `deploy/.local/`.
- Use Mission Control vault endpoints for local key handling (`/api/vault`, `/api/vault/test`).
- Avoid committing generated artifacts unless intentionally required (e.g. `coverage.xml`, `tsconfig.tsbuildinfo`).

See `docs/codex/DEFINITION_OF_DONE.md` and `docs/codex/REVIEW_CHECKLIST.md` for change gates (file sensitivity matrix in §8 above).
