"""Focused regression tests for mission post-mortem infra fixes."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml
from orchestrator import dependency_provisioner_api, llm_cost_ledger, protocol_bus_producer

ROOT = Path(__file__).resolve().parents[3]


class _FakeHttpResponse:
    def __init__(self, status: int = 200) -> None:
        self.status = status

    def __enter__(self) -> _FakeHttpResponse:
        return self

    def __exit__(self, *_args: Any) -> bool:
        return False


def test_compose_qdrant_unsets_empty_api_key_and_env_example_sets_placeholder() -> None:
    compose = yaml.safe_load((ROOT / "deploy" / "docker-compose.yaml").read_text(encoding="utf-8"))
    qdrant = compose["services"]["qdrant"]
    entrypoint = qdrant.get("entrypoint") or []
    assert isinstance(entrypoint, list) and len(entrypoint) == 3
    assert "unset QDRANT__SERVICE__API_KEY" in entrypoint[2]
    assert "exec ./entrypoint.sh" in entrypoint[2]

    env_text = (ROOT / ".env.example").read_text(encoding="utf-8")
    env_lines = {
        line.split("=", 1)[0].strip(): line.split("=", 1)[1].strip()
        for line in env_text.splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    }
    assert env_lines["QDRANT_API_KEY"].startswith("CHANGE_ME_")
    assert env_lines["DEPENDENCY_PROVISIONER_API_KEY"].startswith("CHANGE_ME_")


def test_compose_provisioner_disables_otlp_and_keeps_network_isolation() -> None:
    compose = yaml.safe_load((ROOT / "deploy" / "docker-compose.yaml").read_text(encoding="utf-8"))
    prov = compose["services"]["dependency-provisioner"]
    prov_env = prov["environment"]
    assert prov["networks"] == ["provisioner-net"]
    assert "INTERNAL_SERVICE_API_KEY" not in prov_env
    assert "DEPENDENCY_PROVISIONER_API_KEY" in prov_env
    assert prov_env["OTEL_TRACING_ENABLED"] == "${DEPENDENCY_PROVISIONER_OTEL_TRACING_ENABLED:-false}"


def test_provisioner_tracing_defaults_disabled_and_respects_opt_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OTEL_TRACING_ENABLED", raising=False)
    assert dependency_provisioner_api._provisioner_tracing_enabled() is False

    monkeypatch.setenv("OTEL_TRACING_ENABLED", "false")
    assert dependency_provisioner_api._provisioner_tracing_enabled() is False

    monkeypatch.setenv("OTEL_TRACING_ENABLED", "true")
    assert dependency_provisioner_api._provisioner_tracing_enabled() is True


@pytest.mark.parametrize(
    ("raw_result", "expected"),
    [
        ("warn", "warning"),
        ("WARN", "warning"),
        ("warning", "warning"),
        ("NOT_EXECUTED", "warning"),
        ("dry_run", "warning"),
        ("skipped", "warning"),
        ("pass", "pass"),
        ("PASSED", "pass"),
        ("fail", "fail"),
        ("ERROR", "fail"),
    ],
)
def test_send_delta_audit_normalizes_verdict_for_protocol_bus_schema(
    monkeypatch: pytest.MonkeyPatch,
    raw_result: str,
    expected: str,
) -> None:
    captured: list[dict[str, Any]] = []

    def _fake_urlopen(req: Any, timeout: float = 5.0) -> _FakeHttpResponse:
        _ = timeout
        captured.append(json.loads(req.data.decode("utf-8")))
        return _FakeHttpResponse(200)

    monkeypatch.setattr(protocol_bus_producer, "urlopen", _fake_urlopen)
    settings = SimpleNamespace(
        protocol_bus_url="http://protocol-bus-mcp:8090",
        protocol_bus_api_key="test-key",
    )
    ok = protocol_bus_producer.send_delta_audit(
        settings=settings,
        sender="AGENT-60-VALIDATOR",
        recipient="broadcast",
        audit_result=raw_result,
        verification_method="requirement_validation",
        tolerance_score=0.5,
        findings={"mission_id": "m-1"},
    )
    assert ok is True
    assert len(captured) == 1
    assert captured[0]["payload"]["audit_result"] == expected


def test_record_llm_usage_sanitizes_newlines_in_warning_log(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def _boom(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("db error\nforged=line\r\ntail")

    monkeypatch.setattr(llm_cost_ledger, "_insert_usage_sync", _boom)

    with caplog.at_level(logging.WARNING, logger="orchestrator.llm_cost_ledger"):
        asyncio.run(
            llm_cost_ledger.record_llm_usage(
                settings=object(),
                mission_id="m\n1",
                agent_id="AGENT-14\r-PYTHON",
                provider="gemini",
                model="gemini-4\nneon",
                input_tokens=1,
                output_tokens=1,
            )
        )

    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "\n" not in warnings[0]
    assert "\r" not in warnings[0]
    assert "gemini-4 neon" in warnings[0]
    assert "db error forged=line" in warnings[0]
