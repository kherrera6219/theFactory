# theFactory glossary

Document version: 1.0.0
Last updated: 2026-12-21
Status: Reference
Audience: Operators, evaluators and developers

[Document ID TF-27-001](MASTER_INDEX.md#section-27)

[Handbook](HANDBOOK.md) · [Master index](MASTER_INDEX.md)

## From request to delivery

| Term | Meaning |
|---|---|
| Mission | A unit of work with a scope, status, cost record and supporting evidence. |
| PM and SOW | The Product Manager gathers requirements. The statement of work records agreed scope and acceptance criteria. |
| Brownfield | Changes to existing software. The baseline records the original state for comparison. |
| PORT | A migration to a new implementation target. Check equivalence evidence separately from successful compilation. |
| Smelt Cycle | The product overview of a mission. Use [Mission Flow v2](MISSION_FLOW_V2.md) for persisted states and transitions. |
| Slice and wave | A slice groups related changes. Independent slices can share a wave when dependencies and ownership allow it. |
| RQCA | The runtime quality-control agent, role 41. Review its verdict, actual execution mode and evidence together. |
| DEPABS | Dependency absorption, role 39. Evaluates dependency changes and their effects. |
| Blocked | Progress requires a repair, decision or budget action. Inspect the recorded reason before resuming. |

## Runtime and evidence

| Term | Meaning |
|---|---|
| Role, worker and model | A role defines duties. A worker executes work. A model handles a provider call. Registered roles do not imply the same number of running workers or calls. |
| EDCP | Event-Driven Control Plane. The [protocol reference](PROTOCOL_ENVELOPES.md) distinguishes bus lanes from mission lifecycle events. |
| Knowledge Lake | Local retrieval and indexing facilities. A repository playbook, a published revision and a result retrieved by a mission are distinct records. |
| SBOM | Software bill of materials. Check which artifact and version the inventory covers and whether that specific inventory was signed. |
| Contract oracle | An independent check of specified behavior. Read the fixtures to determine the scope of a pass. |
| PASS | The named check passed for the recorded inputs. Look for the tested revision and environment. |
| DRY_RUN, SKIPPED, NOT_EXECUTED and ADVISORY | These labels flag simulation, omission, lack of execution or advice. None establishes a passing runtime test. |
| VERIFIED and COMPLETE | Different mission states. Use the mission history and delivery evidence to confirm what the operator actually received. |
| Sovereigns of the Arcane | A game workload used for regression analysis. Its historical result is specific to that mission. |
