# Current TODO

Document version: 2026.12.23
Last updated: 2026-12-23
Status: Canonical
Audience: Maintainers, operators, and AI coding agents

> **Read first for v4.0 Docker removal & Rust conversion (`Wave 0`, `2027-01-01`).** Active v4.0 planning and execution are governed by [theFactory v4.0 Master Execution Plan (`TF-26-007`)](theFactory_v4_Master_Plan.md) and the four `D0-Provisional` architecture decision records:
> - [ADR-0001 — Windows 11 Virtualization Backend](adr/ADR-0001-windows-virt-backend.md) (`AD-1`)
> - [ADR-0002 — Installer Privilege Boundary & Broker Model](adr/ADR-0002-installer-privilege-broker.md) (`AD-2`)
> - [ADR-0003 — Desktop Data Store Profile, 16 GB RAM Budget & Ephemeral Stores](adr/ADR-0003-desktop-store-profile-ram.md) (`AD-3`)
> - [ADR-0004 — Docker Retirement Scope (`08A` vs `08B`)](adr/ADR-0004-docker-retirement-scope.md) (`AD-4`)
>
> The backlog sections below track `v3.1.x` operational/security items triaged into Phase 00.5 (`Fix Now` vs `Fix During Port`). Phase 0 evidence (`2027-01-01`, `HEAD` `b2cd4674`) verified: `00.1` active GitHub rulesets (`31062740`, `31062741`), `00.3` live GitHub Actions fresh-runner handoff PASS (Draft PR `#854`, run `53214193204`, `70/70` `stable`, `secret_hits=0`), `00.4` deterministic `$0.00` mission baseline PASS (`248/248` in `20.026s`), `00.5d-1` Pillow `13.0.0` still latest (waiver expires `2027-01-31`), and `00.5e` disposable PostgreSQL `16.16` `V001`–`V021` dry-run PASS (`499.14 ms` / `19.12 ms`, SQLSTATE `42501` immutability). Phase 01 local verification (`2027-01-01`, PR `#857`) passed BOTH Tier 1 native WHPX and Tier 2 live Debian 12 Bookworm `glibc 2.36` on WHPX on Windows 11 Home x64. External certification/shipping gates are deferred to the **Microsoft Partnership Make-Ready List** below so local **Phase 02** development proceeds immediately on this PC under `D0-Provisional`. See [v311_baseline_2027-01-01.md](evidence/v311_baseline_2027-01-01.md), [phase-00-exit.json](evidence/phase-00-exit.json), [phase01_windows_feasibility_2027-01-01.md](evidence/phase01_windows_feasibility_2027-01-01.md), and [phase-01-exit.json](evidence/phase-01-exit.json).

## Microsoft Partnership Make-Ready List (Deferred Pre-Ship / Enterprise Gates)

> **Owner decision (`2027-01-01`):** Active v4.0 engineering and testing will run on the primary **Windows 11 Home x64** development PC (where both Tier 1 native WHPX and Tier 2 live Debian 12 Bookworm `glibc 2.36` WHPX already passed with zero Docker, zero WSL, and zero UAC at runtime). All external Windows SKU matrix checks, code signing, clean-install VM validation, and enterprise compliance gates below are deferred to the **Microsoft Partnership Make-Ready** milestone (Phases 07 / 09) prior to public distribution or Microsoft Partner Demo. **Local Phase 02 development is unblocked under `D0-Provisional`.**

### External Windows SKU Matrix (Deferred from Phase 01 → Phase 07/09)

Run the two read-only, sanitized probes on each target environment (zero admin/UAC, zero OS changes, zero Docker/WSL):

```powershell
python experiments/windows-runtime/probe_windows_virt.py --output host_probe_<sku>.json
python experiments/windows-runtime/whpx_microvm_probe.py --output vertical_slice_<sku>.json
```

- [ ] **Windows 11 Pro x64** (`win11_pro`) — verify WHPX vs HCS vs Hyper-V WMI v2 without conflicts.
- [ ] **Windows 11 Enterprise x64 with Credential Guard ON** (`win11_ent_cg`) — verify unprivileged WHPX execution under enterprise VBS policy.
- [ ] **Windows 11 x64 with Smart App Control ON** (`win11_sac_on`) — verify signed binaries/installer under `VerifiedAndReputablePolicyState=1`.
- [ ] **Windows 11 x64 16 GB RAM host** (`win11_16gb`) — verify `>= 2.00 GB` free headroom per `GAP-23` under `company-lite` Trusted VM + host.

### Clean-Install & Code-Signing Gates (Phase 00 / 07)

- [ ] **Clean-install Windows VM verification (`00.4`)** — verify fresh install on a clean Windows VM with no prior dev tools.
- [ ] **Interactive UAC uninstall / reinstall (`00.5d-3`)** — verify `installer.nsh` HKLM ARP fix, launch, and `%APPDATA%` TLS storage interactively.
- [ ] **Production code signing & RFC 3161 timestamping (`07.1`)** — sign Windows installer and bundled executables via Azure Trusted Signing / EV cert.

### Enterprise Compliance & Pre-Demo Qualification (Phase 00 / 09)

- [ ] **DISA release confirmation (`00.5d-2`)** — confirm assigned DISA release versions for Knowledge Lake `P24-10` / `P24-11`.
- [ ] **72-hour supervised soak (`09.1`)** — execute on exact signed release candidate (`≤ 0.5 MB/hr` leak slope, `≤ 1%` handle drift, `0` OOM/panics).
- [ ] **Independent security review (`09.1`)** — third-party review of privileged helper operations and guest isolation boundaries.
- [ ] **GPL/LGPL source-offer & commercial rights review (`09.3`)** — confirm compliance for bundled Linux kernel/glibc/toolchain packs and PolyForm commercial licensing.
- [ ] **8-minute Microsoft Partner Demo rehearsal (`09.4`)** — end-to-end clean-machine demo without Docker, WSL, or manual prerequisites.

This is the active TODO list for theFactory. Superseded sprint plans, historical
backlogs, and old phase notes live under `docs/archive/` and should not be used
as current work.

## Licensing transition (2026-12-21)

- [x] Update the public source license and related contributor, package, and documentation terms to PolyForm Noncommercial 1.0.0; preserve earlier MIT grants and third-party notices. See [LICENSE_STRATEGY.md](LICENSE_STRATEGY.md).
- [ ] Sync the desktop checkout and rebuild the installer with the updated license — `theFactory-MissionControl-Setup-2.5.0.exe` (`186.9 MB`, `NotSigned`, SHA-256 verified) is rebuilt with PolyForm Noncommercial 1.0.0 terms and published on GitHub Releases (`v2.5.0`); complete manual interactive UAC uninstall/reinstall and confirm legal review before executing separate commercial agreements.

## Knowledge Lake ownership (2026-12-21)

- [x] Preview the [Phase 1 manifest](../knowledge/packs/phase-01/manifest.json) offline. All 12 retrieval checks passed.
- [x] Codex completed [250 playbooks](knowledge/README.md) across 18 draft packs. See the [offline qualification results](knowledge/V2_QUALIFICATION.md).
- [x] Codex drafted [250 V3 playbooks](knowledge/v3-sources/README.md) through Phase 33, bringing the [catalog](knowledge/README.md) to 500.
- [x] Codex revised [30 playbooks and retested the collection](knowledge/V3_QC_RETEST.md).
- [x] Codex fixed optional lookup handling, offline precedence and metadata-only search matches. See [runtime test results](knowledge/V3_QC_RETEST.md).
- [x] Verify the fixes on the deployed stack (`$0.00` live acceptance: `33/33` active packs / `500` playbooks, `12/12` `knowledge/ingestion-acceptance.json` queries, `KL-01` offline preview, `KL-02` draft isolation, `KL-12` language-neutral Go query).
- [ ] Confirm the assigned DISA releases for `P24-10` and `P24-11` before relying on them, and compare matched V2 and V3 missions in an authorized test environment.
- [x] Verify the legacy keyword fallback beyond 200 rows (`KL-11`: `total_rows=294`, rank #1 hit on `kl11-old-target`, cleaned back to `73` rows).
- [x] Ingest and verify publication and retrieval against the [ingestion design](../knowledge/INGESTION_DESIGN.md) and [acceptance cases](../knowledge/ingestion-acceptance.json) (`33/33` active packs published, drafts isolated with `ordinary_hits=0`).

---

## `v2.5.0` Stabilization & Release Readiness (2026-12-23)

- [x] **8 live-test bug fixes + live re-verification (`19bf0333`, `$2.02` across 4 missions)** — Preserved explicit `build_tier` (`enterprise_grade` gates + docs), fixed `/data/knowledge-packs` ownership (`appuser`), validated `POST /missions` enums (`422`), enabled Pod E on two-phase `PORT` + inline `source_code`/`source_filename`, synced completed missions to Neo4j, emitted hyphenated UUIDv4 `correlation_id` with `pii_guard.py` exemption, and honored caller `spend_cap_usd` overrides.
- [x] **Security, spend-cap & atlas hardening (`5bec038a`, `2372cf77`, `29fe738b`)** — Surfaced `spend_cap_exceeded` details in `_fail_mission_without_code()`, bumped `pypdf==7.2.0` (`CVE-2026-150312` / Dependabot `#285`), switched `scripts/architecture_atlas.py` to `defusedxml` (Bandit B314), and narrowly ignored unfixed `pillow 13.0.0` `CVE-2026-137940` until `13.1.0` releases (`0` open Dependabot alerts, `Security Checks` & `CodeQL` green).
- [x] **Fail-closed post-repair gates, per-agent Bus HMAC & CI test fix (`dbf115c5` + follow-up)** — Enforced refreshed post-repair equivalence and security-compliance gates (`_record_verified_gate_block`, `force_refresh=True`), signed `protocol_bus_producer.py` messages with `X-Agent-Signature` when `AGENT_HMAC_SECRET_<NORM>` is set, and fixed fresh-worker `redis_ready=True` isolation in `test_protocol_bus_producer_signs_with_per_agent_hmac_and_verifies`.
- [x] **Live Knowledge Lake acceptance (`$0.00`)** — `33/33` active packs (`500` playbooks), `12/12` `knowledge/ingestion-acceptance.json` queries (`10` rank #1, `2` rank #2), `KL-01`, `KL-02`, `KL-11` (`294` rows), and `KL-12` passed.
- [x] **Docker `:v2.5.0` stack rebuild & installer build** — All 7 `:v2.5.0` images rebuilt (`orchestrator` rebuilt again at `dbf115c5`, `21/21` containers up, `readyz=200`), and `theFactory-MissionControl-Setup-2.5.0.exe` (`186,878,506` bytes, `NotSigned`, SHA-256 verified) rebuilt and published to GitHub Releases.
- [ ] **Manual UAC desktop uninstall & reinstall** — Run `Uninstall theFactory Mission Control.exe` and `theFactory-MissionControl-Setup-2.5.0.exe` interactively (unattended silent install exited `1223` due to UAC), then verify launch and `%APPDATA%` TLS cert storage.
- [ ] **Flagship `v2.5.0` repeat benchmark** — Run fresh *Sovereigns of the Arcane* mission ([prompt](benchmarks/sovereigns_of_the_arcane_prompt.txt) vs [v2.1.0 baseline](evidence/sovereigns_benchmark_baseline.md)) measuring build quality, 70-role routing, Knowledge Lake context, and Gemini 4 prompt caching savings.
- [ ] **Remove temporary `pillow` CVE ignore** — Upgrade to `pillow>=13.1.0` once published and drop `--ignore-vuln CVE-2026-137940` from `.github/workflows/security.yml`. *(Rechecked PyPI `2027-01-01`: `13.0.0` still latest, `13.1.0` absent; 30-day waiver expires `2027-01-31`.)*
- [x] **Public `v2.5.0` GitHub Release & README download link** — Attached `theFactory-MissionControl-Setup-2.5.0.exe`, `.blockmap`, and `SHA256SUMS.txt` to `v2.5.0` and added the top-of-`README.md` download link and uninstall guidance; verify GHCR `:v2.5.0` package visibility when `Build & Release` completes.

## `v2.4.0` Release (2026-12-20)

- [ ] **Documentation review** — [Handbook](HANDBOOK.md) integrated locally. The [plan](ENTERPRISE_DOCUMENTATION_PLAN.md) records outstanding evidence for the final candidate. Keep [independent checks](engineering-drafts/QUALIFICATION.md) open until a reviewer supplies results. No application changes are part of this task.

- [x] **`v2.4.0` — 43 → 70 Agent Expansion Plan (Phases 0–6) & Full Persona/Protocol/4-Tier Parity** — Implemented frozen `RoleContract` metadata and all 27 new roles (`AGENT-44-ARCHITECT` .. `AGENT-60-VALIDATOR` + read-only Pod E `AGENT-61-PODE-MGR` .. `AGENT-70-MAINFRAME`) with full 8-part personas (`agent_personas.py` incl. `"legacy_analyst"` category & 70 bespoke `master_instruction` strings), role-specific protocols/topics/Knowledge Lake store bindings (`agent_integrations.py`), generalized `support_delta_verdicts` isolation (`main.py`), live bus/audit/Knowledge Lake emissions (`phases_build.py`, `phases_runtime.py`), and **4-tier model routing (`13 T1 / 38 T2 / 7 T3 / 12 T4` across Gemini `Carbon/Neon/Helium/Hydrogen`, OpenAI `Astra/Sol/Terra/Luna`, and Claude `Fable/Opus/Sonnet/Haiku`)**. Added deterministic zero-idle `expanded_roles.py` wired into `phases_build.py`, `prompts.py` (stable prefix), and `phases_runtime.py` (`AGENT-60-VALIDATOR` digest-bound requirement matrix & stale-digest invalidation).
- [x] **`v2.4.0` — Mission Control UI, Dark-Theme `CostPanel` Contrast & Version Bump** — Expanded `STATIC_AGENT_SLOTS` and 4-tier preset counts (`13 / 38 / 7 / 12`) in `model-options.ts`, updated `settings/page.tsx` prose (`70 agents` + 4-tier legacy warning), fixed dark-theme KPI text contrast in `CostPanel.tsx` (`var(--color-text-primary, #f8fafc)`), updated `mission-control-extended.spec.ts` (`70` agents), and bumped `pyproject.toml`, `shell-footer.tsx`, `apps/mission-control/package.json`, and `package-lock.json` to **`2.4.0`**.
- [x] **`v2.4.0` — Bug Sweep & Gap Remediation (`BUG-01`–`BUG-10`)** — Wired `AGENT-60-VALIDATOR` `requirement_validation_blocked` gate (`phases_runtime.py`, `REQUIREMENT_VALIDATION_ENFORCEMENT_ENABLED`), added condensed-mode `CONDENSED_POD_AGENT_IDS` heartbeats for all 27 pod workers (`70/70` live on `/agents`), upgraded `expanded_roles.py` with concrete static analyzers (`AGENT-47/49/50/52/55/56`) + `enterprise_grade` / `EXPANDED_ROLES_LLM_ENABLED` LLM briefs, surfaced expanded-role & validation cards in `RequirementReceiptsPane.tsx` and `MissionProgressPanel.tsx`, added 8 real Pod E legacy fixtures (`tests/fixtures/pod_e_legacy/`), verified `70/70` `stable` model governance inventory, fixed `file-tree.ts` trailing-newline line counts, `/missions/detail` loading stepper/`✓`/spacing/trim/QC warning, `/missions/history` table fit, `/performance` acronym casing, `/settings` 4-tier count labels, `/protocol-bus` spacing, and `launch-pad.tsx` non-wrapping IDs.
- [ ] **`v2.4.0` Repeat Benchmark** — Run fresh *Sovereigns of the Arcane* mission ([prompt](benchmarks/sovereigns_of_the_arcane_prompt.txt) vs [v2.1.0 baseline](evidence/sovereigns_benchmark_baseline.md)) and record expanded-roster routing, prompt-cache savings, and quality comparison evidence.

## `v2.3.0` Release (2026-12-20)

- [x] **`v2.3.0` Phase 1 (P0) — Unified Prompt Caching & Cache-Aware Cost Accounting** — Added `V014_llm_prompt_cache_telemetry.sql`, Gemini/OpenAI/Anthropic cached & cache-write token extraction, `_CACHE_MULTIPLIERS` & `estimate_cost_with_cache_breakdown()` in `llm_cost_ledger.py`, stable-prefix-first `_build_codegen_prompt` ordering, **Prompt Cache Savings** KPI card & 4-column provider table fix (`CostPanel.tsx`).
- [x] **`v2.3.0` Phase 2 — Fixed 6 Live Mission Bundle Defects (`mission-ea92df3e`)** — Raised security audit cap `4,000 → 64,000` chars (`_assemble_security_audit_code`), fixed Vite/TS `Dockerfile` generation (`deploy_exporter.py`), skipped stray root `generated.<ext>` placeholders (`workspace.py`, `phases_build.py`), added pinned `esbuild@0.25.0` TS bundling + WCAG `<3:1` contrast detection (`visual-qc`, `visual_qc.py`), added surgical polish diff prompts & phase category tags (`prompts.py`, `phases_runtime.py`), added empty-baseline recovery guard in PM Chat (`chat-helpers.ts`, `chat/page.tsx`), and compacted Milvus dynamic payloads `< 48 KB` (`milvus_store.py`).
- [x] **`v2.3.0` Phase 3 — 12-Model 4-Tier Catalog, Tiered Presets & Pod Auditor Escalation** — Added full Gemini 4 / OpenAI GPT-6 / Anthropic Claude 5 catalog including live-verified `gemini-4-helium`/`gemini-helium`, `openai-tiered` & `claude-tiered` presets alongside `gemini-4-tiered` & `Custom`, automatic economy→flagship escalation in `generate_pod_audit_verdict()`, and bumped desktop app to `2.3.0`.
- [ ] **`v2.3.0` Repeat Benchmark** — Run fresh *Sovereigns of the Arcane* mission ([prompt](benchmarks/sovereigns_of_the_arcane_prompt.txt) vs [v2.1.0 baseline](evidence/sovereigns_benchmark_baseline.md)) and record prompt-cache savings & quality comparison evidence.

## `v2.2.0` Release (2026-12-19)

- [x] **`v2.2.0` Upgrade (`85a9129b`)** — Zero-truncation (`prompts.py` `64k`/`32k`, `file_tree.py` `2M` chars/`250` files + `detect_truncated_source()`), deterministic `slice_quality_gate.py`, branching DAG / `auto_subdivide_oversized_slices(max_files_per_slice=4)`, parallel per-file recovery (`phases_build.py`), `V013_llm_usage_telemetry.sql` + live `live_execution` progress/token ticker + `Refresh` button, `select_adaptive_thinking_level()`, Qdrant UUID v5 `_point_id()` + live backfill (`238/238`), `RESEARCH_MODE`, Chat sidebar & pinned-footer fixes, and cached-QC/security-audit fail-closed hardening.
- [x] **Post-Release Stabilization & Per-Agent Model Overrides (`26aa9bda`, `63507ffb`, `e5f7d259`)** — Auto-upgraded legacy `gemini-4-argon` vault overrides (`agent_integrations.py`, `vault.ts`), normalized local vault models on read (`readLocalVaultFile`), eliminated Settings flicker via independent `/api/vault` loading + `Checking…` state + `502`/`503`/`504` offline handling, added `PATCH /api/vault` model-only updates + `getMissionVaultContext()` (`AGENT-*-API-KEY` fallback + `agent_routes_json`) wired end-to-end into `gateway/[...path]/route.ts`, `pm/feature-contract/route.ts`, and `agent_integrations.py`, fixed `api-gateway` `302` internal object-store redirect handling (`main.py`), raised `orchestrator` limits to `2g` / `2.0` CPUs (`deploy/docker-compose.yaml`), rebuilt images, and cleanly uninstalled/reinstalled `theFactory-MissionControl-Setup-2.2.0.exe` preserving `45` saved vault slots and `6/6` `.local` TLS certs.
- [ ] **`v2.2.0` Repeat Benchmark** — Run fresh *Sovereigns of the Arcane* Gemini 4 Tiered baseline ([prompt](benchmarks/sovereigns_of_the_arcane_prompt.txt) vs [v2.1.0 baseline](evidence/sovereigns_benchmark_baseline.md)) and record comparison evidence.
- [ ] **`v2.3.0` Phase 1 (P0) — Unified Prompt Caching & Cache-Aware Accounting** — Stable prompt prefix ordering, OpenAI `cached_tokens` extraction, `V014` cache columns, cache-aware `AGENT-04-ACCOUNTANT` pricing & Mission Cost Panel savings breakdown.
- [ ] **`v2.3.0` Phase 2 — 12-Model 4-Tier Multi-Provider Catalog & Knowledge Reindex** — Verify live `/models` IDs (Google / OpenAI / Anthropic), benchmark `gemini-helium` vs `gemini-4-hydrogen`, ship `Gemini / OpenAI / Claude Tiered + Custom` presets, add Pod Auditor Hydrogen→Carbon auto-escalation, and add controlled Knowledge Lake embedding reindex.

## Audit Remediation & Next Track (2026-12-14..2026-12-16)

- [x] `A01` (P0) — Exempt relative repo file paths (`>=2` slashes) from `API_KEY_B64` PII redaction (`pii_guard.py`), drop `[REDACTED-` paths in `file_tree.py`, and add Phase 0 Java `externalRef` deduplication & `[REDACTED-KEY].java` regression fixtures (`tests/services/test_phase0_audit_fixtures.py`).
- [x] `A02` (P1) — Quarantine blocked/failed/spend-cap delivery artifacts under `delivery_dir/.blocked/<mission_id>` across `_write_artifact_to_disk` (`phases_build.py`) and completion/compliance/dependency-absorption gates (`lifecycle.py`).
- [x] `A03` (P1) — Bind Output acceptance state to `revisionFingerprint` (`missionId`, `artifact_id`, `artifact_type`, `digest`), disable `Accept Code` while `loading`/blocked/empty, and parameterize download URLs by `artifact_type` (`OutputHeader.test.ts`).
- [x] `A04` & `A05` (P1) — Forward enforcement/harness env flags in `deploy/docker-compose.yaml` and align `WORKSPACE_ROOT=/sandbox-workspace/workspaces` across `.env.example` and `dependency-provisioner`.
- [x] `A06` & `A07` (P1) — Separate `port_cli_py_to_go` `reference_go/*` into `evaluator_files`, exclude `evaluator_files`/`reference_*` from source bundles, tighten `compute_honest_pass` (`DRY_RUN`/`started_only`/`REGRESSED`/`fallback`/`provenance_missing`), add `--strict`, and record live benchmark evidence in [brownfield_benchmark_latest.md](evidence/brownfield_benchmark_latest.md).
- [x] `A08` (P1) — Stage compiled baseline tests into `/tmp/work` (`baseline_verification.py`), distinguish `behavioural_evidence_state` (`verified`/`failed`/`unavailable`) + opt-in `require_evidence` (`equivalence_verifier.py`), and align docs to `MISSION_BEHAVIOURAL_ENFORCEMENT_ENABLED`.
- [x] `A09`, `A11`, `A12`, `A13`, `A14` (P1–P2) — Decode percent-encoded `file://` URIs safely (`workspace.py`), clamp Milvus `_point_id` to 63-bit `INT64` and keep post-warmup bounded `milvus_ready()` probes (`milvus_store.py`), bind ECDSA CycloneDX SBOM signatures to `missionId` + `artifactSha256` (`deploy_exporter.py`), and convert `PATCH /missions/{id}` to atomic row-locked `merge_mission_metadata_fields` (`storage_missions.py`).
- [x] `A10` & `A16` (P1–P2) — Enforce atomic pre-call spend reservations (`llm_cost_ledger.py`, `providers.py`), fail-closed `strict` spend caps & cached-QC live ledger refresh (`sow_store.py`, `phases_runtime.py`), shared `_evaluate_runtime_qc_gate` decision helper, and `ASYNC240` async staging extractions (`equivalence_execution.py`, `rqca_agent.py`, `sandbox_exec.py`, `tests/services/test_audit_a08_a10_a16.py`).
- [x] `A15` — Live-verified `/repo` (`Local Folder` & `Git URL` validation), `/missions/output` (`COMPLETE` vs `Blocked: Preservation` + exports), `/alerts`, and rebuilt Docker Compose + Windows NSIS desktop installer.
- [x] Supervised Beta Phases 1–3 UI (`F01`–`F04`, `F12`–`F13`) — Added Output `RequirementReceiptsPane` (`requirement-receipts.ts`), `/repo` Preflight Readiness Check (`repo-readiness.ts`), Home quick actions, typed recovery links (`recovery-options.ts`), and the 20-language Maturity Scorecard (`launch-pad.tsx`), with Vitest coverage (`50` files, `286` tests).
- [x] **Support Ring, 6-Lane Protocol Bus, Shared Knowledge Lake & Full 6-Database Integration (Phases 1–5)** — Kept all 6 data stores always-on (PostgreSQL, Redis, Qdrant, Milvus, Neo4j, SeaweedFS); refreshed `DESIGNER`/`AUDIO`/`HW`/`SECURITY`/`IS` personas; replaced default `AW1` with portable `hw_agent.py` target profiles; activated `AGENT-04-ACCOUNTANT` budget warnings (`>=75%`) & efficiency reports; added `record_support_agent_action` into digest-chained `agent_action_events`; wired `broker_throttle.py` + `rho` consumer + isolated `support_delta_verdicts` + collision-free 6-lane envelopes; dual-mirrored Knowledge Lake to Qdrant + Milvus with fallback + `index_mission_lesson` / `query_agent_context`; mirrored `visual_qc` screenshots to SeaweedFS; queried Neo4j `list_mission_graph` on returning projects; and added `deploy_exporter.generate_deploy_scaffold`, `compliance_scanner.scan_license_compliance`, `github_pr_exporter.generate_vc_changelog`, `testdata_agent.generate_boundary_test_vectors`, `dependency_absorption.run_dependency_hygiene_check`, and Pod Manager/Audit upgrades (`tests/services/test_support_ring_protocols_and_knowledge_lake.py`).
- [x] **Build Tiers, Industry Standards Research (`AGENT-06-IS`), Security/Crypto Engineering & Repair (`AGENT-05-SECURITY`), Tiered Docs Pack & DAG-Wave Parallel Sub-Agents** — Added `build_tiers.py`, `standards_research.py`, `security_engineering.py`, `documentation_pack.py`, `group_slices_into_waves` + bounded concurrent workers (`MAX_PARALLEL_SLICE_WORKERS=3`) in `sliced_execution.py`, parallel pre-build & delivery stages (`phases_build.py`, `phases_delivery.py`), 1-pass security repair with rollback (`phases_runtime.py`), Mission Control UI cards/wave indicator (`RequirementReceiptsPane.tsx`, `MissionProgressPanel.tsx`), and `tests/services/test_standards_security_docs_and_parallel_waves.py`.
- [x] **43-Agent Experience Design, User Stories/Journeys & Visual/Audio QC (`AGENT-42-DESIGNER`, `AGENT-43-AUDIO`)** — Added `AGENT-42-DESIGNER` (`gemini-4-carbon`) and `AGENT-43-AUDIO` (`gemini-4-neon`) across registry, personas, routing (`5 Carbon / 27 Neon / 11 Hydrogen`), Settings UI, and tests; added `experience_design.py`, `visual_qc.py`, digest-pinned `thefactory/sandbox-browser:1` + Web Audio `browser-smoke` telemetry, `phases_build.py` / `phases_runtime.py` 1-pass polish with rollback, `RequirementReceiptsPane.tsx` scorecard, and `tests/services/test_experience_design_and_visual_qc.py`.
- [x] Feature Roadmap (`F05`–`F10`, `F15`–`F20`) — Implemented [the implementation plan](IMPLEMENTATION_PLAN_2026-12-12.md) Phases 4–8 (`V012` project decisions/versions, change-order diff & restore workspaces, prototype options & redacted workflow replay, paired port equivalence & component DAG integration, release rollback rehearsal, sanitized maintenance intake, validated starter kits `kit-dispatch-form@1.0.0`/`kit-reporting-cli@1.0.0`, and holdout/dual-candidate experiments), packaged in `theFactory-MissionControl-Setup-2.0.0.exe`, live-verified UI (`0` errors) and V012 APIs (`200`), and verified `6/7` live strict brownfield benchmark passes (`c_buffer_lib`, `csharp_net_console`, `flask_legacy_py`, `maven_legacy_java8`, `php7_legacy_app`, `port_cli_py_to_go` all `COMPLETE | PRESERVED`; `express_cjs_node` blocked in `mission-098ed162` on offline `require('express')` test edit after passing in `mission-f30f4f42`) alongside `Live Stack Gate` CI fail-closed test alignment (`F11` & `F14` tracked alongside supervised runtime settings).

## Current Status

**COMPLETE — 2026-12-13: Full-Stack Debugging & Error Sweep Remediation + Docker/Desktop Rebuild.**
- Fixed Milvus gRPC missing RPC timeouts & cache eviction (`milvus_store.py`), converted optional adapter readiness checks across `/health`, `/readyz`, `/internal/operations/summary`, and `/internal/operations/agents` to concurrent `asyncio.wait_for`-bounded probes (`orchestrator/main.py`, `routes/operations.py`), and made `api-gateway` internal proxy timeout configurable (`GATEWAY_INTERNAL_TIMEOUT_SECONDS=10.0`).
- Registered `POD_{A..D}_SERVICE_API_KEY` and `AUDIT_SERVICE_API_KEY` in `orchestrator/settings.py` & `deploy/docker-compose.yaml` to eliminate worker `401 Unauthorized` rejections under desktop `backend.env` key separation.
- Updated `audit-worker` to cleanly acknowledge `agents.telemetry.v1` heartbeats on `missions.state` without DLQ errors, added pinned OpenTelemetry packages to `pod-worker`/`protocol-bus-mcp`/`dashboard`/`audit-worker`, migrated `jsonschema.RefResolver` → `referencing.Registry`, fixed 3 backend test/isolation issues (`ruff` & `pytest -n auto` `0` failures), renamed `vitest.config.mts`, locked `MCP_HOST_BIND=127.0.0.1`, reset corrupted `thefactory-app_milvus-data`, rebuilt containers, reinstalled `theFactory-MissionControl-Setup-0.1.0.exe`, and verified all live endpoints & Mission Control UI views.

**COMPLETE — 2026-12-12: Autonomous QC Blocker Research/Escalation, Lunar Tactics Validation & Gemini 4 Role-Tiered Fleet.**
- **Autonomous QC Research & Multi-Turn Repair (`needs_user_input == false`):** Added `.ts`/`.tsx`/`.js` symbol/export/method indexing (`cross_file_check.py`), sandbox `tsc --noEmit` verification (`rqca_agent.py`), `AGENT-41-RQCA` root-cause research (`research_qc_blocker`), `fault in {"test", "both"}` test correction, post-repair artifact re-export (`phases_runtime.py`, `lifecycle.py`), and `POST /v1/missions/{id}/resolve-qc-block`. Live-proven on 12-file **Lunar Tactics** (`mission-8b072857` autonomously repaired in 3 turns to `COMPLETE`, `tsc --noEmit` / `vitest` `6/6` / `vite build` exit `0`, live Chromium playtest `0` console/page errors).
- **PM Chat Escalation (`needs_user_input == true`):** Added `build_pm_qc_escalation` (`AGENT-01-PM`), `MISSION_QC_DECISION_REQUIRED` events, `/missions/detail` `QC Blocker Resolution` banner, and `/chat?resolveBlockedMissionId=<id>` rendering `ChatClarificationPanel` with SOW-style selectable options (verified live on preservation-blocked `mission-46132fb2`).
- **Gemini 4 Role-Tiered Agent Routing (`gemini-4-tiered`):** Replaced deprecated `gemini-4-argon` with role-tiered `gemini-4-carbon` (`4` agents, `32K` out), `gemini-4-neon` (`26` agents, `65K` out), and `gemini-4-hydrogen` (`11` agents, `65K` out) across `agent_integrations.py`, `capabilities.py`, `providers.py`, `llm_cost_ledger.py`, blended `sow_estimator.py`, `api_gateway/main.py`, `vault.ts` auto-migration, `settings/model-options.ts`, `.env.example`, and `docker-compose.yaml`, verified live (`4/26/11` split) and packaged into the Windows desktop installer.

**COMPLETE — 2026-12-11: Live Human-User Browser & Brownfield UI Validation + Full Remediation Pass.**

- Driven live Mission Control desktop/UI flows as a human operator for both multi-slice HTML5 **Dungeon Chomp** (`mission-7f75d04d` → `COMPLETE`, `browser-smoke PASS` after 1-attempt surgical repair, all 5 files + `.patch` verified) and three `/repo` ZIP brownfield missions (`c_buffer_lib` `DEBUG_REPAIR` `COMPLETE`/`PRESERVED`, `flask_legacy_py` `FEATURE_ADD` cleanly blocked at preservation gate with rollback, and `port_cli_py_to_go` `PORT` `COMPLETE` with `10/10` vectors `passed`).
- Fixed all uncovered issues across Mission Control & Orchestrator (`review-approvals.ts` HMAC normalization, `keyboard-shortcuts.tsx` input guard, `phases_build.py`/`workspace.py`/`archive.ts` `__pycache__` filtering + sliced `generated_code`, `llm_delegation/text.py` filename-safe clarifying questions, `sliced_execution.py` `MIGRATION_NOTES.md` target/preservation resolution, `repo/page.tsx` + `equivalence_verifier.py` 20-language `PORT` flow, `OutputHeader.tsx` blocked-delivery guard, `slice-delivery.ts` + `MissionProgressPanel` + `.phase-step` CSS, `PATCH /v1/missions/{id}` inline rename, `StatusBadge` + `/missions` overflow, `/settings` `<h2>`, `/projects` `aria-label`s, `.patch`/`SBOM` exports, `CostPanel` fallback, 404 `ShellFooter`, multimodal Data URI `pii_guard.py` exemption + `_SECRET_LIKE_PATTERN` lookbehind (`llm_delegation/text.py`), `ORCHESTRATOR_ADMIN_API_KEY` maintenance proxy + writable temp diagnostics fallback (`system_maintenance.py`), `mission_types.py` brownfield aliases + `run_brownfield_benchmark.py` `DRY_RUN` scoring, and `Edit Feature Contract` modal layout), updated containers, reinstalled the desktop app, and live-verified diagnostics export (`HTTP 200`), multimodal PNG SOW drafting, and modal layout.

**COMPLETE — 2026-12-10: Tier 2/3 Specialist Validation (20/20 All-Language Equivalence Passed) & Blocked-Mission Cleanup.**
- **Live 9-Language Tier 2/3 Validation (`tier23-spec-validation-2026-12-10` through `tier23-spec-rerun3-2026-12-10`):** Completed end-to-end live `sum_integers` validation across all 9 Tier 2/3 languages (`r` `12/12`, `julia` `8/8`, `matlab` `7/7`, `cpp` `7/7`, `zig` `8/8`, `mathematica` `11/11`, `ocaml` `8/8`, `c` `7/7`, `haskell` `12/12`), achieving **20/20** all-language specialist coverage (`COMPLETE` + `contract_oracle` behavioural equivalence `passed`) alongside **0** completion-blocked missions (`missions-completion-blocked` alert cleared).
- **Fixes shipped:** Native build-file filtering (`Makefile`, `CMakeLists.txt`, `build.zig`, `dune-project`, `.cabal`) and PascalCase/folder `Test*` filtering (`file_tree.py`, `normalizers.py`, `phases_build.py`), multi-file C/C++/Haskell(`-v0`)/OCaml compilation (`rqca_agent.py`), `libc`/stdlib and `.cabal` local package filtering (`rqca_classification.py`, `equivalence_execution.py`), single-line `_SECRET_PATTERNS` (`security_compliance.py`), and pinned `thefactory/sandbox-zig:1` (`0.13.0`) & `thefactory/sandbox-mathematica:1` (Mathics3) images + codegen hints (`prompts.py`, `factory-stack.ts`, `ci.yml`, `release.yml`, `verify_sandbox_images.py`).

**COMPLETE — 2026-12-09: Tier 1 Specialist Validation, Dependency Remediation & Screenshots.**
- **Security & Dependabot (`#756`–`#758`, `6cee875`):** Remediated all 14 Mission Control npm Dependabot alerts (`cross-spawn`, `minimatch`, `tar`, `ws`, `@electron/asar`, `glob`, `@lhci/cli`), removed obsolete `@lhci/utils` patch, removed stale `COPY patches ./patches` in `apps/mission-control/Dockerfile`, pruned stale branches, and synced `main` & `backup/main` (`0` open Dependabot alerts).
- **Live 11-Language Tier 1 Validation (`tier1-spec-validation-2026-12-09` through `tier1-spec-rerun6-2026-12-09`):** Ran live `sum_integers` CLI + unit test missions across `python`, `javascript`, `typescript`, `ruby`, `php`, `rust`, `go`, `java`, `csharp`, `kotlin`, and `scala`; fixed `_SECRET_PATTERNS` false positives on long numeric literals (`security_compliance.py`), entrypoint scoring + primary-source vs test/config filename selection across single-shot and sliced builds (`file_tree.py`, `normalizers.py`, `phases_build.py`), Kotlin/Scala Maven & bare stdlib recognition (`rqca_classification.py`), test-only dep filtering + Scala main class resolution + sibling path staging in equivalence (`equivalence_execution.py`), Deno `--sloppy-imports` + TypeScript ESM/`process.exit` & Vitest `node:fs`/stdin prompt guidance (`rqca_agent.py`, `prompts.py`, `generators_artifacts.py`), and Go 64MB `/tmp` tmpfs build+run handling (`rqca_agent.py`); rebuilt containers + desktop installer and reinstalled locally. Result: **11/11 `COMPLETE`** and **11/11 contract-oracle equivalence `passed`** (`9/11` passing both Runtime QC tests and equivalence; `rust` and `go` passing compiled build + equivalence). Refreshed all 16 `docs/screenshots/*.png` captures.

**COMPLETE — 2026-11-25: Code generation timeouts ("Dungeon Chomp" did not finish).**
- **Cause:** every specialist codegen call timed out at exactly 180 s (`GEMINI_TIMEOUT_SECONDS`) — even a single-file slice. `_post_with_retry` retried each timeout 3 times, the three SOW slices each did so, and fusion ran codegen again: 12 x 180 s ≈ 36 min. Empty slices were recorded `PRESERVED`/verified, the mission carried on with 0 characters of code and ended parked in VERIFIED behind a generic "build artifact FAILED" completion block. The log said only "network error ()" because an httpx timeout's message is empty. Separately, the specialist planner never received the SOW (`_mission_context` held only the prompt and ids), so it planned a two-file stub and asked for clarification.
- **Fixes:** codegen calls get `LLM_CODEGEN_TIMEOUT_SECONDS` (default 600 s; other calls keep their provider timeout); `httpx.ReadTimeout` is no longer retried (connect/pool errors still are) and errors are logged with their type; a slice whose codegen returns no files stops with `MISSION_SLICE_REGRESSED` / `verdict: NO_OUTPUT` instead of being verified; empty codegen fails the mission immediately (`MISSION_FAILED`, `metadata.failure_reason`, transition SPECIALIST_ASSIGNED → FAILED); the planner receives `feature_contract` and `mission_contract`; Home shows why a mission failed.
- **First rerun (2026-11-25, `mission-de8f749e`):** timeouts were gone and the planner used the SOW, but slice 1 (4 files) came back after ~4.7 min with `finish=MAX_TOKENS` (96,303 chars, invalid JSON) — high-effort thinking shares the output budget and codegen set no `maxOutputTokens`. The mission failed fast with "Code generation returned no files for slice slice-1" (instead of the old 37-minute crawl). Follow-up fixes: codegen requests `maxOutputTokens` = `LLM_CODEGEN_MAX_OUTPUT_TOKENS` (65536, verified accepted by `gemini-4-argon`) with `LLM_CODEGEN_THINKING_LEVEL` (`medium`); a multi-file slice that returns nothing is retried one file per reply, each seeing the files already written; truncated replies log output/thinking token counts. The pod-manager step took 8 min in that run (one slow Gemini call, succeeded) — provider latency, not a code fault.
- **Second rerun (2026-11-30, `mission-4b4343e4`, with the above):** failed again on slice 1 after 23.5 min. Every reply — including the per-file retries — stopped at exactly **32,768 output tokens** with `finish=CONTINUATION` (~95k chars): `gemini-4-argon` caps one reply there regardless of `maxOutputTokens`, and **the codegen prompt ignored `active_slice`**, asking every slice (and every single-file retry) for the whole SOW tree and inviting it twice (`files` + `generated_code`). Five truncated replies also opened the Gemini circuit breaker. Fixes: the codegen prompt names the slice's files ("Write ONLY these files"), shows files already written, and asks for each file once in `files`; a truncated codegen reply (`CONTINUATION`/`MAX_TOKENS`) is continued up to 2 times and joined; truncation is no longer counted as a provider failure by the circuit breaker.
- **Third rerun (2026-11-28, `mission-4581f0d9`, with the above):** **code generation now works** — all 3 slices produced files (41,800 chars), the bundle packaged, equivalence passed (no vectors), security warned. It took ~15 min and ended **COMPLETION_BLOCKED** in VERIFIED for two reasons: (1) **Runtime QC failed** because the Tester wrote **Jest** tests while the vendored node runner executes **Vitest** — all 8 failed with "jest is not defined"; (2) the **spend cap**: $0.281 actual against a $0.099 cap ($0.056 quote, ≈5x). Fix for (1): the Tester prompt now names the runner's framework per language (`_RUNNER_TEST_FRAMEWORK` in `generators_artifacts.py`: vitest for JS/TS with "never jest.*", pytest, JUnit 5, xUnit, …) and the fallback test framework is `vitest`. (2) is the queued "4x quote cap + stop/continue" item — note even 4x would not have covered this run.
- **Fourth rerun (2026-11-30, `mission-80e4b48e`, orchestrator image `f0eab7f01f96` from `2af6ec0`, reinstalled desktop app):** codegen again succeeded (3 slices in ~9 min), the Tester wrote **Vitest** tests (`js_game.test.js`, `framework: vitest`) and the runner executed them — the Jest fix holds. ~17 min to **COMPLETION_BLOCKED** in VERIFIED. Runtime QC still FAIL: all 8 tests died in the Tester's own hand-made DOM stub (`style: {}` → "card.style.setProperty is not a function"); the node sandbox image has Vitest but **no jsdom**, so tests of browser code depend on the Tester stubbing the DOM completely. RQCA repair ran this time (2 attempts, not dry-run) but did not fix it — it repairs the artifact, while the defect was in the test. Spend cap blocked again: $0.436 actual vs $0.099 cap ($0.056 quote, ≈7.8x). **Decisions:** (a) DOM strategy — **done 2026-11-30:** jsdom 29.1.1 vendored into the node sandbox image, `run-tests` switches DOM-touching tests to vitest's jsdom environment, the Tester is told not to stub the DOM (verified offline under the production sandbox flags); (b) still open: the spend-cap multiplier / continue option, since quotes are running 5–8x low for multi-slice builds. Cosmetic: slices report `cost_usd: 0.0` and `diff_stat.files_changed: 0`.
- **Fifth rerun (2026-11-30, `mission-bb6e5bcc`, orchestrator `41a648c32774` + jsdom node sandbox `513eab5cb3af`, reinstalled desktop app):** 3 slices generated, ~22 min to **COMPLETION_BLOCKED** (spend cap: $0.402 actual vs $0.099 cap, $0.056 quote, ≈7.2x). jsdom loaded (the vitest run reports a jsdom environment), but no test ran: the Tester's file was cut at the **10,000-char `test_code` cap** mid-statement and vite could not parse it. Investigating also found the delivered output held only `js/game.js` + `README.md` — **sliced greenfield missions kept only the last slice's files** (same in rerun 4; this is also why slices show `files_changed: 0` / empty `commit_sha`: no workspace is bound during slicing). The Tester also only ever saw the first 8,000 chars of the artifact, so it re-typed index.html by hand. **Fixed 2026-11-30:** slice files are merged into `generated_output`; runtime QC matches the flattened primary filename; the Tester sees the whole bundle under the staged names and its test code is kept to 48,000 chars. Also found: each launch of the desktop app retags `ghcr.io/.../thefactory-sandbox-*:v0.1.0` onto `thefactory/sandbox-*:1`, so a rebuilt sandbox image must also be retagged to the ghcr name or the stale image comes back.
- **Sixth rerun (2026-11-30, `mission-56043869`, orchestrator `fc9eb93fb04f`):** all **7 files** delivered (slice merge works), ~20 min to COMPLETION_BLOCKED (spend cap: $0.292 vs $0.099 cap). For the first time the tests **ran: 2 of 8 passed**. Offline reproduction against the same bundle split the 6 failures into harness problems and real defects. Harness: the sandbox staged files flat, so `index.html`'s `js/config.js` did not exist; and the game starts on `window` `DOMContentLoaded`, which jsdom had already fired, so `DC.game` was never created. Real cross-slice defects, now visible: `game.js` calls `hero.gainXP()` but `entities.js` defines `gainXp()`; `index.html` has an empty `#class-cards-container` while `game.js` looks for static `.class-card`s. Self-repair did not run usefully: it asked the model to return the whole tree, the reply hit the 32,768-token cap, the continuation got HTTP 429 three times, and it stopped `llm_unavailable` — and it only showed the model the first 32,000 chars (index.html + styles.css). **Fixed 2026-11-30:** later slices see earlier slices' files; subdirectory files are staged at their paths; the Tester re-dispatches DOMContentLoaded/load; repair asks for changed files only and sees up to 120,000 chars.
- **Seventh rerun (2026-11-30, `mission-a6d53232`, orchestrator `ac7660f649d7` with all of the above): not a test of the fixes.** Every Gemini call returned HTTP 429 `RESOURCE_EXHAUSTED` — "Your project has exceeded its monthly spending cap" (Google AI Studio project spend cap, not a rate limit). The circuit breaker opened after 5 failures and the mission FAILED at slice 1 with "Code generation returned no files". **Blocked on the operator:** raise the Gemini project's spend cap at AI Studio (or wait for the monthly reset), then rerun to validate the sixth-rerun fixes live. Note: a spend-cap 429 is permanent for the month; retrying it 3x per call and then reporting "no files" hides the cause — worth surfacing as a provider-quota failure (follow-up).
- **Root-cause fixes (2026-11-30, branch `claude/complete-qc-fix`, PR #737 stacked on #736 — both open 2026-12-01), replacing the rerun-by-rerun patches:** (1) sliced builds always commit into a mission workspace (empty for greenfield); (2) browser apps are gated by a deterministic jsdom smoke check (`browser-smoke`) — on rerun 6's bundle it finds the real crash `js/game.js:365 loadFloor: floorDef undefined` after Start — with model-written tests advisory once it passes; (3) a static cross-file check catches seams like `gainXP` vs `gainXp` (found exactly that, nothing else, on rerun 6's bundle); (4) failing generated tests are triaged, and wrong tests get one corrected attempt before any code repair; (5) spend cap 4x the likely quote, quote scales with file count, SOW choice "stop and ask me / keep going"; an exhausted provider account is not retried and is named in the failure. **Still open:** a "stop and ask me" pause has no resume path yet (the mission stays blocked; relaunch with "keep going"); live validation needs the Gemini project spend cap raised.
- **Eighth rerun (2026-11-30, `mission-5875a911`, reinstalled app, orchestrator `e14378de86ad`, node sandbox `3296374542fc`):** Gemini still refused (monthly spend cap). The new quota handling worked live: one call, no retries, circuit opened at once, mission FAILED in ~4 s with "the LLM provider account is out of quota (gemini: Your project has exceeded its monthly spending cap...)". The QC fixes still await a live run once the cap is raised.
- **Open follow-ups (resolved 2026-12-09):** RQCA surgical repair now preserves the original `filename`, `dependencies`, `usage_example`, and `provisioning_manifest` across partial repair bundles so re-QC does not degrade to HTML `DRY_RUN`; `GENERATED_OUTPUT_CREATED` now falls back to `len(generated_code or code)` for `code_length_chars`.
- **Tests:** slice-scoped prompt, continuation joining, breaker not tripped by truncation, retry/timeout, codegen request budget, empty-slice, per-file retry, empty-codegen + planner-context, imported-source (brownfield), and Tester-framework cases; backend suite, Vitest and e2e pass. The fourth rerun's result is recorded below.

**Start here:** `docs/HANDOFF_CURRENT.md` → "Start here (2026-12-23)" has the current state (`v2.5.0` stabilized through `dbf115c5`, 8 live-test bugs fixed and re-verified, Knowledge Lake `33/33` packs / `500` playbooks live-verified at `$0.00`, Docker `:v2.5.0` stack healthy, signed installer rebuilt and awaiting manual UAC reinstall).

**COMPLETE — 2026-11-23 (later): Mission Control page-by-page review fixes and PM chat timeout.**
- **PM chat "fallback" was a browser timeout:** `createPmFeatureContract` aborted after 30 s while a grounded, high-effort SOW takes 30–60 s (Gemini is allowed 180 s). The chat then silently substituted a Builder preview labelled "local fallback" while the real contract finished server-side seconds later. Timeouts are now aligned (gateway 220 s → Next route 230 s → browser 240 s), Chat reports a real PM failure and keeps the message instead of substituting a Builder result, and `_call_gemini` logs unparseable replies. Verified: "build me a RPG version of pac man" returned a real contract in ~35 s.
- **PM "still working" indicator (`chat/components/PmThinkingIndicator.tsx`, `app/lib/pm-progress.ts`):** while the PM drafts, Chat shows a live elapsed timer, the stage a draft is typically in, and a time-based progress bar labelled as an estimate (the PM call has no server-side progress events), turning amber with a "taking longer than usual" note after 90 s.
- **Completion-blocked missions:** new `orchestrator/mission_attention.py` (system-mission and completion-blocked rules) and `app/lib/mission-status.ts` (UI mirror). `/internal/operations/summary` excludes the two Knowledge Lake bootstrap rows and adds `blocked_mission_ids` and `knowledge_embedding_provider`; the blocked alert names its missions with a real first-seen time and clears when none remain; blocked missions show as amber "Blocked" with the gate and reason everywhere.
- **Spend-cap blocks were recorded as runtime-QC failures** (`mission_flow_v2/lifecycle.py`): six live missions passed QC but were parked as "runtime QC did not pass". The chain trace now records `gate: spend_cap` with actual/cap USD.
- **Duplicate heartbeat synthesizer:** `main.py` still held and ran its own copies of the heartbeat functions after the extraction to `heartbeat_service.py`, so fixes there never ran (including F6 "synthesized agents claim no live probe"). `main.py` now re-exports the `heartbeat_service` versions; synthesized agents ignore blocked and system missions, and Deployment no longer counts completed missions as queued work.
- **Database diagnostics** count rows exactly below 200k (pg `reltuples` showed 0 artifacts / 0 knowledge rows on a young install).
- **Desktop app:** mission output moved from the install folder (deleted on uninstall; unwritable under Program Files) to `%APPDATA%\theFactory Mission Control\output` via `MISSION_OUTPUT_HOST_ROOT` / `MISSION_OUTPUT_ROOT`; the embedded server keeps a stable port (`embedded-port.json`, default 47631) so browser storage (chat history, tour) survives restarts.
- **UI:** Home counts (in progress / complete / needs attention) and a Needs Attention list; readable mission titles and search across Missions, History, palette, Audit; History filters fixed ("Completed" matched VERIFIED); Missions layout no longer collapses at the 1024 px window minimum; page headers wrap; Agents grid renders all rows; Performance rebuilt on real mission data; `/dashboard` redirects to `/`; Ctrl+K finds pages; Settings shows live runtime values (dead browser-only preferences removed), real version, and a bulk "apply key to all agent slots"; Prune asks for confirmation; Chat composer layout; disabled-button styling; CSP `frame-ancestors` moved to a header; Builder and LogicNodes removed from the sidebar (routes kept; LogicNodes linked from mission detail).
- **Verification:** backend 2,516 passed / 0 failed (live tests pointed at an unreachable URL so no live missions were created); Mission Control `tsc` + Vitest 258/258; rebuilt orchestrator, api-gateway, mission-control images and reinstalled the desktop app; pages re-checked in the browser at 1366 px and 1024 px.

**COMPLETE — 2026-11-23: Full App Review Remediation & Mission Control Localhost Guard (PRs #693, #694, #705).**
- **Mission Control DNS-rebinding / CSRF guard (`apps/mission-control/proxy.ts`, `app/lib/server/request-origin-guard.ts`):** With `OPERATOR_SESSION_BYPASS=true` (desktop embedded server, compose `127.0.0.1:3100`) any web page could read mission data through a DNS-rebound Host and send cross-site `text/plain` POSTs to `/api/vault`. A Next 16 proxy now pins `Host` to `localhost` / `127.0.0.1` / `[::1]` while the bypass is on (`421`; `MISSION_CONTROL_ALLOWED_HOSTS` admits extra names and is then enforced even without the bypass) and refuses requests Fetch Metadata marks `cross-site` / `same-site`, or unsafe methods with a foreign `Origin` (`403`). Top-level page navigations and non-browser clients (no `Origin`, no Fetch Metadata) still pass. Also fixed the `??` fallback so a blank `MISSION_CONTROL_ADMIN_KEY` / `MISSION_CONTROL_SESSION_SECRET` (compose passes `""`) falls back to `VAULT_ADMIN_KEY`.
- **`research.fetch` DNS pinning for HTTPS (`orchestrator/agent_tools.py`):** `_PinnedTransport` / `_PinnedNetworkBackend` dial the validated IP for http *and* https while keeping SNI, certificate checks and the `Host` header on the original hostname; validation fails closed on DNS failure and rejects every non-global address (CGNAT, benchmarking, documentation, IPv4-mapped loopback). 14 tests in `tests/services/test_agent_tools_ssrf_unit.py`.
- **Language maturity badge driven by the generated matrix:** `scripts/generate_language_maturity.py` now also writes `apps/mission-control/app/lib/language-maturity.generated.json` (checked by `--check`); `languageMaturityTier` reads it instead of hard-coded sets, returns `null` for unknown languages and no longer labels regex-backed languages as AST.
- **Sliced codegen (`mission_flow_v2/phases_build.py`):** sliced builds get the AIM summary and Knowledge Lake context like single-shot builds, and header-less output is named by language (`main.go`, `Main.java`, `main.rs`, ...) instead of `inline_source.txt`.
- **CI:** fixed the red `test_sow_document_unit.py` repo-bundle check that followed the `_prepare_specialist_plan` split; `main` CI green again.
- **Verification:** Mission Control `tsc --noEmit` + Vitest (`40/40` files, `246/246` tests); targeted pytest suites green; production `next build` + `next start` and the rebuilt, reinstalled desktop app probed on both the embedded port and `:3100` (foreign Host `421`, cross-site POST `403`, same-origin `200`).
- **Still open:** Live Stack Gate and Weekly Qualification remain red (staging/qualification provider keys); per-launch desktop secret to replace the blanket `OPERATOR_SESSION_BYPASS` not done; uninstaller leaves `.next/server/route-cache` in the install folder.

**COMPLETE — 2026-11-16: Full-Stack Code Review, Security Hardening, Bug Remediation & Regression Verification.**
- **API Gateway (`services/api-gateway/api_gateway/main.py`, `routers/{missions,operations}.py`):** Enforced OIDC on `/v1/stream/state` regardless of operator flag override, upgraded `/v1/sows`, `/v1/pm/feature-contract`, and `/v1/operations/alerts/{alert_id}/state` to `_require_mutation_access`, added `_validate_path_identifier`, moved `_gemini_builder_preview` API key to `x-goog-api-key` header with type-only exception logs, propagated upstream `4xx` responses, cleaned up failed non-idempotent vaults, hardened idempotency replay vault preservation and `processing` TTL, and wired mTLS context into internal state forwarding.
- **Shared Runtime, Pod Worker & Protocol Bus (`shared_runtime/atomic_io.py`, `pod_worker/{main,refined_ir,toolchains}.py`, `protocol_bus/mcp_server.py`):** Added cross-process `file_lock`, catalog index locking + git timeout, `toolchains.py` path-traversal/timeout guards, pod-worker `xautoclaim` recovery + production service-key guards, and Protocol Bus `_require_mcp_api_key` (`401`/`403`) on `/send`, `/dlq`, and `/lane-stats` + bounded `REPLAY_TTL_SECONDS` + Redis pipelining.
- **Orchestrator (`orchestrator/{sandbox_exec,rqca_agent,sliced_execution,workspace,workspace_indexer,context_pack,runtime,main}.py`, `routes/{missions,operations}.py`, `mission_flow_v2/phases_{build,runtime}.py`):** Enforced `validate_docker_bin`, routed RQCA compose via `run_compose_in_sandbox` (blocking bypass when `SANDBOX_EXECUTOR_URL` is set) with hardened compose constraints (`65534:65534`, `pids_limit: 64`, `memswap_limit`, internal network), fixed async/await and bundle-shape bugs across `sliced_execution.py`, `phases_build.py`, and `phases_runtime.py`, made `create_mission` fail closed (`503`) on vault unavailability, logged unhandled lifecycle task exceptions safely in `runtime.py`, batched Knowledge Lake syncs, and added `_rmtree_force` + incomplete `.git` handling on Windows in `workspace.py`.
- **Mission Control & Electron (`apps/mission-control/`):** Fixed `"x-internal-api-key"` -> `"x-api-key"` mismatch on workspace import/review calls, guarded proxy SSRF/traversal/JSON failures, hardened `branchLooksValid` & ZIP sync bounds, standardized `parseJsonObject`/`readTrimmedString`, moved Gemini preflight key to `x-goog-api-key` with secret redaction and `0o600` vault persistence, resolved `Code.exe` directly (`shell: false`), restricted `SHELL_OPEN_ARTIFACT_DIR` to allowed existing directories, tightened CSP & HTTP security headers, lazy-loaded `CommandPalette`, sanitized error pages, capped chat attachments & session storage blobs, eliminated unsafe `unknown` casts, and upgraded `next` from `16.4.3` to `16.4.6` (`GHSA-mfr8-8qww-v76h`, `npm audit --audit-level=moderate`: `0 vulnerabilities`). Rebuilt modified service images (`orchestrator`, `api-gateway`, `pod-worker`, `protocol-bus-mcp`, `mission-control` at `:v0.1.0` / `:latest`) and cleanly uninstalled, rebuilt, and reinstalled `theFactory-MissionControl-Setup-0.1.0.exe`.
- **Verification:** `python -m pytest -q -rs` (`2484` passed, `5` skipped opt-in/Windows-POSIX, `0` failed), Mission Control `npm run lint` + `npx tsc --noEmit` + Vitest (`39/39` files, `227/227` tests), `python -m ruff check`, `python -m bandit -r services shared_runtime scripts -ll -ii -q`, `validate_schemas.py`, `export_openapi.py --check`, `validate_documentation.py`, and `production_review_audit.py` (`23/23`).

**COMPLETE — 2026-11-15: GitHub Security, Dependabot & CodeQL Remediation (`basic-ftp`, Bandit `B310`/`B314`, CodeQL `py/command-line-injection` & `py/path-injection`) + Desktop Installer Rebuild.**
- **Dependabot #260 (`apps/mission-control/package.json`, `package-lock.json`):** Updated `basic-ftp` override from `6.2.3` to `6.2.4`; `npm audit --audit-level=moderate` reports `0 vulnerabilities`.
- **Bandit SAST Remediation (`scripts/run_brownfield_benchmark.py`, `services/orchestrator/orchestrator/baseline_verification.py`):** Replaced `urllib.request.urlopen` with scheme-validated `httpx.Client` (`B310`), and rejected `<!DOCTYPE`/`<!ENTITY` DTD declarations in `parse_junit_xml` (`# nosec B314`).
- **CodeQL Hardening (`dependency_provisioner.py`, `aim_generator.py`, `workspace.py`):** Added package-manager binary allow-list (`_ALLOWED_PM_BINS`) + control-character validation + explicit `shell=False` in `_run_no_exec_command`, and added `os.path.abspath`/`os.path.normpath` prefix containment checks across cache, manifest, AIM, and workspace paths; verified with `ruff check`, `bandit -r services scripts -ll -ii`, `validate_documentation.py`, and Mission Control `npm run lint && npm run test`.

**COMPLETE — 2026-11-13: Phase 7 of 7-Phase Brownfield Upgrade Plan (`GEMINI_NEXT_PHASE_PLAN_2026-11-13.md` — "Sliced execution, the PM in the loop, PR delivery").**
- **Topological Sliced Execution, Checkpoints & Migration Notes (`services/orchestrator/orchestrator/sliced_execution.py`, `mission_flow_v2/{transitions,phases_build,phases_delivery}.py`, `models.py`, `routes/missions.py`):** Added `MISSION_SLICE_STARTED`, `MISSION_SLICE_VERIFIED`, `MISSION_SLICE_REGRESSED`, and `MISSION_SLICE_PAUSED` to `V2_EVENT_TO_PHASE` and `EventType` (with `docs/openapi/orchestrator.v1.json` resynced). Implemented `topological_sort_slices`, `execute_mission_slices` (per-slice `build_specialist_context_pack`, `mission <id>: slice <id>` Git commits, `evaluate_preservation_gate` verification with bounded self-repair, crash-resumable `slices_completed` / `mission_charter.checkpoint` persistence via `storage.update_mission_metadata`, and `pause_after_slice` checkpoints), `apply_slice_change_order` (preserving completed slice commits), and `generate_migration_notes` (`MIGRATION_NOTES.md` persisted to workspace & ZIP bundles while leaving greenfield single-shot builds unchanged).
- **Opt-In Vaulted GitHub PR Exporter & Mission Control UI (`github_pr_exporter.py`, `apps/mission-control/`, `Makefile`, `.github/workflows/ci.yml`):** Added opt-in `export_mission_as_github_pr` reading `github_token` exclusively from `shared_runtime.mission_vault` while rejecting/scrubbing plaintext tokens in metadata (`validate_no_plaintext_github_token`); added `sliced_execution.py=80` and `github_pr_exporter.py=80` CI/Makefile coverage floors; added `apps/mission-control/app/lib/slice-delivery.ts` + `slice-delivery.test.ts` and Slice Timeline / `MIGRATION_NOTES.md` preview & download / GitHub PR delivery views in `DeliveryPanel.tsx` & `detail/page.tsx`.
- **Verified:** Full backend `pytest` + `check_coverage_thresholds.py` (`Line: 87.71%`, `Branch: 75.58%`, `Mixed: 84.58%`, all enforced module floors passing including `sliced_execution.py` `88.73%`, `github_pr_exporter.py` `90.00%`, `workspace.py` `83.87%`), `ruff check`, `generate_language_maturity.py --check`, `validate_schemas.py`, `export_openapi.py --check`, `check_env.py`, `production_review_audit.py` (`23/23`), `run_brownfield_benchmark.py --mode offline` (`7/7` corpus valid), Mission Control `npm run lint` + Vitest (`39/39` files, `222/222` tests), and `docs/evidence/phase7_sliced_execution_pr_delivery_2026-11-13.json`.

**COMPLETE — 2026-11-13: Phase 6 of 7-Phase Brownfield Upgrade Plan (`GEMINI_NEXT_PHASE_PLAN_2026-11-13.md` — "Behaviour baseline, characterisation tests, preservation gate, & PORT dual-run").**
- **Baseline Capture, Characterisation Tests & Enforced Preservation Gate (`services/orchestrator/orchestrator/baseline_verification.py`, `mission_flow_v2/phases_runtime.py`, `Makefile`, `.github/workflows/ci.yml`):** Implemented `capture_workspace_baseline` (multi-ecosystem JUnit XML/pytest/Go/TAP/Node/PHPUnit/Maven test result parser, offline `/deps:ro` cache mount via `sandbox_exec.run_in_sandbox`, pre-existing failure separation, `.thefactory/baseline.json` persistence excluded from git diffs), `generate_characterisation_tests` (running against baseline and committing **only** baseline-passing tests onto `thefactory/baseline-tests`), and `evaluate_preservation_gate` (`PRESERVED`, `REGRESSED`, `UNVERIFIABLE` verdicts honoring `behaviour_change_allowed`). Wired into `_prepare_runtime_qc` to trigger `rqca_repair.py` self-repair on `REGRESSED` and block `COMPLETE` under `RQCA_ENFORCEMENT_ENABLED`; added `baseline_verification.py=80` coverage floor.
- **PORT Dual-Run Equivalence (`equivalence_execution.py`, `mission_flow_v2/phases_delivery.py`):** Added `run_port_dual_equivalence` executing shared CLI and direct-call I/O vectors against **both** source and ported target images via `_LANGUAGE_RUNTIMES`, reporting `pass_ratio` and side-by-side `source_output`/`target_output` mismatches.
- **Verified:** `tests/services/test_baseline_equivalence_phase6.py` + equivalence/oracle/runtime_qc/v2 suites (`88.12%` combined branch/line coverage: `87%` on `baseline_verification.py`, `89%` on `equivalence_execution.py`), `ruff check`, `validate_documentation.py`, `validate_schemas.py`, `export_openapi.py --check`, `production_review_audit.py` (`23/23`), `run_brownfield_benchmark.py --mode offline` (`7/7` corpus valid), and `docs/evidence/phase6_baseline_equivalence_verification_2026-11-13.json`.

**COMPLETE — 2026-11-13: Phase 5 of 7-Phase Brownfield Upgrade Plan (`GEMINI_NEXT_PHASE_PLAN_2026-11-13.md` — "Repository understanding, and a PM that works from the map").**
- **Full-Repo Workspace Indexer & Symbol/Call Graph (`services/orchestrator/orchestrator/workspace.py`, `workspace_indexer.py`):** Added syntax-aware chunking (Python `ast`, `pod_worker` tree-sitter/structural extractors across C#/C/JS/TS/Java/PHP/etc., and sliding-window fallback), explicit `projection_method` per file (`ast`, `tree-sitter`, `structural_ast`, `regex`, `sliding_window`), SHA-256 chunk deduplication (`chunks_reembedded == 0` on unchanged re-import), symbol/import/call graph, hotspot ranking, and multi-ecosystem test discovery across all 7 benchmark projects; isolated index/AIM artifacts under `.thefactory/` so `git diff baseline..HEAD` stays clean.
- **Import-Time AIM, Language Maturity Matrix, Sliced SOW & Specialist Context Packs (`aim_generator.py`, `workspace_api.py`, `language_maturity.py`, `scripts/generate_language_maturity.py`, `docs/LANGUAGE_MATURITY.md`, `context_pack.py`, `llm_delegation/*`, `mission_flow_v2/*`, `schemas/mission_charter.v1*.json`, `apps/mission-control/`):** Generated `aim.json` keyed by `workspace_id` at import time (`POST /internal/workspaces`), generated `docs/LANGUAGE_MATURITY.md` from live runtime/test/dep/equivalence tables with `--check` drift enforcement, added additive `slices[]`, `baseline_policy`, `target_versions{}`, and `recommended_target_language` to contracts/charters and SOW UI editor, and removed the 12 KB / 80 KB specialist truncation caps so slice target files >12 KB reach specialist prompts in full alongside 1-hop importer/caller signatures.
- **Verified:** `test_repo_understanding_phase5.py` + `test_aim_generator_unit.py` + `test_llm_delegation_unit.py` + `test_is_agent_fetch_unit.py` + `test_mission_flow_v2.py` (`82.51%` branch/line coverage across Phase 5 modules), `ruff check`, `generate_language_maturity.py --check`, `validate_documentation.py`, `validate_schemas.py`, `export_openapi.py --check`, `production_review_audit.py` (`23/23`), Mission Control `npm run lint` + Vitest (`38/38` files, `220/220` tests), and `docs/evidence/phase5_repo_understanding_verification_2026-11-13.json`.

**COMPLETE — 2026-11-13: Engineering & Security Review Remediation (`F1`–`F11`).**
- **Orchestrator Export Auth & Real ECDSA SBOM Signing (`orchestrator/routes/missions.py`, `deploy_exporter.py`, `requirements.txt`, `shared_runtime/crypto_signing.py`):** Guarded `/missions/{mission_id}/export/patch` and `/missions/{mission_id}/export/sbom` with `INTERNAL_AUTH_DEP` (`F1`), replaced the hardcoded HMAC secret fallback with ECDSA P-256 signing via `shared_runtime/crypto_signing.py` (`cryptography==50.0.2`), added a writable tempdir fallback in `_keystore_path()` (`<tempdir>/thefactory-secrets/artifact-signing-key.pem`) when `/app/secrets` is read-only inside hardened containers or on Windows (`6fe77d2`), and failed closed when keystore signing is unavailable (`F2`). Live-verified on `mission-5b6e6a8e-7de9-4bc5-874e-cc72bf4720d2` (`VERIFIED`, `ECDSA-P256-SHA256` signed SBOM, HTTP `401` on direct unauthenticated `:8101` export requests), with green GitHub `CI`, `Security Checks`, and `CodeQL` runs.
- **Sandbox Timeout Reaper & Image-Tag Cache Honesty (`sandbox_exec.py`, `sandbox_runner.py`):** Assigned unique `--name=sbx-<id>` container names and executed `docker kill` + `rm -f` on timeout (`F3`); documented `/internal/sandbox/warm-pool` and `warm_pool_hit` as an in-process local image-tag cache (`mode="image_tag_cache"`) rather than warm live containers (`F7`).
- **Anthropic Codegen Budget, Gateway RBAC & Knowledge-Graph Route (`providers.py`, `generators.py`, `api_gateway/main.py`, `api_gateway/routers/missions.py`):** Promoted `ANTHROPIC_MODEL` default to `claude-opus-5-5` (keeping `claude-ops-5.5` / `claude-opus.5.5` aliases) and passed `max_tokens=16384` in `generate_code_from_contract` (`F4`). Enforced `mutate` role on `/v1/missions` & `/v1/builder/preview`, `admin` role on `/v1/maintenance/*`, and disallowed `OIDC_ENFORCE_OPERATOR_ROUTES=false` in production (`F5`). Typed `/v1/missions/{id}/knowledge-graph` as `list[dict[str, Any]]` and decoupled live extended data-plane assertions (`F11`).
- **Heartbeat Honesty, Self-Repair Rollback & Workspace Hygiene (`heartbeat_service.py`, `routes/operations.py`, `agents/page.tsx`, `rqca_repair.py`, `phases_runtime.py`, `sow_store.py`, `phases_build.py`):** Reported `live_health_probe=False`, `latency_ms=None`, `rss_bytes=None`, and UI badge `"Synthesized"` for `synthesized_heartbeat` agents (`F6`). Blocked overwriting existing test files during self-repair and rolled back non-`PASS` repair artifacts (`F8`). Repaired active doc mojibake and subjective self-scores (`F9`), moved `test-keys/keys.txt` out of repo, cleaned backup test sidecars, and guarded mock settings in `_sow_root` / `_write_artifact_to_disk` (`F10`).

**COMPLETE — 2026-11-13: Phase 4 of 7-Phase Brownfield Upgrade Plan (`GEMINI_NEXT_PHASE_PLAN_2026-11-13.md` — "Offline dependency provisioning").**
- Built `services/orchestrator/orchestrator/dependency_provisioner.py` with `ALLOWED_REGISTRIES` egress allow-list (`validate_registry_url`), `TIER_3_REGULATED` internal-mirror policy gate (`blocked_by_policy`), static manifest parsers across 8 ecosystems (never running `setup.py` or `postinstall`), no-exec fetch command builders (`pip --only-binary=:all:`, `npm --ignore-scripts`, `mvn dependency:go-offline`, `dotnet restore`, `go mod download`, `cargo fetch`, `composer --no-plugins --no-scripts`, `bundle cache --no-install`), `provisioning_manifest.v1`, and FastAPI service (`/livez`, `/internal/provision`) wired into `deploy/docker-compose.yaml` (`dep-cache` volume) & `deploy/docker-compose.installer.yaml`.
- Extended `sandbox_exec.py` / `sandbox_runner.py` to mount provisioned caches read-only (`/deps:ro`) with offline env vars (`PIP_NO_INDEX=1`, `NPM_CONFIG_OFFLINE=true`, `GOPROXY=off`, etc.) while keeping every `SANDBOX_SECURITY_FLAGS` control intact; wired `rqca_agent._unmet_dependencies` + `classify_unmet_dependencies` (`not_in_registry`, `needs_build`, `blocked_by_policy`), CycloneDX SBOM hashes (`deploy_exporter.py`), `dependency_absorption.py` inventory, and `scripts/run_brownfield_benchmark.py` (5/7 offline corpus projects `executable_with_cache`).
- Verified with `tests/services/test_dependency_provisioner_phase4.py`, `test_sandbox_remote_unit.py`, `test_runtime_qc_unit.py`, `test_equivalence_execution_unit.py`, `test_contract_oracle_unit.py`, `test_compose_network_security.py`, and `test_installer_overlay.py` (`189 passed`, `89%` branch/line coverage on `dependency_provisioner.py`, `90%` on `sandbox_exec.py`, `100%` on `sandbox_runner.py`), plus `docs/evidence/phase4_dependency_provisioner_verification_2026-11-13.json`.

**COMPLETE — 2026-11-13: Phase 3 of 7-Phase Brownfield Upgrade Plan (`GEMINI_NEXT_PHASE_PLAN_2026-11-13.md` — "Agent harness: let every role use its full capabilities").**
- Built capability registry & provider adapter layer (`services/orchestrator/orchestrator/llm_delegation/capabilities.py`, `adapters.py`, `health.py`, `__init__.py`) covering `gemini-4-argon`, `gpt-6.1-terrea`, `claude-opus-5-5` (+ `claude-ops-5.5`/`claude-opus-5.5` aliases), and `qwen2.5-coder:7b` with preflight confirmation, Anthropic `thinking`+`signature` replay, OpenAI `/responses` + Chat Completions fallback, circuit-breaker telemetry, and PII/safety scrubbing.
- Built role-scoped `ToolRegistry`, MCP client, & multi-turn `AgentHarness` (`services/orchestrator/orchestrator/agent_tools.py`, `agent_harness.py`, `settings.py`, `mission_flow_v2/phases_build.py`, `AGENT_HARNESS_ENABLED_ROLES` in `.env.example`): routes sandbox commands strictly through `orchestrator/sandbox_exec.py`, enforces `slice_files` scoping and Decision D1 single-specialist delegation rules, disables hosted `code_execution` above `TIER_1_INTERNAL`, wraps untrusted content (`README`, web fetch, MCP outputs) in `<untrusted_external_content>`, persists scrubbed `agent_activations` transcripts (`GET /internal/missions/{id}/activations` and gateway `GET /v1/missions/{id}/activations`), and supports restart recovery.
- Verified with `tests/services/test_agent_harness_phase3.py` (7/7, 80.95% combined Phase 3 branch/line coverage), OpenAPI/TS client regen (`export_openapi.py --check`, `npm run gen:api`), `tsc --noEmit`, Vitest (`38/38` files, `219/219` tests), Ruff, schema validation, doc validation, production audit (`23/23`), and evidence report (`docs/evidence/phase3_agent_harness_verification_2026-11-13.json`).

**COMPLETE — 2026-11-13: Phase 2 of 7-Phase Brownfield Upgrade Plan (`GEMINI_NEXT_PHASE_PLAN_2026-11-13.md` — "Git-backed mission workspace").**
- **Git-Backed Mission Workspace Engine (`services/orchestrator/orchestrator/workspace.py`, `workspace_api.py`, `file_tree.py`, `settings.py`, `deploy/docker-compose.yaml`, `services/orchestrator/Dockerfile`, `.gitignore`, `.env.example`):** Added `MissionWorkspace` with `create_from_zip`, `create_from_local`, `create_from_git`, `open`, `branch` (`thefactory/mission-<id>`), `read_file`, `list_files`, incremental `write_files` commits, `diff("baseline")`, and full-tree `export_zip_bytes()`, enforcing path containment, zip/worktree symlink rejection, `MAX_WORKSPACE_ENTRIES` / byte bounds, `core.hooksPath=/dev/null`, and `core.autocrlf=false`.
- **Orchestrator & Gateway Workspace Routes (`orchestrator/routes/internal.py`, `orchestrator/routes/missions.py`, `api_gateway/routers/missions.py`):** Added `POST /internal/workspaces`, `POST /internal/workspaces/{workspace_id}/review`, `GET /internal/missions/{mission_id}/workspace/{tree,file,diff}` (and gateway `/v1/missions/{mission_id}/workspace/{tree,file,diff}` with early traversal rejection), plus full-tree ZIP export (`/missions/{id}/artifact?format=zip`) and real `ws.diff("baseline")` patch export (`/missions/{id}/export/patch`).
- **Mission Flow & Mission Control Full-Tree Integration (`phases_intake.py`, `phases_build.py`, `phases_runtime.py`, `apps/mission-control/`):** Wired `bind_mission_workspace` & `sync_generated_output_to_workspace` across intake, specialist codegen, depabs absorption, RQCA surgical repair, fusion retry, and disk export; updated Next.js `/api/repo/import` & `/api/repo/review`, `/repo` (`ZIP` / `Local Folder` / `Git URL` source selector), `/chat` workspace attach, and `/missions/output` full workspace tree + modified indicators + per-file baseline Diff + Git Patch tab (`test_workspace_phase2.py` 5/5, Vitest 38/38 files / 219/219 tests, Ruff, OpenAPI sync, schema/doc/audit `23/23` passing).

**COMPLETE — 2026-11-13: Phase 1 of 7-Phase Brownfield Upgrade Plan (`GEMINI_NEXT_PHASE_PLAN_2026-11-13.md` — "Make Brownfield Work Real").**
- **Brownfield Benchmark Corpus & Harness (`tests/benchmark/brownfield/`, `scripts/run_brownfield_benchmark.py`, `tests/scripts/test_run_brownfield_benchmark.py`):** Added 7 MIT-licensed benchmark fixtures (`flask_legacy_py`, `maven_legacy_java8`, `php7_legacy_app`, `express_cjs_node`, `c_buffer_lib` with deliberate off-by-one bug for `DEBUG_REPAIR`, `csharp_net_console`, `port_cli_py_to_go`), strict honesty scorer `compute_honest_pass` (excluding `DRY_RUN`, `ADVISORY`, `started_only`, and `fallback`), and baseline scorecard evidence (`docs/evidence/brownfield_benchmark_latest.json`, `docs/evidence/brownfield_benchmark_latest.md`: `7/7` valid MIT corpus, `0/7` honest pass offline).
- **Provider Preflight & Non-Skippable Live CI Gate (`services/orchestrator/orchestrator/llm_delegation/health.py`, `services/orchestrator/orchestrator/main.py`, `.github/workflows/live-stack-gate.yml`, `.github/workflows/release.yml`):** Added startup non-generative provider preflight (`run_provider_preflight`, `get_provider_preflight_status`) surfaced on `/health` and `/readyz` (with `PROVIDER_PREFLIGHT_REQUIRED` gate), added `.github/workflows/live-stack-gate.yml` (`LIVE_STACK_ENABLED=1`, `LIVE_STACK_REQUIRED=1`), and gated `publish-images` / `release` in `release.yml` on `staging-live-gate`.
- **`MISSION_FALLBACK_POLICY` & Per-Mission Agent Activation Timeline (`settings.py`, `models.py`, `phases_build.py`, `lifecycle.py`, `phases_delivery.py`, `mission_flow_v2/base.py`, `llm_cost_ledger.py`, `apps/mission-control/app/(shell)/missions/detail/page.tsx`):** Added `resolve_mission_fallback_policy`, `MISSION_GENERATION_DEGRADED` / `AGENT_ACTIVATED` / `AGENT_COMPLETED` events, production fallback gating, honest `delivery_summary.degraded` UI warning, `agent_activations` + `llm_usage_events` activation timeline, and the Mission Control **Agents** tab (`test_phase1_brownfield_gates_unit.py`, Vitest `38/38` files / `217/217` tests, Ruff, schemas, docs & OpenAPI sync passing).

**COMPLETE — 2026-11-13: 7-Phase Brownfield Upgrade Plan (`GEMINI_NEXT_PHASE_PLAN_2026-11-13.md` — Phases 1–7 All Complete):**
- All 7 phases are complete, verified offline, and documented across cross-cutting specs:
  1. **Phase 1**: COMPLETE (2026-11-13) — Brownfield benchmark corpus + runner, non-skippable live CI gates + provider preflight, `MISSION_FALLBACK_POLICY`, and Agent Activation Timeline + Mission Control "Agents" tab.
  2. **Phase 2**: COMPLETE (2026-11-13) — Git-backed mission workspace (`orchestrator/workspace.py`, `WORKSPACE_ROOT`, local/git/ZIP import, per-mission commit history on `thefactory/mission-<id>`, full-tree export, and Mission Control `/repo`, `/chat`, `/missions/output` integration).
  3. **Phase 3**: COMPLETE (2026-11-13) — Multi-turn `AgentHarness` (`capabilities.py`, `ProviderAdapter.send`, `ToolRegistry`, provider-native tools with data-classification gate, MCP client, persisted `agent_activations` transcripts, `/activations` API).
  4. **Phase 4**: COMPLETE (2026-11-13) — Offline `dependency-provisioner` container (`dep-cache` volume, no-exec prefetch, sandbox `:ro` dep mount, `rqca_agent` unmet reasons, CycloneDX SBOM hashes).
  5. **Phase 5**: COMPLETE (2026-11-13) — Full-repo workspace indexer, symbol/call graph, test discovery, AIM at import time, per-language maturity table (`docs/LANGUAGE_MATURITY.md`), sliced SOW, & untruncated retrieval context packs.
  6. **Phase 6**: COMPLETE (2026-11-13) — Baseline test capture (`baseline_verification.py`), `thefactory/baseline-tests` characterisation suites, enforced `PRESERVED`/`REGRESSED`/`UNVERIFIABLE` gate, & PORT dual-run equivalence (`run_port_dual_equivalence`).
  7. **Phase 7**: COMPLETE (2026-11-13) — Slice-by-slice lifecycle checkpointing (`sliced_execution.py`), PM pause/change orders, `MIGRATION_NOTES.md`, opt-in vaulted GitHub PR delivery (`github_pr_exporter.py`), Mission Control slice timeline UI, and cross-cutting documentation closure.

**COMPLETE — 2026-11-13: Next-Generation Model Fleet Upgrade (`gemini-4-argon`, `gpt-6.1-terrea`, `claude-opus-5-5`), Desktop App Auto-Refresh & OpenTelemetry Security Fix.**
- **Default Fleet Upgrade Across All 41 Agents & Orchestrator LLM Delegation (`agent_integrations.py`, `agent_personas.py`, `aim_generator.py`, `sow_estimator.py`, `sow_store.py`, `llm_delegation/generators*.py`, `providers.py`):** Upgraded default provider/model configuration to **Gemini 4 Argon** (`gemini-4-argon`), **ChatGPT 6.1 Terrea** (`gpt-6.1-terrea`), and **Claude Opus 5.5** (`claude-opus-5-5`, with compatibility aliases `claude-ops-5.5` and `claude-opus.5.5`).
- **Cost Ledger & Pricing Registry (`llm_cost_ledger.py`):** Added published ledger rates for `gemini-4-argon`, `gpt-6.1-terrea`, and `claude-opus-5-5` (`claude-ops-5.5` / `claude-opus.5.5` aliases) while preserving backward compatibility for previous model revisions.
- **Gateway Model Validation & Dynamic Pattern Matching (`api-gateway/main.py`):** Updated `OPENAI_MODEL`, `ANTHROPIC_MODEL`, and `GEMINI_MODEL` defaults, expanded `ALLOWED_LLM_MODELS`, and upgraded `_GEMINI_3_MODEL_PATTERN` to support `gemini-4-argon` and future 4.x models for thinking config.
- **Mission Control Vault & Settings UI (`vault.ts`, `settings/page.tsx`, `vault.preflight.test.ts`):** Updated `VaultModel` union, forward-migrated superseded models on read, added Gemini 4 Argon, ChatGPT 6.1 Terrea, and Claude Opus 5.5 options to Settings UI, and updated preflight live verification.
- **Electron Auto-Refresh & CSP Fix (`electron/env-generator.ts`, `electron/main.ts`, `electron/starting.html`, `electron/setup-wizard.html`):** Added `releaseModelDefaults(templatePath)` into `ensureBackendConfigured()` so installed `backend.env` refreshes release model defaults and `GEMINI_TIMEOUT_SECONDS=180` on every startup without disturbing existing secrets/keys, and fixed `script-src 'self' 'unsafe-inline'` CSP for startup/setup windows.
- **PostgreSQL JSONB NUL-Byte Sanitization (`testdata_agent.py`, `storage_missions.py`, `storage_artifacts.py`):** Replaced literal `\x00` bytes in `malformed_adversarial` synthetic fixtures and stripped `\u0000` escapes from Postgres JSONB writes so runtime QC / testdata manifest persistence never fails with `UntranslatableCharacter`.
- **OpenTelemetry Security Remediation (`services/api-gateway/requirements.txt`, `services/orchestrator/requirements.txt`):** Bumped `opentelemetry-api`, `opentelemetry-sdk`, and `opentelemetry-exporter-otlp` to `1.45.2` (and instrumentation packages to `0.66b2`) to fix `CVE-2026-126360`.
- **Environment, Packaging & Live Validation (`.env`, `.env.example`, `deploy/docker-compose.yaml`, `docs/evidence/agent_model_inventory_latest.json`):** Synchronized environment variables, rebuilt service images and `theFactory-MissionControl-Setup-0.1.0.exe`, cleanly uninstalled/reinstalled/launched Mission Control, and verified a live end-to-end test mission alongside green GitHub `CI`, `Security Checks`, and `CodeQL` runs.

**COMPLETE — 2026-11-06: Phase 8 (Master Review Plan) — Polyglot Behavioral Equivalence, `tree-sitter` AST & Signed SBOM/Patch Export.**
- **Polyglot Behavioral & Contract-Oracle Equivalence (`contract_oracle.py`, `equivalence_execution.py`):** Expanded `CALL_LANGUAGES` and `SUPPORTED_LANGUAGES` to support `javascript` and `typescript` alongside `python` (extracting exported/top-level JS/TS function signatures without bodies in `_js_ts_functions`, generating injection-safe Node.js `.mjs` and Deno `.ts` drivers in `_build_js_ts_driver`, and routing execution exclusively through `sandbox_exec.run_in_sandbox`).
- **Fallback-Safe `tree-sitter` & Comment-Stripped Structural AST Extractor (`services/pod-worker/pod_worker/treesitter_extractor.py`, `language_extractor.py`):** Implemented `extract_treesitter_ast`, `extract_treesitter_symbols`, and `strip_comments_preserving_lines` across 14 typed/dynamic languages (`rust`, `c`, `cpp`, `csharp`, `kotlin`, `scala`, `zig`, `ruby`, `php`, `python`, `javascript`, `typescript`, `go`, `java`), preventing commented-out functions/structs from polluting extracted symbols.
- **Unified Git Patch & Signed CycloneDX 1.5 SBOM Exporter (`deploy_exporter.py`, `orchestrator/routes/missions.py`, `api-gateway/routers/missions.py`):** Implemented `generate_unified_patch_bundle` (`git apply`-ready multi-file unified diffs) and `generate_cyclonedx_sbom` (CycloneDX `1.5` JSON with SHA-256 artifact hashes and cryptographic signature properties), exposed via `GET /missions/{mission_id}/export/patch` and `GET /missions/{mission_id}/export/sbom` (and proxied at `/v1/missions/{mission_id}/export/patch` and `/v1/missions/{mission_id}/export/sbom`).
- **All 8 Phases of the Master Review & Upgrade Plan are now complete!**

**COMPLETE — 2026-11-06: Phase 7 (Master Review Plan) — Mission Detail Taming, Terminal-State Stream Stop & Navigation Cleanup.**
- **Terminal-State Stream Auto-Stop & Instant Monitor Toggle (`apps/mission-control/app/(shell)/missions/detail/page.tsx`):** Automatically stops SSE `EventSource` and polling fallback timers once a mission reaches `COMPLETE` or `FAILED` (`isTerminalState`), disables `Pause Monitor` and `Cancel Mission` in terminal states, and replaces the blocking confirmation dialog on `Pause Monitor` with an instant local monitor toggle.
- **Active Phase Elapsed Badge & Artifacts Tab Prioritization (`detail/page.tsx`, `globals.css`):** Added a live `.phase-elapsed-badge` indicator on the active Phase Stepper step, promoted `RuntimeQcPanel`, `EquivalenceReportPanel`, and `SecurityCompliancePanel` to the top of the Artifacts tab right below `GeneratedOutputPanel` and `DeliveryPanel`, and grouped unpopulated optional/brownfield panels (`AimPanel`, `DependencyAbsorptionPanel`, `FusionPanel`, `KnowledgeLakePanel`) into a collapsible `.skipped-stages-drawer` when skipped on `BUILD_NEW` missions.
- **Navigation Longest-Prefix Matching (`app/lib/navigation.ts`, `navigation.test.ts`, `app/components/shell-nav.tsx`):** Added `isNavItemActive` using longest-prefix matching across `NAV_ITEMS` so nested routes like `/missions/history` highlight only `Mission History` without simultaneously highlighting `Missions`.
- **Next Up:** Phase 8 (Polyglot Behavioral Equivalence, `tree-sitter` AST & Signed SBOM/Patch Export).

**COMPLETE — 2026-11-06: Phase 6 (Master Review Plan) — Multi-File IDE Workspace & File-Tab Diff Viewer.**
- **Multi-File Bundle Parser & LCS Diff Engine (`apps/mission-control/app/lib/file-tree.ts`, `file-tree.test.ts`):** Created `parseMultiFileBundle` (unpacking `## FILE` and `## FILE:` bundles into `VirtualFileEntry` objects with per-file language, line count, and byte size) and `computeLineDiff` for brownfield source comparisons.
- **IDE Output Workspace & Diff Toggle (`useArtifactData.ts`, `FileTreePane.tsx`, `CodeViewerPane.tsx`, `OutputHeader.tsx`, `output/page.tsx`, `GeneratedOutputPanel.tsx`):** Automatic hydration of `artifact_text` via `getMissionBuildArtifact`, clickable multi-file tree navigation in `FileTreePane` and file tabs in `GeneratedOutputPanel`, **Code / Diff vs Source** toggle in `CodeViewerPane`, **Download ZIP** (`/v1/missions/{id}/artifact?format=zip`) in `OutputHeader` and `GeneratedOutputPanel`, and replacement of `window.alert` with `SystemMessage`.
- **Next Up:** Phase 7 (Mission Detail Taming, Terminal-State Stream Stop & Navigation Cleanup), followed by Phase 8.

**COMPLETE — 2026-11-06: Phase 5 (Master Review Plan) — Split-Screen PM Studio, Interactive Clarification & Full SOW Editor.**
- **Split-Screen PM Studio (`chat/page.tsx`, `globals.css`):** Upgraded the PM Chat workspace into a responsive 2-column desktop studio (`.chat-studio-grid`: Conversation & Clarification on the left; sticky live SOW Document Inspector on the right) and wired `featureContract.conversational_reply` into the PM assistant message bubble.
- **Interactive Clarification Option Pills (`ChatClarificationPanel.tsx`, `chat-helpers.ts`, `chat-types.ts`, `types.ts`):** Added clickable option pills (highlighting the `★ ... (Recommended)` default), per-question custom answer inputs, impact badges, and a 1-click **"Submit Answers & Update SOW"** action alongside **"Proceed with Defaults"** and **"Edit Answers"**.
- **Full SOW Editor (`ChatSowSection.tsx`) & Dependency Hardening (`package.json`):** Expanded the SOW Edit Modal to edit `Functional Requirements`, `Acceptance Criteria`, `Deliverables`, `Out of Scope`, and `Assumptions` (synchronizing edits into both `DisplayFeatureContract` and `rawContract` before `createApprovedSow`), and pinned `minimatch: ^11.0.1` in `overrides` (`0 vulnerabilities`).
- **Next Up:** Phase 6 (Multi-File IDE Workspace & File-Tab Diff Viewer), followed by Phases 7–8.

**COMPLETE — 2026-11-06: Phase 4 (Master Review Plan) — Surgical File-Level Self-Repair & Multi-Turn Runtime QC.**
- **Surgical File-Level Repair Engine (`services/orchestrator/orchestrator/rqca_repair.py`):** Implemented `extract_failing_files`, `build_surgical_repair_context` (prioritizing failing files first up to 32,000 chars and attaching `file_tree_manifest` + `failing_files`), `merge_repaired_files` (in-place multi-file tree replacement preserving untouched files), and `is_duplicate_error_signature` (normalizing memory addresses and `/tmp` paths).
- **Multi-Turn Runtime QC Loop (`mission_flow_v2/phases_runtime.py`, `llm_delegation/prompts.py`):** Upgraded `_prepare_runtime_qc` to execute bounded multi-turn self-repair (`runtime_qc_max_repair_attempts`, default 2), breaking early on `PASS`, `duplicate_error_signature`, or `llm_unavailable`.
- **Next Up:** Phase 5 (Split-Screen PM Studio, Interactive Clarification & Full SOW Editor), followed by Phases 6–8.

**COMPLETE — 2026-11-06: Phase 3 (Master Review Plan) — Fast-Path Agent Routing & Verification/Support Ring Upgrades.**
- **Fast-Path Single-Language SOW Routing (`generators.py`, `phases_build.py`):** Added `_can_use_sow_fast_path` to short-circuit `generate_pod_manager_delegation` (`source="sow_locked"`, `llm_route="fast_path_sow"`) when an operator-approved SOW locks a single known target language on `BUILD_NEW`, eliminating redundant LLM routing latency unless `FORCE_LLM_DELEGATION_ROUTING=true`.
- **Contract-Driven `AGENT-40-TESTDATA` (`testdata_agent.py`):** Upgraded `generate_testdata_manifest` with `_synthesize_contract_inputs` to extract domain formats (CSV, JSON, generic), numeric bounds, and CLI flags from `mission_contract` and synthesize 4 structured test categories (`nominal`, `boundary`, `empty_null`, `malformed_adversarial`).
- **Adversarial `AGENT-10-TESTER` & Pod Audit (`generators_artifacts.py`, `security_compliance.py`):** Expanded `generate_integration_tests` to preserve code newlines (`_clean_code` up to 8,000 chars), inject full SOW `functional_requirements` and `acceptance_criteria`, and flag vacuous test suites (`_has_meaningful_assertions`). Enriched `generate_pod_audit_verdict` with code previews and SOW requirements, and added `_check_deliverable_completeness` + expanded dangerous API detection (`pickle.loads`, `yaml.load`, `shell=True`, `os.system`) in `security_compliance.py`.
- **Next Up:** Phase 4 (Surgical File-Level Self-Repair & Multi-Turn Runtime QC), followed by Phases 5–8.

**COMPLETE — 2026-11-06: Phase 2 (Master Review Plan) — Conversational PM Agent (`AGENT-01-PM`) & Loss-Free SOW-to-Codegen Pipeline.**
- **Conversational PM Agent (`prompts.py`, `normalizers.py`, `text.py`, `generators.py`):** Added `conversational_reply` (with intelligent synthesis fallback) and `clarifying_questions_structured` (`{id, question, recommended_default, options, impact}`) to the PM Feature Contract schema and normalizer. Raised per-attachment reference document cap from 2,000 to 12,000 characters, expanded normalizer caps (`functional_requirements` to 16, `non_functional_requirements` to 12, `acceptance_criteria` to 12, `deliverables` to 12), and guarded `_apply_pm_product_clarification_policy` so regex heuristics only run on Turn-1 discovery rather than re-injecting stock questions on follow-up/decision-memory turns.
- **Loss-Free SOW-to-Codegen Pipeline (`normalizers.py`, `prompts.py`, `phases_build.py`, `phases_runtime.py`):** `_normalize_mission_contract` now preserves full `functional_requirements`, `non_functional_requirements`, `deliverables`, `out_of_scope`, and untruncated `acceptance_criteria` (up to 1,000 chars each, merged with `feature_contract`). `_build_codegen_prompt` and all specialist codegen call sites now receive and render the full SOW requirements, deliverables, out-of-scope boundaries, and `specialist_plan`.
- **Next Up:** Phase 3 (Fast-Path Agent Routing & Verification/Support Ring Upgrades), followed by Phases 4–8.

**COMPLETE — 2026-11-06: Phase 1 (Master Review Plan) — Out-of-Band Vault Transit & Gateway Proxy/Artifact Route Repair.**
- **Out-of-Band Vault Transit (`shared_runtime/mission_vault.py`, `api_gateway/main.py`, `orchestrator/routes/missions.py`, `orchestrator/runtime.py`):** Promoted `mission_vault` to `shared_runtime` so both `api-gateway` and `orchestrator` share `split_vault`, `store_vault`, `load_vault`, `strip_vault`, and `scrub_intake_payload_raw`. `POST /v1/missions` on `api-gateway` now extracts `metadata.vault` directly into `mission-vault:<mission_id>` (72h TTL) and strips `vault` before computing idempotency hashes, persisting to `POST /missions`, or publishing to `INTAKE_STREAM`. Fixed the silent vault drop in `consume_intake_stream` when `existing is not None` and added DLQ payload scrubbing in `_write_intake_dlq`.
- **Gateway Evidence Proxy & Artifact Download Route (`api_gateway/routers/missions.py`, `orchestrator/routes/missions.py`, `orchestrator/routes/internal.py`):** Repaired the 8 `/v1/missions/{mission_id}/...` proxy routes (`logicnodes`, `knowledge`, `knowledge-graph`, `audit-reports`, `audit-artifacts`, `audit-events`, `build-artifacts`, `build-artifacts/{artifact_id}`) to target `/internal/missions/{mission_id}/...` (with backwards-compatible route aliases on the orchestrator) and implemented `GET /missions/{mission_id}/artifact` (`format=json|raw|zip`) with multi-file `## FILE` ZIP archive packaging and `manifest.json`.
- **Next Up:** Phase 2 (Conversational PM Agent `AGENT-01-PM` & Loss-Free SOW-to-Codegen Pipeline), followed by Phases 3–8.

**COMPLETE — 2026-11-02: PM clarification loop fix, ambiguity scoring, and provider-key vault.**
Found from a live mission (`mission-4ff982c4`, "Military Madness" web RPG) parked in `CLARIFYING` after the operator had already approved the SOW; the operator was bounced back to PM chat to answer the same questions.
- **Root cause (`mission_flow_v2/phases_intake.py`):** an approved SOW's stored contract still carried the PM's pre-approval `ambiguity_score` (1.0, `needs_clarification`), and intake re-gated on it. An operator-approved SOW now resolves ambiguity: the original score is kept as `prior_ambiguity_score`, the working score is 0 and `intake_status` is `ready`.
- **Circuit breaker:** when every open question carries a `Recommended default` and the operator already chose `finalize_plan` (or the mission has parked twice — `clarification_loop_count`), intake accepts the defaults (`pm_auto_accepted_defaults`) instead of parking again. A question with no default still parks.
- **Scoring (`llm_delegation/text.py::_pm_ambiguity_score`):** only questions *without* a recommended default count; risk notes and `human_approval_required` no longer inflate the score (every earlier mission scored 0.95–1.0).
- **Contradictory defaults:** the packaging default no longer hard-codes "Angular CLI" for every TypeScript mission. It names the framework the plan chose (React/Vue/Svelte/Next.js/Angular, else Vite), and the policy no longer re-asks packaging/acceptance topics the PM already asked.
- **Provider keys out of Postgres (`mission_vault.py`):** the gateway-injected `metadata.vault` (Gemini/OpenAI/Anthropic keys) used to be stored in plaintext in `missions.metadata_json` and returned by mission reads. Keys now live in Redis (`mission-vault:<id>`, 72 h TTL refreshed on each advance). Every metadata write path strips `vault`; at startup `migrate_legacy_vaults` moves existing rows' keys to Redis and then scrubs them (a row is scrubbed only after its keys are stored). **Operator action: rotate any provider key that was used before this change — it was stored in plaintext.**
- **Tests:** `tests/services/test_mission_vault.py` (new), plus intake, scoring, framework-default and circuit-breaker tests in `test_mission_flow_v2.py` / `test_llm_delegation_unit.py`.
- **Known limitation:** the gateway still places the keys in the Redis intake-stream payload (same Redis, not Postgres). Passing them out-of-band per request is a follow-up.

**COMPLETE — 2026-11-01: PM Agent Delegation Fixes, SOW Clarity, Dependency Hardening & Desktop Packaging.**
- **PM Agent Prompt & Response Truncation Resolution (`generators.py`, `normalizers.py`, `text.py`, `prompts.py`):** Eliminated artificial input truncation (raised from 1,200 to 12,000 chars) and output caps (expanded summary to 4,000 chars, individual requirements, acceptance criteria, assumptions, and risks from 120 to 1,000 chars), and preserved formatting newlines via `preserve_newlines=True`.
- **False-Positive Prompt Injection Guard Tuning (`prompt_guard.py`):** Refined the `ROLE_OVERRIDE` regex pattern to exclusively detect adversarial jailbreaks while allowing legitimate functional prompts such as 'Act as the PM' or game logic descriptions.
- **Mission Control Chat SOW Visibility & Rendering (`ChatSowSection.tsx`, `page.tsx`):** Ensured the Statement of Work remains visible when clarification questions are pending (`blocksLaunchForClarification`), and added full rendering for Functional Requirements, Assumptions, and Risks.
- **Security Vulnerability Remediation (`requirements.txt`):** Upgraded `pypdf` from `6.21.2` to `6.21.4` across `services/orchestrator`, eliminating 7 CVEs (CVE-2026-119203 through CVE-2026-119209) flagged by Trivy and pip-audit.
- **Desktop Application Build & Reinstall:** Packaged and signed `theFactory-MissionControl-Setup-0.1.0.exe` and installed into `%LOCALAPPDATA%\Programs\theFactory Mission Control`.
- **GitHub README Enhancements:** Restored detailed technical documentation, removed subjective internal scores, and added 14 annotated interface screenshots illustrating the end-to-end user workflow.

**COMPLETE — 2026-10-29: Phase 7 — Sandbox Build Optimization & Image-Tag Cache.**
- **Image-Tag Cache & Metrics (`sandbox_exec.py`, `sandbox_runner.py`):** Integrated local image-tag cache detection (`_PRESENT_IMAGES`), latency tracking (`duration_ms`), and `warm_pool_hit` reporting across ephemeral sandbox executions.
- **Image-Tag Cache API Endpoint (`/internal/sandbox/warm-pool`):** Exposed local image-tag cache status (`mode="image_tag_cache"`) for runtime QC readiness inspection.
- **Runner Unit Verification (`test_sandbox_remote_unit.py`):** Verified cache status endpoint, payload forwarding, and `sandbox_runner.py` unit coverage.

**COMPLETE — 2026-10-29: Phase 6 — Dynamic Deployment Topology Orchestrator.**
- **Dynamic Topology Orchestrator (`manage_topology.py`):** Shipped automated one-command orchestration utility (`--mode [condensed|dedicated]`, `--status`, `--dry-run`), synchronizing `.env` flags and orchestrating transitions between condensed mode (shared pod workers) and full dedicated mode (41 isolated containers) with 100% data preservation.
- **Mission Control Settings Integration (`settings/page.tsx`):** Added intuitive Agent Deployment Topology Mode selector in Runtime Preferences, allowing operators to seamlessly manage and inspect topology preferences.
- **Test & Verification Suite (`test_manage_topology.py`):** 6 tests passing verifying status detection, dry-run execution, and environment mutations; Vitest suite passing with 208/208 tests.

**COMPLETE — 2026-10-29: Phase 5 — Zero-Trust Multi-Tenant OIDC & Gateway Hardening.**
- **Strict Multi-Tenant OIDC Validation (`middleware.py`):** Added `validate_strict_oidc_claims()` enforcing RFC 7519 / NIST SP 800-218 standards (valid `sub`, `iss`, `aud`, tenant isolation `tid`/`tenant_id`, and flexible role extraction across Keycloak, Okta, and Azure AD).
- **Mutual TLS (mTLS) Inter-Service Mesh (`main.py`):** Implemented `build_mtls_ssl_context()` and `_create_internal_client()`, securing internal gateway-to-orchestrator and gateway-to-sandbox-runner traffic.
- **Enterprise Hardened Template (`.env.enterprise.example`):** Documented hardened zero-trust settings for enterprise production deployments.
- **Auth Modes Test Suite (`test_auth_modes.py`):** 8 tests passing verifying token rejections (status 401/403) and mTLS context validation.

**COMPLETE — 2026-10-29: Phase 4 — Desktop Pre-Warmed Image Layering & Real-Time Throughput UX.**
- **Local Pre-Cached Container Image Detection (`factory-stack.ts`, `main.ts`):** Implemented `localImageCandidates()` and candidate inspection logic in `ensureImages()`, instantly recognizing locally built images (`deploy-*:latest`, `thefactory-*:latest`) and pre-warmed sandbox runners without downloading.
- **Real-Time Throughput & Byte Progress UX (`starting.html`, `starting-preload.ts`):** Enabled instantaneous MB/s throughput calculation and layer progress indicators (`45.2 MB / 180.0 MB • 14.2 MB/s`), replacing static spinning indicators with clear feedback.
- **Standalone Image Pre-Warming CLI Tool (`preload_desktop_images.py`):** Shipped pre-warming CLI utility providing `--check`, `--dry-run`, and automatic image retagging for zero-delay desktop application startup.
- **Testing & Verification:** Added 5 new unit tests to `apps/mission-control/electron/factory-stack.test.ts` (23 passed) and 8 unit tests in `tests/scripts/test_preload_desktop_images.py` (8 passed in 0.12s).

**COMPLETE — 2026-10-29: Phase 3 — Dynamic Live Health Probes & Resource Telemetry for All 41 Agents.**
- **Dynamic Live Health Probes (`heartbeat_service.py`):** Implemented `probe_agent_health(agent)` and cross-platform native `get_process_rss_bytes()` (Windows via `ctypes.windll.psapi` / Linux & macOS via `resource`), verifying contract integrity and measuring process memory and round-trip probe latency.
- **Agent Telemetry Stream Propagation:** Emitted `live_health_probe=True`, `latency_ms`, and `rss_bytes` across Redis streams via `_emit_agent_telemetry_event` and `_build_non_pod_heartbeat_payloads`.
- **Unified Operations Endpoint (`routes/operations.py`):** Updated `_build_operations_agents_snapshot` to annotate all 41 agents with live health status, latency, and RSS memory usage; deduplicated orchestrator routes to reference the single canonical implementation.
- **Shared Runtime Path Registration (`conftest.py`):** Registered `shared_runtime` in root `conftest.py` so that all microservices and tests cleanly resolve `thefactory_common` without path collisions.
- **Agent Telemetry & Heartbeat Verification:** Added `test_all_41_agents_live_health_probes_and_telemetry` to `tests/services/test_all_41_agents_functional.py` and 5 unit tests to `tests/services/test_orchestrator_main_helpers_unit.py` (67 passed in 5.88s), pushing heartbeat service module coverage to 86.8%.

**COMPLETE — 2026-10-29: Phase 2 — W3C Distributed Tracing across Redis Protocol Envelopes.**
- **Canonical Envelope Tracing (`schemas/event.envelope.schema.json`):** Extended JSON Schema and Pydantic envelope models (`EventEnvelope`, `MessageEnvelope`, `SendMessageRequest`) with W3C `traceparent` and `tracestate` properties.
- **Shared Propagation Engine (`thefactory_common/tracing.py`):** Implemented `inject_w3c_trace_context`, `extract_w3c_trace_context`, `inject_envelope_trace_context`, and `extract_envelope_trace_context` to propagate OpenTelemetry trace carriers across asynchronous Redis streams.
- **Microservice Integration:** Wired W3C trace injection and propagation across `api-gateway` intake publishing (`_build_envelope`), `orchestrator` state lifecycle transitions (`build_state_envelope`, `parse_intake_envelope`), and `protocol-bus-mcp` HTTP endpoint (`/send`).
- **Distributed Trace Unit Suite:** Created `tests/services/test_distributed_tracing.py` (12 tests passing in 1.04s) verifying remote parent span continuation, carrier propagation, and schema validation with 83.9% combined coverage.

**COMPLETE — 2026-10-29: Phase 1 — Reciprocal Rank Fusion (RRF) Hybrid Search.**
- **Reciprocal Rank Fusion Hybrid Search (`knowledge_lake.py`):** Implemented `reciprocal_rank_fusion` and `search_hybrid`, uniting dense vector similarity (Qdrant) and sparse lexical token matching (PostgreSQL) using $RRF(d) = \sum \frac{1}{k + r_i(d)}$.
- **Exact Symbol Retrieval Boost:** Enhanced keyword search with exact symbol matching bonus for specialized standards and code identifiers (e.g. `MISRA-C:Rule-10.1`).
- **Prompt Injection Context Enrichment (`phases_build.py`):** Extended `get_language_context` with optional `query` parameter to inject targeted hybrid snippets alongside bootstrap documentation into specialist codegen prompts.
- **Unit & Coverage Gates:** Expanded `test_knowledge_lake_unit.py` from 37 to 49 passing tests; verified 87.2% standalone coverage and 92.4% module coverage (well above 80% line / 70% branch gates).

**COMPLETE — 2026-10-29: 20-Language Functional Verification, Full 41-Agent Operational Lifecycle, and Zero-Hang Windows Installer Hardening.**
- **20-Language Functional Verification Suite (100% Pass):** Created and executed verification suite (`tests/services/test_20_languages_functional.py` and `scripts/test_20_languages_verification.py`) testing all 20 languages across Pods A-D for pod routing, specialist agent resolution, AST/regex symbol extraction, toolchain preflight checks, and agent reports.
- **TypeScript Toolchain Preflight Fix:** Fixed `services/pod-worker/pod_worker/toolchains.py` where TypeScript was erroneously evaluated using Node's JavaScript-only `--check` flag; decoupled to check `tsc --noEmit`.
- **Full 41-Agent Operational Lifecycle Verification (100% Pass):** Created and executed comprehensive test suite (`tests/services/test_all_41_agents_functional.py` and `scripts/test_all_agents_validation.py`) verifying all 41 agents in `AGENT_REGISTRY`: CEO (Executive), PM (Interface), all 4 Pod Managers (Pods A-D), all 4 Pod Audit/QC agents (Pods A-D), all 12 Support Ring agents (Broker, Accountant, Security, IS, VC, Compliance, HW, Tester, Deploy, DepAbs, TestData, RQCA), and 19 Language Specialists. Evidence captured in `docs/evidence/agent_validation_all_41_agents.json`.
- **Zero-Hang Windows Installer:** Hardened `apps/mission-control/build/installer.nsh` with pure-native in-process `FileExists` checks, eliminating external child process spawns (`powershell.exe` / `wsl.exe` in 32-bit SysWOW64) that caused installer window hangs; added silent `/S` dialog bypasses and explicit desktop shortcut registration on both active and user profile desktops; placed installer `.exe` directly in project root.

**PREVIOUS — 2026-10-28: Live Synthesis Timeout Governance & Real-Time Telemetry Dashboard.**
- **Timeout Extension for Deep LLM Synthesis:** Fixed codegen timeout during large project synthesis (>15k-50k characters generated by Gemini 3.8 Flash with high thinking). Raised `GEMINI_TIMEOUT_SECONDS`, `OPENAI_TIMEOUT_SECONDS`, and `ANTHROPIC_TIMEOUT_SECONDS` defaults to 180s across `.env.example`, `deploy/docker-compose.yaml`, and `llm_delegation/config.py`. Raised PM feature contract timeouts to 120s across gateway and Next.js proxy.
- **Mission Control Home Dashboard Modernization:** Upgraded `apps/mission-control/app/(shell)/dashboard/page.tsx` from hard-capped `listMissions(30)` to `getOperationsSummary()`, correctly reflecting the entire database (109+ missions across all states). Added background polling loop (5s) and manual Refresh action.
- **Windows Desktop Application Packaging & Installation:** Re-packaged desktop installer with `build-electron.mjs` and `electron-builder` (`theFactory-MissionControl-Setup-0.1.0.exe`), uninstalled previous build, re-installed, and verified live on Windows.

**COMPLETE — 2026-10-27: Enterprise Upgrade Plan (All 5 Phases Finished & Verified).**
All 5 phases of [`docs/TEN_OUT_OF_TEN_ENTERPRISE_PLAN.md`](TEN_OUT_OF_TEN_ENTERPRISE_PLAN.md) were executed, verified, and committed:
- **Phase 1: Security & Sandbox Hardening:** Untrusted code execution in `sandbox_exec.py` hardened with `--user=65534:65534`, `--pids-limit=256`, and strict ulimits; `tecnativa/docker-socket-proxy` protects Docker daemon from `sandbox-runner`; `sandbox_runner.py` disallows blank/default keys; Trivy container scans in CI upgraded to blocking (`exit-code: 1`).
- **Phase 2: Monolith Decomposition:** Decomposed 3,000-line `api-gateway/main.py` into modular APIRouters (`system.py`, `operations.py`, `missions.py`); extracted `pod_worker/routes.py` from `pod_worker/main.py`.
- **Phase 3: Taxonomy Centralization & Strict Typing:** Created `shared_runtime/thefactory_common/taxonomy.py` defining canonical `SupportedLanguage` and `ParadigmPod` enums; integrated into `mission_flow.py` and `is_agent.py`; enforced `mypy` strict checks in `pyproject.toml`.
- **Phase 4: Frontend State Architecture:** Decomposed monolithic 1,752-line Mission Control `chat/page.tsx` into modular components (`ChatConversationList`, `ChatInputArea`, `ChatClarificationPanel`, `ChatSowSection`, `ChatSidebar`) and shared domain helpers (`chat-helpers.ts`, `chat-types.ts`); verified 203 passing Vitest tests.
- **Phase 5: Local LLM Support, Repo Hygiene & Documentation Consolidation:** Added `OllamaProvider` (supporting local HTTP endpoint e.g. `http://localhost:11434` and vLLM `/v1/chat/completions`); eliminated silent fallbacks with explicit fail-closed `ValueError` rejection on unrecognized LLM providers; added root-pollution session guard in `conftest.py`; moved dated sprint plans to `docs/archive/plans/`; deduplicated `AGENTS.md`; condensed `README.md` with a 3-step quickstart; updated `CHANGELOG.md`.

**NEW — 2026-10-26: Open-source transition to full MIT License.**
Repository transitioned to 100% permissive open source under the MIT License across root `LICENSE`, `pyproject.toml`, `apps/mission-control/package.json`, `docs/LICENSE_STRATEGY.md`, `CLA.md`, `CONTRIBUTING.md`, documentation, and `README.md`.

**NEW — 2026-10-26: 100% completion execution plan (Phases 1–6) complete.**
Executed `docs/COMPLETION_PLAN_2026-10-26.md` end to end across Backend, Frontend, AI Agents, and Internal Database:
- **Phase 1 (Knowledge Lake):** Expanded bootstrap language seed to all 20 specialist keys across Pods A–D in `is_agent.py`; increased `is_stocked` and `get_language_context` query limits to 100 to prevent row truncation.
- **Phase 2 (Refined-IR Enrichment):** Recovered typed signatures, pure builtins, and body side effects/ops across extractors (`js_ast_extractor.py`, `java_ast_extractor.py`, `go_ast_extractor.py`, `haskell_ast_extractor.py`, `ocaml_ast_extractor.py`, `julia_ast_extractor.py`, `language_extractor.py`); enriched `refined_ir.py` `_TYPE_SAMPLES` across 20 languages.
- **Phase 3 (Agent Hierarchy & Self-Repair):** Completed 12 Support Ring agent action specifications in `agent_base.py`; expanded `_extract_logicnodes()` to cover 20 languages; added bounded 1-attempt Runtime QC self-repair in `phases_runtime.py` and codegen repair context in `prompts.py`.
- **Phase 4 (Internal DB & Delta Gate):** Hardened `UPDATE_MISSION_METADATA_SQL` against lost updates of `delta_audit_gate`; reordered `_produce_pod_group_standard` to commit metadata before publishing to Delta; added performance indexes in migration `V011`; added `storage.get_database_diagnostics()` and wired into `GET /internal/operations/summary`.
- **Phase 5 (Frontend UX/UI):** Added PostgreSQL Diagnostics & Prune Audit Logs panel in `databases/page.tsx`; enriched `logicnodes/page.tsx` with Refined-IR purity, signatures, side effects, and ops; updated `RuntimeQcPanel.tsx` with exit code, stderr, self-repair status, and Delta audit gate badge.
- **Phase 6 (Release Alignment):** Full gate verification across schemas, documentation, linters, and pytest coverage suite.

**PREVIOUS — 2026-10-26: full-repository audit & remediation pass.**
Verified and fixed 10 cross-cutting findings across 22 files:
- **Compose lifecycle & language parity:** `deploy/docker-compose.prod.yaml` and `deploy/docker-compose.staging.yaml` now explicitly set `MISSION_FLOW_V2_ENABLED: "true"` and `LANGGRAPH_ENABLED: "false"` (`UPG-71`); `pod-b-dedicated-mgr-worker` includes `go`; `pod-d-dedicated-mgr-worker` includes `haskell,ocaml`; `deploy/docker-compose.full-dedicated-agents.yaml` includes `PYTHON_AST_EXTRACTOR_ENABLED: ${PYTHON_AST_EXTRACTOR_ENABLED:-true}`; `.env.example` includes `mathematica` in `SUPPORTED_LANGUAGES`.
- **Electron & release hardening:** `build-electron.mjs` supports `--electron-only` and `electron:dev` uses it so sandboxed preloads stay `esbuild`-bundled in dev mode; `.github/workflows/release.yml` gates `release` on `publish-images` (`needs: [staging-validation, publish-images]`).
- **CI, documentation & coverage gates:** Fixed all 22 `scripts/validate_documentation.py` errors (7 doc headers + 4 public docstrings in `storage_projects.py`), wired `validate_documentation.py` into `.github/workflows/ci.yml`, added `shared_runtime` to `ruff check`, added 80% module coverage floors for `contract_oracle.py`, `equivalence_execution.py`, and `storage_projects.py`, and regenerated `docs/evidence/agent_model_inventory_latest.json` (`gemini-3.8-flash`).

**NEW — 2026-09-27: enterprise-hardening pass — merged to `main` via [PR #538](https://github.com/kherrera6219/theFactory/pull/538).**
Operator decisions this session: fix every finding from the 2026-09-27 status
review, **take WQ7 Option 2**, aim everything else at enterprise grade, and do
the **Electron build-out** (done — see below).

| Area | What changed | Evidence |
|---|---|---|
| Security | Next 16.2.11 carried two unauthenticated RCEs (CVE-2026-75604). Now next 16.3.4 / React 19.3.0, sharp 0.35.4, pypdf 6.16.2, and five `overrides` pins that had themselves gone vulnerable. `npm audit`: **0** (prod and dev) | Security Checks had been red on every Dependabot PR because `main` itself failed |
| Generated tests | PR #511 merged: tests were stored with every newline turned into a space, so none could import | — |
| Object store | **MinIO replaced by SeaweedFS 4.47** (digest-pinned, Apache-2.0). Docker Hub `minio/minio` no longer exists (Weekly Qualification red since 2026-09-14), the repo is archived, and its 2026 HIGH CVEs (unauthenticated object write) are fixed only in commercial releases. Same S3 API/port/buckets; service `object-store`, legacy `minio` alias | 11/11 Object Lock conformance incl. refused delete + refused retention shortening, surviving restart. `docs/OBJECT_STORE_MIGRATION.md` |
| WQ7 | **BUILD_NEW behavioural equivalence from the contract.** Oracle sees interface only, never the implementation; every vector falsifiable; no fallback. `MISSION_EQUIVALENCE_CONTRACT_ORACLE_ENABLED=true` (advisory), `MISSION_BEHAVIOURAL_ENFORCEMENT_ENABLED=false` until WQ13 | ADR amendment 2026-09-27. Real sandbox: correct adder 2/2 pass, off-by-one 2/2 fail, Go stdin counter 2/2 |
| Runtime QC honesty | A missing image (exit 125) or unreachable runner (exit -1) was recorded as the **artifact failing**. Now `infrastructure_error`, decided before the artifact runs, reported `DRY_RUN` | Real daemon: artifact exiting 125 itself stays an ordinary exit |
| Offline tests (UPDATE-4) | Test-only deps no longer block running the program; Julia/Haskell/Ruby/R stdlib tables fixed (3 of 9 dry runs were the detector); **vendored runners** for Java, Kotlin, Scala, PHP, R, JS/TS; Kotlin runtime moved off EOL zenika image to Kotlin 2.4.20 | `scripts/verify_sandbox_images.py` + new CI job `sandbox-images`: each runner passes correct / fails broken |
| WQ12 | **C# runs live** (.NET 10 LTS, packages restored at build time). Every routed language now executes | Program printed 42; xUnit pass/fail split |

**Still owed (in order):**

1. ~~**Local stack redeploy + object-store data migration.**~~ **DONE 2026-09-27.** 99 objects copied from MinIO (`mission-audit-artifacts-locked` 96, rollback bucket 3), each verified by read-back; per-object lock state compared with **0 mismatches** (25 legal holds, 93 COMPLIANCE retentions, 3 pre-2026-08-05 unlocked restores stay unlocked). `.env` now `OBJECT_STORAGE_ENDPOINT=http://object-store:9000`, `OBJECT_STORE_HOST_PORT=9002` (9000 belongs to another project's MinIO); pre-migration copy at `.env.backup-premigration-20260927` (gitignored). Full-dedicated stack rebuilt from `main`: 62 containers up, `/readyz` ready with `object_storage_object_lock_ready: true`; live 11/11 Object Lock probe in bucket `zz-conformance-probe-20260927`. Old container removed; **volume `deploy_minio-data` kept** until its retention dates pass (latest 2026-11-03+).
2. **Stuck missions** (`docs/STUCK_MISSIONS_PLAN_2026-08-27.md`): after redeploy,
   let recovery re-drive once, re-run the 20-language coverage batch, then fail
   out Group A (`mission-769bf926`, `mission-db901d98`).
3. **Canary credential (operator action):** add a `QUALIFICATION_GEMINI_API_KEY`
   repository secret so Weekly Qualification's `full` mode proves generation.
4. ~~**Electron build-out** (WQ #9)~~ — **DONE 2026-09-27** (#541 build-out, #542 installed-app
   fixes + Gemini 3.8). Next for it: first `v*` release + public GHCR packages.
5. WQ13: measure behavioural equivalence across ≥20 missions before enabling
   `MISSION_BEHAVIOURAL_ENFORCEMENT_ENABLED`.
6. Open Dependabot majors held for browser verification: electron 44, vitest 5.

**Electron installer build-out (WQ #9) — 2026-09-27, on branch
`claude/electron-installer`.** Decisions E1–E5 (tray-on-close,
check-and-guide Docker, opt-in autostart, public GHCR images, keep-data
uninstall) and the full design are in `docs/ELECTRON_INSTALLER.md`. Built and
verified: custom NSIS pages (prerequisites, finish with autostart, keep/remove
data), startup progress window, tray lifecycle, headless uninstall helper,
per-release image publishing incl. sandbox images, `thefactory-app` compose
project isolation. Silent install → helper → silent uninstall proven on this
machine. **Installed-app validation 2026-09-27 found and fixed six defects**
(launch crash from a cwd inside app.asar, sandboxed preloads that could not
load so no window controls, titlebar overlap, embedded server without keys,
24-byte vault keys, userData folder name) — table in
`docs/ELECTRON_INSTALLER.md`. Reinstalled from the desktop icon: window
controls work, live data shows. **Gemini upgraded to `gemini-3.8-flash`**
(code, compose, vault migration of 3.5/3.6/3.7 pins, cost ledger at
$0.75/$3.75 per 1M through 2026-12-31); dev stack redeployed on 3.8.
**Open:** first `v*` release + making GHCR packages public (owner) +
optional code signing.

---

**NEW — 2026-08-17: next initiative is the PM-led SOW factory.** End state:
the user talks to the PM (product + program + sales for the factory) to
**create** software or **import** existing software for rework / port /
update. They get a real Statement of Work — including a factory cost
estimate — **before** they approve. Work is tested, QC'd, and saved locally.

Canonical plan: [`docs/archive/plans/PM_SOW_FACTORY_PLAN_2026-08-17.md`](archive/plans/PM_SOW_FACTORY_PLAN_2026-08-17.md).
**P0–P4 are on `main`.** Chat ZIP attach + repo page handoff into the PM
SOW; codegen can emit a file tree; CostPanel shows quoted vs actual vs
cap; continue-with-PM is a change order; sandbox `docker.sock` lives on
`sandbox-runner` (`SANDBOX_EXECUTOR_URL`). Local `.env` enforcement is
`true` (gitignored).

**Coverage gates** (PR #463, `dd13785`, floors raised `98c165d`): line ≥80%,
branch ≥70%, mixed ≥80%, plus per-file floors. Every critical file is at
**at least 80%** (`rqca_agent` 80%, `sow_estimator` 80%, `file_tree` 80%,
sandbox/SOW 90%). Mission Control measures `app/lib/**` via
`npm run test:coverage`.

**Rebuild (2026-08-17, after 80% critical floors):** full-dedicated stack
rebuilt with `sandbox-runner`. `sandbox-runner`, orchestrator, api-gateway,
mission-control, and all 41 dedicated agents reported healthy.

**Live proof (2026-08-17):** both unique-factory claims ran on the rebuilt
full-dedicated stack. Evidence:
`docs/evidence/end_state_live_proof_20260817.json`.

- **PORT through accepted SOW** — `mission-dc0c8c4e` `COMPLETE`. Official
  type `PORT`. Output `go.mod` + `main.go` (Python adder → Go).
- **Failing tests block COMPLETE** — `mission-8db1af71` stayed `VERIFIED`.
  RQCA `qc_verdict=FAIL`, event `MISSION_RUNTIME_QC_BLOCKED`. Not delivered.

Fix required for the QC proof: after `docker.sock` left the orchestrator,
RQCA still ran local `docker info` and every mission became `DRY_RUN`.
It now probes `SANDBOX_EXECUTOR_URL`. Python QC tests run via stdlib
`unittest` because `python:3.11-slim` has no pytest.

**Coverage line floor** is locked in tests: mixed >80% cannot hide line
<80%; Makefile and CI must keep `--line-threshold 80`. Every critical
file is floored at **at least 80%** (`rqca_agent` raised from 70%).

**Remaining live proofs (2026-08-17):** recorded in
`docs/evidence/remaining_live_proof_20260817.json`.

- Failure injection `mission-6ee8b1fe` — bus restarted at FETCH; visible VERIFIED.
- Provider fallback `mission-db901d98` — invalid Gemini → `source=fallback`.
- EDCP live-bus `mission-56bfd2dc` — consumed `delta_audit_gate` (prefix parse).
- Spend-cap pause `mission-c1aedfbd` — `spend_cap.state=pause`, `spend_cap_hit=true`.
- Chat ZIP import — Mission Control `POST /api/repo/import` 200 + SOW.

**Honesty pass (2026-08-18):** Tester fallback tests (`assert True`) are
ADVISORY, not PASS. `PORT_TWO_PHASE_ENABLED` Python default is `true`
(matches compose). Extractor file headers no longer claim AST.
Knowledge Lake status restated as a 4-language bootstrap seed. ADR row
17 marks the LogicNode graph Implemented.

**Dependabot highs (2026-08-18):** `js-yaml` override is `4.3.1`.
`extract-zip` 2.0.1 (no upstream patch) is gone from the lockfile by
overriding `@puppeteer/browsers` to `3.2.1`. Chat/repo ZIP import still
uses `yauzl`.

**Next action:** product decisions that need sign-off — BUILD_NEW
equivalence (#7) and Electron installer (#9). Not code cleanup.

---

**NEW — 2026-08-16/17: honesty gates, Gemini 3.7 Flash, and tests-as-QC
landed on `main` (PR #460, `0b6ee4c`).** Session work after the 2026-08-12
gates-opened pass. Live Snake mission
`mission-911a6b3f-06a7-451f-a49b-57f6cc73a951` reached `COMPLETE` and exposed
four role failures; those plus a follow-up code review were fixed and rebuilt
into the full-dedicated stack.

| What shipped | Detail |
|---|---|
| Honesty gates | `started_only` is `DRY_RUN` / `ADVISORY`, never PASS. Agent-off + `RQCA_ENFORCEMENT_ENABLED` is not-ready (skip is not a QC result). `AUTH_MODE` fails in every environment; `check_env.py` validates `AUTH_MODE` and rejects empty `SANDBOX_WORKSPACE_HOST_ROOT=`. |
| Gemini 3.7 Flash | All agent routes, vault, gateway allow-list, compose, and cost ledger. |
| BUILD_NEW role honesty | Specialist IR/PEP boilerplate is replaced from the contract; pod-audit is WARN/unscored on empty or routing-stub LogicNodes; specified stdlib/CLI games no longer get arcade PM questions. |
| Tests are the QC command | Integration tests generate **before** the testdata manifest. `_select_sandbox_command` prefers the language test runner over a default `run_command`. Python uses stdlib `unittest` (`python:3.11-slim` has no pytest). Interactive/gui/server/library run those tests when present; syntax-only success is ADVISORY. `while True` and bare `.listen(` no longer force compile-only. Cached `started_only` PASS reports are re-assessed. |
| Electron dual-launch | Packaged Mission Control uses `/api/gateway`, not a bare `:8100` call. |

**Local `.env` override:** compose default is `RQCA_ENFORCEMENT_ENABLED=true`.
A checked-in local `.env` may still set `false` — FAIL will not block delivery
until that line is `true`. Do not treat the local override as the product
default.

**On GitHub:** `main` includes the PM SOW factory, `sandbox-runner`,
coverage floors (PR #463), and live PORT + fail-QC evidence (`d9e3b3e`).

**Still owed after the SOW factory (see `docs/WORK_QUEUE.md`):** BUILD_NEW
equivalence decision, Electron sign-off, Repo ZIP knowledge phases 5–7,
and the release package. Failure injection, provider fallback, EDCP
live-bus, spend-cap pause, and Chat ZIP import are recorded.

---

**NEW — 2026-08-05: legal-hold audit artifacts were never being stored, and the
two live test suites never authenticated.** Both were silent failures that a
green suite actively concealed.

**Object Lock.** `object_store.ensure_bucket()` created the artifact bucket
without `ObjectLockEnabledForBucket`, while `put_audit_report()` correctly
refuses to write a legal-hold object to a bucket that cannot hold one. Object
Lock can only be enabled **at bucket creation** in S3 and MinIO, so every audit
report with status `FAIL`/`FAILED`/`REJECT`/`REJECTED`/`ERROR` was dropped while
`/internal/audit-reports` still returned 200. Proven live: the same report
posted `PASSED` mirrored and appeared in `audit-artifacts`; posted `FAILED` it
returned 200 and the listing stayed empty.

The refusal is correct and **must not be relaxed**. Fixed by creating a
lock-capable bucket and making its absence impossible to miss:

| Change | Detail |
|---|---|
| `ensure_bucket()` | requests `ObjectLockEnabledForBucket=True` when `object_storage_legal_hold_on_fail` is set; falls back to unlocked only if the backend rejects it |
| `_bucket_has_object_lock()` | returns `True`/`False`/**`None`** — an auth or network failure is *unknown*, never "no lock" (an earlier cut alarmed on a credentials typo) |
| Surfacing | ERROR log at startup + `orchestrator_optional_adapter_object_lock_enabled` gauge + `object_storage_object_lock_ready` on `/health` and `/readyz` |
| `LegalHoldUnavailableError` | lets callers separate a permanent misconfiguration from a transient outage; `/internal/audit-reports` returns `object_storage_mirror: {stored, legal_hold_refused, detail}` |

**`object_storage_object_lock_ready` is deliberately not folded into
`object_storage_ready` or `/readyz`'s `ready`** — reachability and compliance
capability are different facts, and failing readiness would make the live
data-plane test *skip* rather than fail, trading one silent non-verification for
another.

**Local bucket migrated non-destructively.** The three existing objects were
backed up (SHA-256 verified in two locations), `.env` now sets
`OBJECT_STORAGE_BUCKET=mission-audit-artifacts-locked`, the orchestrator's own
`ensure_bucket()` created it **with** Object Lock on startup, and the objects
were restored. The old bucket is untouched and is the rollback path. A `FAILED`
report now stores with `X-Amz-Object-Lock-Legal-Hold: ON`, `Mode: COMPLIANCE`,
retained to 2026-11-03. **Fresh environments need no override** — they get a
locked bucket under the default name.

**Live test authentication.** Both suites posted to gateway `/v1/*` with no
`x-api-key` under `AUTH_MODE=api_key`, so every call 401'd when the stack was up
and passed trivially when it was down. `tests/services/live_stack_auth.py` now
resolves the credential for both (so they cannot drift apart again) from
`LIVE_INTERNAL_SERVICE_API_KEY` → `INTERNAL_SERVICE_API_KEY` → the repo `.env`,
walking upward from `__file__` so it resolves from a git worktree too. **No
well-known placeholder default.** The header is injected inside `_request_json`
so no request can go out bare, and the extended suite carries module-level
`skipif` markers keyed on gateway reachability.

**`test_live_mission_chain_and_artifact_integrity` could never have run.** It
waited for `COMPLETE` with a prompt that scored the maximum `ambiguity_score` of
**1.0**, parking every run in `CLARIFYING`. A far more detailed replacement also
scored 1.0 — the PM will find something to ask about almost any prompt, which is
why the design pairs clarifying questions with a *proceed-with-defaults*
operator action. The test now drives that documented path via
`POST {orchestrator}/missions/{id}/clarify` and asserts the four delegation-chain
events it actually inspects, then the build artifact. It runs a real mission to
`VERIFIED` with a 20-event chain.

**Full suite: 1929 passed, 4 skipped, 0 failed**, both live suites green against
a running stack.

**NEW — 2026-08-04: the first BUILD_NEW mission to reach `COMPLETE`.** Four live
runs of the same CSV-to-JSON CLI mission were needed. Runs 1–3 all stranded at
`VERIFIED` on the same cascade, each time for a *different* string in the
contract:

```
artifact_format_matches_contract FAILS (required, false positive)
  -> equivalence passed = false
    -> security_compliance: "no passing equivalence evidence"
      -> status = blocked, blocking = TRUE  -> stuck at VERIFIED
```

An advisory check reaching through security compliance to hard-block a correct
mission. The three triggers, in order:

| Run | Trigger | Field | Fix |
|---|---|---|---|
| 1 | `"a valid CSV file"` | `acceptance_criteria` | operand detection (`<format> file` the tool *operates on*) |
| 2 | `` `csv2json input.csv -o output.json` `` | `acceptance_criteria` | filename-literal detection (a dot after a word char is a usage example) |
| 3 | `"-o/--output to specify output JSON file destination"` | **`functional_requirements`** | runtime-output detection, keyed on a `--flag` token |

**The process lesson is the durable one.** Fixes 1 and 2 each passed their own
tests and still failed live, because both were validated against
`acceptance_criteria` alone while `_contract_format_text` reads **five fields
across two contracts** (`summary`, `title`, `functional_requirements`,
`acceptance_criteria`, `deliverables`). A test now runs through
`_contract_format_text` itself, so a format demand hiding in an untested field
cannot pass unnoticed again.

Run 3's fix deliberately keys on a `--flag` token rather than the word
"output": keying on "output" would suppress *"the output must be a single HTML
file"*, and "command-line" would suppress *"a command-line tool delivered as a
single HTML file"* — both genuine deliverable demands. A false negative in this
check is silent, so the narrow signal wins. Tests pin both directions.

**Run 4 evidence (UPG-20 candidate).** `mission-7a098d0f-f695-47b5-9c0f-79f18e58afd6`
reached `COMPLETE`; equivalence `passed=true`, security compliance `passed` with
no findings. The delivered `csv2json.py` (3111 bytes) was executed independently
and satisfies every acceptance criterion: int/float/bool/null inference,
case-insensitive booleans, `-o` writes a file with no stdout, `--help` works.
It also preserves leading zeros (`01234` stays a string) — behaviour beyond the
contract, documented in its own docstring.

**Behavioural equivalence remains honestly `skipped`** with reason
`"no Refined-IR module in mission metadata"`. This is architectural, not a bug:
BUILD_NEW missions have no source to extract LogicNodes *from*, so there is
nothing to project equivalence vectors out of. Phase 5 currently verifies
missions that transform existing code, not missions that create new code. See
the open decision below.

**Also fixed 2026-08-04: compose topology detection was a census, now a fact.**
`scripts/compose_topology.py` decided topology by asking "is `agent-01-pm` up?",
which made `CONDENSED` a *fallback* — mid-startup, a crashed `agent-01-pm`, and
a partial teardown all read as condensed, and the guard then refused a
legitimate full-dedicated start. The crashed case locked the operator out of
restarting the very stack the guard protects. It now reads the
`com.docker.compose.project.config_files` label Docker stamps at container
creation, so a single surviving container reports the truth. Hit live when a
start ran while `up` was still creating containers.

**NEW — 2026-08-01: a full design-vs-build audit was completed and an
upgrade plan now supersedes ad-hoc prioritisation.** Two new documents in
`docs/` are canonical for all forward work:

- `docs/DESIGN_VS_BUILD_AUDIT_2026-08-01.md` — read-only comparison of the built
  application against the Holy Grail Refinery design corpus (143 design
  documents). Verdict: the infrastructure, security, bus, data plane, UI, and
  test surface meet or exceed the design; the **semantic engine does not**.
  LogicNodes are 7-field envelopes rather than the designed 30-field semantic
  nodes; the Refined-IR projection is templated, not extracted; "equivalence
  verification" checks contract conformance rather than behaviour; the
  14→4→1 comprehension model, the Doc 30 LogicNode Registry, and binary
  synthesis have no implementation. Three of the six bus lanes' worth of
  work is done — all six now have live producers, but only Sigma is consumed.
- `docs/UPGRADE_RECONCILIATION_PLAN_2026-08-01.md` — the ordered execution plan
  that closes it, **Phases 1–7**. **Start at its §0 (Cold start) if you are
  picking this up with no context.** Work item IDs are `UPG-<phase><item>`
  (`UPG-1x` = Phase 1, `UPG-2x` = Phase 2, …); Phase 6 uses the `EDCP-*` IDs
  from `docs/EDCP_PHASE_PLAN.md`.

**Three decisions are settled and are not open questions:**

| # | Decision | Chosen |
|---|---|---|
| D1 | Semantic engine | **Pragmatic middle** — enrich LogicNodes additively, make RIR extraction real where AST support already exists, build execution-based equivalence for a language subset. **No 4-pod fan-out.** |
| D2 | Binary synthesis / LLVM | **Formally killed** — ADR + docs + agent role text |
| D3 | Protocol Bus | **Commit to EDCP** — the bus becomes load-bearing, starting with a Delta consumer that can gate a mission |

**DONE — UPGRADE plan Phase 1 (2026-08-01).** All five exit criteria met.
`docs/ADR_DESIGN_RECONCILIATION_2026-08-01.md` is now the **governing verdict
document** — one Implemented/Superseded/Deferred verdict per design area, and it
outranks the numbered design corpus. `docs/DESIGN_TRACEABILITY.md` maps all 64
design documents to implementing modules. `docs/IMPLEMENTATION_STATUS.md` is
rescoped ("feature-complete against the v1.3 mission-pipeline scope", plus an
explicit "Semantic depth — scoped out" row) and no longer contradicts
`docs/LOGICNODE_SCHEMA.md`. Binary synthesis is formally retired: `AGENT-11-DEPLOY`
→ *"Artifact packaging, delivery, and environment setup"*, `AGENT-09-HW` →
*"Reserved: target-profile hints for generation (no compilation role)"*.

**Three plan premises failed validation against live code and were deliberately
not executed as written** — full detail in the ADR's "Corrections to the audit and
plan" section: (1) `agent_personas.py`'s LLVM reference was **kept**, because it
accurately describes Julia's own compiler rather than claiming theFactory emits
LLVM IR; (2) UPG-11's "strip binary claims from `docs/`" and (3) UPG-13's "remove
the 0.0001% figure" were both **already satisfied** by the 2026-07-03
documentation audit — the surviving occurrences are meta-references that name the
claims in order to retire them.

**One out-of-scope defect found and fixed:** `IMPLEMENTATION_STATUS.md` documented
`RQCA_ENFORCEMENT_ENABLED` as `false` / "Advisory by default" while
`settings.py:98` and `:228` default it to **`true`** (flipped by remediation
Phase 0, never reflected in the doc). A stale shipped *default* misleads operators
about whether a gate blocks. Corrected, plus two missing enforcement-flag rows.

**PARTIAL — UPGRADE plan Phase 2 (2026-08-01): UPG-21, UPG-22, UPG-23 DONE;
UPG-20 NOT STARTED.** Full backend suite 1768 passed / 5 skipped / 1 xfailed
(by design) / 0 failed; ruff clean; docs validation passes.

**UPG-22 was a live bug, not cosmetic drift.** `DEFAULT_EVENT_PRIORITY` is
operator-settable (`settings.py:290`) and was written into the event envelope
unvalidated while `schemas/event.envelope.schema.json` accepted only
`NORMAL|HIGH` — so setting it to a lowercase Protocol Bus value (the natural
thing to type, since the bus `/send` API uses `low|normal|high|critical`) made
**every mission state envelope fail validation**. Three write sites affected;
`phases_intake.py` degraded silently to a warning and dropped the partition
envelope. Fixed additively: the schema now accepts all six values, writers
normalise via new `shared_runtime.protocol.to_event_priority`, output stays
byte-identical for existing configs, and an unknown value raises at the write
site. Six regression tests proven to fail against pre-fix source.
New `docs/PROTOCOL_ENVELOPES.md` documents both transports.

**A plan premise was wrong and is corrected there:** UPG-22 says
`correlation_id` carries `mission_id` on both paths. It does not and **cannot** —
the bus reuses `correlation_id` as both the replay-rejection key
(`mcp_server.py:624`) and the dedup key (`:650`), so producers send a composite
(`delta-{mission_id}-{pod_name}`). A bare `mission_id` would make the second
emission for a mission look like a replay and be dropped. **The transports join
by prefix parse, never equality** — a Phase 6 Delta consumer that queries by
equality finds nothing and fails silently.

**UPG-21:** the flag's two exit criteria contradicted each other (one wants a
failing test while the flag has no consumer, the other wants a green suite).
Resolved with `xfail(strict=True)` — green today, turns red on purpose the
moment Phase 5 wires the flag.

**UPG-23 scope note:** `pod="Pod D"` is a **routing key**
(`mission_flow_v2/base.py:151` → `podD`), not a label. Only descriptive strings
changed; all four pod keys and agent counts verified intact after the edit.

**DONE — UPGRADE plan Phase 3 (2026-08-01): LogicNode schema v2.** All five exit
criteria met. Full backend suite **1796 passed, 0 failed, 0 errors** (up from
1768 — 28 new tests). `scripts/validate_schemas.py` passes; ruff clean.

UPG-30 promoted `domain`, `concept`, `confidence`, `source_language`, and
`extraction_method` to first-class **optional** top-level properties, and
reserved `paradigm`, `purity`, `complexity`, `source_license`, `tags` in the
schema without populating them (an absent field means "not determined" — a
default would be a false claim; `purity` is Phase 4's job). `payload` still
carries every value it carried before, so no existing reader breaks.

UPG-31 populated `types.in`/`types.out`, which were previously **always empty**.

**⚠ UPG-31 was not the "wiring, not new analysis" the plan described.** Every
AST extractor's structured output was being **flattened to
`FunctionInfo(name, line, signature)`** on entry to `ExtractionResult` —
`language_extractor.py:348` discarded Python's `arg_types`/`return_annotation`
outright. And of the seven languages the plan named, only **Python** and
**Java** carry structured types at all; **Haskell** has a parseable declared
signature. Go carries `receiver`, OCaml `is_recursive`, Julia and JS/TS only a
raw signature string — extracting types from those *is* new analysis, so they
stay honestly empty. Two unanticipated changes were needed: `FunctionInfo` was
widened additively, and a concept→function correlation step was added (nodes are
built per concept, signatures are per function, and the two arrive as unlinked
sibling lists). The correlation refuses to guess and cannot invent types.

**DONE — UPG-20 durable evidence (2026-08-12).**
`docs/evidence/s1_01_live_generation_go_20260811.json` — Go BUILD_NEW
`mission-f8a5accf` reached `COMPLETE`. Additional live proofs since: chat
PyQt6 `mission-e42fd7e2`, Snake `mission-911a6b3f`. Phase 6 (EDCP) is no
longer blocked on S1-01; it is still off
(`EVENT_DRIVEN_CONTROL_PLANE_ENABLED=false`) and not live-bus proven.

**Stack ops: both former footguns are fixed (2026-08-03).** Teardown now
preserves volumes by default (`make down-wipe` or `force_stop.py --wipe-volumes`
to delete), and `start_app.bat` refuses to start a topology that conflicts
with what is already running. `make topology` reports the running topology
and its correct paired commands.

**DONE — UPGRADE plan Phase 4 (2026-08-01): real Refined-IR projection.** All
six exit criteria met. Full backend suite **1816 passed, 0 failed, 0 errors**
(up from 1796 — 20 new tests).

Refined-IR is no longer "schema-valid but semantically empty". For AST-backed
input: real typed signatures, a real statement-level op stream (a 2-branch
function yields 7 ops where there was 1), `purity` from genuine side-effect
analysis (`PURE` vs `IMPURE` with `effects: ["io.filesystem"]`), and executable
equivalence vectors of concrete typed arguments. `projection_method`
(`templated_v1`/`ast_v1`/`mixed_v1`) makes the artifact self-describing, so the
honesty no longer lives only in prose. The templated path **remains** for
languages with no recoverable signature.

**Two additions beyond the plan, both for honesty:** `purity` gained
**`UNKNOWN`** — analysis cannot always decide, and reporting `PURE` for a
function that calls something unresolvable would be a false claim; and
`projection_method` gained **`mixed_v1`** at module level, because one file
legitimately mixes AST-backed and regex-only extraction.

**UPG-42 deliberately stops short of inventing expected outputs.** Vectors carry
concrete arguments but `expected: null` — the expected output isn't knowable
until something executes the artifact, and fabricating one would recreate the
"vector that can never fail" problem. Phase 5 fills it by execution.

**DONE — UPGRADE plan Phase 5 (2026-08-02): behavioural equivalence.** All six
exit criteria met. Full backend suite **1843 passed, 0 failed, 0 errors**.

`equivalence_verifier.py` answered *does the artifact match its contract*. It is
now joined by a second scope that answers *does it actually behave*: the
mission's Phase 4 equivalence vectors are executed against the artifact in a
sandbox and a real pass ratio is recorded. Both scopes render separately in
Mission Control.

**The sandbox is genuinely shared, not copied.** The hardened `docker run`
invocation moved to `orchestrator/sandbox_exec.py` and **RQCA was refactored to
call it**, so security flags are defined in exactly one place. A test asserts
both callers reference the same function object *and* that neither module
contains its own `--network=none` — a future copy-paste executor fails the suite
rather than passing review.

**UPG-21's strict-xfail fired exactly as designed**, two phases after it was
written: wiring the flag made the test pass unexpectedly, turning the suite red
on purpose. Marker removed, assertion now live.

**The honesty rule to preserve through any future change:** a vector that merely
*ran* is reported as `executed_without_error`, never `passed`. Phase 4 leaves
`expected: null` deliberately, and counting execution as verification would
recreate the "check that can never fail" this phase exists to remove — a
regression that would make every number look better.

**DONE — UPGRADE plan Phase 7 (2026-08-03): consolidation.** All four items.
Mission Control **146 tests pass**, `tsc --noEmit` clean.

- **UPG-70** — LogicNode dependency graph on the LogicNodes page. **No graph
  library added** — the page runs under a CSP forbidding `unsafe-eval` and the
  layered type-flow layout is small enough to render as plain SVG. Derivation is
  a pure module (`lib/logicnode-graph.ts`) with 15 unit tests. Edges are **type
  flow**; where no types were recovered there are no edges and the UI says why.
- **UPG-71** — Doc 14 formally **Superseded** by `mission_flow_v2/transitions.py`.
  Removing the 730-line disabled engine is scoped in the ADR but deliberately
  deferred until after UPG-20, so a lifecycle change isn't competing with a
  lifecycle validation.
- **UPG-72** — `docs/MISSION_TAXONOMY.md`, written from the code.
- **UPG-73** — Doc 30 deferral formalised with a measurable trigger.

**UPG-72 surfaced a real defect, recorded not patched:** `type_strategy` in
`llm_delegation/prompts.py` covers only 7 of 10 mission types, so `RUN_QC`,
`ARCHITECTURE_DOCS`, and `SELF_ANALYZE` silently get **`BUILD_NEW`'s** routing
instruction — "strongest code generation capability" — for missions that generate
no code. Writing the three missing strategies is a product decision, not a
mechanical fix.

**Everything that can be done offline is now done.** The remaining upgrade-plan
work is **UPG-20** (live mission evidence) and **Phase 6 (EDCP)**, which UPG-20
blocks. Next step is the rebuild + live test.

**Note on the Electron/Windows work:** Phase 4 of the Full Whole-App Remediation
Plan (below) is *orthogonal* to the upgrade plan and is not blocked by it. Either
can proceed first. The upgrade plan's Phase 1 is cheaper and removes more risk.

---

**Previous work: Phase 3 of the Full Whole-App Remediation Plan is done
and verified.** `docs/FULL_APP_REMEDIATION_PLAN_2026-07-05.md` §6 —
documentation accuracy (findings #15/#28). `docs/METRICS_SOURCE_MODULES.md`
(rewritten 2026-07-03) turned out to omit four entire source modules, not
just four metric names: `llm_delegation/metrics.py`, `pod-worker/main.py`,
`audit-worker/main.py`, and `agent-runtime/main.py` were undocumented in
full, even though the four specific metrics the finding named
(`pod_worker_task_latency_seconds`, `agent_runtime_task_latency_seconds`,
`audit_worker_task_latency_seconds`, `factory_llm_tokens_total`) were already
referenced by real alert rules and Grafana dashboards. Rather than patch in
just those four names, added complete, source-verified metric tables for
all four modules (matching this doc's own stated "verified against source"
standard) — 23 additional metrics now documented that weren't before. Also
fixed the stale casing mismatch (finding #28): `factory_missions_active`'s
label values and `orchestrator_metrics.py:57`'s comment both said lowercase
`queued`/`running`/`verified`; the real `_ACTIVE_GAUGE_STATES` set and the
`MissionStuckInRunning` alert use uppercase — both now read
`QUEUED`/`RUNNING`/`VERIFIED`. Verified: `scripts/validate_documentation.py`
passes, `ruff check` clean on the one touched `.py` file (comment-only
change, no behavior difference). **Next action: Phase 4** (Electron/Windows
installer buildout) — see `docs/FULL_APP_REMEDIATION_PLAN_2026-07-05.md` §7
and the Active Work Queue below; three sub-decisions there need explicit
user sign-off before implementation (§7.2, §7.4, §7.7).

Before that: Phase 2 of the Full Whole-App Remediation Plan was done
and verified. `docs/FULL_APP_REMEDIATION_PLAN_2026-07-05.md` §5 — frontend
UI correctness/accessibility (findings #3/#11/#12/#13/#14/#21/#22 plus
`global-search.tsx` dead-code cleanup; CSP `unsafe-inline` deferred to Phase
4 per the plan). Alerts "Acknowledge"/"Mark Resolved" (finding #3) needed
real new backend surface — alerts are recomputed fresh from live health
signals with no incident-record table, so per user decision a Redis-backed
ack overlay (`alert:ack:{alert_id}`, 24h TTL) plus a new
`POST /internal/operations/alerts/{alert_id}/state` endpoint were added.
Stale-response races (finding #11) fixed with a monotonic request-id ref in
`useArtifactData.ts`, `missions/detail/page.tsx`, and `missions/page.tsx`.
Non-semantic clickable divs (finding #12) fixed: a real `<button>` for the
output-page path card, `role`/`tabIndex`/`onKeyDown` for the protocol-bus
event `<tr>` (can't be a button — contains `<td>`s). Guided-tour keyboard
trap (finding #13) fixed and verified live in a browser — the card never
called `.focus()`, so its keyboard handler never received an event. Five
raw `\uXXXX` escape sequences (finding #14 named one, four more found
alongside it) fixed in `missions/detail/page.tsx`. Chat session retention
(finding #21) — per user decision, added a 30-day time-based expiry
alongside the existing count cap. Inconsistent 401/403 handling (finding
#22) — extracted a shared `isOperatorAuthError`/`operatorRecoveryMessage`
heuristic and `<OperatorAuthErrorAction>` component, applied consistently
across 5 pages; `app/unlock/page.tsx` was already a legitimate redirect, not
a dead stub. Verified: full Mission Control Vitest suite (113 tests),
`tsc --noEmit`, `npm run build`, full backend suite, `ruff check .` all
clean; guided-tour behavior verified live in a browser (frontend dev server
only — backend stack wasn't running, so the Alerts round-trip and
fast-navigation race couldn't be exercised end-to-end). **Next action:
Phase 3 (documentation accuracy)** — see
`docs/FULL_APP_REMEDIATION_PLAN_2026-07-05.md` §6 and the Active Work
Queue below.

Before that: Phase 1 of the Full Whole-App Remediation Plan was done
and verified. `docs/FULL_APP_REMEDIATION_PLAN_2026-07-05.md` §4 — script/
tooling safety guardrails (findings #6/#7/#8/#9/#10/#19/#20/#24/#25/#27/#29).
Every destructive script now defaults to a safe preview requiring an
explicit `--execute`/`-Execute`/`-Yes` flag to mutate anything, and the
actual root cause of Phase 0's one noted "pre-existing, unrelated" test
flake was found and fixed. Full details in `docs/HANDOFF_CURRENT.md`'s
"Latest Completed Work" section.

Before that: Phase 0 of the Full Whole-App Remediation Plan was done
and verified. `docs/FULL_APP_REMEDIATION_PLAN_2026-07-05.md` §3 — hardened
five production runtime defaults (findings #1/#2/#18/#23/#26):
`RQCA_ENFORCEMENT_ENABLED` (compose default `false`→`true`, plus a
`load_settings()` fail-fast guard in production), MinIO/object-storage
default credentials (prod compose overlay now requires real values via
`:?`, plus a matching app-level guard against the literal
`minioadmin`/`minioadmin123`), `GATEWAY_ADMIN_BYPASS` (warn-only →
`RuntimeError` in production, matching the adjacent CORS-wildcard check),
`CORS_ALLOW_ORIGINS` (env-overridable, required explicit value in prod), and
agent-runtime's `SERVICE_API_KEY` (removed the `"worker-key"` fallback,
fails fast at import if unset). Verified: full backend suite (only one
pre-existing, unrelated order-dependent flake remains — confirmed identical
on the pre-Phase-0 baseline), `ruff check .` clean, `docker compose config`
merge re-verified for dev and prod overlays, and all three code-level guards
confirmed raising `RuntimeError` inside rebuilt `deploy-orchestrator`/
`deploy-api-gateway` containers under production settings (agent-runtime's
image lives in a separate, not-built-by-default overlay, so that fix was
instead verified via a subprocess-level regression test). Two new regression
test files added; 3 existing test files fixed to stay self-contained against
ambient environment state or to stop leaking `SERVICE_API_KEY` globally at
import time (a bug introduced and fixed within this same pass). Every
new/changed test proven to fail against the pre-fix code via `git stash`.
**Next action: Phase 1 (script/tooling safety guardrails)** — see
`docs/FULL_APP_REMEDIATION_PLAN_2026-07-05.md` §4 and the Active Work Queue
below.

Before that: a full whole-application, read-only code review — findings
documented, nothing fixed yet. Every part of the app was reviewed, not just
the Windows/Electron packaging layer that was the initial scope ask: Mission
Control frontend UI, Electron/Windows packaging, the dedicated `agent-runtime`
service, deploy/infrastructure/CI, and `scripts/`. Full report:
`docs/FULL_APP_CODE_REVIEW_FINDINGS_2026-07-05.md`. Explicit instruction for
this pass was review-only ("dont fix anything as you go") so a single ordered
remediation/upgrade plan can be written next, as a separate step — **that plan
does not exist yet and is the next action.** Headline findings: the
compose-level `RQCA_ENFORCEMENT_ENABLED` default silently reverts this
session's own hardened code default back to `false` in every profile including
production; production MinIO credentials fall back to
`minioadmin`/`minioadmin123`; the packaged Electron app's 14 `app/api/*` routes
cannot function at all because the Electron build's static-export mode
physically hides `app/api` to work around a Next.js incompatibility; Mission
Control's Alerts "Acknowledge"/"Mark Resolved" actions don't persist. See
"Full Whole-App Code Review (2026-07-05)" under Recently Completed for the
full ~30-finding list, and the Active Work Queue below for the tracked
next-step item (write the remediation plan).

Before that: full documentation audit and reduction, plus one real
code bug found incidentally. Inventoried all ~105 active docs, deleted 3
that described entirely fictional systems (`EQUIVALENCE_VERIFIER.md`,
`IS_AGENT.md`, `PORT_COORDINATOR_AND_LOGICNODE_SCHEMA.md` — the real
modules are now documented in `SUPPORTING_MODULES.md`), archived 8
completed point-in-time plans/incidents to `docs/archive/2026-07-03/`, and
split `HANDOFF_CURRENT.md`/this file's ever-growing history sections into
their own archive files. Found two critical inaccuracies:
`LICENSE_STRATEGY.md` claimed MIT (historically Dual AGPL-3.0/
Commercial with a mandatory CLA until the 2026-10-26 MIT open-source transition — README badge also fixed); `DATA_
CLASSIFICATION_POLICY.md` described a fictional 4-tier taxonomy not matching
the real `DataClassification` enum. 7 more docs were rewritten after a
verification pass found they described nonexistent class-based APIs
(`AGENT_SCALING_AND_HEARTBEAT.md`, `LLM_DELEGATION.md`, `PROMPT_REGISTRY_
AND_ASSETS.md`, `LLM_SAFETY_AND_DOCUMENT_PARSER.md`, `METRICS_SOURCE_
MODULES.md`, `OBSERVABILITY_STACK.md`, `DEPENDENCY_ABSORPTION_DOCTRINE.md`).
**Incidentally found and fixed a real bug**: the api-gateway tagged
sensitive-input missions with the invented string `"TIER_2_RESTRICTED"`,
which never matched the orchestrator's real enum value
(`"TIER_2_SENSITIVE"`) — `security_compliance.py`'s classification checks
silently never recognized these missions. Fixed and test-verified (1348
backend tests, 0 failures), `api-gateway` Docker image rebuilt. See
"Documentation Audit and Reduction (2026-07-03)" under Recently Completed
for the full list.

Before that: security review of the Mission Control frontend's
Next.js API routes — found the vault CRUD routes and the gateway catch-all
proxy had zero authentication. `apps/mission-control/app/api/`. Vault
routes (`GET`/`POST`/`DELETE /api/vault`, `POST /api/vault/test`) never
called `isAuthorizedVaultRequest` (dead code that existed and was tested
but never wired in) — any unauthenticated caller could list, overwrite, or
delete every vault secret including `OPERATOR-API-KEY`. The
`/api/gateway/[...path]` catch-all proxy — the path used for nearly all
backend traffic including mission creation — had no operator-session gate
at all, unlike every sibling privileged route. Both fixed by wiring in the
existing auth helpers (`isAuthorizedVaultRequest`,
`requireOperatorRequestSession`), the same pattern already used correctly
elsewhere in this app. Fixed and test-verified (104 frontend tests, 0
failures; `tsc --noEmit` clean). This was the final "everything else" slice
of the systematic backend+frontend review effort. See "Mission Control API
Routes Review (2026-07-03)" under Recently Completed for the full list,
including several findings judged consistent with this app's established
single-operator-role design rather than fixed as anomalies.

Before that: review of `shared_runtime/` — found an artifact
re-verification gap and a diagnostic-bundle secret leak.
`get_build_artifact` only recomputed an artifact's `verified` flag from a
real cryptographic check when a `signature_record` was present; for
artifacts where signing failed at build time (swallowed by a broad
`except`), `verified: true` was a write-time-only assertion never
re-checked against the currently stored bytes. Now falls back to
independently re-hashing and comparing against the recorded digest when
unsigned. Also fixed the maintenance diagnostic-bundle env-var sanitizer,
which only excluded names containing `_KEY`/`_SECRET`/`_PASSWORD` — real
vars (`VAULT_TOKEN`, `VAULT_ROLE_ID`) and connection-string vars
(`POSTGRES_URL`, `REDIS_URL`) with embedded plaintext passwords slipped
through. Fixed and test-verified (1348 backend tests, 0 failures),
`orchestrator`/`api-gateway`/`pod-a-worker` Docker images rebuilt (all
three import `shared_runtime`) and fixes verified inside the rebuilt
containers. See "shared_runtime Review (2026-07-03)" under Recently
Completed for the full list, including several accepted design tradeoffs
(RIR-module signature verification is explicitly "best effort"/non-fatal, a
low-blast-radius TOCTOU race in first-time signing-key creation).

Before that: review of the verification/compliance gate layer —
found both `MISSION_SECURITY_COMPLIANCE_ENFORCEMENT_ENABLED` and
`RQCA_ENFORCEMENT_ENABLED` defaulted to `false`, making the security-
compliance and RQCA runtime-QC gates warn-only rather than blocking out of
the box.** `equivalence_verifier.py`, `port_coordinator.py`,
`security_compliance.py`, `rqca_agent.py`. A mission with a detected
hardcoded secret, or one that failed runtime QC, proceeded straight to
delivery by default — `status` read `"warned"`, never `"blocked"`, unless
an operator explicitly opted in. **User-confirmed product decision: both
now default to `true`** (same pattern as the `PROMPT_GUARD_MODE` default
change from the api-gateway review), with env-var opt-out still available
for staged rollouts. Also fixed: a PORT two-phase extraction-phase
re-entrancy gap (the only sibling branch in `_prepare_specialist_plan`
with no `_chain_event_exists` guard — a second invocation while
`port_phase` stayed `"extraction"` would re-run two LLM calls and mint
fresh non-deterministic extraction results) and a security-compliance
report idempotency gap (unconditionally rebuilt and re-signed on every
completion-gate retry, overwriting the prior `signature_record`, with an
un-deduplicated audit event firing on every retry — now cached like the
existing RQCA report cache). Fixed and test-verified (1346 backend tests, 0
failures), `orchestrator` Docker image rebuilt and the new enforcement
defaults verified inside the rebuilt container. See "Verification &
Compliance Gates Review (2026-07-03)" under Recently Completed for the
full list, including several disclosed advisory-only heuristic limitations
left as architectural tradeoffs rather than quick patches.

Before that: correctness review of the pod-worker service — found
that `_consumer_loop`'s catch-all exception handler could silently and
permanently orphan/drop stream entries.** `services/pod-worker/pod_worker/`
(~5.1k lines). Two stacked data-loss bugs: (1) the generic `except Exception`
branch in `_consumer_loop` never acknowledged or DLQ'd a failed entry — with
no `XCLAIM`/`XAUTOCLAIM` recovery anywhere in this service, an unexpected
exception permanently orphaned the message in the consumer group's
pending-entries list; (2) `_write_dlq` itself could fail (e.g. a transient
Redis blip) while callers still unconditionally acknowledged the original
entry, silently dropping it forever even when the intent was to preserve it
in the DLQ. Both fixed: the catch-all now DLQs + acknowledges like the other
branches, and `_write_dlq` returns success/failure so callers only
acknowledge when the DLQ write actually landed. Also fixed: a `refined_ir.py`
bug that produced the literal string `"None"` as a function name instead of
falling back to the concept name, a JS/TS regex that silently dropped every
paren-less arrow function (`x => x + 1`) from extraction, a
`PythonAstExtractor` inconsistency that bypassed the 512 KB size guard for
AST parsing, and a Java static-import edge case that could inject an
empty-string import entry. Fixed and test-verified (1342 backend tests, 0
failures), `pod-worker` and `orchestrator` Docker images rebuilt (the
orchestrator image bundles `pod_worker.language_extractor` for AIM
generation) and fixes verified inside the rebuilt containers. One
architectural finding — `_run_agent_pipeline` runs agent execution
synchronously inside the async event loop, blocking the consumer/heartbeat
loops during CPU-bound work — was deferred as needing a scoped design
review rather than a reflexive `asyncio.to_thread` patch. See "pod-worker
Review (2026-07-03)" under Recently Completed for the full list.

Before that: security/correctness review of the api-gateway —
found 10 routes with zero caller authentication.** `create_mission`,
`get_mission_pod_assignment`, `get_mission_chain_trace`,
`create_pm_feature_contract`, mission logicnodes/knowledge/knowledge-graph/
audit-reports/audit-artifacts/audit-events/build-artifacts/build-artifact/
artifact-download, and `create_builder_preview` all forwarded to the
orchestrator's `/internal/*` routes with no check on the caller's own
credentials — any anonymous request could read mission prompts, source
code, and audit trails, or create missions / trigger paid LLM calls, for any
`mission_id`. All now require `_require_reader_access`. Also fixed: a
hybrid-mode `_require_operator_access` bypass (any non-empty `X-API-Key`
granted access with zero validation), an X-Forwarded-For rate-limit bypass
(new `GATEWAY_TRUST_PROXY_HEADERS` opt-in, default off), `PROMPT_GUARD_MODE`
default changed from `"log"` to `"block"` (user-confirmed product decision —
OWASP LLM01 prompt injection is now rejected by default), an Anthropic
`max_tokens`/`thinking_budget` mismatch that rejected every high-budget
thinking request, a Gemini-3 model-detection gap (`gemini-3.0-pro`/bare
`gemini-3` were missed), and an OpenAI refusal-content extraction gap. Fixed
and test-verified (1337 backend tests, 0 failures), `api-gateway` Docker
image rebuilt and fixes verified inside the rebuilt container. See
"api-gateway Review (2026-07-03)" under Recently Completed for the full
list including investigated-and-refuted candidates.

Before that: correctness review of the agent orchestration core —
found that AIM source-code extraction was silently non-functional in
production.** `agent_base.py`, `agent_registry.py`, `agent_personas.py`,
`agent_integrations.py`, `agent_scaling.py`, `is_agent.py`,
`dependency_absorption.py`, `aim_generator.py` (~5.3k lines). Two independent
bugs stacked in `_extract_file`: (1) the `pod_worker` import path arithmetic
resolved correctly in local dev but to the filesystem root inside the built
container (never verified against a real container before now), so the
import always failed; (2) even when reachable, the code filtered for a
concept `domain == "import"` that the real pattern catalog never produces.
Both were swallowed by a broad exception handler with only a warning log —
`function_count`/`class_count`/`concept_count`/`detected_imports` were
always the empty/zero fallback for every `ANALYZE_ONLY`/`PORT`/
`DEBUG_REPAIR`/`SECURITY_HARDEN`/`REDUCE_DEPENDENCIES` mission. Fixed both,
updated the Dockerfile to ship `pod_worker`, and verified the fix works
*inside a rebuilt container* (not just locally). Also fixed a
scaling-decision idempotency gap that could orphan partition work on retry,
and a Java-detection false negative. Fixed and test-verified (1332 backend
tests, 0 failures), `orchestrator` Docker image rebuilt. See "Agent
Orchestration Core Review (2026-07-02)" under Recently Completed for the
full list including deferred items.

Before that: correctness review of the orchestrator storage layer.
`storage_missions.py`, `storage_artifacts.py`, `storage_agents.py`,
`storage_pods.py`, `storage_logicnodes.py`, `storage_core.py`, `models.py`
(~3.1k lines) — the DB layer underneath every mission-flow phase. Found and
fixed a real concurrency bug: `insert_agent_action_event` read the latest
hash-chain digest and inserted the next event as two unsynchronized
statements, so two concurrent events for the same project could both chain
onto the same predecessor, silently forking the tamper-evident audit chain.
Fixed with a per-project advisory lock. Several other candidates
(object-storage artifact readback, `row_to_mission` column inference, two
`models.py` fields, self-loop event accumulation) were investigated and
refuted as live bugs by tracing actual callers. Fixed and test-verified (1328
backend tests, 0 failures), `orchestrator` Docker image rebuilt. See "Storage
Layer Review (2026-07-02)" under Recently Completed for the full list
including deferred items.

Before that: deep code review of the Mission Flow v2 lifecycle driver
and the LLM delegation layer, fixing 7 backend bugs. Two backend slices —
`services/orchestrator/orchestrator/mission_flow_v2/` and
`services/orchestrator/orchestrator/llm_delegation/` — were reviewed file by
file (not diff-scoped) using parallel finder agents, each candidate verified
against the actual code before fixing. Most serious: a driver re-invocation
bug where every orchestrator restart re-ran the `queued->pm_intake` preparer
for any in-flight mission, silently regenerating and overwriting
`feature_contract`/`mission_charter` with a fresh, non-deterministic LLM call.
Also fixed: duplicate partition-emission on retry, runtime QC re-executing on
every completion-gate retry, a greedy JSON-extraction regex that discarded
valid LLM decisions, an `intake_status` normalizer that failed open instead
of closed, a Windows drive-relative path-traversal edge case, and a defensive
hardening fix for a non-numeric `risk_score`. All fixed and test-verified
(1327 backend tests, 0 failures), `orchestrator` Docker image rebuilt from
this code. See "Mission Flow v2 + LLM Delegation Review (2026-07-02)" under
Recently Completed for the full list, including deferred lower-priority
findings.

Before that: code review of the Mission Control UX lock-in commits,
plus fixes for all five findings. The review covered the five commits
implementing PM clarification, progress visibility, artifact folder discovery,
and follow-up mission continuation. It found and fixed: a critical
stuck-mission regression (generated-output completion gating could swallow a
packaging failure and leave a mission permanently unable to reach
`COMPLETE`), a critical missing-auth gap on the three new local-filesystem
routes (`open-vscode`, `open-output-folder`, `output-folder-status` had no
session check, unlike every other sensitive route), a false-negative PM
clarifying-question suppression (the word "build" — present in almost every
prompt on this platform — silently suppressed the acceptance-criteria
question), a stale `DeliveryPanel` dependency array, and an over-eager
`resetImportResults()` call on unrelated repo-import field edits. All five are
fixed, test-verified (1319 backend tests / 99 Mission Control tests, 0
failures), and committed. A follow-up closing pass then fixed a
`language.ts` "batch" tie-break bug. See "Post-Review Hardening
(2026-07-02)" under Recently Completed for the full list.

Before that: the Mission Control UX lock-in itself — PM clarification,
mission-progress visibility, artifact folder discovery, and follow-up mission
continuation. The implementation is complete and rebuilt into the local Docker
images, but the post-restart browser mission proof is still pending. Evidence:
`docs/evidence/mission_control_ux_lockin_2026-07-02.md`.

- DONE: PM feature-contract normalization now asks clarifying questions for
  underspecified interactive applications/games. Mission Control renders those
  questions as actionable decision cards with recommended defaults, an edit
  path, and a proceed-with-defaults action.
- DONE: Mission Detail now exposes Live Progress with clearer waiting,
  blocked, retrying, stale, working, and finished indicators so long-running
  missions do not look hung without context.
- DONE: Generated Output and Build Artifacts panels now show the real local
  `output/<mission_id>` path, folder/file status, Copy Path, Open Folder, and
  VS Code actions when supported by the local Windows UI process.
- DONE: Continue with PM now loads prior mission summary, build artifacts,
  delivery summary, and output-folder status, then carries that context in the
  follow-up mission metadata.
- DONE: generated-output completion gating now blocks missions that expect a
  generated output artifact from completing with an empty durable artifact set.
- VALIDATED: Mission Control focused Vitest (36/36), `npm run build`,
  `npm run lint`, focused orchestrator pytest (19/19), compose service graph
  resolution, and Docker rebuilds for `mission-control` and `orchestrator`.
- NEXT: after app restart, run a new browser mission for a modern Angular Snake
  game with `start.bat` and verify PM clarification/defaults, live progress,
  output-folder actions, and Continue with PM in the real UI.

**Previous current work: findings remediation from the 2026-06-30 battery (Phases
0-3 committed and offline-verified; Phase 4 live verification incomplete).**
A phased plan (`FIRST_FULL_SYSTEM_RUN_FINDINGS_2026-06-30.md` recommendations +
`docs/archive/2026-07-03/STACK_REMEDIATION_PLAN_2026-07-01.md`) was validated against the actual
code, corrected where the source docs were wrong (see below), then executed:

- **Phase 0 (commit `4445b6b`):** pod-audit misrouting fix landed as-is
  (case-insensitive `_POD_AUDIT_AGENTS_BY_LOWER` lookup).
- **Phase 1 (commit `07883d7`):** Beta (PBLA-03) now fires on every normal
  `BUILD_NEW` mission. **Correction to the original findings doc:**
  `generated_output` is actually set in `_prepare_specialist_plan`
  (`phases_build.py`), not `_prepare_specialist_assignment` as §4/§6.1 stated —
  a different, later function in the same file. The Beta emission was added
  there (not "moved" — the existing `_prepare_fusion` call in
  `phases_runtime.py` stays as the legitimate fallback-path emission for
  missions whose first codegen attempt didn't yield usable output; the shared
  `mission_has_generated_output` guard keeps the two sites mutually exclusive).
- **Phase 2 (commit `a63dfaf`):** new `_check_language_content_signature` in
  `equivalence_verifier.py`. **Correction to the original findings doc:** §6.2's
  claim "no verification gate currently catches
  generated-language-vs-requested-language mismatches" is factually wrong — a
  required check (`_check_language_alignment`) already existed and was wired
  in. The real gap: it compares `generated_output["language"]` (self-reported
  by the same LLM call that wrote the code) against the requested language —
  both values trace back to "what was asked for," so a specialist that
  silently substitutes Python can still label its output correctly and the
  check can never catch it. The new check inspects `generated_code` text
  directly for unambiguous Python tells, scoped to target languages least
  likely to be confused with Python (c, cpp, r, go, rust, shell) — verified
  against the real C and R battery artifacts on disk (`fail`) and real
  Go/Rust/C++ artifacts (`pass`, no false positive). `mission_equivalence_enforcement_enabled`
  still defaults to `False`, so this surfaces as a finding today rather than
  blocking — enabling enforcement is a separate, broader decision.
- **Phase 3 (commit `b70d711`):** `AGENT-08-COMPLIANCE` now fires
  unconditionally at delivery, like Security/VC/Tester (user's explicit choice
  among 3 options). Adds `generate_compliance_assessment` (new LLM-delegation
  function, distinct from Security's threat analysis and from
  `security_compliance.py`'s deterministic PII/license scan), a new
  `MISSION_COMPLIANCE_ASSESSMENT_COMPLETE` event type, and a deterministic
  fallback matching Security's honesty convention.
- All four phases: full `tests/services/` suite passed clean after each
  (1311 passed, 5 skipped, 0 failed at the end; `test_agent_base_unit.py`'s
  collection error is pre-existing and untouched by this work), ruff clean on
  every touched file.
- **Phase 4 (live stack + verification) — stack is up and healthy, live
  mission proof NOT yet done.** Rebuilt every buildable image (orchestrator,
  api-gateway, all 41 dedicated agents, mission-control, dashboard,
  protocol-bus-mcp, workers) via the correct two-file compose form so Phases
  0-3's code is actually running. Brought the stack up; the user separately
  ran `start_app.bat` mid-session, which recreated a subset of containers
  non-destructively (`deploy_postgres-data`/`deploy_redis-data` volumes
  confirmed intact throughout — no data loss this time) and additionally
  brought up `minio`/`neo4j` without hitting the prior port conflicts.
  **Current confirmed live state:** 59/59 `deploy-*` containers healthy or Up
  (0 unhealthy, 0 stuck), orchestrator `/readyz` reports `ready: true` across
  every dependency (Redis, Postgres, Qdrant, Milvus, Neo4j, object storage,
  protocol bus), api-gateway ready. **Stack Remediation Finding 3 (Postgres
  credential mismatch): resolved** — `db_ready: true`, no `FATAL: password
  authentication failed` in logs; matches the plan's prediction that a fresh
  `initdb` against the wiped volume would self-resolve it. **Finding 4
  (`INTERNAL_SERVICE_API_KEY` empty at runtime): very likely resolved** —
  `docker compose config` dry-run confirmed a real, non-empty key resolves at
  all three call sites, and a build-artifacts fetch for an old (pre-wipe)
  mission ID returned a clean `404 resource not found` rather than the old
  `503 gateway internal auth is not configured` — but this was **not
  confirmed against a fresh live mission**, which is the stronger proof.
  **Finding 5 (host port collisions):** confirmed not a code issue (host-port
  overrides already exist in compose); this run happened not to collide, but
  that isn't guaranteed on every run.
  **NOT DONE — the actual remaining step:** submit one live mission through the
  real Mission Control chat UI (not the raw API) and confirm, end-to-end: the
  pod-audit fix (submit a Pod B/C/D language), Beta firing (check
  `protocol:beta:*` bus metrics), `MISSION_DEPLOY_READINESS_ASSESSED` firing
  (findings §6.4 re-confirmation), the new language-content-signature check
  behaving correctly on a real mission, and a definitive build-artifacts fetch
  for that fresh mission (closes Finding 4 conclusively). This step was blocked
  on browser selection (two Chrome extensions connected, needs an explicit
  pick) and the session ended before it was resolved — **this is the next
  action for a fresh session, see Next Actions #1 below.**

Before that: the **Protocol Bus Lane Activation (PBLA) Stage 1** producers were
made code-complete and unit-tested — all six lanes have live producers
(PBLA-00 shared discriminators, PBLA-01 Delta, PBLA-02 Omega, PBLA-03 Beta,
PBLA-04 Rho); see the Protocol Bus Program section below. A **cold-start
healthcheck defect** was also found and fixed: the orchestrator `/health` (the
Docker liveness probe the whole `depends_on` chain gates on) ran live
optional-backend readiness probes and timed out under cold-start contention,
wedging every dependent (api-gateway → mission-control → …) in `Created`.
Fixed by adding a probe-free `/livez` and repointing the healthcheck at it —
confirmed working on a live restart before the above battery ran.

Phase 13 backend/API smoke is complete for this pass. The latest committed
smoke evidence is `docs/evidence/phase13_smoke_latest.json` for mission
`mission-ac933664-bda8-4acf-b265-10171c2ccdf6`, which reached
`COMPLETE`, produced one build artifact, and passed Python syntax validation
for that artifact.

Phase 3 verification-hardening evidence is also current at
`docs/evidence/phase3_non_ascii_smoke_latest.json` for mission
`mission-bd5369ec-3777-4099-89fe-81699289a29d`. That run proves the
non-ASCII artifact path preserved 28 non-ASCII characters through codegen,
packaging, and storage readback.

Validated across current evidence:

- gateway and orchestrator readiness
- mission creation through the API gateway
- authenticated mission polling to `COMPLETE`
- mission events and chain trace
- build-artifact listing and artifact detail retrieval
- Python syntax validation for the generated artifact
- non-ASCII codegen, packaging, and storage-readback preservation

The app is still active development, not production-ready. The backend/API happy
path and Phase 3 artifact-encoding regression are proven, but the broader
release gate still needs Mission Control UI smoke, Pong-style UI artifact rerun,
live failure-injection proof, live provider-fallback proof, full validation,
Phase 8 branch-coverage follow-up, provider preflight, and key-rotation coverage.
Production audit now passes 23/23 checks after the INF-008 compose/evidence
correlation update. CodeQL alerts #337-#338 and Trivy OpenSSL alerts #330-#336
have local remediation in main: parser-based RQCA HTML smoke, raster-only
Mission Control file previews, and refreshed Python service base-image digests.

---

## Active Work Queue

### Done in `07e7bea` (Dec 1 follow-up) — resume a mission paused at the spend cap

- **Problem:** with the SOW's "Stop and ask me" (`on_spend_cap: pause`, the default) a mission over its cap was parked COMPLETION_BLOCKED with `gate: spend_cap`, and there was no way to continue it without relaunching.
- **Done:** added operator continuation route (`POST /missions/{mission_id}/spend-cap/continue`), gateway proxy, and **"Continue mission"** action in `CostPanel.tsx` that records `operator_override` and retries completion. Desktop live verification on `mission-2daef7f9-06ac-49b4-925a-9052e6cbffb4` remains pending operator launch.

### Done in PR #737 — spend cap at 4x the quote, with an operator choice to stop or continue (requested 2026-11-23)

- **Problem:** the SOW cap is `high_usd x CAP_FACTOR` (`sow_estimator.estimate_mission_cost`), about 1.76x the likely quote in practice ($0.0693 cap on a $0.0393 quote). Normal overruns hit it: 6 of 10 blocked missions on 2026-11-23 were parked by the spend cap after passing QC, and `check_mission_spend_cap` always pauses at the cap.
- **Do:** set the cap to 4x the quoted (likely) cost, and add an SOW option, "If the cap is exceeded: stop and ask me / keep going", stored on the approved SOW and honoured in `phases_runtime._prepare_runtime_qc`. "Keep going" records an over-cap warning (chain trace, alert, UI badge) instead of blocking completion. Show the cap and the chosen behaviour in the Chat SOW panel and mission detail cost panel.
- **Check:** estimator and spend-cap unit tests for both choices, the cap shown in the SOW, and a mission that exceeds the quote completing with a warning when "keep going" is chosen.

### Done (2026-12-09) — live "still working" indicator on the Missions pages

- **Done:** added `apps/mission-control/app/lib/mission-progress.ts` + tests and updated `MissionProgressPanel.tsx`, `missions/page.tsx`, `missions/history/page.tsx`, and `globals.css` with a pulsing live indicator, total elapsed time, time in phase, intra-phase estimated progress capped below the next milestone, slow-phase warning, and live elapsed badges on in-progress rows in Recent Missions and Mission History (terminal and completion-blocked missions stay static). Live end-to-end verification pending next live mission.

### Done (2026-12-09) — Mission Control footer

- **Done:** added `apps/mission-control/app/components/shell-footer.tsx` inside `app/(shell)/layout.tsx` with `flex: 1 0 auto` on `.shell-main`, displaying app version, runtime connection status, and Settings/History/Audit links.

### Design Reconciliation & Semantic Engine Upgrade (Phases 1, 3, 4, 5, 7 done; Phase 2 partial; Phase 6 blocked)

Audit: `docs/DESIGN_VS_BUILD_AUDIT_2026-08-01.md`. Ordered execution plan:
`docs/UPGRADE_RECONCILIATION_PLAN_2026-08-01.md`. Decisions D1/D2/D3 are
settled — see Current Status above and the plan's §1. Non-goals are listed in
the plan's §11 and must be refused if they resurface; §14 lists what must not
be weakened.

1. **DONE (2026-08-01) — Phase 1** (plan §4) — truth reconciliation,
   documentation only. UPG-10 `docs/ADR_DESIGN_RECONCILIATION_2026-08-01.md`
   (19 verdict rows; **governing document — outranks the numbered design
   corpus**) · UPG-11 binary synthesis formally retired, `AGENT-11-DEPLOY` and
   `AGENT-09-HW` role strings rewritten in `agent_registry.py` · UPG-12
   `docs/IMPLEMENTATION_STATUS.md` rescoped to the v1.3 mission-pipeline surface
   with an explicit "Semantic depth — scoped out" row · UPG-13 tolerance claim
   retired, replacement metrics recorded in ADR row 9 · UPG-14
   `docs/DESIGN_TRACEABILITY.md` (all 64 design docs → status → module →
   evidence) · UPG-15 corpus README at
   `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/README.md`
   plus a 2026-08-01 staleness block on
   `docs/archive/2026-06-12/HGR_Gap_Report_1.md`.
   All five exit criteria met — per-criterion evidence is in the plan's §4 exit
   table. **Read the ADR's "Corrections to the audit and plan" section** before
   assuming any UPG-1x item was skipped: three plan premises failed validation
   against live code and were deliberately not executed as written.
   **The likely confusion was honoured:** retiring binary *synthesis* did not
   remove `toolchains.py` *syntax validation*, which stays.
2. **DONE — Phase 2** (plan §5). UPG-21 / UPG-22 / UPG-23 landed 2026-08-01.
   **UPG-20 durable evidence landed 2026-08-12**
   (`docs/evidence/s1_01_live_generation_go_20260811.json`). Phase 6 is no
   longer blocked on S1-01.
3. **Phase 3** (plan §6) — LogicNode schema v2, additive. Single insertion
   point: `services/pod-worker/pod_worker/main.py:_build_schema_node` (~L265),
   through which both `_coerce_schema_node` (~L317) and
   `_logicnodes_from_extraction` (~L394) route. Promote descriptive fields out
   of the free-form `payload` as *optional* top-level properties, and populate
   `types.in`/`types.out` from AST signatures that already exist
   (`JsFunctionInfo.signature`, `JavaMethodInfo.parameters/return_type`, Python
   `ast` annotations). Gets more expensive with every mission that accumulates
   rows in `mission_logicnodes`.
4. **Phase 4** (plan §7) — real Refined-IR projection. UPG-40 (`projection_method`
   field, `"templated_v1"` vs `"ast_v1"`) ships even if the rest slips.
5. **Phase 5** (plan §8) — behavioural equivalence, executed inside RQCA's
   existing hardened Docker sandbox (`rqca_agent.py:649-661` —
   `--network=none --read-only --cap-drop=ALL`, 60s, 512MB). **Do not build a
   second execution path.**
   **OPEN DECISION (raised 2026-08-04, not yet made): Phase 5 cannot verify
   BUILD_NEW missions at all.** Behavioural equivalence projects vectors from
   LogicNodes, and LogicNodes come from *extracting* existing source. A
   BUILD_NEW mission has no source to extract from, so it produces **zero**
   LogicNodes and the gate reports `skipped` /
   `"no Refined-IR module in mission metadata"` — correctly and permanently, on
   every such mission. Phase 5 as designed verifies missions that *transform*
   code, not missions that *create* it. The candidate answer is to project
   vectors from the **generated artifact's own AST** and execute them against
   the contract's acceptance criteria, which turns the gate from
   "old behaviour == new behaviour" into "delivered behaviour == contracted
   behaviour". That is a genuine scope change to D1 and needs an ADR amendment
   before any code. Until it is decided, `skipped` is the honest result and must
   not be papered over by relaxing the gate.
6. **Phase 6** (plan §9) — EDCP. Execute `docs/EDCP_PHASE_PLAN.md` as written,
   with one inserted sub-phase first: **EDCP-02a**, a Delta consumer as the
   pod-audit gate. Delta already has two live producer call sites
   (`phases_build.py:250`, `:816`) and a natural gate in
   `lifecycle.py:_advance_verified_to_complete`, making it the cheapest way to
   make a lane genuinely load-bearing. S1-01/UPG-20 is closed; remaining
   work is a live-bus exercise with `EVENT_DRIVEN_CONTROL_PLANE_ENABLED`.
7. **Phase 7** (plan §10) — consolidation: LogicNode dependency graph in
   Mission Control (needs Phase 3's data; must respect the CSP work deferred
   from remediation Phase 4), LangGraph decision, `docs/MISSION_TAXONOMY.md`,
   formal deferral of the Doc 30 registry.

### Full Whole-App Code Review Remediation (Phases 0-3 done; Phase 4 remaining)

Findings: `docs/FULL_APP_CODE_REVIEW_FINDINGS_2026-07-05.md`. Ordered
execution plan: `docs/FULL_APP_REMEDIATION_PLAN_2026-07-05.md` (validated
against external standards/industry practice — OWASP secure-defaults
guidance, the Terraform/Ansible/kubectl dry-run-by-default pattern, the
community-standard embedded-standalone-server approach for Next.js-in-
Electron, and the 2024 Microsoft SmartScreen policy change that favors
Azure Artifact Signing over an EV certificate).

1. **DONE — Phase 0** (`docs/FULL_APP_REMEDIATION_PLAN_2026-07-05.md`
   §3) — harden production runtime defaults: `RQCA_ENFORCEMENT_ENABLED`
   compose default (`deploy/docker-compose.yaml:326`, now `:-true`, plus a
   `load_settings()` production fail-fast guard), production MinIO
   credentials (prod overlay now requires real values via compose `:?`
   syntax, plus an app-level guard against the literal
   `minioadmin`/`minioadmin123`), `GATEWAY_ADMIN_BYPASS` warn-only-in-prod
   inconsistency (`api_gateway/main.py:1663-1667`, now raises
   `RuntimeError`), `CORS_ALLOW_ORIGINS` (env-overridable, required
   explicit value in prod), and `agent-runtime`'s `SERVICE_API_KEY` weak
   default (`"worker-key"` fallback removed, fails fast at import). Full
   verification evidence in `docs/HANDOFF_CURRENT.md`'s "Latest Completed
   Work" section.
2. **DONE — Phase 1** (script/tooling safety guardrails — dry-run-by-default
   for destructive scripts). Full per-item list and verification evidence
   in `docs/HANDOFF_CURRENT.md`'s "Latest Completed Work" section. Also
   fixed in passing: the actual root cause of Phase 0's one noted
   "pre-existing, unrelated" test flake.
3. **DONE — Phase 2** (frontend UI correctness/accessibility/data-integrity).
   Full per-item list and verification evidence in
   `docs/HANDOFF_CURRENT.md`'s "Latest Completed Work" section. Two findings
   (Alerts persistence, chat session retention) needed genuine decisions
   rather than mechanical fixes — both resolved with explicit user sign-off.
4. **DONE — Phase 3** (documentation accuracy — findings #15/#28).
   `docs/METRICS_SOURCE_MODULES.md` now documents all four previously-missing
   source modules (`llm_delegation/metrics.py`, `pod-worker/main.py`,
   `audit-worker/main.py`, `agent-runtime/main.py`) in full, and the stale
   lowercase mission-state casing in `orchestrator_metrics.py:57` and the doc
   is now uppercase. Full detail in `docs/HANDOFF_CURRENT.md`'s "Latest
   Completed Work" section. **NEXT: Phase 4.**
5. Phase 4 (Electron/Windows installer buildout) last — the only phase
   with real architecture decisions (build-mode reconciliation via an
   embedded standalone Next.js server, code signing, NSIS install/uninstall
   hooks). Three sub-decisions are explicitly flagged in the plan as
   needing user sign-off before implementation: Docker-lifecycle-on-quit
   behavior (§7.2), the Docker Desktop/WSL2 prerequisite story (§7.4), and
   the auto-start decision (§7.7).
6. Do not fix individual findings out of this order — the plan's
   sequencing rationale (§2 of the plan doc) is deliberate: cheapest/
   highest-exposure fixes first, architecture-decision work last so its
   rebuild inherits every earlier phase's fixes.

### Mission Control UX Lock-In (implemented; live browser proof pending)

Tracked by `docs/evidence/mission_control_ux_lockin_2026-07-02.md`.

- DONE: PM clarification cards and recommended-default flow in Mission Control
  chat.
- DONE: local output-folder status route plus guarded local Open Folder and VS
  Code actions.
- DONE: artifact panels expose the output path/status even when no generated
  artifact is recorded yet.
- DONE: Continue with PM preloads prior mission/output/artifact context for
  follow-up work.
- DONE: Live Progress panel exposes state-specific next actions for waiting,
  blocked, retrying, stale, and finished missions.
- VALIDATED: focused frontend/backend tests, Mission Control build/lint, and
  Docker rebuilds for the changed UI/orchestrator images.
- NEXT: run the post-restart Angular Snake browser mission and confirm the UX
  behaves correctly under a real mission.
- A code review pass since this implementation found and fixed 5 defects in
  this feature area (stuck-mission gating, missing auth on the local-folder
  routes, a suppressed PM clarifying question, and 2 frontend bugs) — see
  "Post-Review Hardening (2026-07-02)" under Recently Completed.

### Repository ZIP Import Migration (active implementation)

Tracked by `docs/REPO_ZIP_IMPORT_MIGRATION_PLAN.md`. This replaces the
GitHub API based repository intake path with local `.zip` repository snapshots
so Mission Control can index source without GitHub credentials or network
access.

- DONE: Phase 1 archive core. Added a safe ZIP archive helper for path
  normalization, common-root stripping, archive SHA-256 hashing, entry limits,
  large-file skipping, selected text reads, and binary detection. Focused
  archive helper tests pass.
- DONE: Phase 2 import route. `POST /api/repo/import` now accepts
  multipart/form-data with an `archive` `.zip` upload plus `display_name`,
  `source_ref`, `subdirectory`, and `max_files`; it indexes the archive locally
  and returns ZIP metadata while enforcing upload-size and truncation signals.
- DONE: Phase 3 review route conversion. `POST /api/repo/review` now accepts
  multipart/form-data ZIP review requests, requires `archive_sha256`, includes
  required selected paths outside the display slice, reads selected file text in
  one ZIP pass, and returns the existing review bundle shape without GitHub API
  calls.
- DONE: Phase 4 UI migration. The `/repo` page now renders a local ZIP file
  selector, source-ref metadata, archive hash/root-prefix summaries, FormData
  import/review calls, and review-gate reset behavior when archive scope changes.
- VALIDATED: Mission Control `npm run lint`, full `npm run test` (87/87), focused
  `npm run test -- app/api/repo` (22/22), and targeted Playwright repo intake
  e2e passed.
- NEXT: Phases 5-7. Add mission launch index guard, repo knowledge ingestion,
  and PM/pod-worker repository context loading so indexed repo content becomes
  available from the internal database.

### Verification & Reporting Hardening (Phase 1-3 complete; verification backlog remains)

Tracked in full by `docs/archive/2026-07-03/UPDATE_PLAN_VERIFICATION_HARDENING_2026-06-29.md`. Surfaced
by a live "Modern Neon Pong" chat-intake mission on 2026-06-29 that reached
`COMPLETE` but whose artifact did not match its own contract.

0a. **Phase 1 — verification means correctness** (DONE):
    - DONE (1a): Artifact-format gate in `equivalence_verifier.py` — a `.js`
      artifact against an HTML-file contract now fails verification and blocks
      under enforcement. Verifier tests pass, including a Neon Pong regression.
    - DONE (1b): Replaced the always-`manual_review` `_check_acceptance_criteria`
      with real per-criterion coverage evaluation.
    - DONE (1c): Tagged the artifact verification block
      `verification_scope="integrity"` and the equivalence report
      `verification_scope="correctness"`, clarified the integrity-check copy, and
      updated the Mission Control `EquivalenceReportPanel` so integrity no longer
      reads as "runs."
    - DONE (1d): Closed the follow-up false negatives: prohibited `.js/.css`
      mentions such as "no external .js/.css" no longer expand acceptable
      deliverable formats, and extensionless artifacts fail when the contract
      names a required format.
    - TODO: Live re-run of a Pong-style mission to confirm the gate end-to-end
      (pending stack restart).
0b. **Phase 2** — DONE in main: runnable-artifact smoke evidence now rides the
    existing RQCA path, JavaScript syntax failures short-circuit as real runtime
    QC failures, HTML artifacts get static structure plus inline-script syntax
    smoke with honest browser-load `DRY_RUN` reporting, and an authoritative
    `lifecycle_engine` field is emitted through orchestrator, gateway,
    chain-trace, and Mission Control.
0c. **Phase 3** — DONE in main and live stack: non-ASCII artifact
    regression coverage, packaging-time mojibake guard/repair, codegen / packaging /
    storage-readback diagnostic trace, lifted PM clarifying-question/context
    truncation, and a passing live non-ASCII mission rerun recorded at
    `docs/evidence/phase3_non_ascii_smoke_latest.json`.

1. Run Phase 13 Mission Control UI smoke for the same mission path covered by the
   backend/API smoke.
2. Run Phase 13 failure-injection proof against the live stack: interrupt
   protocol-bus MCP or another runtime dependency mid-mission and verify
   retry/resume or clean user-visible failure.
3. Run Phase 13 provider-fallback proof with an invalid primary provider key and
   confirm fallback is recorded in mission output/evidence.
4. Run full `make validate` in the current environment and capture the result.
5. Raise or explicitly defer the remaining Phase 8 `mission_flow_v2/` branch
   coverage carry-forward. Current evidence: isolated suite 81 passed with
   91.56% line / 71.69% branch, and broader related suite 170 passed with
   92.43% line / 74.70% branch, against the older 90% / 85% strict target.
6. Add Settings provider/key/model preflight that performs a real small provider
   call and reports the actual provider status.
7. Move provider/model selection fully into the Mission Control settings/vault
   path instead of relying on `.env` defaults.
8. Rotate exposed provider keys before any public, partner, or shared deployment.

### Protocol Bus Program (4 staged initiatives)

The full effort to evolve the Protocol Bus from a telemetry sidecar into an
agent-coordination backbone is documented as a staged program in
`PROTOCOL_BUS_PROGRAM_ROADMAP.md`:

- **Stage 1 — PBLA** (`docs/archive/2026-07-03/PROTOCOL_BUS_LANE_ACTIVATION_PLAN.md`): real producers on
  all six lanes. Plan validated against code; **PBLA-00 in progress**. Detailed
  below.
- **Stage 2 — EDCP** (`EDCP_PHASE_PLAN.md`): consumers + control-flow inversion.
  Reactivated from archive; EDCP-01 complete, EDCP-02 pending.
- **Stage 3 — Agent Runtime Split** (`AGENT_RUNTIME_SPLIT_PLAN.md`): agents as
  independent bus-participant processes. Stub, not scheduled.
- **Stage 4 — Semantic Bus** (`SEMANTIC_BUS_PLAN.md`): embedding-based routing.
  Stub, not scheduled.

PBLA is the prerequisite for the load-bearing cutovers in EDCP. PBLA only makes
the lanes observable (telemetry); EDCP is what makes them load-bearing.

### Protocol Bus Lane Activation (PBLA, Stage 1) — code complete + live-validated

Status: PBLA-00 (shared discriminators), PBLA-01 (Delta), PBLA-02 (Omega),
PBLA-03 (Beta), and PBLA-04 (Rho) are implemented and unit-tested. **Live
validation ran 2026-06-30**: 20 missions through the real Mission Control chat
UI, all reaching `COMPLETE`. Alpha/Sigma/Delta/Omega confirmed firing with zero
DLQ writes; Rho confirmed via a direct producer smoke test. Full results,
code-artifact review, and recommendations:
`FIRST_FULL_SYSTEM_RUN_FINDINGS_2026-06-30.md` (repo root).

**Two real issues surfaced by the live run — both fixed and committed since
(see Current Status above):**
- **Beta never fired across all 20 missions.** Fixed in commit `07883d7`: the
  emission was added to `_prepare_specialist_plan` (the function that actually
  sets `generated_output`, not `_prepare_specialist_assignment` as originally
  documented). Live re-confirmation still pending — see Current Status.
- **Pod-audit agent misrouting.** Fixed in commit `4445b6b`.

**Also surfaced (not PBLA-specific, but same run):** 2 of 20 missions (C, R)
generated the wrong language entirely (Python simulating the target language)
and still reached `COMPLETE`. **Addressed in commit `a63dfaf`** — see Current
Status for why the originally-suspected "no gate exists" diagnosis was wrong
and what the new check actually does. Live re-confirmation still pending.

**Environment note:** the battery's database state was subsequently wiped by
`stop_app.bat` (`docker compose down -v`). The stack has since been rebuilt and
brought back up (see Current Status) — Postgres and `INTERNAL_SERVICE_API_KEY`
issues from `docs/archive/2026-07-03/STACK_REMEDIATION_PLAN_2026-07-01.md` both look resolved,
pending final live-mission confirmation.

- **PBLA-05** (optional): lane observability surfacing in the operations snapshot.

Once the Beta fix lands and the stack remediation is done, Stage 2 (EDCP)
becomes unblocked — its consumers filter PBLA's `pbla_*` discriminators off the
shared broadcast channels.

Tracked in full by `docs/archive/2026-07-03/PROTOCOL_BUS_LANE_ACTIVATION_PLAN.md`. Standalone and
independent of the EDCP phase plan — can run before, during, or after it. The
Protocol Bus infrastructure (`protocol-bus-mcp`, all six Pydantic-validated
payload types, HMAC/replay/dedup/backpressure/DLQ) is fully built; the gap is
adoption. A repo-wide trace confirms only two of six lanes have live producers
in the mission pipeline: Alpha (`phases_build.py`) and Sigma (via
`knowledge_lake.broadcast_knowledge_ready` in `phases_intake.py`). This
initiative adds the four missing call sites following the proven Alpha/Sigma
fire-and-forget pattern. No schema changes, no new infrastructure — wiring only.

- PBLA-00 — Foundation: shared emission-discriminator constants in a new
  `orchestrator/protocol_bus_emissions.py`. Do first — PBLA-01..04 and EDCP-02/04
  all import these so producers and consumers cannot drift (consumers tail the
  broadcast channel, so a discriminator is mandatory, not cosmetic).
- PBLA-01 — Delta (audit verdicts) in `phases_build.py`. Lowest risk; insertion
  point, payload fields, and verdict mapping ({PASS,FAIL,WARN}) all confirmed.
  Emit inside the `MISSION_POD_AUDIT_COMPLETE` idempotency guard.
- PBLA-02 — Omega (PM ↔ user handoff) in `phases_delivery.py`. Do not extend
  `OmegaPayload`; handoff metadata + `message_type` discriminator ride inside
  `feature_contract` per the EDCP-02 deferral note in `protocol_bus_producer.py`.
- PBLA-03 — Beta (specialist/LogicNode results) in `phases_runtime.py`
  `_prepare_fusion` (after `generated_output` is set). Insertion point confirmed;
  `language` is present but `logicnode_id`/`confidence_score` must be synthesized
  and clamped to `[0,1]`.
- PBLA-04 — Rho (traffic/rate-limit control) in `llm_delegation/providers.py`
  (`_post_with_retry` 429 path / `_call_provider` finally). Candidate sites
  confirmed; blocker: `settings` is not in scope at the provider layer — pick the
  emit-one-layer-up vs module-accessor vs higher-level-signal option first.
- PBLA-05 — Lane observability surfacing (optional, last): expose per-lane
  activity in the operations snapshot / Mission Control. Read-only, no new
  producers.
- Closing evidence: one live mission showing traffic on all six
  `protocol:{lane}:*` streams, captured under `docs/evidence/` parallel to the
  S1-01 evidence, with a new Current Proof Points row in
  `docs/IMPLEMENTATION_STATUS.md`.

---

## Recently Completed

### Full Whole-App Code Review (2026-07-05): read-only, five slices, ~30 findings, remediation plan pending

A full, read-only code review of the entire application (not just the
Windows/Electron packaging layer originally scoped), via four parallel
background review agents (frontend UI, Electron/Windows, deploy/infra/CI,
scripts — each explicitly read-only) plus a direct 3-file self-review of
`services/agent-runtime/`. Full report:
`docs/FULL_APP_CODE_REVIEW_FINDINGS_2026-07-05.md`. Explicit instruction:
findings-only, nothing fixed in this pass.

- Established that the app currently runs as a web app (`start_app.bat` →
  Docker Compose + a plain Next.js server opened in the default browser),
  not as a packaged Electron app — the Electron build is a separate,
  parallel path.
- Slice A (frontend UI): 13 findings — Alerts "Acknowledge"/"Mark Resolved"
  don't persist (local state only); stale-response races in mission/detail/
  artifact data fetching; a literal `✕` renders as raw escaped text; two
  non-semantic clickable `<div>`s with no keyboard access; guided-tour
  dialog never calls `.focus()`. No XSS vector found.
- Slice B (Electron/Windows packaging): the packaged app's 14 `app/api/*`
  routes cannot function at all — static export (required for Electron)
  physically hides `app/api` at build time because Next.js static export is
  incompatible with dynamic App Router routes; confirmed via
  `scripts/build-electron.mjs` explicitly renaming the directory away and
  back. Also: cosmetic-only Docker check, zero Docker-lifecycle code in the
  Electron main process, unsigned release artifacts, no NSIS
  install/uninstall hooks, `deleteAppDataOnUninstall` doesn't touch the real
  vault file. Full 7-point gap list for a real installer in §8 of the
  findings doc.
- Slice C (`services/agent-runtime/`): clean; one weak-default-secret
  finding (`SERVICE_API_KEY` defaults to `"worker-key"`).
- Slice D (deploy/infra/CI): `RQCA_ENFORCEMENT_ENABLED` compose default
  silently reverts the hardened code default back to `false` in every
  profile including production; production MinIO credentials fall back to
  `minioadmin`/`minioadmin123`; `GATEWAY_ADMIN_BYPASS=true` only warns in
  prod instead of failing fast; `METRICS_SOURCE_MODULES.md` omits 4 real
  in-use metrics. Dockerfile hygiene and CI security scanning both clean.
- Slice E (`scripts/`, 58 scripts, + `Makefile`): duplicate `demo:` target
  silently shadows the intended one; real DR drill and two qualification
  scripts default to destructive live mutation with no confirmation; the
  git-history-scrub script unconditionally rewrites history with no
  dry-run/backup; the operations runbook's own recovery steps violate its
  own compose-pairing warning. No SQL injection or shell command injection
  found anywhere in the ~25 scripts with no material findings.
- `scripts/validate_documentation.py` passes with the new findings doc
  included.
- **Not done in this pass (deliberately deferred):** no fixes. The
  remediation plan derived from these findings was written separately —
  see "Full Whole-App Remediation Plan" below.

### Full Whole-App Remediation Plan (2026-07-05): 4-phase ordered plan, validated against external standards, execution not started

Ordered execution plan derived from the findings above:
`docs/FULL_APP_REMEDIATION_PLAN_2026-07-05.md`. Each phase cites the
specific findings it closes and, where a genuine design decision was
needed rather than an obvious bug fix, the external standard/industry
practice consulted.

- **Phase 0 — harden production runtime defaults** (closes findings
  #1/#2/#18/#23/#26): `RQCA_ENFORCEMENT_ENABLED` compose default, MinIO
  default credentials, `GATEWAY_ADMIN_BYPASS` warn-vs-fail-fast
  inconsistency, hardcoded `CORS_ALLOW_ORIGINS`, agent-runtime weak
  default secret. Grounded in OWASP Top 10:2025 A02 (Security
  Misconfiguration) and this codebase's own existing fail-fast precedent
  (the adjacent CORS-wildcard check in `api_gateway/main.py`).
- **Phase 1 — script/tooling safety guardrails** (closes findings
  #6/#7/#8/#9/#10/#19/#20/#24/#25/#27/#29): inverts every destructive
  script's default to dry-run-first, following the same shape as
  Terraform plan/apply, Ansible `--check`, and `kubectl --dry-run`; the
  git-history-scrub fix specifically aligns with `git-filter-repo`'s own
  fresh-clone safety model.
- **Phase 2 — frontend UI correctness/accessibility** (closes findings
  #3/#11/#12/#13/#14/#21/#22, plus the CSP `unsafe-inline` and
  `global-search.tsx` dead-code items): straightforward fixes, no
  architecture decisions; flags the CSP nonce trade-off as best deferred
  until Phase 4 lands (dynamic rendering will be required anyway).
- **Phase 3 — documentation accuracy** (closes findings #15/#28): the
  `METRICS_SOURCE_MODULES.md` omissions and the stale mission-state-casing
  mismatch.
- **Phase 4 — Electron/Windows installer buildout** (closes findings
  #4/#5/#16/#17 plus the §8 gap list): the only phase with real
  architecture decisions. Core decision — replace static export with the
  same `output: 'standalone'` Next.js server the Docker/web-app path
  already runs, launched as a child process from the Electron main
  process, following the community-standard pattern for exactly this
  Next.js/Electron problem; this resolves the build-mode split and the
  broken-API-routes finding in one change. Code signing recommendation:
  Azure Artifact Signing over an EV certificate, since a 2024 Microsoft
  SmartScreen policy change means EV no longer bypasses the warning any
  better than OV. Three sub-decisions flagged for explicit user sign-off
  rather than an assumed default: Docker-lifecycle-on-quit behavior,
  Docker Desktop/WSL2 prerequisite handling, and an auto-start decision.
- Sequencing rationale (plan §2): cheapest/highest-exposure fixes first
  (Phase 0), architecture-decision work last (Phase 4) so its rebuild
  inherits every earlier phase's fixes instead of needing a second pass.
- **Not done in this pass:** no implementation — this is a sequencing and
  justification document only. See "Full Whole-App Code Review
  Remediation" under Active Work Queue for the tracked next step (execute
  Phase 0).

### Documentation Audit and Reduction (2026-07-03): fictional docs deleted, license/classification errors fixed, one real code bug found

Full inventory-and-accuracy audit of theFactory's documentation, done in
two passes (initial inventory/classification/reduction, then a targeted
verification pass over docs not deeply checked in the first pass).

- Inventoried 105 active docs (89 under `docs/`, 16 root/app/GitHub-template
  files) plus 212 already-segregated historical files under
  `docs/archive/`/`docs/evidence/`.
- Deleted 3 docs describing entirely fictional systems: `EQUIVALENCE_
  VERIFIER.md`, `IS_AGENT.md`, `PORT_COORDINATOR_AND_LOGICNODE_SCHEMA.md`
  (plus `diagrams/ENTERPRISE_ARCHITECTURE_DIAGRAMS.md`, redundant with
  `ARCHITECTURE_DIAGRAMS.md`). The real `equivalence_verifier.py`/
  `is_agent.py`/`port_coordinator.py` modules are now documented accurately
  in `SUPPORTING_MODULES.md`.
- Archived 8 completed point-in-time plans/incidents to
  `docs/archive/2026-07-03/`: `AUDIT_PLAN.md`, the 2026-06-30 findings/
  session-log pair, `PROTOCOL_BUS_LANE_ACTIVATION_PLAN.md`,
  `PROTOCOL_BUS_MISSION_BATTERY_PLAN.md`, `UPDATE_PLAN_VERIFICATION_
  HARDENING_2026-06-29.md`, `STACK_REMEDIATION_PLAN_2026-07-01.md`,
  `AGENT_PROTOCOL_BUS_DATA_SYSTEMS_PLAN.md`.
- Pruned `HANDOFF_CURRENT.md` (1504 lines) and this file (1120 lines) down
  to current status plus the most recent review sweep; older entries moved
  to `docs/archive/2026-07-03/{HANDOFF_CURRENT,CURRENT_TODO}_OLDER_HISTORY.md`.
- Fixed two critical inaccuracies: `LICENSE_STRATEGY.md` claimed MIT with
  quoted MIT text (repo was then Dual AGPL-3.0/Commercial with a mandatory CLA, now unified under MIT;
  fixed the README license badge too); `DATA_CLASSIFICATION_POLICY.md`
  described a fictional 4-tier taxonomy not matching the real
  `DataClassification` enum.
- Rewrote 7 docs that described entire class-based APIs/config keys that
  don't exist, while omitting the real (differently-designed) modules:
  `AGENT_SCALING_AND_HEARTBEAT.md`, `LLM_DELEGATION.md`, `PROMPT_REGISTRY_
  AND_ASSETS.md`, `LLM_SAFETY_AND_DOCUMENT_PARSER.md`, `METRICS_SOURCE_
  MODULES.md`, `OBSERVABILITY_STACK.md` (fictional metric/alert names that
  would return zero results against real Prometheus/Grafana),
  `DEPENDENCY_ABSORPTION_DOCTRINE.md` (added a status section separating
  real code from aspirational governance policy).
- Fixed several minor inaccuracies: `SENSITIVE_CODE_HANDLING_POLICY.md`,
  `COMPLIANCE_EVIDENCE_MAPPING.md`, `LOCAL_FIRST_COMPLIANCE_PLAN.md` (3
  already-shipped items still marked "Outstanding"), `SETTINGS_
  REFERENCE.md` (3 undocumented fields), `KNOWLEDGE_LAKE_AND_EMBEDDINGS.md`,
  `DEPLOYMENT_DR_PLAYBOOK.md` (check-count inconsistency, real count is
  23), `dr_validation_runbook.md` (RTO/MTTR conflation, missing
  compose-file pairing flags matching the documented `docker compose
  down -v` gotcha, stale drill schedule), `dedicated_agent_canary_
  runbook.md` (outdated compose profile invocation).
- **Found and fixed a real code bug incidentally**: the api-gateway tagged
  sensitive-input missions with the invented string `"TIER_2_RESTRICTED"`,
  never matching the orchestrator's real `DataClassification` enum value
  (`"TIER_2_SENSITIVE"`) — `security_compliance.py`'s classification checks
  silently never recognized these missions as anything but unclassified.
  Fixed with a regression test proven to fail pre-fix via `git stash`.
- `scripts/validate_documentation.py` passing throughout. Full backend
  suite after the code-bug fix: 1348 passed, 5 skipped. `ruff check`
  clean. `api-gateway` Docker image rebuilt and the fix verified inside
  the container.

### Mission Control API Routes Review (2026-07-03): vault and gateway proxy had zero authentication

Security review of the Mission Control frontend's Next.js API routes
(`apps/mission-control/app/api/`, ~6.1k lines including `lib/server/`), via
two parallel finder passes (one relaunched after an initial premature
result), each candidate verified against actual code before fixing. Final
"everything else" slice of the systematic review effort spanning both
sessions.

- Fixed vault CRUD routes (`vault/route.ts`, `vault/test/route.ts`) having
  zero authentication — `isAuthorizedVaultRequest` existed, was tested, and
  was clearly intended to gate these routes, but was dead code never wired
  into any handler. Any unauthenticated caller could list/overwrite/delete
  every vault secret including `OPERATOR-API-KEY`. Fixed by wiring it into
  all four handlers.
- Fixed the `/api/gateway/[...path]` catch-all proxy — the path used for
  nearly all backend traffic including mission creation — having no
  operator-session gate at all, unlike every sibling privileged route.
  Fixed with the same `requireOperatorRequestSession` gate used elsewhere.
- Investigated and judged consistent with established design, not fixed as
  anomalies: `operator/mission-state`/`pm/feature-contract`/`review/approve`/
  `review/verify` all resolve to a single shared privileged backend
  credential rather than a per-caller one — matches this app's
  single-operator-role session model consistently, not an isolated
  deviation; the dev-bypass env flags are explicit opt-in with no
  default-on path (same accepted pattern as the backend's
  `GATEWAY_ADMIN_BYPASS`); `builder/review`'s file-content embedding is
  root-constrained and session-gated (a preexisting-secret-in-repo hygiene
  concern, not a route bug); ZIP archive handling was re-verified as still
  correctly hardened against zip-slip/decompression bombs; `open-vscode`'s
  `cmd.exe` string construction is a code smell but not currently
  exploitable given upstream regex validation.
- Confirmed after fixing: every `route.ts` in the API surface now has an
  auth check except `session/unlock`/`session/logout`, which is correct by
  design.
- Every fix has a regression test independently proven to fail against the
  pre-fix code via `git stash`. Frontend suite: 104 passed (20 test files).
  `tsc --noEmit` clean.

### shared_runtime Review (2026-07-03): artifact re-verification gap and diagnostic-bundle secret leak

Security/correctness review of `shared_runtime/` (~1.7k lines across 11
files: `agent_auth.py`, `agent_keys.py`, `crypto_keystore.py`,
`crypto_signing.py`, `prompt_guard.py`, `pii_guard.py`, `atomic_io.py`,
`protocol.py`, `errors.py`, `logging_config.py`, `__init__.py`), via two
parallel finder passes, each candidate verified against actual code and
callers before fixing:

- Fixed `get_build_artifact` (`orchestrator/routes/internal.py`) only
  re-verifying `verified` when a `signature_record` was present — unsigned
  artifacts (signing can fail via a swallowed broad `except`) reported a
  write-time-only `verified: true` never re-checked against currently
  stored bytes. Now falls back to re-hashing and comparing against the
  recorded digest via `hmac.compare_digest` when unsigned.
- Fixed the maintenance diagnostic-bundle env-var sanitizer
  (`system_maintenance.py`) only excluding names containing
  `_KEY`/`_SECRET`/`_PASSWORD` — missed `VAULT_TOKEN`/`VAULT_ROLE_ID`
  (no matching substring) and connection-string vars (`POSTGRES_URL`,
  `REDIS_URL`) that embed a plaintext password in the URL regardless of var
  name. Expanded the name denylist and added value-level userinfo
  redaction for any URL-shaped value.
- Investigated and refuted / deferred as accepted tradeoffs: RIR-module
  signature verification failures are explicitly documented as "best
  effort" and non-fatal (logged, never block the mission) — looks
  intentional, flagged for revisiting now that signing is load-bearing for
  compliance reports too, not changed in this pass. A TOCTOU race in
  `load_or_create_signing_key` on first-time key creation is real but
  low-blast-radius (each artifact's public key travels with its own
  signature record, so per-artifact verification is unaffected). The
  plaintext signing-key fallback default matches documented dev/staging
  convenience intent. A stale `pii_guard.py` docstring referencing a
  nonexistent `scan_envelope()` function was fixed. `atomic_io.py`'s
  reliance on `tempfile.mkstemp`'s default 0600 mode was reviewed and
  confirmed not loosened by umask on POSIX (umask only removes bits, never
  adds them) — no fix needed.
- Every fix has a regression test independently proven to fail against the
  pre-fix code via `git stash`. Full backend suite: 1348 passed, 5 skipped.
  `ruff check` clean. Rebuilt `deploy-orchestrator`, `deploy-api-gateway`,
  and `deploy-pod-a-worker` (all three import `shared_runtime`) and
  verified the fixes directly inside the rebuilt containers.

### Verification & Compliance Gates Review (2026-07-03): permissive-by-default gates, plus 2 confirmed idempotency bugs

Correctness/security review of `equivalence_verifier.py`,
`port_coordinator.py`, `security_compliance.py`, `rqca_agent.py`
(~2.1k lines total), via two parallel finder passes (one re-run after an
initial premature/empty result), each candidate verified against actual
code and callers before fixing:

- Confirmed (two independent passes): `MISSION_SECURITY_COMPLIANCE_ENFORCEMENT_ENABLED`
  and `RQCA_ENFORCEMENT_ENABLED` both defaulted to `false` — a mission with
  a detected hardcoded secret or a failing runtime QC verdict proceeded to
  delivery by default (`status: "warned"`, never `"blocked"`). User-
  confirmed decision: both now default to `true`; env-var opt-out remains
  available.
- Fixed a PORT extraction-phase re-entrancy gap in `_prepare_specialist_plan`
  (`mission_flow_v2/phases_build.py`) — the only sibling branch without a
  `_chain_event_exists` guard, risking duplicate LLM-derived extraction
  results and a duplicate `MISSION_PORT_EXTRACTION_COMPLETE` event on
  re-entry.
- Fixed a security-compliance report idempotency gap in
  `_prepare_security_compliance_report` (`mission_flow_v2/phases_delivery.py`)
  — no cache check (unlike its RQCA sibling), so the report was rebuilt and
  re-signed on every completion-gate retry, overwriting the prior
  `signature_record`, with an un-deduplicated audit event firing each retry.
  Now cached and reused like `_prepare_runtime_qc`.
- Investigated and refuted / deferred as architectural: advisory-only
  (`required=False`) acceptance-criteria/concept-coverage keyword heuristics
  in `equivalence_verifier.py` (disclosed, cannot flip the load-bearing
  verdict); the Python-fallback language-content-signature detector's
  8-of-19-language coverage (disclosed in its own docstring, left for a
  scoped follow-up); `port_coordinator.py`'s `extraction_degraded` flag
  being computed but never consumed by a downstream gate (a real wiring
  gap, but fixing it requires a design decision on whether degraded
  extraction should become a required check); RQCA's Docker-unavailable
  `DRY_RUN`→`ADVISORY` fallback never blocking (an inherent "couldn't
  execute" limitation, not part of the enforcement-default decision above);
  regex-based secret/dangerous-pattern scanners being trivially evadable by
  generated code (accepted heuristic-scanner limitation, same category as
  the weak-regex finding accepted in the api-gateway review); silently
  swallowed report-signing failures leaving an unsigned report with no
  marker (minor, not patched).
- Every fix has a regression test independently proven to fail against the
  pre-fix code via `git stash`. Full backend suite: 1346 passed, 5 skipped.
  `ruff check` clean. Rebuilt `deploy-orchestrator` and verified the new
  enforcement defaults directly inside the rebuilt container.

### pod-worker Review (2026-07-03): poison-message data loss, plus 4 smaller confirmed bugs

Correctness review of `services/pod-worker/pod_worker/` (~5.1k lines:
`main.py`, `language_extractor.py`, `ast_extractor.py`, `js_ast_extractor.py`,
`java_ast_extractor.py`, `concept_catalog.py`, `refined_ir.py`,
`tracing.py`), via three parallel finder agents reading full files, each
candidate verified against actual code before fixing:

- Fixed `_consumer_loop`'s catch-all exception handler permanently
  orphaning failed stream entries (no DLQ write, no acknowledge, and no
  `XCLAIM`/`XAUTOCLAIM` anywhere in this service to ever reclaim them) — now
  routes to the DLQ and acknowledges, matching the existing pattern for the
  four explicitly-handled exception types.
- Fixed a companion bug in `_write_dlq`: a failed DLQ write was only logged
  while the caller still unconditionally acknowledged the original entry,
  silently losing it forever on a transient Redis blip. `_write_dlq` now
  returns success/failure; callers only acknowledge on success.
- Fixed `refined_ir.py`'s `build_refined_ir_module` producing the literal
  string `"None"` as a function name when a LogicNode payload omitted
  `node_name`, instead of falling back to the concept name.
- Fixed `JavaScriptExtractor`'s function-detection regex silently dropping
  every paren-less single-arg arrow function (`x => x + 1`) from extraction.
- Fixed `PythonAstExtractor` receiving the untruncated source for AST
  parsing while the regex pass truncated to 512 KB — bypassed the size
  guard and produced inconsistent line numbers for large files.
- Fixed `JavaAstExtractor` injecting an empty-string entry into the imports
  list when `javalang`'s `path` attribute is empty/None on a malformed
  parse.
- Investigated and refuted: broad exception handling in the JS/Java AST
  extractors is correctly defensive (returns `success=False`, callers
  fall back to regex — no crash, no silent-wrong-success); `__init__.py`
  being empty is a non-issue (submodule import, not package import);
  `refined_ir.py`'s `effects`/`purity` naming is confusing but not
  functionally wrong; duplicate `concept_id`s across languages are
  currently harmless (per-language dedup scope) but noted as a latent
  cross-language trap; JS dynamic `import()`/`export ... from` and
  arrow-as-callback coverage gaps are real but scoped enhancements behind
  a disabled-by-default flag (`JS_AST_EXTRACTOR_ENABLED=false`), not
  correctness bugs.
- Deferred: `_run_agent_pipeline` runs `agent.execute()`/`.validate()`/
  `.report()` synchronously inside the async event loop with no
  `asyncio.to_thread`/executor offload, blocking the consumer and heartbeat
  loops during CPU-bound or blocking agent work. This needs a scoped review
  of `agent_base.py`'s execution/thread-safety model before changing — a
  reflexive `asyncio.to_thread` wrap risks introducing new bugs if agent
  internals assume single-threaded execution. Left as a flagged
  architectural item, not patched in this pass.
- Every fix has a regression test independently proven to fail against the
  pre-fix code via `git stash`. Full backend suite: 1342 passed, 5 skipped.
  `ruff check` clean. Rebuilt `deploy-pod-a-worker` and `deploy-orchestrator`
  images (the orchestrator image bundles `pod_worker.language_extractor` for
  AIM generation) and verified every fix directly inside the rebuilt
  containers.

### api-gateway Review (2026-07-03): 10 unauthenticated routes, plus 5 smaller confirmed bugs

Security/correctness review of `services/api-gateway/api_gateway/main.py`
(~2.8k lines), via four parallel finder agents reading the full file plus a
fifth targeted triage pass, each candidate verified against actual code and
orchestrator-side handlers before fixing:

- Fixed 10 routes with zero caller authentication: `create_mission`,
  `get_mission_pod_assignment`, `get_mission_chain_trace`,
  `create_pm_feature_contract`, `get_mission_logicnodes`,
  `get_mission_knowledge`, `get_mission_knowledge_graph`,
  `get_mission_audit_reports`, `get_mission_audit_artifacts`,
  `get_mission_audit_events`, `get_mission_build_artifacts`,
  `get_mission_build_artifact`, `download_mission_artifact`,
  `create_builder_preview` — all now require `_require_reader_access`.
  `update_mission_state` was checked and confirmed already correct (uses the
  deliberate `_resolve_mutation_forward_headers` pass-through pattern, with
  the orchestrator's own `MUTATION_AUTH_DEP` as the actual enforcement
  authority).
- Fixed a hybrid-mode `_require_operator_access` bypass (any non-empty
  `X-API-Key` granted access with zero validation).
- Fixed an X-Forwarded-For rate-limit bypass in `_client_identifier` (new
  `GATEWAY_TRUST_PROXY_HEADERS` env flag, default `false`).
- Changed `PROMPT_GUARD_MODE` default from `"log"` to `"block"` (explicit
  user product decision) so OWASP LLM01 prompt-injection attempts are
  rejected by default instead of merely logged.
- Fixed an Anthropic `max_tokens`/`thinking_budget` mismatch in
  `_anthropic_builder_preview` (max_tokens now scales with the
  caller-configurable thinking budget instead of a hardcoded 1200, which
  rejected every high-budget thinking-enabled request).
- Fixed a Gemini-3 model-detection gap in `_is_gemini_3_model` (hardcoded
  `3.1-`/`3.5-` prefixes missed `gemini-3.0-pro` and bare `gemini-3`;
  replaced with a generalized regex, verified no new false positives).
- Fixed an OpenAI refusal-content extraction gap in `_extract_openai_text`
  (`refusal`-type content blocks carry text under `refusal`, not `text`).
- Investigated and refuted: silent pod-manager fallback (pure in-process
  dict lookup, no network reachability failure to mask), chain_trace
  forgery (plain read-only proxy, no forgery vector), PII-scan field
  exclusions (attachments carry no inline content through this endpoint),
  `_dependency_status` exception swallowing (exceptions correctly degrade
  health flags — this is the right behavior for `/readyz`), unvalidated
  provider string (falls through safely to the offline fallback),
  markdown-lstrip/mixed-provenance labeling (no such lstrip exists; source
  labeling is consistent on every path). Weak base64/secret regex patterns
  in the PII/prompt-injection scanners were confirmed as a real but accepted
  limitation (heuristic defense-in-depth logging, not a hard control).
- Every fix has a regression test independently proven to fail against the
  pre-fix code via `git stash`. Full backend suite: 1337 passed, 5 skipped.
  `ruff check` clean. `deploy-api-gateway:latest` rebuilt and every fix
  verified directly inside the rebuilt container.
- Deferred/no further action: weak PII/secret regex patterns (documented
  limitation, not a hard control — would need a real entropy/pattern-based
  secret scanner to meaningfully improve, out of scope for this pass).

### Agent Orchestration Core Review (2026-07-02): AIM extraction was silently non-functional in production

Correctness review of `agent_base.py`, `agent_registry.py`,
`agent_personas.py`, `agent_integrations.py`, `agent_scaling.py`,
`is_agent.py`, `dependency_absorption.py`, `aim_generator.py` (~5.3k lines),
via parallel finder agents reading full files, each candidate verified
against actual callers before fixing:

- Fixed the most significant finding of the review effort so far: AIM
  (Application Intelligence Map) source extraction was silently
  non-functional in the deployed orchestrator container. `_extract_file`'s
  `pod_worker` import path used `Path(__file__).resolve().parents[2]`,
  correct in local dev but resolving to the filesystem root inside the
  built container (the Dockerfile only copies `services/orchestrator`'s
  contents to `/app`, no `services/` ancestor exists there) — apparently
  never verified against a real container. Even when reachable, the code
  filtered `result.concepts` for `domain == "import"`, a value the real
  pattern catalog never produces; `ExtractionResult` has its own correctly-
  populated `imports` field that was never used. Both silently fell through
  a broad exception handler to an empty/zero fallback with only a warning
  log. Fixed both: multi-candidate path resolution (checks which location
  actually exists), reads `result.imports` directly, and the Dockerfile now
  copies `services/pod-worker/pod_worker` to `/app/pod_worker` (no new pip
  deps needed). Verified working by running Python directly inside a
  rebuilt container image, not just locally.
- Also fixed the import-count cap: `detected_imports` was capped at
  `sorted(...)[:50]`, alphabetically dropping real dependencies (e.g.
  "requests", "sqlalchemy") for any codebase with 50+ distinct imports.
  Raised to 1,000 and folded into the existing `truncated` signal.
- Fixed a scaling-decision idempotency gap: `_prepare_specialist_plan`
  (`mission_flow_v2/phases_build.py`) recomputed a fresh `ScalingDecision`
  with new random partition IDs on every re-entry (it's explicitly
  re-entrant by design — the PORT two-phase flow re-enters it), orphaning
  already-emitted/completed partition work tracked under the old IDs. Fixed
  with a guard: skip recomputation if a decision already exists.
- Fixed a Java-detection false negative in `is_agent.py`: the detection
  regex was already reasonably Java-specific, but an additional gate
  required the literal word "java" to also appear in the prompt/source,
  silently skipping Java bootstrap-doc indexing for legitimate Java code
  that never mentions "java" by name.
- VALIDATED: full backend suite — 1332 passed, 5 skipped, 0 failed (1328
  baseline + 4 new regression tests). `ruff check` clean. `orchestrator`
  Docker image rebuilt and the AIM fix specifically verified inside the
  rebuilt container.

**Deferred, not fixed this pass:** `make_specialist_for_language`'s
case-sensitive language lookup and `make_agent`'s silent fallback to a
generic `SpecialistAgent` on a registry/factory-map mismatch
(`agent_base.py`) — real risks in principle, but the former has zero
callers anywhere in the codebase today; `dependency_absorption.py`'s
version-conflict-resolution ordering (first source wins, no conflict
surfaced) and stdlib-import miscategorization; `agent_scaling.py`'s silent
clamping of a misconfigured `max_instances` to 1 with no warning.

### Storage Layer Review (2026-07-02): audit-chain fork race fixed

Correctness review of `storage_missions.py`, `storage_artifacts.py`,
`storage_agents.py`, `storage_pods.py`, `storage_logicnodes.py`,
`storage_core.py`, `storage.py`, `models.py` (~3.1k lines), via parallel
finder agents reading full files, each candidate verified against actual
callers before deciding to fix or refute:

- Fixed a real concurrency bug: `insert_agent_action_event`
  (`storage_agents.py`) read the latest hash-chain digest for a `project_id`
  then inserted the next event as two unsynchronized statements (pool
  connections are `autocommit=True`, no transaction/lock around the pair).
  Two concurrent events for the same project could both read the same
  `prev_digest` and both chain onto it, forking the tamper-evident audit
  chain with no error (no unique constraint catches it). Fixed with a
  transaction plus `pg_advisory_xact_lock(hashtextextended(project_id, 0))`
  serializing concurrent writers per project.
- Investigated and refuted as live bugs (traced actual callers, not just
  code in isolation): `get_build_artifact` returning `artifact_text=None`
  for offloaded artifacts (intended — its one real caller,
  `routes/internal.py`, already redirects to a presigned URL);
  `row_to_mission`'s `len(row) >= 7` inference (every real query selects
  exactly 7 columns, the fallback branch is dead); `models.py`'s
  `risk_assessment`/`MissionAttachment.purpose` (zero readers anywhere);
  self-loop `MISSION_COMPLETION_BLOCKED` event accumulation (intentional —
  the code's own comment frames it as a checkpoint event, metrics already
  dedupe it).
- VALIDATED: full backend suite — 1328 passed, 5 skipped, 0 failed (1327
  baseline + 1 new regression test). `ruff check` clean. `orchestrator`
  Docker image rebuilt and verified to contain the fix.

**Deferred, not fixed this pass:** `storage_pods.py` pod-name
case-sensitivity (real risk in principle, one current caller, always
consistently cased); unconditional S3 re-upload on every
`upsert_build_artifact` retry (its main trigger was already closed by the
prior session's `_ensure_verified_build_artifact` lifecycle fix); no
digest verification of caller-supplied `digest_sha256` against actual
`artifact_text`; `models.py`'s `VALID_TRANSITIONS` table is pure
documentation, never enforced by `transition_mission_state` — a real design
gap, but wiring it in is a bigger behavioral change than this pass's scope.

### Mission Flow v2 + LLM Delegation Review (2026-07-02): 7 backend bugs fixed

Deep correctness review of `mission_flow_v2/` and `llm_delegation/`, reading
full files (not diffs) via parallel finder agents, each candidate verified
against the actual code before fixing:

- Fixed a critical recovery re-invocation bug: `advance_mission_lifecycle_v2`
  (`lifecycle.py`) iterated its full transition table from `queued` on every
  call regardless of the mission's actual state. Since the lifecycle-recovery
  loop restarts a driver task for every in-flight mission on every
  orchestrator restart, this silently re-ran `_prepare_pm_intake` and
  overwrote `feature_contract`/`mission_charter` with a fresh, non-
  deterministic LLM call each time. Fixed by reading the mission's actual
  current state once and skipping to the matching transition before running
  any preparer.
- Fixed duplicate partition-emission on retry: `_emit_partition_work_items`
  (`phases_intake.py`) only marked emission complete after every partition
  succeeded, so a mid-batch failure meant a retry re-emitted already-
  succeeded partitions with fresh random event IDs. Now tracks per-partition
  emitted IDs and persists progress on failure.
- Fixed runtime QC re-executing on every completion-gate retry:
  `_prepare_runtime_qc` (`phases_runtime.py`) had no cache-check guard, unlike
  the testdata-manifest step in the same function, so real sandboxed QC
  execution and a second LLM assessment re-ran from scratch on every retry.
  Now short-circuits on a cached, non-skipped report.
- Fixed a greedy JSON-extraction regex (`llm_delegation/text.py`,
  `_extract_decision_payload`) that spanned from the first `{` to the last
  `}` in the whole LLM response, discarding valid agent decisions whenever
  the response had reasoning-with-example-braces or two JSON blocks. Replaced
  with a balanced-brace scanner.
- Fixed `_normalize_pm_feature_contract`'s `intake_status` coercion
  (`normalizers.py`), which defaulted any unrecognized LLM value to `"ready"`
  (fail-open) instead of `"needs_clarification"` (fail-closed).
- Fixed a Windows drive-relative path-traversal edge case in
  `_write_artifact_to_disk` (`phases_build.py`) — a path like `C:evil.txt` is
  neither absolute nor `".."`-prefixed, so the fragment-based guard could
  miss it depending on drive-letter coincidence. Now validates the resolved,
  joined path against the mission directory.
- Defensive hardening: `_build_prompt` (`prompts.py`) now tolerates a
  non-numeric `risk_score` instead of an uncaught crash.
- VALIDATED: full backend suite — 1327 passed, 5 skipped, 0 failed (1319
  baseline + 8 new regression tests). `ruff check` clean. Every fix's test
  confirmed to fail against the pre-fix code via `git stash` before being
  accepted. `orchestrator` Docker image rebuilt from this code.

**Deferred, not fixed this pass** (lower confidence/impact):
- `generators_artifacts.py`: unguarded `int()` cast on LLM-supplied totals
  (`generate_master_logic_stream`); `primary_artifact` selection missing an
  `isinstance` guard on build-artifact list entries.
- `providers.py`: an unrecognized/malformed provider string silently routes
  to the OpenAI backend instead of failing explicitly; the fallback-provider
  path doesn't re-check safety-block state before resending a
  already-known-unsafe prompt.
- `normalizers.py`/`fallbacks.py`: several telemetry-only accuracy issues —
  `eliminated_duplicates` has no upper bound relative to node count, non-dict
  entries in `logicnodes` inflate duplicate counts, no size cap on
  `generated_code`, `_fallback_vc_commit_strategy` skips the `_clean_text`
  sanitization every other fallback builder applies.
- `text.py`/`health.py`: `_normalize_agent_choice` doesn't validate its own
  fallback is in `allowed_ids`; p95 latency computed via floor instead of
  ceiling, understating it for small sample sizes; `coverage_thin` verdict
  message can't distinguish an extraction failure from a dedup-only issue.

### Older History (archived 2026-07-03)

Entries older than the 2026-07-02/07-03 review sweep above (Post-Review
Hardening, Security Alert Remediation, Phase 8-13 backend items) were moved
to `docs/archive/2026-07-03/CURRENT_TODO_OLDER_HISTORY.md` to keep this file
focused on the active queue plus recent history.

---

## Current Known Gaps

| Area | Status |
|---|---|
| Design/implementation reconciliation | **CLOSED 2026-08-01 (Phase 1).** `docs/ADR_DESIGN_RECONCILIATION_2026-08-01.md` assigns an Implemented/Superseded/Deferred verdict to every design area and formally outranks the Feb–Mar 2026 corpus, which now carries a supersession README. `docs/DESIGN_TRACEABILITY.md` maps all 64 design documents to implementing modules |
| LogicNode semantic depth | **CLOSED 2026-08-01 (Phase 3).** Schema v2 promotes 5 descriptive fields to optional top-level properties and reserves 5 more; `payload` unchanged so no reader breaks. `types.in`/`types.out` now carry real signatures for **Python, Java, Haskell** — the only extractors that genuinely recover them. Go/OCaml/Julia/JS-TS stay empty by design, and that emptiness is now informative. The designed ~30-field semantic node remains **Superseded** per ADR row 6 |
| Refined-IR projection | **CLOSED 2026-08-01 (Phase 4).** For AST-backed languages the projection now carries real typed signatures, a real statement-level op stream (7 ops where there was 1), purity from genuine side-effect analysis, and executable equivalence vectors. Regex-only languages keep the templated path, now **labelled** `projection_method: "templated_v1"` so the artifact itself is honest rather than only the docs. RIR catalog populates on every write |
| Behavioural equivalence | **CLOSED 2026-08-02 (Phase 5).** A real `"verification_scope": "behavioural"` section now executes Phase 4's vectors in the shared hardened sandbox and reports a genuine pass ratio. Python only; other languages record an honest `skipped`. `MISSION_EQUIVALENCE_PYTHON_EXECUTION_ENABLED` is **wired** (UPG-21's strict-xfail fired as designed and was removed). Advisory until pass rates are measured across ≥20 real missions (UPG-53) |
| Envelope vocabulary mismatch | **CLOSED 2026-08-01 (UPG-22).** Turned out to be **live, not latent**: an operator setting `DEFAULT_EVENT_PRIORITY` to a lowercase bus value made every state envelope fail validation. Reconciled additively (schema accepts all six values; writers normalise via `to_event_priority`); `docs/PROTOCOL_ENVELOPES.md` documents both transports and corrects the plan's wrong premise about the correlation contract |
| Binary synthesis / LLVM | **CLOSED 2026-08-01 (Phase 1 / UPG-11).** Decision D2 recorded in the ADR; `AGENT-11-DEPLOY` and `AGENT-09-HW` role strings rewritten. `toolchains.py` syntax validation deliberately retained. The `agent_personas.py` Julia LLVM reference was **kept on purpose** — it describes Julia's own compiler, not a theFactory capability |
| LogicNode Registry (design Doc 30) | **Deferred, formalised 2026-08-03 (UPG-73).** Revisit trigger is now measurable against the RIR catalog's `projection_method`: a majority of modules reporting `ast_v1` **and** behavioural equivalence measured across 20+ real missions. Note condition 1 is gated by language coverage — only Python/Java/Haskell produce `ast_v1` today |
| RIR catalog | **CLOSED 2026-08-01 (UPG-43).** Upserted atomically on every module write, keyed by path so a re-run replaces rather than duplicates. Records carry `projection_method`/`ast_projected_fn_count`. Shape shared with `scripts/build_refined_ir_catalog.py` so rebuild and incremental update cannot drift |
| Pod taxonomy | **CLOSED 2026-08-01 (UPG-23).** Pod D relabelled "Mathematical & Functional" across registry role text, source comments, README, AGENTS.md, ARCHITECTURE docs, and diagrams. `pod="Pod D"` is a routing key and was deliberately left unchanged. Pods remain uneven (A:4, B:5, C:4, D:6 specialists) — renamed rather than restructured, per the plan |
| LangGraph | **DECIDED 2026-08-03 (UPG-71).** Doc 14 formally **Superseded** by `mission_flow_v2/transitions.py`; per-agent state machines are not being built. The disabled engine (730 lines + 2 pip deps + 9 test files) is retained for now — removal is scoped in the ADR with a trigger of "after UPG-20 lands", so a lifecycle change does not compete with a lifecycle validation. Imports are already guarded, so carrying cost is low |
| Mission taxonomy specification | **CLOSED 2026-08-03 (UPG-72).** `docs/MISSION_TAXONOMY.md` specifies all 27 values from the code, including which are inert (3 of 4 `DataClassification` tiers and 3 of 5 `DepthMode` values change no behaviour) and a checklist of every site that must be updated before adding a value. **Open defect it surfaced:** `type_strategy` covers 7 of 10 mission types, so `RUN_QC`/`ARCHITECTURE_DOCS`/`SELF_ANALYZE` silently receive `BUILD_NEW`'s codegen routing instruction |
| Artifact correctness | Phase 1+2 code now enforces explicit format mismatch/missing extension and records runnable-smoke evidence; live Pong rerun still needed |
| Artifact encoding | Phase 3 code adds non-ASCII regression coverage, conservative mojibake repair before digest, diagnostic trace, and passing live non-ASCII evidence at `docs/evidence/phase3_non_ascii_smoke_latest.json` |
| Engine reporting | Phase 2 code emits authoritative `lifecycle_engine`; live Mission Detail rerun still needed |
| Production audit | 23/23 checks pass; `INF-008` closed |
| Phase 8 coverage | Line target met; branch target follow-up remains at 74.70% against the older 85% branch target |
| Phase 13 UI | Backend/API smoke passed; Mission Control UI smoke still needed |
| Failure injection | Unit failure-injection coverage refreshed; live Phase 13 interruption proof still needed |
| Provider fallback | Not yet refreshed for Phase 13 |
| Full validation | Focused validation passed; full `make validate` still needs current run |
| Provider settings | Provider/model still partly environment-driven |
| Key hygiene | Exposed provider keys must be rotated before wider use |
| Repository ZIP import | Phase 1 archive core, Phase 2 ZIP import route, Phase 3 ZIP review route, and Phase 4 ZIP UI migration are implemented and locally validated; mission index guard, repo knowledge ingestion, and agent context wiring remain open |
| Protocol Bus lanes | All six lanes have live producers (PBLA-00..04); Beta fix committed (`07883d7`) but not yet re-confirmed live; only Sigma is consumed so far. Four-stage program tracked by `PROTOCOL_BUS_PROGRAM_ROADMAP.md` (PBLA done → EDCP next → Agent Runtime Split → Semantic Bus) |
| Pod-audit routing | Fixed and committed (`4445b6b`); baked into the rebuilt live stack; not yet re-confirmed via a fresh live mission |
| Beta lane (PBLA-03) | Fixed and committed (`07883d7`) — emission added to `_prepare_specialist_plan`, the actual generated_output set-site (the findings doc named the wrong function); baked into the rebuilt live stack; not yet re-confirmed live |
| Generated-language verification | Fixed and committed (`a63dfaf`) — new `_check_language_content_signature` catches Python-fallback substitution for c/cpp/r/go/rust/shell targets; verified offline against the real C/R battery artifacts; not yet re-confirmed against a fresh live mission |
| Compliance trigger | Fixed and committed (`b70d711`) — `AGENT-08-COMPLIANCE` now fires unconditionally at delivery like Security/VC/Tester, per explicit user decision |
| Stack credentials | Postgres credential mismatch (Finding 3): resolved — confirmed `db_ready: true` on the rebuilt stack (old volume was wiped, fresh initdb picked up current `.env`). `api-gateway` `INTERNAL_SERVICE_API_KEY` (Finding 4): very likely resolved (clean 404 instead of the old 503 auth-not-configured error; compose config confirms correct resolution) but not confirmed against a fresh live mission — see Next Actions #1 |
| Database state | `postgres-data`/`redis-data` volumes were wiped once by `stop_app.bat` (`docker compose down -v`) after the 2026-06-30 battery; the stack has since been rebuilt from scratch and is healthy again. A second, non-destructive container recreation happened mid-Phase-4 (via `start_app.bat`) — volumes confirmed intact, no data lost |
| Live verification of Phases 0-3 | Stack is up, healthy, and running the fixed code, but no fresh mission has been run through the chat UI yet to prove the fixes work live end-to-end — this is the single most important next action |
| Legal-hold audit artifacts | **CLOSED 2026-08-05.** `ensure_bucket()` now creates the bucket with Object Lock, absence is reported three ways (ERROR log, `orchestrator_optional_adapter_object_lock_enabled` gauge, `object_storage_object_lock_ready` on `/health` and `/readyz`), and `/internal/audit-reports` returns `object_storage_mirror`. The local bucket was migrated non-destructively to `mission-audit-artifacts-locked`; a `FAILED` report now stores with `Legal-Hold: ON`, `Mode: COMPLIANCE`. **Do not relax `put_audit_report`'s refusal** — a legal hold that silently degrades to an unprotected write is worse than a loud failure |
| Live test authentication | **CLOSED 2026-08-05.** Both live suites authenticate via the shared `tests/services/live_stack_auth.py`; no well-known placeholder credential; the extended suite skips loudly when the gateway is unreachable so a non-verifying run cannot read as green |
| **Pod-assignment and logicnodes missing on the v2 path** | **FIXED IN CODE 2026-08-05, not yet re-confirmed live.** Diagnosis corrected one premise: there are not two execution paths. `mission_flow_v2` is the only lifecycle driver (`lifecycle_interface.get_lifecycle_engine`); the pod worker is a *side consumer* of `missions.state` that happened to be the sole writer of both record types. **Pod assignment:** `_prepare_pod_assignment` now writes the record as it emits `MISSION_POD_MANAGER_ASSIGNED`, marked `assigned_by: "orchestrator"` and written `provisional=True`. `upsert_pod_assignment` enforces directional precedence in SQL — a worker claim supersedes a provisional row, a provisional write can never overwrite a claim — and the worker's `_has_assignment` ignores provisional rows so it still claims and runs its pipeline. **Root cause of *this* mission's 404:** the CEO's `pod_manager_agent_id` was constrained to "one of the four pod managers" but not to the one owning the mission's language, and the two pod-worker gates key off different fields (language vs. bound agent id) — a cross-pod choice makes a mission invisible to *every* pod, silently. `_prepare_pod_assignment` now prefers the registry when the language is known, records the override in `metadata.pod_manager_routing_correction`, and the language gate increments `pod_worker_binding_skips_total{reason="language-mismatch"}` instead of returning silently. **LogicNodes:** empty is correct for `BUILD_NEW` — both writers require source code to extract from; the analogue for generative missions is `logic_clusters` → `pod_group_standards` → `master_logic_stream`, which lives in mission metadata. The misleading part was the UI, now mission-type aware. `test_live_mission_chain_and_artifact_integrity` asserts the assignment record again, plus a shape/health check on logicnodes rather than a non-empty set. Evidence mission: `mission-008af057-8eaf-4935-ba2c-25398ea5e118` |
| **Gate-failure events made missions unopenable** | **FIXED AND VERIFIED LIVE 2026-08-05.** Found while inspecting the rebuilt UI. `MISSION_EQUIVALENCE_BLOCKED`, `MISSION_SECURITY_COMPLIANCE_BLOCKED` and `MISSION_DEPENDENCY_ABSORPTION_BLOCKED` are written to `mission_events` by `mission_flow_v2.lifecycle`, but none were in the `EventType` Literal in `models.py` — only the happy-path siblings had ever been added. `EventType` is the response model, so one unlisted value makes pydantic reject the entire payload: `/missions/{id}/events`, `/chain-trace` and `/operations/alerts` all 500 → **502 at the gateway**, and any mission that failed a gate could not be opened in Mission Control at all — precisely the mission an operator needs to read. Observed on `mission-2eb92c32-0a7b-456b-9c40-bdff2d98a805`, whose detail page hung on "Loading mission diagnostics". All three added; a regression guard in `tests/services/test_regression_contracts.py` scans every `insert_mission_event` / `transition_mission_state` site (including the `asyncio.to_thread(fn, ...)` form, which an earlier version of the guard missed) and fails if any persisted event type is undeclared. Verified live after rebuild: all three endpoints 200, mission detail loads |
| **Intake parked 100% of missions / runtime QC never ran** | **BOTH GATES OPENED 2026-08-12; invocation + honesty closed 2026-08-12→17.** Intake: `PM_AUTO_ACCEPT_DEFAULTS_ENABLED` (default **true**) takes the `user_intent="finalize_plan"` path. Runtime QC is reachable without the testdata agent. The false FAIL (CLI invoked with no args) was fixed by deriving `invocation_args` from `usage_example`. `started_only` / syntax-only are ADVISORY. Generated tests, when present, are the sandbox command. Compose default is `RQCA_ENFORCEMENT_ENABLED=true` (local `.env` may still override to `false`). |
| **Pod-language runtime verification** | **19 of 19 languages verified live 2026-08-11, with negative controls.** Was 1 (Python). Every language now runs a hello-world through the real sandbox AND rejects a realistic Python-fallback artifact — the substitution this gate exists to catch. `matlab` and `mathematica` run on licence-free subset interpreters (`gnuoctave/octave:9.2.0`, `mathicsorg/mathics:latest`) because the product must work with **no external requirements** and a per-clone vendor licence is not an option; reports carry `runtime_substitute` and `verified_scope` so a pass can never read as full vendor compatibility. Mathics additionally needs `failure_patterns` (`Syntax::`) because Wolfram self-evaluates undefined symbols and exits 0 on Python source. **Two false-PASS holes were found by the negative control and would not have been found by review:** PHP echoed a file with no `<?php` tag and exited 0 (Python renamed `.php` PASSED — now guarded), and TypeScript on `node` failed every genuinely typed artifact (now Deno, which type-checks). Re-run `scripts/rqca_language_audit.py` after touching `_LANGUAGE_RUNTIMES`. Still absent: `csharp` (`dotnet-script` uninstallable offline). **Open:** kotlin/scala/zig/ocaml use third-party images by mutable tag; pin by digest |

---

## Known Non-Issues

- `.pytest-tmp/` may remain as an untracked local temp directory from prior test
  runs. It is not part of the repository.
- OTel/Jaeger export warnings during tests are expected when Jaeger is not
  running locally and do not by themselves fail tests.
- Files under `docs/archive/` are historical and should not drive active work
  unless reconciled into this file.
