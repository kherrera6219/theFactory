"""Regression tests for CTO review binary handling, push gate, and sync identity lock."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pydantic
import pytest
from fastapi import HTTPException
from orchestrator import cto_review_repair, workspace_binding_api
from orchestrator.auth import AuthContext
from orchestrator.models import MissionState
from orchestrator.routes import sprints
from orchestrator.workspace import MissionWorkspace


def test_review_bundle_leaves_binary_files_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WORKSPACE_ROOT", str(tmp_path))
    ws = MissionWorkspace.create_from_files(
        {"logo.png": b"\x89PNG\r\n\x1a\n\xff\xfe", "app.py": "x = 1\n"},
        settings=SimpleNamespace(workspace_root=str(tmp_path)),
    )
    files = cto_review_repair._read_workspace_files_and_baselines(ws, {})
    assert [f["path"] for f in files] == ["app.py"]


def test_push_gate_refuses_missing_security_report() -> None:
    mission = SimpleNamespace(mission_id="m-1", state=MissionState.complete)
    with pytest.raises(HTTPException) as exc:
        workspace_binding_api._assert_mission_verified_for_push(mission, {})
    assert exc.value.status_code == 409
    workspace_binding_api._assert_mission_verified_for_push(
        mission, {"security_compliance_report": {"blocking": False}}
    )


def test_sync_body_rejects_identity_override(monkeypatch: pytest.MonkeyPatch) -> None:
    for forbidden_key, forbidden_val in (
        ("workspace_id", "ws-victim"),
        ("project_id", "proj-b"),
        ("binding_id", "bind-b"),
        ("mirror_rel_path", "b.git"),
    ):
        with pytest.raises(pydantic.ValidationError):
            sprints.RepoBindingSyncBody.model_validate({forbidden_key: forbidden_val})

    import orchestrator.main as orch_main

    seen: dict[str, Any] = {}
    binding = {
        "binding_id": "bind-a",
        "mirror_rel_path": "a.git",
        "display_path": "a",
        "default_branch": "main",
        "tenant_id": None,
    }
    monkeypatch.setattr(orch_main, "_ensure_db_ready", AsyncMock())
    monkeypatch.setattr(
        sprints.storage_sprints, "fetch_project_repo_binding", lambda _s, _p: binding
    )
    monkeypatch.setattr(
        sprints, "bind_or_sync_local_mirror_sync", lambda body, **_k: seen.update(body) or {}
    )
    request: Any = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(settings=SimpleNamespace()))
    )
    asyncio.run(
        sprints.sync_project_repo_binding_route(
            request,
            "proj-a",
            sprints.RepoBindingSyncBody(display_name="renamed", ref="refs/heads/main"),
            AuthContext(api_key="t", roles={"mutate"}, operator_id="op"),
        )
    )
    assert "workspace_id" not in seen
    assert (seen["project_id"], seen["binding_id"]) == ("proj-a", "bind-a")
    assert (seen["mirror_rel_path"], seen["default_branch"]) == ("a.git", "main")
    assert seen["display_name"] == "renamed"
