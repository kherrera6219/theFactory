"""Behavioral unit tests for api-gateway, dashboard, pod-worker, and shared logging modules."""

from __future__ import annotations

import asyncio
import importlib
import json
import logging
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from prometheus_client import CollectorRegistry, Counter, Histogram
from starlette.requests import Request

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("services/api-gateway", "services/dashboard", "services/pod-worker", "services/orchestrator"):
    _path_str = str(ROOT / _rel)
    if _path_str not in sys.path:
        sys.path.insert(0, _path_str)

api_gateway_main = importlib.import_module("api_gateway.main")
gw_openapi = importlib.import_module("api_gateway.openapi")
gw_metrics = importlib.import_module("api_gateway.metrics")
gw_ops = importlib.import_module("api_gateway.routers.operations")
gw_missions = importlib.import_module("api_gateway.routers.missions")
gw_preview = importlib.import_module("api_gateway.llm_preview_helpers")
gw_proxy = importlib.import_module("api_gateway.proxy_helpers")
gw_schemas = importlib.import_module("api_gateway.schemas")

dashboard_main = importlib.import_module("dashboard.main")

pod_worker_main = importlib.import_module("pod_worker.main")
pw_ts = importlib.import_module("pod_worker.treesitter_extractor")
pw_id = importlib.import_module("pod_worker.worker_identity")
pw_consumer = importlib.import_module("pod_worker.consumer")
pw_java = importlib.import_module("pod_worker.java_ast_extractor")
pw_part = importlib.import_module("pod_worker.partition_handlers")

logging_config = importlib.import_module("shared_runtime.logging_config")


def _make_request(
    headers: dict[str, str] | None = None,
    client_host: str | None = "127.0.0.1",
) -> Request:
    raw_headers = [
        (key.lower().encode("latin-1"), value.encode("latin-1"))
        for key, value in (headers or {}).items()
    ]
    scope: dict[str, Any] = {
        "type": "http",
        "method": "GET",
        "path": "/v1/test",
        "headers": raw_headers,
        "client": (client_host, 12345) if client_host is not None else None,
    }
    return Request(scope)


class _FakeHttpResponse:
    def __init__(
        self,
        status_code: int = 200,
        payload: Any = None,
        *,
        headers: dict[str, str] | None = None,
        content: bytes | None = None,
        json_error: bool = False,
    ) -> None:
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}
        self._json_error = json_error
        if content is not None:
            self.content = content
        elif payload is None:
            self.content = b""
        else:
            self.content = json.dumps(payload).encode("utf-8")

    def json(self) -> Any:
        if self._json_error:
            raise ValueError("invalid json")
        return self._payload


class _FakeAsyncClient:
    def __init__(
        self,
        response: Any = None,
        *,
        error: Exception | None = None,
        responses: list[Any] | None = None,
    ) -> None:
        self._response = response
        self._error = error
        self._responses = list(responses) if responses is not None else None
        self.calls: list[tuple[str, str, dict[str, Any]]] = []

    async def __aenter__(self) -> _FakeAsyncClient:
        return self

    async def __aexit__(self, *args: Any) -> None:
        return None

    async def _dispatch(self, method: str, url: str, kwargs: dict[str, Any]) -> Any:
        self.calls.append((method, url, kwargs))
        if self._error is not None:
            raise self._error
        if self._responses is not None:
            nxt = self._responses.pop(0)
            if isinstance(nxt, Exception):
                raise nxt
            return nxt
        return self._response

    async def get(self, url: str, **kwargs: Any) -> Any:
        return await self._dispatch("GET", url, kwargs)

    async def post(self, url: str, **kwargs: Any) -> Any:
        return await self._dispatch("POST", url, kwargs)

    async def patch(self, url: str, **kwargs: Any) -> Any:
        return await self._dispatch("PATCH", url, kwargs)


class _StubGateway:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    def _require_operator_access(self, **kwargs: Any) -> None:
        self.calls.append(("operator", (), kwargs))

    def _require_reader_access(self, **kwargs: Any) -> None:
        self.calls.append(("reader", (), kwargs))

    def _require_mutation_access(self, **kwargs: Any) -> None:
        self.calls.append(("mutation", (), kwargs))

    def _validate_path_identifier(self, value: str, name: str) -> str:
        if "/" in value or ".." in value:
            raise HTTPException(status_code=400, detail=f"invalid {name}")
        return value

    def _build_prompt_input_scan(self, payload: Any) -> dict[str, Any]:
        self.calls.append(("scan", (payload.prompt,), {}))
        return {"max_risk_level": "HIGH" if "INJECT" in payload.prompt else "LOW"}

    def _should_block_prompt_input_scan(self, scan: dict[str, Any]) -> bool:
        return scan.get("max_risk_level") == "HIGH"

    async def _proxy_get_internal(self, path: str, *, params: dict[str, Any] | None = None) -> Any:
        self.calls.append(("GET", (path,), {"params": params}))
        return {"ok": True, "path": path, "params": params}

    async def _proxy_post_internal(
        self,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        timeout: float = 4.0,
    ) -> Any:
        self.calls.append(("POST", (path,), {"json": json_body, "params": params, "timeout": timeout}))
        return {"ok": True, "path": path, "json": json_body}

    async def _proxy_patch_internal(
        self,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> Any:
        self.calls.append(("PATCH", (path,), {"json": json_body, "params": params}))
        return {"ok": True, "path": path, "json": json_body}


# ---------------------------------------------------------------------------
# api_gateway.openapi
# ---------------------------------------------------------------------------


def test_openapi_tag_for_path_classification() -> None:
    assert gw_openapi.openapi_tag_for_path("/health") == "system"
    assert gw_openapi.openapi_tag_for_path("/readyz") == "system"
    assert gw_openapi.openapi_tag_for_path("/metrics") == "system"
    assert gw_openapi.openapi_tag_for_path("/v1/operations/summary") == "operations"
    assert gw_openapi.openapi_tag_for_path("/v1/maintenance/backup") == "maintenance"
    assert gw_openapi.openapi_tag_for_path("/v1/builder/preview") == "builder"
    assert gw_openapi.openapi_tag_for_path("/v1/pm/feature-contract") == "builder"
    assert gw_openapi.openapi_tag_for_path("/v1/missions/m1/audit-reports") == "mission-evidence"
    assert gw_openapi.openapi_tag_for_path("/v1/missions/m1/token-usage") == "mission-evidence"
    assert gw_openapi.openapi_tag_for_path("/v1/missions/m1/pod-assignment") == "mission-evidence"
    assert gw_openapi.openapi_tag_for_path("/v1/missions/m1") == "missions"


def test_build_custom_openapi_enriches_and_caches_schema() -> None:
    app = FastAPI(title="TestGW", version="1.0.0")

    @app.get("/health")
    def _health() -> dict[str, bool]:
        return {"ok": True}

    @app.post("/v1/missions")
    def _create() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/v1/operations/summary")
    def _ops() -> dict[str, bool]:
        return {"ok": True}

    @app.options("/v1/missions")
    def _opts() -> dict[str, bool]:
        return {"ok": True}

    schema = gw_openapi.build_custom_openapi(app)
    assert schema["components"]["securitySchemes"]["api_key"]["name"] == "X-API-Key"
    health_get = schema["paths"]["/health"]["get"]
    assert health_get["tags"] == ["system"]
    assert "security" not in health_get

    create_post = schema["paths"]["/v1/missions"]["post"]
    assert create_post["tags"] == ["missions"]
    assert create_post["security"] == [{"api_key": []}, {"bearerAuth": []}]
    assert "401" in create_post["responses"]
    assert "403" in create_post["responses"]
    assert schema["paths"]["/v1/operations/summary"]["get"]["tags"] == ["operations"]

    # Cached return path
    assert gw_openapi.build_custom_openapi(app) is schema


# ---------------------------------------------------------------------------
# api_gateway.metrics
# ---------------------------------------------------------------------------


def test_metrics_collector_lookup_and_creation(monkeypatch: pytest.MonkeyPatch) -> None:
    reg = CollectorRegistry()
    existing = Counter("demo_existing_total", "demo", registry=reg)
    monkeypatch.setattr(gw_metrics, "REGISTRY", reg)

    assert gw_metrics.registered_prometheus_collector("demo_existing") is existing
    assert gw_metrics.registered_prometheus_collector("demo_existing_total") is existing
    assert gw_metrics.registered_prometheus_collector("demo_missing") is None
    assert gw_metrics.get_or_create_counter("demo_existing_total", "demo") is existing

    hist = Histogram("demo_hist_seconds", "demo hist", registry=reg)
    assert gw_metrics.get_or_create_histogram("demo_hist_seconds", "demo hist") is hist

    created_c = gw_metrics.get_or_create_counter("brand_new_gw_c", "doc")
    assert created_c is not None
    # Register into mock registry via Counter mock for ValueError branch
    sentinel = object()
    calls = {"n": 0}

    def _fake_lookup(name: str) -> Any:
        calls["n"] += 1
        return None if calls["n"] == 1 else sentinel

    def _raise_value_error(*args: Any, **kwargs: Any) -> Any:
        raise ValueError("duplicate")

    monkeypatch.setattr(gw_metrics, "registered_prometheus_collector", _fake_lookup)
    monkeypatch.setattr(gw_metrics, "Counter", _raise_value_error)
    assert gw_metrics.get_or_create_counter("dup_counter", "doc") is sentinel

    calls["n"] = 0
    monkeypatch.setattr(gw_metrics, "Histogram", _raise_value_error)
    assert gw_metrics.get_or_create_histogram("dup_hist", "doc") is sentinel

    monkeypatch.setattr(gw_metrics, "registered_prometheus_collector", lambda _name: None)
    with pytest.raises(ValueError, match="duplicate"):
        gw_metrics.get_or_create_counter("dup_counter_fail", "doc")
    with pytest.raises(ValueError, match="duplicate"):
        gw_metrics.get_or_create_histogram("dup_hist_fail", "doc")


# ---------------------------------------------------------------------------
# api_gateway.routers.operations
# ---------------------------------------------------------------------------


def test_operations_router_handlers(monkeypatch: pytest.MonkeyPatch) -> None:
    stub = _StubGateway()
    monkeypatch.setattr(gw_ops, "_gw", lambda: stub)

    async def _run() -> None:
        await gw_ops.get_operations_summary(x_api_key="k", authorization=None)
        await gw_ops.get_operations_agents(mission_limit=100, assignment_limit=200, event_limit=50, x_api_key="k", authorization=None)
        await gw_ops.get_operations_events(limit=10, x_api_key="k", authorization=None)
        await gw_ops.get_operations_agent_events(limit=15, x_api_key="k", authorization=None)
        await gw_ops.get_operations_agent_integrations(x_api_key="k", authorization=None)
        await gw_ops.get_operations_logicnodes(limit=20, mission_id="m-1", x_api_key="k", authorization=None)
        await gw_ops.get_operations_pod_assignments(limit=25, x_api_key="k", authorization=None)
        await gw_ops.get_operations_projects(limit=30, x_api_key="k", authorization=None)
        await gw_ops.get_operations_feature_flags(x_api_key="k", authorization=None)
        await gw_ops.get_project_audit_events(
            project_id="proj-1",
            limit=40,
            mission_id="m-1",
            agent_id="AGENT-01-PM",
            tool_name="workspace.read",
            x_api_key="k",
            authorization=None,
        )
        await gw_ops.get_project_decisions(project_id="proj-1", include_suggested=True, include_superseded=False, x_api_key="k", authorization=None)
        await gw_ops.create_project_decision(
            project_id="proj-1",
            payload=gw_ops.ProjectDecisionCreateBody(decision_key="db", title="DB", value="pg"),
            x_api_key="k",
            authorization=None,
        )
        await gw_ops.patch_project_decision(
            project_id="proj-1",
            decision_id="dec-1",
            payload=gw_ops.ProjectDecisionPatchBody(status="approved", value="pg16"),
            x_api_key="k",
            authorization=None,
        )
        await gw_ops.export_project_decisions(project_id="proj-1", x_api_key="k", authorization=None)
        await gw_ops.get_project_versions(project_id="proj-1", limit=10, x_api_key="k", authorization=None)
        await gw_ops.restore_project_version(
            project_id="proj-1",
            version_id="v1",
            payload=gw_ops.ProjectVersionRestoreBody(new_workspace_id="ws-2"),
            x_api_key="k",
            authorization=None,
        )
        await gw_ops.get_operations_alerts(limit=12, x_api_key="k", authorization=None)
        await gw_ops.update_operations_alert_state(
            alert_id="a1",
            payload=gw_ops.AlertStateUpdate(state="acked"),
            x_api_key="k",
            authorization=None,
        )

    asyncio.run(_run())
    router = gw_ops.build_operations_router()
    assert len(router.routes) == 18
    get_paths = [c[1][0] for c in stub.calls if c[0] == "GET"]
    assert "/v1/operations/feature-flags" in get_paths
    assert "/internal/operations/projects/proj-1/audit-events" in get_paths
    assert "/internal/operations/projects/proj-1/decisions/export" in get_paths
    post_paths = [c[1][0] for c in stub.calls if c[0] == "POST"]
    assert "/internal/operations/projects/proj-1/versions/v1/restore" in post_paths
    assert "/internal/operations/alerts/a1/state" in post_paths
    patch_paths = [c[1][0] for c in stub.calls if c[0] == "PATCH"]
    assert "/internal/operations/projects/proj-1/decisions/dec-1" in patch_paths


# ---------------------------------------------------------------------------
# api_gateway.routers.missions
# ---------------------------------------------------------------------------


def test_validate_workspace_file_path_guards() -> None:
    assert gw_missions._validate_workspace_file_path("src/./app/main.py") == "src/app/main.py"
    for bad in ("", "/etc/passwd", "a\\b", "C:file", "a\x00b", "../secret", "./"):
        with pytest.raises(HTTPException) as exc_info:
            gw_missions._validate_workspace_file_path(bad)
        assert exc_info.value.status_code == 400


def test_missions_router_handlers(monkeypatch: pytest.MonkeyPatch) -> None:
    stub = _StubGateway()
    monkeypatch.setattr(gw_missions, "_gw", lambda: stub)

    async def _run() -> None:
        await gw_missions.get_mission("m-1", x_api_key="k", authorization=None)
        await gw_missions.patch_mission_metadata("m-1", {"metadata": {"label": "ok"}}, x_api_key="k", authorization=None)
        with pytest.raises(HTTPException) as exc_vault:
            await gw_missions.patch_mission_metadata("m-1", {"vault": {}, "metadata": {}}, x_api_key="k", authorization=None)
        assert exc_vault.value.status_code == 400
        with pytest.raises(HTTPException) as exc_meta:
            await gw_missions.patch_mission_metadata("m-1", {"metadata": "bad"}, x_api_key="k", authorization=None)
        assert exc_meta.value.status_code == 400

        await gw_missions.list_missions(limit=5, x_api_key="k", authorization=None)
        await gw_missions.continue_mission_spend("m-1", x_api_key="k", authorization=None)
        await gw_missions.resolve_mission_qc_block("m-1", {"note": "retry"}, x_api_key="k", authorization=None)
        await gw_missions.get_mission_events("m-1", limit=10, x_api_key="k", authorization=None)
        await gw_missions.get_mission_pod_assignment("m-1", x_api_key="k", authorization=None)
        await gw_missions.get_mission_chain_trace("m-1", x_api_key="k", authorization=None)
        await gw_missions.create_sow({"title": "SOW"}, x_api_key="k", authorization=None)
        await gw_missions.get_sow("sow-1", x_api_key="k", authorization=None)

        with pytest.raises(HTTPException) as exc_short:
            await gw_missions.create_pm_feature_contract({"prompt": "hi"}, x_api_key="k", authorization=None)
        assert exc_short.value.status_code == 400
        with pytest.raises(HTTPException) as exc_block:
            await gw_missions.create_pm_feature_contract({"prompt": "INJECT evil prompt"}, x_api_key="k", authorization=None)
        assert exc_block.value.status_code == 422
        await gw_missions.create_pm_feature_contract({"prompt": "build a cli calculator"}, x_api_key="k", authorization=None)

        await gw_missions.get_mission_logicnodes("m-1", limit=10, x_api_key="k", authorization=None)
        await gw_missions.get_mission_knowledge("m-1", limit=10, x_api_key="k", authorization=None)
        await gw_missions.get_mission_knowledge_graph("m-1", limit=10, x_api_key="k", authorization=None)
        await gw_missions.get_mission_audit_reports("m-1", limit=10, x_api_key="k", authorization=None)
        await gw_missions.get_mission_audit_artifacts("m-1", limit=10, x_api_key="k", authorization=None)
        await gw_missions.get_mission_audit_events("m-1", limit=10, x_api_key="k", authorization=None)
        await gw_missions.get_mission_build_artifacts("m-1", limit=10, x_api_key="k", authorization=None)
        await gw_missions.get_mission_build_artifact("m-1", "art-1", x_api_key="k", authorization=None)
        await gw_missions.download_mission_artifact("m-1", artifact_id="a1", artifact_type="code", format="zip", x_api_key="k", authorization=None)
        await gw_missions.get_mission_token_usage("m-1", x_api_key="k", authorization=None)
        await gw_missions.export_mission_patch("m-1", format="raw", x_api_key="k", authorization=None)
        await gw_missions.export_mission_sbom("m-1", x_api_key="k", authorization=None)
        await gw_missions.get_mission_workspace_tree("m-1", x_api_key="k", authorization=None)
        await gw_missions.get_mission_workspace_file("m-1", path="src/main.py", x_api_key="k", authorization=None)
        await gw_missions.get_mission_workspace_diff("m-1", x_api_key="k", authorization=None)
        await gw_missions.get_mission_activations("m-1", x_api_key="k", authorization=None)

    asyncio.run(_run())
    router = gw_missions.build_missions_router()
    assert len(router.routes) == 27


# ---------------------------------------------------------------------------
# api_gateway.llm_preview_helpers
# ---------------------------------------------------------------------------


def test_llm_preview_text_extractors_and_routing(monkeypatch: pytest.MonkeyPatch) -> None:
    assert gw_preview.collect_distinct_lines("- one\n\n* one\n- two\n- three", 2) == ["one", "two"]
    assert gw_preview.extract_openai_text({"output_text": "hello"}) == "hello"
    assert gw_preview.extract_openai_text({"output_text": ["a", " ", "b"]}) == "a\nb"
    assert gw_preview.extract_openai_text({"output": [{"content": [{"text": "t1"}, {"refusal": "no"}]}]}) == "t1\nno"
    assert gw_preview.extract_openai_text({"output": "bad", "choices": [{"message": {"content": "c1"}}]}) == "c1"
    assert gw_preview.extract_openai_text({"output": [{"content": "bad"}], "choices": []}) is None

    assert gw_preview.extract_anthropic_text({"content": "nope"}) is None
    assert gw_preview.extract_anthropic_text({"content": ["bad", {"type": "tool"}, {"type": "text", "text": "hi"}]}) == "hi"
    assert gw_preview.extract_anthropic_text({"content": [{"type": "text", "text": " "}]}) is None

    assert gw_preview.extract_gemini_text({"candidates": "bad"}) is None
    assert gw_preview.extract_gemini_text({"candidates": [{"content": {"parts": [{"text": "g1"}]}}]}) == "g1"
    assert gw_preview.extract_gemini_text({"candidates": ["bad", {"content": "bad"}, {"content": {"parts": "bad"}}]}) is None

    assert gw_preview.is_gemini_3_model("gemini-4-neon") is True
    assert gw_preview.is_gemini_3_model("gemini-2.5-pro") is False
    assert gw_preview.to_gemini_thinking_level("low") == "low"
    assert gw_preview.to_gemini_thinking_level("high") == "high"
    assert gw_preview.to_gemini_thinking_level("medium") == "medium"

    monkeypatch.setattr(api_gateway_main, "ALLOWED_LLM_MODELS", {"gpt-6-luna": "openai"})
    assert gw_preview.resolve_preview_model_route("offline", None) == ("offline", None)
    assert gw_preview.resolve_preview_model_route("offline", "gpt-6-luna") == ("openai", "gpt-6-luna")
    with pytest.raises(HTTPException):
        gw_preview.resolve_preview_model_route("openai", "unknown-model")
    with pytest.raises(HTTPException):
        gw_preview.resolve_preview_model_route("gemini", "gpt-6-luna")


def test_llm_preview_providers_and_dispatch(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = gw_schemas.BuilderPreviewRequest(
        request="Build a status endpoint",
        constraints=["Keep backward compatibility"],
        view_mode="desktop",
        reasoning_effort="high",
    )

    monkeypatch.setattr(api_gateway_main, "OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(api_gateway_main, "ANTHROPIC_API_KEY", "ak-test")
    monkeypatch.setattr(api_gateway_main, "GEMINI_API_KEY", "gk-test")

    def _client_seq(clients: list[_FakeAsyncClient]) -> Any:
        def _factory(*args: Any, **kwargs: Any) -> _FakeAsyncClient:
            return clients.pop(0)

        return _factory

    async def _run() -> None:
        openai_clients = [
            _FakeAsyncClient(_FakeHttpResponse(200, {"output_text": "L1\nL2\nL3\nL4\nL5\nL6"})),
            _FakeAsyncClient(error=httpx.ConnectError("down")),
            _FakeAsyncClient(_FakeHttpResponse(500, {})),
            _FakeAsyncClient(_FakeHttpResponse(200, json_error=True)),
            _FakeAsyncClient(_FakeHttpResponse(200, {})),
        ]
        monkeypatch.setattr(api_gateway_main.httpx, "AsyncClient", _client_seq(openai_clients))
        res_ok = await gw_preview.openai_builder_preview(payload, model="gpt-6-luna", reasoning_effort="high")
        assert res_ok is not None and res_ok["source"] == "openai" and res_ok["plan"][0]["description"] == "L1"
        assert res_ok["risk_notes"] == ["L5", "L6"]
        for _ in range(4):
            assert await gw_preview.openai_builder_preview(payload, model="gpt-6-luna", reasoning_effort=None) is None

        anth_clients = [
            _FakeAsyncClient(_FakeHttpResponse(200, {"content": [{"type": "text", "text": "A1\nA2\nA3\nA4\nA5"}]})),
            _FakeAsyncClient(error=httpx.ConnectError("down")),
            _FakeAsyncClient(_FakeHttpResponse(400, {})),
            _FakeAsyncClient(_FakeHttpResponse(200, json_error=True)),
            _FakeAsyncClient(_FakeHttpResponse(200, {"content": []})),
        ]
        monkeypatch.setattr(api_gateway_main.httpx, "AsyncClient", _client_seq(anth_clients))
        anth_ok = await gw_preview.anthropic_builder_preview(payload, model="claude-sonnet-5-5", thinking_mode="enabled", thinking_budget=2048)
        assert anth_ok is not None and anth_ok["source"] == "anthropic"
        for _ in range(4):
            assert await gw_preview.anthropic_builder_preview(payload, model="claude-sonnet-5-5", thinking_mode="adaptive", thinking_budget=0) is None

        gem_clients = [
            _FakeAsyncClient(_FakeHttpResponse(200, {"candidates": [{"content": {"parts": [{"text": "G1\nG2\nG3\nG4\nG5"}]}}]})),
            _FakeAsyncClient(error=RuntimeError("boom")),
            _FakeAsyncClient(_FakeHttpResponse(503, {})),
            _FakeAsyncClient(_FakeHttpResponse(200, json_error=True)),
            _FakeAsyncClient(_FakeHttpResponse(200, {"candidates": []})),
        ]
        monkeypatch.setattr(api_gateway_main.httpx, "AsyncClient", _client_seq(gem_clients))
        gem_ok = await gw_preview.gemini_builder_preview(payload, model="gemini-4-neon", thinking_budget=1024, thinking_level="high")
        assert gem_ok is not None and gem_ok["source"] == "gemini"
        for _ in range(4):
            assert await gw_preview.gemini_builder_preview(payload, model="gemini-2.5-pro", thinking_budget=512, thinking_level=None) is None

        # Dispatch paths
        called: list[tuple[str, str]] = []

        async def _fake_openai(_p: Any, *, model: str, reasoning_effort: Any) -> dict[str, Any]:
            called.append(("openai", model))
            return {"source": "openai"}

        async def _fake_anth(_p: Any, *, model: str, thinking_mode: str, thinking_budget: int) -> dict[str, Any]:
            called.append(("anthropic", model))
            return {"source": "anthropic"}

        async def _fake_gem(_p: Any, *, model: str, thinking_budget: int, thinking_level: Any) -> dict[str, Any]:
            called.append(("gemini", model))
            return {"source": "gemini"}

        monkeypatch.setattr(api_gateway_main, "_openai_builder_preview", _fake_openai)
        monkeypatch.setattr(api_gateway_main, "_anthropic_builder_preview", _fake_anth)
        monkeypatch.setattr(api_gateway_main, "_gemini_builder_preview", _fake_gem)

        assert (await gw_preview.dispatch_llm_preview(payload, "openai", "gpt-6-luna")) == {"source": "openai"}
        assert (await gw_preview.dispatch_llm_preview(payload, "anthropic", "claude-sonnet-5-5")) == {"source": "anthropic"}
        assert (await gw_preview.dispatch_llm_preview(payload, "gemini", "gemini-4-tiered")) == {"source": "gemini"}
        assert called[-1] == ("gemini", "gemini-4-neon")
        assert await gw_preview.dispatch_llm_preview(payload, "unknown", None) is None

        monkeypatch.setattr(api_gateway_main, "OPENAI_API_KEY", "")
        monkeypatch.setattr(api_gateway_main, "ANTHROPIC_API_KEY", "")
        monkeypatch.setattr(api_gateway_main, "GEMINI_API_KEY", "")
        assert await gw_preview.dispatch_llm_preview(payload, "openai", None) is None
        assert await gw_preview.dispatch_llm_preview(payload, "anthropic", None) is None
        assert await gw_preview.dispatch_llm_preview(payload, "gemini", None) is None

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# api_gateway.proxy_helpers
# ---------------------------------------------------------------------------


class _FakePipe:
    def __init__(self, count: int) -> None:
        self._count = count

    async def __aenter__(self) -> _FakePipe:
        return self

    async def __aexit__(self, *args: Any) -> None:
        return None

    def incr(self, _key: str) -> None:
        return None

    def expire(self, _key: str, _ttl: int, nx: bool = False) -> None:
        return None

    async def execute(self) -> list[int]:
        return [self._count, 1]


class _FakeRateRedis:
    def __init__(self, *, count: int = 1, use_pipe: bool = True, ping_error: Exception | None = None) -> None:
        self._count = count
        self._use_pipe = use_pipe
        self._ping_error = ping_error
        self.expired = False

    def pipeline(self, transaction: bool = True) -> _FakePipe:
        return _FakePipe(self._count)

    async def incr(self, _key: str) -> int:
        return self._count

    async def expire(self, _key: str, _ttl: int) -> bool:
        self.expired = True
        return True

    async def ping(self) -> bool:
        if self._ping_error is not None:
            raise self._ping_error
        return True


def test_proxy_helpers_status_rate_limit_and_urls(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OBJECT_STORAGE_ENDPOINT", "http://minio.internal:9000")
    assert gw_proxy.is_internal_object_store_url("http://minio.internal:9000/bucket/obj") is True
    assert gw_proxy.is_internal_object_store_url("http://object-store:9000/bucket/obj") is True
    assert gw_proxy.is_internal_object_store_url("https://evil.example.com/x") is False
    assert gw_proxy.is_internal_object_store_url("ftp://object-store:9000/x") is False

    monkeypatch.setattr(api_gateway_main, "GATEWAY_TRUST_PROXY_HEADERS", True)
    monkeypatch.setattr(api_gateway_main, "_match_gateway_api_key", lambda k: "admin" if k == "valid" else None)
    assert gw_proxy.client_identifier(_make_request({"x-api-key": "valid"})).startswith("api-key:")
    assert gw_proxy.client_identifier(_make_request({"x-forwarded-for": "10.0.0.1, 10.0.0.2"})) == "ip:10.0.0.1"
    assert gw_proxy.client_identifier(_make_request({}, client_host=None)) == "ip:unknown"

    monkeypatch.setattr(api_gateway_main, "INTERNAL_MTLS_ENABLED", True)
    monkeypatch.setattr(api_gateway_main, "build_mtls_ssl_context", lambda **kwargs: None)
    c1 = gw_proxy.create_internal_client(timeout=2.0)
    assert isinstance(c1, httpx.AsyncClient)

    resp_bad_json = _FakeHttpResponse(500, json_error=True)
    assert gw_proxy.extract_upstream_detail(resp_bad_json, "fb") == "fb"
    assert gw_proxy.extract_upstream_detail(_FakeHttpResponse(400, {"detail": {"message": "m"}}), "fb", structured_only=True) == "fb"
    assert gw_proxy.extract_upstream_detail(_FakeHttpResponse(400, {"detail": {"user_message": "oops"}}), "fb", structured_only=True) == {"user_message": "oops"}
    assert gw_proxy.extract_upstream_detail(_FakeHttpResponse(400, {"detail": ["err1"]}), "fb") == ["err1"]
    assert gw_proxy.extract_upstream_detail(_FakeHttpResponse(400, {"detail": "bad input"}), "fb") == "bad input"

    async def _run() -> None:
        pipe_redis = _FakeRateRedis(count=5, use_pipe=True)
        limited, _retry, rem = await gw_proxy.check_rate_limit(pipe_redis, "ip:1", limit=3, bucket="read")
        assert limited is True and rem == 0

        # Non-pipeline fallback
        class _PlainRedis:
            def __init__(self) -> None:
                self.expired = False

            async def incr(self, _k: str) -> int:
                return 1

            async def expire(self, _k: str, _t: int) -> bool:
                self.expired = True
                return True

        plain = _PlainRedis()
        limited2, _, rem2 = await gw_proxy.check_rate_limit(plain, "ip:2", limit=10)
        assert limited2 is False and rem2 == 9 and plain.expired is True

        # dependency_status failure paths
        api_gateway_main.app.state.redis = _FakeRateRedis(ping_error=RuntimeError("redis down"))
        monkeypatch.setattr(api_gateway_main.httpx, "AsyncClient", lambda *a, **k: _FakeAsyncClient(error=httpx.ConnectError("down")))
        st = await gw_proxy.dependency_status()
        assert st == {"orchestrator_healthy": False, "redis_healthy": False}

    asyncio.run(_run())


def test_proxy_http_methods_redirects_and_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api_gateway_main, "_require_internal_service_api_key", lambda: "internal-key")
    monkeypatch.setattr(api_gateway_main, "_is_internal_object_store_url", lambda url: "object-store" in url)

    def _client_factory(resp: Any = None, error: Exception | None = None) -> Any:
        return lambda timeout=4.0: _FakeAsyncClient(resp, error=error)

    async def _run() -> None:
        # Redirect to internal object store -> streamed bytes
        clients = [
            _FakeAsyncClient(_FakeHttpResponse(302, headers={"location": "http://object-store:9000/b/f"})),
            _FakeAsyncClient(_FakeHttpResponse(200, content=b"zipbytes", headers={"content-type": "application/zip", "content-disposition": "attachment; filename=a.zip"})),
        ]
        monkeypatch.setattr(api_gateway_main, "_create_internal_client", lambda timeout=4.0: clients.pop(0))
        res = await gw_proxy.proxy_get_internal("/missions/m1/artifact")
        assert isinstance(res, Response) and res.body == b"zipbytes"

        # Redirect timeout / request error / external redirect
        clients_to = [
            _FakeAsyncClient(_FakeHttpResponse(302, headers={"location": "http://object-store:9000/b/f"})),
            _FakeAsyncClient(error=httpx.TimeoutException("slow")),
        ]
        monkeypatch.setattr(api_gateway_main, "_create_internal_client", lambda timeout=4.0: clients_to.pop(0))
        with pytest.raises(HTTPException) as exc:
            await gw_proxy.proxy_get_internal("/x")
        assert exc.value.status_code == 504

        clients_err = [
            _FakeAsyncClient(_FakeHttpResponse(302, headers={"location": "http://object-store:9000/b/f"})),
            _FakeAsyncClient(error=httpx.ConnectError("down")),
        ]
        monkeypatch.setattr(api_gateway_main, "_create_internal_client", lambda timeout=4.0: clients_err.pop(0))
        with pytest.raises(HTTPException) as exc:
            await gw_proxy.proxy_get_internal("/x")
        assert exc.value.status_code == 502

        monkeypatch.setattr(api_gateway_main, "_create_internal_client", _client_factory(_FakeHttpResponse(302, headers={"location": "https://cdn.example.com/a"})))
        redir = await gw_proxy.proxy_get_internal("/x")
        assert redir.status_code == 302 and redir.headers["Location"] == "https://cdn.example.com/a"

        # Non-JSON, empty, bad JSON, 404/401/400/500
        monkeypatch.setattr(api_gateway_main, "_create_internal_client", _client_factory(_FakeHttpResponse(200, content=b"plain", headers={"content-type": "text/plain"})))
        assert (await gw_proxy.proxy_get_internal("/t")).body == b"plain"

        monkeypatch.setattr(api_gateway_main, "_create_internal_client", _client_factory(_FakeHttpResponse(204, content=b"")))
        assert (await gw_proxy.proxy_get_internal("/e")).status_code == 204

        monkeypatch.setattr(api_gateway_main, "_create_internal_client", _client_factory(_FakeHttpResponse(200, content=b"{bad", headers={"content-type": "application/json"}, json_error=True)))
        with pytest.raises(HTTPException) as exc:
            await gw_proxy.proxy_get_internal("/badjson")
        assert exc.value.status_code == 502

        monkeypatch.setattr(api_gateway_main, "_create_internal_client", _client_factory(error=httpx.TimeoutException("t")))
        with pytest.raises(HTTPException) as exc:
            await gw_proxy.proxy_get_internal("/timeout")
        assert exc.value.status_code == 504

        monkeypatch.setattr(api_gateway_main, "_create_internal_client", _client_factory(error=httpx.ConnectError("down")))
        with pytest.raises(HTTPException) as exc:
            await gw_proxy.proxy_get_internal("/down")
        assert exc.value.status_code == 502

        for code, expected in ((404, 404), (401, 502), (400, 400), (500, 502)):
            monkeypatch.setattr(api_gateway_main, "_create_internal_client", _client_factory(_FakeHttpResponse(code, {"detail": "err"})))
            with pytest.raises(HTTPException) as exc:
                await gw_proxy.proxy_get_internal("/err")
            assert exc.value.status_code == expected

        # POST extra headers + error paths
        monkeypatch.setattr(api_gateway_main, "_create_internal_client", _client_factory(_FakeHttpResponse(200, {"ok": True})))
        assert await gw_proxy.proxy_post_internal("/p", json_body={"a": 1}, extra_headers={"X-Custom": "v", "x-api-key": "ignore"}) == {"ok": True}
        monkeypatch.setattr(api_gateway_main, "_create_internal_client", _client_factory(error=httpx.TimeoutException("t")))
        with pytest.raises(HTTPException) as exc:
            await gw_proxy.proxy_post_internal("/p")
        assert exc.value.status_code == 504
        monkeypatch.setattr(api_gateway_main, "_create_internal_client", _client_factory(error=httpx.ConnectError("d")))
        with pytest.raises(HTTPException) as exc:
            await gw_proxy.proxy_post_internal("/p")
        assert exc.value.status_code == 502
        for code, expected in ((403, 502), (422, 422), (500, 502)):
            monkeypatch.setattr(api_gateway_main, "_create_internal_client", _client_factory(_FakeHttpResponse(code, {"detail": "e"})))
            with pytest.raises(HTTPException) as exc:
                await gw_proxy.proxy_post_internal("/p")
            assert exc.value.status_code == expected

        # PATCH ok + error paths
        monkeypatch.setattr(api_gateway_main, "_create_internal_client", _client_factory(_FakeHttpResponse(200, {"patched": True})))
        assert await gw_proxy.proxy_patch_internal("/p", json_body={"k": "v"}) == {"patched": True}
        monkeypatch.setattr(api_gateway_main, "_create_internal_client", _client_factory(error=httpx.TimeoutException("t")))
        with pytest.raises(HTTPException) as exc:
            await gw_proxy.proxy_patch_internal("/p")
        assert exc.value.status_code == 504
        monkeypatch.setattr(api_gateway_main, "_create_internal_client", _client_factory(error=httpx.ConnectError("d")))
        with pytest.raises(HTTPException) as exc:
            await gw_proxy.proxy_patch_internal("/p")
        assert exc.value.status_code == 502
        for code, expected in ((401, 502), (409, 409), (500, 502)):
            monkeypatch.setattr(api_gateway_main, "_create_internal_client", _client_factory(_FakeHttpResponse(code, {"detail": "e"})))
            with pytest.raises(HTTPException) as exc:
                await gw_proxy.proxy_patch_internal("/p")
            assert exc.value.status_code == expected

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# dashboard.main
# ---------------------------------------------------------------------------


def test_dashboard_endpoints(monkeypatch: pytest.MonkeyPatch) -> None:
    assert dashboard_main.health().ok is True
    assert "text/plain" in dashboard_main.metrics().media_type
    assert "HolyGrail Operations Dashboard" in dashboard_main.index()

    async def _run() -> None:
        resp_obj = Response()
        monkeypatch.setattr(dashboard_main.httpx, "AsyncClient", lambda timeout=1.5: _FakeAsyncClient(_FakeHttpResponse(200, {"status": "ok"})))
        ready = await dashboard_main.readyz(resp_obj)
        assert ready.ready is True and resp_obj.status_code == 200

        resp_503 = Response()
        monkeypatch.setattr(dashboard_main.httpx, "AsyncClient", lambda timeout=1.5: _FakeAsyncClient(_FakeHttpResponse(503, {})))
        not_ready = await dashboard_main.readyz(resp_503)
        assert not_ready.ready is False and resp_503.status_code == 503
        assert not_ready.dependencies["api_gateway"].error == "upstream status 503"

        resp_err = Response()
        monkeypatch.setattr(dashboard_main.httpx, "AsyncClient", lambda timeout=1.5: _FakeAsyncClient(error=httpx.ConnectError("down")))
        errored = await dashboard_main.readyz(resp_err)
        assert errored.ready is False and errored.dependencies["api_gateway"].error == "ConnectError"

        monkeypatch.setattr(dashboard_main.httpx, "AsyncClient", lambda timeout=1.5: _FakeAsyncClient(_FakeHttpResponse(200, {"ok": True})))
        snap_ok = await dashboard_main.snapshot()
        assert snap_ok.ok is True and snap_ok.api_gateway == {"ok": True}

        monkeypatch.setattr(dashboard_main.httpx, "AsyncClient", lambda timeout=1.5: _FakeAsyncClient(error=RuntimeError("boom")))
        snap_err = await dashboard_main.snapshot()
        assert snap_err.ok is False and "RuntimeError" in (snap_err.error or "")

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# pod_worker.treesitter_extractor
# ---------------------------------------------------------------------------


def test_treesitter_extractor_fallback_and_native_mock(monkeypatch: pytest.MonkeyPatch) -> None:
    src_py = "# def commented_out(): pass\ndef add(a, b):\n    return a + b\nclass Calc:\n    pass\n"
    cleaned = pw_ts.strip_comments_preserving_lines(src_py, "python")
    assert "commented_out" not in cleaned
    assert len(cleaned.splitlines()) == len(src_py.splitlines())

    src_rust = "/* fn fake() {} */\n// fn ghost() {}\npub fn compute(x: i32) -> i32 { x + 1 }\npub struct Engine {}\nuse std::io;\n"
    assert pw_ts.extract_treesitter_ast("", "rust").functions == []
    unsupported = pw_ts.extract_treesitter_ast("code", "cobol")
    assert unsupported.success is False and "unsupported" in (unsupported.error or "")

    res_rust = pw_ts.extract_treesitter_symbols(src_rust, "rust")
    assert res_rust["success"] is True and res_rust["backend"] == "structural_ast_fallback"
    assert any(fn["name"] == "compute" for fn in res_rust["functions"])

    # Mock native tree_sitter_languages parser
    class _FakeNode:
        def __init__(self, ntype: str, start_line: int, start_b: int, end_b: int, children: list[Any] | None = None, name_node: Any = None) -> None:
            self.type = ntype
            self.start_point = (start_line, 0)
            self.start_byte = start_b
            self.end_byte = end_b
            self.children = children or []
            self._name_node = name_node

        def child_by_field_name(self, field: str) -> Any:
            return self._name_node if field == "name" else None

    code = "use std::fmt;\nstruct Box {}\nfn run() {}\n"
    fn_name_node = _FakeNode("identifier", 2, code.index("run"), code.index("run") + 3)
    cls_name_node = _FakeNode("identifier", 1, code.index("Box"), code.index("Box") + 3)
    root = _FakeNode(
        "source_file",
        0,
        0,
        len(code),
        children=[
            _FakeNode("use_declaration", 0, 0, 13),
            _FakeNode("struct_item", 1, 14, 27, name_node=cls_name_node),
            _FakeNode("function_item", 2, 28, 39, name_node=fn_name_node),
        ],
    )
    fake_ts_mod = ModuleType("tree_sitter_languages")
    fake_ts_mod.get_parser = lambda _lang: SimpleNamespace(parse=lambda _b: SimpleNamespace(root_node=root))  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "tree_sitter_languages", fake_ts_mod)

    native_res = pw_ts.extract_treesitter_ast(code, "rust")
    assert native_res.backend == "tree_sitter"
    assert [f.name for f in native_res.functions] == ["run"]
    assert [c.name for c in native_res.classes] == ["Box"]
    assert native_res.imports == ["use std::fmt;"]

    monkeypatch.setenv("TREESITTER_AST_EXTRACTOR_ENABLED", "false")
    assert pw_ts.is_treesitter_enabled() is False
    monkeypatch.setenv("TREESITTER_AST_EXTRACTOR_ENABLED", "true")
    assert pw_ts.is_treesitter_enabled() is True


# ---------------------------------------------------------------------------
# pod_worker.worker_identity
# ---------------------------------------------------------------------------


def test_worker_identity_helpers(monkeypatch: pytest.MonkeyPatch) -> None:
    assert pw_id.parse_agent_binding("agent-01, agent-02 agent-01") == ("AGENT-01", "AGENT-02")
    assert pw_id.agent_id_from_metadata("not-dict") is None
    assert pw_id.agent_id_from_metadata({"target_agent_id": "agent-19-python"}) == "AGENT-19-PYTHON"
    assert pw_id.agent_id_from_metadata({"agent": {"id": "agent-20-go"}}) == "AGENT-20-GO"
    assert pw_id.agent_id_from_metadata({"agent": {}}) is None
    assert pw_id.agent_id_from_payload({"agent_id": "agent-19-python"}) == "AGENT-19-PYTHON"
    assert pw_id.agent_id_from_payload({"metadata": {"agent_id": "agent-20-go"}}) == "AGENT-20-GO"

    monkeypatch.setattr(pod_worker_main, "WORKER_AGENT_ID", "AGENT-ENV")
    assert pw_id.effective_worker_agent_id() == "AGENT-ENV"
    assert pw_id.effective_worker_agent_id("agent-explicit") == "AGENT-EXPLICIT"
    monkeypatch.setattr(pod_worker_main, "WORKER_AGENT_ID", "")
    monkeypatch.setattr(pod_worker_main, "AGENT_BINDINGS", ("AGENT-ONLY",))
    assert pw_id.effective_worker_agent_id() == "AGENT-ONLY"
    monkeypatch.setattr(pod_worker_main, "AGENT_BINDINGS", ())
    assert pw_id.effective_worker_agent_id() is None

    monkeypatch.setattr(pod_worker_main, "POD_NAME", "podA")
    monkeypatch.setattr(pod_worker_main, "CONDENSED_POD_AGENT_IDS", {"poda": ("AGENT-12-PODA-MGR",)})
    assert pw_id.condensed_pod_agent_ids("podA") == ["AGENT-12-PODA-MGR"]
    assert pw_id.default_agent_id_for_event("MISSION_POD_MANAGER_ASSIGNED", "python") == "AGENT-12-PODA-MGR"
    monkeypatch.setattr(pod_worker_main, "make_specialist_for_language", lambda _l: SimpleNamespace(agent_id="AGENT-19-PYTHON"))
    assert pw_id.default_agent_id_for_event("MISSION_RUNNING", "python") == "AGENT-19-PYTHON"
    monkeypatch.setattr(pod_worker_main, "make_specialist_for_language", lambda _l: None)
    assert pw_id.default_agent_id_for_event("MISSION_RUNNING", "python") == "AGENT-12-PODA-MGR"

    meta = {
        "logic_clusters": {
            "clusters": [
                "skip",
                {"assigned_pod": "podB", "domain": "other"},
                {"assigned_pod": "podA", "domain": "billing"},
                {"pod_manager_agent_id": "AGENT-12-PODA-MGR", "domain": "auth"},
                {"pod_manager_agent_id": "AGENT-18-PODB-MGR", "domain": "skip2"},
            ]
        }
    }
    assert pw_id.focus_domains_for_pod(None) == []
    assert pw_id.focus_domains_for_pod({"logic_clusters": {}}) == []
    assert pw_id.focus_domains_for_pod(meta) == ["billing", "auth"]

    monkeypatch.setattr(pod_worker_main, "SUPPORTED_LANGUAGES", frozenset({"python"}))
    assert pw_id.mission_targets_supported_language("python") is True
    assert pw_id.mission_targets_supported_language("rust") is False
    assert pw_id.mission_targets_supported_language("") is True
    monkeypatch.setattr(pod_worker_main, "POD_NAME", "podB")
    assert pw_id.mission_targets_supported_language("") is False

    assert pw_id.is_provisional_assignment(None) is False
    assert pw_id.is_provisional_assignment({"metadata": {"assigned_by": "orchestrator"}}) is True
    assert pw_id.is_provisional_assignment({"assigned_by": "pod-worker"}) is False

    assert pw_id.mission_id_for_request("/x", json_body={"mission_id": "m1"}, params=None) == "m1"
    assert pw_id.mission_id_for_request("/x", json_body=None, params={"mission_id": "m2"}) == "m2"
    assert pw_id.mission_id_for_request("/missions/m3/events", json_body=None, params=None) == "m3"
    assert pw_id.mission_id_for_request("/health", json_body=None, params=None) is None

    bundle = "## FILE a.py\nprint(1)\n\n## FILE b.py\nprint(2)\n"
    assert len(pw_id.bundle_source_segments(bundle)) == 2
    assert "a.py" in pw_id.subset_source_bundle(bundle, ["a.py"])
    assert "b.py" not in pw_id.subset_source_bundle(bundle, ["a.py"])
    assert pw_id.subset_source_bundle(bundle, ["missing.py"]) == bundle
    assert pw_id.subset_source_bundle("plain code", ["a.py"]) == "plain code"
    assert pw_id.subset_source_bundle(bundle, ["   "]) == bundle

    assert pw_id.partition_items({"partition": {"assigned_items": [" a.py ", ""]}}) == ["a.py"]
    assert pw_id.partition_items({}) == []
    assert pw_id.apply_partition_suffix([{"node_id": "n1", "node": {"payload": {}}}], "") == [{"node_id": "n1", "node": {"payload": {}}}]
    suffixed = pw_id.apply_partition_suffix(["bad", {"node_id": "n1", "node": {"payload": {"a": 1}}}, {"node": {"x": 1}}], "p1")
    assert suffixed[0]["node_id"] == "n1.p1" and suffixed[0]["node"]["payload"]["partition_id"] == "p1"
    assert suffixed[1]["node"]["payload"]["partition_id"] == "p1"

    lns, arts, rpt = pw_id.logicnode_report_payload(
        {
            "logicnodes": "bad",
            "result": SimpleNamespace(to_dict=lambda: {"artifacts": [{"id": "a1"}, "skip"]}),
            "report": SimpleNamespace(to_dict=lambda: {"ok": True}),
        }
    )
    assert lns == [] and arts == [{"id": "a1"}] and rpt == {"ok": True}
    lns2, arts2, rpt2 = pw_id.logicnode_report_payload(
        {"logicnodes": [{"node_id": "n1"}], "result": SimpleNamespace(to_dict=lambda: {"artifacts": "bad"})}
    )
    assert lns2 == [{"node_id": "n1"}] and arts2 == [] and rpt2 == {}


# ---------------------------------------------------------------------------
# pod_worker.consumer
# ---------------------------------------------------------------------------


def test_pod_worker_consumer_branches(monkeypatch: pytest.MonkeyPatch) -> None:
    app = SimpleNamespace(state=SimpleNamespace(redis=None, processed=0, errors=0))

    class _Redis:
        def __init__(self, *, xautoclaim_res: Any = None, xack_err: Exception | None = None) -> None:
            self.acked: list[str] = []
            self.xautoclaim_res = xautoclaim_res
            self.xack_err = xack_err
            self.calls = 0

        async def xack(self, _s: str, _g: str, entry_id: str) -> int:
            if self.xack_err is not None:
                raise self.xack_err
            self.acked.append(entry_id)
            return 1

        async def xautoclaim(self, **kwargs: Any) -> Any:
            if isinstance(self.xautoclaim_res, Exception):
                raise self.xautoclaim_res
            return self.xautoclaim_res

        async def xreadgroup(self, **kwargs: Any) -> Any:
            self.calls += 1
            if self.calls == 1:
                return [("s", [])]
            if self.calls == 2:
                return [("s", [("1-0", {"k": "v"})])]
            raise asyncio.CancelledError

    async def _noop(*args: Any, **kwargs: Any) -> None:
        return None

    monkeypatch.setattr(pod_worker_main, "_validate_envelope", lambda _e: None)
    monkeypatch.setattr(pod_worker_main, "_handle_pod_manager_assignment", _noop)
    monkeypatch.setattr(pod_worker_main, "_handle_running_mission", _noop)
    monkeypatch.setattr(pod_worker_main, "_handle_partition_ready", _noop)
    monkeypatch.setattr(pod_worker_main, "_write_dlq", lambda *a, **k: asyncio.sleep(0, result=True))
    monkeypatch.setattr(pod_worker_main, "_ensure_group", _noop)
    monkeypatch.setattr(pod_worker_main, "_post_agent_heartbeat", _noop)
    monkeypatch.setattr(pod_worker_main, "_effective_worker_agent_id", lambda: "AGENT-19-PYTHON")
    monkeypatch.setattr(pod_worker_main, "HEARTBEAT_INTERVAL_SECONDS", 0.0)

    async def _run() -> None:
        r = _Redis()
        for et in ("MISSION_POD_MANAGER_ASSIGNED", "MISSION_RUNNING", "MISSION_PARTITION_READY"):
            fields = {"envelope": json.dumps({}), "payload": json.dumps({"event_type": et, "mission_id": "m1"})}
            assert await pw_consumer.process_state_entry(r, app, "1-0", fields) is True
        assert app.state.processed == 3

        # xack failure handled gracefully
        r_fail = _Redis(xack_err=RuntimeError("xack boom"))
        fields = {"envelope": json.dumps({}), "payload": json.dumps({"event_type": "MISSION_RUNNING"})}
        assert await pw_consumer.process_state_entry(r_fail, app, "2-0", fields) is True

        # reclaim_pending_entries branches
        await pw_consumer.reclaim_pending_entries(object(), app)
        await pw_consumer.reclaim_pending_entries(_Redis(xautoclaim_res=RuntimeError("skip")), app)
        seen: list[str] = []

        async def _capture(_r: Any, _a: Any, eid: str, _f: dict[str, Any]) -> bool:
            seen.append(eid)
            return False

        monkeypatch.setattr(pod_worker_main, "_process_state_entry", _capture)
        await pw_consumer.reclaim_pending_entries(_Redis(xautoclaim_res=("0-0", ["bad", ("3-0", "notdict"), ("4-0", {"a": "b"})])), app)
        assert seen == ["4-0"]

        # _handle_stream_response_error NOGROUP + generic
        orig_sleep = asyncio.sleep
        monkeypatch.setattr(asyncio, "sleep", _noop)
        await pw_consumer._handle_stream_response_error(pod_worker_main, r, RuntimeError("NOGROUP missing"))

        async def _bad_group(_r: Any) -> None:
            raise RuntimeError("cannot create")

        monkeypatch.setattr(pod_worker_main, "_ensure_group", _bad_group)
        await pw_consumer._handle_stream_response_error(pod_worker_main, r, RuntimeError("NOGROUP missing"))
        await pw_consumer._handle_stream_response_error(pod_worker_main, r, RuntimeError("OTHER error"))

        # _read_stream_batch timeout / response error / generic error / happy path
        records, drained, drained_pass, cont = await pw_consumer._read_stream_batch(pod_worker_main, r, pending_drained=False)
        assert cont is False and drained is True and drained_pass is False and records is not None

        class _ErrRedis:
            def __init__(self, exc: Exception) -> None:
                self._exc = exc

            async def xreadgroup(self, **kwargs: Any) -> Any:
                raise self._exc

        assert (await pw_consumer._read_stream_batch(pod_worker_main, _ErrRedis(pw_consumer.RedisTimeoutError()), pending_drained=True))[3] is True
        assert (await pw_consumer._read_stream_batch(pod_worker_main, _ErrRedis(pod_worker_main.ResponseError("NOGROUP")), pending_drained=True))[1] is False
        assert (await pw_consumer._read_stream_batch(pod_worker_main, _ErrRedis(ConnectionError("drop")), pending_drained=True))[3] is True

        assert list(pw_consumer._iter_stream_entries(["bad", ("s", "bad"), ("s", ["bad", ("1-0", "bad"), ("2-0", {"x": "y"})])])) == [("2-0", {"x": "y"})]
        assert await pw_consumer._process_stream_records(pod_worker_main, r, app, [("s", [("5-0", {"x": "y"})])], drained_pass=True) is True

        # consumer_loop: pending reclaim + drained_pass failure sleep + cancel
        loop_redis = _Redis()
        monkeypatch.setattr(pod_worker_main, "_reclaim_pending_entries", _noop)
        loop_calls = {"n": 0}

        async def _fake_read_batch(_wm: Any, _r: Any, *, pending_drained: bool) -> tuple[Any, bool, bool, bool]:
            loop_calls["n"] += 1
            if loop_calls["n"] == 1:
                return [("s", [("1-0", {"k": "v"})])], True, True, False
            if loop_calls["n"] == 2:
                return None, True, False, True
            raise asyncio.CancelledError

        monkeypatch.setattr(pw_consumer, "_read_stream_batch", _fake_read_batch)
        loop_app = SimpleNamespace(state=SimpleNamespace(redis=loop_redis, processed=0, errors=0))
        with pytest.raises(asyncio.CancelledError):
            await pw_consumer.consumer_loop(loop_app)

        # heartbeat loop runs once then cancels
        hb_calls = {"n": 0}

        async def _hb_once(**kwargs: Any) -> None:
            hb_calls["n"] += 1
            if hb_calls["n"] == 1:
                raise RuntimeError("transient hb error")
            raise asyncio.CancelledError

        monkeypatch.setattr(pod_worker_main, "_post_agent_heartbeat", _hb_once)
        with pytest.raises(asyncio.CancelledError):
            await pw_consumer.agent_heartbeat_loop(app)
        monkeypatch.setattr(asyncio, "sleep", orig_sleep)

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# pod_worker.java_ast_extractor
# ---------------------------------------------------------------------------


def test_java_ast_extractor_full_mock_and_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    # Missing javalang
    real_import = __import__

    def _no_javalang(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "javalang":
            raise ImportError("missing")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr("builtins.__import__", _no_javalang)
    miss = pw_java.extract_java_ast("class A {}")
    assert miss.success is False and "javalang" in (miss.error or "")
    monkeypatch.setattr("builtins.__import__", real_import)

    # Synthetic javalang module for deterministic AST traversal
    class _ClassDecl:
        pass

    class _InterfaceDecl:
        pass

    class _EnumDecl:
        pass

    class _AnnotationDecl:
        pass

    class _MethodDecl:
        def __init__(self, name: str, body: Any, subnodes: list[Any], *, return_type: Any = None) -> None:
            self.name = name
            self.line = 10
            self.position = SimpleNamespace(line=10)
            self.return_type = return_type
            self.parameters = [SimpleNamespace(type=SimpleNamespace(name="String", dimensions=[None]))]
            self.modifiers = {"public"}
            self.annotations = [SimpleNamespace(name="Override")]
            self.body = body
            self._subnodes = subnodes

        def __iter__(self) -> Any:
            yield ([], self)
            for s in self._subnodes:
                yield ([], s)

    class ConstructorDeclaration(_MethodDecl):
        pass

    class _Node:
        def __init__(self, cls_name: str, **attrs: Any) -> None:
            self.__class__ = type(cls_name, (), {})
            self.__dict__.update(attrs)

    if_node = _Node("IfStatement")
    sync_node = _Node("SynchronizedStatement")
    ret_node = _Node("ReturnStatement", expression=SimpleNamespace(member="res", value=None))
    local_node = _Node("LocalVariableDeclaration", declarators=[SimpleNamespace(name="x")])
    assign_node = _Node("Assignment", expressionl=SimpleNamespace(member="count", qualifier="this"))
    call_stdout = _Node("MethodInvocation", qualifier="System.out", member="println")
    call_fs = _Node("MethodInvocation", qualifier="Files", member="readAllBytes")
    call_net = _Node("MethodInvocation", qualifier="HttpClient", member="send")
    call_unk = _Node("MethodInvocation", qualifier="Repo", member="save")

    impure_method = _MethodDecl(
        "doWork",
        body=True,
        return_type="int",
        subnodes=[if_node, sync_node, ret_node, local_node, assign_node, call_stdout, call_fs, call_net],
    )
    unknown_method = _MethodDecl("save", body=True, return_type=SimpleNamespace(pattern_type="?"), subnodes=[call_unk])
    abstract_method = _MethodDecl("noop", body=None, return_type=None, subnodes=[])
    ctor = ConstructorDeclaration("Service", body=True, subnodes=[])

    cls_node = _ClassDecl()
    cls_node.name = "Service"  # type: ignore[attr-defined]
    cls_node.position = SimpleNamespace(line=3)  # type: ignore[attr-defined]
    cls_node.extends = SimpleNamespace(name="Base")  # type: ignore[attr-defined]
    cls_node.implements = [SimpleNamespace(name="Runnable")]  # type: ignore[attr-defined]
    cls_node.annotations = [SimpleNamespace(name="Component")]  # type: ignore[attr-defined]
    cls_node.body = [impure_method, ctor]  # type: ignore[attr-defined]

    iface_node = _InterfaceDecl()
    iface_node.name = "Api"  # type: ignore[attr-defined]
    iface_node.position = SimpleNamespace(line=1)  # type: ignore[attr-defined]
    iface_node.extends = None  # type: ignore[attr-defined]
    iface_node.implements = []  # type: ignore[attr-defined]
    iface_node.annotations = []  # type: ignore[attr-defined]
    iface_node.body = []  # type: ignore[attr-defined]

    enum_node = _EnumDecl()
    enum_node.name = "Mode"  # type: ignore[attr-defined]
    enum_node.position = None  # type: ignore[attr-defined]
    enum_node.extends = None  # type: ignore[attr-defined]
    enum_node.implements = []  # type: ignore[attr-defined]
    enum_node.annotations = []  # type: ignore[attr-defined]
    enum_node.body = []  # type: ignore[attr-defined]

    ann_node = _AnnotationDecl()
    ann_node.name = "Custom"  # type: ignore[attr-defined]
    ann_node.position = None  # type: ignore[attr-defined]
    ann_node.extends = None  # type: ignore[attr-defined]
    ann_node.implements = []  # type: ignore[attr-defined]
    ann_node.annotations = []  # type: ignore[attr-defined]
    ann_node.body = []  # type: ignore[attr-defined]

    class _FakeTree:
        package = SimpleNamespace(name="com.acme")
        imports = [SimpleNamespace(path="java.util.*", static=False, wildcard=True, position=SimpleNamespace(line=2))]

        def __iter__(self) -> Any:
            for item in (cls_node, iface_node, enum_node, ann_node, impure_method, unknown_method, abstract_method, ctor):
                yield ([], item)

    fake_jl = ModuleType("javalang")
    fake_jl.tree = SimpleNamespace(  # type: ignore[attr-defined]
        ClassDeclaration=_ClassDecl,
        InterfaceDeclaration=_InterfaceDecl,
        EnumDeclaration=_EnumDecl,
        AnnotationDeclaration=_AnnotationDecl,
        MethodDeclaration=_MethodDecl,
        ConstructorDeclaration=ConstructorDeclaration,
    )
    fake_jl.parse = SimpleNamespace(parse=lambda src: (_ for _ in ()).throw(ValueError("bad java")) if "BAD" in src else _FakeTree())  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "javalang", fake_jl)

    bad_res = pw_java.extract_java_ast("BAD")
    assert bad_res.success is False and "bad java" in (bad_res.error or "")

    res = pw_java.extract_java_ast("package com.acme;")
    assert res.success is True and res.package == "com.acme"
    assert [c.kind for c in res.classes] == ["class", "interface", "enum", "annotation"]
    by_name = {m.name: m for m in res.methods}
    assert by_name["doWork"].purity == "IMPURE"
    assert set(by_name["doWork"].side_effects) >= {"concurrency.lock", "state.mutation", "io.stdout", "io.filesystem", "io.network"}
    assert by_name["save"].purity == "UNKNOWN" and by_name["save"].return_type == "?"
    assert by_name["noop"].purity == "UNKNOWN" and by_name["noop"].return_type == "void"
    assert by_name["Service"].return_type == "<constructor>" and by_name["Service"].purity == "PURE"


# ---------------------------------------------------------------------------
# pod_worker.partition_handlers
# ---------------------------------------------------------------------------


def test_handle_partition_ready_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[tuple[str, Any]] = []

    async def _noop(*args: Any, **kwargs: Any) -> None:
        return None

    async def _audit(**kwargs: Any) -> None:
        events.append(("audit", kwargs.get("status", "INFO")))

    async def _request(method: str, path: str, **kwargs: Any) -> Any:
        events.append((method, path))
        return {}

    async def _publish(_r: Any, topic: str, _mid: str, body: dict[str, Any]) -> None:
        events.append(("publish", body["event_type"]))

    monkeypatch.setattr(pod_worker_main, "_partition_id", lambda p: str((p.get("partition") or {}).get("partition_id") or ""))
    monkeypatch.setattr(pod_worker_main, "_mission_targets_supported_language", lambda lang: lang != "cobol")
    monkeypatch.setattr(pod_worker_main, "_mission_matches_agent_binding", lambda _m, _p: asyncio.sleep(0, result=True))
    monkeypatch.setattr(pod_worker_main, "_fetch_mission_snapshot", lambda _m: asyncio.sleep(0, result={"metadata": {"source_code": "print(1)"}}))
    monkeypatch.setattr(pod_worker_main, "_post_agent_heartbeat", _noop)
    monkeypatch.setattr(pod_worker_main, "_emit_audit_event", _audit)
    monkeypatch.setattr(pod_worker_main, "_request", _request)
    monkeypatch.setattr(pod_worker_main, "_publish_event", _publish)
    monkeypatch.setattr(pod_worker_main, "_handoff_refined_ir", _noop)
    monkeypatch.setattr(pw_part, "extract_mission_logicnodes", lambda **k: asyncio.sleep(0, result=({"count": 1}, [{"node_id": "n1"}])))
    monkeypatch.setattr(pw_part, "persist_refined_ir_to_store", lambda **k: ({"id": "ir-1"}, "OK"))
    monkeypatch.setattr(
        pod_worker_main,
        "_run_agent_pipeline",
        lambda **k: {
            "agent": SimpleNamespace(category="specialist"),
            "logicnodes": [{"node_id": "n1"}],
            "result": {"artifacts": [{"id": "a1"}]},
            "validation": {"ok": True},
            "report": {"summary": "done"},
        },
    )
    monkeypatch.setattr(pod_worker_main, "_coerce_schema_node", lambda n, **k: {"payload": {}})

    base_payload = {
        "mission_id": "m-1",
        "requested_target_language": "python",
        "agent_id": "AGENT-19-PYTHON",
        "partition": {"partition_id": "p1", "assigned_items": ["main.py"], "instance_index": 0},
    }

    async def _run() -> None:
        # Early exits
        await pw_part.handle_partition_ready(None, {})
        await pw_part.handle_partition_ready(None, {**base_payload, "requested_target_language": "cobol"})
        monkeypatch.setattr(pod_worker_main, "_mission_matches_agent_binding", lambda _m, _p: asyncio.sleep(0, result=False))
        await pw_part.handle_partition_ready(None, base_payload)
        monkeypatch.setattr(pod_worker_main, "_mission_matches_agent_binding", lambda _m, _p: asyncio.sleep(0, result=True))
        monkeypatch.setattr(pod_worker_main, "_agent_id_from_payload", lambda _p: None)
        monkeypatch.setattr(pod_worker_main, "_agent_id_from_metadata", lambda _m: None)
        monkeypatch.setattr(pod_worker_main, "_fetch_mission_agent_id", lambda _m: asyncio.sleep(0, result=None))
        monkeypatch.setattr(pod_worker_main, "_default_agent_id_for_event", lambda _e, _l: None)
        await pw_part.handle_partition_ready(None, base_payload)
        monkeypatch.setattr(pod_worker_main, "_agent_id_from_payload", lambda p: p.get("agent_id"))

        # Happy path
        await pw_part.handle_partition_ready(None, base_payload)
        assert ("POST", "/internal/logicnodes") in events
        assert ("POST", "/internal/knowledge") in events
        assert ("POST", "/internal/missions/m-1/partition-results") in events
        assert ("publish", "MISSION_PARTITION_COMPLETE") in events
        assert ("audit", "OK") in events

        # Pipeline failure emits ERROR audit and re-raises
        def _boom(**kwargs: Any) -> Any:
            raise RuntimeError("pipeline boom")

        monkeypatch.setattr(pod_worker_main, "_run_agent_pipeline", _boom)
        with pytest.raises(RuntimeError, match="pipeline boom"):
            await pw_part.handle_partition_ready(None, base_payload)
        assert ("audit", "ERROR") in events

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# shared_runtime.logging_config
# ---------------------------------------------------------------------------


def test_logging_config_json_plain_and_trace_filter(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    # _redact_log_value depth + sensitive keys
    deep: Any = "leaf"
    for _ in range(10):
        deep = [deep]
    assert logging_config._redact_log_value("s", field_name="api_key") == "[REDACTED-CREDENTIAL]"
    assert isinstance(logging_config._redact_log_value(deep), list)

    # TraceIdFilter with valid and invalid span contexts
    flt = logging_config.TraceIdFilter()
    rec = logging.LogRecord("t", logging.INFO, "f", 1, "msg", (), None)
    fake_otel = ModuleType("opentelemetry")
    fake_otel.trace = SimpleNamespace(  # type: ignore[attr-defined]
        get_current_span=lambda: SimpleNamespace(
            get_span_context=lambda: SimpleNamespace(is_valid=True, trace_id=0x123, span_id=0x45)
        )
    )
    monkeypatch.setitem(sys.modules, "opentelemetry", fake_otel)
    assert flt.filter(rec) is True
    assert rec.trace_id == "0" * 29 + "123"
    assert rec.span_id == "0" * 14 + "45"

    fake_otel.trace = SimpleNamespace(  # type: ignore[attr-defined]
        get_current_span=lambda: SimpleNamespace(get_span_context=lambda: None)
    )
    assert flt.filter(rec) is True
    assert rec.trace_id is None

    monkeypatch.setitem(sys.modules, "opentelemetry", None)
    assert flt.filter(rec) is True
    assert rec.span_id is None

    # JsonFormatter exc_info + explicit mission_id + non-JSON extra + sensitive extra
    fmt = logging_config.JsonFormatter("svc")
    try:
        raise ValueError("boom")
    except ValueError:
        exc_info = sys.exc_info()
    rec2 = logging.LogRecord("t", logging.ERROR, "f", 1, "failed", (), exc_info)
    rec2.mission_id = "  mission-xyz  "
    rec2.password = "secret123"
    rec2.unserializable = object()
    rec2._private = "skip"
    parsed = json.loads(fmt.format(rec2))
    assert parsed["mission_id"] == "mission-xyz"
    assert "ValueError: boom" in parsed["exception"]
    assert parsed["password"] == "[REDACTED-CREDENTIAL]"
    assert "_private" not in parsed
    assert "object object" in parsed["unserializable"]

    # configure_logging json & plain
    monkeypatch.setenv("LOG_FORMAT", "json")
    monkeypatch.setenv("LOG_LEVEL", "INFO")
    logging_config.configure_logging("test-svc")
    logging.getLogger("test-svc").info("hello json")
    monkeypatch.setenv("LOG_FORMAT", "plain")
    logging_config.configure_logging("test-svc")
    logging.getLogger("test-svc").info("hello plain")
    captured = capsys.readouterr()
    assert "hello json" in captured.out
    assert "hello plain" in captured.out
