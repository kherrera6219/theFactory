"""Phase 2 remediation tests for backup_full_stack, run_dr_drill, and atomic WAL archiving."""

from __future__ import annotations

import hashlib
import io
import json
import tarfile
import urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from scripts import backup_full_stack, run_dr_drill

REPO_ROOT = Path(__file__).resolve().parents[2]


class _FakeHTTPResponse:
    def __init__(self, body: bytes) -> None:
        self._stream = io.BytesIO(body)

    def read(self, size: int = -1) -> bytes:
        return self._stream.read(size)

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, *args: object) -> bool:
        return False


# ---------------------------------------------------------------------------
# H-21: scripts/backup_full_stack.py
# ---------------------------------------------------------------------------


def test_postgres_command_uses_env_vars_and_no_hardcoded_defaults(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    compose = REPO_ROOT / "deploy" / "docker-compose.yaml"
    monkeypatch.delenv("POSTGRES_USER", raising=False)
    monkeypatch.delenv("POSTGRES_DB", raising=False)

    plan_unset = backup_full_stack.build_backup_plan(
        output_dir=tmp_path, compose_file=compose, timestamp="20261231_000000"
    )
    pg_unset = next(s for s in plan_unset if s.name == "postgres")
    assert pg_unset.command is not None
    joined_unset = " ".join(pg_unset.command)
    assert "POSTGRES_USER" in joined_unset and "POSTGRES_DB" in joined_unset
    assert "-U postgres" not in joined_unset
    assert "-d ulr" not in joined_unset

    monkeypatch.setenv("POSTGRES_USER", "factory_backup")
    monkeypatch.setenv("POSTGRES_DB", "factory_prod")
    plan_set = backup_full_stack.build_backup_plan(
        output_dir=tmp_path, compose_file=compose, timestamp="20261231_000000"
    )
    pg_set = next(s for s in plan_set if s.name == "postgres")
    assert pg_set.command is not None
    assert pg_set.command[-4:] == ["-U", "factory_backup", "-d", "factory_prod"]


def test_redis_auth_forwarded_without_cli_leak_and_tls_flags(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    compose = REPO_ROOT / "deploy" / "docker-compose.yaml"
    secret = "s3cr3t-redis-token"
    monkeypatch.setenv("REDIS_PASSWORD", secret)
    monkeypatch.delenv("REDISCLI_AUTH", raising=False)
    monkeypatch.setenv("REDIS_URL", "rediss://redis:6379/0")
    monkeypatch.setenv("REDIS_TLS_CACERT", "/run/redis-certs/ca.crt")
    monkeypatch.setenv("REDIS_TLS_CERT", "/run/redis-certs/client.crt")
    monkeypatch.setenv("REDIS_TLS_KEY", "/run/redis-certs/client.key")

    plan = backup_full_stack.build_backup_plan(
        output_dir=tmp_path, compose_file=compose, timestamp="20261231_000000"
    )
    redis_step = next(s for s in plan if s.name == "redis")
    assert redis_step.command is not None
    assert secret not in " ".join(redis_step.command)
    assert "REDISCLI_AUTH" in redis_step.env_forward
    assert "-e" in redis_step.command and "REDISCLI_AUTH" in redis_step.command
    for flag in ("--tls", "--cacert", "/run/redis-certs/ca.crt", "--cert", "--key"):
        assert flag in redis_step.command

    env = backup_full_stack._build_subprocess_env(redis_step)
    assert env["REDISCLI_AUTH"] == secret


def test_qdrant_snapshot_downloads_binary_and_handles_failures(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("QDRANT_API_KEY", "qdrant-secret")
    snap_bytes = b"\x1f\x8bBINARY_SNAPSHOT_DATA_12345"
    seen_requests: list[tuple[str, str, dict[str, str]]] = []

    def fake_urlopen(req: object, timeout: int = 0) -> _FakeHTTPResponse:
        url = req.full_url  # type: ignore[attr-defined]
        method = req.get_method()  # type: ignore[attr-defined]
        headers = {k.lower(): v for k, v in req.header_items()}  # type: ignore[attr-defined]
        seen_requests.append((method, url, headers))
        if method == "POST":
            return _FakeHTTPResponse(
                json.dumps({"result": {"name": "col-2026-12-31.snapshot"}}).encode("utf-8")
            )
        return _FakeHTTPResponse(snap_bytes)

    monkeypatch.setattr(backup_full_stack.urllib.request, "urlopen", fake_urlopen)
    step = backup_full_stack.BackupStep(
        name="qdrant_snapshot",
        kind="qdrant_snapshot",
        artifact_name="qdrant_ts.snapshot",
        metadata={"url": "http://qdrant.local:6333", "collection": "mission_knowledge"},
    )
    dest = tmp_path / step.artifact_name
    res = backup_full_stack._backup_qdrant_snapshot(step, dest)

    assert res["status"] == "ok"
    assert res["snapshot_name"] == "col-2026-12-31.snapshot"
    assert res["sha256"] == hashlib.sha256(snap_bytes).hexdigest()
    assert dest.read_bytes() == snap_bytes
    assert seen_requests[0][0] == "POST"
    assert seen_requests[1][0] == "GET"
    assert seen_requests[1][1].endswith("/collections/mission_knowledge/snapshots/col-2026-12-31.snapshot")
    assert seen_requests[1][2]["api-key"] == "qdrant-secret"

    # Empty download fails and cleans up partial file.
    def fake_empty(req: object, timeout: int = 0) -> _FakeHTTPResponse:
        if req.get_method() == "POST":  # type: ignore[attr-defined]
            return _FakeHTTPResponse(json.dumps({"result": {"name": "empty.snapshot"}}).encode("utf-8"))
        return _FakeHTTPResponse(b"")

    monkeypatch.setattr(backup_full_stack.urllib.request, "urlopen", fake_empty)
    empty_dest = tmp_path / "empty.snapshot"
    empty_res = backup_full_stack._backup_qdrant_snapshot(step, empty_dest)
    assert empty_res["status"] == "error"
    assert not empty_dest.exists()

    # Path traversal in returned snapshot name is rejected.
    def fake_traversal(req: object, timeout: int = 0) -> _FakeHTTPResponse:
        return _FakeHTTPResponse(json.dumps({"result": {"name": "../../etc/passwd"}}).encode("utf-8"))

    monkeypatch.setattr(backup_full_stack.urllib.request, "urlopen", fake_traversal)
    trav_res = backup_full_stack._backup_qdrant_snapshot(step, tmp_path / "trav.snapshot")
    assert trav_res["status"] == "error"

    # HTTP error during download fails clearly.
    def fake_http_err(req: object, timeout: int = 0) -> _FakeHTTPResponse:
        if req.get_method() == "POST":  # type: ignore[attr-defined]
            return _FakeHTTPResponse(json.dumps({"result": {"name": "ok.snapshot"}}).encode("utf-8"))
        raise urllib.error.URLError("connection reset")

    monkeypatch.setattr(backup_full_stack.urllib.request, "urlopen", fake_http_err)
    err_res = backup_full_stack._backup_qdrant_snapshot(step, tmp_path / "err.snapshot")
    assert err_res["status"] == "error" and "connection reset" in err_res["error"]


def test_neo4j_dump_apoc_and_cypher_json_modes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    compose = REPO_ROOT / "deploy" / "docker-compose.yaml"
    plan_dump = backup_full_stack.build_backup_plan(
        output_dir=tmp_path, compose_file=compose, timestamp="ts", neo4j_mode="dump"
    )
    neo_dump = next(s for s in plan_dump if s.name == "neo4j_export")
    assert neo_dump.command is not None
    assert "neo4j-admin" in neo_dump.command and "dump" in neo_dump.command
    assert "count(n)" not in " ".join(neo_dump.command)

    monkeypatch.setenv("NEO4J_USERNAME", "neo4j")
    monkeypatch.setenv("NEO4J_PASSWORD", "neo-secret")
    plan_apoc = backup_full_stack.build_backup_plan(
        output_dir=tmp_path, compose_file=compose, timestamp="ts", neo4j_mode="apoc_json"
    )
    neo_apoc = next(s for s in plan_apoc if s.name == "neo4j_export")
    assert neo_apoc.command is not None
    assert "apoc.export.json.all" in " ".join(neo_apoc.command)
    assert "neo-secret" not in " ".join(neo_apoc.command)
    assert "NEO4J_PASSWORD" in neo_apoc.env_forward

    with pytest.raises(ValueError, match="unsupported neo4j backup mode"):
        backup_full_stack.build_backup_plan(
            output_dir=tmp_path, compose_file=compose, timestamp="ts", neo4j_mode="count_only"
        )

    def fake_cypher(req: object, timeout: int = 0) -> _FakeHTTPResponse:
        headers = {k.lower(): v for k, v in req.header_items()}  # type: ignore[attr-defined]
        assert headers["authorization"].startswith("Basic ")
        body = {
            "errors": [],
            "results": [
                {"data": [{"row": ["n1", ["Mission"], {"id": "m1"}]}]},
                {"data": [{"row": ["r1", "USES", "n1", "n2", {}]}]},
            ],
        }
        return _FakeHTTPResponse(json.dumps(body).encode("utf-8"))

    monkeypatch.setattr(backup_full_stack.urllib.request, "urlopen", fake_cypher)
    step = backup_full_stack.BackupStep(
        name="neo4j_export",
        kind="neo4j_cypher_json",
        artifact_name="neo4j_ts.json",
        metadata={"mode": "cypher_json", "database": "neo4j", "url": "http://neo4j.local:7474"},
    )
    dest = tmp_path / step.artifact_name
    res = backup_full_stack._backup_neo4j_cypher_json(step, dest)
    assert res["status"] == "ok"
    assert res["node_count"] == 1
    assert res["relationship_count"] == 1
    saved = json.loads(dest.read_text(encoding="utf-8"))
    assert saved["schema_version"] == "neo4j_cypher_export.v1"
    assert len(saved["nodes"]) == 1 and len(saved["relationships"]) == 1

    # Cypher error fails explicitly.
    monkeypatch.setattr(
        backup_full_stack.urllib.request,
        "urlopen",
        lambda req, timeout=0: _FakeHTTPResponse(json.dumps({"errors": [{"message": "boom"}]}).encode("utf-8")),
    )
    err_res = backup_full_stack._backup_neo4j_cypher_json(step, tmp_path / "neo4j_err.json")
    assert err_res["status"] == "error" and "neo4j_cypher_errors" in err_res["error"]


def test_milvus_export_paginates_schema_and_vectors_and_fails_on_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("MILVUS_TOKEN", "milvus-tok")
    first_page = [{"id": i, "vec": [0.1, 0.2]} for i in range(1000)]
    second_page = [{"id": 1000, "vec": [0.3, 0.4]}]

    def fake_milvus(req: object, timeout: int = 0) -> _FakeHTTPResponse:
        url = req.full_url  # type: ignore[attr-defined]
        payload = json.loads(req.data.decode("utf-8"))  # type: ignore[attr-defined]
        if url.endswith("/collections/list"):
            return _FakeHTTPResponse(json.dumps({"code": 0, "data": ["kb_vectors"]}).encode("utf-8"))
        if url.endswith("/collections/describe"):
            return _FakeHTTPResponse(
                json.dumps({"code": 0, "data": {"collectionName": "kb_vectors", "fields": []}}).encode("utf-8")
            )
        if url.endswith("/entities/query"):
            rows = first_page if payload["offset"] == 0 else second_page
            return _FakeHTTPResponse(json.dumps({"code": 0, "data": rows}).encode("utf-8"))
        raise AssertionError(f"unexpected URL {url}")

    monkeypatch.setattr(backup_full_stack.urllib.request, "urlopen", fake_milvus)
    step = backup_full_stack.BackupStep(
        name="milvus_export",
        kind="milvus_export",
        artifact_name="milvus_ts.json",
        metadata={"url": "http://milvus.local:19530", "db_name": "default"},
    )
    dest = tmp_path / step.artifact_name
    res = backup_full_stack._backup_milvus_export(step, dest)
    assert res["status"] == "ok"
    assert res["collection_count"] == 1
    assert res["entity_count"] == 1001
    exported = json.loads(dest.read_text(encoding="utf-8"))
    assert exported["collections"][0]["name"] == "kb_vectors"
    assert len(exported["collections"][0]["entities"]) == 1001

    # Non-zero code from Milvus fails instead of writing stub.
    monkeypatch.setattr(
        backup_full_stack.urllib.request,
        "urlopen",
        lambda req, timeout=0: _FakeHTTPResponse(
            json.dumps({"code": 100, "message": "unavailable"}).encode("utf-8")
        ),
    )
    err_res = backup_full_stack._backup_milvus_export(step, tmp_path / "milvus_err.json")
    assert err_res["status"] == "error" and "milvus error code 100" in err_res["error"]


def test_local_artifact_store_and_repo_mirrors_archived_and_empty_cmd_errors(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    delivery_dir = tmp_path / "deliveries"
    artifact_store = delivery_dir / ".artifact-store"
    artifact_store.mkdir(parents=True)
    (artifact_store / "obj.bin").write_bytes(b"artifact-bytes")

    mirrors_dir = tmp_path / "repo-mirrors"
    mirrors_dir.mkdir(parents=True)
    (mirrors_dir / "proj.git").mkdir()
    (mirrors_dir / "proj.git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")

    out_dir = tmp_path / "backups"
    out_dir.mkdir()
    plan = backup_full_stack.build_backup_plan(
        output_dir=out_dir,
        compose_file=REPO_ROOT / "deploy" / "docker-compose.yaml",
        timestamp="ts",
        delivery_dir=delivery_dir,
        repo_mirrors_dir=mirrors_dir,
    )
    by_name = {s.name: s for s in plan}
    assert "artifact_store_archive" in by_name
    assert "repo_mirrors_archive" in by_name

    art_res = backup_full_stack._execute_step(by_name["artifact_store_archive"], out_dir / "art.tar.gz")
    mir_res = backup_full_stack._execute_step(by_name["repo_mirrors_archive"], out_dir / "mir.tar.gz")
    assert art_res["status"] == "ok" and len(art_res["sha256"]) == 64
    assert mir_res["status"] == "ok" and len(mir_res["sha256"]) == 64
    with tarfile.open(out_dir / "art.tar.gz", "r:gz") as tar:
        assert any("obj.bin" in m for m in tar.getnames())

    # Empty stdout command step must error instead of creating 0-byte backup.
    monkeypatch.setattr(
        backup_full_stack.subprocess,
        "run",
        lambda *args, **kwargs: MagicMock(returncode=0, stdout=b"", stderr=b""),
    )
    empty_cmd = backup_full_stack.BackupStep(
        name="postgres", kind="command", artifact_name="pg.sql", command=["echo"]
    )
    empty_res = backup_full_stack._execute_command_step(empty_cmd, out_dir / "pg.sql")
    assert empty_res == {"status": "error", "error": "empty_backup_artifact"}

    # Missing MILVUS_BACKUP_CMD uses REST export; setting it switches to command step.
    plan_cmd = backup_full_stack.build_backup_plan(
        output_dir=out_dir,
        compose_file=REPO_ROOT / "deploy" / "docker-compose.yaml",
        timestamp="ts",
        milvus_backup_cmd=["milvus-backup", "create"],
    )
    milvus_step = next(s for s in plan_cmd if s.name == "milvus_export")
    assert milvus_step.kind == "command"
    assert milvus_step.command == ["milvus-backup", "create"]


def test_backup_main_cli_dry_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rc = backup_full_stack.main(["--output-dir", str(tmp_path / "b"), "--dry-run"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["dry_run"] is True
    names = {s["name"] for s in payload["steps"]}
    assert {"artifact_store_archive", "repo_mirrors_archive", "qdrant_snapshot", "milvus_export"} <= names


def test_backup_execute_manifest_and_edge_branches(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    compose = REPO_ROOT / "deploy" / "docker-compose.yaml"
    monkeypatch.setenv("REPO_MIRRORS_DIR", str(tmp_path / "env-mirrors"))
    plan_cypher = backup_full_stack.build_backup_plan(
        output_dir=tmp_path, compose_file=compose, timestamp="ts", neo4j_mode="cypher_json"
    )
    neo = next(s for s in plan_cypher if s.name == "neo4j_export")
    assert neo.kind == "neo4j_cypher_json"
    assert next(s for s in plan_cypher if s.name == "repo_mirrors_archive").source_path == str(
        tmp_path / "env-mirrors"
    )

    monkeypatch.delenv("REPO_MIRRORS_DIR", raising=False)
    monkeypatch.setenv("SANDBOX_WORKSPACE_ROOT", str(tmp_path / "sb"))
    plan_sb = backup_full_stack.build_backup_plan(
        output_dir=tmp_path, compose_file=compose, timestamp="ts"
    )
    assert next(s for s in plan_sb if s.name == "repo_mirrors_archive").source_path == str(
        tmp_path / "sb" / "repo-mirrors"
    )

    # _archive_directory skips missing directory
    assert backup_full_stack._archive_directory(tmp_path / "nope", tmp_path / "nope.tar.gz")["status"] == "skipped"

    # _http_json_request rejects non-object JSON
    monkeypatch.setattr(
        backup_full_stack.urllib.request,
        "urlopen",
        lambda req, timeout=0: _FakeHTTPResponse(b'["not", "a", "dict"]'),
    )
    with pytest.raises(ValueError, match="expected JSON object"):
        backup_full_stack._http_json_request("http://example.local/api")

    # _backup_neo4j_cypher_json incomplete response + network exception
    monkeypatch.setattr(
        backup_full_stack.urllib.request,
        "urlopen",
        lambda req, timeout=0: _FakeHTTPResponse(json.dumps({"errors": [], "results": []}).encode("utf-8")),
    )
    assert backup_full_stack._backup_neo4j_cypher_json(neo, tmp_path / "n1.json")["status"] == "error"
    monkeypatch.setattr(
        backup_full_stack.urllib.request,
        "urlopen",
        lambda req, timeout=0: (_ for _ in ()).throw(urllib.error.URLError("down")),
    )
    assert backup_full_stack._backup_neo4j_cypher_json(neo, tmp_path / "n2.json")["status"] == "error"

    # _export_milvus_collection rejects non-list data
    monkeypatch.setattr(
        backup_full_stack,
        "_milvus_post",
        lambda url, payload, headers: {"code": 0, "data": "bad"} if "query" in url else {"code": 0, "data": {}},
    )
    with pytest.raises(ValueError, match="invalid milvus query payload"):
        backup_full_stack._export_milvus_collection("http://m", "c", db_name="", headers={})

    # _execute_command_step: no_command, error rc, success stdout
    assert backup_full_stack._execute_command_step(
        backup_full_stack.BackupStep(name="x", kind="command", artifact_name="x.bin", command=None),
        tmp_path / "x.bin",
    )["status"] == "skipped"
    monkeypatch.setattr(
        backup_full_stack.subprocess,
        "run",
        lambda *a, **kw: MagicMock(returncode=2, stdout=b"", stderr=b"boom"),
    )
    assert backup_full_stack._execute_command_step(
        backup_full_stack.BackupStep(name="x", kind="command", artifact_name="x.bin", command=["x"]),
        tmp_path / "x.bin",
    )["status"] == "error"

    def _fake_ok_stream(*a: object, **kw: object) -> MagicMock:
        assert "capture_output" not in kw
        kw["stdout"].write(b"ok-bytes")  # type: ignore[union-attr]
        return MagicMock(returncode=0, stderr=b"")

    monkeypatch.setattr(backup_full_stack.subprocess, "run", _fake_ok_stream)
    ok_res = backup_full_stack._execute_command_step(
        backup_full_stack.BackupStep(name="x", kind="command", artifact_name="x.bin", command=["x"]),
        tmp_path / "x.bin",
    )
    assert ok_res["status"] == "ok" and ok_res["size_bytes"] == 8

    # _execute_step routes qdrant/neo4j/milvus handlers
    monkeypatch.setattr(backup_full_stack, "_backup_qdrant_snapshot", lambda s, d: {"status": "ok"})
    monkeypatch.setattr(backup_full_stack, "_backup_neo4j_cypher_json", lambda s, d: {"status": "ok"})
    monkeypatch.setattr(backup_full_stack, "_backup_milvus_export", lambda s, d: {"status": "ok"})
    assert backup_full_stack._execute_step(
        backup_full_stack.BackupStep(name="q", kind="qdrant_snapshot", artifact_name="q"), tmp_path / "q"
    )["status"] == "ok"
    assert backup_full_stack._execute_step(
        backup_full_stack.BackupStep(name="n", kind="neo4j_cypher_json", artifact_name="n"), tmp_path / "n"
    )["status"] == "ok"
    assert backup_full_stack._execute_step(
        backup_full_stack.BackupStep(name="m", kind="milvus_export", artifact_name="m"), tmp_path / "m"
    )["status"] == "ok"

    # Full run_backup(execute=True) writes manifest + manifest_sha256
    monkeypatch.setenv("APPDATA", str(tmp_path / "no_appdata"))
    out_dir = tmp_path / "exec_out"
    manifest = backup_full_stack.run_backup(
        output_dir=out_dir,
        compose_file=compose,
        execute=True,
        timestamp="20261231_010203",
        neo4j_mode="cypher_json",
    )
    manifest_path = out_dir / manifest["manifest_file"]
    assert manifest_path.is_file()
    assert len(manifest["manifest_sha256"]) == 64


# ---------------------------------------------------------------------------
# H-22: scripts/run_dr_drill.py
# ---------------------------------------------------------------------------


def _mock_dr_env(
    monkeypatch: pytest.MonkeyPatch,
    *,
    dump_payload: bytes = b"-- sql dump\n",
    protections: dict[str, object] | None = None,
    chain_valid: bool = True,
    checked_count: int = 0,
    mission_exists: bool = True,
) -> dict[str, list[str]]:
    import orchestrator.audit_events as audit_events
    import orchestrator.migrations as migrations
    import orchestrator.storage_agents as storage_agents
    import orchestrator.storage_core as storage_core
    import orchestrator.storage_missions as storage_missions

    calls: dict[str, list[str]] = {"migrated": [], "seeded": [], "pg_dump_cmd": [], "created": [], "dropped": []}
    monkeypatch.setattr(run_dr_drill, "_build_settings", lambda url: SimpleNamespace(postgres_url=url))
    monkeypatch.setattr(
        migrations, "apply_migrations", lambda *a, **kw: calls["migrated"].append("yes")
    )
    monkeypatch.setattr(storage_core, "init_connection_pool", lambda _s: None)
    monkeypatch.setattr(storage_core, "close_connection_pool", lambda: None)
    monkeypatch.setattr(
        storage_missions, "upsert_mission", lambda *a, **kw: calls["seeded"].append("mission")
    )
    monkeypatch.setattr(
        storage_agents,
        "create_agent_action_event",
        lambda *a, **kw: calls["seeded"].append("event") or {},
    )
    monkeypatch.setattr(
        storage_missions,
        "fetch_mission",
        lambda _s, _m: object() if mission_exists else None,
    )
    monkeypatch.setattr(
        audit_events,
        "verify_audit_chain",
        lambda _s, project_id=None: {"valid": chain_valid, "checked_count": checked_count},
    )
    default_prot = {
        "valid": True,
        "tables_checked": list(run_dr_drill._AUDIT_TABLES),
        "triggers_missing": [],
        "privilege_issues": [],
    }
    monkeypatch.setattr(
        run_dr_drill, "_verify_audit_protections", lambda _url: protections or default_prot
    )
    monkeypatch.setattr(
        run_dr_drill, "_create_temp_database", lambda _u, db: calls["created"].append(db)
    )
    monkeypatch.setattr(
        run_dr_drill, "_drop_temp_database", lambda _u, db: calls["dropped"].append(db)
    )

    def fake_run(cmd: list[str], capture_output: bool, check: bool, timeout: int) -> MagicMock:
        if "--file" in cmd:
            calls["pg_dump_cmd"].extend(cmd)
            Path(cmd[cmd.index("--file") + 1]).write_bytes(dump_payload)
        return MagicMock(returncode=0, stderr=b"")

    monkeypatch.setattr(run_dr_drill.subprocess, "run", fake_run)
    return calls


def test_dr_drill_default_skips_canary_and_preserves_privileges(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _mock_dr_env(monkeypatch)
    report = run_dr_drill.run_dr_drill(postgres_url="postgresql://postgres:pw@127.0.0.1:5432/ulr")

    assert report["ok"] is True
    assert report["canary_seeded"] is False
    assert report["canary_status"] == "skipped"
    assert report["canary_mission_id"] is None
    assert calls["migrated"] == []
    assert calls["seeded"] == []
    assert "--no-owner" not in calls["pg_dump_cmd"]
    assert "--no-privileges" not in calls["pg_dump_cmd"]
    assert calls["created"] == calls["dropped"] == [report["temp_db"]]


@pytest.mark.parametrize(
    ("env_name", "env_val", "url"),
    [
        ("ENVIRONMENT", "production", "postgresql://u:p@127.0.0.1:5432/ulr"),
        ("APP_ENV", "staging", "postgresql://u:p@127.0.0.1:5432/ulr"),
        ("ENVIRONMENT", "development", "postgresql://u:p@prod-db.internal:5432/ulr"),
        ("ENVIRONMENT", "development", "postgresql://u:p@127.0.0.1:5432/thefactory_staging"),
    ],
)
def test_dr_drill_seed_canary_refuses_protected_targets(
    monkeypatch: pytest.MonkeyPatch, env_name: str, env_val: str, url: str
) -> None:
    for var in ("ENVIRONMENT", "APP_ENV", "DEPLOY_ENV"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv(env_name, env_val)
    calls = _mock_dr_env(monkeypatch)

    report = run_dr_drill.run_dr_drill(postgres_url=url, seed_canary=True)
    assert report["ok"] is False
    assert report["canary_seeded"] is False
    assert report["canary_status"] == "refused"
    assert any("refusing --seed-canary" in err for err in report["errors"])
    assert calls["seeded"] == []
    assert calls["created"] == []


def test_dr_drill_seed_canary_allowed_on_isolated_db(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for var in ("ENVIRONMENT", "APP_ENV", "DEPLOY_ENV"):
        monkeypatch.delenv(var, raising=False)
    calls = _mock_dr_env(monkeypatch, checked_count=2, mission_exists=True)

    rc = run_dr_drill.main(
        ["--postgres-url", "postgresql://postgres:pw@127.0.0.1:5432/ulr_drill", "--seed-canary", "--json"]
    )
    assert rc == 0
    report = json.loads(capsys.readouterr().out)
    assert report["canary_seeded"] is True
    assert report["canary_status"] == "seeded"
    assert report["canary_mission_id"].startswith("dr-canary-")
    assert calls["migrated"] == ["yes"]
    assert calls["seeded"] == ["mission", "event", "event"]


def test_dr_drill_fails_when_audit_protections_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    bad_prot = {
        "valid": False,
        "tables_checked": ["agent_action_events"],
        "triggers_missing": ["agent_action_events"],
        "privilege_issues": ["agent_action_events:DELETE:postgres"],
    }
    _mock_dr_env(monkeypatch, protections=bad_prot)
    report = run_dr_drill.run_dr_drill(postgres_url="postgresql://postgres:pw@127.0.0.1:5432/ulr")
    assert report["ok"] is False
    assert any("V017 immutability triggers" in err for err in report["errors"])
    assert any("V016 audit privilege protections" in err for err in report["errors"])


def test_verify_audit_protections_sql_inspection(monkeypatch: pytest.MonkeyPatch) -> None:
    import psycopg

    fake_cur = MagicMock()
    fake_cur.__enter__.return_value = fake_cur
    fake_cur.__exit__.return_value = False
    # 1st table: protected; 2nd table: default NULL relacl & disabled trigger; 3rd: missing table
    fake_cur.fetchone.side_effect = [
        ("public.agent_action_events", ["postgres=ar/postgres"]),
        ("O",),
        ("public.mission_audit_reports", None),
        ("D",),
        None,
    ]
    fake_cur.fetchall.return_value = []

    fake_conn = MagicMock()
    fake_conn.__enter__.return_value = fake_conn
    fake_conn.__exit__.return_value = False
    fake_conn.cursor.return_value = fake_cur
    monkeypatch.setattr(psycopg, "connect", lambda *args, **kwargs: fake_conn)

    res = run_dr_drill._verify_audit_protections("postgresql://u:p@127.0.0.1:5432/temp")
    assert res["valid"] is False
    assert res["tables_checked"] == ["agent_action_events", "mission_audit_reports"]
    assert res["triggers_missing"] == ["mission_audit_reports"]
    assert res["privilege_issues"] == ["mission_audit_reports:default_acl_missing_revoke"]


# ---------------------------------------------------------------------------
# VM-33: deploy/postgres/postgresql.prod.conf
# ---------------------------------------------------------------------------


def test_postgresql_prod_conf_atomic_wal_archive_command() -> None:
    conf = (REPO_ROOT / "deploy" / "postgres" / "postgresql.prod.conf").read_text(encoding="utf-8")
    assert "archive_mode = on" in conf
    assert "%f.tmp" in conf
    assert "mv /var/lib/postgresql/wal-archive/%f.tmp /var/lib/postgresql/wal-archive/%f" in conf
    assert "rm -f /var/lib/postgresql/wal-archive/%f.tmp" in conf
    assert "pgbackrest" in conf.lower()
    assert "wal-g" in conf.lower()


# ---------------------------------------------------------------------------
# Phase 05: direct transport, GAP-27 host state, consistency, WAL, --encrypt
# ---------------------------------------------------------------------------


def test_backup_direct_transport_emits_zero_docker_commands(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("POSTGRES_USER", "u")
    monkeypatch.setenv("POSTGRES_DB", "d")
    monkeypatch.setenv("REDIS_HOST", "127.0.0.1")
    plan = backup_full_stack.build_backup_plan(
        output_dir=tmp_path,
        compose_file=REPO_ROOT / "deploy" / "docker-compose.yaml",
        timestamp="20270102_000000",
        transport="direct",
        neo4j_mode="dump",
        minio_data_dir=tmp_path / "seaweed",
    )
    for step in plan:
        if step.command:
            assert "docker" not in step.command
            assert "compose" not in step.command
    by_name = {s.name: s for s in plan}
    assert by_name["postgres"].command == ["pg_dump", "-U", "u", "-d", "d"]
    assert by_name["neo4j_export"].command is not None
    assert by_name["neo4j_export"].command[0] == "neo4j-admin"
    assert by_name["redis"].command is not None
    assert by_name["redis"].command[0] == "redis-cli"
    assert by_name["seaweedfs_export"].kind == "archive"


def test_backup_gap27_appdata_host_state_and_explicit_vault_override(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    appdata = tmp_path / "AppData" / "Roaming"
    mc_dir = appdata / "theFactory Mission Control"
    (mc_dir / "vault").mkdir(parents=True)
    for rel in (
        "vault/vault.json",
        "vault/vault-admin-key.dpapi",
        "backend.env",
        "embedded-port.json",
        "bound-repos.json",
    ):
        (mc_dir / rel).write_text("ok", encoding="utf-8")
    monkeypatch.setenv("APPDATA", str(appdata))

    plan = backup_full_stack.build_backup_plan(
        output_dir=tmp_path / "out",
        compose_file=REPO_ROOT / "deploy" / "docker-compose.yaml",
        timestamp="ts",
        transport="direct",
    )
    vault = next(s for s in plan if s.name == "vault_archive")
    assert vault.kind == "host_state_archive"
    assert vault.source_path == str(mc_dir)
    assert vault.metadata is not None
    files_by_rel = {f["relative_path"]: f for f in vault.metadata["files"]}
    assert set(files_by_rel) == {
        "vault/vault.json",
        "vault/vault-admin-key.dpapi",
        "backend.env",
        "embedded-port.json",
        "bound-repos.json",
    }
    assert all(f["exists"] is True for f in files_by_rel.values())
    assert files_by_rel["vault/vault-admin-key.dpapi"]["same_user_dpapi_only"] is True

    # Executing host_state_archive ignores sandbox-workspace/dep-cache noise
    noise = mc_dir / "sandbox-workspace" / "dep-cache" / "skip.bin"
    noise.parent.mkdir(parents=True)
    noise.write_bytes(b"ignore-me")
    out_tar = tmp_path / "vault_state.tar.gz"
    res = backup_full_stack._execute_step(vault, out_tar)
    assert res["status"] == "ok"
    assert res["same_user_dpapi_only"] is True
    assert set(res["files_archived"]) == set(files_by_rel)
    with tarfile.open(out_tar, "r:gz") as tar:
        assert set(tar.getnames()) == set(files_by_rel)

    # Explicit --vault-path overrides %APPDATA% discovery
    override = tmp_path / "custom-vault"
    override.mkdir()
    plan_override = backup_full_stack.build_backup_plan(
        output_dir=tmp_path / "out",
        compose_file=REPO_ROOT / "deploy" / "docker-compose.yaml",
        timestamp="ts",
        vault_path=override,
    )
    assert next(s for s in plan_override if s.name == "vault_archive").source_path == str(override)


def test_backup_consistency_wal_and_encrypt_end_to_end(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import os

    from shared_runtime.backup_encryption import decrypt_file_envelope

    # application_consistent fails closed without --snapshot-epoch
    rc = backup_full_stack.main(
        ["--output-dir", str(tmp_path / "b"), "--consistency", "application_consistent"]
    )
    assert rc == 1

    # WAL archive detected & exported without deleting source files
    wal_dir = tmp_path / "wal"
    wal_dir.mkdir()
    wal_seg = wal_dir / "000000010000000000000001"
    wal_seg.write_bytes(b"WAL-SEGMENT-BYTES")

    ws_dir = tmp_path / "ws"
    ws_dir.mkdir()
    (ws_dir / "hello.txt").write_text("workspace-data", encoding="utf-8")

    # --encrypt fails closed when env var missing
    monkeypatch.delenv("BACKUP_ENCRYPTION_PASSPHRASE", raising=False)
    monkeypatch.delenv("BACKUP_ENCRYPTION_KEK_HEX", raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path / "empty_appdata"))
    with pytest.raises(ValueError, match="BACKUP_ENCRYPTION_PASSPHRASE"):
        backup_full_stack.run_backup(
            output_dir=tmp_path / "enc_fail",
            compose_file=REPO_ROOT / "deploy" / "docker-compose.yaml",
            encrypt=True,
        )

    kek = os.urandom(32)
    monkeypatch.setenv("BACKUP_ENCRYPTION_KEK_HEX", kek.hex())
    def _fake_dump_stream(*a: object, **kw: object) -> MagicMock:
        kw["stdout"].write(b"dump-bytes")  # type: ignore[union-attr]
        return MagicMock(returncode=0, stderr=b"")

    monkeypatch.setattr(backup_full_stack.subprocess, "run", _fake_dump_stream)
    monkeypatch.setattr(backup_full_stack, "_backup_qdrant_snapshot", lambda s, d: {"status": "skipped"})
    monkeypatch.setattr(backup_full_stack, "_backup_neo4j_cypher_json", lambda s, d: {"status": "skipped"})
    monkeypatch.setattr(backup_full_stack, "_backup_milvus_export", lambda s, d: {"status": "skipped"})

    out_dir = tmp_path / "enc_out"
    manifest = backup_full_stack.run_backup(
        output_dir=out_dir,
        compose_file=REPO_ROOT / "deploy" / "docker-compose.yaml",
        execute=True,
        transport="direct",
        consistency="application_consistent",
        snapshot_epoch="epoch-99",
        pg_lsn="0/16B6C50",
        workspace_dir=ws_dir,
        wal_archive_dir=wal_dir,
        encrypt=True,
        timestamp="20270102_020304",
    )
    assert manifest["consistency"] == "application_consistent"
    assert manifest["snapshot_epoch"] == "epoch-99"
    assert manifest["pg_lsn"] == "0/16B6C50"
    assert manifest["wal_archive"]["auto_delete"] is False
    assert manifest["wal_archive"]["file_count"] == 1
    assert wal_seg.exists()
    assert manifest["encrypted"] is True
    assert manifest["manifest_file"].endswith(".json.enc")

    # Zero leftover plaintext files in output directory
    produced = [p.name for p in out_dir.iterdir()]
    assert produced
    assert all(name.endswith(".enc") for name in produced)

    # Decrypt manifest and confirm structure
    dec_manifest = tmp_path / "manifest.json"
    decrypt_file_envelope(out_dir / manifest["manifest_file"], dec_manifest, kek=kek)
    parsed = json.loads(dec_manifest.read_text(encoding="utf-8"))
    assert parsed["snapshot_epoch"] == "epoch-99"
    assert any(s["name"] == "wal_archive" and s.get("encrypted") is True for s in parsed["steps"])


def test_backup_subprocess_env_allowlist_strips_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BACKUP_ENCRYPTION_PASSPHRASE", "super-secret-pw")
    monkeypatch.setenv("BACKUP_ENCRYPTION_KEK_HEX", "ab" * 32)
    monkeypatch.setenv("QDRANT_API_KEY", "q-secret")
    monkeypatch.setenv("MILVUS_TOKEN", "m-secret")
    monkeypatch.setenv("NEO4J_PASSWORD", "n-secret")
    monkeypatch.setenv("REDIS_PASSWORD", "r-secret")
    monkeypatch.setenv("OPENAI_API_KEY", "o-secret")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a-secret")
    monkeypatch.setenv("PGCONNECT_TIMEOUT", "10")

    pg_step = backup_full_stack.BackupStep(name="postgres", kind="command", artifact_name="pg.sql", command=["pg_dump"])
    pg_env = backup_full_stack._build_subprocess_env(pg_step)
    assert pg_env["PGCONNECT_TIMEOUT"] == "10"
    for blocked in (
        "BACKUP_ENCRYPTION_PASSPHRASE",
        "BACKUP_ENCRYPTION_KEK_HEX",
        "QDRANT_API_KEY",
        "MILVUS_TOKEN",
        "NEO4J_PASSWORD",
        "REDIS_PASSWORD",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
    ):
        assert blocked not in pg_env

    # Neo4j APOC step explicitly forwards NEO4J_PASSWORD only
    neo_step = backup_full_stack.BackupStep(
        name="neo4j_export", kind="command", artifact_name="n.json",
        command=["cypher-shell"], env_forward=("NEO4J_PASSWORD",),
    )
    neo_env = backup_full_stack._build_subprocess_env(neo_step)
    assert neo_env["NEO4J_PASSWORD"] == "n-secret"
    assert "QDRANT_API_KEY" not in neo_env
    assert "BACKUP_ENCRYPTION_PASSPHRASE" not in neo_env


def test_backup_midrun_encryption_failure_leaves_zero_plaintext(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import os

    from shared_runtime import backup_encryption

    monkeypatch.setenv("BACKUP_ENCRYPTION_KEK_HEX", os.urandom(32).hex())
    monkeypatch.setenv("APPDATA", str(tmp_path / "no_appdata"))
    ws_dir = tmp_path / "ws"
    ws_dir.mkdir()
    (ws_dir / "data.txt").write_text("sensitive", encoding="utf-8")

    out_dir = tmp_path / "enc_err_out"
    monkeypatch.setattr(backup_full_stack, "_backup_qdrant_snapshot", lambda s, d: {"status": "skipped"})
    monkeypatch.setattr(backup_full_stack, "_backup_neo4j_cypher_json", lambda s, d: {"status": "skipped"})
    monkeypatch.setattr(backup_full_stack, "_backup_milvus_export", lambda s, d: {"status": "skipped"})
    monkeypatch.setattr(
        backup_full_stack.subprocess,
        "run",
        lambda *a, **kw: MagicMock(returncode=1, stderr=b"skip"),
    )

    def _boom_encrypt(src: Path, dest: Path, **kw: object) -> dict[str, object]:
        dest.write_bytes(b"partial-enc")
        raise backup_encryption.BackupEnvelopeError("simulated encrypt failure")

    monkeypatch.setattr(backup_encryption, "encrypt_file_envelope", _boom_encrypt)
    with pytest.raises(backup_encryption.BackupEnvelopeError, match="simulated encrypt failure"):
        backup_full_stack.run_backup(
            output_dir=out_dir,
            compose_file=REPO_ROOT / "deploy" / "docker-compose.yaml",
            execute=True,
            transport="direct",
            workspace_dir=ws_dir,
            encrypt=True,
            timestamp="20270102_030405",
        )
    assert list(out_dir.iterdir()) == []


def test_backup_cli_arg_epoch_lsn_and_archive_validation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    compose = REPO_ROOT / "deploy" / "docker-compose.yaml"
    for bad_user in ("-Uevil", "user\n", "../admin"):
        with pytest.raises(ValueError, match="postgres_user"):
            backup_full_stack.build_backup_plan(
                output_dir=tmp_path, compose_file=compose, timestamp="ts", postgres_user=bad_user
            )
    with pytest.raises(ValueError, match="timestamp"):
        backup_full_stack.build_backup_plan(
            output_dir=tmp_path, compose_file=compose, timestamp="../escape"
        )
    monkeypatch.setenv("POSTGRES_PORT", "notaport")
    with pytest.raises(ValueError, match="POSTGRES_PORT"):
        backup_full_stack.build_backup_plan(
            output_dir=tmp_path, compose_file=compose, timestamp="ts", transport="direct"
        )
    monkeypatch.delenv("POSTGRES_PORT", raising=False)
    monkeypatch.setenv("REDIS_TLS_CACERT", "--exec")
    with pytest.raises(ValueError, match="REDIS_TLS_CACERT"):
        backup_full_stack.build_backup_plan(
            output_dir=tmp_path, compose_file=compose, timestamp="ts", transport="direct"
        )
    monkeypatch.delenv("REDIS_TLS_CACERT", raising=False)

    with pytest.raises(ValueError, match="snapshot_epoch"):
        backup_full_stack.run_backup(
            output_dir=tmp_path, compose_file=compose, snapshot_epoch="bad\nepoch"
        )
    with pytest.raises(ValueError, match="pg_lsn"):
        backup_full_stack.run_backup(
            output_dir=tmp_path, compose_file=compose, pg_lsn="not-an-lsn"
        )

    # Destination inside source rejected
    src = tmp_path / "src_dir"
    src.mkdir()
    (src / "a.txt").write_text("ok", encoding="utf-8")
    assert backup_full_stack._archive_directory(src, src / "inside.tar.gz")["status"] == "error"

    # Symlink child rejected
    real_check = backup_full_stack._is_reparse_or_symlink
    monkeypatch.setattr(backup_full_stack, "_is_reparse_or_symlink", lambda p: p.name == "a.txt")
    res_sym = backup_full_stack._archive_directory(src, tmp_path / "sym.tar.gz")
    assert res_sym["status"] == "error" and "unsafe_symlink" in res_sym["error"]
    assert not (tmp_path / "sym.tar.gz").exists()
    monkeypatch.setattr(backup_full_stack, "_is_reparse_or_symlink", real_check)

    # Host state size cap and missing_files reported
    hs = tmp_path / "hs"
    (hs / "vault").mkdir(parents=True)
    (hs / "vault" / "vault.json").write_text("{}", encoding="utf-8")
    hs_res = backup_full_stack._archive_host_state(hs, tmp_path / "hs.tar.gz")
    assert hs_res["status"] == "ok"
    assert "backend.env" in hs_res["missing_files"]
    monkeypatch.setattr(backup_full_stack, "_MAX_HOST_STATE_BYTES", 1)
    assert backup_full_stack._archive_host_state(hs, tmp_path / "hs2.tar.gz")["status"] == "error"


def test_backup_timeout_http_exception_redaction_and_encrypt_summary(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import http.client
    import os
    import subprocess as sp

    def _timeout(*a: object, **kw: object) -> None:
        raise sp.TimeoutExpired(cmd=["pg_dump"], timeout=600)

    monkeypatch.setattr(backup_full_stack.subprocess, "run", _timeout)
    t_res = backup_full_stack._execute_command_step(
        backup_full_stack.BackupStep(name="pg", kind="command", artifact_name="pg.sql", command=["pg_dump"]),
        tmp_path / "pg.sql",
    )
    assert t_res["status"] == "error" and "command_failed" in t_res["error"]

    monkeypatch.setattr(
        backup_full_stack.urllib.request,
        "urlopen",
        lambda *a, **kw: (_ for _ in ()).throw(http.client.RemoteDisconnected("closed")),
    )
    q_step = backup_full_stack.BackupStep(
        name="q", kind="qdrant_snapshot", artifact_name="q.snap", metadata={"url": "http://u:p@q:6333", "collection": "c"}
    )
    assert backup_full_stack._backup_qdrant_snapshot(q_step, tmp_path / "q.snap")["status"] == "error"

    # URL credentials redacted in stdout JSON
    rc = backup_full_stack.main(
        ["--output-dir", str(tmp_path / "r"), "--dry-run", "--qdrant-url", "http://admin:s3cr3t@127.0.0.1:6333"]
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "s3cr3t" not in out
    assert "http://***@127.0.0.1:6333" in out

    # --encrypt prints summary only (no command/source_path/metadata dump)
    monkeypatch.setenv("BACKUP_ENCRYPTION_KEK_HEX", os.urandom(32).hex())
    rc_enc = backup_full_stack.main(["--output-dir", str(tmp_path / "e"), "--dry-run", "--encrypt"])
    assert rc_enc == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["encrypted"] is True
    assert "command" not in summary["steps"][0]
    assert "metadata" not in summary["steps"][0]

    # main() catches OSError/RuntimeError cleanly
    monkeypatch.setattr(
        backup_full_stack, "run_backup", lambda **kw: (_ for _ in ()).throw(RuntimeError("boom"))
    )
    assert backup_full_stack.main(["--output-dir", str(tmp_path / "x")]) == 1
