"""Unit tests for Phase 2 PostgreSQL read-replica pool & query routing."""
from __future__ import annotations

import importlib
import sys
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services" / "orchestrator"))

orchestrator_settings = importlib.import_module("orchestrator.settings")
storage_core = importlib.import_module("orchestrator.storage_core")
storage_missions = importlib.import_module("orchestrator.storage_missions")
models = importlib.import_module("orchestrator.models")

Settings = orchestrator_settings.Settings
MissionRecord = models.MissionRecord
MissionState = models.MissionState


def _settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "redis_url": "redis://redis:6379/0",
        "postgres_url": "postgresql://postgres:postgres@pg-primary:5432/ulr",
        "intake_stream": "missions.intake",
        "state_stream": "missions.state",
        "max_stream_len": 1000,
        "consumer_group": "orchestrator",
        "consumer_name": "orchestrator-test",
        "auto_transition_enabled": True,
        "transition_step_seconds": 1.0,
        "intake_topic": "intake.feature_contract.created",
        "default_priority": "NORMAL",
        "producer_name": "orchestrator",
        "event_schema_path": Path("."),
        "topics_path": Path("."),
        "admin_api_key": "",
        "internal_service_api_key": "",
        "readonly_api_key": "",
        "extra_api_keys": "",
    }
    base.update(overrides)
    return Settings(**base)


class _FakeCursor:
    def __init__(
        self,
        *,
        fetchone_val: Any = None,
        fetchall_val: list[Any] | None = None,
    ) -> None:
        self.executed: list[tuple[str, Any]] = []
        self._fetchone_val = fetchone_val
        self._fetchall_val = fetchall_val if fetchall_val is not None else []

    def execute(self, query: str, params: Any = None) -> None:
        self.executed.append((query, params))

    def fetchone(self) -> Any:
        return self._fetchone_val

    def fetchall(self) -> list[Any]:
        return list(self._fetchall_val)

    def __enter__(self) -> _FakeCursor:
        return self

    def __exit__(self, *_args: Any) -> bool:
        return False


class _FakeConn:
    def __init__(self, cursor: _FakeCursor, label: str = "conn") -> None:
        self._cursor = cursor
        self.label = label
        self.autocommit = False
        self.prepare_threshold: int | None = 5
        self.returned_to_pool = False

    def cursor(self) -> _FakeCursor:
        return self._cursor

    @contextmanager
    def transaction(self) -> Any:
        yield self

    def __enter__(self) -> _FakeConn:
        return self

    def __exit__(self, *_args: Any) -> bool:
        self.returned_to_pool = True
        return False


class _FakePool:
    def __init__(
        self,
        conn: _FakeConn,
        *,
        stats: dict[str, int] | None = None,
        close_error: Exception | None = None,
        stats_error: Exception | None = None,
        **kwargs: Any,
    ) -> None:
        self.conn = conn
        self.kwargs = kwargs
        self.closed = False
        self.borrow_count = 0
        self._stats = stats
        self._close_error = close_error
        self._stats_error = stats_error

    def connection(self) -> _FakeConn:
        self.borrow_count += 1
        return self.conn

    def get_stats(self) -> dict[str, int]:
        if self._stats_error is not None:
            raise self._stats_error
        return dict(self._stats or {})

    def close(self) -> None:
        self.closed = True
        if self._close_error is not None:
            raise self._close_error


@pytest.fixture(autouse=True)
def _reset_pools() -> Any:
    storage_core.close_connection_pool()
    yield
    storage_core.close_connection_pool()


def test_load_settings_parses_and_clamps_read_pool_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POSTGRES_READ_URL", "  postgresql://ro:ro@pg-replica:5432/ulr  ")
    monkeypatch.setenv("DB_READ_POOL_MIN_SIZE", "-3")
    monkeypatch.setenv("DB_READ_POOL_MAX_SIZE", "0")

    loaded = orchestrator_settings.load_settings()

    assert loaded.postgres_read_url == "postgresql://ro:ro@pg-replica:5432/ulr"
    assert loaded.db_read_pool_min_size == 0
    assert loaded.db_read_pool_max_size == 1


@pytest.mark.parametrize(
    "read_url",
    [
        "",
        "   ",
        "postgresql://postgres:postgres@pg-primary:5432/ulr",
        "  postgresql://postgres:postgres@pg-primary:5432/ulr  ",
    ],
)
def test_read_pool_not_opened_when_blank_or_same_as_primary(
    monkeypatch: pytest.MonkeyPatch,
    read_url: str,
) -> None:
    created: list[dict[str, Any]] = []

    def _factory(**kwargs: Any) -> _FakePool:
        created.append(kwargs)
        return _FakePool(_FakeConn(_FakeCursor()), **kwargs)

    monkeypatch.setattr(storage_core, "ConnectionPool", _factory)
    storage_core.init_connection_pool(_settings(postgres_read_url=read_url))

    assert len(created) == 1
    assert storage_core._pool is not None
    assert storage_core._read_pool is None


def test_read_pool_opened_with_pgbouncer_safe_kwargs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DB_POOL_STARTUP_OPTIONS", raising=False)
    created: list[dict[str, Any]] = []

    def _factory(**kwargs: Any) -> _FakePool:
        created.append(kwargs)
        return _FakePool(_FakeConn(_FakeCursor()), **kwargs)

    monkeypatch.setattr(storage_core, "ConnectionPool", _factory)
    read_url = "postgresql://ro:ro@pg-replica:5432/ulr"
    storage_core.init_connection_pool(
        _settings(
            postgres_read_url=read_url,
            db_pool_min_size=2,
            db_pool_max_size=8,
            db_read_pool_min_size=1,
            db_read_pool_max_size=12,
        )
    )

    assert len(created) == 2
    primary_kw, read_kw = created
    assert primary_kw["conninfo"] == "postgresql://postgres:postgres@pg-primary:5432/ulr"
    assert read_kw["conninfo"] == read_url
    assert read_kw["min_size"] == 1
    assert read_kw["max_size"] == 12
    assert read_kw["max_waiting"] == 20
    assert read_kw["timeout"] == 30
    assert read_kw["open"] is True
    assert read_kw["kwargs"] == {"connect_timeout": 10}
    assert "options" not in read_kw["kwargs"]

    probe = _FakeConn(_FakeCursor())
    read_kw["configure"](probe)
    assert probe.autocommit is True
    assert probe.prepare_threshold is None

    # Idempotent subsequent call does not recreate either pool.
    first_primary = storage_core._pool
    first_read = storage_core._read_pool
    assert storage_core.init_connection_pool(_settings(postgres_read_url=read_url)) is first_primary
    assert storage_core._read_pool is first_read
    assert len(created) == 2


def test_read_pool_includes_startup_options_only_when_opted_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DB_POOL_STARTUP_OPTIONS", "true")
    created: list[dict[str, Any]] = []

    def _factory(**kwargs: Any) -> _FakePool:
        created.append(kwargs)
        return _FakePool(_FakeConn(_FakeCursor()), **kwargs)

    monkeypatch.setattr(storage_core, "ConnectionPool", _factory)
    storage_core.init_connection_pool(
        _settings(postgres_read_url="postgresql://ro:ro@pg-replica:5432/ulr")
    )

    assert len(created) == 2
    assert "options" in created[1]["kwargs"]
    assert "statement_timeout=" in created[1]["kwargs"]["options"]


def test_get_read_connection_uses_replica_when_active_else_primary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    primary_conn = _FakeConn(_FakeCursor(), label="primary")
    replica_conn = _FakeConn(_FakeCursor(), label="replica")
    primary_pool = _FakePool(primary_conn)
    replica_pool = _FakePool(replica_conn)

    # Replica active -> borrows from _read_pool only.
    storage_core._pool = primary_pool
    storage_core._read_pool = replica_pool
    with storage_core.get_read_connection() as conn:
        assert conn is replica_conn
    assert replica_pool.borrow_count == 1
    assert primary_pool.borrow_count == 0
    assert replica_conn.returned_to_pool is True

    # Replica inactive -> transparently falls back to primary.
    storage_core._read_pool = None
    with storage_core.get_read_connection() as conn:
        assert conn is primary_conn
    assert primary_pool.borrow_count == 1
    assert primary_conn.returned_to_pool is True

    # Both uninitialized -> raises from get_connection().
    storage_core._pool = None
    with pytest.raises(RuntimeError, match="connection pool is not initialized"):
        with storage_core.get_read_connection():
            pass


def test_get_read_connection_falls_back_to_primary_when_replica_borrow_fails() -> None:
    class _BrokenReplicaConn(_FakeConn):
        def __enter__(self) -> _FakeConn:
            raise ConnectionError("replica down")

    primary_conn = _FakeConn(_FakeCursor(), label="primary")
    primary_pool = _FakePool(primary_conn)
    replica_pool = _FakePool(_BrokenReplicaConn(_FakeCursor(), label="replica"))
    storage_core._pool = primary_pool
    storage_core._read_pool = replica_pool

    with storage_core.get_read_connection() as conn:
        assert conn is primary_conn
    assert replica_pool.borrow_count == 1
    assert primary_pool.borrow_count == 1
    assert primary_conn.returned_to_pool is True

    # Exceptions raised inside the body on a healthy replica still propagate.
    healthy_replica = _FakeConn(_FakeCursor(), label="replica")
    storage_core._read_pool = _FakePool(healthy_replica)
    with pytest.raises(ValueError, match="body failure"):
        with storage_core.get_read_connection():
            raise ValueError("body failure")
    assert healthy_replica.returned_to_pool is True


def test_close_connection_pool_closes_both_pools_even_on_read_close_error() -> None:
    primary_pool = _FakePool(_FakeConn(_FakeCursor()))
    replica_pool = _FakePool(_FakeConn(_FakeCursor()), close_error=RuntimeError("boom"))
    storage_core._pool = primary_pool
    storage_core._read_pool = replica_pool

    with pytest.raises(RuntimeError, match="boom"):
        storage_core.close_connection_pool()

    assert replica_pool.closed is True
    assert primary_pool.closed is True
    assert storage_core._read_pool is None
    assert storage_core._pool is None


def test_diagnostics_reports_replica_metadata_and_queries_via_read_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    primary_pool = _FakePool(
        _FakeConn(_FakeCursor()),
        stats={"pool_size": 4, "pool_available": 3, "requests_waiting": 0},
    )
    replica_pool = _FakePool(
        _FakeConn(_FakeCursor()),
        stats={"pool_size": 6, "pool_available": 5, "requests_waiting": 1},
    )
    storage_core._pool = primary_pool
    storage_core._read_pool = replica_pool

    used_read_conn = False

    @contextmanager
    def _fake_read_conn() -> Any:
        nonlocal used_read_conn
        used_read_conn = True
        yield _FakeConn(
            _FakeCursor(
                fetchone_val=("016", 16),
                fetchall_val=[("missions", 10)],
            )
        )

    monkeypatch.setattr(storage_core, "get_read_connection", _fake_read_conn)

    cfg = _settings(
        postgres_read_url="postgresql://ro:ro@pg-replica:5432/ulr",
        db_read_pool_min_size=2,
        db_read_pool_max_size=14,
    )
    diag = storage_core.get_database_diagnostics(cfg)

    assert used_read_conn is True
    pool_info = diag["pool"]
    assert pool_info["read_replica_configured"] is True
    assert pool_info["pool_size"] == 4
    assert pool_info["read_pool"] == {
        "initialized": True,
        "min_size": 2,
        "max_size": 14,
        "pool_size": 6,
        "pool_available": 5,
        "requests_waiting": 1,
    }

    # Same URL -> read_replica_configured False and no read_pool stats when inactive.
    storage_core._read_pool = None
    no_replica_info = storage_core._read_pool_info(_settings(postgres_read_url=cfg.postgres_url))
    assert no_replica_info["read_replica_configured"] is False
    assert "read_pool" not in no_replica_info


def test_diagnostics_handles_pool_stats_error() -> None:
    storage_core._pool = _FakePool(
        _FakeConn(_FakeCursor()), stats_error=RuntimeError("stats down")
    )
    storage_core._read_pool = _FakePool(
        _FakeConn(_FakeCursor()), stats_error=RuntimeError("replica stats down")
    )
    info = storage_core._read_pool_info(
        _settings(postgres_read_url="postgresql://ro:ro@pg-replica:5432/ulr")
    )
    assert info["read_replica_configured"] is True
    assert "pool_size" not in info
    assert info["read_pool"] == {"initialized": True, "min_size": 1, "max_size": 10}


def test_storage_missions_routes_reads_to_replica_and_writes_and_fetch_to_primary() -> None:
    now = datetime(2026, 12, 26, tzinfo=UTC)
    mission_row = ("m-1", "prompt", "python", "{}", "p-1", "QUEUED", now)
    event_row = ("m-1", "QUEUED", "RUNNING", "MISSION_RUNNING", now)

    primary_cur = _FakeCursor(fetchone_val=mission_row, fetchall_val=[mission_row])
    read_cur = _FakeCursor(fetchone_val=(3,), fetchall_val=[mission_row])
    primary_pool = _FakePool(_FakeConn(primary_cur, label="primary"))
    read_pool = _FakePool(_FakeConn(read_cur, label="replica"))

    storage_core._pool = primary_pool
    storage_core._read_pool = read_pool
    cfg = _settings(postgres_read_url="postgresql://ro:ro@pg-replica:5432/ulr")

    # Read-only list/analytics queries hit _read_pool.
    assert len(storage_missions.list_missions(cfg, 10)) == 1
    # v3.0.0: lifecycle-recovery state scans always hit primary (no replica lag).
    assert len(storage_missions.list_missions_in_states(cfg, [MissionState.queued], 5)) == 1
    assert primary_pool.borrow_count == 1
    assert storage_missions.count_missions(cfg) == 3

    read_cur._fetchall_val = [("QUEUED", 2)]
    assert storage_missions.mission_state_counts(cfg) == {"QUEUED": 2}

    read_cur._fetchall_val = [("m-blocked",)]
    assert storage_missions.list_completion_blocked_mission_ids(cfg, 10) == ["m-blocked"]

    read_cur._fetchall_val = [event_row]
    assert len(storage_missions.list_mission_events(cfg, "m-1", 10)) == 1
    assert len(storage_missions.list_recent_mission_events(cfg, 10)) == 1

    assert read_pool.borrow_count == 6
    assert primary_pool.borrow_count == 1

    # Single-mission fetch and all writes stay on primary _pool.
    assert storage_missions.fetch_mission(cfg, "m-1") is not None
    record = MissionRecord(
        mission_id="m-1",
        prompt="prompt",
        requested_target_language="python",
        metadata={},
        project_id="p-1",
        state=MissionState.queued,
        created_at=now,
    )
    storage_missions.upsert_mission(cfg, record, None)
    storage_missions.update_mission_metadata(cfg, "m-1", {"k": "v"})
    storage_missions.transition_mission_state(
        cfg, "m-1", MissionState.queued, MissionState.running, "MISSION_RUNNING"
    )
    storage_missions.insert_mission_event(
        cfg, "m-1", MissionState.running, MissionState.running, "CHECKPOINT"
    )

    assert primary_pool.borrow_count == 6
    assert read_pool.borrow_count == 6


def test_storage_missions_preserves_get_connection_monkeypatch_without_replica(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime(2026, 12, 26, tzinfo=UTC)
    row = ("m-mp", "prompt", "python", "{}", "p-1", "QUEUED", now)
    cur = _FakeCursor(fetchall_val=[row])
    called = False

    @contextmanager
    def _patched() -> Any:
        nonlocal called
        called = True
        yield _FakeConn(cur)

    storage_core._read_pool = None
    monkeypatch.setattr(storage_missions, "get_connection", _patched)

    missions = storage_missions.list_missions(_settings(), 5)
    assert called is True
    assert [m.mission_id for m in missions] == ["m-mp"]
