"""Behavioral unit tests driving orchestrator route modules above 82% coverage."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
import zipfile
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from orchestrator import storage
from orchestrator.auth import AuthContext
from orchestrator.knowledge_pack_service import (
    DigestMismatchError,
    GenerationConflictError,
    IdempotencyConflictError,
    InvalidStateError,
    LabelConflictError,
    NotFoundError,
    PackValidationError,
)
from orchestrator.models import (
    AgentActionEventUpsert,
    AgentHeartbeatUpsert,
    AuditReportUpsert,
    DepthMode,
    MissionClarifyRequest,
    MissionCreate,
    MissionEvent,
    MissionRecord,
    MissionResolveQcBlockRequest,
    MissionState,
    MissionStateUpdate,
    MissionType,
    OutputMode,
    PodAssignmentUpsert,
    ReviewApprovalUpsert,
)
from orchestrator.routes import (
    internal as internal_facade,
)
from orchestrator.routes import (
    internal_admin,
    internal_audits,
    internal_missions,
    knowledge_packs,
    missions_actions,
    missions_crud,
    operations_projects,
)
from orchestrator.routes import missions as missions_facade
from orchestrator.workspace import WorkspaceError
from starlette.requests import Request


def _make_auth() -> AuthContext:
    return AuthContext(api_key="test-key", roles={"admin"})


def _make_request(
    settings: Any = None,
    *,
    headers: dict[str, str] | None = None,
    redis: Any = None,
    protocol_ready: bool = True,
    redis_ready: bool = True,
) -> Request:
    cfg = settings or SimpleNamespace(
        auto_transition_enabled=True,
        audit_retention_days=90,
        environment="development",
        neo4j_enabled=False,
        object_storage_enabled=False,
        knowledge_packs_enabled=True,
        knowledge_packs_dir="knowledge/packs",
        knowledge_packs_extra_dir="",
        qdrant_enabled=False,
        milvus_enabled=False,
        mission_flow_v2_enabled=True,
        langgraph_enabled=False,
        tenant_isolation_enabled=False,
    )
    app = SimpleNamespace(
        state=SimpleNamespace(
            settings=cfg,
            redis=redis,
            protocol_ready=protocol_ready,
            redis_ready=redis_ready,
            envelope_validator=object(),
            active_mission_tasks={},
        )
    )
    raw_headers = [
        (k.lower().encode("latin-1"), v.encode("latin-1"))
        for k, v in (headers or {}).items()
    ]
    return Request({"type": "http", "headers": raw_headers, "app": app})


def _make_mission(
    mission_id: str = "m-1",
    *,
    state: MissionState = MissionState.verified,
    metadata: dict[str, Any] | None = None,
    language: str | None = "python",
) -> MissionRecord:
    return MissionRecord(
        mission_id=mission_id,
        prompt="Build a test service",
        requested_target_language=language,
        mission_type=MissionType.build_new,
        depth_mode=DepthMode.standard,
        output_mode=OutputMode.full_build,
        metadata=metadata if metadata is not None else {},
        project_id="proj-1",
        lifecycle_engine="mission_flow_v2",
        state=state,
        created_at=datetime.now(UTC),
    )


def _artifact_record(
    mission_id: str = "m-1",
    artifact_id: str = "art-1",
    *,
    artifact_type: str = "generated_code",
    text: str = "print('hi')\n",
    verification: dict[str, Any] | None = None,
    storage_backend: str = "postgres",
    storage_ref: str | None = None,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    return {
        "mission_id": mission_id,
        "artifact_id": artifact_id,
        "artifact_type": artifact_type,
        "stage": "verified",
        "status": "verified",
        "storage_backend": storage_backend,
        "storage_ref": storage_ref,
        "digest_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "size_bytes": len(text.encode("utf-8")),
        "manifest": {"filename": "main.py"},
        "verification": verification if verification is not None else {},
        "build_log": "ok",
        "artifact_text": text,
        "created_at": now,
        "updated_at": now,
    }


def _patch_main(monkeypatch: pytest.MonkeyPatch, **overrides: Any) -> Any:
    import orchestrator.main as _main

    defaults: dict[str, Any] = {
        "_ensure_db_ready": AsyncMock(return_value=(True, True)),
        "_fetch_existing_mission": AsyncMock(return_value=_make_mission()),
        "start_lifecycle_task": MagicMock(),
        "emit_state_event": AsyncMock(),
        "_upsert_agent_heartbeat": AsyncMock(return_value={"state_changed": False}),
        "_run_optional_mirror_write": AsyncMock(),
    }
    defaults.update(overrides)
    for name, value in defaults.items():
        monkeypatch.setattr(_main, name, value)
    return _main


# ---------------------------------------------------------------------------
# operations_projects.py
# ---------------------------------------------------------------------------


def test_operations_projects_routes_and_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_main(monkeypatch)
    auth = _make_auth()
    req = _make_request()

    assert operations_projects._validate_route_id("proj_1:v2.0-a", "project_id") == "proj_1:v2.0-a"
    for bad in ("", "a/../b", "bad id!", "x" * 129):
        with pytest.raises(HTTPException) as exc:
            operations_projects._validate_route_id(bad, "project_id")
        assert exc.value.status_code == 400

    monkeypatch.setattr(storage, "summarize_projects", lambda _s, limit: [{"limit": limit}])
    monkeypatch.setattr(
        storage,
        "list_project_agent_action_events",
        lambda _s, pid, limit, **kw: [{"pid": pid, "limit": limit, **kw}],
    )
    assert asyncio.run(operations_projects.get_operations_projects(req, limit=25, _=auth)) == [
        {"limit": 25}
    ]
    assert asyncio.run(
        operations_projects.get_project_audit_events(
            req, "p1", limit=10, mission_id="m1", agent_id="a1", tool_name="t1", _=auth
        )
    ) == [{"pid": "p1", "limit": 10, "mission_id": "m1", "agent_id": "a1", "tool_name": "t1"}]

    calls: list[dict[str, Any]] = []

    def _list_decisions(_s: Any, pid: str, **kw: Any) -> list[dict[str, Any]]:
        calls.append({"pid": pid, **kw})
        return [{"decision_id": "d1", "status": kw.get("status", "approved")}]

    monkeypatch.setattr(storage, "list_project_decisions", _list_decisions)
    res_with_sug = asyncio.run(
        operations_projects.get_project_decisions(
            req, "p1", include_suggested=True, include_superseded=True, _=auth
        )
    )
    assert len(res_with_sug["active_decisions"]) == 1
    assert len(res_with_sug["pending_suggestions"]) == 1

    res_no_sug = asyncio.run(
        operations_projects.get_project_decisions(
            req, "p1", include_suggested=False, include_superseded=False, _=auth
        )
    )
    assert res_no_sug["pending_suggestions"] == []

    monkeypatch.setattr(storage, "upsert_project_decision", lambda _s, **kw: {"created": kw})
    created = asyncio.run(
        operations_projects.create_project_decision(
            req,
            "p1",
            operations_projects.ProjectDecisionCreate(
                decision_key="db", title="DB", value="postgres", supersede_active=True
            ),
            _=auth,
        )
    )
    assert created["created"]["decision_key"] == "db"

    monkeypatch.setattr(
        storage,
        "update_project_decision_status",
        lambda _s, pid, did, **kw: {"pid": pid, "did": did, **kw},
    )
    patched = asyncio.run(
        operations_projects.patch_project_decision(
            req, "p1", "d1", operations_projects.ProjectDecisionPatch(status="pinned"), _=auth
        )
    )
    assert patched["status"] == "pinned"

    monkeypatch.setattr(storage, "update_project_decision_status", lambda *_a, **_kw: None)
    with pytest.raises(HTTPException) as exc404:
        asyncio.run(
            operations_projects.patch_project_decision(
                req, "p1", "d1", operations_projects.ProjectDecisionPatch(status="pinned"), _=auth
            )
        )
    assert exc404.value.status_code == 404

    def _raise_val(*_a: Any, **_kw: Any) -> Any:
        raise ValueError("bad transition")

    monkeypatch.setattr(storage, "update_project_decision_status", _raise_val)
    with pytest.raises(HTTPException) as exc400:
        asyncio.run(
            operations_projects.patch_project_decision(
                req, "p1", "d1", operations_projects.ProjectDecisionPatch(status="bad"), _=auth
            )
        )
    assert exc400.value.status_code == 400

    monkeypatch.setattr(storage, "export_project_decisions", lambda _s, pid: {"pid": pid})
    monkeypatch.setattr(storage, "list_accepted_versions", lambda _s, pid, limit=50: [{"v": limit}])
    assert asyncio.run(operations_projects.export_project_decisions_endpoint(req, "p1", _=auth)) == {
        "pid": "p1"
    }
    assert asyncio.run(operations_projects.get_project_versions(req, "p1", limit=5, _=auth)) == [
        {"v": 5}
    ]

    monkeypatch.setattr(
        storage, "prune_audit_tables", lambda _s, days: [{"table": "audit", "rows_deleted": days}]
    )
    pruned = asyncio.run(operations_projects.prune_audit(req, retention_days=None, _=auth))
    assert pruned["retention_days"] == 90
    assert pruned["total_rows_deleted"] == 90


def test_operations_projects_restore_version_branches(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_main(monkeypatch)
    auth = _make_auth()
    req = _make_request()
    payload = operations_projects.ProjectVersionRestoreRequest(
        new_workspace_id="ws-new", tested_recovery_migrations=["001.sql"]
    )

    monkeypatch.setattr(storage, "get_accepted_version", lambda *_a: None)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(operations_projects.restore_project_version(req, "p1", "v1", payload, _=auth))
    assert exc.value.status_code == 404

    monkeypatch.setattr(
        storage,
        "get_accepted_version",
        lambda *_a: {"data_plan": {}, "external_effects": {}},
    )
    with patch(
        "orchestrator.workspace.build_version_restore_plan",
        return_value={"migration_plan": [], "external_effects_plan": []},
    ):
        res_no_ws = asyncio.run(
            operations_projects.restore_project_version(req, "p1", "v1", payload, _=auth)
        )
    assert res_no_ws["restored_workspace"] is None
    assert res_no_ws["preserves_current_pointer"] is True

    monkeypatch.setattr(
        storage,
        "get_accepted_version",
        lambda *_a: {
            "workspace_id": "ws-old",
            "git_commit": "abc123",
            "data_plan": {"migration_files": ["001.sql"]},
            "external_effects": {"effects": ["webhook"]},
        },
    )
    fake_new_ws = SimpleNamespace(workspace_id="ws-new", base_commit="abc123")
    with (
        patch("orchestrator.workspace.MissionWorkspace.open", return_value=object()),
        patch(
            "orchestrator.workspace.MissionWorkspace.restore_version_to_new_workspace",
            return_value=fake_new_ws,
        ),
        patch("orchestrator.workspace.build_version_restore_plan", return_value={"plan": "ok"}),
    ):
        res_ok = asyncio.run(
            operations_projects.restore_project_version(req, "p1", "v1", payload, _=auth)
        )
    assert res_ok["restored_workspace"] == {"workspace_id": "ws-new", "base_commit": "abc123"}

    with (
        patch(
            "orchestrator.workspace.MissionWorkspace.open",
            side_effect=WorkspaceError("missing ws"),
        ),
        patch("orchestrator.workspace.build_version_restore_plan", return_value={"plan": "ok"}),
    ):
        res_err = asyncio.run(
            operations_projects.restore_project_version(req, "p1", "v1", payload, _=auth)
        )
    assert res_err["restored_workspace"] == {"error": "Workspace restore failed"}


# ---------------------------------------------------------------------------
# missions_actions.py
# ---------------------------------------------------------------------------


def test_missions_actions_spend_qc_and_clarify(monkeypatch: pytest.MonkeyPatch) -> None:
    auth = _make_auth()
    disabled_req = _make_request(SimpleNamespace(auto_transition_enabled=False))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(missions_actions.continue_mission_spend(disabled_req, "m-1", _=auth))
    assert exc.value.status_code == 409

    main_mod = _patch_main(monkeypatch)
    req = _make_request(redis=object())

    monkeypatch.setattr(storage, "approve_mission_spend_cap", lambda *_a: None)
    with pytest.raises(HTTPException) as exc404:
        asyncio.run(missions_actions.continue_mission_spend(req, "m-1", _=auth))
    assert exc404.value.status_code == 404

    def _bad_spend(*_a: Any) -> Any:
        raise ValueError("not paused")

    monkeypatch.setattr(storage, "approve_mission_spend_cap", _bad_spend)
    with pytest.raises(HTTPException) as exc409:
        asyncio.run(missions_actions.continue_mission_spend(req, "m-1", _=auth))
    assert exc409.value.status_code == 409

    monkeypatch.setattr(
        storage, "approve_mission_spend_cap", lambda *_a: _make_mission(state=MissionState.verified)
    )
    res = asyncio.run(missions_actions.continue_mission_spend(req, "m-1", _=auth))
    assert res.state == MissionState.verified
    main_mod.start_lifecycle_task.assert_called_once()

    # resolve_mission_qc_block branches
    with pytest.raises(HTTPException) as exc_dis:
        asyncio.run(missions_actions.resolve_mission_qc_block(disabled_req, "m-1", None, _=auth))
    assert exc_dis.value.status_code == 409

    monkeypatch.setattr(
        main_mod,
        "_fetch_existing_mission",
        AsyncMock(return_value=_make_mission(state=MissionState.running)),
    )
    with pytest.raises(HTTPException) as exc_state:
        asyncio.run(missions_actions.resolve_mission_qc_block(req, "m-1", None, _=auth))
    assert exc_state.value.status_code == 409

    monkeypatch.setattr(
        main_mod,
        "_fetch_existing_mission",
        AsyncMock(return_value=_make_mission(state=MissionState.verified, metadata={})),
    )
    with pytest.raises(HTTPException) as exc_noblock:
        asyncio.run(missions_actions.resolve_mission_qc_block(req, "m-1", None, _=auth))
    assert exc_noblock.value.status_code == 409

    blocked_meta = {
        "runtime_qc_report": {"verdict": "FAIL"},
        "qc_blocker_resolution": {"status": "awaiting_user"},
    }
    monkeypatch.setattr(
        main_mod,
        "_fetch_existing_mission",
        AsyncMock(return_value=_make_mission(state=MissionState.verified, metadata=blocked_meta)),
    )
    monkeypatch.setattr(storage, "update_mission_metadata", lambda *_a: None)
    with pytest.raises(HTTPException) as exc_none:
        asyncio.run(missions_actions.resolve_mission_qc_block(req, "m-1", None, _=auth))
    assert exc_none.value.status_code == 404

    updated_mission = _make_mission(state=MissionState.verified, metadata={"ok": True})
    monkeypatch.setattr(storage, "update_mission_metadata", lambda *_a: updated_mission)
    monkeypatch.setattr(storage, "insert_mission_event", lambda *_a: None)
    with patch("orchestrator.routes.missions_actions.record_audit_event", AsyncMock()):
        res_qc = asyncio.run(
            missions_actions.resolve_mission_qc_block(
                req,
                "m-1",
                MissionResolveQcBlockRequest(
                    operator_decision="Use pure fallback",
                    selected_options={"mode": "safe"},
                    max_repair_attempts=2,
                ),
                _=auth,
            )
        )
    assert res_qc.mission_id == "m-1"

    # clarify_mission branches
    with pytest.raises(HTTPException) as exc_cl:
        asyncio.run(
            missions_actions.clarify_mission(
                req, "m-1", MissionClarifyRequest(clarification="Use Python"), _=auth
            )
        )
    assert exc_cl.value.status_code == 409

    monkeypatch.setattr(
        main_mod,
        "_fetch_existing_mission",
        AsyncMock(return_value=_make_mission(state=MissionState.clarifying)),
    )
    monkeypatch.setattr(storage, "transition_mission_state", lambda *_a: None)
    with pytest.raises(HTTPException) as exc_tr:
        asyncio.run(
            missions_actions.clarify_mission(
                req, "m-1", MissionClarifyRequest(clarification="Use Python"), _=auth
            )
        )
    assert exc_tr.value.status_code == 409

    queued = _make_mission(state=MissionState.queued)
    monkeypatch.setattr(storage, "transition_mission_state", lambda *_a: queued)
    monkeypatch.setattr(
        main_mod, "emit_state_event", AsyncMock(side_effect=RuntimeError("redis down"))
    )
    with patch("orchestrator.routes.missions_actions.record_audit_event", AsyncMock()):
        res_cl = asyncio.run(
            missions_actions.clarify_mission(
                req, "m-1", MissionClarifyRequest(clarification="Use Python"), _=auth
            )
        )
    assert res_cl.state == MissionState.queued


def test_missions_actions_exports_artifacts_and_workspace(monkeypatch: pytest.MonkeyPatch) -> None:
    main_mod = _patch_main(monkeypatch)
    auth = _make_auth()
    req = _make_request()

    with patch("orchestrator.llm_cost_ledger.get_mission_token_usage", AsyncMock(return_value={"total_tokens": 5})):
        assert asyncio.run(missions_actions.get_mission_token_usage("m-1", req)) == {
            "total_tokens": 5
        }

    # helm / github actions
    monkeypatch.setattr(storage, "fetch_mission", lambda *_a: None)
    with pytest.raises(HTTPException):
        asyncio.run(missions_actions.export_mission_helm_chart("m-1", req))
    with pytest.raises(HTTPException):
        asyncio.run(missions_actions.export_mission_github_actions("m-1", req))

    monkeypatch.setattr(storage, "fetch_mission", lambda *_a: _make_mission())
    with patch("orchestrator.deploy_exporter.generate_helm_chart_archive", return_value=b"tgz"):
        helm = asyncio.run(missions_actions.export_mission_helm_chart("m-1", req))
    assert helm.body == b"tgz"
    with patch("orchestrator.deploy_exporter.generate_github_actions_workflow", return_value="name: ci"):
        gha = asyncio.run(missions_actions.export_mission_github_actions("m-1", req))
    assert b"name: ci" in gha.body

    # artifact selection and verification
    records = [
        _artifact_record(artifact_id="a-log", artifact_type="build_log", text="log"),
        _artifact_record(artifact_id="a-code", artifact_type="generated_code", text="print(1)"),
    ]
    assert missions_actions._select_mission_artifact_record(records, "build_log")["artifact_id"] == "a-log"
    assert missions_actions._select_mission_artifact_record(records, None)["artifact_id"] == "a-code"
    digest = hashlib.sha256(b"hello").hexdigest()
    verified = missions_actions._verify_artifact_record(
        _artifact_record(text="hello", verification={"artifact_digest_sha256": digest})
    )
    assert verified["verification"]["verified"] is True
    with patch("shared_runtime.crypto_signing.verify_payload", return_value=True):
        sig_ver = missions_actions._verify_artifact_record(
            _artifact_record(text="hello", verification={"signature_record": {"sig": "x"}})
        )
    assert sig_ver["verification"]["verified"] is True

    # zip builder with parsed tree + migration notes and fallback single file
    zip_resp = missions_actions._build_artifact_zip_response(
        "m-1",
        "m-1",
        {"artifact_id": "a1", "artifact_type": "generated_code", "language": "python"},
        "code",
        {"migration_notes_md": "# Notes"},
        lambda _t: [{"path": "app.py", "content": "x = 1"}],
    )
    with zipfile.ZipFile(io.BytesIO(zip_resp.body)) as zf:
        assert {"app.py", "MIGRATION_NOTES.md", "manifest.json"} <= set(zf.namelist())
    zip_fb = missions_actions._build_artifact_zip_response(
        "m-1",
        "m-1",
        {"artifact_id": "a1", "artifact_type": "generated_code", "language": "go"},
        "package main",
        None,
        lambda _t: [],
    )
    with zipfile.ZipFile(io.BytesIO(zip_fb.body)) as zf:
        assert "main.go" in zf.namelist()

    # download_mission_artifact branches
    fake_ws = SimpleNamespace(
        workspace_id="ws-1",
        base_commit="b1",
        branch_name="main",
        export_zip_bytes=lambda: b"PKzip",
        diff=lambda _ref: "diff --git",
        current_head=lambda: "h1",
        modified_files=lambda _ref: ["a.py"],
    )
    monkeypatch.setattr(missions_actions, "workspace_from_mission_metadata", lambda *_a, **_kw: fake_ws)
    ws_zip = asyncio.run(
        missions_actions.download_mission_artifact(req, "m-1", artifact_id=None, artifact_type=None, format="zip")
    )
    assert ws_zip.body == b"PKzip"

    monkeypatch.setattr(missions_actions, "workspace_from_mission_metadata", lambda *_a, **_kw: None)
    monkeypatch.setattr(storage, "get_build_artifact", lambda *_a: None)
    with pytest.raises(HTTPException):
        asyncio.run(
            missions_actions.download_mission_artifact(req, "m-1", artifact_id="missing", artifact_type=None, format="json")
        )
    monkeypatch.setattr(storage, "list_build_artifacts", lambda *_a: records)
    raw_resp = asyncio.run(
        missions_actions.download_mission_artifact(req, "m-1", artifact_id=None, artifact_type=None, format="raw")
    )
    assert raw_resp.body == b"print(1)"
    zip_no_ws = asyncio.run(
        missions_actions.download_mission_artifact(req, "m-1", artifact_id=None, artifact_type=None, format="zip")
    )
    assert zip_no_ws.media_type == "application/zip"
    json_rec = asyncio.run(
        missions_actions.download_mission_artifact(req, "m-1", artifact_id=None, artifact_type=None, format="json")
    )
    assert json_rec.artifact_id == "a-code"

    # export_mission_patch (ws json/raw + non-ws artifact fallback json/raw)
    monkeypatch.setattr(missions_actions, "workspace_from_mission_metadata", lambda *_a, **_kw: fake_ws)
    assert asyncio.run(missions_actions.export_mission_patch("m-1", req, format="json"))["patch"] == "diff --git"
    assert asyncio.run(missions_actions.export_mission_patch("m-1", req, format="raw")).body == b"diff --git"

    monkeypatch.setattr(missions_actions, "workspace_from_mission_metadata", lambda *_a, **_kw: None)
    with patch("orchestrator.deploy_exporter.generate_unified_patch_bundle", return_value="--- a\n+++ b"):
        assert asyncio.run(missions_actions.export_mission_patch("m-1", req, format="json"))["patch"].startswith("---")
        assert asyncio.run(missions_actions.export_mission_patch("m-1", req, format="raw")).media_type.startswith("text/x-diff")

    # sbom
    with patch("orchestrator.deploy_exporter.generate_cyclonedx_sbom", return_value={"bomFormat": "CycloneDX"}):
        assert asyncio.run(missions_actions.export_mission_sbom("m-1", req))["bomFormat"] == "CycloneDX"

    # workspace tree/file/diff/activations
    with patch("orchestrator.workspace_api.build_mission_workspace_tree", return_value={"files": []}):
        assert asyncio.run(missions_actions.get_mission_workspace_tree("m-1", req, _=auth)) == {"files": []}
    with patch("orchestrator.workspace_api.read_mission_workspace_file", return_value={"path": "a.py"}):
        assert asyncio.run(missions_actions.get_mission_workspace_file("m-1", req, path="a.py", _=auth)) == {"path": "a.py"}

    monkeypatch.setattr(missions_actions, "workspace_from_mission_metadata", lambda *_a, **_kw: fake_ws)
    assert asyncio.run(missions_actions.get_mission_workspace_diff("m-1", req, _=auth))["modified_files"] == ["a.py"]
    monkeypatch.setattr(missions_actions, "workspace_from_mission_metadata", lambda *_a, **_kw: None)
    monkeypatch.setattr(
        main_mod,
        "_fetch_existing_mission",
        AsyncMock(return_value=_make_mission(metadata={"generated_output": {"code": "x"}})),
    )
    with patch("orchestrator.deploy_exporter.generate_unified_patch_bundle", return_value="patch"):
        assert asyncio.run(missions_actions.get_mission_workspace_diff("m-1", req, _=auth))["diff"] == "patch"

    with patch("orchestrator.agent_harness.extract_mission_activations", return_value=[{"agent_id": "A"}]):
        acts = asyncio.run(missions_actions.get_mission_activations("m-1", req, _=auth))
    assert acts["count"] == 1


# ---------------------------------------------------------------------------
# missions_crud.py
# ---------------------------------------------------------------------------


def test_missions_crud_helpers_and_endpoints(monkeypatch: pytest.MonkeyPatch) -> None:
    # metadata update validation
    for bad_meta in (
        "not-dict",
        {"vault": {"k": "v"}},
        {"name": 123},
        {"name": "   "},
        {"name": "a" * 161},
        {"notes": 123},
        {"notes": "n" * 2001},
        {"tags": "bad"},
        {"tags": [123]},
        {"tags": ["t" * 65]},
        {"tags": [f"t{i}" for i in range(21)]},
        {"archived": "yes"},
        {},
    ):
        with pytest.raises(HTTPException) as exc:
            missions_crud._extract_operator_metadata_updates(bad_meta)  # type: ignore[arg-type]
        assert exc.value.status_code == 400

    parsed = missions_crud._extract_operator_metadata_updates(
        {"operator_name": "My App", "notes": " note ", "tags": ["a", "  "], "archived": True}
    )
    assert parsed == {
        "operator_name": "My App",
        "name": "My App",
        "notes": "note",
        "tags": ["a"],
        "archived": True,
    }
    parsed_name = missions_crud._extract_operator_metadata_updates({"name": "Alpha"})
    assert parsed_name["operator_name"] == "Alpha"

    # charter resolution error
    payload_bad = MissionCreate(
        mission_id="m-bad", prompt="build app", metadata={"mission_type": "NOT_REAL_TYPE"}
    )
    with pytest.raises(HTTPException) as exc422:
        missions_crud._resolve_mission_charter(payload_bad, dict(payload_bad.metadata))
    assert exc422.value.status_code == 422

    # create_mission vault unavailable
    main_mod = _patch_main(monkeypatch)
    auth = _make_auth()
    req_no_redis = _make_request(redis=None)
    vault_payload = MissionCreate(
        mission_id="m-v",
        prompt="build app",
        metadata={"vault": {"openai_api_key": "sk-test-secret"}},
    )
    with pytest.raises(HTTPException) as exc503:
        asyncio.run(missions_crud.create_mission(req_no_redis, vault_payload, _auth=auth))
    assert exc503.value.status_code == 503

    # create_mission success
    req = _make_request(redis=object())
    monkeypatch.setattr(missions_facade, "bind_mission_workspace", lambda *_a, **_kw: None)
    monkeypatch.setattr(missions_facade, "record_audit_event", AsyncMock())
    monkeypatch.setattr(missions_facade.storage, "upsert_mission", lambda *_a: None)
    monkeypatch.setattr(missions_facade.storage, "insert_mission_event", lambda *_a: None)
    monkeypatch.setattr(main_mod, "emit_state_event", AsyncMock(side_effect=RuntimeError("boom")))
    create_payload = MissionCreate(
        mission_id="m-new",
        prompt="build a calculator",
        requested_target_language="python",
        metadata={"vault": {"openai_api_key": "sk-test"}, "mission_type": "BUILD_NEW"},
    )
    with patch("orchestrator.routes.missions_crud.store_vault", AsyncMock(return_value=True)):
        created = asyncio.run(missions_crud.create_mission(req, create_payload, _auth=auth))
    assert created.mission_id == "m-new"
    main_mod.start_lifecycle_task.assert_called_once()

    # get/patch/list/events
    assert asyncio.run(missions_crud.get_mission(req, "m-1", _auth=auth)).mission_id == "m-1"
    monkeypatch.setattr(
        storage, "merge_mission_metadata_fields", lambda *_a: _make_mission(metadata={"name": "New"})
    )
    patched = asyncio.run(
        missions_crud.patch_mission_metadata(
            req, "m-1", missions_crud.MissionMetadataPatchRequest(metadata={"name": "New"}), _auth=auth
        )
    )
    assert patched.metadata["name"] == "New"

    monkeypatch.setattr(storage, "merge_mission_metadata_fields", lambda *_a: None)
    with pytest.raises(HTTPException) as exc404:
        asyncio.run(
            missions_crud.patch_mission_metadata(
                req, "m-1", missions_crud.MissionMetadataPatchRequest(metadata={"name": "New"}), _auth=auth
            )
        )
    assert exc404.value.status_code == 404

    monkeypatch.setattr(storage, "list_missions", lambda *_a: [_make_mission()])
    assert len(asyncio.run(missions_crud.list_missions(req, limit=5))) == 1

    ev = MissionEvent(
        mission_id="m-1",
        previous_state=MissionState.intake,
        new_state=MissionState.queued,
        event_type="MISSION_QUEUED",
        ts=datetime.now(UTC),
    )
    monkeypatch.setattr(storage, "list_mission_events", lambda *_a: [ev])
    assert asyncio.run(missions_crud.get_mission_events(req, "m-1", limit=5))[0]["event_type"] == "MISSION_QUEUED"

    # public runtime qc
    monkeypatch.setattr(storage, "get_runtime_qc_report", lambda *_a: None)
    with pytest.raises(HTTPException) as exc_qc:
        asyncio.run(missions_crud.get_public_runtime_qc(req, "m-1"))
    assert exc_qc.value.status_code == 404

    monkeypatch.setattr(
        main_mod,
        "_fetch_existing_mission",
        AsyncMock(
            return_value=_make_mission(
                metadata={"runtime_qc_report": {"verdict": "PASS", "qc_assessment": {"qc_verdict": "PASS"}}}
            )
        ),
    )
    qc = asyncio.run(missions_crud.get_public_runtime_qc(req, "m-1"))
    assert qc["verdict"] == "PASS"

    # update_mission_state branches
    monkeypatch.setattr(storage, "transition_mission_state", lambda *_a: None)
    with pytest.raises(HTTPException) as exc_st:
        asyncio.run(
            missions_crud.update_mission_state(
                req, "m-1", MissionStateUpdate(new_state=MissionState.failed), _auth=auth
            )
        )
    assert exc_st.value.status_code == 409

    fake_task = MagicMock()
    req.app.state.active_mission_tasks["m-1"] = fake_task
    monkeypatch.setattr(storage, "transition_mission_state", lambda *_a: _make_mission(state=MissionState.failed))
    with patch("orchestrator.routes.missions_crud.record_audit_event", AsyncMock()):
        st_failed = asyncio.run(
            missions_crud.update_mission_state(
                req,
                "m-1",
                MissionStateUpdate(expected_state=MissionState.running, new_state=MissionState.failed),
                _auth=auth,
            )
        )
    assert st_failed.state == MissionState.failed
    fake_task.cancel.assert_called_once()

    monkeypatch.setattr(storage, "transition_mission_state", lambda *_a: _make_mission(state=MissionState.queued))
    with patch("orchestrator.routes.missions_crud.record_audit_event", AsyncMock()):
        st_q = asyncio.run(
            missions_crud.update_mission_state(
                req, "m-1", MissionStateUpdate(new_state=MissionState.queued), _auth=auth
            )
        )
    assert st_q.state == MissionState.queued


# ---------------------------------------------------------------------------
# internal_missions.py
# ---------------------------------------------------------------------------


def test_internal_missions_routes(monkeypatch: pytest.MonkeyPatch) -> None:
    main_mod = _patch_main(monkeypatch)
    auth = _make_auth()
    req = _make_request()

    monkeypatch.setattr(internal_facade, "record_audit_event", AsyncMock())
    monkeypatch.setattr(
        internal_facade.storage,
        "upsert_pod_assignment",
        lambda *_a: {"mission_id": "m-1", "pod_name": "pod_a"},
    )
    pod_res = asyncio.run(
        internal_missions.upsert_pod_assignment(
            req, PodAssignmentUpsert(mission_id="m-1", pod_name="pod_a"), _=auth
        )
    )
    assert pod_res["pod_name"] == "pod_a"

    def _raise_conflict(*_a: Any) -> Any:
        raise storage.PodAssignmentConflictError({"pod_name": "pod_b"})

    monkeypatch.setattr(internal_facade.storage, "upsert_pod_assignment", _raise_conflict)
    with pytest.raises(HTTPException) as exc409:
        asyncio.run(
            internal_missions.upsert_pod_assignment(
                req, PodAssignmentUpsert(mission_id="m-1", pod_name="pod_a"), _=auth
            )
        )
    assert exc409.value.status_code == 409

    # create_pm_feature_contract
    with pytest.raises(HTTPException) as exc400:
        asyncio.run(internal_missions.create_pm_feature_contract(req, {"prompt": "hi"}, _=auth))
    assert exc400.value.status_code == 400

    monkeypatch.setattr(
        internal_facade,
        "generate_pm_feature_contract",
        AsyncMock(return_value={"title": "App", "source": "llm", "model": "m", "model_provider": "p"}),
    )
    monkeypatch.setattr(internal_facade, "build_mission_charter", lambda **_kw: {"charter": "ok"})
    with (
        patch("orchestrator.workspace.MissionWorkspace.open", return_value=object()),
        patch("orchestrator.workspace_indexer.load_workspace_index", return_value={"files": []}),
        patch("orchestrator.aim_generator.load_workspace_aim", return_value={"primary_language": "py"}),
        patch("orchestrator.workspace_indexer.search_workspace_chunks", return_value=[{"path": "a.py"}]),
    ):
        pm_res = asyncio.run(
            internal_missions.create_pm_feature_contract(
                req,
                {
                    "prompt": "Port this service to Go",
                    "mission_type": "PORT",
                    "requestedTargetLanguage": "go",
                    "workspace_id": "ws-1",
                },
                _=auth,
            )
        )
    assert pm_res["source"] == "llm"

    def _bad_charter(**_kw: Any) -> Any:
        raise ValueError("invalid charter")

    monkeypatch.setattr(internal_facade, "build_mission_charter", _bad_charter)
    with (
        patch("orchestrator.workspace.MissionWorkspace.open", side_effect=WorkspaceError("nope")),
        pytest.raises(HTTPException) as exc422,
    ):
        asyncio.run(
            internal_missions.create_pm_feature_contract(
                req, {"prompt": "Build an app", "workspace_id": "ws-bad"}, _=auth
            )
        )
    assert exc422.value.status_code == 422

    # SOW & broker health
    with pytest.raises(HTTPException):
        asyncio.run(internal_missions.create_approved_sow(req, {}, _=auth))
    with patch("orchestrator.sow_store.save_approved_sow", return_value={"sow_id": "s1"}):
        assert asyncio.run(
            internal_missions.create_approved_sow(req, {"feature_contract": {"title": "T"}}, _=auth)
        ) == {"sow_id": "s1"}
    with patch("orchestrator.sow_store.save_approved_sow", side_effect=ValueError("unpriced")):
        with pytest.raises(HTTPException) as exc_sow:
            asyncio.run(
                internal_missions.create_approved_sow(req, {"feature_contract": {"title": "T"}}, _=auth)
            )
        assert exc_sow.value.status_code == 422
    with patch("orchestrator.sow_store.load_approved_sow", return_value=None):
        with pytest.raises(HTTPException) as exc_ns:
            asyncio.run(internal_missions.get_approved_sow(req, "s1", _=auth))
        assert exc_ns.value.status_code == 404
    with patch("orchestrator.sow_store.load_approved_sow", return_value={"sow_id": "s1"}):
        assert asyncio.run(internal_missions.get_approved_sow(req, "s1", _=auth)) == {"sow_id": "s1"}

    monkeypatch.setattr(internal_facade, "get_provider_health_summary", lambda: {"gemini": "ok"})
    assert asyncio.run(internal_missions.get_broker_provider_health(_=auth)) == {"gemini": "ok"}

    # pod assignment, chain trace, testdata, runtime qc
    monkeypatch.setattr(internal_facade.storage, "get_pod_assignment", lambda *_a: None)
    with pytest.raises(HTTPException):
        asyncio.run(internal_missions.get_pod_assignment(req, "m-1", _auth=auth))
    monkeypatch.setattr(internal_facade.storage, "get_pod_assignment", lambda *_a: {"pod_name": "pod_a"})
    assert asyncio.run(internal_missions.get_pod_assignment(req, "m-1", _auth=auth)) == {"pod_name": "pod_a"}

    monkeypatch.setattr(internal_facade.storage, "list_logicnodes", lambda *_a: [])
    monkeypatch.setattr(internal_facade.storage, "list_mission_events", lambda *_a: [])
    monkeypatch.setattr(internal_facade.storage, "list_build_artifacts", lambda *_a: [])
    monkeypatch.setattr(internal_facade, "_build_mission_chain_trace", lambda **_kw: {"trace": True})
    assert asyncio.run(internal_missions.get_chain_trace(req, "m-1", _auth=auth)) == {"trace": True}

    monkeypatch.setattr(internal_facade.storage, "get_testdata_manifest", lambda *_a: None)
    with pytest.raises(HTTPException):
        asyncio.run(internal_missions.get_mission_testdata_manifest(req, "m-1", _auth=auth))
    monkeypatch.setattr(internal_facade.storage, "get_testdata_manifest", lambda *_a: {"m": 1})
    assert asyncio.run(internal_missions.get_mission_testdata_manifest(req, "m-1", _auth=auth)) == {"m": 1}

    monkeypatch.setattr(internal_facade.storage, "get_runtime_qc_report", lambda *_a: None)
    with pytest.raises(HTTPException):
        asyncio.run(internal_missions.get_mission_runtime_qc(req, "m-1", _auth=auth))
    monkeypatch.setattr(
        main_mod,
        "_fetch_existing_mission",
        AsyncMock(return_value=_make_mission(metadata={"runtime_qc_report": {"verdict": "PASS"}, "testdata_manifest": {"x": 1}})),
    )
    monkeypatch.setattr(internal_facade.storage, "get_testdata_manifest", lambda *_a: None)
    assert asyncio.run(internal_missions.get_mission_testdata_manifest(req, "m-1", _auth=auth))["source"] == "mission_metadata"
    assert asyncio.run(internal_missions.get_mission_runtime_qc(req, "m-1", _auth=auth))["source"] == "mission_metadata"

    # refined-ir
    with pytest.raises(HTTPException):
        asyncio.run(internal_missions.record_refined_ir_module(req, "m-1", {"fns": "bad"}, _=auth))
    monkeypatch.setattr(internal_facade.storage, "update_mission_metadata", lambda *_a: _make_mission())
    rir = asyncio.run(
        internal_missions.record_refined_ir_module(
            req,
            "m-1",
            {
                "projection_method": "ast_v1",
                "module": {"name": "mod"},
                "fns": [
                    {"projection_method": "other"},
                    {"projection_method": "ast_v1", "tests": {}},
                    {
                        "fn_id": "f1",
                        "name": "add",
                        "projection_method": "ast_v1",
                        "tests": {"equivalence_vectors": [{"out": {"executable": True}}]},
                    },
                ],
            },
            _=auth,
        )
    )
    assert rir["executable_function_count"] == 1
    assert rir["executable_vector_count"] == 1

    # partition results
    with pytest.raises(HTTPException):
        asyncio.run(internal_missions.upsert_partition_result(req, "m-1", {}, _=auth))
    monkeypatch.setattr(internal_facade.storage, "record_partition_result", lambda *_a: None)
    with pytest.raises(HTTPException):
        asyncio.run(
            internal_missions.upsert_partition_result(
                req, "m-1", {"partition_id": "p1", "agent_id": "A1"}, _=auth
            )
        )
    part_mission = _make_mission(
        state=MissionState.running,
        metadata={"scaling_merge_complete": True, "partition_results": {"p1": {}}},
    )
    monkeypatch.setattr(internal_facade.storage, "record_partition_result", lambda *_a: part_mission)
    part = asyncio.run(
        internal_missions.upsert_partition_result(
            req, "m-1", {"partition_id": "p1", "agent_id": "A1"}, _=auth
        )
    )
    assert part["scaling_complete"] is True
    main_mod.start_lifecycle_task.assert_called_once()


# ---------------------------------------------------------------------------
# internal_admin.py
# ---------------------------------------------------------------------------


def test_internal_admin_routes(monkeypatch: pytest.MonkeyPatch) -> None:
    main_mod = _patch_main(
        monkeypatch,
        _upsert_agent_heartbeat=AsyncMock(return_value={"agent_id": "A1", "state_changed": True}),
    )
    auth = _make_auth()
    req = _make_request()
    monkeypatch.setattr(internal_facade, "record_audit_event", AsyncMock())

    async def _fetch_one(_app: Any, mid: str) -> MissionRecord:
        if mid == "missing":
            raise HTTPException(status_code=404, detail="missing")
        return _make_mission(mission_id=mid)

    monkeypatch.setattr(main_mod, "_fetch_existing_mission", _fetch_one)
    hb = asyncio.run(
        internal_admin.upsert_agent_heartbeat(
            req,
            AgentHeartbeatUpsert(agent_id="A1", state="active", active_mission_ids=["m-1", "missing"]),
            _=auth,
        )
    )
    assert hb["agent_id"] == "A1"
    internal_facade.record_audit_event.assert_awaited_once()

    with patch("orchestrator.prompt_registry.list_prompts", return_value=[{"id": "p1"}]):
        reg = asyncio.run(internal_admin.get_prompt_registry())
    assert reg["count"] == 1

    mgr = SimpleNamespace(
        create_diagnostic_bundle=AsyncMock(return_value="/tmp/diag.tar.gz"),
        run_full_backup=AsyncMock(return_value="/tmp/backup.tar.gz"),
    )
    with patch("orchestrator.system_maintenance.get_maintenance_manager", return_value=mgr):
        diag = asyncio.run(internal_admin.create_diagnostics(req, mission_id="m-1", _=auth))
        bak = asyncio.run(internal_admin.trigger_backup(req, _=auth))
    assert diag["ok"] is True
    assert bak["ok"] is True

    mgr.run_full_backup = AsyncMock(return_value="ERROR: Stores directory not found")
    with (
        patch("orchestrator.system_maintenance.get_maintenance_manager", return_value=mgr),
        pytest.raises(HTTPException) as exc500,
    ):
        asyncio.run(internal_admin.trigger_backup(req, _=auth))
    assert exc500.value.status_code == 500


# ---------------------------------------------------------------------------
# internal_audits.py
# ---------------------------------------------------------------------------


def test_internal_audits_routes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ARTIFACT_SIGNING_TRUSTED_PUBLIC_KEYS_PEM", raising=False)
    monkeypatch.delenv("ARTIFACT_SIGNING_PUBLIC_KEY_PATH", raising=False)
    main_mod = _patch_main(monkeypatch)
    auth = _make_auth()
    cfg = SimpleNamespace(environment="development", neo4j_enabled=True, object_storage_enabled=True)
    req = _make_request(cfg)
    monkeypatch.setattr(internal_facade, "record_audit_event", AsyncMock(return_value={"event_id": "e1"}))

    ev_res = asyncio.run(
        internal_audits.create_audit_event(
            req,
            AgentActionEventUpsert(
                mission_id="m-1",
                agent_id="A1",
                service_name="orchestrator",
                event_type="TEST",
                started_at=datetime.now(UTC),
                ended_at=datetime.now(UTC),
            ),
            _auth=auth,
        )
    )
    assert ev_res == {"event_id": "e1"}

    monkeypatch.setattr(internal_facade.storage, "list_mission_agent_action_events", lambda *_a: [{"e": 1}])
    assert asyncio.run(internal_audits.get_mission_audit_events(req, "m-1", _auth=auth)) == [{"e": 1}]

    # audit reports: invalid sig, prod unsigned, mirror ok, legal hold, generic mirror error
    monkeypatch.setattr(internal_facade.storage, "upsert_audit_report", lambda *_a: {"audit_id": "aud-1"})
    with (
        patch("shared_runtime.crypto_signing.verify_payload", return_value=False),
        pytest.raises(HTTPException) as exc422,
    ):
        asyncio.run(
            internal_audits.upsert_audit_report(
                req,
                AuditReportUpsert(
                    mission_id="m-1",
                    audit_id="aud-1",
                    status="PASS",
                    report={"signature_record": {"sig": "bad"}},
                ),
                _auth=auth,
            )
        )
    assert exc422.value.status_code == 422

    prod_req = _make_request(SimpleNamespace(environment="production", neo4j_enabled=False, object_storage_enabled=False))
    with pytest.raises(HTTPException) as exc_prod:
        asyncio.run(
            internal_audits.upsert_audit_report(
                prod_req,
                AuditReportUpsert(mission_id="m-1", audit_id="aud-1", status="PASS", report={}),
                _auth=auth,
            )
        )
    assert exc_prod.value.status_code == 422

    res_rep = asyncio.run(
        internal_audits.upsert_audit_report(
            req,
            AuditReportUpsert(mission_id="m-1", audit_id="aud-1", status="PASS", report={"ok": True}),
            _auth=auth,
        )
    )
    assert res_rep["object_storage_mirror"]["stored"] is True

    monkeypatch.setattr(
        main_mod,
        "_run_optional_mirror_write",
        AsyncMock(side_effect=internal_facade.object_store.LegalHoldUnavailableError("no hold")),
    )
    res_lh = asyncio.run(
        internal_audits.upsert_audit_report(
            req,
            AuditReportUpsert(mission_id="m-1", audit_id="aud-1", status="PASS", report={"ok": True}),
            _auth=auth,
        )
    )
    assert res_lh["object_storage_mirror"]["legal_hold_refused"] is True

    monkeypatch.setattr(
        main_mod,
        "_run_optional_mirror_write",
        AsyncMock(side_effect=RuntimeError("s3 down")),
    )
    res_err = asyncio.run(
        internal_audits.upsert_audit_report(
            req,
            AuditReportUpsert(mission_id="m-1", audit_id="aud-1", status="PASS", report={"ok": True}),
            _auth=auth,
        )
    )
    assert res_err["object_storage_mirror"]["stored"] is False

    # review approvals
    now = datetime.now(UTC)
    monkeypatch.setattr(
        internal_facade.storage,
        "upsert_review_approval",
        lambda _s, aid, scope, fp, summary, meta, digest, backend, app_at, exp_at, hmac_d: {
            "approval_id": aid,
            "scope": scope,
            "fingerprint": fp,
            "summary": summary,
            "metadata": meta,
            "receipt_digest": digest,
            "storage_backend": backend,
            "approved_at": app_at,
            "expires_at": exp_at,
            "hmac_digest": hmac_d,
            "updated_at": now.isoformat(),
        },
    )
    app_res = asyncio.run(
        internal_audits.create_review_approval(
            req,
            ReviewApprovalUpsert(scope="repo", fingerprint="a" * 16, summary="Looks good", expires_at=now),
            _=auth,
        )
    )
    assert "record_path" in app_res

    with pytest.raises(HTTPException):
        asyncio.run(
            internal_audits.create_review_approval(
                req,
                ReviewApprovalUpsert(scope="repo", fingerprint="a" * 16, summary="   "),
                _=auth,
            )
        )

    monkeypatch.setattr(internal_facade.storage, "get_review_approval", lambda *_a: None)
    with pytest.raises(HTTPException):
        asyncio.run(internal_audits.get_review_approval(req, "missing", _=auth))
    monkeypatch.setattr(internal_facade.storage, "get_review_approval", lambda *_a: app_res)
    assert asyncio.run(internal_audits.get_review_approval(req, app_res["approval_id"], _=auth))["scope"] == "repo"

    # audit reports/artifacts & build artifacts
    monkeypatch.setattr(internal_facade.storage, "list_audit_reports", lambda *_a: [{"id": "r1"}])
    assert asyncio.run(internal_audits.get_audit_reports(req, "m-1", _auth=auth)) == [{"id": "r1"}]

    assert asyncio.run(internal_audits.get_audit_artifacts(prod_req, "m-1", _auth=auth)) == []
    monkeypatch.setattr(internal_facade.object_store, "list_audit_artifacts", lambda *_a: [{"k": "v"}])
    assert asyncio.run(internal_audits.get_audit_artifacts(req, "m-1", _auth=auth)) == [{"k": "v"}]
    monkeypatch.setattr(
        internal_facade.object_store,
        "list_audit_artifacts",
        MagicMock(side_effect=RuntimeError("down")),
    )
    assert asyncio.run(internal_audits.get_audit_artifacts(req, "m-1", _auth=auth)) == []

    monkeypatch.setattr(internal_facade.storage, "list_build_artifacts", lambda *_a: [_artifact_record()])
    assert len(asyncio.run(internal_audits.get_build_artifacts(req, "m-1", _auth=auth))) == 1

    monkeypatch.setattr(internal_facade.storage, "get_build_artifact", lambda *_a: None)
    with pytest.raises(HTTPException):
        asyncio.run(internal_audits.get_build_artifact(req, "m-1", "a1", _auth=auth))

    s3_rec = _artifact_record(storage_backend="s3", storage_ref="missions/m-1/a1")
    monkeypatch.setattr(internal_facade.storage, "get_build_artifact", lambda *_a: s3_rec)
    with patch("orchestrator.object_store.get_presigned_url", return_value="https://example.test/obj"):
        redir = asyncio.run(internal_audits.get_build_artifact(req, "m-1", "a1", _auth=auth))
    assert redir.status_code == 302
    with (
        patch("orchestrator.object_store.get_presigned_url", side_effect=RuntimeError("boto")),
        pytest.raises(HTTPException) as exc502,
    ):
        asyncio.run(internal_audits.get_build_artifact(req, "m-1", "a1", _auth=auth))
    assert exc502.value.status_code == 502

    digest = hashlib.sha256(b"payload").hexdigest()
    monkeypatch.setattr(
        internal_facade.storage,
        "get_build_artifact",
        lambda *_a: _artifact_record(text="payload", verification={"bundle_digest_sha256": digest}),
    )
    rec_digest = asyncio.run(internal_audits.get_build_artifact(req, "m-1", "a1", _auth=auth))
    assert rec_digest.verification["verified"] is True

    monkeypatch.setattr(
        internal_facade.storage,
        "get_build_artifact",
        lambda *_a: _artifact_record(text="payload", verification={"signature_record": {"s": "1"}}),
    )
    with patch("shared_runtime.crypto_signing.verify_payload", return_value=True):
        rec_sig = asyncio.run(internal_audits.get_build_artifact(req, "m-1", "a1", _auth=auth))
    assert rec_sig.verification["verified"] is True


# ---------------------------------------------------------------------------
# knowledge_packs.py
# ---------------------------------------------------------------------------


def test_knowledge_packs_routes_and_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    disabled_req = _make_request(SimpleNamespace(knowledge_packs_enabled=False))
    with pytest.raises(HTTPException) as exc503:
        knowledge_packs._build_service(disabled_req)
    assert exc503.value.status_code == 503

    req_extra = _make_request(
        SimpleNamespace(
            knowledge_packs_enabled=True,
            knowledge_packs_dir="knowledge/packs",
            knowledge_packs_extra_dir="extra/packs",
            qdrant_enabled=True,
            milvus_enabled=False,
            neo4j_enabled=True,
        ),
        headers={"x-operator-id": "alice smith@org"},
    )
    built = knowledge_packs._build_service(req_extra)
    assert len(built.extra_catalog_dirs) == 1
    # v3.0.0: verified auth claims always win over the x-operator-id header;
    # the header is honored only for trusted internal/admin callers.
    assert knowledge_packs._actor_id(SimpleNamespace(subject="bob"), req_extra) == "bob"
    assert knowledge_packs._actor_id(SimpleNamespace(subject="bob"), None) == "bob"
    assert knowledge_packs._actor_id(_make_auth(), None) == "operator"
    assert knowledge_packs._actor_id(_make_auth(), req_extra) == "alicesmith@org"
    assert (
        knowledge_packs._actor_id(AuthContext(api_key="k", roles={"read"}), req_extra)
        == "operator"
    )
    assert (
        knowledge_packs._actor_id(
            AuthContext(api_key="k", roles={"admin"}, operator_id="carol@org"), req_extra
        )
        == "carol@org"
    )

    assert knowledge_packs._handle_domain_error(NotFoundError("missing")).status_code == 404
    assert knowledge_packs._handle_domain_error(
        PackValidationError("bad", errors=[{"err": "x"}])
    ).status_code == 400
    for cls in (
        IdempotencyConflictError,
        LabelConflictError,
        GenerationConflictError,
        DigestMismatchError,
        InvalidStateError,
    ):
        assert knowledge_packs._handle_domain_error(cls("conflict")).status_code == 409
    assert knowledge_packs._handle_domain_error(RuntimeError("boom")) is not None

    fake_store = SimpleNamespace(
        get_pack=lambda _k: {"active_revision_id": "rev-1"},
        list_revisions=lambda _k: [{"revision_id": "rev-1"}],
        list_jobs=lambda revision_id=None: [{"target_store": "qdrant", "state": "verified"}],
    )
    fake_svc = SimpleNamespace(
        catalog_dir="knowledge/packs",
        store=fake_store,
        list_packs=lambda: [{"pack_id": "p1"}],
        preview=lambda *_a, **_kw: {"pack_id": "p1"},
        stage=lambda *_a, **_kw: {"import_id": "imp-1"},
        approve=lambda **_kw: {"state": "approved"},
        publish=lambda **_kw: {"state": "published"},
        query=lambda *_a, **_kw: {"results": []},
        rollback=lambda **_kw: {"generation": 2},
        revoke=lambda **_kw: {"auth_epoch": 2},
        upload_archive=lambda *_a, **_kw: {"pack_id": "custom"},
    )
    monkeypatch.setattr(knowledge_packs, "_build_service", lambda _r: fake_svc)
    auth = _make_auth()
    req = _make_request()
    digest = "a" * 64

    assert knowledge_packs.list_knowledge_packs(req, auth)["count"] == 1
    assert knowledge_packs.preview_knowledge_pack(
        knowledge_packs.PreviewRequest(pack_name="p1"), req, auth
    )["pack_id"] == "p1"
    assert knowledge_packs.stage_knowledge_pack(
        knowledge_packs.StageRequest(pack_name="p1", idempotency_key="k1"), req, auth
    )["import_id"] == "imp-1"
    assert knowledge_packs.approve_knowledge_pack(
        knowledge_packs.ApproveRequest(import_id="imp-1", expected_digest=digest), req, auth
    )["state"] == "approved"
    assert knowledge_packs.publish_knowledge_pack(
        knowledge_packs.PublishRequest(import_id="imp-1", expected_generation=0, expected_digest=digest),
        req,
        auth,
    )["state"] == "published"
    assert knowledge_packs.query_knowledge_packs(
        knowledge_packs.QueryRequest(query="test", review_import_id="imp-1"), req, auth
    ) == {"results": []}
    with patch("orchestrator.knowledge_pack_worker.hybrid_query_packs", return_value={"backend_used": "cache"}):
        assert knowledge_packs.query_knowledge_packs(
            knowledge_packs.QueryRequest(query="test"), req, auth
        )["backend_used"] == "cache"
    assert knowledge_packs.rollback_knowledge_pack(
        knowledge_packs.RollbackRequest(pack_key="organization/default/p1", target_revision_id="r1", expected_generation=1),
        req,
        auth,
    )["generation"] == 2
    assert knowledge_packs.revoke_knowledge_pack(
        knowledge_packs.RevokeRequest(pack_key="organization/default/p1", doc_version_id="d1", reason="old"),
        req,
        auth,
    )["auth_epoch"] == 2
    revs = knowledge_packs.get_knowledge_pack_revisions("p1", req, _auth=auth)
    assert revs["store_status"]["qdrant"] == "verified"

    with pytest.raises(HTTPException) as exc_b64:
        knowledge_packs.upload_knowledge_pack(
            knowledge_packs.UploadRequest(archive_b64="!!!invalid!!!"), req, auth
        )
    assert exc_b64.value.status_code == 400
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("manifest.json", json.dumps({"pack_id": "p"}))
    up = knowledge_packs.upload_knowledge_pack(
        knowledge_packs.UploadRequest(archive_b64=base64.b64encode(buf.getvalue()).decode("ascii")),
        req,
        auth,
    )
    assert up["pack_id"] == "custom"

    with patch("orchestrator.knowledge_pack_worker.process_pending_jobs", return_value={"verified": 1}):
        jobs = knowledge_packs.process_knowledge_pack_jobs(
            knowledge_packs.ProcessJobsRequest(revision_id="rev-1", limit=10), req, auth
        )
    assert jobs["verified"] == 1

    # error paths across mutating routes
    def _fail(*_a: Any, **_kw: Any) -> Any:
        raise NotFoundError("nope")

    err_svc = SimpleNamespace(
        store=fake_store,
        preview=_fail,
        stage=_fail,
        approve=_fail,
        publish=_fail,
        query=_fail,
        rollback=_fail,
        revoke=_fail,
        upload_archive=_fail,
    )
    monkeypatch.setattr(knowledge_packs, "_build_service", lambda _r: err_svc)
    for fn, body in (
        (knowledge_packs.preview_knowledge_pack, knowledge_packs.PreviewRequest(pack_name="p1")),
        (knowledge_packs.stage_knowledge_pack, knowledge_packs.StageRequest(pack_name="p1", idempotency_key="k1")),
        (knowledge_packs.approve_knowledge_pack, knowledge_packs.ApproveRequest(import_id="i", expected_digest=digest)),
        (knowledge_packs.publish_knowledge_pack, knowledge_packs.PublishRequest(import_id="i", expected_generation=0, expected_digest=digest)),
        (knowledge_packs.query_knowledge_packs, knowledge_packs.QueryRequest(query="q", review_import_id="i")),
        (knowledge_packs.rollback_knowledge_pack, knowledge_packs.RollbackRequest(pack_key="organization/default/p", target_revision_id="r", expected_generation=0)),
        (knowledge_packs.revoke_knowledge_pack, knowledge_packs.RevokeRequest(pack_key="organization/default/p", doc_version_id="d", reason="r")),
        (knowledge_packs.upload_knowledge_pack, knowledge_packs.UploadRequest(archive_b64=base64.b64encode(b"zip").decode("ascii"))),
    ):
        with pytest.raises(HTTPException) as exc:
            fn(body, req, auth)
        assert exc.value.status_code == 404
