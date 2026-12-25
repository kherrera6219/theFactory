"""Operator maintenance and Knowledge Lake pack management proxy router."""

from __future__ import annotations

import sys
from typing import Any, cast

from fastapi import APIRouter, Header, Query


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
    payload: dict[str, Any],
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gw = _gw()
    gw._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    return await gw._proxy_post_internal(
        "/internal/knowledge-packs/preview", json_body=payload, timeout=15.0
    )


async def stage_knowledge_pack_proxy(
    payload: dict[str, Any],
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gw = _gw()
    gw._require_admin_access(x_api_key=x_api_key, authorization=authorization)
    return await gw._proxy_post_internal(
        "/internal/knowledge-packs/stage",
        json_body=payload,
        timeout=30.0,
        extra_headers=gw._operator_header_from_auth(
            x_api_key=x_api_key, authorization=authorization, role="admin"
        ),
    )


async def approve_knowledge_pack_proxy(
    payload: dict[str, Any],
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gw = _gw()
    gw._require_admin_access(x_api_key=x_api_key, authorization=authorization)
    return await gw._proxy_post_internal(
        "/internal/knowledge-packs/approve",
        json_body=payload,
        timeout=15.0,
        extra_headers=gw._operator_header_from_auth(
            x_api_key=x_api_key, authorization=authorization, role="admin"
        ),
    )


async def publish_knowledge_pack_proxy(
    payload: dict[str, Any],
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gw = _gw()
    gw._require_admin_access(x_api_key=x_api_key, authorization=authorization)
    return await gw._proxy_post_internal(
        "/internal/knowledge-packs/publish",
        json_body=payload,
        timeout=30.0,
        extra_headers=gw._operator_header_from_auth(
            x_api_key=x_api_key, authorization=authorization, role="admin"
        ),
    )


async def query_knowledge_packs_proxy(
    payload: dict[str, Any],
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gw = _gw()
    gw._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    return await gw._proxy_post_internal(
        "/internal/knowledge-packs/query", json_body=payload, timeout=15.0
    )


async def rollback_knowledge_pack_proxy(
    payload: dict[str, Any],
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gw = _gw()
    gw._require_admin_access(x_api_key=x_api_key, authorization=authorization)
    return await gw._proxy_post_internal(
        "/internal/knowledge-packs/rollback",
        json_body=payload,
        timeout=15.0,
        extra_headers=gw._operator_header_from_auth(
            x_api_key=x_api_key, authorization=authorization, role="admin"
        ),
    )


async def revoke_knowledge_pack_proxy(
    payload: dict[str, Any],
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gw = _gw()
    gw._require_admin_access(x_api_key=x_api_key, authorization=authorization)
    return await gw._proxy_post_internal(
        "/internal/knowledge-packs/revoke",
        json_body=payload,
        timeout=15.0,
        extra_headers=gw._operator_header_from_auth(
            x_api_key=x_api_key, authorization=authorization, role="admin"
        ),
    )


async def upload_knowledge_pack_proxy(
    payload: dict[str, Any],
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gw = _gw()
    gw._require_admin_access(x_api_key=x_api_key, authorization=authorization)
    return await gw._proxy_post_internal(
        "/internal/knowledge-packs/upload",
        json_body=payload,
        timeout=60.0,
        extra_headers=gw._operator_header_from_auth(
            x_api_key=x_api_key, authorization=authorization, role="admin"
        ),
    )


async def process_knowledge_pack_jobs_proxy(
    payload: dict[str, Any],
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gw = _gw()
    gw._require_admin_access(x_api_key=x_api_key, authorization=authorization)
    return await gw._proxy_post_internal(
        "/internal/knowledge-packs/jobs/process",
        json_body=payload,
        timeout=60.0,
        extra_headers=gw._operator_header_from_auth(
            x_api_key=x_api_key, authorization=authorization, role="admin"
        ),
    )


def build_admin_router() -> APIRouter:
    router = APIRouter()
    router.post("/v1/maintenance/diagnostics")(create_gateway_diagnostics)
    router.post("/v1/maintenance/backup")(trigger_gateway_backup)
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
