"""Phase 7 verification: packaging & rollback (F16), maintenance intake (F17), starter kits (F18)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "services" / "orchestrator"))

from orchestrator import (  # noqa: E402
    deploy_exporter,
    maintenance_intake,
    starter_kits,
    workspace,
)


def test_phase7_exit_packaging_upgrade_rollback_and_no_unapproved_publish() -> None:
    """F16: install v1, verify integrity, upgrade v2, rehearse rollback; remote publish opt-in only."""
    v1_bytes = b"installer-v1-binary-payload"
    v2_bytes = b"installer-v2-binary-payload"
    v1 = deploy_exporter.build_release_package_manifest(
        target="windows_installer",
        version="2.0.0",
        artifact_bytes=v1_bytes,
        environment_prerequisites=["Docker Desktop", "Windows 11 x64"],
        rollback_plan={"strategy": "uninstall-reinstall", "rehearsed": True},
        signing_secret="release-signing-secret",
    )
    v2 = deploy_exporter.build_release_package_manifest(
        target="windows_installer",
        version="2.1.0",
        artifact_bytes=v2_bytes,
        environment_prerequisites=["Docker Desktop", "Windows 11 x64"],
        rollback_plan={"strategy": "revert-to-v1", "rehearsed": True},
        signing_secret="release-signing-secret",
    )
    assert v1["remote_publish_allowed"] is False
    assert deploy_exporter.verify_release_package_manifest(
        v1, artifact_bytes=v1_bytes, signing_secret="release-signing-secret"
    )["verified"] is True
    assert deploy_exporter.verify_release_package_manifest(
        v1, artifact_bytes=b"tampered", signing_secret="release-signing-secret"
    )["verified"] is False

    rehearsal = deploy_exporter.rehearse_install_upgrade_rollback(
        v1_manifest=v1,
        v2_manifest=v2,
        workflow_verifier=lambda m: {"passed": m["version"] in {"2.0.0", "2.1.0"}},
        rollback_rehearsed=True,
    )
    assert rehearsal["v1_passed"] is True
    assert rehearsal["v2_passed"] is True
    assert rehearsal["rollback_allowed"] is True
    assert rehearsal["unapproved_remote_publish_blocked"] is True


def test_phase7_exit_maintenance_sanitized_disposable_repro_and_spend_guard(tmp_path: Path) -> None:
    """F17: sanitized report, disposable reproduction, unreproduced stays open, spend & schedule gated."""
    issue = maintenance_intake.intake_sanitized_issue_report(
        project_id="proj-dispatch",
        release_version="2.0.0",
        summary="Retry fails when operator@example.com submits job",
        steps_to_reproduce=["Submit dispatch form twice"],
        reporter_payload={"api_key": "sk-secret-12345678", "browser": "Chromium"},
    )
    assert "sk-secret-12345678" not in str(issue)
    assert "operator@example.com" not in issue["summary"]
    assert issue["metadata"]["api_key"] == "[REDACTED]"

    ws_src = workspace.MissionWorkspace.create_from_files(
        {"app.py": "def run():\n    return 'v1-bug'\n"},
        workspace_id="ws-maint-src",
        root=tmp_path,
    )

    # Unreproduced issue remains OPEN with no change order suggested
    unrepro = maintenance_intake.reproduce_issue_on_disposable_copy(
        issue_report=issue,
        source_ws=ws_src,
        release_commit=ws_src.base_commit,
        repro_runner=lambda _ws: {"reproduced": False},
        root=tmp_path,
    )
    assert unrepro["status"] == "open"
    assert unrepro["change_order"] is None

    # Reproduced issue creates failing case + change order without mutating source_ws
    repro = maintenance_intake.reproduce_issue_on_disposable_copy(
        issue_report=issue,
        source_ws=ws_src,
        release_commit=ws_src.base_commit,
        repro_runner=lambda ws: {
            "reproduced": (ws.workspace_dir / "app.py").is_file(),
            "failing_case": {"input": "retry-twice", "expected": 1, "actual": 2},
        },
        root=tmp_path,
    )
    assert repro["status"] == "reproduced"
    assert repro["change_order"] is not None
    assert repro["independent_verification_required"] is True
    assert repro["disposable_workspace_id"] != ws_src.workspace_id

    # Schedule refused until manual path works; zero unapproved background spend; stop switch works
    with pytest.raises(ValueError):
        maintenance_intake.ReadOnlyMaintenanceSchedule(
            project_id="proj-dispatch", cron="0 * * * *", manual_path_verified=False
        )
    sched = maintenance_intake.ReadOnlyMaintenanceSchedule(
        project_id="proj-dispatch",
        cron="0 * * * *",
        manual_path_verified=True,
        max_background_spend_usd=0.0,
    )
    assert sched.can_spend(0.05) is False
    assert sched.record_run(cost_usd=0.05)["executed"] is False
    assert sched.record_run(cost_usd=0.0)["executed"] is True
    sched.trigger_stop()
    assert sched.record_run(cost_usd=0.0)["executed"] is False


def test_phase7_exit_starter_kits_validated_and_independent(tmp_path: Path) -> None:
    """F18: two projects built from one starter kit remain independent and stripped of secrets."""
    kits = starter_kits.list_validated_starter_kits(root=tmp_path)
    kit_ids = {k["kit_id"] for k in kits}
    assert {"kit-dispatch-form", "kit-reporting-cli"} <= kit_ids

    dirty_kit = {
        **kits[0],
        "project_id": "secret-proj",
        "client_name": "Acme Corp",
        "files": {
            **kits[0]["files"],
            "config.ts": 'export const API_KEY = "sk-live-secret-987654";\n',
        },
    }
    stripped = starter_kits.strip_project_specific_data(dirty_kit)
    assert "project_id" not in stripped and "client_name" not in stripped
    assert "sk-live-secret-987654" not in stripped["files"]["config.ts"]

    ws1 = starter_kits.instantiate_project_from_kit(
        kits[0], project_id="clean-proj-1", workspace_id="ws-kit-1", root=tmp_path
    )
    ws2 = starter_kits.instantiate_project_from_kit(
        kits[0], project_id="clean-proj-2", workspace_id="ws-kit-2", root=tmp_path
    )
    ws1.write_files({"custom.txt": "only-in-1\n"}, message="edit 1")
    assert not (ws2.workspace_dir / "custom.txt").exists()
    assert ws1.metadata["project_id"] == "clean-proj-1"
    assert ws2.metadata["project_id"] == "clean-proj-2"
