"""Mission event handlers for Pod Worker state-stream processing."""

from __future__ import annotations

import logging
import sys
import time
from datetime import UTC, datetime
from typing import Any

import redis.asyncio as redis

from .refined_ir import build_refined_ir_module, write_refined_ir_module

LOGGER = logging.getLogger("pod_worker.main")


def _worker_main() -> Any:
    module = sys.modules.get("pod_worker.main")
    if module is not None:
        return module
    from pod_worker import main as worker_main

    return worker_main


async def _handoff_refined_ir(mission_id: str, module: Any) -> None:
    await _worker_main()._handoff_refined_ir(mission_id, module)


async def extract_mission_logicnodes(
    *,
    wm: Any,
    mission_id: str,
    target_language: str,
    extraction_language: str,
    source_code: str,
    source_file: str,
    resolved_agent_id: str,
    mission_metadata: Any,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Run language extraction for *source_code* and build schema-ready LogicNodes."""
    extraction_summary: dict[str, Any] = {
        "language": extraction_language,
        "concepts_found": 0,
    }
    extracted_logicnodes: list[dict[str, Any]] = []
    focus_domains = wm._focus_domains_for_pod(mission_metadata)
    doc_context = await wm._fetch_doc_context(mission_id, extraction_language)

    if source_code:
        started = time.perf_counter()
        extractor = wm._get_extractor(extraction_language)
        result = extractor.extract(
            source_code,
            focus_domains=focus_domains,
            doc_context=doc_context,
        )
        wm.EXTRACTION_LATENCY.labels(pod_name=wm.POD_NAME, agent_id=resolved_agent_id).observe(
            time.perf_counter() - started
        )
        wm.CONCEPTS_EXTRACTED.labels(
            pod_name=wm.POD_NAME,
            agent_id=resolved_agent_id,
            language=extraction_language,
        ).inc(len(result.concepts))
        extraction_summary = result.summary
        extraction_summary["focus_domains"] = focus_domains
        extraction_summary["doc_context_ready"] = bool(doc_context)
        extracted_logicnodes = wm._logicnodes_from_extraction(
            mission_id=mission_id,
            target_language=target_language,
            extraction_language=extraction_language,
            concepts=result.concepts,
            source_file=source_file,
            agent_id=resolved_agent_id,
            # AST-derived signatures live on a sibling list; pass them so
            # types.in/types.out can be populated where they exist (UPG-31).
            # Read defensively: an extractor result without structural info
            # must degrade to empty types, never fail the mission.
            functions=getattr(result, "functions", None),
        )

    if not extracted_logicnodes:
        extracted_logicnodes = [
            wm._routing_stub_logicnode(
                mission_id=mission_id,
                extraction_language=extraction_language,
                target_language=target_language,
                agent_id=resolved_agent_id,
            )
        ]

    for logicnode in extracted_logicnodes:
        logicnode["agent_id"] = resolved_agent_id

    return extraction_summary, extracted_logicnodes


def persist_refined_ir_to_store(
    *,
    wm: Any,
    refined_ir_module: Any,
    mission_id: str,
    resolved_agent_id: str,
    context_label: str,
) -> tuple[dict[str, Any] | None, str]:
    """Write *refined_ir_module* to ``REFINED_IR_STORE_PATH`` when configured."""
    if not wm.REFINED_IR_STORE_PATH:
        return None, "SUCCESS"
    try:
        store_record = write_refined_ir_module(
            refined_ir_module,
            store_root=wm.REFINED_IR_STORE_PATH,
            mission_id=mission_id,
            agent_id=resolved_agent_id,
        )
        return (
            {
                "path": store_record.relative_path,
                "git_commit": store_record.git_commit,
                "sha256": store_record.sha256,
            },
            "SUCCESS",
        )
    except Exception as exc:
        LOGGER.exception("refined_ir write failed for %s", context_label)
        return {"error": str(exc)}, "ERROR"


async def handle_pod_manager_assignment(
    redis_client: redis.Redis,
    payload: dict[str, Any],
) -> None:
    """Claim and process a ``MISSION_POD_MANAGER_ASSIGNED`` event."""
    wm = _worker_main()
    mission_id = str(payload.get("mission_id", ""))
    if not mission_id:
        return

    target = payload.get("requested_target_language")
    target_language = str(target).lower() if isinstance(target, str) else ""
    if not wm._mission_targets_supported_language(target_language):
        # Counted, not silent: the language gate and the agent-binding gate below
        # key off different fields, so a mission routed to a pod manager that does
        # not own its language is rejected by *every* pod -- one on language, the
        # rest on binding. Without this counter that leaves no trace anywhere.
        wm.BINDING_SKIPS.labels(pod_name=wm.POD_NAME, reason="language-mismatch").inc()
        return
    if not await wm._mission_matches_agent_binding(mission_id, payload):
        return

    mission_snapshot = await wm._fetch_mission_snapshot(mission_id)
    metadata = mission_snapshot.get("metadata") if isinstance(mission_snapshot, dict) else {}
    resolved_agent_id = (
        wm._agent_id_from_payload(payload)
        or wm._agent_id_from_metadata(metadata)
        or await wm._fetch_mission_agent_id(mission_id)
        or wm._default_agent_id_for_event("MISSION_POD_MANAGER_ASSIGNED", target_language)
        or "UNBOUND"
    )
    if resolved_agent_id == "UNBOUND":
        return

    await wm._post_agent_heartbeat(
        agent_id=resolved_agent_id,
        mission_id=mission_id,
        state="RUNNING",
        queue_depth=1,
        workload_pct=44,
        metadata={"event_type": "MISSION_POD_MANAGER_ASSIGNED"},
    )

    if await wm._has_assignment(mission_id):
        return

    details = {
        "assigned_by": "pod-worker",
        "pod_name": wm.POD_NAME,
        "agent_id": resolved_agent_id,
        "supported_languages": sorted(wm.SUPPORTED_LANGUAGES),
        "reason": "pod-manager-routing",
    }
    assignment_response = await wm._request(
        "POST",
        "/internal/pod-assignment",
        json_body={
            "mission_id": mission_id,
            "pod_name": wm.POD_NAME,
            "metadata": details,
        },
        agent_id=resolved_agent_id,
    )
    if assignment_response.status_code == 409:
        # Another pod holds the claim. Provisional (orchestrator) rows do not
        # reach here -- the storage layer lets a claim supersede those.
        LOGGER.info(
            "pod %s yielding mission %s: already claimed by another pod",
            wm.POD_NAME,
            mission_id,
        )
        return
    if assignment_response.status_code >= 400:
        LOGGER.warning(
            "pod %s could not claim mission %s: pod-assignment returned %s",
            wm.POD_NAME,
            mission_id,
            assignment_response.status_code,
        )
        return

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
            "event_type": "MISSION_POD_MANAGER_ASSIGNED",
        },
    )
    try:
        agent_pipeline = wm._run_agent_pipeline(
            mission_id=mission_id,
            resolved_agent_id=resolved_agent_id,
            payload={
                **payload,
                "pod_manager_agent_id": resolved_agent_id,
                "specialist_agent_id": (
                    metadata.get("assigned_specialist_agent_id")
                    if isinstance(metadata, dict)
                    else None
                ),
                "requested_target_language": target_language,
            },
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
            payload_summary={"agent_id": resolved_agent_id, "error": str(exc)},
        )
        raise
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
            "category": getattr(agent_pipeline["agent"], "category", "pod_manager"),
            "validation": wm._summarize_mapping(wm._safe_to_dict(agent_pipeline["validation"])),
        },
    )

    await wm._request(
        "POST",
        "/internal/knowledge",
        json_body={
            "mission_id": mission_id,
            "knowledge_id": f"{wm.POD_NAME}.pod-manager.{mission_id}",
            "content": {
                "summary": wm._safe_to_dict(agent_pipeline["report"]).get(
                    "summary",
                    f"{resolved_agent_id} accepted pod assignment.",
                ),
                "metadata": {
                    "pod_name": wm.POD_NAME,
                    "source": "pod-worker",
                    "agent_id": resolved_agent_id,
                    "agent_category": getattr(
                        agent_pipeline["agent"], "category", "pod_manager"
                    ),
                    "validation": wm._safe_to_dict(agent_pipeline["validation"]),
                    "report": wm._safe_to_dict(agent_pipeline["report"]),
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
        object_id=f"{wm.POD_NAME}.pod-manager.{mission_id}",
        payload_summary={"agent_id": resolved_agent_id, "category": "pod_manager"},
    )

    await wm._publish_event(
        redis_client,
        f"cluster.assigned.{wm.POD_NAME}",
        mission_id,
        {
            "mission_id": mission_id,
            "pod_name": wm.POD_NAME,
            "event_type": "MISSION_POD_ASSIGNED",
            "state": payload.get("state", "POD_ASSIGNED"),
            "agent_id": resolved_agent_id,
        },
    )
    await wm._post_agent_heartbeat(
        agent_id=resolved_agent_id,
        mission_id=mission_id,
        state="ACTIVE",
        queue_depth=0,
        workload_pct=28,
        metadata={"event_type": "MISSION_POD_MANAGER_ASSIGNED", "status": "complete"},
    )


async def handle_running_mission(redis_client: redis.Redis, payload: dict[str, Any]) -> None:
    """Handle a ``MISSION_RUNNING`` event: extract LogicNodes, project RIR, and report."""
    wm = _worker_main()
    mission_id = str(payload.get("mission_id", ""))
    if not mission_id:
        return

    target = payload.get("requested_target_language")
    target_language = str(target).lower() if isinstance(target, str) else ""
    if not wm._mission_targets_supported_language(target_language):
        wm.BINDING_SKIPS.labels(pod_name=wm.POD_NAME, reason="language-mismatch").inc()
        return
    if not await wm._mission_matches_agent_binding(mission_id, payload):
        return
    has_assignment = await wm._has_assignment(mission_id)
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
    if (
        isinstance(mission_metadata, dict)
        and mission_metadata.get("scaling_active") is True
        and isinstance(mission_metadata.get("scaling_decision"), dict)
        and int(mission_metadata.get("scaling_decision", {}).get("instance_count", 1)) > 1
    ):
        return

    await wm._post_agent_heartbeat(
        agent_id=resolved_agent_id,
        mission_id=mission_id,
        state="RUNNING",
        queue_depth=1,
        workload_pct=56,
        metadata={"event_type": "MISSION_RUNNING"},
    )

    if not has_assignment:
        details = {
            "assigned_by": "pod-worker",
            "pod_name": wm.POD_NAME,
            "agent_id": resolved_agent_id,
            "supported_languages": sorted(wm.SUPPORTED_LANGUAGES),
            "reason": "language-match",
        }
        assignment_response = await wm._request(
            "POST",
            "/internal/pod-assignment",
            json_body={
                "mission_id": mission_id,
                "pod_name": wm.POD_NAME,
                "metadata": details,
            },
            agent_id=resolved_agent_id,
        )
        if assignment_response.status_code >= 400 and assignment_response.status_code != 409:
            LOGGER.warning(
                "pod %s could not claim running mission %s: pod-assignment returned %s",
                wm.POD_NAME,
                mission_id,
                assignment_response.status_code,
            )
            return

    # source_code may arrive directly in the state-stream event (future) or
    # be stored in mission metadata (current path: gateway stores it there so
    # workers can retrieve it via the mission snapshot fetched above).
    source_code = (
        payload.get("source_code")
        or (mission_metadata.get("source_code") if isinstance(mission_metadata, dict) else None)
        or ""
    )
    source_file = str(
        payload.get("source_file")
        or (mission_metadata.get("source_file") if isinstance(mission_metadata, dict) else None)
        or source_code
    )
    extraction_language = target_language or "python"  # default Pod A primary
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
        payload_summary={"agent_id": resolved_agent_id, "event_type": "MISSION_RUNNING"},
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
            payload_summary={"agent_id": resolved_agent_id, "error": str(exc)},
        )
        raise

    final_logicnodes = agent_pipeline["logicnodes"] or extracted_logicnodes
    refined_ir_module = build_refined_ir_module(
        mission_id=mission_id,
        agent_id=resolved_agent_id,
        source_language=extraction_language,
        target_language=target_language or extraction_language,
        logicnodes=final_logicnodes,
        source_ref=f"mission://{mission_id}",
    )
    refined_ir_store_record, refined_ir_status = persist_refined_ir_to_store(
        wm=wm,
        refined_ir_module=refined_ir_module,
        mission_id=mission_id,
        resolved_agent_id=resolved_agent_id,
        context_label=f"mission {mission_id}",
    )
    await _handoff_refined_ir(mission_id, refined_ir_module)

    if refined_ir_store_record is not None:
        await wm._emit_audit_event(
            mission_id=mission_id,
            agent_id=resolved_agent_id,
            event_type="TOOL_REFINED_IR_WRITTEN",
            status=refined_ir_status,
            object_type="refined_ir",
            object_id=mission_id,
            tool_name="refined_ir",
            payload_summary=refined_ir_store_record,
        )
    for logicnode in final_logicnodes:
        node_id = str(logicnode.get("node_id", "")).strip() or f"{wm.POD_NAME}.core.{mission_id}"
        node_payload = wm._coerce_schema_node(
            logicnode,
            node_id=node_id,
            extraction_language=extraction_language,
            target_language=target_language,
            agent_id=resolved_agent_id,
        )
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

    await wm._request(
        "POST",
        "/internal/knowledge",
        json_body={
            "mission_id": mission_id,
            "knowledge_id": f"{wm.POD_NAME}.assignment.{mission_id}",
            "content": {
                "summary": wm._safe_to_dict(agent_pipeline["report"]).get(
                    "summary",
                    f"{wm.POD_NAME} accepted mission for specialist routing.",
                ),
                "metadata": {
                    "pod_name": wm.POD_NAME,
                    "source": "pod-worker",
                    "extraction": extraction_summary,
                    "agent_id": resolved_agent_id,
                    "agent_category": getattr(agent_pipeline["agent"], "category", "specialist"),
                    "agent_result": wm._safe_to_dict(agent_pipeline["result"]),
                    "validation": wm._safe_to_dict(agent_pipeline["validation"]),
                    "report": wm._safe_to_dict(agent_pipeline["report"]),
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
        object_id=f"{wm.POD_NAME}.assignment.{mission_id}",
        payload_summary={
            "agent_id": resolved_agent_id,
            "logicnode_count": len(final_logicnodes),
            "artifact_count": len(
                wm._safe_to_dict(agent_pipeline["result"]).get("artifacts", []) or []
            ),
        },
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
            "category": getattr(agent_pipeline["agent"], "category", "specialist"),
            "logicnode_count": len(final_logicnodes),
            "validation": wm._summarize_mapping(wm._safe_to_dict(agent_pipeline["validation"])),
        },
    )

    await wm._publish_event(
        redis_client,
        f"cluster.assigned.{wm.POD_NAME}",
        mission_id,
        {
            "mission_id": mission_id,
            "pod_name": wm.POD_NAME,
            "event_type": "MISSION_POD_ASSIGNED",
            "state": payload.get("state", "RUNNING"),
            "agent_id": resolved_agent_id,
        },
    )
    await wm._publish_event(
        redis_client,
        "pod.standard.ready",
        mission_id,
        {
            "mission_id": mission_id,
            "pod_name": wm.POD_NAME,
            "event_type": "POD_READY",
            "state": payload.get("state", "RUNNING"),
            "agent_id": resolved_agent_id,
        },
    )
    await wm._post_agent_heartbeat(
        agent_id=resolved_agent_id,
        mission_id=mission_id,
        state="ACTIVE",
        queue_depth=0,
        workload_pct=24,
        metadata={"event_type": "MISSION_RUNNING", "status": "complete"},
    )
