from __future__ import annotations

import asyncio
import hashlib
import hmac
import io
import json
import logging
import zipfile
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Body, HTTPException, Query, Request
from fastapi.responses import Response

from .. import storage
from ..artifact_content import (
    ArtifactContentUnavailable,
    list_artifacts_with_primary_text,
    load_build_artifact_with_text,
    select_primary_artifact,
)
from ..audit_events import record_audit_event
from ..auth import AuthContext
from ..mission_attention import is_completion_blocked
from ..models import (
    MissionBuildArtifactRecord,
    MissionClarifyRequest,
    MissionRecord,
    MissionResolveQcBlockRequest,
    MissionState,
)
from ..workspace import workspace_from_mission_metadata
from ._deps import INTERNAL_AUTH_DEP, MUTATION_AUTH_DEP

LOGGER = logging.getLogger(__name__)

router = APIRouter()

_EMPTY_BODY = Body(default=None)

_LANGUAGE_EXTENSION_MAP: dict[str, str] = {
    "python": ".py",
    "typescript": ".ts",
    "javascript": ".js",
    "go": ".go",
    "rust": ".rs",
    "java": ".java",
    "c": ".c",
    "cpp": ".cpp",
    "c++": ".cpp",
    "csharp": ".cs",
    "c#": ".cs",
    "ruby": ".rb",
    "php": ".php",
    "kotlin": ".kt",
    "scala": ".scala",
    "zig": ".zig",
    "haskell": ".hs",
    "ocaml": ".ml",
    "julia": ".jl",
    "r": ".R",
}


@router.post("/missions/{mission_id}/continue-spend")
async def continue_mission_spend(
    request: Request,
    mission_id: str,
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> MissionRecord:
    """Approve model spend for a paused build and retry its completion gates."""
    import orchestrator.main as _main

    app = request.app
    if not app.state.settings.auto_transition_enabled:
        raise HTTPException(status_code=409, detail="Automatic mission transitions are disabled")
    await _main._ensure_db_ready(app)
    try:
        record = await asyncio.to_thread(
            storage.approve_mission_spend_cap, app.state.settings, mission_id
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if record is None:
        raise HTTPException(status_code=404, detail="Mission not found")
    if record.state == MissionState.verified:
        _main.start_lifecycle_task(app, mission_id)
    return record


@router.post("/missions/{mission_id}/resolve-qc-block")
async def resolve_mission_qc_block(
    request: Request,
    mission_id: str,
    payload: MissionResolveQcBlockRequest | None = _EMPTY_BODY,
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> MissionRecord:
    """Apply an operator decision or re-run agent QC research/repair on a blocked mission."""
    import orchestrator.main as _main

    from ..mission_flow import append_chain_event, with_chain_defaults

    app = request.app
    if not app.state.settings.auto_transition_enabled:
        raise HTTPException(status_code=409, detail="Automatic mission transitions are disabled")
    await _main._ensure_db_ready(app)
    mission = await _main._fetch_existing_mission(app, mission_id)
    if mission.state != MissionState.verified:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Mission {mission_id} is in state {mission.state.value!r}, "
                "not VERIFIED. QC block resolution only applies to parked VERIFIED missions."
            ),
        )

    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    prev_report = metadata.get("runtime_qc_report")
    is_qc_failed = isinstance(prev_report, dict) and str(prev_report.get("verdict") or "").upper() in {
        "FAIL",
        "DRY_RUN",
        "TIMEOUT",
        "BLOCKED",
    }
    if not is_completion_blocked(mission.state, metadata) and not is_qc_failed:
        raise HTTPException(
            status_code=409,
            detail=f"Mission {mission_id} does not currently have an active QC block.",
        )

    req = payload or MissionResolveQcBlockRequest()
    if isinstance(prev_report, dict):
        history = metadata.get("runtime_qc_history")
        history_list = list(history) if isinstance(history, list) else []
        history_list.append(prev_report)
        metadata["runtime_qc_history"] = history_list[-5:]

    metadata.pop("runtime_qc_report", None)
    metadata.pop("runtime_qc_triage", None)
    metadata.pop("runtime_qc_research", None)
    metadata["runtime_qc_repair_attempted"] = False
    if req.max_repair_attempts is not None:
        metadata["runtime_qc_max_attempts_override"] = req.max_repair_attempts

    decision_text = str(req.operator_decision or "").strip()
    selected_opts = {
        str(k): str(v)
        for k, v in (req.selected_options or {}).items()
        if str(k).strip() and str(v).strip()
    }
    has_decision = bool(decision_text or selected_opts)
    if has_decision:
        decisions = metadata.get("qc_operator_decisions")
        decision_list = list(decisions) if isinstance(decisions, list) else []
        decision_list.append(
            {
                "decision": decision_text,
                "selected_options": selected_opts,
                "recorded_at": datetime.now(UTC).isoformat(),
                "consumed": False,
            }
        )
        metadata["qc_operator_decisions"] = decision_list[-8:]

    existing_resolution = metadata.get("qc_blocker_resolution")
    if isinstance(existing_resolution, dict):
        metadata["qc_blocker_resolution"] = {
            **existing_resolution,
            "status": "resolving",
            "awaiting_user_decision": False,
            "resumed_at": datetime.now(UTC).isoformat(),
        }

    event_type = "MISSION_QC_DECISION_APPLIED" if has_decision else "MISSION_QC_REPAIR_RESUMED"
    append_chain_event(
        metadata,
        event_type=event_type,
        agent_id="AGENT-01-PM" if has_decision else "AGENT-41-RQCA",
        details={
            "has_operator_decision": has_decision,
            "selected_option_count": len(selected_opts),
            "max_repair_attempts": req.max_repair_attempts,
        },
    )

    updated = await asyncio.to_thread(
        storage.update_mission_metadata,
        app.state.settings,
        mission_id,
        metadata,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Mission not found")

    await asyncio.to_thread(
        storage.insert_mission_event,
        app.state.settings,
        mission_id,
        MissionState.verified,
        MissionState.verified,
        event_type,
    )
    await record_audit_event(
        app,
        mission_id=mission_id,
        mission=updated,
        agent_id="AGENT-01-PM" if has_decision else "AGENT-41-RQCA",
        service_name="orchestrator",
        event_type=event_type,
        object_type="mission",
        object_id=mission_id,
        payload_summary={
            "has_operator_decision": has_decision,
            "selected_option_count": len(selected_opts),
        },
    )
    _main.start_lifecycle_task(app, mission_id)
    return updated


@router.post("/missions/{mission_id}/clarify")
async def clarify_mission(
    request: Request,
    mission_id: str,
    payload: MissionClarifyRequest,
    _: AuthContext = MUTATION_AUTH_DEP,
) -> MissionRecord:
    """Supply operator clarification to a mission blocked in CLARIFYING state.

    Stores the clarification text in ``metadata["pm_clarification"]`` and
    re-queues the mission so the PM Agent re-processes the intent with the
    additional context. Only valid when the current state is CLARIFYING;
    returns HTTP 409 otherwise.
    """
    import orchestrator.main as _main  # noqa: PLC0415

    from ..mission_flow import append_chain_event, with_chain_defaults  # noqa: PLC0415

    app = request.app
    redis_ready, _db_ready = await _main._ensure_db_ready(app)
    redis_client = getattr(app.state, "redis", None)

    mission = await _main._fetch_existing_mission(app, mission_id)
    if mission.state != MissionState.clarifying:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Mission {mission_id} is in state {mission.state.value!r}, "
                "not CLARIFYING. Clarification only applies to CLARIFYING missions."
            ),
        )

    metadata = with_chain_defaults(mission.metadata, mission.requested_target_language)
    metadata["pm_clarification"] = payload.clarification
    metadata["user_intent"] = "finalize_plan"
    append_chain_event(
        metadata,
        event_type="MISSION_CLARIFICATION_RECEIVED",
        agent_id="AGENT-01-PM",
        details={"clarification_length": len(payload.clarification)},
    )
    await asyncio.to_thread(
        storage.update_mission_metadata,
        app.state.settings,
        mission_id,
        metadata,
    )

    record = await asyncio.to_thread(
        storage.transition_mission_state,
        app.state.settings,
        mission_id,
        MissionState.clarifying,
        MissionState.queued,
        "MISSION_CLARIFICATION_APPLIED",
    )
    if record is None:
        raise HTTPException(status_code=409, detail="state transition rejected")

    from ..llm_delegation.config import clear_mission_terminal

    clear_mission_terminal(record.mission_id)

    if redis_ready and redis_client is not None and app.state.protocol_ready:
        try:
            await _main.emit_state_event(
                app.state.settings,
                app.state.envelope_validator,
                redis_client,
                record,
                "MISSION_CLARIFICATION_APPLIED",
            )
        except Exception as exc:
            LOGGER.warning(
                "failed to emit clarification-applied event for %s: %s", mission_id, exc
            )

    await record_audit_event(
        app,
        mission_id=mission_id,
        mission=record,
        agent_id="AGENT-01-PM",
        service_name="orchestrator",
        event_type="MISSION_CLARIFICATION_RECEIVED",
        object_type="mission",
        object_id=mission_id,
        payload_summary={"clarification_length": len(payload.clarification)},
    )
    _main.start_lifecycle_task(app, mission_id)
    return record


@router.get("/missions/{mission_id}/token-usage", dependencies=[INTERNAL_AUTH_DEP])
async def get_mission_token_usage(mission_id: str, request: Request) -> Any:
    """Return aggregated LLM token usage and estimated cost for a mission."""
    from ..llm_cost_ledger import get_mission_token_usage as _get_usage

    settings = request.app.state.settings
    return await _get_usage(settings=settings, mission_id=mission_id)


@router.get("/missions/{mission_id}/export/helm", dependencies=[INTERNAL_AUTH_DEP])
async def export_mission_helm_chart(mission_id: str, request: Request) -> Response:
    """Generate and return a Helm Chart archive (.tgz) for downstream deployment."""
    from ..deploy_exporter import generate_helm_chart_archive

    settings = request.app.state.settings
    mission = await asyncio.to_thread(storage.fetch_mission, settings, mission_id)
    if mission is None:
        raise HTTPException(status_code=404, detail=f"mission {mission_id} not found")

    chart_bytes = generate_helm_chart_archive(mission_id, mission.model_dump(mode="json"))
    sanitized_id = "".join(c for c in mission_id if c.isalnum() or c == "-")
    return Response(
        content=chart_bytes,
        media_type="application/gzip",
        headers={
            "Content-Disposition": f'attachment; filename="helm-chart-{sanitized_id}.tgz"'
        },
    )


@router.get("/missions/{mission_id}/export/github-actions", dependencies=[INTERNAL_AUTH_DEP])
async def export_mission_github_actions(mission_id: str, request: Request) -> Response:
    """Generate and return a GitHub Actions workflow YAML for downstream deployment."""
    from ..deploy_exporter import generate_github_actions_workflow

    settings = request.app.state.settings
    mission = await asyncio.to_thread(storage.fetch_mission, settings, mission_id)
    if mission is None:
        raise HTTPException(status_code=404, detail=f"mission {mission_id} not found")

    workflow_yaml = generate_github_actions_workflow(mission_id, mission.model_dump(mode="json"))
    return Response(
        content=workflow_yaml,
        media_type="text/yaml",
        headers={
            "Content-Disposition": f'attachment; filename="deploy-workflow-{mission_id}.yml"'
        },
    )


def _verify_artifact_record(record: dict[str, Any]) -> dict[str, Any]:
    out = dict(record)
    out.setdefault("storage_backend", "postgres")
    out.setdefault("updated_at", out.get("created_at") or datetime.now(UTC).isoformat())
    if out.get("artifact_text") is not None and isinstance(out.get("verification"), dict):
        verification = dict(out["verification"])
        if "signature_record" in verification:
            from shared_runtime.crypto_signing import verify_payload

            verification["verified"] = verify_payload(
                out["artifact_text"], verification["signature_record"]
            )
        elif verification.get("artifact_digest_sha256") or verification.get("bundle_digest_sha256"):
            expected_digest = verification.get("artifact_digest_sha256") or verification.get("bundle_digest_sha256")
            actual_digest = hashlib.sha256(out["artifact_text"].encode("utf-8")).hexdigest()
            verification["verified"] = hmac.compare_digest(actual_digest, str(expected_digest))
        out["verification"] = verification
    return out


def _build_artifact_zip_response(
    mission_id: str,
    sanitized_id: str,
    record: dict[str, Any],
    artifact_text: str,
    mission_meta: Any,
    parse_file_tree: Any,
) -> Response:
    parsed_files = parse_file_tree(artifact_text)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        file_paths: list[str] = []
        if parsed_files:
            for entry in parsed_files:
                archive.writestr(entry["path"], entry["content"])
                file_paths.append(entry["path"])
        else:
            lang = str(record.get("language") or "python").strip().lower()
            fallback_name = f"main{_LANGUAGE_EXTENSION_MAP.get(lang, '.txt')}"
            archive.writestr(fallback_name, artifact_text)
            file_paths.append(fallback_name)
        if (
            isinstance(mission_meta, dict)
            and isinstance(mission_meta.get("migration_notes_md"), str)
            and mission_meta["migration_notes_md"].strip()
            and "MIGRATION_NOTES.md" not in file_paths
        ):
            archive.writestr("MIGRATION_NOTES.md", mission_meta["migration_notes_md"])
            file_paths.append("MIGRATION_NOTES.md")
        manifest = {
            "mission_id": mission_id,
            "artifact_id": record.get("artifact_id"),
            "artifact_type": record.get("artifact_type"),
            "language": record.get("language"),
            "file_count": len(file_paths),
            "files": file_paths,
            "verification": record.get("verification") or {},
        }
        archive.writestr("manifest.json", json.dumps(manifest, indent=2))
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{sanitized_id}-bundle.zip"'},
    )


@router.get("/missions/{mission_id}/artifact", dependencies=[INTERNAL_AUTH_DEP])
async def download_mission_artifact(
    request: Request,
    mission_id: str,
    artifact_id: str | None = Query(default=None),
    artifact_type: str | None = Query(default=None),
    format: str = Query(default="json"),
) -> Any:
    """Retrieve or download a mission's primary or specified build artifact (`json`, `raw`, or `zip`)."""
    import orchestrator.main as _main

    from ..file_tree import parse_file_tree

    app = request.app
    await _main._ensure_db_ready(app)
    mission = await _main._fetch_existing_mission(app, mission_id)
    mission_meta = getattr(mission, "metadata", None)
    normalized_format = str(format or "json").strip().lower()
    sanitized_id = "".join(c for c in mission_id if c.isalnum() or c in {"-", "_"}) or "mission"

    if normalized_format == "zip":
        ws = await asyncio.to_thread(
            workspace_from_mission_metadata,
            mission_meta if isinstance(mission_meta, dict) else None,
            settings=app.state.settings,
        )
        if ws is not None:
            zip_bytes = await asyncio.to_thread(ws.export_zip_bytes)
            return Response(
                content=zip_bytes,
                media_type="application/zip",
                headers={"Content-Disposition": f'attachment; filename="{sanitized_id}-bundle.zip"'},
            )

    if artifact_id:
        raw_record = await asyncio.to_thread(storage.get_build_artifact, app.state.settings, mission_id, artifact_id)
    else:
        records = await asyncio.to_thread(storage.list_build_artifacts, app.state.settings, mission_id, 50)
        raw_record = select_primary_artifact(records, artifact_type)

    if raw_record is None:
        raise HTTPException(status_code=404, detail="build artifact not found")

    try:
        raw_record = await asyncio.to_thread(
            load_build_artifact_with_text, app.state.settings, mission_id, raw_record
        )
    except ArtifactContentUnavailable as exc:
        LOGGER.warning("artifact text unavailable for mission %s: %s", mission_id, exc)
        if normalized_format in {"raw", "zip"}:
            raise HTTPException(
                status_code=503, detail=f"The artifact cannot be downloaded: {exc}."
            ) from exc
    record = _verify_artifact_record(raw_record)
    artifact_text = str(record.get("artifact_text") or "")
    if normalized_format == "raw":
        return Response(
            content=artifact_text,
            media_type="text/plain; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{sanitized_id}-artifact.txt"'},
        )
    if normalized_format == "zip":
        return _build_artifact_zip_response(mission_id, sanitized_id, record, artifact_text, mission_meta, parse_file_tree)
    return MissionBuildArtifactRecord(**record)


async def _generated_output_with_code(
    settings: Any, mission_id: str, metadata: dict[str, Any]
) -> dict[str, Any]:
    """Return the mission's generated output, reading its code from the artifact if needed."""
    raw = metadata.get("generated_output")
    generated = dict(raw) if isinstance(raw, dict) else {}
    if generated.get("code") or generated.get("generated_code"):
        return generated
    records = await asyncio.to_thread(list_artifacts_with_primary_text, settings, mission_id, 25)
    record = next(
        (
            r
            for r in records
            if str(r.get("artifact_type") or "").strip().lower() == "generated_code"
            and r.get("artifact_text")
        ),
        records[0] if records else None,
    )
    if record is None:
        return generated
    return {
        **generated,
        "code": str(record.get("artifact_text") or ""),
        "filename": str(record.get("file_path") or "main.py"),
    }


@router.get("/missions/{mission_id}/export/patch", dependencies=[INTERNAL_AUTH_DEP])
async def export_mission_patch(
    mission_id: str,
    request: Request,
    format: str = Query(default="raw"),
) -> Any:
    """Export a unified Git diff patch comparing source_code and generated_output."""
    import orchestrator.main as _main

    from ..deploy_exporter import generate_unified_patch_bundle

    app = request.app
    await _main._ensure_db_ready(app)
    mission = await _main._fetch_existing_mission(app, mission_id)

    raw_meta = mission.get("metadata") if isinstance(mission, dict) else getattr(mission, "metadata", None)
    metadata = raw_meta if isinstance(raw_meta, dict) else {}
    ws = await asyncio.to_thread(
        workspace_from_mission_metadata,
        metadata,
        settings=app.state.settings,
    )
    if ws is not None:
        patch_text = await asyncio.to_thread(ws.diff, "baseline")
        if str(format or "raw").strip().lower() == "json":
            return {
                "mission_id": mission_id,
                "workspace_id": ws.workspace_id,
                "base_commit": ws.base_commit,
                "head_commit": ws.current_head(),
                "branch": ws.branch_name,
                "patch": patch_text,
            }
        sanitized_id = "".join(c for c in mission_id if c.isalnum() or c in {"-", "_"}) or "mission"
        return Response(
            content=patch_text,
            media_type="text/x-diff; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{sanitized_id}.patch"',
            },
        )
    source_code = metadata.get("source_code") if isinstance(metadata.get("source_code"), str) else None
    generated_output = await _generated_output_with_code(app.state.settings, mission_id, metadata)

    patch_text = generate_unified_patch_bundle(
        mission_id=mission_id,
        source_code=source_code,
        generated_output=generated_output,
    )
    if str(format or "raw").strip().lower() == "json":
        return {"mission_id": mission_id, "patch": patch_text}

    sanitized_id = "".join(c for c in mission_id if c.isalnum() or c in {"-", "_"}) or "mission"
    return Response(
        content=patch_text,
        media_type="text/x-diff; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{sanitized_id}.patch"',
        },
    )


@router.get("/missions/{mission_id}/export/sbom", dependencies=[INTERNAL_AUTH_DEP])
async def export_mission_sbom(
    mission_id: str,
    request: Request,
) -> dict[str, Any]:
    """Export a signed CycloneDX 1.5 JSON SBOM for a mission."""
    import orchestrator.main as _main

    from ..deploy_exporter import generate_cyclonedx_sbom

    app = request.app
    await _main._ensure_db_ready(app)
    mission = await _main._fetch_existing_mission(app, mission_id)

    raw_meta = mission.get("metadata") if isinstance(mission, dict) else getattr(mission, "metadata", None)
    metadata = raw_meta if isinstance(raw_meta, dict) else {}
    gen_raw = metadata.get("generated_output")
    generated_output = dict(gen_raw) if isinstance(gen_raw, dict) else {}
    if not generated_output.get("code"):
        records = await asyncio.to_thread(
            list_artifacts_with_primary_text,
            app.state.settings,
            mission_id,
            25,
        )
        code_record = next(
            (
                r
                for r in records
                if str(r.get("artifact_type") or "").strip().lower() == "generated_code"
                and r.get("artifact_text")
            ),
            records[0] if records else None,
        )
        if code_record:
            target_lang = (
                mission.get("requested_target_language")
                if isinstance(mission, dict)
                else getattr(mission, "requested_target_language", None)
            )
            generated_output = {
                **generated_output,
                "code": str(code_record.get("artifact_text") or ""),
                "language": str(code_record.get("language") or target_lang or "python"),
                "filename": str(code_record.get("file_path") or "main.py"),
            }

    dep_inv = metadata.get("dependency_inventory")
    sbom_delta = metadata.get("sbom_delta")
    return generate_cyclonedx_sbom(
        mission_id=mission_id,
        generated_output=generated_output,
        dependency_inventory=dep_inv if isinstance(dep_inv, dict) else None,
        sbom_delta=sbom_delta if isinstance(sbom_delta, dict) else None,
    )


@router.get("/internal/missions/{mission_id}/workspace/tree")
@router.get("/missions/{mission_id}/workspace/tree", include_in_schema=False)
async def get_mission_workspace_tree(
    mission_id: str,
    request: Request,
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    """Return full file tree and branch state for a mission workspace."""
    import orchestrator.main as _main

    from ..workspace_api import build_mission_workspace_tree

    app = request.app
    await _main._ensure_db_ready(app)
    mission = await _main._fetch_existing_mission(app, mission_id)
    records = await asyncio.to_thread(
        list_artifacts_with_primary_text, app.state.settings, mission_id, 25
    )
    return await asyncio.to_thread(
        build_mission_workspace_tree,
        mission,
        settings=app.state.settings,
        artifact_records=records,
    )


@router.get("/internal/missions/{mission_id}/workspace/file")
@router.get("/missions/{mission_id}/workspace/file", include_in_schema=False)
async def get_mission_workspace_file(
    mission_id: str,
    request: Request,
    path: str = Query(min_length=1),
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    """Read a file (and baseline revision) from a mission workspace."""
    import orchestrator.main as _main

    from ..workspace_api import read_mission_workspace_file

    app = request.app
    await _main._ensure_db_ready(app)
    mission = await _main._fetch_existing_mission(app, mission_id)
    records = await asyncio.to_thread(
        list_artifacts_with_primary_text, app.state.settings, mission_id, 25
    )
    return await asyncio.to_thread(
        read_mission_workspace_file,
        mission,
        path,
        settings=app.state.settings,
        artifact_records=records,
    )


@router.get("/internal/missions/{mission_id}/workspace/diff")
@router.get("/missions/{mission_id}/workspace/diff", include_in_schema=False)
async def get_mission_workspace_diff(
    mission_id: str,
    request: Request,
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    """Return real git diff and modified file list for a mission workspace."""
    import orchestrator.main as _main

    app = request.app
    await _main._ensure_db_ready(app)
    mission = await _main._fetch_existing_mission(app, mission_id)
    metadata = getattr(mission, "metadata", None)
    if not isinstance(metadata, dict):
        metadata = {}
    ws = await asyncio.to_thread(
        workspace_from_mission_metadata,
        metadata,
        settings=app.state.settings,
    )
    if ws is not None:
        return {
            "mission_id": mission_id,
            "workspace_id": ws.workspace_id,
            "base_commit": ws.base_commit,
            "head_commit": ws.current_head(),
            "branch": ws.branch_name,
            "modified_files": ws.modified_files("baseline"),
            "diff": ws.diff("baseline"),
        }

    from ..deploy_exporter import generate_unified_patch_bundle

    source_code = metadata.get("source_code") if isinstance(metadata.get("source_code"), str) else None
    generated_output = await _generated_output_with_code(app.state.settings, mission_id, metadata)
    patch_text = (
        generate_unified_patch_bundle(
            mission_id=mission_id,
            source_code=source_code,
            generated_output=generated_output,
        )
        if generated_output
        else ""
    )
    return {
        "mission_id": mission_id,
        "workspace_id": None,
        "base_commit": None,
        "head_commit": None,
        "branch": None,
        "modified_files": [],
        "diff": patch_text,
    }


@router.get("/internal/missions/{mission_id}/activations")
@router.get("/missions/{mission_id}/activations", include_in_schema=False)
async def get_mission_activations(
    mission_id: str,
    request: Request,
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    """Return scrubbed AgentHarness activation transcripts and tool timelines for a mission."""
    import orchestrator.main as _main

    from ..agent_harness import extract_mission_activations

    app = request.app
    await _main._ensure_db_ready(app)
    mission = await _main._fetch_existing_mission(app, mission_id)
    activations = extract_mission_activations(mission)
    return {
        "mission_id": mission_id,
        "count": len(activations),
        "activations": activations,
    }
