"""Missions query, evidence, and artifact proxy router."""

from __future__ import annotations

import sys
from typing import Any, cast

from fastapi import APIRouter, Body, Header, HTTPException, Query

from ..schemas import MissionCreate

_EMPTY_BODY = Body(default=None)


def _gw() -> Any:
    mod = sys.modules.get("api_gateway.main")
    if mod is None:
        import api_gateway.main as mod
    return mod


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


def build_missions_router() -> APIRouter:
    router = APIRouter(tags=["missions"])

    @router.get("/v1/missions/{mission_id}")
    async def get_mission(
        mission_id: str,
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> dict[str, Any]:
        gateway_main = _gw()
        gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
        safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
        return cast(dict[str, Any], await gateway_main._proxy_get_internal(f"/missions/{safe_mission_id}"))

    @router.patch("/v1/missions/{mission_id}")
    async def patch_mission_metadata(
        mission_id: str,
        payload: dict[str, Any],
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> dict[str, Any]:
        gateway_main = _gw()
        gateway_main._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
        safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
        if not isinstance(payload, dict) or "vault" in payload:
            raise HTTPException(status_code=400, detail="invalid mission metadata patch payload")
        metadata = payload.get("metadata")
        if not isinstance(metadata, dict) or "vault" in metadata:
            raise HTTPException(status_code=400, detail="metadata object is required without vault")
        return cast(
            dict[str, Any],
            await gateway_main._proxy_patch_internal(
                f"/missions/{safe_mission_id}",
                json_body={"metadata": metadata},
            ),
        )

    @router.get("/v1/missions")
    async def list_missions(
        limit: int = Query(default=20, ge=1, le=200),
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> list[dict[str, Any]]:
        gateway_main = _gw()
        gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
        return cast(
            list[dict[str, Any]],
            await gateway_main._proxy_get_internal("/missions", params={"limit": limit}),
        )

    @router.post("/v1/missions/{mission_id}/continue-spend")
    async def continue_mission_spend(
        mission_id: str,
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> dict[str, Any]:
        gateway_main = _gw()
        gateway_main._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
        safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
        return cast(
            dict[str, Any],
            await gateway_main._proxy_post_internal(f"/missions/{safe_mission_id}/continue-spend"),
        )

    @router.post("/v1/missions/{mission_id}/resolve-qc-block")
    async def resolve_mission_qc_block(
        mission_id: str,
        payload: dict[str, Any] | None = _EMPTY_BODY,
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> dict[str, Any]:
        gateway_main = _gw()
        gateway_main._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
        safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
        return cast(
            dict[str, Any],
            await gateway_main._proxy_post_internal(
                f"/missions/{safe_mission_id}/resolve-qc-block",
                json_body=payload or {},
            ),
        )

    @router.get("/v1/missions/{mission_id}/events")
    async def get_mission_events(
        mission_id: str,
        limit: int = Query(default=50, ge=1, le=500),
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> list[dict[str, Any]]:
        gateway_main = _gw()
        gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
        safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
        return cast(
            list[dict[str, Any]],
            await gateway_main._proxy_get_internal(
                f"/missions/{safe_mission_id}/events", params={"limit": limit}
            ),
        )

    @router.get("/v1/missions/{mission_id}/pod-assignment")
    async def get_mission_pod_assignment(
        mission_id: str,
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> dict[str, Any]:
        gateway_main = _gw()
        gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
        safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
        return cast(
            dict[str, Any],
            await gateway_main._proxy_get_internal(
                f"/internal/missions/{safe_mission_id}/pod-assignment"
            ),
        )

    @router.get("/v1/missions/{mission_id}/chain-trace")
    async def get_mission_chain_trace(
        mission_id: str,
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> dict[str, Any]:
        gateway_main = _gw()
        gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
        safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
        return cast(
            dict[str, Any],
            await gateway_main._proxy_get_internal(
                f"/internal/missions/{safe_mission_id}/chain-trace"
            ),
        )

    @router.post("/v1/sows", status_code=201)
    async def create_sow(
        payload: dict[str, Any],
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> dict[str, Any]:
        gateway_main = _gw()
        gateway_main._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
        return cast(
            dict[str, Any],
            await gateway_main._proxy_post_internal("/internal/sows", json_body=payload, timeout=15.0),
        )

    @router.get("/v1/sows/{sow_id}")
    async def get_sow(
        sow_id: str,
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> dict[str, Any]:
        gateway_main = _gw()
        gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
        safe_sow_id = gateway_main._validate_path_identifier(sow_id, "sow_id")
        return cast(
            dict[str, Any],
            await gateway_main._proxy_get_internal(f"/internal/sows/{safe_sow_id}"),
        )

    @router.post("/v1/pm/feature-contract")
    async def create_pm_feature_contract(
        payload: dict[str, Any],
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> dict[str, Any]:
        gateway_main = _gw()
        gateway_main._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
        prompt = str(payload.get("prompt") or payload.get("request") or "").strip()
        if len(prompt) < 3:
            raise HTTPException(status_code=400, detail="prompt must be at least 3 characters")
        raw_metadata = payload.get("metadata")
        scan_metadata: dict[str, Any] = raw_metadata if isinstance(raw_metadata, dict) else {}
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
            **payload,
            "prompt": prompt,
        }
        return cast(
            dict[str, Any],
            await gateway_main._proxy_post_internal(
                "/internal/pm/feature-contract",
                json_body=body_to_forward,
                # Gemini may take up to GEMINI_TIMEOUT_SECONDS (180 s) for a
                # grounded SOW; 120 s cut real answers off.
                timeout=220.0,
            ),
        )

    @router.get("/v1/missions/{mission_id}/logicnodes")
    async def get_mission_logicnodes(
        mission_id: str,
        limit: int = Query(default=200, ge=1, le=1000),
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> list[dict[str, Any]]:
        gateway_main = _gw()
        gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
        safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
        return cast(
            list[dict[str, Any]],
            await gateway_main._proxy_get_internal(
                f"/internal/missions/{safe_mission_id}/logicnodes", params={"limit": limit}
            ),
        )

    @router.get("/v1/missions/{mission_id}/knowledge")
    async def get_mission_knowledge(
        mission_id: str,
        limit: int = Query(default=100, ge=1, le=500),
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> list[dict[str, Any]]:
        gateway_main = _gw()
        gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
        safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
        return cast(
            list[dict[str, Any]],
            await gateway_main._proxy_get_internal(
                f"/internal/missions/{safe_mission_id}/knowledge", params={"limit": limit}
            ),
        )

    @router.get("/v1/missions/{mission_id}/knowledge-graph")
    async def get_mission_knowledge_graph(
        mission_id: str,
        limit: int = Query(default=200, ge=1, le=1000),
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> list[dict[str, Any]]:
        gateway_main = _gw()
        gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
        safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
        return cast(
            list[dict[str, Any]],
            await gateway_main._proxy_get_internal(
                f"/internal/missions/{safe_mission_id}/knowledge-graph", params={"limit": limit}
            ),
        )

    @router.get("/v1/missions/{mission_id}/audit-reports")
    async def get_mission_audit_reports(
        mission_id: str,
        limit: int = Query(default=50, ge=1, le=200),
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> list[dict[str, Any]]:
        gateway_main = _gw()
        gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
        safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
        return cast(
            list[dict[str, Any]],
            await gateway_main._proxy_get_internal(
                f"/internal/missions/{safe_mission_id}/audit-reports", params={"limit": limit}
            ),
        )

    @router.get("/v1/missions/{mission_id}/audit-artifacts")
    async def get_mission_audit_artifacts(
        mission_id: str,
        limit: int = Query(default=50, ge=1, le=200),
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> list[dict[str, Any]]:
        gateway_main = _gw()
        gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
        safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
        return cast(
            list[dict[str, Any]],
            await gateway_main._proxy_get_internal(
                f"/internal/missions/{safe_mission_id}/audit-artifacts", params={"limit": limit}
            ),
        )

    @router.get("/v1/missions/{mission_id}/audit-events")
    async def get_mission_audit_events(
        mission_id: str,
        limit: int = Query(default=100, ge=1, le=500),
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> list[dict[str, Any]]:
        gateway_main = _gw()
        gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
        safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
        return cast(
            list[dict[str, Any]],
            await gateway_main._proxy_get_internal(
                f"/internal/missions/{safe_mission_id}/audit-events", params={"limit": limit}
            ),
        )

    @router.get("/v1/missions/{mission_id}/build-artifacts")
    async def get_mission_build_artifacts(
        mission_id: str,
        limit: int = Query(default=50, ge=1, le=200),
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> list[dict[str, Any]]:
        gateway_main = _gw()
        gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
        safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
        return cast(
            list[dict[str, Any]],
            await gateway_main._proxy_get_internal(
                f"/internal/missions/{safe_mission_id}/build-artifacts", params={"limit": limit}
            ),
        )

    @router.get("/v1/missions/{mission_id}/build-artifacts/{artifact_id}")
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
        return cast(
            dict[str, Any],
            await gateway_main._proxy_get_internal(
                f"/internal/missions/{safe_mission_id}/build-artifacts/{safe_artifact_id}"
            ),
        )

    @router.get("/v1/missions/{mission_id}/artifact")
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
        return await gateway_main._proxy_get_internal(f"/missions/{safe_mission_id}/artifact", params=params)

    @router.get("/v1/missions/{mission_id}/token-usage")
    async def get_mission_token_usage(
        mission_id: str,
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> dict[str, Any]:
        gateway_main = _gw()
        gateway_main._require_operator_access(x_api_key=x_api_key, authorization=authorization)
        safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
        return cast(
            dict[str, Any],
            await gateway_main._proxy_get_internal(f"/missions/{safe_mission_id}/token-usage"),
        )

    @router.get("/v1/missions/{mission_id}/export/patch")
    async def export_mission_patch(
        mission_id: str,
        format: str = Query(default="raw"),
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> Any:
        gateway_main = _gw()
        gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
        safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
        return await gateway_main._proxy_get_internal(
            f"/missions/{safe_mission_id}/export/patch", params={"format": format}
        )

    @router.get("/v1/missions/{mission_id}/export/sbom")
    async def export_mission_sbom(
        mission_id: str,
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> dict[str, Any]:
        gateway_main = _gw()
        gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
        safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
        return cast(
            dict[str, Any],
            await gateway_main._proxy_get_internal(f"/missions/{safe_mission_id}/export/sbom"),
        )

    @router.get("/v1/missions/{mission_id}/workspace/tree")
    async def get_mission_workspace_tree(
        mission_id: str,
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> dict[str, Any]:
        gateway_main = _gw()
        gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
        safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
        return cast(
            dict[str, Any],
            await gateway_main._proxy_get_internal(f"/missions/{safe_mission_id}/workspace/tree"),
        )

    @router.get("/v1/missions/{mission_id}/workspace/file")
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
        return cast(
            dict[str, Any],
            await gateway_main._proxy_get_internal(
                f"/missions/{safe_mission_id}/workspace/file", params={"path": safe_path}
            ),
        )

    @router.get("/v1/missions/{mission_id}/workspace/diff")
    async def get_mission_workspace_diff(
        mission_id: str,
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> dict[str, Any]:
        gateway_main = _gw()
        gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
        safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
        return cast(
            dict[str, Any],
            await gateway_main._proxy_get_internal(f"/missions/{safe_mission_id}/workspace/diff"),
        )

    @router.get("/v1/missions/{mission_id}/activations")
    async def get_mission_activations(
        mission_id: str,
        x_api_key: str | None = Header(default=None),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> dict[str, Any]:
        gateway_main = _gw()
        gateway_main._require_reader_access(x_api_key=x_api_key, authorization=authorization)
        safe_mission_id = gateway_main._validate_path_identifier(mission_id, "mission_id")
        return cast(
            dict[str, Any],
            await gateway_main._proxy_get_internal(f"/missions/{safe_mission_id}/activations"),
        )

    return router
