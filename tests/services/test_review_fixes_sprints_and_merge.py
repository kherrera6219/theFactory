"""Regression tests for sprint, merge queue, replay and erasure defects from the v3.1.0 review."""

from __future__ import annotations

import json
import subprocess
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from orchestrator import (
    compliance_dsar_files,
    cto_review_repair,
    merge_queue_checks,
    merge_queue_repair,
    sprint_dispatcher,
    sprint_planner,
    storage_sprints,
    workflow_playwright,
    workspace_git_worktree,
)
from orchestrator.artifact_content import ArtifactContentUnavailable
from orchestrator.indexer_delta_sync import index_workspace_delta
from orchestrator.models import MissionRecord, MissionState
from orchestrator.settings import Settings, load_settings
from orchestrator.workspace import MissionWorkspace, _run_git


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=cwd, check=True, capture_output=True, text=True,
    ).stdout.strip()


def _settings(tmp_path: Path) -> Settings:
    root = tmp_path / "workspaces"
    root.mkdir(exist_ok=True)
    return replace(load_settings(), workspace_root=root, delivery_dir=str(tmp_path / "out"))


def _project_hub(tmp_path: Path, settings: Settings) -> tuple[Path, Path]:
    """Return a user's repository and the project hub made from it."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "a.py").write_text("A = 1\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "first")
    hub, _ = workspace_git_worktree.ensure_project_bare_hub(
        "proj", source_git_dir_or_ws=repo / ".git", base_ref="refs/heads/main", settings=settings
    )
    return repo, hub


def _worktree(hub: Path, settings: Settings, mission_id: str) -> MissionWorkspace:
    return MissionWorkspace.create_worktree_from_hub(
        project_id="proj", hub_dir=hub, base_commit="refs/heads/baseline",
        mission_id=mission_id, workspace_id=f"ws-{mission_id}", settings=settings,
    )


# --- sprint planning ------------------------------------------------------------------------


@pytest.mark.parametrize("language", ["go", "c", "r", "zig", "ocaml"])
def test_explicit_language_is_kept(language: str) -> None:
    assert sprint_planner._resolve_ticket_language(language, "a python thing", "python") == language


def test_unknown_language_is_refused() -> None:
    with pytest.raises(ValueError, match="Unsupported"):
        sprint_planner._resolve_ticket_language("cobol-ish", "", "python")


def test_two_sprints_do_not_share_ticket_ids() -> None:
    planned = []
    for sprint_id in ("sprint-a", "sprint-b"):
        tickets = sprint_planner._parse_epic_lines_to_raw_tickets("- First job\n- Second job", "go")
        tickets[1]["depends_on"] = ["ticket-1"]
        sprint_planner._scope_ticket_ids_to_sprint(sprint_id, tickets)
        planned.append(tickets)
    first, second = planned
    assert {t["sprint_item_id"] for t in first}.isdisjoint(t["sprint_item_id"] for t in second)
    assert first[1]["depends_on"] == [first[0]["sprint_item_id"]]


# --- sprint dispatch ------------------------------------------------------------------------


def _ticket(tid: str, wave: int, files: list[str], **extra: Any) -> dict[str, Any]:
    return {
        "sprint_item_id": tid, "wave_index": wave, "sort_order": wave, "sow_id": "sow",
        "column_state": "sow_quoted", "predicted_files": files, "depends_on": [], **extra,
    }


def _ready(items: list[dict[str, Any]], failed: set[str] | None = None) -> list[str]:
    by_id = {i["sprint_item_id"]: i for i in items}
    chosen = sprint_dispatcher._select_ready_wave_items(items, by_id, failed)
    return [i["sprint_item_id"] for i in chosen]


def test_later_wave_waits_only_for_tickets_that_share_its_files() -> None:
    running = _ticket("one", 1, ["src/a.py"], column_state="in_engineering", mission_id="m")
    assert _ready([running, _ticket("two", 2, ["src/A.py"])]) == []
    assert _ready([running, _ticket("two", 2, ["src/b.py"])]) == ["two"]
    # A ticket that declares no files could touch anything.
    assert _ready([running, _ticket("two", 2, [])]) == []


def test_failed_ticket_does_not_hold_back_the_others() -> None:
    failed = _ticket("one", 1, ["a.py"], column_state="in_engineering", mission_id="m")
    assert _ready([failed, _ticket("two", 2, ["a.py"])], {"one"}) == ["two"]


def test_repeated_launch_is_the_same_mission_and_a_retry_is_a_new_one() -> None:
    item = _ticket("s-ticket-1", 1, [])
    first = sprint_dispatcher._ticket_mission_id(item)
    assert sprint_dispatcher._ticket_mission_id(dict(item)) == first
    retried = {**item, "metadata": {"launch_attempt": 2}}
    assert sprint_dispatcher._ticket_mission_id(retried) != first


def test_ticket_is_not_started_without_the_projects_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = replace(_settings(tmp_path), git_worktree_squads_enabled=True)
    _project_hub(tmp_path, settings)
    monkeypatch.setattr(storage_sprints, "fetch_project_repo_binding", lambda *_a: None)
    with pytest.raises(sprint_dispatcher.TicketSourceUnavailableError):
        sprint_dispatcher._prepare_ticket_worktree(
            settings, project_id="proj", sprint={"base_commit": "0" * 40}, mission_id="m1"
        )


# --- merge queue ----------------------------------------------------------------------------


def _mission(project: str | None, state: MissionState = MissionState.running) -> MissionRecord:
    return MissionRecord(
        mission_id="m-merge", prompt="p", requested_target_language="python", state=state,
        project_id=project, metadata={}, created_at=datetime(2026, 12, 31, tzinfo=UTC),
    )


def test_only_the_projects_own_verified_missions_may_merge() -> None:
    reason = merge_queue_checks.merge_ineligibility_reason
    assert "does not belong" in str(reason(_mission("other"), "proj"))
    assert "does not belong" in str(reason(_mission(None), "proj"))
    unfinished = reason(_mission("proj"), "proj")
    assert unfinished and "does not belong" not in unfinished


def test_ticket_must_belong_to_the_mission_being_merged(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(storage_sprints, "fetch_project_sprint", lambda *_a: {"sprint_id": "s"})
    monkeypatch.setattr(storage_sprints, "fetch_sprint_item", lambda *_a: {"mission_id": "other"})
    with pytest.raises(ValueError, match="not delivered by"):
        merge_queue_checks.require_matching_sprint_ticket(
            load_settings(), project_id="proj", mission_id="m", sprint_id="s", sprint_item_id="t"
        )


def test_merged_commit_is_kept_in_the_mission_workspace(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo, hub = _project_hub(tmp_path, settings)
    source = MissionWorkspace.create_from_files(
        {"a.py": b"A = 1\n"}, root=settings.workspace_root, settings=settings
    )
    merged = _git(repo, "rev-parse", "HEAD")
    kept = merge_queue_checks.keep_merged_commit_in_workspace(
        source, hub_dir=hub, commit=merged, queue_id="mq-1"
    )
    assert kept is True
    assert _run_git(source.workspace_dir, ["cat-file", "-t", merged]).stdout.strip() == "commit"


def test_repair_starts_from_the_original_change_with_its_conflicts(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    _, hub = _project_hub(tmp_path, settings)
    commits = {}
    for name, value in (("target", 2), ("change", 3)):
        ws = _worktree(hub, settings, name)
        ws.write_files({"a.py": f"A = {value}\n"}, name)
        commits[name] = ws.current_head()
    ws, conflicts = merge_queue_repair._create_repair_workspace(
        settings, project_id="proj", repair_id="fix",
        q_item={"base_commit_before": commits["target"], "source_commit": commits["change"]},
    )
    text = (ws.workspace_dir / "a.py").read_text(encoding="utf-8")
    assert conflicts == ["a.py"]
    assert "A = 2" in text and "A = 3" in text


def test_a_running_repair_is_not_started_twice(monkeypatch: pytest.MonkeyPatch) -> None:
    running = _mission("proj")
    monkeypatch.setattr(merge_queue_repair.storage_missions, "fetch_mission", lambda *_a: running)
    gate = {"repair_attempt": 1, "repair_mission_id": running.mission_id}
    with pytest.raises(ValueError, match="already exists"):
        merge_queue_repair._next_repair_id(load_settings(), "mq-1", gate)
    failed = _mission("proj", MissionState.failed)
    monkeypatch.setattr(merge_queue_repair.storage_missions, "fetch_mission", lambda *_a: failed)
    new_id, attempt = merge_queue_repair._next_repair_id(load_settings(), "mq-1", gate)
    assert attempt == 2 and new_id != running.mission_id


# --- repository history and indexing --------------------------------------------------------


def test_mission_branch_shares_history_with_the_users_repository(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    repo, hub = _project_hub(tmp_path, settings)
    ws = _worktree(hub, settings, "m1")
    ws.write_files({"b.py": "B = 1\n"}, "add b")
    _git(repo, "fetch", "-q", str(ws.workspace_dir), "HEAD:refs/heads/factory/m1")
    main = _git(repo, "rev-parse", "main")
    assert _git(repo, "merge-base", "main", "factory/m1") == main
    assert _git(repo, "diff", "--name-only", "main...factory/m1") == "b.py"


def test_changed_file_may_call_into_an_unchanged_one(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    ws = MissionWorkspace.create_from_files(
        {"lib.py": b"def helper():\n    return 1\n", "app.py": b"def main():\n    return 0\n"},
        root=settings.workspace_root, settings=settings,
    )
    before = ws.current_head()
    index = index_workspace_delta(ws, old_commit=None, new_commit=before)
    ws.write_files(
        {"app.py": "from lib import helper\n\ndef main():\n    return helper()\n"}, "call helper"
    )
    updated = index_workspace_delta(
        ws, old_commit=before, new_commit=ws.current_head(), prior_index=index
    )
    assert any(
        "helper" in json.dumps(edge) for edge in updated["symbol_graph"].get("call_edges", [])
    ), updated["symbol_graph"].keys()


# --- replay and review ----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_replay_refuses_a_mission_from_another_project(monkeypatch: pytest.MonkeyPatch) -> None:
    other = _mission("other")
    monkeypatch.setattr(workflow_playwright.storage, "fetch_mission", lambda *_a: other)
    with pytest.raises(workflow_playwright.WorkflowMissionMismatch):
        await workflow_playwright._load_project_mission(load_settings(), "proj", "m-merge")


def test_replay_does_not_pass_when_the_browser_failed_or_had_no_page() -> None:
    summary = {"status": "passed", "passed": True}
    failure = workflow_playwright._browser_failure_reason({"verdict": "FAIL"}, 0)
    assert failure
    for execution in ({"browser_failure": failure}, {"not_run_reason": "no page"}):
        outcome = workflow_playwright._apply_browser_outcome(summary, execution)
        assert (outcome["status"], outcome["passed"]) == ("failed", False)
    assert workflow_playwright._browser_failure_reason({"verdict": "PASS"}, 0) == ""
    assert workflow_playwright._apply_browser_outcome(summary, {"browser_failure": ""}) == summary


def test_review_reads_the_delivered_code_or_stops(monkeypatch: pytest.MonkeyPatch) -> None:
    mission: Any = SimpleNamespace(mission_id="m", requested_target_language="python")
    listed = {"artifact_id": "a.py", "artifact_type": "generated_code"}
    monkeypatch.setattr(
        cto_review_repair, "load_build_artifact_with_text",
        lambda _s, _m, record: {**record, "artifact_text": "print('delivered')\n"},
    )
    files, _ = cto_review_repair._extract_current_files_and_baselines(
        mission, {}, listed, load_settings()
    )
    assert files[0]["content"] == "print('delivered')\n"

    def unavailable(*_a: Any) -> Any:
        raise ArtifactContentUnavailable("gone")

    monkeypatch.setattr(cto_review_repair, "load_build_artifact_with_text", unavailable)
    with pytest.raises(cto_review_repair.ReviewNotAppliedError, match="could not be read"):
        cto_review_repair._extract_current_files_and_baselines(mission, {}, listed, load_settings())


# --- erasure --------------------------------------------------------------------------------


def test_erasure_removes_the_missions_workspace_and_leaves_shared_ones(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    _, hub = _project_hub(tmp_path, settings)
    mine, other = _worktree(hub, settings, "m1"), _worktree(hub, settings, "m2")
    result = compliance_dsar_files._erase_filesystem(settings, "m1", (other.workspace_id,))
    assert result["status"] == "erased"
    assert not mine.workspace_dir.exists() and other.workspace_dir.exists()
    assert "m1" not in _git(hub, "branch", "--list")


# --- retrying and reconciling tickets -------------------------------------------------------


def _retry(monkeypatch: pytest.MonkeyPatch, item: Any, mission: Any, saved: Any = None) -> Any:
    calls: list[dict[str, Any]] = []

    def reset(*_a: Any, **kwargs: Any) -> Any:
        calls.append(kwargs)
        return saved

    monkeypatch.setattr(storage_sprints, "fetch_sprint_item", lambda *_a: item)
    monkeypatch.setattr(storage_sprints, "reset_sprint_item_for_retry", reset)
    monkeypatch.setattr(sprint_dispatcher.storage_missions, "fetch_mission", lambda *_a: mission)
    result = sprint_dispatcher.retry_sprint_item(
        load_settings(), project_id="proj", sprint_id="s", sprint_item_id="t"
    )
    return result, calls


def test_failed_ticket_can_be_retried_as_a_new_attempt(monkeypatch: pytest.MonkeyPatch) -> None:
    item = _ticket("t", 1, [], column_state="in_engineering", mission_id="m1")
    result, calls = _retry(monkeypatch, item, _mission("proj", MissionState.failed), {"ok": 1})
    assert result == {"ok": 1}
    assert calls[0]["expected_mission_id"] == "m1"
    assert calls[0]["metadata"] == {"launch_attempt": 2, "previous_mission_ids": ["m1"]}


def test_only_a_failed_ticket_can_be_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    launched = _ticket("t", 1, [], column_state="in_engineering", mission_id="m1")
    failed = _mission("proj", MissionState.failed)
    for item, mission, message in (
        (_ticket("t", 1, []), None, "not been launched"),
        ({**launched, "column_state": "shipped"}, failed, "in engineering"),
        (launched, _mission("proj"), "has not failed"),
        (launched, failed, "changed while"),
    ):
        with pytest.raises(ValueError, match=message):
            _retry(monkeypatch, item, mission)
    with pytest.raises(LookupError):
        _retry(monkeypatch, None, None)


def test_failed_missions_are_recognised_on_the_board(monkeypatch: pytest.MonkeyPatch) -> None:
    items = [
        _ticket(tid, 1, [], column_state="in_engineering", mission_id=mid)
        for tid, mid in (("one", "m-merge"), ("two", "gone"))
    ]
    monkeypatch.setattr(
        sprint_dispatcher.storage_missions, "list_missions_summary",
        lambda *_a, **_k: [_mission("proj", MissionState.failed)],
    )
    assert sprint_dispatcher._failed_ticket_ids(load_settings(), "proj", items) == ({"one"}, set())


def test_unavailable_code_holds_one_ticket_without_stopping_the_wave(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def launch(_s: Any, *, item: dict[str, Any], **_k: Any) -> dict[str, Any]:
        if item["sprint_item_id"] == "one":
            raise sprint_dispatcher.TicketSourceUnavailableError("no code")
        return item

    moved: list[dict[str, Any]] = []
    monkeypatch.setattr(sprint_dispatcher, "_launch_single_sprint_item", launch)
    monkeypatch.setattr(
        storage_sprints, "transition_sprint_item_column", lambda *_a, **kw: moved.append(kw)
    )
    launched, held = sprint_dispatcher._launch_ready_items(
        load_settings(), pid="proj", sprint={"sprint_id": "s"},
        candidates=[_ticket("one", 1, ["a"]), _ticket("two", 1, ["b"]), _ticket("three", 1, ["b"])],
    )
    assert [i["sprint_item_id"] for i in launched] == ["two"]
    assert held == [{"sprint_item_id": "one", "reason": "no code"}]
    assert moved[0]["blocker_reason"] == "no code"
