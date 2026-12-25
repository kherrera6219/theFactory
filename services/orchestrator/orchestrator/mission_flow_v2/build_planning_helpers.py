"""Pod/specialist delegation, protocol emissions, and scaling helpers for Mission Flow v2."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any

from ..agent_scaling import (
    compute_scaling_decision,
    embed_scaling_decision,
    is_scalable_agent,
)
from ..mission_flow import (
    CEO_AGENT_ID,
    POD_MANAGER_BY_LANGUAGE,
    append_chain_event,
    normalize_language,
    resolve_pod_manager_agent_id,
    resolve_specialist_agent_id,
    with_chain_defaults,
)
from ..protocol_bus_emissions import EMISSION_KEY, PBLA_POD_AUDIT_TELEMETRY
from ..storage_core import PodAssignmentConflictError
from .base import (
    _chain_event_exists,
    _mission_context,
    _pod_key_for_manager,
    _record_artifact,
    _scaling_workload_items,
    _setting_bool,
    _setting_int,
    _validate_agent_id,
)
from .phases_intake import _persist_metadata

LOGGER = logging.getLogger(__name__)


def _pb() -> Any:
    """Resolve the live ``phases_build`` module so test monkeypatches apply."""
    from . import phases_build as mod

    return mod


def _language_pod_manager_agent_id(requested_target_language: Any) -> str | None:
    """Return the registry pod manager for a *known* language, else ``None``."""
    val = POD_MANAGER_BY_LANGUAGE.get(normalize_language(requested_target_language))
    return str(val) if val is not None else None


async def _persist_pod_assignment_record(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    mission_id: str,
    pod_manager_agent_id: str,
    specialist_agent_id: str,
) -> dict[str, Any] | None:
    """Record the provisional pod assignment alongside the chain event."""
    pb = _pb()
    pod_name = _pod_key_for_manager(pod_manager_agent_id)
    details = {
        "assigned_by": "orchestrator",
        "pod_name": pod_name,
        "agent_id": pod_manager_agent_id,
        "specialist_agent_id": specialist_agent_id,
        "requested_target_language": mission.requested_target_language or "",
        "reason": "delegation-routing",
    }
    try:
        record = await asyncio.to_thread(
            pb._pkg().storage.upsert_pod_assignment,
            settings,
            mission_id,
            pod_name,
            details,
            datetime.now(UTC).isoformat(),
            provisional=True,
        )
    except PodAssignmentConflictError as exc:
        LOGGER.info(
            "v2: mission %s already claimed by pod %s; keeping the worker assignment",
            mission_id,
            (exc.existing_assignment or {}).get("pod_name"),
        )
        return None
    except Exception as exc:
        LOGGER.warning(
            "v2: failed to record pod assignment for mission %s: %s",
            mission_id,
            type(exc).__name__,
        )
        return None

    await pb._pkg().record_audit_event(
        app,
        mission_id=mission_id,
        mission=mission,
        agent_id=pod_manager_agent_id,
        service_name="orchestrator",
        event_type="MISSION_POD_ASSIGNMENT_WRITTEN",
        object_type="pod_assignment",
        object_id=pod_name,
        payload_summary=dict(details),
        content_hash_source=details,
    )
    return record if isinstance(record, dict) else None


async def _prepare_pod_assignment(
    *,
    app: Any,
    settings: Any,
    validator: Any,
    emit_state_event_fn: Any,
    mission_id: str,
) -> bool:
    pb = _pb()
    mission = await asyncio.to_thread(pb._pkg().storage.fetch_mission, settings, mission_id)
    if mission is None:
        return False

    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    raw_ceo_delegation = metadata.get("ceo_delegation")
    ceo_delegation: dict[str, Any] = (
        raw_ceo_delegation if isinstance(raw_ceo_delegation, dict) else {}
    )
    pod_manager_agent_id = _validate_agent_id(
        ceo_delegation.get("pod_manager_agent_id"),
        fallback=resolve_pod_manager_agent_id(mission.requested_target_language),
    )

    language_pod_manager_agent_id = _language_pod_manager_agent_id(
        mission.requested_target_language
    )
    routing_correction: dict[str, Any] | None = None
    if (
        language_pod_manager_agent_id is not None
        and pod_manager_agent_id != language_pod_manager_agent_id
    ):
        routing_correction = {
            "delegated_pod_manager_agent_id": pod_manager_agent_id,
            "corrected_pod_manager_agent_id": language_pod_manager_agent_id,
            "requested_target_language": mission.requested_target_language or "",
            "reason": "delegated-pod-manager-does-not-own-target-language",
            "corrected_at": datetime.now(UTC).isoformat(),
        }
        LOGGER.warning(
            "v2: mission %s delegated to %s but %s owns language %r; using %s",
            mission_id,
            pod_manager_agent_id,
            language_pod_manager_agent_id,
            mission.requested_target_language,
            language_pod_manager_agent_id,
        )
        pod_manager_agent_id = language_pod_manager_agent_id
        metadata["pod_manager_routing_correction"] = routing_correction

    default_specialist_agent_id = _validate_agent_id(
        ceo_delegation.get("specialist_agent_id"),
        fallback=resolve_specialist_agent_id(mission.requested_target_language),
    )

    build_tier = str(metadata.get("build_tier") or "full_v1").strip().lower()
    clusters_raw = metadata.get("logic_clusters")
    cluster_count = (
        len(clusters_raw.get("clusters") or [])
        if isinstance(clusters_raw, dict)
        else 0
    )
    pod_manager_delegation: dict[str, Any]
    if (
        build_tier == "prototype_mvp"
        and bool(metadata.get("build_tier_explicit"))
        and cluster_count <= 1
    ):
        pod_manager_delegation = {
            "pod_manager_agent_id": pod_manager_agent_id,
            "specialist_agent_id": default_specialist_agent_id,
            "rationale": "Deterministic prototype_mvp single-slice fast-path.",
            "source": "deterministic_fast_path",
            "model_provider": "deterministic",
            "model": "none",
        }
    else:
        pod_manager_delegation = await pb._pkg().generate_pod_manager_delegation(
            mission_context={
                **_mission_context(mission, metadata),
                "mission_type": metadata.get("mission_type"),
                "sow_approved": bool(metadata.get("sow_approved")),
                "feature_contract": metadata.get("feature_contract"),
                "ceo_delegation": ceo_delegation,
                "logic_clusters": metadata.get("logic_clusters"),
            },
            requested_target_language=mission.requested_target_language,
            pod_manager_agent_id=pod_manager_agent_id,
            default_specialist_agent_id=default_specialist_agent_id,
        )
    specialist_agent_id = _validate_agent_id(
        pod_manager_delegation.get("specialist_agent_id"),
        fallback=default_specialist_agent_id,
    )
    normalized: dict[str, Any] = dict(pod_manager_delegation)
    normalized["pod_manager_agent_id"] = pod_manager_agent_id
    normalized["specialist_agent_id"] = specialist_agent_id
    planned_slices = (
        metadata.get("execution_plan", {}).get("slices")
        if isinstance(metadata.get("execution_plan"), dict)
        else metadata.get("slices")
    )
    if isinstance(planned_slices, list) and planned_slices:
        try:
            from ..sliced_execution import group_slices_into_waves

            waves = group_slices_into_waves(
                [s for s in planned_slices if isinstance(s, dict)]
            )
            normalized["wave_plan_summary"] = {
                "total_slices": len(planned_slices),
                "total_waves": len(waves),
                "max_wave_width": max((len(w) for w in waves), default=0),
            }
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning(
                "failed to summarize slice wave plan for mission %s: %s",
                mission_id,
                exc,
            )

    metadata["pod_manager_delegation"] = normalized
    metadata["assigned_pod_manager_agent_id"] = pod_manager_agent_id
    metadata["assigned_specialist_agent_id"] = specialist_agent_id
    metadata["selected_agent_id"] = pod_manager_agent_id
    metadata["agent_id"] = pod_manager_agent_id

    assignment_record = await pb._persist_pod_assignment_record(
        app=app,
        settings=settings,
        mission=mission,
        mission_id=mission_id,
        pod_manager_agent_id=pod_manager_agent_id,
        specialist_agent_id=specialist_agent_id,
    )

    assignment_details = {
        "specialist_agent_id": specialist_agent_id,
        "source": normalized.get("source"),
        "llm_route": normalized.get("llm_route"),
        "model_provider": normalized.get("model_provider"),
        "model": normalized.get("model"),
        "pod_name": _pod_key_for_manager(pod_manager_agent_id),
        "pod_assignment_recorded": assignment_record is not None,
        **({"routing_correction": routing_correction} if routing_correction else {}),
    }

    if not _chain_event_exists(metadata, "MISSION_POD_MANAGER_ASSIGNED"):
        append_chain_event(
            metadata,
            event_type="MISSION_POD_MANAGER_ASSIGNED",
            agent_id=pod_manager_agent_id,
            details=dict(assignment_details),
        )
    _record_artifact(
        metadata,
        stage="pod_assigned",
        event_type="MISSION_POD_MANAGER_ASSIGNED",
        agent_id=pod_manager_agent_id,
        details=dict(assignment_details),
    )
    await pb._pkg().record_audit_event(
        app,
        mission_id=mission_id,
        mission=mission,
        agent_id=pod_manager_agent_id,
        service_name="orchestrator",
        event_type="AGENT_DELEGATION_PLANNED",
        object_type="delegation",
        object_id="pod_manager",
        tool_name="llm_delegation",
        payload_summary={
            "source": normalized.get("source"),
            "llm_route": normalized.get("llm_route"),
            "model_provider": normalized.get("model_provider"),
            "model": normalized.get("model"),
            "pod_manager_agent_id": pod_manager_agent_id,
            "specialist_agent_id": specialist_agent_id,
        },
        content_hash_source=normalized,
    )

    await pb._send_alpha_delegation_directive(
        settings=settings,
        mission_id=mission_id,
        pod_manager_agent_id=pod_manager_agent_id,
        specialist_agent_id=specialist_agent_id,
        requested_target_language=mission.requested_target_language,
    )

    return (
        await _persist_metadata(
            app=app,
            settings=settings,
            validator=validator,
            emit_state_event_fn=emit_state_event_fn,
            mission_id=mission_id,
            metadata=metadata,
        )
        is not None
    )


async def _send_alpha_delegation_directive(
    *,
    settings: Any,
    mission_id: str,
    pod_manager_agent_id: str,
    specialist_agent_id: str,
    requested_target_language: str | None,
) -> None:
    """Broadcast the CEO -> Pod Manager assignment as a Protocol Alpha directive."""
    from ..protocol_bus_producer import send_alpha_directive  # noqa: PLC0415

    try:
        await asyncio.to_thread(
            send_alpha_directive,
            settings=settings,
            sender=CEO_AGENT_ID,
            recipient=pod_manager_agent_id,
            target_pod=_pod_key_for_manager(pod_manager_agent_id),
            directive_type="pod_manager_delegation",
            directive={
                "mission_id": mission_id,
                "pod_manager_agent_id": pod_manager_agent_id,
                "specialist_agent_id": specialist_agent_id,
                "requested_target_language": requested_target_language,
            },
            correlation_id=f"alpha-{mission_id}-{pod_manager_agent_id}",
        )
    except Exception:
        LOGGER.warning(
            "Alpha directive dispatch failed for mission %s (non-blocking)",
            mission_id,
        )


def _map_verdict_to_audit_result(verdict: Any) -> str:
    """Map the pod audit verdict vocabulary onto ``DeltaPayload.audit_result``."""
    value = str(verdict or "").strip().lower()
    if value in ("pass", "passed", "approved", "verified"):
        return "pass"
    if value in ("fail", "failed", "rejected"):
        return "fail"
    return "warning"


async def _send_delta_audit_verdict(
    *,
    settings: Any,
    mission_id: str,
    pod_name: str,
    pod_manager_agent_id: str,
    pod_audit: dict[str, Any],
) -> None:
    """Broadcast the pod audit verdict as a Protocol Delta message (PBLA-01)."""
    from ..protocol_bus_producer import send_delta_audit  # noqa: PLC0415

    try:
        await asyncio.to_thread(
            send_delta_audit,
            settings=settings,
            sender=pod_audit.get("agent_id", pod_manager_agent_id),
            recipient="broadcast",
            audit_result=_map_verdict_to_audit_result(pod_audit.get("verdict")),
            verification_method=str(pod_audit.get("source", "pod_audit")),
            tolerance_score=float(pod_audit.get("quality_score") or 0.0),
            findings={
                EMISSION_KEY: PBLA_POD_AUDIT_TELEMETRY,
                "mission_id": mission_id,
                "pod": pod_name,
                "verdict": pod_audit.get("verdict"),
            },
            correlation_id=f"delta-{mission_id}-{pod_name}",
        )
    except Exception:
        LOGGER.warning(
            "Delta audit dispatch failed for mission %s pod %s (non-blocking)",
            mission_id,
            pod_name,
        )


async def _prepare_specialist_assignment(
    *,
    app: Any,
    settings: Any,
    validator: Any,
    emit_state_event_fn: Any,
    mission_id: str,
) -> bool:
    pb = _pb()
    mission = await asyncio.to_thread(pb._pkg().storage.fetch_mission, settings, mission_id)
    if mission is None:
        return False

    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    pod_manager_agent_id = _validate_agent_id(
        metadata.get("assigned_pod_manager_agent_id"),
        fallback=resolve_pod_manager_agent_id(mission.requested_target_language),
    )
    specialist_agent_id = _validate_agent_id(
        metadata.get("assigned_specialist_agent_id"),
        fallback=resolve_specialist_agent_id(mission.requested_target_language),
    )

    metadata["assigned_pod_manager_agent_id"] = pod_manager_agent_id
    metadata["assigned_specialist_agent_id"] = specialist_agent_id
    metadata["selected_agent_id"] = specialist_agent_id
    metadata["agent_id"] = specialist_agent_id

    if not _chain_event_exists(metadata, "MISSION_SPECIALIST_ASSIGNED"):
        append_chain_event(
            metadata,
            event_type="MISSION_SPECIALIST_ASSIGNED",
            agent_id=specialist_agent_id,
            details={"pod_manager_agent_id": pod_manager_agent_id},
        )
    _record_artifact(
        metadata,
        stage="specialist_assigned",
        event_type="MISSION_SPECIALIST_ASSIGNED",
        agent_id=specialist_agent_id,
        details={"pod_manager_agent_id": pod_manager_agent_id},
    )
    return (
        await _persist_metadata(
            app=app,
            settings=settings,
            validator=validator,
            emit_state_event_fn=emit_state_event_fn,
            mission_id=mission_id,
            metadata=metadata,
        )
        is not None
    )


async def _maybe_compute_specialist_scaling(
    *,
    app: Any,
    mission: Any,
    mission_id: str,
    metadata: dict[str, Any],
    normalized_plan: dict[str, Any],
    settings: Any,
    specialist_agent_id: str,
) -> None:
    pb = _pb()
    existing_scaling_decision = metadata.get("scaling_decision")
    if not (
        _setting_bool(settings, "agent_scaling_enabled", False)
        and is_scalable_agent(specialist_agent_id)
        and not isinstance(existing_scaling_decision, dict)
    ):
        return
    workload_items = _scaling_workload_items(metadata, normalized_plan)
    scaling = compute_scaling_decision(
        agent_id=specialist_agent_id,
        workload_items=workload_items,
        max_instances=_setting_int(settings, "agent_scaling_max_instances", 4),
        items_per_instance=_setting_int(settings, "agent_scaling_items_per_instance", 3),
    )
    embed_scaling_decision(metadata, scaling)
    metadata["scaling_partition_events_emitted"] = False
    if not _chain_event_exists(metadata, "MISSION_SCALING_DECIDED"):
        append_chain_event(
            metadata,
            event_type="MISSION_SCALING_DECIDED",
            agent_id=specialist_agent_id,
            details={
                "instance_count": scaling.instance_count,
                "reason": scaling.reason,
                "scaling_version": scaling.scaling_version,
            },
        )
    _record_artifact(
        metadata,
        stage="scaling_decided",
        event_type="MISSION_SCALING_DECIDED",
        agent_id=specialist_agent_id,
        details=scaling.to_dict(),
    )
    await pb._pkg().record_audit_event(
        app,
        mission_id=mission_id,
        mission=mission,
        agent_id=specialist_agent_id,
        service_name="orchestrator",
        event_type="MISSION_SCALING_DECIDED",
        object_type="scaling_plan",
        object_id=specialist_agent_id,
        payload_summary=scaling.to_dict(),
        content_hash_source=scaling.to_dict(),
    )


def _collect_aim_source_paths(metadata: dict[str, Any], add_fn: Any, has_paths: bool) -> None:
    aim = metadata.get("application_intelligence_map")
    if not isinstance(aim, dict):
        return
    aim_files = aim.get("files")
    if not isinstance(aim_files, list):
        return
    for entry in aim_files:
        if not isinstance(entry, dict):
            continue
        p = str(entry.get("path") or "").strip()
        if p == "inline_source.txt" and has_paths:
            continue
        if p:
            add_fn(p)


def _extract_expanded_source_inputs(metadata: dict[str, Any]) -> tuple[str, list[str]]:
    """Collect inline/imported source code and real file paths for Pod E discovery."""
    source_text = str(metadata.get("imported_source_code") or metadata.get("source_code") or "")
    paths: list[str] = []
    seen: set[str] = set()

    def _add(raw_path: Any) -> None:
        if isinstance(raw_path, dict):
            raw_path = raw_path.get("path") or raw_path.get("filename")
        cleaned = str(raw_path or "").strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            paths.append(cleaned)

    for key in ("imported_file_paths", "source_files"):
        raw_list = metadata.get(key)
        if isinstance(raw_list, list):
            for item in raw_list:
                _add(item)
    for key in ("source_filename", "port_source_filename"):
        val = metadata.get(key)
        if isinstance(val, str) and val.strip():
            _add(val)
    _collect_aim_source_paths(metadata, _add, bool(paths))
    return source_text, paths
