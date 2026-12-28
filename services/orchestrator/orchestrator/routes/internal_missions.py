"""Internal mission inspection, PM intake, SOW, broker health, and partition routes."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from ..audit_events import summarize_mapping
from ..auth import AuthContext, enforce_mission_tenant_access
from ..models import MissionState, PodAssignmentUpsert
from ._deps import INTERNAL_AUTH_DEP
from .internal_helpers import _agent_id_from_metadata, _normalize_pm_mission_type

router = APIRouter()

# Bounds on what is copied into mission metadata from the Refined-IR module.
# Behavioural equivalence caps execution at 25 vectors, so storing more than
# it can run only inflates the record.
_REFINED_IR_MAX_FUNCTIONS = 25
_REFINED_IR_MAX_VECTORS_PER_FN = 3


def _internal() -> Any:
    """Resolve the public ``routes.internal`` façade so test monkeypatches apply."""
    from . import internal as mod

    return mod


@router.post("/internal/pod-assignment")
async def upsert_pod_assignment(
    request: Request,
    payload: PodAssignmentUpsert,
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main

    internal = _internal()
    app = request.app
    await _main._ensure_db_ready(app)
    mission = await _main._fetch_existing_mission(app, payload.mission_id)

    assigned_at = payload.assigned_at or datetime.now(UTC).isoformat()
    try:
        record = await asyncio.to_thread(
            internal.storage.upsert_pod_assignment,
            app.state.settings,
            payload.mission_id,
            payload.pod_name,
            payload.metadata,
            assigned_at,
        )
        await internal.record_audit_event(
            app,
            mission_id=payload.mission_id,
            mission=mission,
            agent_id=(
                _agent_id_from_metadata(payload.metadata)
                or _agent_id_from_metadata(mission.metadata)
                or "SYSTEM"
            ),
            service_name="orchestrator",
            event_type="MISSION_POD_ASSIGNMENT_WRITTEN",
            object_type="pod_assignment",
            object_id=payload.pod_name,
            payload_summary={
                "pod_name": payload.pod_name,
                "metadata": summarize_mapping(payload.metadata),
            },
        )
        return dict(record)
    except internal.storage.PodAssignmentConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "mission already assigned to a different pod",
                "assignment": exc.existing_assignment,
            },
        ) from exc


@router.post("/internal/pm/feature-contract")
async def create_pm_feature_contract(
    request: Request,
    payload: dict[str, Any],
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    from ..aim_generator import generate_workspace_aim, load_workspace_aim
    from ..language_maturity import format_language_maturity_summary
    from ..llm_delegation import config as llm_config
    from ..llm_delegation.config import current_vault_secrets
    from ..workspace import MissionWorkspace, WorkspaceError
    from ..workspace_indexer import (
        index_workspace,
        load_workspace_index,
        search_workspace_chunks,
    )

    internal = _internal()
    prompt = str(payload.get("prompt") or payload.get("request") or "").strip()
    source_code = payload.get("source_code")
    if len(prompt) < 3:
        raise HTTPException(status_code=400, detail="prompt must be at least 3 characters")

    mission_type = _normalize_pm_mission_type(payload.get("mission_type"))
    depth_mode = str(payload.get("depth_mode") or "STANDARD").strip().upper()
    output_mode = str(payload.get("output_mode") or "FULL_BUILD").strip().upper()
    requested_target_language = payload.get("requested_target_language")
    if requested_target_language is None:
        requested_target_language = payload.get("requestedTargetLanguage")
    if requested_target_language is not None:
        requested_target_language = str(requested_target_language).strip() or None

    conv_ctx = payload.get("conversation_context")
    workspace_id = str(
        payload.get("workspace_id")
        or (conv_ctx.get("workspace_id") if isinstance(conv_ctx, dict) else "")
        or ""
    ).strip()
    workspace_aim: dict[str, Any] | None = (
        payload.get("workspace_aim")
        if isinstance(payload.get("workspace_aim"), dict)
        else None
    )
    workspace_chunks: list[dict[str, Any]] | None = None
    settings = getattr(request.app.state, "settings", None)
    if workspace_id:
        try:
            ws = MissionWorkspace.open(workspace_id, settings=settings)
            idx = load_workspace_index(ws) or index_workspace(ws, settings=settings)
            if workspace_aim is None:
                workspace_aim = load_workspace_aim(ws) or generate_workspace_aim(
                    ws,
                    index_data=idx,
                    settings=settings,
                    mission_type=mission_type,
                )
            workspace_chunks = search_workspace_chunks(ws, prompt, top_k=8, index_data=idx)
        except WorkspaceError:
            workspace_aim = workspace_aim or None

    maturity_summary = (
        format_language_maturity_summary()
        if mission_type in {"PORT", "IMPORT_MODERNIZE"} or bool(workspace_aim)
        else None
    )

    vault = payload.get("vault") or {}
    token_vault = current_vault_secrets.set(vault)
    raw_classification = str(
        payload.get("data_classification")
        or payload.get("dataClassification")
        or (conv_ctx.get("data_classification") if isinstance(conv_ctx, dict) else "")
        or ""
    ).strip()
    cls_var = getattr(llm_config, "current_data_classification", None)
    token_cls = cls_var.set(raw_classification) if cls_var is not None else None
    knowledge_scope = (
        str(payload.get("knowledge_scope") or "organization").strip() or "organization"
    )
    knowledge_owner = str(payload.get("knowledge_owner") or "default").strip() or "default"
    knowledge_snapshot_id = str(payload.get("knowledge_snapshot_id") or "").strip() or None
    try:
        feature_contract = await internal.generate_pm_feature_contract(
            prompt=prompt,
            source_code=source_code,
            mission_type=mission_type,
            depth_mode=depth_mode,
            output_mode=output_mode,
            requested_target_language=requested_target_language,
            conversation_context=conv_ctx,
            user_intent=str(payload.get("user_intent") or "").strip() or None,
            workspace_aim=workspace_aim,
            workspace_chunks=workspace_chunks,
            language_maturity_summary=maturity_summary,
            mission_id=str(payload.get("mission_id") or "").strip() or None,
            knowledge_scope=knowledge_scope,
            knowledge_owner=knowledge_owner,
            knowledge_snapshot_id=knowledge_snapshot_id,
        )
    finally:
        if cls_var is not None and token_cls is not None:
            cls_var.reset(token_cls)
        current_vault_secrets.reset(token_vault)

    try:
        mission_charter = internal.build_mission_charter(
            mission_id=str(payload.get("mission_id") or "preview"),
            prompt=prompt,
            requested_target_language=requested_target_language,
            feature_contract=feature_contract,
            mission_type=mission_type,
            depth_mode=depth_mode,
            output_mode=output_mode,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "feature_contract": feature_contract,
        "mission_charter": mission_charter,
        "source": feature_contract.get("source", "fallback"),
        "model_provider": feature_contract.get("model_provider"),
        "model": feature_contract.get("model"),
    }


@router.post("/internal/sows")
async def create_approved_sow(
    request: Request,
    payload: dict[str, Any],
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    from ..sow_store import save_approved_sow

    feature_contract = payload.get("feature_contract")
    if not isinstance(feature_contract, dict):
        raise HTTPException(status_code=400, detail="feature_contract is required")
    unpriced_ack = bool(payload.get("unpriced_ack"))
    try:
        document = save_approved_sow(
            request.app.state.settings,
            feature_contract,
            approved_by=str(payload.get("approved_by") or "operator"),
            unpriced_ack=unpriced_ack,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return document


@router.get("/internal/sows/{sow_id}")
async def get_approved_sow(
    request: Request,
    sow_id: str,
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    from ..sow_store import load_approved_sow

    document = load_approved_sow(request.app.state.settings, sow_id)
    if document is None:
        raise HTTPException(status_code=404, detail="sow not found")
    return document


@router.get("/internal/broker/provider-health")
async def get_broker_provider_health(_: AuthContext = INTERNAL_AUTH_DEP) -> dict[str, Any]:
    return dict(_internal().get_provider_health_summary())


@router.get("/internal/missions/{mission_id}/pod-assignment")
async def get_pod_assignment(
    request: Request,
    mission_id: str,
    _auth: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main

    internal = _internal()
    app = request.app
    await _main._ensure_db_ready(app)
    mission = await _main._fetch_existing_mission(app, mission_id)
    enforce_mission_tenant_access(app.state.settings, _auth, mission.metadata)
    record = await asyncio.to_thread(
        internal.storage.get_pod_assignment, app.state.settings, mission_id
    )
    if record is None:
        raise HTTPException(status_code=404, detail="pod assignment not found")
    return dict(record)


@router.get("/internal/missions/{mission_id}/chain-trace")
async def get_chain_trace(
    request: Request,
    mission_id: str,
    event_limit: int = Query(default=200, ge=1, le=1000),
    logicnode_limit: int = Query(default=200, ge=1, le=2000),
    build_artifact_limit: int = Query(default=20, ge=1, le=200),
    _auth: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main

    internal = _internal()
    app = request.app
    await _main._ensure_db_ready(app)
    mission = await _main._fetch_existing_mission(app, mission_id)
    enforce_mission_tenant_access(app.state.settings, _auth, mission.metadata)
    assignment = await asyncio.to_thread(
        internal.storage.get_pod_assignment, app.state.settings, mission_id
    )
    logicnodes = await asyncio.to_thread(
        internal.storage.list_logicnodes,
        app.state.settings,
        mission_id,
        logicnode_limit,
    )
    events = await asyncio.to_thread(
        internal.storage.list_mission_events,
        app.state.settings,
        mission_id,
        event_limit,
    )
    build_artifacts = await asyncio.to_thread(
        internal.storage.list_build_artifacts,
        app.state.settings,
        mission_id,
        build_artifact_limit,
    )
    return dict(
        internal._build_mission_chain_trace(
            mission=mission,
            pod_assignment=assignment,
            logicnodes=logicnodes,
            events=events,
            build_artifacts=build_artifacts,
        )
    )


@router.get("/internal/missions/{mission_id}/testdata-manifest")
async def get_mission_testdata_manifest(
    request: Request,
    mission_id: str,
    _auth: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main

    internal = _internal()
    app = request.app
    await _main._ensure_db_ready(app)
    mission = await _main._fetch_existing_mission(app, mission_id)
    enforce_mission_tenant_access(app.state.settings, _auth, mission.metadata)
    record = await asyncio.to_thread(
        internal.storage.get_testdata_manifest, app.state.settings, mission_id
    )
    if record is not None:
        return dict(record)
    metadata = mission.metadata if isinstance(mission.metadata, dict) else {}
    manifest = metadata.get("testdata_manifest")
    if isinstance(manifest, dict):
        return {
            "mission_id": mission_id,
            "manifest": manifest,
            "source": "mission_metadata",
        }
    raise HTTPException(status_code=404, detail="testdata manifest not found")


@router.get("/internal/missions/{mission_id}/runtime-qc")
async def get_mission_runtime_qc(
    request: Request,
    mission_id: str,
    _auth: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main

    internal = _internal()
    app = request.app
    await _main._ensure_db_ready(app)
    mission = await _main._fetch_existing_mission(app, mission_id)
    enforce_mission_tenant_access(app.state.settings, _auth, mission.metadata)
    record = await asyncio.to_thread(
        internal.storage.get_runtime_qc_report, app.state.settings, mission_id
    )
    if record is not None:
        return dict(record)
    metadata = mission.metadata if isinstance(mission.metadata, dict) else {}
    report = metadata.get("runtime_qc_report")
    if isinstance(report, dict):
        return {
            "mission_id": mission_id,
            "runtime_qc_report": report,
            "source": "mission_metadata",
        }
    raise HTTPException(status_code=404, detail="runtime QC report not found")


@router.post("/internal/missions/{mission_id}/refined-ir")
async def record_refined_ir_module(
    request: Request,
    mission_id: str,
    payload: dict[str, Any],
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    """Record the mission's Refined-IR so delivery-phase gates can read it.

    pod-worker builds the RIR module in memory and, when `REFINED_IR_STORE_PATH`
    is configured, writes it to its own container's filesystem. The orchestrator
    never saw it, so behavioural equivalence (Phase 5) always reported
    `skipped: no Refined-IR module in mission metadata` — Phase 4 produced the
    vectors and Phase 5 could not reach them. Observed live 2026-08-04.

    Only what the gate actually executes is stored: `ast_v1` functions and their
    equivalence vectors. Persisting the full module would put unbounded
    extractor output into mission metadata, which is the same mistake that made
    chat launches fail against the gateway's metadata size limit.
    """
    import orchestrator.main as _main

    internal = _internal()
    app = request.app
    await _main._ensure_db_ready(app)
    mission = await _main._fetch_existing_mission(app, mission_id)
    if mission is None:
        raise HTTPException(status_code=404, detail="mission not found")

    functions = payload.get("fns")
    if not isinstance(functions, list):
        raise HTTPException(status_code=422, detail="fns must be a list")

    executable: list[dict[str, Any]] = []
    for function in functions[:_REFINED_IR_MAX_FUNCTIONS]:
        if not isinstance(function, dict) or function.get("projection_method") != "ast_v1":
            continue
        tests = function.get("tests")
        vectors = tests.get("equivalence_vectors") if isinstance(tests, dict) else None
        if not isinstance(vectors, list):
            continue
        kept = [
            vector
            for vector in vectors[:_REFINED_IR_MAX_VECTORS_PER_FN]
            if isinstance(vector, dict)
            and isinstance(vector.get("out"), dict)
            and vector["out"].get("executable")
        ]
        if not kept:
            continue
        executable.append(
            {
                "fn_id": str(function.get("fn_id") or ""),
                "name": str(function.get("name") or ""),
                "projection_method": "ast_v1",
                "purity": function.get("purity"),
                "tests": {"equivalence_vectors": kept},
            }
        )
        if len(executable) >= _REFINED_IR_MAX_FUNCTIONS:
            break

    metadata = dict(mission.metadata if isinstance(mission.metadata, dict) else {})
    module_payload = payload.get("module")
    metadata["refined_ir_module"] = {
        "module": module_payload if isinstance(module_payload, dict) else {},
        "projection_method": payload.get("projection_method"),
        "fns": executable,
        "recorded_at": datetime.now(UTC).isoformat(),
    }

    record = await asyncio.to_thread(
        internal.storage.update_mission_metadata,
        app.state.settings,
        mission_id,
        metadata,
    )
    if record is None:
        raise HTTPException(status_code=404, detail="mission not found")

    return {
        "mission_id": mission_id,
        "projection_method": payload.get("projection_method"),
        "executable_function_count": len(executable),
        "executable_vector_count": sum(
            len(fn["tests"]["equivalence_vectors"]) for fn in executable
        ),
    }


@router.post("/internal/missions/{mission_id}/partition-results")
async def upsert_partition_result(
    request: Request,
    mission_id: str,
    payload: dict[str, Any],
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main

    internal = _internal()
    app = request.app
    await _main._ensure_db_ready(app)
    mission = await _main._fetch_existing_mission(app, mission_id)

    partition_id = str(payload.get("partition_id", "")).strip()
    agent_id = str(payload.get("agent_id", "")).strip()
    if not partition_id or not agent_id:
        raise HTTPException(
            status_code=422, detail="partition_id and agent_id are required"
        )

    result_payload: dict[str, Any] = {
        "partition_id": partition_id,
        "instance_index": int(payload.get("instance_index", 0)),
        "agent_id": agent_id,
        "logicnodes": [
            node for node in payload.get("logicnodes", []) if isinstance(node, dict)
        ],
        "artifacts": [
            artifact for artifact in payload.get("artifacts", []) if isinstance(artifact, dict)
        ],
        "report": payload.get("report") if isinstance(payload.get("report"), dict) else {},
        "completed_at": payload.get("completed_at") or datetime.now(UTC).isoformat(),
    }

    record = await asyncio.to_thread(
        internal.storage.record_partition_result,
        app.state.settings,
        mission_id,
        result_payload,
    )
    if record is None:
        raise HTTPException(status_code=404, detail="mission not found")

    metadata = record.metadata if isinstance(record.metadata, dict) else {}
    if record.state == MissionState.running and bool(metadata.get("scaling_merge_complete")):
        _main.start_lifecycle_task(app, mission_id)
    await internal.record_audit_event(
        app,
        mission_id=mission_id,
        mission=record,
        agent_id=agent_id,
        service_name="orchestrator",
        event_type="MISSION_PARTITION_RESULT_RECORDED",
        object_type="partition_result",
        object_id=partition_id,
        payload_summary={
            "partition_id": partition_id,
            "instance_index": result_payload["instance_index"],
            "logicnode_count": len(result_payload["logicnodes"]),
            "artifact_count": len(result_payload["artifacts"]),
            "report": summarize_mapping(result_payload["report"]),
            "scaling_complete": bool(metadata.get("scaling_merge_complete", False)),
        },
        content_hash_source=result_payload,
    )

    partition_results = metadata.get("partition_results")
    return {
        "mission_id": mission_id,
        "state": record.state.value,
        "partition_id": partition_id,
        "partition_result_count": (
            len(partition_results) if isinstance(partition_results, dict) else 0
        ),
        "scaling_complete": bool(metadata.get("scaling_merge_complete", False)),
        "merged_partition_result": (
            metadata.get("merged_partition_result")
            if isinstance(metadata.get("merged_partition_result"), dict)
            else None
        ),
        "target_language": mission.requested_target_language,
    }
