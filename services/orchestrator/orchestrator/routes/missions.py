from __future__ import annotations

from fastapi import APIRouter

from .. import storage
from ..audit_events import record_audit_event
from ..workspace import bind_mission_workspace, workspace_from_mission_metadata
from ._deps import INTERNAL_AUTH_DEP, MUTATION_AUTH_DEP, READ_AUTH_DEP
from .missions_actions import (
    _LANGUAGE_EXTENSION_MAP,
    clarify_mission,
    continue_mission_spend,
    download_mission_artifact,
    export_mission_github_actions,
    export_mission_helm_chart,
    export_mission_patch,
    export_mission_sbom,
    get_mission_activations,
    get_mission_token_usage,
    get_mission_workspace_diff,
    get_mission_workspace_file,
    get_mission_workspace_tree,
    resolve_mission_qc_block,
)
from .missions_actions import router as _actions_router
from .missions_crud import (
    MissionMetadataPatchRequest,
    _extract_operator_metadata_updates,
    create_mission,
    get_mission,
    get_mission_events,
    get_public_runtime_qc,
    list_missions,
    patch_mission_metadata,
    update_mission_state,
)
from .missions_crud import router as _crud_router
from .missions_review import (
    ApplyReviewCommentsRequest,
    apply_mission_review_comments,
    get_mission_review_batches,
)
from .missions_review import router as _review_router

router = APIRouter()
router.include_router(_crud_router)
router.include_router(_actions_router)
router.include_router(_review_router)

__all__ = [
    "router",
    "storage",
    "record_audit_event",
    "bind_mission_workspace",
    "workspace_from_mission_metadata",
    "INTERNAL_AUTH_DEP",
    "MUTATION_AUTH_DEP",
    "READ_AUTH_DEP",
    "MissionMetadataPatchRequest",
    "_extract_operator_metadata_updates",
    "_LANGUAGE_EXTENSION_MAP",
    "create_mission",
    "get_mission",
    "patch_mission_metadata",
    "list_missions",
    "get_mission_events",
    "get_public_runtime_qc",
    "update_mission_state",
    "continue_mission_spend",
    "resolve_mission_qc_block",
    "clarify_mission",
    "get_mission_token_usage",
    "export_mission_helm_chart",
    "export_mission_github_actions",
    "download_mission_artifact",
    "export_mission_patch",
    "export_mission_sbom",
    "get_mission_workspace_tree",
    "get_mission_workspace_file",
    "get_mission_workspace_diff",
    "get_mission_activations",
    "ApplyReviewCommentsRequest",
    "apply_mission_review_comments",
    "get_mission_review_batches",
]
