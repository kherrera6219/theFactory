# Mission Flow v2 - Internals Reference

Document version: 2026.12.26
Last updated: 2026-12-26
Status: Canonical
Audience: Developers, operators, maintainers and auditors

[Document ID TF-06-001](MASTER_INDEX.md#section-06)

## Overview

Use this reference to interpret a mission record, trace an interrupted run and identify the check that prevented delivery. [Architecture](ARCHITECTURE.md#mission-lifecycle) maps the seven product stages to this implementation. The persisted state tells you where the mission is. The event history, chain trace, artifact digests and check reports tell you what actually ran.

The implementation lives under [mission_flow_v2](../services/orchestrator/orchestrator/mission_flow_v2/). The [transition tuples](../services/orchestrator/orchestrator/mission_flow_v2/transitions.py) define the ordinary path. The [driver](../services/orchestrator/orchestrator/mission_flow_v2/lifecycle.py) determines when each preparer runs and when progression stops.

## The MissionFlow V2 State Machine

### Phase Summary

There are **11 states from queue to completion** and ten normal transitions in `V2_TRANSITIONS`. The first row is the starting point of this loop. `INTAKE` belongs to the wider state model. `CLARIFYING` is an optional hold and `FAILED` is a terminal outcome. Operators should use the named states when comparing versions because `V2_PHASE_ORDER` includes additional entries.

| Position | Persisted state | Associated event | Work around this checkpoint |
|---|---|---|---|
| 1 | `QUEUED` | `MISSION_QUEUED` | The gateway and orchestrator accept work. PM preparation runs before the next transition. |
| 2 | `PM_INTAKE` | `MISSION_PM_INTAKE` | The PM has prepared the contract. The driver prepares knowledge retrieval. |
| 3 | `FETCH` | `MISSION_FETCH` | The Information Systems role handles language and mission context. CEO delegation follows. |
| 4 | `CEO_DELEGATED` | `MISSION_CEO_DELEGATED` | Resolve the manager for the target language and prepare the assignment. |
| 5 | `POD_ASSIGNED` | `MISSION_POD_MANAGER_ASSIGNED` | Resolve the specialist for the selected pod and target. |
| 6 | `SPECIALIST_ASSIGNED` | `MISSION_SPECIALIST_ASSIGNED` | Prepare specialist work. This includes code generation when applicable and can take substantial time. |
| 7 | `RUNNING` | `MISSION_RUNNING` | Emit applicable partition work and check scaled partitions before gating. |
| 8 | `GATING` | `MISSION_GATING` | Produce the pod group standard after entering this state. |
| 9 | `FUSION` | `MISSION_FUSION` | Fold available pod standards into the master logic stream. |
| 10 | `VERIFIED` | `MISSION_VERIFIED` | Attempt build packaging. Run completion checks and prepare delivery before leaving this state. |
| 11 | `COMPLETE` | `MISSION_COMPLETE` | Record the successful lifecycle transition after the applicable checks permit it. Inspect individual reports for coverage. |

`MISSION_FETCH_COMPLETE` and slice activity events appear in `V2_EVENT_TO_PHASE`. Several events can map to one phase. A progress label alone cannot establish the exact instant when the state record changed.

## Engine selection

[Runtime](../services/orchestrator/orchestrator/runtime.py) invokes [get_lifecycle_engine](../services/orchestrator/orchestrator/lifecycle_interface.py). Evaluate the first matching row.

| MISSION_FLOW_V2_ENABLED | LANGGRAPH_ENABLED | Engine |
|---|---|---|
| true | either | `MissionFlowV2Engine`, the default |
| false | true | `LangGraphEngine`, experimental |
| false | false | `LegacyV1Engine`, compatibility path |

The legacy driver advances through `QUEUED`, `RUNNING`, `VERIFIED` and `COMPLETE`. For legacy readers, `v2_map_state_to_v1` projects pre-running v2 substates to `QUEUED` and gating and fusion to `RUNNING`. That projection loses detail.

## Orchestration and recovery

The driver loads the persisted mission and finds the transition whose expected state matches the record. It skips earlier preparers. Each transition uses `storage.transition_mission_state` with an expected state. If another task has moved the mission, the write returns no record and this invocation stops. The state write and Redis publication are separate operations.

On Redis deployments, [mission ownership](../services/orchestrator/orchestrator/lifecycle_ownership.py) covers the whole lifecycle task. Each owner renews a 30-second lease every 10 seconds. A worker that loses ownership cancels its task. A periodic recovery scan can pick up an orphan after the lease expires. The worker checks the primary database after acquisition and skips paused, blocked, internal and terminal work. Production and staging require Redis for ownership. Local development can use process-local ownership when Redis is absent.

On restart, inspect the stored state and most recent events before resuming. An interrupted preparer may run again. A state check alone cannot guarantee exactly-once provider calls, external writes or delivery. For sliced builds, inspect the workspace revision, slice checkpoints, remaining budget and any recorded pause.

### Intake and clarification

[phases_intake.py](../services/orchestrator/orchestrator/mission_flow_v2/phases_intake.py) prepares PM intake, FETCH and CEO delegation. The PM can move a queued mission to `CLARIFYING` with `MISSION_CLARIFYING`. Operator clarification returns the mission to the queue for another PM pass. An approved statement of work resolves the ambiguity check. A ready mission goes directly from `PM_INTAKE` to `FETCH`.

An optional knowledge lookup can produce no usable context. A retrieval miss alone does not authorize network access. Check the configured research mode and the recorded source before attributing a claim to a live lookup.

### Assignment and build

[phases_build.py](../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py) resolves one manager and one target-language specialist. The specialist can use a single generation pass or [sliced execution](../services/orchestrator/orchestrator/sliced_execution.py). Independent slices may run in parallel when dependencies, file ownership, budget and broker limits permit. Pod E supplies read-only legacy analysis when relevant. It does not produce a second target build.

The `SPECIALIST_ASSIGNED` preparer runs before the transition to `RUNNING`. When diagnosing an apparent stall, check generation progress and slice events even if the console has not advanced to `RUNNING`. A degraded generation block or unfinished scaled partitions can prevent progression to `GATING`.

### Fusion and completion checks

[phases_runtime.py](../services/orchestrator/orchestrator/mission_flow_v2/phases_runtime.py) prepares fusion, dependency work and runtime quality control. Empty standards can yield an empty master stream. The verified checkpoint alone does not guarantee a usable artifact.

The driver checks the following before the final state write. Some controls depend on mission type, build tier or feature flags.

| Order | Check | Diagnostic if progression stops |
|---|---|---|
| 1 | Completion evidence and optional consumed Delta audit | `MISSION_COMPLETION_BLOCKED`. Inspect missing evidence and `delta_audit_gate` when event-driven control is enabled. |
| 2 | Equivalence report | `MISSION_EQUIVALENCE_BLOCKED`. Compare the executed cases, target and baseline revisions, and enforcement settings. |
| 3 | Security and compliance report | `MISSION_SECURITY_COMPLIANCE_BLOCKED`. Check findings and quarantined output. |
| 4 | Dependency absorption reports and applicable execution | `MISSION_DEPENDENCY_ABSORPTION_BLOCKED`. Check the report and any dependency prerequisites. |
| 5 | Runtime quality control and bounded repair | `MISSION_RUNTIME_QC_BLOCKED` and `MISSION_COMPLETION_BLOCKED`. Inspect the diagnostic, attempted repairs, resolution options and spend cap. |
| 6 | Deployment readiness and delivery summary | The driver records deployment blockers and prepares the summary. Deployment readiness is advisory at this point. |

A blocked mission can remain at `VERIFIED`. A QC decision request, spend pause and failed build require different responses. Resolve a decision through the PM handoff, review remaining funds for a budget pause, or correct the reported prerequisite before retrying. Repeating a blocked attempt without changing its inputs can incur more spend.

**Requirement receipts.** The validator matches each contract assertion to the exact requirement text, mission and tested source revision. The digest includes the serialized source even when the manifest only lists filenames. A requirement needs at least one executed assertion, all of its assertions passing, and a qualifying runtime result on that revision. A failed comparison prevents a green receipt. Missing or skipped evidence stays unverified. Keyword overlap helps reviewers locate code but cannot establish correctness. Review uncovered acceptance criteria and functional requirements before accepting the export.

**Gap checks.** A failed entrypoint or unresolved blocking finding keeps the mission from completing, including after a retry. The bounded repair receives diagnostics, affected file paths and relevant code. A candidate must pass runtime verification and repeat the applicable checks. Check the latest gap report, the revision tested and the preservation verdict before resuming.

**Post-repair gate enforcement.** After a successful runtime repair, `_advance_verified_to_complete` forces fresh post-repair equivalence and security-compliance reports (`force_refresh=True` on `_prepare_security_compliance_report`) and enforces both readiness flags via `_record_verified_gate_block()`. If either gate fails, it quarantines the output, sets `completion_blocked=True` / `block_reason`, syncs Neo4j, and holds the mission at `VERIFIED`. Operators should still inspect the final reports, artifact digest, and whether each check was enforced, advisory, skipped, or not executed before approving delivery.

### CTO inline review of a finished build

`cto_review_repair.py` applies hunk reverts and review comments to a COMPLETE mission or a parked VERIFIED one, then reruns runtime QC, preservation, equivalence, requirement validation and the security scan.

- **COMPLETE mission:** a revision that fails any of these checks is discarded, and the delivered code stays as it was.
- **Parked VERIFIED mission:** the attempt is kept, and the mission stays blocked until its block is resolved.
- **No change:** a batch that changes nothing returns HTTP 409 with the reason.

## Brownfield workspaces and delivery

- [Workspace](../services/orchestrator/orchestrator/workspace.py) keeps the imported baseline separate from the mission edits. Use the recorded revision to compare the change set.
- [Baseline verification](../services/orchestrator/orchestrator/baseline_verification.py) distinguishes pre-existing failures from regressions. Record which passing tests were preserved and which behaviors remain untested.
- [Paired port execution](../services/orchestrator/orchestrator/equivalence_execution.py) can compare original and target behavior for supported cases. A passing observation covers only the exercised inputs and environment.
- [Delivery preparation](../services/orchestrator/orchestrator/mission_flow_v2/phases_delivery.py) assembles the summary, migration notes and applicable documents. Review the artifact manifest and test evidence before accepting output. GitHub export requires an explicit export request and a suitable credential.

## Related Documentation

- [Protocol envelopes and lane consumers](PROTOCOL_ENVELOPES.md)
- [Mission Flow v2 status decision](ADR_MISSION_FLOW_V2_STATUS_2026-03-08.md)
- [Original adoption design](ADR_V2_MISSION_FLOW_ADOPTION_DESIGN_2026-03-08.md)
- [Runtime and agent base](RUNTIME_AND_AGENT_BASE.md)
- [Supporting modules](SUPPORTING_MODULES.md)
- [Dependency absorption](DEPENDENCY_ABSORPTION_DOCTRINE.md)
- [Model delegation](LLM_DELEGATION.md)
- [Models and domain schema](MODELS_AND_DOMAIN_SCHEMA.md)
