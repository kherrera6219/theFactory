from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from shared_runtime.mission_types import (
    UnknownMissionTypeError,
    normalize_data_classification,
    normalize_depth_mode,
    normalize_mission_type,
    normalize_output_mode,
)
from shared_runtime.pagination import (
    apply_collection_query,
    attach_pagination_headers,
    decode_cursor,
)

from .. import storage
from .. import storage_missions as _storage_missions
from ..audit_events import record_audit_event
from ..auth import AuthContext, enforce_mission_tenant_access
from ..lifecycle_interface import get_lifecycle_engine_name
from ..lifecycle_ownership import delete_mission_vault, publish_terminal_mission_marker
from ..mission_vault import split_vault, store_vault
from ..models import (
    DataClassification,
    DepthMode,
    MissionCreate,
    MissionRecord,
    MissionState,
    MissionStateUpdate,
    MissionType,
    OutputMode,
)
from ..project_identity import resolve_project_id, with_project_identity
from ..workspace import bind_mission_workspace
from ._deps import INTERNAL_AUTH_DEP, MUTATION_AUTH_DEP, READ_AUTH_DEP

LOGGER = logging.getLogger(__name__)

router = APIRouter()


class MissionMetadataPatchRequest(BaseModel):
    metadata: dict[str, Any] = Field(default_factory=dict)


def _extract_name_updates(raw: dict[str, Any]) -> dict[str, Any]:
    updates: dict[str, Any] = {}
    for key in ("name", "operator_name", "mission_name"):
        if key not in raw:
            continue
        value = raw.get(key)
        if not isinstance(value, str):
            raise HTTPException(status_code=400, detail=f"{key} must be a string")
        trimmed = value.strip()
        if not trimmed:
            raise HTTPException(status_code=400, detail=f"{key} cannot be empty")
        if len(trimmed) > 160:
            raise HTTPException(status_code=400, detail=f"{key} exceeds 160 characters")
        updates[key] = trimmed
    if "name" in updates and "operator_name" not in updates:
        updates["operator_name"] = updates["name"]
    elif "operator_name" in updates and "name" not in updates:
        updates["name"] = updates["operator_name"]
    return updates


def _extract_tags_update(raw: dict[str, Any]) -> list[str]:
    tags = raw.get("tags")
    if not isinstance(tags, list) or len(tags) > 20:
        raise HTTPException(status_code=400, detail="tags must be a list of at most 20 items")
    cleaned_tags: list[str] = []
    for item in tags:
        if not isinstance(item, str):
            raise HTTPException(status_code=400, detail="each tag must be a string")
        cleaned = item.strip()
        if not cleaned:
            continue
        if len(cleaned) > 64:
            raise HTTPException(status_code=400, detail="each tag must be <= 64 characters")
        cleaned_tags.append(cleaned)
    return cleaned_tags


def _extract_operator_metadata_updates(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate and extract only operator-editable mission metadata keys."""
    if not isinstance(raw, dict):
        raise HTTPException(status_code=400, detail="metadata must be a JSON object")
    if "vault" in raw:
        raise HTTPException(status_code=400, detail="vault cannot be updated via metadata patch")

    updates = _extract_name_updates(raw)
    if "notes" in raw:
        notes = raw.get("notes")
        if not isinstance(notes, str):
            raise HTTPException(status_code=400, detail="notes must be a string")
        if len(notes) > 2000:
            raise HTTPException(status_code=400, detail="notes exceeds 2000 characters")
        updates["notes"] = notes.strip()
    if "tags" in raw:
        updates["tags"] = _extract_tags_update(raw)
    if "archived" in raw:
        archived = raw.get("archived")
        if not isinstance(archived, bool):
            raise HTTPException(status_code=400, detail="archived must be a boolean")
        updates["archived"] = archived
    if not updates:
        raise HTTPException(status_code=400, detail="No editable metadata fields provided.")
    return updates


def _resolve_charter_field(
    explicit: Any,
    metadata: dict[str, Any],
    key: str,
    normalizer: Any,
    enum_cls: Any,
) -> Any:
    raw = explicit.value if explicit is not None else metadata.get(key)
    if raw is not None and str(raw).strip():
        norm = normalizer(raw)
        metadata[key] = norm
        return enum_cls(norm) if explicit is None else explicit
    return explicit


def _resolve_mission_charter(payload: MissionCreate, metadata: dict[str, Any]) -> tuple[Any, Any, Any, Any]:
    try:
        return (
            _resolve_charter_field(payload.mission_type, metadata, "mission_type", normalize_mission_type, MissionType),
            _resolve_charter_field(payload.depth_mode, metadata, "depth_mode", normalize_depth_mode, DepthMode),
            _resolve_charter_field(payload.output_mode, metadata, "output_mode", normalize_output_mode, OutputMode),
            _resolve_charter_field(payload.data_classification, metadata, "data_classification", normalize_data_classification, DataClassification),
        )
    except UnknownMissionTypeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _apply_mission_tenant_metadata(
    settings: Any,
    auth: AuthContext,
    metadata: dict[str, Any],
) -> None:
    if not auth.tenant_id:
        return
    raw_tenant = metadata.get("tenant_id")
    existing_tenant = raw_tenant.strip() if isinstance(raw_tenant, str) else ""
    if settings.tenant_isolation_enabled and existing_tenant and existing_tenant != auth.tenant_id:
        raise HTTPException(status_code=403, detail="cross-tenant mission access denied")
    if not existing_tenant:
        metadata["tenant_id"] = auth.tenant_id


@router.post("/missions")
async def create_mission(
    request: Request,
    payload: MissionCreate,
    _auth: AuthContext = INTERNAL_AUTH_DEP,
) -> MissionRecord:
    import orchestrator.main as _main

    from . import missions as _missions_facade

    _bind_workspace = getattr(_missions_facade, "bind_mission_workspace", bind_mission_workspace)
    _record_audit = getattr(_missions_facade, "record_audit_event", record_audit_event)
    _storage = getattr(_missions_facade, "storage", storage)

    app = request.app
    redis_ready, _db_ready = await _main._ensure_db_ready(app)
    redis_client = getattr(app.state, "redis", None)
    clean_metadata, vault_secrets = split_vault(payload.metadata)
    if vault_secrets and (redis_client is None or not await store_vault(redis_client, payload.mission_id, vault_secrets)):
        raise HTTPException(status_code=503, detail="mission vault storage unavailable")
    metadata = with_project_identity(clean_metadata, mission_id=payload.mission_id)
    _apply_mission_tenant_metadata(app.state.settings, _auth, metadata)
    metadata["lifecycle_engine"] = get_lifecycle_engine_name(app.state.settings)
    resolved_mission_type, resolved_depth_mode, resolved_output_mode, resolved_data_classification = (
        _resolve_mission_charter(payload, metadata)
    )
    await asyncio.to_thread(_bind_workspace, payload.mission_id, metadata, settings=app.state.settings)
    project_id = payload.project_id or resolve_project_id(metadata, mission_id=payload.mission_id)
    created_at = payload.created_at or datetime.now(UTC)
    if isinstance(created_at, str):
        created_at = datetime.fromisoformat(created_at.replace("Z", "+00:00"))

    record = MissionRecord(
        mission_id=payload.mission_id,
        prompt=payload.prompt,
        requested_target_language=payload.requested_target_language,
        mission_type=resolved_mission_type,
        depth_mode=resolved_depth_mode,
        output_mode=resolved_output_mode,
        data_classification=resolved_data_classification,
        metadata=metadata,
        project_id=project_id,
        lifecycle_engine=metadata["lifecycle_engine"],
        state=MissionState.queued,
        created_at=created_at,
    )

    await asyncio.to_thread(_storage.upsert_mission, app.state.settings, record, None)
    await asyncio.to_thread(
        _storage.insert_mission_event,
        app.state.settings,
        record.mission_id,
        MissionState.intake,
        MissionState.queued,
        "MISSION_QUEUED",
    )

    if redis_ready and redis_client is not None and app.state.protocol_ready:
        try:
            await _main.emit_state_event(
                app.state.settings,
                app.state.envelope_validator,
                redis_client,
                record,
                "MISSION_QUEUED",
            )
        except Exception as exc:
            LOGGER.warning("failed to emit queued state event for %s: %s", record.mission_id, exc)

    await _record_audit(
        app,
        mission_id=record.mission_id,
        mission=record,
        agent_id=str(
            metadata.get("agent_id") or metadata.get("selected_agent_id") or "AGENT-01-PM"
        ),
        service_name="orchestrator",
        event_type="MISSION_CREATED",
        object_type="mission",
        object_id=record.mission_id,
        payload_summary={
            "project_id": project_id,
            "requested_target_language": record.requested_target_language,
            "mission_type": record.mission_type.value if record.mission_type else None,
            "depth_mode": record.depth_mode.value if record.depth_mode else None,
            "output_mode": record.output_mode.value if record.output_mode else None,
            "data_classification": (
                record.data_classification.value if record.data_classification else None
            ),
            "source": metadata.get("source"),
            "project_name": metadata.get("project_name"),
        },
    )

    _main.start_lifecycle_task(app, record.mission_id)
    return record


@router.get("/missions/{mission_id}")
async def get_mission(
    request: Request,
    mission_id: str,
    _auth: AuthContext = READ_AUTH_DEP,
) -> MissionRecord:
    import orchestrator.main as _main

    app = request.app
    await _main._ensure_db_ready(app)
    record = await _main._fetch_existing_mission(app, mission_id)
    enforce_mission_tenant_access(app.state.settings, _auth, record.metadata)
    return record


@router.patch(
    "/missions/{mission_id}",
    response_model=MissionRecord,
)
async def patch_mission_metadata(
    request: Request,
    mission_id: str,
    payload: MissionMetadataPatchRequest,
    _auth: AuthContext = INTERNAL_AUTH_DEP,
) -> MissionRecord:
    """Update whitelisted operator-editable metadata fields (such as mission rename)."""
    import orchestrator.main as _main

    app = request.app
    await _main._ensure_db_ready(app)
    existing = await _main._fetch_existing_mission(app, mission_id)
    enforce_mission_tenant_access(app.state.settings, _auth, existing.metadata)
    updates = _extract_operator_metadata_updates(payload.metadata)
    if not updates:
        return existing
    if hasattr(storage, "merge_mission_metadata_fields"):
        updated = await asyncio.to_thread(
            storage.merge_mission_metadata_fields, app.state.settings, mission_id, updates
        )
    else:
        merged = dict(existing.metadata) if isinstance(existing.metadata, dict) else {}
        merged.update(updates)
        updated = await asyncio.to_thread(
            storage.update_mission_metadata, app.state.settings, mission_id, merged
        )
    if updated is None:
        raise HTTPException(status_code=404, detail="mission not found")
    return updated


_MISSION_SORT_FIELDS = ("created_at", "state", "mission_id", "project_id")
_MISSION_EVENT_SORT_FIELDS = ("ts", "created_at", "event_type", "to_state")
_MISSION_EVENT_SORT_ALIASES = {"created_at": "ts", "to_state": "new_state"}
_MAX_FETCH_ROWS = 1000


def _opt_str(value: Any) -> str | None:
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    return None


def _raw_cursor(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _opt_offset(value: Any) -> int:
    if isinstance(value, int) and not isinstance(value, bool):
        return max(0, value)
    return 0


def _resolve_fetch_limit(
    *,
    limit: int,
    offset: int,
    cursor: str | None,
    has_filter: bool,
    has_pagination_or_response: bool,
    needs_full_window: bool = False,
) -> int:
    start = offset
    if cursor is not None:
        start = decode_cursor(cursor).offset
    if has_filter or needs_full_window:
        return _MAX_FETCH_ROWS
    if not has_pagination_or_response:
        return limit
    return min(_MAX_FETCH_ROWS, start + limit + 1)


def _resolve_list_tenant_filter(settings: Any, auth: AuthContext) -> str | None:
    if not getattr(settings, "tenant_isolation_enabled", False):
        return None
    if "admin" in auth.roles and not auth.tenant_id:
        return None
    if not auth.tenant_id:
        raise HTTPException(status_code=403, detail="cross-tenant mission access denied")
    return auth.tenant_id


def _match_mission_filters(
    record: MissionRecord,
    *,
    state_filter: str | None,
    project_filter: str | None,
    language_filter: str | None,
    tenant_filter: str | None = None,
) -> bool:
    if tenant_filter is not None:
        meta = record.metadata if isinstance(record.metadata, dict) else {}
        raw_tenant = meta.get("tenant_id")
        mission_tenant = raw_tenant.strip() if isinstance(raw_tenant, str) else ""
        if not mission_tenant or mission_tenant != tenant_filter:
            return False
    if state_filter and record.state.value.upper() != state_filter.upper():
        return False
    if project_filter and (record.project_id or "") != project_filter:
        return False
    if language_filter:
        lang = (record.requested_target_language or "").strip().lower()
        if lang != language_filter.lower():
            return False
    return True


def _fetch_mission_rows(
    settings: Any,
    *,
    fetch_limit: int,
    state_filter: str | None,
    project_filter: str | None,
    language_filter: str | None,
    tenant_filter: str | None,
) -> list[MissionRecord]:
    summary_fn = getattr(storage, "list_missions_summary", None)
    list_fn = getattr(storage, "list_missions", None)
    # Use lightweight SQL-filtered projection when available and storage.list_missions
    # has not been monkeypatched by unit tests.
    if callable(summary_fn) and (list_fn is _storage_missions.list_missions):
        import inspect

        params = inspect.signature(summary_fn).parameters
        kwargs: dict[str, Any] = {}
        for key, val in (
            ("limit", fetch_limit),
            ("state", state_filter),
            ("project_id", project_filter),
            ("language", language_filter),
            ("tenant_id", tenant_filter),
        ):
            if key in params and val is not None:
                kwargs[key] = val
        return list(summary_fn(settings, **kwargs))
    return list(storage.list_missions(settings, fetch_limit))


@router.get("/missions")
async def list_missions(
    request: Request,
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    cursor: str | None = Query(default=None, max_length=512),
    sort_by: str | None = Query(default=None, max_length=64),
    sort_dir: str | None = Query(default=None, pattern="^(asc|desc)$"),
    state: str | None = Query(default=None, max_length=64),
    project_id: str | None = Query(default=None, max_length=128),
    language: str | None = Query(default=None, max_length=64),
    response: Response = None,  # type: ignore[assignment]
    _auth: AuthContext = READ_AUTH_DEP,
) -> list[MissionRecord]:
    import orchestrator.main as _main

    app = request.app
    await _main._ensure_db_ready(app)
    tenant_f = _resolve_list_tenant_filter(app.state.settings, _auth)
    eff_offset = _opt_offset(offset)
    eff_cursor = _raw_cursor(cursor)
    eff_sort_by = _opt_str(sort_by)
    eff_sort_dir = _opt_str(sort_dir)
    state_f = _opt_str(state)
    project_f = _opt_str(project_id)
    language_f = _opt_str(language)
    has_filter = bool(state_f or project_f or language_f or tenant_f)
    has_page_or_resp = (
        response is not None
        or eff_offset > 0
        or eff_cursor is not None
        or bool(eff_sort_by or eff_sort_dir)
    )
    needs_full = bool(
        (eff_sort_by and eff_sort_by != "created_at") or eff_sort_dir == "asc"
    )
    try:
        fetch_limit = _resolve_fetch_limit(
            limit=limit,
            offset=eff_offset,
            cursor=eff_cursor,
            has_filter=has_filter,
            has_pagination_or_response=has_page_or_resp,
            needs_full_window=needs_full,
        )
        rows = await asyncio.to_thread(
            _fetch_mission_rows,
            app.state.settings,
            fetch_limit=fetch_limit,
            state_filter=state_f,
            project_filter=project_f,
            language_filter=language_f,
            tenant_filter=tenant_f,
        )
        page = apply_collection_query(
            rows,
            limit=limit,
            offset=eff_offset,
            cursor=eff_cursor,
            sort_by=eff_sort_by,
            sort_dir=eff_sort_dir,
            allowed_sort_fields=_MISSION_SORT_FIELDS,
            default_sort_field="created_at",
            filter_fn=(
                (
                    lambda rec: _match_mission_filters(
                        rec,
                        state_filter=state_f,
                        project_filter=project_f,
                        language_filter=language_f,
                        tenant_filter=tenant_f,
                    )
                )
                if has_filter
                else None
            ),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if response is not None:
        attach_pagination_headers(response, request.url, page, limit=limit)
    return page.items


@router.get("/missions/{mission_id}/events")
async def get_mission_events(
    request: Request,
    mission_id: str,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    cursor: str | None = Query(default=None, max_length=512),
    sort_by: str | None = Query(default=None, max_length=64),
    sort_dir: str | None = Query(default=None, pattern="^(asc|desc)$"),
    event_type: str | None = Query(default=None, max_length=128),
    response: Response = None,  # type: ignore[assignment]
    _auth: AuthContext = READ_AUTH_DEP,
) -> list[dict[str, Any]]:
    import orchestrator.main as _main

    app = request.app
    await _main._ensure_db_ready(app)
    mission = await _main._fetch_existing_mission(app, mission_id)
    enforce_mission_tenant_access(app.state.settings, _auth, mission.metadata)
    eff_offset = _opt_offset(offset)
    eff_cursor = _raw_cursor(cursor)
    eff_sort_by = _opt_str(sort_by)
    eff_sort_dir = _opt_str(sort_dir)
    event_type_f = _opt_str(event_type)
    has_filter = bool(event_type_f)
    has_page_or_resp = response is not None or eff_offset > 0 or eff_cursor is not None or bool(eff_sort_by or eff_sort_dir)
    needs_full = bool(
        (eff_sort_by and eff_sort_by not in {"ts", "created_at"}) or eff_sort_dir == "asc"
    )
    try:
        fetch_limit = _resolve_fetch_limit(
            limit=limit,
            offset=eff_offset,
            cursor=eff_cursor,
            has_filter=has_filter,
            has_pagination_or_response=has_page_or_resp,
            needs_full_window=needs_full,
        )
        events = await asyncio.to_thread(
            storage.list_mission_events, app.state.settings, mission_id, fetch_limit
        )
        dumped = [event.model_dump() for event in events]
        page = apply_collection_query(
            dumped,
            limit=limit,
            offset=eff_offset,
            cursor=eff_cursor,
            sort_by=eff_sort_by,
            sort_dir=eff_sort_dir,
            allowed_sort_fields=_MISSION_EVENT_SORT_FIELDS,
            default_sort_field="ts",
            field_aliases=_MISSION_EVENT_SORT_ALIASES,
            filter_fn=(
                (lambda item: str(item.get("event_type") or "").upper() == event_type_f.upper())
                if event_type_f
                else None
            ),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if response is not None:
        attach_pagination_headers(response, request.url, page, limit=limit)
    return page.items


@router.get("/missions/{mission_id}/runtime-qc")
async def get_public_runtime_qc(
    request: Request,
    mission_id: str,
    _auth: AuthContext = READ_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main

    app = request.app
    await _main._ensure_db_ready(app)
    mission = await _main._fetch_existing_mission(app, mission_id)
    enforce_mission_tenant_access(app.state.settings, _auth, mission.metadata)
    record = await asyncio.to_thread(storage.get_runtime_qc_report, app.state.settings, mission_id)
    if record is None:
        metadata = mission.metadata if isinstance(mission.metadata, dict) else {}
        report = metadata.get("runtime_qc_report")
        if not isinstance(report, dict):
            raise HTTPException(status_code=404, detail="runtime QC report not found")
        record = {
            "mission_id": mission_id,
            "execution_result": report,
            "qc_assessment": report.get("qc_assessment") if isinstance(report, dict) else {},
        }
    execution = record.get("execution_result") if isinstance(record, dict) else {}
    if not isinstance(execution, dict):
        execution = {}
    qc_assessment = record.get("qc_assessment") if isinstance(record, dict) else {}
    if not isinstance(qc_assessment, dict):
        qc_assessment = {}
    return {
        "mission_id": mission_id,
        "verdict": execution.get("verdict") or record.get("verdict"),
        "execution_type": execution.get("execution_type") or record.get("execution_type"),
        "qc_verdict": qc_assessment.get("qc_verdict") or record.get("qc_verdict"),
        "deployment_safe": qc_assessment.get("deployment_safe"),
        "stdout_preview": execution.get("stdout_preview") or record.get("stdout_preview"),
        "stderr_preview": None,
        "language": execution.get("language") or record.get("language"),
        "filename": execution.get("filename") or record.get("filename"),
    }


def _cancel_mission_tasks(app: Any, mission_id: str) -> None:
    for attr in ("lifecycle_tasks", "active_mission_tasks"):
        tasks = getattr(app.state, attr, None)
        if not isinstance(tasks, dict):
            continue
        task = tasks.pop(mission_id, None)
        if task is not None and callable(getattr(task, "cancel", None)):
            task.cancel()


async def _apply_mission_state_side_effects(
    app: Any,
    redis_client: Any,
    mission_id: str,
    new_state_value: str,
) -> None:
    from ..llm_delegation.config import clear_mission_terminal

    if new_state_value in {"FAILED", "CANCELLED"}:
        _cancel_mission_tasks(app, mission_id)
        await publish_terminal_mission_marker(redis_client, mission_id)
        await delete_mission_vault(redis_client, mission_id)
    elif new_state_value == "COMPLETE":
        await delete_mission_vault(redis_client, mission_id)
    elif new_state_value in {"QUEUED", "RUNNING", "VERIFIED"}:
        clear_mission_terminal(mission_id)
        if redis_client is not None:
            try:
                await redis_client.delete(f"factory:terminal:{mission_id}")
            except Exception as exc:  # noqa: BLE001
                LOGGER.debug("failed clearing terminal marker for %s: %s", mission_id, exc)


@router.post("/missions/{mission_id}/state")
async def update_mission_state(
    request: Request,
    mission_id: str,
    payload: MissionStateUpdate,
    _auth: AuthContext = MUTATION_AUTH_DEP,
) -> MissionRecord:
    import orchestrator.main as _main

    app = request.app
    redis_ready, _db_ready = await _main._ensure_db_ready(app)
    existing = await _main._fetch_existing_mission(app, mission_id)
    enforce_mission_tenant_access(app.state.settings, _auth, existing.metadata)
    redis_client = getattr(app.state, "redis", None)

    event_type = f"MISSION_{payload.new_state.value}"
    record = await asyncio.to_thread(
        storage.transition_mission_state,
        app.state.settings,
        mission_id,
        payload.expected_state,
        payload.new_state,
        event_type,
    )
    if record is None:
        raise HTTPException(status_code=409, detail="state transition rejected")

    await _apply_mission_state_side_effects(
        app, redis_client, record.mission_id, payload.new_state.value
    )

    if redis_ready and redis_client is not None and app.state.protocol_ready:
        try:
            await _main.emit_state_event(
                app.state.settings,
                app.state.envelope_validator,
                redis_client,
                record,
                event_type,
            )
        except Exception as exc:
            LOGGER.warning("failed to emit state event for %s: %s", record.mission_id, exc)

    await record_audit_event(
        app,
        mission_id=record.mission_id,
        mission=record,
        agent_id=(
            str(
                record.metadata.get("agent_id")
                or record.metadata.get("selected_agent_id")
                or "SYSTEM"
            )
            if isinstance(record.metadata, dict)
            else "SYSTEM"
        ),
        service_name="orchestrator",
        event_type="MISSION_STATE_UPDATED",
        object_type="mission_state",
        object_id=record.mission_id,
        payload_summary={
            "new_state": payload.new_state.value,
            "expected_state": payload.expected_state.value if payload.expected_state else None,
        },
    )

    return record
