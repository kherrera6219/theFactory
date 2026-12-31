"""Internal authenticated routes for commit-pinned Customer-Repo DeepWiki & Business-Rule Atlas."""

from __future__ import annotations

import asyncio
import re
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from .. import storage
from ..auth import AuthContext, enforce_mission_tenant_access
from ..deepwiki_atlas import build_workspace_deepwiki
from ..project_identity import normalize_project_id
from ..workspace import (
    MissionWorkspace,
    WorkspaceError,
    WorkspaceSecurityError,
    workspace_from_mission_metadata,
)
from ._deps import INTERNAL_AUTH_DEP, enforce_project_tenant_access, enforce_tenant_access

router = APIRouter(tags=["deepwiki"])
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def _validate_id(raw: str, label: str) -> str:
    cleaned = str(raw or "").strip()
    if not _SAFE_ID_RE.fullmatch(cleaned) or ".." in cleaned:
        raise HTTPException(status_code=400, detail=f"invalid {label}")
    return cleaned


def _resolve_settings(request: Request) -> Any:
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        from ..settings import load_settings

        settings = load_settings()
    if not getattr(settings, "project_deepwiki_enabled", True):
        raise HTTPException(
            status_code=503,
            detail="DeepWiki is disabled (PROJECT_DEEPWIKI_ENABLED=false)",
        )
    return settings


def _open_from_versions(
    settings: Any, versions: list[dict[str, Any]], version_id: str | None
) -> tuple[MissionWorkspace, str | None] | None:
    if version_id:
        ver = next((v for v in versions if v.get("version_id") == version_id), None)
        if ver is None:
            raise HTTPException(status_code=404, detail="accepted version not found")
        ws_id = str(ver.get("workspace_id") or "").strip()
        if ws_id:
            return MissionWorkspace.open(ws_id, settings=settings), str(ver.get("git_commit") or "") or None
        return None
    for ver in versions:
        ws_id = str(ver.get("workspace_id") or "").strip()
        if ws_id:
            try:
                return MissionWorkspace.open(ws_id, settings=settings), str(ver.get("git_commit") or "") or None
            except WorkspaceError:
                continue
    return None


def _open_from_project_missions(settings: Any, pid: str) -> MissionWorkspace | None:
    try:
        summaries = storage.list_missions_summary(settings, project_id=pid, limit=200)
    except TypeError:
        try:
            summaries = storage.list_missions_summary(settings, limit=200)
        except Exception:  # noqa: BLE001
            return None
    except Exception:  # noqa: BLE001
        return None
    for m_row in summaries:
        if isinstance(m_row, dict):
            raw_meta = m_row.get("metadata")
            meta: dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
            row_pid = str(m_row.get("project_id") or meta.get("project_id") or "").strip()
        else:
            raw_meta = getattr(m_row, "metadata", None)
            meta = raw_meta if isinstance(raw_meta, dict) else {}
            row_pid = str(getattr(m_row, "project_id", None) or meta.get("project_id") or "").strip()
        if row_pid and normalize_project_id(row_pid) == pid:
            ws: MissionWorkspace | None = workspace_from_mission_metadata(meta, settings=settings)
            if ws is not None:
                return ws
    return None


def _resolve_project_workspace(
    settings: Any,
    project_id: str,
    version_id: str | None,
) -> tuple[MissionWorkspace, str | None]:
    pid = normalize_project_id(project_id)
    try:
        versions = storage.list_accepted_versions(settings, pid, limit=50)
    except Exception:  # noqa: BLE001
        versions = []

    from_ver = _open_from_versions(settings, versions, version_id)
    if from_ver is not None:
        return from_ver

    ws = _open_from_project_missions(settings, pid)
    if ws is not None:
        return ws, None

    raise HTTPException(status_code=404, detail=f"No indexed workspace found for project {pid}")


@router.get("/internal/workspaces/{workspace_id}/deepwiki")
async def get_workspace_deepwiki(
    workspace_id: str,
    request: Request,
    revision: str | None = Query(default=None, max_length=128),
    focus_path: str | None = Query(default=None, max_length=260),
    start_line: int = Query(default=1, ge=1, le=50_000),
    end_line: int = Query(default=80, ge=1, le=50_000),
    _auth: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    """Return commit-SHA-pinned DeepWiki & Business-Rule Atlas for a workspace."""
    settings = _resolve_settings(request)
    safe_ws = _validate_id(workspace_id, "workspace_id")
    try:
        ws = await asyncio.to_thread(MissionWorkspace.open, safe_ws, settings=settings)
        ws_meta = ws.metadata if isinstance(ws.metadata, dict) else {}
        ws_pid = str(ws_meta.get("project_id") or "").strip()
        if ws_pid:
            await asyncio.to_thread(
                enforce_project_tenant_access,
                settings,
                _auth,
                ws_pid,
                record_tenant=ws_meta.get("tenant_id"),
                resource_label="workspace",
            )
        else:
            enforce_tenant_access(
                settings,
                _auth,
                ws_meta.get("tenant_id"),
                resource_label="workspace",
            )
        return await asyncio.to_thread(
            build_workspace_deepwiki,
            ws,
            settings=settings,
            revision=revision,
            focus_path=focus_path,
            start_line=start_line,
            end_line=end_line,
        )
    except WorkspaceSecurityError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (WorkspaceError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/internal/missions/{mission_id}/deepwiki")
async def get_mission_deepwiki(
    mission_id: str,
    request: Request,
    revision: str | None = Query(default="head", max_length=128),
    focus_path: str | None = Query(default=None, max_length=260),
    start_line: int = Query(default=1, ge=1, le=50_000),
    end_line: int = Query(default=80, ge=1, le=50_000),
    auth: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    """Return commit-SHA-pinned DeepWiki & Business-Rule Atlas for a mission."""
    settings = _resolve_settings(request)
    safe_mid = _validate_id(mission_id, "mission_id")
    mission = await asyncio.to_thread(storage.fetch_mission, settings, safe_mid)
    if mission is None:
        raise HTTPException(status_code=404, detail="mission not found")
    metadata = getattr(mission, "metadata", None) or {}
    enforce_mission_tenant_access(settings, auth, metadata)

    ws = await asyncio.to_thread(workspace_from_mission_metadata, metadata, settings=settings)
    if ws is None:
        raise HTTPException(status_code=404, detail="No Git workspace bound to mission")
    raw_pod_e = metadata.get("pod_e_analysis")
    pod_e: dict[str, Any] = raw_pod_e if isinstance(raw_pod_e, dict) else {}
    dialects = list(pod_e.get("dialects") or []) or None
    result = await asyncio.to_thread(
        build_workspace_deepwiki,
        ws,
        settings=settings,
        revision=revision,
        focus_path=focus_path,
        start_line=start_line,
        end_line=end_line,
        pod_e_dialects=dialects,
    )
    return {"mission_id": safe_mid, **result}


@router.get("/internal/operations/projects/{project_id}/deepwiki")
async def get_project_deepwiki(
    project_id: str,
    request: Request,
    version_id: str | None = Query(default=None, max_length=128),
    revision: str | None = Query(default=None, max_length=128),
    focus_path: str | None = Query(default=None, max_length=260),
    start_line: int = Query(default=1, ge=1, le=50_000),
    end_line: int = Query(default=80, ge=1, le=50_000),
    _auth: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    """Return commit-SHA-pinned DeepWiki & Business-Rule Atlas for a project."""
    settings = _resolve_settings(request)
    safe_pid = _validate_id(project_id, "project_id")
    safe_vid = _validate_id(version_id, "version_id") if version_id else None
    await asyncio.to_thread(
        enforce_project_tenant_access,
        settings,
        _auth,
        safe_pid,
        resource_label="project",
    )
    try:
        ws, pinned_commit = await asyncio.to_thread(
            _resolve_project_workspace, settings, safe_pid, safe_vid
        )
        result = await asyncio.to_thread(
            build_workspace_deepwiki,
            ws,
            settings=settings,
            revision=revision or pinned_commit,
            focus_path=focus_path,
            start_line=start_line,
            end_line=end_line,
        )
    except HTTPException:
        raise
    except WorkspaceError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"project_id": safe_pid, "version_id": safe_vid, **result}
