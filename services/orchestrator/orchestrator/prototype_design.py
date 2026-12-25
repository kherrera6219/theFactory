"""Prototype design contracts, viewports, screen states, and per-view approval (Phase 5 · F07)."""

from __future__ import annotations

import copy
import uuid
from datetime import UTC, datetime
from typing import Any

from .sow_estimator import estimate_mission_cost

PROTOTYPE_REVISION_SCHEMA_VERSION = "prototype_revision.v1"

DEFAULT_VIEWPORTS: tuple[dict[str, Any], ...] = (
    {"id": "desktop", "label": "Desktop", "width": 1280, "height": 800},
    {"id": "mobile", "label": "Mobile", "width": 390, "height": 844},
)

REQUIRED_SCREEN_STATES: tuple[str, ...] = ("empty", "loading", "error", "success")
ALLOWED_VIEW_DECISIONS = frozenset({"pending", "approved", "rejected"})


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def estimate_prototype_cost(
    *,
    view_count: int = 2,
    provider: str = "gemini",
    model: str = "gemini-4-tiered",
) -> dict[str, Any]:
    """Quote a separately priced prototype design pass before full build."""
    count = max(1, int(view_count or 2))
    base = estimate_mission_cost(
        mission_type="PROTOTYPE",
        complexity="low" if count <= 2 else "medium",
        provider=provider,
        model=model,
        deliverable_count=count,
    )
    return {
        **base,
        "separately_priced": True,
        "prototype_only": True,
        "view_count": count,
        "estimated_minutes_low": min(5, int(base.get("estimated_minutes_low") or 2)),
        "estimated_minutes_high": min(15, int(base.get("estimated_minutes_high") or 6)),
    }


def _normalize_view(raw: dict[str, Any], default_states: tuple[str, ...]) -> dict[str, Any]:
    view_id = str(raw.get("view_id") or raw.get("id") or f"view-{uuid.uuid4().hex[:6]}").strip()
    raw_states = raw.get("states")
    states_raw: dict[str, Any] = raw_states if isinstance(raw_states, dict) else {}
    states: dict[str, dict[str, Any]] = {}
    for state_name in default_states:
        state_val = states_raw.get(state_name)
        if isinstance(state_val, dict):
            states[state_name] = dict(state_val)
        else:
            states[state_name] = {
                "rendered": True,
                "summary": f"{view_id} ({state_name} state)",
            }
    status = str(raw.get("approval_status") or "pending").strip().lower()
    if status not in ALLOWED_VIEW_DECISIONS:
        status = "pending"
    return {
        "view_id": view_id,
        "kind": str(raw.get("kind") or "panel").strip(),
        "title": str(raw.get("title") or view_id).strip(),
        "states": states,
        "component_references": list(raw.get("component_references") or []),
        "approval_status": status,
        "comments": list(raw.get("comments") or []),
    }


def create_prototype_revision(
    *,
    project_id: str,
    revision: str,
    title: str,
    design_tokens: dict[str, Any] | None = None,
    sample_data: dict[str, Any] | list[Any] | None = None,
    views: list[dict[str, Any]] | None = None,
    component_references: list[str] | None = None,
    viewports: list[dict[str, Any]] | None = None,
    provider: str = "gemini",
    model: str = "gemini-4-tiered",
) -> dict[str, Any]:
    """Build a versioned prototype artifact with browser form + list views at two viewports."""
    raw_views = (
        list(views)
        if isinstance(views, list) and views
        else [
            {
                "view_id": "dispatch-form",
                "kind": "form",
                "title": "Primary Form View",
                "component_references": list(component_references or ["FormCard", "SubmitButton"]),
            },
            {
                "view_id": "dispatch-list",
                "kind": "list",
                "title": "Items List View",
                "component_references": list(component_references or ["DataTable", "PriorityBadge"]),
            },
        ]
    )
    normalized_views = [_normalize_view(v, REQUIRED_SCREEN_STATES) for v in raw_views if isinstance(v, dict)]
    used_viewports = (
        [dict(vp) for vp in viewports if isinstance(vp, dict)]
        if isinstance(viewports, list) and viewports
        else [dict(vp) for vp in DEFAULT_VIEWPORTS]
    )
    quote = estimate_prototype_cost(
        view_count=len(normalized_views),
        provider=provider,
        model=model,
    )
    return {
        "schema_version": PROTOTYPE_REVISION_SCHEMA_VERSION,
        "prototype_id": f"proto-{uuid.uuid4().hex[:12]}",
        "project_id": str(project_id),
        "revision": str(revision or "proto-v1"),
        "title": str(title or "UI Prototype").strip(),
        "design_tokens": dict(design_tokens or {"accent": "#2563eb", "radius": "8px"}),
        "sample_data": copy.deepcopy(sample_data if sample_data is not None else {"records": []}),
        "viewports": used_viewports,
        "required_states": list(REQUIRED_SCREEN_STATES),
        "views": normalized_views,
        "component_references": list(component_references or []),
        "cost_estimate": quote,
        "visual_signoff_separate": True,
        "created_at": _utc_now(),
        "updated_at": _utc_now(),
    }


def review_prototype_view(
    prototype: dict[str, Any],
    view_id: str,
    *,
    decision: str,
    comment: str | None = None,
    reviewer: str = "operator",
) -> dict[str, Any]:
    """Approve or reject a single prototype view without altering behavioral results."""
    clean_decision = str(decision or "").strip().lower()
    if clean_decision not in {"approved", "rejected"}:
        raise ValueError(f"Unsupported prototype view decision: {decision!r}")
    updated = copy.deepcopy(prototype)
    matched = False
    for view in updated.get("views") or []:
        if str(view.get("view_id") or "") == str(view_id):
            matched = True
            view["approval_status"] = clean_decision
            if comment and str(comment).strip():
                view.setdefault("comments", []).append(
                    {
                        "reviewer": str(reviewer or "operator"),
                        "decision": clean_decision,
                        "text": str(comment).strip(),
                        "ts": _utc_now(),
                    }
                )
    if not matched:
        raise KeyError(f"Unknown prototype view_id: {view_id!r}")
    updated["updated_at"] = _utc_now()
    return updated


def is_prototype_approved(prototype: dict[str, Any]) -> bool:
    """Return True iff the prototype has at least one view and all views are approved."""
    views = prototype.get("views") or []
    return bool(views) and all(str(v.get("approval_status") or "") == "approved" for v in views)


__all__ = [
    "DEFAULT_VIEWPORTS",
    "PROTOTYPE_REVISION_SCHEMA_VERSION",
    "REQUIRED_SCREEN_STATES",
    "create_prototype_revision",
    "estimate_prototype_cost",
    "is_prototype_approved",
    "review_prototype_view",
]
