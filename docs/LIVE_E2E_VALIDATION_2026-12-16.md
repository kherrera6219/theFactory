# Live E2E Validation Report — 2026-12-16

Document version: 2026.12.16
Last updated: 2026-12-16
Status: Verified Evidence
Audience: Maintainers, operators, and QA engineers

> Scope: End-to-end live validation against the rebuilt `thefactory-app` Docker Compose stack (`http://localhost:3100`) and installed Mission Control runtime after commit `143a85e6` (`main`), executed with live Gemini 4 calls after quota cap increase.

---

## Summary Table

| Test | Flow Tested | Mission ID | Slices / Files | Final State | Gates Observed | Browser UI & Errors |
|---|---|---|---|---|---|---|
| **Test 1** | Greenfield PM Chat -> SOW -> Repair -> Output & `Accept Code` | `mission-db260ac0-31b3-42db-a1f6-ee9c36b7a8dd` | 2 slices / 3 files (`csv_stats.py`, `test_csv_stats.py`, `MIGRATION_NOTES.md`) | `COMPLETE` (`MISSION_DELIVERED`) | `QC: PASS` (repair attempts: `1`), `Baseline: N/A`, `Behaviour: failed` (`10/12` pre-repair advisory) | `✓ Accepted` persisted across reload; **0** console / page / 4xx-5xx errors |
| **Test 2** | Brownfield `/repo` ZIP -> Preflight Readiness -> `FEATURE_ADD` | `mission-90e26fee-7ff8-4855-ad54-ac2ec603d7b4` | 1 slice / 3 files (`calc.py`, `test_calc.py`, `pyproject.toml`) | `VERIFIED` (`MISSION_COMPLETION_BLOCKED` at `runtime_qc`) | `QC: FAIL` (`23 passed, 1 failed`), `Baseline: PRESERVED` (`10/10` in `0.03s`), `Behaviour: Verified` | Preflight Readiness (`python Tier 1`), `Diff vs Source`, `Git Patch`, disabled `Accept Code` guard verified; **0** console / page / 4xx-5xx errors |
| **Test 3** | Blocked Preservation Recovery (`Needs Attention` -> `Resolve in PM Chat`) | `mission-46132fb2-14a6-4480-b7ef-b257b7a5ec0b` | 5 files (`app.py`, `test_app.py`, `MIGRATION_NOTES.md`, `LICENSE`, `benchmark.yaml`) | `COMPLETE` (`MISSION_DELIVERED`) | `QC: PASS`, `Baseline: PRESERVED` (`test_app.py` 10 prior regressions fixed, `repair_attempts: 2`), `Behaviour: skipped` | Cleared from `/` `Needs Attention`; **0** console / page / 4xx-5xx errors |

---

## Detailed Execution Evidence

### 1. Test 1 — Live Greenfield PM Chat -> Approved SOW -> Recovery -> Output & `Accept Code`
- **Mission:** `mission-db260ac0-31b3-42db-a1f6-ee9c36b7a8dd` — *CSV Statistics CLI Tool (`csv_stats.py`)* (`BUILD_NEW`, `python` Tier 1).
- **PM Chat & SOW Intake:**
  - Launched from Home (`New App in PM Chat`) -> `/chat`. PM Agent produced a 2-slice SOW (`slice-1`: `csv_stats.py`, `slice-2`: `test_csv_stats.py`) with 7 functional requirements and 7 acceptance criteria without requiring extra clarification turns.
  - Clicked `Accept SOW and start` -> redirected cleanly to `/missions/detail?id=mission-db260ac0-31b3-42db-a1f6-ee9c36b7a8dd`.
- **Execution, Quota Block & Recovery:**
  - Both slices committed cleanly (`2/2`), behavioural equivalence executed (`10/12` vectors passed, `review_required`), and initial `docker_live` Runtime QC failed 2 assertions in `test_csv_stats.py` (invalid UTF-8 stdin handling).
  - Autonomous QC repair initially hit an external Google Cloud Gemini project spend cap (`HTTP 429 RESOURCE_EXHAUSTED`); `theFactory` tripped its `gemini` circuit breaker safely, quarantined blocked files under `.blocked/`, and surfaced `PM QC Blocker Resolution`.
  - After the user raised the Gemini project cap and `orchestrator` restarted cleanly (`gemini_ready: true`), clicking **Resolve in PM Chat** from `/` **Needs Attention** and choosing **Proceed with Recommended Option** (`POST .../resolve-qc-block` -> HTTP `200`) resumed autonomous repair (`repair_attempts: 1`, `runtime_qc_verdict: PASS`) and transitioned the mission to `COMPLETE` (`MISSION_DELIVERED`).
- **Output Page Verification (`/missions/output?id=mission-db260ac0-31b3-42db-a1f6-ee9c36b7a8dd`):**
  - Rendered all 3 files (`MIGRATION_NOTES.md`, `csv_stats.py`, `test_csv_stats.py`), `CodeViewerPane`, `ArtifactMetaPane` (`21.4 KB — 628 lines`, SHA-256 `6bc9bcad...`), and export controls (`Download ZIP`, `Download`, `Download .patch`, `Download SBOM`, `Copy`).
  - Clicked **`Accept Code`**, confirmed immediate transition to **`✓ Accepted`**, reloaded the page (HTTP `200`), and confirmed **`✓ Accepted`** persisted.
  - **Errors observed:** `0` JS console errors, `0` uncaught page errors, `0` HTTP 4xx/5xx responses.

---

### 2. Test 2 — Live Brownfield `/repo` ZIP -> Preflight Readiness -> `FEATURE_ADD` -> `Baseline: Preserved`
- **Mission:** `mission-90e26fee-7ff8-4855-ad54-ac2ec603d7b4` (fixture `brownfield-calc.zip`: `pyproject.toml`, `calc.py`, `test_calc.py`).
- **`/repo` Import & Preflight Checks:**
  - Verified `ZIP Archive` tab (`aria-selected="true"`), uploaded `brownfield-calc.zip`, initialized Git baseline workspace `ws-b2fb3dbef0f4`, and selected all 3 files.
  - Confirmed `data-testid="repo-preflight-readiness"` rendered:
    - `Preflight Readiness Check: python (Tier 1)`
    - `Included: 3 · Excluded: 0 · Manifests: pyproject.toml · Tests: 1 · Size: 768 B`
    - `Toolchain: ast + regex · tests: vendored (thefactory/sandbox-test-python:1) · deps: pypi`
  - Applied review gate (`repo-approval-1233b3c6eb0f7f0b2af597de`) and handed off cleanly via `Draft SOW with PM` (`/chat?fromRepo=1`) -> `Accept SOW and start`.
- **Execution & Gates:**
  - `preservation_report`: **`PRESERVED`** (`python -m pytest -q test_calc.py`: `10 passed in 0.03s`).
  - `equivalence_report`: **`passed`** (`behavioural`: **`passed`**).
  - First `runtime_qc` execution timed out at `30s` (`TIMEOUT`) inside `docker_live` (`sbx-89f209ed4f72`); PM Agent accurately diagnosed that baseline `10/10` tests passed and surfaced a Docker retry decision.
  - Retrying via **PM QC Blocker Resolution** ran `docker_live` pytest cleanly (`23 passed, 1 failed in 0.04s`, `repair_attempts: 3`) and rightly blocked completion at `MISSION_COMPLETION_BLOCKED` (`QC: FAIL`) because an agent-written helper test (`test_existing_test_suite_passes_and_covers_percentage`) called top-level `@pytest.mark.parametrize` test functions directly without arguments (`TypeError`).
- **Output Page Verification (`/missions/output?id=mission-90e26fee-7ff8-4855-ad54-ac2ec603d7b4`):**
  - **Requirement Receipts:** `QC: FAIL`, `Baseline: Preserved`, `Behaviour: Verified`, 10 requirements marked `Blocked`, and `Resolve Blocker in PM Chat` link active.
  - **Diff & Patch Views:** On `calc.py`, toggled cleanly between `Diff vs Source` (highlighting added `percentage()`), `Git Patch` (unified `diff --git`), and `Code`.
  - **Blocked Delivery Guard:** Badge showed `Blocked: Runtime Qc` and **`Accept Code`** remained properly disabled (`isDisabled() === true`).
  - **Errors observed:** `0` JS console errors, `0` uncaught page errors, `0` HTTP 4xx/5xx responses.

---

### 3. Test 3 — Blocked Preservation Recovery (`Needs Attention` -> `Resolve in PM Chat`)
- **Mission:** `mission-46132fb2-14a6-4480-b7ef-b257b7a5ec0b` — *Legacy Flask Orders Service: Status Filtering, Pagination & Status Updates*.
- **Initial Parked State:** Listed in `/` **Needs Attention** (`Preservation`: 10 regressed tests in `test_app.py`).
- **PM Chat Resolution & Recovery:**
  - Clicked **`Resolve in PM Chat`** -> `/chat?resolveBlockedMissionId=mission-46132fb2-14a6-4480-b7ef-b257b7a5ec0b`.
  - **PM QC Blocker Resolution** card surfaced the exact 10 regressed `test_app.py` tests and offered 3 options with `Repair the generated patch so all existing baseline tests pass (Recommended)` selected.
  - Clicked **`Proceed with Recommended Option`** (`POST .../resolve-qc-block` -> HTTP `200`) -> redirected cleanly to `/missions/detail?id=mission-46132fb2-14a6-4480-b7ef-b257b7a5ec0b&stay=1` with `MISSION_QC_DECISION_APPLIED`.
- **Outcome & Verification:**
  - Targeted repair resolved all baseline regressions (`repair_attempts: 2`, `runtime_qc_report.verdict: PASS`, `preservation_report.verdict: PRESERVED`, `equivalence_report.status: passed`) and delivered cleanly (`COMPLETE` / `MISSION_DELIVERED`).
  - Reloaded `http://localhost:3100/` and confirmed `mission-46132fb2` is cleared from **Needs Attention** (`Complete: 67`, `Needs Attention: 26 (1 blocked · 25 failed)`).
  - Checked `/missions/output?id=mission-46132fb2-14a6-4480-b7ef-b257b7a5ec0b`: rendered 5 files (`LICENSE`, `MIGRATION_NOTES.md`, `app.py`, `benchmark.yaml`, `test_app.py`), `QC: Passed`, `Baseline: Preserved`, and `ArtifactMetaPane` (`28.8 KB — 890 lines`, SHA-256 `d6af0287...`).
  - **Errors observed:** `0` JS console errors, `0` uncaught page errors, `0` HTTP 4xx/5xx responses.

---

## Follow-Up Findings Observed During Live E2E Tests

1. **Pre-repair `equivalence_report.behavioural` stays stale after QC repair passes (Test 1):**
   - On `mission-db260ac0-31b3-42db-a1f6-ee9c36b7a8dd`, autonomous QC repair fixed the defect and passed `QC: PASS`, reaching `COMPLETE`. However, `metadata.equivalence_report.behavioural` (`failed`, `10/12` from the initial pre-repair run) was not re-run or cleared after repair, causing [requirement-receipts.ts](../apps/mission-control/app/lib/requirement-receipts.ts) to display `Behaviour: Failed` and mark requirement rows `Failed` on a completed build.
2. **Self-reflection test anti-pattern in generated Python unit tests (Test 2):**
   - In `mission-90e26fee-7ff8-4855-ad54-ac2ec603d7b4`, the specialist generated an extra test `test_existing_test_suite_passes_and_covers_percentage` that imported `test_calc.py` and invoked every `test_*` function with zero arguments, failing on `@pytest.mark.parametrize` test functions (`TypeError`).
3. **Stale `criteria_unmet` in `delivery_summary` after repair (Test 3):**
   - On `mission-46132fb2-14a6-4480-b7ef-b257b7a5ec0b`, 13 receipts rendered `Verified · Runtime QC Passed`, while 2 items rendered `Failed · Marked unmet in delivery summary.` after successful post-repair delivery.
