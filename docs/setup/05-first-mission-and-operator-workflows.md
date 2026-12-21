# Step 05 — First Mission and Operator Workflows

Document version: 2026.12.20
Last updated: 2026-12-20
Status: Canonical  
Audience: Operators, QA reviewers, and product teams

With the stack healthy at `http://localhost:3100`, this step guides you through configuring Mission Control, launching your first greenfield build, running brownfield repository modernization/porting, and understanding autonomous QC repair vs. PM Chat escalation.

For an illustrated example with expected outputs and a ZIP port, follow the [operator walkthrough](../engineering-drafts/OPERATE.md). PM planning can incur API charges before you start a build.

---

## 1. Open Mission Control & Verify Vault / Model Routing

1. Open **`http://localhost:3100`** in your browser.
2. If prompted, unlock the console using the operator credential for this deployment. The base Compose file supplies a true fallback for `OPERATOR_SESSION_BYPASS`. Confirm the [effective access policy](../engineering-drafts/SECURITY_ARCHITECTURE.md#entry-points-and-authority) before shared use.
3. Navigate to **`Settings`** (`http://localhost:3100/settings`):
   - **Section 1 (Runtime):** Confirms `Agent topology`, `Knowledge embeddings`, and gateway connectivity.
   - **Section 2 (API Key Vault Slots):** Displays all **72** vault slots (**70** agents + `KNOWLEDGE-EMBEDDING-API-KEY` + `GITHUB-TOKEN`) with each agent's live resolved Gemini 4 model (`gemini-4-carbon`, `gemini-4-neon`, `gemini-4-helium`, or `gemini-4-hydrogen`). You can optionally store per-agent or bulk API keys in the encrypted vault and click **Test** to run a live provider preflight check (`x-goog-api-key` / `x-api-key`).
   - **Section 3 (Primary LLM Provider):** Choose between:
     - **`Gemini 4 Tiered (Carbon / Neon / Helium / Hydrogen)`** *(Recommended default — `13 / 38 / 7 / 12`)*
     - Opt-in presets (**`OpenAI Tiered`**, **`Claude Tiered`**) or any of the 12 individual model pins.

> Verify the configured [vault backend and mission credential lifetime](../engineering-drafts/SECURITY_ARCHITECTURE.md#two-credential-lifetimes). A volatile vault does not preserve saved keys across restarts. Keep keys out of chat, project files and diagnostic reports.

---

## 2. Run Your First Greenfield Build (PM Studio → Delivery)

1. Go to **`Chat`** (`http://localhost:3100/chat`).
2. Enter a clear product prompt (you can also attach PNG/JPEG diagrams or PDF specifications — Base64 Data URIs pass directly to multimodal LLMs). Example:
   > *"Build a TypeScript CLI expense tracker with CSV export, category summaries, and full Vitest unit tests."*
3. Review any **PM Clarifying Questions** — including the **Build Maturity Tier** choice (**Working Prototype / MVP**, **Full Working v1**, or **Enterprise-Grade**) — select option pills or accept recommended defaults, and inspect the drafted **Statement of Work (SOW)**:
   - Scope summary, deliverables, functional/non-functional requirements, acceptance criteria, target language + maturity tier badge (`Tier 1`, `Tier 2`, or `Tier 3`), and **Cost Estimate + 4× Spend Cap**.
   - Optionally click **Edit Feature Contract** to adjust requirements before approval.
4. Click **Accept SOW & Start Mission** to trigger the 11-phase Mission Flow v2 pipeline:
   - **Pre-build & Design:** `AGENT-09-HW` selects a portable runtime target profile (`browser_60fps`, `container_standard`, `systems_native`, `mobile_constrained`, or explicit `HW_TARGET_PROFILE=aw1`), `AGENT-06-IS` compiles the domain industry standards dossier (reading/writing the dual-mirrored Qdrant+Milvus Knowledge Lake), `AGENT-05-SECURITY` designs the pre-build crypto/security spec, and `AGENT-42-DESIGNER` / `AGENT-43-AUDIO` generate UX/visual/audio briefs for UI/game builds.
   - **Build & Repair:** Specialists execute in bounded parallel DAG waves (automatically throttled by `AGENT-03-BROKER` Protocol `rho` directives on HTTP `429` bursts), followed by runtime QC, security audit/1-pass repair, and Chromium visual/audio QC (mirroring screenshots to SeaweedFS).
   - **Delivery & Gates:** `AGENT-04-ACCOUNTANT` records cost-efficiency reports & `>=75%` budget warnings; `AGENT-08-COMPLIANCE` scans manifest licenses (`enterprise_grade` blocks copyleft/missing licenses); `AGENT-40-TESTDATA` attaches boundary/adversarial vectors; `AGENT-39-DEPABS` checks dependency pinning/manifest hygiene; `AGENT-11-DEPLOY` scaffolds `Dockerfile`/`.dockerignore`/`.env.example` (never overwriting specialist files); `AGENT-07-VC` emits `CHANGELOG.md` and stray-file checks; and `AGENT-06-IS` ships the tier-matched docs pack. All Support Ring actions write to the digest-chained PostgreSQL `agent_action_events` ledger.
5. Watch live phase progression on **`Missions`** → **`Mission Detail`**:
   - Phase stepper (`INTAKE` → `RUNNING` → `GATING` → `VERIFIED` → `COMPLETE`)
   - Live `MissionProgressPanel` showing current slice progress (`1 of N`..`N of N`), active parallel sub-agent waves (`Wave X/Y · N parallel sub-agents coding`), elapsed timer, and event timeline
   - Token & cost ledger breakdown by agent in `CostPanel`
6. Once the mission reaches **`COMPLETE`**, click **`Output`** (`/missions/output`) to inspect the **Visual, UX Journey & Audio QC** and **Standards, Security & Documentation** scorecards (plus tiered Markdown docs bundled in the output), copy code, or download:
   - **`Download ZIP`** (SHA-256 verified bundle),
   - **`Download .patch`** (git unified diff),
   - **`Download SBOM`** (`ECDSA-P256-SHA256`-signed CycloneDX `1.5` BOM).
   - Exported files are also written to `output/<mission_id>/` (or `%APPDATA%\theFactory Mission Control\output\<mission_id>\` in the desktop app).

---

## 3. Run a Brownfield Import / Modernization / Port Mission (`/repo`)

1. Open **`Repo Import`** (`http://localhost:3100/repo`).
2. Open **ZIP Archive**, choose a sanitized repository copy and select **Import ZIP**. Inspect the file list and identify any missing manifests, tests or entry points.
3. Choose **Analyze**, **Update**, **Add Feature**, **Port** or **Refactor**. For a port select the target language. Choose **Generate Repository Review**, inspect the scope and select **Apply Review Gate**. Then choose **Draft SOW with PM**. Review the contract before starting a paid mission.
4. Brownfield missions enforce **Baseline Preservation Gates**: delivered changes must pass (`PRESERVED`) without regressing existing tests (`REGRESSED` blocks delivery cleanly).

---

## 4. How QC Blocker Research & PM Chat Escalation Work

When a mission reaches `VERIFIED` and hits a compile/cross-file/Vitest/smoke/preservation block:

1. **Technical/Code Defects (`needs_user_input == false`):**
   - `AGENT-41-RQCA` runs autonomous root-cause diagnosis (`research_qc_blocker`) using cross-slice `.ts`/`.tsx`/`.js` export/method symbol indexing (`cross_file_check.py`), vendored sandbox `tsc --noEmit` / `pytest` / compiler checks (`rqca_agent.py`), and bidirectional import graphs (`rqca_repair.py`).
   - Assigned specialists (`AGENT-14`..`AGENT-38`) and `AGENT-10-TESTER` (when `triage.fault in {"test", "both"}`) repair both implementation and broken test assertions across up to 4 autonomous turns, re-exporting verified artifacts and advancing straight to **`COMPLETE`**.
2. **Genuine Operator Decisions (`needs_user_input == true` or Preservation/Scope Conflicts):**
   - `AGENT-01-PM` prepares structured SOW-style decision options (`qc_blocker_resolution`).
   - Live-monitored Mission Detail pages automatically route back to **`/chat?resolveBlockedMissionId=<id>`** (and show a **QC Blocker Resolution** banner with **Resolve in PM Chat (Choose Options)** or **Auto-Research & Fix Now**).
   - Pick an option pill (or enter custom instructions) and submit to resume via `POST /v1/missions/{id}/resolve-qc-block`.
3. **4× Spend Cap Pauses:**
   - Review the cost and remaining checks in Mission Detail. **Keep paused** avoids authorizing additional calls. **Continue mission** can incur more charges. See [how the cap is estimated](../engineering-drafts/OPERATE.md#review-cost-before-approval).

---

**Next step:** [Step 06 — Building, Installing & Upgrading the Windows Desktop Application](06-windows-desktop-build-and-install.md) *(or skip to [Step 07](07-verification-gates-and-troubleshooting.md) on Linux/macOS)*
