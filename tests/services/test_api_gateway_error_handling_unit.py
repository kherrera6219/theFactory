from __future__ import annotations

import asyncio
from typing import Any

import pytest
from api_gateway import main as gateway_main
from fastapi import HTTPException
from fastapi.testclient import TestClient


class _FakeResponse:
    def __init__(self, status_code: int, payload: Any) -> None:
        self.status_code = status_code
        self._payload = payload
        self.headers: dict[str, str] = {"content-type": "application/json"}
        self.content = b"{}"

    def json(self) -> Any:
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class _FakeAsyncClient:
    def __init__(self, response: _FakeResponse) -> None:
        self._response = response

    async def __aenter__(self) -> _FakeAsyncClient:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def get(self, *args: object, **kwargs: object) -> _FakeResponse:
        return self._response

    async def post(self, *args: object, **kwargs: object) -> _FakeResponse:
        return self._response

    async def patch(self, *args: object, **kwargs: object) -> _FakeResponse:
        return self._response


def test_extract_upstream_detail_preserves_structured_dict_and_list_with_redaction():
    secret = "sk-ant-api03-1234567890abcdef1234567890"
    resp = _FakeResponse(
        400,
        {
            "detail": {
                "user_message": f"Failed with {secret}",
                "recovery_action": "Check your key.",
                "error_code": "FACTORY-CONFIGURATION-001",
            }
        },
    )
    detail = gateway_main._extract_upstream_detail(resp, "fallback")
    assert isinstance(detail, dict)
    assert detail["error_code"] == "FACTORY-CONFIGURATION-001"
    assert secret not in detail["user_message"]

    list_resp = _FakeResponse(
        422,
        {"detail": [{"loc": ["body", "x"], "msg": f"bad {secret}"}]},
    )
    list_detail = gateway_main._extract_upstream_detail(list_resp, "fallback")
    assert isinstance(list_detail, list)
    assert secret not in str(list_detail)

    bad_json_resp = _FakeResponse(500, ValueError("not json"))
    assert gateway_main._extract_upstream_detail(bad_json_resp, "fallback") == "fallback"


def test_proxy_helpers_preserve_structured_factory_errors(monkeypatch):
    structured = {
        "user_message": "Pack digest mismatch.",
        "recovery_action": "Re-stage the pack and retry.",
        "error_code": "FACTORY-INTEGRITY-002",
    }
    monkeypatch.setattr(gateway_main, "_require_internal_service_api_key", lambda: "internal-test")

    for method in (
        lambda: gateway_main._proxy_get_internal("/internal/test"),
        lambda: gateway_main._proxy_post_internal("/internal/test", json_body={}),
        lambda: gateway_main._proxy_patch_internal("/internal/test", json_body={}),
    ):
        monkeypatch.setattr(
            gateway_main,
            "_create_internal_client",
            lambda **kwargs: _FakeAsyncClient(_FakeResponse(409, {"detail": structured})),
        )
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(method())
        assert exc_info.value.status_code == 409
        assert exc_info.value.detail == structured


def test_proxy_get_internal_preserves_plain_404_and_structured_404(monkeypatch):
    monkeypatch.setattr(gateway_main, "_require_internal_service_api_key", lambda: "internal-test")
    monkeypatch.setattr(
        gateway_main,
        "_create_internal_client",
        lambda **kwargs: _FakeAsyncClient(_FakeResponse(404, {"detail": "missing"})),
    )
    with pytest.raises(HTTPException) as plain_exc:
        asyncio.run(gateway_main._proxy_get_internal("/internal/missing"))
    assert plain_exc.value.status_code == 404
    assert plain_exc.value.detail == "resource not found"

    structured = {
        "user_message": "Mission not found.",
        "recovery_action": "Refresh the mission list.",
        "error_code": "FACTORY-STORAGE-004",
    }
    monkeypatch.setattr(
        gateway_main,
        "_create_internal_client",
        lambda **kwargs: _FakeAsyncClient(_FakeResponse(404, {"detail": structured})),
    )
    with pytest.raises(HTTPException) as struct_exc:
        asyncio.run(gateway_main._proxy_get_internal("/internal/missing"))
    assert struct_exc.value.status_code == 404
    assert struct_exc.value.detail == structured


def test_gateway_http_exception_includes_correlation_id_header():
    client = TestClient(gateway_main.app, raise_server_exceptions=False)
    resp = client.get("/v1/does-not-exist-route", headers={"X-Request-Id": "gw-corr-999"})
    assert resp.status_code == 404
    assert resp.headers.get("X-Correlation-Id") == "gw-corr-999"
