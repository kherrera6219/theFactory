"""storage_core.py — Shared DB infrastructure for the orchestrator storage layer.

Provides the psycopg import shim, connection factory, schema migration helper,
and the low-level JSON/datetime helpers used by every domain storage module.

Do not import domain storage modules from here (would create circular imports).
"""
from __future__ import annotations

import json
import logging
import os
import threading
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any, Iterator

try:
    import psycopg
except ModuleNotFoundError:
    psycopg = None  # type: ignore[assignment]

try:
    from psycopg_pool import ConnectionPool
except ModuleNotFoundError:
    ConnectionPool = None  # type: ignore[assignment,misc]

from . import migrations
from .settings import Settings

logger = logging.getLogger(__name__)

_pool: ConnectionPool | None = None
_read_pool: ConnectionPool | None = None
_pool_lock = threading.Lock()


def postgres_statement_timeout_ms() -> int:
    """Return configured Postgres statement_timeout in milliseconds (min 1000)."""
    raw = (
        os.getenv("DB_STATEMENT_TIMEOUT_MS")
        or os.getenv("POSTGRES_STATEMENT_TIMEOUT_MS")
        or "30000"
    ).strip()
    try:
        return max(1000, int(raw))
    except ValueError:
        logger.warning("invalid DB_STATEMENT_TIMEOUT_MS=%r; defaulting to 30000", raw)
        return 30000


def postgres_lock_timeout_ms() -> int:
    """Return configured Postgres lock_timeout in milliseconds (min 500)."""
    raw = os.getenv("DB_LOCK_TIMEOUT_MS", "10000").strip()
    try:
        return max(500, int(raw))
    except ValueError:
        logger.warning("invalid DB_LOCK_TIMEOUT_MS=%r; defaulting to 10000", raw)
        return 10000


def postgres_connection_options() -> str:
    """Return libpq ``options`` string applying statement and lock timeouts."""
    return (
        f"-c statement_timeout={postgres_statement_timeout_ms()} "
        f"-c lock_timeout={postgres_lock_timeout_ms()}"
    )


class PodAssignmentConflictError(Exception):
    def __init__(self, existing_assignment: dict[str, Any]) -> None:
        super().__init__("mission already assigned to a different pod")
        self.existing_assignment = existing_assignment


def db_connect(settings: Settings) -> Any:
    """Open a single, direct connection (no pool).

    Used for schema migrations, which take a session-level advisory lock and so
    require a stable session. Connects via ``migration_postgres_url`` (Postgres
    directly) rather than ``postgres_url`` (PgBouncer): in transaction-pool mode
    the bouncer reassigns the backend and runs DISCARD ALL between statements,
    silently releasing the advisory lock mid-migration. Storage operations use
    the pool via ``get_connection``.
    """
    if psycopg is None:
        raise RuntimeError("psycopg dependency is not installed")
    # prepare_threshold=None disables psycopg's automatic server-side prepared
    # statements, kept for parity with the pooled path.
    return psycopg.connect(
        settings.migration_postgres_url,
        autocommit=True,
        prepare_threshold=None,
        connect_timeout=10,
        options=postgres_connection_options(),
    )


def _pool_connection_kwargs() -> dict[str, Any]:
    """Build psycopg pool connection kwargs that remain PgBouncer-compatible.

    PgBouncer (transaction mode) rejects libpq startup ``options`` such as
    ``-c statement_timeout=...``. Server-side timeouts are enforced via
    ``deploy/postgres/postgresql.conf`` and transaction-local ``set_config()``
    calls. Operators pointing the pool directly at PostgreSQL may opt in via
    ``DB_POOL_STARTUP_OPTIONS=true``.
    """
    kwargs: dict[str, Any] = {"connect_timeout": 10}
    if os.getenv("DB_POOL_STARTUP_OPTIONS", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }:
        kwargs["options"] = postgres_connection_options()
    return kwargs


def _distinct_read_replica_url(settings: Settings) -> str:
    """Return stripped ``postgres_read_url`` when configured and distinct from primary."""
    read_url = str(getattr(settings, "postgres_read_url", "") or "").strip()
    primary_url = str(getattr(settings, "postgres_url", "") or "").strip()
    if not read_url or read_url == primary_url:
        return ""
    return read_url


def _configure_pool_connection(conn: Any) -> None:
    conn.autocommit = True
    # Disable server-side prepared statements so the pool is safe behind
    # PgBouncer transaction pooling (connections are reassigned between
    # transactions and named prepared statements would not persist).
    conn.prepare_threshold = None


def init_connection_pool(settings: Settings) -> ConnectionPool:
    """Initialize the module-level connection pool (and optional read replica pool).

    Thread-safe and idempotent. Connections are configured with ``autocommit=True``
    to preserve the transaction semantics of the previous per-call ``db_connect``
    behavior.
    """
    global _pool, _read_pool
    if _pool is not None:
        return _pool
    with _pool_lock:
        if _pool is not None:
            return _pool
        if ConnectionPool is None:
            raise RuntimeError("psycopg-pool dependency is not installed")

        pool_kwargs = _pool_connection_kwargs()
        _pool = ConnectionPool(
            conninfo=settings.postgres_url,
            min_size=settings.db_pool_min_size,
            max_size=settings.db_pool_max_size,
            max_waiting=20,
            timeout=30,
            kwargs=pool_kwargs,
            configure=_configure_pool_connection,
            open=True,
        )
        read_url = _distinct_read_replica_url(settings)
        if read_url and _read_pool is None:
            _read_pool = ConnectionPool(
                conninfo=read_url,
                min_size=int(getattr(settings, "db_read_pool_min_size", 1)),
                max_size=int(getattr(settings, "db_read_pool_max_size", 10)),
                max_waiting=20,
                timeout=30,
                kwargs=pool_kwargs,
                configure=_configure_pool_connection,
                open=True,
            )
        return _pool


def close_connection_pool() -> None:
    """Close the module-level read-replica and primary connection pools, if open."""
    global _pool, _read_pool
    with _pool_lock:
        read_pool = _read_pool
        primary_pool = _pool
        _read_pool = None
        _pool = None
        try:
            if read_pool is not None:
                read_pool.close()
        finally:
            if primary_pool is not None:
                primary_pool.close()


@contextmanager
def get_connection() -> Iterator[Any]:
    """Borrow a connection from the primary pool for the duration of the block.

    The connection is returned to the pool on block exit. Raises if the pool
    has not been initialized via ``init_connection_pool``.
    """
    if _pool is None:
        raise RuntimeError(
            "connection pool is not initialized; call init_connection_pool() first"
        )
    with _pool.connection() as conn:
        yield conn


@contextmanager
def get_read_connection() -> Iterator[Any]:
    """Borrow a connection from the read-replica pool when open, falling back to primary."""
    pool = _read_pool
    if pool is not None:
        cm = pool.connection()
        try:
            conn = cm.__enter__()
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "read-replica pool connection failed (%s); falling back to primary pool",
                type(exc).__name__,
            )
        else:
            try:
                yield conn
            except BaseException as body_exc:
                if not cm.__exit__(type(body_exc), body_exc, body_exc.__traceback__):
                    raise
            else:
                cm.__exit__(None, None, None)
            return
    with get_connection() as conn:
        yield conn


def ensure_db_schema(settings: Settings) -> None:
    """Apply schema migrations and ensure required system bootstrap rows exist."""
    migrations.apply_migrations(settings, connect=db_connect)

    # 1.1.0 QC: Ensure system mission for global knowledge lake bootstrap
    # This prevents foreign key violations when indexing language docs.
    try:
        from datetime import UTC, datetime

        from .models import MissionRecord, MissionState
        from .storage_missions import upsert_mission

        for m_id, m_name in (
            ('__knowledge_lake__', 'Global Knowledge Lake'),
            ('system-knowledge-lake', 'System Knowledge Lake'),
        ):
            system_mission = MissionRecord(
                mission_id=m_id,
                prompt='System knowledge lake bootstrap mission.',
                state=MissionState.complete,
                created_at=datetime(2026, 1, 1, tzinfo=UTC),
                metadata={'source': 'system', 'name': m_name},
            )
            upsert_mission(settings, system_mission, source_stream_id=None)
    except Exception as e:
        logger.warning("Knowledge lake bootstrap skipped (may already exist): %s", e)


def _to_iso(value: Any) -> str:
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    return str(value)


def _to_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def _json_to_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, str):
        parsed = json.loads(value or "{}")
        return parsed if isinstance(parsed, dict) else {}
    if isinstance(value, dict):
        return value
    return {}


def _json_to_list(value: Any) -> list[Any]:
    if isinstance(value, str):
        parsed = json.loads(value or "[]")
        return parsed if isinstance(parsed, list) else []
    if isinstance(value, list):
        return value
    return []


class FactoryJsonEncoder(json.JSONEncoder):
    """JSON encoder that supports datetime and other pydantic-adjacent types."""

    def default(self, obj: Any) -> Any:
        """Return a JSON-serializable representation for supported objects."""
        if isinstance(obj, datetime):
            return obj.astimezone(UTC).isoformat()
        if hasattr(obj, "model_dump") and callable(obj.model_dump):
            return obj.model_dump()
        return super().default(obj)


def factory_json_dumps(payload: Any) -> str:
    """Consistently dump JSON using the factory encoder."""
    return json.dumps(
        payload,
        cls=FactoryJsonEncoder,
        separators=(",", ":"),
        sort_keys=True
    )



_DIAGNOSTIC_TABLES: tuple[str, ...] = (
    "missions",
    "mission_logicnodes",
    "mission_knowledge",
    "mission_build_artifacts",
    "mission_audit_reports",
    "review_approvals",
    "mission_runtime_qc",
    "mission_testdata_manifests",
    "mission_state_events",
    "agent_runtime_events",
    "agent_action_events",
    "llm_usage_events",
    "projects",
    "project_work_items",
    "project_decisions",
    "project_accepted_versions",
    "project_repo_bindings",
    "project_sprints",
    "project_sprint_items",
    "project_merge_queue",
    "project_epics",
    "project_epic_components",
    "mission_review_batches",
    "project_workflow_recordings",
    "nightshift_project_policies",
    "nightshift_runs",
    "nightshift_proposals",
    "knowledge_packs",
    "knowledge_revisions",
    "knowledge_documents",
    "knowledge_chunks",
    "knowledge_jobs",
    "knowledge_snapshots",
)


_EXACT_COUNT_THRESHOLD = 200_000


def _extract_pool_stats(pool: Any, label: str) -> dict[str, int]:
    if pool is None or not hasattr(pool, "get_stats") or not callable(pool.get_stats):
        return {}
    try:
        stats = pool.get_stats()
        if isinstance(stats, dict):
            return {
                "pool_size": int(stats.get("pool_size", 0)),
                "pool_available": int(stats.get("pool_available", 0)),
                "requests_waiting": int(stats.get("requests_waiting", 0)),
            }
    except Exception as exc:
        logger.debug("failed to read %s db pool stats: %s", label, exc)
    return {}


def _read_pool_info(settings: Settings) -> dict[str, Any]:
    pool_info: dict[str, Any] = {
        "initialized": _pool is not None,
        "min_size": int(getattr(settings, "db_pool_min_size", 2)),
        "max_size": int(getattr(settings, "db_pool_max_size", 10)),
        "read_replica_configured": bool(_distinct_read_replica_url(settings)),
    }
    pool_info.update(_extract_pool_stats(_pool, "primary"))
    if _read_pool is not None:
        read_info: dict[str, Any] = {
            "initialized": True,
            "min_size": int(getattr(settings, "db_read_pool_min_size", 1)),
            "max_size": int(getattr(settings, "db_read_pool_max_size", 10)),
        }
        read_info.update(_extract_pool_stats(_read_pool, "read"))
        pool_info["read_pool"] = read_info
    return pool_info


def _load_default_migration_meta() -> tuple[str, int]:
    try:
        scripts = migrations._load_migrations(migrations._migration_dir())
        if scripts:
            return scripts[-1].version, len(scripts)
    except Exception as exc:
        logger.debug("failed to load migration scripts for diagnostics: %s", exc)
    return "021", 21


def _query_table_diagnostics(
    latest_migration_version: str,
    migration_count: int,
) -> tuple[str, int, dict[str, int]]:
    table_counts: dict[str, int] = {name: 0 for name in _DIAGNOSTIC_TABLES}
    try:
        with get_read_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT version, COUNT(*) OVER () AS total_count
                    FROM schema_migrations
                    ORDER BY version DESC
                    LIMIT 1
                    """
                )
                mig_row = cur.fetchone()
                if mig_row:
                    latest_migration_version = str(mig_row[0])
                    migration_count = int(mig_row[1])

                cur.execute(
                    """
                    SELECT relname, reltuples::bigint
                    FROM pg_class
                    WHERE relname = ANY(%s)
                    """,
                    (list(_DIAGNOSTIC_TABLES),),
                )
                estimates: dict[str, int] = {
                    str(row[0]): int(row[1])
                    for row in (cur.fetchall() or [])
                    if row and len(row) >= 2
                }
                for name in _DIAGNOSTIC_TABLES:
                    if name not in estimates:
                        continue
                    estimate = estimates[name]
                    if estimate < _EXACT_COUNT_THRESHOLD:
                        # Table names come from the fixed _DIAGNOSTIC_TABLES allowlist.
                        cur.execute(f"SELECT COUNT(*) FROM {name}")  # noqa: S608  # nosec B608
                        count_row = cur.fetchone()
                        table_counts[name] = int(count_row[0]) if count_row else 0
                    else:
                        table_counts[name] = estimate
    except Exception as exc:
        logger.debug("failed to query table row counts for diagnostics: %s", exc)
    return latest_migration_version, migration_count, table_counts


def get_database_diagnostics(settings: Settings) -> dict[str, Any]:
    """Return non-sensitive PostgreSQL schema, pool, and table row-count diagnostics."""
    pool_info = _read_pool_info(settings)
    latest_migration_version, migration_count = _load_default_migration_meta()
    latest_migration_version, migration_count, table_counts = _query_table_diagnostics(
        latest_migration_version, migration_count
    )
    return {
        "pool": pool_info,
        "latest_migration_version": latest_migration_version,
        "migration_count": migration_count,
        "table_counts": table_counts,
        "retention_days_default": 90,
    }


def _strip_nul_chars(value: Any) -> Any:
    """Recursively strip actual NUL bytes (``\\x00``) before JSON serialization.

    PostgreSQL ``jsonb`` rejects encoded NUL bytes (``\\u0000``), but calling
    ``.replace("\\\\u0000", "")`` on the output of ``json.dumps`` corrupts
    literal ``\\u0000`` inside source regexes (e.g. ``/[\\u0000-\\u001f]/g``
    becomes invalid JSON escape ``\\-``).
    """
    if isinstance(value, str):
        return value.replace("\x00", "") if "\x00" in value else value
    if isinstance(value, dict):
        return {
            _strip_nul_chars(k): _strip_nul_chars(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_strip_nul_chars(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_strip_nul_chars(item) for item in value)
    return value


def safe_pg_json_dumps(value: Any, **kwargs: Any) -> str:
    """Serialize *value* for PostgreSQL ``json``/``jsonb`` without corrupting escapes."""
    return json.dumps(_strip_nul_chars(value), **kwargs)
