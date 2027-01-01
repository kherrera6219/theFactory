"""storage_nightshift.py — PostgreSQL persistence for Night Shift & Executive Decision Inbox.

Stores per-project opt-in Night Shift schedules/caps, immutable system parent missions
for V017-compliant LLM cost ledger reservations, run execution records, and read-only
Executive Decision Inbox proposals requiring explicit human CTO approval.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from .mission_attention import NIGHTSHIFT_SYSTEM_MISSION_PREFIX
from .nightshift_schedule import next_scheduled_run
from .project_identity import normalize_project_id
from .settings import Settings
from .storage_core import (
    _json_to_dict,
    _json_to_list,
    _to_iso,
    get_connection,
    get_read_connection,
    safe_pg_json_dumps,
)

LOGGER = logging.getLogger(__name__)
_STALE_RUN_AGE = timedelta(hours=6)
ALLOWED_ROUTING_MODES = frozenset({"local_ollama", "tier4_economy", "tiered_standard"})
ALLOWED_PROPOSAL_KINDS = frozenset({
    "cve_dep_hygiene", "dep_absorption_patch", "security_license_finding",
    "workflow_regression", "bug_fix_change_order",
})
ALLOWED_PROPOSAL_SEVERITIES = frozenset({"critical", "high", "medium", "low"})
ALLOWED_PROPOSAL_STATES = frozenset({"pending_cto", "approved_mission_launched", "snoozed", "dismissed"})
DEFAULT_ENABLED_JOBS: tuple[str, ...] = (
    "cve_dep_hygiene", "dep_absorption_trial", "security_license_scan", "workflow_replay", "issue_reproduction",
)
_POLICY_COLS = (
    "project_id, enabled, manual_path_verified, cron_expr, timezone, nightly_cap_usd, weekly_cap_usd, "
    "routing_mode, ollama_model, enabled_jobs_json, pause_when_active_missions, emergency_stopped, "
    "dismissed_fingerprints_json, last_run_at, next_run_at, created_at, updated_at"
)
_RUN_COLS = (
    "run_id, system_mission_id, project_id, base_version_id, base_git_commit, routing_mode, "
    "allocated_cap_usd, spent_usd, status, jobs_summary_json, started_at, completed_at"
)
_PROPOSAL_COLS = (
    "proposal_id, run_id, project_id, base_version_id, base_git_commit, finding_fingerprint, "
    "proposal_kind, severity, title, summary, agent_id, evidence_json, proposed_patch_text, "
    "estimated_fix_cost_usd, run_spent_usd, state, spawned_mission_id, decided_by, decided_at, "
    "approval_hmac, created_at, updated_at"
)


def _ensure_project_parent(cur: Any, project_id: str) -> None:
    cur.execute(
        "INSERT INTO projects (project_id, project_name, status, created_at, updated_at) "
        "VALUES (%s, %s, 'active', NOW(), NOW()) ON CONFLICT (project_id) DO NOTHING",
        (project_id, project_id),
    )


def _row_to_policy(row: Any) -> dict[str, Any]:
    return {
        "project_id": str(row[0]), "enabled": bool(row[1]), "manual_path_verified": bool(row[2]),
        "cron_expr": str(row[3] or "0 2 * * *"), "timezone": str(row[4] or "UTC"),
        "nightly_cap_usd": round(float(row[5] or 0.0), 4), "weekly_cap_usd": round(float(row[6] or 0.0), 4),
        "routing_mode": str(row[7] or "tier4_economy"), "ollama_model": str(row[8]) if row[8] else None,
        "enabled_jobs": [str(x) for x in _json_to_list(row[9]) if str(x).strip()],
        "pause_when_active_missions": bool(row[10]), "emergency_stopped": bool(row[11]),
        "dismissed_fingerprints": [str(x) for x in _json_to_list(row[12]) if str(x).strip()],
        "last_run_at": _to_iso(row[13]) if row[13] is not None else None,
        "next_run_at": _to_iso(row[14]) if row[14] is not None else None,
        "created_at": _to_iso(row[15]), "updated_at": _to_iso(row[16]),
    }


def _row_to_run(row: Any) -> dict[str, Any]:
    return {
        "run_id": str(row[0]), "system_mission_id": str(row[1]), "project_id": str(row[2]),
        "base_version_id": str(row[3]) if row[3] else None, "base_git_commit": str(row[4]) if row[4] else None,
        "routing_mode": str(row[5] or "tier4_economy"), "allocated_cap_usd": round(float(row[6] or 0.0), 4),
        "spent_usd": round(float(row[7] or 0.0), 6), "status": str(row[8] or "running"),
        "jobs_summary": _json_to_dict(row[9]), "started_at": _to_iso(row[10]),
        "completed_at": _to_iso(row[11]) if row[11] is not None else None,
    }


def _row_to_proposal(row: Any) -> dict[str, Any]:
    return {
        "proposal_id": str(row[0]), "run_id": str(row[1]), "project_id": str(row[2]),
        "base_version_id": str(row[3]) if row[3] else None, "base_git_commit": str(row[4]) if row[4] else None,
        "finding_fingerprint": str(row[5] or ""), "proposal_kind": str(row[6]),
        "severity": str(row[7] or "medium"), "title": str(row[8] or ""), "summary": str(row[9] or ""),
        "agent_id": str(row[10] or "AGENT-04-ACCOUNTANT"), "evidence": _json_to_dict(row[11]),
        "proposed_patch_text": str(row[12]) if row[12] is not None else None,
        "estimated_fix_cost_usd": round(float(row[13] or 0.0), 4), "run_spent_usd": round(float(row[14] or 0.0), 6),
        "state": str(row[15] or "pending_cto"), "spawned_mission_id": str(row[16]) if row[16] else None,
        "decided_by": str(row[17]) if row[17] else None,
        "decided_at": _to_iso(row[18]) if row[18] is not None else None,
        "approval_hmac": str(row[19]) if row[19] else None,
        "created_at": _to_iso(row[20]), "updated_at": _to_iso(row[21]),
    }


def default_nightshift_policy(project_id: str, settings: Settings | None = None) -> dict[str, Any]:
    """Build the default (disabled, $0 idle) Night Shift policy payload for *project_id*."""
    pid = normalize_project_id(project_id)
    mode = str(getattr(settings, "nightshift_default_routing_mode", "tier4_economy") or "tier4_economy").strip().lower()
    return {
        "project_id": pid, "enabled": False, "manual_path_verified": False,
        "cron_expr": "0 2 * * *", "timezone": "UTC", "nightly_cap_usd": 0.5, "weekly_cap_usd": 2.5,
        "routing_mode": mode if mode in ALLOWED_ROUTING_MODES else "tier4_economy", "ollama_model": None,
        "enabled_jobs": list(DEFAULT_ENABLED_JOBS), "pause_when_active_missions": True,
        "emergency_stopped": False, "dismissed_fingerprints": [],
        "last_run_at": None, "next_run_at": None, "created_at": None, "updated_at": None,
    }


def get_nightshift_policy(settings: Settings, project_id: str) -> dict[str, Any]:
    """Fetch the persisted Night Shift policy for *project_id*, or return safe defaults."""
    pid = normalize_project_id(project_id)
    with get_read_connection() as conn, conn.cursor() as cur:
        cur.execute(f"SELECT {_POLICY_COLS} FROM nightshift_project_policies WHERE project_id = %s", (pid,))  # nosec B608
        row = cur.fetchone()
    return default_nightshift_policy(pid, settings=settings) if row is None else _row_to_policy(row)


def upsert_nightshift_policy(
    settings: Settings, *, project_id: str, enabled: bool = False, manual_path_verified: bool = False,
    cron_expr: str = "0 2 * * *", timezone: str = "UTC", nightly_cap_usd: float = 0.5,
    weekly_cap_usd: float = 2.5, routing_mode: str = "tier4_economy", ollama_model: str | None = None,
    enabled_jobs: list[str] | None = None, pause_when_active_missions: bool = True,
    emergency_stopped: bool = False, dismissed_fingerprints: list[str] | None = None,
    next_run_at: datetime | None = None,
) -> dict[str, Any]:
    """Create or update a project's opt-in Night Shift maintenance policy."""
    del settings
    pid = normalize_project_id(project_id)
    if enabled and not manual_path_verified:
        raise ValueError("Manual reproduction/baseline path must be verified before enabling schedule.")
    mode = str(routing_mode or "tier4_economy").strip().lower()
    if mode not in ALLOWED_ROUTING_MODES:
        raise ValueError(f"Unsupported Night Shift routing_mode: {routing_mode!r}")
    nightly = max(0.0, round(float(nightly_cap_usd or 0.0), 4))
    weekly = max(nightly, round(float(weekly_cap_usd or 0.0), 4))
    jobs = [str(j).strip() for j in (enabled_jobs or list(DEFAULT_ENABLED_JOBS)) if str(j).strip()]
    fingerprints = [str(f).strip() for f in (dismissed_fingerprints or []) if str(f).strip()]
    scheduled = next_scheduled_run(cron_expr or "0 2 * * *", timezone or "UTC")
    eff_next = next_run_at or (scheduled if enabled else None)

    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        _ensure_project_parent(cur, pid)
        cur.execute(
            f"""
            INSERT INTO nightshift_project_policies (
                project_id, enabled, manual_path_verified, cron_expr, timezone, nightly_cap_usd, weekly_cap_usd,
                routing_mode, ollama_model, enabled_jobs_json, pause_when_active_missions, emergency_stopped,
                dismissed_fingerprints_json, next_run_at, created_at, updated_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s::jsonb, %s, NOW(), NOW())
            ON CONFLICT (project_id) DO UPDATE SET
                enabled = EXCLUDED.enabled, manual_path_verified = EXCLUDED.manual_path_verified,
                cron_expr = EXCLUDED.cron_expr, timezone = EXCLUDED.timezone,
                nightly_cap_usd = EXCLUDED.nightly_cap_usd, weekly_cap_usd = EXCLUDED.weekly_cap_usd,
                routing_mode = EXCLUDED.routing_mode, ollama_model = EXCLUDED.ollama_model,
                enabled_jobs_json = EXCLUDED.enabled_jobs_json,
                pause_when_active_missions = EXCLUDED.pause_when_active_missions,
                emergency_stopped = EXCLUDED.emergency_stopped,
                dismissed_fingerprints_json = CASE
                    WHEN EXCLUDED.dismissed_fingerprints_json = '[]'::jsonb
                    THEN nightshift_project_policies.dismissed_fingerprints_json
                    ELSE EXCLUDED.dismissed_fingerprints_json END,
                next_run_at = EXCLUDED.next_run_at, updated_at = NOW()
            RETURNING {_POLICY_COLS}
            """,  # nosec B608
            (
                pid, bool(enabled), bool(manual_path_verified), str(cron_expr or "0 2 * * *").strip()[:64],
                str(timezone or "UTC").strip()[:64], nightly, weekly, mode,
                str(ollama_model).strip()[:120] if ollama_model else None, safe_pg_json_dumps(jobs),
                bool(pause_when_active_missions), bool(emergency_stopped), safe_pg_json_dumps(fingerprints), eff_next,
            ),
        )
        row = cur.fetchone()
    return _row_to_policy(row)


def list_due_nightshift_policies(
    settings: Settings, *, now: datetime | None = None, limit: int = 20
) -> list[dict[str, Any]]:
    """List enabled, non-stopped project policies whose ``next_run_at`` is due."""
    del settings
    ref_now = now or datetime.now(UTC)
    with get_read_connection() as conn, conn.cursor() as cur:
        cur.execute(
            f"SELECT {_POLICY_COLS} FROM nightshift_project_policies "  # nosec B608
            "WHERE enabled = TRUE AND manual_path_verified = TRUE AND emergency_stopped = FALSE "
            "AND (next_run_at IS NULL OR next_run_at <= %s) ORDER BY COALESCE(next_run_at, created_at) ASC LIMIT %s",
            (ref_now, max(1, min(int(limit), 100))),
        )
        rows = cur.fetchall()
    return [_row_to_policy(row) for row in rows]


def _query_rolling_spend(cur: Any, project_id: str, *, hours: int) -> tuple[float, bool]:
    cutoff = datetime.now(UTC) - timedelta(hours=max(1, int(hours)))
    cur.execute(
        "SELECT COALESCE(SUM(e.estimated_cost_usd), 0.0), COALESCE(BOOL_AND(e.pricing_known), TRUE) "
        "FROM nightshift_runs r JOIN llm_usage_events e ON e.mission_id = r.system_mission_id "
        "WHERE r.project_id = %s AND e.created_at >= %s",
        (project_id, cutoff),
    )
    row = cur.fetchone()
    if not row:
        return 0.0, True
    ledger_sum, all_known = float(row[0] or 0.0), bool(row[1])
    cur.execute(
        "SELECT COALESCE(SUM(spent_usd), 0.0), "
        "COALESCE(SUM(allocated_cap_usd) FILTER (WHERE status = 'running'), 0.0) "
        "FROM nightshift_runs WHERE project_id = %s AND started_at >= %s",
        (project_id, cutoff),
    )
    run_sums = list(cur.fetchone() or ()) + [0.0, 0.0]
    finished = float(run_sums[0] or 0.0)
    # Runs still in progress may yet spend everything they were allocated.
    held = float(run_sums[1] or 0.0)
    return max(ledger_sum, finished) + held, all_known


def create_nightshift_run_with_budget_lock(
    settings: Settings, *, project_id: str, base_version_id: str | None = None,
    base_git_commit: str | None = None, routing_mode: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Atomically lock the project policy, compute rolling 24h/7d spend, and create a run row."""
    pid = normalize_project_id(project_id)
    run_id = f"nsr-{uuid.uuid4().hex[:12]}"
    sys_mission_id = f"{NIGHTSHIFT_SYSTEM_MISSION_PREFIX}{run_id}"

    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        _ensure_project_parent(cur, pid)
        cur.execute("SELECT 1 FROM projects WHERE project_id = %s FOR UPDATE", (pid,))
        cur.execute(f"SELECT {_POLICY_COLS} FROM nightshift_project_policies WHERE project_id = %s FOR UPDATE", (pid,))  # nosec B608
        pol_row = cur.fetchone()
        policy = _row_to_policy(pol_row) if pol_row is not None else default_nightshift_policy(pid, settings=settings)

        # A run this old lost its process; leaving it open would hold its budget for a week.
        cur.execute(
            "UPDATE nightshift_runs SET status = 'failed', completed_at = NOW(), "
            "jobs_summary_json = jobs_summary_json || '{\"error\": \"interrupted\"}'::jsonb "
            "WHERE project_id = %s AND status = 'running' AND started_at < %s",
            (pid, datetime.now(UTC) - _STALE_RUN_AGE),
        )

        spent_24h, known_24h = _query_rolling_spend(cur, pid, hours=24)
        spent_7d, known_7d = _query_rolling_spend(cur, pid, hours=24 * 7)
        effective_cap = (
            round(min(max(0.0, float(policy["nightly_cap_usd"]) - spent_24h), max(0.0, float(policy["weekly_cap_usd"]) - spent_7d)), 4)
            if (known_24h and known_7d) else 0.0
        )
        eff_mode = str(routing_mode or policy["routing_mode"] or "tier4_economy").strip().lower()
        if eff_mode not in ALLOWED_ROUTING_MODES:
            eff_mode = "tier4_economy"

        sys_meta = {"system_kind": "nightshift_run", "read_only": True, "project_id": pid, "nightshift_run_id": run_id}
        cur.execute(
            "INSERT INTO missions (mission_id, prompt, requested_target_language, state, metadata_json, created_at, updated_at) "
            "VALUES (%s, %s, 'python', 'COMPLETE', %s::jsonb, NOW(), NOW()) ON CONFLICT (mission_id) DO NOTHING",
            (sys_mission_id, f"[SYSTEM] Night Shift read-only maintenance run {run_id} for {pid}", safe_pg_json_dumps(sys_meta)),
        )
        cur.execute(
            f"INSERT INTO nightshift_runs (run_id, system_mission_id, project_id, base_version_id, base_git_commit, "  # nosec B608
            f"routing_mode, allocated_cap_usd, spent_usd, status, jobs_summary_json, started_at) "
            f"VALUES (%s, %s, %s, %s, %s, %s, %s, 0, 'running', '{{}}'::jsonb, NOW()) RETURNING {_RUN_COLS}",
            (run_id, sys_mission_id, pid, base_version_id, base_git_commit, eff_mode, effective_cap),
        )
        run_row = cur.fetchone()

    return _row_to_run(run_row), {
        "spent_24h_usd": round(spent_24h, 6), "spent_7d_usd": round(spent_7d, 6),
        "pricing_known": bool(known_24h and known_7d), "nightly_cap_usd": policy["nightly_cap_usd"],
        "weekly_cap_usd": policy["weekly_cap_usd"], "allocated_cap_usd": effective_cap, "policy": policy,
    }


def finalize_nightshift_run(
    settings: Settings, *, run_id: str, project_id: str, status: str,
    spent_usd: float, jobs_summary: dict[str, Any], next_run_at: datetime | None = None,
) -> dict[str, Any] | None:
    """Record terminal status, total spend, and advance ``last_run_at`` / ``next_run_at``."""
    del settings
    pid = normalize_project_id(project_id)
    safe_status = status if status in {"completed", "budget_capped", "yielded", "failed"} else "completed"
    eff_next = next_run_at or (datetime.now(UTC) + timedelta(hours=24))
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            f"UPDATE nightshift_runs SET status = %s, spent_usd = %s, jobs_summary_json = %s::jsonb, "  # nosec B608
            f"completed_at = NOW() WHERE run_id = %s RETURNING {_RUN_COLS}",
            (safe_status, max(0.0, round(float(spent_usd or 0.0), 6)), safe_pg_json_dumps(jobs_summary or {}), run_id),
        )
        row = cur.fetchone()
        cur.execute(
            "UPDATE nightshift_project_policies SET last_run_at = NOW(), "
            "next_run_at = CASE WHEN enabled THEN %s ELSE next_run_at END, updated_at = NOW() WHERE project_id = %s",
            (eff_next, pid),
        )
    return _row_to_run(row) if row is not None else None


def defer_nightshift_policy(
    settings: Settings, *, project_id: str, next_run_at: datetime
) -> None:
    """Move a project that could not run to a later time, so other projects get their turn."""
    del settings
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            "UPDATE nightshift_project_policies SET next_run_at = %s, updated_at = NOW() "
            "WHERE project_id = %s AND enabled = TRUE",
            (next_run_at, normalize_project_id(project_id)),
        )


def insert_nightshift_proposal(
    settings: Settings, *, run_id: str, project_id: str, finding_fingerprint: str, proposal_kind: str,
    severity: str, title: str, summary: str, agent_id: str, evidence: dict[str, Any] | None = None,
    proposed_patch_text: str | None = None, estimated_fix_cost_usd: float = 0.0, run_spent_usd: float = 0.0,
    base_version_id: str | None = None, base_git_commit: str | None = None,
) -> dict[str, Any] | None:
    """Insert a read-only morning proposal unless an identical open/dismissed fingerprint exists."""
    del settings
    pid = normalize_project_id(project_id)
    kind = proposal_kind if proposal_kind in ALLOWED_PROPOSAL_KINDS else "cve_dep_hygiene"
    sev = severity.lower() if severity.lower() in ALLOWED_PROPOSAL_SEVERITIES else "medium"
    fp = str(finding_fingerprint or uuid.uuid4().hex[:16]).strip()[:160]
    proposal_id = f"nsp-{uuid.uuid4().hex[:12]}"

    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute("SELECT dismissed_fingerprints_json FROM nightshift_project_policies WHERE project_id = %s", (pid,))
        pol_row = cur.fetchone()
        if pol_row and fp in _json_to_list(pol_row[0]) and sev != "critical":
            return None
        cur.execute(
            "SELECT proposal_id FROM nightshift_proposals WHERE project_id = %s AND finding_fingerprint = %s "
            "AND state IN ('pending_cto', 'snoozed') LIMIT 1",
            (pid, fp),
        )
        if cur.fetchone() is not None:
            return None
        cur.execute(
            f"INSERT INTO nightshift_proposals (proposal_id, run_id, project_id, base_version_id, base_git_commit, "  # nosec B608
            f"finding_fingerprint, proposal_kind, severity, title, summary, agent_id, evidence_json, proposed_patch_text, "
            f"estimated_fix_cost_usd, run_spent_usd, state, created_at, updated_at) "
            f"VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, 'pending_cto', NOW(), NOW()) "
            f"RETURNING {_PROPOSAL_COLS}",
            (
                proposal_id, run_id, pid, base_version_id, base_git_commit, fp, kind, sev,
                str(title or "Night Shift Proposal").strip()[:300], str(summary or "").strip()[:4000],
                str(agent_id or "AGENT-04-ACCOUNTANT").strip()[:64], safe_pg_json_dumps(evidence or {}),
                proposed_patch_text, max(0.0, round(float(estimated_fix_cost_usd or 0.0), 4)),
                max(0.0, round(float(run_spent_usd or 0.0), 6)),
            ),
        )
        row = cur.fetchone()
    return _row_to_proposal(row) if row is not None else None


def get_nightshift_proposal(settings: Settings, proposal_id: str) -> dict[str, Any] | None:
    """Fetch a single Executive Decision Inbox proposal by *proposal_id*."""
    del settings
    with get_read_connection() as conn, conn.cursor() as cur:
        cur.execute(f"SELECT {_PROPOSAL_COLS} FROM nightshift_proposals WHERE proposal_id = %s", (str(proposal_id or "").strip(),))  # nosec B608
        row = cur.fetchone()
    return _row_to_proposal(row) if row is not None else None


def list_nightshift_proposals(
    settings: Settings, *, project_id: str | None = None, state: str | None = "pending_cto", limit: int = 50
) -> list[dict[str, Any]]:
    """List Executive Decision Inbox proposals ordered by severity and recency."""
    del settings
    clauses: list[str] = []
    params: list[Any] = []
    if project_id:
        clauses.append("project_id = %s")
        params.append(normalize_project_id(project_id))
    if state and state != "all" and state in ALLOWED_PROPOSAL_STATES:
        clauses.append("state = %s")
        params.append(state)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(int(limit), 200)))

    with get_read_connection() as conn, conn.cursor() as cur:
        cur.execute(
            f"SELECT {_PROPOSAL_COLS} FROM nightshift_proposals {where_sql} "  # nosec B608
            "ORDER BY CASE severity WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END ASC, "
            "created_at DESC LIMIT %s",
            tuple(params),
        )
        rows = cur.fetchall()
    return [_row_to_proposal(row) for row in rows]


def update_nightshift_proposal_decision(
    settings: Settings, *, proposal_id: str, state: str, decided_by: str,
    spawned_mission_id: str | None = None, approval_hmac: str | None = None, suppress_fingerprint: bool = False,
) -> dict[str, Any] | None:
    """Record a human CTO approval, snooze, or dismissal decision on a proposal."""
    del settings
    if state not in ALLOWED_PROPOSAL_STATES:
        raise ValueError(f"Invalid proposal decision state: {state!r}")
    with get_connection() as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(
            f"UPDATE nightshift_proposals SET state = %s, spawned_mission_id = COALESCE(%s, spawned_mission_id), "  # nosec B608
            f"decided_by = %s, decided_at = NOW(), approval_hmac = COALESCE(%s, approval_hmac), updated_at = NOW() "
            # A launched fix keeps its approval record; dismissing it later must not erase that.
            f"WHERE proposal_id = %s AND (%s OR state <> 'approved_mission_launched') RETURNING {_PROPOSAL_COLS}",
            (
                state, spawned_mission_id, str(decided_by or "operator").strip()[:160], approval_hmac,
                str(proposal_id or "").strip(), state == "approved_mission_launched",
            ),
        )
        row = cur.fetchone()
        if row is None:
            return None
        proposal = _row_to_proposal(row)
        if suppress_fingerprint and proposal["finding_fingerprint"]:
            cur.execute(
                "UPDATE nightshift_project_policies SET dismissed_fingerprints_json = ("
                "SELECT COALESCE(jsonb_agg(DISTINCT val), '[]'::jsonb) FROM jsonb_array_elements_text("
                "nightshift_project_policies.dismissed_fingerprints_json || to_jsonb(ARRAY[%s]::text[])) AS val"
                "), updated_at = NOW() WHERE project_id = %s",
                (proposal["finding_fingerprint"], proposal["project_id"]),
            )
    return proposal


def get_nightshift_global_digest(settings: Settings) -> dict[str, Any]:
    """Return aggregated Executive Decision Inbox counts and rolling 24h/7d CFO spend."""
    scheduler_enabled = bool(getattr(settings, "nightshift_scheduler_enabled", False))
    try:
        with get_read_connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FILTER (WHERE state = 'pending_cto')::int, "
                "COUNT(*) FILTER (WHERE state = 'pending_cto' AND severity IN ('critical', 'high'))::int, "
                "COUNT(*) FILTER (WHERE state = 'approved_mission_launched')::int FROM nightshift_proposals"
            )
            counts = cur.fetchone() or (0, 0, 0)
            cur.execute(
                "SELECT COUNT(*) FILTER (WHERE enabled = TRUE AND emergency_stopped = FALSE)::int, "
                "COALESCE(SUM(nightly_cap_usd) FILTER (WHERE enabled = TRUE), 0.0), "
                "COALESCE(SUM(weekly_cap_usd) FILTER (WHERE enabled = TRUE), 0.0) FROM nightshift_project_policies"
            )
            pol_totals = cur.fetchone() or (0, 0.0, 0.0)
            cur.execute(
                "SELECT COALESCE(SUM(spent_usd) FILTER (WHERE started_at >= NOW() - INTERVAL '24 hours'), 0.0), "
                "COALESCE(SUM(spent_usd) FILTER (WHERE started_at >= NOW() - INTERVAL '7 days'), 0.0), "
                "COUNT(*) FILTER (WHERE status = 'budget_capped' AND started_at >= NOW() - INTERVAL '24 hours')::int "
                "FROM nightshift_runs"
            )
            spend_totals = cur.fetchone() or (0.0, 0.0, 0)
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("failed to load nightshift global digest: %s", exc)
        return {
            "scheduler_enabled": scheduler_enabled, "enabled_projects_count": 0, "pending_proposals_count": 0,
            "high_critical_pending_count": 0, "approved_missions_count": 0, "spent_24h_usd": 0.0, "spent_7d_usd": 0.0,
            "total_nightly_cap_usd": 0.0, "total_weekly_cap_usd": 0.0, "budget_capped_runs_24h": 0,
            "degraded": True, "error": type(exc).__name__,
        }
    return {
        "scheduler_enabled": scheduler_enabled,
        "enabled_projects_count": int(pol_totals[0] or 0),
        "pending_proposals_count": int(counts[0] or 0),
        "high_critical_pending_count": int(counts[1] or 0),
        "approved_missions_count": int(counts[2] or 0),
        "spent_24h_usd": round(float(spend_totals[0] or 0.0), 6),
        "spent_7d_usd": round(float(spend_totals[1] or 0.0), 6),
        "total_nightly_cap_usd": round(float(pol_totals[1] or 0.0), 4),
        "total_weekly_cap_usd": round(float(pol_totals[2] or 0.0), 4),
        "budget_capped_runs_24h": int(spend_totals[2] or 0),
        "degraded": False,
    }
