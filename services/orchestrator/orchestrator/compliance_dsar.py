"""GDPR Art. 15/20 DSAR export and cross-store mission erasure helpers.

Design guarantees:
- ``export_subject_data`` produces a JSON-safe export bundle that always strips
  secrets/credentials while allowing the requesting data subject's own personal
  data to be preserved (GDPR Art. 15/20) and protecting third-party PII
  (GDPR Art. 15(4)).
- ``erase_mission_data`` executes savepoint-isolated cascade erasure across
  PostgreSQL (non-immutable tables + mission lessons; ``missions`` PII is
  scrubbed to preserve tamper-evident FK integrity with ``agent_action_events``),
  Qdrant, Milvus, Neo4j, SeaweedFS/object storage (paginated + legal-hold
  aware), Redis (cleanly closed), and all local filesystem roots with realpath
  containment, then appends a tamper-evident ``DSAR_MISSION_ERASED`` tombstone.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from shared_runtime.pii_guard import detect_pii

from . import storage, storage_core
from .project_identity import resolve_project_id
from .settings import Settings

LOGGER = logging.getLogger(__name__)

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9._:@-]{1,128}$")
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
_SECRET_PII_TYPES = frozenset(
    {
        "JWT_TOKEN",
        "AWS_ACCESS_KEY",
        "GITHUB_TOKEN",
        "SLACK_TOKEN",
        "PEM_PRIVATE_KEY",
        "PROVIDER_API_KEY",
        "API_KEY_HEX",
        "API_KEY_B64",
        "PASSWORD_KV",
    }
)
_S3_DELETE_BATCH_SIZE = 1000
_S3_MAX_LIST_PAGES = 500


def _validate_identifier(value: str, label: str) -> str:
    cleaned = str(value or "").strip()
    if not _SAFE_ID_RE.fullmatch(cleaned) or ".." in cleaned:
        raise ValueError(f"invalid {label}: {value!r}")
    return cleaned


def _is_sensitive_key(key: str) -> bool:
    norm = key.strip().lower()
    return any(tok in norm for tok in _SENSITIVE_KEY_TOKENS)


def _redact_text_for_export(
    text: str,
    *,
    subject_id: str | None = None,
    include_subject_pii: bool = False,
) -> str:
    """Strip secrets/credentials always; preserve requesting subject's own PII."""
    matches = detect_pii(text)
    if not matches:
        return text
    subject_norm = (subject_id or "").strip().lower()
    parts: list[str] = []
    cursor = 0
    for match in matches:
        parts.append(text[cursor : match.start])
        raw_token = text[match.start : match.end]
        is_secret = match.pii_type in _SECRET_PII_TYPES
        is_own_subject_token = bool(subject_norm) and raw_token.strip().lower() == subject_norm
        if is_secret or (not include_subject_pii and not is_own_subject_token):
            parts.append(match.placeholder)
        else:
            parts.append(raw_token)
        cursor = match.end
    parts.append(text[cursor:])
    return "".join(parts)


def _sanitize_for_export(
    value: Any,
    *,
    subject_id: str | None = None,
    include_subject_pii: bool = False,
) -> Any:
    """Recursively convert *value* to JSON-safe form and apply export redaction."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, bytes):
        return f"<bytes:{len(value)}>"
    if isinstance(value, str):
        return _redact_text_for_export(
            value,
            subject_id=subject_id,
            include_subject_pii=include_subject_pii,
        )
    if isinstance(value, dict):
        return {
            str(k): (
                "[REDACTED]"
                if _is_sensitive_key(str(k))
                else _sanitize_for_export(
                    v,
                    subject_id=subject_id,
                    include_subject_pii=include_subject_pii,
                )
            )
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple, set)):
        return [
            _sanitize_for_export(
                item,
                subject_id=subject_id,
                include_subject_pii=include_subject_pii,
            )
            for item in value
        ]
    if hasattr(value, "model_dump") and callable(value.model_dump):
        return _sanitize_for_export(
            value.model_dump(mode="python"),
            subject_id=subject_id,
            include_subject_pii=include_subject_pii,
        )
    return _sanitize_for_export(
        str(value),
        subject_id=subject_id,
        include_subject_pii=include_subject_pii,
    )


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


def _fetch_mission_child_sections(
    cur: Any,
    mission_ids: list[str],
    errors: list[dict[str, str]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    if not mission_ids:
        return [], [], [], []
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
        "SELECT audit_id, mission_id, status, report_json, created_at "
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
    return state_events, audit_reports, action_events, usage_events


_V310_EXPORT_SPECS: tuple[tuple[str, str, str], ...] = (
    ("review_approvals", "SELECT approval_id, scope, fingerprint, summary, metadata_json, storage_backend, approved_at, expires_at FROM review_approvals WHERE metadata_json->>'mission_id' = ANY(%s) ORDER BY approved_at DESC LIMIT 1000", "m"),
    ("mission_build_artifacts", "SELECT mission_id, artifact_id, artifact_type, stage, status, storage_backend, storage_ref, digest_sha256, size_bytes, created_at FROM mission_build_artifacts WHERE mission_id = ANY(%s) ORDER BY created_at DESC LIMIT 1000", "m"),
    ("mission_runtime_qc", "SELECT mission_id, execution_type, verdict, qc_verdict, exit_code, language, filename, created_at FROM mission_runtime_qc WHERE mission_id = ANY(%s) ORDER BY created_at DESC LIMIT 1000", "m"),
    ("project_epic_components", "SELECT epic_id, component_id, title, target_language, subpath, child_mission_id, status, updated_at FROM project_epic_components WHERE child_mission_id = ANY(%s) ORDER BY updated_at DESC LIMIT 1000", "m"),
    ("mission_review_batches", "SELECT review_batch_id, mission_id, status, created_by, created_at FROM mission_review_batches WHERE mission_id = ANY(%s) ORDER BY created_at DESC LIMIT 1000", "m"),
    ("project_sprints", "SELECT sprint_id, project_id, title, status, base_branch, integration_branch, created_at, updated_at FROM project_sprints WHERE project_id = ANY(%s) ORDER BY updated_at DESC LIMIT 500", "p"),
    ("project_epics", "SELECT epic_id, project_id, title, state, created_at, updated_at FROM project_epics WHERE project_id = ANY(%s) ORDER BY updated_at DESC LIMIT 500", "p"),
    ("project_sprint_items", "SELECT sprint_item_id, sprint_id, project_id, title, column_state, mission_id, updated_at FROM project_sprint_items WHERE mission_id = ANY(%s) OR project_id = ANY(%s) ORDER BY updated_at DESC LIMIT 1000", "mp"),
    ("project_merge_queue", "SELECT queue_id, project_id, sprint_id, sprint_item_id, mission_id, source_branch, target_branch, status, position, enqueued_by, enqueued_at, completed_at FROM project_merge_queue WHERE mission_id = ANY(%s) OR project_id = ANY(%s) ORDER BY enqueued_at DESC LIMIT 1000", "mp"),
    ("project_workflow_recordings", "SELECT recording_id, project_id, mission_id, workflow_name, backend_mode, deleted, captured_at, updated_at FROM project_workflow_recordings WHERE mission_id = ANY(%s) OR project_id = ANY(%s) ORDER BY updated_at DESC LIMIT 500", "mp"),
    ("nightshift_runs", "SELECT run_id, system_mission_id, project_id, routing_mode, status, allocated_cap_usd, spent_usd, started_at, completed_at FROM nightshift_runs WHERE system_mission_id = ANY(%s) OR project_id = ANY(%s) ORDER BY started_at DESC LIMIT 500", "mp"),
    ("nightshift_proposals", "SELECT proposal_id, run_id, project_id, proposal_kind, severity, title, state, spawned_mission_id, decided_by, decided_at, created_at FROM nightshift_proposals WHERE spawned_mission_id = ANY(%s) OR project_id = ANY(%s) ORDER BY created_at DESC LIMIT 1000", "mp"),
)


def _fetch_v310_export_sections(
    cur: Any,
    mission_ids: list[str],
    project_ids: list[str],
    errors: list[dict[str, str]],
) -> dict[str, list[dict[str, Any]]]:
    sections: dict[str, list[dict[str, Any]]] = {}
    for label, sql, mode in _V310_EXPORT_SPECS:
        if mode == "m":
            params: tuple[Any, ...] | None = (mission_ids,) if mission_ids else None
        elif mode == "p":
            params = (project_ids,) if project_ids else None
        else:
            params = (mission_ids, project_ids) if (mission_ids or project_ids) else None
        sections[label] = (
            _query_rows_safe(cur, sql, params, label, errors) if params is not None else []
        )
    return sections


def export_subject_data(
    settings: Settings,
    *,
    subject_id: str | None = None,
    mission_id: str | None = None,
    project_id: str | None = None,
    include_subject_pii: bool = False,
) -> dict[str, Any]:
    """Export a JSON-safe GDPR Art. 15/20 data bundle for matching selectors.

    Secrets and credentials are ALWAYS stripped. When ``include_subject_pii``
    is True, personal data belonging to the data subject is preserved in full;
    otherwise only tokens matching ``subject_id`` are preserved while
    third-party PII is redacted (GDPR Art. 15(4)).
    """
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
            state_events, audit_reports, action_events, usage_events = _fetch_mission_child_sections(
                cur, mission_ids, errors
            )
            decisions: list[dict[str, Any]] = []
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
            v310_sections = _fetch_v310_export_sections(
                cur, mission_ids, project_ids, errors
            )

    bundle = {
        "schema_version": "dsar_export.v1",
        "exported_at": datetime.now(UTC).isoformat(),
        "redaction_mode": (
            "secrets_only" if include_subject_pii else "secrets_and_third_party_pii"
        ),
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
        **v310_sections,
        "errors": errors,
    }
    return _sanitize_for_export(  # type: ignore[no-any-return]
        bundle,
        subject_id=clean_subject,
        include_subject_pii=include_subject_pii,
    )


_ERASABLE_PG_TABLES: tuple[str, ...] = (
    "mission_build_artifacts",
    "mission_runtime_qc",
    "mission_testdata_manifests",
    "mission_knowledge",
    "mission_logicnodes",
    "mission_pod_assignments",
    "mission_state_events",
    "mission_review_batches",
    "project_workflow_recordings",
    "knowledge_snapshots",
    "project_accepted_versions",
    "project_work_items",
)

_ERASABLE_PG_CUSTOM_QUERIES: tuple[tuple[str, str, int], ...] = (
    (
        "review_approvals",
        "DELETE FROM review_approvals WHERE metadata_json->>'mission_id' = %s",
        1,
    ),
    (
        "agent_runtime_events",
        "DELETE FROM agent_runtime_events "
        "WHERE payload_json->>'mission_id' = %s "
        "OR (payload_json->'active_mission_ids') ? %s",
        2,
    ),
    (
        "mission_knowledge_lessons",
        "DELETE FROM mission_knowledge WHERE content_json->>'mission_id' = %s",
        1,
    ),
    (
        "project_epic_components",
        "UPDATE project_epic_components "
        "SET child_mission_id = NULL, output_revision = NULL, "
        "metadata_json = jsonb_build_object('erased', true, 'erased_at', NOW()), "
        "updated_at = NOW() WHERE child_mission_id = %s",
        1,
    ),
    (
        "project_sprint_items",
        "UPDATE project_sprint_items "
        "SET objective = '[ERASED BY DSAR]', blocker_reason = NULL, "
        "approval_receipt_json = '{}'::jsonb, "
        "metadata_json = jsonb_build_object('erased', true, 'erased_at', NOW()), "
        "updated_at = NOW() WHERE mission_id = %s",
        1,
    ),
    (
        "project_sprints",
        "UPDATE project_sprints "
        "SET epic_prompt = '[ERASED BY DSAR]', plan_json = '{}'::jsonb, "
        "metadata_json = jsonb_build_object('erased', true, 'erased_at', NOW()), "
        "updated_at = NOW() "
        "WHERE sprint_id IN ("
        "SELECT DISTINCT sprint_id FROM project_sprint_items WHERE mission_id = %s"
        ") AND NOT EXISTS ("
        "SELECT 1 FROM project_sprint_items other "
        "WHERE other.sprint_id = project_sprints.sprint_id "
        "AND other.mission_id IS DISTINCT FROM %s"
        ")",
        2,
    ),
    (
        "project_merge_queue",
        "UPDATE project_merge_queue "
        "SET source_branch = '[ERASED]', conflict_files_json = '[]'::jsonb, "
        "gate_report_json = jsonb_build_object('erased', true, 'erased_at', NOW()), "
        "enqueued_by = '[ERASED]' WHERE mission_id = %s",
        1,
    ),
    (
        "nightshift_proposals",
        "UPDATE nightshift_proposals "
        "SET title = '[ERASED BY DSAR]', summary = '[ERASED BY DSAR]', "
        "evidence_json = '{}'::jsonb, proposed_patch_text = NULL, "
        "decided_by = NULL, spawned_mission_id = NULL, updated_at = NOW() "
        "WHERE spawned_mission_id = %s "
        "OR run_id IN (SELECT run_id FROM nightshift_runs WHERE system_mission_id = %s)",
        2,
    ),
    (
        "nightshift_runs",
        "UPDATE nightshift_runs "
        "SET jobs_summary_json = jsonb_build_object('erased', true, 'erased_at', NOW()) "
        "WHERE system_mission_id = %s",
        1,
    ),
)


def _exec_savepoint_delete(
    conn: Any,
    label: str,
    sql: str,
    params: tuple[Any, ...],
    deleted: dict[str, int],
    errors: list[str],
) -> None:
    try:
        with conn.transaction(), conn.cursor() as cur:
            cur.execute(sql, params)
            deleted[label] = int(cur.rowcount or 0)
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("dsar postgres delete failed for %s: %s", label, exc)
        errors.append(f"{label}:{type(exc).__name__}")


def _erase_postgres(mission_id: str, project_id: str) -> dict[str, Any]:
    deleted: dict[str, int] = {}
    errors: list[str] = []
    scrubbed = 0
    with storage_core.get_connection() as conn:
        for table in _ERASABLE_PG_TABLES:
            # Table names come strictly from the _ERASABLE_PG_TABLES allowlist.
            _exec_savepoint_delete(
                conn,
                table,
                f"DELETE FROM {table} WHERE mission_id = %s",  # noqa: S608  # nosec B608
                (mission_id,),
                deleted,
                errors,
            )
        for label, sql, param_count in _ERASABLE_PG_CUSTOM_QUERIES:
            _exec_savepoint_delete(
                conn,
                label,
                sql,
                (mission_id,) * param_count,
                deleted,
                errors,
            )
        try:
            with conn.transaction(), conn.cursor() as cur:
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
            LOGGER.warning("dsar postgres missions scrub failed for %s: %s", mission_id, exc)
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

        # Purge both mission-scoped points and any Knowledge Lake / tenant
        # lesson points whose nested content.mission_id references mission_id.
        qdrant_store._request_json(
            settings,
            "POST",
            f"/collections/{settings.qdrant_collection}/points/delete?wait=true",
            payload={
                "filter": {
                    "should": [
                        {"key": "mission_id", "match": {"value": mission_id}},
                        {"key": "content.mission_id", "match": {"value": mission_id}},
                    ]
                }
            },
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
        # Also purge mission lessons mirrored into __knowledge_lake__ or tenant scopes.
        try:
            client.delete(
                collection_name=settings.milvus_collection,
                filter=(
                    f'content like \'%"mission_id": "{escaped}"%\' '
                    f'or content like \'%"mission_id":"{escaped}"%\''
                ),
            )
        except Exception as lesson_exc:  # noqa: BLE001
            LOGGER.debug(
                "dsar milvus lesson filter delete skipped for %s: %s",
                mission_id,
                lesson_exc,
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


def _list_all_s3_keys(client: Any, bucket: str, prefix: str) -> list[str]:
    keys: list[str] = []
    token: str | None = None
    for _ in range(_S3_MAX_LIST_PAGES):
        kwargs: dict[str, Any] = {"Bucket": bucket, "Prefix": prefix}
        if token:
            kwargs["ContinuationToken"] = token
        resp = client.list_objects_v2(**kwargs)
        if not isinstance(resp, dict):
            break
        for item in resp.get("Contents") or []:
            if isinstance(item, dict) and item.get("Key"):
                keys.append(str(item["Key"]))
        if not resp.get("IsTruncated"):
            break
        next_token = resp.get("NextContinuationToken")
        if not next_token or next_token == token:
            break
        token = str(next_token)
    return keys


def _delete_s3_key_batches(
    client: Any,
    bucket: str,
    keys: list[str],
) -> tuple[int, list[dict[str, str]], int]:
    deleted_count = 0
    delete_errors: list[dict[str, str]] = []
    legal_hold_retained = 0
    for idx in range(0, len(keys), _S3_DELETE_BATCH_SIZE):
        batch = keys[idx : idx + _S3_DELETE_BATCH_SIZE]
        resp = client.delete_objects(
            Bucket=bucket,
            Delete={"Objects": [{"Key": k} for k in batch], "Quiet": False},
        )
        raw_errors = resp.get("Errors") if isinstance(resp, dict) else None
        batch_errors = [e for e in (raw_errors or []) if isinstance(e, dict)]
        deleted_count += max(0, len(batch) - len(batch_errors))
        for err in batch_errors:
            code = str(err.get("Code") or "UnknownError")
            message = str(err.get("Message") or "")
            key = str(err.get("Key") or "")
            delete_errors.append({"key": key, "code": code, "message": message[:200]})
            if code in {"AccessDenied", "ObjectLocked", "LegalHold"} or "hold" in message.lower():
                legal_hold_retained += 1
    return deleted_count, delete_errors, legal_hold_retained


def _erase_object_store(settings: Settings, mission_id: str) -> dict[str, Any]:
    if not getattr(settings, "object_storage_enabled", False):
        return {"status": "skipped", "reason": "disabled"}
    try:
        from . import object_store

        client = object_store._s3_client(settings)
        prefix = f"{settings.object_storage_prefix.strip('/')}/{mission_id}/"
        keys = _list_all_s3_keys(client, settings.object_storage_bucket, prefix)
        if not keys:
            return {"status": "erased", "deleted_objects": 0}
        deleted_count, delete_errors, legal_hold_retained = _delete_s3_key_batches(
            client, settings.object_storage_bucket, keys
        )
        if delete_errors:
            return {
                "status": "partial",
                "deleted_objects": deleted_count,
                "failed_objects": len(delete_errors),
                "legal_hold_retained": legal_hold_retained,
                "errors": delete_errors[:50],
            }
        return {"status": "erased", "deleted_objects": deleted_count}
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("dsar object store erase failed for %s: %s", mission_id, exc)
        return {"status": "error", "error": type(exc).__name__}


def _redis_key_matches_mission(key: Any, mission_id: str) -> bool:
    """Match *mission_id* only on non-identifier boundaries to avoid prefix collisions."""
    text = key.decode("utf-8", errors="ignore") if isinstance(key, bytes) else str(key)
    boundary_re = re.compile(rf"(?:^|[^A-Za-z0-9_-]){re.escape(mission_id)}(?:$|[^A-Za-z0-9_-])")
    return bool(boundary_re.search(text))


def _erase_redis(settings: Settings, mission_id: str) -> dict[str, Any]:
    redis_url = str(getattr(settings, "redis_url", "") or "").strip()
    if not redis_url:
        return {"status": "skipped", "reason": "unconfigured"}
    client: Any = None
    try:
        import redis

        client = redis.from_url(redis_url, socket_connect_timeout=2, socket_timeout=2)
        deleted = 0
        seen: set[Any] = set()
        patterns = (
            f"mission-vault:{mission_id}",
            f"mission:{mission_id}",
            f"mission:{mission_id}:*",
            f"mission-lease:{mission_id}*",
            f"checkpoint:{mission_id}:*",
            f"idempotency:*:{mission_id}*",
            f"cache:*:{mission_id}*",
        )
        for pattern in patterns:
            for key in client.scan_iter(match=pattern, count=200):
                if key in seen or not _redis_key_matches_mission(key, mission_id):
                    continue
                seen.add(key)
                client.delete(key)
                deleted += 1
        return {"status": "erased", "deleted_keys": deleted}
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("dsar redis erase failed for %s: %s", mission_id, exc)
        return {"status": "error", "error": type(exc).__name__}
    finally:
        close_fn = getattr(client, "close", None)
        if callable(close_fn):
            try:
                close_fn()
            except Exception as close_exc:  # noqa: BLE001
                LOGGER.debug("dsar redis client close failed: %s", close_exc)


def _erase_local_path_if_contained(root: Path, target: Path) -> bool:
    root_real = os.path.realpath(str(root))
    target_abs = os.path.abspath(str(target))
    if not target_abs.startswith(os.path.abspath(str(root)) + os.sep):
        raise ValueError("refusing to erase path outside allowed root")
    if target.is_symlink():
        target.unlink()
        return True
    target_real = os.path.realpath(str(target))
    if not target_real.startswith(root_real + os.sep):
        raise ValueError("refusing to erase path resolving outside allowed root")
    if target.is_dir():
        shutil.rmtree(target)
        return True
    if target.is_file():
        target.unlink()
        return True
    return False


def _sidecar_has_legal_hold(meta_path: Path) -> bool:
    if not meta_path.is_file():
        return False
    try:
        loaded = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(loaded, dict) and loaded.get("legal_hold") is True


def _erase_single_artifact_entry(fpath: Path) -> tuple[bool, int]:
    """Delete one non-held artifact or sidecar file; return ``(removed, held)``."""
    if fpath.name.endswith(".meta.json"):
        if _sidecar_has_legal_hold(fpath):
            return False, 0
        fpath.unlink()
        return True, 0
    if _sidecar_has_legal_hold(Path(f"{fpath}.meta.json")):
        return False, 1
    fpath.unlink()
    return True, 0


def _validate_contained_path(root: Path, target: Path) -> bool:
    """Validate realpath containment; return True if symlink was unlinked directly."""
    root_real = os.path.realpath(str(root))
    target_abs = os.path.abspath(str(target))
    if not target_abs.startswith(os.path.abspath(str(root)) + os.sep):
        raise ValueError("refusing to erase path outside allowed root")
    if target.is_symlink():
        target.unlink()
        return True
    if not target.exists():
        return False
    target_real = os.path.realpath(str(target))
    if not target_real.startswith(root_real + os.sep):
        raise ValueError("refusing to erase path resolving outside allowed root")
    return False


def _erase_local_artifact_dir_respecting_legal_hold(root: Path, target: Path) -> tuple[bool, int]:
    if _validate_contained_path(root, target):
        return True, 0
    if not target.exists():
        return False, 0
    if target.is_file():
        return _erase_single_artifact_entry(target)
    removed_any = False
    held = 0
    for dirpath, _dirnames, filenames in os.walk(target, topdown=False):
        cur_dir = Path(dirpath)
        for name in filenames:
            did_remove, held_inc = _erase_single_artifact_entry(cur_dir / name)
            removed_any = removed_any or did_remove
            held += held_inc
        if not any(cur_dir.iterdir()):
            cur_dir.rmdir()
    return removed_any, held


def _filesystem_erasure_targets(settings: Settings, mission_id: str) -> list[tuple[str, Path, Path]]:
    delivery_dir = Path(getattr(settings, "delivery_dir", "output"))
    ws_root = Path(getattr(settings, "workspace_root", "workspaces"))
    prefix = str(getattr(settings, "object_storage_prefix", "missions") or "missions").strip("/")
    artifact_store_root = delivery_dir / ".artifact-store"
    artifact_store_base = artifact_store_root / prefix if prefix else artifact_store_root
    targets: list[tuple[str, Path, Path]] = [
        ("sow", delivery_dir / ".sow", delivery_dir / ".sow" / f"{mission_id}.json"),
        ("delivery", delivery_dir, delivery_dir / mission_id),
        ("blocked", delivery_dir / ".blocked", delivery_dir / ".blocked" / mission_id),
        ("local_artifact_store", artifact_store_base, artifact_store_base / mission_id),
        ("workspace", ws_root, ws_root / mission_id),
    ]
    dep_cache_raw = str(
        getattr(settings, "dep_cache_root", "")
        or os.getenv("DEPENDENCY_PROVISIONER_CACHE_ROOT", "")
        or ""
    ).strip()
    if dep_cache_raw:
        dep_root = Path(dep_cache_raw)
        targets.append(("dep_cache", dep_root, dep_root / mission_id))
    rir_raw = str(
        getattr(settings, "refined_ir_store_path", "")
        or os.getenv("REFINED_IR_STORE_PATH", "")
        or ""
    ).strip()
    if rir_raw:
        rir_root = Path(rir_raw) / "missions"
        targets.append(("refined_ir", rir_root, rir_root / mission_id))
    return targets


def _erase_filesystem(settings: Settings, mission_id: str) -> dict[str, Any]:
    removed: list[str] = []
    errors: list[str] = []
    legal_hold_retained = 0
    for label, root, target in _filesystem_erasure_targets(settings, mission_id):
        if not root.is_dir():
            continue
        try:
            if label == "local_artifact_store":
                did_remove, held = _erase_local_artifact_dir_respecting_legal_hold(root, target)
                legal_hold_retained += held
                if did_remove:
                    removed.append(str(target))
            elif _erase_local_path_if_contained(root, target):
                removed.append(str(target))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{label}:{type(exc).__name__}")
    status = "partial" if (errors or legal_hold_retained) else "erased"
    payload: dict[str, Any] = {"status": status, "removed": removed, "errors": errors}
    if legal_hold_retained:
        payload["legal_hold_retained"] = legal_hold_retained
    return payload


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
