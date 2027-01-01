"""Phase 3 remediation tests: H-23, VM-07, VM-08, VM-09, VM-10, and P5-7."""

from __future__ import annotations

import asyncio
import logging
import types
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, create_autospec

import pytest
from fastapi import FastAPI, HTTPException
from orchestrator import (
    audit_events,
    nightshift_scheduler,
    storage_nightshift,
    storage_projects,
    storage_sprints,
    workspace_binding_api,
)
from orchestrator.auth import AuthContext
from orchestrator.models import MissionRecord, MissionState
from orchestrator.routes import nightshift as nightshift_routes
from orchestrator.settings import load_settings
from orchestrator.workspace import MissionWorkspace


@pytest.mark.asyncio
async def test_h23_nightshift_audit_uses_real_signature_and_warns(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = FastAPI()
    app.state.settings = load_settings()

    recorded: list[dict[str, Any]] = []

    async def _fake_record_audit_event(_app: Any, **kwargs: Any) -> dict[str, Any]:
        recorded.append(kwargs)
        return {"event_id": "evt-real-1"}

    monkeypatch.setattr(audit_events, "record_audit_event", _fake_record_audit_event)
    monkeypatch.setattr(
        audit_events.storage,
        "fetch_mission",
        lambda _s, mid: MissionRecord(
            mission_id=mid,
            prompt="nightshift",
            requested_target_language="python",
            state=MissionState.complete,
            metadata={},
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        ),
    )

    await nightshift_scheduler._record_nightshift_audit_action(
        app=app,
        sys_mission_id="system-nightshift-nsr-1",
        project_id="proj-h23",
        run_id="nsr-1",
        status="completed",
        spent_usd=0.0425,
        proposals_count=2,
    )
    assert len(recorded) == 1
    assert recorded[0]["mission_id"] == "system-nightshift-nsr-1"
    assert recorded[0]["agent_id"] == "AGENT-04-ACCOUNTANT"
    assert recorded[0]["event_type"] == "NIGHTSHIFT_RUN_COMPLETED"
    assert recorded[0]["status"] == "SUCCESS"
    assert recorded[0]["object_type"] == "nightshift_run"
    assert recorded[0]["payload_summary"]["spent_usd"] == pytest.approx(0.0425)

    # app=None logs WARNING instead of crashing or silently dropping
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger=nightshift_scheduler.__name__):
        await nightshift_scheduler._record_nightshift_audit_action(
            app=None,
            sys_mission_id="system-nightshift-nsr-2",
            project_id="proj-h23",
            run_id="nsr-2",
            status="completed",
            spent_usd=0.0,
            proposals_count=0,
        )
    assert any(rec.levelno == logging.WARNING and "app is None" in rec.message for rec in caplog.records)

    # Audit write errors log WARNING (never silent DEBUG)
    boom_spy = create_autospec(audit_events.record_support_agent_action, spec_set=True)
    boom_spy.side_effect = RuntimeError("audit db down")
    monkeypatch.setattr(audit_events, "record_support_agent_action", boom_spy)
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger=nightshift_scheduler.__name__):
        await nightshift_scheduler._record_nightshift_audit_action(
            app=app,
            sys_mission_id="system-nightshift-nsr-3",
            project_id="proj-h23",
            run_id="nsr-3",
            status="failed",
            spent_usd=0.11,
            proposals_count=0,
        )
    assert any(rec.levelno == logging.WARNING and "audit db down" in rec.message for rec in caplog.records)

    # Missing record_support_agent_action logs WARNING cleanly
    monkeypatch.setattr(audit_events, "record_support_agent_action", None)
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger=nightshift_scheduler.__name__):
        await nightshift_scheduler._record_nightshift_audit_action(
            app=app,
            sys_mission_id="system-nightshift-nsr-4",
            project_id="proj-h23",
            run_id="nsr-4",
            status="completed",
            spent_usd=0.0,
            proposals_count=0,
        )
    assert any(rec.levelno == logging.WARNING and "unavailable" in rec.message for rec in caplog.records)


@pytest.mark.asyncio
async def test_vm07_exception_persists_cfo_spend_and_redacted_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = replace(load_settings(), workspace_root=tmp_path)
    app = FastAPI()
    app.state.settings = settings
    ws = MissionWorkspace.create_from_files({"app.py": b"x = 1\n"}, root=tmp_path, settings=settings)

    monkeypatch.setattr(
        storage_nightshift,
        "get_nightshift_policy",
        lambda _s, pid: {
            **storage_nightshift.default_nightshift_policy(pid, _s),
            "enabled": True,
            "manual_path_verified": True,
            "enabled_jobs": ["cve_dep_hygiene"],
        },
    )
    monkeypatch.setattr(
        storage_nightshift,
        "create_nightshift_run_with_budget_lock",
        lambda _s, **kw: (
            {
                "run_id": "nsr-err-1",
                "system_mission_id": "system-nightshift-nsr-err-1",
                "project_id": kw["project_id"],
                "base_version_id": "v1",
                "base_git_commit": ws.current_head(),
                "routing_mode": "tier4_economy",
                "allocated_cap_usd": 0.5,
                "spent_usd": 0.0,
                "status": "running",
                "jobs_summary": {},
                "started_at": datetime.now(UTC).isoformat(),
                "completed_at": None,
            },
            {"allocated_cap_usd": 0.5},
        ),
    )
    cfo_payload = {
        "agent_id": "AGENT-04-ACCOUNTANT",
        "spent_usd": 0.1375,
        "spend_cap_blocked": False,
        "routing_mode": "tier4_economy",
    }
    monkeypatch.setattr(
        nightshift_scheduler,
        "summarize_nightshift_cfo_spend",
        AsyncMock(return_value=cfo_payload),
    )
    monkeypatch.setattr(
        nightshift_scheduler,
        "_run_enabled_jobs",
        AsyncMock(side_effect=ValueError("secret=super-sensitive-token")),
    )
    finalized: dict[str, Any] = {}
    monkeypatch.setattr(
        storage_nightshift,
        "finalize_nightshift_run",
        lambda _s, **kw: finalized.update(kw) or {"run_id": kw["run_id"], "status": kw["status"]},
    )
    audit_spy = create_autospec(audit_events.record_support_agent_action, spec_set=True)
    monkeypatch.setattr(audit_events, "record_support_agent_action", audit_spy)

    res = await nightshift_scheduler.execute_project_nightshift_run(
        app,
        project_id="proj-vm07",
        source_ws=ws,
        target_commit=ws.current_head(),
        ignore_active_missions=True,
    )
    assert res["executed"] is False
    assert res["reason"] == "run_failed"
    assert res["error"] == "ValueError"
    assert res["spent_usd"] == pytest.approx(0.1375)
    assert finalized["status"] == "failed"
    assert finalized["spent_usd"] == pytest.approx(0.1375)
    assert finalized["jobs_summary"]["error"] == "ValueError"
    assert "super-sensitive-token" not in str(finalized["jobs_summary"])
    assert finalized["jobs_summary"]["cfo_report"] == cfo_payload
    audit_spy.assert_awaited_once()
    assert audit_spy.await_args.kwargs["status"] == "FAILED"


@pytest.mark.asyncio
async def test_vm08_continuous_lease_renewal_during_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = FastAPI()
    app.state.settings = load_settings()
    redis_client = MagicMock()
    lease = types.SimpleNamespace(name="nightshift-scheduler", mode="redis", acquired=True)

    renew_count = 0

    async def _fake_renew(_redis: Any, _lease: Any, _ttl: int) -> bool:
        nonlocal renew_count
        renew_count += 1
        return True

    async def _slow_run(_app: Any, *, project_id: str) -> dict[str, Any]:
        await asyncio.sleep(0.06)
        return {"executed": True, "project_id": project_id}

    monkeypatch.setattr(nightshift_scheduler, "renew_distributed_lease", _fake_renew)
    monkeypatch.setattr(nightshift_scheduler, "execute_project_nightshift_run", _slow_run)

    lease_ok, out = await nightshift_scheduler._run_project_with_lease_renewal(
        app,
        project_id="proj-vm08",
        redis_client=redis_client,
        lease=lease,
        ttl_seconds=60,
        renew_interval_seconds=0.015,
    )
    assert lease_ok is True
    assert out["executed"] is True
    # Initial renewal + multiple periodic renewals during the run
    assert renew_count >= 3

    # Lost lease before start skips execution cleanly
    monkeypatch.setattr(
        nightshift_scheduler,
        "renew_distributed_lease",
        AsyncMock(return_value=False),
    )
    run_spy = AsyncMock()
    monkeypatch.setattr(nightshift_scheduler, "execute_project_nightshift_run", run_spy)
    lease_ok_lost, lost_out = await nightshift_scheduler._run_project_with_lease_renewal(
        app,
        project_id="proj-vm08",
        redis_client=redis_client,
        lease=lease,
    )
    assert lease_ok_lost is False
    assert lost_out["reason"] == "lease_lost"
    run_spy.assert_not_awaited()

    # Local lease mode executes directly without Redis renewal
    local_lease = types.SimpleNamespace(name="nightshift-scheduler", mode="local", acquired=True)
    local_run = AsyncMock(return_value={"executed": True, "project_id": "proj-local"})
    monkeypatch.setattr(nightshift_scheduler, "execute_project_nightshift_run", local_run)
    local_ok, local_out = await nightshift_scheduler._run_project_with_lease_renewal(
        app,
        project_id="proj-local",
        redis_client=None,
        lease=local_lease,
    )
    assert local_ok is True
    assert local_out["executed"] is True
    local_run.assert_awaited_once()

    # Background renewal loop stops cleanly when renewal returns False
    seq_renew = AsyncMock(side_effect=[False])
    monkeypatch.setattr(nightshift_scheduler, "renew_distributed_lease", seq_renew)
    await nightshift_scheduler._renew_lease_loop(
        redis_client,
        lease,
        ttl_seconds=60,
        interval_seconds=0.001,
    )
    seq_renew.assert_awaited_once()


def test_vm09_has_active_daytime_missions_uses_summary_with_fallback(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    settings = load_settings()
    captured: dict[str, Any] = {}

    def _summary(_s: Any, *, limit: int = 100, exclude_system: bool = False) -> list[MissionRecord]:
        captured["limit"] = limit
        captured["exclude_system"] = exclude_system
        return [
            MissionRecord(
                mission_id="system-nightshift-nsr-1",
                prompt="sys",
                requested_target_language="python",
                state=MissionState.running,
                metadata={},
                created_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
        ]

    monkeypatch.setattr(nightshift_scheduler.storage, "list_missions_summary", _summary)
    assert nightshift_scheduler.has_active_daytime_missions(settings) is False
    assert captured == {"limit": 100, "exclude_system": True}

    # Fallback when test double lacks exclude_system keyword
    monkeypatch.setattr(
        nightshift_scheduler.storage,
        "list_missions_summary",
        lambda _s, limit=100: [
            MissionRecord(
                mission_id="mission-day-1",
                prompt="day",
                requested_target_language="python",
                state=MissionState.queued,
                metadata={},
                created_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
        ],
    )
    assert nightshift_scheduler.has_active_daytime_missions(settings) is True

    # Storage failure logs WARNING and returns False
    monkeypatch.setattr(
        nightshift_scheduler.storage,
        "list_missions_summary",
        MagicMock(side_effect=RuntimeError("db down")),
    )
    with caplog.at_level(logging.WARNING, logger=nightshift_scheduler.__name__):
        assert nightshift_scheduler.has_active_daytime_missions(settings) is False
    assert any(rec.levelno == logging.WARNING for rec in caplog.records)


@pytest.mark.asyncio
async def test_vm10_atomic_proposal_claim_concurrency_and_rollback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = FastAPI()
    app.state.settings = replace(load_settings(), tenant_isolation_enabled=False, environment="development")
    req = MagicMock(app=app)
    auth = AuthContext(api_key="k", roles={"admin", "mutate"}, operator_id="cto")
    monkeypatch.delenv("APPROVAL_HMAC_SECRET", raising=False)

    import orchestrator.main as _main

    monkeypatch.setattr(_main, "_ensure_db_ready", AsyncMock(return_value=(True, True)))
    monkeypatch.setattr(
        nightshift_routes,
        "prepare_proposal_workspace",
        lambda _s, _p, *, mission_id: (
            SimpleNamespace(
                workspace_id=f"ws-{mission_id}", base_commit="abc123", branch_name="baseline"
            ),
            "typescript",
        ),
    )
    monkeypatch.setattr(nightshift_routes, "discard_proposal_workspace", lambda _ws: None)
    monkeypatch.setattr(nightshift_routes, "record_audit_event", AsyncMock(return_value={"ok": True}))

    # Stateful fake DB table verifying native conditional UPDATE ... WHERE state = 'pending_cto'
    now = datetime.now(UTC)
    db_row: dict[str, Any] = {
        "proposal_id": "nsp-atomic-1",
        "run_id": "nsr-1",
        "project_id": "proj-a",
        "base_version_id": "v1",
        "base_git_commit": "abc123",
        "finding_fingerprint": "fp-1",
        "proposal_kind": "cve_dep_hygiene",
        "severity": "high",
        "title": "Fix CVE",
        "summary": "Upgrade package",
        "agent_id": "AGENT-05-SECURITY",
        "evidence": {},
        "proposed_patch_text": None,
        "estimated_fix_cost_usd": 0.4,
        "run_spent_usd": 0.05,
        "state": "pending_cto",
        "spawned_mission_id": None,
        "decided_by": None,
        "decided_at": None,
        "approval_hmac": None,
        "created_at": now,
        "updated_at": now,
    }

    def _to_tuple(r: dict[str, Any]) -> tuple[Any, ...]:
        return (
            r["proposal_id"], r["run_id"], r["project_id"], r["base_version_id"], r["base_git_commit"],
            r["finding_fingerprint"], r["proposal_kind"], r["severity"], r["title"], r["summary"],
            r["agent_id"], "{}", r["proposed_patch_text"], r["estimated_fix_cost_usd"], r["run_spent_usd"],
            r["state"], r["spawned_mission_id"], r["decided_by"], r["decided_at"], r["approval_hmac"],
            r["created_at"], r["updated_at"],
        )

    class _FakeCur:
        def __init__(self) -> None:
            self._result: tuple[Any, ...] | None = None

        def execute(self, sql: str, params: tuple[Any, ...]) -> None:
            self._result = None
            if "WHERE proposal_id = %s AND state = 'pending_cto'" in sql:
                mid, actor, hmac_sig, pid = params
                if db_row["proposal_id"] == pid and db_row["state"] == "pending_cto":
                    db_row.update(
                        state="approved_mission_launched",
                        spawned_mission_id=mid,
                        decided_by=actor,
                        decided_at=now,
                        approval_hmac=hmac_sig,
                    )
                    self._result = _to_tuple(db_row)
            elif "SET state = 'pending_cto'" in sql:
                pid, claimed_mid = params
                if (
                    db_row["proposal_id"] == pid
                    and db_row["state"] == "approved_mission_launched"
                    and db_row["spawned_mission_id"] == claimed_mid
                ):
                    db_row.update(
                        state="pending_cto",
                        spawned_mission_id=None,
                        decided_by=None,
                        decided_at=None,
                        approval_hmac=None,
                    )
            elif "SET spawned_mission_id = %s" in sql:
                actual_mid, pid, claimed_mid = params
                if db_row["proposal_id"] == pid and db_row["spawned_mission_id"] == claimed_mid:
                    db_row["spawned_mission_id"] = actual_mid
                    self._result = _to_tuple(db_row)

        def fetchone(self) -> tuple[Any, ...] | None:
            return self._result

        def __enter__(self) -> _FakeCur:
            return self

        def __exit__(self, *args: object) -> None:
            return None

    class _FakeConn:
        @contextmanager
        def transaction(self):
            yield

        def cursor(self) -> _FakeCur:
            return _FakeCur()

        def __enter__(self) -> _FakeConn:
            return self

        def __exit__(self, *args: object) -> None:
            return None

    monkeypatch.setattr(storage_nightshift, "get_connection", lambda: _FakeConn())
    monkeypatch.setattr(storage_nightshift, "get_nightshift_proposal", lambda _s, _id: dict(db_row))

    monkeypatch.setattr(nightshift_routes, "resolve_source_classification", lambda *_a: None)

    # 1. Mission creation failure rolls back claim back to pending_cto
    monkeypatch.setattr(
        nightshift_routes,
        "create_mission",
        AsyncMock(side_effect=RuntimeError("queue unavailable")),
    )
    with pytest.raises(RuntimeError, match="queue unavailable"):
        await nightshift_routes.approve_nightshift_proposal(
            req,
            "nsp-atomic-1",
            nightshift_routes.ProposalApproveRequest(decided_by="cto"),
            _auth=auth,
        )
    assert db_row["state"] == "pending_cto"
    assert db_row["spawned_mission_id"] is None
    assert db_row["approval_hmac"] is None

    # 2. Retry after rollback under concurrent calls creates EXACTLY ONE mission
    created_ids: list[str] = []

    async def _create_once(_req: Any, mreq: Any, _auth: Any = None) -> MissionRecord:
        await asyncio.sleep(0.02)
        created_ids.append(mreq.mission_id)
        return MissionRecord(
            mission_id=mreq.mission_id,
            prompt=mreq.prompt,
            requested_target_language="python",
            state=MissionState.queued,
            metadata={},
            created_at=now,
            updated_at=now,
        )

    monkeypatch.setattr(nightshift_routes, "create_mission", _create_once)
    results = await asyncio.gather(
        nightshift_routes.approve_nightshift_proposal(
            req, "nsp-atomic-1", nightshift_routes.ProposalApproveRequest(decided_by="cto"), _auth=auth
        ),
        nightshift_routes.approve_nightshift_proposal(
            req, "nsp-atomic-1", nightshift_routes.ProposalApproveRequest(decided_by="cto"), _auth=auth
        ),
        return_exceptions=True,
    )
    successes = [r for r in results if isinstance(r, dict)]
    conflicts = [r for r in results if isinstance(r, HTTPException) and r.status_code == 409]
    assert len(successes) == 1
    assert len(conflicts) == 1
    assert len(created_ids) == 1
    assert db_row["state"] == "approved_mission_launched"
    assert db_row["spawned_mission_id"] == created_ids[0]


@pytest.mark.asyncio
async def test_p5_7_mirror_prepared_then_host_push_confirmation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    sandbox_root = tmp_path / "sandbox"
    ws_root = sandbox_root / "workspaces"
    monkeypatch.setenv("SANDBOX_WORKSPACE_ROOT", str(sandbox_root))
    monkeypatch.setenv("WORKSPACE_ROOT", str(ws_root))
    settings = replace(load_settings(), workspace_root=ws_root)
    app = FastAPI()
    app.state.settings = settings

    ws = MissionWorkspace.create_from_files({"app.py": b"VAL = 1\n"}, root=ws_root, settings=settings)
    commit_sha = ws.current_head()
    mission = MissionRecord(
        mission_id="mission-p57",
        prompt="push",
        requested_target_language="python",
        project_id="proj-p57",
        state=MissionState.complete,
        metadata={
            "project_id": "proj-p57",
            "workspace": {"workspace_id": ws.workspace_id},
            "security_compliance_report": {"blocking": False},
        },
        created_at=datetime.now(UTC),
    )

    recorded_versions: list[dict[str, Any]] = []
    audit_events_seen: list[dict[str, Any]] = []

    def _fake_record_ver(_s: Any, **kw: Any) -> dict[str, Any]:
        recorded_versions.append(kw)
        return {"version_id": f"ver-{len(recorded_versions)}", "is_current": kw["promote_current"]}

    async def _fake_audit(_app: Any, **kw: Any) -> dict[str, Any]:
        audit_events_seen.append(kw)
        return {"event_id": f"evt-{len(audit_events_seen)}"}

    monkeypatch.setattr(
        storage_sprints,
        "fetch_project_repo_binding",
        lambda _s, _p: {
            "binding_id": "bind-p57",
            "mirror_rel_path": "bind-p57.git",
            "default_branch": "main",
        },
    )
    monkeypatch.setattr(
        workspace_binding_api,
        "resolve_mirror_git_dir",
        lambda _rel, settings=None: tmp_path / "mirror.git",
    )
    monkeypatch.setattr(
        workspace_binding_api,
        "push_verified_commit_to_mirror",
        lambda _ws, **_kw: {"pushed_commit": commit_sha},
    )
    monkeypatch.setattr(storage_projects, "record_accepted_version", _fake_record_ver)
    monkeypatch.setattr(workspace_binding_api, "record_audit_event", _fake_audit)

    # 1. Mirror preparation does NOT promote_current and emits MIRROR_BRANCH_PREPARED
    prep = await workspace_binding_api.push_verified_mission_branch(
        app=app,
        settings=settings,
        mission=mission,
        branch_name="factory/mission-p57",
    )
    assert prep["host_pushed"] is False
    assert prep["audit_event_type"] == "MIRROR_BRANCH_PREPARED"
    assert recorded_versions[0]["promote_current"] is False
    assert audit_events_seen[0]["event_type"] == "MIRROR_BRANCH_PREPARED"
    assert audit_events_seen[0]["payload_summary"]["host_pushed"] is False

    # 2. Failed host push does NOT promote_current, logs WARNING, emits FAILED audit
    with caplog.at_level(logging.WARNING, logger=workspace_binding_api.__name__):
        failed = await workspace_binding_api.confirm_host_git_branch_push(
            app=app,
            settings=settings,
            mission=mission,
            branch_name="factory/mission-p57",
            pushed_commit=commit_sha,
            binding_id="bind-p57",
            version_id=prep["version_id"],
            host_pushed=False,
            failure_reason="branch checked out",
        )
    assert failed["confirmed"] is False
    assert failed["audit_status"] == "FAILED"
    assert len(recorded_versions) == 1
    assert audit_events_seen[1]["event_type"] == "LOCAL_GIT_BRANCH_PUSHED"
    assert audit_events_seen[1]["status"] == "FAILED"
    assert any("branch checked out" in rec.message for rec in caplog.records)

    # 3. Successful host push promotes current and emits LOCAL_GIT_BRANCH_PUSHED SUCCESS
    ok = await workspace_binding_api.confirm_host_git_branch_push(
        app=app,
        settings=settings,
        mission=mission,
        branch_name="factory/mission-p57",
        pushed_commit=commit_sha,
        binding_id="bind-p57",
        version_id=prep["version_id"],
        host_pushed=True,
    )
    assert ok["confirmed"] is True
    assert ok["host_pushed"] is True
    assert recorded_versions[1]["promote_current"] is True
    assert audit_events_seen[2]["event_type"] == "LOCAL_GIT_BRANCH_PUSHED"
    assert audit_events_seen[2]["status"] == "SUCCESS"

    # 4. Unsafe branch name and blank commit rejected
    with pytest.raises(HTTPException) as exc_bad_branch:
        await workspace_binding_api.confirm_host_git_branch_push(
            app=app,
            settings=settings,
            mission=mission,
            branch_name="main",
            pushed_commit=commit_sha,
            binding_id="bind-p57",
            host_pushed=True,
        )
    assert exc_bad_branch.value.status_code == 400
    with pytest.raises(HTTPException) as exc_bad_sha:
        await workspace_binding_api.confirm_host_git_branch_push(
            app=app,
            settings=settings,
            mission=mission,
            branch_name="factory/mission-p57",
            pushed_commit="   ",
            binding_id="bind-p57",
            host_pushed=True,
        )
    assert exc_bad_sha.value.status_code == 400
