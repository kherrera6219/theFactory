"""Phase 3 tests: RFC 9457 Problem Details, API versioning, OpenAPI, and proxy_get_internal."""

from __future__ import annotations

import asyncio
import importlib
import logging
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from fastapi.testclient import TestClient
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

ROOT = Path(__file__).resolve().parents[2]
for _entry in (str(ROOT), str(ROOT / "shared_runtime"), str(ROOT / "services" / "api-gateway")):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from shared_runtime.errors import ErrorCategory, ErrorSeverity, FactoryError
from shared_runtime.http_errors import (
    PROBLEM_JSON_MEDIA_TYPE,
    _http_status_title,
    install_standard_error_handlers,
)

gw = importlib.import_module("api_gateway.main")
gw_admin = importlib.import_module("api_gateway.routers.admin")
gw_proxy = importlib.import_module("api_gateway.proxy_helpers")
gw_versioning = importlib.import_module("api_gateway.versioning")

_PROBLEM_KEYS = {
    "type",
    "title",
    "status",
    "detail",
    "instance",
    "error_code",
    "correlation_id",
}
_SECRET = "sk-ant-api03-1234567890abcdef1234567890"


class _Payload(BaseModel):
    count: int


def _make_error_app() -> FastAPI:
    app = FastAPI()
    install_standard_error_handlers(
        app,
        component="phase3-test",
        logger=logging.getLogger("phase3-test"),
    )

    @app.get("/factory-err")
    def _factory_err() -> None:
        raise FactoryError(
            category=ErrorCategory.INTEGRITY,
            component="phase3-test",
            operation="verify",
            user_message="Digest mismatch.",
            developer_message=f"internal {_SECRET}",
            recovery_action="Re-upload the artifact.",
            severity=ErrorSeverity.CRITICAL,
            code_number=42,
        )

    @app.post("/validate")
    def _validate(body: _Payload) -> dict[str, int]:
        return {"count": body.count}

    @app.get("/http-err")
    def _http_err() -> None:
        raise StarletteHTTPException(
            status_code=429,
            detail=f"Slow down {_SECRET}",
            headers={"Retry-After": "17", "X-Custom": "kept"},
        )

    @app.get("/http-err-custom-corr")
    def _http_err_custom_corr() -> None:
        raise StarletteHTTPException(
            status_code=403,
            detail="Forbidden",
            headers={"x-correlation-id": "upstream-corr"},
        )

    @app.get("/unexpected")
    def _unexpected() -> None:
        raise RuntimeError(f"boom {_SECRET}")

    return app


def test_all_four_handlers_legacy_json_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("API_PROBLEM_JSON_DEFAULT", raising=False)
    client = TestClient(_make_error_app(), raise_server_exceptions=False)

    r_factory = client.get("/factory-err", headers={"X-Request-Id": "cid-1"})
    assert r_factory.status_code == 409
    assert r_factory.headers["content-type"].startswith("application/json")
    assert r_factory.headers["X-Correlation-Id"] == "cid-1"
    assert r_factory.json() == {
        "detail": {
            "user_message": "Digest mismatch.",
            "recovery_action": "Re-upload the artifact.",
            "error_code": "FACTORY-INTEGRITY-042",
        }
    }
    assert _SECRET not in r_factory.text

    r_val = client.post(
        "/validate",
        json={"count": "bad"},
        headers={"X-Correlation-Id": "cid-2"},
    )
    assert r_val.status_code == 422
    assert r_val.headers["content-type"].startswith("application/json")
    assert r_val.headers["X-Correlation-Id"] == "cid-2"
    assert set(r_val.json().keys()) == {"detail"}

    r_http = client.get("/http-err", headers={"X-Correlation-Id": "cid-3"})
    assert r_http.status_code == 429
    assert r_http.headers["content-type"].startswith("application/json")
    assert r_http.headers["Retry-After"] == "17"
    assert r_http.headers["X-Custom"] == "kept"
    assert r_http.headers["X-Correlation-Id"] == "cid-3"
    assert set(r_http.json().keys()) == {"detail"}
    assert _SECRET not in r_http.text

    r_corr = client.get("/http-err-custom-corr", headers={"X-Correlation-Id": "ignored"})
    assert r_corr.status_code == 403
    assert r_corr.headers["x-correlation-id"] == "upstream-corr"

    r_500 = client.get("/unexpected", headers={"X-Correlation-Id": "cid-4"})
    assert r_500.status_code == 500
    assert r_500.headers["content-type"].startswith("application/json")
    assert r_500.headers["X-Correlation-Id"] == "cid-4"
    assert set(r_500.json().keys()) == {"detail"}
    assert _SECRET not in r_500.text


def test_all_four_handlers_problem_json_via_accept_header(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_PROBLEM_JSON_DEFAULT", "false")
    client = TestClient(_make_error_app(), raise_server_exceptions=False)
    accept = {"Accept": f"{PROBLEM_JSON_MEDIA_TYPE}, application/json;q=0.9"}

    r_factory = client.get("/factory-err", headers={**accept, "X-Request-Id": "pf-1"})
    assert r_factory.status_code == 409
    assert r_factory.headers["content-type"].startswith(PROBLEM_JSON_MEDIA_TYPE)
    assert r_factory.headers["X-Correlation-Id"] == "pf-1"
    body_f = r_factory.json()
    assert set(body_f.keys()) == _PROBLEM_KEYS
    assert body_f["type"] == "urn:thefactory:error:factory-integrity-042"
    assert body_f["title"] == ErrorCategory.INTEGRITY.value
    assert body_f["status"] == 409
    assert body_f["instance"] == "/factory-err"
    assert body_f["error_code"] == "FACTORY-INTEGRITY-042"
    assert body_f["correlation_id"] == "pf-1"
    assert _SECRET not in r_factory.text

    r_val = client.post("/validate", json={"count": "bad"}, headers={**accept, "X-Request-Id": "pf-2"})
    assert r_val.status_code == 422
    assert r_val.headers["content-type"].startswith(PROBLEM_JSON_MEDIA_TYPE)
    assert r_val.headers["X-Correlation-Id"] == "pf-2"
    body_v = r_val.json()
    assert set(body_v.keys()) == _PROBLEM_KEYS
    assert body_v["error_code"] == "FACTORY-VALIDATION-001"
    assert body_v["title"] == "RequestValidationError"
    assert body_v["instance"] == "/validate"
    assert isinstance(body_v["detail"], list)

    r_http = client.get("/http-err", headers={**accept, "X-Request-Id": "pf-3"})
    assert r_http.status_code == 429
    assert r_http.headers["content-type"].startswith(PROBLEM_JSON_MEDIA_TYPE)
    assert r_http.headers["Retry-After"] == "17"
    assert r_http.headers["X-Custom"] == "kept"
    assert r_http.headers["X-Correlation-Id"] == "pf-3"
    body_h = r_http.json()
    assert set(body_h.keys()) == _PROBLEM_KEYS
    assert body_h["error_code"] == "FACTORY-HTTP-429"
    assert body_h["title"] == "Too Many Requests"
    assert body_h["instance"] == "/http-err"
    assert _SECRET not in r_http.text

    r_500 = client.get("/unexpected", headers={**accept, "X-Request-Id": "pf-4"})
    assert r_500.status_code == 500
    assert r_500.headers["content-type"].startswith(PROBLEM_JSON_MEDIA_TYPE)
    assert r_500.headers["X-Correlation-Id"] == "pf-4"
    body_u = r_500.json()
    assert set(body_u.keys()) == _PROBLEM_KEYS
    assert body_u["error_code"] == "FACTORY-UNEXPECTED-001"
    assert body_u["status"] == 500
    assert body_u["instance"] == "/unexpected"
    assert _SECRET not in r_500.text


@pytest.mark.parametrize("env_value", ["true", "1", "yes", "on"])
def test_problem_json_env_default_enables_rfc9457_without_accept_header(
    monkeypatch: pytest.MonkeyPatch,
    env_value: str,
) -> None:
    monkeypatch.setenv("API_PROBLEM_JSON_DEFAULT", env_value)
    client = TestClient(_make_error_app(), raise_server_exceptions=False)

    r_http = client.get("/http-err", headers={"X-Request-Id": "env-cid"})
    assert r_http.status_code == 429
    assert r_http.headers["content-type"].startswith(PROBLEM_JSON_MEDIA_TYPE)
    assert r_http.headers["Retry-After"] == "17"
    assert r_http.json()["correlation_id"] == "env-cid"
    assert _http_status_title(499) == "HTTP 499"


def test_versioning_headers_and_deprecation_policy() -> None:
    resp_v1 = Response()
    gw_versioning.apply_api_version_headers("/v1/missions", resp_v1)
    assert resp_v1.headers["API-Version"] == "2.8.0"
    assert resp_v1.headers["X-API-Major-Version"] == "v1"
    assert "Deprecation" not in resp_v1.headers

    resp_v1_root = Response()
    gw_versioning.apply_api_version_headers("/v1", resp_v1_root)
    assert resp_v1_root.headers["API-Version"] == "2.8.0"

    resp_health = Response()
    gw_versioning.apply_api_version_headers("/health", resp_health)
    assert "API-Version" not in resp_health.headers
    assert "X-API-Major-Version" not in resp_health.headers

    resp_v10 = Response()
    gw_versioning.apply_api_version_headers("/v10/missions", resp_v10)
    assert "API-Version" not in resp_v10.headers

    policy = gw_versioning.DeprecatedRoutePolicy(
        sunset_http_date="Wed, 31 Dec 2027 23:59:59 GMT",
        successor_path="/v2/missions",
        notice="Use v2 missions API.",
    )
    resp_dep = Response()
    gw_versioning.apply_api_version_headers(
        "/v1/legacy-missions",
        resp_dep,
        deprecated_routes={"/v1/legacy-missions": policy},
    )
    assert resp_dep.headers["API-Version"] == "2.8.0"
    assert resp_dep.headers["X-API-Major-Version"] == "v1"
    assert resp_dep.headers["Deprecation"] == "true"
    assert resp_dep.headers["Sunset"] == "Wed, 31 Dec 2027 23:59:59 GMT"
    assert resp_dep.headers["Link"] == '</v2/missions>; rel="successor-version"'


def test_gateway_middleware_emits_version_headers_on_v1_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(gw.app.state, "redis", None, raising=False)
    monkeypatch.setattr(gw.app.state, "redis_ready", False, raising=False)
    monkeypatch.setattr(
        gw.app.state,
        "fallback_rate_limiter",
        gw_proxy.InMemorySlidingWindowLimiter(),
        raising=False,
    )
    monkeypatch.setattr(gw, "AUTH_MODE", "api_key")
    monkeypatch.setattr(gw, "GATEWAY_ADMIN_BYPASS", True)
    monkeypatch.setattr(gw, "API_READ_RATE_LIMIT_PER_MINUTE", 1)

    async def _fake_get(*_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
        return []

    monkeypatch.setattr(gw, "_proxy_get_internal", _fake_get)
    client = TestClient(gw.app)

    health = client.get("/health")
    assert health.status_code == 200
    assert "API-Version" not in health.headers
    assert "X-API-Major-Version" not in health.headers

    ok = client.get("/v1/missions")
    assert ok.status_code == 200
    assert ok.headers["API-Version"] == "2.8.0"
    assert ok.headers["X-API-Major-Version"] == "v1"

    limited = client.get("/v1/missions")
    assert limited.status_code == 429
    assert limited.headers["API-Version"] == "2.8.0"
    assert limited.headers["X-API-Major-Version"] == "v1"


def test_openapi_bearer_auth_and_problem_details_schema() -> None:
    gw.app.openapi_schema = None
    schema = gw.app.openapi()
    components = schema["components"]

    schemes = components["securitySchemes"]
    assert schemes["api_key"]["type"] == "apiKey"
    assert schemes["bearerAuth"] == {
        "type": "http",
        "scheme": "bearer",
        "bearerFormat": "JWT",
        "description": "OIDC JWT bearer token (hybrid or oidc AUTH_MODE).",
    }

    problem_schema = components["schemas"]["ProblemDetails"]
    assert set(problem_schema["required"]) == _PROBLEM_KEYS
    assert set(problem_schema["properties"].keys()) == _PROBLEM_KEYS

    missions_get = schema["paths"]["/v1/missions"]["get"]
    assert missions_get["security"] == [{"api_key": []}, {"bearerAuth": []}]
    assert missions_get["responses"]["401"]["description"] == "Missing or invalid X-API-Key header."
    assert (
        missions_get["responses"]["403"]["description"]
        == "API key lacks the required role for this operation."
    )
    for status in ("401", "403", "422"):
        assert missions_get["responses"][status]["content"][PROBLEM_JSON_MEDIA_TYPE] == {
            "schema": {"$ref": "#/components/schemas/ProblemDetails"}
        }

    health_get = schema["paths"]["/health"]["get"]
    assert "security" not in health_get


def test_proxy_get_internal_forwards_extra_headers_and_protects_api_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[httpx.Request] = []

    class _CaptureTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            captured.append(request)
            return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(gw, "_require_internal_service_api_key", lambda: "internal-secret")
    monkeypatch.setattr(gw, "ORCHESTRATOR_URL", "http://orchestrator:8001")
    client = httpx.AsyncClient(transport=_CaptureTransport())
    monkeypatch.setattr(gw.app.state, "http_client", client, raising=False)

    async def _run() -> None:
        try:
            res_default = await gw_proxy.proxy_get_internal("/internal/default")
            assert res_default == {"ok": True}
            assert captured[-1].headers["x-api-key"] == "internal-secret"
            assert "x-operator-id" not in captured[-1].headers

            res_extra = await gw_proxy.proxy_get_internal(
                "/internal/audit",
                params={"limit": 5},
                extra_headers={
                    "x-operator-id": "alice@example.com",
                    "x-tenant-id": "tenant-1",
                    "x-api-key": "attacker-override",
                },
            )
            assert res_extra == {"ok": True}
            req = captured[-1]
            assert req.headers["x-api-key"] == "internal-secret"
            assert req.headers["x-operator-id"] == "alice@example.com"
            assert req.headers["x-tenant-id"] == "tenant-1"
            assert req.url.params["limit"] == "5"
        finally:
            await client.aclose()

    asyncio.run(_run())


def test_proxy_get_with_identity_supports_two_arg_mock(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, dict[str, Any] | None]] = []

    async def _two_arg_mock(path: str, *, params: dict[str, Any] | None = None) -> dict[str, Any]:
        calls.append((path, params))
        return {"mocked": True}

    monkeypatch.setattr(gw, "_proxy_get_internal", _two_arg_mock)
    res = asyncio.run(
        gw_admin._proxy_get_with_identity(
            gw,
            "/v1/audit/verify",
            params={"project_id": "p1"},
            extra_headers={"x-operator-id": "op"},
        )
    )
    assert res == {"mocked": True}
    assert calls == [("/v1/audit/verify", {"project_id": "p1"})]


def test_starlette_http_exception_not_masked_by_fastapi_exception_type() -> None:
    app = _make_error_app()

    @app.get("/fastapi-exc")
    def _fastapi_exc() -> None:
        raise HTTPException(
            status_code=400,
            detail="Bad input",
            headers={"X-Reason": "unit"},
        )

    client = TestClient(app, raise_server_exceptions=False)
    resp = client.get("/fastapi-exc", headers={"Accept": PROBLEM_JSON_MEDIA_TYPE})
    assert resp.status_code == 400
    assert resp.headers["content-type"].startswith(PROBLEM_JSON_MEDIA_TYPE)
    assert resp.headers["X-Reason"] == "unit"
    assert resp.json()["error_code"] == "FACTORY-HTTP-400"
