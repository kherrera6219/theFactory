"""Internal audit events, audit reports, review approvals, and build-artifact routes."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import inspect
import logging
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from ..audit_events import summarize_mapping
from ..auth import AuthContext, enforce_mission_tenant_access
from ..models import (
    AgentActionEventUpsert,
    AuditReportUpsert,
    MissionBuildArtifactRecord,
    ReviewApprovalRecord,
    ReviewApprovalUpsert,
)
from ..review_policy import (
    REVIEW_APPROVAL_STORAGE_BACKEND,
    _review_approval_digest,
    _review_approval_id,
    _review_approval_record_path,
    _sanitize_review_text,
)
from ._deps import INTERNAL_AUTH_DEP
from .internal_helpers import _agent_id_from_metadata

LOGGER = logging.getLogger(__name__)

router = APIRouter()


def _internal() -> Any:
    """Resolve the public ``routes.internal`` façade so test monkeypatches apply."""
    from . import internal as mod

    return mod


def _trusted_public_keys_pem() -> tuple[str, ...]:
    """Load pinned trusted public keys from env/files when configured."""
    keys: list[str] = []
    inline = os.getenv("ARTIFACT_SIGNING_TRUSTED_PUBLIC_KEYS_PEM", "").strip()
    if inline:
        for block in inline.split("-----END PUBLIC KEY-----"):
            cleaned = block.strip()
            if "-----BEGIN PUBLIC KEY-----" in cleaned:
                keys.append(cleaned + "\n-----END PUBLIC KEY-----\n")
    key_path = os.getenv("ARTIFACT_SIGNING_PUBLIC_KEY_PATH", "").strip()
    if key_path:
        try:
            content = Path(key_path).read_text(encoding="utf-8").strip()
            if content:
                keys.append(content)
        except OSError as exc:
            LOGGER.warning("failed reading trusted public key path %s: %s", key_path, exc)
    return tuple(dict.fromkeys(k.strip() for k in keys if k.strip()))


def _verify_signed_payload(
    payload_data: Any,
    signature_record: Any,
    *,
    settings: Any,
) -> bool:
    from shared_runtime.crypto_signing import verify_payload

    trusted_keys = _trusted_public_keys_pem()
    is_strict = str(getattr(settings, "environment", "")).strip().lower() in {
        "production",
        "prod",
        "staging",
    }
    if trusted_keys:
        params = inspect.signature(verify_payload).parameters
        if "trusted_public_keys_pem" in params:
            return bool(
                verify_payload(
                    payload_data,
                    signature_record,
                    trusted_public_keys_pem=trusted_keys,
                )
            )
        record_pub = (
            str(signature_record.get("public_key_pem") or "").strip()
            if isinstance(signature_record, dict)
            else ""
        )
        if not record_pub or not any(
            hmac.compare_digest(record_pub, key) for key in trusted_keys
        ):
            return False
    elif is_strict:
        LOGGER.warning("no trusted public key configured in strict environment; rejecting self-signed payload")
        return False
    return bool(verify_payload(payload_data, signature_record))


@router.post("/internal/audit-events")
async def create_audit_event(
    request: Request,
    payload: AgentActionEventUpsert,
    _auth: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main

    internal = _internal()
    app = request.app
    await _main._ensure_db_ready(app)
    mission = await _main._fetch_existing_mission(app, payload.mission_id)
    enforce_mission_tenant_access(app.state.settings, _auth, mission.metadata)
    return (
        await internal.record_audit_event(
            app,
            mission_id=payload.mission_id,
            mission=mission,
            agent_id=payload.agent_id,
            service_name=payload.service_name,
            event_type=payload.event_type,
            status=payload.status,
            object_type=payload.object_type,
            object_id=payload.object_id,
            tool_name=payload.tool_name,
            correlation_id=payload.correlation_id,
            parent_event_id=payload.parent_event_id,
            started_at=payload.started_at.isoformat() if payload.started_at else None,
            ended_at=payload.ended_at.isoformat() if payload.ended_at else None,
            payload_summary=payload.payload_summary,
            content_hash_source=payload.payload_summary,
            content_sha256_value=payload.content_sha256,
            blob_ref=payload.blob_ref,
        )
        or {}
    )


@router.get("/internal/missions/{mission_id}/audit-events")
@router.get("/missions/{mission_id}/audit-events", include_in_schema=False)
async def get_mission_audit_events(
    request: Request,
    mission_id: str,
    limit: int = Query(default=100, ge=1, le=1000),
    _auth: AuthContext = INTERNAL_AUTH_DEP,
) -> list[dict[str, Any]]:
    import orchestrator.main as _main

    internal = _internal()
    app = request.app
    await _main._ensure_db_ready(app)
    mission = await _main._fetch_existing_mission(app, mission_id)
    enforce_mission_tenant_access(app.state.settings, _auth, mission.metadata)
    return await asyncio.to_thread(
        internal.storage.list_mission_agent_action_events,
        app.state.settings,
        mission_id,
        limit,
    )


async def _mirror_audit_report_object_or_local(
    app: Any,
    internal: Any,
    _main: Any,
    payload: AuditReportUpsert,
    created_at: str,
) -> dict[str, Any] | None:
    if app.state.settings.object_storage_enabled:
        try:
            await _main._run_optional_mirror_write(
                adapter="object_storage",
                artifact="audit_report",
                fn=internal.object_store.put_audit_report,
                args=(
                    app.state.settings,
                    payload.mission_id,
                    payload.audit_id,
                    payload.status,
                    payload.report,
                    created_at,
                ),
            )
            return {"stored": True, "legal_hold_refused": False, "detail": None}
        except internal.object_store.LegalHoldUnavailableError as exc:
            LOGGER.exception(
                "legal-hold audit artifact for mission %s/%s was NOT stored: %s",
                payload.mission_id,
                payload.audit_id,
                exc,
            )
            return {
                "stored": False,
                "legal_hold_refused": True,
                "detail": "object store refused the legal-hold write",
            }
        except Exception as exc:
            LOGGER.warning(
                "failed to store audit artifact in object storage for mission %s/%s: %s",
                payload.mission_id,
                payload.audit_id,
                exc,
            )
            return {
                "stored": False,
                "legal_hold_refused": False,
                "detail": "audit artifact could not be mirrored to object storage",
            }

    from ..local_artifact_store import local_fallback_active, put_local_audit_report

    if not local_fallback_active(app.state.settings):
        return None
    try:
        await asyncio.to_thread(
            put_local_audit_report,
            app.state.settings,
            payload.mission_id,
            payload.audit_id,
            payload.status,
            payload.report,
            created_at,
        )
        return {"stored": True, "backend": "local_fs", "legal_hold_refused": False, "detail": None}
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning(
            "failed to mirror audit artifact to local fallback store for %s/%s: %s",
            payload.mission_id,
            payload.audit_id,
            exc,
        )
        return {
            "stored": False,
            "backend": "local_fs",
            "legal_hold_refused": False,
            "detail": "audit artifact could not be mirrored to local fallback store",
        }


@router.post("/internal/audit-reports")
async def upsert_audit_report(
    request: Request,
    payload: AuditReportUpsert,
    _auth: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main

    internal = _internal()
    app = request.app
    await _main._ensure_db_ready(app)
    mission = await _main._fetch_existing_mission(app, payload.mission_id)
    enforce_mission_tenant_access(app.state.settings, _auth, mission.metadata)

    created_at = (
        payload.created_at.isoformat()
        if isinstance(payload.created_at, datetime)
        else (payload.created_at or datetime.now(UTC).isoformat())
    )

    report_dict = payload.report
    if isinstance(report_dict, dict) and "signature_record" in report_dict:
        signature_record = report_dict["signature_record"]
        payload_to_verify = {
            k: v for k, v in report_dict.items() if k != "signature_record"
        }
        if not _verify_signed_payload(
            payload_to_verify, signature_record, settings=app.state.settings
        ):
            raise HTTPException(
                status_code=422, detail="invalid digital signature on audit report"
            )
    elif app.state.settings.environment in {"production", "prod", "staging"}:
        raise HTTPException(
            status_code=422,
            detail="digital signature is required in production environment",
        )
    record = await asyncio.to_thread(
        internal.storage.upsert_audit_report,
        app.state.settings,
        payload.mission_id,
        payload.audit_id,
        payload.status,
        payload.report,
        created_at,
    )
    # A repeated audit_id with a new result is stored under its own revision ID. Every copy
    # must use that ID, or the mirrors would overwrite the earlier report.
    stored_audit_id = str((record or {}).get("audit_id") or payload.audit_id)
    if stored_audit_id != payload.audit_id:
        payload = payload.model_copy(update={"audit_id": stored_audit_id})
    if app.state.settings.neo4j_enabled:
        try:
            await _main._run_optional_mirror_write(
                adapter="neo4j",
                artifact="audit_report",
                fn=internal.neo4j_store.upsert_audit_report,
                args=(
                    app.state.settings,
                    payload.mission_id,
                    payload.audit_id,
                    payload.status,
                    payload.report,
                    created_at,
                ),
            )
        except Exception as exc:
            LOGGER.warning(
                "failed to upsert neo4j audit report for mission %s/%s: %s",
                payload.mission_id,
                payload.audit_id,
                exc,
            )
    # Mirror writes stay fail-open (the Postgres record above is authoritative),
    # but the caller is told what happened. A legal-hold refusal is reported
    # separately from a transient outage: the first means a compliance artifact
    # is being dropped on every write until the bucket is recreated, the second
    # clears on its own once the adapter comes back.
    object_storage_mirror = await _mirror_audit_report_object_or_local(
        app, internal, _main, payload, created_at
    )
    await internal.record_audit_event(
        app,
        mission_id=payload.mission_id,
        mission=mission,
        agent_id=(
            _agent_id_from_metadata(payload.report)
            or _agent_id_from_metadata(
                payload.report.get("result")
                if isinstance(payload.report, dict)
                else None
            )
            or _agent_id_from_metadata(mission.metadata)
            or "SYSTEM"
        ),
        service_name="orchestrator",
        event_type="MISSION_AUDIT_REPORT_WRITTEN",
        object_type="audit_report",
        object_id=payload.audit_id,
        payload_summary={
            "audit_id": payload.audit_id,
            "status": payload.status,
            "report": summarize_mapping(payload.report),
        },
        content_hash_source=payload.report,
    )
    # Copied so the annotation never leaks back into the persisted storage record.
    response = dict(record)
    response["object_storage_mirror"] = object_storage_mirror
    return response


@router.post("/internal/review-approvals")
async def create_review_approval(
    request: Request,
    payload: ReviewApprovalUpsert,
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main

    internal = _internal()
    app = request.app
    await _main._ensure_db_ready(app)
    scope = payload.scope
    fingerprint = _sanitize_review_text(payload.fingerprint, 200)
    summary = _sanitize_review_text(payload.summary, 400)
    if len(fingerprint) < 12:
        raise HTTPException(
            status_code=400, detail="fingerprint must be at least 12 characters"
        )
    if len(summary) < 3:
        raise HTTPException(
            status_code=400, detail="summary must be at least 3 characters"
        )

    approval_id = _review_approval_id(scope, fingerprint)
    approved_at = (payload.approved_at or datetime.now(UTC)).isoformat()
    record_without_digest = {
        "approval_id": approval_id,
        "scope": scope,
        "fingerprint": fingerprint,
        "summary": summary,
        "metadata": payload.metadata,
        "storage_backend": REVIEW_APPROVAL_STORAGE_BACKEND,
        "approved_at": approved_at,
        "expires_at": payload.expires_at.isoformat() if payload.expires_at else None,
        "hmac_digest": payload.hmac_digest,
    }
    receipt_digest = _review_approval_digest(record_without_digest)
    record = await asyncio.to_thread(
        internal.storage.upsert_review_approval,
        app.state.settings,
        approval_id,
        scope,
        fingerprint,
        summary,
        payload.metadata,
        receipt_digest,
        REVIEW_APPROVAL_STORAGE_BACKEND,
        approved_at,
        payload.expires_at.isoformat() if payload.expires_at else None,
        payload.hmac_digest,
    )
    validated = ReviewApprovalRecord(**record).model_dump(mode="json")
    validated["record_path"] = _review_approval_record_path(approval_id)
    return validated


@router.get("/internal/review-approvals/{approval_id}")
async def get_review_approval(
    request: Request,
    approval_id: str,
    _: AuthContext = INTERNAL_AUTH_DEP,
) -> dict[str, Any]:
    import orchestrator.main as _main

    internal = _internal()
    app = request.app
    await _main._ensure_db_ready(app)
    record = await asyncio.to_thread(
        internal.storage.get_review_approval, app.state.settings, approval_id
    )
    if record is None:
        raise HTTPException(status_code=404, detail="review approval not found")
    validated = ReviewApprovalRecord(**record).model_dump(mode="json")
    validated["record_path"] = _review_approval_record_path(approval_id)
    return validated


@router.get("/internal/missions/{mission_id}/audit-reports")
@router.get("/missions/{mission_id}/audit-reports", include_in_schema=False)
async def get_audit_reports(
    request: Request,
    mission_id: str,
    limit: int = Query(default=50, ge=1, le=500),
    _auth: AuthContext = INTERNAL_AUTH_DEP,
) -> list[dict[str, Any]]:
    import orchestrator.main as _main

    internal = _internal()
    app = request.app
    await _main._ensure_db_ready(app)
    mission = await _main._fetch_existing_mission(app, mission_id)
    enforce_mission_tenant_access(app.state.settings, _auth, mission.metadata)
    return await asyncio.to_thread(
        internal.storage.list_audit_reports, app.state.settings, mission_id, limit
    )


@router.get("/internal/missions/{mission_id}/audit-artifacts")
@router.get("/missions/{mission_id}/audit-artifacts", include_in_schema=False)
async def get_audit_artifacts(
    request: Request,
    mission_id: str,
    limit: int = Query(default=50, ge=1, le=500),
    _auth: AuthContext = INTERNAL_AUTH_DEP,
) -> list[dict[str, Any]]:
    import orchestrator.main as _main

    internal = _internal()
    app = request.app
    await _main._ensure_db_ready(app)
    mission = await _main._fetch_existing_mission(app, mission_id)
    enforce_mission_tenant_access(app.state.settings, _auth, mission.metadata)
    if not app.state.settings.object_storage_enabled:
        from ..local_artifact_store import list_local_audit_artifacts, local_fallback_active

        if local_fallback_active(app.state.settings):
            return await asyncio.to_thread(
                list_local_audit_artifacts, app.state.settings, mission_id, limit
            )
        return []
    try:
        return await asyncio.to_thread(
            internal.object_store.list_audit_artifacts,
            app.state.settings,
            mission_id,
            limit,
        )
    except Exception as exc:
        LOGGER.warning(
            "failed to list object-storage audit artifacts for mission %s: %s",
            mission_id,
            exc,
        )
        return []


@router.get("/internal/missions/{mission_id}/build-artifacts")
@router.get("/missions/{mission_id}/build-artifacts", include_in_schema=False)
async def get_build_artifacts(
    request: Request,
    mission_id: str,
    limit: int = Query(default=50, ge=1, le=500),
    _auth: AuthContext = INTERNAL_AUTH_DEP,
) -> list[MissionBuildArtifactRecord]:
    import orchestrator.main as _main

    internal = _internal()
    app = request.app
    await _main._ensure_db_ready(app)
    mission = await _main._fetch_existing_mission(app, mission_id)
    enforce_mission_tenant_access(app.state.settings, _auth, mission.metadata)
    records = await asyncio.to_thread(
        internal.storage.list_build_artifacts,
        app.state.settings,
        mission_id,
        limit,
    )
    return [MissionBuildArtifactRecord(**record) for record in records]


@router.get("/internal/missions/{mission_id}/build-artifacts/{artifact_id}")
@router.get("/missions/{mission_id}/build-artifacts/{artifact_id}", include_in_schema=False)
async def get_build_artifact(
    request: Request,
    mission_id: str,
    artifact_id: str,
    _auth: AuthContext = INTERNAL_AUTH_DEP,
) -> Any:
    """Return the build artifact record.

    When the artifact is stored in object storage (``storage_backend == "s3"``),
    a 302 redirect to a presigned download URL is returned instead of the full
    record.  This keeps large artifacts out of the API response body.
    """
    from fastapi.responses import RedirectResponse

    import orchestrator.main as _main

    internal = _internal()
    app = request.app
    await _main._ensure_db_ready(app)
    mission = await _main._fetch_existing_mission(app, mission_id)
    enforce_mission_tenant_access(app.state.settings, _auth, mission.metadata)
    record = await asyncio.to_thread(
        internal.storage.get_build_artifact,
        app.state.settings,
        mission_id,
        artifact_id,
    )
    if record is None:
        raise HTTPException(status_code=404, detail="build artifact not found")

    # S4-05: redirect to presigned URL when artifact lives in object storage
    if record.get("storage_backend") == "s3" and record.get("storage_ref"):
        settings = app.state.settings
        if settings.object_storage_enabled:
            try:
                from ..object_store import get_presigned_url

                presigned = await asyncio.to_thread(
                    get_presigned_url, settings, record["storage_ref"]
                )
                return RedirectResponse(url=presigned, status_code=302)
            except Exception as exc:
                # The botocore error names the endpoint, bucket and key, and
                # this route is reachable by any caller holding an internal
                # key. Log it; return a stable string the caller can act on.
                LOGGER.exception(
                    "could not generate presigned URL for storage_ref %s",
                    record.get("storage_ref"),
                )
                raise HTTPException(
                    status_code=502,
                    detail="Could not generate presigned URL",
                ) from exc
        raise HTTPException(
            status_code=503,
            detail="Object storage (SeaweedFS) is disabled in company-lite mode; switch to full stack to retrieve archived S3 object.",
        )

    if record.get("storage_backend") == "local_fs" and record.get("storage_ref"):
        record = await _hydrate_local_fs_build_artifact(app.state.settings, record)

    if (
        record
        and record.get("artifact_text") is not None
        and isinstance(record.get("verification"), dict)
    ):
        verification = record["verification"]
        if "signature_record" in verification:
            verification["verified"] = _verify_signed_payload(
                record["artifact_text"],
                verification["signature_record"],
                settings=app.state.settings,
            )
        elif verification.get("artifact_digest_sha256") or verification.get(
            "bundle_digest_sha256"
        ):
            # No signature was produced at build time (e.g. the signing key
            # was unavailable) -- without this fallback, "verified" was a
            # write-time-only assertion never re-checked against the
            # currently stored bytes, so a corrupted/tampered artifact_text
            # would still report verified=true forever. Independently
            # re-hash and compare against whichever digest field this
            # artifact type recorded.
            expected_digest = verification.get(
                "artifact_digest_sha256"
            ) or verification.get("bundle_digest_sha256")
            actual_digest = hashlib.sha256(
                record["artifact_text"].encode("utf-8")
            ).hexdigest()
            verification["verified"] = hmac.compare_digest(
                actual_digest, str(expected_digest)
            )

    return MissionBuildArtifactRecord(**record)


async def _hydrate_local_fs_build_artifact(
    settings: Any,
    record: dict[str, Any],
) -> dict[str, Any]:
    from ..local_artifact_store import get_local_object

    storage_ref = str(record.get("storage_ref") or "")
    expected_sha = str(record.get("digest_sha256") or "").strip() or None
    try:
        loaded = await asyncio.to_thread(
            get_local_object, settings, storage_ref, expected_sha256=expected_sha
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=500, detail="Local fallback artifact failed SHA-256 integrity check"
        ) from exc
    if loaded is None:
        raise HTTPException(status_code=404, detail="local fallback build artifact not found")
    data, _sidecar = loaded
    hydrated = dict(record)
    hydrated["artifact_text"] = data.decode("utf-8", errors="replace")
    return hydrated
