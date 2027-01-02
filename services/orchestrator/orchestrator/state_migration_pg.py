"""PostgreSQL live quiesce and DSAR erasure tombstone replay helpers for Phase 05."""

from __future__ import annotations

from typing import Any

from .state_migration import (
    _TERMINAL_MISSION_STATES,
    MigrationPolicyError,
    _validate_pg_lsn,
)


def _table_exists(cur: Any, table_name: str) -> bool:
    cur.execute("SELECT to_regclass(%s)", (f"public.{table_name}",))
    row = cur.fetchone()
    return bool(row is not None and row[0] is not None)


def query_live_quiesce_state(conn: Any) -> dict[str, Any]:
    """Query live PostgreSQL tables for AUD-21 quiesce readiness and current WAL LSN."""
    required = ("nightshift_runs", "agent_runtime_heartbeats", "llm_spend_reservations", "missions")
    with conn.cursor() as cur:
        missing = [tbl for tbl in required if not _table_exists(cur, tbl)]
        if missing:
            raise MigrationPolicyError(
                f"missing required tables for quiesce check: {', '.join(missing)}"
            )
        cur.execute("SELECT COUNT(*) FROM public.nightshift_runs WHERE status = 'running'")
        active_nightshift = int(cur.fetchone()[0])
        cur.execute(
            "SELECT COUNT(*) FROM public.agent_runtime_heartbeats "
            "WHERE queue_depth > 0 OR jsonb_array_length(active_mission_ids_json) > 0"
        )
        active_workers = int(cur.fetchone()[0])
        cur.execute("SELECT COUNT(*) FROM public.llm_spend_reservations WHERE state = 'ambiguous'")
        ambiguous_spend = int(cur.fetchone()[0])
        cur.execute("SELECT COUNT(*) FROM public.llm_spend_reservations WHERE state = 'reserved'")
        reserved_spend = int(cur.fetchone()[0])
        cur.execute(
            "SELECT COUNT(*) FROM public.missions WHERE state <> ALL(%s)",
            (list(_TERMINAL_MISSION_STATES),),
        )
        in_flight_missions = int(cur.fetchone()[0])
        cur.execute("SELECT pg_current_wal_lsn()::text")
        lsn_row = cur.fetchone()
    pg_lsn = _validate_pg_lsn(str(lsn_row[0]) if lsn_row and lsn_row[0] else None)
    quiesced = (
        active_nightshift == 0
        and active_workers == 0
        and ambiguous_spend == 0
        and reserved_spend == 0
        and in_flight_missions == 0
        and pg_lsn is not None
    )
    return {
        "nightshift_paused": active_nightshift == 0,
        "workers_drained": active_workers == 0,
        "ambiguous_spend_reservations": ambiguous_spend,
        "reserved_spend_reservations": reserved_spend,
        "in_flight_missions": in_flight_missions,
        "pg_lsn": pg_lsn,
        "quiesced": quiesced,
    }


def _scrub_erased_children_pg(cur: Any, resurrected: list[str]) -> dict[str, int]:
    from .compliance_dsar import _ERASABLE_PG_CUSTOM_QUERIES, _ERASABLE_PG_TABLES

    deleted: dict[str, int] = {}
    for table in _ERASABLE_PG_TABLES:
        if not _table_exists(cur, table):
            continue
        cur.execute(
            f"DELETE FROM public.{table} WHERE mission_id = ANY(%s)",  # noqa: S608  # nosec B608
            (resurrected,),
        )
        deleted[table] = int(cur.rowcount or 0)
    custom_tbl = {"mission_knowledge_lessons": "mission_knowledge"}
    for label, sql_tpl, param_count in _ERASABLE_PG_CUSTOM_QUERIES:
        tbl = custom_tbl.get(label, label)
        if not _table_exists(cur, tbl):
            continue
        total = 0
        for mid in resurrected:
            cur.execute(sql_tpl, (mid,) * param_count)
            total += int(cur.rowcount or 0)
        deleted[label] = total
    return deleted


def replay_dsar_erasure_tombstones_pg(conn: Any, *, dry_run: bool = True) -> dict[str, Any]:
    """Replay PostgreSQL ``DSAR_MISSION_ERASED`` tombstones matching live DSAR semantics."""
    empty: dict[str, Any] = {
        "tombstone_count": 0,
        "replayed_mission_ids": [],
        "resurrections_prevented": 0,
        "dry_run": dry_run,
        "deleted_rows": {},
    }
    deleted_rows: dict[str, int] = {}
    if dry_run:
        with conn.cursor() as cur:
            return _execute_dsar_replay_pg(cur, dry_run=True, empty=empty)
    with conn.transaction(), conn.cursor() as cur:
        return _execute_dsar_replay_pg(cur, dry_run=False, empty=empty, deleted_rows=deleted_rows)


def _execute_dsar_replay_pg(
    cur: Any,
    *,
    dry_run: bool,
    empty: dict[str, Any],
    deleted_rows: dict[str, int] | None = None,
) -> dict[str, Any]:
    if not _table_exists(cur, "agent_action_events") or not _table_exists(cur, "missions"):
        return empty
    cur.execute(
        "SELECT DISTINCT COALESCE(NULLIF(mission_id, ''), NULLIF(object_id, ''), "
        "NULLIF(payload_summary_json->>'mission_id', '')) AS mid "
        "FROM public.agent_action_events WHERE event_type = 'DSAR_MISSION_ERASED' "
        "AND COALESCE(NULLIF(mission_id, ''), NULLIF(object_id, ''), "
        "NULLIF(payload_summary_json->>'mission_id', '')) IS NOT NULL ORDER BY mid ASC"
    )
    tombstone_ids = [str(row[0]) for row in (cur.fetchall() or [])]
    if not tombstone_ids:
        return empty
    cur.execute(
        "SELECT mission_id, project_id FROM public.missions "
        "WHERE mission_id = ANY(%s) AND COALESCE(metadata_json->>'erased', 'false') <> 'true' "
        "ORDER BY mission_id ASC",
        (tombstone_ids,),
    )
    rows = list(cur.fetchall() or [])
    resurrected = [str(row[0]) for row in rows]
    counts: dict[str, int] = {} if deleted_rows is None else deleted_rows
    if not dry_run and resurrected:
        counts.update(_scrub_erased_children_pg(cur, resurrected))
        for mid, pid in rows:
            cur.execute(
                "UPDATE public.missions SET prompt = '[ERASED BY DSAR]', "
                "metadata_json = jsonb_build_object("
                "'erased', true, "
                "'project_id', COALESCE(NULLIF(%s::text, ''), metadata_json->>'project_id'), "
                "'erased_at', NOW()), updated_at = NOW() WHERE mission_id = %s",
                (pid, mid),
            )
    return {
        "tombstone_count": len(tombstone_ids),
        "replayed_mission_ids": resurrected,
        "resurrections_prevented": len(resurrected),
        "dry_run": dry_run,
        "deleted_rows": counts,
    }
