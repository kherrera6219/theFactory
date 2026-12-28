"""Unit tests for V017 audit immutability, streaming verification, and TIER_3 fail-closed."""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from orchestrator import audit_events, migrations, storage, storage_agents
from orchestrator.models import (
    AgentActionEventRecord,
    DataClassification,
    MissionRecord,
    MissionState,
)
from orchestrator.settings import load_settings


def _build_event_row(
    *,
    event_id: str,
    project_id: str,
    mission_id: str,
    prev_digest: str | None,
    ts: datetime,
    event_type: str = "TEST_EVENT",
    override_digest: str | None = None,
) -> tuple[Any, ...]:
    record = AgentActionEventRecord(
        event_id=event_id,
        project_id=project_id,
        mission_id=mission_id,
        agent_id="AGENT-01-PM",
        service_name="orchestrator",
        event_type=event_type,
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
    digest = override_digest if override_digest is not None else hashlib.sha256(
        storage_agents._event_digest_payload(
            prev_digest=prev_digest, record=record, content_sha256="abc"
        ).encode("utf-8")
    ).hexdigest()
    return (
        event_id, project_id, mission_id, "AGENT-01-PM", "orchestrator", event_type,
        "SUCCESS", None, None, None, None, None, None, None,
        ts, ts, 0, {"k": event_id}, "abc", None, prev_digest, digest, ts,
    )


def test_v017_migration_contains_required_immutability_and_retention_ddl() -> None:
    scripts = migrations._load_migrations(migrations._migration_dir())
    v017 = next((s for s in scripts if s.version == "017"), None)
    assert v017 is not None
    sql = v017.sql
    assert "enforce_audit_immutability" in sql
    assert "BEFORE UPDATE OR DELETE" in sql
    assert "thefactory.allow_audit_prune" in sql
    assert "REVOKE EXECUTE ON FUNCTION public.prune_audit_tables(INTEGER) FROM PUBLIC" in sql
    assert "CHAIN_PRUNE_ANCHOR" in sql
    assert "NUMERIC(12, 8)" in sql
    assert "ON DELETE RESTRICT" in sql
    assert Path(migrations._migration_dir() / v017.name).is_file()


def test_verify_audit_chain_streams_with_fetchmany_and_accepts_prune_anchor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    t0 = datetime(2026, 9, 1, 10, 0, tzinfo=UTC)
    t1 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    t2 = datetime(2026, 12, 1, 10, 1, tzinfo=UTC)
    pruned_digest = "a" * 64
    anchor_row = _build_event_row(
        event_id="0000-anchor-p1",
        project_id="p1",
        mission_id="m0",
        prev_digest=None,
        ts=t0,
        event_type="CHAIN_PRUNE_ANCHOR",
        override_digest=pruned_digest,
    )
    r1 = _build_event_row(event_id="e1", project_id="p1", mission_id="m1", prev_digest=pruned_digest, ts=t1)
    r2 = _build_event_row(event_id="e2", project_id="p1", mission_id="m1", prev_digest=r1[21], ts=t2)

    batches = [[anchor_row, r1], [r2], []]
    fetchmany_calls: list[int] = []

    class _StreamingCursor:
        def __enter__(self) -> _StreamingCursor:
            return self

        def __exit__(self, *_a: Any) -> bool:
            return False

        def execute(self, _sql: str, _params: Any = None) -> None:
            return None

        def fetchmany(self, size: int) -> list[Any]:
            fetchmany_calls.append(size)
            return batches.pop(0) if batches else []

        def fetchall(self) -> list[Any]:
            raise AssertionError("verify_audit_chain must stream via fetchmany, not fetchall")

    @contextmanager
    def _conn() -> Iterator[Any]:
        yield SimpleNamespace(cursor=lambda: _StreamingCursor())

    monkeypatch.setattr(storage, "get_connection", _conn)
    result = audit_events.verify_audit_chain(load_settings(), project_id="p1", batch_size=2)
    assert result == {"valid": True, "checked_count": 3, "broken_events": []}
    assert fetchmany_calls == [2, 2, 2]


def test_verify_audit_chain_flags_invalid_empty_prune_anchor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    t0 = datetime(2026, 9, 1, 10, 0, tzinfo=UTC)
    bad_anchor = _build_event_row(
        event_id="0000-anchor-bad",
        project_id="p1",
        mission_id="m0",
        prev_digest=None,
        ts=t0,
        event_type="CHAIN_PRUNE_ANCHOR",
        override_digest="",
    )

    class _Cur:
        def __enter__(self) -> _Cur:
            return self

        def __exit__(self, *_a: Any) -> bool:
            return False

        def execute(self, _sql: str, _params: Any = None) -> None:
            return None

        def fetchall(self) -> list[Any]:
            return [bad_anchor]

    @contextmanager
    def _conn() -> Iterator[Any]:
        yield SimpleNamespace(cursor=lambda: _Cur())

    monkeypatch.setattr(storage, "get_connection", _conn)
    res = audit_events.verify_audit_chain(load_settings())
    assert res["valid"] is False
    assert res["broken_events"][0]["reason"] == "invalid_prune_anchor"


def test_record_support_agent_action_reraises_for_tier3_regulated_mission(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = SimpleNamespace(state=SimpleNamespace(settings=load_settings()))
    regulated = MissionRecord(
        mission_id="m-tier3",
        prompt="Regulated workload",
        data_classification=DataClassification.tier_3_regulated,
        state=MissionState.running,
        created_at=datetime(2026, 12, 1, tzinfo=UTC),
    )

    def _fail_write(*_a: Any, **_kw: Any) -> Any:
        raise RuntimeError("audit storage unavailable")

    monkeypatch.setattr(storage, "create_agent_action_event", _fail_write)

    # Passed directly
    with pytest.raises(RuntimeError, match="audit storage unavailable"):
        asyncio.run(
            audit_events.record_support_agent_action(
                app,
                mission_id="m-tier3",
                mission=regulated,
                agent_id="AGENT-05-SECURITY",
                event_type="SECURITY_AUDIT",
            )
        )

    # Resolved via storage.fetch_mission when mission=None
    monkeypatch.setattr(storage, "fetch_mission", lambda _s, _mid: regulated)
    with pytest.raises(RuntimeError, match="audit storage unavailable"):
        asyncio.run(
            audit_events.record_support_agent_action(
                app,
                mission_id="m-tier3",
                agent_id="AGENT-05-SECURITY",
                event_type="SECURITY_AUDIT",
            )
        )

    # Non-regulated mission still degrades gracefully
    standard = MissionRecord(
        mission_id="m-std",
        prompt="Standard workload",
        state=MissionState.running,
        created_at=datetime(2026, 12, 1, tzinfo=UTC),
    )
    res = asyncio.run(
        audit_events.record_support_agent_action(
            app,
            mission_id="m-std",
            mission=standard,
            agent_id="AGENT-05-SECURITY",
            event_type="SECURITY_AUDIT",
        )
    )
    assert res is None
