"""Run the V018-V021 storage SQL on a real PostgreSQL server.

The unit suites replace the database with fakes that match SQL text, so they cannot see a
wrong column, type or constraint. Set ``STORAGE_SQL_POSTGRES_URL`` to an admin connection on a
disposable server to run these. Each run creates and drops its own database.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import pytest

psycopg = pytest.importorskip("psycopg")

from orchestrator import (  # noqa: E402
    audit_events,
    migrations,
    project_audit,
    storage_agents,
    storage_core,
    storage_epics,
    storage_missions,
    storage_nightshift,
    storage_projects,
    storage_sprints,
)
from orchestrator.settings import load_settings  # noqa: E402

ADMIN_URL = os.getenv("STORAGE_SQL_POSTGRES_URL", "").strip()
pytestmark = pytest.mark.skipif(not ADMIN_URL, reason="STORAGE_SQL_POSTGRES_URL is not set")
SETTINGS = load_settings()
STORAGE_MODULES = (
    audit_events,
    project_audit,
    storage_agents,
    storage_core,
    storage_epics,
    storage_missions,
    storage_nightshift,
    storage_projects,
    storage_sprints,
)


@pytest.fixture(scope="module")
def database_url() -> Iterator[str]:
    name = f"storage_sql_{uuid.uuid4().hex[:10]}"
    parts = urlsplit(ADMIN_URL)
    url = urlunsplit((parts.scheme, parts.netloc, f"/{name}", parts.query, ""))
    with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
    try:
        migrations.apply_migrations(SETTINGS, connect=lambda _s: psycopg.connect(url))
        yield url
    finally:
        with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture
def run_sql(database_url: str, monkeypatch: pytest.MonkeyPatch) -> Any:
    @contextmanager
    def connect(*_a: Any, **_kw: Any) -> Iterator[Any]:
        with psycopg.connect(database_url, autocommit=True) as conn:
            yield conn

    for module in STORAGE_MODULES:
        for attr in ("get_connection", "get_read_connection"):
            if hasattr(module, attr):
                monkeypatch.setattr(module, attr, connect)

    def execute(sql: str, *params: Any) -> list[tuple[Any, ...]]:
        with psycopg.connect(database_url, autocommit=True) as conn:
            cur = conn.execute(sql, params)
            return cur.fetchall() if cur.description else []

    return execute


def _insert_mission(run_sql: Any, mission_id: str, state: str = "FAILED") -> None:
    run_sql(
        "INSERT INTO missions (mission_id, prompt, requested_target_language, state, "
        "metadata_json, created_at, updated_at) VALUES (%s,'x','python',%s,'{}',now(),now())",
        mission_id,
        state,
    )


def test_epic_update_keeps_approval_settings(run_sql: Any) -> None:
    storage_epics.upsert_project_epic(
        SETTINGS, project_id="pg-epic", title="T", epic_id="e1",
        require_human_rfc_approval=False, enable_designer_prototype=True,
    )
    epic = storage_epics.upsert_project_epic(
        SETTINGS, project_id="pg-epic", title="T", epic_id="e1", state="IN_PROGRESS"
    )
    assert (epic["require_human_rfc_approval"], epic["enable_designer_prototype"]) == (False, True)


def test_nightshift_budget_and_schedule(run_sql: Any) -> None:
    policy = storage_nightshift.upsert_nightshift_policy(
        SETTINGS, project_id="pg-night", enabled=True, manual_path_verified=True,
        cron_expr="15 3 * * *", timezone="America/New_York",
    )
    assert policy["next_run_at"]
    storage_nightshift.create_nightshift_run_with_budget_lock(SETTINGS, project_id="pg-night")
    # A run that never finished stops holding its budget after six hours.
    run_sql("UPDATE nightshift_runs SET started_at = now() - interval '7 hours'")
    run, _ = storage_nightshift.create_nightshift_run_with_budget_lock(
        SETTINGS, project_id="pg-night"
    )
    assert run["allocated_cap_usd"] > 0
    storage_nightshift.defer_nightshift_policy(
        SETTINGS, project_id="pg-night", next_run_at=datetime.now(UTC) + timedelta(minutes=30)
    )
    due = storage_nightshift.list_due_nightshift_policies(SETTINGS, now=datetime.now(UTC), limit=5)
    assert due == []

    saved = storage_nightshift.insert_nightshift_proposal(
        SETTINGS, run_id=run["run_id"], project_id="pg-night", finding_fingerprint="fp-1",
        base_git_commit="abc123", proposal_kind="cve_dep_hygiene", severity="high",
        title="T", summary="S", agent_id="AGENT-39-DEPABS",
    )
    assert saved is not None
    decide = storage_nightshift.update_nightshift_proposal_decision
    pid = saved["proposal_id"]
    _insert_mission(run_sql, "pg-fix")
    launched = decide(
        SETTINGS, proposal_id=pid, state="approved_mission_launched",
        spawned_mission_id="pg-fix", decided_by="cto", approval_hmac="sig",
    )
    assert launched is not None and launched["state"] == "approved_mission_launched"
    assert decide(SETTINGS, proposal_id=pid, state="dismissed", decided_by="x") is None


def test_only_the_first_retry_of_a_ticket_wins(run_sql: Any) -> None:
    storage_projects.upsert_project(SETTINGS, project_id="project-pg", project_name="P")
    run_sql(
        "INSERT INTO project_sprints (sprint_id, project_id, title, integration_branch) "
        "VALUES ('s1','project-pg','S','int')"
    )
    _insert_mission(run_sql, "pg-m1")
    run_sql(
        "INSERT INTO project_sprint_items (sprint_item_id, sprint_id, project_id, title, "
        "objective, mission_id) VALUES ('i1','s1','project-pg','T','o','pg-m1')"
    )
    reset = storage_sprints.reset_sprint_item_for_retry
    first = reset(SETTINGS, "s1", "i1", expected_mission_id="pg-m1", metadata={"launch_attempt": 2})
    assert first is not None and first["mission_id"] is None
    assert reset(SETTINGS, "s1", "i1", expected_mission_id="pg-m1", metadata={}) is None


def test_expired_recordings_are_deleted(run_sql: Any) -> None:
    storage_projects.upsert_project(SETTINGS, project_id="project-rec", project_name="P")
    for rec_id, days_old in (("old", 40), ("new", 1)):
        run_sql(
            "INSERT INTO project_workflow_recordings (recording_id, project_id, workflow_name, "
            "recording_json, retention_days, captured_at) "
            "VALUES (%s,'project-rec',%s,'{}',30, now() - %s * interval '1 day')",
            rec_id, rec_id, days_old,
        )
    assert storage_epics.purge_expired_workflow_recordings(SETTINGS) == 1
    assert run_sql("SELECT recording_id FROM project_workflow_recordings") == [("new",)]


def test_reimport_keeps_the_operators_decision(run_sql: Any) -> None:
    def save(source: str, status: str) -> dict[str, Any]:
        return storage_projects.upsert_project_decision(
            SETTINGS, project_id="pg-dec", decision_id="d1", decision_key="style.tabs",
            title="Tabs", value="Use tabs", source=source, status=status,
        )

    save("import", "suggested")
    storage_projects.update_project_decision_status(
        SETTINGS, "pg-dec", "d1", status="approved"
    )
    assert save("import", "suggested")["status"] == "approved"


@pytest.mark.asyncio
async def test_project_events_are_saved_and_stay_out_of_mission_lists(run_sql: Any) -> None:
    app = SimpleNamespace(state=SimpleNamespace(settings=SETTINGS, redis=None))
    for event in ("SPRINT_CREATED", "SPRINT_APPROVED"):
        await project_audit.record_project_event(
            app, project_id="pg-audit", event_type=event, object_type="project_sprint",
            object_id="s9", tenant_id="tenant-a",
        )
    rows = run_sql(
        "SELECT mission_id, event_type FROM agent_action_events "
        "WHERE mission_id LIKE 'system-project-%%' ORDER BY created_at"
    )
    assert [event for _, event in rows] == ["SPRINT_CREATED", "SPRINT_APPROVED"]
    assert len({mission_id for mission_id, _ in rows}) == 1
    listed = {m.mission_id for m in storage_missions.list_missions(
        SETTINGS, limit=100, exclude_system=True
    )}
    assert rows[0][0] not in listed
