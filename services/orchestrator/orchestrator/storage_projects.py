"""storage_projects.py — Project continuity bus: projects, handoff, work ledger."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from .project_identity import normalize_project_id, resolve_project_id
from .settings import Settings
from .storage_core import (
    _json_to_dict,
    _json_to_list,
    _to_iso,
    get_connection,
    safe_pg_json_dumps,
)

ALLOWED_WORK_STATUSES = frozenset({"open", "in_progress", "blocked", "done"})
ALLOWED_DECISION_STATUSES = frozenset(
    {"suggested", "approved", "pinned", "superseded", "forgotten"}
)
ALLOWED_DECISION_SOURCES = frozenset({"owner", "pm_suggestion", "mission", "import"})


def upsert_project(
    settings: Settings,
    *,
    project_id: str,
    project_name: str | None = None,
    source: str | None = None,
    status: str = "active",
    plan_authority: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Insert or update a project row. Returns the persisted project dict."""
    pid = normalize_project_id(project_id)
    name = (project_name or pid).strip() or pid
    plan_authority = plan_authority if isinstance(plan_authority, dict) else {}
    metadata = metadata if isinstance(metadata, dict) else {}
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO projects (
                    project_id, project_name, source, status,
                    plan_authority_json, metadata_json, created_at, updated_at
                )
                VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb, NOW(), NOW())
                ON CONFLICT (project_id) DO UPDATE SET
                    project_name = COALESCE(NULLIF(EXCLUDED.project_name, ''), projects.project_name),
                    source = COALESCE(EXCLUDED.source, projects.source),
                    status = EXCLUDED.status,
                    plan_authority_json = CASE
                        WHEN EXCLUDED.plan_authority_json = '{}'::jsonb
                        THEN projects.plan_authority_json
                        ELSE EXCLUDED.plan_authority_json
                    END,
                    metadata_json = projects.metadata_json || EXCLUDED.metadata_json,
                    updated_at = NOW()
                RETURNING
                    project_id, project_name, source, status,
                    plan_authority_json, metadata_json, created_at, updated_at
                """,
                (
                    pid,
                    name,
                    source,
                    status,
                    safe_pg_json_dumps(plan_authority),
                    safe_pg_json_dumps(metadata),
                ),
            )
            row = cur.fetchone()
    return _row_to_project(row)


def fetch_project(settings: Settings, project_id: str) -> dict[str, Any] | None:
    """Fetch a single project row by project_id, or None if not found."""
    pid = normalize_project_id(project_id)
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT project_id, project_name, source, status,
                       plan_authority_json, metadata_json, created_at, updated_at
                FROM projects
                WHERE project_id = %s
                """,
                (pid,),
            )
            row = cur.fetchone()
    if not row:
        return None
    return _row_to_project(row)


def upsert_project_handoff(
    settings: Settings,
    *,
    project_id: str,
    current_phase: str = "intake",
    next_action: str = "pm_intake",
    blockers: list[Any] | None = None,
    last_mission_id: str | None = None,
    plan_revision: int | None = None,
    plan_summary: str | None = None,
    authority: dict[str, Any] | None = None,
    evidence_refs: list[Any] | None = None,
) -> dict[str, Any]:
    """Upsert the single handoff row for a project."""
    pid = normalize_project_id(project_id)
    blockers = blockers if isinstance(blockers, list) else []
    authority = authority if isinstance(authority, dict) else {}
    evidence_refs = evidence_refs if isinstance(evidence_refs, list) else []
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO project_handoff (
                    project_id, current_phase, next_action, blockers_json,
                    last_mission_id, plan_revision, plan_summary,
                    authority_json, evidence_refs_json, updated_at
                )
                VALUES (%s, %s, %s, %s::jsonb, %s, %s, %s, %s::jsonb, %s::jsonb, NOW())
                ON CONFLICT (project_id) DO UPDATE SET
                    current_phase = EXCLUDED.current_phase,
                    next_action = EXCLUDED.next_action,
                    blockers_json = EXCLUDED.blockers_json,
                    last_mission_id = COALESCE(EXCLUDED.last_mission_id, project_handoff.last_mission_id),
                    plan_revision = COALESCE(EXCLUDED.plan_revision, project_handoff.plan_revision),
                    plan_summary = COALESCE(EXCLUDED.plan_summary, project_handoff.plan_summary),
                    authority_json = CASE
                        WHEN EXCLUDED.authority_json = '{}'::jsonb
                        THEN project_handoff.authority_json
                        ELSE EXCLUDED.authority_json
                    END,
                    evidence_refs_json = EXCLUDED.evidence_refs_json,
                    updated_at = NOW()
                RETURNING
                    project_id, current_phase, next_action, blockers_json,
                    last_mission_id, plan_revision, plan_summary,
                    authority_json, evidence_refs_json, updated_at
                """,
                (
                    pid,
                    current_phase,
                    next_action,
                    safe_pg_json_dumps(blockers),
                    last_mission_id,
                    int(plan_revision) if plan_revision is not None else 0,
                    plan_summary,
                    safe_pg_json_dumps(authority),
                    safe_pg_json_dumps(evidence_refs),
                ),
            )
            row = cur.fetchone()
    return _row_to_handoff(row)


def fetch_project_handoff(settings: Settings, project_id: str) -> dict[str, Any] | None:
    """Fetch the current handoff state for a project, or None if not initialized."""
    pid = normalize_project_id(project_id)
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT project_id, current_phase, next_action, blockers_json,
                       last_mission_id, plan_revision, plan_summary,
                       authority_json, evidence_refs_json, updated_at
                FROM project_handoff
                WHERE project_id = %s
                """,
                (pid,),
            )
            row = cur.fetchone()
    if not row:
        return None
    return _row_to_handoff(row)


def upsert_work_item(
    settings: Settings,
    *,
    project_id: str,
    title: str,
    work_item_id: str | None = None,
    status: str = "open",
    source: str = "mission",
    mission_id: str | None = None,
    sort_order: int = 0,
    evidence_ref: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Insert or update one work-ledger row."""
    pid = normalize_project_id(project_id)
    title_clean = str(title or "").strip() or "untitled"
    status_clean = status if status in ALLOWED_WORK_STATUSES else "open"
    wid = work_item_id or f"wi-{uuid.uuid4().hex[:12]}"
    metadata = metadata if isinstance(metadata, dict) else {}
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO project_work_items (
                    work_item_id, project_id, title, status, source,
                    mission_id, sort_order, evidence_ref, metadata_json,
                    created_at, updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, NOW(), NOW())
                ON CONFLICT (work_item_id) DO UPDATE SET
                    title = EXCLUDED.title,
                    status = EXCLUDED.status,
                    source = EXCLUDED.source,
                    mission_id = COALESCE(EXCLUDED.mission_id, project_work_items.mission_id),
                    sort_order = EXCLUDED.sort_order,
                    evidence_ref = COALESCE(EXCLUDED.evidence_ref, project_work_items.evidence_ref),
                    metadata_json = project_work_items.metadata_json || EXCLUDED.metadata_json,
                    updated_at = NOW()
                WHERE project_work_items.project_id = EXCLUDED.project_id
                RETURNING
                    work_item_id, project_id, title, status, source,
                    mission_id, sort_order, evidence_ref, metadata_json,
                    created_at, updated_at
                """,
                (
                    wid,
                    pid,
                    title_clean,
                    status_clean,
                    source,
                    mission_id,
                    int(sort_order),
                    evidence_ref,
                    safe_pg_json_dumps(metadata),
                ),
            )
            row = cur.fetchone()
    if row is None:
        raise ValueError(f"work item {wid!r} already belongs to a different project")
    return _row_to_work_item(row)


def list_work_items(
    settings: Settings,
    project_id: str,
    *,
    status: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """List work items for a project ordered by sort_order and creation time."""
    pid = normalize_project_id(project_id)
    limit = max(1, min(int(limit), 500))
    with get_connection() as conn:
        with conn.cursor() as cur:
            if status and status in ALLOWED_WORK_STATUSES:
                cur.execute(
                    """
                    SELECT work_item_id, project_id, title, status, source,
                           mission_id, sort_order, evidence_ref, metadata_json,
                           created_at, updated_at
                    FROM project_work_items
                    WHERE project_id = %s AND status = %s
                    ORDER BY sort_order ASC, created_at ASC
                    LIMIT %s
                    """,
                    (pid, status, limit),
                )
            else:
                cur.execute(
                    """
                    SELECT work_item_id, project_id, title, status, source,
                           mission_id, sort_order, evidence_ref, metadata_json,
                           created_at, updated_at
                    FROM project_work_items
                    WHERE project_id = %s
                    ORDER BY sort_order ASC, created_at ASC
                    LIMIT %s
                    """,
                    (pid, limit),
                )
            rows = cur.fetchall()
    return [_row_to_work_item(row) for row in rows]


def mark_work_items_done_for_mission(
    settings: Settings,
    *,
    project_id: str,
    mission_id: str,
    evidence_ref: str | None = None,
    only_statuses: tuple[str, ...] = ("open", "in_progress"),
) -> int:
    """Mark work items claimed by this mission as done. Returns row count."""
    pid = normalize_project_id(project_id)
    statuses = [s for s in only_statuses if s in ALLOWED_WORK_STATUSES]
    if not statuses:
        return 0
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE project_work_items
                SET status = 'done',
                    evidence_ref = COALESCE(%s, evidence_ref),
                    updated_at = NOW()
                WHERE project_id = %s
                  AND mission_id = %s
                  AND status = ANY(%s)
                """,
                (evidence_ref, pid, mission_id, list(statuses)),
            )
            return int(cur.rowcount or 0)


def load_project_bus(settings: Settings, project_id: str) -> dict[str, Any]:
    """Load project + handoff + open/in_progress/blocked work items."""
    pid = normalize_project_id(project_id)
    project = fetch_project(settings, pid)
    handoff = fetch_project_handoff(settings, pid)
    items = list_work_items(settings, pid, limit=200)
    openish = [i for i in items if i.get("status") in {"open", "in_progress", "blocked"}]
    return {
        "project_id": pid,
        "project": project,
        "handoff": handoff,
        "work_items": items,
        "open_work_items": openish,
        "loaded_at": datetime.now(UTC).isoformat(),
    }


def resolve_project_id_for_mission(metadata: dict[str, Any] | None, mission_id: str) -> str:
    """Resolve the normalized project_id for a mission from metadata or mission_id."""
    return resolve_project_id(metadata, mission_id=mission_id)


def _ensure_project_row(cur: Any, project_id: str) -> None:
    """Guarantee parent ``projects`` row exists before FK-constrained child inserts."""
    cur.execute(
        """
        INSERT INTO projects (project_id, project_name, status, created_at, updated_at)
        VALUES (%s, %s, 'active', NOW(), NOW())
        ON CONFLICT (project_id) DO NOTHING
        """,
        (project_id, project_id),
    )


def upsert_project_decision(
    settings: Settings,
    *,
    project_id: str,
    decision_key: str,
    title: str,
    value: str,
    rationale: str | None = None,
    source: str = "owner",
    owner: str = "operator",
    effective_revision: str | None = None,
    status: str = "approved",
    supersedes_decision_id: str | None = None,
    supersede_active: bool = False,
    decision_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create or supersede a versioned project decision strictly scoped to *project_id*."""
    pid = normalize_project_id(project_id)
    safe_status = status if status in ALLOWED_DECISION_STATUSES else "approved"
    safe_source = source if source in ALLOWED_DECISION_SOURCES else "owner"
    key = str(decision_key or "").strip()[:160]
    if not key:
        raise ValueError("decision_key is required")
    did = str(decision_id or f"dec-{uuid.uuid4()}").strip()[:160]
    meta = metadata if isinstance(metadata, dict) else {}

    with get_connection() as conn:
        with conn.transaction(), conn.cursor() as cur:
            _ensure_project_row(cur, pid)
            prior_id = supersedes_decision_id
            if supersede_active and safe_status in {"approved", "pinned"}:
                cur.execute(
                    """
                    SELECT decision_id
                    FROM project_decisions
                    WHERE project_id = %s
                      AND decision_key = %s
                      AND status IN ('approved', 'pinned')
                    ORDER BY updated_at DESC
                    LIMIT 1
                    FOR UPDATE
                    """,
                    (pid, key),
                )
                prev_row = cur.fetchone()
                if prev_row and not prior_id:
                    prior_id = str(prev_row[0])
                cur.execute(
                    """
                    UPDATE project_decisions
                    SET status = 'superseded',
                        updated_at = NOW()
                    WHERE project_id = %s
                      AND decision_key = %s
                      AND status IN ('approved', 'pinned')
                      AND decision_id <> %s
                    """,
                    (pid, key, did),
                )

            cur.execute(
                """
                INSERT INTO project_decisions (
                    decision_id, project_id, decision_key, title, value, rationale,
                    source, owner, effective_revision, status, supersedes_decision_id,
                    metadata_json, created_at, updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, NOW(), NOW())
                ON CONFLICT (decision_id) DO UPDATE SET
                    title = EXCLUDED.title,
                    value = EXCLUDED.value,
                    rationale = COALESCE(EXCLUDED.rationale, project_decisions.rationale),
                    effective_revision = COALESCE(
                        EXCLUDED.effective_revision, project_decisions.effective_revision
                    ),
                    -- Importing a repository again must not undo the operator's decision.
                    status = CASE
                        WHEN EXCLUDED.source = 'import' AND EXCLUDED.status = 'suggested'
                        THEN project_decisions.status
                        ELSE EXCLUDED.status
                    END,
                    supersedes_decision_id = COALESCE(
                        EXCLUDED.supersedes_decision_id,
                        project_decisions.supersedes_decision_id
                    ),
                    metadata_json = project_decisions.metadata_json || EXCLUDED.metadata_json,
                    updated_at = NOW()
                WHERE project_decisions.project_id = EXCLUDED.project_id
                RETURNING
                    decision_id, project_id, decision_key, title, value, rationale,
                    source, owner, effective_revision, status, supersedes_decision_id,
                    metadata_json, created_at, updated_at
                """,
                (
                    did,
                    pid,
                    key,
                    str(title or key).strip()[:300],
                    str(value or "").strip()[:2000],
                    rationale,
                    safe_source,
                    str(owner or "operator").strip()[:160],
                    effective_revision,
                    safe_status,
                    prior_id,
                    safe_pg_json_dumps(meta),
                ),
            )
            row = cur.fetchone()
    if row is None:
        raise ValueError(f"decision {did!r} already belongs to a different project")
    return _row_to_decision(row)


def list_project_decisions(
    settings: Settings,
    project_id: str,
    *,
    include_suggested: bool = False,
    include_forgotten: bool = False,
    include_superseded: bool = False,
    status: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """List decisions scoped strictly to *project_id*."""
    pid = normalize_project_id(project_id)
    limit = max(1, min(int(limit), 500))
    if status and status in ALLOWED_DECISION_STATUSES:
        allowed_statuses = [status]
    else:
        allowed_statuses = ["approved", "pinned"]
        if include_suggested:
            allowed_statuses.append("suggested")
        if include_superseded:
            allowed_statuses.append("superseded")
        if include_forgotten:
            allowed_statuses.append("forgotten")

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT decision_id, project_id, decision_key, title, value, rationale,
                       source, owner, effective_revision, status, supersedes_decision_id,
                       metadata_json, created_at, updated_at
                FROM project_decisions
                WHERE project_id = %s
                  AND status = ANY(%s)
                ORDER BY (status = 'pinned') DESC, updated_at DESC, created_at DESC
                LIMIT %s
                """,
                (pid, allowed_statuses, limit),
            )
            rows = cur.fetchall()
    return [_row_to_decision(row) for row in rows]


def update_project_decision_status(
    settings: Settings,
    project_id: str,
    decision_id: str,
    *,
    status: str,
    value: str | None = None,
    title: str | None = None,
    rationale: str | None = None,
    effective_revision: str | None = None,
    owner: str | None = None,
) -> dict[str, Any] | None:
    """Pin, approve, forget, or supersede-edit an existing project decision."""
    if status not in ALLOWED_DECISION_STATUSES:
        raise ValueError(f"Unsupported decision status: {status!r}")
    pid = normalize_project_id(project_id)

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT decision_id, project_id, decision_key, title, value, rationale,
                       source, owner, effective_revision, status, supersedes_decision_id,
                       metadata_json, created_at, updated_at
                FROM project_decisions
                WHERE project_id = %s AND decision_id = %s
                """,
                (pid, decision_id),
            )
            existing_row = cur.fetchone()
    if not existing_row:
        return None
    existing = _row_to_decision(existing_row)

    # Editing an approved/pinned value creates a new revision superseding the old one.
    if (
        value is not None
        and str(value).strip() != str(existing.get("value") or "").strip()
        and existing.get("status") in {"approved", "pinned"}
        and status in {"approved", "pinned"}
    ):
        return upsert_project_decision(
            settings,
            project_id=pid,
            decision_key=str(existing["decision_key"]),
            title=str(title if title is not None else existing["title"]),
            value=str(value),
            rationale=rationale if rationale is not None else existing.get("rationale"),
            source=str(existing.get("source") or "owner"),
            owner=str(owner or existing.get("owner") or "operator"),
            effective_revision=effective_revision or existing.get("effective_revision"),
            status=status,
            supersedes_decision_id=str(existing["decision_id"]),
            supersede_active=True,
            metadata=existing.get("metadata") if isinstance(existing.get("metadata"), dict) else {},
        )

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE project_decisions
                SET status = %s,
                    title = COALESCE(%s, title),
                    value = COALESCE(%s, value),
                    rationale = COALESCE(%s, rationale),
                    effective_revision = COALESCE(%s, effective_revision),
                    owner = COALESCE(%s, owner),
                    updated_at = NOW()
                WHERE project_id = %s AND decision_id = %s
                RETURNING
                    decision_id, project_id, decision_key, title, value, rationale,
                    source, owner, effective_revision, status, supersedes_decision_id,
                    metadata_json, created_at, updated_at
                """,
                (
                    status,
                    title,
                    value,
                    rationale,
                    effective_revision,
                    owner,
                    pid,
                    decision_id,
                ),
            )
            row = cur.fetchone()
    return _row_to_decision(row) if row else None


def export_project_decisions(settings: Settings, project_id: str) -> dict[str, Any]:
    """Return a sanitized, self-contained decision export payload for *project_id*."""
    pid = normalize_project_id(project_id)
    active = list_project_decisions(settings, pid, limit=500)
    suggested = list_project_decisions(settings, pid, status="suggested", limit=200)
    history = list_project_decisions(settings, pid, status="superseded", limit=500)
    return {
        "schema_version": "project_decisions_export.v1",
        "project_id": pid,
        "exported_at": datetime.now(UTC).isoformat(),
        "active_decisions": active,
        "suggested_decisions": suggested,
        "superseded_history": history,
    }


def record_accepted_version(
    settings: Settings,
    *,
    project_id: str,
    mission_id: str,
    workspace_id: str | None = None,
    git_commit: str | None = None,
    bundle_digest: str | None = None,
    sow_digest: str | None = None,
    promote_current: bool = False,
    code_plan: dict[str, Any] | None = None,
    data_plan: dict[str, Any] | None = None,
    external_effects: dict[str, Any] | list[Any] | None = None,
    accepted_by: str = "operator",
    version_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Record an accepted project version; move ``is_current`` only when ``promote_current=True``."""
    pid = normalize_project_id(project_id)
    vid = str(version_id or f"ver-{uuid.uuid4()}").strip()[:160]
    code_json = code_plan if isinstance(code_plan, dict) else {}
    data_json = data_plan if isinstance(data_plan, dict) else {}
    if isinstance(external_effects, dict):
        ext_json = external_effects
    elif isinstance(external_effects, list):
        ext_json = {"effects": list(external_effects), "reversible": False}
    else:
        ext_json = {}
    meta = metadata if isinstance(metadata, dict) else {}

    with get_connection() as conn:
        with conn.transaction(), conn.cursor() as cur:
            _ensure_project_row(cur, pid)
            if promote_current:
                cur.execute(
                    """
                    SELECT version_id
                    FROM project_accepted_versions
                    WHERE project_id = %s AND is_current = TRUE
                    FOR UPDATE
                    """,
                    (pid,),
                )
                cur.execute(
                    """
                    UPDATE project_accepted_versions
                    SET is_current = FALSE
                    WHERE project_id = %s AND is_current = TRUE
                    """,
                    (pid,),
                )
            cur.execute(
                """
                INSERT INTO project_accepted_versions (
                    version_id, project_id, mission_id, workspace_id, git_commit,
                    bundle_digest, sow_digest, is_current, code_plan_json,
                    data_plan_json, external_effects_json, metadata_json,
                    accepted_by, accepted_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s, NOW())
                RETURNING
                    version_id, project_id, mission_id, workspace_id, git_commit,
                    bundle_digest, sow_digest, is_current, code_plan_json,
                    data_plan_json, external_effects_json, metadata_json,
                    accepted_by, accepted_at
                """,
                (
                    vid,
                    pid,
                    str(mission_id),
                    workspace_id,
                    git_commit,
                    bundle_digest,
                    sow_digest,
                    bool(promote_current),
                    safe_pg_json_dumps(code_json),
                    safe_pg_json_dumps(data_json),
                    safe_pg_json_dumps(ext_json),
                    safe_pg_json_dumps(meta),
                    str(accepted_by or "operator").strip()[:160],
                ),
            )
            row = cur.fetchone()
    return _row_to_accepted_version(row)


def list_accepted_versions(
    settings: Settings,
    project_id: str,
    *,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """List accepted versions for *project_id* ordered newest-first."""
    pid = normalize_project_id(project_id)
    limit = max(1, min(int(limit), 200))
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT version_id, project_id, mission_id, workspace_id, git_commit,
                       bundle_digest, sow_digest, is_current, code_plan_json,
                       data_plan_json, external_effects_json, metadata_json,
                       accepted_by, accepted_at
                FROM project_accepted_versions
                WHERE project_id = %s
                ORDER BY is_current DESC, accepted_at DESC
                LIMIT %s
                """,
                (pid, limit),
            )
            rows = cur.fetchall()
    return [_row_to_accepted_version(row) for row in rows]


def get_accepted_version(
    settings: Settings,
    project_id: str,
    version_id: str,
) -> dict[str, Any] | None:
    """Return one accepted version row scoped to *project_id*."""
    pid = normalize_project_id(project_id)
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT version_id, project_id, mission_id, workspace_id, git_commit,
                       bundle_digest, sow_digest, is_current, code_plan_json,
                       data_plan_json, external_effects_json, metadata_json,
                       accepted_by, accepted_at
                FROM project_accepted_versions
                WHERE project_id = %s AND version_id = %s
                """,
                (pid, version_id),
            )
            row = cur.fetchone()
    return _row_to_accepted_version(row) if row else None


def _row_to_decision(row: Any) -> dict[str, Any]:
    return {
        "decision_id": row[0],
        "project_id": row[1],
        "decision_key": row[2],
        "title": row[3],
        "value": row[4],
        "rationale": row[5],
        "source": row[6],
        "owner": row[7],
        "effective_revision": row[8],
        "status": row[9],
        "supersedes_decision_id": row[10],
        "metadata": _json_to_dict(row[11]),
        "created_at": _to_iso(row[12]),
        "updated_at": _to_iso(row[13]),
    }


def _row_to_accepted_version(row: Any) -> dict[str, Any]:
    return {
        "version_id": row[0],
        "project_id": row[1],
        "mission_id": row[2],
        "workspace_id": row[3],
        "git_commit": row[4],
        "bundle_digest": row[5],
        "sow_digest": row[6],
        "is_current": bool(row[7]),
        "code_plan": _json_to_dict(row[8]),
        "data_plan": _json_to_dict(row[9]),
        "external_effects": _json_to_dict(row[10]),
        "metadata": _json_to_dict(row[11]),
        "accepted_by": row[12],
        "accepted_at": _to_iso(row[13]),
    }


def _row_to_project(row: Any) -> dict[str, Any]:
    return {
        "project_id": row[0],
        "project_name": row[1],
        "source": row[2],
        "status": row[3],
        "plan_authority": _json_to_dict(row[4]),
        "metadata": _json_to_dict(row[5]),
        "created_at": _to_iso(row[6]),
        "updated_at": _to_iso(row[7]),
    }


def _row_to_handoff(row: Any) -> dict[str, Any]:
    return {
        "project_id": row[0],
        "current_phase": row[1],
        "next_action": row[2],
        "blockers": _json_to_list(row[3]),
        "last_mission_id": row[4],
        "plan_revision": int(row[5] or 0),
        "plan_summary": row[6],
        "authority": _json_to_dict(row[7]),
        "evidence_refs": _json_to_list(row[8]),
        "updated_at": _to_iso(row[9]),
    }


def _row_to_work_item(row: Any) -> dict[str, Any]:
    return {
        "work_item_id": row[0],
        "project_id": row[1],
        "title": row[2],
        "status": row[3],
        "source": row[4],
        "mission_id": row[5],
        "sort_order": int(row[6] or 0),
        "evidence_ref": row[7],
        "metadata": _json_to_dict(row[8]),
        "created_at": _to_iso(row[9]),
        "updated_at": _to_iso(row[10]),
    }
