"""Sanitized maintenance issue intake, disposable reproduction, and spend-capped read-only schedules (Phase 7 · F17)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from shared_runtime.pii_guard import redact_pii

from .sow_estimator import estimate_mission_cost
from .workspace import MissionWorkspace


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def intake_sanitized_issue_report(
    *,
    project_id: str,
    release_version: str,
    summary: str,
    steps_to_reproduce: list[str],
    reporter_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Scrub PII/secrets before storing a customer issue against an exact release."""
    sanitized_summary = redact_pii(str(summary or ""))[0]
    sanitized_steps = [redact_pii(str(s or ""))[0] for s in steps_to_reproduce if str(s or "").strip()]
    extra: dict[str, str] = {}
    if isinstance(reporter_payload, dict):
        for k, v in reporter_payload.items():
            lowered = str(k).lower()
            if any(tok in lowered for tok in ("token", "secret", "password", "api_key", "email")):
                extra[str(k)] = "[REDACTED]"
            else:
                extra[str(k)] = redact_pii(str(v or ""))[0]

    return {
        "schema_version": "maintenance_issue_report.v1",
        "issue_id": f"iss-{uuid.uuid4().hex[:12]}",
        "project_id": str(project_id),
        "release_version": str(release_version),
        "summary": sanitized_summary,
        "steps_to_reproduce": sanitized_steps,
        "metadata": extra,
        "status": "open",
        "created_at": _utc_now(),
    }


def reproduce_issue_on_disposable_copy(
    *,
    issue_report: dict[str, Any],
    source_ws: MissionWorkspace,
    release_commit: str,
    repro_runner: Any,
    root: Path | None = None,
) -> dict[str, Any]:
    """Attempt reproduction on a brand-new disposable workspace; leave unreproduced issues open."""
    disposable_ws = MissionWorkspace.restore_version_to_new_workspace(
        source_ws,
        target_commit=release_commit,
        root=root,
        display_name=f"repro-{issue_report.get('issue_id', 'issue')}",
    )
    outcome = dict(repro_runner(disposable_ws))
    reproduced = bool(outcome.get("reproduced", False))
    if not reproduced:
        return {
            "issue_id": issue_report.get("issue_id"),
            "project_id": issue_report.get("project_id"),
            "release_version": issue_report.get("release_version"),
            "disposable_workspace_id": disposable_ws.workspace_id,
            "status": "open",
            "reproduced": False,
            "failing_case": None,
            "change_order": None,
        }

    estimate = estimate_mission_cost(
        mission_type="BUG_FIX",
        complexity="low",
        provider="gemini",
        model="gemini-4-tiered",
        deliverable_count=1,
    )
    return {
        "issue_id": issue_report.get("issue_id"),
        "project_id": issue_report.get("project_id"),
        "release_version": issue_report.get("release_version"),
        "disposable_workspace_id": disposable_ws.workspace_id,
        "status": "reproduced",
        "reproduced": True,
        "failing_case": outcome.get("failing_case"),
        "change_order": {
            "title": f"Fix {issue_report.get('issue_id')}: {issue_report.get('summary', '')[:80]}",
            "release_version": issue_report.get("release_version"),
            "cost_estimate": estimate,
        },
        "independent_verification_required": True,
    }


class ReadOnlyMaintenanceSchedule:
    """Explicitly gated read-only maintenance schedule with stop switch and spend ceiling."""

    def __init__(
        self,
        *,
        project_id: str,
        cron: str,
        manual_path_verified: bool,
        max_background_spend_usd: float = 0.0,
    ) -> None:
        if not manual_path_verified:
            raise ValueError("Manual reproduction path must work before activating a schedule.")
        self.project_id = project_id
        self.cron = cron
        self.read_only = True
        self.active = True
        self.max_background_spend_usd = max(0.0, float(max_background_spend_usd or 0.0))
        self.spent_usd = 0.0

    def trigger_stop(self) -> None:
        self.active = False

    def can_spend(self, amount_usd: float) -> bool:
        if not self.active:
            return False
        if amount_usd <= 0.0:
            return True
        return (self.spent_usd + amount_usd) <= self.max_background_spend_usd

    def record_run(self, *, cost_usd: float = 0.0) -> dict[str, Any]:
        if not self.active:
            return {"executed": False, "reason": "stopped"}
        if not self.can_spend(cost_usd):
            return {"executed": False, "reason": "spend_cap_exceeded"}
        self.spent_usd = round(self.spent_usd + max(0.0, float(cost_usd)), 6)
        return {"executed": True, "read_only": True, "spent_usd": self.spent_usd}


__all__ = [
    "ReadOnlyMaintenanceSchedule",
    "intake_sanitized_issue_report",
    "reproduce_issue_on_disposable_copy",
]
