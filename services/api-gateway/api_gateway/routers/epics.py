"""API Gateway proxy router for Multi-Department Contract-Locked Epics (Pillar 3)."""

from __future__ import annotations

import sys
from typing import Any, cast

from fastapi import APIRouter, Body, Header, HTTPException, Query

from ..proxy_helpers import call_proxy_get_with_identity, call_proxy_post_with_identity
from ..schemas import MissionCreate

_EMPTY_BODY = Body(default=None)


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
    return cast(dict[str, str], fn(x_api_key=x_api_key, authorization=authorization, role=role))


async def list_project_epics(
    project_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    gw = _gw()
    gw._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="read")
    return cast(
        list[dict[str, Any]],
        await call_proxy_get_with_identity(
            gw,
            f"/internal/projects/{safe_pid}/epics",
            params={"limit": limit},
            extra_headers=headers,
        ),
    )


def _collect_epic_scan_fields(payload: dict[str, Any]) -> list[tuple[str, str]]:
    """Collect free-text epic fields that must pass prompt-injection screening."""
    fields: list[tuple[str, str]] = []
    for key in ("title", "prompt"):
        val = str(payload.get(key) or "").strip()
        if len(val) >= 3:
            fields.append((key, val))
    components = payload.get("components")
    if isinstance(components, list):
        for idx, comp in enumerate(components):
            if not isinstance(comp, dict):
                continue
            for key in ("title", "prompt"):
                val = str(comp.get(key) or "").strip()
                if len(val) >= 3:
                    fields.append((f"components[{idx}].{key}", val))
    return fields


async def create_project_epic(
    project_id: str,
    payload: dict[str, Any],
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gw = _gw()
    gw._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    for field_name, field_text in _collect_epic_scan_fields(payload):
        scan = gw._build_prompt_input_scan(MissionCreate(prompt=field_text))
        if gw._should_block_prompt_input_scan(scan):
            raise HTTPException(
                status_code=422,
                detail=(
                    f"epic {field_name} failed prompt-injection validation "
                    f"({scan['max_risk_level']} risk)"
                ),
            )
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="mutate")
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gw,
            f"/internal/projects/{safe_pid}/epics",
            json_body=payload,
            timeout=60.0,
            extra_headers=headers,
        ),
    )


async def get_project_epic(
    project_id: str,
    epic_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gw = _gw()
    gw._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    safe_eid = gw._validate_path_identifier(epic_id, "epic_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="read")
    return cast(
        dict[str, Any],
        await call_proxy_get_with_identity(
            gw,
            f"/internal/projects/{safe_pid}/epics/{safe_eid}",
            extra_headers=headers,
        ),
    )


async def approve_project_epic_rfc(
    project_id: str,
    epic_id: str,
    payload: dict[str, Any] | None = _EMPTY_BODY,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gw = _gw()
    gw._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    safe_eid = gw._validate_path_identifier(epic_id, "epic_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="mutate")
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gw,
            f"/internal/projects/{safe_pid}/epics/{safe_eid}/approve-rfc",
            json_body=payload or {},
            timeout=30.0,
            extra_headers=headers,
        ),
    )


async def review_project_epic_prototype(
    project_id: str,
    epic_id: str,
    payload: dict[str, Any],
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gw = _gw()
    gw._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    safe_eid = gw._validate_path_identifier(epic_id, "epic_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="mutate")
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gw,
            f"/internal/projects/{safe_pid}/epics/{safe_eid}/prototype/review",
            json_body=payload,
            timeout=30.0,
            extra_headers=headers,
        ),
    )


async def amend_project_epic_contract(
    project_id: str,
    epic_id: str,
    payload: dict[str, Any],
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gw = _gw()
    gw._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    safe_eid = gw._validate_path_identifier(epic_id, "epic_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="mutate")
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gw,
            f"/internal/projects/{safe_pid}/epics/{safe_eid}/amend-contract",
            json_body=payload,
            timeout=30.0,
            extra_headers=headers,
        ),
    )


async def verify_project_epic_integration(
    project_id: str,
    epic_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gw = _gw()
    gw._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    safe_eid = gw._validate_path_identifier(epic_id, "epic_id")
    headers = _identity_headers(gw, x_api_key=x_api_key, authorization=authorization, role="mutate")
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gw,
            f"/internal/projects/{safe_pid}/epics/{safe_eid}/verify-integration",
            json_body={},
            timeout=90.0,
            extra_headers=headers,
        ),
    )


def build_epics_router() -> APIRouter:
    """Build API Gateway router for Multi-Department Contract-Locked Epics."""
    router = APIRouter(tags=["missions"])
    router.get("/v1/projects/{project_id}/epics")(list_project_epics)
    router.post("/v1/projects/{project_id}/epics", status_code=201)(create_project_epic)
    router.get("/v1/projects/{project_id}/epics/{epic_id}")(get_project_epic)
    router.post("/v1/projects/{project_id}/epics/{epic_id}/approve-rfc")(approve_project_epic_rfc)
    router.post("/v1/projects/{project_id}/epics/{epic_id}/prototype/review")(
        review_project_epic_prototype
    )
    router.post("/v1/projects/{project_id}/epics/{epic_id}/amend-contract")(
        amend_project_epic_contract
    )
    router.post("/v1/projects/{project_id}/epics/{epic_id}/verify-integration")(
        verify_project_epic_integration
    )
    return router
