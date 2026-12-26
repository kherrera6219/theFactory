"""Operator maintenance, compliance, audit, and Knowledge Lake pack management proxy router."""

from __future__ import annotations

import inspect
import sys
from typing import Any, cast

from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import Response

from ..proxy_helpers import (
    _acquire_internal_client,
    _internal_get_timeout,
    _merge_extra_headers,
    _raise_for_upstream_get_status,
    _safe_response_json,
)
from ..proxy_helpers import (
    proxy_get_internal as _REAL_PROXY_GET_INTERNAL,
)
from ..schemas import (
    KnowledgePackApproveRequest,
    KnowledgePackPreviewRequest,
    KnowledgePackProcessJobsRequest,
    KnowledgePackPublishRequest,
    KnowledgePackQueryRequest,
    KnowledgePackRevokeRequest,
    KnowledgePackRollbackRequest,
    KnowledgePackStageRequest,
    KnowledgePackUploadRequest,
    TokenRevokeRequest,
)


def _proxy_get_accepts_extra_headers(fn: Any) -> bool:
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False
    return "extra_headers" in params or any(
        param.kind is inspect.Parameter.VAR_KEYWORD for param in params.values()
    )


async def _proxy_get_with_identity(
    gw: Any,
    path: str,
    *,
    params: dict[str, Any] | None,
    extra_headers: dict[str, str],
) -> Any:
    proxy_fn = gw._proxy_get_internal
    if _proxy_get_accepts_extra_headers(proxy_fn):
        return await proxy_fn(path, params=params, extra_headers=extra_headers)
    if proxy_fn is not _REAL_PROXY_GET_INTERNAL:
        return await proxy_fn(path, params=params)
    headers = _merge_extra_headers(gw._require_internal_service_api_key(), extra_headers)
    proxy_timeout = _internal_get_timeout()
    try:
        async with _acquire_internal_client(gw, timeout=proxy_timeout) as (client, is_shared):
            kwargs: dict[str, Any] = {"params": params, "headers": headers}
            if is_shared:
                kwargs["timeout"] = proxy_timeout
            response = await client.get(f"{gw.ORCHESTRATOR_URL}{path}", **kwargs)
    except gw.httpx.TimeoutException as exc:
        gw.LOGGER.warning("orchestrator internal query timed out for %s: %s", path, exc)
        raise HTTPException(status_code=504, detail="orchestrator request timed out") from exc
    except gw.httpx.RequestError as exc:
        gw.LOGGER.warning("orchestrator internal query failed for %s: %s", path, exc)
        raise HTTPException(status_code=502, detail="orchestrator unavailable") from exc
    _raise_for_upstream_get_status(gw, response)
    if hasattr(response, "content") and not response.content:
        return Response(status_code=response.status_code)
    return _safe_response_json(response, path=path)


def _gw() -> Any:
    mod = sys.modules.get("api_gateway.main")
    if mod is None:
        import api_gateway.main as mod
    return mod


async def create_gateway_diagnostics(
    mission_id: str | None = Query(default=None),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gw = _gw()
    gw._require_admin_access(x_api_key=x_api_key, authorization=authorization)
    return cast(
        dict[str, Any],
        await gw._proxy_post_internal(
            "/internal/maintenance/diagnostics", params={"mission_id": mission_id}
        ),
    )


async def trigger_gateway_backup(
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gw = _gw()
    gw._require_admin_access(x_api_key=x_api_key, authorization=authorization)
    return cast(dict[str, Any], await gw._proxy_post_internal("/internal/maintenance/backup"))


async def verify_audit_chain_proxy(
    project_id: str | None = Query(default=None),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gw = _gw()
    gw._require_compliance_read_access(x_api_key=x_api_key, authorization=authorization)
    params: dict[str, Any] = {}
    if isinstance(project_id, str) and project_id.strip():
        params["project_id"] = gw._validate_path_identifier(project_id.strip(), "project_id")
    headers = gw._caller_identity_headers(
        x_api_key=x_api_key, authorization=authorization, role="compliance_auditor"
    )
    return await _proxy_get_with_identity(
        gw, "/v1/audit/verify", params=params or None, extra_headers=headers
    )


async def export_dsar_data_proxy(
    subject_id: str | None = Query(default=None),
    mission_id: str | None = Query(default=None),
    project_id: str | None = Query(default=None),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gw = _gw()
    gw._require_compliance_read_access(x_api_key=x_api_key, authorization=authorization)
    params: dict[str, Any] = {}
    if isinstance(subject_id, str) and subject_id.strip():
        params["subject_id"] = subject_id.strip()[:256]
    if isinstance(mission_id, str) and mission_id.strip():
        params["mission_id"] = gw._validate_path_identifier(mission_id.strip(), "mission_id")
    if isinstance(project_id, str) and project_id.strip():
        params["project_id"] = gw._validate_path_identifier(project_id.strip(), "project_id")
    headers = gw._caller_identity_headers(
        x_api_key=x_api_key, authorization=authorization, role="compliance_auditor"
    )
    return await _proxy_get_with_identity(
        gw, "/v1/compliance/dsar/export", params=params or None, extra_headers=headers
    )


async def revoke_bearer_token_proxy(
    payload: TokenRevokeRequest,
    request: Request,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gw = _gw()
    gw._require_admin_access(x_api_key=x_api_key, authorization=authorization)
    app_state = getattr(getattr(request, "app", None), "state", None)
    redis_client = getattr(app_state, "redis", None) if app_state is not None else None
    try:
        jti_hash = await gw._revoke_token_jti(
            payload.jti,
            expires_in_seconds=payload.expires_in_seconds,
            redis_client=redis_client,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "revoked": True,
        "jti_hash": jti_hash,
        "expires_in_seconds": payload.expires_in_seconds,
    }


async def erase_mission_compliance_proxy(
    mission_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gw = _gw()
    gw._require_admin_access(x_api_key=x_api_key, authorization=authorization)
    safe_mission_id = gw._validate_path_identifier(mission_id, "mission_id")
    return await gw._proxy_delete_internal(
        f"/v1/compliance/missions/{safe_mission_id}",
        extra_headers=gw._operator_header_from_auth(
            x_api_key=x_api_key, authorization=authorization, role="admin"
        ),
    )


async def list_knowledge_packs_proxy(
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gw = _gw()
    gw._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    return await gw._proxy_get_internal("/internal/knowledge-packs")


async def get_knowledge_pack_revisions_proxy(
    pack_name: str,
    scope: str = Query(default="organization"),
    owner: str = Query(default="default"),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gw = _gw()
    gw._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    safe_pack_name = gw._validate_path_identifier(pack_name, "pack_name")
    return await gw._proxy_get_internal(
        f"/internal/knowledge-packs/{safe_pack_name}/revisions",
        params={"scope": scope, "owner": owner},
    )


async def preview_knowledge_pack_proxy(
    payload: KnowledgePackPreviewRequest,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gw = _gw()
    gw._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    return await gw._proxy_post_internal(
        "/internal/knowledge-packs/preview",
        json_body=payload.model_dump(exclude_unset=True),
        timeout=15.0,
    )


async def stage_knowledge_pack_proxy(
    payload: KnowledgePackStageRequest,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gw = _gw()
    gw._require_admin_access(x_api_key=x_api_key, authorization=authorization)
    return await gw._proxy_post_internal(
        "/internal/knowledge-packs/stage",
        json_body=payload.model_dump(exclude_unset=True),
        timeout=30.0,
        extra_headers=gw._operator_header_from_auth(
            x_api_key=x_api_key, authorization=authorization, role="admin"
        ),
    )


async def approve_knowledge_pack_proxy(
    payload: KnowledgePackApproveRequest,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gw = _gw()
    gw._require_admin_access(x_api_key=x_api_key, authorization=authorization)
    return await gw._proxy_post_internal(
        "/internal/knowledge-packs/approve",
        json_body=payload.model_dump(exclude_unset=True),
        timeout=15.0,
        extra_headers=gw._operator_header_from_auth(
            x_api_key=x_api_key, authorization=authorization, role="admin"
        ),
    )


async def publish_knowledge_pack_proxy(
    payload: KnowledgePackPublishRequest,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gw = _gw()
    gw._require_admin_access(x_api_key=x_api_key, authorization=authorization)
    return await gw._proxy_post_internal(
        "/internal/knowledge-packs/publish",
        json_body=payload.model_dump(exclude_unset=True),
        timeout=30.0,
        extra_headers=gw._operator_header_from_auth(
            x_api_key=x_api_key, authorization=authorization, role="admin"
        ),
    )


async def query_knowledge_packs_proxy(
    payload: KnowledgePackQueryRequest,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gw = _gw()
    gw._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    return await gw._proxy_post_internal(
        "/internal/knowledge-packs/query",
        json_body=payload.model_dump(exclude_unset=True),
        timeout=15.0,
    )


async def rollback_knowledge_pack_proxy(
    payload: KnowledgePackRollbackRequest,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gw = _gw()
    gw._require_admin_access(x_api_key=x_api_key, authorization=authorization)
    return await gw._proxy_post_internal(
        "/internal/knowledge-packs/rollback",
        json_body=payload.model_dump(exclude_unset=True),
        timeout=15.0,
        extra_headers=gw._operator_header_from_auth(
            x_api_key=x_api_key, authorization=authorization, role="admin"
        ),
    )


async def revoke_knowledge_pack_proxy(
    payload: KnowledgePackRevokeRequest,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gw = _gw()
    gw._require_admin_access(x_api_key=x_api_key, authorization=authorization)
    return await gw._proxy_post_internal(
        "/internal/knowledge-packs/revoke",
        json_body=payload.model_dump(exclude_unset=True),
        timeout=15.0,
        extra_headers=gw._operator_header_from_auth(
            x_api_key=x_api_key, authorization=authorization, role="admin"
        ),
    )


async def upload_knowledge_pack_proxy(
    payload: KnowledgePackUploadRequest,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gw = _gw()
    gw._require_admin_access(x_api_key=x_api_key, authorization=authorization)
    return await gw._proxy_post_internal(
        "/internal/knowledge-packs/upload",
        json_body=payload.model_dump(exclude_unset=True),
        timeout=60.0,
        extra_headers=gw._operator_header_from_auth(
            x_api_key=x_api_key, authorization=authorization, role="admin"
        ),
    )


async def process_knowledge_pack_jobs_proxy(
    payload: KnowledgePackProcessJobsRequest,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gw = _gw()
    gw._require_admin_access(x_api_key=x_api_key, authorization=authorization)
    return await gw._proxy_post_internal(
        "/internal/knowledge-packs/jobs/process",
        json_body=payload.model_dump(exclude_unset=True),
        timeout=60.0,
        extra_headers=gw._operator_header_from_auth(
            x_api_key=x_api_key, authorization=authorization, role="admin"
        ),
    )


def build_admin_router() -> APIRouter:
    router = APIRouter()
    router.post("/v1/auth/tokens/revoke")(revoke_bearer_token_proxy)
    router.post("/v1/maintenance/diagnostics")(create_gateway_diagnostics)
    router.post("/v1/maintenance/backup")(trigger_gateway_backup)
    router.get("/v1/audit/verify")(verify_audit_chain_proxy)
    router.get("/v1/compliance/dsar/export")(export_dsar_data_proxy)
    router.delete("/v1/compliance/missions/{mission_id}")(erase_mission_compliance_proxy)
    router.get("/v1/knowledge-packs")(list_knowledge_packs_proxy)
    router.get("/v1/knowledge-packs/{pack_name}/revisions")(get_knowledge_pack_revisions_proxy)
    router.post("/v1/knowledge-packs/preview")(preview_knowledge_pack_proxy)
    router.post("/v1/knowledge-packs/stage")(stage_knowledge_pack_proxy)
    router.post("/v1/knowledge-packs/approve")(approve_knowledge_pack_proxy)
    router.post("/v1/knowledge-packs/publish")(publish_knowledge_pack_proxy)
    router.post("/v1/knowledge-packs/query")(query_knowledge_packs_proxy)
    router.post("/v1/knowledge-packs/rollback")(rollback_knowledge_pack_proxy)
    router.post("/v1/knowledge-packs/revoke")(revoke_knowledge_pack_proxy)
    router.post("/v1/knowledge-packs/upload")(upload_knowledge_pack_proxy)
    router.post("/v1/knowledge-packs/jobs/process")(process_knowledge_pack_jobs_proxy)
    return router
