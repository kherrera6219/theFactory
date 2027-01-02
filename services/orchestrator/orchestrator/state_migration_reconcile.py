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
import math
import os
import shutil
import stat
import time
import uuid
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Literal

from .state_migration import (
    _HEX64_RE,
    CURRENT_MAX_SCHEMA_VERSION,
    ConsistencyLevel,
    MigrationError,
    MigrationFenceError,
    MigrationPolicyError,
    MigrationStateRecord,
    WorkspaceFenceLock,
    _check_non_negative_int,
    _reject_symlink_chain,
    _validate_iso_timestamp,
    is_reparse_or_symlink,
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
    """Compute SHA-256 hex digest of a regular non-symlink file in streaming chunks."""
    _reject_symlink_chain(path)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    digest = hashlib.sha256()
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ReconciliationError(f"expected regular file: {path}")
        with os.fdopen(fd, "rb") as handle:
            fd = -1
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    finally:
        if fd >= 0:
            os.close(fd)
    return digest.hexdigest()


def compute_manifest_sha256(manifest: Mapping[str, Any]) -> str:
    """Compute canonical SHA-256 digest of a backup/migration manifest dict."""
    payload = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _nearest_existing_dir(target_dir: Path) -> Path:
    candidate = Path(os.path.abspath(os.fspath(target_dir.expanduser())))
    while not candidate.exists():
        parent = candidate.parent
        if parent == candidate:
            raise InsufficientDiskSpaceError(f"no existing ancestor directory for {target_dir}")
        candidate = parent
    return candidate if candidate.is_dir() else candidate.parent


def check_free_disk_space(
    target_dir: Path,
    required_bytes: int,
    *,
    multiplier: float = DEFAULT_MIN_FREE_DISK_MULTIPLIER,
    free_bytes_override: int | None = None,
) -> dict[str, Any]:
    """Fail closed when free disk space on target_dir is insufficient."""
    req = _check_non_negative_int(required_bytes, label="required_bytes")
    if isinstance(multiplier, bool) or not isinstance(multiplier, (int, float)):
        raise ReconciliationError("multiplier must be a finite positive number")
    mult = float(multiplier)
    if not math.isfinite(mult) or mult <= 0:
        raise ReconciliationError("multiplier must be a finite positive number")
    raw_needed = req * mult
    if not math.isfinite(raw_needed):
        raise ReconciliationError("required disk space overflows finite bounds")
    needed = math.ceil(raw_needed)
    if free_bytes_override is not None:
        free_bytes = _check_non_negative_int(free_bytes_override, label="free_bytes_override")
    else:
        probe = _nearest_existing_dir(target_dir)
        free_bytes = int(shutil.disk_usage(probe).free)
    ok = free_bytes >= needed
    result = {
        "ok": ok,
        "target_dir": str(target_dir),
        "free_bytes": free_bytes,
        "required_bytes": req,
        "needed_bytes": needed,
        "multiplier": mult,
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
    """Decrypt an envelope-encrypted archive artifact and verify SHA-256 atomically."""
    from shared_runtime import backup_encryption

    if expected_sha256 is not None:
        validate_hex64(expected_sha256, label="expected_sha256")
    _reject_symlink_chain(src)
    _reject_symlink_chain(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_dest = dest.with_name(f".{dest.name}.{os.getpid()}.{uuid.uuid4().hex}.decrypt.tmp")
    try:
        try:
            meta = backup_encryption.decrypt_file_envelope(
                src, tmp_dest, passphrase=passphrase, kek=kek
            )
        except backup_encryption.BackupEnvelopeError as exc:
            raise ArchiveIntegrityError(f"encrypted archive verification failed: {exc}") from exc
        actual_sha = sha256_file(tmp_dest)
        if expected_sha256 is not None and actual_sha != expected_sha256:
            raise ArchiveIntegrityError(
                f"decrypted artifact SHA-256 mismatch: {actual_sha} != {expected_sha256}"
            )
        envelope_sha = str(meta.get("artifact_sha256") or "")
        if envelope_sha and actual_sha != envelope_sha:
            raise ArchiveIntegrityError("decrypted artifact differs from envelope artifact_sha256")
        os.replace(tmp_dest, dest)
    except BaseException:
        if tmp_dest.exists() or is_reparse_or_symlink(tmp_dest):
            tmp_dest.unlink(missing_ok=True)
        raise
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


@contextmanager
def _import_ledger_lock(ledger_path: Path, *, timeout_s: float = 5.0, stale_s: float = 30.0) -> Iterator[None]:
    lock_path = ledger_path.with_name(f"{ledger_path.name}.lock")
    _reject_symlink_chain(lock_path)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout_s
    fd: int | None = None
    while fd is None:
        try:
            fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.write(fd, f"{os.getpid()}\n".encode("ascii"))
            os.close(fd)
        except FileExistsError as exc:
            fd = None
            try:
                age = time.time() - os.lstat(lock_path).st_mtime
            except OSError:
                age = 0.0
            if age >= stale_s:
                lock_path.unlink(missing_ok=True)
                continue
            if time.monotonic() >= deadline:
                raise ReconciliationError(f"timed out acquiring import ledger lock: {lock_path}") from exc
            time.sleep(0.02)
    try:
        yield
    finally:
        lock_path.unlink(missing_ok=True)


def record_import_committed(
    target_data_root: Path,
    archive_manifest_sha256: str,
    *,
    summary: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Record a committed import hash atomically under an exclusive lock file."""
    digest = validate_hex64(archive_manifest_sha256, label="archive_manifest_sha256")
    path = _ledger_path(target_data_root)
    with _import_ledger_lock(path):
        ledger: dict[str, Any] = read_json_safe(path) if path.exists() else {"imports": {}}
        raw_imports = ledger.get("imports")
        if not isinstance(raw_imports, Mapping):
            raise ReconciliationError(f"corrupt import ledger 'imports' field in {path}")
        imports = dict(raw_imports)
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


def _validate_spend_decimal(value: Any, *, label: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (Decimal, int, str)):
        raise ReconciliationError(f"{label} must be a finite non-negative Decimal")
    try:
        dec = value if isinstance(value, Decimal) else Decimal(value)
    except InvalidOperation as exc:
        raise ReconciliationError(f"invalid {label}: {value!r}") from exc
    if not dec.is_finite() or dec < 0:
        raise ReconciliationError(f"{label} must be finite and non-negative")
    return dec.quantize(Decimal("0.00000001"))


def compare_reconciliation_snapshots(
    source: ReconciliationSnapshot,
    target: ReconciliationSnapshot,
) -> dict[str, Any]:
    """Verify exact counts, Decimal spend total, and retention flag parity."""
    mismatches: list[dict[str, Any]] = []
    for field in ("tenants", "projects", "missions", "audit_reports"):
        src_val = _check_non_negative_int(getattr(source, field), label=f"source.{field}")
        tgt_val = _check_non_negative_int(getattr(target, field), label=f"target.{field}")
        if src_val != tgt_val:
            mismatches.append({"field": field, "source": src_val, "target": tgt_val})
    src_spend = _validate_spend_decimal(source.spend_total_usd, label="source.spend_total_usd")
    tgt_spend = _validate_spend_decimal(target.spend_total_usd, label="target.spend_total_usd")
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


_DIGEST_REQUIRED_FIELDS: tuple[str, ...] = (
    "mission_id", "agent_id", "service_name", "event_type", "status", "started_at", "created_at"
)


def _check_single_chain_event(
    event: Mapping[str, Any],
    expected_prev: str | None,
    *,
    require_digest_recompute: bool = False,
) -> dict[str, Any] | None:
    event_id = str(event.get("event_id") or "")
    project_id = str(event.get("project_id") or "")
    raw_digest = event.get("event_digest_sha256")
    if not isinstance(raw_digest, str) or not raw_digest.strip():
        return {"event_id": event_id, "project_id": project_id, "reason": "missing_event_digest"}
    digest = raw_digest.strip()
    if not _HEX64_RE.fullmatch(digest):
        return {"event_id": event_id, "project_id": project_id, "reason": "invalid_event_digest_format"}
    stored_prev = event.get("prev_event_digest_sha256")
    if stored_prev is not None and (not isinstance(stored_prev, str) or not _HEX64_RE.fullmatch(stored_prev)):
        return {"event_id": event_id, "project_id": project_id, "reason": "invalid_prev_digest_format"}
    if str(event.get("event_type") or "") == _CHAIN_PRUNE_ANCHOR_EVENT:
        if stored_prev is None and expected_prev is not None:
            return {"event_id": event_id, "project_id": project_id, "reason": "forged_prune_anchor_after_genesis"}
        if expected_prev is not None and stored_prev != expected_prev:
            return {"event_id": event_id, "project_id": project_id, "reason": "prev_digest_mismatch"}
        return None
    has_full_row = all(field in event and event.get(field) is not None for field in _DIGEST_REQUIRED_FIELDS)
    if require_digest_recompute and not has_full_row:
        return {"event_id": event_id, "project_id": project_id, "reason": "missing_digest_columns"}
    if has_full_row:
        from . import audit_events

        return audit_events._verify_single_event_row(dict(event), expected_prev)
    if stored_prev != expected_prev:
        return {
            "event_id": event_id,
            "project_id": project_id,
            "reason": "prev_digest_mismatch",
            "expected_prev_digest": expected_prev,
            "stored_prev_digest": stored_prev,
        }
    return None


def verify_agent_action_events_chain(
    events: Iterable[Mapping[str, Any]],
    *,
    require_digest_recompute: bool = False,
    expected_terminal_hash: str | None = None,
) -> dict[str, Any]:
    """Verify per-project linkage, 64-hex digests, and SHA-256 recomputation on ``agent_action_events``."""
    if expected_terminal_hash is not None:
        validate_hex64(expected_terminal_hash, label="expected_terminal_hash")
    last_by_project: dict[str, str | None] = {}
    broken: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    rolling = hashlib.sha256(b"agent_action_events")
    checked = 0
    for event in events:
        event_id = str(event.get("event_id") or "")
        project_id = str(event.get("project_id") or "")
        if not event_id or event_id in seen_ids:
            broken.append({"event_id": event_id, "project_id": project_id, "reason": "duplicate_or_empty_id"})
            checked += 1
            continue
        seen_ids.add(event_id)
        issue = _check_single_chain_event(
            event, last_by_project.get(project_id), require_digest_recompute=require_digest_recompute
        )
        if issue is not None:
            broken.append(issue)
        digest = str(event.get("event_digest_sha256") or "")
        last_by_project[project_id] = digest
        rolling.update(f"{project_id}:{event_id}:{digest}".encode("utf-8"))
        checked += 1
    terminal_hash = rolling.hexdigest()
    if expected_terminal_hash is not None and terminal_hash != expected_terminal_hash:
        broken.append({"reason": "terminal_hash_mismatch", "expected": expected_terminal_hash, "actual": terminal_hash})
    return {
        "table": "agent_action_events",
        "valid": len(broken) == 0,
        "checked_count": checked,
        "terminal_hash": terminal_hash,
        "broken_events": broken,
    }


def _row_chain_digest(table_name: str, row: Mapping[str, Any]) -> str:
    canonical = json.dumps(
        {"table": table_name, **{k: str(v) if v is not None else None for k, v in sorted(row.items())}},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _validate_continuity_row(
    table_name: str, row: Mapping[str, Any], prev_id: int | None
) -> tuple[int | None, list[dict[str, Any]]]:
    issues: list[dict[str, Any]] = []
    raw_id = row.get("id")
    if isinstance(raw_id, bool) or not isinstance(raw_id, int):
        issues.append({"id": raw_id, "reason": "non_integer_id"})
    elif prev_id is not None and raw_id <= prev_id:
        issues.append({"id": raw_id, "prev_id": prev_id, "reason": "non_monotonic_id"})
    else:
        prev_id = raw_id
    if table_name == "mission_audit_reports" and not str(row.get("audit_id") or "").strip():
        issues.append({"id": raw_id, "reason": "missing_audit_id"})
    if table_name == "llm_usage_events" and row.get("estimated_cost_usd") is not None:
        try:
            cost = Decimal(str(row["estimated_cost_usd"]))
        except InvalidOperation:
            issues.append({"id": raw_id, "reason": "invalid_cost_usd"})
        else:
            if not cost.is_finite() or cost < 0:
                issues.append({"id": raw_id, "reason": "negative_or_nonfinite_cost_usd"})
    return prev_id, issues


def verify_audit_table_continuity(
    table_name: str,
    rows: Iterable[Mapping[str, Any]],
    *,
    expected_terminal_hash: str | None = None,
) -> dict[str, Any]:
    """Verify continuity across ``agent_action_events``, ``mission_audit_reports``, or ``llm_usage_events``."""
    if table_name == "agent_action_events":
        return verify_agent_action_events_chain(rows, expected_terminal_hash=expected_terminal_hash)
    if table_name not in AUDIT_TABLES:
        raise ReconciliationError(f"unsupported audit table: {table_name!r}")
    if expected_terminal_hash is not None:
        validate_hex64(expected_terminal_hash, label="expected_terminal_hash")
    prev_id: int | None = None
    broken: list[dict[str, Any]] = []
    rolling = hashlib.sha256(table_name.encode("utf-8"))
    checked = 0
    for row in rows:
        prev_id, issues = _validate_continuity_row(table_name, row, prev_id)
        broken.extend(issues)
        rolling.update(_row_chain_digest(table_name, row).encode("ascii"))
        checked += 1
    terminal_hash = rolling.hexdigest()
    if expected_terminal_hash is not None and terminal_hash != expected_terminal_hash:
        broken.append({"reason": "terminal_hash_mismatch", "expected": expected_terminal_hash, "actual": terminal_hash})
    return {
        "table": table_name,
        "valid": len(broken) == 0,
        "checked_count": checked,
        "terminal_hash": terminal_hash,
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


def _verify_pg_table_chain(
    cur: Any, table_name: str, *, expected_terminal_hash: str | None = None
) -> dict[str, Any]:
    if table_name == "agent_action_events":
        from . import storage_agents

        cur.execute(
            "SELECT event_id, project_id, mission_id, agent_id, service_name, event_type, "
            "status, object_type, object_id, tool_name, trace_id, span_id, "
            "correlation_id, parent_event_id, started_at, ended_at, duration_ms, "
            "payload_summary_json, content_sha256, blob_ref, "
            "prev_event_digest_sha256, event_digest_sha256, created_at "
            "FROM public.agent_action_events ORDER BY project_id ASC, created_at ASC, event_id ASC"
        )
        rows = (storage_agents._row_to_agent_action_event(r) for r in _iter_cursor_batches(cur))
        return verify_agent_action_events_chain(
            rows, require_digest_recompute=True, expected_terminal_hash=expected_terminal_hash
        )
    if table_name == "mission_audit_reports":
        cur.execute(
            "SELECT id, mission_id, audit_id, status, report_json, created_at "
            "FROM public.mission_audit_reports ORDER BY id ASC"
        )
        rows = (
            {
                "id": int(r[0]), "mission_id": r[1], "audit_id": r[2], "status": r[3],
                "report_json": json.dumps(r[4], sort_keys=True, separators=(",", ":")) if isinstance(r[4], Mapping) else r[4],
                "created_at": str(r[5]),
            }
            for r in _iter_cursor_batches(cur)
        )
        return verify_audit_table_continuity(table_name, rows, expected_terminal_hash=expected_terminal_hash)
    cur.execute(
        "SELECT id, mission_id, agent_id, provider, model, input_tokens, output_tokens, "
        "total_tokens, estimated_cost_usd, pricing_known, call_succeeded, routing_source, created_at "
        "FROM public.llm_usage_events ORDER BY id ASC"
    )
    rows = (
        {
            "id": int(r[0]), "mission_id": r[1], "agent_id": r[2], "provider": r[3], "model": r[4],
            "input_tokens": r[5], "output_tokens": r[6], "total_tokens": r[7],
            "estimated_cost_usd": r[8], "pricing_known": r[9], "call_succeeded": r[10],
            "routing_source": r[11], "created_at": str(r[12]),
        }
        for r in _iter_cursor_batches(cur)
    )
    return verify_audit_table_continuity(table_name, rows, expected_terminal_hash=expected_terminal_hash)


def verify_pg_audit_chains(
    conn: Any,
    *,
    expected_terminal_hashes: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Verify hash-chain/continuity across all 3 required audit tables on a live PG connection."""
    reports: dict[str, dict[str, Any]] = {}
    missing_tables: list[str] = []
    with conn.cursor() as cur:
        for table_name in AUDIT_TABLES:
            cur.execute("SELECT to_regclass(%s)", (f"public.{table_name}",))
            reg = cur.fetchone()
            if reg is None or reg[0] is None:
                missing_tables.append(table_name)
                continue
            exp_hash = expected_terminal_hashes.get(table_name) if expected_terminal_hashes else None
            reports[table_name] = _verify_pg_table_chain(cur, table_name, expected_terminal_hash=exp_hash)
    all_ok = (not missing_tables) and all(r["valid"] for r in reports.values())
    return {"valid": all_ok, "tables": reports, "missing_tables": missing_tables}


def check_sequences_past_max_id(sequence_checks: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Verify every sequence's next emitted value clears the column extremum."""
    drifted: list[dict[str, Any]] = []
    checked = 0
    for item in sequence_checks:
        checked += 1
        increment_by = int(item.get("increment_by", 1))
        if increment_by == 0:
            drifted.append({"table": item.get("table"), "sequence": item.get("sequence"), "reason": "zero_increment"})
            continue
        last_value = int(item.get("last_value") or 0)
        is_called = bool(item.get("is_called", True))
        next_val = last_value + increment_by if is_called else last_value
        if increment_by > 0:
            max_id = item.get("max_id")
            if max_id is not None and next_val <= int(max_id):
                drifted.append({
                    "table": item.get("table"), "column": item.get("column"),
                    "sequence": item.get("sequence"), "max_id": int(max_id), "next_val": next_val,
                })
        else:
            min_id = item.get("min_id")
            if min_id is not None and next_val >= int(min_id):
                drifted.append({
                    "table": item.get("table"), "column": item.get("column"),
                    "sequence": item.get("sequence"), "min_id": int(min_id), "next_val": next_val,
                })
    return {"valid": len(drifted) == 0, "checked_count": checked, "drifted_sequences": drifted}


def verify_pg_sequences(conn: Any) -> dict[str, Any]:
    """Query PostgreSQL owned sequences safely using quoted identifiers."""
    from psycopg import sql

    checks: list[dict[str, Any]] = []
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT tbl_ns.nspname, tbl.relname, col.attname, ns.nspname, seq.relname, pseq.seqincrement
            FROM pg_class seq
            JOIN pg_namespace ns ON ns.oid = seq.relnamespace
            JOIN pg_sequence pseq ON pseq.seqrelid = seq.oid
            JOIN pg_depend dep ON dep.objid = seq.oid AND dep.deptype IN ('a', 'i')
            JOIN pg_class tbl ON tbl.oid = dep.refobjid
            JOIN pg_namespace tbl_ns ON tbl_ns.oid = tbl.relnamespace
            JOIN pg_attribute col ON col.attrelid = tbl.oid AND col.attnum = dep.refobjsubid
            WHERE seq.relkind = 'S' AND ns.nspname = 'public'
            ORDER BY tbl_ns.nspname, tbl.relname, col.attname
            """
        )
        owned = list(cur.fetchall() or [])
        for tbl_ns, tbl_name, col_name, seq_ns, seq_name, inc in owned:
            increment_by = int(inc)
            agg_sql = sql.SQL("SELECT MIN({}), MAX({}) FROM {}").format(
                sql.Identifier(col_name), sql.Identifier(col_name), sql.Identifier(tbl_ns, tbl_name)
            )
            cur.execute(agg_sql)
            min_id, max_id = cur.fetchone()
            cur.execute(sql.SQL("SELECT last_value, is_called FROM {}").format(sql.Identifier(seq_ns, seq_name)))
            seq_row = cur.fetchone()
            checks.append({
                "table": f"{tbl_ns}.{tbl_name}", "column": col_name, "sequence": f"{seq_ns}.{seq_name}",
                "min_id": int(min_id) if min_id is not None else None,
                "max_id": int(max_id) if max_id is not None else None,
                "last_value": int(seq_row[0]), "is_called": bool(seq_row[1]), "increment_by": increment_by,
            })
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
    v017_ok = _is_trigger_enabled(cur, table_name, f"trg_{table_name}_immutable", "enforce_audit_immutability")
    v021_ok = _is_trigger_enabled(cur, table_name, f"trg_{table_name}_no_truncate", "enforce_audit_no_truncate")
    priv_issues = _collect_forbidden_privs(cur, table_name, relacl)
    return {
        "table": table_name,
        "v017_trigger_enabled": v017_ok,
        "v021_truncate_trigger_enabled": v021_ok,
        "privilege_issues": priv_issues,
    }


def _is_trigger_enabled(cur: Any, table_name: str, trig_name: str, func_name: str) -> bool:
    cur.execute(
        """
        SELECT t.tgenabled, pn.nspname, p.proname
        FROM pg_trigger t
        JOIN pg_class c ON c.oid = t.tgrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_proc p ON p.oid = t.tgfoid
        JOIN pg_namespace pn ON pn.oid = p.pronamespace
        WHERE n.nspname = 'public' AND c.relname = %s AND t.tgname = %s AND NOT t.tgisinternal
        """,
        (table_name, trig_name),
    )
    row = cur.fetchone()
    return bool(row is not None and row[0] in ("O", "A") and row[1] == "public" and row[2] == func_name)


def _collect_forbidden_privs(cur: Any, table_name: str, relacl: Any) -> list[str]:
    issues: list[str] = []
    if relacl is None:
        issues.append(f"{table_name}:default_acl_missing_revoke")
    else:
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
        for grantee, priv in (cur.fetchall() or []):
            issues.append(f"{table_name}:{priv}:{grantee}")
    for priv in FORBIDDEN_AUDIT_PRIVS:
        cur.execute("SELECT has_table_privilege(current_user, %s, %s)", (f"public.{table_name}", priv))
        row = cur.fetchone()
        if row and bool(row[0]):
            tag = f"{table_name}:{priv}:effective"
            if tag not in issues:
                issues.append(tag)
    return issues


def verify_pg_audit_protections(conn: Any) -> dict[str, Any]:
    """Verify V016 REVOKE, V017 row triggers, and V021 TRUNCATE triggers on all required audit tables."""
    states: list[dict[str, Any]] = []
    missing_tables: list[str] = []
    with conn.cursor() as cur:
        for table_name in AUDIT_TABLES:
            info = _inspect_pg_audit_table(cur, table_name)
            if info is None:
                missing_tables.append(table_name)
            else:
                states.append(info)
    result = evaluate_audit_protections(states)
    result["missing_tables"] = missing_tables
    if missing_tables:
        result["valid"] = False
    return result


def build_migration_committed_tombstone(
    *,
    installation_id: str,
    v3_terminal_seq: int,
    v3_terminal_hash: str,
    archive_manifest_sha256: str,
    cutover_epoch: int,
    committed_at: str | None = None,
    signing_key: bytes | bytearray | None = None,
) -> dict[str, Any]:
    """Build a hashed (and optionally HMAC-signed) ``V3_TO_V4_MIGRATION_COMMITTED`` tombstone."""
    validate_opaque_id(installation_id, label="installation_id")
    validate_hex64(v3_terminal_hash, label="v3_terminal_hash")
    validate_hex64(archive_manifest_sha256, label="archive_manifest_sha256")
    seq = _check_non_negative_int(v3_terminal_seq, label="v3_terminal_seq")
    if isinstance(cutover_epoch, bool) or not isinstance(cutover_epoch, int) or cutover_epoch < 1:
        raise MigrationPolicyError("cutover_epoch must be an integer >= 1 for committed tombstone")
    ts = utc_now_iso() if committed_at is None else _validate_iso_timestamp(committed_at, label="committed_at")
    payload: dict[str, Any] = {
        "event_type": TOMBSTONE_EVENT_TYPE,
        "installation_id": installation_id,
        "v3_terminal_seq": seq,
        "v3_terminal_hash": v3_terminal_hash,
        "archive_manifest_sha256": archive_manifest_sha256,
        "cutover_epoch": cutover_epoch,
        "committed_at": ts,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    payload["tombstone_sha256"] = hashlib.sha256(canonical).hexdigest()
    if signing_key is not None:
        if not isinstance(signing_key, (bytes, bytearray)) or len(signing_key) < 16:
            raise MigrationPolicyError("signing_key must be bytes/bytearray of at least 16 bytes")
        payload["signature_hmac_sha256"] = hmac.new(
            bytes(signing_key), canonical, hashlib.sha256
        ).hexdigest()
    return payload


def _guard_fence_epoch_monotonic(fence_lock_path: Path, next_epoch: int, *, strict_advance: bool) -> None:
    if not fence_lock_path.exists():
        return
    existing = WorkspaceFenceLock.load(fence_lock_path)
    if strict_advance and existing.cutover_epoch >= next_epoch:
        raise MigrationFenceError(
            f"refusing fence epoch downgrade/reuse: existing={existing.cutover_epoch} >= next={next_epoch}"
        )
    if not strict_advance and existing.cutover_epoch > next_epoch:
        raise MigrationFenceError(
            f"refusing fence epoch downgrade: existing={existing.cutover_epoch} > next={next_epoch}"
        )


def execute_cutover(
    state: MigrationStateRecord,
    *,
    active_pointer_path: Path,
    v4_target: str,
    v3_terminal_seq: int,
    v3_terminal_hash: str,
    reconciliation_ok: bool,
    protections_ok: bool,
    state_file: Path | None = None,
    fence_lock_path: Path | None = None,
    workspace_id: str | None = None,
    signing_key: bytes | bytearray | None = None,
) -> tuple[MigrationStateRecord, dict[str, Any]]:
    """Commit v3->v4 cutover in AUD-40 safe order: state_file -> fence_lock -> active_pointer."""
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
    if fence_lock_path is not None:
        _guard_fence_epoch_monotonic(fence_lock_path, committed.cutover_epoch, strict_advance=True)
    if state_file is not None:
        committed.save_atomic(state_file)
    if fence_lock_path is not None:
        lock = WorkspaceFenceLock(
            workspace_id=workspace_id or committed.installation_id,
            owner="v4",
            cutover_epoch=committed.cutover_epoch,
            acquired_at=committed.cutover_committed_at or utc_now_iso(),
            archive_manifest_sha256=committed.archive_manifest_sha256,
        )
        lock.save_atomic(fence_lock_path)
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
    return committed, tombstone


def execute_rollback(
    state: MigrationStateRecord,
    *,
    active_pointer_path: Path,
    v3_target: str,
    state_file: Path | None = None,
    fence_lock_path: Path | None = None,
    workspace_id: str | None = None,
) -> MigrationStateRecord:
    """Abort pre-commit migration and restore v3 pointer in safe order (AUD-40).

    Strictly forbids rollback after ``cutover_committed_at`` is set.
    """
    if state.phase == "committed" or state.cutover_committed_at is not None:
        raise MigrationPolicyError(
            "rollback forbidden after cutover_committed_at "
            f"(committed_at={state.cutover_committed_at})"
        )
    aborted = state.transition_to("aborted")
    if fence_lock_path is not None:
        _guard_fence_epoch_monotonic(fence_lock_path, aborted.cutover_epoch, strict_advance=False)
    if state_file is not None:
        aborted.save_atomic(state_file)
    if fence_lock_path is not None:
        lock = WorkspaceFenceLock(
            workspace_id=workspace_id or aborted.installation_id,
            owner="v3",
            cutover_epoch=aborted.cutover_epoch,
            acquired_at=aborted.updated_at,
            archive_manifest_sha256=aborted.archive_manifest_sha256,
        )
        lock.save_atomic(fence_lock_path)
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
    return aborted
