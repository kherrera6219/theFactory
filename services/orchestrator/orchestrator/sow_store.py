"""Persist approved SOW snapshots outside the 4096-byte launch metadata bag."""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .sow_estimator import estimate_change_order, estimate_mission_cost


def _sow_root(settings: Any) -> Path:
    raw_dir = getattr(settings, "delivery_dir", None)
    if isinstance(raw_dir, (str, Path)) and str(raw_dir).strip():
        base_dir = Path(raw_dir)
    else:
        base_dir = Path("output")
    root = base_dir / ".sow"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _safe_sow_path(settings: Any, sow_id: str) -> Path | None:
    """Return a SOW path only when it stays inside the SOW root.

    ``sow_id`` is caller-supplied. Allow only ``[A-Za-z0-9_-]``, then
    normalize and require the resolved path to be a child of the root.
    """
    raw = str(sow_id)
    safe = "".join(ch for ch in raw if ch.isalnum() or ch in {"-", "_"})
    if not safe or safe != raw:
        return None
    root = os.path.abspath(str(_sow_root(settings)))
    fullpath = os.path.normpath(os.path.join(root, f"{safe}.json"))
    if not fullpath.startswith(root + os.sep):
        return None
    return Path(fullpath)


class StaleBaseError(ValueError):
    """Raised when a change-order diff is requested against an outdated SOW digest."""

    def __init__(
        self,
        message: str = "Change order base SOW is stale; recompute diff from current base.",
        *,
        expected_digest: str = "",
        actual_digest: str = "",
    ) -> None:
        super().__init__(message)
        self.expected_digest = expected_digest
        self.actual_digest = actual_digest


def _norm_criteria_list(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for item in raw:
        text = (
            str(item).strip()
            if not isinstance(item, dict)
            else str(item.get("text") or item.get("title") or item.get("criterion") or "").strip()
        )
        if text and text not in out:
            out.append(text)
    return out


def compute_change_order_diff(
    base_contract: dict[str, Any],
    proposed_contract: dict[str, Any],
    *,
    base_digest: str | None = None,
    current_base_digest: str | None = None,
    static_analysis_complete: bool = True,
    impacted_files: list[str] | None = None,
    impacted_screens: list[str] | None = None,
    proposed_checks: list[str] | None = None,
    active_decisions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compute a structured SOW change-order diff and reject stale bases (F06)."""
    actual_base_digest = str(current_base_digest or sow_digest(base_contract)).strip()
    if base_digest and str(base_digest).strip() != actual_base_digest:
        raise StaleBaseError(
            f"Stale base SOW digest {base_digest!r} != current {actual_base_digest!r}; reload and recompute.",
            expected_digest=actual_base_digest,
            actual_digest=str(base_digest).strip(),
        )

    base_criteria = _norm_criteria_list(base_contract.get("acceptance_criteria"))
    proposed_criteria = _norm_criteria_list(proposed_contract.get("acceptance_criteria"))
    base_set = set(base_criteria)
    proposed_set = set(proposed_criteria)

    added_criteria = [c for c in proposed_criteria if c not in base_set]
    removed_criteria = [c for c in base_criteria if c not in proposed_set]
    retained_criteria = [c for c in proposed_criteria if c in base_set]

    base_deliv = set(_norm_criteria_list(base_contract.get("deliverables")))
    prop_deliv = set(_norm_criteria_list(proposed_contract.get("deliverables")))
    changed_tokens = {
        tok
        for item in (base_deliv ^ prop_deliv) | set(added_criteria) | set(removed_criteria)
        for tok in item.lower().replace("/", " ").split()
        if len(tok) >= 4
    }
    affected_criteria = [
        c
        for c in retained_criteria
        if any(tok in c.lower() for tok in changed_tokens)
    ]

    raw_base_est = base_contract.get("cost_estimate")
    base_est: dict[str, Any] = raw_base_est if isinstance(raw_base_est, dict) else {}
    raw_prop_est = proposed_contract.get("cost_estimate")
    prop_est: dict[str, Any] = raw_prop_est if isinstance(raw_prop_est, dict) else {}
    spend_delta_usd: float | None = None
    if (
        base_est.get("pricing_known")
        and prop_est.get("pricing_known")
        and base_est.get("likely_usd") is not None
        and prop_est.get("likely_usd") is not None
    ):
        spend_delta_usd = round(
            float(prop_est["likely_usd"]) - float(base_est["likely_usd"]), 4
        )

    files_list = [str(f).strip() for f in (impacted_files or []) if str(f or "").strip()]
    if not files_list and isinstance(proposed_contract.get("slices"), list):
        for sl in proposed_contract["slices"]:
            if isinstance(sl, dict):
                for fp in sl.get("files") or []:
                    s = str(fp or "").strip()
                    if s and s not in files_list:
                        files_list.append(s)

    screens_list = [str(s).strip() for s in (impacted_screens or []) if str(s or "").strip()]
    checks_list = [str(c).strip() for c in (proposed_checks or []) if str(c or "").strip()]
    if not checks_list:
        checks_list = ["baseline_preservation_gate", "runtime_qc"]
        if added_criteria or affected_criteria:
            checks_list.append("acceptance_integration_tests")

    from .project_bus import check_decision_conflicts

    conflicts = check_decision_conflicts(proposed_contract, list(active_decisions or []))

    return {
        "schema_version": "change_order_diff.v1",
        "base_digest": actual_base_digest,
        "proposed_digest": sow_digest(proposed_contract),
        "added_criteria": added_criteria,
        "removed_criteria": removed_criteria,
        "retained_criteria": retained_criteria,
        "affected_criteria": affected_criteria,
        "impacted_files": files_list,
        "impacted_screens": screens_list,
        "spend_delta_usd": spend_delta_usd,
        "proposed_checks": checks_list,
        "impact_certainty": "verified" if static_analysis_complete else "uncertain",
        "uncertainty_note": (
            ""
            if static_analysis_complete
            else "Static analysis was incomplete; inferred impacted files and checks are uncertain."
        ),
        "decision_conflicts": conflicts,
    }


def sow_digest(document: dict[str, Any]) -> str:
    payload = json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def validate_sow_for_accept(
    feature_contract: dict[str, Any],
    *,
    unpriced_ack: bool = False,
) -> list[str]:
    """Return error strings. Empty list means the SOW may be accepted."""
    errors: list[str] = []
    out_of_scope = feature_contract.get("out_of_scope") or []
    if not any(str(item).strip() for item in out_of_scope):
        errors.append("out_of_scope is required")
    deliverables = feature_contract.get("deliverables") or []
    if not any(str(item).strip() if not isinstance(item, dict) else str(item.get("name") or "").strip() for item in deliverables):
        errors.append("at least one deliverable is required")
    raw_estimate = feature_contract.get("cost_estimate")
    estimate: dict[str, Any] = raw_estimate if isinstance(raw_estimate, dict) else {}
    if not estimate.get("pricing_known") and not unpriced_ack:
        errors.append("cost_estimate is missing or unpriced; pass unpriced_ack to proceed anyway")
    return errors


def attach_cost_estimate(
    feature_contract: dict[str, Any],
    *,
    mission_type: str,
    provider: str | None = None,
    model: str | None = None,
    change_order: bool = False,
    prior_cost: dict[str, Any] | None = None,
    base_contract: dict[str, Any] | None = None,
    base_digest: str | None = None,
    static_analysis_complete: bool = True,
    impacted_files: list[str] | None = None,
    impacted_screens: list[str] | None = None,
    active_decisions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    contract = dict(feature_contract)
    resolved_type = mission_type or str(contract.get("engagement_type") or "BUILD_NEW")
    complexity = str(contract.get("estimated_complexity") or "medium")
    resolved_provider = str(provider or contract.get("model_provider") or "gemini")
    resolved_model = str(model or contract.get("model") or "gemini-4-tiered")
    deliverables = contract.get("deliverables")
    deliverable_count = len(deliverables) if isinstance(deliverables, list) and deliverables else 1
    if change_order:
        estimate = estimate_change_order(
            prior=prior_cost,
            mission_type=resolved_type,
            complexity=complexity,
            provider=resolved_provider,
            model=resolved_model,
            deliverable_count=deliverable_count,
        )
    else:
        estimate = estimate_mission_cost(
            mission_type=resolved_type,
            complexity=complexity,
            provider=resolved_provider,
            model=resolved_model,
            deliverable_count=deliverable_count,
        )
    contract["engagement_type"] = str(resolved_type)
    contract["cost_estimate"] = estimate
    contract["timeline"] = {
        "estimated_minutes_low": estimate["estimated_minutes_low"],
        "estimated_minutes_high": estimate["estimated_minutes_high"],
    }
    if change_order and isinstance(base_contract, dict):
        contract["change_order_diff"] = compute_change_order_diff(
            base_contract,
            contract,
            base_digest=base_digest,
            static_analysis_complete=static_analysis_complete,
            impacted_files=impacted_files,
            impacted_screens=impacted_screens,
            active_decisions=active_decisions,
        )
    return contract


def save_approved_sow(
    settings: Any,
    feature_contract: dict[str, Any],
    *,
    approved_by: str = "operator",
    unpriced_ack: bool = False,
) -> dict[str, Any]:
    errors = validate_sow_for_accept(feature_contract, unpriced_ack=unpriced_ack)
    if errors:
        raise ValueError("; ".join(errors))
    sow_id = f"sow-{uuid.uuid4()}"
    document: dict[str, Any] = {
        "sow_id": sow_id,
        "feature_contract": feature_contract,
        "approved_at": datetime.now(UTC).isoformat(),
        "approved_by": approved_by,
        "digest": "",
    }
    document["digest"] = sow_digest(feature_contract)
    path = _safe_sow_path(settings, sow_id)
    if path is None:
        raise ValueError("refusing to write sow outside the sow root")
    path.write_text(json.dumps(document, indent=2), encoding="utf-8")
    return document


SPEND_POLICY_PAUSE = "pause"
SPEND_POLICY_CONTINUE = "continue"
SPEND_POLICIES = frozenset({SPEND_POLICY_PAUSE, SPEND_POLICY_CONTINUE})


def spend_policy_from_contract(feature_contract: Any) -> str:
    """The SOW's "if spend passes the cap" choice: stop and ask (default) or keep going."""
    if isinstance(feature_contract, dict):
        policy = str(feature_contract.get("on_spend_cap") or "").strip().lower()
        if policy in SPEND_POLICIES:
            return policy
    return SPEND_POLICY_PAUSE


def check_mission_spend_cap(
    *,
    actual_usd: float | None,
    cap_usd: float | None,
    warn_ratio: float = 0.8,
    policy: str = SPEND_POLICY_PAUSE,
    strict: bool = False,
) -> str:
    """Return ``ok``, ``warn``, ``pause`` or ``over_cap_continue``. Pure.

    ``over_cap_continue`` is a passed cap on a SOW whose operator chose "keep
    going": recorded and shown, but it does not stop the mission. When
    ``strict=True`` and a cap is configured with unavailable actual spend
    (``actual_usd is None``), fail closed to ``pause`` unless the policy is
    ``continue``.
    """
    if cap_usd is None:
        return "ok"
    if actual_usd is None:
        if strict:
            return "over_cap_continue" if policy == SPEND_POLICY_CONTINUE else "pause"
        return "ok"
    if actual_usd >= cap_usd:
        return "over_cap_continue" if policy == SPEND_POLICY_CONTINUE else "pause"
    if actual_usd >= cap_usd * warn_ratio:
        return "warn"
    return "ok"


def load_approved_sow(settings: Any, sow_id: str) -> dict[str, Any] | None:
    path = _safe_sow_path(settings, sow_id)
    if path is None or not path.is_file():
        return None
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return loaded if isinstance(loaded, dict) else None
