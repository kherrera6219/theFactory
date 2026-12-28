"""Stage 0 foundation unit tests: gateway router registry, worktree git exclude, events, and flags."""

from __future__ import annotations

import subprocess
import typing
from datetime import UTC, datetime
from pathlib import Path

import pytest
from api_gateway.routers.registry import register_gateway_routers
from fastapi import FastAPI
from fastapi.testclient import TestClient
from orchestrator import feature_flags
from orchestrator.models import EventType, MissionEvent, MissionState
from orchestrator.settings import load_settings
from orchestrator.workspace_git import (
    WORKSPACE_INTERNAL_DIR,
    WORKSPACE_META_FILENAME,
    WorkspaceError,
    _resolve_git_exclude_path,
    _write_git_exclude,
)

STAGE0_EVENT_TYPES: tuple[str, ...] = (
    "LOCAL_GIT_BRANCH_PUSHED",
    "SPRINT_CREATED",
    "SPRINT_APPROVED",
    "MERGE_QUEUE_ENQUEUED",
    "MERGE_QUEUE_MERGED",
    "MERGE_QUEUE_CONFLICT_ESCALATED",
    "MERGE_QUEUE_GATE_FAILED",
    "EPIC_CONTRACT_PINNED",
    "EPIC_INTEGRATION_VERIFIED",
    "MISSION_CTO_REVIEW_APPLIED",
    "WORKFLOW_RECORDING_SAVED",
    "WORKFLOW_REPLAY_COMPLETED",
    "POSTMORTEM_PLAYBOOK_STAGED",
    "NIGHTSHIFT_RUN_COMPLETED",
    "NIGHTSHIFT_PROPOSAL_CREATED",
    "NIGHTSHIFT_PROPOSAL_APPROVED",
)

EXPECTED_STAGE0_SETTING_DEFAULTS: dict[str, object] = {
    "local_git_binding_enabled": True,
    "sprint_board_enabled": False,
    "git_worktree_squads_enabled": False,
    "sprint_max_parallel_missions": 2,
    "merge_queue_enabled": False,
    "merge_queue_auto_enqueue_enabled": False,
    "dep_cache_shared_by_manifest_enabled": False,
    "multi_department_epics_enabled": False,
    "epic_compose_e2e_enabled": False,
    "mission_inline_diff_review_enabled": True,
    "preview_inspector_recorder_enabled": True,
    "agent_tools_edit_hunks_enabled": True,
    "workspace_indexer_treesitter_enabled": True,
    "agent_tools_sandbox_diagnostics_enabled": True,
    "project_deepwiki_enabled": True,
    "deepwiki_llm_summaries_enabled": False,
    "repo_agent_rules_ingestion_enabled": True,
    "postmortem_playbook_drafts_enabled": True,
    "nightshift_scheduler_enabled": False,
    "nightshift_tick_interval_seconds": 60,
    "nightshift_default_routing_mode": "tier4_economy",
    "nightshift_yield_to_active_missions": True,
    "object_storage_local_fallback_enabled": False,
}


def test_register_gateway_routers_mounts_all_canonical_routes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = FastAPI()

    async def _fake_dep_status() -> dict[str, bool]:
        return {"orchestrator_healthy": True, "redis_healthy": True}

    def _fake_health(dep: dict[str, bool]) -> dict[str, object]:
        return {"ok": True, **dep}

    register_gateway_routers(
        app,
        dependency_status_fn=_fake_dep_status,
        health_payload_fn=_fake_health,
    )
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["ok"] is True

    paths = set(app.openapi()["paths"])
    assert {"/", "/livez", "/health", "/readyz", "/metrics", "/v1/missions"} <= paths

    import api_gateway.main as gw_main

    monkeypatch.setattr(gw_main, "_dependency_status", _fake_dep_status)
    default_app = FastAPI()
    register_gateway_routers(default_app)
    default_resp = TestClient(default_app).get("/health")
    assert default_resp.status_code == 200
    assert default_resp.json()["orchestrator_healthy"] is True


def test_write_git_exclude_supports_standard_git_directory(tmp_path: Path) -> None:
    ws_dir = tmp_path / "standard-ws"
    (ws_dir / ".git").mkdir(parents=True)

    resolved = _resolve_git_exclude_path(ws_dir)
    assert resolved == ws_dir / ".git" / "info" / "exclude"

    _write_git_exclude(ws_dir)
    _write_git_exclude(ws_dir)  # idempotent on second call

    lines = resolved.read_text(encoding="utf-8").splitlines()
    assert lines.count(WORKSPACE_META_FILENAME) == 1
    assert lines.count(f"{WORKSPACE_INTERNAL_DIR}/") == 1


def test_write_git_exclude_supports_real_git_worktree_checkout(tmp_path: Path) -> None:
    hub_dir = tmp_path / "origin-repo"
    hub_dir.mkdir(parents=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=hub_dir, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.name", "Tester"], cwd=hub_dir, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "config", "user.email", "tester@local"],
        cwd=hub_dir,
        check=True,
        capture_output=True,
    )
    (hub_dir / "README.md").write_text("# base\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=hub_dir, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=hub_dir, check=True, capture_output=True)

    wt_dir = tmp_path / "wt-mission-1"
    subprocess.run(
        ["git", "worktree", "add", "-b", "factory/m1", str(wt_dir), "HEAD"],
        cwd=hub_dir,
        check=True,
        capture_output=True,
    )
    assert (wt_dir / ".git").is_file()

    exclude_path = _resolve_git_exclude_path(wt_dir)
    assert exclude_path == (hub_dir / ".git" / "info" / "exclude").resolve()

    _write_git_exclude(wt_dir)
    (wt_dir / WORKSPACE_META_FILENAME).write_text("{}", encoding="utf-8")
    (wt_dir / WORKSPACE_INTERNAL_DIR).mkdir(exist_ok=True)
    (wt_dir / WORKSPACE_INTERNAL_DIR / "index.json").write_text("{}", encoding="utf-8")

    status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=wt_dir,
        check=True,
        capture_output=True,
        text=True,
    )
    assert status.stdout.strip() == ""


def test_resolve_git_exclude_path_handles_synthetic_gitdir_pointer_and_errors(
    tmp_path: Path,
) -> None:
    common_git = tmp_path / "bare.git"
    wt_gitdir = common_git / "worktrees" / "wt-a"
    wt_gitdir.mkdir(parents=True)
    (wt_gitdir / "commondir").write_text("../..\n", encoding="utf-8")

    wt_dir = tmp_path / "synthetic-wt"
    wt_dir.mkdir(parents=True)
    (wt_dir / ".git").write_text(f"gitdir: {wt_gitdir.as_posix()}\n", encoding="utf-8")

    exclude_path = _resolve_git_exclude_path(wt_dir)
    assert exclude_path == (common_git / "info" / "exclude").resolve()
    _write_git_exclude(wt_dir)
    assert WORKSPACE_META_FILENAME in exclude_path.read_text(encoding="utf-8").splitlines()

    bad_wt = tmp_path / "bad-wt"
    bad_wt.mkdir(parents=True)
    (bad_wt / ".git").write_text("not-a-gitdir-pointer\n", encoding="utf-8")
    with pytest.raises(WorkspaceError):
        _resolve_git_exclude_path(bad_wt)


def test_stage0_additive_event_types_and_feature_flags(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allowed_events = set(typing.get_args(EventType))
    for event_name in STAGE0_EVENT_TYPES:
        assert event_name in allowed_events
        evt = MissionEvent(
            mission_id="mission-stage0",
            previous_state=MissionState.running,
            new_state=MissionState.running,
            event_type=event_name,  # type: ignore[arg-type]
            ts=datetime.now(UTC),
        )
        assert evt.event_type == event_name

    for key in EXPECTED_STAGE0_SETTING_DEFAULTS:
        monkeypatch.delenv(key.upper(), raising=False)
    monkeypatch.setenv("ENVIRONMENT", "development")

    settings = load_settings()
    for field_name, expected_default in EXPECTED_STAGE0_SETTING_DEFAULTS.items():
        assert getattr(settings, field_name) == expected_default

    snapshot = feature_flags.list_feature_flags(settings)
    by_name = {item["name"]: item for item in (*snapshot["flags"], *snapshot["mode_flags"])}

    for field_name, expected_default in EXPECTED_STAGE0_SETTING_DEFAULTS.items():
        if isinstance(expected_default, bool):
            assert field_name in by_name
            assert by_name[field_name]["enabled"] is expected_default
            assert not by_name[field_name]["description"].startswith("Boolean setting ")
        elif isinstance(expected_default, str):
            assert field_name in by_name
            assert by_name[field_name]["value"] == expected_default
