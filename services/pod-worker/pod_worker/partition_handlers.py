"""Partitioned mission event handlers for scaled-out Pod Workers."""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from typing import Any

import redis.asyncio as redis

from .mission_handlers import extract_mission_logicnodes, persist_refined_ir_to_store
from .refined_ir import build_refined_ir_module


def _worker_main() -> Any:
    module = sys.modules.get("pod_worker.main")
    if module is not None:
        return module
    from pod_worker import main as worker_main

    return worker_main


async def _handoff_refined_ir(mission_id: str, module: Any) -> None:
    await _worker_main()._handoff_refined_ir(mission_id, module)


async def handle_partition_ready(redis_client: redis.Redis, payload: dict[str, Any]) -> None:
    """Handle a ``MISSION_PARTITION_READY`` event for scaled-out mission partitions."""
    wm = _worker_main()
    mission_id = str(payload.get("mission_id", ""))
    part_id = wm._partition_id(payload)
    if not mission_id or not part_id:
        return

    target = payload.get("requested_target_language")
    target_language = str(target).lower() if isinstance(target, str) else ""
    if not wm._mission_targets_supported_language(target_language):
        return
    if not await wm._mission_matches_agent_binding(mission_id, payload):
        return

    mission_snapshot = await wm._fetch_mission_snapshot(mission_id)
    mission_metadata = (
        mission_snapshot.get("metadata") if isinstance(mission_snapshot, dict) else {}
    )
    resolved_agent_id = (
        wm._agent_id_from_payload(payload)
        or wm._agent_id_from_metadata(mission_metadata)
        or await wm._fetch_mission_agent_id(mission_id)
        or wm._default_agent_id_for_event("MISSION_RUNNING", target_language)
        or "UNBOUND"
    )
    if resolved_agent_id == "UNBOUND":
        return

    await wm._post_agent_heartbeat(
        agent_id=resolved_agent_id,
        mission_id=mission_id,
        state="RUNNING",
        queue_depth=1,
        workload_pct=64,
        metadata={"event_type": "MISSION_PARTITION_READY", "partition_id": part_id},
    )

    source_code = (
        payload.get("source_code")
        or (mission_metadata.get("source_code") if isinstance(mission_metadata, dict) else None)
        or ""
    )
    source_code = wm._subset_source_bundle(source_code, wm._partition_items(payload))
    source_file = str(
        payload.get("source_file")
        or (mission_metadata.get("source_file") if isinstance(mission_metadata, dict) else None)
        or source_code
    )
    extraction_language = target_language or "python"
    extraction_summary, extracted_logicnodes = await extract_mission_logicnodes(
        wm=wm,
        mission_id=mission_id,
        target_language=target_language,
        extraction_language=extraction_language,
        source_code=source_code,
        source_file=source_file,
        resolved_agent_id=resolved_agent_id,
        mission_metadata=mission_metadata,
    )

    execution_started_at = datetime.now(UTC).isoformat()
    await wm._emit_audit_event(
        mission_id=mission_id,
        agent_id=resolved_agent_id,
        event_type="AGENT_EXECUTION_STARTED",
        status="STARTED",
        object_type="agent_execution",
        object_id=resolved_agent_id,
        payload_summary={
            "agent_id": resolved_agent_id,
            "event_type": "MISSION_PARTITION_READY",
            "partition_id": part_id,
        },
    )
    try:
        agent_pipeline = wm._run_agent_pipeline(
            mission_id=mission_id,
            resolved_agent_id=resolved_agent_id,
            payload={
                **payload,
                "source_payload": source_code,
                "requested_target_language": extraction_language,
                "agent_id": resolved_agent_id,
                "partition_id": part_id,
                "partition_items": wm._partition_items(payload),
            },
            extracted_logicnodes=extracted_logicnodes,
        )
    except Exception as exc:
        await wm._emit_audit_event(
            mission_id=mission_id,
            agent_id=resolved_agent_id,
            event_type="AGENT_EXECUTION_COMPLETED",
            status="ERROR",
            object_type="agent_execution",
            object_id=resolved_agent_id,
            started_at=execution_started_at,
            ended_at=datetime.now(UTC).isoformat(),
            payload_summary={
                "agent_id": resolved_agent_id,
                "partition_id": part_id,
                "error": str(exc),
            },
        )
        raise

    final_logicnodes = wm._apply_partition_suffix(
        agent_pipeline["logicnodes"] or extracted_logicnodes,
        part_id,
    )
    refined_ir_module = build_refined_ir_module(
        mission_id=mission_id,
        agent_id=resolved_agent_id,
        source_language=extraction_language,
        target_language=target_language or extraction_language,
        logicnodes=final_logicnodes,
        source_ref=f"mission://{mission_id}/partitions/{part_id}",
    )
    refined_ir_store_record, refined_ir_status = persist_refined_ir_to_store(
        wm=wm,
        refined_ir_module=refined_ir_module,
        mission_id=mission_id,
        resolved_agent_id=resolved_agent_id,
        context_label=f"mission {mission_id} partition {part_id}",
    )
    await _handoff_refined_ir(mission_id, refined_ir_module)

    if refined_ir_store_record is not None:
        await wm._emit_audit_event(
            mission_id=mission_id,
            agent_id=resolved_agent_id,
            event_type="TOOL_REFINED_IR_WRITTEN",
            status=refined_ir_status,
            object_type="refined_ir",
            object_id=f"{mission_id}:{part_id}",
            tool_name="refined_ir",
            payload_summary=refined_ir_store_record,
        )

    for logicnode in final_logicnodes:
        node_id = str(logicnode.get("node_id", "")).strip() or (
            f"{wm.POD_NAME}.core.{mission_id}.{part_id}"
        )
        node_payload = wm._coerce_schema_node(
            logicnode,
            node_id=node_id,
            extraction_language=extraction_language,
            target_language=target_language,
            agent_id=resolved_agent_id,
        )
        node_payload["payload"]["partition_id"] = part_id
        await wm._request(
            "POST",
            "/internal/logicnodes",
            json_body={
                "mission_id": mission_id,
                "node_id": node_id,
                "node": node_payload,
            },
            agent_id=resolved_agent_id,
        )

    (
        partition_logicnodes,
        partition_artifacts,
        partition_report,
    ) = wm._logicnode_report_payload(agent_pipeline)
    partition_logicnodes = wm._apply_partition_suffix(
        partition_logicnodes or final_logicnodes,
        part_id,
    )

    await wm._request(
        "POST",
        "/internal/knowledge",
        json_body={
            "mission_id": mission_id,
            "knowledge_id": f"{wm.POD_NAME}.partition.{part_id}.{mission_id}",
            "content": {
                "summary": partition_report.get(
                    "summary",
                    f"{wm.POD_NAME} completed partition {part_id}.",
                ),
                "metadata": {
                    "pod_name": wm.POD_NAME,
                    "source": "pod-worker",
                    "partition_id": part_id,
                    "assigned_items": wm._partition_items(payload),
                    "extraction": extraction_summary,
                    "agent_id": resolved_agent_id,
                    "agent_category": getattr(agent_pipeline["agent"], "category", "specialist"),
                    "agent_result": wm._safe_to_dict(agent_pipeline["result"]),
                    "validation": wm._safe_to_dict(agent_pipeline["validation"]),
                    "report": partition_report,
                    "refined_ir_module": refined_ir_module.model_dump(by_alias=True),
                    "refined_ir_store": refined_ir_store_record,
                },
            },
        },
        agent_id=resolved_agent_id,
    )
    await wm._emit_audit_event(
        mission_id=mission_id,
        agent_id=resolved_agent_id,
        event_type="AGENT_REPORT_PERSISTED",
        object_type="knowledge",
        object_id=f"{wm.POD_NAME}.partition.{part_id}.{mission_id}",
        payload_summary={
            "agent_id": resolved_agent_id,
            "partition_id": part_id,
            "artifact_count": len(partition_artifacts),
        },
    )

    await wm._request(
        "POST",
        f"/internal/missions/{mission_id}/partition-results",
        json_body={
            "partition_id": part_id,
            "instance_index": int(wm._partition_payload(payload).get("instance_index", 0)),
            "agent_id": resolved_agent_id,
            "logicnodes": partition_logicnodes,
            "artifacts": partition_artifacts,
            "report": partition_report,
        },
        agent_id=resolved_agent_id,
    )
    await wm._emit_audit_event(
        mission_id=mission_id,
        agent_id=resolved_agent_id,
        event_type="AGENT_EXECUTION_COMPLETED",
        object_type="agent_execution",
        object_id=resolved_agent_id,
        started_at=execution_started_at,
        ended_at=datetime.now(UTC).isoformat(),
        payload_summary={
            "agent_id": resolved_agent_id,
            "partition_id": part_id,
            "logicnode_count": len(partition_logicnodes),
            "artifact_count": len(partition_artifacts),
            "validation": wm._summarize_mapping(wm._safe_to_dict(agent_pipeline["validation"])),
        },
    )

    await wm._publish_event(
        redis_client,
        "pod.standard.ready",
        mission_id,
        {
            "mission_id": mission_id,
            "pod_name": wm.POD_NAME,
            "event_type": "MISSION_PARTITION_COMPLETE",
            "state": payload.get("state", "RUNNING"),
            "agent_id": resolved_agent_id,
            "partition_id": part_id,
        },
    )
    await wm._post_agent_heartbeat(
        agent_id=resolved_agent_id,
        mission_id=mission_id,
        state="ACTIVE",
        queue_depth=0,
        workload_pct=18,
        metadata={
            "event_type": "MISSION_PARTITION_READY",
            "partition_id": part_id,
            "status": "complete",
        },
    )
