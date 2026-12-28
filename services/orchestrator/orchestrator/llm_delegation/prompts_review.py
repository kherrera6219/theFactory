"""Specialist planning, mission-contract, logic-cluster, and pod-standard prompt builders."""

from __future__ import annotations

import json
from typing import Any

from .config import bind_prompt_asset_metadata
from .text import (
    _clean_prompt_with_truncation_notice,
    _clean_text,
    _format_upstream_risks,
    _format_upstream_style,
    _language_context,
    _safe_context_json,
    _string_list,
)


def _build_specialist_prompt(
    *,
    mission_context: dict[str, Any],
    specialist_agent_id: str,
    pod_manager_agent_id: str,
    recommended_provider: str,
    recommended_model: str,
) -> str:
    language = str(mission_context.get("requested_target_language") or "").strip().lower()
    risk_context = _format_upstream_risks(mission_context)
    style_context = _format_upstream_style(mission_context)
    feature = mission_context.get("feature_contract")
    contract = mission_context.get("mission_contract")
    feature = feature if isinstance(feature, dict) else {}
    contract = contract if isinstance(contract, dict) else {}
    title = _clean_text(feature.get("title") or contract.get("title") or "", max_length=120)
    summary = _clean_text(
        feature.get("summary") or contract.get("contract_summary") or "",
        max_length=400,
    )
    criteria = _string_list(
        feature.get("acceptance_criteria") or contract.get("acceptance_criteria"),
        limit=6,
        max_length=160,
    )
    criteria_block = "\n".join(f"  - {item}" for item in criteria) or "  - (none listed)"
    from ..expanded_roles import format_expanded_briefs_for_prompt
    from ..experience_design import format_experience_briefs_for_prompt
    from ..security_engineering import format_security_spec_for_prompt
    from ..standards_research import format_standards_dossier_for_prompt

    standards_block = format_standards_dossier_for_prompt(
        mission_context.get("standards_dossier")
        if isinstance(mission_context.get("standards_dossier"), dict)
        else None
    )
    security_block = format_security_spec_for_prompt(
        mission_context.get("security_architecture_spec")
        if isinstance(mission_context.get("security_architecture_spec"), dict)
        else None
    )
    experience_block = format_experience_briefs_for_prompt(
        mission_context.get("visual_design_brief")
        if isinstance(mission_context.get("visual_design_brief"), dict)
        else None,
        mission_context.get("audio_design_brief")
        if isinstance(mission_context.get("audio_design_brief"), dict)
        else None,
    )
    expanded_block = format_expanded_briefs_for_prompt(mission_context)
    return (
        f"You are {specialist_agent_id}, delegated by {pod_manager_agent_id}.\n"
        f"Recommended model route: {recommended_provider}/{recommended_model}\n"
        f"{_language_context(language)}"
        f"{risk_context}{style_context}"
        f"{standards_block}"
        f"{security_block}"
        f"{experience_block}"
        f"{expanded_block}"
        "Plan the implementation of THIS mission's deliverable. Do not plan "
        "Refined-IR extraction, LogicNode fusion, PEP-theory work, or async "
        "framework design unless the operator request is about those things.\n"
        "Return only JSON with keys: plan_summary, deliverables, risk_notes.\n"
        "plan_summary must name the artifact and the concrete build steps.\n"
        "deliverables must be files or behaviours from the contract, not "
        "audit paperwork.\n"
        f"Mission title: {title or '(untitled)'}\n"
        f"Mission summary: {summary or '(none)'}\n"
        f"Acceptance criteria:\n{criteria_block}\n"
        "Mission routing JSON:\n"
        f"{_safe_context_json(mission_context)}"
    )


def _build_mission_contract_prompt(
    *,
    mission_context: dict[str, Any],
    prompt: str,
    mission_type: str,
    output_mode: str,
    requested_target_language: str | None,
    ceo_delegation: dict[str, Any],
    recommended_provider: str,
    recommended_model: str,
) -> str:
    bind_prompt_asset_metadata("ceo_mission_contract.v1")
    safe_prompt, _prompt_truncated, _orig_chars = _clean_prompt_with_truncation_notice(
        prompt, max_length=64_000
    )
    if _prompt_truncated:
        safe_prompt += (
            f"\n\n[NOTE: Specification truncated from {_orig_chars} to 64000 chars; "
            "flag any missing trailing section in risk_notes.]"
        )
    safe_mission_type = _clean_text(mission_type or "BUILD_NEW", max_length=48).upper()
    safe_output_mode = _clean_text(output_mode or "FULL_BUILD", max_length=48).upper()
    safe_language = _clean_text(requested_target_language or "auto", max_length=32).lower()
    safe_delegation = json.dumps(
        {
            "pod_manager_agent_id": ceo_delegation.get("pod_manager_agent_id"),
            "specialist_agent_id": ceo_delegation.get("specialist_agent_id"),
            "rationale": ceo_delegation.get("rationale"),
            "source": ceo_delegation.get("source"),
        },
        sort_keys=True,
    )
    delegation_rationale = _clean_text(ceo_delegation.get("rationale", ""), max_length=280)
    risk_context = _format_upstream_risks(mission_context)
    feature_contract = mission_context.get("feature_contract")
    feature_summary = ""
    if isinstance(feature_contract, dict):
        feature_summary = json.dumps(
            {
                "title": feature_contract.get("title"),
                "summary": feature_contract.get("summary"),
                "functional_requirements": feature_contract.get("functional_requirements"),
                "acceptance_criteria": feature_contract.get("acceptance_criteria"),
            },
            sort_keys=True,
        )
    return (
        "You are AGENT-02-CEO. Produce the durable Mission Contract for this mission.\n"
        f"Recommended model route: {recommended_provider}/{recommended_model}\n"
        "Return only JSON. No markdown, prose, or code fences.\n\n"
        f"Mission type: {safe_mission_type}\n"
        f"Output mode: {safe_output_mode}\n"
        f"Requested target language: {safe_language}\n"
        f"CEO delegation JSON: {safe_delegation}\n"
        + (f"CEO delegation rationale: {delegation_rationale}\n" if delegation_rationale else "")
        + (f"PM feature contract JSON: {feature_summary}\n" if feature_summary else "")
        + risk_context
        + f"User prompt: {safe_prompt}\n\n"
        "Required JSON keys:\n"
        "{\n"
        '  "contract_summary": "one sentence describing the requested deliverable",\n'
        '  "mission_type": "BUILD_NEW | IMPORT_MODERNIZE | PORT | DEBUG_REPAIR | ANALYZE_ONLY",\n'
        '  "target_languages": ["language names"],\n'
        '  "output_mode": "FULL_BUILD | ANALYZE_ONLY | PLAN_ONLY | PATCH_PROPOSAL | APPLY_PATCH",\n'
        '  "output_format": "standalone_script | library | service | analysis_report | patch",\n'
        '  "required_domains": ["short domain names"],\n'
        '  "logicnode_requirements": [\n'
        '    {"domain": "domain", "concept": "concept", '
        '"intent": "testable intent", "priority": "HIGH | MEDIUM | LOW"}\n'
        "  ],\n"
        '  "acceptance_criteria": ["testable pass/fail criteria"],\n'
        '  "risk_notes": ["material risks or constraints"]\n'
        "}\n\n"
        "Keep arrays concise. Use 1-12 logicnode requirements and 1-6 acceptance criteria.\n"
        f"Safe mission context: {_safe_context_json(mission_context)}"
    )


def _build_logic_clusters_prompt(
    *,
    mission_context: dict[str, Any],
    mission_contract: dict[str, Any],
    ceo_delegation: dict[str, Any],
    requested_target_language: str | None,
    recommended_provider: str,
    recommended_model: str,
) -> str:
    safe_language = _clean_text(requested_target_language or "auto", max_length=32).lower()
    contract_summary = _clean_text(
        mission_contract.get("contract_summary", "mission"), max_length=500
    )
    required_domains = _string_list(mission_contract.get("required_domains"), limit=10)
    requirements = mission_contract.get("logicnode_requirements")
    safe_requirements = requirements if isinstance(requirements, list) else []
    safe_delegation = json.dumps(
        {
            "pod_manager_agent_id": ceo_delegation.get("pod_manager_agent_id"),
            "specialist_agent_id": ceo_delegation.get("specialist_agent_id"),
        },
        sort_keys=True,
    )
    mission_type = str(
        mission_context.get("mission_type") or mission_contract.get("mission_type") or "BUILD_NEW"
    ).strip().upper()
    cluster_guidance = (
        "Decompose into 1-8 clusters. Rules:\n"
        "  - Each cluster must be ownable by a single pod manager.\n"
        "  - Clusters that can run in parallel should share priority level.\n"
        "  - Dependent clusters must list upstream titles in depends_on.\n"
        "  - DEBUG_REPAIR: one cluster per suspected fault domain.\n"
        "  - PORT: source extraction and target generation are separate clusters.\n"
        "  - SECURITY_HARDEN: include a security_audit cluster.\n"
        "  - REDUCE_DEPENDENCIES: include a dependency_absorption cluster.\n"
    )
    risk_context = _format_upstream_risks(mission_context)
    pack_block = str(mission_context.get("knowledge_pack_block") or "").strip()
    knowledge_note = f"\n{pack_block}\n" if pack_block else ""
    return (
        "You are AGENT-02-CEO. Decompose this mission contract into logic clusters.\n"
        f"Recommended model route: {recommended_provider}/{recommended_model}\n"
        "Return only JSON. No markdown, prose, or code fences.\n\n"
        f"{knowledge_note}"
        f"Mission type: {mission_type}\n"
        f"Requested target language: {safe_language}\n"
        f"Mission summary: {contract_summary}\n"
        f"Required domains: {json.dumps(required_domains)}\n"
        f"CEO delegation JSON: {safe_delegation}\n"
        f"Logicnode requirements JSON: {json.dumps(safe_requirements, sort_keys=True)}\n\n"
        f"{cluster_guidance}\n"
        f"{risk_context}"
        "Required JSON shape:\n"
        "{\n"
        '  "clusters": [\n'
        "    {\n"
        '      "title": "short cluster title",\n'
        '      "domain": "domain",\n'
        '      "priority": "HIGH | MEDIUM | LOW",\n'
        '      "pod_manager_agent_id": "assigned pod manager id",\n'
        '      "specialist_agent_id": "assigned specialist id",\n'
        '      "requirement_refs": ["requirement concept names"],\n'
        '      "depends_on": ["upstream cluster titles"],\n'
        '      "rationale": "why this work is grouped together"\n'
        "    }\n"
        "  ]\n"
        "}\n\n"
        "Keep clusters coarse enough for pod-level ownership.\n"
        f"Safe mission context: {_safe_context_json(mission_context)}"
    )


def _build_pod_group_standard_prompt(
    *,
    pod_name: str,
    pod_manager_agent_id: str,
    mission_id: str,
    logicnodes: list[dict[str, Any]],
    mission_contract: dict[str, Any],
    recommended_provider: str,
    recommended_model: str,
    source_code: str | None = None,
) -> str:
    bind_prompt_asset_metadata("pod_group_standard.v1")
    safe_nodes = [
        _clean_text(json.dumps(record, sort_keys=True), max_length=420)
        for record in logicnodes[:40]
        if isinstance(record, dict)
    ]
    contract_summary = _clean_text(
        mission_contract.get("contract_summary", "mission"), max_length=320
    )
    source_line_count = len([line for line in str(source_code or "").splitlines() if line.strip()])
    return (
        f"You are {pod_manager_agent_id}, the sub-manager for {pod_name}.\n"
        f"Recommended model route: {recommended_provider}/{recommended_model}\n"
        "Consolidate specialist LogicNodes into a canonical pod group standard.\n"
        "Deduplicate semantically equivalent nodes across languages and preserve source ids.\n"
        "Call out thin coverage when the canonical standard is too small for the source scope.\n"
        "Return only JSON. No markdown, prose, or code fences.\n\n"
        f"Mission id: {_clean_text(mission_id, max_length=96)}\n"
        f"Mission summary: {contract_summary}\n"
        f"Approximate source line count: {source_line_count}\n"
        f"LogicNodes JSON lines:\n{chr(10).join(safe_nodes) or '- none'}\n\n"
        "Required JSON shape:\n"
        "{\n"
        '  "canonical_logicnodes": [\n'
        "    {\n"
        '      "domain": "domain",\n'
        '      "concept": "canonical concept",\n'
        '      "intent": "canonical intent",\n'
        '      "source_node_ids": ["source logicnode ids"],\n'
        '      "languages": ["languages represented"],\n'
        '      "confidence": 0.0\n'
        "    }\n"
        "  ],\n"
        '  "eliminated_duplicates": 0,\n'
        '  "summary": "one sentence"\n'
        "}\n"
    )
