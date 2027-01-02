"""CLI for Phase 05 reversible v3-to-v4 state migration.

Defaults to dry-run mode on every mutating subcommand; pass ``--execute`` to
perform live writes. Secrets are NEVER accepted on CLI argv — provide
``MIGRATION_PASSPHRASE`` or ``MIGRATION_KEK_HEX`` via environment variables.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
import uuid
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
ORCH_ROOT = REPO_ROOT / "services" / "orchestrator"
for _path in (str(REPO_ROOT), str(ORCH_ROOT)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from orchestrator.state_migration import (  # noqa: E402
    CURRENT_MAX_SCHEMA_VERSION,
    MigrationError,
    MigrationStateRecord,
    _reject_symlink_chain,
    assert_no_raw_worktree_pointers,
    build_cold_recovery_inventory,
    collect_installation_inventory,
    is_reparse_or_symlink,
    read_json_safe,
    utc_now_iso,
    write_json_atomic,
)
from orchestrator.state_migration_reconcile import (  # noqa: E402
    check_free_disk_space,
    check_import_action,
    decrypt_and_verify_archive_artifact,
    encrypt_archive_artifact,
    execute_cutover,
    execute_rollback,
    record_import_committed,
    verify_archive_manifest,
)

_FORBIDDEN_SECRET_FLAGS: tuple[str, ...] = (
    "--passphrase", "--password", "--kek", "--secret", "--key-hex", "--signing-key", "--token", "--api-key",
)
_HEX64_ANY_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_HEX_SIGNING_RE = re.compile(r"^(?:[0-9a-fA-F]{2}){16,}$")
_DSN_CRED_RE = re.compile(r"(postgres(?:ql)?://)[^@\s/]+@", re.IGNORECASE)
_STREAM_CHUNK = 1024 * 1024


def _load_crypto_env() -> tuple[str | None, bytes | None]:
    raw_passphrase = os.getenv("MIGRATION_PASSPHRASE")
    passphrase: str | None = None
    if raw_passphrase is not None and raw_passphrase != "":
        if not raw_passphrase.strip():
            raise MigrationError("MIGRATION_PASSPHRASE must not be whitespace-only")
        passphrase = raw_passphrase
    raw_kek = os.getenv("MIGRATION_KEK_HEX")
    kek: bytes | None = None
    if raw_kek is not None and raw_kek != "":
        if not _HEX64_ANY_RE.fullmatch(raw_kek):
            raise MigrationError("MIGRATION_KEK_HEX must be exactly 64 hex characters without whitespace")
        kek = bytes.fromhex(raw_kek)
    if passphrase and kek is not None:
        raise MigrationError("set only one of MIGRATION_PASSPHRASE or MIGRATION_KEK_HEX")
    return passphrase, kek


def _load_signing_key_env() -> bytes | None:
    raw = os.getenv("MIGRATION_SIGNING_KEY_HEX")
    if raw is None or raw == "":
        return None
    if not _HEX_SIGNING_RE.fullmatch(raw):
        raise MigrationError("MIGRATION_SIGNING_KEY_HEX must be even-length hex (>= 32 chars) without whitespace")
    return bytes.fromhex(raw)


def _sanitize_error(exc: Exception) -> str:
    return _DSN_CRED_RE.sub(r"\1***@", str(exc))


def _stream_copy_atomic(src: Path, dest: Path) -> str:
    _reject_symlink_chain(src)
    _reject_symlink_chain(dest)
    flags_r = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    src_fd = os.open(src, flags_r)
    digest = hashlib.sha256()
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest.with_name(f".{dest.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    flags_w = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        if not stat.S_ISREG(os.fstat(src_fd).st_mode):
            raise MigrationError(f"export source must be a regular file: {src}")
        dst_fd = os.open(tmp_path, flags_w, 0o600)
        with os.fdopen(src_fd, "rb") as in_fh:
            src_fd = -1
            with os.fdopen(dst_fd, "wb") as out_fh:
                for chunk in iter(lambda: in_fh.read(_STREAM_CHUNK), b""):
                    digest.update(chunk)
                    out_fh.write(chunk)
                out_fh.flush()
                os.fsync(out_fh.fileno())
        if os.name == "posix":
            os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, dest)
    except BaseException:
        if src_fd >= 0:
            os.close(src_fd)
        if tmp_path.exists() or is_reparse_or_symlink(tmp_path):
            tmp_path.unlink(missing_ok=True)
        raise
    return digest.hexdigest()


def _write_output(report: dict[str, Any], output_path: Path | None) -> None:
    if output_path is not None:
        write_json_atomic(output_path, report)


def _cmd_inventory(args: argparse.Namespace) -> dict[str, Any]:
    inventory = collect_installation_inventory(
        installation_id=args.installation_id,
        sandbox_root=args.sandbox_root,
        appdata_dir=args.appdata_dir,
        data_root=args.data_root,
        minio_data_dir=args.minio_data_dir,
        wal_archive_dir=args.wal_archive_dir,
        schema_version=args.schema_version,
        consistency=args.consistency,
        neo4j_strategy=args.neo4j_strategy,
    )
    return {"ok": True, "command": "inventory", "dry_run": not args.execute, "inventory": inventory.to_dict()}


def _cmd_export(args: argparse.Namespace) -> dict[str, Any]:
    if args.workspaces_root is not None:
        assert_no_raw_worktree_pointers(args.workspaces_root)
    if not args.execute:
        return {
            "ok": True,
            "command": "export",
            "dry_run": True,
            "src": str(args.src),
            "dest": str(args.dest),
            "encrypted": bool(args.encrypt),
        }
    if args.encrypt:
        passphrase, kek = _load_crypto_env()
        if not passphrase and kek is None:
            raise MigrationError("MIGRATION_PASSPHRASE or MIGRATION_KEK_HEX required for --encrypt")
        meta = encrypt_archive_artifact(
            args.src,
            args.dest,
            installation_id=args.installation_id,
            backup_ts=utc_now_iso(),
            artifact_name=args.src.name,
            passphrase=passphrase,
            kek=kek,
        )
        return {"ok": True, "command": "export", "dry_run": False, "envelope": meta}
    digest = _stream_copy_atomic(args.src, args.dest)
    return {
        "ok": True,
        "command": "export",
        "dry_run": False,
        "artifact_sha256": digest,
    }


def _cmd_verify(args: argparse.Namespace) -> dict[str, Any]:
    manifest = read_json_safe(args.manifest)
    summary = verify_archive_manifest(
        manifest,
        max_supported_schema=args.max_schema_version,
        require_app_consistent=not args.allow_crash_consistent,
    )
    if args.target_dir is not None:
        summary["disk_check"] = check_free_disk_space(args.target_dir, int(args.required_bytes))
    return {"ok": True, "command": "verify", "dry_run": True, "result": summary}


def _cmd_restore(args: argparse.Namespace) -> dict[str, Any]:
    manifest = read_json_safe(args.manifest)
    verified = verify_archive_manifest(
        manifest,
        max_supported_schema=args.max_schema_version,
        require_app_consistent=not args.allow_crash_consistent,
    )
    manifest_sha = str(verified["archive_manifest_sha256"])
    action = check_import_action(args.target_dir, manifest_sha)
    if action == "noop_already_imported":
        return {"ok": True, "command": "restore", "dry_run": not args.execute, "action": action, "archive_manifest_sha256": manifest_sha}
    required_bytes = int(args.required_bytes)
    if required_bytes < 0:
        raise MigrationError("--required-bytes must be >= 0")
    if required_bytes == 0 and args.encrypted_archive is not None and args.encrypted_archive.is_file():
        required_bytes = int(args.encrypted_archive.stat().st_size)
    check_free_disk_space(args.target_dir, required_bytes)
    if not args.execute:
        return {"ok": True, "command": "restore", "dry_run": True, "action": "would_import", "archive_manifest_sha256": manifest_sha}
    if args.encrypted_archive is None or args.dest is None:
        raise MigrationError("restore --execute requires both --encrypted-archive and --dest")
    passphrase, kek = _load_crypto_env()
    decrypt_and_verify_archive_artifact(
        args.encrypted_archive,
        args.dest,
        expected_sha256=args.expected_sha256,
        passphrase=passphrase,
        kek=kek,
    )
    ledger_result = record_import_committed(args.target_dir, manifest_sha, summary=verified)
    return {"ok": True, "command": "restore", "dry_run": False, **ledger_result}


def _run_live_pg_reconcile(pg_url: str) -> dict[str, Any]:
    import psycopg
    from orchestrator.state_migration import (
        query_live_quiesce_state,
        replay_dsar_erasure_tombstones_pg,
    )
    from orchestrator.state_migration_reconcile import (
        verify_pg_audit_chains,
        verify_pg_audit_protections,
        verify_pg_sequences,
    )

    with psycopg.connect(pg_url, autocommit=False, connect_timeout=10) as conn:
        with conn.cursor() as cur:
            cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        try:
            chains = verify_pg_audit_chains(conn)
            sequences = verify_pg_sequences(conn)
            protections = verify_pg_audit_protections(conn)
            quiesce = query_live_quiesce_state(conn)
            dsar = replay_dsar_erasure_tombstones_pg(conn, dry_run=True)
        finally:
            conn.rollback()
    ok = bool(
        chains["valid"]
        and sequences["valid"]
        and protections["valid"]
        and quiesce.get("quiesced", False)
        and int(dsar.get("resurrections_prevented", 0)) == 0
    )
    return {
        "ok": ok,
        "audit_chains": chains,
        "sequences": sequences,
        "audit_protections": protections,
        "quiesce": quiesce,
        "dsar_replay": dsar,
    }


def _cmd_reconcile(args: argparse.Namespace) -> dict[str, Any]:
    manifest = read_json_safe(args.manifest)
    summary = verify_archive_manifest(
        manifest,
        max_supported_schema=args.max_schema_version,
        require_app_consistent=not args.allow_crash_consistent,
    )
    pg_url = os.getenv("STORAGE_SQL_POSTGRES_URL", "").strip()
    if args.execute:
        if not pg_url:
            raise MigrationError("STORAGE_SQL_POSTGRES_URL is required for reconcile --execute")
        pg_report = _run_live_pg_reconcile(pg_url)
        return {
            "ok": bool(pg_report["ok"]),
            "command": "reconcile",
            "dry_run": False,
            "manifest": summary,
            "postgres_url_configured": True,
            "postgres": pg_report,
        }
    return {
        "ok": True,
        "command": "reconcile",
        "dry_run": True,
        "manifest": summary,
        "postgres_url_configured": bool(pg_url),
    }


def _cmd_cutover(args: argparse.Namespace) -> dict[str, Any]:
    state = MigrationStateRecord.load(args.state_file)
    if not args.execute:
        return {"ok": True, "command": "cutover", "dry_run": True, "current_phase": state.phase, "consistency": state.consistency}
    signing_key = _load_signing_key_env()
    committed, tombstone = execute_cutover(
        state,
        active_pointer_path=args.active_pointer,
        v4_target=args.v4_target,
        v3_terminal_seq=args.v3_terminal_seq,
        v3_terminal_hash=args.v3_terminal_hash,
        reconciliation_ok=bool(args.reconciliation_ok),
        protections_ok=bool(args.protections_ok),
        state_file=args.state_file,
        fence_lock_path=args.fence_lock,
        signing_key=signing_key,
    )
    return {"ok": True, "command": "cutover", "dry_run": False, "state": committed.to_dict(), "tombstone": tombstone}


def _cmd_rollback(args: argparse.Namespace) -> dict[str, Any]:
    state = MigrationStateRecord.load(args.state_file)
    if not args.execute:
        return {"ok": True, "command": "rollback", "dry_run": True, "current_phase": state.phase, "cutover_committed_at": state.cutover_committed_at}
    aborted = execute_rollback(
        state,
        active_pointer_path=args.active_pointer,
        v3_target=args.v3_target,
        state_file=args.state_file,
        fence_lock_path=args.fence_lock,
    )
    return {"ok": True, "command": "rollback", "dry_run": False, "state": aborted.to_dict()}


def _cmd_cold_recover(args: argparse.Namespace) -> dict[str, Any]:
    if args.output is not None:
        _reject_symlink_chain(args.output)
        out_abs = Path(os.path.abspath(os.fspath(args.output.expanduser())))
        ro_abs = Path(os.path.abspath(os.fspath(args.read_only_root.expanduser())))
        if out_abs == ro_abs or out_abs.is_relative_to(ro_abs):
            raise MigrationError("--output must not reside inside --read-only-root")
    report = build_cold_recovery_inventory(
        args.read_only_root,
        installation_id=args.installation_id,
        appdata_dir=args.appdata_dir,
        minio_data_dir=args.minio_data_dir,
        wal_archive_dir=args.wal_archive_dir,
        ambiguous_spend_missions=args.ambiguous_mission,
        in_flight_missions=args.in_flight_mission,
    )
    return {"ok": True, "command": "cold-recover", "dry_run": not args.execute, "recovery": report}


def _add_common_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--execute", action="store_true", default=False)
    parser.add_argument("--output", type=Path, default=None)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Phase 05 reversible v3-to-v4 state migration CLI.")
    sub = parser.add_subparsers(dest="subcommand", required=True)

    p_inv = sub.add_parser("inventory", help="Collect Phase 05.1 installation inventory.")
    p_inv.add_argument("--installation-id", required=True)
    p_inv.add_argument("--sandbox-root", type=Path, default=None)
    p_inv.add_argument("--appdata-dir", type=Path, default=None)
    p_inv.add_argument("--data-root", type=Path, default=None)
    p_inv.add_argument("--minio-data-dir", type=Path, default=None)
    p_inv.add_argument("--wal-archive-dir", type=Path, default=None)
    p_inv.add_argument("--schema-version", type=int, default=CURRENT_MAX_SCHEMA_VERSION)
    p_inv.add_argument("--consistency", choices=("application_consistent", "crash_consistent"), default="crash_consistent")
    p_inv.add_argument("--neo4j-strategy", choices=("dump", "rebuild_from_git"), default="rebuild_from_git")
    _add_common_flags(p_inv)

    p_exp = sub.add_parser("export", help="Export (and optionally encrypt via env key) an archive artifact.")
    p_exp.add_argument("--installation-id", required=True)
    p_exp.add_argument("--src", type=Path, required=True)
    p_exp.add_argument("--dest", type=Path, required=True)
    p_exp.add_argument("--workspaces-root", type=Path, default=None)
    p_exp.add_argument("--encrypt", action="store_true", default=False)
    _add_common_flags(p_exp)

    p_ver = sub.add_parser("verify", help="Verify archive manifest schema range and disk space.")
    p_ver.add_argument("--manifest", type=Path, required=True)
    p_ver.add_argument("--max-schema-version", type=int, default=CURRENT_MAX_SCHEMA_VERSION)
    p_ver.add_argument("--target-dir", type=Path, default=None)
    p_ver.add_argument("--required-bytes", type=int, default=0)
    p_ver.add_argument("--allow-crash-consistent", action="store_true", default=False)
    _add_common_flags(p_ver)

    p_res = sub.add_parser("restore", help="Verify and idempotently restore an archive artifact.")
    p_res.add_argument("--manifest", type=Path, required=True)
    p_res.add_argument("--target-dir", type=Path, required=True)
    p_res.add_argument("--required-bytes", type=int, default=0)
    p_res.add_argument("--max-schema-version", type=int, default=CURRENT_MAX_SCHEMA_VERSION)
    p_res.add_argument("--allow-crash-consistent", action="store_true", default=False)
    p_res.add_argument("--encrypted-archive", type=Path, default=None)
    p_res.add_argument("--dest", type=Path, default=None)
    p_res.add_argument("--expected-sha256", default=None)
    _add_common_flags(p_res)

    p_rec = sub.add_parser("reconcile", help="Run reconciliation checks against a migration manifest.")
    p_rec.add_argument("--manifest", type=Path, required=True)
    p_rec.add_argument("--max-schema-version", type=int, default=CURRENT_MAX_SCHEMA_VERSION)
    p_rec.add_argument("--allow-crash-consistent", action="store_true", default=False)
    _add_common_flags(p_rec)

    p_cut = sub.add_parser("cutover", help="Commit v3->v4 cutover after gates pass.")
    p_cut.add_argument("--state-file", type=Path, required=True)
    p_cut.add_argument("--active-pointer", type=Path, required=True)
    p_cut.add_argument("--v4-target", required=True)
    p_cut.add_argument("--v3-terminal-seq", type=int, required=True)
    p_cut.add_argument("--v3-terminal-hash", required=True)
    p_cut.add_argument("--reconciliation-ok", action="store_true", default=False)
    p_cut.add_argument("--protections-ok", action="store_true", default=False)
    p_cut.add_argument("--fence-lock", type=Path, default=None)
    _add_common_flags(p_cut)

    p_rb = sub.add_parser("rollback", help="Abort pre-commit migration and restore v3 pointer.")
    p_rb.add_argument("--state-file", type=Path, required=True)
    p_rb.add_argument("--active-pointer", type=Path, required=True)
    p_rb.add_argument("--v3-target", required=True)
    p_rb.add_argument("--fence-lock", type=Path, default=None)
    _add_common_flags(p_rb)

    p_cold = sub.add_parser("cold-recover", help="Build crash-consistent GAP-28 cold recovery inventory.")
    p_cold.add_argument("--installation-id", required=True)
    p_cold.add_argument("--read-only-root", type=Path, required=True)
    p_cold.add_argument("--appdata-dir", type=Path, default=None)
    p_cold.add_argument("--minio-data-dir", type=Path, default=None)
    p_cold.add_argument("--wal-archive-dir", type=Path, default=None)
    p_cold.add_argument("--ambiguous-mission", action="append", default=[])
    p_cold.add_argument("--in-flight-mission", action="append", default=[])
    _add_common_flags(p_cold)

    return parser


_DISPATCH = {
    "inventory": _cmd_inventory,
    "export": _cmd_export,
    "verify": _cmd_verify,
    "restore": _cmd_restore,
    "reconcile": _cmd_reconcile,
    "cutover": _cmd_cutover,
    "rollback": _cmd_rollback,
    "cold-recover": _cmd_cold_recover,
}


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    for token in raw_argv:
        flag = token.split("=", 1)[0]
        if flag in _FORBIDDEN_SECRET_FLAGS:
            print(
                json.dumps({"ok": False, "error": f"secrets forbidden on CLI argv ({flag}); use MIGRATION_PASSPHRASE or MIGRATION_KEK_HEX"}),
                file=sys.stderr,
            )
            return 2
    args = build_parser().parse_args(raw_argv)
    try:
        report = _DISPATCH[args.subcommand](args)
        _write_output(report, args.output)
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "command": args.subcommand, "error": _sanitize_error(exc)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
