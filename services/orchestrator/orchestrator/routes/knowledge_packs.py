"""Internal authenticated API routes for governed Knowledge Lake packs (Step 2)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..auth import AuthContext
from ..knowledge_pack_service import (
    DigestMismatchError,
    GenerationConflictError,
    IdempotencyConflictError,
    InvalidStateError,
    KnowledgePackService,
    LabelConflictError,
    NotFoundError,
    PackValidationError,
    PostgresKnowledgePackStore,
)
from ._deps import INTERNAL_AUTH_DEP, MUTATION_AUTH_DEP

router = APIRouter(prefix="/internal/knowledge-packs", tags=["knowledge-packs"])


def _build_service(request: Request) -> KnowledgePackService:
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        from ..settings import load_settings

        settings = load_settings()
    if not getattr(settings, "knowledge_packs_enabled", True):
        raise HTTPException(
            status_code=503,
            detail="Knowledge Lake packs are disabled (KNOWLEDGE_PACKS_ENABLED=false)",
        )
    catalog_dir = getattr(settings, "knowledge_packs_dir", "knowledge/packs")
    vector_flags = {
        "qdrant": bool(getattr(settings, "qdrant_enabled", True)),
        "milvus": bool(getattr(settings, "milvus_enabled", True)),
        "neo4j": bool(getattr(settings, "neo4j_enabled", True)),
    }
    return KnowledgePackService(
        PostgresKnowledgePackStore(),
        catalog_dir=catalog_dir,
        vector_stores_enabled=vector_flags,
    )


def _handle_domain_error(exc: Exception) -> HTTPException:
    if isinstance(exc, NotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, PackValidationError):
        return HTTPException(
            status_code=400,
            detail={"message": str(exc), "errors": exc.errors},
        )
    if isinstance(
        exc,
        (
            IdempotencyConflictError,
            LabelConflictError,
            GenerationConflictError,
            DigestMismatchError,
            InvalidStateError,
        ),
    ):
        return HTTPException(status_code=409, detail=str(exc))
    return HTTPException(status_code=500, detail=f"Knowledge pack error: {type(exc).__name__}")


def _actor_id(auth: AuthContext | Any) -> str:
    subject = getattr(auth, "subject", None) or getattr(auth, "actor", None)
    return str(subject or "operator").strip() or "operator"


class PreviewRequest(BaseModel):
    pack_name: str = Field(..., min_length=1, max_length=128)
    scope: str = Field(default="organization")
    owner: str = Field(default="default", max_length=128)


class StageRequest(BaseModel):
    pack_name: str = Field(..., min_length=1, max_length=128)
    scope: str = Field(default="organization")
    owner: str = Field(default="default", max_length=128)
    idempotency_key: str = Field(..., min_length=1, max_length=256)
    expected_digest: str | None = None
    expected_generation: int = Field(default=0, ge=0)


class ApproveRequest(BaseModel):
    import_id: str = Field(..., min_length=1, max_length=128)
    expected_digest: str = Field(..., min_length=64, max_length=64)


class PublishRequest(BaseModel):
    import_id: str = Field(..., min_length=1, max_length=128)
    expected_generation: int = Field(..., ge=0)
    expected_digest: str = Field(..., min_length=64, max_length=64)
    policy: str = Field(default="local_first", max_length=64)


class QueryRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000)
    scope: str = Field(default="organization")
    owner: str = Field(default="default", max_length=128)
    language: str = Field(default="general", max_length=32)
    agent_id: str | None = Field(default=None, max_length=64)
    top_k: int = Field(default=5, ge=1, le=25)
    snapshot_id: str | None = Field(default=None, max_length=128)
    review_import_id: str | None = Field(default=None, max_length=128)


class RollbackRequest(BaseModel):
    pack_key: str = Field(..., min_length=1, max_length=256)
    target_revision_id: str = Field(..., min_length=1, max_length=128)
    expected_generation: int = Field(..., ge=0)
    reason: str = Field(default="operator rollback", max_length=500)


class RevokeRequest(BaseModel):
    pack_key: str = Field(..., min_length=1, max_length=256)
    doc_version_id: str | None = Field(default=None, max_length=128)
    revision_id: str | None = Field(default=None, max_length=128)
    reason: str = Field(..., min_length=1, max_length=500)


@router.get("")
def list_knowledge_packs(
    request: Request,
    _auth: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    service = _build_service(request)
    packs = service.list_packs()
    return {
        "catalog_dir": str(service.catalog_dir),
        "count": len(packs),
        "packs": packs,
    }


@router.post("/preview")
def preview_knowledge_pack(
    body: PreviewRequest,
    request: Request,
    _auth: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    service = _build_service(request)
    try:
        return service.preview(body.pack_name, scope=body.scope, owner=body.owner)
    except Exception as exc:  # noqa: BLE001
        raise _handle_domain_error(exc) from exc


@router.post("/stage")
def stage_knowledge_pack(
    body: StageRequest,
    request: Request,
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    service = _build_service(request)
    try:
        return service.stage(
            body.pack_name,
            scope=body.scope,
            owner=body.owner,
            operator_id=_actor_id(auth),
            idempotency_key=body.idempotency_key,
            expected_digest=body.expected_digest,
            expected_generation=body.expected_generation,
        )
    except Exception as exc:  # noqa: BLE001
        raise _handle_domain_error(exc) from exc


@router.post("/approve")
def approve_knowledge_pack(
    body: ApproveRequest,
    request: Request,
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    service = _build_service(request)
    try:
        return service.approve(
            import_id=body.import_id,
            approver_id=_actor_id(auth),
            expected_digest=body.expected_digest,
        )
    except Exception as exc:  # noqa: BLE001
        raise _handle_domain_error(exc) from exc


@router.post("/publish")
def publish_knowledge_pack(
    body: PublishRequest,
    request: Request,
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    service = _build_service(request)
    try:
        return service.publish(
            import_id=body.import_id,
            publisher_id=_actor_id(auth),
            expected_generation=body.expected_generation,
            expected_digest=body.expected_digest,
            policy=body.policy,
        )
    except Exception as exc:  # noqa: BLE001
        raise _handle_domain_error(exc) from exc


@router.post("/query")
def query_knowledge_packs(
    body: QueryRequest,
    request: Request,
    _auth: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    service = _build_service(request)
    try:
        return service.query(
            body.query,
            scope=body.scope,
            owner=body.owner,
            language=body.language,
            agent_id=body.agent_id,
            top_k=body.top_k,
            snapshot_id=body.snapshot_id,
            review_import_id=body.review_import_id,
        )
    except Exception as exc:  # noqa: BLE001
        raise _handle_domain_error(exc) from exc


@router.post("/rollback")
def rollback_knowledge_pack(
    body: RollbackRequest,
    request: Request,
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    service = _build_service(request)
    try:
        return service.rollback(
            pack_key=body.pack_key,
            target_revision_id=body.target_revision_id,
            expected_generation=body.expected_generation,
            operator_id=_actor_id(auth),
            reason=body.reason,
        )
    except Exception as exc:  # noqa: BLE001
        raise _handle_domain_error(exc) from exc


@router.post("/revoke")
def revoke_knowledge_pack(
    body: RevokeRequest,
    request: Request,
    auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    service = _build_service(request)
    try:
        return service.revoke(
            pack_key=body.pack_key,
            doc_version_id=body.doc_version_id,
            revision_id=body.revision_id,
            operator_id=_actor_id(auth),
            reason=body.reason,
        )
    except Exception as exc:  # noqa: BLE001
        raise _handle_domain_error(exc) from exc
