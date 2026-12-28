"""Internal authenticated API routes for governed Knowledge Lake packs (Step 2)."""

from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from shared_runtime.errors import wrap_unexpected
from shared_runtime.pii_guard import redact_pii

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
from ..knowledge_pack_worker import ScopedResultCache
from ._deps import INTERNAL_AUTH_DEP, MUTATION_AUTH_DEP

router = APIRouter(prefix="/internal/knowledge-packs", tags=["knowledge-packs"])
_RESULT_CACHE = ScopedResultCache()
_SAFE_OPERATOR_RE = re.compile(r"[^A-Za-z0-9_.@:-]")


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
    extra_dir = str(getattr(settings, "knowledge_packs_extra_dir", "") or "").strip()
    extra_dirs = (extra_dir,) if extra_dir else ()
    vector_flags = {
        "qdrant": bool(getattr(settings, "qdrant_enabled", True)),
        "milvus": bool(getattr(settings, "milvus_enabled", True)),
        "neo4j": bool(getattr(settings, "neo4j_enabled", True)),
    }
    return KnowledgePackService(
        PostgresKnowledgePackStore(),
        catalog_dir=catalog_dir,
        extra_catalog_dirs=extra_dirs,
        vector_stores_enabled=vector_flags,
    )


def _handle_domain_error(exc: Exception) -> Exception:
    if isinstance(exc, NotFoundError):
        msg, _ = redact_pii(str(exc))
        return HTTPException(status_code=404, detail=msg)
    if isinstance(exc, PackValidationError):
        msg, _ = redact_pii(str(exc))
        safe_errors = [redact_pii(str(item))[0] for item in exc.errors]
        return HTTPException(
            status_code=400,
            detail={"message": msg, "errors": safe_errors},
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
        msg, _ = redact_pii(str(exc))
        return HTTPException(status_code=409, detail=msg)
    return wrap_unexpected(
        exc,
        component="knowledge-packs",
        operation="knowledge_pack_route",
    )


def _actor_id(auth: AuthContext | Any, request: Request | None = None) -> str:
    """Derive actor identity from verified auth claims (never spoofable header override)."""
    for attr in ("subject", "operator_id", "actor"):
        val = getattr(auth, attr, None)
        if isinstance(val, str) and val.strip():
            cleaned = _SAFE_OPERATOR_RE.sub("", val.strip())[:128].strip()
            if cleaned:
                return cleaned
    roles = getattr(auth, "roles", None) or set()
    if request is not None and ({"internal", "admin"} & set(roles)):
        raw = str(request.headers.get("x-operator-id") or "").strip()
        if raw:
            cleaned = _SAFE_OPERATOR_RE.sub("", raw)[:128].strip()
            if cleaned:
                return cleaned
    return "operator"


def _build_scope_authorizer(auth: AuthContext | Any, settings: Any) -> Any:
    """Build a scope/owner authorizer bound to ``auth.tenant_id``, ``roles``, and ``scopes``."""
    roles = set(getattr(auth, "roles", None) or ())
    tenant_id = str(getattr(auth, "tenant_id", "") or "").strip()
    scopes = {str(s).strip() for s in (getattr(auth, "scopes", None) or ()) if str(s).strip()}
    tenant_isolation = bool(getattr(settings, "tenant_isolation_enabled", False)) if settings else False

    def _authorize(scope: str, owner: str) -> bool:
        clean_scope = str(scope or "").strip()
        clean_owner = str(owner or "").strip()
        if "admin" in roles and not tenant_id:
            return True
        if scopes and (
            "knowledge:*" in scopes
            or f"knowledge:{clean_scope}:*" in scopes
            or f"knowledge:{clean_scope}:{clean_owner}" in scopes
        ):
            return True
        if tenant_id:
            if clean_scope == "organization" and clean_owner == "default":
                return True
            return clean_owner == tenant_id or clean_owner.startswith(f"{tenant_id}:")
        if tenant_isolation:
            return clean_scope == "organization" and clean_owner == "default"
        return True

    return _authorize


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
            operator_id=_actor_id(auth, request),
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
            approver_id=_actor_id(auth, request),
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
            publisher_id=_actor_id(auth, request),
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
    auth: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    from ..knowledge_pack_worker import (
        _build_default_milvus_search,
        _build_default_qdrant_search,
        hybrid_query_packs,
    )

    settings = getattr(request.app.state, "settings", None)
    service = _build_service(request)
    authorize_fn = _build_scope_authorizer(auth, settings)
    try:
        if body.review_import_id:
            if not authorize_fn(body.scope, body.owner):
                raise HTTPException(status_code=403, detail="cross-tenant knowledge pack access denied")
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
        return hybrid_query_packs(
            service,
            query=body.query,
            scope=body.scope,
            owner=body.owner,
            language=body.language,
            agent_id=body.agent_id,
            top_k=body.top_k,
            snapshot_id=body.snapshot_id,
            qdrant_search=_build_default_qdrant_search(settings),
            milvus_search=_build_default_milvus_search(settings),
            qdrant_available=bool(getattr(settings, "qdrant_enabled", False)) if settings else False,
            milvus_available=bool(getattr(settings, "milvus_enabled", False)) if settings else False,
            result_cache=_RESULT_CACHE,
            authorize_fn=authorize_fn,
        )
    except HTTPException:
        raise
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
            operator_id=_actor_id(auth, request),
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
            operator_id=_actor_id(auth, request),
            reason=body.reason,
        )
    except Exception as exc:  # noqa: BLE001
        raise _handle_domain_error(exc) from exc


class ProcessJobsRequest(BaseModel):
    revision_id: str | None = Field(default=None, max_length=128)
    limit: int = Field(default=50, ge=1, le=500)


@router.get("/{pack_name}/revisions")
def get_knowledge_pack_revisions(
    pack_name: str,
    request: Request,
    scope: str = "organization",
    owner: str = "default",
    _auth: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    from ..knowledge_pack_service import _store_status_summary, make_pack_key

    service = _build_service(request)
    try:
        pack_key = make_pack_key(scope, owner, pack_name)
        pack = service.store.get_pack(pack_key)
        revisions = service.store.list_revisions(pack_key) if pack else []
        active_rev_id = pack.get("active_revision_id") if pack else None
        jobs = service.store.list_jobs(revision_id=active_rev_id) if active_rev_id else []
        return {
            "pack_key": pack_key,
            "pack": pack,
            "revisions": revisions,
            "store_status": _store_status_summary(jobs),
            "jobs": jobs,
        }
    except Exception as exc:  # noqa: BLE001
        raise _handle_domain_error(exc) from exc


class UploadRequest(BaseModel):
    archive_b64: str = Field(..., min_length=1, max_length=15_000_000)
    pack_name: str | None = Field(default=None, max_length=128)


@router.post("/upload")
def upload_knowledge_pack(
    body: UploadRequest,
    request: Request,
    _auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    import base64
    import binascii

    service = _build_service(request)
    try:
        archive_bytes = base64.b64decode(body.archive_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(status_code=400, detail="archive_b64 must be valid base64") from exc
    try:
        return service.upload_archive(archive_bytes, pack_name=body.pack_name)
    except Exception as exc:  # noqa: BLE001
        raise _handle_domain_error(exc) from exc


@router.post("/jobs/process")
def process_knowledge_pack_jobs(
    body: ProcessJobsRequest,
    request: Request,
    _auth: AuthContext = MUTATION_AUTH_DEP,
) -> dict[str, Any]:
    from ..knowledge_pack_worker import process_pending_jobs

    settings = getattr(request.app.state, "settings", None)
    service = _build_service(request)
    try:
        stats = process_pending_jobs(
            service.store,
            settings=settings,
            revision_id=body.revision_id,
            limit=body.limit,
        )
        return {"revision_id": body.revision_id, **stats}
    except Exception as exc:  # noqa: BLE001
        raise _handle_domain_error(exc) from exc
