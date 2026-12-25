"""Workflow recording, PII-safe redaction, selector drift checks, and fixture replay (Phase 5 · F08)."""

from __future__ import annotations

import copy
import uuid
from datetime import UTC, datetime
from typing import Any

WORKFLOW_RECORDING_SCHEMA_VERSION = "workflow_recording.v1"

SENSITIVE_FIELD_TOKENS: tuple[str, ...] = (
    "password",
    "passcode",
    "token",
    "secret",
    "api_key",
    "apikey",
    "ssn",
    "credit_card",
    "card_number",
    "cvv",
    "authorization",
    "cookie",
)

_BROWSER_LANGUAGES = frozenset({"javascript", "typescript", "html"})


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _is_sensitive_name(name: str) -> bool:
    lowered = str(name or "").strip().lower().replace("-", "_")
    return any(tok in lowered for tok in SENSITIVE_FIELD_TOKENS)


def classify_browser_preview_capability(
    *,
    language: str,
    has_html_entry: bool,
    real_browser_available: bool = False,
    jsdom_available: bool = True,
) -> dict[str, Any]:
    """Classify sandbox browser verification without embedding untrusted code in Electron."""
    lang = str(language or "").strip().lower()
    if lang not in _BROWSER_LANGUAGES or not has_html_entry:
        return {
            "scope": "static_preview_only",
            "electron_sandbox_isolated": True,
            "interactive_supported": False,
            "reason": f"Language {lang or 'unknown'} without HTML entry receives labeled static preview only.",
        }
    if real_browser_available:
        return {
            "scope": "real_browser_preview",
            "electron_sandbox_isolated": True,
            "interactive_supported": True,
            "reason": "Isolated real-browser sandbox available alongside jsdom smoke checks.",
        }
    if jsdom_available:
        return {
            "scope": "jsdom_smoke",
            "electron_sandbox_isolated": True,
            "interactive_supported": False,
            "reason": "Real-browser runner unavailable; fast jsdom smoke checks keep their own scope.",
        }
    return {
        "scope": "static_preview_only",
        "electron_sandbox_isolated": True,
        "interactive_supported": False,
        "reason": "Browser runners unavailable; labeled static preview only.",
    }


def assert_integration_honesty(
    *,
    backend_mode: str,
    claimed_real_integration: bool,
) -> tuple[bool, str]:
    """Refuse representing a mock backend as a real backend integration."""
    mode = str(backend_mode or "mock").strip().lower()
    if mode in {"mock", "fixture", "stub"} and claimed_real_integration:
        return False, f"Cannot represent backend_mode={mode!r} as a real integration."
    return True, ""


def redact_workflow_step(step: dict[str, Any]) -> dict[str, Any]:
    """Omit sensitive values at capture time while keeping semantic structure intact."""
    cleaned = copy.deepcopy(step)
    target_raw = cleaned.get("target")
    target: dict[str, Any] = target_raw if isinstance(target_raw, dict) else {}
    field_hints = " ".join(
        str(x or "")
        for x in (
            cleaned.get("field"),
            cleaned.get("name"),
            cleaned.get("label"),
            target.get("name"),
            target.get("label"),
            target.get("type"),
        )
    )
    if _is_sensitive_name(field_hints) and "value" in cleaned:
        cleaned["value"] = "[OMITTED_AT_CAPTURE]"
        cleaned["sensitive_omitted"] = True

    if isinstance(cleaned.get("values"), dict):
        redacted_vals: dict[str, Any] = {}
        for k, v in cleaned["values"].items():
            redacted_vals[k] = "[OMITTED_AT_CAPTURE]" if _is_sensitive_name(str(k)) else v
        cleaned["values"] = redacted_vals
    return cleaned


def _redact_evidence(evidence: Any) -> Any:
    if isinstance(evidence, dict):
        out: dict[str, Any] = {}
        for k, v in evidence.items():
            out[k] = "[REDACTED]" if _is_sensitive_name(str(k)) else _redact_evidence(v)
        return out
    if isinstance(evidence, list):
        return [_redact_evidence(item) for item in evidence]
    return evidence


def record_sample_workflow(
    *,
    project_id: str,
    workflow_name: str,
    steps: list[dict[str, Any]],
    expected_outcomes: dict[str, Any],
    fixture_identity: str,
    consent_granted: bool,
    retention_days: int = 30,
    backend_mode: str = "fixture",
    claimed_real_integration: bool = False,
) -> dict[str, Any]:
    """Capture an explicitly consented sample workflow on a disposable preview."""
    if not consent_granted:
        raise PermissionError("Explicit user consent is required to record a sample workflow.")
    honest, reason = assert_integration_honesty(
        backend_mode=backend_mode,
        claimed_real_integration=claimed_real_integration,
    )
    if not honest:
        raise ValueError(reason)

    redacted_steps = [redact_workflow_step(s) for s in steps if isinstance(s, dict)]
    return {
        "schema_version": WORKFLOW_RECORDING_SCHEMA_VERSION,
        "recording_id": f"rec-{uuid.uuid4().hex[:12]}",
        "project_id": str(project_id),
        "workflow_name": str(workflow_name or "workflow").strip(),
        "steps": redacted_steps,
        "expected_outcomes": copy.deepcopy(expected_outcomes),
        "fixture_identity": str(fixture_identity or "default-fixture"),
        "backend_mode": str(backend_mode or "fixture").strip().lower(),
        "real_integration_verified": str(backend_mode or "").strip().lower() == "real",
        "consent_granted": True,
        "retention_days": max(1, int(retention_days or 30)),
        "deleted": False,
        "captured_at": _utc_now(),
    }


def delete_workflow_recording(recording: dict[str, Any]) -> dict[str, Any]:
    """Purge captured workflow steps and evidence while marking deletion explicit."""
    updated = copy.deepcopy(recording)
    updated["deleted"] = True
    updated["steps"] = []
    updated["expected_outcomes"] = {}
    updated["failure_evidence"] = None
    updated["deleted_at"] = _utc_now()
    return updated


def check_selector_remapping(
    recorded_steps: list[dict[str, Any]],
    available_controls: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    """Detect missing or ambiguous semantic controls instead of guessing a silent remap."""
    if available_controls is None:
        return {"requires_confirmation": False, "issues": []}

    issues: list[dict[str, Any]] = []
    for idx, step in enumerate(recorded_steps):
        target = step.get("target")
        if not isinstance(target, dict):
            continue
        role = str(target.get("role") or "").strip().lower()
        label = str(target.get("label") or "").strip().lower()
        if not role and not label:
            continue
        matches = [
            ctrl
            for ctrl in available_controls
            if (not role or str(ctrl.get("role") or "").strip().lower() == role)
            and (not label or str(ctrl.get("label") or "").strip().lower() == label)
        ]
        if len(matches) == 0:
            issues.append(
                {
                    "step_index": idx,
                    "kind": "missing_control",
                    "target": target,
                    "match_count": 0,
                }
            )
        elif len(matches) > 1:
            issues.append(
                {
                    "step_index": idx,
                    "kind": "ambiguous_control",
                    "target": target,
                    "match_count": len(matches),
                }
            )
    return {"requires_confirmation": len(issues) > 0, "issues": issues}


def _check_replay_outcomes(
    outcomes: dict[str, Any],
    execution_result: dict[str, Any],
) -> tuple[list[Any], list[str]]:
    failures: list[str] = []
    required_ui = str(outcomes.get("ui_text_contains") or "").strip()
    ui_text = str(execution_result.get("ui_text") or "")
    if required_ui and required_ui.lower() not in ui_text.lower():
        failures.append(f"Expected UI text {required_ui!r} not observed.")

    stored = list(execution_result.get("stored_records") or [])
    expected_count = outcomes.get("expected_record_count")
    if isinstance(expected_count, int) and len(stored) != expected_count:
        failures.append(f"Stored record count {len(stored)} != expected {expected_count}.")

    unique_fields = outcomes.get("unique_by")
    if isinstance(unique_fields, list) and unique_fields:
        seen: dict[tuple[Any, ...], int] = {}
        for rec in stored:
            if not isinstance(rec, dict):
                continue
            key = tuple(rec.get(str(f)) for f in unique_fields)
            seen[key] = seen.get(key, 0) + 1
        dups = {str(k): cnt for k, cnt in seen.items() if cnt > 1}
        if dups:
            failures.append(f"duplicate_record_detected on {unique_fields}: {dups}")

    if outcomes.get("reject_duplicates_across_all_fields") and len(stored) > 1:
        canonical_rows = [
            tuple(sorted((str(k), repr(v)) for k, v in rec.items()))
            for rec in stored
            if isinstance(rec, dict)
        ]
        if len(set(canonical_rows)) < len(canonical_rows):
            failures.append("duplicate_record_detected in stored fixture records.")

    return stored, failures


def replay_workflow(
    recording: dict[str, Any],
    *,
    execution_result: dict[str, Any],
    available_controls: list[dict[str, Any]] | None = None,
    remap_confirmed: bool = False,
) -> dict[str, Any]:
    """Replay a recorded workflow and check BOTH UI text and persisted fixture data."""
    if recording.get("deleted"):
        return {
            "recording_id": recording.get("recording_id"),
            "status": "deleted",
            "passed": False,
            "reason": "Workflow recording was deleted.",
            "visual_signoff_separate": True,
        }

    remap = check_selector_remapping(recording.get("steps") or [], available_controls)
    if remap["requires_confirmation"] and not remap_confirmed:
        return {
            "recording_id": recording.get("recording_id"),
            "status": "needs_remap_confirmation",
            "passed": False,
            "reason": "Control missing or ambiguous; operator confirmation required to remap.",
            "remap_issues": remap["issues"],
            "visual_signoff_separate": True,
        }

    backend_mode = str(
        execution_result.get("backend_mode") or recording.get("backend_mode") or "mock"
    ).strip().lower()
    claimed_real = bool(execution_result.get("claimed_real_integration", False))
    honest, honesty_err = assert_integration_honesty(
        backend_mode=backend_mode,
        claimed_real_integration=claimed_real,
    )
    if not honest:
        return {
            "recording_id": recording.get("recording_id"),
            "status": "failed",
            "passed": False,
            "reason": honesty_err,
            "backend_mode": backend_mode,
            "real_integration_verified": False,
            "visual_signoff_separate": True,
        }

    outcomes = recording.get("expected_outcomes") or {}
    stored, failures = _check_replay_outcomes(outcomes, execution_result)

    passed = len(failures) == 0
    return {
        "recording_id": recording.get("recording_id"),
        "workflow_name": recording.get("workflow_name"),
        "fixture_identity": recording.get("fixture_identity"),
        "backend_mode": backend_mode,
        "real_integration_verified": backend_mode == "real" and passed,
        "status": "passed" if passed else "failed",
        "passed": passed,
        "reason": "" if passed else "; ".join(failures),
        "failures": failures,
        "failure_evidence": None if passed else _redact_evidence({"stored_records": stored, "failures": failures}),
        "visual_signoff_separate": True,
        "replayed_at": _utc_now(),
    }


__all__ = [
    "SENSITIVE_FIELD_TOKENS",
    "WORKFLOW_RECORDING_SCHEMA_VERSION",
    "assert_integration_honesty",
    "check_selector_remapping",
    "classify_browser_preview_capability",
    "delete_workflow_recording",
    "record_sample_workflow",
    "redact_workflow_step",
    "replay_workflow",
]
