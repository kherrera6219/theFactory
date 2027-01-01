"""Load a build artifact's full text, wherever the record says it is stored.

``storage.list_build_artifacts`` deliberately leaves ``artifact_text`` out, and large
artifacts are offloaded to object storage or the local fallback store. Any caller that
needs the text itself must come through here, so that "not loaded" is never mistaken for
"empty".
"""

from __future__ import annotations

import hashlib
import hmac
from typing import Any

from . import storage


class ArtifactContentUnavailable(RuntimeError):
    """The artifact record exists but its stored text cannot be read."""


def load_build_artifact_text(settings: Any, record: dict[str, Any]) -> str:
    """Return the full text for *record*, or raise :class:`ArtifactContentUnavailable`."""
    text = record.get("artifact_text")
    if isinstance(text, str):
        return text
    backend = str(record.get("storage_backend") or "").strip().lower()
    ref = str(record.get("storage_ref") or "").strip()
    expected_sha = str(record.get("digest_sha256") or "").strip().lower()
    data: bytes | None = None
    if ref and backend == "s3":
        from .object_store import get_object

        try:
            data = get_object(settings, ref)
        except Exception as exc:
            raise ArtifactContentUnavailable("object storage could not be read") from exc
    elif ref and backend == "local_fs":
        from .local_artifact_store import get_local_object

        try:
            loaded = get_local_object(settings, ref, expected_sha256=expected_sha or None)
        except (OSError, ValueError) as exc:
            raise ArtifactContentUnavailable("local artifact store could not be read") from exc
        data = loaded[0] if loaded is not None else None
    if data is None:
        raise ArtifactContentUnavailable("no stored text was found for this artifact")
    if (
        backend == "s3"
        and len(expected_sha) == 64
        and not hmac.compare_digest(hashlib.sha256(data).hexdigest(), expected_sha)
    ):
        raise ArtifactContentUnavailable("stored artifact failed its SHA-256 integrity check")
    return data.decode("utf-8", errors="replace")


def load_build_artifact_with_text(
    settings: Any, mission_id: str, record: dict[str, Any]
) -> dict[str, Any]:
    """Return *record* with ``artifact_text`` filled in from the database or its store."""
    full = record
    if not isinstance(record.get("artifact_text"), str):
        artifact_id = str(record.get("artifact_id") or "")
        full = storage.get_build_artifact(settings, mission_id, artifact_id) or record
    return {**full, "artifact_text": load_build_artifact_text(settings, full)}


def select_primary_artifact(
    records: list[dict[str, Any]], artifact_type: str | None = None
) -> dict[str, Any] | None:
    """Pick the requested type, else the newest generated code, else the newest record."""
    for wanted in (str(artifact_type or "").strip().lower(), "generated_code"):
        if not wanted:
            continue
        for record in records:
            if str(record.get("artifact_type") or "").strip().lower() == wanted:
                return record
    return records[0] if records else None


def list_artifacts_with_primary_text(
    settings: Any, mission_id: str, limit: int
) -> list[dict[str, Any]]:
    """List artifacts, loading the text of the primary one when it can be read."""
    records = storage.list_build_artifacts(settings, mission_id, limit)
    primary = select_primary_artifact(records)
    if primary is None:
        return records
    try:
        loaded = load_build_artifact_with_text(settings, mission_id, primary)
    except ArtifactContentUnavailable:
        return records
    return [loaded if record is primary else record for record in records]
