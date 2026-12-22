from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient
from pydantic import BaseModel

from shared_runtime.errors import ErrorCategory, ErrorSeverity, FactoryError
from shared_runtime.http_errors import (
    install_standard_error_handlers,
    redact_error_value,
    sanitize_validation_errors,
)


class _SampleBody(BaseModel):
    token: str
    count: int


def _build_test_app() -> FastAPI:
    app = FastAPI()
    install_standard_error_handlers(app, component="test-service", logger=logging.getLogger("test-service"))

    @app.get("/factory-error")
    def raise_factory_error() -> None:
        raise FactoryError(
            category=ErrorCategory.STORAGE,
            component="test-service",
            operation="read",
            user_message="Could not load workspace.",
            developer_message="failed with key sk-ant-api03-1234567890abcdef1234567890",
            recovery_action="Retry after checking storage.",
            severity=ErrorSeverity.RECOVERABLE,
            code_number=7,
        )

    @app.get("/boom")
    def raise_unexpected() -> None:
        raise RuntimeError("db leak sk-ant-api03-1234567890abcdef1234567890")

    @app.post("/validate")
    def validate_body(body: _SampleBody) -> dict[str, object]:
        return {"ok": True, "count": body.count}

    return app


def test_factory_error_handler_returns_user_payload_and_correlation_id():
    client = TestClient(_build_test_app(), raise_server_exceptions=False)
    resp = client.get("/factory-error", headers={"X-Request-Id": "req-abc-123"})

    assert resp.status_code == 400
    assert resp.headers["X-Correlation-Id"] == "req-abc-123"
    body = resp.json()
    assert body == {
        "detail": {
            "user_message": "Could not load workspace.",
            "recovery_action": "Retry after checking storage.",
            "error_code": "FACTORY-STORAGE-007",
        }
    }
    assert "sk-ant-api03" not in resp.text


def test_unexpected_exception_handler_redacts_secrets_and_hides_traceback():
    client = TestClient(_build_test_app(), raise_server_exceptions=False)
    resp = client.get("/boom")

    assert resp.status_code == 500
    assert resp.headers.get("X-Correlation-Id")
    body = resp.json()
    assert body["detail"]["error_code"] == "FACTORY-UNEXPECTED-001"
    assert body["detail"]["user_message"] == "An unexpected error occurred."
    assert "sk-ant-api03" not in resp.text
    assert "RuntimeError" not in resp.text
    assert "Traceback" not in resp.text


def test_validation_error_handler_redacts_secret_inputs_and_sets_correlation_id():
    client = TestClient(_build_test_app(), raise_server_exceptions=False)
    resp = client.post(
        "/validate",
        json={"token": "sk-ant-api03-1234567890abcdef1234567890", "count": "not-an-int"},
        headers={"X-Correlation-Id": "corr-422"},
    )

    assert resp.status_code == 422
    assert resp.headers["X-Correlation-Id"] == "corr-422"
    detail = resp.json()["detail"]
    assert isinstance(detail, list)
    assert "sk-ant-api03-1234567890abcdef1234567890" not in resp.text


def test_redact_and_sanitize_helpers_cover_nested_and_long_values():
    raw = {
        "nested": ("ok", "AIzaSyA123456789012345678901234567890123"),
        "count": 3,
    }
    cleaned = redact_error_value(raw)
    assert "AIzaSyA123456789012345678901234567890123" not in str(cleaned)
    assert cleaned["count"] == 3

    sanitized = sanitize_validation_errors(
        [
            "plain-string",
            {
                "loc": ["body", "x"],
                "msg": "invalid",
                "type": "value_error",
                "input": "hello world " * 25,
                "ctx": {"reason": "bad AIzaSyA123456789012345678901234567890123"},
            },
        ]
    )
    assert sanitized[0] == "plain-string"
    assert sanitized[1]["input"].endswith("...")
    assert len(sanitized[1]["input"]) == 203
    assert "AIzaSyA123456789012345678901234567890123" not in str(sanitized[1]["ctx"])


def test_generated_correlation_id_is_not_redacted_as_hex_api_key():
    from starlette.requests import Request

    from shared_runtime.http_errors import extract_correlation_id
    from shared_runtime.pii_guard import redact_pii

    req = Request({"type": "http", "headers": []})
    corr_id = extract_correlation_id(req)
    assert "-" in corr_id
    cleaned, matches = redact_pii(f"correlation_id={corr_id}")
    assert corr_id in cleaned
    assert matches == []


def test_all_fastapi_services_install_standard_error_handlers(monkeypatch):
    monkeypatch.setenv("SERVICE_API_KEY", "test-service-key-not-real")
    from agent_runtime.main import app as agent_runtime_app
    from api_gateway.main import app as gateway_app
    from audit_worker.main import app as audit_worker_app
    from dashboard.main import app as dashboard_app
    from orchestrator.dependency_provisioner import app as dep_prov_app
    from orchestrator.main import app as orchestrator_app
    from orchestrator.sandbox_runner import app as sandbox_runner_app
    from pod_worker.main import app as pod_worker_app
    from protocol_bus.mcp_server import app as mcp_app

    for svc_app in (
        gateway_app,
        orchestrator_app,
        mcp_app,
        pod_worker_app,
        audit_worker_app,
        dashboard_app,
        agent_runtime_app,
        sandbox_runner_app,
        dep_prov_app,
    ):
        assert FactoryError in svc_app.exception_handlers
        assert RequestValidationError in svc_app.exception_handlers
        assert Exception in svc_app.exception_handlers
