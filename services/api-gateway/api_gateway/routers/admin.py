"""Operator maintenance, compliance, audit, and Knowledge Lake pack management proxy router."""

from __future__ import annotations

import sys
from typing import Any, cast

from fastapi import APIRouter, Header, Query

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
)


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
    gw._require_admin_access(x_api_key=x_api_key, authorization=authorization)
    params: dict[str, Any] = {}
    if isinstance(project_id, str) and project_id.strip():
        params["project_id"] = gw._validate_path_identifier(project_id.strip(), "project_id")
    return await gw._proxy_get_internal("/v1/audit/verify", params=params or None)


async def export_dsar_data_proxy(
    subject_id: str | None = Query(default=None),
    mission_id: str | None = Query(default=None),
    project_id: str | None = Query(default=None),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gw = _gw()
    gw._require_admin_access(x_api_key=x_api_key, authorization=authorization)
    params: dict[str, Any] = {}
    if isinstance(subject_id, str) and subject_id.strip():
        params["subject_id"] = subject_id.strip()[:256]
    if isinstance(mission_id, str) and mission_id.strip():
        params["mission_id"] = gw._validate_path_identifier(mission_id.strip(), "mission_id")
    if isinstance(project_id, str) and project_id.strip():
        params["project_id"] = gw._validate_path_identifier(project_id.strip(), "project_id")
    return await gw._proxy_get_internal("/v1/compliance/dsar/export", params=params or None)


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
