"""Re-export shared project identity helpers for the orchestrator."""

from __future__ import annotations

from shared_runtime.project_identity import (
    normalize_project_id,
    resolve_project_id,
    with_project_identity,
)

__all__ = [
    "normalize_project_id",
    "resolve_project_id",
    "with_project_identity",
]
