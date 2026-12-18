"""Phase 5 verification: prototype approval (F07) and workflow replay (F08)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services" / "orchestrator"))

from orchestrator import prototype_design, workflow_replay  # noqa: E402


def test_prototype_revision_pricing_viewports_states_and_per_view_approval() -> None:
    """Separately priced prototype provides form + list, 2 viewports, 4 states, per-view decisions."""
    proto = prototype_design.create_prototype_revision(
        project_id="proj-dispatch",
        revision="proto-r1",
        title="Dispatch Board Prototype",
        design_tokens={"accent": "#0ea5e9", "font": "Inter"},
        sample_data={"jobs": [{"id": 1, "address": "100 Main St"}]},
    )
    assert proto["cost_estimate"]["separately_priced"] is True
    assert len(proto["viewports"]) == 2
    assert len(proto["views"]) == 2
    assert {v["kind"] for v in proto["views"]} == {"form", "list"}
    for view in proto["views"]:
        assert set(view["states"].keys()) == {"empty", "loading", "error", "success"}

    # Approve form, reject list -> not overall approved yet
    step1 = prototype_design.review_prototype_view(
        proto, "dispatch-form", decision="approved", comment="Layout clear on desktop and mobile"
    )
    step2 = prototype_design.review_prototype_view(
        step1, "dispatch-list", decision="rejected", comment="Need wider status column"
    )
    assert prototype_design.is_prototype_approved(step2) is False

    # Re-approve list
    step3 = prototype_design.review_prototype_view(step2, "dispatch-list", decision="approved")
    assert prototype_design.is_prototype_approved(step3) is True


def test_phase5_exit_retry_duplicate_same_address_priority_badge_and_mock_honesty() -> None:
    """Covers ALL Phase 5 exit scenarios:
    - retry after signal loss showing Success twice while storing duplicate jobs FAILS
    - new distinct job at the same address PASSES
    - visual priority-badge change keeps semantic workflow PASSING (visual signoff separate)
    - mock backend cannot be represented as a real integration
    - sensitive fields omitted at capture, deletion purges steps, unconsented blocked, remap confirmed
    """
    # 1. Consent required + sensitive fields omitted at capture
    with pytest.raises(PermissionError):
        workflow_replay.record_sample_workflow(
            project_id="proj-dispatch",
            workflow_name="dispatch-create",
            steps=[],
            expected_outcomes={},
            fixture_identity="fix-1",
            consent_granted=False,
        )

    # 2. Mock backend cannot claim real integration
    with pytest.raises(ValueError):
        workflow_replay.record_sample_workflow(
            project_id="proj-dispatch",
            workflow_name="dispatch-create",
            steps=[],
            expected_outcomes={},
            fixture_identity="fix-1",
            consent_granted=True,
            backend_mode="mock",
            claimed_real_integration=True,
        )

    rec = workflow_replay.record_sample_workflow(
        project_id="proj-dispatch",
        workflow_name="dispatch-create-retry",
        steps=[
            {
                "action": "fill",
                "target": {"role": "textbox", "label": "Service Address"},
                "value": "42 Oak Ave",
            },
            {
                "action": "fill",
                "field": "api_token",
                "target": {"role": "textbox", "label": "API Token"},
                "value": "super-secret-value-999",
            },
            {"action": "click", "target": {"role": "button", "label": "Save Job"}},
        ],
        expected_outcomes={
            "ui_text_contains": "Success",
            "unique_by": ["client_request_id"],
        },
        fixture_identity="dispatch-fixture-v1",
        consent_granted=True,
        backend_mode="fixture",
    )
    assert rec["steps"][1]["value"] == "[OMITTED_AT_CAPTURE]"
    assert rec["real_integration_verified"] is False

    # 3. Retry after signal loss shows "Success" twice AND stored duplicate records -> MUST FAIL!
    dup_replay = workflow_replay.replay_workflow(
        rec,
        execution_result={
            "backend_mode": "fixture",
            "ui_text": "Success! Success!",
            "stored_records": [
                {"job_id": "j-1", "client_request_id": "req-100", "address": "42 Oak Ave"},
                {"job_id": "j-2", "client_request_id": "req-100", "address": "42 Oak Ave"},
            ],
        },
    )
    assert dup_replay["passed"] is False
    assert "duplicate_record_detected" in dup_replay["reason"]

    # 4. A new distinct job at the SAME address must PASS!
    new_at_same_addr = workflow_replay.replay_workflow(
        rec,
        execution_result={
            "backend_mode": "fixture",
            "ui_text": "Success",
            "stored_records": [
                {"job_id": "j-1", "client_request_id": "req-100", "address": "42 Oak Ave"},
                {"job_id": "j-2", "client_request_id": "req-101", "address": "42 Oak Ave"},
            ],
        },
    )
    assert new_at_same_addr["passed"] is True

    # 5. Later priority-badge visual change passes original workflow (with matching controls)
    badge_change_replay = workflow_replay.replay_workflow(
        rec,
        execution_result={
            "backend_mode": "fixture",
            "ui_text": "Success · Priority Badge: URGENT",
            "stored_records": [
                {"job_id": "j-3", "client_request_id": "req-102", "address": "42 Oak Ave"},
            ],
        },
        available_controls=[
            {"role": "textbox", "label": "Service Address"},
            {"role": "textbox", "label": "API Token"},
            {"role": "button", "label": "Save Job"},
            {"role": "badge", "label": "Priority Badge"},
        ],
    )
    assert badge_change_replay["passed"] is True
    assert badge_change_replay["visual_signoff_separate"] is True

    # 6. Mock backend cannot claim real integration at replay time either
    mock_liar = workflow_replay.replay_workflow(
        rec,
        execution_result={
            "backend_mode": "mock",
            "claimed_real_integration": True,
            "ui_text": "Success",
            "stored_records": [],
        },
    )
    assert mock_liar["passed"] is False
    assert mock_liar["real_integration_verified"] is False

    # 7. Missing/ambiguous control blocks until operator confirms remap
    drift = workflow_replay.replay_workflow(
        rec,
        execution_result={"ui_text": "Success", "stored_records": []},
        available_controls=[{"role": "button", "label": "Different Button"}],
        remap_confirmed=False,
    )
    assert drift["status"] == "needs_remap_confirmation"
    assert drift["passed"] is False

    # 8. Browser preview scope isolates untrusted code from privileged Electron
    cap = workflow_replay.classify_browser_preview_capability(
        language="python", has_html_entry=False
    )
    assert cap["scope"] == "static_preview_only"
    assert cap["electron_sandbox_isolated"] is True

    # 9. Deletion purges stored steps and prevents future replay
    purged = workflow_replay.delete_workflow_recording(rec)
    assert purged["deleted"] is True and purged["steps"] == []
    assert workflow_replay.replay_workflow(purged, execution_result={"ui_text": "Success"})["status"] == "deleted"
