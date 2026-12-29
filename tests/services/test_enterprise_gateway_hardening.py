"""Behavioral tests for enterprise api-gateway hardening controls."""

from __future__ import annotations

import asyncio
import importlib
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
for _entry in (str(ROOT), str(ROOT / "shared_runtime"), str(ROOT / "services" / "api-gateway")):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

gw = importlib.import_module("api_gateway.main")
gw_openapi = importlib.import_module("api_gateway.openapi")
gw_proxy = importlib.import_module("api_gateway.proxy_helpers")
gw_schemas = importlib.import_module("api_gateway.schemas")


class _StubRedis:
    def __init__(self, *, fail_rate_limit: bool = False) -> None:
        self.store: dict[str, str] = {}
        self.fail_rate_limit = fail_rate_limit

    async def ping(self) -> bool:
        return True

    async def get(self, key: str) -> str | None:
        return self.store.get(key)

    async def set(self, key: str, value: str, ex: int | None = None, nx: bool = False) -> bool:
        if nx and key in self.store:
            return False
        self.store[key] = value
        return True

    async def incr(self, _key: str) -> int:
        if self.fail_rate_limit:
            raise ConnectionError("redis down")
        return 1

    async def expire(self, _key: str, _ttl: int) -> bool:
        return True

    async def delete(self, key: str) -> int:
        self.store.pop(key, None)
        return 1

    async def xadd(self, *_args: Any, **_kwargs: Any) -> str:
        return "1-0"

    async def aclose(self) -> None:
        return None


def test_idempotency_key_is_scoped_by_hashed_caller_identity() -> None:
    unscoped = gw._idempotency_redis_key("same-key")
    caller_a = gw._idempotency_redis_key("same-key", caller_scope="api_key:secret-alpha")
    caller_b = gw._idempotency_redis_key("same-key", caller_scope="api_key:secret-beta")

    assert caller_a != caller_b
    assert caller_a != unscoped
    assert "secret-alpha" not in caller_a
    assert "secret-beta" not in caller_b
    assert gw._derive_caller_scope(x_api_key="k1", authorization=None) == "api_key:k1"
    assert gw._derive_caller_scope(x_api_key="k1", authorization="Bearer tok") == "auth:Bearer tok"
    assert gw._derive_caller_scope(x_api_key=object(), authorization=None) is None


def test_create_mission_isolates_same_idempotency_key_across_api_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis_client = _StubRedis()
    monkeypatch.setattr(gw.app.state, "redis", redis_client, raising=False)
    monkeypatch.setattr(gw.app.state, "redis_ready", True, raising=False)
    monkeypatch.setattr(gw, "AUTH_MODE", "api_key")
    monkeypatch.setattr(gw, "GATEWAY_ADMIN_BYPASS", False)
    monkeypatch.setattr(
        gw,
        "_gateway_api_key_roles",
        lambda: {"key-alpha": {"mutate", "read"}, "key-beta": {"mutate", "read"}},
    )
    created: list[str] = []

    async def _fake_post(_path: str, *, json_body: dict[str, Any], **_kwargs: Any) -> dict[str, Any]:
        created.append(json_body["mission_id"])
        return {
            "mission_id": json_body["mission_id"],
            "prompt": json_body["prompt"],
            "requested_target_language": json_body["requested_target_language"],
            "metadata": json_body["metadata"],
            "project_id": json_body.get("project_id"),
            "state": "QUEUED",
            "created_at": json_body["created_at"],
        }

    monkeypatch.setattr(gw, "_proxy_post_internal", _fake_post)
    payload = gw_schemas.MissionCreate(
        prompt="Build an isolated tenant telemetry service",
        requested_target_language="python",
    )

    first = asyncio.run(
        gw.create_mission(payload, idempotency_key="shared-idem", x_api_key="key-alpha")
    )
    second = asyncio.run(
        gw.create_mission(payload, idempotency_key="shared-idem", x_api_key="key-beta")
    )
    replay = asyncio.run(
        gw.create_mission(payload, idempotency_key="shared-idem", x_api_key="key-alpha")
    )

    assert first.mission_id != second.mission_id
    assert replay.mission_id == first.mission_id
    assert len(created) == 2


def test_schemas_are_pydantic_v2_without_v1_validator_hook() -> None:
    assert "__get_validators__" not in gw_schemas.MissionCreate.__dict__
    models = [
        gw_schemas.MissionMetadataPatchRequest,
        gw_schemas.ResolveQcBlockRequest,
        gw_schemas.SowCreateRequest,
        gw_schemas.PmFeatureContractRequest,
        gw_schemas.KnowledgePackPreviewRequest,
        gw_schemas.KnowledgePackStageRequest,
        gw_schemas.KnowledgePackApproveRequest,
        gw_schemas.KnowledgePackPublishRequest,
        gw_schemas.KnowledgePackQueryRequest,
        gw_schemas.KnowledgePackRollbackRequest,
        gw_schemas.KnowledgePackRevokeRequest,
        gw_schemas.KnowledgePackUploadRequest,
        gw_schemas.KnowledgePackProcessJobsRequest,
    ]
    for model_cls in models:
        assert model_cls.model_config.get("extra") == "allow"

    # Extra legacy keys remain accepted while invalid typed field types fail validation
    assert gw_schemas.KnowledgePackQueryRequest(query="py", extra_key="ok").query == "py"
    with pytest.raises(ValueError):
        gw_schemas.KnowledgePackQueryRequest(top_k=999)


def test_allowed_llm_models_matches_current_12_model_4_tier_catalog() -> None:
    expected = {
        "gemini-4-carbon": "gemini",
        "gemini-4-neon": "gemini",
        "gemini-4-helium": "gemini",
        "gemini-4-hydrogen": "gemini",
        "gpt-6.3-astra": "openai",
        "gpt-6.2-sol": "openai",
        "gpt-6.1-terra": "openai",
        "gpt-6-luna": "openai",
        "claude-fable-5-2": "anthropic",
        "claude-opus-5-5": "anthropic",
        "claude-sonnet-5-5": "anthropic",
        "claude-haiku-5-5": "anthropic",
    }
    assert gw.ALLOWED_LLM_MODELS == expected
    assert "gemini-4-argon" not in gw.ALLOWED_LLM_MODELS
    assert "gpt-5.6" not in gw.ALLOWED_LLM_MODELS
    assert "claude-opus-4-8" not in gw.ALLOWED_LLM_MODELS


def test_openapi_version_tags_and_single_security_header_middleware() -> None:
    gw.app.openapi_schema = None
    schema = gw.app.openapi()
    assert schema["info"]["version"] == "3.1.0"
    assert gw_openapi.openapi_tag_for_path("/v1/knowledge-packs") == "knowledge-packs"
    assert gw_openapi.openapi_tag_for_path("/v1/knowledge-packs/stage") == "knowledge-packs"
    assert gw_openapi.openapi_tag_for_path("/v1/audit/verify") == "audit"
    assert gw_openapi.openapi_tag_for_path("/v1/compliance/dsar/export") == "compliance"
    assert gw_openapi.openapi_tag_for_path("/v1/operations/feature-flags") == "operations"
    assert schema["paths"]["/v1/knowledge-packs"]["get"]["tags"] == ["knowledge-packs"]

    middleware_names = [getattr(m.cls, "__name__", "") for m in gw.app.user_middleware]
    assert "_security_hardening_headers" not in middleware_names
    assert not hasattr(gw, "_security_hardening_headers")

    with TestClient(gw.app) as client:
        resp = client.get("/health")
    assert resp.headers["Referrer-Policy"] == "no-referrer"
    assert "accelerometer=()" in resp.headers["Permissions-Policy"]
    assert resp.headers["X-XSS-Protection"] == "0"
    assert resp.headers["Cross-Origin-Opener-Policy"] == "same-origin"
    assert resp.headers["Cross-Origin-Embedder-Policy"] == "require-corp"


def test_in_memory_fallback_rate_limiter_bounds_memory_and_enforces_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    limiter = gw_proxy.InMemorySlidingWindowLimiter(max_keys=3)
    blocked, retry_after, remaining = limiter.check(
        "caller-1", limit=2, window_seconds=60, bucket="read", now=100.0
    )
    assert (blocked, remaining) == (False, 1)
    assert retry_after >= 1
    blocked, _, remaining = limiter.check(
        "caller-1", limit=2, window_seconds=60, bucket="read", now=101.0
    )
    assert (blocked, remaining) == (False, 0)
    blocked, _, remaining = limiter.check(
        "caller-1", limit=2, window_seconds=60, bucket="read", now=102.0
    )
    assert (blocked, remaining) == (True, 0)
    # After window expires, requests are allowed again
    blocked, _, remaining = limiter.check(
        "caller-1", limit=2, window_seconds=60, bucket="read", now=170.0
    )
    assert (blocked, remaining) == (False, 1)

    # Eviction keeps key count bounded
    for idx in range(10):
        limiter.check(f"caller-{idx}", limit=5, window_seconds=60, now=170.0)
    assert len(limiter._buckets) <= 3

    # Middleware falls back to memory limiter when Redis is unavailable
    monkeypatch.setattr(gw.app.state, "redis", None, raising=False)
    monkeypatch.setattr(gw.app.state, "redis_ready", False, raising=False)
    monkeypatch.setattr(gw, "API_READ_RATE_LIMIT_PER_MINUTE", 2)
    monkeypatch.setattr(gw.app.state, "fallback_rate_limiter", gw_proxy.InMemorySlidingWindowLimiter(), raising=False)
    monkeypatch.setattr(gw, "AUTH_MODE", "api_key")
    monkeypatch.setattr(gw, "GATEWAY_ADMIN_BYPASS", True)

    async def _fake_get(*_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
        return []

    monkeypatch.setattr(gw, "_proxy_get_internal", _fake_get)
    client = TestClient(gw.app)
    r1 = client.get("/v1/missions")
    r2 = client.get("/v1/missions")
    r3 = client.get("/v1/missions")
    assert r1.status_code == 200
    assert r1.headers.get("X-RateLimit-Source") == "memory-fallback"
    assert r2.status_code == 200
    assert r3.status_code == 429
    assert r3.headers.get("X-RateLimit-Source") == "memory-fallback"
    assert int(r3.headers["Retry-After"]) >= 1


def test_sse_connection_cap_returns_503_with_retry_after_and_releases(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis_client = _StubRedis()
    monkeypatch.setattr(gw.app.state, "redis", redis_client, raising=False)
    monkeypatch.setattr(gw.app.state, "redis_ready", True, raising=False)
    monkeypatch.setattr(gw.app.state, "active_sse_connections", 0, raising=False)
    monkeypatch.setattr(gw, "GATEWAY_MAX_SSE_CONNECTIONS", 1)
    monkeypatch.setattr(gw, "GATEWAY_ADMIN_BYPASS", True)

    async def _one_event(*_args: Any, **_kwargs: Any) -> AsyncIterator[str]:
        yield "event: connected\ndata: {}\n\n"

    monkeypatch.setattr(gw, "_state_stream_sse_generator", _one_event)

    async def _run() -> None:
        resp1 = await gw.stream_state_events(x_api_key=None, authorization=None)
        assert gw.app.state.active_sse_connections == 1
        with pytest.raises(HTTPException) as exc_info:
            await gw.stream_state_events(x_api_key=None, authorization=None)
        assert exc_info.value.status_code == 503
        assert exc_info.value.headers is not None
        assert exc_info.value.headers["Retry-After"] == "5"

        chunks = [chunk async for chunk in resp1.body_iterator]
        assert chunks == ["event: connected\ndata: {}\n\n"]
        assert gw.app.state.active_sse_connections == 0

    asyncio.run(_run())


def test_lifespan_manages_shared_httpx_client_and_proxy_reuses_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_clients: list[httpx.AsyncClient] = []

    class _CountingTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"ok": True, "path": request.url.path})

    monkeypatch.setattr(gw, "redis", None)
    monkeypatch.setattr(gw, "_require_internal_service_api_key", lambda: "internal-key")
    monkeypatch.setattr(gw, "ORCHESTRATOR_URL", "http://orchestrator:8001")
    monkeypatch.setattr(
        gw,
        "_create_shared_http_client",
        lambda: httpx.AsyncClient(
            transport=_CountingTransport(),
            limits=httpx.Limits(max_connections=100, max_keepalive_connections=30),
        ),
    )

    async def _run() -> None:
        async with gw.lifespan(gw.app):
            shared = gw.app.state.http_client
            assert isinstance(shared, httpx.AsyncClient)
            assert not shared.is_closed
            seen_clients.append(shared)
            res1 = await gw_proxy.proxy_get_internal("/internal/one")
            res2 = await gw_proxy.proxy_get_internal("/internal/two")
            assert res1 == {"ok": True, "path": "/internal/one"}
            assert res2 == {"ok": True, "path": "/internal/two"}
            assert gw.app.state.http_client is shared
        assert seen_clients[0].is_closed
        assert gw.app.state.http_client is None

    asyncio.run(_run())


def test_large_object_store_redirect_streams_response(monkeypatch: pytest.MonkeyPatch) -> None:
    class _StreamTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            if request.url.host == "orchestrator":
                return httpx.Response(
                    302,
                    headers={"location": "http://object-store:9000/bucket/archive.zip"},
                )
            return httpx.Response(
                200,
                content=b"PK\x03\x04zipdata",
                headers={
                    "content-type": "application/zip",
                    "content-disposition": 'attachment; filename="archive.zip"',
                },
            )

    monkeypatch.setattr(gw, "_require_internal_service_api_key", lambda: "internal-key")
    monkeypatch.setattr(gw, "ORCHESTRATOR_URL", "http://orchestrator:8001")
    client = httpx.AsyncClient(transport=_StreamTransport())
    monkeypatch.setattr(gw.app.state, "http_client", client, raising=False)

    async def _run() -> None:
        try:
            resp = await gw_proxy.proxy_get_internal("/missions/m1/artifact")
            assert resp.status_code == 200
            assert hasattr(resp, "body_iterator")
            body = b"".join([chunk async for chunk in resp.body_iterator])
            assert body == b"PK\x03\x04zipdata"
            assert resp.headers.get("content-disposition") == 'attachment; filename="archive.zip"'
        finally:
            await client.aclose()

    asyncio.run(_run())


def test_new_enterprise_proxy_routes_rbac_and_pagination_forwarding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorded: list[tuple[str, str, dict[str, Any] | None, dict[str, str] | None]] = []

    async def _fake_get(path: str, *, params: dict[str, Any] | None = None) -> Any:
        recorded.append(("GET", path, params, None))
        if path == "/missions" or path.endswith("/audit-reports"):
            return []
        return {"ok": True, "path": path, "params": params}

    async def _fake_delete(
        path: str,
        *,
        params: dict[str, Any] | None = None,
        timeout: float = 10.0,
        extra_headers: dict[str, str] | None = None,
    ) -> Any:
        recorded.append(("DELETE", path, params, extra_headers))
        return {"erased": True, "path": path}

    monkeypatch.setattr(gw, "AUTH_MODE", "api_key")
    monkeypatch.setattr(gw, "GATEWAY_ADMIN_BYPASS", False)
    monkeypatch.setattr(gw.app.state, "redis", None, raising=False)
    monkeypatch.setattr(gw.app.state, "redis_ready", False, raising=False)
    monkeypatch.setattr(
        gw,
        "_gateway_api_key_roles",
        lambda: {"read-key": {"read"}, "admin-key": {"admin", "mutate", "read"}},
    )
    monkeypatch.setattr(gw, "_proxy_get_internal", _fake_get)
    monkeypatch.setattr(gw, "_proxy_delete_internal", _fake_delete)
    monkeypatch.setattr(gw, "API_READ_RATE_LIMIT_PER_MINUTE", 600)

    client = TestClient(gw.app)
    # Admin-only endpoints reject read-key
    assert client.get("/v1/audit/verify", headers={"x-api-key": "read-key"}).status_code == 403
    assert (
        client.get("/v1/compliance/dsar/export", headers={"x-api-key": "read-key"}).status_code
        == 403
    )
    assert (
        client.delete("/v1/compliance/missions/m1", headers={"x-api-key": "read-key"}).status_code
        == 403
    )

    # Admin-only endpoints succeed for admin-key and forward params + operator header
    r_verify = client.get(
        "/v1/audit/verify?project_id=proj-1", headers={"x-api-key": "admin-key"}
    )
    assert r_verify.status_code == 200
    assert recorded[-1] == ("GET", "/v1/audit/verify", {"project_id": "proj-1"}, None)

    r_dsar = client.get(
        "/v1/compliance/dsar/export?subject_id=alice&mission_id=m-1&project_id=proj-1",
        headers={"x-api-key": "admin-key"},
    )
    assert r_dsar.status_code == 200
    assert recorded[-1] == (
        "GET",
        "/v1/compliance/dsar/export",
        {"subject_id": "alice", "mission_id": "m-1", "project_id": "proj-1"},
        None,
    )

    r_erase = client.delete(
        "/v1/compliance/missions/m-1", headers={"x-api-key": "admin-key"}
    )
    assert r_erase.status_code == 200
    assert recorded[-1] == (
        "DELETE",
        "/v1/compliance/missions/m-1",
        None,
        {"x-operator-id": "gateway-admin", "x-caller-roles": "admin,mutate,read"},
    )

    # Feature flags endpoint accessible to reader/operator
    r_flags = client.get("/v1/operations/feature-flags", headers={"x-api-key": "read-key"})
    assert r_flags.status_code == 200
    assert recorded[-1] == ("GET", "/v1/operations/feature-flags", None, None)

    # Pagination & sorting forwarding on list routes (only non-default forwarded)
    r_missions = client.get(
        "/v1/missions?limit=10&offset=20&sort_by=created_at&sort_dir=desc",
        headers={"x-api-key": "read-key"},
    )
    assert r_missions.status_code == 200
    assert recorded[-1] == (
        "GET",
        "/missions",
        {"limit": 10, "offset": 20, "sort_by": "created_at", "sort_dir": "desc"},
        None,
    )
    r_reports = client.get(
        "/v1/missions/m-1/audit-reports?limit=300", headers={"x-api-key": "read-key"}
    )
    assert r_reports.status_code == 200
    assert recorded[-1] == (
        "GET",
        "/internal/missions/m-1/audit-reports",
        {"limit": 300},
        None,
    )


def test_proxy_delete_internal_handles_json_empty_and_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(gw, "_require_internal_service_api_key", lambda: "internal-key")
    monkeypatch.setattr(gw, "ORCHESTRATOR_URL", "http://orchestrator:8001")

    def _make_client(handler: Any) -> httpx.AsyncClient:
        class _T(httpx.AsyncBaseTransport):
            async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
                return handler(request)

        return httpx.AsyncClient(transport=_T())

    async def _run() -> None:
        monkeypatch.setattr(
            gw.app.state,
            "http_client",
            _make_client(lambda _r: httpx.Response(200, json={"erased": True})),
            raising=False,
        )
        res = await gw_proxy.proxy_delete_internal(
            "/v1/compliance/missions/m1", extra_headers={"x-operator-id": "admin"}
        )
        assert res == {"erased": True}

        monkeypatch.setattr(
            gw.app.state,
            "http_client",
            _make_client(lambda _r: httpx.Response(204, content=b"")),
            raising=False,
        )
        empty = await gw_proxy.proxy_delete_internal("/v1/compliance/missions/m1")
        assert empty.status_code == 204

        def _timeout(_r: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("slow")

        monkeypatch.setattr(gw.app.state, "http_client", _make_client(_timeout), raising=False)
        with pytest.raises(HTTPException) as exc:
            await gw_proxy.proxy_delete_internal("/v1/compliance/missions/m1")
        assert exc.value.status_code == 504

        def _down(_r: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("down")

        monkeypatch.setattr(gw.app.state, "http_client", _make_client(_down), raising=False)
        with pytest.raises(HTTPException) as exc:
            await gw_proxy.proxy_delete_internal("/v1/compliance/missions/m1")
        assert exc.value.status_code == 502

    asyncio.run(_run())

