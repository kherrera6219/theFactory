"""Regression tests for automatic partial-workspace recovery on mission continuation."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from orchestrator.workspace import (
    MissionWorkspace,
    WorkspaceError,
    bind_mission_workspace,
    resolve_prior_mission_workspace_id,
)
from orchestrator.workspace_api import review_workspace_from_payload


def _settings(tmp_path: Path) -> SimpleNamespace:
    return SimpleNamespace(workspace_root=str(tmp_path))


def _build_partial_prior_workspace(
    tmp_path: Path,
    prior_mission_id: str = "mission-af899c31",
) -> MissionWorkspace:
    """Create a greenfield-style workspace whose baseline is empty and HEAD has slices."""
    settings = _settings(tmp_path)
    ws = MissionWorkspace.create_from_files(
        {},
        workspace_id=f"ws-{prior_mission_id}",
        display_name="Sovereigns of the Arcane",
        settings=settings,
    )
    ws.branch(prior_mission_id)
    ws.write_files(
        {
            "index.html": "<html><body>Sovereigns</body></html>\n",
            "src/engine/gameState.ts": "export interface GameState { turn: number; }\n",
        },
        message=f"mission {prior_mission_id}: slice slice-01",
    )
    return ws


def test_fork_from_head_preserves_head_files_without_touching_source(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    prior = _build_partial_prior_workspace(tmp_path, "mission-prior-1")
    prior_head = prior.current_head()
    assert prior_head != prior.base_commit

    forked = MissionWorkspace.fork_from_head(
        prior.workspace_id,
        workspace_id="ws-forked-1",
        display_name="Resumed Sovereigns",
        settings=settings,
    )
    assert forked.workspace_id == "ws-forked-1"
    assert forked.metadata["forked_from_workspace_id"] == prior.workspace_id
    assert forked.metadata["forked_from_commit"] == prior_head
    forked_paths = {item["path"] for item in forked.list_files()}
    assert forked_paths == {"index.html", "src/engine/gameState.ts"}

    # Branching a new mission from the forked workspace keeps all recovered files.
    forked.branch("mission-new-1")
    assert (forked.workspace_dir / "src" / "engine" / "gameState.ts").exists()
    assert (forked.workspace_dir / "index.html").exists()

    # Original workspace stays completely untouched.
    assert prior.current_head() == prior_head


def test_fork_from_head_raises_on_empty_workspace(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    empty_ws = MissionWorkspace.create_from_files(
        {},
        workspace_id="ws-empty-1",
        display_name="Empty",
        settings=settings,
    )
    with pytest.raises(WorkspaceError, match="no files to resume"):
        MissionWorkspace.fork_from_head(empty_ws.workspace_id, settings=settings)


def test_resolve_prior_mission_workspace_id_ignores_empty_or_missing(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    MissionWorkspace.create_from_files({}, workspace_id="ws-mission-empty", settings=settings)
    assert resolve_prior_mission_workspace_id("mission-missing", settings=settings) is None
    assert resolve_prior_mission_workspace_id("mission-empty", settings=settings) is None

    prior = _build_partial_prior_workspace(tmp_path, "mission-with-files")
    assert (
        resolve_prior_mission_workspace_id("mission-with-files", settings=settings)
        == prior.workspace_id
    )


def test_bind_mission_workspace_auto_recovers_from_continued_from_mission_id(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    prior = _build_partial_prior_workspace(tmp_path, "mission-af899c31")

    meta: dict[str, object] = {
        "continued_from_mission_id": "mission-af899c31",
        "project_name": "Sovereigns of the Arcane",
    }
    ws = bind_mission_workspace("mission-resumed-1", meta, settings=settings)
    assert ws is not None
    assert ws.workspace_id == "ws-mission-resumed-1"
    assert ws.workspace_id != prior.workspace_id
    assert meta["recovered_prior_workspace"] == {
        "source_workspace_id": prior.workspace_id,
        "workspace_id": "ws-mission-resumed-1",
        "file_count": 2,
    }
    paths = {item["path"] for item in ws.list_files()}
    assert paths == {"index.html", "src/engine/gameState.ts"}


def test_bind_mission_workspace_forks_prior_workspace_passed_directly(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    prior = _build_partial_prior_workspace(tmp_path, "mission-old-direct")

    meta: dict[str, object] = {
        "continued_from_mission_id": "mission-old-direct",
        "workspace": {"workspace_id": prior.workspace_id},
        "project_name": "Sovereigns Resumed",
    }
    ws = bind_mission_workspace("mission-new-direct", meta, settings=settings)
    assert ws is not None
    assert ws.workspace_id == "ws-mission-new-direct"
    assert {item["path"] for item in ws.list_files()} == {
        "index.html",
        "src/engine/gameState.ts",
    }
    assert meta["recovered_prior_workspace"]["source_workspace_id"] == prior.workspace_id  # type: ignore[index]


def test_review_workspace_from_payload_forks_from_head(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    prior = _build_partial_prior_workspace(tmp_path, "mission-review-src")

    review = review_workspace_from_payload(
        prior.workspace_id,
        {
            "fork_from_head": True,
            "mission_type": "update",
            "description": "Resume and complete prior mission",
            "display_name": "Sovereigns Resumed",
        },
        settings=settings,
    )
    forked_id = review["repository"]["workspace_id"]
    assert forked_id != prior.workspace_id
    paths = {f["path"] for f in review["files"]}
    assert paths == {"index.html", "src/engine/gameState.ts"}
    assert "export interface GameState" in review["source_code"]

    # Empty workspace fails cleanly with HTTP 400.
    MissionWorkspace.create_from_files({}, workspace_id="ws-review-empty", settings=settings)
    with pytest.raises(HTTPException) as exc_info:
        review_workspace_from_payload(
            "ws-review-empty",
            {"fork_from_head": True, "mission_type": "update", "description": "Resume empty"},
            settings=settings,
        )
    assert exc_info.value.status_code == 400
