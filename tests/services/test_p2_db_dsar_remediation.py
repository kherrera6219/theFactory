"""Tests for Phase 2 DB integrity, transactional migrations, V021, DSAR & storage hardening."""

from __future__ import annotations

import json
import sys
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator

import pytest
from orchestrator import (
    compliance_dsar,
    knowledge_pack_pg_queries,
    knowledge_pack_pg_store,
    migrations,
    storage_artifacts,
    storage_core,
    storage_epics,
    storage_nightshift,
    storage_projects,
    storage_sprints,
)
from orchestrator.settings import Settings, load_settings

REPO_ROOT = Path(__file__).resolve().parents[2]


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
            "object_storage_enabled": False,
            "object_storage_local_fallback_enabled": True,
            "object_storage_prefix": "missions",
            "qdrant_enabled": False,
            "milvus_enabled": False,
            "neo4j_enabled": False,
        }
    )
    fields.update(overrides)
    return Settings(**fields)


class _Cur:
    def __init__(
        self,
        *,
        fetchone_seq: list[Any] | None = None,
        fetchall_seq: list[list[Any]] | None = None,
        description: list[tuple[str]] | None = None,
        fail_on: str | None = None,
        rowcount: int = 1,
    ) -> None:
        self.executed: list[tuple[str, Any]] = []
        self._fetchone = list(fetchone_seq or [])
        self._fetchall = list(fetchall_seq or [])
        self.description = description or []
        self._fail_on = fail_on
        self.rowcount = rowcount

    def execute(self, sql: str, params: Any = None) -> None:
        self.executed.append((sql, params))
        if self._fail_on and self._fail_on in sql:
            raise RuntimeError(f"boom:{self._fail_on}")

    def fetchone(self) -> Any:
        return self._fetchone.pop(0) if self._fetchone else None

    def fetchall(self) -> list[Any]:
        return self._fetchall.pop(0) if self._fetchall else []

    def __enter__(self) -> _Cur:
        return self

    def __exit__(self, *_: Any) -> bool:
        return False


class _Txn:
    def __init__(self, conn: _Conn) -> None:
        self._conn = conn

    def __enter__(self) -> _Txn:
        self._conn.tx_started += 1
        return self

    def __exit__(self, exc_type: Any, *_: Any) -> bool:
        if exc_type is not None:
            self._conn.tx_rolled_back += 1
        else:
            self._conn.tx_committed += 1
        return False


class _Conn:
    def __init__(self, cur: _Cur) -> None:
        self._cur = cur
        self.tx_started = 0
        self.tx_committed = 0
        self.tx_rolled_back = 0

    def cursor(self) -> _Cur:
        return self._cur

    def transaction(self) -> _Txn:
        return _Txn(self)

    def __enter__(self) -> _Conn:
        return self

    def __exit__(self, *_: Any) -> bool:
        return False


def _patch_conn(monkeypatch: pytest.MonkeyPatch, mod: Any, conn: _Conn) -> None:
    @contextmanager
    def _get() -> Iterator[_Conn]:
        yield conn

    monkeypatch.setattr(mod, "get_connection", _get)


# ---------------------------------------------------------------------------
# 1. H-20: Transactional migrations & -- notx / CONCURRENTLY opt-out
# ---------------------------------------------------------------------------


def test_migrations_wraps_regular_script_in_transaction_and_rolls_back(tmp_path: Path) -> None:
    (tmp_path / "V001_ok.sql").write_text("CREATE TABLE a (id INT);", encoding="utf-8")
    cur_ok = _Cur(fetchall_seq=[[]])
    conn_ok = _Conn(cur_ok)
    migrations.apply_migrations(_make_settings(), connect=lambda _s: conn_ok, migrations_dir=tmp_path)
    assert conn_ok.tx_started == 1
    assert conn_ok.tx_committed == 1
    assert conn_ok.tx_rolled_back == 0

    (tmp_path / "V002_bad.sql").write_text("FAIL_HERE;", encoding="utf-8")
    cur_bad = _Cur(fetchall_seq=[[]], fail_on="FAIL_HERE")
    conn_bad = _Conn(cur_bad)
    with pytest.raises(RuntimeError, match="boom:FAIL_HERE"):
        migrations.apply_migrations(_make_settings(), connect=lambda _s: conn_bad, migrations_dir=tmp_path)
    assert conn_bad.tx_started == 2
    assert conn_bad.tx_committed == 1
    assert conn_bad.tx_rolled_back == 1
    assert any("pg_advisory_unlock" in q for q, _ in cur_bad.executed)


def test_migrations_skips_transaction_for_notx_and_concurrently(tmp_path: Path) -> None:
    (tmp_path / "V001_notx.sql").write_text(
        "-- notx\n-- comment\nSELECT 1;", encoding="utf-8"
    )
    (tmp_path / "V002_conc.sql").write_text(
        "CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_x ON t (c);", encoding="utf-8"
    )
    cur = _Cur(fetchall_seq=[[]])
    conn = _Conn(cur)
    migrations.apply_migrations(_make_settings(), connect=lambda _s: conn, migrations_dir=tmp_path)
    assert conn.tx_started == 0
    assert conn.tx_committed == 0
    assert sum("INSERT INTO schema_migrations" in q for q, _ in cur.executed) == 2


# ---------------------------------------------------------------------------
# 2. H-18: Immutable audit report insert (DO NOTHING + re-select)
# ---------------------------------------------------------------------------


def test_upsert_audit_report_keeps_a_changed_result_as_a_new_revision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime(2026, 12, 30, tzinfo=UTC)
    existing_row = ("m-1", "aud-1", "PASS", {"score": 99}, now)
    revision_row = ("m-1", "aud-1.r0", "FAIL", {"score": 1}, now)
    cur = _Cur(fetchone_seq=[None, existing_row, revision_row])
    _patch_conn(monkeypatch, storage_artifacts, _Conn(cur))

    res = storage_artifacts.upsert_audit_report(
        _make_settings(), "m-1", "aud-1", "FAIL", {"score": 1}, now.isoformat()
    )
    assert res["status"] == "FAIL"
    assert res["report"] == {"score": 1}
    assert all("DO UPDATE" not in sql for sql, _params in cur.executed)
    assert str(cur.executed[2][1][1]).startswith("aud-1.r")

    # Sending the latest result again returns the stored row and inserts nothing.
    cur_retry = _Cur(fetchone_seq=[None, existing_row])
    _patch_conn(monkeypatch, storage_artifacts, _Conn(cur_retry))
    retry = storage_artifacts.upsert_audit_report(
        _make_settings(), "m-1", "aud-1", "PASS", {"score": 99}, now.isoformat()
    )
    assert retry["audit_id"] == "aud-1"
    assert len(cur_retry.executed) == 2

    # Conflict without existing row fails closed
    cur_missing = _Cur(fetchone_seq=[None, None])
    _patch_conn(monkeypatch, storage_artifacts, _Conn(cur_missing))
    with pytest.raises(RuntimeError, match="without existing row"):
        storage_artifacts.upsert_audit_report(
            _make_settings(), "m-1", "aud-x", "PASS", {}, now.isoformat()
        )


# ---------------------------------------------------------------------------
# 3. H-19: DSAR V018-V020 coverage, .artifact-store legal hold, Redis boundary
# ---------------------------------------------------------------------------


def test_dsar_export_and_erase_cover_v310_tables_and_artifact_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _make_settings(tmp_path)
    store_dir = settings.delivery_dir / ".artifact-store" / "missions" / "m-1"
    store_dir.mkdir(parents=True)
    # Normal file (should be removed)
    norm_file = store_dir / "artifact.txt"
    norm_file.write_text("erasable", encoding="utf-8")
    norm_meta = store_dir / "artifact.txt.meta.json"
    norm_meta.write_text(json.dumps({"legal_hold": False}), encoding="utf-8")
    # Legal-hold file (must be retained)
    held_file = store_dir / "audit.json"
    held_file.write_text('{"verdict":"FAIL"}', encoding="utf-8")
    held_meta = store_dir / "audit.json.meta.json"
    held_meta.write_text(json.dumps({"legal_hold": True}), encoding="utf-8")

    fs_res = compliance_dsar._erase_filesystem(settings, "m-1")
    assert fs_res["status"] == "partial"
    assert fs_res["legal_hold_retained"] == 1
    assert not norm_file.exists()
    assert not norm_meta.exists()
    assert held_file.exists()
    assert held_meta.exists()

    # Postgres erasure hits all V018-V020 tables
    cur = _Cur(rowcount=1)
    _patch_conn(monkeypatch, storage_core, _Conn(cur))
    pg_res = compliance_dsar._erase_postgres("m-1", "proj-1")
    assert pg_res["status"] == "erased"
    for key in (
        "mission_review_batches",
        "project_workflow_recordings",
        "project_epic_components",
        "project_sprint_items",
        "project_sprints",
        "project_merge_queue",
        "nightshift_proposals",
        "nightshift_runs",
    ):
        assert key in pg_res["deleted_rows"]

    # Export queries all V018-V020 + artifact/QC/review tables
    now = datetime(2026, 12, 30, tzinfo=UTC)
    exp_cur = _Cur(
        fetchall_seq=[[("m-1", "p", "python", {}, "proj-1", "COMPLETE", now)]],
        description=[("mission_id",), ("prompt",), ("requested_target_language",), ("metadata_json",), ("project_id",), ("state",), ("created_at",)],
    )
    _patch_conn(monkeypatch, storage_core, _Conn(exp_cur))
    bundle = compliance_dsar.export_subject_data(settings, mission_id="m-1", project_id="proj-1")
    for section in (
        "review_approvals",
        "mission_build_artifacts",
        "mission_runtime_qc",
        "project_sprints",
        "project_sprint_items",
        "project_merge_queue",
        "project_epics",
        "project_epic_components",
        "mission_review_batches",
        "project_workflow_recordings",
        "nightshift_runs",
        "nightshift_proposals",
    ):
        assert section in bundle


def test_dsar_redis_avoids_prefix_collision(monkeypatch: pytest.MonkeyPatch) -> None:
    deleted: list[str] = []

    class _Redis:
        def scan_iter(self, match: str, count: int) -> list[str]:
            if match == "mission:m-1:*":
                return ["mission:m-1:state", "mission:m-10:state", "mission:m-1-sub:x"]
            if match == "mission-vault:m-1":
                return ["mission-vault:m-1"]
            return []

        def delete(self, key: str) -> int:
            deleted.append(key)
            return 1

        def close(self) -> None:
            return None

    monkeypatch.setitem(sys.modules, "redis", SimpleNamespace(from_url=lambda *_a, **_kw: _Redis()))
    res = compliance_dsar._erase_redis(_make_settings(), "m-1")
    assert res["status"] == "erased"
    assert res["deleted_keys"] == 2
    assert set(deleted) == {"mission:m-1:state", "mission-vault:m-1"}


# ---------------------------------------------------------------------------
# 4. V021 DDL & storage_core diagnostics metadata
# ---------------------------------------------------------------------------


def test_v021_migration_sql_and_storage_core_diagnostics() -> None:
    sql_path = (
        REPO_ROOT
        / "services"
        / "orchestrator"
        / "orchestrator"
        / "migrations"
        / "V021_v310_integrity_indexes_and_constraints.sql"
    )
    sql = sql_path.read_text(encoding="utf-8")
    assert "CONCURRENTLY" not in sql.upper()
    assert "NUMERIC(12, 6)" in sql
    assert "ON DELETE SET NULL" in sql
    assert "weekly_cap_usd >= nightly_cap_usd" in sql
    assert "BEFORE TRUNCATE" in sql
    assert "insufficient_privilege" in sql
    assert "idx_missions_tenant_created" in sql
    assert "idx_missions_last_chain_event_active" in sql
    assert migrations._uses_transaction(sql) is True

    for table in (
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
    ):
        assert table in storage_core._DIAGNOSTIC_TABLES


# ---------------------------------------------------------------------------
# 5. storage_sprints, storage_epics, storage_projects, storage_nightshift
# ---------------------------------------------------------------------------


def test_storage_sprints_nullable_completed_at_and_locks(monkeypatch: pytest.MonkeyPatch) -> None:
    now = datetime(2026, 12, 30, tzinfo=UTC)
    row = (
        "mq-1", "proj-1", None, "spr-1", "spi-1", "m-1",
        "feat/x", "abc", "main", None, None, "queued", 1, [], {}, "op", now, None,
    )
    item = storage_sprints._row_to_merge_queue_item(row)
    assert item["completed_at"] is None

    # Cross-project conflict raises ValueError
    cur = _Cur(fetchone_seq=[None])
    _patch_conn(monkeypatch, storage_sprints, _Conn(cur))
    with pytest.raises(ValueError, match="different project"):
        storage_sprints.create_project_sprint(_make_settings(), project_id="proj-2", title="X", sprint_id="spr-1")
    assert "WHERE project_sprints.project_id = EXCLUDED.project_id" in cur.executed[1][0]

    cur2 = _Cur(fetchone_seq=[None])
    _patch_conn(monkeypatch, storage_sprints, _Conn(cur2))
    with pytest.raises(ValueError, match="different project"):
        storage_sprints.upsert_sprint_item(
            _make_settings(), sprint_id="spr-1", project_id="proj-2", title="T", objective="O", sprint_item_id="spi-1"
        )
    assert "WHERE project_sprint_items.project_id = EXCLUDED.project_id" in cur2.executed[0][0]

    # enqueue_merge_queue_item locks parent projects row FOR UPDATE
    cur3 = _Cur(fetchone_seq=[(2,), (*row[:12], 2, *row[13:])])
    _patch_conn(monkeypatch, storage_sprints, _Conn(cur3))
    storage_sprints.enqueue_merge_queue_item(
        _make_settings(), project_id="proj-1", mission_id="m-1",
        source_branch="feat/x", source_commit="abc", target_branch="main",
    )
    assert any("FROM projects WHERE project_id = %s FOR UPDATE" in q for q, _ in cur3.executed)


def test_storage_epics_batch_load_and_cross_project_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    now = datetime(2026, 12, 30, tzinfo=UTC)
    ep1 = ("epic-1", "proj-1", "E1", "DRAFT_RFC", True, False, 1.0, None, {}, {}, {}, {}, {}, now, now)
    ep2 = ("epic-2", "proj-1", "E2", "DRAFT_RFC", True, False, 2.0, None, {}, {}, {}, {}, {}, now, now)
    comp1 = ("epic-1", "api", "API", "python", "api", [], 0.1, 0.0, None, None, None, None, "pending", False, {}, now)
    cur = _Cur(fetchall_seq=[[ep1, ep2], [comp1]])
    _patch_conn(monkeypatch, storage_epics, _Conn(cur))
    epics = storage_epics.list_project_epics(_make_settings(), "proj-1")
    assert len(cur.executed) == 2
    assert "WHERE epic_id = ANY(%s)" in cur.executed[1][0]
    assert len(epics[0]["components"]) == 1
    assert epics[1]["components"] == []

    cur_conflict = _Cur(fetchone_seq=[None])
    _patch_conn(monkeypatch, storage_epics, _Conn(cur_conflict))
    with pytest.raises(ValueError, match="different project"):
        storage_epics.upsert_project_epic(_make_settings(), project_id="proj-2", title="X", epic_id="epic-1")
    assert "WHERE project_epics.project_id = EXCLUDED.project_id" in cur_conflict.executed[1][0]

    cur_rec = _Cur(fetchone_seq=[None])
    _patch_conn(monkeypatch, storage_epics, _Conn(cur_rec))
    with pytest.raises(ValueError, match="different project"):
        storage_epics.upsert_workflow_recording(
            _make_settings(), project_id="proj-2", recording={"recording_id": "rec-1"}
        )
    assert "WHERE project_workflow_recordings.project_id = EXCLUDED.project_id" in cur_rec.executed[1][0]


def test_storage_projects_cross_project_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    cur_wi = _Cur(fetchone_seq=[None])
    _patch_conn(monkeypatch, storage_projects, _Conn(cur_wi))
    with pytest.raises(ValueError, match="different project"):
        storage_projects.upsert_work_item(_make_settings(), project_id="proj-2", title="T", work_item_id="wi-1")
    assert "WHERE project_work_items.project_id = EXCLUDED.project_id" in cur_wi.executed[0][0]

    cur_dec = _Cur(fetchone_seq=[None])
    _patch_conn(monkeypatch, storage_projects, _Conn(cur_dec))
    with pytest.raises(ValueError, match="different project"):
        storage_projects.upsert_project_decision(
            _make_settings(), project_id="proj-2", decision_key="k", title="T", value="v", decision_id="dec-1"
        )
    assert "WHERE project_decisions.project_id = EXCLUDED.project_id" in cur_dec.executed[1][0]


def test_storage_nightshift_parent_lock_window_and_degraded_digest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime(2026, 12, 30, tzinfo=UTC)
    run_row = ("nsr-1", "system-nightshift-nsr-1", "proj-1", None, None, "tier4_economy", 0.5, 0.0, "running", {}, now, None)
    cur = _Cur(fetchone_seq=[None, (0.0, True), (0.0,), (0.0, True), (0.0,), run_row])
    _patch_conn(monkeypatch, storage_nightshift, _Conn(cur))
    storage_nightshift.create_nightshift_run_with_budget_lock(_make_settings(), project_id="proj-1")
    assert any("FROM projects WHERE project_id = %s FOR UPDATE" in q for q, _ in cur.executed)
    assert any("e.created_at >= %s" in q for q, _ in cur.executed)

    @contextmanager
    def _boom() -> Iterator[Any]:
        raise RuntimeError("pg offline")
        yield  # pragma: no cover

    monkeypatch.setattr(storage_nightshift, "get_read_connection", _boom)
    digest = storage_nightshift.get_nightshift_global_digest(_make_settings())
    assert digest["degraded"] is True
    assert digest["error"] == "RuntimeError"


# ---------------------------------------------------------------------------
# 6. knowledge_pack_pg_queries clamped LIMIT parameters
# ---------------------------------------------------------------------------


def test_knowledge_pack_pg_queries_clamp_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    cur = _Cur()
    monkeypatch.setattr(knowledge_pack_pg_queries, "_get_connection", lambda: _Conn(cur))
    store = knowledge_pack_pg_store.PostgresKnowledgePackStore()
    store.list_revisions("pk", limit=99999)
    assert "LIMIT %s" in cur.executed[-1][0] and cur.executed[-1][1][-1] == 500
    store.list_jobs(limit=0)
    assert "LIMIT %s" in cur.executed[-1][0] and cur.executed[-1][1][-1] == 1
    store.list_eligible_documents(scope="organization", owner="default", limit=99999)
    assert "LIMIT %s" in cur.executed[-1][0] and cur.executed[-1][1][-1] == 2000
    store.list_document_chunks("doc-1", limit=99999)
    assert "LIMIT %s" in cur.executed[-1][0] and cur.executed[-1][1][-1] == 2000
