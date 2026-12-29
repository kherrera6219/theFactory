"""Unit and structural tests for Phase 6 sustained load testing evidence."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import re
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "run_sustained_load_test.py"
WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "load-test.yml"
EVIDENCE_PATH = REPO_ROOT / "docs" / "evidence" / "sustained_load_latest.json"

_SHA_PIN_RE = re.compile(r"uses:\s+[^\s]+@[0-9a-f]{40}\b")
_USES_RE = re.compile(r"uses:\s+([^\s]+)")


def _load_script_module() -> Any:
    spec = importlib.util.spec_from_file_location("run_sustained_load_test", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    import sys

    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_percentile_math() -> None:
    mod = _load_script_module()
    assert mod.percentile([], 50.0) == 0.0
    assert mod.percentile([42.0], 95.0) == 42.0
    values = [10.0, 20.0, 30.0, 40.0, 50.0]
    assert mod.percentile(values, 0.0) == 10.0
    assert mod.percentile(values, 50.0) == 30.0
    assert mod.percentile(values, 95.0) == 48.0
    assert mod.percentile(values, 100.0) == 50.0


def test_slo_evaluation_and_exit_codes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _load_script_module()
    assert mod.evaluate_slo(
        p95_ms=50.0,
        error_rate_pct=0.0,
        max_p95_ms=250.0,
        max_error_rate_pct=1.0,
        idempotency_ok=True,
    )
    assert not mod.evaluate_slo(
        p95_ms=300.0,
        error_rate_pct=0.0,
        max_p95_ms=250.0,
        max_error_rate_pct=1.0,
        idempotency_ok=True,
    )
    assert not mod.evaluate_slo(
        p95_ms=50.0,
        error_rate_pct=2.0,
        max_p95_ms=250.0,
        max_error_rate_pct=1.0,
        idempotency_ok=True,
    )
    assert not mod.evaluate_slo(
        p95_ms=50.0,
        error_rate_pct=0.0,
        max_p95_ms=250.0,
        max_error_rate_pct=1.0,
        idempotency_ok=False,
    )

    json_out = tmp_path / "out.json"
    md_out = tmp_path / "out.md"
    passing_report = {
        "mode": "in_process_asgi",
        "live_cluster_verified": False,
        "generated_at": "2026-12-26T00:00:00+00:00",
        "concurrency": 4,
        "total_requests": 20,
        "success_count": 20,
        "error_count": 0,
        "error_rate_pct": 0.0,
        "duration_seconds": 0.1,
        "throughput_rps": 200.0,
        "p50_ms": 1.0,
        "p95_ms": 2.0,
        "p99_ms": 3.0,
        "max_ms": 4.0,
        "idempotency_verification": {
            "checked": 1,
            "passed": 1,
            "failed": 0,
            "upstream_deduplicated": True,
            "ok": True,
        },
        "endpoints": {},
        "note": "test",
        "slo_passed": True,
    }

    async def _fake_pass(**kwargs: Any) -> dict[str, Any]:
        return dict(passing_report)

    monkeypatch.setattr(mod, "run_load_test", _fake_pass)
    code_pass = mod.main(
        ["--in-process", "--requests", "20", "--output-json", str(json_out), "--output-md", str(md_out)]
    )
    assert code_pass == 0
    assert json.loads(json_out.read_text(encoding="utf-8"))["slo_passed"] is True
    md_text = md_out.read_text(encoding="utf-8")
    assert "Sustained Load Test Report (PASS)" in md_text
    assert "`in_process_asgi`" in md_text

    async def _fake_fail(**kwargs: Any) -> dict[str, Any]:
        return {**passing_report, "slo_passed": False, "error_rate_pct": 5.0}

    monkeypatch.setattr(mod, "run_load_test", _fake_fail)
    assert mod.main(["--in-process", "--requests", "20"]) == 1


def test_in_process_run_exercises_gateway_and_idempotency_replay(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import api_gateway.main as gw_main

    for env_key in (
        "AUTH_MODE",
        "ENVIRONMENT",
        "ORCHESTRATOR_URL",
        "API_RATE_LIMIT_PER_MINUTE",
        "API_READ_RATE_LIMIT_PER_MINUTE",
        "OTEL_TRACING_ENABLED",
    ):
        monkeypatch.delenv(env_key, raising=False)
    for attr in (
        "ORCHESTRATOR_ADMIN_API_KEY",
        "INTERNAL_SERVICE_API_KEY",
        "ORCHESTRATOR_URL",
        "API_RATE_LIMIT_PER_MINUTE",
        "API_READ_RATE_LIMIT_PER_MINUTE",
    ):
        monkeypatch.setattr(gw_main, attr, getattr(gw_main, attr))

    mod = _load_script_module()
    report = asyncio.run(
        mod.run_load_test(
            in_process=True,
            base_url=None,
            concurrency=5,
            total_requests=30,
            max_p95_ms=2000.0,
            max_error_rate_pct=1.0,
            api_key=None,
            timeout_seconds=10.0,
        )
    )
    assert report["mode"] == "in_process_asgi"
    assert report["live_cluster_verified"] is False
    assert report["upstream_stubbed"] is True
    assert report["redis_stubbed"] is True
    assert report["total_requests"] == 30
    assert report["error_count"] == 0
    assert report["slo_passed"] is True
    idem = report["idempotency_verification"]
    assert idem["checked"] >= 1
    assert idem["passed"] == idem["checked"]
    assert idem["failed"] == 0
    assert idem["upstream_deduplicated"] is True
    assert "GET /health" in report["endpoints"]
    assert "GET /v1/missions?limit=20" in report["endpoints"]
    assert "GET /v1/operations/summary" in report["endpoints"]
    assert "POST /v1/missions" in report["endpoints"]
    assert "POST /v1/missions [replay]" in report["endpoints"]


def test_load_test_workflow_pins_actions_and_permissions() -> None:
    content = WORKFLOW_PATH.read_text(encoding="utf-8")
    assert 'cron: "0 5 * * 0"' in content
    assert "workflow_dispatch:" in content
    assert "contents: read" in content
    assert 'FORCE_JAVASCRIPT_ACTIONS_TO_NODE24: "true"' in content
    assert "persist-credentials: false" in content
    assert "tests/load/locustfile.py" in content

    uses_refs = _USES_RE.findall(content)
    assert len(uses_refs) >= 3
    sha_pins = _SHA_PIN_RE.findall(content)
    assert len(sha_pins) == len(uses_refs)

    dr_content = (REPO_ROOT / ".github" / "workflows" / "dr-drill.yml").read_text(encoding="utf-8")
    for expected in (
        "actions/checkout@9c091bb21b7c1c1d1991bb908d89e4e9dddfe3e0",
        "actions/setup-python@a309ff8b426b58ec0e2a45f0f869d46889d02405",
        "actions/upload-artifact@330a01c490aca151604b8cf639adc76d48f6c5d4",
    ):
        assert expected in dr_content
        assert expected in content


def test_committed_baseline_evidence_schema() -> None:
    data = json.loads(EVIDENCE_PATH.read_text(encoding="utf-8"))
    required_keys = {
        "schema_version",
        "generated_at",
        "mode",
        "live_cluster_verified",
        "concurrency",
        "total_requests",
        "success_count",
        "error_count",
        "error_rate_pct",
        "duration_seconds",
        "throughput_rps",
        "p50_ms",
        "p95_ms",
        "p99_ms",
        "max_ms",
        "idempotency_verification",
        "endpoints",
        "slo_passed",
    }
    assert required_keys.issubset(data.keys())
    assert data["mode"] == "in_process_asgi"
    assert data["live_cluster_verified"] is False
    assert data["total_requests"] == 200
    assert data["error_count"] == 0
    assert data["slo_passed"] is True
    assert data["idempotency_verification"]["ok"] is True
    assert data["idempotency_verification"]["upstream_deduplicated"] is True
    assert data["p50_ms"] <= data["p95_ms"] <= data["p99_ms"] <= data["max_ms"]
