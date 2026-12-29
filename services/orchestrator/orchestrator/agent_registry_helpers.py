"""Helper schemas, role contracts, and language normalization for ``agent_registry``."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal

ExecutionMode = Literal[
    "llm_agent",
    "llm_optional_brief",
    "deterministic_analyzer",
    "reserved_stub",
]

_READ_WORKSPACE_TOOLS: Final[tuple[str, ...]] = (
    "workspace.read",
    "workspace.list",
    "workspace.search",
)
_READ_WORKSPACE_AND_KL_TOOLS: Final[tuple[str, ...]] = (
    "workspace.read",
    "workspace.list",
    "workspace.search",
    "knowledge.search",
)
_READ_WORKSPACE_KL_AND_DIAG_TOOLS: Final[tuple[str, ...]] = (
    "workspace.read",
    "workspace.list",
    "workspace.search",
    "workspace.symbols",
    "sandbox.diagnostics",
    "knowledge.search",
)

EXECUTION_MODE_BY_AGENT_ID: Final[dict[str, ExecutionMode]] = {
    "AGENT-01-PM": "llm_agent",
    "AGENT-02-CEO": "llm_agent",
    "AGENT-03-BROKER": "deterministic_analyzer",
    "AGENT-04-ACCOUNTANT": "deterministic_analyzer",
    "AGENT-05-SECURITY": "llm_agent",
    "AGENT-06-IS": "llm_agent",
    "AGENT-07-VC": "llm_agent",
    "AGENT-08-COMPLIANCE": "llm_agent",
    "AGENT-09-HW": "reserved_stub",
    "AGENT-10-TESTER": "llm_agent",
    "AGENT-11-DEPLOY": "deterministic_analyzer",
    "AGENT-39-DEPABS": "deterministic_analyzer",
    "AGENT-40-TESTDATA": "deterministic_analyzer",
    "AGENT-41-RQCA": "llm_agent",
    "AGENT-42-DESIGNER": "llm_agent",
    "AGENT-43-AUDIO": "llm_agent",
    "AGENT-44-ARCHITECT": "llm_optional_brief",
    "AGENT-45-DATABASE": "llm_optional_brief",
    "AGENT-46-MIGRATION": "llm_optional_brief",
    "AGENT-47-DATA-MIGRATION": "deterministic_analyzer",
    "AGENT-48-PLATFORM": "llm_optional_brief",
    "AGENT-49-PERFORMANCE": "deterministic_analyzer",
    "AGENT-50-REVIEWER": "deterministic_analyzer",
    "AGENT-51-DOCUMENTATION": "deterministic_analyzer",
    "AGENT-52-ACCESSIBILITY": "llm_optional_brief",
    "AGENT-53-LOCALIZATION": "llm_optional_brief",
    "AGENT-54-NETWORK": "llm_optional_brief",
    "AGENT-55-SRE": "deterministic_analyzer",
    "AGENT-56-PRIVACY": "llm_optional_brief",
    "AGENT-57-GAME": "llm_optional_brief",
    "AGENT-58-MOBILE": "llm_optional_brief",
    "AGENT-59-INTEGRATION": "llm_optional_brief",
    "AGENT-60-VALIDATOR": "deterministic_analyzer",
    "AGENT-61-PODE-MGR": "deterministic_analyzer",
    "AGENT-62-PODE-AUDIT": "deterministic_analyzer",
    "AGENT-63-COBOL": "deterministic_analyzer",
    "AGENT-64-FORTRAN": "deterministic_analyzer",
    "AGENT-65-VB": "deterministic_analyzer",
    "AGENT-66-PASCAL": "deterministic_analyzer",
    "AGENT-67-RPG": "deterministic_analyzer",
    "AGENT-68-ASSEMBLY": "deterministic_analyzer",
    "AGENT-69-ADA": "deterministic_analyzer",
    "AGENT-70-MAINFRAME": "deterministic_analyzer",
}


def default_execution_mode(agent_id: str, category: str) -> ExecutionMode:
    """Resolve the honest execution mode for any registered agent."""
    explicit = EXECUTION_MODE_BY_AGENT_ID.get(agent_id)
    if explicit is not None:
        return explicit
    if category in {"specialist", "pod_manager", "pod_audit", "interface", "executive"}:
        return "llm_agent"
    return "deterministic_analyzer"


@dataclass(frozen=True, slots=True)
class RoleContract:
    """Machine-readable activation & governance contract for expanded roles."""

    triggers: tuple[str, ...]
    exclusions: tuple[str, ...]
    required_inputs: tuple[str, ...]
    allowed_tools: tuple[str, ...]
    output_schema: str
    decision_authority: str
    evidence_requirement: str
    budget_usd: float = 0.25
    timeout_seconds: int = 90
    fallback_behavior: str = "deterministic_structured_brief"
    activation_phase: int = 1
    reversible_flag: str = "EXPANDED_ROSTER_ENABLED"


ROLE_CONTRACTS_BY_AGENT_ID: Final[dict[str, RoleContract]] = {
    "AGENT-44-ARCHITECT": RoleContract(
        triggers=("multi_component", "port", "import_modernize", "multi_os", "architecture_change"),
        exclusions=("single_file_calculator", "analyze_only"),
        required_inputs=("feature_contract", "prompt"),
        allowed_tools=_READ_WORKSPACE_AND_KL_TOOLS,
        output_schema="architecture_blueprint.v1",
        decision_authority="interface_contracts_and_file_ownership",
        evidence_requirement="component_map_and_dependency_dag",
        budget_usd=0.35,
        timeout_seconds=120,
        activation_phase=1,
    ),
    "AGENT-45-DATABASE": RoleContract(
        triggers=("sql", "sqlite", "postgres", "mysql", "mongodb", "schema", "database", "acid", "persistence"),
        exclusions=("stateless_cli", "single_file_calculator"),
        required_inputs=("feature_contract", "prompt"),
        allowed_tools=_READ_WORKSPACE_AND_KL_TOOLS,
        output_schema="specialty_brief.v1",
        decision_authority="schema_constraints_and_indexes",
        evidence_requirement="integrity_check_specifications",
        activation_phase=2,
    ),
    "AGENT-46-MIGRATION": RoleContract(
        triggers=("port", "import_modernize", "legacy_rewrite"),
        exclusions=("greenfield_simple", "single_file_calculator"),
        required_inputs=("source_code", "feature_contract"),
        allowed_tools=_READ_WORKSPACE_AND_KL_TOOLS,
        output_schema="specialty_brief.v1",
        decision_authority="preservation_mapping_and_rollback_checkpoints",
        evidence_requirement="source_rule_inventory",
        budget_usd=0.35,
        activation_phase=2,
    ),
    "AGENT-47-DATA-MIGRATION": RoleContract(
        triggers=("etl", "data_migration", "backup_restore", "database_copy", "import_reconcile"),
        exclusions=("greenfield_stateless", "single_file_calculator"),
        required_inputs=("generated_output", "feature_contract"),
        allowed_tools=_READ_WORKSPACE_AND_KL_TOOLS,
        output_schema="specialty_report.v1",
        decision_authority="reconciliation_and_rollback_readiness",
        evidence_requirement="reconciliation_counts_and_reject_log",
        activation_phase=3,
    ),
    "AGENT-48-PLATFORM": RoleContract(
        triggers=("cross_platform", "multi_os", "windows_macos_linux", "electron", "native_lib"),
        exclusions=("single_os_cli", "single_file_calculator"),
        required_inputs=("feature_contract", "prompt"),
        allowed_tools=_READ_WORKSPACE_AND_KL_TOOLS,
        output_schema="specialty_brief.v1",
        decision_authority="os_portability_matrix",
        evidence_requirement="per_os_verification_status",
        activation_phase=2,
    ),
    "AGENT-49-PERFORMANCE": RoleContract(
        triggers=("latency_budget", "throughput", "fps_budget", "memory_budget", "benchmark"),
        exclusions=("single_file_calculator", "no_perf_sla"),
        required_inputs=("generated_output", "feature_contract"),
        allowed_tools=_READ_WORKSPACE_AND_KL_TOOLS,
        output_schema="specialty_report.v1",
        decision_authority="performance_budget_advisory",
        evidence_requirement="measured_baseline_vs_candidate",
        activation_phase=3,
    ),
    "AGENT-50-REVIEWER": RoleContract(
        triggers=("high_complexity", "enterprise_grade", "cross_component_diff"),
        exclusions=("single_file_calculator", "prototype_small"),
        required_inputs=("generated_output", "pod_audit_verdicts"),
        allowed_tools=_READ_WORKSPACE_KL_AND_DIAG_TOOLS,
        output_schema="specialty_report.v1",
        decision_authority="independent_diff_review_gate",
        evidence_requirement="deduplicated_findings_with_file_refs",
        budget_usd=0.30,
        activation_phase=3,
    ),
    "AGENT-51-DOCUMENTATION": RoleContract(
        triggers=("enterprise_grade", "operator_handoff", "complex_api", "runbook_requested"),
        exclusions=("prototype_mvp", "single_file_calculator"),
        required_inputs=("generated_output", "documentation_pack"),
        allowed_tools=_READ_WORKSPACE_AND_KL_TOOLS,
        output_schema="specialty_report.v1",
        decision_authority="documentation_completeness_review",
        evidence_requirement="verified_workflow_and_runbook_refs",
        budget_usd=0.15,
        activation_phase=3,
    ),
    "AGENT-52-ACCESSIBILITY": RoleContract(
        triggers=("accessibility", "wcag", "aria", "screen_reader", "keyboard_nav"),
        exclusions=("cli_only", "single_file_calculator"),
        required_inputs=("feature_contract", "prompt"),
        allowed_tools=_READ_WORKSPACE_AND_KL_TOOLS,
        output_schema="specialty_brief.v1",
        decision_authority="accessibility_compliance_advisory",
        evidence_requirement="keyboard_and_contrast_checks",
        activation_phase=5,
    ),
    "AGENT-53-LOCALIZATION": RoleContract(
        triggers=("i18n", "l10n", "localization", "multi_locale", "rtl", "translation"),
        exclusions=("single_locale_cli", "single_file_calculator"),
        required_inputs=("feature_contract", "prompt"),
        allowed_tools=_READ_WORKSPACE_AND_KL_TOOLS,
        output_schema="specialty_brief.v1",
        decision_authority="locale_and_rtl_advisory",
        evidence_requirement="locale_fixture_coverage",
        activation_phase=5,
    ),
    "AGENT-54-NETWORK": RoleContract(
        triggers=("distributed", "air_gapped", "offline_first", "private_network", "microservices"),
        exclusions=("local_cli", "single_file_calculator"),
        required_inputs=("feature_contract", "prompt"),
        allowed_tools=_READ_WORKSPACE_AND_KL_TOOLS,
        output_schema="specialty_brief.v1",
        decision_authority="network_boundary_specification",
        evidence_requirement="allowed_paths_and_egress_policy",
        activation_phase=5,
    ),
    "AGENT-55-SRE": RoleContract(
        triggers=("long_running_service", "slo", "sla", "high_availability", "monitoring", "alerting"),
        exclusions=("one_shot_cli", "single_file_calculator"),
        required_inputs=("generated_output", "feature_contract"),
        allowed_tools=_READ_WORKSPACE_AND_KL_TOOLS,
        output_schema="specialty_report.v1",
        decision_authority="operational_readiness_advisory",
        evidence_requirement="probes_and_rollback_evidence",
        activation_phase=3,
    ),
    "AGENT-56-PRIVACY": RoleContract(
        triggers=("pii", "phi", "gdpr", "hipaa", "ccpa", "personal_data", "data_retention"),
        exclusions=("no_personal_data", "single_file_calculator"),
        required_inputs=("feature_contract", "prompt"),
        allowed_tools=_READ_WORKSPACE_AND_KL_TOOLS,
        output_schema="specialty_brief.v1",
        decision_authority="privacy_redaction_gate",
        evidence_requirement="data_flow_and_redaction_verification",
        activation_phase=5,
    ),
    "AGENT-57-GAME": RoleContract(
        triggers=("game", "simulation", "tactical", "strategy_game", "arcade", "physics_loop"),
        exclusions=("business_crud", "cli_only", "single_file_calculator"),
        required_inputs=("feature_contract", "prompt"),
        allowed_tools=_READ_WORKSPACE_AND_KL_TOOLS,
        output_schema="specialty_brief.v1",
        decision_authority="simulation_rules_and_replay_invariants",
        evidence_requirement="deterministic_replay_cases",
        activation_phase=5,
    ),
    "AGENT-58-MOBILE": RoleContract(
        triggers=("mobile", "ios", "android", "react_native", "flutter", "touch_ui"),
        exclusions=("desktop_cli", "single_file_calculator"),
        required_inputs=("feature_contract", "prompt"),
        allowed_tools=_READ_WORKSPACE_AND_KL_TOOLS,
        output_schema="specialty_brief.v1",
        decision_authority="mobile_lifecycle_advisory",
        evidence_requirement="touch_and_lifecycle_checklist",
        activation_phase=5,
    ),
    "AGENT-59-INTEGRATION": RoleContract(
        triggers=("webhook", "third_party_api", "message_queue", "kafka", "sqs", "stripe", "external_system"),
        exclusions=("standalone_cli", "single_file_calculator"),
        required_inputs=("feature_contract", "prompt"),
        allowed_tools=_READ_WORKSPACE_AND_KL_TOOLS,
        output_schema="specialty_brief.v1",
        decision_authority="integration_contract_and_idempotency",
        evidence_requirement="mock_outage_and_retry_checks",
        activation_phase=5,
    ),
    "AGENT-60-VALIDATOR": RoleContract(
        triggers=("multi_component", "full_v1", "enterprise_grade", "port", "import_modernize"),
        exclusions=("single_file_prototype", "analyze_only"),
        required_inputs=("feature_contract", "generated_output", "runtime_qc_report"),
        allowed_tools=_READ_WORKSPACE_KL_AND_DIAG_TOOLS,
        output_schema="requirement_validation_report.v1",
        decision_authority="independent_requirement_acceptance_gate",
        evidence_requirement="digest_bound_requirement_matrix",
        budget_usd=0.25,
        timeout_seconds=90,
        activation_phase=1,
    ),
    "AGENT-61-PODE-MGR": RoleContract(
        triggers=("legacy_source_detected",),
        exclusions=("modern_only_source", "c_to_rust_control"),
        required_inputs=("source_code",),
        allowed_tools=_READ_WORKSPACE_AND_KL_TOOLS,
        output_schema="pod_e_legacy_analysis.v1",
        decision_authority="legacy_dialect_routing_only",
        evidence_requirement="dialect_inventory_and_boundaries",
        activation_phase=4,
        reversible_flag="POD_E_LEGACY_ANALYSIS_ENABLED",
    ),
    "AGENT-62-PODE-AUDIT": RoleContract(
        triggers=("legacy_source_detected",),
        exclusions=("modern_only_source", "c_to_rust_control"),
        required_inputs=("source_code", "pod_e_findings"),
        allowed_tools=_READ_WORKSPACE_AND_KL_TOOLS,
        output_schema="pod_e_audit.v1",
        decision_authority="legacy_traceability_review",
        evidence_requirement="rule_to_test_traceability_matrix",
        activation_phase=4,
        reversible_flag="POD_E_LEGACY_ANALYSIS_ENABLED",
    ),
    "AGENT-63-COBOL": RoleContract(
        triggers=("cobol",),
        exclusions=("modern_only_source",),
        required_inputs=("source_code",),
        allowed_tools=_READ_WORKSPACE_TOOLS,
        output_schema="legacy_dialect_analysis.v1",
        decision_authority="read_only_discovery",
        evidence_requirement="unsupported_construct_and_fixture_report",
        activation_phase=4,
        reversible_flag="POD_E_LEGACY_ANALYSIS_ENABLED",
    ),
    "AGENT-64-FORTRAN": RoleContract(
        triggers=("fortran",),
        exclusions=("modern_only_source",),
        required_inputs=("source_code",),
        allowed_tools=_READ_WORKSPACE_TOOLS,
        output_schema="legacy_dialect_analysis.v1",
        decision_authority="read_only_discovery",
        evidence_requirement="numeric_precision_and_fixture_report",
        activation_phase=4,
        reversible_flag="POD_E_LEGACY_ANALYSIS_ENABLED",
    ),
    "AGENT-65-VB": RoleContract(
        triggers=("vb",),
        exclusions=("modern_only_source",),
        required_inputs=("source_code",),
        allowed_tools=_READ_WORKSPACE_TOOLS,
        output_schema="legacy_dialect_analysis.v1",
        decision_authority="read_only_discovery",
        evidence_requirement="event_and_com_dependency_report",
        activation_phase=4,
        reversible_flag="POD_E_LEGACY_ANALYSIS_ENABLED",
    ),
    "AGENT-66-PASCAL": RoleContract(
        triggers=("pascal",),
        exclusions=("modern_only_source",),
        required_inputs=("source_code",),
        allowed_tools=_READ_WORKSPACE_TOOLS,
        output_schema="legacy_dialect_analysis.v1",
        decision_authority="read_only_discovery",
        evidence_requirement="unit_map_and_behavior_report",
        activation_phase=4,
        reversible_flag="POD_E_LEGACY_ANALYSIS_ENABLED",
    ),
    "AGENT-67-RPG": RoleContract(
        triggers=("rpg",),
        exclusions=("modern_only_source",),
        required_inputs=("source_code",),
        allowed_tools=_READ_WORKSPACE_TOOLS,
        output_schema="legacy_dialect_analysis.v1",
        decision_authority="read_only_discovery",
        evidence_requirement="record_layout_and_indicator_report",
        activation_phase=4,
        reversible_flag="POD_E_LEGACY_ANALYSIS_ENABLED",
    ),
    "AGENT-68-ASSEMBLY": RoleContract(
        triggers=("assembly",),
        exclusions=("modern_only_source",),
        required_inputs=("source_code",),
        allowed_tools=_READ_WORKSPACE_TOOLS,
        output_schema="legacy_dialect_analysis.v1",
        decision_authority="read_only_discovery",
        evidence_requirement="register_flag_and_memory_report",
        activation_phase=4,
        reversible_flag="POD_E_LEGACY_ANALYSIS_ENABLED",
    ),
    "AGENT-69-ADA": RoleContract(
        triggers=("ada",),
        exclusions=("modern_only_source",),
        required_inputs=("source_code",),
        allowed_tools=_READ_WORKSPACE_TOOLS,
        output_schema="legacy_dialect_analysis.v1",
        decision_authority="read_only_discovery",
        evidence_requirement="range_and_tasking_semantics_report",
        activation_phase=4,
        reversible_flag="POD_E_LEGACY_ANALYSIS_ENABLED",
    ),
    "AGENT-70-MAINFRAME": RoleContract(
        triggers=("mainframe",),
        exclusions=("modern_only_source",),
        required_inputs=("source_code",),
        allowed_tools=_READ_WORKSPACE_TOOLS,
        output_schema="legacy_dialect_analysis.v1",
        decision_authority="read_only_discovery",
        evidence_requirement="job_sequence_and_dataset_report",
        activation_phase=4,
        reversible_flag="POD_E_LEGACY_ANALYSIS_ENABLED",
    ),
}


LANGUAGE_ALIASES: Final[dict[str, str]] = {
    "js": "javascript",
    "javascript": "javascript",
    "typescript": "javascript",
    "ts": "javascript",
    "py": "python",
    "python": "python",
    "rb": "ruby",
    "ruby": "ruby",
    "php": "php",
    "go": "go",
    "golang": "go",
    "c": "c",
    "c++": "cpp",
    "cpp": "cpp",
    "cc": "cpp",
    "rust": "rust",
    "zig": "zig",
    "java": "java",
    "c#": "csharp",
    "csharp": "csharp",
    "scala": "scala",
    "kotlin": "kotlin",
    "matlab": "matlab",
    "r": "r",
    "julia": "julia",
    "mathematica": "mathematica",
    "haskell": "haskell",
    "hs": "haskell",
    "ocaml": "ocaml",
    "ml": "ocaml",
}


def normalize_language(value: str | None) -> str:
    if not value:
        return ""
    normalized = value.strip().lower()
    normalized = normalized.replace(" ", "")
    return LANGUAGE_ALIASES.get(normalized, normalized)
