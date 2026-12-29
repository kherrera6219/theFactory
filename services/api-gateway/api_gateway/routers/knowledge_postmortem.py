"""API Gateway proxy router for AGENT-06-IS post-mortem draft Knowledge Pack promotion."""

from __future__ import annotations

import sys
from typing import Any

from fastapi import APIRouter, Header, Query
from pydantic import BaseModel, Field

from ..proxy_helpers import call_proxy_get_with_identity


def _gw() -> Any:
    mod = sys.modules.get("api_gateway.main")
    if mod is None:
        import api_gateway.main as mod
    return mod


class PostmortemPromoteBody(BaseModel):
    """Gateway request body for staging a post-mortem draft Knowledge Pack."""

    project_id: str = Field(..., min_length=1, max_length=128)
    candidate_id: str | None = Field(default=None, max_length=128)
    title: str | None = Field(default=None, max_length=200)
    summary: str | None = Field(default=None, max_length=1000)
    language: str = Field(default="general", max_length=32)
    topic: str = Field(default="repair_pattern", max_length=64)
    category: str = Field(default="rqca_verified_repair", max_length=64)
    idempotency_key: str = Field(default="", max_length=256)


async def list_postmortem_candidates_proxy(
    project_id: str = Query(..., min_length=1, max_length=128),
    min_recurrence: int = Query(default=2, ge=1, le=20),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    """Proxy recurring post-mortem candidate discovery for a project."""
    gw = _gw()
    gw._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(project_id, "project_id")
    headers_fn = getattr(gw, "_caller_identity_headers", None)
    headers = (
        headers_fn(x_api_key=x_api_key, authorization=authorization, role="read")
        if callable(headers_fn)
        else {}
    )
    return await call_proxy_get_with_identity(
        gw,
        "/internal/knowledge-packs/postmortem/candidates",
        params={"project_id": safe_pid, "min_recurrence": min_recurrence},
        extra_headers=headers,
    )


async def promote_postmortem_candidate_proxy(
    payload: PostmortemPromoteBody,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    """Proxy 1-click staging of a post-mortem draft Knowledge Pack (`state='staged'`)."""
    gw = _gw()
    gw._require_admin_access(x_api_key=x_api_key, authorization=authorization)
    safe_pid = gw._validate_path_identifier(payload.project_id, "project_id")
    body_dict = payload.model_dump(exclude_unset=True)
    body_dict["project_id"] = safe_pid
    return await gw._proxy_post_internal(
        "/internal/knowledge-packs/postmortem/promote",
        json_body=body_dict,
        timeout=30.0,
        extra_headers=gw._operator_header_from_auth(
            x_api_key=x_api_key, authorization=authorization, role="admin"
        ),
    )


def build_knowledge_postmortem_router() -> APIRouter:
    """Build API Gateway sub-router for post-mortem Knowledge Pack discovery and staging."""
    router = APIRouter()
    router.get("/v1/knowledge-packs/postmortem/candidates")(list_postmortem_candidates_proxy)
    router.post("/v1/knowledge-packs/postmortem/promote")(promote_postmortem_candidate_proxy)
    return router
