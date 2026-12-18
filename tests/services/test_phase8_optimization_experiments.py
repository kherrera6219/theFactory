"""Phase 8 verification: holdout model experiments (F19) and dual-candidate alternatives (F20)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services" / "orchestrator"))

from orchestrator import model_experiments  # noqa: E402


def test_holdout_evaluation_policy_filter_comparability_ties_and_floor() -> None:
    """F19: excludes disallowed providers BEFORE ranking, labels non-comparable runs, suppresses thin/ties."""
    observations = []
    for i in range(1, 5):
        snap = f"snap-{i}"
        observations.extend(
            [
                {
                    "task_id": f"task-{i}",
                    "project_snapshot": snap,
                    "budget_cap_usd": 1.0,
                    "model": "gemini-4-tiered",
                    "provider": "gemini",
                    "verified_passed": True,
                    "cost_usd": 0.12,
                    "duration_ms": 900,
                },
                {
                    "task_id": f"task-{i}",
                    "project_snapshot": snap,
                    "budget_cap_usd": 1.0,
                    "model": "gpt-6.1-terrea",
                    "provider": "openai",
                    "verified_passed": True,
                    "cost_usd": 0.25,
                    "duration_ms": 1100,
                },
                # Disallowed provider even if cheapest — must be excluded before ranking
                {
                    "task_id": f"task-{i}",
                    "project_snapshot": snap,
                    "budget_cap_usd": 1.0,
                    "model": "claude-opus-5-5",
                    "provider": "anthropic",
                    "verified_passed": True,
                    "cost_usd": 0.02,
                    "duration_ms": 600,
                },
            ]
        )
    # Non-comparable unpaired observation
    observations.append(
        {
            "task_id": "unpaired-only",
            "project_snapshot": "snap-x",
            "budget_cap_usd": 1.0,
            "model": "gemini-4-tiered",
            "provider": "gemini",
            "verified_passed": True,
            "cost_usd": 0.05,
            "duration_ms": 300,
        }
    )

    res = model_experiments.evaluate_holdout_experiments(
        observations,
        quality_floor=0.8,
        objective="cost_per_verified",
        allowed_providers=["gemini", "openai"],
        min_samples=3,
        default_model="gpt-6.1-terrea",
    )
    assert res["excluded_by_policy_count"] == 4
    assert res["non_comparable_count"] == 1
    assert "claude-opus-5-5" not in {m["model"] for m in res["models"]}
    assert res["recommendation_status"] == "adopted"
    assert res["recommended_model"] == "gemini-4-tiered"
    assert res["manual_selection_retained"] is True

    # Ties suppress auto-adoption
    tied = model_experiments.evaluate_holdout_experiments(
        [
            {"task_id": f"t-{i}", "project_snapshot": "s", "budget_cap_usd": 1.0, "model": m, "provider": "gemini", "verified_passed": True, "cost_usd": 0.20, "duration_ms": 500}
            for i in range(4)
            for m in ("m-a", "m-b")
        ],
        min_samples=3,
    )
    assert tied["recommendation_status"] == "tie"
    assert tied["recommended_model"] is None


def test_dual_candidate_experiment_shared_budget_no_automerge_and_verified_promotion() -> None:
    """F20: same base, bounded combined cap, identical test suite, promotes only verified A/B/neither."""
    # Budget overrun blocked
    with pytest.raises(ValueError):
        model_experiments.run_dual_candidate_experiment(
            base_revision="rev-base-1",
            candidate_a={"base_revision": "rev-base-1", "cost_usd": 0.7, "patch": "A"},
            candidate_b={"base_revision": "rev-base-1", "cost_usd": 0.6, "patch": "B"},
            combined_budget_cap_usd=1.0,
            test_suite_runner=lambda _c: {"passed": True},
        )

    exp = model_experiments.run_dual_candidate_experiment(
        base_revision="rev-base-1",
        candidate_a={"base_revision": "rev-base-1", "cost_usd": 0.4, "patch": "A"},
        candidate_b={"base_revision": "rev-base-1", "cost_usd": 0.5, "patch": "B"},
        combined_budget_cap_usd=1.0,
        test_suite_runner=lambda c: {"passed": c["patch"] == "A"},
    )
    assert exp["auto_merge_allowed"] is False

    # Cannot merge both or promote failing candidate_b
    with pytest.raises(ValueError):
        model_experiments.select_candidate_revision(exp, "both")
    with pytest.raises(ValueError):
        model_experiments.select_candidate_revision(exp, "candidate_b")

    chosen = model_experiments.select_candidate_revision(exp, "candidate_a")
    assert chosen["selected_candidate"] == "candidate_a"
    assert chosen["promoted"] is True

    neither = model_experiments.select_candidate_revision(exp, "neither")
    assert neither["selected_candidate"] == "neither"
    assert neither["promoted"] is False
