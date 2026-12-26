"""Regression tests for Mission Control QC fixes (2026-12-11)."""

from __future__ import annotations

import asyncio
import importlib
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient


def test_orchestrator_patch_mission_metadata_whitelists_and_persists(monkeypatch) -> None:
    import orchestrator.main as orch_main
    from orchestrator import storage
    from orchestrator.auth import AuthContext
    from orchestrator.models import MissionRecord, MissionState
    from orchestrator.routes import missions as orch_missions
    from orchestrator.routes.missions import MissionMetadataPatchRequest

    existing = MissionRecord(
        mission_id="mission-patch-1",
        prompt="Original prompt",
        requested_target_language="python",
        metadata={
            "project_id": "proj-1",
            "spend_cap": {"cap_usd": 1.0},
            "last_chain_event_type": "MISSION_COMPLETED",
        },
        state=MissionState.complete,
        created_at="2026-12-11T00:00:00+00:00",
    )

    async def _ready(_app):
        return True, True

    async def _fetch(_app, mid: str):
        if mid != "mission-patch-1":
            raise HTTPException(status_code=404, detail="mission not found")
        return existing

    captured: dict[str, Any] = {}

    def _merge_meta(_settings, mid: str, fields: dict[str, Any]):
        captured["mid"] = mid
        captured["fields"] = fields
        merged = {**existing.metadata, **fields}
        return existing.model_copy(update={"metadata": merged})

    monkeypatch.setattr(orch_main, "_ensure_db_ready", _ready)
    monkeypatch.setattr(orch_main, "_fetch_existing_mission", _fetch)
    monkeypatch.setattr(storage, "merge_mission_metadata_fields", _merge_meta)

    auth = AuthContext(api_key="test-key", roles={"internal"})
    req = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(settings=SimpleNamespace(tenant_isolation_enabled=False)))
    )
    payload = MissionMetadataPatchRequest(
        metadata={
            "name": "  Renamed Service  ",
            "notes": "Pinned release notes",
            "tags": ["  brownfield ", "", "v2"],
            "archived": False,
            # Untrusted fields must be ignored so callers cannot clobber internal state.
            "last_chain_event_type": "TAMPERED",
            "spend_cap": {"cap_usd": 9999},
        }
    )

    updated = asyncio.run(
        orch_missions.patch_mission_metadata(req, "mission-patch-1", payload, _auth=auth)
    )
    assert updated.metadata["name"] == "Renamed Service"
    assert updated.metadata["operator_name"] == "Renamed Service"
    assert updated.metadata["notes"] == "Pinned release notes"
    assert updated.metadata["tags"] == ["brownfield", "v2"]
    assert updated.metadata["archived"] is False
    assert updated.metadata["spend_cap"] == {"cap_usd": 1.0}
    assert updated.metadata["last_chain_event_type"] == "MISSION_COMPLETED"

    with pytest.raises(HTTPException) as exc_bad:
        asyncio.run(
            orch_missions.patch_mission_metadata(
                req,
                "mission-patch-1",
                MissionMetadataPatchRequest(metadata={"name": "   "}),
                _auth=auth,
            )
        )
    assert exc_bad.value.status_code == 400

    with pytest.raises(HTTPException) as exc_empty:
        asyncio.run(
            orch_missions.patch_mission_metadata(
                req,
                "mission-patch-1",
                MissionMetadataPatchRequest(metadata={"unrelated_field": "ignored"}),
                _auth=auth,
            )
        )
    assert exc_empty.value.status_code == 400

    with pytest.raises(HTTPException) as exc_404:
        asyncio.run(
            orch_missions.patch_mission_metadata(
                req,
                "mission-missing",
                MissionMetadataPatchRequest(metadata={"name": "Valid Name"}),
                _auth=auth,
            )
        )
    assert exc_404.value.status_code == 404


def test_api_gateway_patch_mission_proxies_and_blocks_vault(monkeypatch) -> None:
    root = Path(__file__).resolve().parents[2]
    if str(root / "services" / "api-gateway") not in sys.path:
        sys.path.insert(0, str(root / "services" / "api-gateway"))
    gw_main = importlib.import_module("api_gateway.main")

    proxied: dict[str, Any] = {}

    async def _fake_proxy_patch(path: str, *, json_body=None, params=None, timeout: float = 4.0):
        proxied["path"] = path
        proxied["json_body"] = json_body
        return {
            "mission_id": "mission-gw-1",
            "state": "COMPLETE",
            "metadata": (json_body or {}).get("metadata", {}),
        }

    monkeypatch.setattr(gw_main, "_require_mutation_access", lambda **kwargs: None)
    monkeypatch.setattr(gw_main, "_proxy_patch_internal", _fake_proxy_patch)

    client = TestClient(gw_main.app)
    res_ok = client.patch(
        "/v1/missions/mission-gw-1",
        json={"metadata": {"name": "New Title", "operator_name": "New Title"}},
    )
    assert res_ok.status_code == 200
    assert proxied["path"] == "/missions/mission-gw-1"
    assert proxied["json_body"] == {
        "metadata": {"name": "New Title", "operator_name": "New Title"}
    }

    res_vault = client.patch(
        "/v1/missions/mission-gw-1",
        json={"metadata": {"name": "Title", "vault": {"gemini_api_key": "secret"}}},
    )
    assert res_vault.status_code == 400


def test_workspace_tree_filters_pycache_and_bytecode_files(tmp_path: Path) -> None:
    from orchestrator.workspace import MissionWorkspace
    from orchestrator.workspace_api import build_mission_workspace_tree

    ws = MissionWorkspace.create_from_files(
        {
            "app.py": b"print('ok')\n",
            "__pycache__/app.cpython-313.pyc": b"pyc-bytes",
            "pkg/sub/__pycache__/mod.cpython-313.pyo": b"pyo-bytes",
            "stray.pyc": b"pyc-root",
        },
        workspace_id="m-tree-pyc",
        root=tmp_path / "workspaces",
    )
    ws.write_files(
        {
            "__pycache__/app.cpython-313.pyc": b"pyc-bytes-2",
            "app.py": b"print('v2')\n",
        },
        message="update",
    )

    mission = SimpleNamespace(
        mission_id="mission-tree-1",
        metadata={"workspace": {"workspace_id": ws.workspace_id}},
    )
    settings = SimpleNamespace(workspace_root=str(tmp_path / "workspaces"))
    tree = build_mission_workspace_tree(mission, settings=settings, artifact_records=[])
    paths = [entry["path"] for entry in tree["files"]]
    assert "app.py" in paths
    assert not any("__pycache__" in p or p.endswith((".pyc", ".pyo")) for p in paths)
    assert not any("__pycache__" in p or p.endswith((".pyc", ".pyo")) for p in tree["modified_files"])
