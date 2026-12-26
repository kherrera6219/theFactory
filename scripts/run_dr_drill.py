"""Automated PostgreSQL DR drill: dump, checksum verify, ephemeral restore, audit check."""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, LiteralString
from urllib.parse import urlsplit, urlunsplit

REPO_ROOT = Path(__file__).resolve().parents[1]
ORCH_ROOT = REPO_ROOT / "services" / "orchestrator"
for _path in (str(REPO_ROOT), str(ORCH_ROOT)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

_TEMP_DB_RE = re.compile(r"^thefactory_dr_verify_[0-9a-f]{12}$")

def _validate_temp_db_name(name: str) -> str:
    if not _TEMP_DB_RE.fullmatch(name):
        raise ValueError(f"invalid ephemeral DR database identifier: {name!r}")
    return name

def _replace_db_name(postgres_url: str, db_name: str) -> str:
    safe_db = _validate_temp_db_name(db_name)
    parsed = urlsplit(postgres_url)
    return urlunsplit((parsed.scheme, parsed.netloc, f"/{safe_db}", parsed.query, parsed.fragment))

def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def _run_subprocess(cmd: list[str], *, label: str, timeout: int = 300) -> None:
    proc = subprocess.run(cmd, capture_output=True, check=False, timeout=timeout)  # noqa: S603  # nosec B603
    if proc.returncode != 0:
        stderr = proc.stderr.decode("utf-8", errors="replace").strip()[:500]
        raise RuntimeError(f"{label} failed with exit code {proc.returncode}: {stderr}")

def _build_settings(postgres_url: str) -> Any:
    from orchestrator.settings import load_settings

    return dataclasses.replace(
        load_settings(), postgres_url=postgres_url,
        migration_postgres_url_override=postgres_url, db_pool_min_size=1, db_pool_max_size=2,
    )

def _exec_admin_sql(postgres_url: str, temp_db: str, template: LiteralString) -> None:
    import psycopg
    from orchestrator import storage_core
    from psycopg import sql

    safe_db = _validate_temp_db_name(temp_db)
    opts = storage_core.postgres_connection_options()
    with psycopg.connect(postgres_url, autocommit=True, connect_timeout=10, options=opts) as conn:
        with conn.cursor() as cur:
            cur.execute(sql.SQL(template).format(sql.Identifier(safe_db)))

def _create_temp_database(postgres_url: str, temp_db: str) -> None:
    _exec_admin_sql(postgres_url, temp_db, "CREATE DATABASE {}")

def _drop_temp_database(postgres_url: str, temp_db: str) -> None:
    _exec_admin_sql(postgres_url, temp_db, "DROP DATABASE IF EXISTS {} WITH (FORCE)")

def _seed_canary(settings: Any, *, mission_id: str, project_id: str) -> None:
    from orchestrator import storage_agents, storage_core, storage_missions
    from orchestrator.models import MissionRecord, MissionState

    t0 = datetime.now(UTC)
    t1 = t0 + timedelta(seconds=1)
    storage_core.close_connection_pool()
    storage_core.init_connection_pool(settings)
    try:
        canary = MissionRecord(
            mission_id=mission_id, project_id=project_id,
            prompt="Automated DR drill canary verification mission.",
            state=MissionState.complete, created_at=t0,
            metadata={"source": "dr-drill", "project_id": project_id},
        )
        storage_missions.upsert_mission(settings, canary, source_stream_id=None)
        for idx, step_ts in ((1, t0), (2, t1)):
            storage_agents.create_agent_action_event(
                settings, project_id=project_id, mission_id=mission_id,
                agent_id="AGENT-01-PM", service_name="dr-drill",
                event_type=f"DR_CANARY_STEP_{idx}", status="SUCCESS",
                event_id=f"{mission_id}-evt-{idx}", started_at=step_ts, ended_at=step_ts,
                payload_summary={"drill_step": idx, "mission_id": mission_id},
            )
    finally:
        storage_core.close_connection_pool()

def _dump_database(pg_dump_bin: str, postgres_url: str, dump_path: Path) -> tuple[int, str]:
    cmd = [pg_dump_bin, "--format=plain", "--no-owner", "--no-privileges"]
    cmd += ["--dbname", postgres_url, "--file", str(dump_path)]
    _run_subprocess(cmd, label="pg_dump")
    return dump_path.stat().st_size, _sha256_file(dump_path)

def _restore_database(psql_bin: str, temp_url: str, dump_path: Path) -> None:
    cmd = [psql_bin, "-v", "ON_ERROR_STOP=1", "--dbname", temp_url, "-f", str(dump_path)]
    _run_subprocess(cmd, label="psql restore")

def _verify_restored(temp_settings: Any, *, mission_id: str, project_id: str) -> tuple[bool, bool, int]:
    from orchestrator import audit_events, storage_core, storage_missions

    storage_core.close_connection_pool()
    storage_core.init_connection_pool(temp_settings)
    try:
        mission = storage_missions.fetch_mission(temp_settings, mission_id)
        chain_report = audit_events.verify_audit_chain(temp_settings, project_id=project_id)
        return mission is not None, bool(chain_report.get("valid")), int(chain_report.get("checked_count", 0))
    finally:
        storage_core.close_connection_pool()

def _write_report(report: dict[str, Any], output_path: Path | None) -> None:
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")

def _check_verification(
    errors: list[str], *, mission_exists: bool, audit_chain_valid: bool,
    checked_events: int, rto_seconds: float, max_rto_seconds: float,
) -> None:
    if not mission_exists:
        errors.append("canary mission missing after restore")
    if not audit_chain_valid:
        errors.append("audit hash chain verification failed after restore")
    if checked_events < 2:
        errors.append(f"expected >= 2 canary audit events, found {checked_events}")
    if rto_seconds > max_rto_seconds:
        errors.append(f"rto_seconds {rto_seconds:.4f} exceeded max_rto_seconds {max_rto_seconds:.4f}")

def _execute_drill_steps(
    *, postgres_url: str, temp_db: str, temp_url: str, mission_id: str, project_id: str,
    pg_dump_bin: str, psql_bin: str, keep_temp_db: bool, max_rto_seconds: float, errors: list[str],
) -> tuple[int, str, float, bool, int]:
    from orchestrator import migrations, storage_core

    source_settings, temp_settings = _build_settings(postgres_url), _build_settings(temp_url)
    dump_bytes, dump_sha256, rto_seconds = 0, "", 0.0
    audit_chain_valid, checked_events, temp_db_created = False, 0, False
    try:
        migrations.apply_migrations(source_settings, connect=storage_core.db_connect)
        _seed_canary(source_settings, mission_id=mission_id, project_id=project_id)
        with tempfile.TemporaryDirectory(prefix="thefactory-dr-") as tmpdir:
            dump_path = Path(tmpdir) / f"{temp_db}.sql"
            dump_bytes, dump_sha256 = _dump_database(pg_dump_bin, postgres_url, dump_path)
            if _sha256_file(dump_path) != dump_sha256:
                raise RuntimeError("dump checksum mismatch before restore")
            started = time.monotonic()
            _create_temp_database(postgres_url, temp_db)
            temp_db_created = True
            _restore_database(psql_bin, temp_url, dump_path)
            mission_exists, audit_chain_valid, checked_events = _verify_restored(
                temp_settings, mission_id=mission_id, project_id=project_id
            )
            rto_seconds = round(time.monotonic() - started, 4)
            _check_verification(
                errors, mission_exists=mission_exists, audit_chain_valid=audit_chain_valid,
                checked_events=checked_events, rto_seconds=rto_seconds, max_rto_seconds=max_rto_seconds,
            )
    except Exception as exc:
        errors.append(str(exc))
    finally:
        storage_core.close_connection_pool()
        if temp_db_created and not keep_temp_db:
            try:
                _drop_temp_database(postgres_url, temp_db)
            except Exception as exc:
                errors.append(f"failed to drop temp database {temp_db}: {exc}")
    return dump_bytes, dump_sha256, rto_seconds, audit_chain_valid, checked_events

def run_dr_drill(
    *, postgres_url: str, pg_dump_bin: str = "pg_dump", psql_bin: str = "psql",
    keep_temp_db: bool = False, output_path: Path | None = None, max_rto_seconds: float = 60.0,
) -> dict[str, Any]:
    """Execute one end-to-end PostgreSQL backup/restore and audit-chain DR drill."""
    drill_hex = secrets.token_hex(6)
    temp_db = _validate_temp_db_name(f"thefactory_dr_verify_{drill_hex}")
    canary_mission_id = f"dr-canary-{drill_hex}"
    errors: list[str] = []
    dump_bytes, dump_sha256, rto_seconds, audit_chain_valid, checked_events = 0, "", 0.0, False, 0
    if not postgres_url.strip():
        errors.append("missing postgres URL (--postgres-url, POSTGRES_URL, or MIGRATION_POSTGRES_URL)")
    else:
        dump_bytes, dump_sha256, rto_seconds, audit_chain_valid, checked_events = _execute_drill_steps(
            postgres_url=postgres_url, temp_db=temp_db, temp_url=_replace_db_name(postgres_url, temp_db),
            mission_id=canary_mission_id, project_id=f"project-{canary_mission_id}",
            pg_dump_bin=pg_dump_bin, psql_bin=psql_bin, keep_temp_db=keep_temp_db,
            max_rto_seconds=max_rto_seconds, errors=errors,
        )
    report: dict[str, Any] = {
        "ok": len(errors) == 0, "temp_db": temp_db, "dump_bytes": dump_bytes,
        "dump_sha256": dump_sha256, "rto_seconds": rto_seconds, "max_rto_seconds": max_rto_seconds,
        "canary_mission_id": canary_mission_id, "audit_chain_valid": audit_chain_valid,
        "checked_events": checked_events, "errors": errors,
    }
    _write_report(report, output_path)
    return report

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run an automated PostgreSQL DR restore drill.")
    default_url = os.getenv("POSTGRES_URL", "").strip() or os.getenv("MIGRATION_POSTGRES_URL", "").strip()
    parser.add_argument("--postgres-url", default=default_url)
    parser.add_argument("--pg-dump-bin", default="pg_dump")
    parser.add_argument("--psql-bin", default="psql")
    parser.add_argument("--keep-temp-db", action="store_true", default=False)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--json", action="store_true", default=False)
    parser.add_argument("--max-rto-seconds", type=float, default=60.0)
    return parser.parse_args(argv)

def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    report = run_dr_drill(
        postgres_url=args.postgres_url, pg_dump_bin=args.pg_dump_bin, psql_bin=args.psql_bin,
        keep_temp_db=bool(args.keep_temp_db), output_path=args.output, max_rto_seconds=float(args.max_rto_seconds),
    )
    print(json.dumps(report, indent=2 if not args.json else None, sort_keys=True))
    return 0 if report["ok"] else 1

if __name__ == "__main__":
    raise SystemExit(main())
