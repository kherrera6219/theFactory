"""Pillar 1 unit & integration tests: Direct local Git repo binding, delta sync, and branch push."""

from __future__ import annotations

import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from api_gateway.routers.sprints import build_sprints_router
from fastapi import FastAPI
from fastapi.testclient import TestClient
from orchestrator import migrations, storage_projects, storage_sprints, workspace_binding_api
from orchestrator.auth import AuthContext
from orchestrator.indexer_delta_sync import index_workspace_delta
from orchestrator.models import MissionRecord, MissionState
from orchestrator.routes import internal_workspaces
from orchestrator.routes import sprints as sprints_routes
from orchestrator.routes._deps import INTERNAL_AUTH, MUTATION_AUTH
from orchestrator.settings import load_settings
from orchestrator.workspace import MissionWorkspace
from orchestrator.workspace_git import WorkspaceError, WorkspaceSecurityError
from orchestrator.workspace_git_worktree import (
    diff_mirror_commits,
    push_verified_commit_to_mirror,
    resolve_mirror_git_dir,
    resolve_mirror_root,
    validate_factory_push_branch,
)


class _FakeCursor:
    def __init__(self, store: dict[str, Any]) -> None:
        self.store = store
        self._last_row: Any = None
        self._last_rows: list[Any] = []

    def __enter__(self) -> _FakeCursor:
        return self

    def __exit__(self, *_: Any) -> None:
        return None

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        norm = " ".join(sql.split()).upper()
        now = datetime.now(UTC)
        if "INSERT INTO PROJECTS" in norm:
            return
        if "INSERT INTO PROJECT_REPO_BINDINGS" in norm:
            (
                bid, pid, tid, mode, mirror_rel, disp, branch,
                synced, indexed, dirty, prefix, meta_json,
            ) = params
            row = (
                bid, pid, tid, mode, mirror_rel, disp, branch,
                synced, indexed, dirty, prefix, meta_json, now, now,
            )
            self.store.setdefault("bindings", {})[pid] = row
            self.store.setdefault("bindings_by_id", {})[bid] = row
            self._last_row = row
        elif "FROM PROJECT_REPO_BINDINGS WHERE PROJECT_ID" in norm:
            self._last_row = self.store.get("bindings", {}).get(params[0])
        elif "FROM PROJECT_REPO_BINDINGS WHERE BINDING_ID" in norm:
            self._last_row = self.store.get("bindings_by_id", {}).get(params[0])

    def fetchone(self) -> Any:
        return self._last_row

    def fetchall(self) -> list[Any]:
        return self._last_rows


class _FakeConn:
    def __init__(self, store: dict[str, Any]) -> None:
        self.store = store

    def __enter__(self) -> _FakeConn:
        return self

    def __exit__(self, *_: Any) -> None:
        return None

    def transaction(self) -> _FakeConn:
        return self

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self.store)


def _init_host_git_repo(repo_dir: Path) -> str:
    repo_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Dev"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "dev@local"], cwd=repo_dir, check=True, capture_output=True
    )
    (repo_dir / "app.py").write_text("def greet() -> str:\n    return 'hi'\n", encoding="utf-8")
    (repo_dir / "utils.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "initial"], cwd=repo_dir, check=True, capture_output=True)
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo_dir, check=True, capture_output=True, text=True
    ).stdout.strip()


def _create_bare_mirror_from_host(host_repo: Path, mirror_dir: Path, branch: str = "main") -> str:
    mirror_dir.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "--bare", str(mirror_dir)], check=True, capture_output=True)
    subprocess.run(
        [
            "git",
            f"--git-dir={mirror_dir}",
            "fetch",
            "--no-tags",
            str(host_repo),
            f"+refs/heads/{branch}:refs/heads/{branch}",
        ],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            "git",
            f"--git-dir={mirror_dir}",
            "symbolic-ref",
            "HEAD",
            f"refs/heads/{branch}",
        ],
        check=True,
        capture_output=True,
    )
    return subprocess.run(
        ["git", f"--git-dir={mirror_dir}", "rev-parse", f"refs/heads/{branch}"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def test_v018_migration_discovered_and_valid() -> None:
    loaded = migrations._load_migrations(migrations._migration_dir())
    v18 = next((m for m in loaded if m.version == "018"), None)
    assert v18 is not None
    assert "project_repo_bindings" in v18.sql
    assert "project_sprints" in v18.sql
    assert "project_sprint_items" in v18.sql
    assert "project_merge_queue" in v18.sql


def test_storage_sprints_repo_binding_crud(monkeypatch: pytest.MonkeyPatch) -> None:
    store: dict[str, Any] = {}
    monkeypatch.setattr(storage_sprints, "get_connection", lambda: _FakeConn(store))
    monkeypatch.setenv("ENVIRONMENT", "development")
    settings = load_settings()

    created = storage_sprints.upsert_project_repo_binding(
        settings,
        project_id="proj-alpha",
        binding_id="bind-alpha",
        tenant_id="t-1",
        mirror_rel_path="bind-alpha.git",
        display_path="alpha-repo",
        default_branch="main",
        last_synced_commit="abc1234",
        last_indexed_commit="abc1234",
        dirty_tree_detected=True,
    )
    assert created["binding_id"] == "bind-alpha"
    assert created["dirty_tree_detected"] is True

    fetched = storage_sprints.fetch_project_repo_binding(settings, "proj-alpha")
    assert fetched is not None and fetched["mirror_rel_path"] == "bind-alpha.git"

    by_id = storage_sprints.fetch_repo_binding_by_id(settings, "bind-alpha")
    assert by_id is not None and by_id["project_id"] == "project-proj-alpha"
    assert storage_sprints.fetch_repo_binding_by_id(settings, "") is None


def test_validate_factory_push_branch_and_mirror_containment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert validate_factory_push_branch("factory/mission-123") == "factory/mission-123"
    assert (
        validate_factory_push_branch("factory/sprint-q1/mission-123")
        == "factory/sprint-q1/mission-123"
    )
    for bad in ("main", "master", "HEAD", "feature/foo", "factory/../evil", "factory/foo.lock", "-f"):
        with pytest.raises(WorkspaceSecurityError):
            validate_factory_push_branch(bad)

    monkeypatch.setenv("SANDBOX_WORKSPACE_ROOT", str(tmp_path))
    monkeypatch.setenv("WORKSPACE_LOCAL_IMPORT_ALLOWED_ROOTS", str(tmp_path))
    m_root = resolve_mirror_root()
    assert m_root == tmp_path / "repo-mirrors"

    with pytest.raises(WorkspaceSecurityError):
        resolve_mirror_git_dir("../escape.git")
    with pytest.raises(WorkspaceError):
        resolve_mirror_git_dir("missing.git")


def test_non_mutating_mirror_sync_delta_indexer_and_branch_push(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sandbox_root = tmp_path / "sandbox-ws"
    ws_root = sandbox_root / "workspaces"
    monkeypatch.setenv("SANDBOX_WORKSPACE_ROOT", str(sandbox_root))
    monkeypatch.setenv("WORKSPACE_ROOT", str(ws_root))
    monkeypatch.setenv("WORKSPACE_LOCAL_IMPORT_ALLOWED_ROOTS", str(sandbox_root))
    monkeypatch.setenv("ENVIRONMENT", "development")
    settings = load_settings()

    host_repo = tmp_path / "user-host-repo"
    c1 = _init_host_git_repo(host_repo)
    # Dirty the user's host working tree with uncommitted changes!
    (host_repo / "app.py").write_text("# DIRTY UNCOMMITTED USER EDIT\n", encoding="utf-8")

    mirror_dir = sandbox_root / "repo-mirrors" / "bind-demo.git"
    synced_c1 = _create_bare_mirror_from_host(host_repo, mirror_dir, "main")
    assert synced_c1 == c1
    # Verify host dirty edit is 100% untouched!
    assert (host_repo / "app.py").read_text(encoding="utf-8") == "# DIRTY UNCOMMITTED USER EDIT\n"

    ws = MissionWorkspace.create_from_git(str(mirror_dir), ref="main", root=ws_root, settings=settings)
    idx1 = index_workspace_delta(ws, old_commit=None, new_commit=c1, settings=settings)
    assert idx1["index_stats"]["total_files"] == 2

    # Fast-path 0: identical commit SHA reparses 0 files
    idx_same = index_workspace_delta(ws, old_commit=c1, new_commit=c1, settings=settings)
    assert idx_same["index_stats"]["files_reparsed"] == 0
    assert idx_same["index_stats"]["files_reused"] == 2

    # Commit a change to ONLY utils.py + add extra.py in a separate clone, push to mirror, and delta-index
    updater = tmp_path / "updater-clone"
    subprocess.run(["git", "clone", str(mirror_dir), str(updater)], check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Dev"], cwd=updater, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "dev@local"], cwd=updater, check=True, capture_output=True)
    (updater / "utils.py").write_text("def add(a: int, b: int) -> int:\n    return a + b + 1\n", encoding="utf-8")
    (updater / "extra.py").write_text("X = 42\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=updater, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "c2"], cwd=updater, check=True, capture_output=True)
    c2 = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=updater, check=True, capture_output=True, text=True
    ).stdout.strip()
    subprocess.run(["git", "push", "origin", "HEAD:refs/heads/main"], cwd=updater, check=True, capture_output=True)

    delta_paths = diff_mirror_commits(mirror_dir, c1, c2)
    assert delta_paths == {"added": ["extra.py"], "modified": ["utils.py"], "deleted": []}

    ws2 = MissionWorkspace.create_from_git(str(mirror_dir), ref="main", root=ws_root, settings=settings)
    idx2 = index_workspace_delta(
        ws2, old_commit=c1, new_commit=c2, prior_index=idx1, git_dir_for_diff=mirror_dir, settings=settings
    )
    assert idx2["index_stats"]["files_reused"] == 1  # app.py reused without reparsing!
    assert idx2["index_stats"]["files_reparsed"] == 2  # utils.py + extra.py

    # Specialist writes verified delivery on mission branch and pushes factory/<slug> to mirror -> host
    ws2.branch("mission-abc")
    head_sha = ws2.write_files({"feature.py": "def run() -> bool:\n    return True\n"}, "feat: add feature")
    push_res = push_verified_commit_to_mirror(
        ws2, mirror_git_dir=mirror_dir, branch_name="factory/mission-abc"
    )
    assert push_res["pushed_commit"] == head_sha

    # Push from mirror to dirty host_repo without mutating user's dirty working tree!
    subprocess.run(
        [
            "git",
            f"--git-dir={mirror_dir}",
            "push",
            "--no-verify",
            str(host_repo),
            "refs/heads/factory/mission-abc:refs/heads/factory/mission-abc",
        ],
        check=True,
        capture_output=True,
    )
    host_branch_sha = subprocess.run(
        ["git", "-C", str(host_repo), "rev-parse", "refs/heads/factory/mission-abc"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert host_branch_sha == head_sha
    assert (host_repo / "app.py").read_text(encoding="utf-8") == "# DIRTY UNCOMMITTED USER EDIT\n"


@pytest.mark.asyncio
async def test_workspace_binding_api_and_routes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sandbox_root = tmp_path / "sandbox"
    ws_root = sandbox_root / "workspaces"
    monkeypatch.setenv("SANDBOX_WORKSPACE_ROOT", str(sandbox_root))
    monkeypatch.setenv("WORKSPACE_ROOT", str(ws_root))
    monkeypatch.setenv("WORKSPACE_LOCAL_IMPORT_ALLOWED_ROOTS", str(sandbox_root))
    monkeypatch.setenv("ENVIRONMENT", "development")
    settings = load_settings()

    store: dict[str, Any] = {}
    monkeypatch.setattr(storage_sprints, "get_connection", lambda: _FakeConn(store))
    monkeypatch.setattr(storage_projects, "upsert_project", lambda *a, **k: {"project_id": "proj-1"})
    monkeypatch.setattr(
        storage_projects,
        "record_accepted_version",
        lambda *a, **k: {"version_id": "ver-123", "is_current": True},
    )

    host_repo = tmp_path / "host"
    _init_host_git_repo(host_repo)
    mirror_dir = sandbox_root / "repo-mirrors" / "bind-p1.git"
    _create_bare_mirror_from_host(host_repo, mirror_dir, "main")

    bound = workspace_binding_api.bind_or_sync_local_mirror_sync(
        {
            "project_id": "proj-1",
            "binding_id": "bind-p1",
            "mirror_rel_path": "bind-p1.git",
            "display_path": "host",
            "default_branch": "main",
            "dirty_tree_detected": True,
        },
        settings=settings,
    )
    ws_id = bound["repository"]["workspace_id"]
    assert bound["binding"]["binding_id"] == "bind-p1"
    assert ws_id

    synced = workspace_binding_api.sync_workspace_mirror_by_id_sync(
        ws_id, {"project_id": "proj-1"}, settings=settings
    )
    assert synced["index_stats"]["files_reparsed"] == 0

    # Prepare a mission workspace with a commit
    m_ws = MissionWorkspace.open(ws_id, settings=settings)
    m_ws.branch("mission-push1")
    m_ws.write_files({"added.py": "VAL = 1\n"}, "mission delivery")

    blocked_mission = MissionRecord(
        mission_id="mission-push1",
        prompt="test",
        requested_target_language="python",
        project_id="proj-1",
        state=MissionState.verified,
        metadata={
            "project_id": "proj-1",
            "last_chain_event_type": "MISSION_COMPLETION_BLOCKED",
            "workspace": {"workspace_id": ws_id},
        },
        created_at=datetime.now(UTC),
    )
    with pytest.raises(Exception) as exc_info:
        await workspace_binding_api.push_verified_mission_branch(
            app=None, settings=settings, mission=blocked_mission
        )
    assert getattr(exc_info.value, "status_code", 0) == 409

    complete_mission = MissionRecord(
        mission_id="mission-push1",
        prompt="test",
        requested_target_language="python",
        project_id="proj-1",
        state=MissionState.complete,
        metadata={
            "project_id": "proj-1",
            "workspace": {"workspace_id": ws_id},
            "security_compliance_report": {"blocking": False},
        },
        created_at=datetime.now(UTC),
    )
    pushed = await workspace_binding_api.push_verified_mission_branch(
        app=None,
        settings=settings,
        mission=complete_mission,
        branch_name="factory/mission-push1",
    )
    assert pushed["branch_name"] == "factory/mission-push1"
    assert pushed["version_id"] == "ver-123"

    # Exercise FastAPI internal_workspaces & sprints routes + API Gateway proxy router
    import orchestrator.main as orch_main

    async def _noop_db(_app: Any) -> tuple[bool, bool]:
        return True, True

    async def _fetch_m(_app: Any, _mid: str) -> MissionRecord:
        return complete_mission

    monkeypatch.setattr(orch_main, "_ensure_db_ready", _noop_db)
    monkeypatch.setattr(orch_main, "_fetch_existing_mission", _fetch_m)

    app = FastAPI()
    app.state.settings = settings
    auth_ctx = AuthContext(
        api_key="test-key",
        roles={"admin", "mutate", "internal", "read"},
        operator_id="cto",
    )
    app.dependency_overrides[INTERNAL_AUTH] = lambda: auth_ctx
    app.dependency_overrides[MUTATION_AUTH] = lambda: auth_ctx
    app.include_router(internal_workspaces.router)
    app.include_router(sprints_routes.router)

    client = TestClient(app)
    r_get = client.get("/internal/projects/proj-1/repo-binding")
    assert r_get.status_code == 200 and r_get.json()["bound"] is True

    r_sync = client.post("/internal/projects/proj-1/repo-binding/sync", json={})
    assert r_sync.status_code == 200

    r_ws_bind = client.post(
        "/internal/workspaces",
        json={
            "source_type": "local_git_bound",
            "project_id": "proj-1",
            "mirror_rel_path": "bind-p1.git",
        },
    )
    assert r_ws_bind.status_code == 200

    r_push = client.post(
        "/missions/mission-push1/push-local-branch",
        json={"branch_name": "factory/mission-push1", "force_update": True},
    )
    assert r_push.status_code == 200

    # Exercise remaining internal_workspaces & sprints repo-binding routes + error guards
    import orchestrator.workspace_api as ws_api

    monkeypatch.setattr(ws_api, "import_workspace_from_payload", lambda p, **_k: {"standard": True})
    monkeypatch.setattr(ws_api, "review_workspace_from_payload", lambda w, p, **_k: {"reviewed": w})

    assert client.post("/internal/workspaces", json={"source_type": "files"}).json() == {
        "standard": True
    }
    assert (
        client.post(
            "/internal/workspaces/bind-mirror",
            json={"project_id": "proj-1", "mirror_rel_path": "bind-p1.git"},
        ).status_code
        == 200
    )
    assert client.post(f"/internal/workspaces/{ws_id}/sync-mirror", json={}).status_code == 200
    assert (
        client.post(f"/internal/workspaces/{ws_id}/review", json={"paths": ["app.py"]}).json()[
            "reviewed"
        ]
        == ws_id
    )
    assert (
        client.post(
            "/internal/projects/proj-1/repo-binding",
            json={"mirror_rel_path": "bind-p1.git"},
        ).status_code
        == 200
    )

    # Validation & completion-gate refusal guards in workspace_binding_api
    for bad_payload in (
        {"mirror_rel_path": "bind-p1.git"},
        {"project_id": "proj-1"},
        {"project_id": "proj-1", "mirror_rel_path": "bind-p1.git", "default_branch": "-bad"},
        {"project_id": "proj-1", "mirror_rel_path": "../escape.git"},
    ):
        with pytest.raises(Exception) as bad_exc:
            workspace_binding_api.bind_or_sync_local_mirror_sync(bad_payload, settings=settings)
        assert getattr(bad_exc.value, "status_code", 0) == 400

    for bad_meta in (
        {"project_id": "proj-1", "workspace": {"workspace_id": ws_id}, "runtime_qc_report": {"verdict": "FAIL"}},
        {"project_id": "proj-1", "workspace": {"workspace_id": ws_id}, "preservation_report": {"verdict": "REGRESSED"}},
        {"project_id": "proj-1", "workspace": {"workspace_id": ws_id}, "security_compliance_report": {"blocking": True}},
    ):
        bad_m = complete_mission.model_copy(update={"metadata": bad_meta})
        with pytest.raises(Exception) as gate_exc:
            await workspace_binding_api.push_verified_mission_branch(
                app=None, settings=settings, mission=bad_m
            )
        assert getattr(gate_exc.value, "status_code", 0) == 409

    # Disabled feature flag -> 403
    import dataclasses

    disabled_settings = dataclasses.replace(settings, local_git_binding_enabled=False)
    with pytest.raises(Exception) as dis_exc:
        workspace_binding_api.bind_or_sync_local_mirror_sync(
            {"project_id": "proj-1", "mirror_rel_path": "bind-p1.git"},
            settings=disabled_settings,
        )
    assert getattr(dis_exc.value, "status_code", 0) == 403

    # Gateway proxy router check
    gw_app = FastAPI()
    gw_app.include_router(build_sprints_router())
    assert "/v1/missions/{mission_id}/push-local-branch" in gw_app.openapi()["paths"]
    assert "/v1/projects/{project_id}/repo-binding" in gw_app.openapi()["paths"]
