"""GDPR Art. 15/20 DSAR export and cross-store mission erasure helpers.

Design guarantees:
- ``export_subject_data`` produces a JSON-safe, secret- and PII-redacted bundle.
- ``erase_mission_data`` executes best-effort cascade erasure across PostgreSQL
  (non-immutable tables only; ``missions`` PII is scrubbed to preserve tamper-
  evident FK integrity with ``agent_action_events``), Qdrant, Milvus, Neo4j,
  SeaweedFS/object storage, Redis, ``.sow/``, and workspace directories, then
  appends a tamper-evident ``DSAR_MISSION_ERASED`` tombstone event.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from shared_runtime.pii_guard import redact_pii

from . import storage, storage_core
from .project_identity import resolve_project_id
from .settings import Settings

LOGGER = logging.getLogger(__name__)

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
_SENSITIVE_KEY_TOKENS = (
    "secret",
    "api_key",
    "apikey",
    "password",
    "passwd",
    "token",
    "authorization",
    "vault",
    "private_key",
    "credential",
)


def _validate_identifier(value: str, label: str) -> str:
    cleaned = str(value or "").strip()
    if not _SAFE_ID_RE.fullmatch(cleaned) or ".." in cleaned:
        raise ValueError(f"invalid {label}: {value!r}")
    return cleaned


def _is_sensitive_key(key: str) -> bool:
    norm = key.strip().lower()
    return any(tok in norm for tok in _SENSITIVE_KEY_TOKENS)


def _sanitize_for_export(value: Any) -> Any:
    """Recursively convert *value* to JSON-safe form and redact secrets/PII."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, bytes):
        return f"<bytes:{len(value)}>"
    if isinstance(value, str):
        redacted, _matches = redact_pii(value)
        return redacted
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            sk = str(k)
            out[sk] = "[REDACTED]" if _is_sensitive_key(sk) else _sanitize_for_export(v)
        return out
    if isinstance(value, (list, tuple, set)):
        return [_sanitize_for_export(item) for item in value]
    if hasattr(value, "model_dump") and callable(value.model_dump):
        return _sanitize_for_export(value.model_dump(mode="python"))
    return _sanitize_for_export(str(value))


def _query_rows_safe(
    cur: Any,
    sql: str,
    params: tuple[Any, ...],
    label: str,
    errors: list[dict[str, str]],
) -> list[dict[str, Any]]:
    try:
        cur.execute(sql, params)
        rows = cur.fetchall() or []
        desc = getattr(cur, "description", None) or []
        cols = [str(col[0]) for col in desc]
        if cols:
            return [dict(zip(cols, row, strict=False)) for row in rows]
        return [{"row": list(row)} for row in rows]
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("dsar export query failed for %s: %s", label, exc)
        errors.append({"section": label, "error": type(exc).__name__})
        return []


def _collect_mission_filter(
    *,
    subject_id: str | None,
    mission_id: str | None,
    project_id: str | None,
) -> tuple[str, tuple[Any, ...]]:
    clauses: list[str] = []
    params: list[Any] = []
    if mission_id:
        clauses.append("mission_id = %s")
        params.append(mission_id)
    if project_id:
        clauses.append("project_id = %s")
        params.append(project_id)
    if subject_id:
        clauses.append(
            "("
            "metadata_json->>'subject_id' = %s OR "
            "metadata_json->>'actor_id' = %s OR "
            "metadata_json->>'owner_id' = %s OR "
            "metadata_json->>'created_by' = %s"
            ")"
        )
        params.extend([subject_id, subject_id, subject_id, subject_id])
    return " AND ".join(clauses), tuple(params)


def export_subject_data(
    settings: Settings,
    *,
    subject_id: str | None = None,
    mission_id: str | None = None,
    project_id: str | None = None,
) -> dict[str, Any]:
    """Export a JSON-safe, redacted GDPR Art. 15/20 data bundle for matching selectors."""
    _ = settings
    clean_subject = _validate_identifier(subject_id, "subject_id") if subject_id else None
    clean_mission = _validate_identifier(mission_id, "mission_id") if mission_id else None
    clean_project = _validate_identifier(project_id, "project_id") if project_id else None
    if not any((clean_subject, clean_mission, clean_project)):
        raise ValueError("at least one of subject_id, mission_id, or project_id is required")

    errors: list[dict[str, str]] = []
    where_sql, where_params = _collect_mission_filter(
        subject_id=clean_subject,
        mission_id=clean_mission,
        project_id=clean_project,
    )

    with storage_core.get_connection() as conn:
        with conn.cursor() as cur:
            missions = _query_rows_safe(
                cur,
                f"SELECT mission_id, prompt, requested_target_language, metadata_json, "  # noqa: S608  # nosec B608
                f"project_id, state, created_at FROM missions WHERE {where_sql} "
                "ORDER BY created_at DESC LIMIT 500",
                where_params,
                "missions",
                errors,
            )
            mission_ids = sorted(
                {str(m["mission_id"]) for m in missions if m.get("mission_id")}
                | ({clean_mission} if clean_mission else set())
            )
            project_ids = sorted(
                {str(m["project_id"]) for m in missions if m.get("project_id")}
                | ({clean_project} if clean_project else set())
            )

            state_events: list[dict[str, Any]] = []
            audit_reports: list[dict[str, Any]] = []
            action_events: list[dict[str, Any]] = []
            usage_events: list[dict[str, Any]] = []
            decisions: list[dict[str, Any]] = []

            if mission_ids:
                state_events = _query_rows_safe(
                    cur,
                    "SELECT mission_id, previous_state, new_state, event_type, ts "
                    "FROM mission_state_events WHERE mission_id = ANY(%s) ORDER BY ts DESC LIMIT 2000",
                    (mission_ids,),
                    "mission_state_events",
                    errors,
                )
                audit_reports = _query_rows_safe(
                    cur,
                    "SELECT audit_id, mission_id, status, summary, created_at "
                    "FROM mission_audit_reports WHERE mission_id = ANY(%s) "
                    "ORDER BY created_at DESC LIMIT 1000",
                    (mission_ids,),
                    "mission_audit_reports",
                    errors,
                )
                action_events = _query_rows_safe(
                    cur,
                    "SELECT event_id, project_id, mission_id, agent_id, service_name, event_type, "
                    "status, payload_summary_json, event_digest_sha256, created_at "
                    "FROM agent_action_events WHERE mission_id = ANY(%s) "
                    "ORDER BY created_at DESC LIMIT 2000",
                    (mission_ids,),
                    "agent_action_events",
                    errors,
                )
                usage_events = _query_rows_safe(
                    cur,
                    "SELECT mission_id, agent_id, provider, model, input_tokens, output_tokens, "
                    "created_at FROM llm_usage_events WHERE mission_id = ANY(%s) "
                    "ORDER BY created_at DESC LIMIT 2000",
                    (mission_ids,),
                    "llm_usage_events",
                    errors,
                )
            if project_ids:
                decisions = _query_rows_safe(
                    cur,
                    "SELECT decision_id, project_id, decision_key, title, value, status, owner, "
                    "created_at, updated_at FROM project_decisions WHERE project_id = ANY(%s) "
                    "ORDER BY updated_at DESC LIMIT 1000",
                    (project_ids,),
                    "project_decisions",
                    errors,
                )

    bundle = {
        "schema_version": "dsar_export.v1",
        "exported_at": datetime.now(UTC).isoformat(),
        "selectors": {
            "subject_id": clean_subject,
            "mission_id": clean_mission,
            "project_id": clean_project,
        },
        "missions": missions,
        "mission_state_events": state_events,
        "audit_reports": audit_reports,
        "agent_action_events": action_events,
        "llm_usage_events": usage_events,
        "project_decisions": decisions,
        "errors": errors,
    }
    return _sanitize_for_export(bundle)  # type: ignore[no-any-return]


_ERASABLE_PG_TABLES: tuple[str, ...] = (
    "mission_build_artifacts",
    "review_approvals",
    "mission_runtime_qc",
    "mission_knowledge",
    "mission_logicnodes",
    "pod_assignments",
    "mission_state_events",
)


def _erase_postgres(mission_id: str, project_id: str) -> dict[str, Any]:
    deleted: dict[str, int] = {}
    errors: list[str] = []
    scrubbed = 0
    with storage_core.get_connection() as conn:
        with conn.transaction(), conn.cursor() as cur:
            for table in _ERASABLE_PG_TABLES:
                try:
                    # Table names come strictly from the _ERASABLE_PG_TABLES allowlist.
                    cur.execute(f"DELETE FROM {table} WHERE mission_id = %s", (mission_id,))  # noqa: S608  # nosec B608
                    deleted[table] = int(cur.rowcount or 0)
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{table}:{type(exc).__name__}")
            try:
                cur.execute(
                    "UPDATE missions "
                    "SET prompt = '[ERASED BY DSAR]', "
                    "metadata_json = jsonb_build_object("
                    "'erased', true, 'project_id', %s::text, 'erased_at', NOW()"
                    "), updated_at = NOW() "
                    "WHERE mission_id = %s",
                    (project_id, mission_id),
                )
                scrubbed = int(cur.rowcount or 0)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"missions_scrub:{type(exc).__name__}")
    return {
        "status": "erased" if not errors else "partial",
        "deleted_rows": deleted,
        "missions_scrubbed": scrubbed,
        "errors": errors,
    }


def _erase_qdrant(settings: Settings, mission_id: str) -> dict[str, Any]:
    if not getattr(settings, "qdrant_enabled", False):
        return {"status": "skipped", "reason": "disabled"}
    try:
        from . import qdrant_store

        qdrant_store._request_json(
            settings,
            "POST",
            f"/collections/{settings.qdrant_collection}/points/delete?wait=true",
            payload={"filter": {"must": [{"key": "mission_id", "match": {"value": mission_id}}]}},
        )
        return {"status": "erased"}
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("dsar qdrant erase failed for %s: %s", mission_id, exc)
        return {"status": "error", "error": type(exc).__name__}


def _erase_milvus(settings: Settings, mission_id: str) -> dict[str, Any]:
    if not getattr(settings, "milvus_enabled", False):
        return {"status": "skipped", "reason": "disabled"}
    try:
        from . import milvus_store

        client = milvus_store._client(settings)
        escaped = milvus_store._escape_filter_value(mission_id)
        client.delete(
            collection_name=settings.milvus_collection,
            filter=f'mission_id == "{escaped}"',
        )
        return {"status": "erased"}
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("dsar milvus erase failed for %s: %s", mission_id, exc)
        return {"status": "error", "error": type(exc).__name__}


def _erase_neo4j(settings: Settings, mission_id: str) -> dict[str, Any]:
    if not getattr(settings, "neo4j_enabled", False):
        return {"status": "skipped", "reason": "disabled"}
    try:
        from . import neo4j_store

        neo4j_store._execute_cypher(
            settings,
            "MATCH (n {mission_id: $mission_id}) DETACH DELETE n",
            {"mission_id": mission_id},
        )
        return {"status": "erased"}
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("dsar neo4j erase failed for %s: %s", mission_id, exc)
        return {"status": "error", "error": type(exc).__name__}


def _erase_object_store(settings: Settings, mission_id: str) -> dict[str, Any]:
    if not getattr(settings, "object_storage_enabled", False):
        return {"status": "skipped", "reason": "disabled"}
    try:
        from . import object_store

        client = object_store._s3_client(settings)
        prefix = f"{settings.object_storage_prefix.strip('/')}/{mission_id}/"
        resp = client.list_objects_v2(Bucket=settings.object_storage_bucket, Prefix=prefix)
        keys = [str(item["Key"]) for item in (resp.get("Contents") or []) if item.get("Key")]
        if keys:
            client.delete_objects(
                Bucket=settings.object_storage_bucket,
                Delete={"Objects": [{"Key": k} for k in keys], "Quiet": True},
            )
        return {"status": "erased", "deleted_objects": len(keys)}
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("dsar object store erase failed for %s: %s", mission_id, exc)
        return {"status": "error", "error": type(exc).__name__}


def _erase_redis(settings: Settings, mission_id: str) -> dict[str, Any]:
    redis_url = str(getattr(settings, "redis_url", "") or "").strip()
    if not redis_url:
        return {"status": "skipped", "reason": "unconfigured"}
    try:
        import redis

        client = redis.from_url(redis_url, socket_connect_timeout=2, socket_timeout=2)
        deleted = 0
        for key in client.scan_iter(match=f"*{mission_id}*", count=200):
            client.delete(key)
            deleted += 1
        return {"status": "erased", "deleted_keys": deleted}
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("dsar redis erase failed for %s: %s", mission_id, exc)
        return {"status": "error", "error": type(exc).__name__}


def _erase_local_path_if_contained(root: Path, target: Path) -> bool:
    root_abs = os.path.abspath(str(root))
    target_abs = os.path.abspath(str(target))
    if not target_abs.startswith(root_abs + os.sep):
        raise ValueError("refusing to erase path outside allowed root")
    if target.is_symlink():
        target.unlink()
        return True
    if target.is_dir():
        shutil.rmtree(target)
        return True
    if target.is_file():
        target.unlink()
        return True
    return False


def _erase_filesystem(settings: Settings, mission_id: str) -> dict[str, Any]:
    removed: list[str] = []
    errors: list[str] = []
    delivery_dir = Path(getattr(settings, "delivery_dir", "output"))
    sow_root = delivery_dir / ".sow"
    if sow_root.is_dir():
        try:
            sow_file = sow_root / f"{mission_id}.json"
            if _erase_local_path_if_contained(sow_root, sow_file):
                removed.append(str(sow_file))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"sow:{type(exc).__name__}")

    ws_root = Path(getattr(settings, "workspace_root", "workspaces"))
    if ws_root.is_dir():
        try:
            ws_dir = ws_root / mission_id
            if _erase_local_path_if_contained(ws_root, ws_dir):
                removed.append(str(ws_dir))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"workspace:{type(exc).__name__}")

    return {"status": "erased" if not errors else "partial", "removed": removed, "errors": errors}


def erase_mission_data(
    settings: Settings,
    mission_id: str,
    *,
    actor_id: str = "admin",
) -> dict[str, Any]:
    """Perform best-effort cross-store erasure and append an immutable audit tombstone."""
    clean_mid = _validate_identifier(mission_id, "mission_id")
    clean_actor = _validate_identifier(actor_id, "actor_id")
    existing = None
    try:
        existing = storage.fetch_mission(settings, clean_mid)
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("fetch_mission before dsar erase failed for %s: %s", clean_mid, exc)
    project_id = str(
        existing.project_id
        if existing is not None and existing.project_id
        else resolve_project_id(existing.metadata if existing else {}, mission_id=clean_mid)
    )

    stores = {
        "postgres": _erase_postgres(clean_mid, project_id),
        "qdrant": _erase_qdrant(settings, clean_mid),
        "milvus": _erase_milvus(settings, clean_mid),
        "neo4j": _erase_neo4j(settings, clean_mid),
        "object_store": _erase_object_store(settings, clean_mid),
        "redis": _erase_redis(settings, clean_mid),
        "filesystem": _erase_filesystem(settings, clean_mid),
    }

    now_iso = datetime.now(UTC).isoformat()
    tombstone_id: str | None = None
    tombstone_error: str | None = None
    try:
        event = storage.create_agent_action_event(
            settings,
            project_id=project_id,
            mission_id=clean_mid,
            agent_id=clean_actor,
            service_name="orchestrator",
            event_type="DSAR_MISSION_ERASED",
            status="SUCCESS",
            object_type="mission",
            object_id=clean_mid,
            started_at=now_iso,
            ended_at=now_iso,
            payload_summary={
                "mission_id": clean_mid,
                "actor_id": clean_actor,
                "store_statuses": {k: v.get("status") for k, v in stores.items()},
            },
        )
        tombstone_id = str(event.get("event_id")) if isinstance(event, dict) else None
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("failed to record DSAR tombstone event for %s: %s", clean_mid, exc)
        tombstone_error = type(exc).__name__

    return {
        "mission_id": clean_mid,
        "project_id": project_id,
        "actor_id": clean_actor,
        "erased_at": now_iso,
        "tombstone_event_id": tombstone_id,
        "tombstone_error": tombstone_error,
        "stores": stores,
    }


__all__ = ["erase_mission_data", "export_subject_data"]
