"""Unit tests for v3.0.0 storage hardening (strip_vault, primary recovery, SQL summary, NUL-safe JSONB)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

import pytest
from orchestrator import (
    storage,
    storage_agents,
    storage_core,
    storage_logicnodes,
    storage_missions,
    storage_projects,
)
from orchestrator.models import MissionState
from orchestrator.settings import load_settings


class _DummyCursor:
    def __init__(self, *, fetchone_seq: list[Any] | None = None, fetchall_seq: list[list[Any]] | None = None) -> None:
        self.executed: list[tuple[str, Any]] = []
        self._fetchone = list(fetchone_seq or [])
        self._fetchall = list(fetchall_seq or [])
        self.rowcount = 1

    def __enter__(self) -> _DummyCursor:
        return self

    def __exit__(self, *_a: Any) -> bool:
        return False

    def execute(self, sql: str, params: Any = None) -> None:
        self.executed.append((sql, params))

    def executemany(self, sql: str, params: Any = None) -> None:
        self.executed.append((sql, list(params or [])))

    def fetchone(self) -> Any:
        return self._fetchone.pop(0) if self._fetchone else None

    def fetchall(self) -> list[Any]:
        return self._fetchall.pop(0) if self._fetchall else []


class _DummyConn:
    def __init__(self, cur: _DummyCursor) -> None:
        self.cur = cur

    def cursor(self) -> _DummyCursor:
        return self.cur

    @contextmanager
    def transaction(self) -> Iterator[None]:
        yield


def _pool_cm(conn: _DummyConn) -> Any:
    @contextmanager
    def _cm() -> Iterator[_DummyConn]:
        yield conn

    return _cm


def test_locked_metadata_txn_strips_vault_before_persist() -> None:
    now = datetime(2026, 12, 1, tzinfo=UTC)
    existing_row = ("m-vault", "prompt", "python", {"project_id": "p1"}, "p1", "RUNNING", now)
    updated_row = ("m-vault", "prompt", "python", {"project_id": "p1", "note": "ok"}, "p1", "RUNNING", now)
    cur = _DummyCursor(fetchone_seq=[existing_row, updated_row])
    conn = _DummyConn(cur)

    def _updater(meta: dict[str, Any], _mission: Any) -> dict[str, Any]:
        return {**meta, "note": "ok", "vault": {"gemini_api_key": "secret-leak"}}

    res = storage_missions._run_locked_metadata_txn(conn, "m-vault", _updater)
    assert res is not None
    update_params = [params for sql, params in cur.executed if "UPDATE missions" in sql][0]
    persisted_json = json.loads(update_params[0])
    assert "vault" not in persisted_json
    assert persisted_json["note"] == "ok"


def test_list_missions_in_states_routes_to_primary_not_read_replica(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    primary_used = {"called": False}
    now = datetime(2026, 12, 1, tzinfo=UTC)
    cur = _DummyCursor(fetchall_seq=[[("m-1", "p", "python", {}, "p1", "RUNNING", now)]])

    @contextmanager
    def _primary() -> Iterator[_DummyConn]:
        primary_used["called"] = True
        yield _DummyConn(cur)

    @contextmanager
    def _fail_read() -> Iterator[Any]:
        raise AssertionError("list_missions_in_states must never use read replica")

    monkeypatch.setattr(storage_missions, "get_connection", _primary)
    monkeypatch.setattr(storage_missions, "get_read_connection", _fail_read)
    monkeypatch.setattr(storage_core, "_read_pool", object())

    rows = storage_missions.list_missions_in_states(load_settings(), [MissionState.running], 10)
    assert primary_used["called"] is True
    assert len(rows) == 1


def test_get_read_connection_falls_back_to_primary_when_replica_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _BrokenReadPool:
        @contextmanager
        def connection(self) -> Iterator[Any]:
            raise RuntimeError("replica offline")
            yield  # pragma: no cover

    primary_sentinel = object()

    @contextmanager
    def _primary() -> Iterator[Any]:
        yield primary_sentinel

    monkeypatch.setattr(storage_core, "_read_pool", _BrokenReadPool())
    monkeypatch.setattr(storage_core, "get_connection", _primary)

    with storage_core.get_read_connection() as conn:
        assert conn is primary_sentinel


def test_list_missions_summary_applies_sql_filters_and_strips_heavy_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime(2026, 12, 1, tzinfo=UTC)
    cur = _DummyCursor(fetchall_seq=[[("m-2", "p", "python", {"tenant_id": "t1"}, "p1", "COMPLETE", now)]])
    monkeypatch.setattr(storage_missions, "_read_conn", _pool_cm(_DummyConn(cur)))

    rows = storage.list_missions_summary(
        load_settings(),
        limit=25,
        state="complete",
        project_id="p1",
        tenant_id="t1",
        exclude_system=True,
        offset=5,
    )
    assert len(rows) == 1
    sql, params = cur.executed[0]
    assert "metadata_json - %s::text[]" in sql
    assert "state = %s" in sql
    assert "project_id = %s" in sql
    assert "metadata_json ->> 'tenant_id' = %s" in sql
    assert "mission_id <> ALL(%s)" in sql
    assert params[-2:] == (25, 5)


def test_nul_bytes_stripped_in_agents_projects_and_logicnodes_jsonb(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime(2026, 12, 1, tzinfo=UTC)
    cur_agents = _DummyCursor(
        fetchone_seq=[
            None,
            ("AGENT-01-PM", "BUSY", 1, 50, ["m-1"], {"note": "ab"}, now, now),
        ]
    )
    monkeypatch.setattr(storage_agents, "get_connection", _pool_cm(_DummyConn(cur_agents)))
    storage_agents.upsert_agent_heartbeat(
        load_settings(), "AGENT-01-PM", "BUSY", 1, 50, ["m-1"], {"note": "a\x00b"}, now.isoformat()
    )
    for _sql, params in cur_agents.executed:
        assert "\\u0000" not in str(params)

    cur_proj = _DummyCursor(fetchone_seq=[("p1", "name", "src", "active", {}, {}, now, now)])
    monkeypatch.setattr(storage_projects, "get_connection", _pool_cm(_DummyConn(cur_proj)))
    storage_projects.upsert_project(
        load_settings(), project_id="p1", metadata={"bad": "x\x00y"}
    )
    assert "\\u0000" not in str(cur_proj.executed[0][1])

    cur_ln = _DummyCursor(fetchone_seq=[("m1", "n1", {"code": "ab"}, now)])
    monkeypatch.setattr(storage_logicnodes, "get_connection", _pool_cm(_DummyConn(cur_ln)))
    storage_logicnodes.upsert_logicnode(
        load_settings(), "m1", "n1", {"code": "a\x00b"}, now.isoformat()
    )
    assert "\\u0000" not in str(cur_ln.executed[0][1])


def test_diagnostics_tables_and_fallback_migration_version(monkeypatch: pytest.MonkeyPatch) -> None:
    for tbl in ("project_decisions", "project_accepted_versions", "knowledge_packs", "knowledge_snapshots", "agent_runtime_events"):
        assert tbl in storage_core._DIAGNOSTIC_TABLES
    monkeypatch.setattr(storage_core.migrations, "_load_migrations", lambda _d: (_ for _ in ()).throw(RuntimeError("boom")))
    assert storage_core._load_default_migration_meta() == ("017", 17)
