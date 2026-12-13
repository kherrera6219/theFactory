"""Regression tests for bugs found during 2026-12-11 live feature & benchmark sweep."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pytest

from scripts.run_brownfield_benchmark import discover_benchmark_projects, run_benchmark
from shared_runtime.mission_types import UnknownMissionTypeError, normalize_mission_type
from shared_runtime.pii_guard import has_pii, redact_pii


def test_pii_guard_preserves_multimodal_data_uris_while_redacting_raw_secrets() -> None:
    png_b64 = "iVBORw0KGgoAAAANSUhEUgAAAUAAAAAMCAIAAAB2f11aAAAACXBIWXMAAA7EAAAOxAGVKw4bAAAA" + ("A" * 64)
    pdf_b64 = "JVBERi0xLjQKMSAwIG9iaiA8PC9UeXBlL0NhdGFsb2c+PiBlbmRvYmoK" + ("B" * 64)
    raw_secret = "skLiveSecretBase64KeyWithoutDataUriPrefix1234567890ABCD=="
    text = (
        f"See layout data:image/png;base64,{png_b64} and spec "
        f"data:application/pdf;base64,{pdf_b64}. "
        f"Contact admin@example.com or 123-45-6789 with key {raw_secret}."
    )

    assert has_pii(f"data:image/png;base64,{png_b64}") is False
    redacted, matches = redact_pii(text)
    assert f"data:image/png;base64,{png_b64}" in redacted
    assert f"data:application/pdf;base64,{pdf_b64}" in redacted
    assert raw_secret not in redacted
    assert "[REDACTED-KEY]" in redacted
    assert "[REDACTED-EMAIL]" in redacted
    assert "[REDACTED-SSN]" in redacted
    assert {m.pii_type for m in matches} >= {"EMAIL", "SSN", "API_KEY_B64"}


def test_mission_type_aliases_support_brownfield_corpus_and_reject_unknown() -> None:
    assert normalize_mission_type("BUG_FIX") == "DEBUG_REPAIR"
    assert normalize_mission_type("bugfix") == "DEBUG_REPAIR"
    assert normalize_mission_type("FEATURE_ADD") == "IMPORT_MODERNIZE"
    assert normalize_mission_type("MODERNIZATION") == "IMPORT_MODERNIZE"
    with pytest.raises(UnknownMissionTypeError):
        normalize_mission_type("NOT_A_REAL_TYPE")


def test_brownfield_live_runner_rejects_dry_run_even_if_passed_flag_set(
    tmp_path: Path, monkeypatch
) -> None:
    import scripts.run_brownfield_benchmark as bench

    # Test with real repository corpus, using a mocked HTTP JSON handler returning COMPLETE + DRY_RUN.
    projects = discover_benchmark_projects()
    assert len(projects) == 7

    def fake_http_json(method: str, url: str, *, payload=None, headers=None, timeout: float = 15.0):
        if url.endswith("/readyz"):
            return 200, {"ready": True}
        if method == "POST" and url.endswith("/v1/missions"):
            return 201, {"mission_id": "m-dry-1", "state": "QUEUED"}
        if url.endswith("/v1/missions/m-dry-1"):
            return 200, {
                "mission_id": "m-dry-1",
                "state": "COMPLETE",
                "metadata": {"generated_output": {"source": "llm"}},
            }
        if url.endswith("/chain-trace"):
            return 200, {
                "runtime_qc_report": {
                    "verdict": "DRY_RUN",
                    "execution_type": "dry_run",
                    "dry_run_reason": "unmet dependency",
                    "passed": True,
                }
            }
        return 404, {}

    monkeypatch.setattr(bench, "_http_json", fake_http_json)
    scorecard = run_benchmark(
        mode="live",
        gateway_url="http://127.0.0.1:8100",
        api_key="test-key",
    )
    assert scorecard["honest_pass_count"] == 0
    assert all(p["runtime_qc_status"] == "DRY_RUN" for p in scorecard["projects"])
    assert all(p["honest_pass"] is False for p in scorecard["projects"])


def test_maintenance_manager_falls_back_when_data_root_read_only(
    tmp_path: Path, monkeypatch
) -> None:
    import orchestrator.system_maintenance as sys_maint

    ro_root = tmp_path / "ro-data"
    fallback_tmp = tmp_path / "writable-tmp"
    fallback_tmp.mkdir()
    monkeypatch.setenv("FACTORY_DATA_ROOT", str(ro_root))
    monkeypatch.setattr(sys_maint.tempfile, "gettempdir", lambda: str(fallback_tmp))

    orig_access = os.access
    monkeypatch.setattr(
        sys_maint.os,
        "access",
        lambda path, mode: False if Path(path) == ro_root else orig_access(path, mode),
    )

    mgr = sys_maint.MaintenanceManager(settings=None)
    assert mgr.base_dir == fallback_tmp / "thefactory-maintenance"
    bundle_path = Path(asyncio.run(mgr.create_diagnostic_bundle(mission_id="m-diag-1")))
    assert bundle_path.exists()
    assert bundle_path.name.endswith(".tar.gz")
    assert bundle_path.stat().st_size > 0


def test_clean_text_preserves_task_hyphenated_identifiers_and_redacts_real_sk_tokens() -> None:
    from orchestrator.llm_delegation.text import _clean_text

    cleaned = _clean_text(
        "Render task-input-row and desktop-shell with key sk-abcdef123456",
        max_length=160,
    )
    assert "task-input-row" in cleaned
    assert "desktop-shell" in cleaned
    assert "sk-abcdef123456" not in cleaned
    assert "[redacted-secret]" in cleaned
