"""Phase 2 tests for PITR templates, scheduled DR workflow, and scripts/run_dr_drill.py."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import yaml

from scripts import run_dr_drill

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_pitr_templates_aligned_with_postgres_conf_and_placeholders() -> None:
    pg_conf = (REPO_ROOT / "deploy" / "postgres" / "postgresql.conf").read_text(encoding="utf-8")
    assert "wal_level = replica" in pg_conf

    walg = (REPO_ROOT / "deploy" / "postgres" / "walg-pitr.env.example").read_text(encoding="utf-8")
    pgbackrest = (REPO_ROOT / "deploy" / "postgres" / "pgbackrest.conf.example").read_text(
        encoding="utf-8"
    )

    for text in (walg, pgbackrest):
        assert "wal_level = replica" in text
        assert "archive_command" in text
        assert "restore_command" in text
        assert "CHANGE_ME_" in text
        assert "14" in text

    assert "WALG_COMPRESSION_METHOD=zstd" in walg
    assert "WALG_PG_FULL_BACKUP_RETAIN=14" in walg
    assert "AWS_ENDPOINT=https://" in walg
    assert "WALG_S3_CA_CERT_FILE=" in walg

    assert "compress-type=zst" in pgbackrest
    assert "repo1-retention-full=14" in pgbackrest
    assert "repo1-s3-verify-tls=y" in pgbackrest
    assert "repo1-s3-ca-file=" in pgbackrest


def test_dr_drill_workflow_pinning_and_schedule() -> None:
    wf_path = REPO_ROOT / ".github" / "workflows" / "dr-drill.yml"
    raw = wf_path.read_text(encoding="utf-8")
    data = yaml.safe_load(raw)

    # PyYAML parses top-level `on` key as boolean True under YAML 1.1.
    triggers = data.get("on", data.get(True))
    assert isinstance(triggers, dict)
    assert "schedule" in triggers
    assert triggers["schedule"][0]["cron"] == "0 4 * * 0"
    assert "workflow_dispatch" in triggers
    assert data["permissions"] == {"contents": "read"}

    pg_image = data["jobs"]["dr-drill"]["services"]["postgres"]["image"]
    assert re.fullmatch(r"postgres:16@sha256:[0-9a-f]{64}", pg_image)

    steps = data["jobs"]["dr-drill"]["steps"]
    uses_refs = [step["uses"] for step in steps if "uses" in step]
    assert len(uses_refs) >= 3
    for ref in uses_refs:
        assert re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@[0-9a-f]{40}", ref), ref

    assert any(
        step.get("if") == "always()" and "upload-artifact" in step.get("uses", "")
        for step in steps
    )


def test_validate_temp_db_name_and_url_rewrite() -> None:
    good = "thefactory_dr_verify_0123456789ab"
    assert run_dr_drill._validate_temp_db_name(good) == good
    rewritten = run_dr_drill._replace_db_name("postgresql://u:p@localhost:5432/ulr?sslmode=disable", good)
    assert rewritten == f"postgresql://u:p@localhost:5432/{good}?sslmode=disable"

    with pytest.raises(ValueError, match="invalid ephemeral DR database identifier"):
        run_dr_drill._validate_temp_db_name("ulr; DROP DATABASE postgres;--")


def _install_common_mocks(
    monkeypatch: pytest.MonkeyPatch,
    *,
    dump_payload: bytes = b"-- sql dump\n",
    mission_exists: bool = True,
    chain_valid: bool = True,
    checked_count: int = 2,
    checksum_override: list[str] | None = None,
) -> dict[str, list[str]]:
    import orchestrator.audit_events as audit_events
    import orchestrator.migrations as migrations
    import orchestrator.storage_agents as storage_agents
    import orchestrator.storage_core as storage_core
    import orchestrator.storage_missions as storage_missions

    events: dict[str, list[str]] = {"created": [], "dropped": [], "commands": []}

    monkeypatch.setattr(run_dr_drill, "_build_settings", lambda url: SimpleNamespace(postgres_url=url))
    monkeypatch.setattr(migrations, "apply_migrations", lambda settings, connect=None: None)
    monkeypatch.setattr(storage_core, "init_connection_pool", lambda settings: None)
    monkeypatch.setattr(storage_core, "close_connection_pool", lambda: None)
    monkeypatch.setattr(storage_missions, "upsert_mission", lambda *args, **kwargs: None)
    monkeypatch.setattr(storage_agents, "create_agent_action_event", lambda *args, **kwargs: {})
    monkeypatch.setattr(
        storage_missions,
        "fetch_mission",
        lambda settings, mission_id: object() if mission_exists else None,
    )
    monkeypatch.setattr(
        audit_events,
        "verify_audit_chain",
        lambda settings, project_id=None: {
            "valid": chain_valid,
            "checked_count": checked_count,
            "broken_events": [] if chain_valid else [{"reason": "event_digest_mismatch"}],
        },
    )

    def fake_create(url: str, temp_db: str) -> None:
        events["created"].append(temp_db)

    def fake_drop(url: str, temp_db: str) -> None:
        events["dropped"].append(temp_db)

    def fake_run(cmd: list[str], capture_output: bool, check: bool, timeout: int) -> MagicMock:
        events["commands"].append(cmd[0])
        if "--file" in cmd:
            out_path = Path(cmd[cmd.index("--file") + 1])
            out_path.write_bytes(dump_payload)
        return MagicMock(returncode=0, stderr=b"")

    monkeypatch.setattr(run_dr_drill, "_create_temp_database", fake_create)
    monkeypatch.setattr(run_dr_drill, "_drop_temp_database", fake_drop)
    monkeypatch.setattr(
        run_dr_drill,
        "_verify_audit_protections",
        lambda _url: {
            "valid": True,
            "tables_checked": list(run_dr_drill._AUDIT_TABLES),
            "triggers_missing": [],
            "privilege_issues": [],
        },
    )
    monkeypatch.setattr(run_dr_drill.subprocess, "run", fake_run)

    if checksum_override is not None:
        seq = iter(checksum_override)
        monkeypatch.setattr(run_dr_drill, "_sha256_file", lambda _path: next(seq))

    return events


def test_run_dr_drill_happy_path_and_cli_json(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    payload = b"-- mock postgres dump\n"
    events = _install_common_mocks(monkeypatch, dump_payload=payload)
    out_file = tmp_path / "reports" / "dr-drill-report.json"

    exit_code = run_dr_drill.main(
        [
            "--postgres-url",
            "postgresql://postgres:pw@127.0.0.1:5432/ulr",
            "--seed-canary",
            "--json",
            "--output",
            str(out_file),
            "--max-rto-seconds",
            "60",
        ]
    )

    assert exit_code == 0
    stdout_report = json.loads(capsys.readouterr().out)
    file_report = json.loads(out_file.read_text(encoding="utf-8"))
    assert stdout_report == file_report
    assert file_report["ok"] is True
    assert file_report["audit_chain_valid"] is True
    assert file_report["checked_events"] == 2
    assert file_report["dump_bytes"] == len(payload)
    assert file_report["dump_sha256"] == hashlib.sha256(payload).hexdigest()
    assert file_report["errors"] == []
    assert file_report["canary_mission_id"].startswith("dr-canary-")
    assert events["created"] == [file_report["temp_db"]]
    assert events["dropped"] == [file_report["temp_db"]]


def test_run_dr_drill_checksum_mismatch_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    events = _install_common_mocks(monkeypatch, checksum_override=["aaa", "bbb"])

    report = run_dr_drill.run_dr_drill(postgres_url="postgresql://postgres:pw@127.0.0.1:5432/ulr")

    assert report["ok"] is False
    assert any("checksum mismatch" in err for err in report["errors"])
    assert events["created"] == []
    assert events["dropped"] == []


def test_run_dr_drill_tampered_chain_fails_and_cleans_up(monkeypatch: pytest.MonkeyPatch) -> None:
    events = _install_common_mocks(monkeypatch, chain_valid=False, checked_count=1, mission_exists=False)

    report = run_dr_drill.run_dr_drill(
        postgres_url="postgresql://postgres:pw@127.0.0.1:5432/ulr",
        seed_canary=True,
    )

    assert report["ok"] is False
    assert report["audit_chain_valid"] is False
    assert any("canary mission missing" in err for err in report["errors"])
    assert any("audit hash chain" in err for err in report["errors"])
    assert any("expected >= 2" in err for err in report["errors"])
    assert events["created"] == events["dropped"] == [report["temp_db"]]


def test_run_dr_drill_rto_exceeded_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    events = _install_common_mocks(monkeypatch)
    ticks = iter([100.0, 175.5])
    monkeypatch.setattr(run_dr_drill.time, "monotonic", lambda: next(ticks))

    report = run_dr_drill.run_dr_drill(
        postgres_url="postgresql://postgres:pw@127.0.0.1:5432/ulr",
        max_rto_seconds=60.0,
    )

    assert report["ok"] is False
    assert report["rto_seconds"] == 75.5
    assert any("exceeded max_rto_seconds" in err for err in report["errors"])
    assert events["dropped"] == [report["temp_db"]]


def test_run_dr_drill_keep_temp_db_skips_drop(monkeypatch: pytest.MonkeyPatch) -> None:
    events = _install_common_mocks(monkeypatch)

    report = run_dr_drill.run_dr_drill(
        postgres_url="postgresql://postgres:pw@127.0.0.1:5432/ulr",
        keep_temp_db=True,
    )

    assert report["ok"] is True
    assert events["created"] == [report["temp_db"]]
    assert events["dropped"] == []


def test_run_dr_drill_missing_url_and_subprocess_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    missing = run_dr_drill.run_dr_drill(postgres_url="   ")
    assert missing["ok"] is False
    assert any("missing postgres URL" in err for err in missing["errors"])

    _install_common_mocks(monkeypatch)
    monkeypatch.setattr(
        run_dr_drill.subprocess,
        "run",
        lambda *args, **kwargs: MagicMock(returncode=2, stderr=b"boom"),
    )
    failed = run_dr_drill.run_dr_drill(postgres_url="postgresql://postgres:pw@127.0.0.1:5432/ulr")
    assert failed["ok"] is False
    assert any("exit code 2" in err for err in failed["errors"])


def test_run_dr_drill_drop_failure_recorded_and_helpers_exercised(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_common_mocks(monkeypatch)
    monkeypatch.setattr(
        run_dr_drill,
        "_drop_temp_database",
        lambda _url, _db: (_ for _ in ()).throw(RuntimeError("drop denied")),
    )
    report = run_dr_drill.run_dr_drill(postgres_url="postgresql://postgres:pw@127.0.0.1:5432/ulr")
    assert report["ok"] is False
    assert any("failed to drop temp database" in err for err in report["errors"])


def test_create_and_drop_temp_database_sql_execution(monkeypatch: pytest.MonkeyPatch) -> None:
    import psycopg

    executed: list[str] = []
    fake_cursor = MagicMock()
    fake_cursor.__enter__.return_value = fake_cursor
    fake_cursor.__exit__.return_value = False
    fake_cursor.execute.side_effect = lambda query: executed.append(repr(query))

    fake_conn = MagicMock()
    fake_conn.__enter__.return_value = fake_conn
    fake_conn.__exit__.return_value = False
    fake_conn.cursor.return_value = fake_cursor

    monkeypatch.setattr(psycopg, "connect", lambda *args, **kwargs: fake_conn)

    temp_db = "thefactory_dr_verify_abcdef012345"
    run_dr_drill._create_temp_database("postgresql://postgres:pw@127.0.0.1:5432/ulr", temp_db)
    run_dr_drill._drop_temp_database("postgresql://postgres:pw@127.0.0.1:5432/ulr", temp_db)

    assert len(executed) == 2
    assert "CREATE DATABASE" in executed[0]
    assert temp_db in executed[0]
    assert "DROP DATABASE IF EXISTS" in executed[1]
    assert "WITH (FORCE)" in executed[1]


def test_build_settings_overrides_postgres_urls(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = run_dr_drill._build_settings("postgresql://postgres:pw@127.0.0.1:5432/ulr")
    assert settings.postgres_url == "postgresql://postgres:pw@127.0.0.1:5432/ulr"
    assert settings.migration_postgres_url == "postgresql://postgres:pw@127.0.0.1:5432/ulr"
    assert settings.db_pool_min_size == 1
    assert settings.db_pool_max_size == 2
