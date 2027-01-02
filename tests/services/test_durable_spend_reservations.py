"""Offline unit tests for durable spend reservations (V022 / AUD-23, AUD-38, AUD-40)."""
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
from orchestrator import llm_cost_ledger, spend_reservations_db, storage_core


class _FakeCursor:
    def __init__(
        self,
        *,
        fetchone_results: list[Any] | None = None,
        fetchall_results: list[Any] | None = None,
        rowcount: int = 1,
    ) -> None:
        self.fetchone_results = list(fetchone_results or [])
        self.fetchall_results = list(fetchall_results or [])
        self.rowcount = rowcount
        self.executed: list[tuple[str, Any]] = []

    def execute(self, sql: str, params: Any = None) -> None:
        self.executed.append((sql, params))

    def fetchone(self) -> Any:
        return self.fetchone_results.pop(0) if self.fetchone_results else None

    def fetchall(self) -> list[Any]:
        return list(self.fetchall_results.pop(0)) if self.fetchall_results else []

    def __enter__(self) -> _FakeCursor:
        return self

    def __exit__(self, *_args: Any) -> bool:
        return False


class _FakeTxn:
    def __init__(self, conn: _FakeConn) -> None:
        self._conn = conn

    def __enter__(self) -> _FakeTxn:
        self._conn.tx_started += 1
        return self

    def __exit__(self, exc_type: Any, *_args: Any) -> bool:
        if exc_type is None:
            self._conn.tx_committed += 1
        else:
            self._conn.tx_rolled_back += 1
        return False


class _FakeConn:
    def __init__(self, cursor: _FakeCursor) -> None:
        self._cursor = cursor
        self.tx_started = 0
        self.tx_committed = 0
        self.tx_rolled_back = 0

    def cursor(self) -> _FakeCursor:
        return self._cursor

    def transaction(self) -> _FakeTxn:
        return _FakeTxn(self)

    def __enter__(self) -> _FakeConn:
        return self

    def __exit__(self, *_args: Any) -> bool:
        return False


def _make_sample_row(state: str = "ambiguous") -> tuple[Any, ...]:
    now = datetime(2027, 1, 2, 3, 4, 5, tzinfo=UTC)
    return (
        "mission-1",
        "req-1",
        "tenant-a",
        state,
        Decimal("0.250000"),
        None,
        "idem-1",
        7,
        now,
        "provider timeout",
        now,
        now,
    )


def test_open_conn_prefers_explicit_connect_then_monkeypatch_then_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    explicit_conn = _FakeConn(_FakeCursor())
    assert (
        spend_reservations_db._open_conn(object(), lambda _s: explicit_conn)
        is explicit_conn
    )

    patched_conn = _FakeConn(_FakeCursor())
    monkeypatch.setattr(spend_reservations_db, "db_connect", lambda _s: patched_conn)
    assert spend_reservations_db._open_conn(object()) is patched_conn

    monkeypatch.setattr(
        spend_reservations_db, "db_connect", spend_reservations_db._ORIG_DB_CONNECT
    )
    pool_conn = _FakeConn(_FakeCursor())
    monkeypatch.setattr(storage_core, "_pool", object())
    monkeypatch.setattr(spend_reservations_db, "get_connection", lambda: pool_conn)
    assert spend_reservations_db._open_conn(object()) is pool_conn

    monkeypatch.setattr(storage_core, "_pool", None)
    direct_conn = _FakeConn(_FakeCursor())
    connect_calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    class _FakePsycopg:
        @staticmethod
        def connect(*args: Any, **kwargs: Any) -> _FakeConn:
            connect_calls.append((args, kwargs))
            return direct_conn

    monkeypatch.setattr(storage_core, "psycopg", _FakePsycopg)
    fallback_settings = SimpleNamespace(
        postgres_url="postgresql://user:pw@pgbouncer:6432/app",
        migration_postgres_url="postgresql://user:pw@postgres:5432/app",
    )
    assert spend_reservations_db._open_conn(fallback_settings) is direct_conn
    assert connect_calls == [
        (
            ("postgresql://user:pw@pgbouncer:6432/app",),
            {"autocommit": True, "prepare_threshold": None, "connect_timeout": 10},
        )
    ]
    assert "options" not in connect_calls[0][1]


def test_reserve_spend_durable_commits_with_advisory_lock() -> None:
    cur = _FakeCursor(
        fetchone_results=[
            None,  # existing check
            (Decimal("0.20"),),  # llm_usage_events sum
            (Decimal("0.30"),),  # inflight sum
        ],
        rowcount=1,
    )
    conn = _FakeConn(cur)
    ok, reason = spend_reservations_db.reserve_spend_durable(
        object(),
        mission_id="m1",
        request_id="r1",
        estimated_usd=0.25,
        cap_usd=1.00,
        tenant_id="t1",
        lease_seconds=90,
        fencing_epoch=3,
        provider_idempotency_key="pk-1",
        connect=lambda _s: conn,
    )
    assert (ok, reason) == (True, "reserved")
    assert conn.tx_started == 1
    assert conn.tx_committed == 1
    assert "pg_advisory_xact_lock(hashtextextended(%s, 0))" in cur.executed[0][0]
    assert cur.executed[0][1] == ("m1",)
    assert "state = 'ambiguous'" in cur.executed[3][0]
    assert "lease_expires_at > NOW()" in cur.executed[3][0]
    assert "ON CONFLICT (mission_id, request_id) DO NOTHING" in cur.executed[4][0]
    assert cur.executed[4][1][3] == Decimal("0.25000000")
    assert cur.executed[4][1][4] == "pk-1"
    assert cur.executed[4][1][5] == 3


def test_reserve_spend_durable_rounds_ceiling_and_validates_lease() -> None:
    cur = _FakeCursor(
        fetchone_results=[None, (Decimal("0"),), (Decimal("0"),)],
        rowcount=1,
    )
    assert spend_reservations_db.reserve_spend_durable(
        object(),
        mission_id="m1",
        request_id="r-ceil",
        estimated_usd=Decimal("0.000000001"),
        cap_usd=1.00,
        connect=lambda _s: _FakeConn(cur),
    ) == (True, "reserved")
    assert cur.executed[4][1][3] == Decimal("0.00000001")

    for bad_lease in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError, match="lease_seconds"):
            spend_reservations_db.reserve_spend_durable(
                object(),
                mission_id="m1",
                request_id="r-bad-lease",
                estimated_usd=0.01,
                cap_usd=1.00,
                lease_seconds=bad_lease,
            )


def test_reserve_spend_durable_exact_decimal_boundary() -> None:
    """0.10 * 3 == 0.30 must not trip IEEE-754 float overshoot."""
    cur = _FakeCursor(
        fetchone_results=[
            None,
            (Decimal("0.10"),),
            (Decimal("0.10"),),
        ],
        rowcount=1,
    )
    ok, reason = spend_reservations_db.reserve_spend_durable(
        object(),
        mission_id="m1",
        request_id="r3",
        estimated_usd=0.1,
        cap_usd=0.3,
        connect=lambda _s: _FakeConn(cur),
    )
    assert (ok, reason) == (True, "reserved")


@pytest.mark.parametrize(
    ("existing_row", "expected"),
    [
        (("reserved", True), (True, "already_reserved")),
        (("reserved", False), (False, "reservation_expired")),
        (("settled", False), (False, "duplicate_settled")),
        (("released", False), (False, "duplicate_released")),
        (("ambiguous", False), (False, "duplicate_ambiguous")),
    ],
)
def test_reserve_spend_durable_idempotency_states(
    existing_row: tuple[str, bool], expected: tuple[bool, str]
) -> None:
    cur = _FakeCursor(fetchone_results=[existing_row])
    result = spend_reservations_db.reserve_spend_durable(
        object(),
        mission_id="m1",
        request_id="r-dup",
        estimated_usd=0.10,
        cap_usd=1.00,
        connect=lambda _s: _FakeConn(cur),
    )
    assert result == expected
    assert len(cur.executed) == 2  # lock + existing check only


def test_to_usd_rejects_overflow_bool_and_invalid_decimal() -> None:
    with pytest.raises(ValueError, match="maximum"):
        spend_reservations_db._to_usd(Decimal("10000"), "estimated_usd")
    with pytest.raises(ValueError, match="maximum"):
        spend_reservations_db._to_usd(
            Decimal("9999.999999991"), "estimated_usd", rounding="ROUND_CEILING"
        )
    with pytest.raises(ValueError, match="bool"):
        spend_reservations_db._to_usd(True, "estimated_usd")
    with pytest.raises(ValueError, match="valid decimal"):
        spend_reservations_db._to_usd("not-a-number", "estimated_usd")  # type: ignore[arg-type]


def test_reserve_spend_durable_rejects_over_cap_and_insert_conflict() -> None:
    over_cur = _FakeCursor(
        fetchone_results=[None, (Decimal("0.60"),), (Decimal("0.35"),)],
    )
    assert spend_reservations_db.reserve_spend_durable(
        object(),
        mission_id="m1",
        request_id="r-over",
        estimated_usd=0.10,
        cap_usd=1.00,
        connect=lambda _s: _FakeConn(over_cur),
    ) == (False, "spend_cap_exceeded")

    conflict_cur = _FakeCursor(
        fetchone_results=[None, (Decimal("0"),), (Decimal("0"),)],
        rowcount=0,
    )
    assert spend_reservations_db.reserve_spend_durable(
        object(),
        mission_id="m1",
        request_id="r-race",
        estimated_usd=0.10,
        cap_usd=1.00,
        connect=lambda _s: _FakeConn(conflict_cur),
    ) == (False, "duplicate_request")


def test_reserve_spend_durable_allows_uncapped_and_validates_inputs() -> None:
    cur = _FakeCursor(
        fetchone_results=[None, (Decimal("5.00"),), (Decimal("2.00"),)],
        rowcount=1,
    )
    assert spend_reservations_db.reserve_spend_durable(
        object(),
        mission_id="m1",
        request_id="r-open",
        estimated_usd=1.00,
        cap_usd=None,
        connect=lambda _s: _FakeConn(cur),
    ) == (True, "reserved")

    with pytest.raises(ValueError, match="mission_id"):
        spend_reservations_db.reserve_spend_durable(
            object(), mission_id="  ", request_id="r1", estimated_usd=0.1, cap_usd=1.0
        )
    with pytest.raises(ValueError, match="non-negative"):
        spend_reservations_db.reserve_spend_durable(
            object(), mission_id="m1", request_id="r1", estimated_usd=-0.1, cap_usd=1.0
        )
    with pytest.raises(ValueError, match="finite"):
        spend_reservations_db.reserve_spend_durable(
            object(),
            mission_id="m1",
            request_id="r1",
            estimated_usd=float("inf"),
            cap_usd=1.0,
        )


def test_state_transitions_and_ambiguous_listing_and_reconciliation() -> None:
    settle_cur = _FakeCursor(rowcount=1)
    assert spend_reservations_db.settle_spend_reservation(
        object(),
        mission_id="m1",
        request_id="r1",
        actual_usd=0.1234567,
        connect=lambda _s: _FakeConn(settle_cur),
    ) is True
    assert settle_cur.executed[0][1] == (Decimal("0.12345670"), "m1", "r1")

    release_cur = _FakeCursor(rowcount=0)
    assert spend_reservations_db.release_spend_reservation(
        object(),
        mission_id="m1",
        request_id="r1",
        connect=lambda _s: _FakeConn(release_cur),
    ) is False

    amb_cur = _FakeCursor(rowcount=1)
    assert spend_reservations_db.mark_spend_reservation_ambiguous(
        object(),
        mission_id="m1",
        request_id="r1",
        reason="x" * 1500,
        connect=lambda _s: _FakeConn(amb_cur),
    ) is True
    assert len(amb_cur.executed[0][1][0]) == 1000

    list_cur = _FakeCursor(fetchall_results=[[_make_sample_row("ambiguous")]])
    rows = spend_reservations_db.list_ambiguous_reservations(
        object(),
        mission_id="mission-1",
        tenant_id="tenant-a",
        connect=lambda _s: _FakeConn(list_cur),
    )
    assert len(rows) == 1
    assert rows[0]["mission_id"] == "mission-1"
    assert rows[0]["reserved_usd"] == 0.25
    assert rows[0]["settled_usd"] is None
    assert rows[0]["fencing_epoch"] == 7
    assert "mission_id = %s" in list_cur.executed[0][0]
    assert "tenant_id = %s" in list_cur.executed[0][0]

    rec_settle_cur = _FakeCursor(rowcount=1)
    assert spend_reservations_db.reconcile_ambiguous_reservation(
        object(),
        mission_id="m1",
        request_id="r1",
        final_state="settled",
        actual_usd=0.22,
        connect=lambda _s: _FakeConn(rec_settle_cur),
    ) is True
    assert rec_settle_cur.executed[0][1] == ("settled", Decimal("0.22000000"), "m1", "r1")

    rec_rel_cur = _FakeCursor(rowcount=1)
    assert spend_reservations_db.reconcile_ambiguous_reservation(
        object(),
        mission_id="m1",
        request_id="r1",
        final_state="released",
        actual_usd=0.99,
        connect=lambda _s: _FakeConn(rec_rel_cur),
    ) is True
    assert rec_rel_cur.executed[0][1] == ("released", None, "m1", "r1")

    with pytest.raises(ValueError, match="final_state"):
        spend_reservations_db.reconcile_ambiguous_reservation(
            object(), mission_id="m1", request_id="r1", final_state="reserved"
        )


def test_durable_reservations_enabled_helper(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DURABLE_SPEND_RESERVATIONS_ENABLED", raising=False)
    assert llm_cost_ledger._durable_reservations_enabled(None) is False
    assert llm_cost_ledger._durable_reservations_enabled(
        SimpleNamespace(durable_spend_reservations_enabled=True)
    ) is True
    assert llm_cost_ledger._durable_reservations_enabled(
        SimpleNamespace(durable_spend_reservations_enabled=False)
    ) is False
    assert llm_cost_ledger._durable_reservations_enabled(
        SimpleNamespace(durable_spend_reservations_enabled=1)
    ) is True
    assert llm_cost_ledger._durable_reservations_enabled(
        SimpleNamespace(durable_spend_reservations_enabled=2)
    ) is False
    assert llm_cost_ledger._durable_reservations_enabled(
        SimpleNamespace(durable_spend_reservations_enabled=-1)
    ) is False
    assert llm_cost_ledger._durable_reservations_enabled(
        SimpleNamespace(durable_spend_reservations_enabled="yes")
    ) is True
    assert llm_cost_ledger._durable_reservations_enabled(
        SimpleNamespace(durable_spend_reservations_enabled="maybe")
    ) is False
    monkeypatch.setenv("DURABLE_SPEND_RESERVATIONS_ENABLED", "true")
    assert llm_cost_ledger._durable_reservations_enabled(SimpleNamespace()) is True
    assert llm_cost_ledger._durable_reservations_enabled(
        SimpleNamespace(durable_spend_reservations_enabled=False)
    ) is False


@pytest.mark.asyncio
async def test_llm_cost_ledger_durable_reserve_settle_release_and_ambiguous(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mission_id = "mission-durable-toggle"
    settings = SimpleNamespace(durable_spend_reservations_enabled=True)
    llm_cost_ledger.clear_mission_spend_policy(mission_id)
    llm_cost_ledger.register_mission_spend_policy(
        mission_id, cap_usd=1.0, policy="pause", operator_override=False
    )
    calls: list[tuple[str, dict[str, Any]]] = []

    def fake_reserve(_settings: Any, **kw: Any) -> tuple[bool, str]:
        calls.append(("reserve", kw))
        return (False, "spend_cap_exceeded") if kw["request_id"] == "over" else (True, "reserved")

    def fake_release(_settings: Any, **kw: Any) -> bool:
        calls.append(("release", kw))
        return True

    def fake_settle(_settings: Any, **kw: Any) -> bool:
        calls.append(("settle", kw))
        return True

    def fake_ambiguous(_settings: Any, **kw: Any) -> bool:
        calls.append(("ambiguous", kw))
        return True

    monkeypatch.setattr(llm_cost_ledger, "reserve_spend_durable", fake_reserve)
    monkeypatch.setattr(llm_cost_ledger, "release_spend_reservation", fake_release)
    monkeypatch.setattr(llm_cost_ledger, "settle_spend_reservation", fake_settle)
    monkeypatch.setattr(llm_cost_ledger, "mark_spend_reservation_ambiguous", fake_ambiguous)

    try:
        assert await llm_cost_ledger.try_reserve_mission_spend(
            settings=settings, mission_id=mission_id, estimated_usd=0.25, reservation_id="r1"
        ) == (True, "reserved")
        assert await llm_cost_ledger.try_reserve_mission_spend(
            settings=settings, mission_id=mission_id, estimated_usd=0.90, reservation_id="over"
        ) == (False, "spend_cap_exceeded")
        block = llm_cost_ledger.get_mission_spend_cap_block(mission_id)
        assert block is not None and block["cap_usd"] == 1.0

        assert await llm_cost_ledger.settle_mission_spend_reservation(
            mission_id, "r1", actual_usd=0.20, settings=settings
        ) is True
        await llm_cost_ledger.release_mission_spend_reservation(
            mission_id, "r2", settings=settings
        )
        assert await llm_cost_ledger.mark_mission_spend_ambiguous(
            mission_id, "r3", reason="socket reset", settings=settings
        ) is True

        assert [name for name, _ in calls] == [
            "reserve",
            "reserve",
            "settle",
            "release",
            "ambiguous",
        ]
    finally:
        llm_cost_ledger.clear_mission_spend_policy(mission_id)


@pytest.mark.asyncio
async def test_llm_cost_ledger_durable_fail_closed_and_disabled_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mission_id = "mission-durable-fail-closed"
    llm_cost_ledger.clear_mission_spend_policy(mission_id)
    llm_cost_ledger.register_mission_spend_policy(
        mission_id, cap_usd=1.0, policy="pause", operator_override=False
    )

    def boom(*_a: Any, **_kw: Any) -> tuple[bool, str]:
        raise RuntimeError("db down")

    monkeypatch.setattr(llm_cost_ledger, "reserve_spend_durable", boom)

    try:
        assert await llm_cost_ledger.try_reserve_mission_spend(
            settings=SimpleNamespace(durable_spend_reservations_enabled=True),
            mission_id=mission_id,
            estimated_usd=0.10,
            reservation_id="r-boom",
        ) == (False, "ledger_unavailable")

        # When durable mode is off, mark_mission_spend_ambiguous does not touch DB.
        assert await llm_cost_ledger.mark_mission_spend_ambiguous(
            mission_id,
            "r-off",
            reason="timeout",
            settings=SimpleNamespace(durable_spend_reservations_enabled=False),
        ) is False
    finally:
        llm_cost_ledger.clear_mission_spend_policy(mission_id)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_amount", [float("nan"), float("inf"), float("-inf")])
async def test_spend_reservation_rejects_non_finite_costs(bad_amount: float) -> None:
    mission_id = "mission-non-finite"
    llm_cost_ledger.clear_mission_spend_policy(mission_id)
    llm_cost_ledger.register_mission_spend_policy(
        mission_id, cap_usd=10.0, policy="pause", operator_override=False
    )
    settings = SimpleNamespace(durable_spend_reservations_enabled=True)
    try:
        assert await llm_cost_ledger.try_reserve_mission_spend(
            settings=settings,
            mission_id=mission_id,
            estimated_usd=bad_amount,
            reservation_id="r-bad",
        ) == (False, "invalid_estimate")
        with pytest.raises(ValueError, match="finite"):
            await llm_cost_ledger.settle_mission_spend_reservation(
                mission_id,
                "r-bad",
                actual_usd=bad_amount,
                settings=settings,
            )
    finally:
        llm_cost_ledger.clear_mission_spend_policy(mission_id)


@pytest.mark.asyncio
async def test_providers_and_adapters_durable_release_settle_and_ambiguous(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from orchestrator.llm_delegation import adapters_base, config, providers

    mission_id = "mission-provider-durable"
    settings = SimpleNamespace(durable_spend_reservations_enabled=True)
    llm_cost_ledger.clear_mission_spend_policy(mission_id)
    llm_cost_ledger.register_mission_spend_policy(
        mission_id, cap_usd=5.0, policy="pause", operator_override=False
    )
    monkeypatch.setenv("DURABLE_SPEND_RESERVATIONS_ENABLED", "true")
    tok_mid = config.current_mission_id.set(mission_id)
    tok_settings = config.current_settings.set(settings)
    events: list[tuple[str, Any, dict[str, Any]]] = []

    def fake_reserve(s: Any, **kw: Any) -> tuple[bool, str]:
        events.append(("reserve", s, kw))
        return True, "already_reserved"

    def fake_release(s: Any, **kw: Any) -> bool:
        events.append(("release", s, kw))
        return True

    def fake_settle(s: Any, **kw: Any) -> bool:
        events.append(("settle", s, kw))
        return True

    def fake_ambiguous(s: Any, **kw: Any) -> bool:
        events.append(("ambiguous", s, kw))
        return True

    monkeypatch.setattr(llm_cost_ledger, "reserve_spend_durable", fake_reserve)
    monkeypatch.setattr(llm_cost_ledger, "release_spend_reservation", fake_release)
    monkeypatch.setattr(llm_cost_ledger, "settle_spend_reservation", fake_settle)
    monkeypatch.setattr(llm_cost_ledger, "mark_spend_reservation_ambiguous", fake_ambiguous)

    try:
        # 1) already_reserved must be tracked as an active reservation
        allowed, res_mid, res_id = await providers._reserve_mission_spend_if_needed(
            "openai", "gpt-5.5", "hello", 128, "ctx"
        )
        assert (allowed, res_mid) == (True, mission_id)
        assert res_id

        # 2) providers._finalize_provider_call executes DB release when no token counts
        await providers._finalize_provider_call(
            normalized="openai",
            model="gpt-5.5",
            started=0.0,
            result=None,
            reservation_mission_id=res_mid,
            reservation_id=res_id,
        )
        assert events[-1][0] == "release"
        assert events[-1][1] is settings
        assert events[-1][2]["request_id"] == res_id

        # 3) providers._finalize_provider_call settles when actual cost known
        await providers._finalize_provider_call(
            normalized="openai",
            model="gpt-5.5",
            started=0.0,
            result={"__input_tokens__": 1000, "__output_tokens__": 1000},
            reservation_mission_id=mission_id,
            reservation_id="res-settle",
        )
        assert events[-1][0] == "settle"
        assert events[-1][1] is settings
        assert events[-1][2]["actual_usd"] == pytest.approx(0.02)

        # 4) providers._finalize_provider_call marks ambiguous on timeout/reset
        await providers._finalize_provider_call(
            normalized="openai",
            model="gpt-5.5",
            started=0.0,
            result=None,
            reservation_mission_id=mission_id,
            reservation_id="res-amb",
            ambiguous_reason="ReadTimeout: timed out",
        )
        assert events[-1][0] == "ambiguous"
        assert events[-1][1] is settings
        assert "ReadTimeout" in events[-1][2]["reason"]

        # 5) adapters_base._release_spend_reservation executes DB release
        await adapters_base.ProviderAdapter._release_spend_reservation(mission_id, "res-adp")
        assert events[-1][0] == "release"
        assert events[-1][1] is settings
        assert events[-1][2]["request_id"] == "res-adp"

        # 6) release_mission_spend_reservation falls back to current_settings when omitted
        await llm_cost_ledger.release_mission_spend_reservation(mission_id, "res-fallback")
        assert events[-1][0] == "release"
        assert events[-1][1] is settings
        assert events[-1][2]["request_id"] == "res-fallback"

        # 7) clear_mission_spend_policy preserves an actively locked asyncio.Lock
        from orchestrator import llm_spend_reservations  # noqa: PLC0415

        lock = llm_spend_reservations._get_spend_lock(mission_id)
        async with lock:
            llm_spend_reservations.clear_mission_spend_policy(mission_id)
            assert llm_spend_reservations._get_spend_lock(mission_id) is lock
    finally:
        config.current_mission_id.reset(tok_mid)
        config.current_settings.reset(tok_settings)
        llm_cost_ledger.clear_mission_spend_policy(mission_id)
