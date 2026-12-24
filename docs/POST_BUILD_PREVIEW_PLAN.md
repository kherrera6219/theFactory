# Post-Build Gap Analysis, Live Error Sweep & Opt-In Preview Plan

Document version: 2026.12.24
Last updated: 2026-12-24
Status: Implemented (Phases 1–3 complete)
Audience: Maintainers, operators, and AI coding agents

> Triggered by: *Sovereigns of the Arcane* (`mission-32a41f2d`, 66 generated files)

## 1. Why This Exists

Running the real built *Sovereigns of the Arcane* app in a browser after `tsc --noEmit` (`0` errors) and `vitest run` (`28/28` passing, 20 deterministic AI-vs-AI matches) revealed **four failure classes that the previous QC pipeline missed**:

1. **Silent file truncation across non-brace files:** `index.html` ended mid-line with `...[truncated]` at line 48, breaking both JSDOM's CSS parser and `vite build`. `detect_truncated_source()` previously only validated delimiter balance on brace languages and JSON.
2. **Cross-slice contract drift:** Parallel build waves produced incompatible seams (`updateGameStateFogOfWar` returning `FogOfWarState` while 8 call sites expected `GameState`; `campaignStages.ts` and `menuController.ts` referencing map IDs absent from `maps.ts`; `main.ts` dynamically guessing UI constructors instead of wiring `MenuController`/`HudController` directly).
3. **Live UI/runtime errors invisible to unit tests:** Booting the real bundle immediately threw `TypeError: Cannot read properties of null (reading 'gameState')`, and clicking any menu button threw `TypeError: Cannot read properties of undefined (reading 'onPlayCue')` — leaving every menu control dead even though the title screen looked clean visually.
4. **Repair delta-merge loss:** When `rqca_repair` returned a partial 6-file patch (or a headerless single-file reply), re-QC could lose baseline files instead of merging safely onto the full workspace and rejecting truncated replacements.

## 2. Four-Stage Post-Build Architecture

No new agent IDs are required. All stages map cleanly onto existing roles in the 70-agent registry:

### Stage A — Deterministic Completeness & Cross-Slice Gap Analysis
**Agents:** `AGENT-59-INTEGRATION`, `AGENT-60-VALIDATOR`, `AGENT-50-REVIEWER`
**Module:** `services/orchestrator/orchestrator/gap_analysis.py`

Runs after the final build wave (and again after repair):
- **Truncation & completeness scan (`file_tree.scan_bundle_truncation`):** Flags `...[truncated]` / `[truncated at N]` markers across all file types, unclosed `<style>`/`<script>` or missing `</html>`/`</body>` in HTML, unbalanced braces / unclosed block comments in CSS, and existing brace/JSON checks.
- **Cross-slice wiring audit (`cross_file_check.check_browser_bundle`):** Detects missing local `<script src>`, missing local `<link rel="stylesheet" href>`, unresolved relative imports, missing named/default exports, missing class methods, case-mismatched calls, missing DOM element IDs, and truncated files.
- **Entry-point / speculative-wiring risk check:** Flags HTML pages with zero local script links and entrypoints using `import.meta.glob` dynamic discovery alongside concrete UI controller modules.
- **Requirement-to-evidence matrix (`expanded_roles.run_independent_requirement_validation`):** Maps every SOW / Feature Contract acceptance criterion to real code + test files and flags `unverified_mandatory` items.
- Outputs a structured `gap_analysis_report.v1` artifact (`verdict`, `blocking_gaps`, `warnings`, `repair_target_files`, `counts`, `requirement_validation`, `summary`).

### Stage B — Dedicated Live Error & Debugging Sweep
**Agents:** `AGENT-41-RQCA`, `AGENT-10-TESTER`, `AGENT-42-DESIGNER`
**Modules:** `deploy/sandbox-images/browser/visual-qc`, `services/orchestrator/orchestrator/visual_qc.py`

- **Web / UI apps (`thefactory/sandbox-browser:1`, offline `--network=none`):**
  - Headless Chromium boots the real built app.
  - Captures `pageErrors`, `consoleErrors`, `failedRequests`, `canvasNonBlank`, layout overflow/clipping, low-contrast controls, and Web Audio telemetry.
  - Sweeps up to **6 visible enabled buttons/navigation controls** (`interactionSweep`), recording `{ label, domChanged, newPageErrors, newConsoleErrors }` per control.
  - Flags `deadClicks` when a control throws uncaught errors or when interactive controls produce zero DOM/text change while a menu/modal remains stuck.
  - Emits `errorSweepVerdict` (`PASS` / `FAIL`) alongside existing `VISUAL_QC_RESULT` fields.
- **Non-UI apps (Phase 2):**
  - Starts the API server or runs CLI entrypoints in the language sandbox image, capturing exit codes, tracebacks, and contract outputs.

### Stage C — Full-Workspace Surgical Repair Loop
**Modules:** `services/orchestrator/orchestrator/rqca_repair.py`, `services/orchestrator/orchestrator/mission_flow_v2/phases_runtime.py`

- `merge_repaired_files()` preserves the full baseline tree when given partial patches, accepts `original_files` and `fallback_target_path` for single-file headerless replies, refuses to wipe multi-file trees on ambiguous headerless output, and refuses to overwrite any file with truncated content.
- Both the **Gap Report** and **Runtime Defect Packet** (`error_sweep_report`) feed into bounded multi-file repair before re-verification.

### Stage D — Opt-In Post-Build User Preview in Mission Control (Phase 3)
- Reuses the **same** hardened sandbox preview runner behind an authenticated loopback-only proxy with an ephemeral port, per-session token, and strict idle TTL teardown.
- Offered as an explicit opt-in action on the Mission Output screen (**Preview / Run App**) right alongside **Open Output Folder in IDE** — never auto-launched during build waves like Replit/Bolt.

## 3. Security Invariants (Non-Negotiable)

- All generated-code execution goes through `orchestrator/sandbox_exec.py` (`sandbox-runner` in Compose). Never add a second `docker run` path.
- Never relax any flag in `SANDBOX_SECURITY_FLAGS`.
- Agent QC runs with `--network=none --read-only --user=65534:65534 --memory=512m`.
- Opt-in user preview binds loopback only (`127.0.0.1`), enforces per-session token auth, and tears down cleanly on close or TTL expiry.

## 4. Phased Delivery Roadmap

### Phase 1 — Catch Every Failure Class Early *(this PR/slice)*
1. Universal truncation guard (`file_tree.py`: truncation markers, HTML/CSS checks, `scan_bundle_truncation`).
2. Full-workspace `merge_repaired_files` hardening (`rqca_repair.py` + all 3 call sites in `phases_runtime.py`).
3. Cross-slice Gap Analysis module (`gap_analysis.py`) + `cross_file_check.py` truncation & missing stylesheet checks.
4. Multi-control Chromium live error & debugging sweep (`deploy/sandbox-images/browser/visual-qc` + `visual_qc.py` + `phases_runtime.py` wiring into `metadata["gap_analysis_report"]` / `metadata["error_sweep_report"]`).
5. Unit test suite `services/orchestrator/tests/test_post_build_gap_and_sweep.py`.

### Phase 2 — Rebuild Browser Sandbox & Non-UI Entrypoint Sweep
1. Rebuild and digest-pin `thefactory/sandbox-browser:1` with the upgraded `visual-qc` multi-control sweep.
2. Add Non-UI entrypoint boot/smoke sweep for APIs, CLIs, and libraries (Python, Go, Rust, Node).
3. Feed `gap_analysis_report` and `error_sweep_report` into an automatic bounded debugging repair turn before marking a mission `COMPLETE` or `BLOCKED`.
4. Surface Gap Analysis & Error Sweep scorecards in Mission Control's `RequirementReceiptsPane.tsx`.

### Phase 3 — Opt-In Post-Build User Preview in Mission Control
1. Add preview session manager on `sandbox-runner` (start / status / stop / idle TTL reaper, loopback-only ephemeral port + per-session token).
2. Add authenticated preview proxy route in Mission Control (`apps/mission-control/app/api/missions/[id]/preview/...`).
3. Add **Preview / Run App** vs **Open in IDE** choice in `OutputHeader` / Mission Output screen with live iframe preview, console error drawer, and explicit Stop button.
