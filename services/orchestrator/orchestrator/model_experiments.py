"""Holdout model experiment evaluation, opt-in ranking, and dual-candidate trials (Phase 8 · F19, F20)."""

from __future__ import annotations

import copy
import math
import statistics
import uuid
from datetime import UTC, datetime
from typing import Any


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _filter_comparable_observations(
    observations: list[dict[str, Any]],
    allowed_providers: set[str] | list[str] | None,
) -> tuple[list[dict[str, Any]], int, int]:
    allowed_set = (
        {str(p).strip().lower() for p in allowed_providers if str(p or "").strip()}
        if allowed_providers is not None
        else None
    )
    excluded_by_policy_count = 0
    buckets: dict[tuple[str, str, float], dict[str, dict[str, Any]]] = {}
    non_comparable_count = 0

    for obs in observations:
        prov = str(obs.get("provider") or "").strip().lower()
        if allowed_set is not None and prov not in allowed_set:
            excluded_by_policy_count += 1
            continue
        task_id = str(obs.get("task_id") or "").strip()
        snap = str(obs.get("project_snapshot") or "").strip()
        budget = obs.get("budget_cap_usd")
        model = str(obs.get("model") or "").strip()
        if not task_id or not snap or budget is None or not model:
            non_comparable_count += 1
            continue
        key = (task_id, snap, round(float(budget), 4))
        buckets.setdefault(key, {})[model] = obs

    comparable_obs: list[dict[str, Any]] = []
    for bucket_models in buckets.values():
        if len(bucket_models) < 2:
            non_comparable_count += len(bucket_models)
            continue
        comparable_obs.extend(bucket_models.values())
    return comparable_obs, excluded_by_policy_count, non_comparable_count


def _wilson_score_interval(
    successes: int, n: int, z: float = 1.96
) -> tuple[float, float, float]:
    """Compute Wilson score confidence interval (low, high, half_width)."""
    if n <= 0:
        return 0.0, 1.0, 0.5
    p = max(0.0, min(1.0, successes / n))
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n)) / denom
    low = max(0.0, round(center - half, 4))
    high = min(1.0, round(center + half, 4))
    return low, high, round(half, 4)


def _exact_binomial_two_sided_p(k: int, n: int) -> float:
    """Exact two-sided binomial p-value for H0: p = 0.5 (used by McNemar test)."""
    if n <= 0:
        return 1.0
    tail_k = min(k, n - k)
    tail_prob = sum(math.comb(n, i) for i in range(tail_k + 1)) / (2.0**n)
    return min(1.0, round(2.0 * tail_prob, 6))


def _paired_significance_check(
    best_runs: list[dict[str, Any]],
    rival_runs: list[dict[str, Any]],
    *,
    objective: str,
) -> dict[str, Any]:
    """Run paired McNemar pass/fail test + paired objective consistency check."""
    def _key(obs: dict[str, Any]) -> tuple[str, str, float]:
        return (
            str(obs.get("task_id") or "").strip(),
            str(obs.get("project_snapshot") or "").strip(),
            round(float(obs.get("budget_cap_usd") or 0.0), 4),
        )

    best_map = {_key(r): r for r in best_runs}
    rival_map = {_key(r): r for r in rival_runs}
    shared_keys = sorted(set(best_map) & set(rival_map))
    best_only_pass = 0
    rival_only_pass = 0
    obj_wins = 0
    obj_losses = 0
    metric_key = "duration_ms" if objective == "latency" else "cost_usd"
    for k in shared_keys:
        b_obs, r_obs = best_map[k], rival_map[k]
        b_pass, r_pass = bool(b_obs.get("verified_passed")), bool(r_obs.get("verified_passed"))
        if b_pass and not r_pass:
            best_only_pass += 1
        elif r_pass and not b_pass:
            rival_only_pass += 1
        b_val = float(b_obs.get(metric_key) or 0.0)
        r_val = float(r_obs.get(metric_key) or 0.0)
        if b_val < r_val:
            obj_wins += 1
        elif b_val > r_val:
            obj_losses += 1
    discordant = best_only_pass + rival_only_pass
    mcnemar_p = _exact_binomial_two_sided_p(best_only_pass, discordant)
    compared = obj_wins + obj_losses
    win_rate = round(obj_wins / compared, 4) if compared > 0 else 0.5
    return {
        "paired_tasks": len(shared_keys),
        "best_only_pass": best_only_pass,
        "rival_only_pass": rival_only_pass,
        "mcnemar_p_value": mcnemar_p,
        "objective_win_rate": win_rate,
        "quality_regression": bool(rival_only_pass > best_only_pass and mcnemar_p < 0.05),
    }


def _summarize_model_runs(
    model: str,
    runs: list[dict[str, Any]],
    *,
    quality_floor: float,
    min_samples: int,
) -> dict[str, Any]:
    n = len(runs)
    verified_count = sum(1 for r in runs if bool(r.get("verified_passed")))
    success_rate = round(verified_count / n, 4) if n else 0.0
    total_cost = round(sum(float(r.get("cost_usd") or 0.0) for r in runs), 6)
    cost_per_verified = round(total_cost / verified_count, 6) if verified_count else None
    latencies = [float(r.get("duration_ms") or 0.0) for r in runs]
    median_latency = round(statistics.median(latencies), 2) if latencies else 0.0
    ci_low, ci_high, uncertainty = _wilson_score_interval(verified_count, n)

    suppressed_reason = ""
    if n < max(1, int(min_samples)):
        suppressed_reason = "thin_sample_suppressed"
    elif success_rate < quality_floor:
        suppressed_reason = "below_quality_floor"

    return {
        "model": model,
        "provider": str(runs[0].get("provider") or ""),
        "sample_size": n,
        "verified_success_rate": success_rate,
        "cost_per_verified_outcome": cost_per_verified,
        "median_latency_ms": median_latency,
        "confidence_interval": [ci_low, ci_high],
        "uncertainty_margin": uncertainty,
        "suppressed": bool(suppressed_reason),
        "suppressed_reason": suppressed_reason,
    }


def _objective_score(item: dict[str, Any], objective: str) -> float:
    if objective == "latency":
        return float(item.get("median_latency_ms") or 1e9)
    cpv = item.get("cost_per_verified_outcome")
    return float(cpv) if cpv is not None else 1e9


def _select_recommended_model(
    eligible: list[dict[str, Any]],
    model_summaries: list[dict[str, Any]],
    by_model: dict[str, list[dict[str, Any]]],
    *,
    objective: str,
    default_model: str | None,
) -> tuple[str | None, str, dict[str, Any] | None]:
    if not eligible:
        return None, "insufficient_evidence", None
    eligible.sort(key=lambda item: _objective_score(item, objective))
    best = eligible[0]
    best_score = _objective_score(best, objective)
    paired_sig: dict[str, Any] | None = None
    if len(eligible) >= 2:
        second = eligible[1]
        second_score = _objective_score(second, objective)
        if abs(second_score - best_score) / max(abs(best_score), 1e-6) <= 0.02:
            best["suppressed_reason"] = "tie_within_margin"
            return None, "tie", None
        paired_sig = _paired_significance_check(
            by_model.get(str(best["model"]), []),
            by_model.get(str(second["model"]), []),
            objective=objective,
        )
        if paired_sig["quality_regression"]:
            best["suppressed_reason"] = "paired_quality_regression"
            return None, "quality_regression", paired_sig
        if paired_sig["paired_tasks"] > 0 and paired_sig["objective_win_rate"] <= 0.5:
            best["suppressed_reason"] = "inconclusive_paired_diff"
            return None, "tie", paired_sig
    if default_model:
        default_entry = next((m for m in model_summaries if m["model"] == default_model), None)
        if default_entry and not default_entry["suppressed"]:
            if best_score >= _objective_score(default_entry, objective):
                return None, "keep_default", paired_sig
    return str(best["model"]), "adopted", paired_sig


def evaluate_holdout_experiments(
    observations: list[dict[str, Any]],
    *,
    quality_floor: float = 0.8,
    objective: str = "cost_per_verified",
    allowed_providers: set[str] | list[str] | None = None,
    min_samples: int = 5,
    default_model: str | None = None,
) -> dict[str, Any]:
    """Evaluate paired holdout runs; filter disallowed providers, suppress ties/thin samples, keep manual control (F19)."""
    effective_min_samples = max(1, int(min_samples))
    comparable_obs, excluded_by_policy_count, non_comparable_count = (
        _filter_comparable_observations(observations, allowed_providers)
    )
    by_model: dict[str, list[dict[str, Any]]] = {}
    for obs in comparable_obs:
        by_model.setdefault(str(obs["model"]), []).append(obs)

    model_summaries = [
        _summarize_model_runs(
            model,
            runs,
            quality_floor=quality_floor,
            min_samples=effective_min_samples,
        )
        for model, runs in sorted(by_model.items())
    ]
    eligible = [entry for entry in model_summaries if not entry["suppressed"]]
    recommended_model, recommendation_status, paired_significance = _select_recommended_model(
        eligible,
        model_summaries,
        by_model,
        objective=objective,
        default_model=default_model,
    )

    return {
        "schema_version": "holdout_evaluation.v2",
        "quality_floor": quality_floor,
        "min_samples": effective_min_samples,
        "objective": objective,
        "excluded_by_policy_count": excluded_by_policy_count,
        "non_comparable_count": non_comparable_count,
        "recommendation_status": recommendation_status,
        "recommended_model": recommended_model,
        "paired_significance": paired_significance,
        "manual_selection_retained": True,
        "models": model_summaries,
        "evaluated_at": _utc_now(),
    }


def run_dual_candidate_experiment(
    *,
    base_revision: str,
    candidate_a: dict[str, Any],
    candidate_b: dict[str, Any],
    combined_budget_cap_usd: float,
    test_suite_runner: Any,
) -> dict[str, Any]:
    """Evaluate two independent candidate revisions from the same base under a shared budget cap (F20)."""
    base_a = str(candidate_a.get("base_revision") or "")
    base_b = str(candidate_b.get("base_revision") or "")
    if base_a != base_revision or base_b != base_revision:
        raise ValueError("Both candidates must derive from the exact same base_revision.")

    combined_cost = round(
        float(candidate_a.get("cost_usd") or 0.0) + float(candidate_b.get("cost_usd") or 0.0),
        4,
    )
    if combined_cost > float(combined_budget_cap_usd):
        raise ValueError(
            f"Combined candidate cost ${combined_cost:.2f} exceeds combined_budget_cap_usd ${combined_budget_cap_usd:.2f}."
        )

    res_a = dict(test_suite_runner(copy.deepcopy(candidate_a)))
    res_b = dict(test_suite_runner(copy.deepcopy(candidate_b)))

    return {
        "schema_version": "dual_candidate_experiment.v1",
        "experiment_id": f"exp-{uuid.uuid4().hex[:12]}",
        "base_revision": base_revision,
        "combined_budget_cap_usd": combined_budget_cap_usd,
        "combined_cost_usd": combined_cost,
        "auto_merge_allowed": False,
        "selected_candidate": None,
        "candidates": {
            "candidate_a": {
                **candidate_a,
                "test_result": res_a,
                "passed": bool(res_a.get("passed")),
            },
            "candidate_b": {
                **candidate_b,
                "test_result": res_b,
                "passed": bool(res_b.get("passed")),
            },
        },
        "created_at": _utc_now(),
    }


def select_candidate_revision(
    experiment: dict[str, Any],
    choice: str,
) -> dict[str, Any]:
    """Promote one verified candidate or neither; refuse auto-merge or failed candidates."""
    clean = str(choice or "").strip().lower()
    if clean not in {"candidate_a", "candidate_b", "neither"}:
        raise ValueError("Choice must be 'candidate_a', 'candidate_b', or 'neither' (no auto-merge).")
    updated = copy.deepcopy(experiment)
    if clean == "neither":
        updated["selected_candidate"] = "neither"
        updated["promoted"] = False
        return updated

    cand = (updated.get("candidates") or {}).get(clean)
    if not isinstance(cand, dict) or not cand.get("passed"):
        raise ValueError(f"Cannot promote {clean!r}: identical test verification did not pass.")
    updated["selected_candidate"] = clean
    updated["promoted"] = True
    return updated


__all__ = [
    "evaluate_holdout_experiments",
    "run_dual_candidate_experiment",
    "select_candidate_revision",
]
