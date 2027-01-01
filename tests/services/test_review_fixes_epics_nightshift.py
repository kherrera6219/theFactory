"""Regression tests for the epic and Night Shift defects found in the v3.1.0 review."""

from __future__ import annotations

import subprocess
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
import yaml
from orchestrator import (
    epic_children,
    epic_orchestrator,
    epic_verification,
    nightshift_approval,
    nightshift_budget,
    nightshift_jobs,
    nightshift_scheduler,
    sandbox_compose,
    sandbox_validators,
    storage,
    storage_epics,
    storage_missions,
    storage_nightshift,
)
from orchestrator.llm_delegation.config import current_data_classification
from orchestrator.models import MissionRecord, MissionState
from orchestrator.nightshift_schedule import next_scheduled_run
from orchestrator.settings import load_settings
from orchestrator.workspace import MissionWorkspace

NOW = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)


def _mission(mission_id: str, state: MissionState, **metadata: Any) -> MissionRecord:
    return MissionRecord(
        mission_id=mission_id,
        prompt="p",
        requested_target_language="python",
        state=state,
        metadata=metadata,
        created_at=NOW,
    )


# --- schedules -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("cron", "zone", "expected"),
    [
        ("0 2 * * *", "UTC", datetime(2027, 1, 1, 2, 0, tzinfo=UTC)),
        ("*/15 * * * *", "UTC", datetime(2026, 12, 31, 12, 15, tzinfo=UTC)),
        ("0 2 * * *", "America/Los_Angeles", datetime(2027, 1, 1, 10, 0, tzinfo=UTC)),
        ("30 6 * * 1-5", "UTC", datetime(2027, 1, 1, 6, 30, tzinfo=UTC)),
        ("0 0 * * 7", "UTC", datetime(2027, 1, 3, 0, 0, tzinfo=UTC)),
        ("0 0 29 2 *", "UTC", datetime(2028, 2, 29, 0, 0, tzinfo=UTC)),
        # A restricted day of month and a restricted weekday are alternatives in cron.
        ("0 0 15 * 6", "UTC", datetime(2027, 1, 2, 0, 0, tzinfo=UTC)),
    ],
)
def test_next_scheduled_run(cron: str, zone: str, expected: datetime) -> None:
    assert next_scheduled_run(cron, zone, after=NOW) == expected


@pytest.mark.parametrize(
    ("cron", "zone"),
    [
        ("0 2 * *", "UTC"),
        ("60 2 * * *", "UTC"),
        ("0 2 * * mon", "UTC"),
        ("*/0 * * * *", "UTC"),
        ("0 0 31 2 *", "UTC"),
        ("0 2 * * *", "Not/AZone"),
    ],
)
def test_unusable_schedules_are_rejected(cron: str, zone: str) -> None:
    with pytest.raises(ValueError):
        next_scheduled_run(cron, zone, after=NOW)


# --- Night Shift -----------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_local_mode_blocks_cloud_models_and_reports_real_spend(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = load_settings()
    async with nightshift_budget.bind_nightshift_budget_context(
        settings=settings,
        system_mission_id="system-nightshift-nsr-local",
        allocated_cap_usd=0.4,
        routing_mode="local_ollama",
    ):
        # This classification is what makes the provider layer refuse cloud calls.
        assert current_data_classification.get() == "TIER_3_REGULATED"
    monkeypatch.setattr(
        nightshift_budget,
        "get_mission_token_usage",
        AsyncMock(return_value={"estimated_cost_usd": 0.2, "total_tokens": 9, "call_count": 1}),
    )
    report = await nightshift_budget.summarize_nightshift_cfo_spend(
        settings=settings,
        system_mission_id="system-nightshift-nsr-local",
        allocated_cap_usd=0.4,
        routing_mode="local_ollama",
    )
    assert report["spent_usd"] == pytest.approx(0.2)


def test_running_shift_holds_its_budget() -> None:
    rows = iter([(0.05, True), (0.1, 0.5)])
    cur = SimpleNamespace(execute=lambda *_a: None, fetchone=lambda: next(rows))
    spent, known = storage_nightshift._query_rolling_spend(cur, "project-a", hours=24)
    assert spent == pytest.approx(0.6)
    assert known is True


@pytest.mark.asyncio
async def test_scheduler_moves_skipped_projects_out_of_the_way(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    policies = [
        {"project_id": "busy", "cron_expr": "0 2 * * *", "timezone": "UTC"},
        {"project_id": "empty", "cron_expr": "0 2 * * *", "timezone": "UTC"},
    ]
    outcomes = {
        "busy": {"executed": False, "reason": "yielded_to_active_missions"},
        "empty": {"executed": False, "reason": "no_accepted_workspace"},
    }
    deferred: dict[str, datetime] = {}
    monkeypatch.setattr(
        storage_nightshift,
        "defer_nightshift_policy",
        lambda _s, *, project_id, next_run_at: deferred.__setitem__(project_id, next_run_at),
    )
    for policy in policies:
        await nightshift_scheduler._defer_skipped_policy(
            load_settings(), policy, outcomes[policy["project_id"]]
        )
    await nightshift_scheduler._defer_skipped_policy(
        load_settings(), {"project_id": "ran"}, {"executed": True}
    )
    assert set(deferred) == {"busy", "empty"}
    assert (deferred["busy"] - datetime.now(UTC)).total_seconds() < 3600
    assert deferred["empty"] == next_scheduled_run("0 2 * * *")


def test_failed_replay_becomes_a_finding_without_being_scored_twice() -> None:
    findings = nightshift_jobs.run_workflow_replay_job(
        recordings=[{"recording_id": "rec-1", "workflow_name": "Checkout", "steps": []}],
        execution_results_by_id={"rec-1": {"passed": False, "status": "failed", "reason": "boom"}},
    )
    assert len(findings) == 1
    assert "boom" in str(findings[0])


def test_approved_proposal_starts_from_its_own_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = replace(load_settings(), workspace_root=tmp_path)
    source = MissionWorkspace.create_from_files(
        {"src/index.ts": b"export const a: number = 1;\n"}, root=tmp_path, settings=settings
    )
    reviewed = source.current_head()
    source.write_files({"src/index.ts": "export const a: number = 2;\n"}, "later work")
    monkeypatch.setattr(
        nightshift_approval.storage_projects,
        "list_accepted_versions",
        lambda *_a, **_k: [
            {"version_id": "v1", "git_commit": reviewed, "workspace_id": source.workspace_id}
        ],
    )
    proposal = {"project_id": "project-a", "base_version_id": "v1", "base_git_commit": reviewed}
    ws, language = nightshift_approval.prepare_proposal_workspace(
        settings, proposal, mission_id="mission-nsfix-1"
    )
    assert language == "typescript"
    assert "= 1" in ws.read_file("src/index.ts")
    assert "= 2" in source.read_file("src/index.ts")
    log = subprocess.run(
        ["git", "log", "--format=%H"], cwd=ws.workspace_dir, capture_output=True, text=True, check=True
    )
    assert reviewed in log.stdout.split()

    missing = {**proposal, "base_version_id": "gone", "base_git_commit": "0" * 40}
    with pytest.raises(nightshift_approval.ProposalCodeUnavailableError):
        nightshift_approval.prepare_proposal_workspace(settings, missing, mission_id="mission-x")


# --- epics -----------------------------------------------------------------------------------


def _component(cid: str, **changes: Any) -> dict[str, Any]:
    return {
        "component_id": cid,
        "title": cid,
        "target_language": "python",
        "subpath": cid,
        "depends_on": [],
        "estimated_usd": 0.4,
        "reserved_usd": 0.5,
        "status": "pending",
        "unit_passed": False,
        "child_mission_id": None,
        "metadata": {},
        **changes,
    }


@pytest.fixture
def epic_store(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    epic: dict[str, Any] = {
        "epic_id": "epic-1",
        "project_id": "project-a",
        "title": "Portal",
        "state": "IN_PROGRESS",
        "contract": {},
        "contract_digest": "d" * 64,
        "budget_cap_usd": None,
        "metadata": {"rfc_approved_by": "cto"},
        "components": [
            _component("api", status="queued", child_mission_id="m-api"),
            _component("ui", depends_on=["api"]),
        ],
    }
    missions = {"m-api": _mission("m-api", MissionState.running, epic_id="epic-1", project_id="project-a")}

    def _save_component(_s: Any, *, epic_id: str, component_id: str, **fields: Any) -> None:
        assert epic_id == "epic-1"
        for comp in epic["components"]:
            if comp["component_id"] == component_id:
                comp.update({k: v for k, v in fields.items() if v is not None})

    def _save_epic(_s: Any, **fields: Any) -> None:
        epic["metadata"].update(fields.pop("metadata", None) or {})
        epic.update(fields)

    def _persist(_s: Any, record: MissionRecord, _key: Any = None) -> bool:
        return missions.setdefault(record.mission_id, record) is record

    monkeypatch.setattr(storage_epics, "fetch_project_epic", lambda *_a: epic)
    monkeypatch.setattr(storage_epics, "upsert_epic_component", _save_component)
    monkeypatch.setattr(storage_epics, "upsert_project_epic", _save_epic)
    monkeypatch.setattr(storage, "fetch_mission", lambda _s, mid: missions.get(mid))
    monkeypatch.setattr(storage_missions, "persist_intake_mission", _persist)
    monkeypatch.setattr(
        epic_orchestrator, "save_approved_sow", lambda *_a, **_k: {"sow_id": "sow-1"}
    )
    monkeypatch.setattr(
        epic_orchestrator,
        "_collect_child_component_files",
        lambda _s, comp: ({f"{comp['subpath']}/x.py": "x = 1\n"}, True, {"passed": True}),
    )
    audits = AsyncMock()
    monkeypatch.setattr(epic_orchestrator, "record_audit_event", audits)
    return {"epic": epic, "missions": missions, "audits": audits}


def _epic_app(tmp_path: Path) -> SimpleNamespace:
    settings = SimpleNamespace(
        multi_department_epics_enabled=True,
        auto_transition_enabled=False,
        workspace_root=str(tmp_path / "ws"),
    )
    return SimpleNamespace(state=SimpleNamespace(settings=settings))


@pytest.mark.asyncio
async def test_finished_component_starts_the_one_waiting_for_it(
    epic_store: dict[str, Any], tmp_path: Path
) -> None:
    app = _epic_app(tmp_path)
    api, ui = epic_store["epic"]["components"]

    await epic_orchestrator.advance_epic_after_child(app, "m-api")
    assert (api["status"], ui["status"]) == ("running", "pending")

    epic_store["missions"]["m-api"].state = MissionState.complete
    await epic_orchestrator.advance_epic_after_child(app, "m-api")
    assert (api["status"], api["unit_passed"]) == ("verified", True)
    assert ui["status"] == "queued"
    child = epic_store["missions"][ui["child_mission_id"]]
    assert child.metadata["spend_cap_usd"] == 0.5
    event = epic_store["audits"].await_args.kwargs
    assert event["event_type"] == "EPIC_CONTRACT_PINNED"
    assert event["mission_id"] == child.mission_id


@pytest.mark.asyncio
async def test_verifying_early_leaves_unfinished_components_alone(
    epic_store: dict[str, Any], tmp_path: Path
) -> None:
    app = _epic_app(tmp_path)
    with pytest.raises(epic_children.EpicNotReadyError, match="api, ui"):
        await epic_orchestrator.verify_epic_integration(
            app=app, settings=app.state.settings, project_id="project-a", epic_id="epic-1"
        )
    assert [c["status"] for c in epic_store["epic"]["components"]] == ["running", "pending"]
    assert epic_store["epic"]["state"] == "IN_PROGRESS"


def test_repeated_launch_reuses_the_saved_mission(
    epic_store: dict[str, Any], tmp_path: Path
) -> None:
    epic = epic_store["epic"]
    ui = epic["components"][1]
    settings = _epic_app(tmp_path).state.settings
    launch = {"settings": settings, "epic": epic, "comp": ui, "contract_files": {"a.md": "a"}}
    first, _sow = epic_orchestrator._spawn_single_specialist_child(**launch)
    second, sow = epic_orchestrator._spawn_single_specialist_child(**launch)
    assert (first.mission_id, sow) == (second.mission_id, "sow-1")
    rebuilt = {**ui, "child_mission_id": first.mission_id}
    assert epic_children.child_mission_id(epic, rebuilt) != first.mission_id


@pytest.mark.asyncio
async def test_epic_contract_cannot_be_approved_twice(
    epic_store: dict[str, Any], tmp_path: Path
) -> None:
    app = _epic_app(tmp_path)
    with pytest.raises(ValueError, match="not waiting for approval"):
        await epic_orchestrator.approve_epic_rfc(
            app=app, settings=app.state.settings, project_id="project-a", epic_id="epic-1"
        )


def test_epic_update_keeps_approval_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, tuple[Any, ...]]] = []

    class _Cursor:
        def __enter__(self) -> _Cursor:
            return self

        def __exit__(self, *_a: object) -> None:
            return None

        def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
            calls.append((sql, params))

        def fetchone(self) -> tuple[Any, ...]:
            return ("epic-1", "project-a", "T", "BLOCKED", True, True, None, None, {}, {}, {}, {}, {}, NOW, NOW)

    @contextmanager
    def _connection() -> Any:
        yield SimpleNamespace(cursor=_Cursor, transaction=_Cursor)

    monkeypatch.setattr(storage_epics, "get_connection", _connection)
    storage_epics.upsert_project_epic(
        load_settings(), project_id="project-a", title="T", epic_id="epic-1", state="BLOCKED"
    )
    sql, params = next(c for c in calls if "INSERT INTO project_epics" in c[0])
    assert sql.count("%s") == len(params)
    assert params[4:6] == (None, None) == params[-2:]


@pytest.mark.parametrize(
    ("up_sql", "passed", "status"),
    [
        ("CREATE TABLE a (id TEXT PRIMARY KEY);", True, "verified"),
        ("CREATE TABLE a (id BIGINT GENERATED ALWAYS AS IDENTITY, tags TEXT[]);", True, "not_verified"),
        ("DO $$ BEGIN PERFORM 1; END $$;", True, "not_verified"),
        ("CREATE TABLE a (id TEXT); SELEC 1;", False, None),
    ],
)
def test_postgres_only_migrations_do_not_fail_an_epic(
    up_sql: str, passed: bool, status: str | None
) -> None:
    report = epic_verification._verify_sql_migrations_locally([{"version": "1", "up_sql": up_sql}])
    assert (report["passed"], report.get("status")) == (passed, status)


# --- compose ---------------------------------------------------------------------------------


def test_compose_manifest_disables_swap_and_keeps_dollar_signs(tmp_path: Path) -> None:
    spec = sandbox_compose.SandboxComposeSpec(
        workspace_dir=tmp_path,
        services=(
            sandbox_compose.ComposeServiceSpec(
                name="api",
                base_image="thefactory/sandbox-test-python:1",
                command='test -n "$(ls)"',
                env_vars={"PRICE": "$HOME"},
            ),
        ),
        runner_service="api",
    )
    manifest = sandbox_compose.render_hardened_compose_manifest(
        spec,
        run_token="t",
        daemon_workspace_fn=lambda _p: "/var/tmp/sbx/ws",
        daemon_deps_fn=str,
        seccomp_profile="",
        runtime="runsc",
    )
    service = manifest["services"]["api"]
    assert service["memswap_limit"] == service["mem_limit"]
    assert service["entrypoint"][-1] == 'test -n "$$(ls)"'
    assert service["environment"] == {"PRICE": "$$HOME"}
    assert service["runtime"] == "runsc"

    compose_file = tmp_path / "compose.yaml"
    compose_file.write_text(yaml.safe_dump(manifest), encoding="utf-8")
    sandbox_validators._validate_rqca_compose_file(compose_file)
    service["memswap_limit"] = "2g"
    compose_file.write_text(yaml.safe_dump(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="memswap_limit"):
        sandbox_validators._validate_rqca_compose_file(compose_file)
