"""Partition emission, metadata persistence, attachment/repo context, and intake audit helpers."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from ..agent_scaling import scaling_decision_from_metadata
from ..aim_generator import mission_requires_aim
from ..mission_flow import (
    CEO_AGENT_ID,
    PM_AGENT_ID,
    append_chain_event,
    resolve_pod_manager_agent_id,
    resolve_specialist_agent_id,
    with_chain_defaults,
)
from ..models import MissionState
from ..protocol import to_event_priority
from .base import (
    _chain_event_exists,
    _extract_cross_pod_flags,
    _extract_support_agent_flags,
    _record_artifact,
    _validate_agent_id,
)

LOGGER = logging.getLogger(__name__)

_REPO_CONTEXT_MAX_CHARS = 6_000
_MAX_REPO_CHUNK_RECORDS = 20


def _default_pkg() -> Any:
    from .. import mission_flow_v2 as pkg

    return pkg


def _pkg() -> Any:
    """Resolve the package namespace through ``phases_intake._pkg`` so tests
    patching ``orchestrator.mission_flow_v2.phases_intake._pkg`` still apply.
    """
    from . import phases_intake

    return phases_intake._pkg()


async def _emit_partition_work_items(
    *,
    app: Any,
    settings: Any,
    validator: Any,
    mission: Any,
) -> Any:
    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    decision = scaling_decision_from_metadata(metadata)
    if decision is None or decision.instance_count <= 1:
        return mission
    if metadata.get("scaling_partition_events_emitted"):
        return mission

    redis_ready = bool(getattr(app.state, "redis_ready", False))
    redis_client = getattr(app.state, "redis", None)
    if not redis_ready or redis_client is None:
        return mission

    specialist_agent_id = _validate_agent_id(
        metadata.get("assigned_specialist_agent_id"),
        fallback=resolve_specialist_agent_id(mission.requested_target_language),
    )
    pod_manager_agent_id = _validate_agent_id(
        metadata.get("assigned_pod_manager_agent_id"),
        fallback=resolve_pod_manager_agent_id(mission.requested_target_language),
    )

    # Track which partitions have already been emitted so a retry after a
    # mid-batch failure (validation error or a transient Redis error) only
    # emits the remaining ones, instead of re-emitting every partition —
    # each envelope's event_id is freshly randomized, so a naive retry would
    # produce genuine duplicate MISSION_PARTITION_READY events for
    # partitions that already succeeded.
    already_emitted_ids = set(metadata.get("scaling_partition_emitted_ids") or [])
    emitted_count = len(already_emitted_ids)
    for partition in decision.partitions:
        if partition.partition_id in already_emitted_ids:
            continue

        envelope = {
            "event_id": f"evt-{uuid.uuid4()}",
            "topic": "mission.partition.ready",
            "timestamp": datetime.now(UTC).isoformat(),
            "producer": settings.producer_name,
            "correlation_id": mission.mission_id,
            "payload_ref": (
                f"registry://missions/{mission.mission_id}/partitions/{partition.partition_id}"
            ),
            "schema": "missions.partition.v1",
            # Normalised so a lowercase DEFAULT_EVENT_PRIORITY cannot silently
            # fail validation below and drop the partition envelope (UPG-22).
            "priority": to_event_priority(settings.default_priority),
        }
        try:
            validator.validate(envelope)
        except Exception as exc:
            LOGGER.warning(
                "v2: failed to validate partition envelope for mission %s/%s: %s",
                mission.mission_id,
                partition.partition_id,
                exc,
            )
            metadata["scaling_partition_emitted_ids"] = sorted(already_emitted_ids)
            metadata["scaling_partition_event_count"] = emitted_count
            await asyncio.to_thread(
                _pkg().storage.update_mission_metadata,
                settings,
                mission.mission_id,
                metadata,
            )
            return mission

        payload = {
            "mission_id": mission.mission_id,
            "state": mission.state.value,
            "event_type": "MISSION_PARTITION_READY",
            "requested_target_language": mission.requested_target_language,
            "agent_id": specialist_agent_id,
            "selected_agent_id": specialist_agent_id,
            "assigned_specialist_agent_id": specialist_agent_id,
            "assigned_pod_manager_agent_id": pod_manager_agent_id,
            "partition": partition.to_dict(),
        }
        try:
            await redis_client.xadd(
                settings.state_stream,
                {
                    "envelope": json.dumps(envelope),
                    "payload": json.dumps(payload),
                    "event_type": "MISSION_PARTITION_READY",
                    "mission_id": mission.mission_id,
                    "state": mission.state.value,
                    "created_at": (
                        mission.created_at.isoformat()
                        if isinstance(mission.created_at, datetime)
                        else str(mission.created_at)
                    ),
                },
                maxlen=settings.max_stream_len,
                approximate=True,
            )
        except Exception as exc:
            LOGGER.warning(
                "v2: failed to emit partition event for mission %s/%s: %s",
                mission.mission_id,
                partition.partition_id,
                exc,
            )
            metadata["scaling_partition_emitted_ids"] = sorted(already_emitted_ids)
            metadata["scaling_partition_event_count"] = emitted_count
            await asyncio.to_thread(
                _pkg().storage.update_mission_metadata,
                settings,
                mission.mission_id,
                metadata,
            )
            return mission

        already_emitted_ids.add(partition.partition_id)
        emitted_count += 1

    metadata["scaling_partition_events_emitted"] = True
    metadata["scaling_partition_events_emitted_at"] = datetime.now(UTC).isoformat()
    metadata["scaling_partition_event_count"] = emitted_count
    metadata["scaling_partition_emitted_ids"] = sorted(already_emitted_ids)
    updated = await asyncio.to_thread(
        _pkg().storage.update_mission_metadata,
        settings,
        mission.mission_id,
        metadata,
    )
    return updated or mission


async def _persist_metadata(
    *,
    app: Any,
    settings: Any,
    validator: Any,
    emit_state_event_fn: Any,
    mission_id: str,
    metadata: dict[str, Any],
    emit_event_type: str | None = None,
    event_state: MissionState | None = None,
) -> Any | None:
    record = await asyncio.to_thread(
        _pkg().storage.update_mission_metadata,
        settings,
        mission_id,
        metadata,
    )
    if record is None or emit_event_type is None or event_state is None:
        return record

    await asyncio.to_thread(
        _pkg().storage.insert_mission_event,
        settings,
        mission_id,
        event_state,
        event_state,
        emit_event_type,
    )

    redis_ready = bool(getattr(app.state, "redis_ready", False))
    redis_client = getattr(app.state, "redis", None)
    if not redis_ready or redis_client is None:
        return record

    try:
        await emit_state_event_fn(
            settings=settings,
            validator=validator,
            redis_client=redis_client,
            mission=record,
            event_type=emit_event_type,
        )
    except Exception as exc:
        LOGGER.warning(
            "v2: failed to emit auxiliary event %s for mission %s: %s",
            emit_event_type,
            mission_id,
            exc,
        )
    return record


async def _resolve_attachment_content(
    *,
    mission_id: str,
    attachments: Any,
    settings: Any,
) -> list[dict[str, Any]]:
    """Convert mission attachments to dicts enriched with extracted document text.

    Each attachment is normalised to a dict (``filename``/``content_type``/
    ``purpose``/``content``). When the raw bytes are available (inline or in
    object storage) the document is parsed and its text placed in ``content`` so
    the PM prompt can embed it; otherwise the attachment degrades to metadata
    only. Never raises — intake proceeds even if every attachment fails to parse.
    """
    from ..document_parser import parse_document
    from ..is_agent import _attachment_field, _load_attachment_bytes

    resolved: list[dict[str, Any]] = []
    for att in attachments or []:
        filename = _attachment_field(att, "filename", "unknown")
        file_id = _attachment_field(att, "file_id", "unknown")
        purpose = _attachment_field(att, "purpose", "reference")
        content_type = _attachment_field(att, "content_type", "")

        existing = att.get("content") if isinstance(att, dict) else getattr(att, "content", None)
        extracted = str(existing).strip() if existing else None
        if not extracted:
            try:
                raw = _load_attachment_bytes(att, settings, mission_id, file_id)
            except Exception:  # noqa: BLE001 - degrade to metadata-only
                raw = None
            if raw is not None:
                extracted = parse_document(raw, content_type, filename)

        resolved.append(
            {
                "file_id": file_id,
                "filename": filename,
                "content_type": content_type,
                "purpose": purpose,
                "content": extracted or "",
            }
        )
    return resolved


def _classify_repo_knowledge_record(record: Any) -> tuple[str, str, Any] | None:
    if not isinstance(record, dict):
        return None
    content = record.get("content")
    if not isinstance(content, dict):
        return None
    text = str(content.get("combined_text") or "").strip()
    if not text:
        return None
    return str(content.get("kind") or ""), text, content.get("path")


async def load_repo_context(
    *,
    settings: Any,
    mission_id: str,
    repo_import: dict[str, Any],
) -> str | None:
    """Build a bounded repository-context text block for PM intake.

    Reads the ``mission_knowledge`` rows the Repo ZIP Import Phase 6 endpoint
    (``/internal/missions/{mission_id}/repo-import-index``) wrote for this
    mission — the ``repo_manifest`` and ``repo_summary`` records plus up to
    ``_MAX_REPO_CHUNK_RECORDS`` ``repo_source_chunk`` records — and merges
    them into one bounded block, truncating at ``_REPO_CONTEXT_MAX_CHARS`` so
    it stays compact enough for prompt inclusion (see
    docs/REPO_ZIP_IMPORT_MIGRATION_PLAN.md). Returns None when nothing is
    indexed yet or storage is unavailable — the caller degrades gracefully.
    """
    _ = repo_import  # reserved for future per-import filtering; unused today
    try:
        records = await asyncio.to_thread(_pkg().storage.list_knowledge, settings, mission_id, 200)
    except Exception as exc:
        LOGGER.warning("load_repo_context: failed to list knowledge for %s: %s", mission_id, exc)
        return None

    manifest_text: str | None = None
    summary_text: str | None = None
    chunk_texts: list[str] = []
    for record in records:
        classified = _classify_repo_knowledge_record(record)
        if classified is None:
            continue
        kind, text, path = classified
        if kind == "repo_manifest" and manifest_text is None:
            manifest_text = text
        elif kind == "repo_summary" and summary_text is None:
            summary_text = text
        elif kind == "repo_source_chunk" and len(chunk_texts) < _MAX_REPO_CHUNK_RECORDS:
            chunk_texts.append(f"# {path}\n{text}" if path else text)

    parts = [text for text in (manifest_text, summary_text) if text]
    parts.extend(chunk_texts)
    if not parts:
        return None
    merged = "\n\n".join(parts)
    if len(merged) > _REPO_CONTEXT_MAX_CHARS:
        merged = merged[:_REPO_CONTEXT_MAX_CHARS] + "\n...[truncated]"
    return merged


async def _record_pm_intake_artifacts(
    *,
    app: Any,
    mission: Any,
    mission_id: str,
    metadata: dict[str, Any],
    feature_contract: dict[str, Any],
    mission_charter: dict[str, Any],
) -> None:
    """Append PM intake chain events, artifact records, and audit trail."""
    if not _chain_event_exists(metadata, "MISSION_PM_INTAKE"):
        append_chain_event(
            metadata,
            event_type="MISSION_PM_INTAKE",
            agent_id=PM_AGENT_ID,
            details={
                "source": metadata.get("source", "mission-flow-v2"),
                "feature_contract_source": feature_contract.get("source"),
                "title": feature_contract.get("title"),
            },
        )
    if not _chain_event_exists(metadata, "FEATURE_CONTRACT_CREATED"):
        append_chain_event(
            metadata,
            event_type="FEATURE_CONTRACT_CREATED",
            agent_id=PM_AGENT_ID,
            details={
                "source": feature_contract.get("source"),
                "requirement_count": len(feature_contract.get("functional_requirements", [])),
                "acceptance_criteria_count": len(feature_contract.get("acceptance_criteria", [])),
                "human_approval_required": feature_contract.get("human_approval_required"),
            },
        )
    _record_artifact(
        metadata,
        stage="pm_intake",
        event_type="MISSION_PM_INTAKE",
        agent_id=PM_AGENT_ID,
        details={
            "source": metadata.get("source", "mission-flow-v2"),
            "feature_contract_source": feature_contract.get("source"),
            "mission_charter_id": mission_charter.get("charter_id"),
        },
    )
    await _pkg().record_audit_event(
        app,
        mission_id=mission_id,
        mission=mission,
        agent_id=PM_AGENT_ID,
        service_name="orchestrator",
        event_type="FEATURE_CONTRACT_CREATED",
        object_type="feature_contract",
        object_id="feature_contract",
        tool_name="llm_delegation",
        payload_summary={
            "source": feature_contract.get("source"),
            "title": feature_contract.get("title"),
            "requirement_count": len(feature_contract.get("functional_requirements", [])),
            "human_approval_required": feature_contract.get("human_approval_required"),
        },
        content_hash_source=feature_contract,
    )


async def _generate_and_record_aim(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    mission_id: str,
    metadata: dict[str, Any],
    mission_type: str,
    feature_contract: dict[str, Any],
) -> None:
    """Generate and record the Application Intelligence Map when required."""
    raw_ws_ref = metadata.get("workspace")
    ws_ref: dict[str, Any] = raw_ws_ref if isinstance(raw_ws_ref, dict) else {}
    workspace_id = str(metadata.get("workspace_id") or ws_ref.get("workspace_id") or "").strip() or None
    if not (
        mission_requires_aim(mission_type)
        and (isinstance(metadata.get("source_code"), str) or workspace_id is not None)
    ):
        return

    aim_kwargs: dict[str, Any] = {
        "mission_id": mission_id,
        "source_code": str(metadata.get("source_code") or ""),
        "prompt": str(mission.prompt or ""),
        "mission_type": mission_type,
        "requested_target_language": mission.requested_target_language,
        "feature_contract": feature_contract,
        "settings": settings,
    }
    if workspace_id is not None:
        aim_kwargs["workspace_id"] = workspace_id
    _src_filename = str(
        metadata.get("source_filename") or metadata.get("port_source_filename") or ""
    ).strip() or None
    if _src_filename is not None:
        aim_kwargs["source_filename"] = _src_filename
    try:
        aim = await _pkg().generate_aim(**aim_kwargs)
    except TypeError as exc:
        if "source_filename" in str(exc):
            aim_kwargs.pop("source_filename", None)
            try:
                aim = await _pkg().generate_aim(**aim_kwargs)
            except TypeError as exc2:
                if "workspace_id" not in str(exc2):
                    raise
                aim_kwargs.pop("workspace_id", None)
                aim = await _pkg().generate_aim(**aim_kwargs)
        elif "workspace_id" in str(exc):
            aim_kwargs.pop("workspace_id", None)
            aim = await _pkg().generate_aim(**aim_kwargs)
        else:
            raise
    metadata["application_intelligence_map"] = aim
    if not _chain_event_exists(metadata, "MISSION_AIM_GENERATED"):
        append_chain_event(
            metadata,
            event_type="MISSION_AIM_GENERATED",
            agent_id=CEO_AGENT_ID,
            details={
                "aim_id": aim.get("aim_id"),
                "primary_language": aim.get("primary_language"),
                "detected_languages": aim.get("detected_languages", []),
                "files_analyzed": (aim.get("extraction_summary") or {}).get(
                    "files_analyzed", 0
                ),
                "total_functions": aim.get("total_functions", 0),
                "total_classes": aim.get("total_classes", 0),
                "complexity": aim.get("complexity_assessment"),
                "human_approval_recommended": aim.get("human_approval_recommended", False),
                "source": aim.get("source"),
            },
        )
    _record_artifact(
        metadata,
        stage="aim",
        event_type="MISSION_AIM_GENERATED",
        agent_id=CEO_AGENT_ID,
        details={
            "aim_id": aim.get("aim_id"),
            "schema_version": aim.get("schema_version"),
            "source": aim.get("source"),
            "model_provider": aim.get("model_provider"),
            "model": aim.get("model"),
        },
    )
    await _pkg().record_audit_event(
        app,
        mission_id=mission_id,
        mission=mission,
        agent_id=CEO_AGENT_ID,
        service_name="orchestrator",
        event_type="MISSION_AIM_GENERATED",
        object_type="application_intelligence_map",
        object_id=str(aim.get("aim_id") or "application_intelligence_map"),
        tool_name="aim_generator",
        payload_summary={
            "source": aim.get("source"),
            "primary_language": aim.get("primary_language"),
            "files_analyzed": (aim.get("extraction_summary") or {}).get(
                "files_analyzed", 0
            ),
            "human_approval_recommended": aim.get("human_approval_recommended", False),
        },
        content_hash_source=aim,
    )


async def _record_ceo_delegation_artifacts(
    *,
    app: Any,
    mission: Any,
    mission_id: str,
    metadata: dict[str, Any],
    normalized: dict[str, Any],
    pod_manager_agent_id: str,
    specialist_agent_id: str,
    mission_contract: dict[str, Any],
    logic_clusters: dict[str, Any],
) -> list[Any]:
    """Append CEO delegation/contract/cluster chain events, artifacts, and audit trail."""
    clusters = logic_clusters.get("clusters") if isinstance(logic_clusters, dict) else []
    if not _chain_event_exists(metadata, "MISSION_CEO_DELEGATED"):
        append_chain_event(
            metadata,
            event_type="MISSION_CEO_DELEGATED",
            agent_id=CEO_AGENT_ID,
            details={
                "target_agent_id": pod_manager_agent_id,
                "specialist_agent_id": specialist_agent_id,
                "source": normalized.get("source"),
                "llm_route": normalized.get("llm_route"),
                "model_provider": normalized.get("model_provider"),
                "model": normalized.get("model"),
            },
        )
    if not _chain_event_exists(metadata, "MISSION_CONTRACT_GENERATED"):
        append_chain_event(
            metadata,
            event_type="MISSION_CONTRACT_GENERATED",
            agent_id=CEO_AGENT_ID,
            details={
                "source": mission_contract.get("source"),
                "output_format": mission_contract.get("output_format"),
                "requirement_count": len(mission_contract.get("logicnode_requirements", [])),
                "acceptance_criteria_count": len(
                    mission_contract.get("acceptance_criteria", [])
                ),
                "model_provider": mission_contract.get("model_provider"),
                "model": mission_contract.get("model"),
            },
        )
    if not _chain_event_exists(metadata, "LOGIC_CLUSTERS_DECOMPOSED"):
        append_chain_event(
            metadata,
            event_type="LOGIC_CLUSTERS_DECOMPOSED",
            agent_id=CEO_AGENT_ID,
            details={
                "source": logic_clusters.get("source"),
                "cluster_count": len(clusters) if isinstance(clusters, list) else 0,
                "model_provider": logic_clusters.get("model_provider"),
                "model": logic_clusters.get("model"),
            },
        )
    if not _chain_event_exists(metadata, "CEO_REASONING_SUMMARY"):
        support_agent_flags = _extract_support_agent_flags(
            normalized,
            str(metadata.get("mission_type") or "BUILD_NEW"),
        )
        metadata["ceo_support_agent_flags"] = support_agent_flags
        append_chain_event(
            metadata,
            event_type="CEO_REASONING_SUMMARY",
            agent_id=CEO_AGENT_ID,
            details={
                "delegation_rationale": normalized.get("rationale"),
                "contract_summary": mission_contract.get("contract_summary"),
                "cluster_count": len(clusters) if isinstance(clusters, list) else 0,
                "cross_pod_flags": _extract_cross_pod_flags(logic_clusters),
                "support_agent_flags": support_agent_flags,
            },
        )
    _record_artifact(
        metadata,
        stage="ceo_delegated",
        event_type="MISSION_CEO_DELEGATED",
        agent_id=CEO_AGENT_ID,
        details={
            "target_agent_id": pod_manager_agent_id,
            "specialist_agent_id": specialist_agent_id,
            "source": normalized.get("source"),
            "llm_route": normalized.get("llm_route"),
            "model_provider": normalized.get("model_provider"),
            "model": normalized.get("model"),
        },
    )
    _record_artifact(
        metadata,
        stage="mission_contract",
        event_type="MISSION_CONTRACT_GENERATED",
        agent_id=CEO_AGENT_ID,
        details={
            "source": mission_contract.get("source"),
            "output_format": mission_contract.get("output_format"),
            "requirement_count": len(mission_contract.get("logicnode_requirements", [])),
        },
    )
    _record_artifact(
        metadata,
        stage="logic_clusters",
        event_type="LOGIC_CLUSTERS_DECOMPOSED",
        agent_id=CEO_AGENT_ID,
        details={
            "source": logic_clusters.get("source"),
            "cluster_count": len(clusters) if isinstance(clusters, list) else 0,
        },
    )
    await _pkg().record_audit_event(
        app,
        mission_id=mission_id,
        mission=mission,
        agent_id=CEO_AGENT_ID,
        service_name="orchestrator",
        event_type="AGENT_DELEGATION_PLANNED",
        object_type="delegation",
        object_id="ceo",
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
    await _pkg().record_audit_event(
        app,
        mission_id=mission_id,
        mission=mission,
        agent_id=CEO_AGENT_ID,
        service_name="orchestrator",
        event_type="MISSION_CONTRACT_GENERATED",
        object_type="mission_contract",
        object_id="mission_contract",
        tool_name="llm_delegation",
        payload_summary={
            "source": mission_contract.get("source"),
            "output_format": mission_contract.get("output_format"),
            "requirement_count": len(mission_contract.get("logicnode_requirements", [])),
            "acceptance_criteria_count": len(mission_contract.get("acceptance_criteria", [])),
        },
        content_hash_source=mission_contract,
    )
    await _pkg().record_audit_event(
        app,
        mission_id=mission_id,
        mission=mission,
        agent_id=CEO_AGENT_ID,
        service_name="orchestrator",
        event_type="LOGIC_CLUSTERS_DECOMPOSED",
        object_type="logic_clusters",
        object_id="logic_clusters",
        tool_name="llm_delegation",
        payload_summary={
            "source": logic_clusters.get("source"),
            "cluster_count": len(clusters) if isinstance(clusters, list) else 0,
        },
        content_hash_source=logic_clusters,
    )
    return clusters if isinstance(clusters, list) else []
