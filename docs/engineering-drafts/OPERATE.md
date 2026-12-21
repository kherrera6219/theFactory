# Run a first mission and modify an existing project

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Draft
Audience: Operators and technical evaluators

[Document ID TF-03-004](../MASTER_INDEX.md#section-03)

[Reader guide](README.md) · [Work plan](../ENTERPRISE_DOCUMENTATION_PLAN.md) | Applies to 2.5.0 at `4af89844`

## Before you start

Use a disposable project. Confirm the intended provider in **Settings → Primary LLM Provider** and review **API Key Vault Slots** for overrides. Check the estimate and authorized spend before approving work. Asking the PM to prepare a contract may itself use a paid model. If the permitted spend or outbound data policy is unclear, stop before submitting.

## Review cost before approval

The [SOW estimator](../../services/orchestrator/orchestrator/sow_estimator.py) calculates a cap of four times the likely quote when pricing is known. A likely quote of $0.50 would yield an estimated $2.00 cap. When pricing is unknown the estimate can be absent. A blank amount does not mean that work is free.

Use the displayed quote and your own spending authorization together. If the proposed cap exceeds your limit, narrow the scope and request a revised estimate before starting. A paused mission offers **Keep paused** or **Continue mission**. Continuing can authorize additional calls on the existing build. The confirmation is not a field for entering a new dollar limit.

## First mission

Open **Chat** and select **New Chat**. Enter this request in **Message & Files** and choose **Send**.

> Build a small Python command-line tool that converts whole minutes into hours and minutes. Print 125 as 2h 5m and 0 as 0h 0m. Reject negative numbers with a nonzero exit status. Use only the standard library. Include automated tests and a README with the command to run them. Choose the prototype tier.

![PM Chat with conversation, message entry and feature contract panes](../screenshots/02-chat.png)

1. Answer the PM's questions. Check the statement of work for all three examples, the language, test requirement and absence of unnecessary services. Ask for a correction before accepting an incomplete scope.
2. Select **Accept SOW & Start Mission** (also shown as **Accept SOW and start** in the compact view). Record the mission ID and agreed cost limit.
3. In **Missions**, open the matching detail view. Track the current stage, last update, calls and spend. A quiet panel alone does not justify starting another mission.
4. When delivery completes, inspect **Output**. Check file contents and requirement receipts. Select **Download ZIP** and save it under the mission ID. Keep the original ZIP unchanged.
5. In an isolated evaluation environment, inspect the README and tests before executing anything. Record the results below, including the exit status. If you cannot run the result, mark it untested.

| Input | Expected behavior | Failure to watch for |
|---|---|---|
| 125 | `2h 5m` | Decimal hours or rounded minutes |
| 0 | `0h 0m` | Blank output |
| -1 | Nonzero exit status | Success with an invalid duration |
| 60 | `1h 0m` | Boundary case missing from the prompt |

![Example output from a different mission with file tree, requirement receipts and Download ZIP](../screenshots/17-mission-output.png)

The screenshot illustrates the controls. It is not evidence that the example above passed.

## Change or port a repository

1. Preserve the original and its expected outputs. Make a ZIP of a working copy with credentials, local environment files, private datasets and generated dependencies removed. Use only source approved for the configured providers.
2. Open **Repo Import → ZIP Archive**, select the file, check the subdirectory and **Max files**, then choose **Import ZIP**. The form in `apps/mission-control/app/(shell)/repo/page.tsx` starts at 300 files and permits 50–800. A successful upload does not establish full coverage.
3. In **Select Files and Overlay Actions**, compare the included list with your inventory. Look for entry points, dependency manifests, tests and data files. Resolve exclusions before continuing. For oversized projects choose a coherent subsystem and document omitted dependencies.
4. Choose **Analyze** for discovery, **Update** for a change or **Port** to select a target language. For the example, request a JavaScript port that preserves the same CLI behavior and exit codes. Keep expected results outside the generated project for independent checking.
5. Select **Generate Repository Review**. Inspect the source selection, action and target. Choose **Apply Review Gate** only when correct. A changed review requires renewed approval.
6. Choose **Draft SOW with PM** and review the resulting contract separately. Require preservation tests and an explicit list of differences. Only accept the mission once the scope and cost are acceptable.
7. Export the result separately. Run both versions against identical inputs under equivalent conditions. Compare output, errors, exit status and any files written. Record every mismatch or skipped check. Keep the original until the replacement has been accepted.

![Repo Import showing ZIP source, file selection, scope review and PM handoff](../screenshots/13-repo-import.png)

## When progress stops

| Symptom | Action | Evidence to keep |
|---|---|---|
| Local monitor paused | Choose **Resume Monitor**. This resumes display updates. | Last event time and mission ID |
| Spend cap reached | Inspect calls, remaining work and the proposed extension before authorizing additional spend. | Previous cap, actual usage and approved change |
| Runtime QC blocked | Read the first actionable diagnostic. Where offered, choose **Resolve in PM Chat (Choose Options)** for clarification. **Auto-Research & Fix Now** may incur additional cost. | Error, file, dependency, revision and prior attempt |
| Same error repeats | Compare the input revision and sandbox dependencies with the last attempt. Pause further repairs if neither changed. | Two matching diagnostics and environment details |
| ZIP missing files | Compare the export with the approved inventory and receipts. Retain both for review. | Expected and actual paths, with sensitive values removed |

A successful type check with substitute declarations cannot prove the real library loads. Ask for runtime evidence against the actual dependency before accepting that requirement.
