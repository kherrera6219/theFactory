"""Behavioral tests for enterprise data integrity, audit, compliance, and policy controls."""

from __future__ import annotations

import asyncio
import hashlib
import json
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException
from orchestrator import (
    audit_events,
    compliance_dsar,
    feature_flags,
    knowledge_pack_worker,
    migrations,
    sandbox_runner,
    storage,
    storage_agents,
    storage_core,
    storage_missions,
    storage_projects,
)
from orchestrator.auth import AuthContext
from orchestrator.llm_delegation import providers
from orchestrator.models import (
    AgentActionEventRecord,
    DataClassification,
    MissionAttachment,
    MissionCreate,
    MissionRecord,
    MissionState,
)
from orchestrator.routes import operations_projects
from orchestrator.settings import Settings, load_settings
from pydantic import ValidationError

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _make_settings(tmp_path: Path | None = None, **overrides: Any) -> Settings:
    base = load_settings()
    fields = {f.name: getattr(base, f.name) for f in base.__dataclass_fields__.values()}
    fields.update(
        {
            "postgres_url": "postgresql://u:p@localhost:5432/db",
            "migration_postgres_url_override": "",
            "redis_url": "redis://localhost:6379/0",
            "delivery_dir": (tmp_path / "output") if tmp_path else Path("output"),
            "workspace_root": (tmp_path / "workspaces") if tmp_path else Path("workspaces"),
            "qdrant_enabled": True,
            "milvus_enabled": True,
            "neo4j_enabled": True,
            "object_storage_enabled": True,
            "audit_retention_days": 90,
        }
    )
    fields.update(overrides)
    return Settings(**fields)


class _RecordingCursor:
    def __init__(
        self,
        *,
        fetchall_results: list[list[Any]] | None = None,
        fetchone_results: list[Any] | None = None,
        description: list[tuple[str]] | None = None,
        rowcount: int = 1,
        fail_on: str | None = None,
    ) -> None:
        self.executed: list[tuple[str, Any]] = []
        self._fetchall = list(fetchall_results or [])
        self._fetchone = list(fetchone_results or [])
        self.description = description or []
        self.rowcount = rowcount
        self._fail_on = fail_on

    def execute(self, query: str, params: Any = None) -> None:
        self.executed.append((query, params))
        if self._fail_on and self._fail_on in query:
            raise RuntimeError(f"boom on {self._fail_on}")

    def fetchall(self) -> list[Any]:
        return self._fetchall.pop(0) if self._fetchall else []

    def fetchone(self) -> Any:
        return self._fetchone.pop(0) if self._fetchone else None

    def __enter__(self) -> _RecordingCursor:
        return self

    def __exit__(self, *_: Any) -> None:
        return None


class _RecordingConn:
    def __init__(self, cursor: _RecordingCursor) -> None:
        self._cursor = cursor
        self.txn_entered = 0

    def cursor(self) -> _RecordingCursor:
        return self._cursor

    @contextmanager
    def transaction(self) -> Iterator[None]:
        self.txn_entered += 1
        yield

    def __enter__(self) -> _RecordingConn:
        return self

    def __exit__(self, *_: Any) -> None:
        return None


def _fake_pool_conn(conn: _RecordingConn):
    @contextmanager
    def _get() -> Iterator[_RecordingConn]:
        yield conn

    return _get


# ---------------------------------------------------------------------------
# 1. V016 SQL & migrations unlock guard
# ---------------------------------------------------------------------------


def test_v016_migration_contains_immutability_prune_and_nulls_not_distinct() -> None:
    sql_path = (
        REPO_ROOT
        / "services"
        / "orchestrator"
        / "orchestrator"
        / "migrations"
        / "V016_integrity_and_audit_immutability.sql"
    )
    sql = sql_path.read_text(encoding="utf-8")
    assert "REVOKE UPDATE, DELETE, TRUNCATE" in sql
    assert "RAISE WARNING" in sql
    assert "SET search_path = public" in sql
    assert "batch_size CONSTANT INTEGER" in sql
    assert "UNIQUE NULLS NOT DISTINCT" in sql
    for table in ("mission_audit_reports", "agent_action_events", "llm_usage_events"):
        assert table in sql


def test_apply_migrations_unlock_failure_does_not_mask_original_error(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    script = tmp_path / "V001_fail.sql"
    script.write_text("FAIL_SCRIPT;", encoding="utf-8")

    class _UnlockFailCursor(_RecordingCursor):
        def execute(self, query: str, params: Any = None) -> None:
            super().execute(query, params)
            if "FAIL_SCRIPT" in query:
                raise ValueError("original migration error")
            if "pg_advisory_unlock" in query:
                raise ConnectionError("socket broken")

    cur = _UnlockFailCursor(fetchall_results=[[]])
    with caplog.at_level("WARNING"):
        with pytest.raises(ValueError, match="original migration error"):
            migrations.apply_migrations(
                _make_settings(),
                connect=lambda _s: _RecordingConn(cur),
                migrations_dir=tmp_path,
            )
    assert any("failed to release migration advisory lock" in r.message for r in caplog.records)


# ---------------------------------------------------------------------------
# 2. storage_core pool lock + timeouts & storage_missions pooled lock path
# ---------------------------------------------------------------------------


def test_storage_core_pool_timeouts_and_thread_safe_init(monkeypatch: pytest.MonkeyPatch) -> None:
    storage_core.close_connection_pool()
    monkeypatch.setenv("DB_STATEMENT_TIMEOUT_MS", "22000")
    monkeypatch.setenv("DB_LOCK_TIMEOUT_MS", "4500")
    assert storage_core.postgres_statement_timeout_ms() == 22000
    assert storage_core.postgres_lock_timeout_ms() == 4500

    captured: list[dict[str, Any]] = []
    created = 0
    gate = threading.Barrier(4)

    class _FakePool:
        def __init__(self, **kwargs: Any) -> None:
            nonlocal created
            created += 1
            captured.append(kwargs)

        def close(self) -> None:
            return None

    monkeypatch.delenv("DB_POOL_STARTUP_OPTIONS", raising=False)
    monkeypatch.setattr(storage_core, "ConnectionPool", _FakePool)
    settings = _make_settings()
    results: list[Any] = []

    def _worker() -> None:
        gate.wait()
        results.append(storage_core.init_connection_pool(settings))

    threads = [threading.Thread(target=_worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert created == 1
    assert len({id(r) for r in results}) == 1
    # Default pool kwargs must remain PgBouncer transaction-mode compatible.
    assert captured[0]["kwargs"] == {"connect_timeout": 10}
    assert "options" not in captured[0]["kwargs"]

    # Explicit opt-in for direct-to-PostgreSQL pools restores startup options.
    storage_core.close_connection_pool()
    monkeypatch.setenv("DB_POOL_STARTUP_OPTIONS", "true")
    storage_core.init_connection_pool(settings)
    assert "statement_timeout=22000" in captured[-1]["kwargs"]["options"]
    assert "lock_timeout=4500" in captured[-1]["kwargs"]["options"]

    # Direct migration connections bypass PgBouncer and always apply startup options.
    direct_kwargs: dict[str, Any] = {}

    class _FakePsycopg:
        @staticmethod
        def connect(_url: str, **kwargs: Any) -> str:
            direct_kwargs.update(kwargs)
            return "direct-conn"

    monkeypatch.setattr(storage_core, "psycopg", _FakePsycopg())
    assert storage_core.db_connect(settings) == "direct-conn"
    assert "statement_timeout=22000" in direct_kwargs["options"]
    assert "lock_timeout=4500" in direct_kwargs["options"]
    storage_core.close_connection_pool()


def test_storage_missions_locked_update_uses_shared_pool(monkeypatch: pytest.MonkeyPatch) -> None:
    now = datetime(2026, 12, 1, tzinfo=UTC)
    row = ("m-1", "prompt", "python", {"a": 1}, "proj-1", "QUEUED", now)
    updated_row = ("m-1", "prompt", "python", {"a": 2}, "proj-1", "QUEUED", now)
    cur = _RecordingCursor(fetchone_results=[row, updated_row])
    conn = _RecordingConn(cur)

    monkeypatch.setattr(storage_core, "_pool", object())
    monkeypatch.setattr(storage_missions, "get_connection", _fake_pool_conn(conn))
    monkeypatch.setattr(storage_missions, "psycopg", None)

    out = storage_missions._locked_mission_metadata_update(
        _make_settings(), "m-1", lambda meta, _m: {**meta, "a": 2}
    )
    assert out is not None
    assert out.metadata == {"a": 2}
    assert conn.txn_entered == 1
    executed_queries = [q for q, _ in cur.executed]
    assert any(
        "set_config('statement_timeout', %s, true)" in q
        and "set_config('lock_timeout', %s, true)" in q
        for q in executed_queries
    )
    assert not any("SET LOCAL" in q for q in executed_queries)


def test_insert_mission_event_skips_fetch_when_started_at_given(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cur = _RecordingCursor()
    conn = _RecordingConn(cur)
    monkeypatch.setattr(storage_missions, "get_connection", _fake_pool_conn(conn))
    fetch_calls = 0

    def _boom_fetch(*_a: Any, **_kw: Any) -> Any:
        nonlocal fetch_calls
        fetch_calls += 1
        raise AssertionError("fetch_mission must not be called")

    monkeypatch.setattr(storage_missions, "fetch_mission", _boom_fetch)
    storage_missions.insert_mission_event(
        _make_settings(),
        "m-1",
        MissionState.verified,
        MissionState.complete,
        "MISSION_COMPLETE",
        started_at_epoch=1700000000.0,
    )
    assert fetch_calls == 0


# ---------------------------------------------------------------------------
# 3. storage_projects transactions + FOR UPDATE
# ---------------------------------------------------------------------------


def test_storage_projects_uses_transaction_and_for_update(monkeypatch: pytest.MonkeyPatch) -> None:
    now = datetime(2026, 12, 1, tzinfo=UTC)
    dec_row = (
        "dec-2", "proj-1", "auth", "Auth", "oidc", "why", "owner",
        "op", "rev1", "approved", "dec-1", {}, now, now,
    )
    cur = _RecordingCursor(fetchone_results=[("dec-1",), dec_row])
    conn = _RecordingConn(cur)
    monkeypatch.setattr(storage_projects, "get_connection", _fake_pool_conn(conn))

    storage_projects.upsert_project_decision(
        _make_settings(),
        project_id="proj-1",
        decision_key="auth",
        title="Auth",
        value="oidc",
        supersede_active=True,
    )
    assert conn.txn_entered == 1
    assert any("FOR UPDATE" in sql for sql, _ in cur.executed)

    ver_row = (
        "ver-2", "proj-1", "m-2", "ws-2", "abc", "bdig", "sdig",
        True, {}, {}, {}, {}, "op", now,
    )
    vcur = _RecordingCursor(fetchone_results=[ver_row])
    vconn = _RecordingConn(vcur)
    monkeypatch.setattr(storage_projects, "get_connection", _fake_pool_conn(vconn))
    storage_projects.record_accepted_version(
        _make_settings(),
        project_id="proj-1",
        mission_id="m-2",
        promote_current=True,
    )
    assert vconn.txn_entered == 1
    assert any("FOR UPDATE" in sql for sql, _ in vcur.executed)


# ---------------------------------------------------------------------------
# 4. knowledge_pack_worker bounded LRU + TTL caches
# ---------------------------------------------------------------------------


def test_embedding_and_scoped_caches_evict_lru_and_ttl(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [100.0]
    monkeypatch.setattr(knowledge_pack_worker.time, "monotonic", lambda: clock[0])

    ecache = knowledge_pack_worker.EmbeddingReuseCache(maxsize=2, ttl_seconds=10.0)
    k1 = ecache.key_for(scope="org", owner="d", normalized_sha256="1", provider="g", model="m")
    k2 = ecache.key_for(scope="org", owner="d", normalized_sha256="2", provider="g", model="m")
    k3 = ecache.key_for(scope="org", owner="d", normalized_sha256="3", provider="g", model="m")
    ecache.put(k1, [1.0])
    ecache.put(k2, [2.0])
    assert ecache.get(k1) == [1.0]  # k1 becomes MRU
    ecache.put(k3, [3.0])  # evicts k2
    assert len(ecache) == 2
    assert ecache.get(k2) is None
    assert ecache.get(k1) == [1.0]
    clock[0] += 20.0
    assert ecache.get(k1) is None

    scache = knowledge_pack_worker.ScopedResultCache(maxsize=2, ttl_seconds=10.0)
    sk1 = scache.build_key(auth_epoch=1, snapshot_id=None, scope="org", owner="d", agent_id=None, query="q1", language="py")
    sk2 = scache.build_key(auth_epoch=1, snapshot_id=None, scope="org", owner="d", agent_id=None, query="q2", language="py")
    sk3 = scache.build_key(auth_epoch=1, snapshot_id=None, scope="org", owner="d", agent_id=None, query="q3", language="py")
    scache.put(sk1, auth_epoch=1, doc_ids=["d1"])
    scache.put(sk2, auth_epoch=1, doc_ids=["d2"])
    scache.put(sk3, auth_epoch=1, doc_ids=["d3"])
    assert len(scache) == 2
    assert scache.get(sk1, current_auth_epoch=1) is None
    assert scache.get(sk2, current_auth_epoch=1) == ["d2"]
    clock[0] += 20.0
    assert scache.get(sk2, current_auth_epoch=1) is None


# ---------------------------------------------------------------------------
# 5. audit_events chain verification & TIER_3 fail-closed
# ---------------------------------------------------------------------------


def _build_event_row(
    *,
    event_id: str,
    project_id: str,
    mission_id: str,
    prev_digest: str | None,
    ts: datetime,
    override_digest: str | None = None,
) -> tuple[Any, ...]:
    rec = AgentActionEventRecord(
        event_id=event_id,
        project_id=project_id,
        mission_id=mission_id,
        agent_id="AGENT-01-PM",
        service_name="orchestrator",
        event_type="TEST_EVENT",
        status="SUCCESS",
        started_at=ts,
        ended_at=ts,
        duration_ms=0,
        payload_summary={"k": event_id},
        content_sha256="abc",
        prev_event_digest_sha256=prev_digest,
        event_digest_sha256="pending",
        created_at=ts,
    )
    digest = override_digest or hashlib.sha256(
        storage_agents._event_digest_payload(
            prev_digest=prev_digest, record=rec, content_sha256="abc"
        ).encode("utf-8")
    ).hexdigest()
    return (
        event_id, project_id, mission_id, "AGENT-01-PM", "orchestrator", "TEST_EVENT",
        "SUCCESS", None, None, None, None, None, None, None,
        ts, ts, 0, {"k": event_id}, "abc", None, prev_digest, digest, ts,
    )


def test_verify_audit_chain_valid_and_tampered(monkeypatch: pytest.MonkeyPatch) -> None:
    t1 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    t2 = datetime(2026, 12, 1, 10, 1, tzinfo=UTC)
    r1 = _build_event_row(event_id="e1", project_id="p1", mission_id="m1", prev_digest=None, ts=t1)
    r2 = _build_event_row(event_id="e2", project_id="p1", mission_id="m1", prev_digest=r1[21], ts=t2)

    cur_ok = _RecordingCursor(fetchall_results=[[r1, r2]])
    monkeypatch.setattr(storage, "get_connection", _fake_pool_conn(_RecordingConn(cur_ok)))
    res_ok = audit_events.verify_audit_chain(_make_settings(), project_id="p1")
    assert res_ok == {"valid": True, "checked_count": 2, "broken_events": []}

    r2_bad = _build_event_row(
        event_id="e2", project_id="p1", mission_id="m1", prev_digest=r1[21], ts=t2, override_digest="deadbeef"
    )
    cur_bad = _RecordingCursor(fetchall_results=[[r1, r2_bad]])
    monkeypatch.setattr(storage, "get_connection", _fake_pool_conn(_RecordingConn(cur_bad)))
    res_bad = audit_events.verify_audit_chain(_make_settings())
    assert res_bad["valid"] is False
    assert res_bad["broken_events"][0]["reason"] == "event_digest_mismatch"

    r2_link = _build_event_row(event_id="e2", project_id="p1", mission_id="m1", prev_digest="wrong", ts=t2)
    cur_link = _RecordingCursor(fetchall_results=[[r1, r2_link]])
    monkeypatch.setattr(storage, "get_connection", _fake_pool_conn(_RecordingConn(cur_link)))
    res_link = audit_events.verify_audit_chain(_make_settings())
    assert res_link["broken_events"][0]["reason"] == "prev_digest_mismatch"


def test_record_audit_event_fails_closed_for_tier3(monkeypatch: pytest.MonkeyPatch) -> None:
    app = SimpleNamespace(state=SimpleNamespace(settings=_make_settings()))
    mission = MissionRecord(
        mission_id="m-reg",
        prompt="Regulated mission",
        data_classification=DataClassification.tier_3_regulated,
        state=MissionState.running,
        created_at=datetime(2026, 12, 1, tzinfo=UTC),
    )

    def _boom(*_a: Any, **_kw: Any) -> Any:
        raise RuntimeError("pg down")

    monkeypatch.setattr(storage, "create_agent_action_event", _boom)
    with pytest.raises(RuntimeError, match="pg down"):
        asyncio.run(
            audit_events.record_audit_event(
                app,
                mission_id="m-reg",
                mission=mission,
                agent_id="AGENT-01-PM",
                service_name="orchestrator",
                event_type="STEP",
            )
        )


# ---------------------------------------------------------------------------
# 6. compliance_dsar (>= 85% coverage)
# ---------------------------------------------------------------------------


def test_dsar_export_redacts_and_validates(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError, match="at least one"):
        compliance_dsar.export_subject_data(_make_settings())
    with pytest.raises(ValueError, match="invalid mission_id"):
        compliance_dsar.export_subject_data(_make_settings(), mission_id="../bad")

    now = datetime(2026, 12, 1, tzinfo=UTC)
    mission_rows = [
        (
            "m-1",
            "Contact alice@example.com with sk-live-1234567890abcdef1234",
            "python",
            {"api_key": "secret-val", "owner_id": "sub-1", "path": Path("/tmp/x")},
            "proj-1",
            "COMPLETE",
            now,
        )
    ]
    cur = _RecordingCursor(
        fetchall_results=[mission_rows, [], [], [], [], []],
        description=[("mission_id",), ("prompt",), ("requested_target_language",), ("metadata_json",), ("project_id",), ("state",), ("created_at",)],
    )
    monkeypatch.setattr(storage_core, "get_connection", _fake_pool_conn(_RecordingConn(cur)))
    bundle = compliance_dsar.export_subject_data(_make_settings(), subject_id="sub-1", mission_id="m-1", project_id="proj-1")
    assert bundle["schema_version"] == "dsar_export.v1"
    assert bundle["missions"][0]["metadata_json"]["api_key"] == "[REDACTED]"
    assert "alice@example.com" not in json.dumps(bundle)
    assert "secret-val" not in json.dumps(bundle)


def test_dsar_export_handles_query_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    cur = _RecordingCursor(fail_on="FROM missions")
    monkeypatch.setattr(storage_core, "get_connection", _fake_pool_conn(_RecordingConn(cur)))
    bundle = compliance_dsar.export_subject_data(_make_settings(), mission_id="m-err")
    assert bundle["missions"] == []
    assert any(err["section"] == "missions" for err in bundle["errors"])


def test_dsar_erase_mission_cross_store_and_tombstone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _make_settings(tmp_path)
    sow_dir = settings.delivery_dir / ".sow"
    sow_dir.mkdir(parents=True)
    sow_file = sow_dir / "m-erase.json"
    sow_file.write_text("{}", encoding="utf-8")
    ws_dir = settings.workspace_root / "m-erase"
    ws_dir.mkdir(parents=True)
    (ws_dir / "app.py").write_text("print(1)", encoding="utf-8")

    cur = _RecordingCursor(rowcount=2)
    conn = _RecordingConn(cur)
    monkeypatch.setattr(storage_core, "get_connection", _fake_pool_conn(conn))
    monkeypatch.setattr(
        storage,
        "fetch_mission",
        lambda _s, mid: MissionRecord(
            mission_id=mid, prompt="p", project_id="proj-e", state=MissionState.complete,
            created_at=datetime(2026, 12, 1, tzinfo=UTC),
        ),
    )

    recorded_tombstones: list[dict[str, Any]] = []
    monkeypatch.setattr(
        storage,
        "create_agent_action_event",
        lambda _s, **kw: (recorded_tombstones.append(kw) or {"event_id": "tomb-1"}),
    )

    from orchestrator import milvus_store, neo4j_store, object_store, qdrant_store

    monkeypatch.setattr(qdrant_store, "_request_json", lambda *_a, **_kw: {"status": "ok"})
    monkeypatch.setattr(
        milvus_store, "_client", lambda _s: SimpleNamespace(delete=lambda **_kw: None)
    )
    monkeypatch.setattr(neo4j_store, "_execute_cypher", lambda *_a, **_kw: [])
    monkeypatch.setattr(
        object_store,
        "_s3_client",
        lambda _s: SimpleNamespace(
            list_objects_v2=lambda **_kw: {"Contents": [{"Key": "missions/m-erase/a.json"}]},
            delete_objects=lambda **_kw: {},
        ),
    )

    class _FakeRedis:
        def scan_iter(self, match: str, count: int) -> list[str]:
            return [f"cache:{match}:1"]

        def delete(self, _k: str) -> int:
            return 1

    fake_redis_mod = SimpleNamespace(from_url=lambda *_a, **_kw: _FakeRedis())
    monkeypatch.setitem(sys.modules, "redis", fake_redis_mod)

    result = compliance_dsar.erase_mission_data(settings, "m-erase", actor_id="dpo-1")
    assert result["tombstone_event_id"] == "tomb-1"
    assert recorded_tombstones[0]["event_type"] == "DSAR_MISSION_ERASED"
    for store_name in ("postgres", "qdrant", "milvus", "neo4j", "object_store", "redis", "filesystem"):
        assert result["stores"][store_name]["status"] == "erased"
    assert not sow_file.exists()
    assert not ws_dir.exists()


def test_dsar_erase_skipped_and_error_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _make_settings(
        tmp_path,
        qdrant_enabled=False,
        milvus_enabled=False,
        neo4j_enabled=False,
        object_storage_enabled=False,
        redis_url="",
    )
    cur = _RecordingCursor(fail_on="DELETE FROM")
    monkeypatch.setattr(storage_core, "get_connection", _fake_pool_conn(_RecordingConn(cur)))
    monkeypatch.setattr(storage, "fetch_mission", lambda *_a: None)
    monkeypatch.setattr(
        storage, "create_agent_action_event", lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("no audit"))
    )
    result = compliance_dsar.erase_mission_data(settings, "m-skip")
    assert result["stores"]["postgres"]["status"] == "partial"
    assert result["stores"]["qdrant"]["status"] == "skipped"
    assert result["stores"]["redis"]["status"] == "skipped"
    assert result["tombstone_error"] == "RuntimeError"


# ---------------------------------------------------------------------------
# 7. feature_flags (>= 85% coverage)
# ---------------------------------------------------------------------------


def test_feature_flags_registry_lists_and_fetches() -> None:
    settings = _make_settings(rqca_enforcement_enabled=True, llm_safety_block_enabled=True)
    payload = feature_flags.list_feature_flags(settings)
    assert payload["total_flags"] > 20
    assert payload["enforcement_count"] >= 5
    rqca = feature_flags.get_feature_flag(settings, "rqca_enforcement_enabled")
    assert rqca is not None and rqca["enabled"] is True and rqca["category"] == "enforcement"
    by_env = feature_flags.get_feature_flag(settings, "LLM_SAFETY_BLOCK_ENABLED")
    assert by_env is not None and by_env["enabled"] is True
    assert feature_flags.get_feature_flag(settings, "") is None
    assert feature_flags.get_feature_flag(settings, "does_not_exist") is None
    assert feature_flags._infer_category("custom_enforcement_flag") == "enforcement"
    assert feature_flags._infer_category("custom_security_flag") == "security"
    assert feature_flags._infer_category("qdrant_custom") == "storage"
    assert feature_flags._infer_category("knowledge_custom") == "knowledge"
    assert feature_flags._infer_category("extra_qc_flag") == "qc"
    assert feature_flags._infer_category("misc_flag") == "features"


# ---------------------------------------------------------------------------
# 8. operations_projects admin auth, retention floor & new endpoints
# ---------------------------------------------------------------------------


def test_operations_projects_prune_audit_admin_and_floor(monkeypatch: pytest.MonkeyPatch) -> None:
    import orchestrator.main as orch_main

    monkeypatch.setattr(orch_main, "_ensure_db_ready", lambda _app: asyncio.sleep(0))
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(settings=_make_settings())))
    auth = AuthContext(api_key="k", roles={"admin"})
    monkeypatch.setenv("AUDIT_MIN_RETENTION_DAYS", "7")

    with pytest.raises(HTTPException) as exc_floor:
        asyncio.run(operations_projects.prune_audit(req, retention_days=3, _=auth))
    assert exc_floor.value.status_code == 400

    # Verify dependency requires admin role strictly (rejects mutate-only key with 403).
    assert operations_projects.ADMIN_AUTH_DEP.dependency is operations_projects.ADMIN_AUTH
    from orchestrator import auth as orch_auth

    strict_admin_dep = orch_auth.require_roles(
        _make_settings(
            admin_api_key="adm-key",
            internal_service_api_key="wrk-key",
            readonly_api_key="ro-key",
        ),
        {"admin"},
    )
    with pytest.raises(HTTPException) as exc_role:
        asyncio.run(strict_admin_dep(x_api_key="wrk-key"))
    assert exc_role.value.status_code == 403
    granted = asyncio.run(strict_admin_dep(x_api_key="adm-key"))
    assert "admin" in granted.roles


def test_operations_projects_new_compliance_and_flag_routes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import orchestrator.main as orch_main

    monkeypatch.setattr(orch_main, "_ensure_db_ready", lambda _app: asyncio.sleep(0))
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(settings=_make_settings())))
    auth = AuthContext(api_key="k", roles={"admin"})

    monkeypatch.setattr(
        audit_events, "verify_audit_chain", lambda _s, pid: {"valid": True, "project_id": pid}
    )
    assert asyncio.run(
        operations_projects.verify_audit_chain_endpoint(req, project_id="proj-1", _auth=auth)
    ) == {"valid": True, "project_id": "proj-1"}

    monkeypatch.setattr(
        compliance_dsar, "export_subject_data", lambda _s, **kw: {"selectors": kw}
    )
    assert asyncio.run(
        operations_projects.dsar_export_endpoint(
            req, subject_id="sub-1", mission_id=None, project_id=None, _auth=auth
        )
    )["selectors"]["subject_id"] == "sub-1"

    monkeypatch.setattr(
        compliance_dsar, "erase_mission_data", lambda _s, mid, actor_id: {"mission_id": mid, "actor_id": actor_id}
    )
    monkeypatch.setattr(storage, "fetch_mission", lambda _s, _mid: None)
    # v3.0.0: the DSAR actor is bound to the verified operator identity, not a
    # caller-supplied query parameter.
    operator_auth = AuthContext(api_key="k", roles={"admin"}, operator_id="dpo")
    assert asyncio.run(
        operations_projects.dsar_erase_mission_endpoint(req, "m-1", _auth=operator_auth)
    ) == {"mission_id": "m-1", "actor_id": "dpo"}
    assert asyncio.run(
        operations_projects.dsar_erase_mission_endpoint(req, "m-1", _auth=auth)
    ) == {"mission_id": "m-1", "actor_id": "admin"}

    flags = asyncio.run(operations_projects.get_operations_feature_flags(req, _=auth))
    assert flags["total_flags"] > 20


# ---------------------------------------------------------------------------
# 9. llm_delegation/providers.py TIER_3_REGULATED & LOCAL_ONLY_LLM_ENFORCED
# ---------------------------------------------------------------------------


def test_providers_block_cloud_and_fallback_when_local_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LOCAL_ONLY_LLM_ENFORCED", raising=False)
    monkeypatch.delenv("DATA_CLASSIFICATION", raising=False)

    with pytest.raises(providers.LocalOnlyPolicyError):
        asyncio.run(
            providers._call_with_recommendation(
                recommendation={
                    "provider": "gemini",
                    "model": "gemini-4-neon",
                    "data_classification": "TIER_3_REGULATED",
                },
                prompt="hello",
                call_context="regulated_test",
            )
        )

    monkeypatch.setenv("LOCAL_ONLY_LLM_ENFORCED", "true")
    with pytest.raises(providers.LocalOnlyPolicyError):
        asyncio.run(
            providers._call_provider(
                provider="openai", model="gpt-6.2-sol", prompt="hi", call_context="local_only_direct"
            )
        )

    # Even if ollama is primary, failure must NOT fall back to gemini.
    async def _fail_ollama(*_a: Any, **_kw: Any) -> None:
        return None

    monkeypatch.setattr(providers._pkg(), "_call_ollama", _fail_ollama)
    with pytest.raises(providers.LocalOnlyPolicyError, match="external fallback is forbidden"):
        asyncio.run(
            providers._call_with_recommendation(
                recommendation={
                    "provider": "ollama",
                    "model": "llama3",
                    "fallback_provider": "gemini",
                    "fallback_model": "gemini-4-neon",
                },
                prompt="hello",
                call_context="ollama_fail_test",
            )
        )


# ---------------------------------------------------------------------------
# 10. sandbox_runner semaphore & warm pool lock + MissionCreate bounds
# ---------------------------------------------------------------------------


def test_sandbox_runner_concurrency_clamp_and_warm_pool_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SANDBOX_MAX_CONCURRENT_RUNS", "999")
    assert sandbox_runner.max_concurrent_sandbox_runs() == 32
    monkeypatch.setenv("SANDBOX_MAX_CONCURRENT_RUNS", "0")
    assert sandbox_runner.max_concurrent_sandbox_runs() == 1
    monkeypatch.setenv("SANDBOX_MAX_CONCURRENT_RUNS", "not-a-number")
    assert sandbox_runner.max_concurrent_sandbox_runs() == 6

    sandbox_runner.record_warm_image("thefactory/test-img:1")
    status = sandbox_runner.get_warm_pool_status()
    assert "thefactory/test-img:1" in status["warm_images"]


def test_mission_create_enforces_bounds() -> None:
    with pytest.raises(ValidationError):
        MissionCreate(mission_id="m1", prompt="x" * 200_001)
    with pytest.raises(ValidationError):
        MissionCreate(
            mission_id="m1",
            prompt="Valid prompt",
            attachments=[MissionAttachment(filename=f"f{i}.txt") for i in range(101)],
        )
    with pytest.raises(ValidationError):
        MissionCreate(
            mission_id="m1",
            prompt="Valid prompt",
            global_style_directives=["d"] * 51,
        )


# ---------------------------------------------------------------------------
# 11. scripts/backup_full_stack.py & restore_postgres.ps1
# ---------------------------------------------------------------------------


def test_backup_full_stack_dry_run_and_execute_archive(tmp_path: Path) -> None:
    import backup_full_stack

    out_dir = tmp_path / "backups"
    manifest = backup_full_stack.run_backup(
        output_dir=out_dir,
        compose_file=REPO_ROOT / "deploy" / "docker-compose.yaml",
        execute=False,
        timestamp="20261226_000000",
    )
    assert manifest["dry_run"] is True
    step_names = {s["name"] for s in manifest["steps"]}
    assert {
        "postgres",
        "qdrant_snapshot",
        "neo4j_export",
        "milvus_export",
        "seaweedfs_export",
        "redis",
        "vault_archive",
        "workspace_archive",
    }.issubset(step_names)
    assert not out_dir.exists()

    vault_dir = tmp_path / "vault"
    vault_dir.mkdir()
    (vault_dir / "keys.json").write_text("{}", encoding="utf-8")
    res = backup_full_stack._archive_directory(vault_dir, tmp_path / "vault.tar.gz")
    assert res["status"] == "ok" and len(res["sha256"]) == 64


def test_restore_postgres_ps1_hardened() -> None:
    text = (REPO_ROOT / "scripts" / "restore_postgres.ps1").read_text(encoding="utf-8")
    assert "ON_ERROR_STOP=1" in text
    assert "--single-transaction" in text
    assert "$LASTEXITCODE" in text
