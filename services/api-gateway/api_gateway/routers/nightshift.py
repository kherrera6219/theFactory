"""API Gateway router for CFO-capped Night Shift policies and Executive Decision Inbox."""

from __future__ import annotations

import sys
from typing import Any, cast

from fastapi import APIRouter, Header, Query
from pydantic import BaseModel, Field

from ..proxy_helpers import call_proxy_get_with_identity, call_proxy_post_with_identity


def _gw() -> Any:
    mod = sys.modules.get("api_gateway.main")
    if mod is None:
        import api_gateway.main as mod
    return mod


def _identity_headers(
    gw: Any,
    *,
    x_api_key: str | None,
    authorization: str | None,
    role: str,
) -> dict[str, str]:
    fn = getattr(gw, "_caller_identity_headers", None)
    if not callable(fn):
        return {}
    return cast(
        dict[str, str],
        fn(x_api_key=x_api_key, authorization=authorization, role=role),
    )


class NightShiftPolicyBody(BaseModel):
    """Request payload for updating a project's opt-in Night Shift maintenance policy."""

    enabled: bool = False
    manual_path_verified: bool | None = None
    cron_expr: str = Field(default="0 2 * * *", min_length=5, max_length=64)
    timezone: str = Field(default="UTC", min_length=1, max_length=64)
    nightly_cap_usd: float = Field(default=0.5, ge=0.0, le=500.0)
    weekly_cap_usd: float = Field(default=2.5, ge=0.0, le=2500.0)
    routing_mode: str = Field(default="tier4_economy", max_length=32)
    ollama_model: str | None = Field(default=None, max_length=120)
    enabled_jobs: list[str] | None = None
    pause_when_active_missions: bool = True
    emergency_stopped: bool = False


class ProposalApproveBody(BaseModel):
    """Request payload for human CTO approval of a read-only Night Shift proposal."""

    decided_by: str = Field(default="cto-operator", min_length=1, max_length=120)
    target_language: str = Field(default="python", min_length=1, max_length=32)
    spend_cap_usd: float | None = Field(default=None, ge=0.05, le=250.0)
    operator_note: str | None = Field(default=None, max_length=1000)


class ProposalDismissBody(BaseModel):
    """Request payload for dismissing or snoozing a Night Shift proposal."""

    action: str = Field(default="dismissed", pattern="^(dismissed|snoozed)$")
    decided_by: str = Field(default="cto-operator", min_length=1, max_length=120)
    suppress_future_duplicates: bool = True


async def get_project_nightshift_policy(
    project_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    """Proxy GET for a project's Night Shift maintenance policy."""
    gw = _gw()
    gw._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="observe")
    return cast(
        dict[str, Any],
        await call_proxy_get_with_identity(
            gw, f"/internal/projects/{safe_pid}/nightshift-policy", extra_headers=headers
        ),
    )


async def put_project_nightshift_policy(
    project_id: str,
    payload: NightShiftPolicyBody,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    """Proxy PUT for creating or updating a project's Night Shift maintenance policy."""
    gw = _gw()
    gw._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="mutate")
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gw,
            f"/internal/projects/{safe_pid}/nightshift-policy",
            json_body=payload.model_dump(),
            extra_headers=headers,
        ),
    )


async def trigger_project_nightshift_dry_run(
    project_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    """Proxy POST for triggering an immediate read-only Night Shift dry-run sweep."""
    gw = _gw()
    gw._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="mutate")
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gw,
            f"/internal/projects/{safe_pid}/nightshift/trigger-dry-run",
            json_body={},
            timeout=60.0,
            extra_headers=headers,
        ),
    )


async def get_nightshift_inbox(
    project_id: str | None = Query(default=None, max_length=128),
    state: str = Query(default="pending_cto", max_length=40),
    limit: int = Query(default=50, ge=1, le=200),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    """Proxy GET for the Executive Decision Inbox digest and proposal list."""
    gw = _gw()
    gw._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    params: dict[str, Any] = {"state": state, "limit": limit}
    if project_id and project_id.strip():
        params["project_id"] = gw._validate_path_identifier(project_id.strip(), "project_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="observe")
    return cast(
        dict[str, Any],
        await call_proxy_get_with_identity(
            gw, "/internal/nightshift/inbox", params=params, extra_headers=headers
        ),
    )


async def approve_nightshift_proposal(
    proposal_id: str,
    payload: ProposalApproveBody,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    """Proxy POST for CTO approval of a Night Shift proposal into a fix mission."""
    gw = _gw()
    gw._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_id = gw._validate_path_identifier(proposal_id, "proposal_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="mutate")
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gw,
            f"/internal/nightshift/proposals/{safe_id}/approve",
            json_body=payload.model_dump(),
            timeout=30.0,
            extra_headers=headers,
        ),
    )


async def dismiss_nightshift_proposal(
    proposal_id: str,
    payload: ProposalDismissBody,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    """Proxy POST for dismissing or snoozing a Night Shift proposal."""
    gw = _gw()
    gw._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_id = gw._validate_path_identifier(proposal_id, "proposal_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="mutate")
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gw,
            f"/internal/nightshift/proposals/{safe_id}/dismiss",
            json_body=payload.model_dump(),
            extra_headers=headers,
        ),
    )


def build_nightshift_router() -> APIRouter:
    """Construct the ``maintenance``-tagged API Gateway router for Night Shift endpoints."""
    router = APIRouter(tags=["maintenance"])
    router.get("/v1/projects/{project_id}/nightshift-policy")(get_project_nightshift_policy)
    router.put("/v1/projects/{project_id}/nightshift-policy")(put_project_nightshift_policy)
    router.post("/v1/projects/{project_id}/nightshift/trigger-dry-run")(
        trigger_project_nightshift_dry_run
    )
    router.get("/v1/nightshift/inbox")(get_nightshift_inbox)
    router.post("/v1/nightshift/proposals/{proposal_id}/approve")(approve_nightshift_proposal)
    router.post("/v1/nightshift/proposals/{proposal_id}/dismiss")(dismiss_nightshift_proposal)
    return router
