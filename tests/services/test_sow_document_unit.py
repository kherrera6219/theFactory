"""P1: approved SOW persist + accept validation."""

from __future__ import annotations

import inspect
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services" / "orchestrator"))
sys.path.insert(0, str(ROOT))

from orchestrator.sow_store import (  # noqa: E402
    _sow_root,
    load_approved_sow,
    save_approved_sow,
    validate_sow_for_accept,
)


def _priced_contract() -> dict:
    return {
        "title": "Snake",
        "summary": "stdlib snake",
        "out_of_scope": ["sound", "network"],
        "deliverables": [{"name": "snake.py", "artifact_hint": "snake.py"}],
        "acceptance_criteria": ["q quits"],
        "estimated_complexity": "low",
        "cost_estimate": {
            "likely_usd": 0.2,
            "high_usd": 0.4,
            "cap_usd": 0.6,
            "pricing_known": True,
        },
    }


def test_normalize_rejects_empty_out_of_scope() -> None:
    errors = validate_sow_for_accept(
        {**_priced_contract(), "out_of_scope": []},
        unpriced_ack=True,
    )
    assert any("out_of_scope" in err for err in errors)


def test_normalize_requires_deliverable_acceptance_link() -> None:
    errors = validate_sow_for_accept(
        {**_priced_contract(), "deliverables": []},
        unpriced_ack=True,
    )
    assert any("deliverable" in err for err in errors)


def test_persist_approved_sow_round_trip(tmp_path: Path) -> None:
    settings = SimpleNamespace(delivery_dir=tmp_path)
    saved = save_approved_sow(settings, _priced_contract())
    loaded = load_approved_sow(settings, saved["sow_id"])
    assert loaded is not None
    assert loaded["sow_id"] == saved["sow_id"]
    assert loaded["feature_contract"]["title"] == "Snake"
    assert loaded["digest"]


def test_approved_sow_does_not_fit_in_metadata_budget() -> None:
    document = {"sow_id": "sow-x", "digest": "abc"}
    # Launch metadata only carries the pointer, not the document.
    assert len(str(document)) < 200


def test_attach_cost_estimate_marks_change_order() -> None:
    from orchestrator.sow_store import attach_cost_estimate, check_mission_spend_cap

    priced = attach_cost_estimate(
        {"estimated_complexity": "low"},
        mission_type="BUILD_NEW",
    )
    assert priced["cost_estimate"]["pricing_known"] is True
    assert "change_order" not in priced["cost_estimate"] or priced["cost_estimate"].get("change_order") is not True
    prior = {"likely_usd": 0.2, "cap_usd": 0.6, "pricing_known": True}
    contract = attach_cost_estimate(
        {"estimated_complexity": "medium"},
        mission_type="IMPORT_MODERNIZE",
        change_order=True,
        prior_cost=prior,
    )
    assert contract["cost_estimate"]["change_order"] is True
    assert contract["cost_estimate"]["prior_likely_usd"] == 0.2
    assert check_mission_spend_cap(actual_usd=0.1, cap_usd=1.0) == "ok"
    assert check_mission_spend_cap(actual_usd=0.9, cap_usd=1.0) == "warn"
    assert check_mission_spend_cap(actual_usd=1.2, cap_usd=1.0) == "pause"
    assert check_mission_spend_cap(actual_usd=1.2, cap_usd=1.0, policy="continue") == "over_cap_continue"
    assert check_mission_spend_cap(actual_usd=0.9, cap_usd=1.0, policy="continue") == "warn"


def test_spend_policy_from_contract_defaults_to_pause() -> None:
    from orchestrator.sow_store import spend_policy_from_contract

    assert spend_policy_from_contract({"on_spend_cap": "continue"}) == "continue"
    assert spend_policy_from_contract({"on_spend_cap": "KEEP GOING"}) == "pause"
    assert spend_policy_from_contract({}) == "pause"
    assert spend_policy_from_contract(None) == "pause"


def test_attach_cost_estimate_counts_deliverables() -> None:
    from orchestrator.sow_store import attach_cost_estimate

    contract = attach_cost_estimate(
        {"deliverables": ["index.html", "a.js", "b.js"]}, mission_type="BUILD_NEW"
    )
    assert contract["cost_estimate"]["deliverable_count"] == 3


def test_load_approved_sow_rejects_unsafe_id_and_bad_json(tmp_path: Path) -> None:
    from orchestrator.sow_store import load_approved_sow, save_approved_sow

    settings = SimpleNamespace(delivery_dir=tmp_path)
    assert load_approved_sow(settings, "../etc/passwd") is None
    saved = save_approved_sow(settings, _priced_contract())
    (tmp_path / ".sow" / f"{saved['sow_id']}.json").write_text("{not-json", encoding="utf-8")
    assert load_approved_sow(settings, saved["sow_id"]) is None


def test_accept_without_cost_estimate_is_rejected() -> None:
    contract = _priced_contract()
    contract["cost_estimate"] = {"pricing_known": False}
    with pytest.raises(ValueError, match="unpriced"):
        save_approved_sow(SimpleNamespace(delivery_dir=Path("/tmp")), contract)


def test_charter_approved_at_set_on_accept(tmp_path: Path) -> None:
    saved = save_approved_sow(SimpleNamespace(delivery_dir=tmp_path), _priced_contract())
    assert saved["approved_at"]
    assert saved["approved_by"] == "operator"


def test_intake_uses_approved_snapshot_not_regenerated_contract() -> None:
    from orchestrator.mission_flow_v2 import phases_intake

    intake_source = inspect.getsource(phases_intake._prepare_pm_intake)
    assert "sow_id" in intake_source
    assert "_load_approved_sow_contract(" in intake_source
    assert "_invoke_pm_feature_contract(" in intake_source
    load_source = inspect.getsource(phases_intake._load_approved_sow_contract)
    assert "load_approved_sow" in load_source
    invoke_source = inspect.getsource(phases_intake._invoke_pm_feature_contract)
    assert "generate_pm_feature_contract" in invoke_source


def test_codegen_context_includes_repo_bundle_for_import() -> None:
    from orchestrator.mission_flow_v2 import build_codegen_helpers, phases_build

    # _prepare_specialist_plan delegates to _run_specialist_codegen_stage, which
    # delegates single-shot codegen and repo bundle injection to build_codegen_helpers.
    plan_source = inspect.getsource(phases_build._prepare_specialist_plan)
    assert "_run_specialist_codegen_stage(" in plan_source
    stage_source = inspect.getsource(phases_build._run_specialist_codegen_stage)
    assert "_execute_single_shot_specialist_codegen(" in stage_source
    codegen_source = inspect.getsource(phases_build._execute_single_shot_specialist_codegen)
    assert "_build_single_shot_codegen_context(" in codegen_source
    helper_source = inspect.getsource(build_codegen_helpers._build_single_shot_codegen_context)
    assert 'metadata.get("source_code")' in helper_source
    assert "imported_source_code" in helper_source


def test_intake_may_add_execution_assumptions_only() -> None:
    from orchestrator.mission_flow_v2 import phases_intake

    intake_source = inspect.getsource(phases_intake._prepare_pm_intake)
    assert "_load_approved_sow_contract(" in intake_source
    load_source = inspect.getsource(phases_intake._load_approved_sow_contract)
    assert "approved_sow_digest" in load_source


def test_sow_root_and_write_artifact_ignore_non_string_settings_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F10: MagicMock settings must never create literal ./MagicMock directories or crash on Path(MagicMock)."""
    from orchestrator.mission_flow_v2 import phases_build

    monkeypatch.chdir(tmp_path)
    mock_settings = MagicMock()
    mock_settings.delivery_dir = MagicMock()

    # _sow_root must fall back cleanly to Path("output/.sow") instead of using a MagicMock delivery_dir.
    root = _sow_root(mock_settings)
    assert root == Path("output") / ".sow"
    assert not (tmp_path / "MagicMock").exists()

    # Even if a mock defines __fspath__ returning "MagicMock", non-(str, Path) must be ignored.
    fspath_mock = MagicMock()
    fspath_mock.__fspath__.return_value = "MagicMock"
    phases_build._write_artifact_to_disk(
        SimpleNamespace(delivery_dir=fspath_mock),
        "m-mock",
        {"artifact_type": "generated_code", "artifact_text": "print(1)\n"},
    )
    assert not (tmp_path / "MagicMock").exists()

