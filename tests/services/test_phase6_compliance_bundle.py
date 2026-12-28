"""Unit tests for scripts/export_compliance_bundle.py."""

from __future__ import annotations

import json
import sys
import types
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import export_compliance_bundle as bundle  # noqa: E402


def _make_fake_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "docs" / "evidence").mkdir(parents=True)
    (repo / "docs" / "openapi").mkdir(parents=True)
    (repo / "deploy" / "helm" / "thefactory").mkdir(parents=True)
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "thefactory"\nversion = "2.8.0"\n', encoding="utf-8"
    )
    (repo / "docs" / "COMPLIANCE_EVIDENCE_MAPPING.md").write_text("# Compliance\n", encoding="utf-8")
    (repo / "docs" / "PRIVACY_POLICY.md").write_text("# Privacy\n", encoding="utf-8")
    (repo / "deploy" / "promotion-policy.json").write_text('{"ok": true}\n', encoding="utf-8")
    (repo / "docs" / "evidence" / "reliability_qualification_baseline_2026-06-26.json").write_text(
        '{"status": "baseline"}\n', encoding="utf-8"
    )
    (repo / "docs" / "evidence" / "sustained_load_latest.json").write_text(
        '{"slo_passed": true}\n', encoding="utf-8"
    )
    (repo / "docs" / "openapi" / "api-gateway.v1.json").write_text(
        json.dumps({"openapi": "3.1.0", "info": {"version": "2.8.0"}, "paths": {}}),
        encoding="utf-8",
    )
    (repo / "docs" / "openapi" / "orchestrator.v1.json").write_text(
        json.dumps({"openapi": "3.1.0", "info": {"version": "2.8.0"}, "paths": {}}),
        encoding="utf-8",
    )
    return repo


def _stub_collectors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        bundle,
        "collect_production_audit",
        lambda: {
            "passed": 2,
            "total": 2,
            "critical_failures": 0,
            "ok": True,
            "checks": [{"check_id": "A", "passed": True}, {"check_id": "B", "passed": True}],
        },
    )
    monkeypatch.setattr(
        bundle,
        "collect_secret_rotation",
        lambda _repo: {
            "status": "checked",
            "ok": True,
            "checked_certs": 1,
            "checked_env_keys": 0,
            "findings": [],
        },
    )
    monkeypatch.setattr(
        bundle,
        "collect_helm_validation",
        lambda _repo: {"ok": True, "mode": "static", "findings": [], "workloads_audited": 0},
    )
    monkeypatch.setattr(
        bundle,
        "collect_openapi_contract",
        lambda _repo: {"ok": True, "mode": "static", "findings": [], "specs_checked": ["gw", "orch"]},
    )


def test_export_and_verify_clean_bundle_with_honest_db_skip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _make_fake_repo(tmp_path)
    out_dir = tmp_path / "bundle"
    _stub_collectors(monkeypatch)
    monkeypatch.setattr(bundle, "_read_git_commit", lambda _repo: "abc123def456")

    manifest = bundle.export_compliance_bundle(
        out_dir, repo_root=repo, verify_db_audit_chain=False
    )

    assert manifest["schema_version"] == "compliance_bundle.v1"
    assert manifest["application_version"] == "2.8.0"
    assert manifest["git_commit"] == "abc123def456"
    assert manifest["controls_summary"]["audit_chain"] == {"status": "skipped", "valid": None}

    audit_chain = json.loads((out_dir / "audit_chain.json").read_text(encoding="utf-8"))
    assert audit_chain == {"status": "skipped", "reason": "database_not_requested"}
    assert "valid" not in audit_chain

    for expected in (
        "production_audit.json",
        "secret_rotation.json",
        "helm_pss_validation.json",
        "openapi_contract.json",
        "audit_chain.json",
        "docs/COMPLIANCE_EVIDENCE_MAPPING.md",
        "docs/PRIVACY_POLICY.md",
        "deploy/promotion-policy.json",
        "docs/evidence/reliability_qualification_baseline_2026-06-26.json",
        "docs/evidence/sustained_load_latest.json",
    ):
        assert (out_dir / expected).is_file()

    listed_paths = {item["path"] for item in manifest["artifacts"]}
    assert "bundle_manifest.json" not in listed_paths
    assert "production_audit.json" in listed_paths

    # v3.0.0: a skipped DB audit chain fails closed unless explicitly allowed.
    strict_result = bundle.verify_compliance_bundle(out_dir)
    assert strict_result["ok"] is False
    assert any("--allow-skipped-db" in err for err in strict_result["errors"])

    verify_result = bundle.verify_compliance_bundle(out_dir, allow_skipped_db=True)
    assert verify_result["ok"] is True
    assert verify_result["errors"] == []
    assert verify_result["signature_verified"] is True
    assert verify_result["checked_artifacts"] == len(manifest["artifacts"])


def test_collect_audit_chain_invokes_live_verifier_when_requested(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    fake_audit_events = types.SimpleNamespace(
        verify_audit_chain=lambda settings: (calls.append("verify"), {"valid": True, "checked": 7})[1]
    )
    fake_storage_core = types.SimpleNamespace(
        init_connection_pool=lambda _settings: calls.append("init"),
        close_connection_pool=lambda: calls.append("close"),
    )
    fake_settings_mod = types.SimpleNamespace(load_settings=lambda: object())

    fake_orch = types.ModuleType("orchestrator")
    fake_orch.audit_events = fake_audit_events  # type: ignore[attr-defined]
    fake_orch.storage_core = fake_storage_core  # type: ignore[attr-defined]

    monkeypatch.setitem(sys.modules, "orchestrator", fake_orch)
    monkeypatch.setitem(sys.modules, "orchestrator.audit_events", fake_audit_events)
    monkeypatch.setitem(sys.modules, "orchestrator.storage_core", fake_storage_core)
    monkeypatch.setitem(sys.modules, "orchestrator.settings", fake_settings_mod)

    result = bundle.collect_audit_chain(verify_db=True)
    assert result["status"] == "verified"
    assert result["valid"] is True
    assert result["checked"] == 7
    assert calls == ["init", "verify", "close"]


def test_collect_audit_chain_reports_error_without_faking_valid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _boom(_settings: Any) -> dict[str, Any]:
        raise RuntimeError("db offline")

    fake_audit_events = types.SimpleNamespace(verify_audit_chain=_boom)
    fake_storage_core = types.SimpleNamespace(
        init_connection_pool=lambda _settings: None,
        close_connection_pool=lambda: None,
    )
    fake_settings_mod = types.SimpleNamespace(load_settings=lambda: object())
    fake_orch = types.ModuleType("orchestrator")
    fake_orch.audit_events = fake_audit_events  # type: ignore[attr-defined]
    fake_orch.storage_core = fake_storage_core  # type: ignore[attr-defined]

    monkeypatch.setitem(sys.modules, "orchestrator", fake_orch)
    monkeypatch.setitem(sys.modules, "orchestrator.audit_events", fake_audit_events)
    monkeypatch.setitem(sys.modules, "orchestrator.storage_core", fake_storage_core)
    monkeypatch.setitem(sys.modules, "orchestrator.settings", fake_settings_mod)

    result = bundle.collect_audit_chain(verify_db=True)
    assert result["status"] == "error"
    assert result["valid"] is False
    assert "RuntimeError" in result["reason"]


def test_verify_detects_modified_deleted_and_extra_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _make_fake_repo(tmp_path)
    out_dir = tmp_path / "bundle"
    _stub_collectors(monkeypatch)
    bundle.export_compliance_bundle(out_dir, repo_root=repo, verify_db_audit_chain=False)

    # Modified file
    prod_path = out_dir / "production_audit.json"
    original = prod_path.read_text(encoding="utf-8")
    prod_path.write_text(original.replace("true", "false", 1), encoding="utf-8")
    res_mod = bundle.verify_compliance_bundle(out_dir)
    assert res_mod["ok"] is False
    assert any("mismatch" in err and "production_audit.json" in err for err in res_mod["errors"])
    prod_path.write_text(original, encoding="utf-8")

    # Deleted file
    secret_path = out_dir / "secret_rotation.json"
    saved_secret = secret_path.read_text(encoding="utf-8")
    secret_path.unlink()
    res_del = bundle.verify_compliance_bundle(out_dir)
    assert res_del["ok"] is False
    assert any("missing artifact file: secret_rotation.json" in err for err in res_del["errors"])
    secret_path.write_text(saved_secret, encoding="utf-8")

    # Unexpected extra file
    (out_dir / "tamper.txt").write_text("injected", encoding="utf-8")
    res_extra = bundle.verify_compliance_bundle(out_dir)
    assert res_extra["ok"] is False
    assert any("unexpected extra file" in err and "tamper.txt" in err for err in res_extra["errors"])


def test_verify_rejects_bad_schema_and_path_traversal(tmp_path: Path) -> None:
    bad_dir = tmp_path / "bad_bundle"
    bad_dir.mkdir()
    (bad_dir / "bundle_manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "unknown.v0",
                "artifacts": [
                    {"path": "../escape.json", "sha256": "0" * 64, "size_bytes": 1}
                ],
            }
        ),
        encoding="utf-8",
    )
    res = bundle.verify_compliance_bundle(bad_dir)
    assert res["ok"] is False
    assert any("unsupported schema_version" in err for err in res["errors"])
    assert any("invalid artifact path" in err for err in res["errors"])


def test_cli_export_and_verify_exit_codes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = _make_fake_repo(tmp_path)
    out_dir = tmp_path / "cli_bundle"
    _stub_collectors(monkeypatch)
    monkeypatch.setattr(bundle, "REPO_ROOT", repo)

    assert bundle.main(["--output-dir", str(out_dir), "--json", "--allow-skipped-db"]) == 0
    exported = json.loads(capsys.readouterr().out)
    assert exported["ok"] is True
    assert exported["controls_summary"]["audit_chain"]["status"] == "skipped"
    assert exported["verification"]["signature_verified"] is True

    # v3.0.0: without --allow-skipped-db a skipped DB audit chain fails closed.
    assert bundle.main(["--verify", str(out_dir), "--json"]) == 1
    strict = json.loads(capsys.readouterr().out)
    assert strict["ok"] is False

    assert bundle.main(["--verify", str(out_dir), "--json", "--allow-skipped-db"]) == 0
    verified = json.loads(capsys.readouterr().out)
    assert verified["ok"] is True

    (out_dir / "extra.log").write_text("oops", encoding="utf-8")
    assert bundle.main(["--verify", str(out_dir), "--json", "--allow-skipped-db"]) == 1
    failed = json.loads(capsys.readouterr().out)
    assert failed["ok"] is False
