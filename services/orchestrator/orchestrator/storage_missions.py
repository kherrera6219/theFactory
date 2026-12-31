"""storage_missions.py — Mission CRUD, state-event log, and partition-result recording."""
from __future__ import annotations

from typing import Any

from . import storage_core
from .agent_scaling import (
    PartitionResult as ScalingPartitionResult,
)
from .agent_scaling import (
    all_partitions_complete,
    merge_partition_results,
)
from .agent_scaling import (
    record_partition_result as embed_partition_result,
)
from .mission_attention import COMPLETION_BLOCKED_EVENT, SYSTEM_MISSION_IDS
from .mission_vault import strip_vault
from .models import (
    DataClassification,
    DepthMode,
    MissionEvent,
    MissionRecord,
    MissionState,
    MissionType,
    OutputMode,
)
from .project_identity import resolve_project_id, with_project_identity
from .settings import Settings
from .storage_core import (
    _json_to_dict,
    _to_datetime,
    get_connection,
    get_read_connection,
    psycopg,
    safe_pg_json_dumps,
)


def _read_conn() -> Any:
    """Route read-only list/analytics queries to the read replica when open."""
    if storage_core._read_pool is not None:
        return get_read_connection()
    return get_connection()

FETCH_MISSION_SQL = """
    SELECT
        mission_id,
        prompt,
        requested_target_language,
        metadata_json,
        project_id,
        state,
        created_at
    FROM missions
    WHERE mission_id = %s
"""

UPDATE_MISSION_METADATA_SQL = """
    UPDATE missions
    SET metadata_json = (
            SELECT CASE
                WHEN (missions.metadata_json ? 'delta_audit_gate') AND NOT (incoming.doc ? 'delta_audit_gate')
                THEN incoming.doc || jsonb_build_object('delta_audit_gate', missions.metadata_json -> 'delta_audit_gate')
                ELSE incoming.doc
            END
            FROM (SELECT %s::jsonb AS doc) AS incoming
        ),
        project_id = %s,
        updated_at = NOW()
    WHERE mission_id = %s
    RETURNING
        mission_id,
        prompt,
        requested_target_language,
        metadata_json,
        project_id,
        state,
        created_at
"""

LIST_MISSIONS_SQL = """
    SELECT
        mission_id,
        prompt,
        requested_target_language,
        metadata_json,
        project_id,
        state,
        created_at
    FROM missions
    ORDER BY created_at DESC
    LIMIT %s
"""

LIST_MISSIONS_IN_STATES_SQL = """
    SELECT
        mission_id,
        prompt,
        requested_target_language,
        metadata_json,
        project_id,
        state,
        created_at
    FROM missions
    WHERE state = ANY(%s)
    ORDER BY created_at ASC
    LIMIT %s
"""

TRANSITION_MISSION_STATE_SQL = """
    UPDATE missions
    SET state = %s, updated_at = NOW()
    WHERE mission_id = %s
    RETURNING
        mission_id,
        prompt,
        requested_target_language,
        metadata_json,
        project_id,
        state,
        created_at
"""

TRANSITION_MISSION_STATE_IF_MATCH_SQL = """
    UPDATE missions
    SET state = %s, updated_at = NOW()
    WHERE mission_id = %s AND state = %s
    RETURNING
        mission_id,
        prompt,
        requested_target_language,
        metadata_json,
        project_id,
        state,
        created_at
"""

LOCKED_FETCH_MISSION_SQL = """
    SELECT
        mission_id,
        prompt,
        requested_target_language,
        metadata_json,
        project_id,
        state,
        created_at
    FROM missions
    WHERE mission_id = %s
    FOR UPDATE
"""

LOCKED_UPDATE_MISSION_METADATA_SQL = """
    UPDATE missions
    SET metadata_json = (
            SELECT CASE
                WHEN (missions.metadata_json ? 'delta_audit_gate') AND NOT (incoming.doc ? 'delta_audit_gate')
                THEN incoming.doc || jsonb_build_object('delta_audit_gate', missions.metadata_json -> 'delta_audit_gate')
                ELSE incoming.doc
            END
            FROM (SELECT %s::jsonb AS doc) AS incoming
        ),
        project_id = %s,
        updated_at = NOW()
    WHERE mission_id = %s
    RETURNING
        mission_id,
        prompt,
        requested_target_language,
        metadata_json,
        project_id,
        state,
        created_at
"""


def _charter_fields_from_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    """Extract Phase 1 charter enum fields stored in metadata_json."""
    out: dict[str, Any] = {}
    raw_type = metadata.get("__mission_type__")
    raw_depth = metadata.get("__depth_mode__")
    raw_output = metadata.get("__output_mode__")
    raw_class = metadata.get("__data_classification__")
    try:
        out["mission_type"] = MissionType(raw_type) if raw_type else None
    except ValueError:
        out["mission_type"] = None
    try:
        out["depth_mode"] = DepthMode(raw_depth) if raw_depth else None
    except ValueError:
        out["depth_mode"] = None
    try:
        out["output_mode"] = OutputMode(raw_output) if raw_output else None
    except ValueError:
        out["output_mode"] = None
    try:
        out["data_classification"] = DataClassification(raw_class) if raw_class else None
    except ValueError:
        out["data_classification"] = None
    return out


def _embed_charter_fields(metadata: dict[str, Any], record: MissionRecord) -> dict[str, Any]:
    """Write Phase 1 charter enum fields into metadata_json for persistence."""
    if record.mission_type is not None:
        metadata["__mission_type__"] = record.mission_type.value
    if record.depth_mode is not None:
        metadata["__depth_mode__"] = record.depth_mode.value
    if record.output_mode is not None:
        metadata["__output_mode__"] = record.output_mode.value
    if record.data_classification is not None:
        metadata["__data_classification__"] = record.data_classification.value
    if record.lifecycle_engine:
        metadata["lifecycle_engine"] = record.lifecycle_engine
    return metadata


def row_to_mission(row: Any) -> MissionRecord:
    """Convert a database row into a MissionRecord."""
    metadata = _json_to_dict(row[3])
    has_project_id = len(row) >= 7
    project_id_index = 4 if has_project_id else None
    state_index = 5 if has_project_id else 4
    created_at_index = 6 if has_project_id else 5
    charter = _charter_fields_from_metadata(metadata)
    return MissionRecord(
        mission_id=row[0],
        prompt=row[1],
        requested_target_language=row[2],
        mission_type=charter["mission_type"],
        depth_mode=charter["depth_mode"],
        output_mode=charter["output_mode"],
        data_classification=charter["data_classification"],
        metadata=metadata,
        project_id=str(
            (row[project_id_index] if project_id_index is not None else None)
            or resolve_project_id(metadata, mission_id=row[0])
        ),
        lifecycle_engine=(
            str(metadata.get("lifecycle_engine")).strip()
            if metadata.get("lifecycle_engine")
            else None
        ),
        state=MissionState(row[state_index]),
        created_at=_to_datetime(row[created_at_index]),
    )


def _execute_mission_upsert(
    cursor: Any,
    record: MissionRecord,
    source_stream_id: str | None,
) -> None:
    cursor.execute(
        """
        INSERT INTO missions (
            mission_id,
            prompt,
            requested_target_language,
            metadata_json,
            project_id,
            state,
            created_at,
            updated_at,
            source_stream_id
        )
        VALUES (%s, %s, %s, %s::jsonb, %s, %s, %s::timestamptz, NOW(), %s)
        ON CONFLICT (mission_id) DO UPDATE SET
            prompt = EXCLUDED.prompt,
            requested_target_language = EXCLUDED.requested_target_language,
            metadata_json = EXCLUDED.metadata_json,
            project_id = EXCLUDED.project_id,
            state = EXCLUDED.state,
            updated_at = NOW(),
            source_stream_id = EXCLUDED.source_stream_id;
        """,
        _mission_upsert_params(record, source_stream_id),
    )


def _mission_upsert_params(
    record: MissionRecord,
    source_stream_id: str | None,
) -> tuple[Any, ...]:
    # Provider keys never reach Postgres -- see mission_vault.py.
    metadata = strip_vault(with_project_identity(record.metadata, mission_id=record.mission_id))
    metadata = _embed_charter_fields(metadata, record)
    project_id = str(
        record.project_id or resolve_project_id(metadata, mission_id=record.mission_id)
    )
    return (
        record.mission_id,
        record.prompt,
        record.requested_target_language,
        safe_pg_json_dumps(metadata),
        project_id,
        record.state.value,
        record.created_at,
        source_stream_id,
    )


def upsert_mission(settings: Settings, record: MissionRecord, source_stream_id: str | None) -> None:
    """Insert or update a mission record and its source stream pointer."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            _execute_mission_upsert(cur, record, source_stream_id)


def persist_intake_mission(
    settings: Settings,
    record: MissionRecord,
    source_stream_id: str,
) -> bool:
    """Atomically persist a new intake mission and event, returning whether it was created."""
    created = False
    with get_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO missions (
                        mission_id,
                        prompt,
                        requested_target_language,
                        metadata_json,
                        project_id,
                        state,
                        created_at,
                        updated_at,
                        source_stream_id
                    )
                    VALUES (%s, %s, %s, %s::jsonb, %s, %s, %s::timestamptz, NOW(), %s)
                    ON CONFLICT (mission_id) DO NOTHING
                    RETURNING mission_id;
                    """,
                    _mission_upsert_params(record, source_stream_id),
                )
                created = cur.fetchone() is not None
                if created:
                    cur.execute(
                        """
                        INSERT INTO mission_state_events (
                            mission_id,
                            previous_state,
                            new_state,
                            event_type
                        )
                        VALUES (%s, %s, %s, %s)
                        """,
                        (
                            record.mission_id,
                            MissionState.intake.value,
                            MissionState.queued.value,
                            "MISSION_QUEUED",
                        ),
                    )

    if created:
        from .orchestrator_metrics import record_mission_transition

        record_mission_transition(
            from_state=MissionState.intake.value,
            to_state=MissionState.queued.value,
            engine=_resolve_engine_label(settings),
        )
    return created


def fetch_mission(settings: Settings, mission_id: str) -> MissionRecord | None:
    """Fetch one mission by id."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(FETCH_MISSION_SQL, (mission_id,))
            row = cur.fetchone()

    if not row:
        return None
    return row_to_mission(row)


def update_mission_metadata(
    settings: Settings,
    mission_id: str,
    metadata: dict[str, Any],
) -> MissionRecord | None:
    """Replace persisted mission metadata while preserving project identity."""
    normalized_metadata = strip_vault(with_project_identity(metadata, mission_id=mission_id))
    project_id = resolve_project_id(normalized_metadata, mission_id=mission_id)
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                UPDATE_MISSION_METADATA_SQL,
                (
                    safe_pg_json_dumps(normalized_metadata),
                    project_id,
                    mission_id,
                ),
            )
            row = cur.fetchone()

    if not row:
        return None
    return row_to_mission(row)


def list_legacy_vaults(settings: Settings) -> list[tuple[str, dict[str, Any]]]:
    """Missions that still hold provider keys in ``metadata_json`` (pre-vault-store rows)."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT mission_id, metadata_json -> 'vault' FROM missions "
                "WHERE metadata_json ? 'vault'"
            )
            rows = cur.fetchall()
    result: list[tuple[str, dict[str, Any]]] = []
    for mission_id, vault in rows:
        parsed = _json_to_dict(vault)
        result.append((str(mission_id), parsed))
    return result


def scrub_mission_vaults(settings: Settings, mission_ids: list[str]) -> int:
    """Remove ``vault`` from the given missions' metadata. Returns rows changed."""
    if not mission_ids:
        return 0
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE missions SET metadata_json = metadata_json - 'vault' "
                "WHERE mission_id = ANY(%s) AND metadata_json ? 'vault'",
                (mission_ids,),
            )
            return int(cur.rowcount or 0)


def list_missions(
    settings: Settings,
    limit: int,
    *,
    state: str | None = None,
    project_id: str | None = None,
    tenant_id: str | None = None,
    exclude_system: bool = False,
    offset: int = 0,
) -> list[MissionRecord]:
    """List recent missions ordered by creation time with optional SQL filters."""
    if not any((state, project_id, tenant_id, exclude_system, offset)):
        with _read_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(LIST_MISSIONS_SQL, (limit,))
                rows = cur.fetchall()
        return [row_to_mission(row) for row in rows]
    return list_missions_summary(
        settings,
        limit=limit,
        state=state,
        project_id=project_id,
        tenant_id=tenant_id,
        exclude_system=exclude_system,
        offset=offset,
        strip_heavy_metadata=False,
    )


_HEAVY_METADATA_KEYS: tuple[str, ...] = (
    "generated_code",
    "files",
    "source_code",
    "raw_slice_outputs",
    "build_artifacts",
    "slice_outputs",
)


def _build_mission_filter_sql(
    *,
    state: str | None,
    project_id: str | None,
    tenant_id: str | None,
    exclude_system: bool,
    cursor_created_at: Any | None = None,
    cursor_mission_id: str | None = None,
) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if state:
        clauses.append("state = %s")
        params.append(str(state).strip().upper())
    if project_id:
        clauses.append("project_id = %s")
        params.append(str(project_id).strip())
    if tenant_id:
        clauses.append("metadata_json ->> 'tenant_id' = %s")
        params.append(str(tenant_id).strip())
    if exclude_system:
        clauses.append(
            "mission_id <> ALL(%s) AND mission_id NOT LIKE 'system-nightshift-%%' "
            "AND mission_id NOT LIKE 'system-project-%%'"
        )
        params.append(sorted(SYSTEM_MISSION_IDS))
    if cursor_created_at is not None and cursor_mission_id:
        clauses.append("(created_at, mission_id) < (%s::timestamptz, %s)")
        params.extend([cursor_created_at, cursor_mission_id])
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return where_sql, params


def list_missions_summary(
    settings: Settings,
    *,
    limit: int = 100,
    state: str | None = None,
    project_id: str | None = None,
    tenant_id: str | None = None,
    exclude_system: bool = False,
    cursor_created_at: Any | None = None,
    cursor_mission_id: str | None = None,
    offset: int = 0,
    strip_heavy_metadata: bool = True,
) -> list[MissionRecord]:
    """SQL-filtered lightweight mission listing avoiding full JSONB code blob loads."""
    _ = settings
    where_sql, params = _build_mission_filter_sql(
        state=state,
        project_id=project_id,
        tenant_id=tenant_id,
        exclude_system=exclude_system,
        cursor_created_at=cursor_created_at,
        cursor_mission_id=cursor_mission_id,
    )
    meta_expr = (
        "metadata_json - %s::text[]" if strip_heavy_metadata else "metadata_json"
    )
    query_params: list[Any] = []
    if strip_heavy_metadata:
        query_params.append(list(_HEAVY_METADATA_KEYS))
    query_params.extend(params)
    safe_limit = max(1, min(int(limit), 1000))
    safe_offset = max(0, int(offset))
    query_params.extend([safe_limit, safe_offset])
    sql = (
        f"SELECT mission_id, prompt, requested_target_language, {meta_expr}, "  # noqa: S608  # nosec B608
        f"project_id, state, created_at FROM missions {where_sql} "
        "ORDER BY created_at DESC, mission_id DESC LIMIT %s OFFSET %s"
    )
    with _read_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, tuple(query_params))
            rows = cur.fetchall()
    return [row_to_mission(row) for row in rows]


def list_missions_in_states(
    settings: Settings,
    states: list[MissionState] | tuple[MissionState, ...],
    limit: int,
) -> list[MissionRecord]:
    """List recent missions whose state is in the provided state set (primary-only)."""
    normalized_states = [state.value for state in states if isinstance(state, MissionState)]
    if not normalized_states:
        return []

    # Always read from primary to avoid read-replica lag during startup/lifecycle recovery.
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(LIST_MISSIONS_IN_STATES_SQL, (normalized_states, max(1, int(limit))))
            rows = cur.fetchall()

    return [row_to_mission(row) for row in rows]


def _resolve_engine_label(settings: Settings) -> str:
    """Map the active lifecycle engine to a Prometheus label value."""
    if getattr(settings, "mission_flow_v2_enabled", True):
        return "v2"
    if getattr(settings, "langgraph_enabled", False):
        return "langgraph"
    return "legacy"


def insert_mission_event(
    settings: Settings,
    mission_id: str,
    previous_state: MissionState | None,
    new_state: MissionState,
    event_type: str,
    *,
    started_at_epoch: float | None = None,
) -> None:
    """Persist a mission lifecycle event and record transition metrics."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO mission_state_events (mission_id, previous_state, new_state, event_type)
                VALUES (%s, %s, %s, %s)
                """,
                (
                    mission_id,
                    previous_state.value if previous_state else None,
                    new_state.value,
                    event_type,
                ),
            )

    # Observability: record the transition for Prometheus. A self-loop
    # (previous == new) is a checkpoint event, not a real transition, so skip it
    # to avoid double-counting the active gauge and outcomes.
    if previous_state == new_state:
        return
    from .orchestrator_metrics import record_mission_transition

    resolved_started_at = started_at_epoch
    if resolved_started_at is None and new_state in {MissionState.complete, MissionState.failed}:
        try:
            mission = fetch_mission(settings, mission_id)
            if mission is not None and mission.created_at is not None:
                resolved_started_at = mission.created_at.timestamp()
        except Exception:  # noqa: BLE001
            resolved_started_at = None

    record_mission_transition(
        from_state=previous_state.value if previous_state else None,
        to_state=new_state.value,
        engine=_resolve_engine_label(settings),
        started_at_epoch=resolved_started_at,
    )


def list_mission_events(settings: Settings, mission_id: str, limit: int) -> list[MissionEvent]:
    """List recent lifecycle events for one mission."""
    with _read_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT mission_id, previous_state, new_state, event_type, ts
                FROM mission_state_events
                WHERE mission_id = %s
                ORDER BY ts DESC
                LIMIT %s
                """,
                (mission_id, limit),
            )
            rows = cur.fetchall()

    events: list[MissionEvent] = []
    for row in rows:
        previous_state = MissionState(row[1]) if row[1] else None
        events.append(
            MissionEvent(
                mission_id=row[0],
                previous_state=previous_state,
                new_state=MissionState(row[2]),
                event_type=row[3],
                ts=_to_datetime(row[4]),
            )
        )
    return events


def list_recent_mission_events(settings: Settings, limit: int) -> list[MissionEvent]:
    """List recent lifecycle events across missions."""
    with _read_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT mission_id, previous_state, new_state, event_type, ts
                FROM mission_state_events
                ORDER BY ts DESC
                LIMIT %s
                """,
                (limit,),
            )
            rows = cur.fetchall()

    events: list[MissionEvent] = []
    for row in rows:
        previous_state = MissionState(row[1]) if row[1] else None
        events.append(
            MissionEvent(
                mission_id=row[0],
                previous_state=previous_state,
                new_state=MissionState(row[2]),
                event_type=row[3],
                ts=_to_datetime(row[4]),
            )
        )
    return events


def transition_mission_state(
    settings: Settings,
    mission_id: str,
    expected_state: MissionState | None,
    new_state: MissionState,
    event_type: str,
) -> MissionRecord | None:
    """Transition a mission state and append the matching lifecycle event."""
    with get_connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                if expected_state is None:
                    cur.execute(TRANSITION_MISSION_STATE_SQL, (new_state.value, mission_id))
                else:
                    cur.execute(
                        TRANSITION_MISSION_STATE_IF_MATCH_SQL,
                        (new_state.value, mission_id, expected_state.value),
                    )
                row = cur.fetchone()
                if not row:
                    return None
                cur.execute(
                    """
                    INSERT INTO mission_state_events
                        (mission_id, previous_state, new_state, event_type)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (
                        mission_id,
                        expected_state.value if expected_state else None,
                        new_state.value,
                        event_type,
                    ),
                )

    return row_to_mission(row)


def count_missions(settings: Settings) -> int:
    """Return the total number of persisted missions."""
    with _read_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM missions")
            row = cur.fetchone()
    return int(row[0] if row else 0)


def mission_state_counts(settings: Settings) -> dict[str, int]:
    """Return mission counts grouped by state, excluding internal system missions."""
    with _read_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT state, COUNT(*)
                FROM missions
                WHERE mission_id <> ALL(%s)
                  AND mission_id NOT LIKE 'system-nightshift-%%'
                  AND mission_id NOT LIKE 'system-project-%%'
                GROUP BY state
                """,
                (sorted(SYSTEM_MISSION_IDS),),
            )
            rows = cur.fetchall()

    return {str(row[0]): int(row[1]) for row in rows}


def list_completion_blocked_mission_ids(settings: Settings, limit: int = 200) -> list[str]:
    """Return non-terminal missions whose last chain event is a completion block."""
    with _read_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT mission_id
                FROM missions
                WHERE state NOT IN ('COMPLETE', 'FAILED')
                  AND mission_id <> ALL(%s)
                  AND mission_id NOT LIKE 'system-nightshift-%%'
                  AND mission_id NOT LIKE 'system-project-%%'
                  AND metadata_json ->> 'last_chain_event_type' = %s
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (sorted(SYSTEM_MISSION_IDS), COMPLETION_BLOCKED_EVENT, limit),
            )
            rows = cur.fetchall()

    return [str(row[0]) for row in rows]


def _run_locked_metadata_txn(
    conn: Any,
    mission_id: str,
    updater: Any,
) -> MissionRecord | None:
    from .storage_core import postgres_lock_timeout_ms, postgres_statement_timeout_ms

    with conn.cursor() as cur:
        cur.execute(
            "SELECT set_config('statement_timeout', %s, true), "
            "set_config('lock_timeout', %s, true)",
            (str(postgres_statement_timeout_ms()), str(postgres_lock_timeout_ms())),
        )
        cur.execute(LOCKED_FETCH_MISSION_SQL, (mission_id,))
        row = cur.fetchone()
        if row is None:
            return None

        mission = row_to_mission(row)
        metadata = dict(mission.metadata) if isinstance(mission.metadata, dict) else {}
        updated_metadata = updater(metadata, mission)
        if not isinstance(updated_metadata, dict):
            updated_metadata = metadata

        sanitized_metadata = strip_vault(
            with_project_identity(updated_metadata, mission_id=mission_id)
        )
        cur.execute(
            LOCKED_UPDATE_MISSION_METADATA_SQL,
            (
                safe_pg_json_dumps(sanitized_metadata),
                resolve_project_id(sanitized_metadata, mission_id=mission_id),
                mission_id,
            ),
        )
        updated_row = cur.fetchone()
        return row_to_mission(updated_row) if updated_row is not None else None


def _locked_mission_metadata_update(
    settings: Settings,
    mission_id: str,
    updater: Any,
) -> MissionRecord | None:
    from . import storage_core

    if storage_core._pool is not None:
        with get_connection() as conn:
            with conn.transaction():
                return _run_locked_metadata_txn(conn, mission_id, updater)

    if psycopg is None:
        raise RuntimeError("psycopg dependency is not installed")

    # Fallback when the shared pool is not yet initialized (standalone scripts/tests).
    # prepare_threshold=None keeps this connection PgBouncer-safe.
    conn = psycopg.connect(
        settings.postgres_url,
        autocommit=False,
        prepare_threshold=None,
        connect_timeout=10,
    )
    try:
        with conn:
            return _run_locked_metadata_txn(conn, mission_id, updater)
    finally:
        conn.close()


def merge_mission_metadata_fields(
    settings: Settings,
    mission_id: str,
    updates: dict[str, Any],
) -> MissionRecord | None:
    """Atomically merge operator-owned metadata keys under a row lock."""
    def _merge(metadata: dict[str, Any], _mission: MissionRecord) -> dict[str, Any]:
        merged = dict(metadata)
        merged.update(updates)
        return merged

    return _locked_mission_metadata_update(settings, mission_id, _merge)


def approve_mission_spend_cap(
    settings: Settings, mission_id: str
) -> MissionRecord | None:
    """Atomically approve a recorded completion pause for an existing build."""
    from .mission_flow import append_chain_event

    def approve(metadata: dict[str, Any], mission: MissionRecord) -> dict[str, Any]:
        spend = metadata.get("spend_cap")
        spend = spend if isinstance(spend, dict) else {}
        if spend.get("operator_override") is True and mission.state in {
            MissionState.verified, MissionState.complete,
        }:
            return metadata
        if mission.state != MissionState.verified:
            raise ValueError("Mission is no longer waiting at completion")
        if spend.get("state") != "pause" and metadata.get("spend_cap_hit") is not True:
            raise ValueError("Mission is not paused at the spend cap")
        metadata["spend_cap"] = {
            **spend, "state": "over_cap_continue", "policy": "continue", "operator_override": True,
        }
        metadata["spend_cap_hit"] = False
        append_chain_event(
            metadata,
            event_type="MISSION_SPEND_CAP_APPROVED",
            agent_id="OPERATOR",
            details={"actual_usd": spend.get("actual_usd"), "cap_usd": spend.get("cap_usd")},
        )
        return metadata

    return _locked_mission_metadata_update(settings, mission_id, approve)


def record_partition_result(
    settings: Settings,
    mission_id: str,
    result: dict[str, Any],
) -> MissionRecord | None:
    """Record one scaling partition result and merge when all partitions complete."""
    raw_report = result.get("report")
    partition_result = ScalingPartitionResult(
        partition_id=str(result.get("partition_id", "")),
        instance_index=int(result.get("instance_index", 0)),
        agent_id=str(result.get("agent_id", "")),
        logicnodes=[node for node in result.get("logicnodes", []) if isinstance(node, dict)],
        artifacts=[
            artifact for artifact in result.get("artifacts", []) if isinstance(artifact, dict)
        ],
        report=raw_report if isinstance(raw_report, dict) else {},
        completed_at=str(result.get("completed_at", "")),
    )

    def _update(metadata: dict[str, Any], _mission: MissionRecord) -> dict[str, Any]:
        embed_partition_result(metadata, partition_result)
        metadata["last_partition_result_at"] = partition_result.completed_at
        partition_results = metadata.get("partition_results")
        if isinstance(partition_results, dict):
            metadata["partition_result_count"] = len(partition_results)

        if all_partitions_complete(metadata):
            results: list[ScalingPartitionResult] = []
            for raw in (metadata.get("partition_results") or {}).values():
                if not isinstance(raw, dict):
                    continue
                raw_sub_report = raw.get("report")
                results.append(
                    ScalingPartitionResult(
                        partition_id=str(raw.get("partition_id", "")),
                        instance_index=int(raw.get("instance_index", 0)),
                        agent_id=str(raw.get("agent_id", "")),
                        logicnodes=[
                            node for node in raw.get("logicnodes", []) if isinstance(node, dict)
                        ],
                        artifacts=[
                            artifact
                            for artifact in raw.get("artifacts", [])
                            if isinstance(artifact, dict)
                        ],
                        report=raw_sub_report if isinstance(raw_sub_report, dict) else {},
                        completed_at=str(raw.get("completed_at", "")),
                    )
                )
            merged = merge_partition_results(results)
            metadata["merged_partition_result"] = merged.to_dict()
            metadata["scaling_merge_complete"] = True
            metadata["scaling_completed_at"] = merged.merged_at
        else:
            metadata["scaling_merge_complete"] = False

        return metadata

    return _locked_mission_metadata_update(settings, mission_id, _update)
