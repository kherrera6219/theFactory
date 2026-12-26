"""Phase 3 tests for cursor pagination, filtering, allowlisted sorting, and RFC 8288 Link headers."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import Enum
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit

import pytest
from api_gateway.routers import missions as gw_missions
from api_gateway.routers import operations as gw_ops
from fastapi import FastAPI
from fastapi.testclient import TestClient
from orchestrator import storage
from orchestrator.auth import AuthContext
from orchestrator.models import MissionEvent, MissionRecord, MissionState
from orchestrator.routes import missions_crud, operations_agents, operations_projects

from shared_runtime.pagination import (
    CursorState,
    PageResult,
    apply_collection_query,
    attach_pagination_headers,
    decode_cursor,
    encode_cursor,
)


class _SampleEnum(Enum):
    ALPHA = "alpha"
    BETA = "beta"


@dataclass
class _SampleObj:
    rank: Any
    label: str | None


def _make_mission(
    mission_id: str,
    *,
    state: MissionState = MissionState.complete,
    project_id: str = "proj-a",
    language: str | None = "python",
    offset_minutes: int = 0,
) -> MissionRecord:
    return MissionRecord(
        mission_id=mission_id,
        prompt="Build service",
        requested_target_language=language,
        project_id=project_id,
        state=state,
        created_at=datetime(2026, 12, 1, 12, 0, tzinfo=UTC) + timedelta(minutes=offset_minutes),
    )


def _make_event(
    mission_id: str,
    event_type: str,
    new_state: MissionState,
    offset_minutes: int,
) -> MissionEvent:
    return MissionEvent(
        mission_id=mission_id,
        previous_state=MissionState.queued,
        new_state=new_state,
        event_type=event_type,  # type: ignore[arg-type]
        ts=datetime(2026, 12, 1, 12, 0, tzinfo=UTC) + timedelta(minutes=offset_minutes),
    )


def _build_orchestrator_client(
    monkeypatch: pytest.MonkeyPatch,
    *,
    missions: list[MissionRecord],
    events: list[MissionEvent],
    agent_events: list[dict[str, Any]],
    logicnodes: list[dict[str, Any]],
    pod_assignments: list[dict[str, Any]],
    projects: list[dict[str, Any]],
) -> TestClient:
    import orchestrator.main as _main

    monkeypatch.setattr(_main, "_ensure_db_ready", AsyncMock(return_value=(True, True)))
    monkeypatch.setattr(
        _main,
        "_fetch_existing_mission",
        AsyncMock(return_value=missions[0]),
    )
    monkeypatch.setattr(
        storage, "list_missions", lambda _s, limit: sorted(missions, key=lambda m: m.created_at, reverse=True)[:limit]
    )
    monkeypatch.setattr(
        storage, "list_mission_events", lambda _s, _mid, limit: sorted(events, key=lambda e: e.ts, reverse=True)[:limit]
    )
    monkeypatch.setattr(
        storage, "list_recent_mission_events", lambda _s, limit: sorted(events, key=lambda e: e.ts, reverse=True)[:limit]
    )
    monkeypatch.setattr(
        storage, "list_recent_agent_events", lambda _s, limit: sorted(agent_events, key=lambda e: e["created_at"], reverse=True)[:limit]
    )
    monkeypatch.setattr(
        storage,
        "list_logicnodes",
        lambda _s, mid, limit: sorted(
            [n for n in logicnodes if n["mission_id"] == mid], key=lambda n: n["created_at"], reverse=True
        )[:limit],
    )
    monkeypatch.setattr(
        storage, "list_recent_logicnodes", lambda _s, limit: sorted(logicnodes, key=lambda n: n["created_at"], reverse=True)[:limit]
    )
    monkeypatch.setattr(
        storage, "list_pod_assignments", lambda _s, limit: sorted(pod_assignments, key=lambda p: p["updated_at"], reverse=True)[:limit]
    )
    monkeypatch.setattr(
        storage, "summarize_projects", lambda _s, limit: sorted(projects, key=lambda p: p["last_updated_at"], reverse=True)[:limit]
    )

    app = FastAPI()
    app.state.settings = SimpleNamespace(tenant_isolation_enabled=False)
    app.include_router(missions_crud.router)
    app.include_router(operations_agents.router)
    app.include_router(operations_projects.router)

    fake_auth = AuthContext(api_key="test", roles={"admin", "internal", "reader"})
    for dep in (
        missions_crud.READ_AUTH_DEP,
        operations_agents.INTERNAL_AUTH_DEP,
        operations_projects.INTERNAL_AUTH_DEP,
    ):
        app.dependency_overrides[dep.dependency] = lambda: fake_auth
    return TestClient(app)


def test_cursor_encode_decode_roundtrip_and_errors() -> None:
    token = encode_cursor(40, sort_by="created_at", sort_dir="asc")
    assert "=" not in token
    assert decode_cursor(token) == CursorState(offset=40, sort_by="created_at", sort_dir="asc")

    token_no_sort = encode_cursor(0)
    assert decode_cursor(token_no_sort) == CursorState(offset=0, sort_by=None, sort_dir="desc")

    with pytest.raises(ValueError):
        encode_cursor(-1)
    with pytest.raises(ValueError):
        encode_cursor(True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        encode_cursor(0, sort_dir="sideways")

    for bad in (
        "",
        "   ",
        "a" * 513,
        "!!!not-base64!!!",
        "e30",  # "{}" missing offset
        "WyIxIl0",  # '["1"]' not dict
        "eyJvIjotMX0",  # {"o":-1}
        "eyJvIjp0cnVlfQ",  # {"o":true}
        "eyJvIjowLCJkIjoiYmFkIn0",  # invalid sort_dir
        "eyJvIjowLCJzIjoxMjN9",  # non-str sort_by
        "eyJvIjowLCJzIjoiIn0",  # empty sort_by
        123,
    ):
        with pytest.raises(ValueError):
            decode_cursor(bad)  # type: ignore[arg-type]


def test_apply_collection_query_types_nulls_filtering_and_errors() -> None:
    items = [
        _SampleObj(rank=_SampleEnum.BETA, label="b"),
        _SampleObj(rank=None, label="missing"),
        _SampleObj(rank=_SampleEnum.ALPHA, label="a"),
        _SampleObj(rank=datetime(2026, 1, 1, 0, 0), label="naive-dt"),
        _SampleObj(rank=True, label="bool"),
        _SampleObj(rank=2, label="int"),
        _SampleObj(rank=object(), label="other"),
    ]
    res_asc = apply_collection_query(
        items, limit=10, sort_by="rank", sort_dir="asc", allowed_sort_fields=("rank",)
    )
    assert res_asc.items[-1].label == "missing"

    res_desc = apply_collection_query(
        items, limit=10, sort_by="rank", sort_dir="desc", allowed_sort_fields=("rank",)
    )
    assert res_desc.items[-1].label == "missing"

    dicts = [{"id": 3, "name": "C"}, {"id": 1, "name": "A"}, {"id": 2, "name": "B"}]
    page1 = apply_collection_query(
        dicts,
        limit=1,
        sort_by="id",
        sort_dir="asc",
        allowed_sort_fields=("id",),
        filter_fn=lambda d: d["id"] >= 2,
    )
    assert page1.items == [{"id": 2, "name": "B"}]
    assert page1.has_more is True
    assert page1.next_cursor is not None

    page2 = apply_collection_query(
        dicts,
        limit=1,
        cursor=page1.next_cursor,
        allowed_sort_fields=("id",),
        filter_fn=lambda d: d["id"] >= 2,
    )
    assert page2.items == [{"id": 3, "name": "C"}]
    assert page2.has_more is False
    assert page2.next_cursor is None

    with pytest.raises(ValueError, match="unsupported sort_by"):
        apply_collection_query(dicts, limit=2, sort_by="secret", allowed_sort_fields=("id",))
    with pytest.raises(ValueError, match="sort_by does not match"):
        apply_collection_query(dicts, limit=1, cursor=page1.next_cursor, sort_by="name")
    with pytest.raises(ValueError, match="sort_dir does not match"):
        apply_collection_query(dicts, limit=1, cursor=page1.next_cursor, sort_dir="desc")
    with pytest.raises(ValueError, match="non-negative integer"):
        apply_collection_query(dicts, limit=1, offset=-2)


def test_attach_pagination_headers_link_rewriting() -> None:
    attach_pagination_headers(None, "http://test/missions", PageResult([], False, None, 0, None, "desc"), limit=5)

    resp_last = SimpleNamespace(headers={})
    attach_pagination_headers(
        resp_last, "http://test/missions?limit=5", PageResult([], False, None, 0, "created_at", "desc"), limit=5
    )
    assert resp_last.headers == {"X-Has-More": "false"}

    cursor = encode_cursor(2, sort_by="created_at", sort_dir="asc")
    resp_next = SimpleNamespace(headers={})
    attach_pagination_headers(
        resp_next,
        "http://test/missions?state=COMPLETE&offset=0&cursor=old&limit=10&sort_by=created_at&sort_dir=asc",
        PageResult([1, 2], True, cursor, 0, "created_at", "asc"),
        limit=2,
    )
    assert resp_next.headers["X-Has-More"] == "true"
    assert resp_next.headers["X-Next-Cursor"] == cursor
    link = resp_next.headers["Link"]
    assert link.endswith('; rel="next"')
    next_url = link[1 : link.index(">")]
    qs = parse_qs(urlsplit(next_url).query)
    assert qs["cursor"] == [cursor]
    assert qs["limit"] == ["2"]
    assert qs["state"] == ["COMPLETE"]
    assert qs["sort_by"] == ["created_at"]
    assert qs["sort_dir"] == ["asc"]
    assert "offset" not in qs


def test_orchestrator_missions_and_events_pagination_and_filters(monkeypatch: pytest.MonkeyPatch) -> None:
    missions = [
        _make_mission("m-1", state=MissionState.complete, project_id="p1", language="python", offset_minutes=1),
        _make_mission("m-2", state=MissionState.failed, project_id="p1", language="go", offset_minutes=2),
        _make_mission("m-3", state=MissionState.complete, project_id="p2", language="Python", offset_minutes=3),
    ]
    events = [
        _make_event("m-1", "MISSION_QUEUED", MissionState.queued, 1),
        _make_event("m-1", "MISSION_RUNNING", MissionState.running, 2),
        _make_event("m-1", "MISSION_COMPLETE", MissionState.complete, 3),
    ]
    client = _build_orchestrator_client(
        monkeypatch,
        missions=missions,
        events=events,
        agent_events=[],
        logicnodes=[],
        pod_assignments=[],
        projects=[],
    )

    p1 = client.get("/missions", params={"limit": 1, "sort_by": "mission_id", "sort_dir": "asc"})
    assert p1.status_code == 200
    assert [m["mission_id"] for m in p1.json()] == ["m-1"]
    assert p1.headers["X-Has-More"] == "true"
    cur = p1.headers["X-Next-Cursor"]
    assert f"cursor={cur}" in p1.headers["Link"]

    p2 = client.get("/missions", params={"limit": 1, "cursor": cur})
    assert p2.status_code == 200
    assert [m["mission_id"] for m in p2.json()] == ["m-2"]

    filt = client.get("/missions", params={"state": "complete", "language": "python", "project_id": "p2"})
    assert filt.status_code == 200
    assert [m["mission_id"] for m in filt.json()] == ["m-3"]

    assert client.get("/missions", params={"sort_by": "bad_field"}).status_code == 400
    assert client.get("/missions", params={"cursor": "bad!!!"}).status_code == 400
    assert client.get("/missions", params={"cursor": cur, "sort_by": "state"}).status_code == 400

    ev_res = client.get(
        "/missions/m-1/events",
        params={"limit": 1, "sort_by": "created_at", "sort_dir": "desc"},
    )
    assert ev_res.status_code == 200
    assert ev_res.json()[0]["event_type"] == "MISSION_COMPLETE"
    assert ev_res.headers["X-Has-More"] == "true"

    ev_state = client.get(
        "/missions/m-1/events",
        params={"event_type": "MISSION_RUNNING", "sort_by": "to_state", "sort_dir": "asc"},
    )
    assert ev_state.status_code == 200
    assert [e["event_type"] for e in ev_state.json()] == ["MISSION_RUNNING"]
    assert client.get("/missions/m-1/events", params={"sort_by": "nope"}).status_code == 400


def test_orchestrator_operations_endpoints_pagination_and_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    missions = [_make_mission("m-1")]
    events = [
        _make_event("m-1", "MISSION_QUEUED", MissionState.queued, 1),
        _make_event("m-2", "MISSION_FAILED", MissionState.failed, 2),
    ]
    agent_events = [
        {"event_id": 1, "agent_id": "A2", "event_type": "START", "new_state": "RUNNING", "created_at": "2026-12-01T01:00:00+00:00"},
        {"event_id": 2, "agent_id": "A1", "event_type": "STOP", "new_state": "IDLE", "created_at": "2026-12-01T02:00:00+00:00"},
    ]
    logicnodes = [
        {"mission_id": "m-1", "node_id": "n2", "node": {}, "created_at": "2026-12-01T01:00:00+00:00"},
        {"mission_id": "m-1", "node_id": "n1", "node": {}, "created_at": "2026-12-01T02:00:00+00:00"},
    ]
    pod_assignments = [
        {"mission_id": "m-2", "pod_name": "pod-b", "metadata": {}, "assigned_at": "2026-12-01T01:00:00+00:00", "updated_at": "2026-12-01T01:00:00+00:00"},
        {"mission_id": "m-1", "pod_name": "pod-a", "metadata": {}, "assigned_at": "2026-12-01T02:00:00+00:00", "updated_at": "2026-12-01T02:00:00+00:00"},
    ]
    projects = [
        {"project_id": "p-2", "project_name": "Beta", "mission_count": 5, "failed_count": 0, "complete_count": 5, "status": "completed", "last_updated_at": "2026-12-01T01:00:00+00:00"},
        {"project_id": "p-1", "project_name": "Alpha", "mission_count": 1, "failed_count": 1, "complete_count": 0, "status": "paused", "last_updated_at": "2026-12-01T02:00:00+00:00"},
    ]
    client = _build_orchestrator_client(
        monkeypatch,
        missions=missions,
        events=events,
        agent_events=agent_events,
        logicnodes=logicnodes,
        pod_assignments=pod_assignments,
        projects=projects,
    )

    for path, sort_by, expected_first, key in (
        ("/internal/operations/events", "mission_id", "m-1", "mission_id"),
        ("/internal/operations/agent-events", "agent_id", "A1", "agent_id"),
        ("/internal/operations/logicnodes", "node_id", "n1", "node_id"),
        ("/internal/operations/pod-assignments", "pod_name", "pod-a", "pod_name"),
        ("/internal/operations/projects", "mission_count", 1, "mission_count"),
    ):
        resp = client.get(path, params={"limit": 1, "sort_by": sort_by, "sort_dir": "asc"})
        assert resp.status_code == 200, path
        assert resp.json()[0][key] == expected_first
        assert resp.headers["X-Has-More"] == "true"
        assert "X-Next-Cursor" in resp.headers
        assert client.get(path, params={"sort_by": "invalid_col"}).status_code == 400

    ln_mid = client.get("/internal/operations/logicnodes", params={"mission_id": "m-1", "limit": 1})
    assert ln_mid.status_code == 200
    assert ln_mid.json()[0]["mission_id"] == "m-1"

    ev_filt = client.get("/internal/operations/events", params={"event_type": "MISSION_FAILED"})
    assert ev_filt.status_code == 200
    assert [e["event_type"] for e in ev_filt.json()] == ["MISSION_FAILED"]


def test_gateway_append_and_forward_params(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, dict[str, Any]]] = []

    class _StubGateway:
        def _require_reader_access(self, **_kw: Any) -> None:
            return None

        def _require_operator_access(self, **_kw: Any) -> None:
            return None

        def _validate_path_identifier(self, value: str, _label: str) -> str:
            return value

        async def _proxy_get_internal(self, path: str, params: dict[str, Any] | None = None) -> list[Any]:
            calls.append((path, dict(params or {})))
            return []

    stub = _StubGateway()
    monkeypatch.setattr(gw_missions, "_gw", lambda: stub)
    monkeypatch.setattr(gw_ops, "_gw", lambda: stub)

    cursor = encode_cursor(10, sort_by="created_at", sort_dir="desc")

    async def _run() -> None:
        await gw_missions.list_missions(
            limit=10,
            offset=5,
            cursor=cursor,
            sort_by="created_at",
            sort_dir="desc",
            state="COMPLETE",
            project_id="proj-1",
            language="python",
            x_api_key="k",
            authorization=None,
        )
        await gw_missions.get_mission_events(
            "m-1",
            limit=10,
            cursor=cursor,
            sort_by="ts",
            sort_dir="asc",
            event_type="MISSION_COMPLETE",
            x_api_key="k",
            authorization=None,
        )
        await gw_ops.get_operations_events(
            limit=10, cursor=cursor, sort_by="ts", sort_dir="desc", event_type="MISSION_FAILED", x_api_key="k", authorization=None
        )
        await gw_ops.get_operations_agent_events(
            limit=10, cursor=cursor, sort_by="agent_id", sort_dir="asc", x_api_key="k", authorization=None
        )
        await gw_ops.get_operations_logicnodes(
            limit=10, cursor=cursor, sort_by="node_id", sort_dir="asc", mission_id="m-1", x_api_key="k", authorization=None
        )
        await gw_ops.get_operations_pod_assignments(
            limit=10, cursor=cursor, sort_by="pod_name", sort_dir="asc", x_api_key="k", authorization=None
        )
        await gw_ops.get_operations_projects(
            limit=10, cursor=cursor, sort_by="project_id", sort_dir="asc", x_api_key="k", authorization=None
        )

    asyncio.run(_run())
    by_path = dict(calls)
    assert by_path["/missions"] == {
        "limit": 10,
        "offset": 5,
        "cursor": cursor,
        "sort_by": "created_at",
        "sort_dir": "desc",
        "state": "COMPLETE",
        "project_id": "proj-1",
        "language": "python",
    }
    assert by_path["/missions/m-1/events"] == {
        "limit": 10,
        "cursor": cursor,
        "sort_by": "ts",
        "sort_dir": "asc",
        "event_type": "MISSION_COMPLETE",
    }
    assert by_path["/internal/operations/events"]["event_type"] == "MISSION_FAILED"
    assert by_path["/internal/operations/events"]["cursor"] == cursor
    assert by_path["/internal/operations/agent-events"]["cursor"] == cursor
    assert by_path["/internal/operations/logicnodes"]["cursor"] == cursor
    assert by_path["/internal/operations/pod-assignments"]["cursor"] == cursor
    assert by_path["/internal/operations/projects"]["cursor"] == cursor
