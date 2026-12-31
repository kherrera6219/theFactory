"""Mission Flow v2 intake phases (PM intake, IS fetch, and CEO delegation)."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any

from ..build_tiers import BUILD_TIER_TO_DEPTH_MODE, normalize_build_tier
from ..llm_delegation import (
    generate_logic_clusters,
    generate_mission_contract,
)
from ..mission_flow import (
    PM_AGENT_ID,
    append_chain_event,
    resolve_pod_manager_agent_id,
    resolve_specialist_agent_id,
    with_chain_defaults,
)
from ..models import MissionState
from ..port_coordinator import _setup_port_two_phase
from .base import (
    _chain_event_exists,
    _data_classification_scope,
    _merge_or_update_metadata,
    _mission_context,
    _resolve_data_classification,
    _setting_bool,
    _validate_agent_id,
    build_mission_charter,
)
from .intake_helpers import (  # noqa: F401
    _MAX_REPO_CHUNK_RECORDS,
    _REPO_CONTEXT_MAX_CHARS,
    _default_pkg,
    _emit_partition_work_items,
    _generate_and_record_aim,
    _persist_metadata,
    _record_ceo_delegation_artifacts,
    _record_pm_intake_artifacts,
    _resolve_attachment_content,
    load_repo_context,
)


def _pkg() -> Any:
    """Return the public ``mission_flow_v2`` package module (patchable on this module)."""
    return _default_pkg()

LOGGER = logging.getLogger(__name__)


async def _pause_if_repo_index_pending(
    *,
    settings: Any,
    mission_id: str,
    metadata: dict[str, Any],
    repo_import: dict[str, Any],
) -> bool:
    if str(repo_import.get("index_status") or "pending").strip().lower() == "complete":
        return False
    if not _chain_event_exists(metadata, "REPO_INDEX_PENDING"):
        append_chain_event(
            metadata,
            event_type="REPO_INDEX_PENDING",
            agent_id=PM_AGENT_ID,
            details={
                "import_id": repo_import.get("import_id"),
                "index_status": repo_import.get("index_status"),
            },
        )
        await asyncio.to_thread(
            _merge_or_update_metadata,
            _pkg().storage,
            settings,
            mission_id,
            {
                "chain_trace": metadata.get("chain_trace"),
                "last_chain_event_type": metadata.get("last_chain_event_type"),
                "last_chain_event_at": metadata.get("last_chain_event_at"),
            },
            metadata,
        )
    return True


async def _build_pm_conversation_context(
    *,
    settings: Any,
    mission_id: str,
    metadata: dict[str, Any],
    has_repo_import: bool,
    repo_import: dict[str, Any],
) -> dict[str, Any]:
    raw_ctx = metadata.get("conversation_context")
    conversation_context: dict[str, Any] = dict(raw_ctx) if isinstance(raw_ctx, dict) else {}
    pm_clarification = str(metadata.get("pm_clarification") or "").strip()
    if pm_clarification:
        conversation_context["operator_clarification"] = pm_clarification
    if has_repo_import:
        repository_context = await load_repo_context(
            settings=settings, mission_id=mission_id, repo_import=repo_import
        )
        if repository_context:
            conversation_context["repository_context"] = repository_context
    return conversation_context


async def _invoke_pm_feature_contract(
    *,
    fc_kwargs: dict[str, Any],
    source_code: str | None = None,
    include_source_code: bool = False,
) -> dict[str, Any]:
    try:
        if include_source_code:
            return dict(
                await _pkg().generate_pm_feature_contract(source_code=source_code, **fc_kwargs)
            )
        return dict(await _pkg().generate_pm_feature_contract(**fc_kwargs))
    except TypeError as exc:
        if "explicit_build_tier" not in str(exc):
            raise
        trimmed = {k: v for k, v in fc_kwargs.items() if k != "explicit_build_tier"}
        if include_source_code:
            return dict(
                await _pkg().generate_pm_feature_contract(source_code=source_code, **trimmed)
            )
        return dict(await _pkg().generate_pm_feature_contract(**trimmed))


def _resolve_pm_mission_type(mission: Any, metadata: dict[str, Any]) -> str:
    from shared_runtime.mission_types import normalize_mission_type

    mission_type_attr = getattr(mission, "mission_type", None)
    mission_type_val = getattr(mission_type_attr, "value", mission_type_attr)
    raw_mission_type = (
        metadata.get("mission_type")
        or (
            mission_type_val
            if isinstance(mission_type_val, str) and mission_type_val.strip()
            else None
        )
        or "BUILD_NEW"
    )
    return str(normalize_mission_type(raw_mission_type))


def _load_approved_sow_contract(
    settings: Any, metadata: dict[str, Any], sow_id: str
) -> dict[str, Any] | None:
    if not sow_id:
        return None
    from ..sow_store import load_approved_sow

    approved_sow = load_approved_sow(settings, sow_id)
    if not (
        isinstance(approved_sow, dict) and isinstance(approved_sow.get("feature_contract"), dict)
    ):
        return None
    feature_contract = dict(approved_sow["feature_contract"])
    feature_contract["assumptions"] = [
        str(item).strip()
        for item in (feature_contract.get("assumptions") or [])
        if str(item).strip()
    ]
    prior_score = feature_contract.get("ambiguity_score", 0.0)
    if isinstance(prior_score, (int, float)) and prior_score >= 0.7:
        feature_contract["prior_ambiguity_score"] = prior_score
        feature_contract["ambiguity_score"] = 0.0
        feature_contract["intake_status"] = "ready"
    metadata["approved_sow_id"] = sow_id
    metadata["approved_sow_digest"] = approved_sow.get("digest")
    return feature_contract


def _snapshot_id_from(raw_snap: Any) -> str | None:
    if not isinstance(raw_snap, dict):
        return None
    return str(raw_snap.get("snapshot_id") or "").strip() or None


async def _apply_pm_auto_accept_defaults(
    *,
    settings: Any,
    mission: Any,
    mission_id: str,
    metadata: dict[str, Any],
    sow_id: str,
    feature_contract: dict[str, Any],
    base_fc_kwargs: dict[str, Any],
) -> tuple[dict[str, Any], float]:
    ambiguity_score = float(feature_contract.get("ambiguity_score", 0.0) or 0.0)
    auto_accept = _setting_bool(settings, "pm_auto_accept_defaults_enabled", True)
    questions = feature_contract.get("clarifying_questions") or []
    if (
        not sow_id
        and ambiguity_score >= 0.7
        and auto_accept
        and isinstance(questions, list)
        and questions
        and str(metadata.get("user_intent") or "").strip().lower() != "finalize_plan"
    ):
        LOGGER.info(
            "Auto-accepting PM defaults for mission %s (%d question(s), score %.2f)",
            mission_id,
            len(questions),
            ambiguity_score,
        )
        metadata["pm_auto_accepted_defaults"] = {
            "questions": [str(q) for q in questions],
            "ambiguity_score": ambiguity_score,
            "applied_at": datetime.now(UTC).isoformat(),
            "reason": "clarifying questions carried recommended defaults",
        }
        metadata["user_intent"] = "finalize_plan"
        append_chain_event(
            metadata,
            event_type="MISSION_CLARIFICATION_APPLIED",
            agent_id=PM_AGENT_ID,
            details={
                "auto_accepted": True,
                "question_count": len(questions),
                "prior_ambiguity_score": ambiguity_score,
            },
        )
        existing_snap = metadata.get("knowledge_snapshot")
        if not isinstance(existing_snap, dict):
            existing_snap = feature_contract.get("knowledge_snapshot")
        fc_kwargs_fin = {
            **base_fc_kwargs,
            "user_intent": "finalize_plan",
            "knowledge_snapshot_id": _snapshot_id_from(existing_snap),
        }
        _ = mission
        feature_contract = await _invoke_pm_feature_contract(fc_kwargs=fc_kwargs_fin)
        ambiguity_score = float(feature_contract.get("ambiguity_score", 0.0) or 0.0)

    loop_count = int(metadata.get("clarification_loop_count") or 0)
    remaining = feature_contract.get("clarifying_questions") or []
    all_have_defaults = isinstance(remaining, list) and all(
        "recommended default" in str(q).lower() for q in remaining
    )
    unconditional_ceiling_hit = ambiguity_score >= 0.7 and loop_count >= 3
    default_breaker_hit = (
        ambiguity_score >= 0.7
        and auto_accept
        and all_have_defaults
        and (
            loop_count >= 2
            or str(metadata.get("user_intent") or "").strip().lower() == "finalize_plan"
        )
    )
    if unconditional_ceiling_hit or default_breaker_hit:
        LOGGER.info(
            "Breaking PM clarification loop for mission %s (loops=%d, unconditional=%s)",
            mission_id,
            loop_count,
            unconditional_ceiling_hit,
        )
        feature_contract = dict(feature_contract)
        feature_contract["prior_ambiguity_score"] = ambiguity_score
        feature_contract["ambiguity_score"] = 0.0
        feature_contract["intake_status"] = "ready"
        metadata["pm_auto_accepted_defaults"] = {
            "questions": [str(q) for q in remaining] if isinstance(remaining, list) else [],
            "ambiguity_score": ambiguity_score,
            "applied_at": datetime.now(UTC).isoformat(),
            "reason": (
                "unconditional clarification loop ceiling reached (max 3)"
                if unconditional_ceiling_hit
                else "circuit breaker: finalize intent or repeated clarification"
            ),
        }
        ambiguity_score = 0.0
    return feature_contract, ambiguity_score


async def _pause_for_pm_clarification(
    *,
    app: Any,
    settings: Any,
    validator: Any,
    emit_state_event_fn: Any,
    mission_id: str,
    metadata: dict[str, Any],
    feature_contract: dict[str, Any],
    ambiguity_score: float,
) -> None:
    LOGGER.warning("High ambiguity detected for mission %s; pausing for clarification", mission_id)
    loop_count = int(metadata.get("clarification_loop_count") or 0)
    metadata["last_ambiguity_score"] = ambiguity_score
    metadata["clarification_loop_count"] = loop_count + 1
    metadata["clarifying_questions"] = feature_contract.get("clarifying_questions")
    await asyncio.to_thread(
        _merge_or_update_metadata,
        _pkg().storage,
        settings,
        mission_id,
        {
            "last_ambiguity_score": metadata["last_ambiguity_score"],
            "clarification_loop_count": metadata["clarification_loop_count"],
            "clarifying_questions": metadata["clarifying_questions"],
        },
        metadata,
    )
    clarifying_record = await asyncio.to_thread(
        _pkg().storage.transition_mission_state,
        settings,
        mission_id,
        MissionState.queued,
        MissionState.clarifying,
        "MISSION_CLARIFYING",
    )
    redis_ready = bool(getattr(app.state, "redis_ready", False))
    redis_client = getattr(app.state, "redis", None)
    if clarifying_record is None or not (redis_ready and redis_client is not None):
        return
    try:
        await emit_state_event_fn(
            settings=settings,
            validator=validator,
            redis_client=redis_client,
            mission=clarifying_record,
            event_type="MISSION_CLARIFYING",
        )
    except Exception as exc:
        LOGGER.warning(
            "v2: failed to emit MISSION_CLARIFYING for mission %s: %s", mission_id, exc
        )


async def _prepare_pm_intake(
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
    metadata["selected_agent_id"] = PM_AGENT_ID
    metadata["agent_id"] = PM_AGENT_ID

    from ..workspace import bind_mission_workspace

    ws = await asyncio.to_thread(bind_mission_workspace, mission_id, metadata, settings=settings)

    raw_repo_import = metadata.get("repo_import")
    repo_import: dict[str, Any] = raw_repo_import if isinstance(raw_repo_import, dict) else {}
    has_repo_import = bool(repo_import.get("index_required"))
    if has_repo_import and await _pause_if_repo_index_pending(
        settings=settings, mission_id=mission_id, metadata=metadata, repo_import=repo_import
    ):
        return False

    conversation_context = await _build_pm_conversation_context(
        settings=settings,
        mission_id=mission_id,
        metadata=metadata,
        has_repo_import=has_repo_import,
        repo_import=repo_import,
    )
    user_intent = str(metadata.get("user_intent") or "").strip() or None
    mission_type = _resolve_pm_mission_type(mission, metadata)
    depth_mode = str(metadata.get("depth_mode") or "STANDARD").strip().upper()
    output_mode = str(metadata.get("output_mode") or "FULL_BUILD").strip().upper()
    explicit_build_tier = normalize_build_tier(str(metadata.get("build_tier") or ""))
    if explicit_build_tier is not None:
        metadata["build_tier"] = explicit_build_tier
        metadata["build_tier_explicit"] = True
    pm_attachments = await _resolve_attachment_content(
        mission_id=mission_id, attachments=getattr(mission, "attachments", []), settings=settings
    )
    source_code = metadata.get("source_code")
    if (not isinstance(source_code, str) or not source_code.strip()) and ws is not None:
        excerpt = await asyncio.to_thread(ws.build_source_bundle_excerpt, max_chars=80_000)
        if excerpt.strip():
            metadata["source_code"] = excerpt
            source_code = excerpt
    source_code_opt = source_code if isinstance(source_code, str) and source_code.strip() else None

    sow_id = str(metadata.get("sow_id") or "").strip()
    approved_fc = _load_approved_sow_contract(settings, metadata, sow_id)
    base_fc_kwargs: dict[str, Any] = {
        "prompt": str(mission.prompt or ""),
        "mission_type": mission_type,
        "depth_mode": depth_mode,
        "output_mode": output_mode,
        "requested_target_language": mission.requested_target_language,
        "attachments": pm_attachments,
        "global_style_directives": getattr(mission, "global_style_directives", []),
        "conversation_context": conversation_context,
        "user_intent": user_intent,
        "mission_id": mission_id,
        "knowledge_snapshot_id": _snapshot_id_from(metadata.get("knowledge_snapshot")),
        "knowledge_scope": str(metadata.get("knowledge_scope") or "organization").strip() or "organization",
        "knowledge_owner": str(metadata.get("knowledge_owner") or "default").strip() or "default",
        "project_id": str(metadata.get("project_id") or "").strip() or None,
        "tenant_id": str(metadata.get("tenant_id") or "").strip(),
    }
    if explicit_build_tier is not None:
        base_fc_kwargs["explicit_build_tier"] = explicit_build_tier

    with _data_classification_scope(_resolve_data_classification(mission, metadata)):
        feature_contract = (
            approved_fc
            if approved_fc is not None
            else await _invoke_pm_feature_contract(
                fc_kwargs=base_fc_kwargs, source_code=source_code_opt, include_source_code=True
            )
        )
        feature_contract, ambiguity_score = await _apply_pm_auto_accept_defaults(
            settings=settings,
            mission=mission,
            mission_id=mission_id,
            metadata=metadata,
            sow_id=sow_id,
            feature_contract=feature_contract,
            base_fc_kwargs=base_fc_kwargs,
        )
    if ambiguity_score >= 0.7:
        await _pause_for_pm_clarification(
            app=app,
            settings=settings,
            validator=validator,
            emit_state_event_fn=emit_state_event_fn,
            mission_id=mission_id,
            metadata=metadata,
            feature_contract=feature_contract,
            ambiguity_score=ambiguity_score,
        )
        return False

    if explicit_build_tier is not None:
        feature_contract["build_tier"] = explicit_build_tier
        feature_contract["recommended_depth_mode"] = BUILD_TIER_TO_DEPTH_MODE[explicit_build_tier]
    mission_charter = build_mission_charter(
        mission_id=mission_id,
        prompt=str(mission.prompt or ""),
        requested_target_language=mission.requested_target_language,
        feature_contract=feature_contract,
        mission_type=mission_type,
        depth_mode=depth_mode,
        output_mode=output_mode,
    )
    metadata["feature_contract"] = feature_contract
    metadata["mission_charter"] = mission_charter
    metadata["risk_assessment"] = feature_contract.get("risk_assessment")
    fc_snap = feature_contract.get("knowledge_snapshot")
    if isinstance(fc_snap, dict) and fc_snap.get("snapshot_id"):
        metadata["knowledge_snapshot"] = fc_snap

    await _record_pm_intake_artifacts(
        app=app,
        mission=mission,
        mission_id=mission_id,
        metadata=metadata,
        feature_contract=feature_contract,
        mission_charter=mission_charter,
    )
    await _generate_and_record_aim(
        app=app,
        settings=settings,
        mission=mission,
        mission_id=mission_id,
        metadata=metadata,
        mission_type=mission_type,
        feature_contract=feature_contract,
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


async def _prepare_fetch_phase(
    *,
    app: Any,
    settings: Any,
    validator: Any,
    emit_state_event_fn: Any,
    mission_id: str,
) -> bool:
    """Phase 8: IS Agent knowledge-lake preload.

    Indexes bootstrap documentation for the mission's target language(s) so
    pod workers have documentation context during extraction. Never blocks the
    mission — errors are captured in fetch_result and the mission proceeds.
    """
    from ..is_agent import detect_required_languages, run_fetch_phase
    from ..knowledge_lake import broadcast_knowledge_ready, is_stocked

    mission = await asyncio.to_thread(_pkg().storage.fetch_mission, settings, mission_id)
    if mission is None:
        return False

    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    mission_type = str(metadata.get("mission_type") or "BUILD_NEW").strip().upper()

    languages = detect_required_languages(
        prompt=str(mission.prompt or ""),
        requested_target_language=mission.requested_target_language,
        source_code=metadata.get("source_code"),
        mission_type=mission_type,
    )

    fetch_result = await run_fetch_phase(
        mission_id=mission_id,
        required_languages=languages,
        settings=settings,
        attachments=getattr(mission, "attachments", []),
    )

    metadata["fetch_result"] = fetch_result
    metadata["knowledge_lake_ready"] = fetch_result["knowledge_ready"]

    # Verify the IS-Agent actually persisted knowledge for this mission by
    # reading it back from PostgreSQL (the unified source of truth). A mismatch
    # between "fetch reported ready" and "storage has rows" indicates a silent
    # write failure that would otherwise leave codegen without context.
    stocked = await asyncio.to_thread(is_stocked, settings=settings, mission_id=mission_id)
    metadata["knowledge_lake_stocked"] = stocked
    if fetch_result.get("knowledge_ready") and not stocked:
        LOGGER.warning(
            "FETCH reported knowledge_ready but no rows found in storage for mission %s",
            mission_id,
        )

    if not _chain_event_exists(metadata, "MISSION_FETCH_COMPLETE"):
        append_chain_event(
            metadata,
            event_type="MISSION_FETCH_COMPLETE",
            agent_id="AGENT-06-IS",
            details={
                "indexed_languages": fetch_result["indexed_languages"],
                "skipped": fetch_result["skipped_languages"],
                "errors": fetch_result["errors"],
                "knowledge_ids": fetch_result.get("knowledge_ids", []),
                "knowledge_ready": fetch_result["knowledge_ready"],
                "refreshed_languages": fetch_result.get("refreshed_languages", []),
                "unchanged_languages": fetch_result.get("unchanged_languages", []),
                "embedding_provider": fetch_result.get("embedding_provider"),
                "embedding_model": fetch_result.get("embedding_model"),
            },
        )

    # Publish Protocol Sigma knowledge_ready event to the semantic bus.
    # Fire-and-forget — never blocks mission progression on bus failure.
    if fetch_result.get("knowledge_ready") and fetch_result.get("indexed_languages"):
        await asyncio.to_thread(
            broadcast_knowledge_ready,
            settings=settings,
            languages=fetch_result["indexed_languages"],
            mission_id=mission_id,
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


async def _prepare_ceo_delegation(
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
    mission_context = {
        **_mission_context(mission, metadata),
        "feature_contract": metadata.get("feature_contract"),
        "mission_charter": metadata.get("mission_charter"),
        "knowledge_snapshot": metadata.get("knowledge_snapshot"),
        "knowledge_scope": str(metadata.get("knowledge_scope") or "organization").strip() or "organization",
        "knowledge_owner": str(metadata.get("knowledge_owner") or "default").strip() or "default",
        "project_id": str(metadata.get("project_id") or "").strip() or None,
        "tenant_id": str(metadata.get("tenant_id") or "").strip(),
    }
    with _data_classification_scope(_resolve_data_classification(mission, metadata)):
        delegation = await _pkg().generate_ceo_delegation(
            mission_context=mission_context,
            requested_target_language=mission.requested_target_language,
        )
        pod_manager_agent_id = _validate_agent_id(
            delegation.get("pod_manager_agent_id"),
            fallback=resolve_pod_manager_agent_id(mission.requested_target_language),
        )
        specialist_agent_id = _validate_agent_id(
            delegation.get("specialist_agent_id"),
            fallback=resolve_specialist_agent_id(mission.requested_target_language),
        )
        normalized = dict(delegation)
        normalized["pod_manager_agent_id"] = pod_manager_agent_id
        normalized["specialist_agent_id"] = specialist_agent_id

        metadata["ceo_delegation"] = normalized
        metadata["selected_agent_id"] = pod_manager_agent_id
        metadata["agent_id"] = pod_manager_agent_id

        mission_contract = await generate_mission_contract(
            mission_context=mission_context,
            prompt=str(mission.prompt or ""),
            mission_type=str(metadata.get("mission_type") or "BUILD_NEW"),
            output_mode=str(metadata.get("output_mode") or "FULL_BUILD"),
            requested_target_language=mission.requested_target_language,
            ceo_delegation=normalized,
        )
        metadata["mission_contract"] = mission_contract
        logic_clusters = await generate_logic_clusters(
            mission_context={**mission_context, "mission_contract": mission_contract},
            mission_contract=mission_contract,
            requested_target_language=mission.requested_target_language,
            ceo_delegation=normalized,
        )
        metadata["logic_clusters"] = logic_clusters

    clusters = await _record_ceo_delegation_artifacts(
        app=app,
        mission=mission,
        mission_id=mission_id,
        metadata=metadata,
        normalized=normalized,
        pod_manager_agent_id=pod_manager_agent_id,
        specialist_agent_id=specialist_agent_id,
        mission_contract=mission_contract,
        logic_clusters=logic_clusters,
    )
    # PORT two-phase setup — extract source/target language and cluster assignments
    mission_type_now = str(metadata.get("mission_type") or "BUILD_NEW").strip().upper()
    if mission_type_now == "PORT" and _setting_bool(settings, "port_two_phase_enabled"):
        _setup_port_two_phase(metadata, mission, clusters)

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
