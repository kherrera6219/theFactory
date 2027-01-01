"""Phase 3 remediation tests for Sprints, Epics, Merge Queue, CTO Review, and Compose policy."""

from __future__ import annotations

import asyncio
import dataclasses
import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from orchestrator import (
    cto_review_repair,
    epic_orchestrator,
    merge_queue,
    sandbox_exec,
    sandbox_runner,
    sprint_dispatcher,
    storage,
    storage_epics,
    storage_missions,
    storage_projects,
    storage_sprints,
)
from orchestrator.auth import AuthContext
from orchestrator.models import MissionRecord, MissionState, MissionType
from orchestrator.routes import epics as epics_routes
from orchestrator.routes import sprints as sprints_routes
from orchestrator.routes._deps import INTERNAL_AUTH, MUTATION_AUTH
from orchestrator.settings import load_settings
from orchestrator.workspace import MissionWorkspace

from shared_runtime.distributed_lock import LeaseHandle

REPO_ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------------------
# 1. H-01 & VM-17: Sprint dispatcher event-loop safety, worktree cleanup, lease
# ---------------------------------------------------------------------------


def test_sprint_dispatch_returns_ids_and_cleans_up_worktree_on_db_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cleaned: list[Any] = []
    fake_ws = SimpleNamespace(
        workspace_id="ws-cleanup",
        base_commit="abc123",
        branch_name="factory/m1",
        metadata={"hub_git_dir": "/tmp/hub"},
        current_head=lambda: "abc123",
    )
    sprint = {
        "sprint_id": "sp-1",
        "project_id": "proj-1",
        "title": "Sprint 1",
        "status": "active",
    }
    item = {
        "sprint_item_id": "it-1",
        "title": "Ticket 1",
        "objective": "Do work",
        "requested_target_language": "python",
        "mission_type": "BUILD_NEW",
        "column_state": "sow_quoted",
        "wave_index": 1,
        "sort_order": 0,
        "depends_on": [],
        "sow_id": "sow-1",
        "mission_id": None,
        "metadata": {},
    }

    monkeypatch.setattr(storage_missions, "fetch_mission", lambda *_a: None)
    monkeypatch.setattr(sprint_dispatcher, "_prepare_ticket_worktree", lambda *_a, **_k: fake_ws)
    monkeypatch.setattr(sprint_dispatcher, "remove_worktree_workspace", lambda ws: cleaned.append(ws))

    def _boom(*_a: Any, **_k: Any) -> None:
        raise RuntimeError("db write failed")

    monkeypatch.setattr(storage_missions, "persist_intake_mission", _boom)

    with pytest.raises(RuntimeError, match="db write failed"):
        sprint_dispatcher._launch_single_sprint_item(
            load_settings(), pid="proj-1", sprint=sprint, item=item
        )
    assert cleaned == [fake_ws]

    # Now succeed and ensure launched_mission_ids returned without calling start_lifecycle_task
    monkeypatch.setattr(storage_missions, "persist_intake_mission", lambda *_a, **_k: True)
    monkeypatch.setattr(storage_projects, "upsert_work_item", lambda *_a, **_k: {})
    monkeypatch.setattr(
        storage_sprints, "fetch_project_sprint", lambda *_a, **_k: sprint
    )
    monkeypatch.setattr(storage_sprints, "list_sprint_items", lambda *_a, **_k: [item])
    monkeypatch.setattr(
        storage_sprints,
        "transition_sprint_item_column",
        lambda _s, _sid, _iid, **kw: {**item, "mission_id": kw["mission_id"], "column_state": kw["column_state"]},
    )

    import orchestrator.main as orch_main

    started_calls: list[str] = []
    monkeypatch.setattr(orch_main, "start_lifecycle_task", lambda _a, mid: started_calls.append(mid))
    settings = dataclasses.replace(load_settings(), auto_transition_enabled=True)
    res = sprint_dispatcher.dispatch_ready_sprint_wave(
        settings, project_id="proj-1", sprint_id="sp-1", app=SimpleNamespace(state=SimpleNamespace(lifecycle_tasks={}))
    )
    assert len(res["launched_mission_ids"]) == 1
    assert started_calls == []


def test_sprint_dispatch_guarded_skips_when_lease_busy(monkeypatch: pytest.MonkeyPatch) -> None:
    @asynccontextmanager
    async def _busy_lease(*_a: Any, **_k: Any) -> Any:
        yield LeaseHandle("sprint-dispatch", "AGENT-02-CEO", "tok", False, None, "redis")

    monkeypatch.setattr(sprint_dispatcher, "acquire_distributed_lease", _busy_lease)
    res = asyncio.run(
        sprint_dispatcher.dispatch_ready_sprint_wave_guarded(
            load_settings(), project_id="proj-1", sprint_id="sp-1", redis_client=object()
        )
    )
    assert res["launched_mission_ids"] == []
    assert res["reason"] == "sprint_dispatch_lease_busy"


def test_sprint_routes_start_lifecycles_on_event_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    import orchestrator.main as orch_main

    loop_checks: list[tuple[str, bool]] = []

    def _fake_start(_app: Any, mid: str) -> None:
        # Must execute inside the running FastAPI event loop, never a worker thread!
        asyncio.get_running_loop()
        loop_checks.append((mid, True))

    monkeypatch.setattr(orch_main, "_ensure_db_ready", AsyncMock(return_value=(True, True)))
    monkeypatch.setattr(orch_main, "start_lifecycle_task", _fake_start)
    monkeypatch.setattr(sprints_routes, "enforce_project_tenant_access", lambda *_a, **_k: None)
    monkeypatch.setattr(
        sprint_dispatcher,
        "approve_sprint_sow",
        lambda *_a, **_k: {"sprint": {"sprint_id": "sp-1"}, "items": []},
    )
    monkeypatch.setattr(
        sprint_dispatcher,
        "dispatch_ready_sprint_wave_guarded",
        AsyncMock(return_value={"launched": [], "launched_mission_ids": ["m-wave-1"], "active_in_engineering": 1}),
    )
    monkeypatch.setattr(
        merge_queue,
        "spawn_conflict_resolution_mission",
        lambda *_a, **_k: {"repair_mission_id": "m-fix-1", "queue_id": "q-1", "target_branch": "factory/main"},
    )

    settings = dataclasses.replace(
        load_settings(),
        sprint_board_enabled=True,
        merge_queue_enabled=True,
        auto_transition_enabled=True,
    )
    app = FastAPI()
    app.state.settings = settings
    app.state.lifecycle_tasks = {}
    auth = AuthContext(api_key="k", roles={"admin", "mutate", "internal", "read"}, operator_id="cto")
    app.dependency_overrides[INTERNAL_AUTH] = lambda: auth
    app.dependency_overrides[MUTATION_AUTH] = lambda: auth
    app.include_router(sprints_routes.router)
    client = TestClient(app)

    assert client.post("/internal/projects/p1/sprints/sp-1/approve-sow", json={"dispatch_wave": True}).status_code == 200
    assert client.post("/internal/projects/p1/sprints/sp-1/dispatch").status_code == 200
    assert client.post("/internal/projects/p1/merge-queue/q-1/resolve-conflict").status_code == 200
    assert loop_checks == [("m-wave-1", True), ("m-wave-1", True), ("m-fix-1", True)]


# ---------------------------------------------------------------------------
# 2. H-08: docker-proxy NETWORKS policy, 503 preflight, orphan network reaper
# ---------------------------------------------------------------------------


def test_compose_networks_policy_and_503_preflight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    compose = yaml.safe_load((REPO_ROOT / "deploy" / "docker-compose.yaml").read_text(encoding="utf-8"))
    proxy_env = compose["services"]["docker-proxy"]["environment"]
    runner_env = compose["services"]["sandbox-runner"]["environment"]
    assert proxy_env["NETWORKS"] == "${DOCKER_PROXY_ALLOW_NETWORKS:-0}"
    assert runner_env["DOCKER_PROXY_ALLOW_NETWORKS"] == "${DOCKER_PROXY_ALLOW_NETWORKS:-0}"

    monkeypatch.setenv("SANDBOX_RUNNER_API_KEY", "secret-key")
    monkeypatch.setenv("SANDBOX_WORKSPACE_ROOT", str(tmp_path))
    monkeypatch.setenv("DOCKER_HOST", "tcp://docker-proxy:2375")
    monkeypatch.delenv("DOCKER_PROXY_ALLOW_NETWORKS", raising=False)
    monkeypatch.setenv("ENVIRONMENT", "development")

    client = TestClient(sandbox_runner.app)
    body = {
        "workspace_dir": str(tmp_path),
        "runner_service": "svc0",
        "services": [{"name": "svc0", "base_image": "thefactory/sandbox-test-python:1", "command": "true"}],
    }
    # Auth runs before preflight 503
    assert client.post("/internal/sandbox/execute-compose", json=body).status_code == 401
    resp = client.post(
        "/internal/sandbox/execute-compose",
        json=body,
        headers={"Authorization": "Bearer secret-key"},
    )
    assert resp.status_code == 503
    assert "DOCKER_PROXY_ALLOW_NETWORKS" in resp.json()["detail"]


def test_reap_orphan_sandbox_networks_removes_only_unattached(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output = b"sbx-cmp-empty_epic_internal\nsbx-cmp-busy_epic_internal\nhgr-network\n"
    removed: list[str] = []

    class _FakeProc:
        returncode = 0

        async def communicate(self) -> tuple[bytes, bytes]:
            return output, b""

        def kill(self) -> None:
            return None

    async def _fake_exec(*args: Any, **_kw: Any) -> _FakeProc:
        assert args[1:3] == ("network", "ls")
        return _FakeProc()

    async def _fake_quiet(_bin: str, *args: str, timeout: float = 5.0) -> tuple[int, str]:
        del timeout
        if args[:2] == ("network", "inspect"):
            return (0, "0") if "empty" in args[-1] else (0, "2")
        if args[:2] == ("network", "rm"):
            removed.append(args[-1])
            return (0, "")
        return (1, "")

    monkeypatch.setattr(sandbox_runner.asyncio, "create_subprocess_exec", _fake_exec)
    monkeypatch.setattr(sandbox_runner, "_docker_quiet", _fake_quiet)
    reaped = asyncio.run(sandbox_runner.reap_orphan_sandbox_networks("docker"))
    assert reaped == 1
    assert removed == ["sbx-cmp-empty_epic_internal"]


# ---------------------------------------------------------------------------
# 3. H-12 & VM-02, VM-04, VM-05, VM-06: Epic fail-closed gates & DAG blocking
# ---------------------------------------------------------------------------


def test_epic_route_defaults_start_lifecycle_true() -> None:
    rfc = epics_routes.EpicRfcApprovePayload()
    proto = epics_routes.EpicPrototypeReviewPayload(view_id="home", decision="approved")
    assert rfc.start_lifecycle is True
    assert proto.start_lifecycle is True


def test_epic_e2e_fails_closed_on_infra_error_and_replaces_ls_placeholder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    infra_res = sandbox_exec.SandboxResult(
        exit_code=-1,
        stdout="",
        stderr="docker down",
        timed_out=False,
        timeout_seconds=25,
        memory_limit_mb=256,
        base_image="thefactory/sandbox-test-python:1",
        infrastructure_error="daemon unreachable",
    )
    monkeypatch.setattr(epic_orchestrator, "run_in_sandbox", AsyncMock(return_value=infra_res))
    res = asyncio.run(
        epic_orchestrator._run_epic_e2e_sandbox_verification(
            settings=SimpleNamespace(docker_bin="docker", epic_compose_e2e_enabled=False),
            assembled_dir=tmp_path,
            components=[{"component_id": "api", "target_language": "python", "subpath": "backend"}],
        )
    )
    assert res["passed"] is False
    assert res["status"] == "error"

    captured_specs: list[Any] = []

    async def _fake_compose(spec: Any) -> sandbox_exec.SandboxResult:
        captured_specs.append(spec)
        return sandbox_exec.SandboxResult(
            exit_code=0, stdout="ok", stderr="", timed_out=False,
            timeout_seconds=45, memory_limit_mb=256, base_image="compose",
        )

    monkeypatch.setattr(epic_orchestrator, "run_compose_spec_in_sandbox", _fake_compose)
    cmp_res = asyncio.run(
        epic_orchestrator._run_epic_e2e_sandbox_verification(
            settings=SimpleNamespace(docker_bin="docker", epic_compose_e2e_enabled=True),
            assembled_dir=tmp_path,
            components=[
                {"component_id": "api", "target_language": "python", "subpath": "backend"},
                {"component_id": "ui", "target_language": "typescript", "subpath": "frontend"},
            ],
        )
    )
    assert cmp_res["compose_test_command_status"] == "NOT_EXECUTED"
    for svc in captured_specs[0].services:
        assert "ls -la /workspace" not in svc.command


def test_epic_collect_uses_base_commit_and_spawn_blocks_on_dep_failure_and_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_refs: list[str] = []
    fake_ws = SimpleNamespace(
        base_commit="deadbeef1234",
        modified_files=lambda ref: (seen_refs.append(ref), ["backend/app.py"])[1],
        read_file=lambda _rel: "def ok(): return 1\n",
    )
    monkeypatch.setattr(
        storage,
        "fetch_mission",
        lambda *_a: MissionRecord(
            mission_id="m-1",
            prompt="p",
            requested_target_language="python",
            state=MissionState.complete,
            created_at=datetime.now(UTC),
            metadata={"workspace": {"workspace_id": "ws-1"}},
        ),
    )
    monkeypatch.setattr(epic_orchestrator, "workspace_from_mission_metadata", lambda *_a, **_k: fake_ws)
    _files, unit_ok, _own = epic_orchestrator._collect_child_component_files(
        SimpleNamespace(),
        {"component_id": "api", "subpath": "backend", "child_mission_id": "m-1"},
    )
    assert unit_ok is True
    assert seen_refs == ["deadbeef1234"]

    monkeypatch.setattr(
        storage,
        "fetch_mission",
        lambda _s, mid: MissionRecord(
            mission_id=mid,
            prompt="p",
            requested_target_language="python",
            state=MissionState.failed,
            created_at=datetime.now(UTC),
            metadata={},
        ),
    )
    # Blocked upstream dep + spawn_ids == [] -> epic transitions to BLOCKED
    epics_state: dict[str, Any] = {
        "epic_id": "epic-b",
        "project_id": "proj-1",
        "title": "Blocked Epic",
        "state": "IN_PROGRESS",
        "contract_digest": "a" * 64,
        "contract": {},
        "budget_cap_usd": 0.6,
        "components": [
            {
                "component_id": "api", "title": "API", "target_language": "python", "subpath": "backend",
                "depends_on": [], "estimated_usd": 0.5, "reserved_usd": 0.5,
                "status": "blocked", "unit_passed": False, "child_mission_id": "m-api",
            },
            {
                "component_id": "ui", "title": "UI", "target_language": "typescript", "subpath": "frontend",
                "depends_on": ["api"], "estimated_usd": 0.5, "reserved_usd": 0.5,
                "status": "pending", "unit_passed": False,
            },
        ],
    }
    monkeypatch.setattr(storage_epics, "fetch_project_epic", lambda *_a: dict(epics_state))

    def _update_epic(_s: Any, **kw: Any) -> dict[str, Any]:
        epics_state.update(kw)
        return epics_state

    monkeypatch.setattr(storage_epics, "upsert_project_epic", _update_epic)
    res_blk = asyncio.run(
        epic_orchestrator.spawn_ready_epic_child_missions(
            app=None, settings=SimpleNamespace(), project_id="proj-1", epic_id="epic-b"
        )
    )
    assert res_blk["state"] == "BLOCKED"
    assert res_blk["metadata"]["blocking_dependency_ids"] == ["api"]

    # Budget cap prevents spawning second component
    outcome_state, outcome_meta = epic_orchestrator._resolve_epic_spawn_outcome(
        [{"component_id": "big", "status": "pending", "depends_on": [], "unit_passed": False}],
        spawned_ids=[],
        budget_blocked_ids=["big"],
    )
    assert outcome_state == "BLOCKED"
    assert outcome_meta["block_reason"] == "budget_cap_exceeded"


# ---------------------------------------------------------------------------
# 4. H-13 & VM-03, VM-13: Merge Queue stale oracle, lease renewal, recovery
# ---------------------------------------------------------------------------


def test_merge_queue_fails_closed_on_stale_rebased_oracle_and_equivalence() -> None:
    settings = dataclasses.replace(
        load_settings(),
        requirement_validation_enforcement_enabled=True,
        mission_security_compliance_enforcement_enabled=True,
    )
    ok, val_res, extra = merge_queue._evaluate_mq_validator_and_security(
        mission_id="m-1",
        bundle={"language": "python", "generated_code": "x = 2\n", "files": []},
        meta={
            "runtime_qc_report": {"artifact_digest": "old-digest", "verdict": "PASS"},
            "behavioural_report": {"artifact_digest": "old-digest", "verdict": "PASS"},
        },
        pres_res={"verdict": "PRESERVED", "blocking": False},
        rqca_res=None,
        rebased_digest="new-digest",
        settings=settings,
        rebased_needed=True,
    )
    assert ok is False
    assert val_res["blocking"] is True
    assert extra["failure_gate"] == "stale_rebased_oracle"

    # Also test stale equivalence_report rejection even when requirement enforcement is off
    settings_no_req = dataclasses.replace(
        load_settings(), requirement_validation_enforcement_enabled=False
    )
    ok2, _v2, extra2 = merge_queue._evaluate_mq_validator_and_security(
        mission_id="m-1",
        bundle={"language": "python", "generated_code": "x = 2\n", "files": []},
        meta={"equivalence_report": {"artifact_digest": "old-digest", "passed": True}},
        pres_res={"verdict": "PRESERVED", "blocking": False},
        rqca_res=None,
        rebased_digest="new-digest",
        settings=settings_no_req,
        custom_val={"blocking": False, "verdict": "PASS"},
        rebased_needed=True,
    )
    assert ok2 is False
    assert extra2["failure_gate"] == "stale_rebased_equivalence"


def test_merge_queue_stale_recovery_and_lease_renewal(monkeypatch: pytest.MonkeyPatch) -> None:
    old_ts = (datetime.now(UTC) - timedelta(seconds=600)).isoformat()
    fresh_ts = datetime.now(UTC).isoformat()
    rows = {
        "rebasing": [{"queue_id": "q-old", "enqueued_at": old_ts, "gate_report": {"lease_started_at": old_ts}}],
        "verifying": [{"queue_id": "q-fresh", "enqueued_at": fresh_ts, "gate_report": {"lease_started_at": fresh_ts}}],
    }
    updates: list[tuple[str, str]] = []
    monkeypatch.setattr(
        storage_sprints,
        "list_merge_queue_items",
        lambda _s, _pid, status=None, limit=50: list(rows.get(status or "", [])),
    )
    monkeypatch.setattr(
        storage_sprints,
        "update_merge_queue_item",
        lambda _s, _pid, qid, status=None, **_k: updates.append((qid, str(status))),
    )
    recovered = asyncio.run(merge_queue._recover_stale_merge_queue_items(load_settings(), "proj-1"))
    assert recovered == 1
    assert updates == [("q-old", "queued")]

    # Lease renewal cancels work if lease lost
    monkeypatch.setattr(merge_queue, "renew_distributed_lease", AsyncMock(return_value=False))
    lease = LeaseHandle("merge-queue:p1", "AGENT-07-VC", "tok", True, 1, "redis")

    async def _slow() -> str:
        await asyncio.sleep(5.0)
        return "done"

    result = asyncio.run(
        merge_queue._run_under_lease_renewal(object(), lease, _slow(), ttl_seconds=1)
    )
    assert result is None


# ---------------------------------------------------------------------------
# 5. VM-15 & VM-16: CTO Review verdict mapping, WARNING log, lock & rollback
# ---------------------------------------------------------------------------


def test_cto_review_records_blocked_verdict_and_logs_warning(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    recorded: list[dict[str, Any]] = []

    def _capture(_s: Any, **kw: Any) -> dict[str, Any]:
        recorded.append(kw)
        return kw

    monkeypatch.setattr(storage_epics, "insert_mission_review_batch", _capture)
    asyncio.run(
        cto_review_repair._persist_review_batch_safe(
            settings=SimpleNamespace(),
            mission_id="m-1",
            base_fp="fp1",
            new_fp="fp2",
            old_digest="d1",
            new_digest="d2",
            qc_verdict="BLOCKED",
            hunk_reverts=[],
            comments=[],
            report={},
            operator_id="cto",
            batch_id="b-1",
        )
    )
    assert recorded[0]["status"] == "blocked"

    def _db_err(*_a: Any, **_k: Any) -> None:
        raise RuntimeError("pg unavailable")

    monkeypatch.setattr(storage_epics, "insert_mission_review_batch", _db_err)
    with caplog.at_level(logging.WARNING, logger="orchestrator.cto_review_repair"):
        asyncio.run(
            cto_review_repair._persist_review_batch_safe(
                settings=SimpleNamespace(),
                mission_id="m-1",
                base_fp="fp1",
                new_fp="fp2",
                old_digest="d1",
                new_digest="d2",
                qc_verdict="PASS",
                hunk_reverts=[],
                comments=[],
                report={},
                operator_id="cto",
                batch_id="b-2",
            )
        )
    assert any("failed to persist mission_review_batches" in r.message for r in caplog.records)


def test_cto_review_rolls_back_workspace_on_verification_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SANDBOX_WORKSPACE_ROOT", str(tmp_path / "workspaces"))
    monkeypatch.setenv("WORKSPACE_ROOT", str(tmp_path / "workspaces"))
    settings = SimpleNamespace(
        rqca_agent_enabled=True,
        rqca_enforcement_enabled=False,
        workspace_root=str(tmp_path / "workspaces"),
    )
    ws = MissionWorkspace.create_from_files(
        {"src/app.py": "VAL = 1\n"}, display_name="m-rb", settings=settings
    )
    ws.branch("m-rb")
    ws.write_files({"src/app.py": "VAL = 2\n"}, "edited")
    head_before = ws.current_head()

    art = {"artifact_id": "a1", "artifact_type": "generated_code", "digest_sha256": "111122223333"}
    mission = MissionRecord(
        mission_id="m-rb",
        prompt="p",
        requested_target_language="python",
        mission_type=MissionType.build_new,
        state=MissionState.complete,
        created_at=datetime.now(UTC),
        metadata={
            "workspace": {"workspace_id": ws.workspace_id, "base_commit": ws.base_commit, "branch": ws.branch_name},
            "generated_output": {"language": "python", "filename": "src/app.py", "generated_code": "VAL = 2\n"},
        },
    )
    monkeypatch.setattr(storage, "fetch_mission", lambda *_a: mission)
    monkeypatch.setattr(storage, "list_build_artifacts", lambda *_a: [art])
    monkeypatch.setattr(
        cto_review_repair,
        "_run_post_review_verification",
        AsyncMock(side_effect=RuntimeError("verification crashed")),
    )
    fp = cto_review_repair.compute_mission_revision_fingerprint("m-rb", art)
    with pytest.raises(RuntimeError, match="verification crashed"):
        asyncio.run(
            cto_review_repair.apply_cto_review_batch(
                app=None,
                settings=settings,
                mission_id="m-rb",
                base_revision_fingerprint=fp,
                hunk_reverts=[{"file_path": "src/app.py", "hunk_id": "hunk-1"}],
            )
        )
    assert ws.current_head() == head_before
    assert ws.read_file("src/app.py") == "VAL = 2\n"


# ---------------------------------------------------------------------------
# 6. P5-7 follow-up: POST /missions/{mission_id}/push-local-branch/confirm
# ---------------------------------------------------------------------------


def test_confirm_mission_local_branch_push_route_strict_body_and_abac(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import orchestrator.main as orch_main

    captured: list[dict[str, Any]] = []
    mission = MissionRecord(
        mission_id="m-push-1",
        prompt="p",
        requested_target_language="python",
        mission_type=MissionType.build_new,
        state=MissionState.complete,
        created_at=datetime.now(UTC),
        metadata={"tenant_id": "tenant-a"},
    )
    monkeypatch.setattr(orch_main, "_ensure_db_ready", AsyncMock(return_value=(True, True)))
    monkeypatch.setattr(orch_main, "_fetch_existing_mission", AsyncMock(return_value=mission))

    async def _fake_confirm(**kw: Any) -> dict[str, Any]:
        captured.append(kw)
        return {"confirmed": kw["host_pushed"], "host_pushed": kw["host_pushed"]}

    monkeypatch.setattr(sprints_routes, "confirm_host_git_branch_push", _fake_confirm)

    app = FastAPI()
    app.state.settings = dataclasses.replace(load_settings(), tenant_isolation_enabled=True)
    auth_a = AuthContext(
        api_key="k",
        roles={"admin", "mutate", "internal", "read"},
        operator_id="cto-a",
        tenant_id="tenant-a",
    )
    app.dependency_overrides[INTERNAL_AUTH] = lambda: auth_a
    app.dependency_overrides[MUTATION_AUTH] = lambda: auth_a
    app.include_router(sprints_routes.router)
    client = TestClient(app)

    # Extra unknown field rejected by ConfigDict(extra="forbid")
    r_extra = client.post(
        "/missions/m-push-1/push-local-branch/confirm",
        json={
            "branch_name": "factory/m-push-1",
            "pushed_commit": "abc1234",
            "binding_id": "bind-1",
            "host_pushed": True,
            "unexpected": "nope",
        },
    )
    assert r_extra.status_code == 422

    # Valid confirmation forwards actor and payload
    r_ok = client.post(
        "/missions/m-push-1/push-local-branch/confirm",
        json={
            "branch_name": "factory/m-push-1",
            "pushed_commit": "abc1234",
            "binding_id": "bind-1",
            "version_id": "ver-1",
            "host_pushed": True,
        },
    )
    assert r_ok.status_code == 200
    assert r_ok.json() == {"confirmed": True, "host_pushed": True}
    assert captured[0]["actor_id"] == "cto-a"
    assert captured[0]["branch_name"] == "factory/m-push-1"

    # Cross-tenant caller denied via enforce_mission_tenant_access
    auth_b = AuthContext(
        api_key="k2",
        roles={"mutate", "internal", "read"},
        operator_id="cto-b",
        tenant_id="tenant-b",
    )
    app.dependency_overrides[MUTATION_AUTH] = lambda: auth_b
    r_denied = client.post(
        "/missions/m-push-1/push-local-branch/confirm",
        json={
            "branch_name": "factory/m-push-1",
            "pushed_commit": "abc1234",
            "binding_id": "bind-1",
            "host_pushed": True,
        },
    )
    assert r_denied.status_code == 403


def test_merge_queue_mutation_boundaries(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from orchestrator import merge_queue

    # 1) Missing baseline triggers load_workspace_baseline fallback
    called_load: list[Any] = []
    monkeypatch.setattr(
        merge_queue,
        "load_workspace_baseline",
        lambda ws: (called_load.append(ws), {"tests": []})[1],
    )
    pres = asyncio.run(
        merge_queue._evaluate_mq_preservation(
            mq_ws="ws-mq",  # type: ignore[arg-type]
            source_ws="ws-dummy",  # type: ignore[arg-type]
            meta={},
            settings=SimpleNamespace(),  # type: ignore[arg-type]
            preservation_runner=lambda *_a, **_k: {"verdict": "PRESERVED"},
        )
    )
    assert called_load == ["ws-dummy"]
    assert pres["verdict"] == "PRESERVED"

    # 2) Stale behavioural_report artifact_digest triggers stale_rebased_oracle block
    passed, val_res, _sec = merge_queue._evaluate_mq_validator_and_security(
        mission_id="m-mq-stale",
        bundle={"files": [], "generated_code": ""},
        meta={
            "runtime_qc_report": {"verdict": "PASS", "artifact_digest": "sha256:new"},
            "behavioural_report": {"status": "passed", "artifact_digest": "sha256:old"},
        },
        pres_res={"verdict": "PRESERVED"},
        rqca_res=None,
        rebased_digest="sha256:new",
        settings=SimpleNamespace(requirement_validation_enforcement_enabled=True),  # type: ignore[arg-type]
        rebased_needed=True,
    )
    assert passed is False
    assert val_res["reason"] == "stale_rebased_oracle"


