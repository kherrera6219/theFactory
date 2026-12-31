"""API Gateway proxy router for Pillar 1 local Git bindings/push and Pillar 2 Sprints & Merge Queue."""

from __future__ import annotations

import sys
from typing import Any, cast

from fastapi import APIRouter, Body, Header, Query
from pydantic import BaseModel, Field

from ..proxy_helpers import (
    call_proxy_get_with_identity,
    call_proxy_patch_with_identity,
    call_proxy_post_with_identity,
)

_EMPTY_BODY = Body(default=None)

# Seconds. Git work copies whole repositories, and a merge re-runs the project's checks.
_PLAN_TIMEOUT_SECONDS = 30.0
_GIT_TIMEOUT_SECONDS = 90.0
# Below Mission Control's 280 s proxy limit, so the operator sees the real result.
_MERGE_TIMEOUT_SECONDS = 270.0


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


class RepoBindingProxyBody(BaseModel):
    binding_id: str | None = None
    mirror_rel_path: str
    display_path: str = ""
    display_name: str | None = None
    default_branch: str = "main"
    dirty_tree_detected: bool = False
    subdirectory: str = "/"


class PushLocalBranchProxyBody(BaseModel):
    branch_name: str | None = None
    force_update: bool = False


class SprintCreateProxyBody(BaseModel):
    title: str = Field(min_length=1, max_length=240)
    epic_prompt: str = Field(default="", max_length=10000)
    tickets: list[dict[str, Any]] | None = None
    default_language: str = "python"
    base_branch: str = "main"
    base_commit: str | None = None
    budget_cap_usd: float | None = None
    auto_enqueue_merge: bool = False
    build_tier: str = "full_v1"


class SprintApproveSowProxyBody(BaseModel):
    unpriced_ack: bool = False
    dispatch_wave: bool = True


class SprintItemPatchProxyBody(BaseModel):
    column_state: str
    approval_receipt: dict[str, Any] | None = None
    blocker_reason: str | None = None
    clear_blocker: bool = False


class MergeQueueEnqueueProxyBody(BaseModel):
    mission_id: str
    sprint_id: str | None = None
    sprint_item_id: str | None = None
    target_branch: str | None = None
    approval_receipt: dict[str, Any] | None = None
    process_now: bool = False


async def get_project_repo_binding(
    project_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    """Fetch the active local Git mirror binding for *project_id*."""
    gw = _gw()
    gw._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="observe")
    return cast(
        dict[str, Any],
        await call_proxy_get_with_identity(
            gw, f"/internal/projects/{safe_pid}/repo-binding", extra_headers=headers
        ),
    )


async def upsert_project_repo_binding(
    project_id: str,
    payload: RepoBindingProxyBody,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    """Bind or update a bare local Git repository mirror for *project_id*."""
    gw = _gw()
    gw._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="mutate")
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gw,
            f"/internal/projects/{safe_pid}/repo-binding",
            json_body=payload.model_dump(),
            timeout=_GIT_TIMEOUT_SECONDS,
            extra_headers=headers,
        ),
    )


async def sync_project_repo_binding(
    project_id: str,
    payload: dict[str, Any] | None = _EMPTY_BODY,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    """Run incremental bare-mirror fetch and delta workspace re-indexing for *project_id*."""
    gw = _gw()
    gw._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="mutate")
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gw,
            f"/internal/projects/{safe_pid}/repo-binding/sync",
            json_body=payload or {},
            timeout=_GIT_TIMEOUT_SECONDS,
            extra_headers=headers,
        ),
    )


async def push_mission_local_branch(
    mission_id: str,
    payload: PushLocalBranchProxyBody | None = _EMPTY_BODY,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    """Validate completion gates and push verified `factory/<slug>` branch into the bound mirror."""
    gw = _gw()
    gw._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_mid = gw._validate_path_identifier(mission_id, "mission_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="mutate")
    body = payload.model_dump(exclude_none=True) if payload is not None else {}
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gw,
            f"/missions/{safe_mid}/push-local-branch",
            json_body=body,
            timeout=_GIT_TIMEOUT_SECONDS,
            extra_headers=headers,
        ),
    )


async def list_project_sprints(
    project_id: str,
    status: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=50, ge=1, le=200),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    """List multi-mission Sprints for *project_id*."""
    gw = _gw()
    gw._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    params: dict[str, Any] = {"limit": limit}
    if status:
        params["status"] = status
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="observe")
    return cast(
        list[dict[str, Any]],
        await call_proxy_get_with_identity(
            gw, f"/internal/projects/{safe_pid}/sprints", params=params, extra_headers=headers
        ),
    )


async def create_project_sprint(
    project_id: str,
    payload: SprintCreateProxyBody,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    """Plan and quote a multi-mission Sprint (`AGENT-02-CEO` + `AGENT-01-PM`)."""
    gw = _gw()
    gw._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="mutate")
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gw,
            f"/internal/projects/{safe_pid}/sprints",
            json_body=payload.model_dump(exclude_none=True),
            timeout=_PLAN_TIMEOUT_SECONDS,
            extra_headers=headers,
        ),
    )


async def get_project_sprint_board(
    project_id: str,
    sprint_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    """Reconcile and return the 6-column Sprint Board snapshot for *sprint_id*."""
    gw = _gw()
    gw._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    safe_sid = gw._validate_path_identifier(sprint_id, "sprint_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="observe")
    return cast(
        dict[str, Any],
        await call_proxy_get_with_identity(
            gw, f"/internal/projects/{safe_pid}/sprints/{safe_sid}", extra_headers=headers
        ),
    )


async def approve_project_sprint_sow(
    project_id: str,
    sprint_id: str,
    payload: SprintApproveSowProxyBody | None = _EMPTY_BODY,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    """Approve Sprint SOW tickets and optionally dispatch the first ready wave."""
    gw = _gw()
    gw._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    safe_sid = gw._validate_path_identifier(sprint_id, "sprint_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="mutate")
    body = payload.model_dump() if payload is not None else {}
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gw,
            f"/internal/projects/{safe_pid}/sprints/{safe_sid}/approve-sow",
            json_body=body,
            timeout=_GIT_TIMEOUT_SECONDS,
            extra_headers=headers,
        ),
    )


async def dispatch_project_sprint_wave(
    project_id: str,
    sprint_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    """Dispatch the next ready wave of single-specialist worktree missions."""
    gw = _gw()
    gw._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    safe_sid = gw._validate_path_identifier(sprint_id, "sprint_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="mutate")
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gw,
            f"/internal/projects/{safe_pid}/sprints/{safe_sid}/dispatch",
            timeout=_GIT_TIMEOUT_SECONDS,
            extra_headers=headers,
        ),
    )


async def patch_project_sprint_item(
    project_id: str,
    sprint_id: str,
    sprint_item_id: str,
    payload: SprintItemPatchProxyBody,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    """Transition a Sprint Board ticket across Kanban columns."""
    gw = _gw()
    gw._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    safe_sid = gw._validate_path_identifier(sprint_id, "sprint_id")
    safe_iid = gw._validate_path_identifier(sprint_item_id, "sprint_item_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="mutate")
    return cast(
        dict[str, Any],
        await call_proxy_patch_with_identity(
            gw,
            f"/internal/projects/{safe_pid}/sprints/{safe_sid}/items/{safe_iid}",
            json_body=payload.model_dump(exclude_none=True),
            extra_headers=headers,
        ),
    )


async def list_project_merge_queue(
    project_id: str,
    status: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=100, ge=1, le=300),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    """List Merge Queue entries for *project_id*."""
    gw = _gw()
    gw._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    params: dict[str, Any] = {"limit": limit}
    if status:
        params["status"] = status
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="observe")
    return cast(
        list[dict[str, Any]],
        await call_proxy_get_with_identity(
            gw, f"/internal/projects/{safe_pid}/merge-queue", params=params, extra_headers=headers
        ),
    )


async def enqueue_project_merge_queue(
    project_id: str,
    payload: MergeQueueEnqueueProxyBody,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    """Enqueue a verified mission branch into the `AGENT-07-VC` Merge Queue."""
    gw = _gw()
    gw._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="mutate")
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gw,
            f"/internal/projects/{safe_pid}/merge-queue",
            json_body=payload.model_dump(exclude_none=True),
            timeout=_PLAN_TIMEOUT_SECONDS,
            extra_headers=headers,
        ),
    )


async def process_next_project_merge_queue(
    project_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    """Execute Automated Rebase + Preservation-Gate verification on the queue head."""
    gw = _gw()
    gw._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="mutate")
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gw,
            f"/internal/projects/{safe_pid}/merge-queue/process-next",
            timeout=_MERGE_TIMEOUT_SECONDS,
            extra_headers=headers,
        ),
    )


async def resolve_merge_queue_conflict(
    project_id: str,
    queue_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    """Spawn a single-specialist `DEBUG_REPAIR` mission for an escalated Merge Queue item."""
    gw = _gw()
    gw._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    safe_qid = gw._validate_path_identifier(queue_id, "queue_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="mutate")
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gw,
            f"/internal/projects/{safe_pid}/merge-queue/{safe_qid}/resolve-conflict",
            timeout=_GIT_TIMEOUT_SECONDS,
            extra_headers=headers,
        ),
    )


def build_sprints_router() -> APIRouter:
    """Construct the API Gateway sub-router for local Git binding, Sprint Boards, and Merge Queue."""
    router = APIRouter(tags=["missions"])
    router.get("/v1/projects/{project_id}/repo-binding")(get_project_repo_binding)
    router.post("/v1/projects/{project_id}/repo-binding")(upsert_project_repo_binding)
    router.post("/v1/projects/{project_id}/repo-binding/sync")(sync_project_repo_binding)
    router.post("/v1/missions/{mission_id}/push-local-branch")(push_mission_local_branch)
    router.get("/v1/projects/{project_id}/sprints")(list_project_sprints)
    router.post("/v1/projects/{project_id}/sprints", status_code=201)(create_project_sprint)
    router.get("/v1/projects/{project_id}/sprints/{sprint_id}")(get_project_sprint_board)
    router.post("/v1/projects/{project_id}/sprints/{sprint_id}/approve-sow")(
        approve_project_sprint_sow
    )
    router.post("/v1/projects/{project_id}/sprints/{sprint_id}/dispatch")(
        dispatch_project_sprint_wave
    )
    router.patch("/v1/projects/{project_id}/sprints/{sprint_id}/items/{sprint_item_id}")(
        patch_project_sprint_item
    )
    router.get("/v1/projects/{project_id}/merge-queue")(list_project_merge_queue)
    router.post("/v1/projects/{project_id}/merge-queue")(enqueue_project_merge_queue)
    router.post("/v1/projects/{project_id}/merge-queue/process-next")(
        process_next_project_merge_queue
    )
    router.post("/v1/projects/{project_id}/merge-queue/{queue_id}/resolve-conflict")(
        resolve_merge_queue_conflict
    )
    return router
