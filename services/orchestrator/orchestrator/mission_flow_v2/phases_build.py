"""Mission Flow v2 build-phase drivers: pod/specialist assignment, planning, codegen, and packaging.

Cohesive helper submodules:
- ``build_planning_helpers``: pod/specialist delegation, Alpha/Delta bus
                              emissions, and specialist scaling.
- ``build_prebuild_helpers``: HW target profiles, standards/security/experience
                              dossiers, Pod E legacy discovery, and expanded
                              role specialty briefs.
- ``build_codegen_helpers`` : Knowledge Lake / AIM grounding, single-shot
                              specialist codegen, outcome recording, and empty-
                              output mission failure handling.
- ``build_wave_gates``      : incremental wave-boundary TypeScript compile gate.
- ``build_sliced_codegen``  : topological sliced specialist codegen with
                              parallel per-file recovery.
- ``build_merge_helpers``   : pod group standard + audit verdict production,
                              blocked delivery quarantine, and verified build-
                              artifact disk export.

All previously exported symbols and test monkeypatch targets remain available
on this module and are resolved dynamically by the helper submodules.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from .. import build_artifacts as build_artifact_support  # noqa: F401
from .. import knowledge_lake  # noqa: F401
from ..agent_scaling import (  # noqa: F401
    compute_scaling_decision,
    embed_scaling_decision,
    is_scalable_agent,
)
from ..llm_delegation import (  # noqa: F401
    generate_pod_audit_verdict,
)
from ..mission_flow import (  # noqa: F401
    CEO_AGENT_ID,
    POD_MANAGER_BY_LANGUAGE,
    append_chain_event,
    normalize_language,
    resolve_pod_manager_agent_id,
    resolve_specialist_agent_id,
    with_chain_defaults,
)
from ..models import MissionState
from ..port_coordinator import run_port_extraction_phase
from ..protocol_bus_emissions import EMISSION_KEY, PBLA_POD_AUDIT_TELEMETRY  # noqa: F401
from ..storage_core import PodAssignmentConflictError  # noqa: F401
from .base import (  # noqa: F401
    _chain_event_exists,
    _data_classification_scope,
    _mission_context,
    _pod_key_for_manager,
    _record_artifact,
    _resolve_data_classification,
    _restate_chain_event,
    _scaling_workload_items,
    _setting_bool,
    _setting_int,
    _validate_agent_id,
    record_agent_activation,
)
from .build_codegen_helpers import (  # noqa: F401
    _AIM_PROMPT_KEYS,
    _CONTRACT_FILE_HINTS,
    _DEFAULT_ENTRY_FILENAME,
    _EARLIER_SLICE_BUDGET_CHARS,
    _EARLIER_SLICE_FILE_MAX_CHARS,
    _HEAVY_SOURCE_EXTS,
    _LIGHTWEIGHT_PATH_HINTS,
    _aim_prompt_summary,
    _default_entry_filename,
    _earlier_slice_files_for_prompt,
    _execute_single_shot_specialist_codegen,
    _fail_mission_without_code,
    _generated_code_text,
    _knowledge_context_for,
    _knowledge_pack_block_for,
    _record_specialist_generation_outcome,
    _should_direct_parallel_slice,
)
from .build_merge_helpers import (  # noqa: F401
    _ensure_verified_build_artifact,
    _is_blocked_delivery_metadata,
    _persist_runtime_phase_artifact,
    _produce_pod_group_standard,
    _write_artifact_to_disk,
    quarantine_blocked_delivery,
)
from .build_planning_helpers import (  # noqa: F401
    _extract_expanded_source_inputs,
    _language_pod_manager_agent_id,
    _map_verdict_to_audit_result,
    _maybe_compute_specialist_scaling,
    _persist_pod_assignment_record,
    _prepare_pod_assignment,
    _prepare_specialist_assignment,
    _send_alpha_delegation_directive,
    _send_delta_audit_verdict,
)
from .build_prebuild_helpers import (  # noqa: F401
    _ensure_expanded_roles_and_pod_e,
    _prepare_prebuild_dossiers_and_briefs,
)
from .build_sliced_codegen import (  # noqa: F401
    _execute_sliced_specialist_codegen,
)
from .build_wave_gates import _run_wave_ts_gate  # noqa: F401
from .phases_intake import _persist_metadata

LOGGER = logging.getLogger(__name__)


def _pkg() -> Any:
    """Return the public ``mission_flow_v2`` package module.

    Dependencies that tests patch on the package namespace (``storage``,
    ``record_audit_event``, ``generate_aim`` and the LLM ``generate_*``
    helpers) are resolved through this accessor so that
    ``unittest.mock.patch('orchestrator.mission_flow_v2.<name>')`` keeps
    reaching the live call sites after the monolith was split into this
    package (issue #186).
    """
    from .. import mission_flow_v2 as pkg

    return pkg


def _register_early_spend_policy(mission_id: str, metadata: dict[str, Any]) -> None:
    from ..llm_cost_ledger import register_mission_spend_policy as reg_spend
    from .phases_runtime import _resolve_effective_spend_cap_usd, _resolve_spend_policy

    raw_fc = metadata.get("feature_contract")
    early_fc: dict[str, Any] = raw_fc if isinstance(raw_fc, dict) else {}
    raw_est = early_fc.get("cost_estimate")
    early_est: dict[str, Any] = raw_est if isinstance(raw_est, dict) else {}
    early_saved = metadata.get("spend_cap")
    early_cap = _resolve_effective_spend_cap_usd(metadata, early_fc, early_est, early_saved)
    if early_cap is None:
        return
    early_override = isinstance(early_saved, dict) and early_saved.get("operator_override") is True
    reg_spend(
        mission_id,
        cap_usd=float(early_cap),
        policy="continue" if early_override else _resolve_spend_policy(metadata, early_fc),
        operator_override=early_override,
    )


def _should_run_port_extraction(settings: Any, metadata: dict[str, Any]) -> bool:
    return (
        str(metadata.get("mission_type") or "").strip().upper() == "PORT"
        and _setting_bool(settings, "port_two_phase_enabled")
        and str(metadata.get("port_phase") or "").strip().lower() == "extraction"
        and not _chain_event_exists(metadata, "MISSION_PORT_EXTRACTION_COMPLETE")
    )


def _specialist_plan_context(mission: Any, metadata: dict[str, Any]) -> dict[str, Any]:
    ctx: dict[str, Any] = {
        **_mission_context(mission, metadata),
        "feature_contract": metadata.get("feature_contract"),
        "mission_contract": metadata.get("mission_contract"),
        "ceo_delegation": metadata.get("ceo_delegation"),
        "pod_manager_delegation": metadata.get("pod_manager_delegation"),
    }
    for key in (
        "visual_design_brief",
        "audio_design_brief",
        "specialty_briefs",
        "pod_e_analysis",
    ):
        if isinstance(metadata.get(key), dict):
            ctx[key] = metadata[key]
    return ctx


async def _audit_generated_output_record(
    *,
    app: Any,
    mission: Any,
    mission_id: str,
    metadata: dict[str, Any],
    specialist_agent_id: str,
) -> None:
    generated_output_for_audit = metadata.get("generated_output")
    if not isinstance(generated_output_for_audit, dict):
        return
    audit_code_len = int(
        generated_output_for_audit.get("code_length_chars")
        or len(
            str(
                generated_output_for_audit.get("generated_code")
                or generated_output_for_audit.get("code")
                or ""
            )
        )
    )
    await _pkg().record_audit_event(
        app,
        mission_id=mission_id,
        mission=mission,
        agent_id=specialist_agent_id,
        service_name="orchestrator",
        event_type="GENERATED_OUTPUT_CREATED",
        object_type="generated_output",
        object_id=str(generated_output_for_audit.get("filename") or "generated_output"),
        tool_name="llm_delegation",
        payload_summary={
            "source": generated_output_for_audit.get("source"),
            "filename": generated_output_for_audit.get("filename"),
            "language": generated_output_for_audit.get("language"),
            "code_length_chars": audit_code_len,
        },
        content_hash_source=generated_output_for_audit,
    )


async def _prepare_specialist_plan(
    *,
    app: Any,
    settings: Any,
    validator: Any,
    emit_state_event_fn: Any,
    mission_id: str,
) -> bool:
    mission = await asyncio.to_thread(_pkg().storage.fetch_mission, settings, mission_id)
    if mission is None:
        return False

    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    _register_early_spend_policy(mission_id, metadata)

    if _should_run_port_extraction(settings, metadata):
        extraction_updates = await run_port_extraction_phase(
            mission_id=mission_id, mission=mission, metadata=metadata, settings=settings
        )
        metadata.update(extraction_updates)
        await _ensure_expanded_roles_and_pod_e(
            app=app,
            settings=settings,
            mission=mission,
            mission_id=mission_id,
            metadata=metadata,
            target_language=str(
                metadata.get("port_target_language") or mission.requested_target_language or "python"
            ),
        )
        updated = await asyncio.to_thread(
            _pkg().storage.update_mission_metadata, settings, mission_id, metadata
        )
        return updated is not None

    pod_manager_agent_id = _validate_agent_id(
        metadata.get("assigned_pod_manager_agent_id"),
        fallback=resolve_pod_manager_agent_id(mission.requested_target_language),
    )
    specialist_agent_id = _validate_agent_id(
        metadata.get("assigned_specialist_agent_id"),
        fallback=resolve_specialist_agent_id(mission.requested_target_language),
    )
    port_source_logicnodes = None
    if (
        str(metadata.get("mission_type") or "").strip().upper() == "PORT"
        and _setting_bool(settings, "port_two_phase_enabled")
        and str(metadata.get("port_phase") or "").strip().lower() == "generation"
    ):
        port_source_logicnodes = metadata.get("port_source_logicnodes") or []
        specialist_agent_id = _validate_agent_id(
            metadata.get("assigned_specialist_agent_id"),
            fallback=resolve_specialist_agent_id(
                metadata.get("port_target_language") or mission.requested_target_language
            ),
        )

    output_mode = str(metadata.get("output_mode") or "FULL_BUILD").strip().upper()
    target_lang = (
        str(metadata.get("port_target_language") or "").strip()
        or mission.requested_target_language
        or "python"
    )
    with _data_classification_scope(_resolve_data_classification(mission, metadata)):
        await _prepare_prebuild_dossiers_and_briefs(
            app=app,
            settings=settings,
            mission=mission,
            mission_id=mission_id,
            metadata=metadata,
            pod_manager_agent_id=pod_manager_agent_id,
            pre_output_mode=output_mode,
            pre_target_lang=target_lang,
        )

        specialist_plan = await _pkg().generate_specialist_plan(
            mission_context=_specialist_plan_context(mission, metadata),
            requested_target_language=mission.requested_target_language,
            specialist_agent_id=specialist_agent_id,
            pod_manager_agent_id=pod_manager_agent_id,
        )
        normalized = dict(specialist_plan)
        normalized["specialist_agent_id"] = specialist_agent_id
        normalized["pod_manager_agent_id"] = pod_manager_agent_id
        metadata["specialist_plan"] = normalized
        metadata["selected_agent_id"] = specialist_agent_id
        metadata["agent_id"] = specialist_agent_id

        generated_output, halted = await _run_specialist_codegen_stage(
            app=app,
            mission=mission,
            mission_id=mission_id,
            metadata=metadata,
            settings=settings,
            normalized=normalized,
            specialist_agent_id=specialist_agent_id,
            output_mode=output_mode,
            target_lang=target_lang,
            port_source_logicnodes=port_source_logicnodes,
        )
    if halted:
        return False

    if isinstance(generated_output, dict):
        await _record_specialist_generation_outcome(
            mission=mission,
            mission_id=mission_id,
            metadata=metadata,
            settings=settings,
            generated_output=generated_output,
            specialist_agent_id=specialist_agent_id,
            pod_manager_agent_id=pod_manager_agent_id,
            target_lang=target_lang,
            port_source_logicnodes=port_source_logicnodes,
        )
        if not _generated_code_text(generated_output) and not str(metadata.get("source_code") or "").strip():
            return await _fail_mission_without_code(
                app=app,
                settings=settings,
                validator=validator,
                emit_state_event_fn=emit_state_event_fn,
                mission=mission,
                mission_id=mission_id,
                metadata=metadata,
                generated_output=generated_output,
                specialist_agent_id=specialist_agent_id,
            )

    should_emit = _record_specialist_plan_trace(metadata, specialist_agent_id, pod_manager_agent_id, normalized)
    await _pkg().record_audit_event(
        app,
        mission_id=mission_id,
        mission=mission,
        agent_id=specialist_agent_id,
        service_name="orchestrator",
        event_type="AGENT_PLAN_GENERATED",
        object_type="plan",
        object_id="specialist",
        tool_name="llm_delegation",
        payload_summary={
            "source": normalized.get("source"),
            "llm_route": normalized.get("llm_route"),
            "model_provider": normalized.get("model_provider"),
            "model": normalized.get("model"),
            "deliverable_count": len(normalized.get("deliverables", []) or []),
            "risk_note_count": len(normalized.get("risk_notes", []) or []),
        },
        content_hash_source=normalized,
    )
    await _audit_generated_output_record(
        app=app,
        mission=mission,
        mission_id=mission_id,
        metadata=metadata,
        specialist_agent_id=specialist_agent_id,
    )
    await _maybe_compute_specialist_scaling(
        app=app,
        mission=mission,
        mission_id=mission_id,
        metadata=metadata,
        normalized_plan=normalized,
        settings=settings,
        specialist_agent_id=specialist_agent_id,
    )
    return (
        await _persist_metadata(
            app=app,
            settings=settings,
            validator=validator,
            emit_state_event_fn=emit_state_event_fn,
            mission_id=mission_id,
            metadata=metadata,
            emit_event_type="MISSION_SPECIALIST_PLANNED" if should_emit else None,
            event_state=MissionState.specialist_assigned if should_emit else None,
        )
        is not None
    )


async def _run_specialist_codegen_stage(
    *,
    app: Any = None,
    mission: Any,
    mission_id: str,
    metadata: dict[str, Any],
    settings: Any,
    normalized: dict[str, Any],
    specialist_agent_id: str,
    output_mode: str,
    target_lang: str,
    port_source_logicnodes: Any,
) -> tuple[dict[str, Any] | None, bool]:
    mission_contract = metadata.get("mission_contract")
    if (
        not isinstance(mission_contract, dict)
        or output_mode == "ANALYZE_ONLY"
        or isinstance(metadata.get("generated_output"), dict)
    ):
        return None, False
    from ..sliced_execution import extract_mission_slices

    if extract_mission_slices(metadata) and not metadata.get("slice_paused"):
        return await _execute_sliced_specialist_codegen(
            app=app,
            mission=mission,
            mission_id=mission_id,
            metadata=metadata,
            settings=settings,
            mission_contract=mission_contract,
            normalized_plan=normalized,
            specialist_agent_id=specialist_agent_id,
            target_lang=target_lang,
            port_source_logicnodes=port_source_logicnodes,
        )
    generated = await _execute_single_shot_specialist_codegen(
        mission=mission,
        mission_id=mission_id,
        metadata=metadata,
        settings=settings,
        mission_contract=mission_contract,
        normalized_plan=normalized,
        specialist_agent_id=specialist_agent_id,
        target_lang=target_lang,
        port_source_logicnodes=port_source_logicnodes,
    )
    return generated, False


def _record_specialist_plan_trace(
    metadata: dict[str, Any],
    specialist_agent_id: str,
    pod_manager_agent_id: str,
    normalized: dict[str, Any],
) -> bool:
    details = {
        "pod_manager_agent_id": pod_manager_agent_id,
        "source": normalized.get("source"),
        "llm_route": normalized.get("llm_route"),
        "model_provider": normalized.get("model_provider"),
        "model": normalized.get("model"),
    }
    should_emit = not _chain_event_exists(metadata, "MISSION_SPECIALIST_PLANNED")
    if should_emit:
        append_chain_event(
            metadata,
            event_type="MISSION_SPECIALIST_PLANNED",
            agent_id=specialist_agent_id,
            details=details,
        )
    _record_artifact(
        metadata,
        stage="specialist_planned",
        event_type="MISSION_SPECIALIST_PLANNED",
        agent_id=specialist_agent_id,
        details=details,
    )
    return should_emit
