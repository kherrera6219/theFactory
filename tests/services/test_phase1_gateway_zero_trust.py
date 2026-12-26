"""Phase 1 tests: gateway RBAC, JWT jti revocation, identity headers, and strict prod startup."""

from __future__ import annotations

import asyncio
import importlib
import logging
import sys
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
gw_revocation = importlib.import_module("api_gateway.token_revocation")
gw_admin = importlib.import_module("api_gateway.routers.admin")
gw_auth = importlib.import_module("api_gateway.auth_helpers")


@pytest.fixture(autouse=True)
def _reset_revocations() -> Any:
    gw_revocation.clear_local_revocations()
    yield
    gw_revocation.clear_local_revocations()


class _FakeRedis:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.data: dict[str, tuple[str, int | None]] = {}
        self.get_calls: list[str] = []

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        if self.fail:
            raise ConnectionError("redis unreachable with secret-token")
        self.data[key] = (value, ex)
        return True

    async def get(self, key: str) -> str | None:
        self.get_calls.append(key)
        if self.fail:
            raise ConnectionError("redis unreachable")
        entry = self.data.get(key)
        return entry[0] if entry is not None else None


# ---------------------------------------------------------------------------
# Token revocation unit tests
# ---------------------------------------------------------------------------


def test_local_revocation_cache_ttl_extension_pruning_and_eviction() -> None:
    cache = gw_revocation.LocalRevocationCache(max_entries=2)
    h1 = gw_revocation.hash_jti("jti-1")
    h2 = gw_revocation.hash_jti("jti-2")
    h3 = gw_revocation.hash_jti("jti-3")

    cache.add_hash(h1, expires_in_seconds=10, now=100.0)
    # Re-adding extends expiry rather than shortening it.
    cache.add_hash(h1, expires_in_seconds=2, now=100.0)
    assert cache.contains_hash(h1, now=105.0) is True
    assert cache.contains_hash(h1, now=110.0) is False
    # Expired lookup deletes entry lazily.
    assert len(cache) == 0

    # Evicts expired entries first, then oldest live entry when at capacity.
    cache.add_hash(h1, expires_in_seconds=5, now=200.0)
    cache.add_hash(h2, expires_in_seconds=60, now=200.0)
    cache.add_hash(h3, expires_in_seconds=60, now=206.0)
    assert len(cache) == 2
    assert cache.contains_hash(h2, now=206.0) is True
    assert cache.contains_hash(h3, now=206.0) is True

    h4 = gw_revocation.hash_jti("jti-4")
    cache.add_hash(h4, expires_in_seconds=60, now=207.0)
    assert len(cache) == 2
    assert cache.contains_hash(h2, now=207.0) is False
    assert cache.contains_hash(h3, now=207.0) is True
    assert cache.contains_hash(h4, now=207.0) is True

    cache.clear()
    assert len(cache) == 0


def test_revoke_token_jti_redis_persistence_and_graceful_fallback(caplog: pytest.LogCaptureFixture) -> None:
    redis_ok = _FakeRedis()
    raw_jti = "sensitive-jti-value-123"
    jti_hash = asyncio.run(
        gw_revocation.revoke_token_jti(
            f"  {raw_jti}  ",
            expires_in_seconds=999_999,
            redis_client=redis_ok,
        )
    )
    assert jti_hash == gw_revocation.hash_jti(raw_jti)
    redis_key = gw_revocation.revocation_redis_key(jti_hash)
    assert raw_jti not in redis_key
    assert redis_key.startswith("factory:revoked:jti:")
    assert redis_ok.data[redis_key] == ("1", gw_revocation.MAX_REVOCATION_TTL_SECONDS)
    assert gw_revocation.is_token_revoked(raw_jti) is True
    assert gw_revocation.is_token_revoked("   ") is False

    with pytest.raises(ValueError, match="non-empty"):
        gw_revocation.revoke_token_jti_local("   ")

    # Degrades gracefully with WARNING when Redis fails, without logging raw jti.
    gw_revocation.clear_local_revocations()
    redis_down = _FakeRedis(fail=True)
    with caplog.at_level(logging.WARNING, logger="api_gateway.token_revocation"):
        fallback_hash = asyncio.run(
            gw_revocation.revoke_token_jti(raw_jti, expires_in_seconds=120, redis_client=redis_down)
        )
    assert fallback_hash == jti_hash
    assert gw_revocation.is_token_revoked(raw_jti) is True
    assert "ConnectionError" in caplog.text
    assert raw_jti not in caplog.text
    assert "secret-token" not in caplog.text


def test_is_token_revoked_async_checks_local_then_redis(caplog: pytest.LogCaptureFixture) -> None:
    redis_ok = _FakeRedis()
    jti = "cross-replica-jti"
    jti_hash = gw_revocation.hash_jti(jti)
    redis_ok.data[gw_revocation.revocation_redis_key(jti_hash)] = ("1", 600)

    assert asyncio.run(gw_revocation.is_token_revoked_async("   ", redis_client=redis_ok)) is False
    assert asyncio.run(gw_revocation.is_token_revoked_async("unknown-jti", redis_client=None)) is False
    assert asyncio.run(gw_revocation.is_token_revoked_async("unknown-jti", redis_client=redis_ok)) is False

    # First check hits Redis and warms local cache; second hits local cache only.
    assert asyncio.run(gw_revocation.is_token_revoked_async(jti, redis_client=redis_ok)) is True
    calls_after_first = len(redis_ok.get_calls)
    assert asyncio.run(gw_revocation.is_token_revoked_async(jti, redis_client=redis_ok)) is True
    assert len(redis_ok.get_calls) == calls_after_first

    # Redis error degrades gracefully.
    gw_revocation.clear_local_revocations()
    redis_down = _FakeRedis(fail=True)
    with caplog.at_level(logging.WARNING, logger="api_gateway.token_revocation"):
        assert asyncio.run(gw_revocation.is_token_revoked_async(jti, redis_client=redis_down)) is False
    assert "ConnectionError" in caplog.text


def test_decode_oidc_token_rejects_revoked_jti_and_classifies_reason(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _FakeJwt:
        @staticmethod
        def decode(_token: str, _secret: str, **_kwargs: Any) -> dict[str, Any]:
            return {"sub": "user-1", "jti": "jti-revoked-1", "roles": ["admin"]}

    monkeypatch.setattr(gw, "jwt", _FakeJwt)
    monkeypatch.setattr(gw, "OIDC_SHARED_SECRET", "shared-secret")
    monkeypatch.setattr(gw, "OIDC_STRICT_CLAIMS", False)
    monkeypatch.setattr(gw, "OIDC_AUDIENCE", "")
    monkeypatch.setattr(gw, "OIDC_ISSUER_URL", "")

    assert gw._decode_oidc_token("tok")["jti"] == "jti-revoked-1"
    gw_revocation.revoke_token_jti_local("jti-revoked-1", expires_in_seconds=300)

    with pytest.raises(HTTPException) as exc_info:
        gw._decode_oidc_token("tok")
    assert exc_info.value.status_code == 401
    assert exc_info.value.detail == "revoked bearer token"
    assert gw._classify_auth_failure_reason(401, str(exc_info.value.detail)) == "revoked_token"


# ---------------------------------------------------------------------------
# Compliance read RBAC and identity propagation headers
# ---------------------------------------------------------------------------


def test_require_compliance_read_access_across_auth_modes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gw, "GATEWAY_ADMIN_BYPASS", False)
    monkeypatch.setattr(gw, "ORCHESTRATOR_ADMIN_API_KEY", "adm-key")
    monkeypatch.setattr(gw, "ORCHESTRATOR_READONLY_API_KEY", "ro-key")
    monkeypatch.setattr(gw, "INTERNAL_SERVICE_API_KEY", "")
    monkeypatch.setattr(gw, "ORCHESTRATOR_API_KEYS", "aud-key=compliance_auditor;mut-key=mutate")

    monkeypatch.setattr(gw, "AUTH_MODE", "api_key")
    gw._require_compliance_read_access(x_api_key="aud-key", authorization=None)
    gw._require_compliance_read_access(x_api_key="adm-key", authorization=None)
    for bad_key in (None, "unknown-key"):
        with pytest.raises(HTTPException) as exc:
            gw._require_compliance_read_access(x_api_key=bad_key, authorization=None)
        assert exc.value.status_code == 401
    for low_key in ("ro-key", "mut-key"):
        with pytest.raises(HTTPException) as exc:
            gw._require_compliance_read_access(x_api_key=low_key, authorization=None)
        assert exc.value.status_code == 403

    # Hybrid mode supports both bearer and api_key.
    monkeypatch.setattr(gw, "AUTH_MODE", "hybrid")
    monkeypatch.setattr(gw, "_decode_oidc_token", lambda _t: {"roles": ["compliance_auditor"]})
    gw._require_compliance_read_access(x_api_key=None, authorization="Bearer aud-tok")
    gw._require_compliance_read_access(x_api_key="aud-key", authorization=None)
    with pytest.raises(HTTPException) as exc:
        gw._require_compliance_read_access(x_api_key=None, authorization=None)
    assert exc.value.status_code == 401
    monkeypatch.setattr(gw, "_decode_oidc_token", lambda _t: {"roles": ["read"]})
    with pytest.raises(HTTPException) as exc:
        gw._require_compliance_read_access(x_api_key=None, authorization="Bearer ro-tok")
    assert exc.value.status_code == 403

    # OIDC mode requires bearer carrying admin or compliance_auditor.
    monkeypatch.setattr(gw, "AUTH_MODE", "oidc")
    with pytest.raises(HTTPException) as exc:
        gw._require_compliance_read_access(x_api_key="adm-key", authorization=None)
    assert exc.value.status_code == 401
    monkeypatch.setattr(gw, "_decode_oidc_token", lambda _t: {"roles": ["admin"]})
    gw._require_compliance_read_access(x_api_key=None, authorization="Bearer adm-tok")

    # Invalid mode fails closed with 500; bypass skips checks.
    monkeypatch.setattr(gw, "AUTH_MODE", "invalid")
    with pytest.raises(HTTPException) as exc:
        gw._require_compliance_read_access(x_api_key=None, authorization=None)
    assert exc.value.status_code == 500
    monkeypatch.setattr(gw, "GATEWAY_ADMIN_BYPASS", True)
    gw._require_compliance_read_access(x_api_key=None, authorization=None)


def test_caller_identity_headers_sanitizes_and_never_forwards_secrets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        gw,
        "_gateway_api_key_roles",
        lambda: {"secret-aud-key": {"compliance_auditor", "read"}},
    )
    api_headers = gw._caller_identity_headers(
        x_api_key="secret-aud-key",
        authorization=None,
        role="compliance_auditor",
    )
    assert api_headers == {
        "x-operator-id": "gateway-compliance_auditor",
        "x-caller-roles": "compliance_auditor,read",
    }
    assert "secret-aud-key" not in str(api_headers)

    monkeypatch.setattr(
        gw,
        "_decode_oidc_token",
        lambda _t: {
            "email": "auditor@corp.example\r\nInjected",
            "tid": "tenant-abc_01.prod",
            "roles": ["Compliance_Auditor", "read"],
        },
    )
    oidc_headers = gw._caller_identity_headers(
        x_api_key=None,
        authorization="Bearer super-secret-jwt",
        role="compliance_auditor",
    )
    assert oidc_headers == {
        "x-operator-id": "auditor@corp.exampleInjected",
        "x-tenant-id": "tenant-abc_01.prod",
        "x-caller-roles": "compliance_auditor,read",
    }
    assert "super-secret-jwt" not in str(oidc_headers)

    # Falls back across tenant claim keys and drops unsafe/oversized values.
    monkeypatch.setattr(
        gw,
        "_decode_oidc_token",
        lambda _t: {"sub": "svc-1", "tid": "bad tenant!", "org_id": "org-42"},
    )
    assert gw._caller_identity_headers(x_api_key=None, authorization="Bearer t", role="admin")[
        "x-tenant-id"
    ] == "org-42"

    monkeypatch.setattr(
        gw,
        "_decode_oidc_token",
        lambda _t: {"sub": "svc-1", "tenant_id": "a" * 65},
    )
    assert "x-tenant-id" not in gw._caller_identity_headers(
        x_api_key=None, authorization="Bearer t", role="admin"
    )

    # Failed bearer decode falls back cleanly.
    def _reject(_t: str) -> dict[str, Any]:
        raise HTTPException(status_code=401, detail="invalid bearer token")

    monkeypatch.setattr(gw, "_decode_oidc_token", _reject)
    assert gw._operator_header_from_auth(x_api_key=None, authorization="Bearer bad", role="admin") == {
        "x-operator-id": "gateway-admin"
    }
    assert gw._caller_identity_headers(x_api_key=None, authorization="Bearer bad", role="reader") == {
        "x-operator-id": "gateway-reader",
        "x-caller-roles": "reader",
    }


# ---------------------------------------------------------------------------
# Routes, wire header forwarding, and OpenAPI tagging
# ---------------------------------------------------------------------------


def test_admin_compliance_routes_revoke_endpoint_and_header_forwarding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_requests: list[httpx.Request] = []

    class _CaptureTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            captured_requests.append(request)
            return httpx.Response(200, json={"ok": True, "path": request.url.path})

    redis_ok = _FakeRedis()
    monkeypatch.setattr(gw.app.state, "redis", redis_ok, raising=False)
    monkeypatch.setattr(gw.app.state, "redis_ready", False, raising=False)
    monkeypatch.setattr(gw, "AUTH_MODE", "hybrid")
    monkeypatch.setattr(gw, "GATEWAY_ADMIN_BYPASS", False)
    monkeypatch.setattr(gw, "INTERNAL_SERVICE_API_KEY", "internal-svc-key")
    monkeypatch.setattr(gw, "ORCHESTRATOR_URL", "http://orchestrator:8001")
    monkeypatch.setattr(
        gw,
        "ORCHESTRATOR_API_KEYS",
        "aud-key=compliance_auditor;adm-key=admin,mutate,read;ro-key=read",
    )
    monkeypatch.setattr(gw, "ORCHESTRATOR_ADMIN_API_KEY", "")
    monkeypatch.setattr(gw, "ORCHESTRATOR_READONLY_API_KEY", "")
    monkeypatch.setattr(
        gw,
        "_decode_oidc_token",
        lambda tok: {
            "sub": "alice",
            "email": "alice@corp.example",
            "tenant_id": "tenant-9",
            "roles": ["compliance_auditor"] if "aud" in tok else ["admin"],
        },
    )
    http_client = httpx.AsyncClient(transport=_CaptureTransport())
    monkeypatch.setattr(gw.app.state, "http_client", http_client, raising=False)

    try:
        client = TestClient(gw.app)

        # compliance_auditor can read audit verify and DSAR export with identity headers forwarded.
        r_verify = client.get(
            "/v1/audit/verify?project_id=proj-9",
            headers={"Authorization": "Bearer aud-jwt-secret"},
        )
        assert r_verify.status_code == 200
        req_verify = captured_requests[-1]
        assert req_verify.headers["x-api-key"] == "internal-svc-key"
        assert req_verify.headers["x-operator-id"] == "alice@corp.example"
        assert req_verify.headers["x-tenant-id"] == "tenant-9"
        assert req_verify.headers["x-caller-roles"] == "compliance_auditor"
        assert "authorization" not in {k.lower() for k in req_verify.headers}

        r_dsar = client.get(
            "/v1/compliance/dsar/export?subject_id=alice&mission_id=m-1&project_id=proj-9",
            headers={"x-api-key": "aud-key"},
        )
        assert r_dsar.status_code == 200
        req_dsar = captured_requests[-1]
        assert req_dsar.headers["x-api-key"] == "internal-svc-key"
        assert req_dsar.headers["x-operator-id"] == "gateway-compliance_auditor"
        assert req_dsar.headers["x-caller-roles"] == "compliance_auditor"

        # compliance_auditor is denied destructive erase and token revoke.
        assert (
            client.delete("/v1/compliance/missions/m-1", headers={"x-api-key": "aud-key"}).status_code
            == 403
        )
        assert (
            client.post(
                "/v1/auth/tokens/revoke",
                json={"jti": "target-jti", "expires_in_seconds": 1800},
                headers={"x-api-key": "aud-key"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/v1/auth/tokens/revoke",
                json={"jti": "target-jti"},
                headers={"x-api-key": "ro-key"},
            ).status_code
            == 403
        )

        # Admin can revoke a jti and persists it locally + in Redis.
        r_revoke = client.post(
            "/v1/auth/tokens/revoke",
            json={"jti": "target-jti", "expires_in_seconds": 1800},
            headers={"x-api-key": "adm-key"},
        )
        assert r_revoke.status_code == 200
        body = r_revoke.json()
        assert body["revoked"] is True
        assert body["jti_hash"] == gw_revocation.hash_jti("target-jti")
        assert body["expires_in_seconds"] == 1800
        assert gw_revocation.is_token_revoked("target-jti") is True
        assert gw_revocation.revocation_redis_key(body["jti_hash"]) in redis_ok.data

        # Blank jti fails with 400; out-of-range TTL fails with 422.
        assert (
            client.post(
                "/v1/auth/tokens/revoke",
                json={"jti": "   "},
                headers={"x-api-key": "adm-key"},
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/v1/auth/tokens/revoke",
                json={"jti": "ok", "expires_in_seconds": 604801},
                headers={"x-api-key": "adm-key"},
            ).status_code
            == 422
        )
    finally:
        asyncio.run(http_client.aclose())

    # OpenAPI tags /v1/auth/* under "auth".
    gw.app.openapi_schema = None
    assert gw_openapi.openapi_tag_for_path("/v1/auth/tokens/revoke") == "auth"
    assert any(tag["name"] == "auth" for tag in gw_openapi.OPENAPI_TAGS)
    schema = gw.app.openapi()
    assert schema["paths"]["/v1/auth/tokens/revoke"]["post"]["tags"] == ["auth"]


def test_proxy_get_with_identity_supports_extra_headers_and_upstream_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[tuple[str, dict[str, Any] | None, dict[str, str] | None]] = []

    async def _proxy_with_headers(
        path: str,
        *,
        params: dict[str, Any] | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        seen.append((path, params, extra_headers))
        return {"ok": True}

    monkeypatch.setattr(gw, "_proxy_get_internal", _proxy_with_headers)
    res = asyncio.run(
        gw_admin._proxy_get_with_identity(
            gw,
            "/v1/audit/verify",
            params={"project_id": "p1"},
            extra_headers={"x-operator-id": "op"},
        )
    )
    assert res == {"ok": True}
    assert seen == [("/v1/audit/verify", {"project_id": "p1"}, {"x-operator-id": "op"})]

    # Real proxy path handles 204, TimeoutException (504), and RequestError (502).
    monkeypatch.setattr(gw, "_proxy_get_internal", gw_admin._REAL_PROXY_GET_INTERNAL)
    monkeypatch.setattr(gw, "_require_internal_service_api_key", lambda: "internal-key")
    monkeypatch.setattr(gw, "ORCHESTRATOR_URL", "http://orchestrator:8001")

    def _client_for(handler: Any) -> httpx.AsyncClient:
        class _T(httpx.AsyncBaseTransport):
            async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
                return handler(request)

        return httpx.AsyncClient(transport=_T())

    async def _exercise_errors() -> None:
        c204 = _client_for(lambda _r: httpx.Response(204, content=b""))
        monkeypatch.setattr(gw.app.state, "http_client", c204, raising=False)
        empty = await gw_admin._proxy_get_with_identity(
            gw, "/v1/audit/verify", params=None, extra_headers={"x-operator-id": "op"}
        )
        assert empty.status_code == 204
        await c204.aclose()

        def _timeout(_r: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timeout")

        ct = _client_for(_timeout)
        monkeypatch.setattr(gw.app.state, "http_client", ct, raising=False)
        with pytest.raises(HTTPException) as exc:
            await gw_admin._proxy_get_with_identity(
                gw, "/v1/audit/verify", params=None, extra_headers={"x-operator-id": "op"}
            )
        assert exc.value.status_code == 504
        await ct.aclose()

        def _down(_r: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("down")

        cd = _client_for(_down)
        monkeypatch.setattr(gw.app.state, "http_client", cd, raising=False)
        with pytest.raises(HTTPException) as exc:
            await gw_admin._proxy_get_with_identity(
                gw, "/v1/audit/verify", params=None, extra_headers={"x-operator-id": "op"}
            )
        assert exc.value.status_code == 502
        await cd.aclose()

    asyncio.run(_exercise_errors())


# ---------------------------------------------------------------------------
# Strict production startup auth validation
# ---------------------------------------------------------------------------


def test_validate_startup_auth_config_strict_production_checks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(gw, "ENVIRONMENT", "production")
    monkeypatch.setattr(gw, "CORS_ALLOW_ORIGINS", "https://app.example")
    monkeypatch.setattr(gw, "GATEWAY_ADMIN_BYPASS", False)
    monkeypatch.setattr(gw, "OIDC_ISSUER_URL", "https://issuer.example")
    monkeypatch.setattr(gw, "OIDC_AUDIENCE", "thefactory-api")
    monkeypatch.setattr(gw, "OIDC_ENFORCE_OPERATOR_ROUTES", True)
    monkeypatch.setattr(gw, "OIDC_ALLOWED_ALGORITHMS", ["RS256"])
    monkeypatch.setattr(gw, "INTERNAL_MTLS_ENABLED", False)
    monkeypatch.setattr(gw, "AUTH_MODE", "oidc")

    # Baseline strict production config passes.
    gw._validate_startup_auth_config()

    # HS256 rejected in both oidc and hybrid modes in production.
    for mode in ("oidc", "hybrid"):
        monkeypatch.setattr(gw, "AUTH_MODE", mode)
        monkeypatch.setattr(gw, "OIDC_ALLOWED_ALGORITHMS", ["hs256"])
        with pytest.raises(RuntimeError, match="HS256"):
            gw._validate_startup_auth_config()

    # Missing audience rejected in production when AUTH_MODE=oidc.
    monkeypatch.setattr(gw, "OIDC_ALLOWED_ALGORITHMS", ["RS256"])
    monkeypatch.setattr(gw, "AUTH_MODE", "oidc")
    monkeypatch.setattr(gw, "OIDC_AUDIENCE", "")
    with pytest.raises(RuntimeError, match="OIDC_AUDIENCE"):
        gw._validate_startup_auth_config()

    # Incomplete mTLS configuration rejected in production.
    monkeypatch.setattr(gw, "OIDC_AUDIENCE", "thefactory-api")
    monkeypatch.setattr(gw, "INTERNAL_MTLS_ENABLED", True)
    monkeypatch.setattr(gw, "INTERNAL_MTLS_CA_CERT", "/certs/ca.crt")
    monkeypatch.setattr(gw, "INTERNAL_MTLS_CLIENT_CERT", "/certs/client.crt")
    monkeypatch.setattr(gw, "INTERNAL_MTLS_CLIENT_KEY", "")
    with pytest.raises(RuntimeError, match="INTERNAL_MTLS"):
        gw._validate_startup_auth_config()

    # Complete mTLS config passes.
    monkeypatch.setattr(gw, "INTERNAL_MTLS_CLIENT_KEY", "/certs/client.key")
    gw._validate_startup_auth_config()
    assert gw_auth.validate_startup_auth_config is gw._validate_startup_auth_config
