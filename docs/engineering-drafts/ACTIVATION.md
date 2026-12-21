# Agent activation and failure handling

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Draft
Audience: Mission operators, engineering reviewers and maintainers

[Document ID TF-05-004](../MASTER_INDEX.md#section-05)

[Reader guide](README.md) · [Work plan](../ENTERPRISE_DOCUMENTATION_PLAN.md) | Applies to 2.5.0 at `4af89844`

## Diagnose a missing or unexpected agent

Start with the [role ID](ROLES.md) and [target routing](ROUTING.md). A configured role can be skipped, assigned deterministic work, called through a model or reused from an earlier stage. Treat those as different outcomes.

| Question | Inspect | Decision |
|---|---|---|
| Was the role eligible? | Requested mission type, output mode, build tier, complexity, source inventory and target language | Correct scope or a missing input before retrying. |
| Was it selected? | For 44–70 use `expanded_role_plan.selected_roles`, `activation_reasons`, `skipped_roles` and `pod_e_dialects`. For 01–43 use the role-specific call site, assignment and audit record. | A disabled or out-of-scope role does not require a retry. |
| What ran? | Brief source, selected provider, action event, test execution, generated files and role-specific reports | Distinguish deterministic output, model work and reused metadata. A heartbeat alone is insufficient. |
| What failed? | Earliest actionable error, tested digest, required inputs, verdict and remaining spend | Identify whether a change belongs in the contract, source, dependency set, runner or environment. |
| Is a retry justified? | Expected change, authorization, cost and the evidence that would demonstrate success | Keep the last reviewed revision. Avoid repeating the same attempt with identical inputs. |

The response actions in this guide are operator recommendations. The [build phase](../../services/orchestrator/orchestrator/mission_flow_v2/phases_build.py), [runtime phase](../../services/orchestrator/orchestrator/mission_flow_v2/phases_runtime.py) and [lifecycle](../../services/orchestrator/orchestrator/mission_flow_v2/lifecycle.py) determine what the application actually does.

## Expanded planner

The [planner](../../services/orchestrator/orchestrator/expanded_roles.py) takes mission metadata, not the list of registered roles alone. The outer feature switch can disable all 27 expanded roles. A separate Pod E switch controls legacy discovery. An analysis-only mission takes a dedicated path for detected dialects. A small prototype can suppress most specialty work. Compare the actual plan with the [declared role contracts](ROLES.md#contract-boundaries) before interpreting omissions.

| Stage | Roles | Evidence and limitations |
|---|---|---|
| Planning briefs | 44, 45, 46, 48, 52, 53, 54, 56, 57, 58, 59 | For eligible builds the caller can reuse an existing `specialty_briefs` dictionary. Otherwise it requests model assistance when enabled or at enterprise tier. An exception or missing usable directives can yield a deterministic brief. Check each brief's source. |
| Static specialty reports | 47, 49, 50, 51, 52, 55, 56 | Inspect `postbuild_specialty_reports`, the artifact digest and the files actually examined. Roles 52 and 56 can contribute both briefs and later reports. |
| Requirement review | 60 | Inspect `requirement_validation_report`, its matrix and the separate runtime decision. |
| Legacy discovery | 61–70 | Inspect `pod_e_analysis`, supported dialects, matched files, unsupported constructs and original execution status. Discovery is read-only. |

## Offline examples checked against the planner

These examples call the planning function with synthetic inputs. Defaults were full v1 and medium complexity except where stated. Only expanded IDs are shown. An empty list does not mean that PM or specialist work was absent.

| Prompt and inputs | Selected IDs |
|---|---|
| Simple calculator, prototype MVP | None |
| Print hours, full v1 | 60 |
| Convert, PORT | 44, 46, 60 |
| Inventory, ANALYZE_ONLY with pay.cbl | 61, 62, 63 |
| Same inventory with Pod E off | None |
| Convert, PORT with expanded roster off | None |
| Enterprise PORT with the combined scope below | 44 through 60 |

Combined scope used in the last row: “SQL data migration, cross-platform, benchmark, accessibility, localization, private network, personal data, game, mobile, webhook”. With model use explicitly disabled in the brief function, all 11 eligible pre-build briefs reported deterministic sources. The production enterprise caller normally requests model assistance. No paid mission was run for this check.

Individual analysis-only examples using one file each detected COBOL (.cob), Fortran (.f), Visual Basic (.vb), Pascal (.pas), RPG (.rpg), assembly (.asm), Ada (.adb) and mainframe job control (.jcl). A file extension can activate analysis without establishing the program's behavior. When the original cannot execute, preserve representative input/output fixtures and mark behavioral parity unverified until checked.

## Empty input control

At `4af89844`, a local call to [run_postbuild_verification_roles](../../services/orchestrator/orchestrator/expanded_roles.py) selected all post-build roles with no generated output and empty metadata. This isolated control covers report generation. Test the complete delivery decision separately.

| IDs | Observed status | What a reviewer should do |
|---|---|---|
| 47, 49, 55 | ADVISORY | Request actual migration, performance or operations evidence. |
| 50, 52, 56 | NOT_EXECUTED | The reviewer, accessibility and privacy checks had no files to inspect. Confirm nonempty, relevant files and obtain independent checks before crediting review coverage. |
| 51 | WARN | Verify documentation paths and actual file contents. |
| 60 | NOT_EXECUTED | No criteria were supplied. Check the approved acceptance contract. |

## Validator decisions

The validator first uses acceptance criteria and then functional requirements if needed. With neither, it reports NOT_EXECUTED. A failed row produces FAIL. Otherwise an unverified mandatory row produces WARN. Inspect individual rows even when a summary passes. Some evidence relies on text matching, so use an actual behavior test for a user-facing claim.

For the synthetic requirement “Security review”, a missing security report yielded WARN, a failing report yielded FAIL and a passing report yielded PASS. Changing the generated content and supplying the earlier validation record without a new security result set `stale_evidence_invalidated` and yielded WARN. These were simulated input reports, not security scans.

The runtime sets `requirement_validation_blocked` for a blocking or failing validator report when the tier is enterprise or requirement enforcement is enabled. A warning and an unexecuted check are distinct from a verified criterion. Other runtime, preservation, security and delivery checks can still block the mission independently.

## Handoff after a block

Record the role ID, phase, assignment reason, source, input revision, attempt, verdict, artifact reference and authorized budget remaining. State what must change and who will verify the result. Keep raw customer source and credentials out of the record. See [operator recovery](OPERATE.md#when-progress-stops) and [data handling](DATA_FLOWS.md).
