"""Prepare the project code an approved Night Shift proposal will change."""

from __future__ import annotations

import subprocess
from typing import Any

from . import storage_projects
from .nightshift_jobs import _collect_workspace_generated_output
from .workspace import MissionWorkspace, WorkspaceError
from .workspace_git import _rmtree_force
from .workspace_git_worktree import fork_workspace_with_history


class ProposalCodeUnavailableError(RuntimeError):
    """The code a proposal was based on can no longer be read."""


def _find_source_workspace(settings: Any, proposal: dict[str, Any]) -> MissionWorkspace:
    versions = storage_projects.list_accepted_versions(
        settings, str(proposal["project_id"]), limit=200
    )
    version_id = str(proposal.get("base_version_id") or "")
    commit = str(proposal.get("base_git_commit") or "")
    matches = [v for v in versions if version_id and str(v.get("version_id")) == version_id]
    matches += [v for v in versions if commit and str(v.get("git_commit") or "") == commit]
    for version in matches:
        workspace_id = str(version.get("workspace_id") or "").strip()
        if not workspace_id:
            continue
        try:
            return MissionWorkspace.open(workspace_id, settings=settings)
        except (WorkspaceError, OSError):
            continue
    raise ProposalCodeUnavailableError(
        "The code this proposal was based on is no longer available. Run Night Shift again."
    )


def prepare_proposal_workspace(
    settings: Any, proposal: dict[str, Any], *, mission_id: str
) -> tuple[MissionWorkspace, str]:
    """Copy the proposal's exact commit into the fix mission's workspace.

    Returns the workspace and the project's main language.
    """
    source_ws = _find_source_workspace(settings, proposal)
    commit = str(proposal.get("base_git_commit") or "").strip() or source_ws.current_head()
    try:
        ws = fork_workspace_with_history(
            MissionWorkspace,
            source_ws,
            overlay_files={},
            workspace_id=f"ws-{mission_id}",
            root=source_ws.root,
            display_name=str(proposal["project_id"]),
            at_commit=commit,
        )
    except (WorkspaceError, subprocess.CalledProcessError, OSError) as exc:
        raise ProposalCodeUnavailableError(
            f"Commit {commit[:12]} could not be checked out for this proposal."
        ) from exc
    _output, language = _collect_workspace_generated_output(ws)
    return ws, language


def discard_proposal_workspace(ws: MissionWorkspace | None) -> None:
    """Remove a workspace whose mission was never created."""
    if ws is not None and ws.workspace_dir.exists():
        _rmtree_force(ws.workspace_dir)


__all__ = [
    "ProposalCodeUnavailableError",
    "discard_proposal_workspace",
    "prepare_proposal_workspace",
]
