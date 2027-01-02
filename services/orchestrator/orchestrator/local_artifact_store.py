"""Local filesystem artifact fallback for opt-in ``company-lite`` workstation mode.

When ``OBJECT_STORAGE_ENABLED=false`` and ``OBJECT_STORAGE_LOCAL_FALLBACK_ENABLED=true``
(local ``development`` topology only), oversized build artifacts (> 512 KiB) and
mirrored audit reports are persisted atomically under
``<delivery_dir>/.artifact-store`` with strict path-containment checks, SHA-256
verification manifests, and read-only file permissions for legal-hold items.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from .settings import Settings

LOGGER = logging.getLogger(__name__)
LOCAL_STORE_DIRNAME = ".artifact-store"
WORM_COMPLIANCE_TIER = "best_effort_tamper_detection_only"
_STRICT_ENVIRONMENTS = frozenset({"production", "prod", "staging"})
_TRUTHY_VALUES = frozenset({"1", "true", "yes", "on"})
_STREAM_CHUNK_BYTES = 65_536


def _is_truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in _TRUTHY_VALUES


def _single_tenant_desktop_enabled(settings: Any) -> bool:
    if _is_truthy(getattr(settings, "local_single_tenant_desktop", False)):
        return True
    return _is_truthy(os.getenv("LOCAL_SINGLE_TENANT_DESKTOP", ""))


def _hmac_key(settings: Any) -> str:
    configured = str(getattr(settings, "local_artifact_hmac_key", "") or "").strip()
    if configured:
        return configured
    return (os.getenv("LOCAL_ARTIFACT_HMAC_KEY") or "").strip()


def _compute_meta_hmac(sidecar: dict[str, Any], key: str) -> str:
    unsigned = {k: v for k, v in sidecar.items() if k != "meta_hmac_sha256"}
    canonical = json.dumps(unsigned, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hmac.new(key.encode("utf-8"), canonical, hashlib.sha256).hexdigest()


def _strict_permissions_enabled(settings: Any = None, explicit: bool | None = None) -> bool:
    if explicit is not None:
        return explicit
    setting_val = getattr(settings, "local_artifact_strict_perms", None) if settings is not None else None
    if setting_val is not None:
        return _is_truthy(setting_val)
    return _is_truthy(os.getenv("LOCAL_ARTIFACT_STRICT_PERMS", ""))


def local_fallback_active(settings: Any) -> bool:
    """Return True when local filesystem artifact fallback is active and permitted."""
    if bool(getattr(settings, "object_storage_enabled", True)):
        return False
    if not bool(getattr(settings, "object_storage_local_fallback_enabled", False)):
        return False
    env = str(getattr(settings, "environment", "development") or "development").strip().lower()
    if env not in _STRICT_ENVIRONMENTS:
        return True
    topology = str(getattr(settings, "topology_mode", "") or "").strip().lower()
    return topology == "company-lite" and _single_tenant_desktop_enabled(settings)


def _store_root(settings: Settings) -> Path:
    base = Path(getattr(settings, "delivery_dir", Path("output")))
    root = (base / LOCAL_STORE_DIRNAME).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _resolve_safe_key_path(root: Path, key: str) -> Path:
    cleaned = str(key or "").strip().replace("\\", "/").lstrip("/")
    if not cleaned or "\0" in cleaned:
        raise ValueError("artifact key must be non-empty")
    parts = Path(cleaned).parts
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError(f"unsafe relative artifact key: {key!r}")
    candidate = (root / cleaned).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"artifact path escapes local store root: {key!r}") from exc
    return candidate


def _atomic_write_bytes(
    target: Path,
    payload: bytes,
    *,
    read_only: bool = False,
    strict_permissions: bool | None = None,
) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.parent / f".{target.name}.tmp-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    tmp.write_bytes(payload)
    if target.exists():
        try:
            os.chmod(target, 0o600)
        except OSError:
            LOGGER.debug("chmod reset skipped before atomic replace on %s", target)
    os.replace(tmp, target)
    if read_only:
        strict = _strict_permissions_enabled(explicit=strict_permissions)
        try:
            os.chmod(target, 0o444)
        except OSError:
            if strict:
                raise
            LOGGER.debug("read-only chmod skipped on %s", target)


def _retention_deadline_iso(created_at: str, retention_days: int) -> str:
    raw = str(created_at or "").strip()
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        parsed = datetime.now(UTC)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return (parsed + timedelta(days=max(1, int(retention_days)))).isoformat()


def _requires_legal_hold(settings: Settings, status: str) -> bool:
    return bool(getattr(settings, "object_storage_legal_hold_on_fail", True)) and (
        str(status or "").strip().upper() in {"FAIL", "FAILED", "REJECT", "REJECTED", "ERROR"}
    )


def put_local_object(
    settings: Settings,
    *,
    key: str,
    body: bytes,
    content_type: str = "application/octet-stream",
    metadata: dict[str, str] | None = None,
    legal_hold: bool = False,
    retention_until: str | None = None,
) -> dict[str, Any]:
    """Persist raw bytes and a SHA-256 verification sidecar to the local fallback store."""
    if not local_fallback_active(settings):
        raise RuntimeError("local filesystem artifact fallback is not active")
    root = _store_root(settings)
    target = _resolve_safe_key_path(root, key)
    meta_path = Path(f"{target}.meta.json")
    if meta_path.exists():
        try:
            existing_meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except ValueError:
            existing_meta = {}
        if isinstance(existing_meta, dict) and existing_meta.get("legal_hold") is True:
            raise PermissionError(f"cannot overwrite legal-hold local artifact: {key}")

    digest = hashlib.sha256(body).hexdigest()
    now_iso = datetime.now(UTC).isoformat()
    sidecar: dict[str, Any] = {
        "key": key.lstrip("/").replace("\\", "/"),
        "content_type": content_type,
        "size_bytes": len(body),
        "content_sha256": digest,
        "legal_hold": bool(legal_hold),
        "retention_until": retention_until,
        "stored_at": now_iso,
        "worm_compliance_tier": WORM_COMPLIANCE_TIER,
        "sec_17a4_compliant": False,
        "metadata": {str(k): str(v) for k, v in (metadata or {}).items()},
    }
    signing_key = _hmac_key(settings)
    if signing_key:
        sidecar["meta_hmac_sha256"] = _compute_meta_hmac(sidecar, signing_key)
    strict_perms = _strict_permissions_enabled(settings)
    _atomic_write_bytes(target, body, read_only=legal_hold, strict_permissions=strict_perms)
    _atomic_write_bytes(
        meta_path,
        json.dumps(sidecar, indent=2, sort_keys=True).encode("utf-8"),
        read_only=legal_hold,
        strict_permissions=strict_perms,
    )
    return {
        "backend": "local_fs",
        "key": sidecar["key"],
        "size_bytes": len(body),
        "content_sha256": digest,
        "legal_hold": bool(legal_hold),
        "retention_until": retention_until,
        "worm_compliance_tier": WORM_COMPLIANCE_TIER,
        "sec_17a4_compliant": False,
        "path": str(target),
    }


def _read_sidecar_meta(target: Path) -> dict[str, Any]:
    meta_path = Path(f"{target}.meta.json")
    if not meta_path.is_file():
        return {}
    try:
        loaded = json.loads(meta_path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}
    except ValueError:
        return {}


def _sha256_file_stream(path: Path, *, chunk_size: int = _STREAM_CHUNK_BYTES) -> str:
    """Compute lowercase SHA-256 hex digest of *path* without loading it into RAM."""
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(max(1024, int(chunk_size)))
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest().lower()


def iter_local_object_chunks(
    settings: Settings,
    key: str,
    *,
    expected_sha256: str | None = None,
    chunk_size: int = _STREAM_CHUNK_BYTES,
) -> Iterator[bytes]:
    """Stream a local-fallback artifact in fixed chunks and verify SHA-256 on EOF."""
    root = _store_root(settings)
    target = _resolve_safe_key_path(root, key)
    if not target.is_file():
        raise FileNotFoundError(f"local artifact not found: {key}")
    sidecar = _read_sidecar_meta(target)
    recorded_sha = str(expected_sha256 or sidecar.get("content_sha256") or "").strip().lower()
    hasher = hashlib.sha256() if recorded_sha else None
    with target.open("rb") as handle:
        while True:
            chunk = handle.read(max(1024, int(chunk_size)))
            if not chunk:
                break
            if hasher is not None:
                hasher.update(chunk)
            yield chunk
    if hasher is not None and not hmac.compare_digest(hasher.hexdigest().lower(), recorded_sha):
        raise ValueError(f"local artifact SHA-256 verification failed for {key}")


def get_local_object(
    settings: Settings,
    key: str,
    *,
    expected_sha256: str | None = None,
) -> tuple[bytes, dict[str, Any]] | None:
    """Read and verify a local-fallback artifact by key. Raises ValueError on digest mismatch."""
    root = _store_root(settings)
    target = _resolve_safe_key_path(root, key)
    if not target.is_file():
        return None
    sidecar = _read_sidecar_meta(target)
    recorded_sha = str(expected_sha256 or sidecar.get("content_sha256") or "").strip().lower()
    if recorded_sha:
        actual_sha = _sha256_file_stream(target)
        if not hmac.compare_digest(actual_sha, recorded_sha):
            raise ValueError(f"local artifact SHA-256 verification failed for {key}")
    return target.read_bytes(), sidecar


def put_local_audit_report(
    settings: Settings,
    mission_id: str,
    audit_id: str,
    status: str,
    report: dict[str, Any],
    created_at: str,
) -> dict[str, Any]:
    """Mirror an audit report JSON payload into the local fallback store."""
    prefix = str(getattr(settings, "object_storage_prefix", "missions") or "").strip("/")
    key = (
        f"{prefix}/{mission_id}/audit-reports/{audit_id}.json"
        if prefix
        else f"{mission_id}/audit-reports/{audit_id}.json"
    )
    payload_bytes = json.dumps(report, separators=(",", ":"), sort_keys=True).encode("utf-8")
    legal_hold = _requires_legal_hold(settings, status)
    retention_days = int(getattr(settings, "object_storage_retention_days", 90) or 90)
    retention_until = _retention_deadline_iso(created_at, retention_days)
    return put_local_object(
        settings,
        key=key,
        body=payload_bytes,
        content_type="application/json",
        metadata={
            "mission-id": mission_id,
            "audit-id": audit_id,
            "status": status,
            "created-at": created_at,
        },
        legal_hold=legal_hold,
        retention_until=retention_until,
    )


def list_local_audit_artifacts(
    settings: Settings,
    mission_id: str,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """List local-fallback audit report artifacts for *mission_id* newest-first."""
    if not local_fallback_active(settings):
        return []
    root = _store_root(settings)
    prefix = str(getattr(settings, "object_storage_prefix", "missions") or "").strip("/")
    rel_dir = f"{prefix}/{mission_id}/audit-reports" if prefix else f"{mission_id}/audit-reports"
    try:
        folder = _resolve_safe_key_path(root, rel_dir)
    except ValueError:
        return []
    if not folder.is_dir():
        return []

    records: list[dict[str, Any]] = []
    for entry in folder.iterdir():
        if not entry.is_file() or not entry.name.endswith(".json") or entry.name.endswith(".meta.json"):
            continue
        stat = entry.stat()
        rel_key = entry.relative_to(root).as_posix()
        meta_path = Path(f"{entry}.meta.json")
        sha = ""
        modified_iso = datetime.fromtimestamp(stat.st_mtime, tz=UTC).isoformat()
        if meta_path.is_file():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(meta, dict):
                    sha = str(meta.get("content_sha256") or "")
                    modified_iso = str(meta.get("stored_at") or modified_iso)
            except ValueError:
                sha = ""
        records.append(
            {
                "bucket": "local_fs",
                "key": rel_key,
                "size_bytes": int(stat.st_size),
                "etag": sha,
                "last_modified": modified_iso,
                "url": f"local-fs://{rel_key}",
            }
        )
    records.sort(key=lambda item: str(item.get("last_modified") or ""), reverse=True)
    return records[: max(1, min(int(limit), 500))]


def _verify_sidecar_hmac(
    sidecar: dict[str, Any],
    signing_key: str,
) -> tuple[bool | None, str | None]:
    recorded_hmac = str(sidecar.get("meta_hmac_sha256") or "").strip().lower()
    if not recorded_hmac and not signing_key:
        return None, None
    if recorded_hmac and not signing_key:
        return False, "hmac_key_missing"
    if signing_key and not recorded_hmac:
        return False, "hmac_signature_missing"
    expected_hmac = _compute_meta_hmac(sidecar, signing_key).lower()
    if not hmac.compare_digest(expected_hmac, recorded_hmac):
        return False, "hmac_mismatch"
    return True, None


def verify_local_object_integrity(settings: Settings, key: str) -> dict[str, Any]:
    """Verify SHA-256 content digest and optional sidecar HMAC for a local artifact."""
    normalized_key = key.lstrip("/").replace("\\", "/")
    root = _store_root(settings)
    target = _resolve_safe_key_path(root, key)
    base: dict[str, Any] = {
        "key": normalized_key,
        "worm_compliance_tier": WORM_COMPLIANCE_TIER,
        "sec_17a4_compliant": False,
    }
    if not target.is_file():
        return {**base, "ok": False, "sha256_ok": False, "hmac_ok": None, "reason": "missing"}

    sidecar = _read_sidecar_meta(target)
    recorded_sha = str(sidecar.get("content_sha256") or "").strip().lower()
    if not recorded_sha:
        return {
            **base,
            "ok": False,
            "sha256_ok": False,
            "hmac_ok": None,
            "reason": "sidecar_sha256_missing",
        }
    actual_sha = _sha256_file_stream(target)
    sha256_ok = hmac.compare_digest(actual_sha, recorded_sha)
    hmac_ok, hmac_reason = _verify_sidecar_hmac(sidecar, _hmac_key(settings))
    reason = None if (sha256_ok and hmac_ok is not False) else (
        "sha256_mismatch" if not sha256_ok else hmac_reason
    )
    return {
        **base,
        "ok": sha256_ok and hmac_ok is not False,
        "sha256_ok": sha256_ok,
        "hmac_ok": hmac_ok,
        "reason": reason,
    }


__all__ = [
    "LOCAL_STORE_DIRNAME",
    "WORM_COMPLIANCE_TIER",
    "_sha256_file_stream",
    "get_local_object",
    "iter_local_object_chunks",
    "list_local_audit_artifacts",
    "local_fallback_active",
    "put_local_audit_report",
    "put_local_object",
    "verify_local_object_integrity",
]
