"""Tests for Phase 3 universal caller-scoped ``Idempotency-Key`` middleware."""

from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.testclient import TestClient

_GATEWAY_ROOT = Path(__file__).resolve().parents[2] / "services" / "api-gateway"
if str(_GATEWAY_ROOT) not in sys.path:
    sys.path.insert(0, str(_GATEWAY_ROOT))

from api_gateway.idempotency import (  # noqa: E402
    IN_FLIGHT_TTL_SECONDS,
    MAX_CACHED_BODY_BYTES,
    REDIS_KEY_PREFIX,
    _LocalIdempotencyCache,
    _ttl_seconds,
    clear_local_idempotency_cache,
    install_idempotency_middleware,
)


class _AsyncFakeRedis:
    def __init__(self, *, fail_on: set[str] | None = None) -> None:
        self.store: dict[str, tuple[str, int]] = {}
        self.fail_on = fail_on or set()
        self.calls: list[tuple[str, Any]] = []

    async def set(self, key: str, value: str, *, nx: bool = False, ex: int = 0) -> bool:
        self.calls.append(("set", (key, nx, ex)))
        if "set" in self.fail_on:
            raise ConnectionError("redis set down")
        if nx and key in self.store:
            return False
        self.store[key] = (value, ex)
        return True

    async def get(self, key: str) -> str | None:
        self.calls.append(("get", key))
        if "get" in self.fail_on:
            raise ConnectionError("redis get down")
        entry = self.store.get(key)
        return entry[0] if entry is not None else None

    async def delete(self, key: str) -> int:
        self.calls.append(("delete", key))
        if "delete" in self.fail_on:
            raise ConnectionError("redis delete down")
        return 1 if self.store.pop(key, None) is not None else 0


class _SyncFakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    def set(self, key: str, value: str, *, nx: bool = False, ex: int = 0) -> bool:
        if nx and key in self.store:
            return False
        self.store[key] = value
        return True

    def get(self, key: str) -> bytes | None:
        val = self.store.get(key)
        return val.encode("utf-8") if val is not None else None

    def delete(self, key: str) -> int:
        return 1 if self.store.pop(key, None) is not None else 0


@pytest.fixture(autouse=True)
def _reset_cache() -> Any:
    clear_local_idempotency_cache()
    yield
    clear_local_idempotency_cache()


def _build_app(redis_client: Any = None, *, redis_ready: bool | None = None) -> tuple[FastAPI, dict[str, int]]:
    app = FastAPI()
    if redis_client is not None:
        app.state.redis = redis_client
    if redis_ready is not None:
        app.state.redis_ready = redis_ready
    counts = {"post": 0, "patch": 0, "put": 0, "delete": 0, "missions": 0, "flaky": 0, "boom": 0, "get": 0}

    @app.post("/v1/items")
    async def create_item(request: Request) -> JSONResponse:
        counts["post"] += 1
        raw = await request.body()
        payload = json.loads(raw.decode("utf-8")) if raw else {}
        return JSONResponse(status_code=201, content={"n": counts["post"], "echo": payload})

    @app.patch("/v1/items/{item_id}")
    async def patch_item(item_id: str, request: Request) -> PlainTextResponse:
        counts["patch"] += 1
        raw = await request.body()
        return PlainTextResponse(content=f"patched:{item_id}:{raw.decode('utf-8')}:{counts['patch']}", status_code=200)

    @app.put("/v1/items/{item_id}")
    async def put_item(item_id: str, request: Request) -> JSONResponse:
        counts["put"] += 1
        return JSONResponse(status_code=200, content={"id": item_id, "n": counts["put"]})

    @app.delete("/v1/items/{item_id}")
    async def delete_item(item_id: str) -> JSONResponse:
        counts["delete"] += 1
        return JSONResponse(status_code=200, content={"deleted": item_id, "n": counts["delete"]})

    @app.post("/v1/missions")
    async def create_mission() -> JSONResponse:
        counts["missions"] += 1
        return JSONResponse(status_code=201, content={"n": counts["missions"]})

    @app.post("/v1/flaky")
    async def flaky() -> JSONResponse:
        counts["flaky"] += 1
        if counts["flaky"] == 1:
            return JSONResponse(status_code=503, content={"detail": "temporary outage"})
        return JSONResponse(status_code=200, content={"n": counts["flaky"]})

    @app.post("/v1/boom")
    async def boom() -> JSONResponse:
        counts["boom"] += 1
        if counts["boom"] == 1:
            raise RuntimeError("unhandled boom")
        return JSONResponse(status_code=200, content={"n": counts["boom"]})

    @app.post("/v1/large")
    async def large() -> PlainTextResponse:
        return PlainTextResponse(content="x" * (MAX_CACHED_BODY_BYTES + 16), status_code=200)

    @app.get("/v1/items")
    async def list_items() -> JSONResponse:
        counts["get"] += 1
        return JSONResponse(status_code=200, content={"n": counts["get"]})

    install_idempotency_middleware(app)
    return app, counts


def test_replay_returns_identical_response_and_invokes_handler_once() -> None:
    app, counts = _build_app()
    client = TestClient(app)
    headers = {"Idempotency-Key": "key-post-1", "X-API-Key": "caller-a"}

    r1 = client.post("/v1/items", json={"name": "alpha"}, headers=headers)
    r2 = client.post("/v1/items", json={"name": "alpha"}, headers=headers)

    assert r1.status_code == 201
    assert "x-idempotency-replayed" not in {k.lower() for k in r1.headers}
    assert r2.status_code == 201
    assert r2.headers.get("X-Idempotency-Replayed") == "true"
    assert r2.content == r1.content
    assert r2.headers["content-type"].startswith("application/json")
    assert counts["post"] == 1

    p1 = client.patch("/v1/items/42", content=b'{"a":1}', headers={"Idempotency-Key": "k-patch"})
    p2 = client.patch("/v1/items/42", content=b'{"a":1}', headers={"Idempotency-Key": "k-patch"})
    assert p1.text == p2.text == 'patched:42:{"a":1}:1'
    assert p2.headers["X-Idempotency-Replayed"] == "true"
    assert p2.headers["content-type"].startswith("text/plain")

    assert client.put("/v1/items/1", headers={"Idempotency-Key": "k-put"}).json()["n"] == 1
    assert client.put("/v1/items/1", headers={"Idempotency-Key": "k-put"}).headers["X-Idempotency-Replayed"] == "true"
    assert client.delete("/v1/items/1", headers={"Idempotency-Key": "k-del"}).json()["n"] == 1
    assert client.delete("/v1/items/1", headers={"Idempotency-Key": "k-del"}).headers["X-Idempotency-Replayed"] == "true"


def test_different_payload_with_same_key_returns_409() -> None:
    app, counts = _build_app()
    client = TestClient(app)
    headers = {"Idempotency-Key": "dup-payload", "X-API-Key": "caller-a"}

    assert client.post("/v1/items", json={"v": 1}, headers=headers).status_code == 201
    conflict = client.post("/v1/items", json={"v": 2}, headers=headers)
    assert conflict.status_code == 409
    assert conflict.json() == {"detail": "idempotency key reused with different request payload"}
    assert counts["post"] == 1


def test_in_flight_duplicate_returns_409() -> None:
    app = FastAPI()
    entered = threading.Event()
    release = threading.Event()

    @app.post("/v1/slow")
    async def slow() -> JSONResponse:
        entered.set()
        release.wait(timeout=3.0)
        return JSONResponse(status_code=200, content={"ok": True})

    install_idempotency_middleware(app)
    client = TestClient(app)
    headers = {"Idempotency-Key": "in-flight-key", "X-API-Key": "caller-a"}
    results: list[int] = []

    t = threading.Thread(target=lambda: results.append(client.post("/v1/slow", json={}, headers=headers).status_code))
    t.start()
    assert entered.wait(timeout=2.0)
    try:
        dup = client.post("/v1/slow", json={}, headers=headers)
        assert dup.status_code == 409
        assert dup.json() == {"detail": "idempotency key request is already in progress"}
    finally:
        release.set()
        t.join(timeout=3.0)

    assert results == [200]
    replay = client.post("/v1/slow", json={}, headers=headers)
    assert replay.status_code == 200
    assert replay.headers["X-Idempotency-Replayed"] == "true"


def test_different_callers_do_not_collide() -> None:
    app, counts = _build_app()
    client = TestClient(app)

    r_api_a = client.post("/v1/items", json={"same": True}, headers={"Idempotency-Key": "shared", "X-API-Key": "key-a"})
    r_api_b = client.post("/v1/items", json={"same": True}, headers={"Idempotency-Key": "shared", "X-API-Key": "key-b"})
    r_bearer = client.post("/v1/items", json={"same": True}, headers={"Idempotency-Key": "shared", "Authorization": "Bearer tok-c"})
    r_anon = client.post("/v1/items", json={"same": True}, headers={"Idempotency-Key": "shared"})

    assert [r.json()["n"] for r in (r_api_a, r_api_b, r_bearer, r_anon)] == [1, 2, 3, 4]
    assert counts["post"] == 4


def test_5xx_and_unhandled_exception_release_lock_without_caching() -> None:
    app, counts = _build_app()
    client = TestClient(app, raise_server_exceptions=False)
    headers = {"Idempotency-Key": "retry-key", "X-API-Key": "caller-a"}

    assert client.post("/v1/flaky", json={}, headers=headers).status_code == 503
    ok = client.post("/v1/flaky", json={}, headers=headers)
    assert ok.status_code == 200
    assert ok.json() == {"n": 2}
    assert counts["flaky"] == 2

    boom_headers = {"Idempotency-Key": "boom-key", "X-API-Key": "caller-a"}
    assert client.post("/v1/boom", json={}, headers=boom_headers).status_code == 500
    recovered = client.post("/v1/boom", json={}, headers=boom_headers)
    assert recovered.status_code == 200
    assert recovered.json() == {"n": 2}
    assert counts["boom"] == 2


def test_bypass_post_v1_missions_and_non_mutating_and_missing_header() -> None:
    app, counts = _build_app()
    client = TestClient(app)
    headers = {"Idempotency-Key": "bypass-key"}

    assert client.post("/v1/missions", json={}, headers=headers).json() == {"n": 1}
    assert client.post("/v1/missions", json={}, headers=headers).json() == {"n": 2}
    assert client.post("/v1/missions/", json={}, headers=headers).json() == {"n": 3}
    assert client.get("/v1/items", headers=headers).json() == {"n": 1}
    assert client.get("/v1/items", headers=headers).json() == {"n": 2}
    assert client.post("/v1/items", json={}).json()["n"] == 1
    assert client.post("/v1/items", json={}).json()["n"] == 2
    assert counts["missions"] == 3


@pytest.mark.parametrize(
    "bad_key",
    ["", "   ", "has space", "has\ttab", "a" * 129, "bad\nkey"],
)
def test_invalid_idempotency_key_returns_400(bad_key: str) -> None:
    app, counts = _build_app()
    client = TestClient(app)
    resp = client.post("/v1/items", json={"x": 1}, headers={"Idempotency-Key": bad_key})
    assert resp.status_code == 400
    assert resp.json() == {"detail": "invalid Idempotency-Key header"}
    assert counts["post"] == 0


@pytest.mark.asyncio
async def test_non_ascii_idempotency_key_and_non_http_scope() -> None:
    from api_gateway.idempotency import IdempotencyMiddleware

    called = 0

    async def inner(scope: Any, receive: Any, send: Any) -> None:
        nonlocal called
        called += 1

    mw = IdempotencyMiddleware(inner)
    sent: list[dict[str, Any]] = []

    async def send(msg: dict[str, Any]) -> None:
        sent.append(msg)

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"{}", "more_body": False}

    # Non-ASCII raw header bytes -> 400
    await mw(
        {"type": "http", "method": "POST", "path": "/v1/items", "headers": [(b"idempotency-key", b"caf\xe9")]},
        receive,
        send,
    )
    assert sent[0]["status"] == 400
    assert json.loads(sent[1]["body"]) == {"detail": "invalid Idempotency-Key header"}
    assert called == 0

    # Non-HTTP scope (e.g. lifespan/websocket) passes straight through
    await mw({"type": "websocket", "headers": []}, receive, send)
    assert called == 1


def test_redis_async_persistence_and_ttl_and_sync_redis(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GATEWAY_IDEMPOTENCY_TTL_SECONDS", "120")
    fake_redis = _AsyncFakeRedis()
    app, counts = _build_app(redis_client=fake_redis, redis_ready=True)
    client = TestClient(app)
    headers = {"Idempotency-Key": "redis-key-1", "X-API-Key": "secret-api-key"}

    r1 = client.post("/v1/items", json={"hello": "world"}, headers=headers)
    assert r1.status_code == 201
    assert len(fake_redis.store) == 1
    stored_key, (raw_val, stored_ttl) = next(iter(fake_redis.store.items()))
    assert stored_key.startswith(f"{REDIS_KEY_PREFIX}:")
    assert "secret-api-key" not in stored_key
    assert stored_ttl == 120
    assert json.loads(raw_val)["status"] == "completed"
    assert fake_redis.calls[0] == ("set", (stored_key, True, IN_FLIGHT_TTL_SECONDS))

    r2 = client.post("/v1/items", json={"hello": "world"}, headers=headers)
    assert r2.status_code == 201
    assert r2.headers["X-Idempotency-Replayed"] == "true"
    assert counts["post"] == 1

    # Sync Redis mock returning bytes
    sync_redis = _SyncFakeRedis()
    sync_app, sync_counts = _build_app(redis_client=sync_redis)
    sync_client = TestClient(sync_app)
    s1 = sync_client.post("/v1/items", json={"k": 1}, headers={"Idempotency-Key": "sync-1"})
    s2 = sync_client.post("/v1/items", json={"k": 1}, headers={"Idempotency-Key": "sync-1"})
    assert s1.status_code == s2.status_code == 201
    assert s2.headers["X-Idempotency-Replayed"] == "true"
    assert sync_counts["post"] == 1


def test_redis_failures_degrade_gracefully_and_oversized_response_not_cached() -> None:
    failing_redis = _AsyncFakeRedis(fail_on={"set", "get", "delete"})
    app, counts = _build_app(redis_client=failing_redis, redis_ready=True)
    client = TestClient(app)
    headers = {"Idempotency-Key": "fallback-key", "X-API-Key": "caller-a"}

    r1 = client.post("/v1/items", json={"a": 1}, headers=headers)
    r2 = client.post("/v1/items", json={"a": 1}, headers=headers)
    assert r1.status_code == r2.status_code == 201
    assert r2.headers["X-Idempotency-Replayed"] == "true"
    assert counts["post"] == 1

    # Store failure on completion must not crash response
    flaky_store = _AsyncFakeRedis()
    app2, _ = _build_app(redis_client=flaky_store, redis_ready=True)
    orig_set = flaky_store.set

    async def fail_on_completed(key: str, value: str, *, nx: bool = False, ex: int = 0) -> bool:
        if not nx:
            raise ConnectionError("store failed")
        return await orig_set(key, value, nx=nx, ex=ex)

    flaky_store.set = fail_on_completed  # type: ignore[method-assign]
    c2 = TestClient(app2)
    assert c2.post("/v1/items", json={"b": 1}, headers={"Idempotency-Key": "sf-1"}).status_code == 201

    # Release failure on 5xx must not crash response
    del_fail = _AsyncFakeRedis(fail_on={"delete"})
    app3, _ = _build_app(redis_client=del_fail, redis_ready=True)
    c3 = TestClient(app3)
    assert c3.post("/v1/flaky", json={}, headers={"Idempotency-Key": "df-1"}).status_code == 503

    # Redis marked not ready skips Redis entirely
    unused = _AsyncFakeRedis(fail_on={"set"})
    app4, _ = _build_app(redis_client=unused, redis_ready=False)
    c4 = TestClient(app4)
    assert c4.post("/v1/items", json={"c": 1}, headers={"Idempotency-Key": "nr-1"}).status_code == 201
    assert unused.calls == []

    # Oversized responses pass through and release lock without caching
    app5, _ = _build_app()
    c5 = TestClient(app5)
    l1 = c5.post("/v1/large", json={}, headers={"Idempotency-Key": "big-1"})
    l2 = c5.post("/v1/large", json={}, headers={"Idempotency-Key": "big-1"})
    assert l1.status_code == l2.status_code == 200
    assert len(l1.content) == MAX_CACHED_BODY_BYTES + 16
    assert "x-idempotency-replayed" not in {k.lower() for k in l2.headers}


def test_local_cache_bounds_ttl_and_corrupt_redis_record(monkeypatch: pytest.MonkeyPatch) -> None:
    cache = _LocalIdempotencyCache(max_entries=2)
    assert cache.reserve("k1", {"status": "in_progress"}, ttl=60)[0] is True
    assert cache.reserve("k1", {"status": "in_progress"}, ttl=60)[0] is False
    cache.set("k2", {"status": "completed"}, ttl=60)
    cache.set("k3", {"status": "completed"}, ttl=60)
    # k1 was evicted so reserve succeeds again
    assert cache.reserve("k1", {"status": "in_progress"}, ttl=60)[0] is True
    # Expired entry is re-reservable
    cache.set("exp", {"status": "completed"}, ttl=0)
    time.sleep(0.01)
    assert cache.reserve("exp", {"status": "in_progress"}, ttl=60)[0] is True
    cache.delete("exp")
    cache.clear()

    # Corrupt / missing record in Redis -> 409 in progress
    bad_redis = _AsyncFakeRedis()
    bad_redis.store["preseed"] = ("{not-json", 60)
    app, _ = _build_app(redis_client=bad_redis, redis_ready=True)
    orig_get = bad_redis.get

    async def corrupt_get(key: str) -> str:
        return "{not-json"

    bad_redis.get = corrupt_get  # type: ignore[method-assign]
    client = TestClient(app)
    h = {"Idempotency-Key": "corrupt-1"}
    assert client.post("/v1/items", json={"x": 1}, headers=h).status_code == 201
    r = client.post("/v1/items", json={"x": 1}, headers=h)
    assert r.status_code == 409
    assert r.json() == {"detail": "idempotency key request is already in progress"}
    bad_redis.get = orig_get  # type: ignore[method-assign]

    # TTL parsing & clamping
    monkeypatch.delenv("GATEWAY_IDEMPOTENCY_TTL_SECONDS", raising=False)
    assert _ttl_seconds() == 86_400
    monkeypatch.setenv("GATEWAY_IDEMPOTENCY_TTL_SECONDS", "5")
    assert _ttl_seconds() == 60
    monkeypatch.setenv("GATEWAY_IDEMPOTENCY_TTL_SECONDS", "not-an-int")
    assert _ttl_seconds() == 86_400
