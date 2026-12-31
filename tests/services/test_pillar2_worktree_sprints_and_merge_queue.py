"""Pillar 2 unit & integration tests: CEO Sprint Board, parallel git worktrees, and Merge Queue."""

from __future__ import annotations

import dataclasses
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import api_gateway.routers.sprints as gw_sprints_mod
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from orchestrator import (
    dependency_provisioner,
    merge_queue,
    sprint_dispatcher,
    sprint_planner,
    storage_missions,
    storage_projects,
    storage_sprints,
)
from orchestrator.auth import AuthContext
from orchestrator.models import MissionRecord, MissionState
from orchestrator.routes import sprints as sprints_routes
from orchestrator.routes._deps import INTERNAL_AUTH, MUTATION_AUTH
from orchestrator.settings import load_settings
from orchestrator.workspace import MissionWorkspace
from orchestrator.workspace_git import WorkspaceError
from orchestrator.workspace_git_worktree import (
    cache_hub_artifact,
    cas_update_hub_branch,
    ensure_project_bare_hub,
    load_hub_artifact,
)

# What a mission carries once its completion gates have passed.
PASSED_GATES = {
    "security_compliance_report": {"status": "passed", "passed": True, "blocking": False}
}


class _InMemorySprintDB:
    """In-memory fake Postgres cursor/connection backing all storage_sprints SQL."""

    def __init__(self) -> None:
        self.sprints: dict[str, tuple[Any, ...]] = {}
        self.items: dict[str, tuple[Any, ...]] = {}
        self.queue: dict[str, tuple[Any, ...]] = {}
        self.bindings: dict[str, tuple[Any, ...]] = {}

    def connection(self) -> _Conn:
        return _Conn(self)


class _Cursor:
    def __init__(self, db: _InMemorySprintDB) -> None:
        self.db = db
        self._one: Any = None
        self._all: list[Any] = []

    def __enter__(self) -> _Cursor:
        return self

    def __exit__(self, *_: Any) -> None:
        return None

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        norm = " ".join(sql.split()).upper()
        now = datetime.now(UTC)
        if "INSERT INTO PROJECTS" in norm:
            return
        if "INSERT INTO PROJECT_SPRINTS" in norm:
            sid, pid, tid, title, epic, status, base_b, int_b, base_c, head_c, cap, likely, res, auto_enq, plan_j, meta_j = params
            row = (sid, pid, tid, title, epic, status, base_b, int_b, base_c, head_c, cap, likely, res, auto_enq, plan_j, meta_j, now, now)
            self.db.sprints[sid] = row
            self._one = row
        elif "FROM PROJECT_SPRINTS WHERE PROJECT_ID = %S AND SPRINT_ID = %S" in norm:
            row = self.db.sprints.get(params[1])
            self._one = row if row and row[1] == params[0] else None
        elif "FROM PROJECT_SPRINTS WHERE PROJECT_ID = %S" in norm:
            rows = [r for r in self.db.sprints.values() if r[1] == params[0]]
            self._all = [r for r in rows if r[5] == params[1]] if "AND STATUS = %S" in norm else rows
        elif "UPDATE PROJECT_SPRINTS" in norm:
            status, head_c, likely, res, plan_j, _m1, meta_j, pid, sid = params
            old = self.db.sprints.get(sid)
            if not old or old[1] != pid:
                self._one = None
                return
            updated = (
                old[0], old[1], old[2], old[3], old[4], status or old[5], old[6], old[7], old[8],
                head_c or old[9], old[10], likely if likely is not None else old[11],
                res if res is not None else old[12], old[13], plan_j or old[14], meta_j or old[15], old[16], now,
            )
            self.db.sprints[sid] = updated
            self._one = updated
        elif "INSERT INTO PROJECT_SPRINT_ITEMS" in norm:
            iid, sid, pid, wid, title, obj, lang, mtype, col, wave, sort_o, deps_j, files_j, crit_j, sow_id, sow_dig, likely, mid, app_j, blk, meta_j = params
            row = (iid, sid, pid, wid, title, obj, lang, mtype, col, wave, sort_o, deps_j, files_j, crit_j, sow_id, sow_dig, likely, mid, app_j, blk, meta_j, now, now)
            self.db.items[iid] = row
            self._one = row
        elif "FROM PROJECT_SPRINT_ITEMS WHERE SPRINT_ID = %S AND SPRINT_ITEM_ID = %S" in norm:
            r = self.db.items.get(params[1])
            self._one = r if r and r[1] == params[0] else None
        elif "FROM PROJECT_SPRINT_ITEMS WHERE SPRINT_ID = %S" in norm:
            rows = [r for r in self.db.items.values() if r[1] == params[0]]
            rows.sort(key=lambda x: (x[9], x[10]))
            self._all = rows
        elif "UPDATE PROJECT_SPRINT_ITEMS" in norm:
            if "MISSION_ID = NULL" in norm:
                meta_j, sid, iid, expected_mid = params
                old = self.db.items.get(iid)
                if not old or old[1] != sid or old[17] != expected_mid:
                    self._one = None
                    return
                merged = json.dumps({**json.loads(old[20] or "{}"), **json.loads(meta_j)})
                updated = (*old[:8], "sow_quoted", *old[9:17], None, old[18], None, merged, old[21], now)
                self.db.items[iid] = updated
                self._one = updated
                return
            (
                col, mid, sow_id, sow_dig, _a1, app_j, clr_blk, blk, _m1, meta_j, sid, iid,
            ) = params
            old = self.db.items.get(iid)
            if not old or old[1] != sid:
                self._one = None
                return
            new_blk = None if clr_blk else (blk if blk is not None else old[19])
            updated = (
                old[0], old[1], old[2], old[3], old[4], old[5], old[6], old[7],
                col, old[9], old[10], old[11], old[12], old[13],
                sow_id or old[14], sow_dig or old[15], old[16],
                mid or old[17], app_j or old[18], new_blk, meta_j or old[20],
                old[21], now,
            )
            self.db.items[iid] = updated
            self._one = updated
        elif "SELECT COALESCE(MAX(POSITION), 0) + 1 FROM PROJECT_MERGE_QUEUE" in norm:
            active = [
                r[12] for r in self.db.queue.values()
                if r[1] == params[0] and r[11] in {"queued", "rebasing", "verifying"}
            ]
            self._one = ((max(active) + 1) if active else 1,)
        elif "INSERT INTO PROJECT_MERGE_QUEUE" in norm:
            qid, pid, tid, sid, iid, mid, src_b, src_c, tgt_b, pos, by = params
            row = (
                qid, pid, tid, sid, iid, mid, src_b, src_c, tgt_b,
                None, None, "queued", pos, "[]", "{}", by, now, None,
            )
            self.db.queue[qid] = row
            self._one = row
        elif "FROM PROJECT_MERGE_QUEUE WHERE PROJECT_ID = %S AND QUEUE_ID = %S" in norm:
            r = self.db.queue.get(params[1])
            self._one = r if r and r[1] == params[0] else None
        elif "FROM PROJECT_MERGE_QUEUE WHERE PROJECT_ID = %S" in norm:
            rows = [r for r in self.db.queue.values() if r[1] == params[0]]
            if "AND STATUS = %S" in norm:
                rows = [r for r in rows if r[11] == params[1]]
            rows.sort(key=lambda x: x[12])
            self._all = rows
        elif "UPDATE PROJECT_MERGE_QUEUE" in norm:
            status, base_before, rebased_c, conf_j, gate_j, term, pid, qid = params
            old = self.db.queue.get(qid)
            if not old or old[1] != pid:
                self._one = None
                return
            updated = (
                old[0], old[1], old[2], old[3], old[4], old[5], old[6], old[7], old[8],
                base_before or old[9], rebased_c or old[10], status, old[12],
                conf_j or old[13], gate_j or old[14], old[15], old[16],
                now if term else old[17],
            )
            self.db.queue[qid] = updated
            self._one = updated
        elif "FROM PROJECT_REPO_BINDINGS" in norm:
            self._one = None

    def fetchone(self) -> Any:
        return self._one

    def fetchall(self) -> list[Any]:
        return self._all


class _Conn:
    def __init__(self, db: _InMemorySprintDB) -> None:
        self.db = db

    def __enter__(self) -> _Conn:
        return self

    def __exit__(self, *_: Any) -> None:
        return None

    def transaction(self) -> _Conn:
        return self

    def cursor(self) -> _Cursor:
        return _Cursor(self.db)


def test_parallel_git_worktrees_and_shared_manifest_dep_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sandbox_root = tmp_path / "sandbox"
    ws_root = sandbox_root / "workspaces"
    dep_root = sandbox_root / "dep-cache"
    monkeypatch.setenv("SANDBOX_WORKSPACE_ROOT", str(sandbox_root))
    monkeypatch.setenv("WORKSPACE_ROOT", str(ws_root))
    monkeypatch.setenv("WORKSPACE_LOCAL_IMPORT_ALLOWED_ROOTS", str(sandbox_root))
    monkeypatch.setenv("ENVIRONMENT", "development")
    settings = load_settings()

    base_ws = MissionWorkspace.create_from_files(
        {
            "requirements.txt": "pytest==8.3.0\n",
            "pkg/a.py": "def fa() -> int:\n    return 1\n",
            "pkg/b.py": "def fb() -> int:\n    return 2\n",
        },
        root=ws_root,
        settings=settings,
    )
    hub_dir, base_sha = ensure_project_bare_hub(
        "proj-wt",
        source_git_dir_or_ws=base_ws.workspace_dir,
        integration_branch="factory/sprint-1",
        ws_root=ws_root,
        settings=settings,
    )
    cache_hub_artifact(hub_dir, "index", base_sha, {"schema_version": "workspace_index.v1", "seeded": True})
    assert load_hub_artifact(hub_dir, "index", base_sha) == {
        "schema_version": "workspace_index.v1",
        "seeded": True,
    }

    wt1 = MissionWorkspace.create_worktree_from_hub(
        project_id="proj-wt",
        hub_dir=hub_dir,
        base_commit=base_sha,
        mission_id="m-squad-1",
        root=ws_root,
        settings=settings,
    )
    wt2 = MissionWorkspace.create_worktree_from_hub(
        project_id="proj-wt",
        hub_dir=hub_dir,
        base_commit=base_sha,
        mission_id="m-squad-2",
        root=ws_root,
        settings=settings,
    )
    assert (wt1.workspace_dir / ".git").is_file()
    assert (wt1.workspace_dir / ".thefactory" / "index.json").is_file()

    # Concurrent commits across parallel worktree threads (zero index.lock contention!)
    def _commit_worker(item: tuple[MissionWorkspace, str, str]) -> str:
        w, path, body = item
        return w.write_files({path: body}, f"update {path}")

    with ThreadPoolExecutor(max_workers=2) as pool:
        shas = list(
            pool.map(
                _commit_worker,
                [
                    (wt1, "pkg/a.py", "def fa() -> int:\n    return 10\n"),
                    (wt2, "pkg/b.py", "def fb() -> int:\n    return 20\n"),
                ],
            )
        )
    assert len(shas) == 2 and shas[0] != shas[1]

    # Shared content-addressed dependency cache hit across worktrees!
    res1 = dependency_provisioner.provision_workspace_dependencies(
        wt1.workspace_dir,
        mission_id="m-squad-1",
        workspace_id=wt1.workspace_id,
        dep_cache_root=dep_root,
        shared_by_manifest=True,
    )
    res2 = dependency_provisioner.provision_workspace_dependencies(
        wt2.workspace_dir,
        mission_id="m-squad-2",
        workspace_id=wt2.workspace_id,
        dep_cache_root=dep_root,
        shared_by_manifest=True,
    )
    assert res1["dep_cache_dir"] == res2["dep_cache_dir"]
    assert res2["shared_cache_hit"] is True

    # Modifying requirements.txt in wt2 produces a brand-new isolated cache hash!
    wt2.write_files({"requirements.txt": "pytest==8.3.0\nhttpx==0.28.0\n"}, "bump deps")
    res3 = dependency_provisioner.provision_workspace_dependencies(
        wt2.workspace_dir,
        mission_id="m-squad-2",
        workspace_id=wt2.workspace_id,
        dep_cache_root=dep_root,
        shared_by_manifest=True,
    )
    assert res3["dep_cache_dir"] != res1["dep_cache_dir"]

    # CAS branch update check
    promoted = cas_update_hub_branch(
        hub_dir, branch_name="factory/sprint-1", new_commit=shas[0], expected_old_commit=base_sha
    )
    assert promoted == shas[0]
    with pytest.raises(WorkspaceError):
        cas_update_hub_branch(
            hub_dir, branch_name="factory/sprint-1", new_commit=shas[1], expected_old_commit=base_sha
        )

    wt1.remove_worktree()
    assert not wt1.workspace_dir.exists()


@pytest.mark.asyncio
async def test_sprint_lifecycle_and_merge_queue_rebase_preservation_and_conflicts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sandbox_root = tmp_path / "sandbox"
    ws_root = sandbox_root / "workspaces"
    sow_dir = tmp_path / "output"
    monkeypatch.setenv("SANDBOX_WORKSPACE_ROOT", str(sandbox_root))
    monkeypatch.setenv("WORKSPACE_ROOT", str(ws_root))
    monkeypatch.setenv("WORKSPACE_LOCAL_IMPORT_ALLOWED_ROOTS", str(sandbox_root))
    monkeypatch.setenv("ENVIRONMENT", "development")

    base_settings = load_settings()
    settings = dataclasses.replace(
        base_settings,
        sprint_board_enabled=True,
        git_worktree_squads_enabled=True,
        merge_queue_enabled=True,
        sprint_max_parallel_missions=2,
        delivery_dir=sow_dir,
        workspace_root=ws_root,
    )

    db = _InMemorySprintDB()
    missions_store: dict[str, MissionRecord] = {}
    monkeypatch.setattr(storage_sprints, "get_connection", db.connection)
    monkeypatch.setattr(
        storage_projects,
        "upsert_work_item",
        lambda *a, **k: {"work_item_id": "wi-1", "status": k.get("status", "open")},
    )
    monkeypatch.setattr(storage_projects, "mark_work_items_done_for_mission", lambda *a, **k: 1)
    monkeypatch.setattr(
        storage_projects,
        "record_accepted_version",
        lambda *a, **k: {"version_id": "ver-mq-1", "is_current": True},
    )
    monkeypatch.setattr(
        sprint_planner,
        "build_project_decisions_context",
        lambda *a, **k: {
            "active_decisions": [],
            "pending_suggestions": [],
            "current_accepted_version": None,
        },
    )
    monkeypatch.setattr(
        storage_missions,
        "persist_intake_mission",
        lambda _s, rec, _stream: missions_store.setdefault(rec.mission_id, rec) is rec,
    )
    monkeypatch.setattr(
        storage_missions,
        "fetch_mission",
        lambda _s, mid: missions_store.get(mid),
    )
    monkeypatch.setattr(
        storage_missions,
        "list_missions_summary",
        lambda _s, **k: list(missions_store.values()),
    )

    # Seed project bare hub so Sprint worktrees materialize cleanly
    seed_ws = MissionWorkspace.create_from_files(
        {
            "billing/calc.py": "def tax(x: int) -> int:\n    return x // 10\n",
            "billing/report.py": "def render(v: int) -> str:\n    return f'total={v}'\n",
        },
        root=ws_root,
        settings=settings,
    )
    planned = sprint_planner.plan_and_quote_sprint(
        settings,
        project_id="proj-sprint",
        title="Billing Sprint",
        raw_tickets=[
            {
                "sprint_item_id": "t1",
                "title": "Update tax calc",
                "objective": "Add rounding to billing/calc.py",
                "requested_target_language": "python",
                "predicted_files": ["billing/calc.py"],
            },
            {
                "sprint_item_id": "t2",
                "title": "Update report format",
                "objective": "Format currency in billing/report.py",
                "requested_target_language": "python",
                "predicted_files": ["billing/report.py"],
            },
            {
                "sprint_item_id": "t3",
                "title": "Add calc audit hook",
                "objective": "Overlap billing/calc.py -> bumped to Wave 2",
                "requested_target_language": "python",
                "predicted_files": ["billing/calc.py"],
            },
        ],
        budget_cap_usd=25.0,
    )
    sprint_id = planned["sprint"]["sprint_id"]
    hub_dir, base_sha = ensure_project_bare_hub(
        "proj-sprint",
        source_git_dir_or_ws=seed_ws.workspace_dir,
        integration_branch=planned["sprint"]["integration_branch"],
        ws_root=ws_root,
        settings=settings,
    )
    storage_sprints.update_project_sprint(
        settings, "proj-sprint", sprint_id, head_commit=base_sha
    )
    items_by_id = {i["metadata"]["ticket_key"]: i for i in planned["items"]}
    ticket_1, ticket_2 = (items_by_id[k]["sprint_item_id"] for k in ("t1", "t2"))
    assert ticket_1.startswith(sprint_id)
    # t1 and t2 have disjoint files -> Wave 1; t3 overlaps billing/calc.py -> Wave 2!
    assert items_by_id["t1"]["wave_index"] == 1
    assert items_by_id["t2"]["wave_index"] == 1
    assert items_by_id["t3"]["wave_index"] == 2

    # Approve SOW & dispatch Wave 1 (2 parallel worktree missions!)
    sprint_dispatcher.approve_sprint_sow(
        settings, project_id="proj-sprint", sprint_id=sprint_id, unpriced_ack=True
    )
    dispatched = sprint_dispatcher.dispatch_ready_sprint_wave(
        settings, project_id="proj-sprint", sprint_id=sprint_id
    )
    assert len(dispatched["launched"]) == 2
    m1_id = str(dispatched["launched"][0]["mission_id"])
    m2_id = str(dispatched["launched"][1]["mission_id"])

    # Simulate both squad specialists committing disjoint edits and reaching COMPLETE
    m1 = missions_store[m1_id]
    m2 = missions_store[m2_id]
    ws1 = MissionWorkspace.open(m1.metadata["workspace"]["workspace_id"], settings=settings)
    ws2 = MissionWorkspace.open(m2.metadata["workspace"]["workspace_id"], settings=settings)
    ws1.write_files({"billing/calc.py": "def tax(x: int) -> int:\n    return round(x * 0.1)\n"}, "m1 edit")
    ws2.write_files({"billing/report.py": "def render(v: int) -> str:\n    return f'${v}'\n"}, "m2 edit")
    missions_store[m1_id] = m1.model_copy(
        update={"state": MissionState.complete, "metadata": {**m1.metadata, **PASSED_GATES}}
    )
    missions_store[m2_id] = m2.model_copy(
        update={"state": MissionState.complete, "metadata": {**m2.metadata, **PASSED_GATES}}
    )

    board = sprint_dispatcher.reconcile_sprint_board_state(
        settings, project_id="proj-sprint", sprint_id=sprint_id
    )
    assert len(board["columns"]["cto_review"]) == 2

    # Enqueue both into Merge Queue: M1 merges fast-forward; M2 rebases onto M1 and runs preservation gate!
    merge_queue.enqueue_verified_mission(
        settings,
        project_id="proj-sprint",
        mission_id=m1_id,
        sprint_id=sprint_id,
        sprint_item_id=ticket_1,
        target_branch=planned["sprint"]["integration_branch"],
    )
    merge_queue.enqueue_verified_mission(
        settings,
        project_id="proj-sprint",
        mission_id=m2_id,
        sprint_id=sprint_id,
        sprint_item_id=ticket_2,
        target_branch=planned["sprint"]["integration_branch"],
    )

    res_mq1 = await merge_queue.process_next_merge_queue_item(settings, project_id="proj-sprint")
    assert res_mq1["status"] == "merged"

    pres_calls: list[str] = []

    def _pres_pass(mq_ws: MissionWorkspace, **_kw: Any) -> dict[str, Any]:
        # Rebased worktree MUST contain BOTH M1's calc.py change AND M2's report.py change!
        assert "round(x * 0.1)" in mq_ws.read_file("billing/calc.py")
        assert "${v}" in mq_ws.read_file("billing/report.py")
        pres_calls.append(mq_ws.workspace_id)
        return {"verdict": "PRESERVED", "blocking": False}

    res_mq2 = await merge_queue.process_next_merge_queue_item(
        settings,
        project_id="proj-sprint",
        preservation_runner=_pres_pass,
    )
    assert res_mq2["status"] == "merged"
    assert len(pres_calls) == 1

    # Now test (a) semantic preservation regression after rebase -> gate_failed
    ws_reg = MissionWorkspace.create_worktree_from_hub(
        project_id="proj-sprint",
        hub_dir=hub_dir,
        base_commit=base_sha,
        mission_id="m-regress",
        root=ws_root,
        settings=settings,
    )
    ws_reg.write_files({"billing/extra.py": "BAD = 1\n"}, "semantic regression")
    missions_store["m-regress"] = MissionRecord(
        mission_id="m-regress",
        prompt="reg",
        requested_target_language="python",
        project_id="proj-sprint",
        state=MissionState.complete,
        metadata={"project_id": "proj-sprint", **PASSED_GATES, "workspace": {"workspace_id": ws_reg.workspace_id}},
        created_at=datetime.now(UTC),
    )
    merge_queue.enqueue_verified_mission(
        settings,
        project_id="proj-sprint",
        mission_id="m-regress",
        target_branch=planned["sprint"]["integration_branch"],
    )
    res_reg = await merge_queue.process_next_merge_queue_item(
        settings,
        project_id="proj-sprint",
        preservation_runner=lambda *_a, **_k: {"verdict": "REGRESSED", "blocking": True},
    )
    assert res_reg["status"] == "gate_failed"

    # And test (b) textual git rebase conflict -> conflict_escalated + spawn_conflict_resolution_mission!
    ws_conf = MissionWorkspace.create_worktree_from_hub(
        project_id="proj-sprint",
        hub_dir=hub_dir,
        base_commit=base_sha,  # branched before M1 modified billing/calc.py!
        mission_id="m-conflict",
        root=ws_root,
        settings=settings,
    )
    ws_conf.write_files({"billing/calc.py": "def tax(x: int) -> int:\n    return x * 999\n"}, "conflicting edit")
    missions_store["m-conflict"] = MissionRecord(
        mission_id="m-conflict",
        prompt="conflict",
        requested_target_language="python",
        project_id="proj-sprint",
        state=MissionState.complete,
        metadata={"project_id": "proj-sprint", **PASSED_GATES, "workspace": {"workspace_id": ws_conf.workspace_id}},
        created_at=datetime.now(UTC),
    )
    q_conf = merge_queue.enqueue_verified_mission(
        settings,
        project_id="proj-sprint",
        mission_id="m-conflict",
        target_branch=planned["sprint"]["integration_branch"],
    )
    res_conf = await merge_queue.process_next_merge_queue_item(settings, project_id="proj-sprint")
    assert res_conf["status"] == "conflict_escalated"
    assert "billing/calc.py" in res_conf["item"]["conflict_files"]

    repair = merge_queue.spawn_conflict_resolution_mission(
        settings, project_id="proj-sprint", queue_id=q_conf["queue_id"]
    )
    assert repair["repair_mission_id"] in missions_store
    # The repair starts from the merged code with the original change on top, conflicts included.
    repair_record = missions_store[repair["repair_mission_id"]]
    repair_ws = MissionWorkspace.open(
        repair_record.metadata["workspace"]["workspace_id"], settings=settings
    )
    conflicted = repair_ws.read_file("billing/calc.py")
    assert "<<<<<<<" in conflicted
    assert "round(x * 0.1)" in conflicted and "x * 999" in conflicted

    # Test FastAPI sprints router & API Gateway proxy handlers end-to-end
    import orchestrator.main as orch_main

    async def _noop_db(_app: Any) -> tuple[bool, bool]:
        return True, True

    monkeypatch.setattr(orch_main, "_ensure_db_ready", _noop_db)
    app = FastAPI()
    app.state.settings = settings
    auth_ctx = AuthContext(
        api_key="test-key",
        roles={"admin", "mutate", "internal", "read"},
        operator_id="cto",
    )
    app.dependency_overrides[INTERNAL_AUTH] = lambda: auth_ctx
    app.dependency_overrides[MUTATION_AUTH] = lambda: auth_ctx
    app.include_router(sprints_routes.router)
    client = TestClient(app)

    assert client.get("/internal/projects/proj-sprint/sprints").status_code == 200
    assert client.get(f"/internal/projects/proj-sprint/sprints/{sprint_id}").status_code == 200
    r_create = client.post(
        "/internal/projects/proj-sprint/sprints",
        json={"title": "Sprint 2", "epic_prompt": "- Add metrics.py\n- Add health.py"},
    )
    assert r_create.status_code == 200
    s2_id = r_create.json()["sprint"]["sprint_id"]
    s2_item_id = r_create.json()["items"][0]["sprint_item_id"]
    assert (
        client.patch(
            f"/internal/projects/proj-sprint/sprints/{s2_id}/items/{s2_item_id}",
            json={"column_state": "backlog"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/internal/projects/proj-sprint/sprints/{s2_id}/approve-sow",
            json={"unpriced_ack": True, "dispatch_wave": False},
        ).status_code
        == 200
    )
    assert client.post(f"/internal/projects/proj-sprint/sprints/{s2_id}/dispatch").status_code == 200
    assert client.get("/internal/projects/proj-sprint/merge-queue").status_code == 200
    assert client.post("/internal/projects/proj-sprint/merge-queue/process-next").status_code == 200
    assert (
        client.post(
            f"/internal/projects/proj-sprint/merge-queue/{q_conf['queue_id']}/resolve-conflict"
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/internal/projects/proj-sprint/merge-queue/missing-qid/resolve-conflict"
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/internal/projects/proj-sprint/merge-queue",
            json={"mission_id": "missing-mission"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/internal/projects/proj-sprint/merge-queue",
            json={"mission_id": m1_id, "process_now": True},
        ).status_code
        == 200
    )
    assert client.get("/internal/projects/bad$id/sprints").status_code == 400

    # Exercise rqca_runner & validator_runner failure gates + auto_enqueue_merge + blocker reconciliation
    res_empty = await merge_queue.process_next_merge_queue_item(
        settings, project_id="proj-sprint"
    )
    assert res_empty.get("reason") == "queue_empty"

    ws_rqc = MissionWorkspace.create_worktree_from_hub(
        project_id="proj-sprint",
        hub_dir=hub_dir,
        base_commit=base_sha,
        mission_id="m-rqc-fail",
        root=ws_root,
        settings=settings,
    )
    ws_rqc.write_files({"billing/rqc.py": "OK = 1\n"}, "rqc branch")
    missions_store["m-rqc-fail"] = MissionRecord(
        mission_id="m-rqc-fail",
        prompt="rqc",
        requested_target_language="python",
        project_id="proj-sprint",
        state=MissionState.complete,
        metadata={"project_id": "proj-sprint", **PASSED_GATES, "workspace": {"workspace_id": ws_rqc.workspace_id}},
        created_at=datetime.now(UTC),
    )
    merge_queue.enqueue_verified_mission(
        settings,
        project_id="proj-sprint",
        mission_id="m-rqc-fail",
        target_branch=planned["sprint"]["integration_branch"],
    )
    res_rqc = await merge_queue.process_next_merge_queue_item(
        settings,
        project_id="proj-sprint",
        rqca_runner=lambda *_a, **_k: {"verdict": "FAIL"},
    )
    assert res_rqc["status"] == "gate_failed"

    merge_queue.enqueue_verified_mission(
        settings,
        project_id="proj-sprint",
        mission_id="m-rqc-fail",
        target_branch=planned["sprint"]["integration_branch"],
    )
    res_val = await merge_queue.process_next_merge_queue_item(
        settings,
        project_id="proj-sprint",
        validator_runner=lambda *_a, **_k: {"blocking": True, "verdict": "FAIL"},
    )
    assert res_val["status"] == "gate_failed"

    # Reconcile failed/clarifying blockers + auto_enqueue_merge + shared dep cache edge cases
    s2_items = storage_sprints.list_sprint_items(settings, s2_id)
    s2_mid = str(s2_items[1]["mission_id"])
    missions_store[s2_mid] = missions_store[s2_mid].model_copy(
        update={"state": MissionState.failed, "metadata": {**missions_store[s2_mid].metadata, "failure_reason": "Compile error"}}
    )
    rec_failed = sprint_dispatcher.reconcile_sprint_board_state(
        settings, project_id="proj-sprint", sprint_id=s2_id
    )
    assert any(i.get("blocker_reason") == "Compile error" for i in rec_failed["items"])

    from orchestrator.dependency_provisioner_shared_cache import (
        compute_manifest_bundle_sha256,
        is_shared_manifest_cache_enabled,
        load_shared_manifest_result,
        maybe_provision_via_shared_cache,
        resolve_shared_manifest_cache_dir,
        save_shared_manifest_result,
    )
    from orchestrator.workspace_git_worktree import (
        WorkspaceSecurityError,
        _classify_diff_tokens,
    )

    monkeypatch.setenv("DEP_CACHE_SHARED_BY_MANIFEST_ENABLED", "true")
    assert is_shared_manifest_cache_enabled(None) is True
    assert is_shared_manifest_cache_enabled(False) is False
    assert (
        compute_manifest_bundle_sha256(
            tmp_path, ["missing.txt"], inferred_lang="python", declared_dependencies=["pytest==8.0"]
        )
        is not None
    )
    assert (
        resolve_shared_manifest_cache_dir(
            tmp_path,
            manifests=[],
            inferred_lang="python",
            data_classification="PUBLIC",
            dep_cache_root=tmp_path / "dc",
            declared_dependencies=[],
        )
        is None
    )
    bad_cache_dir = tmp_path / "bad-cache"
    bad_cache_dir.mkdir(exist_ok=True)
    (bad_cache_dir / ".thefactory_shared_ready.json").write_text("{corrupt", encoding="utf-8")
    assert load_shared_manifest_result(bad_cache_dir, mission_id="m", workspace_id="w") is None
    save_shared_manifest_result(tmp_path / "nonexistent-dir", "abcd", {})

    miss_res = maybe_provision_via_shared_cache(
        ws=tmp_path, manifests=[], inferred_lang="python", data_classification="PUBLIC",
        dep_cache_root=tmp_path / "dc2", declared_dependencies=["requests==2.32.0"],
        mission_id="m1", workspace_id="w1", warnings=[], explicit_flag=True,
        runner_fn=lambda sdir, _abs: {"ok": True, "dir": str(sdir)},
    )
    assert miss_res is not None and miss_res["shared_cache_hit"] is False
    hit_res = maybe_provision_via_shared_cache(
        ws=tmp_path, manifests=[], inferred_lang="python", data_classification="PUBLIC",
        dep_cache_root=tmp_path / "dc2", declared_dependencies=["requests==2.32.0"],
        mission_id="m2", workspace_id="w2", warnings=[], explicit_flag=True,
        runner_fn=lambda *_a: {"ok": False},
    )
    assert hit_res is not None and hit_res["shared_cache_hit"] is True

    # Stale lock eviction in shared_manifest_cache_lock
    import os
    import time

    from orchestrator.dependency_provisioner_shared_cache import shared_manifest_cache_lock

    stale_dir = tmp_path / "dc-stale" / ".locks"
    stale_dir.mkdir(parents=True, exist_ok=True)
    stale_lock = stale_dir / "deadbeef.lock"
    stale_lock.write_text("old", encoding="utf-8")
    os.utime(stale_lock, (time.time() - 400, time.time() - 400))
    with shared_manifest_cache_lock(tmp_path / "dc-stale", "deadbeef"):
        assert stale_lock.is_file()

    # Idempotent approve_sprint_sow, auto_enqueue_merge, no-worktree fallback, and all-shipped completion
    sprint_dispatcher.approve_sprint_sow(settings, project_id="proj-sprint", sprint_id=s2_id, unpriced_ack=True)
    with pytest.raises(LookupError):
        sprint_dispatcher.approve_sprint_sow(settings, project_id="proj-sprint", sprint_id="nope")
    s3 = sprint_planner.plan_and_quote_sprint(
        dataclasses.replace(settings, git_worktree_squads_enabled=False, merge_queue_auto_enqueue_enabled=True),
        project_id="proj-sprint", title="Auto Sprint", epic_prompt="- Auto item in auto.py", auto_enqueue_merge=True,
    )
    s3_id = s3["sprint"]["sprint_id"]
    no_wt_settings = dataclasses.replace(settings, git_worktree_squads_enabled=False, merge_queue_auto_enqueue_enabled=True)
    sprint_dispatcher.approve_sprint_sow(no_wt_settings, project_id="proj-sprint", sprint_id=s3_id, unpriced_ack=True)
    d3 = sprint_dispatcher.dispatch_ready_sprint_wave(no_wt_settings, project_id="proj-sprint", sprint_id=s3_id)
    m3_id = str(d3["launched"][0]["mission_id"])
    missions_store[m3_id] = missions_store[m3_id].model_copy(
        update={"state": MissionState.complete, "metadata": {**missions_store[m3_id].metadata, **PASSED_GATES, "workspace": {"workspace_id": ws1.workspace_id}}}
    )
    b3 = sprint_dispatcher.reconcile_sprint_board_state(no_wt_settings, project_id="proj-sprint", sprint_id=s3_id)
    assert len(b3["columns"]["merge_queue"]) == 1

    for it in storage_sprints.list_sprint_items(settings, s2_id):
        storage_sprints.transition_sprint_item_column(settings, s2_id, it["sprint_item_id"], column_state="shipped")
    done_board = sprint_dispatcher.reconcile_sprint_board_state(settings, project_id="proj-sprint", sprint_id=s2_id)
    assert done_board["sprint"]["status"] == "completed"

    classified = _classify_diff_tokens(
        ["R100", "old.py", "new.py", "D", "gone.py", "A", "fresh.py", "M", "mod.py"]
    )
    assert classified == {
        "added": ["fresh.py"],
        "modified": ["new.py", "mod.py"],
        "deleted": ["old.py", "gone.py"],
    }
    with pytest.raises(WorkspaceSecurityError):
        cas_update_hub_branch(hub_dir, branch_name="-bad", new_commit=base_sha)
    with pytest.raises(WorkspaceError):
        cas_update_hub_branch(
            hub_dir,
            branch_name="baseline",
            new_commit=base_sha,
            expected_old_commit="0" * 40,
        )

    # Exercise API Gateway proxy functions directly with stubbed proxy helpers
    class _StubGw:
        def _require_operator_access(self, **_k: Any) -> None:
            return None

        def _require_mutation_access(self, **_k: Any) -> None:
            return None

        def _validate_path_identifier(self, val: str, _lbl: str) -> str:
            return val

        def _caller_identity_headers(self, **_k: Any) -> dict[str, str]:
            return {"X-Operator-Id": "cto"}

    async def _fake_get(_gw: Any, path: str, **_k: Any) -> Any:
        return [{"proxied": path}] if path.endswith(("sprints", "merge-queue")) else {"proxied": path}

    async def _fake_post(_gw: Any, path: str, **_k: Any) -> dict[str, Any]:
        return {"proxied_post": path}

    async def _fake_patch(_gw: Any, path: str, **_k: Any) -> dict[str, Any]:
        return {"proxied_patch": path}

    monkeypatch.setattr(gw_sprints_mod, "_gw", lambda: _StubGw())
    monkeypatch.setattr(gw_sprints_mod, "call_proxy_get_with_identity", _fake_get)
    monkeypatch.setattr(gw_sprints_mod, "call_proxy_post_with_identity", _fake_post)
    monkeypatch.setattr(gw_sprints_mod, "call_proxy_patch_with_identity", _fake_patch)

    gw_app = FastAPI()
    gw_app.include_router(gw_sprints_mod.build_sprints_router())
    gw_client = TestClient(gw_app)
    for path in (
        "/v1/projects/p1/repo-binding",
        "/v1/projects/p1/sprints",
        "/v1/projects/p1/sprints/s1",
        "/v1/projects/p1/merge-queue",
    ):
        assert gw_client.get(path).status_code == 200
    assert gw_client.post("/v1/projects/p1/repo-binding", json={"mirror_rel_path": "bind-p1.git"}).status_code == 200
    assert gw_client.post("/v1/projects/p1/repo-binding/sync", json={}).status_code == 200
    assert gw_client.post("/v1/missions/m1/push-local-branch", json={}).status_code == 200
    assert gw_client.post("/v1/projects/p1/sprints", json={"title": "S1", "epic_prompt": "- A"}).status_code == 201
    assert gw_client.post("/v1/projects/p1/sprints/s1/approve-sow", json={}).status_code == 200
    assert gw_client.post("/v1/projects/p1/sprints/s1/dispatch").status_code == 200
    assert gw_client.patch("/v1/projects/p1/sprints/s1/items/i1", json={"column_state": "shipped"}).status_code == 200
    assert gw_client.post("/v1/projects/p1/merge-queue", json={"mission_id": "m1"}).status_code == 200
    assert gw_client.post("/v1/projects/p1/merge-queue/process-next").status_code == 200
    assert gw_client.post("/v1/projects/p1/merge-queue/q1/resolve-conflict").status_code == 200
