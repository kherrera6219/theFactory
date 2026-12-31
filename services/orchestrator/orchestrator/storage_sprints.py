"""storage_sprints.py — Persistence for local Git repo bindings, Sprint Boards, and Merge Queue."""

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

ALLOWED_BINDING_MODES = frozenset({"local_git_bound", "remote_mirror"})
ALLOWED_SPRINT_STATUSES = frozenset(
    {"draft", "sow_quoted", "active", "completed", "paused", "cancelled"}
)
ALLOWED_SPRINT_COLUMNS = frozenset(
    {"backlog", "sow_quoted", "in_engineering", "cto_review", "merge_queue", "shipped"}
)
ALLOWED_MERGE_QUEUE_STATUSES = frozenset(
    {
        "queued",
        "rebasing",
        "verifying",
        "merged",
        "conflict_escalated",
        "gate_failed",
        "cancelled",
    }
)


def _opt_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        return round(float(val), 6)
    except (TypeError, ValueError):
        return None


def _row_to_repo_binding(row: Any) -> dict[str, Any]:
    return {
        "binding_id": row[0], "project_id": row[1], "tenant_id": row[2],
        "binding_mode": row[3], "mirror_rel_path": row[4], "display_path": row[5],
        "default_branch": row[6], "last_synced_commit": row[7], "last_indexed_commit": row[8],
        "dirty_tree_detected": bool(row[9]), "push_branch_prefix": row[10],
        "metadata": _json_to_dict(row[11]), "created_at": _to_iso(row[12]), "updated_at": _to_iso(row[13]),
    }


def _row_to_sprint(row: Any) -> dict[str, Any]:
    return {
        "sprint_id": row[0], "project_id": row[1], "tenant_id": row[2],
        "title": row[3], "epic_prompt": row[4], "status": row[5],
        "base_branch": row[6], "integration_branch": row[7], "base_commit": row[8], "head_commit": row[9],
        "budget_cap_usd": _opt_float(row[10]), "quoted_likely_usd": _opt_float(row[11]),
        "quoted_reserved_usd": _opt_float(row[12]), "auto_enqueue_merge": bool(row[13]),
        "plan": _json_to_dict(row[14]), "metadata": _json_to_dict(row[15]),
        "created_at": _to_iso(row[16]), "updated_at": _to_iso(row[17]),
    }


def _row_to_sprint_item(row: Any) -> dict[str, Any]:
    return {
        "sprint_item_id": row[0], "sprint_id": row[1], "project_id": row[2], "work_item_id": row[3],
        "title": row[4], "objective": row[5], "requested_target_language": row[6], "mission_type": row[7],
        "column_state": row[8], "wave_index": int(row[9] or 1), "sort_order": int(row[10] or 0),
        "depends_on": _json_to_list(row[11]), "predicted_files": _json_to_list(row[12]),
        "acceptance_criteria": _json_to_list(row[13]), "sow_id": row[14], "sow_digest": row[15],
        "quoted_likely_usd": _opt_float(row[16]), "mission_id": row[17],
        "approval_receipt": _json_to_dict(row[18]), "blocker_reason": row[19],
        "metadata": _json_to_dict(row[20]), "created_at": _to_iso(row[21]), "updated_at": _to_iso(row[22]),
    }


def _row_to_merge_queue_item(row: Any) -> dict[str, Any]:
    return {
        "queue_id": row[0], "project_id": row[1], "tenant_id": row[2],
        "sprint_id": row[3], "sprint_item_id": row[4], "mission_id": row[5],
        "source_branch": row[6], "source_commit": row[7], "target_branch": row[8],
        "base_commit_before": row[9], "rebased_commit": row[10], "status": row[11],
        "position": int(row[12] or 1), "conflict_files": _json_to_list(row[13]),
        "gate_report": _json_to_dict(row[14]), "enqueued_by": row[15],
        "enqueued_at": _to_iso(row[16]),
        "completed_at": _to_iso(row[17]) if row[17] is not None else None,
    }


_REPO_BINDING_COLS = """
    binding_id, project_id, tenant_id, binding_mode, mirror_rel_path,
    display_path, default_branch, last_synced_commit, last_indexed_commit,
    dirty_tree_detected, push_branch_prefix, metadata_json, created_at, updated_at
"""

_SPRINT_COLS = """
    sprint_id, project_id, tenant_id, title, epic_prompt, status,
    base_branch, integration_branch, base_commit, head_commit,
    budget_cap_usd, quoted_likely_usd, quoted_reserved_usd,
    auto_enqueue_merge, plan_json, metadata_json, created_at, updated_at
"""

_SPRINT_ITEM_COLS = """
    sprint_item_id, sprint_id, project_id, work_item_id, title, objective,
    requested_target_language, mission_type, column_state, wave_index, sort_order,
    depends_on_json, predicted_files_json, acceptance_criteria_json,
    sow_id, sow_digest, quoted_likely_usd, mission_id, approval_receipt_json,
    blocker_reason, metadata_json, created_at, updated_at
"""

_MERGE_QUEUE_COLS = """
    queue_id, project_id, tenant_id, sprint_id, sprint_item_id, mission_id,
    source_branch, source_commit, target_branch, base_commit_before, rebased_commit,
    status, position, conflict_files_json, gate_report_json, enqueued_by,
    enqueued_at, completed_at
"""


def upsert_project_repo_binding(
    settings: Settings,
    *,
    project_id: str,
    mirror_rel_path: str,
    binding_id: str | None = None,
    tenant_id: str | None = None,
    binding_mode: str = "local_git_bound",
    display_path: str = "",
    default_branch: str = "main",
    last_synced_commit: str | None = None,
    last_indexed_commit: str | None = None,
    dirty_tree_detected: bool = False,
    push_branch_prefix: str = "factory/",
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Insert or update an opt-in local Git mirror binding for *project_id*."""
    _ = settings
    pid = normalize_project_id(project_id)
    bid = str(binding_id or f"bind-{uuid.uuid4().hex[:12]}").strip()[:120]
    safe_mode = binding_mode if binding_mode in ALLOWED_BINDING_MODES else "local_git_bound"
    safe_branch = str(default_branch or "main").strip()[:120] or "main"
    safe_prefix = str(push_branch_prefix or "factory/").strip()[:64] or "factory/"
    meta = metadata if isinstance(metadata, dict) else {}

    with get_connection() as conn:
        with conn.transaction(), conn.cursor() as cur:
            _ensure_project_row(cur, pid)
            cur.execute(
                f"""
                INSERT INTO project_repo_bindings (
                    binding_id, project_id, tenant_id, binding_mode, mirror_rel_path,
                    display_path, default_branch, last_synced_commit, last_indexed_commit,
                    dirty_tree_detected, push_branch_prefix, metadata_json, created_at, updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, NOW(), NOW())
                ON CONFLICT (project_id) DO UPDATE SET
                    tenant_id = COALESCE(EXCLUDED.tenant_id, project_repo_bindings.tenant_id),
                    binding_mode = EXCLUDED.binding_mode,
                    mirror_rel_path = EXCLUDED.mirror_rel_path,
                    display_path = CASE
                        WHEN EXCLUDED.display_path = '' THEN project_repo_bindings.display_path
                        ELSE EXCLUDED.display_path
                    END,
                    default_branch = EXCLUDED.default_branch,
                    last_synced_commit = COALESCE(
                        EXCLUDED.last_synced_commit, project_repo_bindings.last_synced_commit
                    ),
                    last_indexed_commit = COALESCE(
                        EXCLUDED.last_indexed_commit, project_repo_bindings.last_indexed_commit
                    ),
                    dirty_tree_detected = EXCLUDED.dirty_tree_detected,
                    push_branch_prefix = EXCLUDED.push_branch_prefix,
                    metadata_json = project_repo_bindings.metadata_json || EXCLUDED.metadata_json,
                    updated_at = NOW()
                RETURNING {_REPO_BINDING_COLS}
                """,  # nosec B608
                (
                    bid,
                    pid,
                    tenant_id,
                    safe_mode,
                    str(mirror_rel_path).strip(),
                    str(display_path or "").strip()[:260],
                    safe_branch,
                    last_synced_commit,
                    last_indexed_commit,
                    bool(dirty_tree_detected),
                    safe_prefix,
                    safe_pg_json_dumps(meta),
                ),
            )
            row = cur.fetchone()
    return _row_to_repo_binding(row)


def fetch_project_repo_binding(
    settings: Settings,
    project_id: str,
) -> dict[str, Any] | None:
    """Fetch the active repository binding for *project_id*, or None if unbound."""
    _ = settings
    pid = normalize_project_id(project_id)
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT {_REPO_BINDING_COLS} FROM project_repo_bindings WHERE project_id = %s",  # nosec B608
                (pid,),
            )
            row = cur.fetchone()
    return _row_to_repo_binding(row) if row else None


def fetch_repo_binding_by_id(
    settings: Settings,
    binding_id: str,
) -> dict[str, Any] | None:
    """Fetch a repository binding by its primary *binding_id*."""
    _ = settings
    bid = str(binding_id or "").strip()
    if not bid:
        return None
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT {_REPO_BINDING_COLS} FROM project_repo_bindings WHERE binding_id = %s",  # nosec B608
                (bid,),
            )
            row = cur.fetchone()
    return _row_to_repo_binding(row) if row else None


def create_project_sprint(
    settings: Settings,
    *,
    project_id: str,
    title: str,
    epic_prompt: str = "",
    sprint_id: str | None = None,
    tenant_id: str | None = None,
    status: str = "draft",
    base_branch: str = "main",
    integration_branch: str | None = None,
    base_commit: str | None = None,
    head_commit: str | None = None,
    budget_cap_usd: float | None = None,
    quoted_likely_usd: float | None = None,
    quoted_reserved_usd: float | None = None,
    auto_enqueue_merge: bool = False,
    plan: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create or upsert a project Sprint record."""
    _ = settings
    pid = normalize_project_id(project_id)
    sid = str(sprint_id or f"spr-{uuid.uuid4().hex[:12]}").strip()[:120]
    safe_status = status if status in ALLOWED_SPRINT_STATUSES else "draft"
    safe_base = str(base_branch or "main").strip()[:120] or "main"
    safe_int = str(integration_branch or f"factory/sprint-{sid}").strip()[:140]
    plan_dict = plan if isinstance(plan, dict) else {}
    meta_dict = metadata if isinstance(metadata, dict) else {}

    with get_connection() as conn:
        with conn.transaction(), conn.cursor() as cur:
            _ensure_project_row(cur, pid)
            cur.execute(
                f"""
                INSERT INTO project_sprints (
                    sprint_id, project_id, tenant_id, title, epic_prompt, status,
                    base_branch, integration_branch, base_commit, head_commit,
                    budget_cap_usd, quoted_likely_usd, quoted_reserved_usd,
                    auto_enqueue_merge, plan_json, metadata_json, created_at, updated_at
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s::jsonb, %s::jsonb, NOW(), NOW()
                )
                ON CONFLICT (sprint_id) DO UPDATE SET
                    title = EXCLUDED.title,
                    epic_prompt = EXCLUDED.epic_prompt,
                    status = EXCLUDED.status,
                    head_commit = COALESCE(EXCLUDED.head_commit, project_sprints.head_commit),
                    budget_cap_usd = COALESCE(EXCLUDED.budget_cap_usd, project_sprints.budget_cap_usd),
                    quoted_likely_usd = COALESCE(
                        EXCLUDED.quoted_likely_usd, project_sprints.quoted_likely_usd
                    ),
                    quoted_reserved_usd = COALESCE(
                        EXCLUDED.quoted_reserved_usd, project_sprints.quoted_reserved_usd
                    ),
                    auto_enqueue_merge = EXCLUDED.auto_enqueue_merge,
                    plan_json = CASE
                        WHEN EXCLUDED.plan_json = '{{}}'::jsonb THEN project_sprints.plan_json
                        ELSE EXCLUDED.plan_json
                    END,
                    metadata_json = project_sprints.metadata_json || EXCLUDED.metadata_json,
                    updated_at = NOW()
                WHERE project_sprints.project_id = EXCLUDED.project_id
                RETURNING {_SPRINT_COLS}
                """,  # nosec B608
                (
                    sid,
                    pid,
                    tenant_id,
                    str(title or sid).strip()[:300],
                    str(epic_prompt or "").strip()[:10000],
                    safe_status,
                    safe_base,
                    safe_int,
                    base_commit,
                    head_commit or base_commit,
                    _opt_float(budget_cap_usd),
                    _opt_float(quoted_likely_usd),
                    _opt_float(quoted_reserved_usd),
                    bool(auto_enqueue_merge),
                    safe_pg_json_dumps(plan_dict),
                    safe_pg_json_dumps(meta_dict),
                ),
            )
            row = cur.fetchone()
    if row is None:
        raise ValueError(f"sprint {sid!r} already belongs to a different project")
    return _row_to_sprint(row)


def fetch_project_sprint(
    settings: Settings,
    project_id: str,
    sprint_id: str,
) -> dict[str, Any] | None:
    """Fetch a single Sprint scoped to *project_id*, or None if not found."""
    _ = settings
    pid = normalize_project_id(project_id)
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT {_SPRINT_COLS} FROM project_sprints WHERE project_id = %s AND sprint_id = %s",  # nosec B608
                (pid, str(sprint_id).strip()),
            )
            row = cur.fetchone()
    return _row_to_sprint(row) if row else None


def list_project_sprints(
    settings: Settings,
    project_id: str,
    *,
    status: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """List Sprints for *project_id* ordered newest-first."""
    _ = settings
    pid = normalize_project_id(project_id)
    safe_limit = max(1, min(int(limit), 200))
    with get_connection() as conn:
        with conn.cursor() as cur:
            if status and status in ALLOWED_SPRINT_STATUSES:
                cur.execute(
                    f"""
                    SELECT {_SPRINT_COLS}
                    FROM project_sprints
                    WHERE project_id = %s AND status = %s
                    ORDER BY updated_at DESC, created_at DESC
                    LIMIT %s
                    """,  # nosec B608
                    (pid, status, safe_limit),
                )
            else:
                cur.execute(
                    f"""
                    SELECT {_SPRINT_COLS}
                    FROM project_sprints
                    WHERE project_id = %s
                    ORDER BY updated_at DESC, created_at DESC
                    LIMIT %s
                    """,  # nosec B608
                    (pid, safe_limit),
                )
            rows = cur.fetchall()
    return [_row_to_sprint(row) for row in rows]


def update_project_sprint(
    settings: Settings,
    project_id: str,
    sprint_id: str,
    *,
    status: str | None = None,
    head_commit: str | None = None,
    quoted_likely_usd: float | None = None,
    quoted_reserved_usd: float | None = None,
    plan: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Update status, head commit, quotes, or metadata on an existing Sprint."""
    _ = settings
    if status is not None and status not in ALLOWED_SPRINT_STATUSES:
        raise ValueError(f"Unsupported sprint status: {status!r}")
    pid = normalize_project_id(project_id)
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                UPDATE project_sprints
                SET status = COALESCE(%s, status),
                    head_commit = COALESCE(%s, head_commit),
                    quoted_likely_usd = COALESCE(%s, quoted_likely_usd),
                    quoted_reserved_usd = COALESCE(%s, quoted_reserved_usd),
                    plan_json = COALESCE(%s::jsonb, plan_json),
                    metadata_json = CASE
                        WHEN %s::jsonb IS NULL THEN metadata_json
                        ELSE metadata_json || %s::jsonb
                    END,
                    updated_at = NOW()
                WHERE project_id = %s AND sprint_id = %s
                RETURNING {_SPRINT_COLS}
                """,  # nosec B608
                (
                    status,
                    head_commit,
                    _opt_float(quoted_likely_usd),
                    _opt_float(quoted_reserved_usd),
                    safe_pg_json_dumps(plan) if isinstance(plan, dict) else None,
                    safe_pg_json_dumps(metadata) if isinstance(metadata, dict) else None,
                    safe_pg_json_dumps(metadata) if isinstance(metadata, dict) else None,
                    pid,
                    str(sprint_id).strip(),
                ),
            )
            row = cur.fetchone()
    return _row_to_sprint(row) if row else None


def upsert_sprint_item(
    settings: Settings,
    *,
    sprint_id: str,
    project_id: str,
    title: str,
    objective: str,
    sprint_item_id: str | None = None,
    work_item_id: str | None = None,
    requested_target_language: str = "python",
    mission_type: str = "BUILD_NEW",
    column_state: str = "backlog",
    wave_index: int = 1,
    sort_order: int = 0,
    depends_on: list[str] | None = None,
    predicted_files: list[str] | None = None,
    acceptance_criteria: list[str] | None = None,
    sow_id: str | None = None,
    sow_digest: str | None = None,
    quoted_likely_usd: float | None = None,
    mission_id: str | None = None,
    approval_receipt: dict[str, Any] | None = None,
    blocker_reason: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create or update a single single-specialist Sprint Board ticket."""
    _ = settings
    pid = normalize_project_id(project_id)
    iid = str(sprint_item_id or f"spi-{uuid.uuid4().hex[:12]}").strip()[:120]
    safe_col = column_state if column_state in ALLOWED_SPRINT_COLUMNS else "backlog"
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                INSERT INTO project_sprint_items (
                    sprint_item_id, sprint_id, project_id, work_item_id, title, objective,
                    requested_target_language, mission_type, column_state, wave_index, sort_order,
                    depends_on_json, predicted_files_json, acceptance_criteria_json,
                    sow_id, sow_digest, quoted_likely_usd, mission_id, approval_receipt_json,
                    blocker_reason, metadata_json, created_at, updated_at
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s::jsonb, %s::jsonb, %s::jsonb, %s, %s, %s, %s, %s::jsonb,
                    %s, %s::jsonb, NOW(), NOW()
                )
                ON CONFLICT (sprint_item_id) DO UPDATE SET
                    title = EXCLUDED.title,
                    objective = EXCLUDED.objective,
                    requested_target_language = EXCLUDED.requested_target_language,
                    mission_type = EXCLUDED.mission_type,
                    column_state = EXCLUDED.column_state,
                    wave_index = EXCLUDED.wave_index,
                    sort_order = EXCLUDED.sort_order,
                    depends_on_json = EXCLUDED.depends_on_json,
                    predicted_files_json = EXCLUDED.predicted_files_json,
                    acceptance_criteria_json = EXCLUDED.acceptance_criteria_json,
                    sow_id = COALESCE(EXCLUDED.sow_id, project_sprint_items.sow_id),
                    sow_digest = COALESCE(EXCLUDED.sow_digest, project_sprint_items.sow_digest),
                    quoted_likely_usd = COALESCE(
                        EXCLUDED.quoted_likely_usd, project_sprint_items.quoted_likely_usd
                    ),
                    mission_id = COALESCE(EXCLUDED.mission_id, project_sprint_items.mission_id),
                    approval_receipt_json = CASE
                        WHEN EXCLUDED.approval_receipt_json = '{{}}'::jsonb
                        THEN project_sprint_items.approval_receipt_json
                        ELSE EXCLUDED.approval_receipt_json
                    END,
                    blocker_reason = EXCLUDED.blocker_reason,
                    metadata_json = project_sprint_items.metadata_json || EXCLUDED.metadata_json,
                    updated_at = NOW()
                WHERE project_sprint_items.project_id = EXCLUDED.project_id
                RETURNING {_SPRINT_ITEM_COLS}
                """,  # nosec B608
                (
                    iid,
                    str(sprint_id).strip(),
                    pid,
                    work_item_id,
                    str(title or iid).strip()[:300],
                    str(objective or title or iid).strip()[:6000],
                    str(requested_target_language or "python").strip().lower()[:64],
                    str(mission_type or "BUILD_NEW").strip().upper()[:64],
                    safe_col,
                    max(1, int(wave_index)),
                    int(sort_order),
                    safe_pg_json_dumps(list(depends_on or [])),
                    safe_pg_json_dumps(list(predicted_files or [])),
                    safe_pg_json_dumps(list(acceptance_criteria or [])),
                    sow_id,
                    sow_digest,
                    _opt_float(quoted_likely_usd),
                    mission_id,
                    safe_pg_json_dumps(approval_receipt if isinstance(approval_receipt, dict) else {}),
                    blocker_reason,
                    safe_pg_json_dumps(metadata if isinstance(metadata, dict) else {}),
                ),
            )
            row = cur.fetchone()
    if row is None:
        raise ValueError(f"sprint item {iid!r} already belongs to a different project")
    return _row_to_sprint_item(row)


def fetch_sprint_item(
    settings: Settings,
    sprint_id: str,
    sprint_item_id: str,
) -> dict[str, Any] | None:
    """Fetch a single Sprint Board ticket by *sprint_id* and *sprint_item_id*."""
    _ = settings
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT {_SPRINT_ITEM_COLS}
                FROM project_sprint_items
                WHERE sprint_id = %s AND sprint_item_id = %s
                """,  # nosec B608
                (str(sprint_id).strip(), str(sprint_item_id).strip()),
            )
            row = cur.fetchone()
    return _row_to_sprint_item(row) if row else None


def list_sprint_items(
    settings: Settings,
    sprint_id: str,
) -> list[dict[str, Any]]:
    """List all tickets for *sprint_id* ordered by wave_index and sort_order."""
    _ = settings
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT {_SPRINT_ITEM_COLS}
                FROM project_sprint_items
                WHERE sprint_id = %s
                ORDER BY wave_index ASC, sort_order ASC, created_at ASC
                """,  # nosec B608
                (str(sprint_id).strip(),),
            )
            rows = cur.fetchall()
    return [_row_to_sprint_item(row) for row in rows]


def transition_sprint_item_column(
    settings: Settings,
    sprint_id: str,
    sprint_item_id: str,
    *,
    column_state: str,
    mission_id: str | None = None,
    sow_id: str | None = None,
    sow_digest: str | None = None,
    approval_receipt: dict[str, Any] | None = None,
    blocker_reason: str | None = None,
    clear_blocker: bool = False,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Move a Sprint Board ticket to a new Kanban column and update linked artifacts."""
    _ = settings
    if column_state not in ALLOWED_SPRINT_COLUMNS:
        raise ValueError(f"Unsupported sprint column_state: {column_state!r}")
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                UPDATE project_sprint_items
                SET column_state = %s,
                    mission_id = COALESCE(%s, mission_id),
                    sow_id = COALESCE(%s, sow_id),
                    sow_digest = COALESCE(%s, sow_digest),
                    approval_receipt_json = CASE
                        WHEN %s::jsonb IS NULL THEN approval_receipt_json
                        ELSE %s::jsonb
                    END,
                    blocker_reason = CASE
                        WHEN %s THEN NULL
                        ELSE COALESCE(%s, blocker_reason)
                    END,
                    metadata_json = CASE
                        WHEN %s::jsonb IS NULL THEN metadata_json
                        ELSE metadata_json || %s::jsonb
                    END,
                    updated_at = NOW()
                WHERE sprint_id = %s AND sprint_item_id = %s
                RETURNING {_SPRINT_ITEM_COLS}
                """,  # nosec B608
                (
                    column_state,
                    mission_id,
                    sow_id,
                    sow_digest,
                    safe_pg_json_dumps(approval_receipt) if isinstance(approval_receipt, dict) else None,
                    safe_pg_json_dumps(approval_receipt) if isinstance(approval_receipt, dict) else None,
                    bool(clear_blocker),
                    blocker_reason,
                    safe_pg_json_dumps(metadata) if isinstance(metadata, dict) else None,
                    safe_pg_json_dumps(metadata) if isinstance(metadata, dict) else None,
                    str(sprint_id).strip(),
                    str(sprint_item_id).strip(),
                ),
            )
            row = cur.fetchone()
    return _row_to_sprint_item(row) if row else None


def reset_sprint_item_for_retry(
    settings: Settings,
    sprint_id: str,
    sprint_item_id: str,
    *,
    expected_mission_id: str,
    metadata: dict[str, Any],
) -> dict[str, Any] | None:
    """Unlink a ticket's failed mission so the ticket can be launched again.

    Returns ``None`` when the ticket no longer points at *expected_mission_id*.
    """
    _ = settings
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                UPDATE project_sprint_items
                SET column_state = 'sow_quoted',
                    mission_id = NULL,
                    blocker_reason = NULL,
                    metadata_json = metadata_json || %s::jsonb,
                    updated_at = NOW()
                WHERE sprint_id = %s AND sprint_item_id = %s AND mission_id = %s
                RETURNING {_SPRINT_ITEM_COLS}
                """,  # nosec B608
                (
                    safe_pg_json_dumps(metadata),
                    str(sprint_id).strip(),
                    str(sprint_item_id).strip(),
                    str(expected_mission_id).strip(),
                ),
            )
            row = cur.fetchone()
    return _row_to_sprint_item(row) if row else None


def enqueue_merge_queue_item(
    settings: Settings,
    *,
    project_id: str,
    mission_id: str,
    source_branch: str,
    source_commit: str,
    target_branch: str,
    sprint_id: str | None = None,
    sprint_item_id: str | None = None,
    tenant_id: str | None = None,
    enqueued_by: str = "operator",
    queue_id: str | None = None,
) -> dict[str, Any]:
    """Append a verified mission branch to the project's serialized Merge Queue."""
    _ = settings
    pid = normalize_project_id(project_id)
    qid = str(queue_id or f"mq-{uuid.uuid4().hex[:12]}").strip()[:120]
    with get_connection() as conn:
        with conn.transaction(), conn.cursor() as cur:
            _ensure_project_row(cur, pid)
            cur.execute("SELECT 1 FROM projects WHERE project_id = %s FOR UPDATE", (pid,))
            cur.execute(
                """
                SELECT COALESCE(MAX(position), 0) + 1
                FROM project_merge_queue
                WHERE project_id = %s AND status IN ('queued', 'rebasing', 'verifying')
                """,
                (pid,),
            )
            pos_row = cur.fetchone()
            next_pos = int(pos_row[0]) if pos_row and pos_row[0] is not None else 1
            cur.execute(
                f"""
                INSERT INTO project_merge_queue (
                    queue_id, project_id, tenant_id, sprint_id, sprint_item_id, mission_id,
                    source_branch, source_commit, target_branch, status, position,
                    enqueued_by, enqueued_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'queued', %s, %s, NOW())
                RETURNING {_MERGE_QUEUE_COLS}
                """,  # nosec B608
                (
                    qid,
                    pid,
                    tenant_id,
                    sprint_id,
                    sprint_item_id,
                    str(mission_id).strip(),
                    str(source_branch).strip(),
                    str(source_commit).strip(),
                    str(target_branch).strip(),
                    next_pos,
                    str(enqueued_by or "operator").strip()[:160],
                ),
            )
            row = cur.fetchone()
    return _row_to_merge_queue_item(row)


def fetch_merge_queue_item(
    settings: Settings,
    project_id: str,
    queue_id: str,
) -> dict[str, Any] | None:
    """Fetch one Merge Queue entry scoped to *project_id*."""
    _ = settings
    pid = normalize_project_id(project_id)
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT {_MERGE_QUEUE_COLS} FROM project_merge_queue WHERE project_id = %s AND queue_id = %s",  # nosec B608
                (pid, str(queue_id).strip()),
            )
            row = cur.fetchone()
    return _row_to_merge_queue_item(row) if row else None


def list_merge_queue_items(
    settings: Settings,
    project_id: str,
    *,
    status: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """List Merge Queue entries for *project_id* in FIFO queue order."""
    _ = settings
    pid = normalize_project_id(project_id)
    safe_limit = max(1, min(int(limit), 300))
    with get_connection() as conn:
        with conn.cursor() as cur:
            if status and status in ALLOWED_MERGE_QUEUE_STATUSES:
                cur.execute(
                    f"""
                    SELECT {_MERGE_QUEUE_COLS}
                    FROM project_merge_queue
                    WHERE project_id = %s AND status = %s
                    ORDER BY position ASC, enqueued_at ASC
                    LIMIT %s
                    """,  # nosec B608
                    (pid, status, safe_limit),
                )
            else:
                cur.execute(
                    f"""
                    SELECT {_MERGE_QUEUE_COLS}
                    FROM project_merge_queue
                    WHERE project_id = %s
                    ORDER BY position ASC, enqueued_at ASC
                    LIMIT %s
                    """,  # nosec B608
                    (pid, safe_limit),
                )
            rows = cur.fetchall()
    return [_row_to_merge_queue_item(row) for row in rows]


def update_merge_queue_item(
    settings: Settings,
    project_id: str,
    queue_id: str,
    *,
    status: str,
    base_commit_before: str | None = None,
    rebased_commit: str | None = None,
    conflict_files: list[str] | None = None,
    gate_report: dict[str, Any] | None = None,
    mark_completed: bool = False,
) -> dict[str, Any] | None:
    """Update status, rebase commits, conflict files, or gate reports on a Merge Queue entry."""
    _ = settings
    if status not in ALLOWED_MERGE_QUEUE_STATUSES:
        raise ValueError(f"Unsupported merge queue status: {status!r}")
    pid = normalize_project_id(project_id)
    terminal = mark_completed or status in {
        "merged",
        "conflict_escalated",
        "gate_failed",
        "cancelled",
    }
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                UPDATE project_merge_queue
                SET status = %s,
                    base_commit_before = COALESCE(%s, base_commit_before),
                    rebased_commit = COALESCE(%s, rebased_commit),
                    conflict_files_json = COALESCE(%s::jsonb, conflict_files_json),
                    gate_report_json = COALESCE(%s::jsonb, gate_report_json),
                    completed_at = CASE WHEN %s THEN NOW() ELSE completed_at END
                WHERE project_id = %s AND queue_id = %s
                RETURNING {_MERGE_QUEUE_COLS}
                """,  # nosec B608
                (
                    status,
                    base_commit_before,
                    rebased_commit,
                    safe_pg_json_dumps(conflict_files) if isinstance(conflict_files, list) else None,
                    safe_pg_json_dumps(gate_report) if isinstance(gate_report, dict) else None,
                    terminal,
                    pid,
                    str(queue_id).strip(),
                ),
            )
            row = cur.fetchone()
    return _row_to_merge_queue_item(row) if row else None
