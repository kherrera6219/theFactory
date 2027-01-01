"""storage_epics.py — Persistence for Multi-Department Epics, CTO Review Batches, and Workflow Recordings."""

from __future__ import annotations

import uuid
from typing import Any

from .project_identity import normalize_project_id
from .settings import Settings
from .storage_core import (
    _json_to_dict,
    _json_to_list,
    _to_iso,
    get_connection,
    safe_pg_json_dumps,
)
from .storage_projects import _ensure_project_row

ALLOWED_EPIC_STATES = frozenset(
    {
        "DRAFT_RFC",
        "AWAITING_RFC_APPROVAL",
        "AWAITING_PROTOTYPE_SIGNOFF",
        "IN_PROGRESS",
        "INTEGRATION_VERIFYING",
        "COMPLETE",
        "BLOCKED",
        "FAILED",
    }
)
ALLOWED_COMPONENT_STATUSES = frozenset(
    {"pending", "queued", "running", "verified", "invalidated", "blocked", "failed"}
)
ALLOWED_REVIEW_BATCH_STATUSES = frozenset(
    {"applied", "blocked", "rolled_back", "failed"}
)


def _row_to_epic(row: Any) -> dict[str, Any]:
    return {
        "epic_id": row[0],
        "project_id": row[1],
        "title": row[2],
        "state": row[3],
        "require_human_rfc_approval": bool(row[4]),
        "enable_designer_prototype": bool(row[5]),
        "budget_cap_usd": float(row[6]) if row[6] is not None else None,
        "contract_digest": row[7],
        "contract": _json_to_dict(row[8]),
        "prototype": _json_to_dict(row[9]),
        "component_plan": _json_to_dict(row[10]),
        "integration_report": _json_to_dict(row[11]),
        "metadata": _json_to_dict(row[12]),
        "created_at": _to_iso(row[13]),
        "updated_at": _to_iso(row[14]),
    }


def _row_to_epic_component(row: Any) -> dict[str, Any]:
    return {
        "epic_id": row[0],
        "component_id": row[1],
        "title": row[2],
        "target_language": row[3],
        "subpath": row[4],
        "depends_on": _json_to_list(row[5]),
        "estimated_usd": float(row[6] or 0.0),
        "reserved_usd": float(row[7] or 0.0),
        "expected_contract_digest": row[8],
        "output_revision": row[9],
        "child_mission_id": row[10],
        "sow_id": row[11],
        "status": row[12],
        "unit_passed": bool(row[13]),
        "metadata": _json_to_dict(row[14]),
        "updated_at": _to_iso(row[15]),
    }


def _row_to_review_batch(row: Any) -> dict[str, Any]:
    return {
        "review_batch_id": row[0],
        "mission_id": row[1],
        "base_revision_fingerprint": row[2],
        "new_revision_fingerprint": row[3],
        "old_artifact_digest": row[4],
        "new_artifact_digest": row[5],
        "status": row[6],
        "hunk_reverts": _json_to_list(row[7]),
        "comments": _json_to_list(row[8]),
        "result": _json_to_dict(row[9]),
        "created_by": row[10],
        "created_at": _to_iso(row[11]),
    }


def _row_to_workflow_recording(row: Any) -> dict[str, Any]:
    return {
        "recording_id": row[0],
        "project_id": row[1],
        "mission_id": row[2],
        "workflow_name": row[3],
        "backend_mode": row[4],
        "recording": _json_to_dict(row[5]),
        "compiled_spec_text": str(row[6] or ""),
        "last_replay": _json_to_dict(row[7]),
        "retention_days": int(row[8] or 30),
        "deleted": bool(row[9]),
        "captured_at": _to_iso(row[10]),
        "updated_at": _to_iso(row[11]),
    }


def upsert_project_epic(
    settings: Settings,
    *,
    project_id: str,
    title: str,
    epic_id: str | None = None,
    state: str = "DRAFT_RFC",
    require_human_rfc_approval: bool | None = None,
    enable_designer_prototype: bool | None = None,
    budget_cap_usd: float | None = None,
    contract_digest: str | None = None,
    contract: dict[str, Any] | None = None,
    prototype: dict[str, Any] | None = None,
    component_plan: dict[str, Any] | None = None,
    integration_report: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Insert or update a Multi-Department Epic record scoped to *project_id*.

    Leaving an approval setting as ``None`` keeps the stored choice. A new epic requires human
    approval and has no prototype unless told otherwise.
    """
    del settings
    pid = normalize_project_id(project_id)
    eid = str(epic_id or f"epic-{uuid.uuid4().hex[:12]}").strip()[:120]
    safe_state = state if state in ALLOWED_EPIC_STATES else "DRAFT_RFC"
    clean_title = str(title or eid).strip()[:300] or eid
    cap = round(float(budget_cap_usd), 4) if budget_cap_usd is not None else None

    with get_connection() as conn:
        with conn.transaction(), conn.cursor() as cur:
            _ensure_project_row(cur, pid)
            cur.execute(
                """
                INSERT INTO project_epics (
                    epic_id, project_id, title, state,
                    require_human_rfc_approval, enable_designer_prototype,
                    budget_cap_usd, contract_digest, contract_json,
                    prototype_json, component_plan_json, integration_report_json,
                    metadata_json, created_at, updated_at
                )
                VALUES (
                    %s, %s, %s, %s, COALESCE(%s, TRUE), COALESCE(%s, FALSE), %s, %s,
                    %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb,
                    NOW(), NOW()
                )
                ON CONFLICT (epic_id) DO UPDATE SET
                    title = COALESCE(NULLIF(EXCLUDED.title, ''), project_epics.title),
                    state = EXCLUDED.state,
                    require_human_rfc_approval = COALESCE(%s, project_epics.require_human_rfc_approval),
                    enable_designer_prototype = COALESCE(%s, project_epics.enable_designer_prototype),
                    budget_cap_usd = COALESCE(EXCLUDED.budget_cap_usd, project_epics.budget_cap_usd),
                    contract_digest = COALESCE(EXCLUDED.contract_digest, project_epics.contract_digest),
                    contract_json = CASE
                        WHEN EXCLUDED.contract_json = '{}'::jsonb THEN project_epics.contract_json
                        ELSE EXCLUDED.contract_json
                    END,
                    prototype_json = CASE
                        WHEN EXCLUDED.prototype_json = '{}'::jsonb THEN project_epics.prototype_json
                        ELSE EXCLUDED.prototype_json
                    END,
                    component_plan_json = CASE
                        WHEN EXCLUDED.component_plan_json = '{}'::jsonb THEN project_epics.component_plan_json
                        ELSE EXCLUDED.component_plan_json
                    END,
                    integration_report_json = CASE
                        WHEN EXCLUDED.integration_report_json = '{}'::jsonb THEN project_epics.integration_report_json
                        ELSE EXCLUDED.integration_report_json
                    END,
                    metadata_json = project_epics.metadata_json || EXCLUDED.metadata_json,
                    updated_at = NOW()
                WHERE project_epics.project_id = EXCLUDED.project_id
                RETURNING
                    epic_id, project_id, title, state,
                    require_human_rfc_approval, enable_designer_prototype,
                    budget_cap_usd, contract_digest, contract_json,
                    prototype_json, component_plan_json, integration_report_json,
                    metadata_json, created_at, updated_at
                """,
                (
                    eid,
                    pid,
                    clean_title,
                    safe_state,
                    require_human_rfc_approval,
                    enable_designer_prototype,
                    cap,
                    contract_digest,
                    safe_pg_json_dumps(contract if isinstance(contract, dict) else {}),
                    safe_pg_json_dumps(prototype if isinstance(prototype, dict) else {}),
                    safe_pg_json_dumps(component_plan if isinstance(component_plan, dict) else {}),
                    safe_pg_json_dumps(integration_report if isinstance(integration_report, dict) else {}),
                    safe_pg_json_dumps(metadata if isinstance(metadata, dict) else {}),
                    require_human_rfc_approval,
                    enable_designer_prototype,
                ),
            )
            row = cur.fetchone()
    if row is None:
        raise ValueError(f"epic {eid!r} already belongs to a different project")
    return _row_to_epic(row)


def fetch_project_epic(
    settings: Settings,
    project_id: str,
    epic_id: str,
) -> dict[str, Any] | None:
    """Fetch one project epic row together with its ordered component rows."""
    del settings
    pid = normalize_project_id(project_id)
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT epic_id, project_id, title, state,
                       require_human_rfc_approval, enable_designer_prototype,
                       budget_cap_usd, contract_digest, contract_json,
                       prototype_json, component_plan_json, integration_report_json,
                       metadata_json, created_at, updated_at
                FROM project_epics
                WHERE project_id = %s AND epic_id = %s
                """,
                (pid, str(epic_id).strip()),
            )
            row = cur.fetchone()
    if not row:
        return None
    epic = _row_to_epic(row)
    epic["components"] = list_epic_components(None, str(epic["epic_id"]))  # type: ignore[arg-type]
    return epic


def list_project_epics(
    settings: Settings,
    project_id: str,
    *,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """List Multi-Department Epics for *project_id* ordered newest-first."""
    del settings
    pid = normalize_project_id(project_id)
    safe_limit = max(1, min(int(limit), 200))
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT epic_id, project_id, title, state,
                       require_human_rfc_approval, enable_designer_prototype,
                       budget_cap_usd, contract_digest, contract_json,
                       prototype_json, component_plan_json, integration_report_json,
                       metadata_json, created_at, updated_at
                FROM project_epics
                WHERE project_id = %s
                ORDER BY updated_at DESC, created_at DESC
                LIMIT %s
                """,
                (pid, safe_limit),
            )
            rows = cur.fetchall()
            epics = [_row_to_epic(row) for row in rows]
            if not epics:
                return []
            epic_ids = [str(item["epic_id"]) for item in epics]
            cur.execute(
                """
                SELECT epic_id, component_id, title, target_language, subpath,
                       depends_on_json, estimated_usd, reserved_usd,
                       expected_contract_digest, output_revision,
                       child_mission_id, sow_id, status, unit_passed,
                       metadata_json, updated_at
                FROM project_epic_components
                WHERE epic_id = ANY(%s)
                ORDER BY epic_id ASC, component_id ASC
                """,
                (epic_ids,),
            )
            comp_rows = cur.fetchall()
    components_by_epic: dict[str, list[dict[str, Any]]] = {}
    for comp_row in comp_rows:
        comp = _row_to_epic_component(comp_row)
        components_by_epic.setdefault(str(comp["epic_id"]), []).append(comp)
    for item in epics:
        item["components"] = components_by_epic.get(str(item["epic_id"]), [])
    return epics


def upsert_epic_component(
    settings: Settings,
    *,
    epic_id: str,
    component_id: str,
    title: str,
    target_language: str,
    subpath: str,
    depends_on: list[Any] | None = None,
    estimated_usd: float = 0.0,
    reserved_usd: float = 0.0,
    expected_contract_digest: str | None = None,
    output_revision: str | None = None,
    child_mission_id: str | None = None,
    sow_id: str | None = None,
    status: str = "pending",
    unit_passed: bool = False,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Insert or update one single-specialist component row under *epic_id*."""
    del settings
    safe_status = status if status in ALLOWED_COMPONENT_STATUSES else "pending"
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO project_epic_components (
                    epic_id, component_id, title, target_language, subpath,
                    depends_on_json, estimated_usd, reserved_usd,
                    expected_contract_digest, output_revision,
                    child_mission_id, sow_id, status, unit_passed,
                    metadata_json, updated_at
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s::jsonb, %s, %s,
                    %s, %s, %s, %s, %s, %s, %s::jsonb, NOW()
                )
                ON CONFLICT (epic_id, component_id) DO UPDATE SET
                    title = EXCLUDED.title,
                    target_language = EXCLUDED.target_language,
                    subpath = EXCLUDED.subpath,
                    depends_on_json = EXCLUDED.depends_on_json,
                    estimated_usd = EXCLUDED.estimated_usd,
                    reserved_usd = EXCLUDED.reserved_usd,
                    expected_contract_digest = COALESCE(
                        EXCLUDED.expected_contract_digest,
                        project_epic_components.expected_contract_digest
                    ),
                    output_revision = COALESCE(
                        EXCLUDED.output_revision,
                        project_epic_components.output_revision
                    ),
                    child_mission_id = COALESCE(
                        EXCLUDED.child_mission_id,
                        project_epic_components.child_mission_id
                    ),
                    sow_id = COALESCE(EXCLUDED.sow_id, project_epic_components.sow_id),
                    status = EXCLUDED.status,
                    unit_passed = EXCLUDED.unit_passed,
                    metadata_json = project_epic_components.metadata_json || EXCLUDED.metadata_json,
                    updated_at = NOW()
                RETURNING
                    epic_id, component_id, title, target_language, subpath,
                    depends_on_json, estimated_usd, reserved_usd,
                    expected_contract_digest, output_revision,
                    child_mission_id, sow_id, status, unit_passed,
                    metadata_json, updated_at
                """,
                (
                    str(epic_id).strip(),
                    str(component_id).strip()[:120],
                    str(title or component_id).strip()[:240],
                    str(target_language or "python").strip().lower()[:64],
                    str(subpath or component_id).strip()[:240],
                    safe_pg_json_dumps(list(depends_on or [])),
                    round(float(estimated_usd or 0.0), 4),
                    round(float(reserved_usd or 0.0), 4),
                    expected_contract_digest,
                    output_revision,
                    child_mission_id,
                    sow_id,
                    safe_status,
                    bool(unit_passed),
                    safe_pg_json_dumps(metadata if isinstance(metadata, dict) else {}),
                ),
            )
            row = cur.fetchone()
    return _row_to_epic_component(row)


def list_epic_components(settings: Settings, epic_id: str) -> list[dict[str, Any]]:
    """List all component rows belonging to *epic_id*."""
    del settings
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT epic_id, component_id, title, target_language, subpath,
                       depends_on_json, estimated_usd, reserved_usd,
                       expected_contract_digest, output_revision,
                       child_mission_id, sow_id, status, unit_passed,
                       metadata_json, updated_at
                FROM project_epic_components
                WHERE epic_id = %s
                ORDER BY component_id ASC
                """,
                (str(epic_id).strip(),),
            )
            rows = cur.fetchall()
    return [_row_to_epic_component(row) for row in rows]


def insert_mission_review_batch(
    settings: Settings,
    *,
    mission_id: str,
    base_revision_fingerprint: str,
    new_revision_fingerprint: str | None,
    old_artifact_digest: str | None,
    new_artifact_digest: str | None,
    status: str = "applied",
    hunk_reverts: list[dict[str, Any]] | None = None,
    comments: list[dict[str, Any]] | None = None,
    result: dict[str, Any] | None = None,
    created_by: str = "operator",
    review_batch_id: str | None = None,
) -> dict[str, Any]:
    """Persist an applied CTO inline diff-review revision batch for *mission_id*."""
    del settings
    bid = str(review_batch_id or f"revbatch-{uuid.uuid4().hex[:12]}").strip()[:120]
    safe_status = status if status in ALLOWED_REVIEW_BATCH_STATUSES else "applied"
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO mission_review_batches (
                    review_batch_id, mission_id, base_revision_fingerprint,
                    new_revision_fingerprint, old_artifact_digest, new_artifact_digest,
                    status, hunk_reverts_json, comments_json, result_json,
                    created_by, created_at
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s, %s,
                    %s::jsonb, %s::jsonb, %s::jsonb, %s, NOW()
                )
                RETURNING
                    review_batch_id, mission_id, base_revision_fingerprint,
                    new_revision_fingerprint, old_artifact_digest, new_artifact_digest,
                    status, hunk_reverts_json, comments_json, result_json,
                    created_by, created_at
                """,
                (
                    bid,
                    str(mission_id).strip(),
                    str(base_revision_fingerprint).strip()[:240],
                    new_revision_fingerprint,
                    old_artifact_digest,
                    new_artifact_digest,
                    safe_status,
                    safe_pg_json_dumps(list(hunk_reverts or [])),
                    safe_pg_json_dumps(list(comments or [])),
                    safe_pg_json_dumps(result if isinstance(result, dict) else {}),
                    str(created_by or "operator").strip()[:160],
                ),
            )
            row = cur.fetchone()
    return _row_to_review_batch(row)


def list_mission_review_batches(
    settings: Settings,
    mission_id: str,
    *,
    limit: int = 30,
) -> list[dict[str, Any]]:
    """List persisted CTO review revision batches for *mission_id* newest-first."""
    del settings
    safe_limit = max(1, min(int(limit), 100))
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT review_batch_id, mission_id, base_revision_fingerprint,
                       new_revision_fingerprint, old_artifact_digest, new_artifact_digest,
                       status, hunk_reverts_json, comments_json, result_json,
                       created_by, created_at
                FROM mission_review_batches
                WHERE mission_id = %s
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (str(mission_id).strip(), safe_limit),
            )
            rows = cur.fetchall()
    return [_row_to_review_batch(row) for row in rows]


def upsert_workflow_recording(
    settings: Settings,
    *,
    project_id: str,
    recording: dict[str, Any],
    compiled_spec_text: str = "",
    mission_id: str | None = None,
    last_replay: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Persist or update a PII-redacted workflow_recording.v1 document and compiled spec."""
    del settings
    pid = normalize_project_id(project_id)
    rec_id = str(recording.get("recording_id") or f"rec-{uuid.uuid4().hex[:12]}").strip()[:120]
    wf_name = str(recording.get("workflow_name") or "workflow").strip()[:240]
    b_mode = str(recording.get("backend_mode") or "fixture").strip().lower()[:64]
    ret_days = max(1, int(recording.get("retention_days") or 30))
    is_deleted = bool(recording.get("deleted", False))

    with get_connection() as conn:
        with conn.transaction(), conn.cursor() as cur:
            _ensure_project_row(cur, pid)
            cur.execute(
                """
                INSERT INTO project_workflow_recordings (
                    recording_id, project_id, mission_id, workflow_name,
                    backend_mode, recording_json, compiled_spec_text,
                    last_replay_json, retention_days, deleted,
                    captured_at, updated_at
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s::jsonb, %s,
                    %s::jsonb, %s, %s, NOW(), NOW()
                )
                ON CONFLICT (recording_id) DO UPDATE SET
                    mission_id = COALESCE(EXCLUDED.mission_id, project_workflow_recordings.mission_id),
                    workflow_name = EXCLUDED.workflow_name,
                    backend_mode = EXCLUDED.backend_mode,
                    recording_json = EXCLUDED.recording_json,
                    compiled_spec_text = CASE
                        WHEN EXCLUDED.compiled_spec_text = '' AND NOT EXCLUDED.deleted
                        THEN project_workflow_recordings.compiled_spec_text
                        ELSE EXCLUDED.compiled_spec_text
                    END,
                    last_replay_json = CASE
                        WHEN EXCLUDED.last_replay_json = '{}'::jsonb AND NOT EXCLUDED.deleted
                        THEN project_workflow_recordings.last_replay_json
                        ELSE EXCLUDED.last_replay_json
                    END,
                    retention_days = EXCLUDED.retention_days,
                    deleted = EXCLUDED.deleted,
                    updated_at = NOW()
                WHERE project_workflow_recordings.project_id = EXCLUDED.project_id
                RETURNING
                    recording_id, project_id, mission_id, workflow_name,
                    backend_mode, recording_json, compiled_spec_text,
                    last_replay_json, retention_days, deleted,
                    captured_at, updated_at
                """,
                (
                    rec_id,
                    pid,
                    mission_id,
                    wf_name,
                    b_mode,
                    safe_pg_json_dumps(recording),
                    str(compiled_spec_text or ""),
                    safe_pg_json_dumps(last_replay if isinstance(last_replay, dict) else {}),
                    ret_days,
                    is_deleted,
                ),
            )
            row = cur.fetchone()
    if row is None:
        raise ValueError(f"workflow recording {rec_id!r} already belongs to a different project")
    return _row_to_workflow_recording(row)


def purge_expired_workflow_recordings(settings: Settings) -> int:
    """Delete recordings kept longer than the retention period chosen when they were saved."""
    del settings
    with get_connection() as conn:
        with conn.transaction(), conn.cursor() as cur:
            cur.execute(
                """
                DELETE FROM project_workflow_recordings
                WHERE captured_at + retention_days * INTERVAL '1 day' < NOW()
                """
            )
            return int(cur.rowcount or 0)


def fetch_workflow_recording(
    settings: Settings,
    project_id: str,
    recording_id: str,
) -> dict[str, Any] | None:
    """Fetch a single workflow recording row scoped strictly to *project_id*."""
    del settings
    pid = normalize_project_id(project_id)
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT recording_id, project_id, mission_id, workflow_name,
                       backend_mode, recording_json, compiled_spec_text,
                       last_replay_json, retention_days, deleted,
                       captured_at, updated_at
                FROM project_workflow_recordings
                WHERE project_id = %s AND recording_id = %s
                """,
                (pid, str(recording_id).strip()),
            )
            row = cur.fetchone()
    return _row_to_workflow_recording(row) if row else None


def list_workflow_recordings(
    settings: Settings,
    project_id: str,
    *,
    mission_id: str | None = None,
    include_deleted: bool = False,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """List workflow recordings for *project_id* (optionally filtered by *mission_id*)."""
    del settings
    pid = normalize_project_id(project_id)
    safe_limit = max(1, min(int(limit), 200))
    clauses = ["project_id = %s"]
    params: list[Any] = [pid]
    if mission_id:
        clauses.append("mission_id = %s")
        params.append(str(mission_id).strip())
    if not include_deleted:
        clauses.append("deleted = FALSE")
    params.append(safe_limit)
    where_sql = " AND ".join(clauses)

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT recording_id, project_id, mission_id, workflow_name,
                       backend_mode, recording_json, compiled_spec_text,
                       last_replay_json, retention_days, deleted,
                       captured_at, updated_at
                FROM project_workflow_recordings
                WHERE {where_sql}
                ORDER BY updated_at DESC, captured_at DESC
                LIMIT %s
                """,  # nosec B608
                tuple(params),
            )
            rows = cur.fetchall()
    return [_row_to_workflow_recording(row) for row in rows]
