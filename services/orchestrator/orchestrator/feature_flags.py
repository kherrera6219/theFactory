"""Centralized read/inspect registry for boolean, enum/mode, and security feature flags."""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime
from typing import Any

from .settings import Settings, load_settings

_FLAG_METADATA: dict[str, tuple[str, str]] = {
    "auto_transition_enabled": ("lifecycle", "Automatically advance queued missions through pipeline states."),
    "langgraph_enabled": ("lifecycle", "Use LangGraph execution engine instead of Mission Flow v2."),
    "langgraph_fail_open": ("enforcement", "Allow LangGraph errors to fall back to legacy flow."),
    "mission_flow_v2_enabled": ("lifecycle", "Enable Mission Flow v2 staged orchestration pipeline."),
    "event_driven_control_plane_enabled": ("lifecycle", "Enable event-driven control plane dispatch."),
    "port_two_phase_enabled": ("lifecycle", "Enable two-phase port execution and verification."),
    "pm_auto_accept_defaults_enabled": ("lifecycle", "Allow PM intake to auto-accept low-risk defaults."),
    "rqca_agent_enabled": ("qc", "Run runtime QC agent verification on generated outputs."),
    "rqca_enforcement_enabled": ("enforcement", "Block delivery when RQCA runtime QC fails."),
    "visual_qc_enabled": ("qc", "Run headless browser visual and Web Audio QC checks."),
    "visual_qc_enforcement_enabled": ("enforcement", "Block delivery when visual QC fails."),
    "audio_design_enabled": ("features", "Enable procedural Web Audio design specialist."),
    "mission_equivalence_enforcement_enabled": ("enforcement", "Block delivery when equivalence verification fails."),
    "mission_equivalence_python_execution_enabled": ("qc", "Execute Python equivalence probes inside sandbox."),
    "mission_equivalence_contract_oracle_enabled": ("qc", "Enable contract-oracle equivalence verification."),
    "mission_behavioural_enforcement_enabled": ("enforcement", "Block delivery on behavioural evidence failures."),
    "mission_security_compliance_enforcement_enabled": ("enforcement", "Block delivery on security compliance failures."),
    "security_engineering_enabled": ("security", "Run pre-build security specs and static audits."),
    "security_qc_enforcement_enabled": ("enforcement", "Block delivery when security QC fails."),
    "llm_safety_block_enabled": ("enforcement", "Block outbound LLM prompts on safety policy violations."),
    "requirement_validation_enforcement_enabled": ("enforcement", "Block delivery when requirement validation fails."),
    "provider_preflight_required": ("enforcement", "Fail closed when LLM provider preflight checks fail."),
    "tenant_isolation_enabled": ("security", "Enforce strict fail-closed tenant ABAC isolation on missions and compliance routes."),
    "standards_research_enabled": ("features", "Generate domain standards dossiers prior to build."),
    "standards_web_research_enabled": ("features", "Allow external web lookup during standards research."),
    "documentation_pack_enabled": ("features", "Generate tier-matched documentation packs on delivery."),
    "expanded_roster_enabled": ("features", "Activate full 70-agent expanded role roster."),
    "pod_e_legacy_analysis_enabled": ("features", "Enable read-only Pod E legacy codebase analysis."),
    "expanded_roles_llm_enabled": ("features", "Allow LLM calls for expanded support roles."),
    "testdata_agent_enabled": ("features", "Generate boundary test vectors during verification."),
    "depabs_execution_enabled": ("features", "Execute dependency hygiene/absorption checks."),
    "agent_scaling_enabled": ("scaling", "Enable dynamic horizontal agent partitioning."),
    "sandbox_vendored_test_images_enabled": ("sandbox", "Prefer local vendored language test sandbox images."),
    "qdrant_enabled": ("storage", "Enable Qdrant vector database integration."),
    "milvus_enabled": ("storage", "Enable Milvus vector database fallback integration."),
    "neo4j_enabled": ("storage", "Enable Neo4j graph database integration."),
    "object_storage_enabled": ("storage", "Enable SeaweedFS/S3 object storage integration."),
    "object_storage_legal_hold_on_fail": ("compliance", "Apply legal hold on failed mission audit artifacts."),
    "object_storage_require_tls": ("security", "Require TLS for object storage connections."),
    "knowledge_refresh_enabled": ("knowledge", "Enable periodic background Knowledge Lake refresh."),
    "knowledge_packs_enabled": ("knowledge", "Enable governed Knowledge Lake pack ingestion & retrieval."),
    "protocol_bus_consumer_enabled": ("messaging", "Consume Protocol Bus envelopes in the orchestrator."),
    "local_git_binding_enabled": ("features", "Allow opt-in read-only local host Git mirror binding and branch push."),
    "sprint_board_enabled": ("features", "Enable opt-in CEO/PM multi-mission Sprint Board workflows."),
    "git_worktree_squads_enabled": ("features", "Enable isolated git worktree checkouts for parallel sprint missions."),
    "merge_queue_enabled": ("features", "Enable AGENT-07-VC automated rebase and preservation-gate merge queue."),
    "merge_queue_auto_enqueue_enabled": ("features", "Automatically enqueue verified sprint missions into the merge queue."),
    "dep_cache_shared_by_manifest_enabled": ("sandbox", "Share provisioned dependency caches across worktrees by manifest digest."),
    "multi_department_epics_enabled": ("features", "Enable contract-locked multi-department full-stack Epic orchestration."),
    "epic_compose_e2e_enabled": ("qc", "Run multi-service sandbox_compose end-to-end verification on full-stack Epics."),
    "mission_inline_diff_review_enabled": ("features", "Enable CTO inline PR diff review and surgical revision requests."),
    "preview_inspector_recorder_enabled": ("features", "Enable Live Preview DOM element picker and visual workflow recorder."),
    "agent_tools_edit_hunks_enabled": ("features", "Offer workspace.edit_hunks to roles listed in AGENT_HARNESS_ENABLED_ROLES."),
    "workspace_indexer_treesitter_enabled": ("features", "Use tree-sitter for indexing where a grammar package is installed (none ship by default), else AST/regex."),
    "agent_tools_sandbox_diagnostics_enabled": ("sandbox", "Offer sandbox.diagnostics to roles listed in AGENT_HARNESS_ENABLED_ROLES."),
    "project_deepwiki_enabled": ("features", "Enable local commit-pinned Engineering DeepWiki and Pod E Business-Rule Atlas."),
    "deepwiki_llm_summaries_enabled": ("features", "Reserved for LLM summaries of DeepWiki pages. Has no effect yet."),
    "repo_agent_rules_ingestion_enabled": ("security", "Detect and stage sanitized target-repo AGENTS.md/CLAUDE.md rules for approval."),
    "postmortem_playbook_drafts_enabled": ("knowledge", "Distill recurring repairs and CTO review patterns into staged project playbooks."),
    "nightshift_scheduler_enabled": ("lifecycle", "Enable opt-in CFO-capped Night Shift background maintenance scheduler."),
    "nightshift_yield_to_active_missions": ("lifecycle", "Pause Night Shift maintenance runs whenever daytime missions are active."),
    "object_storage_local_fallback_enabled": ("storage", "Allow local filesystem artifact offload when SeaweedFS/S3 is disabled."),
}

_MODE_FLAG_SPECS: tuple[tuple[str, str, str, str], ...] = (
    ("environment", "security", "development", "Deployment environment (development, staging, production)."),
    ("agent_service_key_mode", "security", "shared", "Agent key isolation mode (shared or strict)."),
    ("mission_fallback_policy", "enforcement", "auto", "Fallback LLM policy on degraded output (auto, block, warn, allow)."),
    ("research_mode", "security", "offline", "External research egress policy (offline, restricted, standard, enterprise)."),
    ("topology_mode", "lifecycle", "condensed", "Worker topology mode (condensed, dedicated, full-dedicated)."),
    ("langgraph_checkpointer", "lifecycle", "none", "LangGraph checkpoint backend (none, memory, postgres)."),
    ("knowledge_embedding_provider", "knowledge", "gemini", "Embedding backend for Knowledge Lake vectors."),
    ("agent_harness_enabled_roles", "features", "", "Comma-separated roles enabled for multi-turn AgentHarness."),
    ("nightshift_default_routing_mode", "features", "tier4_economy", "Default LLM routing mode for Night Shift maintenance runs (local_ollama, tier4_economy, tiered_standard)."),
)


def _infer_category(name: str) -> str:
    if "enforcement" in name or name.endswith("_required"):
        return "enforcement"
    if "security" in name or "tls" in name or "safety" in name or "tenant" in name:
        return "security"
    if name.startswith(("qdrant_", "milvus_", "neo4j_", "object_storage_")):
        return "storage"
    if name.startswith("knowledge_"):
        return "knowledge"
    if "qc" in name:
        return "qc"
    return "features"


def _iter_bool_flag_fields() -> list[dataclasses.Field[Any]]:
    out: list[dataclasses.Field[Any]] = []
    for f in dataclasses.fields(Settings):
        if isinstance(f.default, bool):
            out.append(f)
    return out


def _build_mode_flags(active_settings: Settings) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for name, category, default, description in _MODE_FLAG_SPECS:
        value = str(getattr(active_settings, name, default) or "")
        items.append(
            {
                "name": name,
                "env_var": name.upper(),
                "category": category,
                "description": description,
                "default": default,
                "value": value,
                "type": "mode",
            }
        )
    items.sort(key=lambda item: (str(item["category"]), str(item["name"])))
    return items


def _security_posture_summary(active_settings: Settings) -> dict[str, Any]:
    return {
        "environment": str(getattr(active_settings, "environment", "development")),
        "agent_service_key_mode": str(getattr(active_settings, "agent_service_key_mode", "shared")),
        "tenant_isolation_enabled": bool(getattr(active_settings, "tenant_isolation_enabled", False)),
        "llm_safety_block_enabled": bool(getattr(active_settings, "llm_safety_block_enabled", False)),
        "rqca_enforcement_enabled": bool(getattr(active_settings, "rqca_enforcement_enabled", True)),
        "security_qc_enforcement_enabled": bool(getattr(active_settings, "security_qc_enforcement_enabled", False)),
        "mission_security_compliance_enforcement_enabled": bool(
            getattr(active_settings, "mission_security_compliance_enforcement_enabled", True)
        ),
        "sandbox_runner_api_key_configured": bool(
            str(getattr(active_settings, "sandbox_runner_api_key", "") or "").strip()
        ),
        "research_mode": str(getattr(active_settings, "research_mode", "offline")),
    }


def list_feature_flags(settings: Settings | None = None) -> dict[str, Any]:
    """Return all boolean, enum/mode, and security flags with metadata and live values."""
    active_settings = settings if settings is not None else load_settings()
    flags: list[dict[str, Any]] = []
    for field_info in _iter_bool_flag_fields():
        name = field_info.name
        meta = _FLAG_METADATA.get(name)
        category = meta[0] if meta else _infer_category(name)
        description = meta[1] if meta else f"Boolean setting {name}."
        enabled = bool(getattr(active_settings, name, field_info.default))
        flags.append(
            {
                "name": name,
                "env_var": name.upper(),
                "category": category,
                "description": description,
                "default": bool(field_info.default),
                "enabled": enabled,
            }
        )
    flags.sort(key=lambda item: (str(item["category"]), str(item["name"])))
    mode_flags = _build_mode_flags(active_settings)
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "total_flags": len(flags),
        "enabled_count": sum(1 for item in flags if item["enabled"]),
        "enforcement_count": sum(1 for item in flags if item["category"] == "enforcement"),
        "security_flag_count": sum(1 for item in flags if item["category"] == "security"),
        "flags": flags,
        "mode_flags": mode_flags,
        "security_posture": _security_posture_summary(active_settings),
    }


def get_feature_flag(settings: Settings, name: str) -> dict[str, Any] | None:
    """Return metadata and live state for a single boolean or mode flag by name."""
    target = str(name or "").strip().lower()
    if not target:
        return None
    snapshot = list_feature_flags(settings)
    for item in (*snapshot["flags"], *snapshot["mode_flags"]):
        if item["name"] == target or item["env_var"].lower() == target:
            return dict(item)
    return None


__all__ = ["get_feature_flag", "list_feature_flags"]
