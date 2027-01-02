"""Phase 05 pre-restore gates, idempotent import guard, reconciliation & cutover.

Implements fail-closed archive verification and encryption integration (05.3),
counts/spend parity reconciliation (05.4), SHA-256 hash-chain continuity across
audit tables (AUD-22), PG sequence drift detection, V016/V017/V021 protection
verification, signed cutover tombstones, and AUD-40 rollback enforcement.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import shutil
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from .state_migration import (
    CURRENT_MAX_SCHEMA_VERSION,
    ConsistencyLevel,
    MigrationError,
    MigrationPolicyError,
    MigrationStateRecord,
    WorkspaceFenceLock,
    read_json_safe,
    utc_now_iso,
    validate_hex64,
    validate_opaque_id,
    write_json_atomic,
)

AUDIT_TABLES: tuple[str, ...] = (
    "agent_action_events",
    "mission_audit_reports",
    "llm_usage_events",
)
FORBIDDEN_AUDIT_PRIVS: tuple[str, ...] = ("UPDATE", "DELETE", "TRUNCATE")
DEFAULT_MIN_FREE_DISK_MULTIPLIER = 2.0
TOMBSTONE_EVENT_TYPE = "V3_TO_V4_MIGRATION_COMMITTED"
IMPORT_LEDGER_FILENAME = "migration_import_ledger.json"
_CHAIN_PRUNE_ANCHOR_EVENT = "CHAIN_PRUNE_ANCHOR"
_VERIFY_BATCH_SIZE = 2000


class ReconciliationError(MigrationError):
    """Base error for Phase 05 reconciliation and restore gate failures."""


class InsufficientDiskSpaceError(ReconciliationError):
    """Raised when target storage lacks required free space."""


class SchemaRangeError(ReconciliationError):
    """Raised when archive schema version is outside supported bounds."""


class ArchiveIntegrityError(ReconciliationError):
    """Raised when encrypted archive or manifest integrity verification fails."""


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file in streaming chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def compute_manifest_sha256(manifest: Mapping[str, Any]) -> str:
    """Compute canonical SHA-256 digest of a backup/migration manifest dict."""
    payload = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def check_free_disk_space(
    target_dir: Path,
    required_bytes: int,
    *,
    multiplier: float = DEFAULT_MIN_FREE_DISK_MULTIPLIER,
    free_bytes_override: int | None = None,
) -> dict[str, Any]:
    """Fail closed when free disk space on target_dir is insufficient."""
    if required_bytes < 0 or multiplier <= 0:
        raise ReconciliationError("required_bytes must be >= 0 and multiplier must be > 0")
    needed = int(required_bytes * multiplier)
    if free_bytes_override is not None:
        free_bytes = int(free_bytes_override)
    else:
        probe = target_dir if target_dir.exists() else target_dir.parent
        free_bytes = int(shutil.disk_usage(probe).free)
    ok = free_bytes >= needed
    result = {
        "ok": ok,
        "target_dir": str(target_dir),
        "free_bytes": free_bytes,
        "required_bytes": int(required_bytes),
        "needed_bytes": needed,
        "multiplier": multiplier,
    }
    if not ok:
        raise InsufficientDiskSpaceError(
            f"insufficient disk space on {target_dir}: free={free_bytes} < needed={needed}"
        )
    return result


def verify_schema_version_range(
    archive_schema_version: int,
    *,
    max_supported: int = CURRENT_MAX_SCHEMA_VERSION,
) -> None:
    """Reject empty, invalid, or newer-schema archives fail closed."""
    if isinstance(archive_schema_version, bool) or not isinstance(archive_schema_version, int):
        raise SchemaRangeError(f"invalid archive schema_version: {archive_schema_version!r}")
    if archive_schema_version < 1:
        raise SchemaRangeError(f"archive schema_version must be >= 1, got {archive_schema_version}")
    if archive_schema_version > max_supported:
        raise SchemaRangeError(
            f"archive schema_version {archive_schema_version} exceeds max supported {max_supported}"
        )


def require_application_consistent(
    consistency: ConsistencyLevel, *, purpose: str = "live cutover"
) -> None:
    """Enforce AUD-21 / GAP-28 rule rejecting crash_consistent live cutover."""
    if consistency != "application_consistent":
        raise MigrationPolicyError(
            f"{purpose} requires application_consistent archive, got {consistency!r}"
        )


def encrypt_archive_artifact(
    src: Path,
    dest: Path,
    *,
    installation_id: str,
    backup_ts: str,
    artifact_name: str,
    passphrase: str | None = None,
    kek: bytes | None = None,
    key_id: str = "default",
) -> dict[str, Any]:
    """Encrypt an archive artifact using ``shared_runtime.backup_encryption``."""
    from shared_runtime import backup_encryption

    return backup_encryption.encrypt_file_envelope(
        src,
        dest,
        installation_id=installation_id,
        backup_ts=backup_ts,
        artifact_name=artifact_name,
        passphrase=passphrase,
        kek=kek,
        key_id=key_id,
    )


def decrypt_and_verify_archive_artifact(
    src: Path,
    dest: Path,
    *,
    expected_sha256: str | None = None,
    passphrase: str | None = None,
    kek: bytes | None = None,
) -> dict[str, Any]:
    """Decrypt an envelope-encrypted archive artifact and verify SHA-256."""
    from shared_runtime import backup_encryption

    try:
        meta = backup_encryption.decrypt_file_envelope(
            src, dest, passphrase=passphrase, kek=kek
        )
    except backup_encryption.BackupEnvelopeError as exc:
        dest.unlink(missing_ok=True)
        raise ArchiveIntegrityError(f"encrypted archive verification failed: {exc}") from exc
    actual_sha = sha256_file(dest)
    if expected_sha256 is not None:
        validate_hex64(expected_sha256, label="expected_sha256")
        if actual_sha != expected_sha256:
            dest.unlink(missing_ok=True)
            raise ArchiveIntegrityError(
                f"decrypted artifact SHA-256 mismatch: {actual_sha} != {expected_sha256}"
            )
    envelope_sha = str(meta.get("artifact_sha256") or "")
    if envelope_sha and actual_sha != envelope_sha:
        dest.unlink(missing_ok=True)
        raise ArchiveIntegrityError("decrypted artifact differs from envelope artifact_sha256")
    return {**meta, "verified_plaintext_sha256": actual_sha}


def verify_archive_manifest(
    manifest: Mapping[str, Any],
    *,
    max_supported_schema: int = CURRENT_MAX_SCHEMA_VERSION,
    require_app_consistent: bool = True,
) -> dict[str, Any]:
    """Validate manifest schema range, consistency gate, and canonical digest."""
    schema_version = manifest.get("schema_version")
    verify_schema_version_range(schema_version, max_supported=max_supported_schema)  # type: ignore[arg-type]
    raw_consistency = str(manifest.get("consistency") or "crash_consistent")
    if raw_consistency not in ("application_consistent", "crash_consistent"):
        raise ArchiveIntegrityError(f"invalid manifest consistency: {raw_consistency!r}")
    consistency: ConsistencyLevel = (
        "application_consistent"
        if raw_consistency == "application_consistent"
        else "crash_consistent"
    )
    if require_app_consistent:
        require_application_consistent(consistency, purpose="archive restore for live cutover")
    installation_id = validate_opaque_id(
        str(manifest.get("installation_id") or ""), label="installation_id"
    )
    manifest_sha = compute_manifest_sha256(manifest)
    return {
        "ok": True,
        "installation_id": installation_id,
        "schema_version": schema_version,
        "consistency": consistency,
        "archive_manifest_sha256": manifest_sha,
    }


def _ledger_path(target_data_root: Path) -> Path:
    return target_data_root / IMPORT_LEDGER_FILENAME


def check_import_action(
    target_data_root: Path, archive_manifest_sha256: str
) -> Literal["proceed", "noop_already_imported"]:
    """Return ``noop_already_imported`` when identical manifest hash was already imported."""
    digest = validate_hex64(archive_manifest_sha256, label="archive_manifest_sha256")
    path = _ledger_path(target_data_root)
    if not path.exists():
        return "proceed"
    ledger = read_json_safe(path)
    imports = ledger.get("imports")
    if isinstance(imports, Mapping) and digest in imports:
        return "noop_already_imported"
    return "proceed"


def record_import_committed(
    target_data_root: Path,
    archive_manifest_sha256: str,
    *,
    summary: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Record a committed import hash atomically for idempotent double-import guarding."""
    digest = validate_hex64(archive_manifest_sha256, label="archive_manifest_sha256")
    path = _ledger_path(target_data_root)
    ledger: dict[str, Any] = read_json_safe(path) if path.exists() else {"imports": {}}
    imports = dict(ledger.get("imports") or {})
    if digest in imports:
        return {"action": "noop_already_imported", "archive_manifest_sha256": digest, "entry": imports[digest]}
    entry = {"committed_at": utc_now_iso(), "summary": dict(summary or {})}
    imports[digest] = entry
    write_json_atomic(path, {"imports": imports})
    return {"action": "imported", "archive_manifest_sha256": digest, "entry": entry}


@dataclass(frozen=True)
class ReconciliationSnapshot:
    tenants: int
    projects: int
    missions: int
    audit_reports: int
    spend_total_usd: Decimal
    retention_flags: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "tenants": self.tenants,
            "projects": self.projects,
            "missions": self.missions,
            "audit_reports": self.audit_reports,
            "spend_total_usd": str(self.spend_total_usd.quantize(Decimal("0.00000001"))),
            "retention_flags": dict(self.retention_flags),
        }


def compare_reconciliation_snapshots(
    source: ReconciliationSnapshot,
    target: ReconciliationSnapshot,
) -> dict[str, Any]:
    """Verify exact counts, Decimal spend total, and retention flag parity."""
    mismatches: list[dict[str, Any]] = []
    for field in ("tenants", "projects", "missions", "audit_reports"):
        src_val = getattr(source, field)
        tgt_val = getattr(target, field)
        if src_val != tgt_val:
            mismatches.append({"field": field, "source": src_val, "target": tgt_val})
    src_spend = source.spend_total_usd.quantize(Decimal("0.00000001"))
    tgt_spend = target.spend_total_usd.quantize(Decimal("0.00000001"))
    if src_spend != tgt_spend:
        mismatches.append(
            {"field": "spend_total_usd", "source": str(src_spend), "target": str(tgt_spend)}
        )
    if source.retention_flags != target.retention_flags:
        mismatches.append(
            {
                "field": "retention_flags",
                "source": dict(source.retention_flags),
                "target": dict(target.retention_flags),
            }
        )
    return {"ok": len(mismatches) == 0, "mismatches": mismatches}


def _check_single_chain_event(
    event: Mapping[str, Any], expected_prev: str | None
) -> dict[str, Any] | None:
    digest = str(event.get("event_digest_sha256") or "").strip()
    event_id = str(event.get("event_id") or "")
    project_id = str(event.get("project_id") or "")
    if not digest:
        return {"event_id": event_id, "project_id": project_id, "reason": "missing_event_digest"}
    stored_prev = event.get("prev_event_digest_sha256")
    if str(event.get("event_type") or "") == _CHAIN_PRUNE_ANCHOR_EVENT:
        if expected_prev is not None and stored_prev is not None and stored_prev != expected_prev:
            return {
                "event_id": event_id,
                "project_id": project_id,
                "reason": "prev_digest_mismatch",
            }
        return None
    if stored_prev != expected_prev:
        return {
            "event_id": event_id,
            "project_id": project_id,
            "reason": "prev_digest_mismatch",
            "expected_prev_digest": expected_prev,
            "stored_prev_digest": stored_prev,
        }
    return None


def verify_agent_action_events_chain(events: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Verify per-project ``prev_event_digest_sha256`` linkage on ``agent_action_events``."""
    last_by_project: dict[str, str | None] = {}
    broken: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    checked = 0
    for event in events:
        event_id = str(event.get("event_id") or "")
        project_id = str(event.get("project_id") or "")
        if not event_id or event_id in seen_ids:
            broken.append({"event_id": event_id, "project_id": project_id, "reason": "duplicate_or_empty_id"})
            checked += 1
            continue
        seen_ids.add(event_id)
        issue = _check_single_chain_event(event, last_by_project.get(project_id))
        if issue is not None:
            broken.append(issue)
        last_by_project[project_id] = str(event.get("event_digest_sha256") or "")
        checked += 1
    return {
        "table": "agent_action_events",
        "valid": len(broken) == 0,
        "checked_count": checked,
        "broken_events": broken,
    }


def _row_chain_digest(table_name: str, row: Mapping[str, Any]) -> str:
    canonical = json.dumps(
        {"table": table_name, **{k: str(v) if v is not None else None for k, v in sorted(row.items())}},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def verify_audit_table_continuity(
    table_name: str, rows: Iterable[Mapping[str, Any]]
) -> dict[str, Any]:
    """Verify continuity across ``agent_action_events``, ``mission_audit_reports``, or ``llm_usage_events``."""
    if table_name == "agent_action_events":
        return verify_agent_action_events_chain(rows)
    if table_name not in AUDIT_TABLES:
        raise ReconciliationError(f"unsupported audit table: {table_name!r}")
    prev_id: int | None = None
    broken: list[dict[str, Any]] = []
    rolling = hashlib.sha256(table_name.encode("utf-8"))
    checked = 0
    for row in rows:
        raw_id = row.get("id")
        if isinstance(raw_id, bool) or not isinstance(raw_id, int):
            broken.append({"id": raw_id, "reason": "non_integer_id"})
        elif prev_id is not None and raw_id <= prev_id:
            broken.append({"id": raw_id, "prev_id": prev_id, "reason": "non_monotonic_id"})
        else:
            prev_id = raw_id
        if table_name == "mission_audit_reports" and not str(row.get("audit_id") or "").strip():
            broken.append({"id": raw_id, "reason": "missing_audit_id"})
        if table_name == "llm_usage_events" and row.get("estimated_cost_usd") is not None:
            if Decimal(str(row["estimated_cost_usd"])) < 0:
                broken.append({"id": raw_id, "reason": "negative_cost_usd"})
        rolling.update(_row_chain_digest(table_name, row).encode("ascii"))
        checked += 1
    return {
        "table": table_name,
        "valid": len(broken) == 0,
        "checked_count": checked,
        "terminal_hash": rolling.hexdigest(),
        "broken_events": broken,
    }


def _iter_cursor_batches(cur: Any, batch_size: int = _VERIFY_BATCH_SIZE) -> Any:
    fetchmany = getattr(cur, "fetchmany", None)
    if callable(fetchmany):
        while True:
            batch = fetchmany(batch_size)
            if not batch:
                break
            yield from batch
        return
    yield from (cur.fetchall() or [])


def _verify_pg_table_chain(cur: Any, table_name: str) -> dict[str, Any]:
    if table_name == "agent_action_events":
        cur.execute(
            "SELECT event_id, project_id, event_type, prev_event_digest_sha256, "
            "event_digest_sha256 FROM public.agent_action_events "
            "ORDER BY project_id ASC, created_at ASC, event_id ASC"
        )
        rows = (
            {
                "event_id": r[0],
                "project_id": r[1],
                "event_type": r[2],
                "prev_event_digest_sha256": r[3],
                "event_digest_sha256": r[4],
            }
            for r in _iter_cursor_batches(cur)
        )
        return verify_agent_action_events_chain(rows)
    if table_name == "mission_audit_reports":
        cur.execute(
            "SELECT id, mission_id, audit_id, status, created_at "
            "FROM public.mission_audit_reports ORDER BY id ASC"
        )
        rows = (
            {"id": int(r[0]), "mission_id": r[1], "audit_id": r[2], "status": r[3], "created_at": str(r[4])}
            for r in _iter_cursor_batches(cur)
        )
        return verify_audit_table_continuity(table_name, rows)
    cur.execute(
        "SELECT id, mission_id, estimated_cost_usd, created_at "
        "FROM public.llm_usage_events ORDER BY id ASC"
    )
    rows = (
        {"id": int(r[0]), "mission_id": r[1], "estimated_cost_usd": r[2], "created_at": str(r[3])}
        for r in _iter_cursor_batches(cur)
    )
    return verify_audit_table_continuity(table_name, rows)


def verify_pg_audit_chains(conn: Any) -> dict[str, Any]:
    """Verify hash-chain/continuity across all 3 audit tables on a live PG connection."""
    reports: dict[str, dict[str, Any]] = {}
    with conn.cursor() as cur:
        for table_name in AUDIT_TABLES:
            cur.execute("SELECT to_regclass(%s)", (f"public.{table_name}",))
            reg = cur.fetchone()
            if reg is None or reg[0] is None:
                continue
            reports[table_name] = _verify_pg_table_chain(cur, table_name)
    all_ok = all(r["valid"] for r in reports.values())
    return {"valid": all_ok, "tables": reports}


def check_sequences_past_max_id(sequence_checks: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Verify every sequence's next emitted value is strictly greater than MAX(id)."""
    drifted: list[dict[str, Any]] = []
    checked = 0
    for item in sequence_checks:
        checked += 1
        max_id = item.get("max_id")
        if max_id is None:
            continue
        last_value = int(item.get("last_value") or 0)
        is_called = bool(item.get("is_called", True))
        next_val = last_value + 1 if is_called else last_value
        if next_val <= int(max_id):
            drifted.append(
                {
                    "table": item.get("table"),
                    "column": item.get("column"),
                    "sequence": item.get("sequence"),
                    "max_id": int(max_id),
                    "next_val": next_val,
                }
            )
    return {"valid": len(drifted) == 0, "checked_count": checked, "drifted_sequences": drifted}


def verify_pg_sequences(conn: Any) -> dict[str, Any]:
    """Query PostgreSQL owned sequences and confirm each is strictly past MAX(column)."""
    checks: list[dict[str, Any]] = []
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT tbl.relname, col.attname, seq.relname
            FROM pg_class seq
            JOIN pg_namespace ns ON ns.oid = seq.relnamespace
            JOIN pg_depend dep ON dep.objid = seq.oid AND dep.deptype IN ('a', 'i')
            JOIN pg_class tbl ON tbl.oid = dep.refobjid
            JOIN pg_attribute col ON col.attrelid = tbl.oid AND col.attnum = dep.refobjsubid
            WHERE seq.relkind = 'S' AND ns.nspname = 'public'
            ORDER BY tbl.relname, col.attname
            """
        )
        owned = list(cur.fetchall() or [])
        for tbl_name, col_name, seq_name in owned:
            cur.execute(
                f'SELECT MAX("{col_name}") FROM public."{tbl_name}"'  # noqa: S608  # nosec B608
            )
            max_id = cur.fetchone()[0]
            cur.execute(
                f'SELECT last_value, is_called FROM public."{seq_name}"'  # noqa: S608  # nosec B608
            )
            seq_row = cur.fetchone()
            checks.append(
                {
                    "table": tbl_name,
                    "column": col_name,
                    "sequence": seq_name,
                    "max_id": int(max_id) if max_id is not None else None,
                    "last_value": int(seq_row[0]),
                    "is_called": bool(seq_row[1]),
                }
            )
    return check_sequences_past_max_id(checks)


def evaluate_audit_protections(table_states: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Evaluate V016 REVOKE, V017 row trigger, and V021 BEFORE TRUNCATE trigger state."""
    tables_checked: list[str] = []
    missing_v017: list[str] = []
    missing_v021: list[str] = []
    privilege_issues: list[str] = []
    for state in table_states:
        tbl = str(state.get("table") or "")
        tables_checked.append(tbl)
        if not bool(state.get("v017_trigger_enabled")):
            missing_v017.append(tbl)
        if not bool(state.get("v021_truncate_trigger_enabled")):
            missing_v021.append(tbl)
        for issue in state.get("privilege_issues") or []:
            privilege_issues.append(str(issue))
    valid = not missing_v017 and not missing_v021 and not privilege_issues
    return {
        "valid": valid,
        "tables_checked": tables_checked,
        "triggers_missing_v017": missing_v017,
        "triggers_missing_v021": missing_v021,
        "privilege_issues": privilege_issues,
    }


def _inspect_pg_audit_table(cur: Any, table_name: str) -> dict[str, Any] | None:
    cur.execute(
        "SELECT to_regclass(%s), c.relacl FROM pg_class c "
        "JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'public' AND c.relname = %s",
        (f"public.{table_name}", table_name),
    )
    reg_row = cur.fetchone()
    if reg_row is None or reg_row[0] is None:
        return None
    relacl = reg_row[1]
    v017_ok = _is_trigger_enabled(cur, table_name, f"trg_{table_name}_immutable")
    v021_ok = _is_trigger_enabled(cur, table_name, f"trg_{table_name}_no_truncate")
    priv_issues = _collect_forbidden_privs(cur, table_name, relacl)
    return {
        "table": table_name,
        "v017_trigger_enabled": v017_ok,
        "v021_truncate_trigger_enabled": v021_ok,
        "privilege_issues": priv_issues,
    }


def _is_trigger_enabled(cur: Any, table_name: str, trig_name: str) -> bool:
    cur.execute(
        """
        SELECT t.tgenabled
        FROM pg_trigger t
        JOIN pg_class c ON c.oid = t.tgrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relname = %s AND t.tgname = %s AND NOT t.tgisinternal
        """,
        (table_name, trig_name),
    )
    row = cur.fetchone()
    return bool(row is not None and row[0] != "D")


def _collect_forbidden_privs(cur: Any, table_name: str, relacl: Any) -> list[str]:
    if relacl is None:
        return [f"{table_name}:default_acl_missing_revoke"]
    cur.execute(
        """
        SELECT COALESCE(r.rolname, 'PUBLIC') AS grantee, a.privilege_type
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        CROSS JOIN LATERAL aclexplode(c.relacl) AS a
        LEFT JOIN pg_roles r ON r.oid = a.grantee
        WHERE n.nspname = 'public' AND c.relname = %s
          AND (a.grantee = 0 OR r.rolname = current_user)
          AND a.privilege_type = ANY(%s)
        """,
        (table_name, list(FORBIDDEN_AUDIT_PRIVS)),
    )
    return [f"{table_name}:{priv}:{grantee}" for grantee, priv in (cur.fetchall() or [])]


def verify_pg_audit_protections(conn: Any) -> dict[str, Any]:
    """Verify V016 REVOKE, V017 row triggers, and V021 TRUNCATE triggers on live PG."""
    states: list[dict[str, Any]] = []
    with conn.cursor() as cur:
        for table_name in AUDIT_TABLES:
            info = _inspect_pg_audit_table(cur, table_name)
            if info is not None:
                states.append(info)
    return evaluate_audit_protections(states)


def build_migration_committed_tombstone(
    *,
    installation_id: str,
    v3_terminal_seq: int,
    v3_terminal_hash: str,
    archive_manifest_sha256: str,
    cutover_epoch: int,
    committed_at: str | None = None,
    signing_key: bytes | None = None,
) -> dict[str, Any]:
    """Build a hashed (and optionally HMAC-signed) ``V3_TO_V4_MIGRATION_COMMITTED`` tombstone."""
    validate_opaque_id(installation_id, label="installation_id")
    validate_hex64(v3_terminal_hash, label="v3_terminal_hash")
    validate_hex64(archive_manifest_sha256, label="archive_manifest_sha256")
    if isinstance(v3_terminal_seq, bool) or v3_terminal_seq < 0:
        raise MigrationPolicyError("v3_terminal_seq must be a non-negative integer")
    if isinstance(cutover_epoch, bool) or cutover_epoch < 1:
        raise MigrationPolicyError("cutover_epoch must be >= 1 for committed tombstone")
    payload: dict[str, Any] = {
        "event_type": TOMBSTONE_EVENT_TYPE,
        "installation_id": installation_id,
        "v3_terminal_seq": v3_terminal_seq,
        "v3_terminal_hash": v3_terminal_hash,
        "archive_manifest_sha256": archive_manifest_sha256,
        "cutover_epoch": cutover_epoch,
        "committed_at": committed_at or utc_now_iso(),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    payload["tombstone_sha256"] = hashlib.sha256(canonical).hexdigest()
    if signing_key is not None:
        if len(signing_key) < 16:
            raise MigrationPolicyError("signing_key must be at least 16 bytes")
        payload["signature_hmac_sha256"] = hmac.new(
            signing_key, canonical, hashlib.sha256
        ).hexdigest()
    return payload


def execute_cutover(
    state: MigrationStateRecord,
    *,
    active_pointer_path: Path,
    v4_target: str,
    v3_terminal_seq: int,
    v3_terminal_hash: str,
    reconciliation_ok: bool,
    protections_ok: bool,
    fence_lock_path: Path | None = None,
    workspace_id: str | None = None,
    signing_key: bytes | None = None,
) -> tuple[MigrationStateRecord, dict[str, Any]]:
    """Commit v3->v4 cutover atomically after all reconciliation and protection gates pass."""
    require_application_consistent(state.consistency, purpose="live cutover")
    if not reconciliation_ok:
        raise MigrationPolicyError("cannot commit cutover while reconciliation failed")
    if not protections_ok:
        raise MigrationPolicyError("cannot commit cutover without V016/V017/V021 protections")
    committed = state.transition_to(
        "committed",
        live_cutover=True,
        v3_terminal_seq=v3_terminal_seq,
        v3_terminal_hash=v3_terminal_hash,
    )
    tombstone = build_migration_committed_tombstone(
        installation_id=committed.installation_id,
        v3_terminal_seq=v3_terminal_seq,
        v3_terminal_hash=v3_terminal_hash,
        archive_manifest_sha256=committed.archive_manifest_sha256,
        cutover_epoch=committed.cutover_epoch,
        committed_at=committed.cutover_committed_at,
        signing_key=signing_key,
    )
    write_json_atomic(
        active_pointer_path,
        {
            "active_version": "v4",
            "target": v4_target,
            "cutover_epoch": committed.cutover_epoch,
            "cutover_committed_at": committed.cutover_committed_at,
            "archive_manifest_sha256": committed.archive_manifest_sha256,
        },
    )
    if fence_lock_path is not None:
        lock = WorkspaceFenceLock(
            workspace_id=workspace_id or committed.installation_id,
            owner="v4",
            cutover_epoch=committed.cutover_epoch,
            acquired_at=committed.cutover_committed_at or utc_now_iso(),
            archive_manifest_sha256=committed.archive_manifest_sha256,
        )
        lock.save_atomic(fence_lock_path)
    return committed, tombstone


def execute_rollback(
    state: MigrationStateRecord,
    *,
    active_pointer_path: Path,
    v3_target: str,
    fence_lock_path: Path | None = None,
    workspace_id: str | None = None,
) -> MigrationStateRecord:
    """Abort pre-commit migration and restore v3 active pointer (AUD-40).

    Strictly forbids rollback after ``cutover_committed_at`` is set.
    """
    if state.phase == "committed" or state.cutover_committed_at is not None:
        raise MigrationPolicyError(
            "rollback forbidden after cutover_committed_at "
            f"(committed_at={state.cutover_committed_at})"
        )
    aborted = state.transition_to("aborted")
    write_json_atomic(
        active_pointer_path,
        {
            "active_version": "v3",
            "target": v3_target,
            "cutover_epoch": aborted.cutover_epoch,
            "cutover_committed_at": None,
            "archive_manifest_sha256": aborted.archive_manifest_sha256,
        },
    )
    if fence_lock_path is not None:
        lock = WorkspaceFenceLock(
            workspace_id=workspace_id or aborted.installation_id,
            owner="v3",
            cutover_epoch=aborted.cutover_epoch,
            acquired_at=aborted.updated_at,
            archive_manifest_sha256=aborted.archive_manifest_sha256,
        )
        lock.save_atomic(fence_lock_path)
    return aborted
