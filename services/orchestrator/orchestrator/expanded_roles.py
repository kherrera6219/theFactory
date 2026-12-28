"""expanded_roles.py — Deterministic activation & execution for the 43 -> 70 expanded roster.

Implements Phases 0-5 of ``docs/EXPANDED_AGENT_ROSTER_PLAN.md`` as a facade over:
- ``expanded_roles_contracts.py``: contracts, dialect patterns, and trigger regexes.
- ``expanded_roles_execution.py``: Pod E analysis, pre-build briefs, digest-bound
  requirement validation (``AGENT-60-VALIDATOR``), and post-build verification roles.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from .expanded_roles_contracts import (
    _SIMPLE_CALC_RE,
    _TRIGGER_REGEXES,
    EXPANDED_ROLE_IDS,
    POD_E_ANALYST_BY_DIALECT,
    POSTBUILD_ROLE_IDS,
    PREBUILD_SPECIALTY_ROLE_IDS,
    ROLE_CONTRACTS,
    _corpus_text,
    detect_legacy_source_dialects,
    validate_role_contract_output,
    validate_role_contract_preconditions,
)
from .expanded_roles_execution import (
    _iter_output_files,  # noqa: F401  (re-exported for callers/tests)
    compute_artifact_digest,
    format_expanded_briefs_for_prompt,
    generate_prebuild_specialty_briefs,
    run_independent_requirement_validation,
    run_pod_e_legacy_analysis,
    run_postbuild_verification_roles,
)


def _plan_analyze_only(
    *,
    prompt: str,
    source_code: str,
    file_paths: list[str] | None,
    pod_e_enabled: bool,
) -> dict[str, Any]:
    selected_set: set[str] = set()
    reasons: dict[str, str] = {}
    dialects: list[str] = []
    if pod_e_enabled:
        dialects = detect_legacy_source_dialects(
            source_code=source_code, file_paths=file_paths, prompt=prompt
        )
        if dialects:
            selected_set.update({"AGENT-61-PODE-MGR", "AGENT-62-PODE-AUDIT"})
            reasons["AGENT-61-PODE-MGR"] = f"legacy_dialects_detected:{','.join(dialects)}"
            reasons["AGENT-62-PODE-AUDIT"] = f"legacy_traceability:{','.join(dialects)}"
            for d in dialects:
                aid = POD_E_ANALYST_BY_DIALECT[d]
                selected_set.add(aid)
                reasons[aid] = f"legacy_dialect:{d}"
    ordered_sel = [rid for rid in EXPANDED_ROLE_IDS if rid in selected_set]
    analyze_skipped = {rid: "analyze_only_exclusion" for rid in EXPANDED_ROLE_IDS if rid not in selected_set}
    return {
        "schema_version": "expanded_role_plan.v1",
        "enabled": True,
        "selected_roles": ordered_sel,
        "activation_reasons": reasons,
        "skipped_roles": analyze_skipped,
        "pod_e_dialects": dialects,
        "decided_at": datetime.now(UTC).isoformat(),
    }


def _apply_pod_e_selection(
    *,
    selected: dict[str, str],
    skipped: dict[str, str],
    prompt: str,
    source_code: str,
    file_paths: list[str] | None,
    pod_e_enabled: bool,
) -> list[str]:
    pod_e_dialects = (
        detect_legacy_source_dialects(source_code=source_code, file_paths=file_paths, prompt=prompt)
        if pod_e_enabled
        else []
    )
    if not pod_e_dialects:
        reason = "pod_e_disabled" if not pod_e_enabled else "no_legacy_dialects_detected"
        skipped["AGENT-61-PODE-MGR"] = reason
        skipped["AGENT-62-PODE-AUDIT"] = reason
        for aid in POD_E_ANALYST_BY_DIALECT.values():
            skipped[aid] = reason
        return []
    selected["AGENT-61-PODE-MGR"] = f"legacy_dialects:{','.join(pod_e_dialects)}"
    selected["AGENT-62-PODE-AUDIT"] = f"legacy_traceability:{','.join(pod_e_dialects)}"
    for dialect, aid in POD_E_ANALYST_BY_DIALECT.items():
        if dialect in pod_e_dialects:
            selected[aid] = f"legacy_dialect:{dialect}"
        else:
            skipped[aid] = f"dialect_not_present:{dialect}"
    return pod_e_dialects


def plan_expanded_role_activations(
    *,
    prompt: str,
    mission_type: str = "BUILD_NEW",
    build_tier: str = "full_v1",
    complexity: str = "medium",
    feature_contract: dict[str, Any] | None = None,
    mission_contract: dict[str, Any] | None = None,
    source_code: str = "",
    file_paths: list[str] | None = None,
    expanded_roster_enabled: bool = True,
    pod_e_enabled: bool = True,
) -> dict[str, Any]:
    """Deterministically plan which expanded roles (44..70) activate for a mission.

    Zero LLM tokens. Unselected roles receive no prompt, no tokens, and no worker.
    """
    mtype = str(mission_type or "BUILD_NEW").strip().upper()
    tier = str(build_tier or "full_v1").strip().lower()
    comp = str(complexity or "medium").strip().lower()

    if not expanded_roster_enabled:
        return {
            "schema_version": "expanded_role_plan.v1",
            "enabled": False,
            "selected_roles": [],
            "activation_reasons": {},
            "skipped_roles": {rid: "expanded_roster_disabled" for rid in EXPANDED_ROLE_IDS},
            "pod_e_dialects": [],
            "decided_at": datetime.now(UTC).isoformat(),
        }

    fc = feature_contract if isinstance(feature_contract, dict) else {}
    mc = mission_contract if isinstance(mission_contract, dict) else {}
    deliverables = fc.get("deliverables") or mc.get("deliverables") or []
    slices = fc.get("slices") or []
    criteria = fc.get("acceptance_criteria") or mc.get("acceptance_criteria") or []
    deliv_count = len(deliverables) if isinstance(deliverables, list) else 0
    slice_count = len(slices) if isinstance(slices, list) else 0
    criteria_count = len(criteria) if isinstance(criteria, list) else 0
    corpus = _corpus_text(prompt, fc, mc)

    is_simple_control = (
        mtype == "BUILD_NEW"
        and tier == "prototype_mvp"
        and deliv_count <= 1
        and slice_count <= 1
        and comp in {"low", "medium"}
        and bool(_SIMPLE_CALC_RE.search(prompt or "") or (not _TRIGGER_REGEXES["architecture"].search(corpus)))
    )
    if mtype == "ANALYZE_ONLY":
        return _plan_analyze_only(
            prompt=prompt, source_code=source_code, file_paths=file_paths, pod_e_enabled=pod_e_enabled
        )

    selected: dict[str, str] = {}
    skipped: dict[str, str] = {}

    def _consider(role_id: str, condition: bool, reason: str, skip_reason: str) -> None:
        if condition and not (is_simple_control and role_id != "AGENT-46-MIGRATION"):
            selected[role_id] = reason
        else:
            skipped[role_id] = "simple_single_file_control" if is_simple_control else skip_reason

    needs_architect = (
        deliv_count >= 3
        or slice_count >= 2
        or mtype in {"PORT", "IMPORT_MODERNIZE"}
        or bool(_TRIGGER_REGEXES["architecture"].search(corpus))
        or bool(_TRIGGER_REGEXES["platform"].search(corpus))
        or comp in {"high", "very_high"}
    )
    _consider("AGENT-44-ARCHITECT", needs_architect, "multi_component_or_architecture_change", "single_component_scope")
    needs_validator = (
        "AGENT-44-ARCHITECT" in selected
        or tier in {"full_v1", "enterprise_grade"}
        or mtype in {"PORT", "IMPORT_MODERNIZE"}
        or criteria_count >= 2
    )
    _consider("AGENT-60-VALIDATOR", needs_validator, "independent_requirement_evidence_required", "single_file_prototype_excluded")

    _consider("AGENT-45-DATABASE", bool(_TRIGGER_REGEXES["database"].search(corpus)), "persistent_storage_or_schema_detected", "no_database_scope")
    _consider("AGENT-46-MIGRATION", mtype in {"PORT", "IMPORT_MODERNIZE"} or bool(_TRIGGER_REGEXES["migration"].search(corpus)), f"migration_mission:{mtype.lower()}", "greenfield_no_migration")
    _consider("AGENT-48-PLATFORM", bool(_TRIGGER_REGEXES["platform"].search(corpus)), "cross_platform_or_os_portability_detected", "single_runtime_target")

    _consider("AGENT-47-DATA-MIGRATION", bool(_TRIGGER_REGEXES["data_migration"].search(corpus)), "historical_data_migration_or_reconciliation_detected", "no_data_migration_scope")
    _consider("AGENT-49-PERFORMANCE", bool(_TRIGGER_REGEXES["performance"].search(corpus)), "explicit_performance_or_frame_budget_detected", "no_explicit_perf_budget")
    _consider("AGENT-50-REVIEWER", tier == "enterprise_grade" or comp in {"high", "very_high"} or deliv_count >= 4, "high_risk_or_cross_component_diff", "below_review_threshold")
    _consider("AGENT-51-DOCUMENTATION", tier == "enterprise_grade" or bool(_TRIGGER_REGEXES["documentation"].search(corpus)), "enterprise_or_operator_handoff_docs", "routine_docs_pack_sufficient")
    _consider("AGENT-55-SRE", tier == "enterprise_grade" or bool(_TRIGGER_REGEXES["sre"].search(corpus)), "service_reliability_or_slo_scope", "no_sre_service_scope")

    _consider("AGENT-52-ACCESSIBILITY", bool(_TRIGGER_REGEXES["accessibility"].search(corpus)), "accessibility_wcag_scope_detected", "no_accessibility_trigger")
    _consider("AGENT-53-LOCALIZATION", bool(_TRIGGER_REGEXES["localization"].search(corpus)), "multi_locale_or_rtl_scope_detected", "single_locale_default")
    _consider("AGENT-54-NETWORK", bool(_TRIGGER_REGEXES["network"].search(corpus)), "distributed_or_disconnected_network_scope", "no_network_boundary_trigger")
    _consider("AGENT-56-PRIVACY", bool(_TRIGGER_REGEXES["privacy"].search(corpus)), "personal_or_regulated_data_scope", "no_privacy_data_trigger")
    _consider("AGENT-57-GAME", bool(_TRIGGER_REGEXES["game"].search(corpus)), "interactive_game_or_simulation_scope", "non_game_workload")
    _consider("AGENT-58-MOBILE", bool(_TRIGGER_REGEXES["mobile"].search(corpus)), "mobile_target_scope_detected", "non_mobile_target")
    _consider("AGENT-59-INTEGRATION", bool(_TRIGGER_REGEXES["integration"].search(corpus)), "external_api_webhook_or_queue_scope", "no_external_integration_trigger")

    pod_e_dialects = _apply_pod_e_selection(
        selected=selected, skipped=skipped, prompt=prompt, source_code=source_code,
        file_paths=file_paths, pod_e_enabled=pod_e_enabled,
    )
    ordered_selected = [rid for rid in EXPANDED_ROLE_IDS if rid in selected]
    return {
        "schema_version": "expanded_role_plan.v1",
        "enabled": True,
        "selected_roles": ordered_selected,
        "activation_reasons": selected,
        "skipped_roles": skipped,
        "pod_e_dialects": pod_e_dialects,
        "is_simple_control": is_simple_control,
        "decided_at": datetime.now(UTC).isoformat(),
    }


__all__ = [
    "EXPANDED_ROLE_IDS",
    "POD_E_ANALYST_BY_DIALECT",
    "POSTBUILD_ROLE_IDS",
    "PREBUILD_SPECIALTY_ROLE_IDS",
    "ROLE_CONTRACTS",
    "compute_artifact_digest",
    "detect_legacy_source_dialects",
    "format_expanded_briefs_for_prompt",
    "generate_prebuild_specialty_briefs",
    "plan_expanded_role_activations",
    "run_independent_requirement_validation",
    "run_pod_e_legacy_analysis",
    "run_postbuild_verification_roles",
    "validate_role_contract_output",
    "validate_role_contract_preconditions",
]
