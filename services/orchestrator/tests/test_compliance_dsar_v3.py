"""Unit tests for v3.0.0 GDPR Art. 15/17/20 DSAR hardening (compliance_dsar.py)."""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from orchestrator import (
    compliance_dsar,
    milvus_store,
    neo4j_store,
    object_store,
    qdrant_store,
    storage,
    storage_core,
)
from orchestrator.models import MissionRecord, MissionState
from orchestrator.settings import Settings, load_settings


def _settings(tmp_path: Path | None = None, **overrides: Any) -> Settings:
    base = load_settings()
    fields = {f.name: getattr(base, f.name) for f in base.__dataclass_fields__.values()}
    fields.update(
        {
            "postgres_url": "postgresql://u:p@localhost:5432/db",
            "redis_url": "redis://localhost:6379/0",
            "delivery_dir": (tmp_path / "output") if tmp_path else Path("output"),
            "workspace_root": (tmp_path / "workspaces") if tmp_path else Path("workspaces"),
            "qdrant_enabled": True,
            "milvus_enabled": True,
            "neo4j_enabled": True,
            "object_storage_enabled": True,
        }
    )
    fields.update(overrides)
    return Settings(**fields)


class _SavepointCursor:
    def __init__(self, *, fail_on: str | None = None, fetchall_results: list[list[Any]] | None = None, description: list[tuple[str]] | None = None) -> None:
        self.executed: list[tuple[str, Any]] = []
        self._fail_on = fail_on
        self._fetchall = list(fetchall_results or [])
        self.description = description or []
        self.rowcount = 1

    def __enter__(self) -> _SavepointCursor:
        return self

    def __exit__(self, *_a: Any) -> bool:
        return False

    def execute(self, sql: str, params: Any = None) -> None:
        self.executed.append((sql, params))
        if self._fail_on and self._fail_on in sql:
            raise RuntimeError(f"forced failure on {self._fail_on}")

    def fetchall(self) -> list[Any]:
        return self._fetchall.pop(0) if self._fetchall else []


class _SavepointConn:
    def __init__(self, cur: _SavepointCursor) -> None:
        self.cur = cur
        self.transaction_count = 0

    def cursor(self) -> _SavepointCursor:
        return self.cur

    @contextmanager
    def transaction(self) -> Iterator[None]:
        self.transaction_count += 1
        yield


def _fake_pool(conn: _SavepointConn) -> Any:
    @contextmanager
    def _cm() -> Iterator[_SavepointConn]:
        yield conn

    return _cm


def test_erase_postgres_uses_correct_tables_savepoints_and_lesson_purge(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cur = _SavepointCursor(fail_on="review_approvals")
    conn = _SavepointConn(cur)
    monkeypatch.setattr(storage_core, "get_connection", _fake_pool(conn))

    res = compliance_dsar._erase_postgres("m-123", "proj-1")
    sqls = [sql for sql, _ in cur.executed]

    # Nonexistent pod_assignments must never appear; mission_pod_assignments must.
    assert not any("FROM pod_assignments " in s for s in sqls)
    assert any("DELETE FROM mission_pod_assignments WHERE mission_id = %s" in s for s in sqls)
    assert any("DELETE FROM review_approvals WHERE metadata_json->>'mission_id' = %s" in s for s in sqls)
    assert any("DELETE FROM mission_testdata_manifests WHERE mission_id = %s" in s for s in sqls)
    assert any("DELETE FROM knowledge_snapshots WHERE mission_id = %s" in s for s in sqls)
    assert any("DELETE FROM project_accepted_versions WHERE mission_id = %s" in s for s in sqls)
    assert any("DELETE FROM project_work_items WHERE mission_id = %s" in s for s in sqls)
    assert any("DELETE FROM agent_runtime_events" in s for s in sqls)
    assert any("DELETE FROM mission_knowledge WHERE content_json->>'mission_id' = %s" in s for s in sqls)

    # Savepoint isolation: failure on review_approvals did NOT abort missions scrub!
    assert conn.transaction_count >= len(compliance_dsar._ERASABLE_PG_TABLES) + 4
    assert res["missions_scrubbed"] == 1
    assert res["status"] == "partial"
    assert res["errors"] == ["review_approvals:RuntimeError"]


def test_export_subject_data_queries_report_json_and_separates_secrets_from_subject_pii(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime(2026, 12, 1, tzinfo=UTC)
    mission_rows = [
        (
            "m-1",
            "Owner alice@example.com contacted bob@other.org using sk-live-1234567890abcdef1234",
            "python",
            {"api_key": "top-secret", "created_by": "alice@example.com"},
            "proj-1",
            "COMPLETE",
            now,
        )
    ]
    cur = _SavepointCursor(
        fetchall_results=[mission_rows, [], [], [], [], []],
        description=[
            ("mission_id",),
            ("prompt",),
            ("requested_target_language",),
            ("metadata_json",),
            ("project_id",),
            ("state",),
            ("created_at",),
        ],
    )
    monkeypatch.setattr(storage_core, "get_connection", _fake_pool(_SavepointConn(cur)))

    # Default mode: subject's own email is preserved, third-party email redacted, secrets stripped.
    bundle = compliance_dsar.export_subject_data(_settings(), subject_id="alice@example.com")
    audit_sql = [sql for sql, _ in cur.executed if "mission_audit_reports" in sql][0]
    assert "report_json" in audit_sql
    assert "summary" not in audit_sql
    dumped = json.dumps(bundle)
    assert "alice@example.com" in dumped
    assert "bob@other.org" not in dumped
    assert "top-secret" not in dumped
    assert "sk-live-1234567890abcdef1234" not in dumped

    # Full Art. 15/20 personal data export mode: preserves personal data, still strips secrets.
    cur2 = _SavepointCursor(
        fetchall_results=[mission_rows, [], [], [], [], []],
        description=cur.description,
    )
    monkeypatch.setattr(storage_core, "get_connection", _fake_pool(_SavepointConn(cur2)))
    full_bundle = compliance_dsar.export_subject_data(
        _settings(), subject_id="alice@example.com", include_subject_pii=True
    )
    assert full_bundle["redaction_mode"] == "secrets_only"
    full_dump = json.dumps(full_bundle)
    assert "alice@example.com" in full_dump
    assert "bob@other.org" in full_dump
    assert "top-secret" not in full_dump
    assert "sk-live-1234567890abcdef1234" not in full_dump


def test_erase_object_store_paginates_chunks_at_1000_and_reports_legal_hold(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    list_calls: list[dict[str, Any]] = []
    delete_batches: list[int] = []

    class _FakeS3:
        def list_objects_v2(self, **kwargs: Any) -> dict[str, Any]:
            list_calls.append(kwargs)
            if "ContinuationToken" not in kwargs:
                return {
                    "Contents": [{"Key": f"missions/m-big/k-{i}"} for i in range(1200)],
                    "IsTruncated": True,
                    "NextContinuationToken": "tok-2",
                }
            return {
                "Contents": [{"Key": f"missions/m-big/k-{i}"} for i in range(1200, 2100)],
                "IsTruncated": False,
            }

        def delete_objects(self, **kwargs: Any) -> dict[str, Any]:
            objs = kwargs["Delete"]["Objects"]
            delete_batches.append(len(objs))
            if len(delete_batches) == 3:
                return {
                    "Errors": [
                        {
                            "Key": objs[0]["Key"],
                            "Code": "AccessDenied",
                            "Message": "Object is protected by Legal Hold",
                        }
                    ]
                }
            return {"Deleted": objs}

    monkeypatch.setattr(object_store, "_s3_client", lambda _s: _FakeS3())
    res = compliance_dsar._erase_object_store(_settings(), "m-big")

    assert len(list_calls) == 2
    assert list_calls[1]["ContinuationToken"] == "tok-2"
    assert delete_batches == [1000, 1000, 100]
    assert res["status"] == "partial"
    assert res["deleted_objects"] == 2099
    assert res["failed_objects"] == 1
    assert res["legal_hold_retained"] == 1


def test_erase_redis_closes_client_in_finally(monkeypatch: pytest.MonkeyPatch) -> None:
    closed = {"called": False}

    class _ClosingRedis:
        def scan_iter(self, **_kw: Any) -> list[str]:
            raise RuntimeError("redis error")

        def close(self) -> None:
            closed["called"] = True

    monkeypatch.setitem(sys.modules, "redis", SimpleNamespace(from_url=lambda *_a, **_kw: _ClosingRedis()))
    res = compliance_dsar._erase_redis(_settings(), "m-redis")
    assert res["status"] == "error"
    assert closed["called"] is True


def test_erase_filesystem_removes_delivery_blocked_dep_cache_and_rir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    delivery = tmp_path / "output"
    ws = tmp_path / "workspaces"
    dep_cache = tmp_path / "dep-cache"
    rir_root = tmp_path / "rir"
    for p in (
        delivery / ".sow",
        delivery / "m-fs",
        delivery / ".blocked" / "m-fs",
        ws / "m-fs",
        dep_cache / "m-fs",
        rir_root / "missions" / "m-fs",
    ):
        p.mkdir(parents=True, exist_ok=True)
    (delivery / ".sow" / "m-fs.json").write_text("{}", encoding="utf-8")
    (delivery / "m-fs" / "bundle.zip").write_text("x", encoding="utf-8")
    (delivery / ".blocked" / "m-fs" / "bad.py").write_text("x", encoding="utf-8")
    (dep_cache / "m-fs" / "wheel.whl").write_text("x", encoding="utf-8")
    (rir_root / "missions" / "m-fs" / "ir.json").write_text("{}", encoding="utf-8")

    monkeypatch.setenv("DEPENDENCY_PROVISIONER_CACHE_ROOT", str(dep_cache))
    monkeypatch.setenv("REFINED_IR_STORE_PATH", str(rir_root))
    settings = _settings(tmp_path)

    res = compliance_dsar._erase_filesystem(settings, "m-fs")
    assert res["status"] == "erased"
    assert len(res["removed"]) == 6
    assert not (delivery / "m-fs").exists()
    assert not (delivery / ".blocked" / "m-fs").exists()
    assert not (dep_cache / "m-fs").exists()
    assert not (rir_root / "missions" / "m-fs").exists()


def test_erase_qdrant_and_milvus_purge_mission_lessons(monkeypatch: pytest.MonkeyPatch) -> None:
    q_payloads: list[dict[str, Any]] = []
    monkeypatch.setattr(
        qdrant_store,
        "_request_json",
        lambda _s, _m, _p, payload=None: q_payloads.append(payload or {}) or {"status": "ok"},
    )
    m_filters: list[str] = []
    monkeypatch.setattr(
        milvus_store,
        "_client",
        lambda _s: SimpleNamespace(delete=lambda **kw: m_filters.append(str(kw.get("filter", "")))),
    )
    monkeypatch.setattr(neo4j_store, "_execute_cypher", lambda *_a, **_kw: [])
    monkeypatch.setattr(storage, "fetch_mission", lambda *_a: MissionRecord(
        mission_id="m-lesson", prompt="p", project_id="p-1", state=MissionState.complete,
        created_at=datetime(2026, 12, 1, tzinfo=UTC),
    ))

    assert compliance_dsar._erase_qdrant(_settings(), "m-lesson")["status"] == "erased"
    assert any(
        cond.get("key") == "content.mission_id"
        for cond in q_payloads[0]["filter"]["should"]
    )
    assert compliance_dsar._erase_milvus(_settings(), "m-lesson")["status"] == "erased"
    assert len(m_filters) == 2
    assert 'mission_id == "m-lesson"' in m_filters[0]
    assert '"mission_id": "m-lesson"' in m_filters[1]


def test_erase_mission_data_end_to_end_records_tombstone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cur = _SavepointCursor()
    monkeypatch.setattr(storage_core, "get_connection", _fake_pool(_SavepointConn(cur)))
    monkeypatch.setattr(
        storage,
        "fetch_mission",
        lambda _s, mid: MissionRecord(
            mission_id=mid,
            prompt="p",
            project_id="proj-e2e",
            state=MissionState.complete,
            created_at=datetime(2026, 12, 1, tzinfo=UTC),
        ),
    )
    monkeypatch.setattr(
        storage,
        "create_agent_action_event",
        lambda _s, **kw: {"event_id": "tomb-e2e", "event_type": kw["event_type"]},
    )
    settings = _settings(
        tmp_path,
        qdrant_enabled=False,
        milvus_enabled=False,
        neo4j_enabled=False,
        object_storage_enabled=False,
        redis_url="",
    )
    res = compliance_dsar.erase_mission_data(settings, "m-e2e", actor_id="dpo-1")
    assert res["tombstone_event_id"] == "tomb-e2e"
    assert res["stores"]["postgres"]["status"] == "erased"
    assert res["stores"]["qdrant"]["status"] == "skipped"
