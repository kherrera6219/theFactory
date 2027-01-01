"""FastAPI routes for CTO Inline PR Diff Review & Surgical Revision Batches (Pillar 4A)."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from .. import storage_epics
from ..auth import AuthContext, enforce_mission_tenant_access
from ..cto_review_repair import RevisionConflictError, apply_cto_review_batch
from ._deps import MUTATION_AUTH_DEP, READ_AUTH_DEP

router = APIRouter()


class HunkRevertSpec(BaseModel):
    """Identifies one diff hunk to deterministically revert to baseline."""

    file_path: str = Field(min_length=1, max_length=400)
    hunk_id: str = Field(min_length=1, max_length=64)


class ElementPickerDomContext(BaseModel):
    """Optional DOM context attached from Live Preview 'Point & Direct' element picker."""

    selector: str = Field(min_length=1, max_length=256)
    tag_name: str = Field(default="div", max_length=32)
    role: str | None = Field(default=None, max_length=64)
    accessible_label: str | None = Field(default=None, max_length=160)
    contrast_ratio: float | None = None
    computed_styles: dict[str, str] = Field(default_factory=dict)


class InlineReviewCommentPayload(BaseModel):
    """Line-range anchored CTO review comment directed at a specialist."""

    comment_id: str | None = Field(default=None, max_length=80)
    file_path: str = Field(min_length=1, max_length=400)
    start_line: int = Field(default=1, ge=1, le=200_000)
    end_line: int = Field(default=1, ge=1, le=200_000)
    side: str = Field(default="new", pattern="^(old|new)$")
    mention_agent_id: str | None = Field(default=None, max_length=64)
    severity: str = Field(default="must_fix", pattern="^(must_fix|nit|question)$")
    instruction: str = Field(min_length=2, max_length=2000)
    dom_context: ElementPickerDomContext | None = None


class ApplyReviewCommentsRequest(BaseModel):
    """Batched inline diff review submission with optimistic revision locking."""

    base_revision_fingerprint: str = Field(min_length=4, max_length=240)
    hunk_reverts: list[HunkRevertSpec] = Field(default_factory=list, max_length=50)
    comments: list[InlineReviewCommentPayload] = Field(default_factory=list, max_length=30)
    # Accepted for existing clients. A review always makes one attempt.
    max_repair_attempts: int = Field(default=2, ge=1, le=3)
    # Operator provider keys, used in memory for this request only. Never persisted.
    vault: dict[str, Any] | None = Field(default=None, repr=False)


@router.post("/missions/{mission_id}/apply-review-comments")
async def apply_mission_review_comments(
    request: Request,
    mission_id: str,
    payload: ApplyReviewCommentsRequest,
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    """Execute hunk reverts and surgical ``@specialist`` revisions on a mission workspace."""
    import orchestrator.main as _main  # noqa: PLC0415

    app = request.app
    settings = app.state.settings
    if not bool(getattr(settings, "mission_inline_diff_review_enabled", True)):
        raise HTTPException(
            status_code=409,
            detail="Inline diff review mode is disabled by MISSION_INLINE_DIFF_REVIEW_ENABLED.",
        )
    if not payload.hunk_reverts and not payload.comments:
        raise HTTPException(
            status_code=400,
            detail="At least one hunk_revert or inline comment is required.",
        )

    await _main._ensure_db_ready(app)
    existing = await _main._fetch_existing_mission(app, mission_id)
    enforce_mission_tenant_access(settings, auth, existing.metadata)

    try:
        outcome = await apply_cto_review_batch(
            app=app,
            settings=settings,
            mission_id=mission_id,
            base_revision_fingerprint=payload.base_revision_fingerprint,
            hunk_reverts=[h.model_dump() for h in payload.hunk_reverts],
            comments=[c.model_dump() for c in payload.comments],
            max_repair_attempts=payload.max_repair_attempts,
            operator_id=str(auth.operator_id or "operator"),
            vault=payload.vault,
        )
    except RevisionConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Mission not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    mission_obj = outcome["mission"]
    serialized_mission = (
        mission_obj.model_dump(mode="json")
        if hasattr(mission_obj, "model_dump")
        else mission_obj
    )
    return {
        "mission": serialized_mission,
        "report": outcome["report"],
    }


@router.get("/missions/{mission_id}/review-batches")
async def get_mission_review_batches(
    request: Request,
    mission_id: str,
    limit: int = Query(default=30, ge=1, le=100),
    auth: AuthContext = READ_AUTH_DEP,
) -> list[dict[str, Any]]:
    """Return persisted CTO inline diff-review revision batches for *mission_id*."""
    import orchestrator.main as _main  # noqa: PLC0415

    app = request.app
    await _main._ensure_db_ready(app)
    existing = await _main._fetch_existing_mission(app, mission_id)
    enforce_mission_tenant_access(app.state.settings, auth, existing.metadata)
    return await asyncio.to_thread(
        storage_epics.list_mission_review_batches,
        app.state.settings,
        mission_id,
        limit=limit,
    )
