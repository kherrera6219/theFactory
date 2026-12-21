# Step 05 — First Mission and Operator Workflows

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Canonical  
Audience: Operators, QA reviewers, and product teams

[Document ID TF-02-007](../MASTER_INDEX.md#section-02)

With the stack healthy at `http://localhost:3100`, this step guides you through configuring Mission Control, launching your first greenfield build, running brownfield repository modernization/porting, and understanding autonomous QC repair vs. PM Chat escalation.

For an illustrated example with expected outputs and a ZIP port, follow the [operator walkthrough](../engineering-drafts/OPERATE.md). PM planning can incur API charges before you start a build.

---

## 1. Open Mission Control & Verify Vault / Model Routing

1. Open **`http://localhost:3100`** in your browser.
2. If prompted, unlock the console using the operator credential for this deployment. The base Compose file supplies a true fallback for `OPERATOR_SESSION_BYPASS`. Confirm the [effective access policy](../engineering-drafts/SECURITY_ARCHITECTURE.md#entry-points-and-authority) before shared use.
3. Navigate to **`Settings`** (`http://localhost:3100/settings`):
   - **Section 1 (Runtime):** Confirms `Agent topology`, `Knowledge embeddings`, and gateway connectivity.
   - **API Key Vault Slots** shows agent routes and integration credentials. Select the intended provider and model before saving. **Test** can contact a provider and may incur charges. Only **Provider accepted** means the provider returned success. **Format only (unverified)** indicates local validation. **Verification unavailable** can mean a network failure, rate limit or service outage. Check the reason before replacing a saved key.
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
   - Review which stages ran for this mission in the [mission flow reference](../MISSION_FLOW_V2.md). Planning, design, test, security and deployment tasks depend on the build tier, project type and enabled services.
   - One specialist owns the target language. Independent slices may run concurrently within resource and budget limits. Check actual worker and model records before attributing cost.
5. Watch live phase progression on **`Missions`** → **`Mission Detail`**:
   - Phase stepper and any blocking decision
   - Live `MissionProgressPanel` showing current slice progress (`1 of N`..`N of N`), active parallel sub-agent waves (`Wave X/Y · N parallel sub-agents coding`), elapsed timer, and event timeline
   - Token & cost ledger breakdown by agent in `CostPanel`
6. Once the mission reaches **`COMPLETE`**, click **`Output`** (`/missions/output`) to inspect the **Visual, UX Journey & Audio QC** and **Standards, Security & Documentation** scorecards (plus tiered Markdown docs bundled in the output), copy code, or download:
   - **`Download ZIP`** (compare the bundle digest with the recorded SHA-256 when available),
   - **`Download .patch`** (git unified diff),
   - **`Download SBOM`** where available. Check signature and digest evidence for this specific artifact before treating it as verified.
   - Exported files are also written to `output/<mission_id>/` (or `%APPDATA%\theFactory Mission Control\output\<mission_id>\` in the desktop app).

---

## 3. Run a Brownfield Import / Modernization / Port Mission (`/repo`)

1. Open **`Repo Import`** (`http://localhost:3100/repo`).
2. Open **ZIP Archive**, choose a sanitized repository copy and select **Import ZIP**. Inspect the file list and identify any missing manifests, tests or entry points.
3. Choose **Analyze**, **Update**, **Add Feature**, **Port** or **Refactor**. For a port select the target language. Choose **Generate Repository Review**, inspect the scope and select **Apply Review Gate**. Then choose **Draft SOW with PM**. Review the contract before starting a paid mission.
4. Review baseline coverage and the preservation verdict. A regression can block delivery. Missing tests, skipped checks and unavailable toolchains provide no proof of preservation. For ports, inspect the paired execution results separately.

---

## 4. How QC Blocker Research & PM Chat Escalation Work

When a mission reaches `VERIFIED` and hits a compile/cross-file/Vitest/smoke/preservation block:

1. **Technical/Code Defects (`needs_user_input == false`):**
   - `AGENT-41-RQCA` runs autonomous root-cause diagnosis (`research_qc_blocker`) using cross-slice `.ts`/`.tsx`/`.js` export/method symbol indexing (`cross_file_check.py`), vendored sandbox `tsc --noEmit` / `pytest` / compiler checks (`rqca_agent.py`), and bidirectional import graphs (`rqca_repair.py`).
   - Assigned specialists (`AGENT-14`..`AGENT-38`) and `AGENT-10-TESTER` (when `triage.fault in {"test", "both"}`) repair both implementation and broken test assertions across up to 4 autonomous turns, then repeat applicable checks. The mission can stay blocked if verification still fails or it needs a decision.
2. **Genuine Operator Decisions (`needs_user_input == true` or Preservation/Scope Conflicts):**
   - `AGENT-01-PM` prepares structured SOW-style decision options (`qc_blocker_resolution`).
   - Live-monitored Mission Detail pages automatically route back to **`/chat?resolveBlockedMissionId=<id>`** (and show a **QC Blocker Resolution** banner with **Resolve in PM Chat (Choose Options)** or **Auto-Research & Fix Now**).
   - Pick an option pill (or enter custom instructions) and submit to resume via `POST /v1/missions/{id}/resolve-qc-block`.
3. **4× Spend Cap Pauses:**
   - Review the cost and remaining checks in Mission Detail. **Keep paused** avoids authorizing additional calls. **Continue mission** can incur more charges. See [how the cap is estimated](../engineering-drafts/OPERATE.md#review-cost-before-approval).

---

**Next step:** [Step 06 — Building, Installing & Upgrading the Windows Desktop Application](06-windows-desktop-build-and-install.md) *(or skip to [Step 07](07-verification-gates-and-troubleshooting.md) on Linux/macOS)*
