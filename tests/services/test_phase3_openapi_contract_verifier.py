"""Unit tests for scripts/verify_openapi_contract.py and docs/API_VERSIONING.md."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from scripts import verify_openapi_contract as verifier

ROOT = Path(__file__).resolve().parents[2]


def _valid_gateway_spec() -> dict[str, Any]:
    return {
        "openapi": "3.1.0",
        "info": {"title": "api-gateway", "version": "2.8.0"},
        "components": {
            "securitySchemes": {
                "api_key": {"type": "apiKey", "in": "header", "name": "X-API-Key"},
                "bearerAuth": {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"},
            },
            "schemas": {
                "ProblemDetails": {
                    "type": "object",
                    "properties": {
                        "type": {"type": "string"},
                        "title": {"type": "string"},
                        "status": {"type": "integer"},
                        "detail": {"type": "string"},
                        "instance": {"type": "string"},
                        "error_code": {"type": "string"},
                        "correlation_id": {"type": "string"},
                    },
                },
                "MissionList": {
                    "type": "array",
                    "items": {"type": "object"},
                },
            },
        },
        "paths": {
            "/health": {
                "get": {
                    "operationId": "health_get",
                    "tags": ["system"],
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/v1/missions": {
                "get": {
                    "operationId": "list_missions",
                    "tags": ["missions"],
                    "security": [{"api_key": []}, {"bearerAuth": []}],
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/MissionList"}
                                }
                            },
                        },
                        "401": {"description": "Unauthorized"},
                        "403": {"description": "Forbidden"},
                    },
                }
            },
        },
    }


def _make_conforming_app() -> FastAPI:
    app = FastAPI()

    @app.middleware("http")
    async def headers_mw(request: Request, call_next: Any) -> Any:
        response = await call_next(request)
        response.headers.setdefault("X-Correlation-Id", "corr-test-1")
        if request.url.path.startswith("/v1/"):
            response.headers.setdefault("API-Version", "2.8.0")
        return response

    @app.exception_handler(HTTPException)
    async def http_exc_handler(request: Request, exc: HTTPException) -> JSONResponse:
        if "application/problem+json" in request.headers.get("accept", "").lower():
            return JSONResponse(
                status_code=exc.status_code,
                media_type="application/problem+json",
                content={
                    "type": "https://thefactory.local/problems/http",
                    "title": "HTTP Error",
                    "status": exc.status_code,
                    "detail": str(exc.detail),
                    "instance": request.url.path,
                    "error_code": "HTTP_ERROR",
                    "correlation_id": "corr-test-1",
                },
                headers={"X-Correlation-Id": "corr-test-1"},
            )
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    @app.exception_handler(RequestValidationError)
    async def validation_exc_handler(_request: Request, _exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": "validation error"})

    @app.get("/")
    async def root() -> dict[str, str]:
        return {"service": "test"}

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/v1/missions")
    async def list_missions() -> list[dict[str, str]]:
        raise HTTPException(status_code=401, detail="unauthorized")

    @app.get("/v1/missions/{mission_id:path}")
    async def get_mission(mission_id: str) -> dict[str, str]:
        if ".." in mission_id or "'" in mission_id:
            raise HTTPException(status_code=400, detail="invalid mission id")
        raise HTTPException(status_code=401, detail="unauthorized")

    @app.post("/v1/missions")
    async def create_mission(request: Request) -> dict[str, str]:
        try:
            await request.json()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="invalid json") from exc
        raise HTTPException(status_code=401, detail="unauthorized")

    return app


def _make_broken_app() -> FastAPI:
    app = FastAPI()

    @app.get("/")
    async def root() -> dict[str, str]:
        return {"ok": "true"}

    @app.get("/health")
    async def health() -> JSONResponse:
        return JSONResponse(status_code=500, content={"error": 'Traceback (most recent call last)\nFile "/app/main.py"'})

    @app.get("/v1/missions")
    async def list_missions() -> JSONResponse:
        return JSONResponse(status_code=200, content=[])

    @app.get("/v1/missions/{mission_id:path}")
    async def get_mission(mission_id: str) -> JSONResponse:
        _ = mission_id
        return JSONResponse(status_code=500, content={"error": "boom"})

    @app.post("/v1/missions")
    async def create_mission() -> JSONResponse:
        return JSONResponse(status_code=500, content={"error": "boom"})

    return app


def test_validate_openapi_spec_passes_valid_gateway() -> None:
    spec = _valid_gateway_spec()
    findings = verifier.validate_openapi_spec(spec, name="api-gateway", is_gateway=True)
    assert findings == []


def test_validate_openapi_spec_catches_metadata_and_ref_errors() -> None:
    spec = _valid_gateway_spec()
    spec["openapi"] = "2.0"
    spec["info"]["version"] = ""
    spec["paths"]["/v1/missions"]["get"]["responses"]["200"]["content"]["application/json"]["schema"][
        "$ref"
    ] = "#/components/schemas/DoesNotExist"
    spec["paths"]["/v1/missions"]["get"]["responses"]["400"] = {
        "description": "bad",
        "content": {"application/json": {"schema": {"$ref": "#not-a-pointer"}}},
    }
    findings = verifier.validate_openapi_spec(spec, name="api-gateway", is_gateway=True)
    assert any("openapi" in f for f in findings)
    assert any("info.version" in f for f in findings)
    assert any("DoesNotExist" in f for f in findings)
    assert any("#not-a-pointer" in f for f in findings)


def test_validate_openapi_spec_catches_duplicate_op_id_and_gateway_rules() -> None:
    spec = _valid_gateway_spec()
    del spec["components"]["schemas"]["ProblemDetails"]
    op = spec["paths"]["/v1/missions"]["get"]
    op["operationId"] = "health_get"
    op["tags"] = ["nonexistent-tag"]
    op["security"] = []
    del op["responses"]["401"]
    del op["responses"]["403"]

    findings = verifier.validate_openapi_spec(
        spec,
        name="api-gateway",
        is_gateway=True,
        allowed_tags={"system", "missions"},
    )
    assert any("ProblemDetails" in f for f in findings)
    assert any("duplicate operationId" in f for f in findings)
    assert any("nonexistent-tag" in f for f in findings)
    assert any("missing security requirement" in f for f in findings)
    assert any("missing '401' response" in f for f in findings)
    assert any("missing '403' response" in f for f in findings)


def test_validate_openapi_spec_orchestrator_mode_and_invalid_paths() -> None:
    spec = copy.deepcopy(_valid_gateway_spec())
    spec["paths"] = "invalid"
    findings = verifier.validate_openapi_spec(spec, name="orchestrator", is_gateway=False)
    assert findings == ["orchestrator: 'paths' must be an object"]


def test_resolve_json_pointer_handles_escaping_and_list_index() -> None:
    doc = {"a/b": {"~c": [{"ok": True}]}}
    assert verifier._resolve_json_pointer(doc, "#") is True
    assert verifier._resolve_json_pointer(doc, "#/a~1b/~0c/0/ok") is True
    assert verifier._resolve_json_pointer(doc, "#/a~1b/~0c/99") is False


def test_run_live_contract_fuzz_passes_conforming_app() -> None:
    app = _make_conforming_app()
    findings = verifier.run_live_contract_fuzz(app)
    assert findings == []
    assert not hasattr(app.state, "redis")
    assert not hasattr(app.state, "redis_ready")


def test_run_live_contract_fuzz_restores_existing_redis_state() -> None:
    app = _make_conforming_app()
    sentinel = object()
    app.state.redis = sentinel
    app.state.redis_ready = False
    assert verifier.run_live_contract_fuzz(app) == []
    assert app.state.redis is sentinel
    assert app.state.redis_ready is False


def test_run_live_contract_fuzz_catches_broken_app_findings() -> None:
    app = _make_broken_app()
    findings = verifier.run_live_contract_fuzz(app)
    assert any("leaked internal marker 'Traceback (most recent call last)'" in f for f in findings)
    assert any("returned 500" in f for f in findings)
    assert any("expected 401, got 200" in f for f in findings)
    assert any("missing required header X-Correlation-Id" in f for f in findings)
    assert any("missing required header API-Version" in f for f in findings)
    assert any("expected application/problem+json Content-Type" in f for f in findings)


def test_run_live_contract_fuzz_catches_missing_problem_json_keys() -> None:
    app = _make_conforming_app()

    @app.exception_handler(HTTPException)
    async def bad_problem(_request: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            media_type="application/problem+json",
            content={"title": "incomplete"},
        )

    findings = verifier.run_live_contract_fuzz(app)
    assert any("missing RFC 9457 keys" in f for f in findings)


def test_api_versioning_doc_has_required_metadata_and_sections() -> None:
    doc = (ROOT / "docs" / "API_VERSIONING.md").read_text(encoding="utf-8")
    for expected in (
        "Document version: 2026.12.25",
        "Last updated: 2026-12-25",
        "Status: Active",
        "Audience: Operators, integrators, and contributors",
        "API-Version",
        "X-API-Major-Version",
        "Deprecation",
        "Sunset",
        'rel="successor-version"',
        "90 days",
        "X-Has-More",
        "X-Next-Cursor",
        "Idempotency-Key",
        "X-Idempotency-Replayed: true",
        "application/problem+json",
        "API_PROBLEM_JSON_DEFAULT",
        "X-Correlation-Id",
    ):
        assert expected in doc, f"Missing {expected!r} in docs/API_VERSIONING.md"


def test_cli_skip_live_fuzz_json_exit_codes(tmp_path: Path, capsys: Any) -> None:
    valid_path = tmp_path / "gw.json"
    orch_path = tmp_path / "orch.json"
    invalid_path = tmp_path / "bad.json"

    valid_path.write_text(json.dumps(_valid_gateway_spec()), encoding="utf-8")
    orch_spec = _valid_gateway_spec()
    orch_path.write_text(json.dumps(orch_spec), encoding="utf-8")

    code_ok = verifier.main(
        [
            "--gateway-spec",
            str(valid_path),
            "--orchestrator-spec",
            str(orch_path),
            "--skip-live-fuzz",
            "--json",
        ]
    )
    assert code_ok == 0
    payload_ok = json.loads(capsys.readouterr().out)
    assert payload_ok == {"ok": True, "findings": []}

    bad_spec = _valid_gateway_spec()
    del bad_spec["components"]["schemas"]["ProblemDetails"]
    invalid_path.write_text(json.dumps(bad_spec), encoding="utf-8")

    code_fail = verifier.main(
        [
            "--gateway-spec",
            str(invalid_path),
            "--orchestrator-spec",
            str(orch_path),
            "--skip-live-fuzz",
            "--json",
        ]
    )
    assert code_fail == 1
    payload_fail = json.loads(capsys.readouterr().out)
    assert payload_fail["ok"] is False
    assert any("ProblemDetails" in f for f in payload_fail["findings"])
