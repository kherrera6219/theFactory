from __future__ import annotations

import hashlib
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .settings import Settings

psycopg: Any
try:
    import psycopg as _psycopg

    psycopg = _psycopg
except ModuleNotFoundError:
    psycopg = None


# Fixed advisory-lock id so concurrent orchestrator boots serialize on apply_migrations()
# instead of racing on the schema_migrations primary key.
MIGRATION_ADVISORY_LOCK_ID = 12345678
LOGGER = logging.getLogger(__name__)
_CONCURRENTLY_RE = re.compile(
    r"\bCREATE\s+(?:UNIQUE\s+)?INDEX\s+CONCURRENTLY\b",
    re.IGNORECASE,
)


def _uses_transaction(sql: str) -> bool:
    """Return False when a migration opts out via ``-- notx`` or uses ``CONCURRENTLY``."""
    for raw_line in sql.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("--"):
            if line[2:].strip().lower() == "notx":
                return False
            continue
        break
    return _CONCURRENTLY_RE.search(sql) is None


def _execute_migration_script(cur: Any, script: MigrationScript) -> None:
    cur.execute(script.sql)
    cur.execute(
        """
        INSERT INTO schema_migrations (version, name, checksum)
        VALUES (%s, %s, %s)
        """,
        (script.version, script.name, script.checksum),
    )


def _apply_single_migration(conn: Any, cur: Any, script: MigrationScript) -> None:
    if _uses_transaction(script.sql):
        with conn.transaction():
            _execute_migration_script(cur, script)
    else:
        _execute_migration_script(cur, script)


@dataclass(frozen=True)
class MigrationScript:
    version: str
    name: str
    checksum: str
    sql: str


def _default_connect(settings: Settings) -> Any:
    if psycopg is None:
        raise RuntimeError("psycopg dependency is not installed")
    # Migrations connect via migration_postgres_url (Postgres directly), not
    # through PgBouncer: the session-level advisory lock taken in apply_migrations
    # would not survive transaction-pool backend reassignment. prepare_threshold=None
    # keeps parity with the pooled connection settings.
    raw_timeout = os.getenv("POSTGRES_STATEMENT_TIMEOUT_MS", "30000").strip()
    try:
        statement_timeout_ms = max(1000, int(raw_timeout))
    except ValueError:
        statement_timeout_ms = 30000
    return psycopg.connect(
        settings.migration_postgres_url,
        autocommit=True,
        prepare_threshold=None,
        connect_timeout=10,
        options=f"-c statement_timeout={statement_timeout_ms}",
    )


def _migration_dir() -> Path:
    return Path(__file__).resolve().parent / "migrations"


def _parse_version(path: Path) -> str:
    stem = path.stem
    if not stem.startswith("V"):
        raise RuntimeError(f"invalid migration filename (missing V prefix): {path.name}")
    token = stem[1:].split("_", 1)[0]
    if not token.isdigit():
        raise RuntimeError(f"invalid migration filename version: {path.name}")
    return token


def _load_migrations(migrations_dir: Path) -> list[MigrationScript]:
    scripts: list[MigrationScript] = []
    sorted_paths = sorted(
        migrations_dir.glob("V*.sql"),
        key=lambda p: (int(_parse_version(p)), p.name),
    )
    for path in sorted_paths:
        sql = path.read_text(encoding="utf-8")
        scripts.append(
            MigrationScript(
                version=_parse_version(path),
                name=path.name,
                checksum=hashlib.sha256(sql.encode("utf-8")).hexdigest(),
                sql=sql,
            )
        )
    return scripts


def apply_migrations(
    settings: Settings,
    *,
    connect: Callable[[Settings], Any] | None = None,
    migrations_dir: Path | None = None,
) -> None:
    connector = connect or _default_connect
    directory = migrations_dir or _migration_dir()
    scripts = _load_migrations(directory)

    with connector(settings) as conn:
        with conn.cursor() as cur:
            # Serialize concurrent migration runs. The lock is held for the duration of
            # the migration work and released in the finally block (also released on
            # connection close, but we release explicitly to free it promptly).
            cur.execute("SELECT pg_advisory_lock(%s)", (MIGRATION_ADVISORY_LOCK_ID,))
            try:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS schema_migrations (
                        version TEXT PRIMARY KEY,
                        name TEXT NOT NULL,
                        checksum TEXT NOT NULL,
                        applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    );
                    """
                )
                cur.execute("SELECT version, checksum FROM schema_migrations")
                applied_rows = cur.fetchall() or []
                applied_checksums = {row[0]: row[1] for row in applied_rows}

                for script in scripts:
                    existing_checksum = applied_checksums.get(script.version)
                    if existing_checksum is not None:
                        if existing_checksum != script.checksum:
                            raise RuntimeError(
                                "migration checksum mismatch for "
                                f"version {script.version} ({script.name})"
                            )
                        continue

                    _apply_single_migration(conn, cur, script)
            finally:
                try:
                    cur.execute("SELECT pg_advisory_unlock(%s)", (MIGRATION_ADVISORY_LOCK_ID,))
                except Exception as exc:  # noqa: BLE001
                    LOGGER.warning(
                        "failed to release migration advisory lock %s: %s",
                        MIGRATION_ADVISORY_LOCK_ID,
                        exc,
                    )
