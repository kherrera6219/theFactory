"""Unit tests for the brownfield benchmark corpus and harness runner."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT / "scripts" / "run_brownfield_benchmark.py"

spec = importlib.util.spec_from_file_location("run_brownfield_benchmark", MODULE_PATH)
assert spec is not None and spec.loader is not None
benchmark_mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = benchmark_mod
spec.loader.exec_module(benchmark_mod)


def test_discover_seven_valid_mit_benchmark_projects() -> None:
    projects = benchmark_mod.discover_benchmark_projects()
    ids = [project.project_id for project in projects]

    assert ids == [
        "c_buffer_lib",
        "csharp_net_console",
        "express_cjs_node",
        "flask_legacy_py",
        "maven_legacy_java8",
        "php7_legacy_app",
        "port_cli_py_to_go",
    ]
    assert all(project.corpus_valid for project in projects), [
        (p.project_id, p.missing_files, p.validation_errors) for p in projects
    ]


def test_compute_honest_pass_blocks_non_verified_and_degraded_sources() -> None:
    base = {
        "corpus_valid": True,
        "status": "VERIFIED",
        "source": "gemini",
        "runtime_qc_passed": True,
    }
    assert benchmark_mod.compute_honest_pass(base) is True

    for forbidden_source in ("fallback", "advisory", "dry_run", "started_only", "offline"):
        assert benchmark_mod.compute_honest_pass({**base, "source": forbidden_source}) is False

    for forbidden_status in ("DRY_RUN", "ADVISORY", "STARTED_ONLY", "SKIPPED", "FAILED"):
        assert benchmark_mod.compute_honest_pass({**base, "status": forbidden_status}) is False

    assert benchmark_mod.compute_honest_pass({**base, "fallback_used": True}) is False
    assert benchmark_mod.compute_honest_pass({**base, "degraded": True}) is False
    assert benchmark_mod.compute_honest_pass({**base, "runtime_qc_passed": False}) is False
    assert benchmark_mod.compute_honest_pass({**base, "corpus_valid": False}) is False
    assert benchmark_mod.compute_honest_pass({**base, "verification_scope": "started_only"}) is False
    assert benchmark_mod.compute_honest_pass({**base, "preservation_verdict": "REGRESSED"}) is False
    assert benchmark_mod.compute_honest_pass({**base, "provenance_missing": True}) is False


def test_go_port_source_bundle_excludes_evaluator_reference_files() -> None:
    projects = {p.project_id: p for p in benchmark_mod.discover_benchmark_projects()}
    go_project = projects["port_cli_py_to_go"]
    assert go_project.corpus_valid is True
    bundle = benchmark_mod._load_project_source_bundle(go_project)
    assert set(bundle.keys()) == {"app.py", "test_app.py"}
    assert not any(path.startswith("reference_go") for path in bundle)


def test_run_benchmark_offline_never_claims_honest_pass(tmp_path: Path) -> None:
    scorecard = benchmark_mod.run_benchmark(mode="offline")

    assert scorecard["effective_mode"] == "offline"
    assert scorecard["total_projects"] == 7
    assert scorecard["corpus_valid_count"] == 7
    assert scorecard["honest_pass_count"] == 0
    assert scorecard["dry_run_count"] == 7
    assert all(item["status"] == "DRY_RUN" for item in scorecard["projects"])
    assert all(item["honest_pass"] is False for item in scorecard["projects"])

    dated_json, latest_json, latest_md = benchmark_mod.write_evidence_outputs(scorecard, tmp_path)
    assert dated_json.is_file()
    assert latest_json.is_file()
    assert latest_md.is_file()
    assert json.loads(latest_json.read_text(encoding="utf-8"))["corpus_valid_count"] == 7
    assert "Brownfield Benchmark Scorecard" in latest_md.read_text(encoding="utf-8")


def test_run_benchmark_live_mode_scores_mock_outcomes() -> None:
    def fake_live_runner(project, **_kwargs):
        if project.project_id == "c_buffer_lib":
            return {
                "id": project.project_id,
                "status": "VERIFIED",
                "source": "fallback",
                "fallback_used": True,
                "runtime_qc_passed": True,
            }
        return {
            "id": project.project_id,
            "status": "VERIFIED",
            "source": "openai",
            "runtime_qc_passed": True,
        }

    scorecard = benchmark_mod.run_benchmark(mode="live", live_runner=fake_live_runner)
    assert scorecard["effective_mode"] == "live"
    assert scorecard["total_projects"] == 7
    assert scorecard["honest_pass_count"] == 6
    by_id = {item["id"]: item for item in scorecard["projects"]}
    assert by_id["c_buffer_lib"]["honest_pass"] is False
    assert by_id["flask_legacy_py"]["honest_pass"] is True


def test_execute_live_project_sends_valid_mission_create_and_polls_state(monkeypatch) -> None:
    projects = {p.project_id: p for p in benchmark_mod.discover_benchmark_projects()}
    project = projects["flask_legacy_py"]
    calls: list[tuple[str, str, dict | None, dict | None]] = []

    def fake_http_json(method, url, *, payload=None, headers=None, timeout=15.0):
        _ = timeout
        calls.append((method, url, payload, headers))
        if method == "POST" and url.endswith("/v1/missions"):
            return 201, {"mission_id": "m-live-1", "state": "QUEUED"}
        if method == "GET" and url.endswith("/v1/missions/m-live-1"):
            return 200, {
                "mission_id": "m-live-1",
                "state": "COMPLETE",
                "metadata": {"generated_output": {"source": "llm"}},
            }
        if method == "GET" and url.endswith("/v1/missions/m-live-1/chain-trace"):
            return 200, {"runtime_qc_report": {"qc_verdict": "PASS", "execution_verdict": "PASS"}}
        raise AssertionError(f"unexpected call: {method} {url}")

    monkeypatch.setattr(benchmark_mod, "_http_json", fake_http_json)
    outcome = benchmark_mod._execute_live_project(
        project,
        gateway_url="http://127.0.0.1:8100",
        api_key="test-key",
        poll_timeout_s=5.0,
    )

    post_method, post_url, post_payload, post_headers = calls[0]
    assert post_method == "POST"
    assert post_url == "http://127.0.0.1:8100/v1/missions"
    assert post_headers is not None and post_headers.get("Idempotency-Key")
    assert post_payload is not None
    assert "prompt" in post_payload and "mission_intent" not in post_payload
    assert len(json.dumps(post_payload["metadata"], separators=(",", ":")).encode("utf-8")) <= 4096
    assert outcome["status"] == "COMPLETE"
    assert outcome["runtime_qc_passed"] is True
    assert outcome["honest_pass"] is True
