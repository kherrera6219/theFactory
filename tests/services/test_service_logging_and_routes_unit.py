"""Regression tests for service structured-logging wiring and pod-worker named route binding."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

from fastapi.routing import APIRoute

ROOT = Path(__file__).resolve().parents[2]
for _service_root in (
    ROOT / "services" / "pod-worker",
    ROOT / "services" / "agent-runtime",
    ROOT / "services" / "audit-worker",
    ROOT / "services" / "protocol-bus-mcp",
):
    if str(_service_root) not in sys.path:
        sys.path.insert(0, str(_service_root))


def test_pod_worker_routes_bind_named_handlers_directly() -> None:
    pod_main = importlib.import_module("pod_worker.main")
    pod_routes = importlib.import_module("pod_worker.routes")

    assert pod_main.health is pod_routes.health
    assert pod_main.readyz is pod_routes.readyz
    assert pod_main.metrics is pod_routes.metrics

    route_map = {
        route.path: route.endpoint
        for route in pod_main.router.routes
        if isinstance(route, APIRoute)
    }
    assert route_map["/health"] is pod_routes.health
    assert route_map["/readyz"] is pod_routes.readyz
    assert route_map["/metrics"] is pod_routes.metrics


def test_structured_logging_wired_in_all_four_smaller_services() -> None:
    expected = {
        ROOT / "services" / "pod-worker" / "pod_worker" / "main.py": (
            'configure_structured_logging("pod-worker")'
        ),
        ROOT / "services" / "agent-runtime" / "agent_runtime" / "main.py": (
            'configure_structured_logging("agent-runtime")'
        ),
        ROOT / "services" / "audit-worker" / "audit_worker" / "main.py": (
            'configure_structured_logging("audit-worker")'
        ),
        ROOT / "services" / "protocol-bus-mcp" / "protocol_bus" / "mcp_server.py": (
            'configure_structured_logging("protocol-bus-mcp")'
        ),
    }
    for path, snippet in expected.items():
        text = path.read_text(encoding="utf-8")
        assert "STRUCTURED_JSON_LOGS" in text, f"{path} missing STRUCTURED_JSON_LOGS check"
        assert snippet in text, f"{path} missing {snippet}"


def test_protocol_bus_configure_service_logging_branches(monkeypatch) -> None:
    mcp_server = importlib.import_module("protocol_bus.mcp_server")
    calls: list[tuple[str, str]] = []

    monkeypatch.setattr(
        mcp_server,
        "configure_logging",
        lambda name: calls.append(("plain", name)),
    )
    monkeypatch.setattr(
        mcp_server,
        "configure_structured_logging",
        lambda name: calls.append(("structured", name)),
    )

    monkeypatch.delenv("STRUCTURED_JSON_LOGS", raising=False)
    mcp_server._configure_service_logging()
    assert calls == [("plain", "protocol-bus-mcp")]

    calls.clear()
    monkeypatch.setenv("STRUCTURED_JSON_LOGS", "true")
    mcp_server._configure_service_logging()
    assert calls == [
        ("plain", "protocol-bus-mcp"),
        ("structured", "protocol-bus-mcp"),
    ]
