"""Centralized read/inspect registry for boolean feature and enforcement flags."""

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
}


def _infer_category(name: str) -> str:
    if "enforcement" in name or name.endswith("_required"):
        return "enforcement"
    if "security" in name or "tls" in name or "safety" in name:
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


def list_feature_flags(settings: Settings | None = None) -> dict[str, Any]:
    """Return all boolean feature and enforcement flags with metadata and live values."""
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
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "total_flags": len(flags),
        "enabled_count": sum(1 for item in flags if item["enabled"]),
        "enforcement_count": sum(1 for item in flags if item["category"] == "enforcement"),
        "flags": flags,
    }


def get_feature_flag(settings: Settings, name: str) -> dict[str, Any] | None:
    """Return metadata and live state for a single boolean flag by name."""
    target = str(name or "").strip().lower()
    if not target:
        return None
    for item in list_feature_flags(settings)["flags"]:
        if item["name"] == target or item["env_var"].lower() == target:
            return dict(item)
    return None


__all__ = ["get_feature_flag", "list_feature_flags"]
