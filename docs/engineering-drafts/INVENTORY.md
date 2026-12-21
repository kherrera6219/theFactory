# Historical inventory of 363 Markdown files at `24ea79b0`

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Draft
Audience: Maintainers

[Document ID TF-28-006](../MASTER_INDEX.md#section-28)

[Reader guide](README.md) · [Work plan](../ENTERPRISE_DOCUMENTATION_PLAN.md) | Baseline inventory at `24ea79b0`

## Reading this inventory

Use the [master index](../MASTER_INDEX.md) for current documents. This historical inventory lists each Markdown file tracked in the baseline by repository path. Counts cover the baseline tree, excluding later drafts and untracked work. Inbound counts are unique Markdown pages with ordinary relative inline links, excluding self-links. A zero is a reason to inspect navigation. It does not prove a file is unused. Search scripts, tests, prompts, bookmarks and historical references before any move.

Groups below are an initial path-based triage. The heading supplies the proposed reviewer and action for every entry. A shared topic is a potential overlap. Only the [discrepancy register](REVIEW.md) records reviewed findings. No page has been approved for deletion. Names in code formatting are intentionally inert for historical material.

## Product (5)

Evaluators · product editor checks overview and claims.

| Source path | Inbound pages |
|---|---:|
| `README.md` | 1 |
| `docs/00_PRODUCT_OVERVIEW.md` | 2 |
| `docs/ACCESSIBILITY_STATEMENT.md` | 1 |
| `docs/LANGUAGE_MATURITY.md` | 2 |
| `docs/WHAT_THEFACTORY_IS_AND_IS_NOT.md` | 7 |

## Install (11)

Installers · desktop maintainer reconciles setup and installer instructions.

| Source path | Inbound pages |
|---|---:|
| `deploy/sandbox-images/README.md` | 0 |
| `docs/COMPOSE_ENVIRONMENT_PROFILES.md` | 1 |
| `docs/ELECTRON_INSTALLER.md` | 5 |
| `docs/setup/01-prerequisites-and-clone.md` | 2 |
| `docs/setup/02-environment-and-secrets.md` | 3 |
| `docs/setup/03-tls-certificates-and-sandbox-images.md` | 3 |
| `docs/setup/04-launch-and-verify-stack.md` | 3 |
| `docs/setup/05-first-mission-and-operator-workflows.md` | 3 |
| `docs/setup/06-windows-desktop-build-and-install.md` | 5 |
| `docs/setup/07-verification-gates-and-troubleshooting.md` | 4 |
| `docs/setup/README.md` | 9 |

## Use (5)

Operators · UX reviewer checks labels and workflow overlap.

| Source path | Inbound pages |
|---|---:|
| `docs/DEMO_MISSION_SETUP.md` | 1 |
| `docs/ERROR_CODES.md` | 1 |
| `docs/SETTINGS_REFERENCE.md` | 3 |
| `docs/user/GETTING_STARTED.md` | 5 |
| `docs/user/OPERATOR_GUIDE.md` | 3 |

## Develop (15)

Contributors · developer lead reviews onboarding and API entry points.

| Source path | Inbound pages |
|---|---:|
| `.github/ISSUE_TEMPLATE/bug_report.md` | 0 |
| `.github/ISSUE_TEMPLATE/feature_request.md` | 0 |
| `.github/ISSUE_TEMPLATE/security_report.md` | 0 |
| `.github/PULL_REQUEST_TEMPLATE.md` | 0 |
| `CONTRIBUTING.md` | 1 |
| `MIGRATION.md` | 0 |
| `apps/mission-control/README.md` | 0 |
| `docs/API_INTEGRATION_GUIDE.md` | 5 |
| `docs/DEVELOPER_GUIDE.md` | 2 |
| `docs/DEVELOPER_ONBOARDING_GUIDE.md` | 6 |
| `docs/DOCUMENTATION_INDEX.md` | 4 |
| `docs/DOCUMENTATION_STANDARDS.md` | 2 |
| `docs/OBJECT_STORE_MIGRATION.md` | 2 |
| `docs/TESTING_QUALITY_GATES.md` | 5 |
| `docs/codex/DEFINITION_OF_DONE.md` | 1 |

## Operate (14)

Operators · operations lead checks procedures and safeguards.

| Source path | Inbound pages |
|---|---:|
| `SECURITY.md` | 7 |
| `docs/DATA_CLASSIFICATION_POLICY.md` | 3 |
| `docs/DEPLOYMENT_DR_PLAYBOOK.md` | 2 |
| `docs/OBSERVABILITY_STACK.md` | 4 |
| `docs/OPERATIONS_RUNBOOK.md` | 7 |
| `docs/SECURITY_ALERT_REMEDIATION.md` | 1 |
| `docs/SECURITY_COMPLIANCE_MODULE.md` | 1 |
| `docs/SENSITIVE_CODE_HANDLING_POLICY.md` | 3 |
| `docs/TRACING.md` | 2 |
| `docs/runbooks/dedicated_agent_canary_runbook.md` | 1 |
| `docs/runbooks/dr_validation_runbook.md` | 1 |
| `docs/runbooks/optional_data_plane_incident_runbook.md` | 1 |
| `docs/runbooks/protocol_bus_incident_runbook.md` | 1 |
| `docs/runbooks/qualification_matrix_runbook.md` | 1 |

## Reference (43)

Engineers · component maintainer checks architecture and implementation references.

| Source path | Inbound pages |
|---|---:|
| `docs/AGENT_LLM_PROVIDER_MODEL_MATRIX_2026-03-02.md` | 3 |
| `docs/AGENT_PERSONA_STANDARDS_EVIDENCE_2026-03-02.md` | 1 |
| `docs/AGENT_SCALING_AND_HEARTBEAT.md` | 1 |
| `docs/AGENT_SERVICE_KEY_ISOLATION.md` | 3 |
| `docs/APPLICATION_INTELLIGENCE_MAP.md` | 2 |
| `docs/ARCHITECTURE.md` | 11 |
| `docs/ARCHITECTURE_DATA_FLOWS.md` | 6 |
| `docs/ARCHITECTURE_DIAGRAMS.md` | 6 |
| `docs/BLUEPRINT_MAP.md` | 1 |
| `docs/CANARY_BUILD_ARTIFACT_REGRESSION.md` | 1 |
| `docs/COMPLIANCE_EVIDENCE_MAPPING.md` | 2 |
| `docs/DEPENDENCY_ABSORPTION_DOCTRINE.md` | 4 |
| `docs/DESIGN_TRACEABILITY.md` | 3 |
| `docs/DIAGRAM_STANDARDS.md` | 2 |
| `docs/KNOWLEDGE_LAKE_AND_EMBEDDINGS.md` | 1 |
| `docs/LIVE_E2E_VALIDATION_2026-12-16.md` | 0 |
| `docs/LLM_DELEGATION.md` | 4 |
| `docs/LLM_SAFETY_AND_DOCUMENT_PARSER.md` | 1 |
| `docs/LOGICNODE_SCHEMA.md` | 4 |
| `docs/METRICS_SOURCE_MODULES.md` | 2 |
| `docs/MISSION_FLOW_V2.md` | 3 |
| `docs/MISSION_TAXONOMY.md` | 1 |
| `docs/MODELS_AND_DOMAIN_SCHEMA.md` | 4 |
| `docs/MODEL_PROMOTION_GOVERNANCE.md` | 2 |
| `docs/ORCHESTRATOR_MAIN.md` | 4 |
| `docs/PRODUCTION_STANDARDS_REFERENCES.md` | 1 |
| `docs/PROJECT_CONTINUITY_BUS.md` | 2 |
| `docs/PROMPT_REGISTRY_AND_ASSETS.md` | 2 |
| `docs/PROTOCOL_BUS_PROGRAM_ROADMAP.md` | 4 |
| `docs/PROTOCOL_ENVELOPES.md` | 1 |
| `docs/README.md` | 1 |
| `docs/RELEASE_TRUST_PROMOTION_GATE.md` | 2 |
| `docs/REPOSITORY_BUILD_MAP_2026-06-13.md` | 2 |
| `docs/ROUTES_REFERENCE.md` | 1 |
| `docs/RUNTIME_AND_AGENT_BASE.md` | 2 |
| `docs/RUNTIME_QC_AND_TEST_ENVIRONMENTS.md` | 2 |
| `docs/SCHEMA_REGISTRY_AND_VERSIONING.md` | 3 |
| `docs/STORAGE_LAYER.md` | 3 |
| `docs/SUPPORTING_MODULES.md` | 4 |
| `docs/api/README.md` | 2 |
| `docs/diagrams/README.md` | 1 |
| `docs/reviews/theFactory_Deep_Code_Review_2026-08-18.md` | 1 |
| `docs/theFactory_Audit_2026-12-12.md` | 4 |

## Decision (6)

Architects · decision owner retains original verdicts.

| Source path | Inbound pages |
|---|---:|
| `docs/ADR_35_AGENT_RUNTIME_TOPOLOGY_2026-03-04.md` | 2 |
| `docs/ADR_DESIGN_RECONCILIATION_2026-08-01.md` | 8 |
| `docs/ADR_MISSION_FLOW_V2_STATUS_2026-03-08.md` | 2 |
| `docs/ADR_SECURITY_MODEL_API_KEY_VS_OIDC_2026-03-04.md` | 4 |
| `docs/ADR_STRATEGIC_DEFERRED_SCOPE_DECISIONS_2026-03-08.md` | 3 |
| `docs/ADR_V2_MISSION_FLOW_ADOPTION_DESIGN_2026-03-08.md` | 2 |

## Planning (21)

Maintainers · Codex reconciles status with Gemini before editing.

| Source path | Inbound pages |
|---|---:|
| `AGENTS.md` | 1 |
| `CHANGELOG.md` | 1 |
| `docs/AGENT_RUNTIME_SPLIT_PLAN.md` | 1 |
| `docs/CHAT_TO_MISSION_FINDINGS_2026-08-12.md` | 1 |
| `docs/CURRENT_TODO.md` | 6 |
| `docs/DESIGN_VS_BUILD_AUDIT_2026-08-01.md` | 5 |
| `docs/EDCP_PHASE_PLAN.md` | 2 |
| `docs/EXPANDED_AGENT_ROSTER_PLAN.md` | 1 |
| `docs/FULL_APP_CODE_REVIEW_FINDINGS_2026-07-05.md` | 1 |
| `docs/FUTURE_FEATURES_2026-12-12.md` | 3 |
| `docs/HANDOFF_CURRENT.md` | 3 |
| `docs/IMPLEMENTATION_PLAN_2026-12-12.md` | 4 |
| `docs/IMPLEMENTATION_STATUS.md` | 7 |
| `docs/LANGUAGE_COVERAGE_FINDINGS_2026-08-27.md` | 1 |
| `docs/LOCAL_FIRST_COMPLIANCE_PLAN.md` | 1 |
| `docs/REPO_ZIP_IMPORT_MIGRATION_PLAN.md` | 1 |
| `docs/SEMANTIC_BUS_PLAN.md` | 1 |
| `docs/TEN_OUT_OF_TEN_ENTERPRISE_PLAN.md` | 3 |
| `docs/UPGRADE_RECONCILIATION_PLAN_2026-08-01.md` | 5 |
| `docs/WORK_QUEUE.md` | 4 |
| `docs/codex/REVIEW_CHECKLIST.md` | 1 |

## Evidence (43)

Reviewers · Gemini preserves test records and fixtures.

| Source path | Inbound pages |
|---|---:|
| `docs/evidence/brownfield_benchmark_latest.md` | 2 |
| `docs/evidence/dr_tls_verification_2026-05-22.md` | 0 |
| `docs/evidence/frontend_style_guide_compliance_2026-03-03.md` | 0 |
| `docs/evidence/mission_control_ux_lockin_2026-07-02.md` | 0 |
| `docs/evidence/phase12_builder_repo_validation_2026-03-03.md` | 0 |
| `docs/evidence/phase13_script_validation_2026-03-03.md` | 0 |
| `docs/evidence/phase14_legacy_reconciliation_2026-03-03.md` | 0 |
| `docs/evidence/phase15_live_integration_validation_2026-03-03.md` | 0 |
| `docs/evidence/phase16_data_system_activation_validation_2026-03-03.md` | 0 |
| `docs/evidence/phase17_neo4j_feature_flag_validation_2026-03-03.md` | 0 |
| `docs/evidence/phase18_object_storage_validation_2026-03-03.md` | 0 |
| `docs/evidence/phase23_langgraph_baseline_validation_2026-03-03.md` | 0 |
| `docs/evidence/phase24_langgraph_postgres_checkpointer_validation_2026-03-03.md` | 0 |
| `docs/evidence/phase25_word_doc_audit_and_langgraph_runtime_visibility_2026-03-03.md` | 0 |
| `docs/evidence/phase26_langgraph_live_recovery_validation_2026-03-03.md` | 0 |
| `docs/evidence/phase27_final_release_qualification_2026-05-19.md` | 0 |
| `docs/evidence/phase27_mission_control_live_transport_validation_2026-03-04.md` | 0 |
| `docs/evidence/phase28_smelt_cycle_runtime_reconciliation_validation_2026-03-04.md` | 0 |
| `docs/evidence/phase29_topology_and_security_adr_validation_2026-03-04.md` | 0 |
| `docs/evidence/phase30_auth_mode_and_dedicated_profile_validation_2026-03-04.md` | 0 |
| `docs/evidence/phase31_dedicated_agent_binding_scheduler_validation_2026-03-04.md` | 0 |
| `docs/evidence/phase32_optional_data_plane_observability_validation_2026-03-04.md` | 0 |
| `docs/evidence/phase33_extended_data_plane_live_qualification_validation_2026-03-04.md` | 0 |
| `docs/evidence/phase34_mission_control_advanced_operator_ux_validation_2026-03-04.md` | 0 |
| `docs/evidence/phase35_mission_artifact_runtime_integrity_validation_2026-03-08.md` | 0 |
| `docs/evidence/phase36_frontend_budget_a11y_enforcement_2026-03-08.md` | 0 |
| `docs/evidence/phase37_strategy_auth_canary_2026-03-08.md` | 0 |
| `docs/evidence/phase38_qualification_matrix_automation_2026-03-08.md` | 0 |
| `docs/evidence/phase39_llm_node_wiring_hardening_2026-03-08.md` | 0 |
| `docs/evidence/phase40_supply_chain_and_secret_hygiene.md` | 0 |
| `docs/evidence/phase41_build_and_package_artifact_pipeline.md` | 0 |
| `docs/evidence/phase42_shared_state_and_api_convergence.md` | 0 |
| `docs/evidence/phase43_ai_safety_prompt_governance_eval_gates.md` | 0 |
| `docs/evidence/phase44_infrastructure_backup_restore_incident_readiness.md` | 0 |
| `docs/evidence/phase45_mission_control_convergence_and_final_release_qualification.md` | 0 |
| `docs/evidence/pod_language_extraction_2026-03-03.md` | 0 |
| `docs/evidence/repo_zip_phases_5_7_verification_20260821.md` | 0 |
| `docs/evidence/s5_handoff_findings_2026-05-28.md` | 0 |
| `docs/evidence/sovereigns_benchmark_baseline.md` | 2 |
| `tests/fixtures/sovereigns_61de505c/README.md` | 0 |
| `tests/fixtures/sovereigns_61de505c/docs/ARCHITECTURE.md` | 1 |
| `tests/fixtures/sovereigns_61de505c/docs/CREATURE_AND_SPELL_GUIDE.md` | 1 |
| `tests/fixtures/sovereigns_61de505c/docs/PLAYER_MANUAL.md` | 1 |

## History (195)

Maintainers · preserve historical records in place.

| Source path | Inbound pages |
|---|---:|
| `docs/archive/2026-03-29/historical/COMPLETION_TODO_2026-03-02.md` | 0 |
| `docs/archive/2026-03-29/historical/COMPLETION_TODO_2026-03-13.md` | 0 |
| `docs/archive/2026-03-29/historical/COMPREHENSIVE_APPLICATION_AUDIT_2026-03-02.md` | 0 |
| `docs/archive/2026-03-29/historical/DELIVERY_PHASE_LOG_2026-03-02.md` | 0 |
| `docs/archive/2026-03-29/historical/GAP_ANALYSIS.md` | 0 |
| `docs/archive/2026-03-29/historical/HGR_BACKEND_CHECKLIST_AUDIT_2026-03-02.md` | 0 |
| `docs/archive/2026-03-29/historical/LEGACY_ROADMAP_RECONCILIATION_2026-03-03.md` | 0 |
| `docs/archive/2026-03-29/historical/MISSION_FLOW_V1_1_CANONICAL_2026-03-07.md` | 0 |
| `docs/archive/2026-03-29/historical/MISSION_FLOW_V2_COMPARISON_2026-03-08.md` | 0 |
| `docs/archive/2026-03-29/historical/PRODUCTION_PHASE_PLAN.md` | 0 |
| `docs/archive/2026-03-29/historical/PRODUCTION_REVIEW_AUDIT.md` | 0 |
| `docs/archive/2026-03-29/historical/UI_UX_PHASE_EXECUTION_LOG_2026-03-01.md` | 0 |
| `docs/archive/2026-03-29/historical/UI_UX_WIREFRAME_FRONTEND_MASTER_PLAN.md` | 0 |
| `docs/archive/2026-03-29/historical/UPDATED_PHASE_PLAN_2026-03-03.md` | 0 |
| `docs/archive/2026-03-29/historical/UPDATED_TODO_FROM_WORD_AUDIT_2026-03-03.md` | 0 |
| `docs/archive/2026-03-29/historical/UX_USER_STORY_JOURNEY_INTERACTION_REVIEW_2026-03-01.md` | 0 |
| `docs/archive/2026-03-29/historical/WORD_DOC_APP_REMAINING_AUDIT_2026-03-08.md` | 0 |
| `docs/archive/2026-03-29/historical/WORD_DOC_APP_REMAINING_TODO_2026-03-08.md` | 0 |
| `docs/archive/2026-03-29/historical/WORD_DOC_AUDIT_2026-03-03.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/00_Documentation_Index.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/00_Documentation_Index.txt.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/01_Product_Requirements_Document.md` | 2 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/02_Technical_Vision_Document.md` | 2 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/03_Market_Competitive_Analysis.md` | 2 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/04_Product_Roadmap_Phasing_Strategy.md` | 2 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/05_System_Architecture_Document.md` | 2 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/06_Agent_Architecture_Specification.md` | 2 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/07_Communication_Protocol_Specification.md` | 2 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/08_Data_Architecture_Document.md` | 2 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/09_Refined_IR_Specification.md` | 2 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/10_Pod_A_Dynamic_Languages_Specification.md` | 2 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/11_Pod_B_Systems_Specification.md` | 2 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/12_Pod_C_Enterprise_Specification.md` | 2 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/13_Pod_D_Mathematical_Languages_Specification.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/14_Workflow_Orchestration_Design.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/15_Mission_Control_UI_Specification.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/16_Development_Environment_Setup.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/17_Docker_Containerization_Guide.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/18_Local_Infrastructure_Configuration_AW1.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/19_Agent_Base_Classes_Templates.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/20_Semantic_Bus_Implementation_Guide.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/21_Database_Setup_and_Schemas.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/22_API_Layer_Design_Implementation.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/23_Testing_Framework_Quality_Assurance.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/24_CICD_Pipeline_Configuration.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/25_Monitoring_Observability_Implementation.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/26_Security_Implementation_Hardening.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/27_Agent_Deployment_Operations_Guide.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/28_Development_Workflow_Best_Practices.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/29_Knowledge_Lake_Implementation_Guide.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/30_LogicNode_Registry_Implementation.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/31_Agent_Communication_Patterns.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/32_Production_Deployment_Guide.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/33_System_Maintenance_Procedures.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/34_Backup_Recovery_Operations.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/35_Scaling_Performance_Tuning.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/36_Incident_Response_Playbook.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/37_System_Monitoring_Dashboard_Configuration.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/38_Log_Aggregation_Analysis_Setup.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/39_Alerting_Notification_System.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/40_Disaster_Recovery_Testing_Procedures.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/41_Unit_Testing_Standards_Implementation.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/42_Integration_Testing_Framework.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/43_End_to_End_Testing_Scenarios.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/44_Performance_Testing_Benchmarking.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/45_Load_Testing_Stress_Testing.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/46_Security_Testing_Vulnerability_Assessment.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/47_Audit_Agent_Testing_Procedures.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/48_Test_Data_Management_Seeding.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/49_Regression_Testing_Strategy.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/50_Continuous_Testing_Strategy.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/51_Developer_Onboarding_Guide.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/52_API_Documentation_Reference.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/53_Agent_Development_Guide.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/54_Protocol_Extension_Guide.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/55_Glossary_Terminology_Reference.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/56_Architecture_Decision_Records_ADRs.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/57_FAQ_Document.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/58_Changelog_Release_Notes.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/59_User_Guide.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/60_System_Administrator_Guide.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/61_User_Stories_Use_Cases.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/62_User_Interaction_Guide.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/63_Graphics_Visual_Design_Style_Guide.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/64_User_Facing_IDE_Interface_Specification.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/AGENT-C-001_Complete_Profile.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/AGENT-CPP-001_Complete_Profile.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/AGENT-CS-001_Complete_Profile.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/AGENT-GO-001_Complete_Profile.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/AGENT-JAVA-001_Complete_Profile.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/AGENT-PHP-001_Complete_Profile.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/AGENT-RUBY-001_Complete_Profile.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/AGENT-RUST-001_Complete_Profile.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/AGENT-SCALA-001_Complete_Profile.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/AGENT-ZIG-001_Complete_Profile.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/AUDIT-CORRECTNESS-001_Complete_Profile.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/AUDIT-LEAD-001_Complete_Profile.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/AUDIT-PERF-001_Complete_Profile.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/LANGUAGE_AGENTS_BATCH.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/MANAGER-POD-B-001_Complete_Profile.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/MANAGER-POD-C-001_Complete_Profile.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/MANAGER-POD-D-001_Complete_Profile.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/PROFILE_COMPLETION_STATUS.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/Part_8_Professional_Grounding_Reference.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/README.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/SUPPORT-DEVOPS-001_Complete_Profile.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/pod_d_mathematical_spec.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/profile_creation_summary.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/protocol_alpha_directive.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/protocol_beta_production.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/protocol_delta_sigma_audit_knowledge.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/protocol_omega_rho_user_traffic.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/unified-logic-refinery-blueprint-single/unified-logic-refinery-starter/BLUEPRINT.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/unified-logic-refinery-blueprint-single/unified-logic-refinery-starter/BLUEPRINT_SPEC.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/unified-logic-refinery-blueprint-single/unified-logic-refinery-starter/README.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/unified-logic-refinery-starter/unified-logic-refinery-starter/BLUEPRINT_SPEC.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/root-legacy-documentation/unified-logic-refinery-starter/unified-logic-refinery-starter/README.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/tmp_docs/HGR_Backend_Checklist_v3_Final.docx.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/tmp_docs/HolyGrail_Development_Standards.docx.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/tmp_docs/HolyGrail_Frontend_Design_3.docx.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/tmp_docs/HolyGrail_Production_Review_Checklist.docx.md` | 0 |
| `docs/archive/2026-03-29/legacy-workspace/tmp_docs/HolyGrail_Style_Guide.docx.md` | 0 |
| `docs/archive/2026-05-22/Phase_25_completion_summary.md` | 0 |
| `docs/archive/2026-05-22/Phase_26_completion_summary.md` | 0 |
| `docs/archive/2026-05-22/Phase_27_completion_summary.md` | 0 |
| `docs/archive/2026-05-22/README.md` | 0 |
| `docs/archive/2026-06-12/BLUEPRINT_SPEC.md` | 0 |
| `docs/archive/2026-06-12/Debugging_Error_Sweep_Plan.md` | 0 |
| `docs/archive/2026-06-12/Frontend_Phase_Updates.md` | 0 |
| `docs/archive/2026-06-12/HGR_Gap_Report_1.md` | 0 |
| `docs/archive/2026-06-12/HGR_Phased_Build_Plan.md` | 0 |
| `docs/archive/2026-06-12/HGR_Phased_Build_Plan_1.md` | 0 |
| `docs/archive/2026-06-12/Phase_01_Fix_Model_Layer.md` | 0 |
| `docs/archive/2026-06-12/Phase_02_CEO_Contract.md` | 0 |
| `docs/archive/2026-06-12/Phase_03_Specialist_Codegen.md` | 0 |
| `docs/archive/2026-06-12/Phase_03_to_07_Intelligence_Layer.md` | 0 |
| `docs/archive/2026-06-12/Phase_04_PM_Cognition.md` | 0 |
| `docs/archive/2026-06-12/Phase_08_to_11_Smelt_Cycle.md` | 0 |
| `docs/archive/2026-06-12/Phase_12_Equivalence_Verification_Harness.md` | 0 |
| `docs/archive/2026-06-12/Phase_12_to_18_Quality_Production.md` | 0 |
| `docs/archive/2026-06-12/Phase_13_Security_Compliance_Agents.md` | 0 |
| `docs/archive/2026-06-12/Phase_14_Dependency_Absorption_Engine.md` | 0 |
| `docs/archive/2026-06-12/Phase_15_Token_Cost_Ledger.md` | 0 |
| `docs/archive/2026-06-12/Phase_16_Knowledge_Lake_Embeddings.md` | 0 |
| `docs/archive/2026-06-12/Phase_17_DR_Release_Hardening.md` | 0 |
| `docs/archive/2026-06-12/Phase_18_Reproducible_Demo_Missions.md` | 0 |
| `docs/archive/2026-06-12/Phase_19_Agent_Prompt_Intelligence.md` | 0 |
| `docs/archive/2026-06-12/Phase_20_CEO_and_Support_Agent_Workflows.md` | 0 |
| `docs/archive/2026-06-12/Phase_21_Pod_Agent_Workflow_Depth.md` | 0 |
| `docs/archive/2026-06-12/Phase_22_Runtime_QC_TESTDATA_RQCA.md` | 0 |
| `docs/archive/2026-06-12/Phase_23_DEPABS_Execution.md` | 0 |
| `docs/archive/2026-06-12/Phase_24_PORT_Cross_Pod.md` | 0 |
| `docs/archive/2026-06-12/Phase_25_Prompt_Versioning_AI_Safety.md` | 0 |
| `docs/archive/2026-06-12/Phase_26_Production_Hardening.md` | 0 |
| `docs/archive/2026-06-12/Phase_27_Mission_Control_Convergence.md` | 0 |
| `docs/archive/2026-06-12/QC_Master_Checklist.md` | 0 |
| `docs/archive/2026-06-12/ast-vs-regex-comparison-2026-04-14.md` | 0 |
| `docs/archive/2026-06-12/codex-baseline-findings-2026-04-14.md` | 0 |
| `docs/archive/2026-06-12/end-to-end-review-2026-04-15.md` | 0 |
| `docs/archive/2026-06-12/fix_plan_2026-05-22.md` | 0 |
| `docs/archive/2026-06-12/mission-control-ui-ux-update-plan-2026-05-22.md` | 0 |
| `docs/archive/2026-06-12/phased-update-plan-validated-2026-04-14.md` | 0 |
| `docs/archive/2026-06-12/production-remediation-plan-2026-04-17.md` | 0 |
| `docs/archive/2026-06-12/production_code_review_2026-05-22.md` | 0 |
| `docs/archive/2026-06-12/review-todo-action-plan-2026-04-15.md` | 0 |
| `docs/archive/2026-06-13/LONG_DURATION_RELIABILITY_QUALIFICATION.md` | 0 |
| `docs/archive/2026-06-13/PHASED_UPDATE_PLAN.md` | 0 |
| `docs/archive/2026-06-13/RELEASE_COMPLETION_PLAN.md` | 0 |
| `docs/archive/2026-06-13/REPOSITORY_BUILD_MAP_2026-03-29.md` | 0 |
| `docs/archive/2026-06-13/ROADMAP.md` | 0 |
| `docs/archive/2026-06-13/SMELT_CYCLE_RUNTIME_MAPPING_2026-03-04.md` | 0 |
| `docs/archive/2026-06-13/SPRINT_BACKLOG.md` | 1 |
| `docs/archive/2026-06-27/API_SPECIFICATION_GUIDE.md` | 0 |
| `docs/archive/2026-06-27/LEGACY_PROFILE_ID_MAPPING_INDEX.md` | 0 |
| `docs/archive/2026-06-27/OPERATIONS_DR_PLAYBOOK.md` | 0 |
| `docs/archive/2026-06-27/README.md` | 0 |
| `docs/archive/2026-07-03/AGENT_PROTOCOL_BUS_DATA_SYSTEMS_PLAN.md` | 0 |
| `docs/archive/2026-07-03/AUDIT_PLAN.md` | 0 |
| `docs/archive/2026-07-03/CURRENT_TODO_OLDER_HISTORY.md` | 0 |
| `docs/archive/2026-07-03/FIRST_FULL_SYSTEM_RUN_FINDINGS_2026-06-30.md` | 0 |
| `docs/archive/2026-07-03/HANDOFF_CURRENT_OLDER_HISTORY.md` | 0 |
| `docs/archive/2026-07-03/MISSION_TESTS_SESSION_LOG_2026-06-30.md` | 0 |
| `docs/archive/2026-07-03/PROTOCOL_BUS_LANE_ACTIVATION_PLAN.md` | 0 |
| `docs/archive/2026-07-03/PROTOCOL_BUS_MISSION_BATTERY_PLAN.md` | 0 |
| `docs/archive/2026-07-03/README.md` | 0 |
| `docs/archive/2026-07-03/STACK_REMEDIATION_PLAN_2026-07-01.md` | 0 |
| `docs/archive/2026-07-03/UPDATE_PLAN_VERIFICATION_HARDENING_2026-06-29.md` | 0 |
| `docs/archive/2026-11-13/GEMINI_NEXT_PHASE_PLAN_2026-11-13.md` | 0 |
| `docs/archive/2026-11-13/GEMINI_REVIEW_FINDINGS_2026-11-13.md` | 0 |
| `docs/archive/README.md` | 0 |
| `docs/archive/plans/COMPLETION_PLAN_2026-10-26.md` | 0 |
| `docs/archive/plans/FULL_APP_REMEDIATION_PLAN_2026-07-05.md` | 0 |
| `docs/archive/plans/PM_SOW_FACTORY_PLAN_2026-08-17.md` | 3 |
| `docs/archive/plans/PRODUCTION_COMPLETION_PLAN.md` | 0 |
| `docs/archive/plans/STUCK_MISSIONS_PLAN_2026-08-27.md` | 0 |

## Outside (5)

Policy owners · outside this engineering review.

| Source path | Inbound pages |
|---|---:|
| `CLA.md` | 1 |
| `CODE_OF_CONDUCT.md` | 0 |
| `docs/LICENSE_STRATEGY.md` | 3 |
| `docs/PRIVACY_POLICY.md` | 1 |
| `docs/TERMS_OF_SERVICE.md` | 1 |
