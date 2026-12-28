"""Missions query, evidence, and artifact proxy router."""

from __future__ import annotations

import sys
from typing import Any, cast

from fastapi import APIRouter, Body, Header, HTTPException, Query
from pydantic import ValidationError

from ..proxy_helpers import (
    call_proxy_get_with_identity,
    call_proxy_patch_with_identity,
    call_proxy_post_with_identity,
)
from ..schemas import (
    MissionCreate,
    MissionMetadataPatchRequest,
    PmFeatureContractRequest,
    ResolveQcBlockRequest,
    SowCreateRequest,
)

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
    return cast(
        dict[str, str],
        fn(x_api_key=x_api_key, authorization=authorization, role=role),
    )


def _validate_workspace_file_path(raw_path: str) -> str:
    candidate = raw_path.strip()
    if (
        not candidate
        or candidate.startswith("/")
        or "\\" in candidate
        or ":" in candidate
        or "\x00" in candidate
    ):
        raise HTTPException(status_code=400, detail="Invalid workspace file path")
    parts = [part for part in candidate.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        raise HTTPException(status_code=400, detail="Invalid workspace file path")
    return "/".join(parts)


async def get_mission(
    mission_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="read"
    )
    return cast(
        dict[str, Any],
        await call_proxy_get_with_identity(
            gateway_main, f"/missions/{safe_mission_id}", extra_headers=headers
        ),
    )


def _append_list_params(
    params: dict[str, Any],
    *,
    offset: Any = 0,
    cursor: Any = None,
    sort_by: Any = None,
    sort_dir: Any = None,
    state: Any = None,
    project_id: Any = None,
    language: Any = None,
    event_type: Any = None,
) -> dict[str, Any]:
    if isinstance(offset, int) and not isinstance(offset, bool) and offset > 0:
        params["offset"] = offset
    for key, value in (
        ("cursor", cursor),
        ("sort_by", sort_by),
        ("sort_dir", sort_dir),
        ("state", state),
        ("project_id", project_id),
        ("language", language),
        ("event_type", event_type),
    ):
        if isinstance(value, str) and value.strip():
            params[key] = value.strip()
    return params


def _coerce_model(model_cls: Any, payload: Any) -> Any:
    if isinstance(payload, dict):
        return model_cls.model_validate(payload)
    return payload


async def patch_mission_metadata(
    mission_id: str,
    payload: MissionMetadataPatchRequest,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
    if isinstance(payload, dict):
        if "vault" in payload:
            raise HTTPException(status_code=400, detail="invalid mission metadata patch payload")
        try:
            payload = _coerce_model(MissionMetadataPatchRequest, payload)
        except ValidationError as exc:
            raise HTTPException(
                status_code=400, detail="metadata object is required without vault"
            ) from exc
    if not isinstance(payload, MissionMetadataPatchRequest):
        raise HTTPException(status_code=400, detail="invalid mission metadata patch payload")
    raw_payload = payload.model_dump(exclude_unset=True)
    if "vault" in raw_payload:
        raise HTTPException(status_code=400, detail="invalid mission metadata patch payload")
    metadata = payload.metadata
    if not isinstance(metadata, dict) or "vault" in metadata:
        raise HTTPException(status_code=400, detail="metadata object is required without vault")
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="mutate"
    )
    return cast(
        dict[str, Any],
        await call_proxy_patch_with_identity(
            gateway_main,
            f"/missions/{safe_mission_id}",
            json_body={"metadata": metadata},
            extra_headers=headers,
        ),
    )


async def list_missions(
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    cursor: str | None = Query(default=None, max_length=512),
    sort_by: str | None = Query(default=None, max_length=64),
    sort_dir: str | None = Query(default=None, pattern="^(asc|desc)$"),
    state: str | None = Query(default=None, max_length=64),
    project_id: str | None = Query(default=None, max_length=128),
    language: str | None = Query(default=None, max_length=64),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    gateway_main = _gw()
    gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    params = _append_list_params(
        {"limit": limit},
        offset=offset,
        cursor=cursor,
        sort_by=sort_by,
        sort_dir=sort_dir,
        state=state,
        project_id=project_id,
        language=language,
    )
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="read"
    )
    return cast(
        list[dict[str, Any]],
        await call_proxy_get_with_identity(
            gateway_main, "/missions", params=params, extra_headers=headers
        ),
    )


async def continue_mission_spend(
    mission_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="mutate"
    )
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gateway_main, f"/missions/{safe_mission_id}/continue-spend", extra_headers=headers
        ),
    )


async def resolve_mission_qc_block(
    mission_id: str,
    payload: ResolveQcBlockRequest | None = _EMPTY_BODY,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
    typed_payload = (
        _coerce_model(ResolveQcBlockRequest, payload) if payload is not None else None
    )
    json_body = typed_payload.model_dump(exclude_none=True) if typed_payload is not None else {}
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="mutate"
    )
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gateway_main,
            f"/missions/{safe_mission_id}/resolve-qc-block",
            json_body=json_body,
            extra_headers=headers,
        ),
    )


async def get_mission_events(
    mission_id: str,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    cursor: str | None = Query(default=None, max_length=512),
    sort_by: str | None = Query(default=None, max_length=64),
    sort_dir: str | None = Query(default=None, pattern="^(asc|desc)$"),
    event_type: str | None = Query(default=None, max_length=128),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    gateway_main = _gw()
    gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
    params = _append_list_params(
        {"limit": limit},
        offset=offset,
        cursor=cursor,
        sort_by=sort_by,
        sort_dir=sort_dir,
        event_type=event_type,
    )
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="read"
    )
    return cast(
        list[dict[str, Any]],
        await call_proxy_get_with_identity(
            gateway_main,
            f"/missions/{safe_mission_id}/events",
            params=params,
            extra_headers=headers,
        ),
    )


async def get_mission_pod_assignment(
    mission_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="read"
    )
    return cast(
        dict[str, Any],
        await call_proxy_get_with_identity(
            gateway_main,
            f"/internal/missions/{safe_mission_id}/pod-assignment",
            extra_headers=headers,
        ),
    )


async def get_mission_chain_trace(
    mission_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="read"
    )
    return cast(
        dict[str, Any],
        await call_proxy_get_with_identity(
            gateway_main,
            f"/internal/missions/{safe_mission_id}/chain-trace",
            extra_headers=headers,
        ),
    )


async def create_sow(
    payload: SowCreateRequest,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    typed_payload = _coerce_model(SowCreateRequest, payload)
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="mutate"
    )
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gateway_main,
            "/internal/sows",
            json_body=typed_payload.model_dump(exclude_unset=True),
            timeout=15.0,
            extra_headers=headers,
        ),
    )


async def get_sow(
    sow_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    safe_sow_id = gateway_main._validate_path_identifier(sow_id, "sow_id")
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="read"
    )
    return cast(
        dict[str, Any],
        await call_proxy_get_with_identity(
            gateway_main, f"/internal/sows/{safe_sow_id}", extra_headers=headers
        ),
    )


async def create_pm_feature_contract(
    payload: PmFeatureContractRequest,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    typed_payload = _coerce_model(PmFeatureContractRequest, payload)
    prompt = str(typed_payload.prompt or typed_payload.request or "").strip()
    if len(prompt) < 3:
        raise HTTPException(status_code=400, detail="prompt must be at least 3 characters")
    scan_metadata: dict[str, Any] = (
        typed_payload.metadata if isinstance(typed_payload.metadata, dict) else {}
    )
    scan_payload = MissionCreate(prompt=prompt, metadata=scan_metadata)
    prompt_scan = gateway_main._build_prompt_input_scan(scan_payload)
    if gateway_main._should_block_prompt_input_scan(prompt_scan):
        raise HTTPException(
            status_code=422,
            detail=(
                "feature-contract input failed prompt-injection validation "
                f"({prompt_scan['max_risk_level']} risk)"
            ),
        )
    body_to_forward = {
        **typed_payload.model_dump(exclude_unset=True),
        "prompt": prompt,
    }
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="mutate"
    )
    return cast(
        dict[str, Any],
        await call_proxy_post_with_identity(
            gateway_main,
            "/internal/pm/feature-contract",
            json_body=body_to_forward,
            timeout=220.0,
            extra_headers=headers,
        ),
    )


async def _proxy_mission_evidence_list(
    mission_id: str,
    suffix: str,
    *,
    limit: int,
    offset: int,
    sort_by: str | None,
    sort_dir: str | None,
    x_api_key: str | None,
    authorization: str | None,
) -> list[dict[str, Any]]:
    gateway_main = _gw()
    gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
    params = _append_list_params(
        {"limit": limit}, offset=offset, sort_by=sort_by, sort_dir=sort_dir
    )
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="read"
    )
    return cast(
        list[dict[str, Any]],
        await call_proxy_get_with_identity(
            gateway_main,
            f"/internal/missions/{safe_mission_id}/{suffix}",
            params=params,
            extra_headers=headers,
        ),
    )


async def get_mission_logicnodes(
    mission_id: str,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    sort_by: str | None = Query(default=None, max_length=64),
    sort_dir: str | None = Query(default=None, pattern="^(asc|desc)$"),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    return await _proxy_mission_evidence_list(
        mission_id,
        "logicnodes",
        limit=limit,
        offset=offset,
        sort_by=sort_by,
        sort_dir=sort_dir,
        x_api_key=x_api_key,
        authorization=authorization,
    )


async def get_mission_knowledge(
    mission_id: str,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    sort_by: str | None = Query(default=None, max_length=64),
    sort_dir: str | None = Query(default=None, pattern="^(asc|desc)$"),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    return await _proxy_mission_evidence_list(
        mission_id,
        "knowledge",
        limit=limit,
        offset=offset,
        sort_by=sort_by,
        sort_dir=sort_dir,
        x_api_key=x_api_key,
        authorization=authorization,
    )


async def get_mission_knowledge_graph(
    mission_id: str,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    sort_by: str | None = Query(default=None, max_length=64),
    sort_dir: str | None = Query(default=None, pattern="^(asc|desc)$"),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    return await _proxy_mission_evidence_list(
        mission_id,
        "knowledge-graph",
        limit=limit,
        offset=offset,
        sort_by=sort_by,
        sort_dir=sort_dir,
        x_api_key=x_api_key,
        authorization=authorization,
    )


async def get_mission_audit_reports(
    mission_id: str,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    sort_by: str | None = Query(default=None, max_length=64),
    sort_dir: str | None = Query(default=None, pattern="^(asc|desc)$"),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    return await _proxy_mission_evidence_list(
        mission_id,
        "audit-reports",
        limit=limit,
        offset=offset,
        sort_by=sort_by,
        sort_dir=sort_dir,
        x_api_key=x_api_key,
        authorization=authorization,
    )


async def get_mission_audit_artifacts(
    mission_id: str,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    sort_by: str | None = Query(default=None, max_length=64),
    sort_dir: str | None = Query(default=None, pattern="^(asc|desc)$"),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    return await _proxy_mission_evidence_list(
        mission_id,
        "audit-artifacts",
        limit=limit,
        offset=offset,
        sort_by=sort_by,
        sort_dir=sort_dir,
        x_api_key=x_api_key,
        authorization=authorization,
    )


async def get_mission_audit_events(
    mission_id: str,
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    sort_by: str | None = Query(default=None, max_length=64),
    sort_dir: str | None = Query(default=None, pattern="^(asc|desc)$"),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    return await _proxy_mission_evidence_list(
        mission_id,
        "audit-events",
        limit=limit,
        offset=offset,
        sort_by=sort_by,
        sort_dir=sort_dir,
        x_api_key=x_api_key,
        authorization=authorization,
    )


async def get_mission_build_artifacts(
    mission_id: str,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    sort_by: str | None = Query(default=None, max_length=64),
    sort_dir: str | None = Query(default=None, pattern="^(asc|desc)$"),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> list[dict[str, Any]]:
    return await _proxy_mission_evidence_list(
        mission_id,
        "build-artifacts",
        limit=limit,
        offset=offset,
        sort_by=sort_by,
        sort_dir=sort_dir,
        x_api_key=x_api_key,
        authorization=authorization,
    )


async def get_mission_build_artifact(
    mission_id: str,
    artifact_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
    safe_artifact_id = gateway_main._validate_path_identifier(artifact_id, "artifact_id")
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="read"
    )
    return cast(
        dict[str, Any],
        await call_proxy_get_with_identity(
            gateway_main,
            f"/internal/missions/{safe_mission_id}/build-artifacts/{safe_artifact_id}",
            extra_headers=headers,
        ),
    )


async def download_mission_artifact(
    mission_id: str,
    artifact_id: str | None = Query(default=None),
    artifact_type: str | None = Query(default=None),
    format: str = Query(default="json"),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gateway_main = _gw()
    gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
    params: dict[str, Any] = {"format": format}
    if artifact_id:
        params["artifact_id"] = artifact_id
    if artifact_type:
        params["artifact_type"] = artifact_type
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="read"
    )
    return await call_proxy_get_with_identity(
        gateway_main,
        f"/missions/{safe_mission_id}/artifact",
        params=params,
        extra_headers=headers,
    )


async def get_mission_token_usage(
    mission_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_operator_access(x_api_key=x_api_key, authorization=authorization)
    safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="observe"
    )
    return cast(
        dict[str, Any],
        await call_proxy_get_with_identity(
            gateway_main,
            f"/missions/{safe_mission_id}/token-usage",
            extra_headers=headers,
        ),
    )


async def export_mission_patch(
    mission_id: str,
    format: str = Query(default="raw"),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Any:
    gateway_main = _gw()
    gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="read"
    )
    return await call_proxy_get_with_identity(
        gateway_main,
        f"/missions/{safe_mission_id}/export/patch",
        params={"format": format},
        extra_headers=headers,
    )


async def export_mission_sbom(
    mission_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="read"
    )
    return cast(
        dict[str, Any],
        await call_proxy_get_with_identity(
            gateway_main,
            f"/missions/{safe_mission_id}/export/sbom",
            extra_headers=headers,
        ),
    )


async def get_mission_workspace_tree(
    mission_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="read"
    )
    return cast(
        dict[str, Any],
        await call_proxy_get_with_identity(
            gateway_main,
            f"/missions/{safe_mission_id}/workspace/tree",
            extra_headers=headers,
        ),
    )


async def get_mission_workspace_file(
    mission_id: str,
    path: str = Query(..., min_length=1),
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
    safe_path = _validate_workspace_file_path(path)
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="read"
    )
    return cast(
        dict[str, Any],
        await call_proxy_get_with_identity(
            gateway_main,
            f"/missions/{safe_mission_id}/workspace/file",
            params={"path": safe_path},
            extra_headers=headers,
        ),
    )


async def get_mission_workspace_diff(
    mission_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="read"
    )
    return cast(
        dict[str, Any],
        await call_proxy_get_with_identity(
            gateway_main,
            f"/missions/{safe_mission_id}/workspace/diff",
            extra_headers=headers,
        ),
    )


async def get_mission_activations(
    mission_id: str,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gateway_main = _gw()
    gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
    safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
    headers = _identity_headers(
        gateway_main, x_api_key=x_api_key, authorization=authorization, role="read"
    )
    return cast(
        dict[str, Any],
        await call_proxy_get_with_identity(
            gateway_main,
            f"/missions/{safe_mission_id}/activations",
            extra_headers=headers,
        ),
    )


def build_missions_router() -> APIRouter:
    router = APIRouter(tags=["missions"])
    router.get("/v1/missions/{mission_id}")(get_mission)
    router.patch("/v1/missions/{mission_id}")(patch_mission_metadata)
    router.get("/v1/missions")(list_missions)
    router.post("/v1/missions/{mission_id}/continue-spend")(continue_mission_spend)
    router.post("/v1/missions/{mission_id}/resolve-qc-block")(resolve_mission_qc_block)
    router.get("/v1/missions/{mission_id}/events")(get_mission_events)
    router.get("/v1/missions/{mission_id}/pod-assignment")(get_mission_pod_assignment)
    router.get("/v1/missions/{mission_id}/chain-trace")(get_mission_chain_trace)
    router.post("/v1/sows", status_code=201)(create_sow)
    router.get("/v1/sows/{sow_id}")(get_sow)
    router.post("/v1/pm/feature-contract")(create_pm_feature_contract)
    router.get("/v1/missions/{mission_id}/logicnodes")(get_mission_logicnodes)
    router.get("/v1/missions/{mission_id}/knowledge")(get_mission_knowledge)
    router.get("/v1/missions/{mission_id}/knowledge-graph")(get_mission_knowledge_graph)
    router.get("/v1/missions/{mission_id}/audit-reports")(get_mission_audit_reports)
    router.get("/v1/missions/{mission_id}/audit-artifacts")(get_mission_audit_artifacts)
    router.get("/v1/missions/{mission_id}/audit-events")(get_mission_audit_events)
    router.get("/v1/missions/{mission_id}/build-artifacts")(get_mission_build_artifacts)
    router.get("/v1/missions/{mission_id}/build-artifacts/{artifact_id}")(
        get_mission_build_artifact
    )
    router.get("/v1/missions/{mission_id}/artifact")(download_mission_artifact)
    router.get("/v1/missions/{mission_id}/token-usage")(get_mission_token_usage)
    router.get("/v1/missions/{mission_id}/export/patch")(export_mission_patch)
    router.get("/v1/missions/{mission_id}/export/sbom")(export_mission_sbom)
    router.get("/v1/missions/{mission_id}/workspace/tree")(get_mission_workspace_tree)
    router.get("/v1/missions/{mission_id}/workspace/file")(get_mission_workspace_file)
    router.get("/v1/missions/{mission_id}/workspace/diff")(get_mission_workspace_diff)
    router.get("/v1/missions/{mission_id}/activations")(get_mission_activations)
    return router
