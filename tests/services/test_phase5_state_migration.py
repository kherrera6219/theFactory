"""Phase 05 reversible v3-to-v4 state migration tests.

Covers all Phase 05 offline rehearsals (empty, standard, large, interrupted/resumed,
tampered archive, newer-schema rejection, insufficient disk, crash_consistent
rejection + cold recovery, ambiguous spend quiesce block, idempotent double-import,
pre/post-cutover_committed_at rollback, DSAR erasure tombstone replay, stale v3
workspace fence rejection, Git worktree pointer refusal, hash-chain break detection,
sequence drift, V016/V017/V021 protections, CLI dry-run smoke) plus live PG16
rehearsal tests gated on ``STORAGE_SQL_POSTGRES_URL``.
"""

from __future__ import annotations

import hashlib
import hmac
import importlib.util
import json
import os
import secrets
import subprocess
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
ORCH_ROOT = REPO_ROOT / "services" / "orchestrator"
for _p in (str(REPO_ROOT), str(ORCH_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from orchestrator.state_migration import (
    CURRENT_MAX_SCHEMA_VERSION,
    MIGRATION_STATE_SCHEMA_VERSION,
    PILLAR_V018_V022_TABLES,
    MigrationFenceError,
    MigrationPolicyError,
    MigrationQuiesceError,
    MigrationStateRecord,
    MigrationWorktreeSafetyError,
    WorkspaceFenceLock,
    assert_no_raw_worktree_pointers,
    build_cold_recovery_inventory,
    check_fence_allows_write,
    collect_installation_inventory,
    detect_worktree_git_pointers,
    evaluate_quiesce_barrier,
    extract_dsar_erasure_tombstones,
    query_live_quiesce_state,
    rematerialize_worktree_plan,
    replay_dsar_erasure_tombstones,
    replay_dsar_erasure_tombstones_pg,
    utc_now_iso,
)
from orchestrator.state_migration_reconcile import (
    ArchiveIntegrityError,
    InsufficientDiskSpaceError,
    ReconciliationSnapshot,
    SchemaRangeError,
    build_migration_committed_tombstone,
    check_free_disk_space,
    check_import_action,
    check_sequences_past_max_id,
    compare_reconciliation_snapshots,
    compute_manifest_sha256,
    decrypt_and_verify_archive_artifact,
    encrypt_archive_artifact,
    evaluate_audit_protections,
    execute_cutover,
    execute_rollback,
    record_import_committed,
    verify_agent_action_events_chain,
    verify_archive_manifest,
    verify_audit_table_continuity,
    verify_pg_audit_chains,
    verify_pg_audit_protections,
    verify_pg_sequences,
    verify_schema_version_range,
)

from scripts import migrate_v3_to_v4 as migrate_cli

_HASH_A = "a" * 64
_HASH_B = "b" * 64
_HASH_C = "c" * 64


def _make_state(
    *,
    phase: str = "reconciling",
    consistency: str = "application_consistent",
    cutover_epoch: int = 1,
    cutover_committed_at: str | None = None,
) -> MigrationStateRecord:
    return MigrationStateRecord(
        schema_version=MIGRATION_STATE_SCHEMA_VERSION,
        installation_id="inst-test-001",
        phase=phase,  # type: ignore[arg-type]
        consistency=consistency,  # type: ignore[arg-type]
        archive_manifest_sha256=_HASH_A,
        cutover_epoch=cutover_epoch,
        cutover_committed_at=cutover_committed_at,
        v3_terminal_seq=None,
        v3_terminal_hash=None,
        updated_at="2026-01-01T00:00:00Z",
    )


def _has_backup_encryption() -> bool:
    return importlib.util.find_spec("shared_runtime.backup_encryption") is not None


def _base_manifest(**overrides: Any) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "installation_id": "inst-test-001",
        "schema_version": CURRENT_MAX_SCHEMA_VERSION,
        "consistency": "application_consistent",
        "created_at": "2026-01-01T00:00:00Z",
    }
    doc.update(overrides)
    return doc


# ---------------------------------------------------------------------------
# 1. Empty, standard, and large installation inventory + reconciliation
# ---------------------------------------------------------------------------


def test_empty_installation_inventory_and_reconciliation() -> None:
    inv = collect_installation_inventory(installation_id="inst-empty", detected_tables=[])
    assert inv.schema_version == CURRENT_MAX_SCHEMA_VERSION
    assert all(not present for present in inv.pillar_tables.values())
    assert len(inv.pillar_tables) == len(PILLAR_V018_V022_TABLES) == 12
    assert inv.git_stores.bare_mirrors == ()
    assert inv.neo4j_strategy == "rebuild_from_git"

    empty = ReconciliationSnapshot(0, 0, 0, 0, Decimal("0.00000000"), {})
    assert compare_reconciliation_snapshots(empty, empty)["ok"] is True


def test_standard_installation_inventory_detects_pillars_appdata_and_undeclared(
    tmp_path: Path,
) -> None:
    sandbox = tmp_path / "sandbox"
    (sandbox / "repo-mirrors" / "alpha.git").mkdir(parents=True)
    (sandbox / "workspaces" / "ws-1").mkdir(parents=True)
    appdata = tmp_path / "appdata"
    (appdata / "vault").mkdir(parents=True)
    (appdata / "vault" / "vault.json").write_text("{}", encoding="utf-8")
    (appdata / "vault" / "vault-admin-key.dpapi").write_bytes(b"dpapi-blob")
    (appdata / "backend.env").write_text("FOO=bar\n", encoding="utf-8")
    (appdata / "embedded-port.json").write_text('{"port": 8000}', encoding="utf-8")
    (appdata / "bound-repos.json").write_text("[]", encoding="utf-8")

    data_root = tmp_path / "data"
    (data_root / "minio-data").mkdir(parents=True)
    (data_root / "postgres-wal-archive").mkdir(parents=True)

    inv = collect_installation_inventory(
        installation_id="inst-std",
        sandbox_root=sandbox,
        appdata_dir=appdata,
        data_root=data_root,
        detected_tables=PILLAR_V018_V022_TABLES,
        consistency="application_consistent",
        neo4j_strategy="dump",
    )
    assert all(inv.pillar_tables.values())
    assert inv.git_stores.bare_mirrors == ("alpha.git",)
    assert inv.git_stores.workspaces == ("ws-1",)
    assert inv.neo4j_strategy == "dump"
    assert inv.undeclared_stores["minio-data"] is not None
    assert inv.undeclared_stores["postgres-wal-archive"] is not None

    by_rel = {a.rel_path: a for a in inv.host_state_artifacts}
    assert by_rel["vault/vault-admin-key.dpapi"].same_user_dpapi_only is True
    assert by_rel["vault/vault-admin-key.dpapi"].exists is True
    assert by_rel["bound-repos.json"].exists is True
    assert by_rel["backend.env"].exists is True
    assert by_rel["embedded-port.json"].exists is True
    assert by_rel["vault/vault.json"].exists is True


def test_large_reconciliation_and_audit_chain_rehearsal() -> None:
    events: list[dict[str, Any]] = []
    prev: str | None = None
    for idx in range(500):
        digest = hashlib.sha256(f"{prev}:{idx}".encode()).hexdigest()
        events.append(
            {
                "event_id": f"evt-{idx:05d}",
                "project_id": "proj-large",
                "event_type": "STEP",
                "prev_event_digest_sha256": prev,
                "event_digest_sha256": digest,
            }
        )
        prev = digest
    assert verify_agent_action_events_chain(events)["valid"] is True
    assert verify_agent_action_events_chain(events)["checked_count"] == 500

    src = ReconciliationSnapshot(12, 40, 500, 1200, Decimal("1234.56789012"), {"tier3": True})
    tgt = ReconciliationSnapshot(12, 40, 500, 1200, Decimal("1234.56789012"), {"tier3": True})
    assert compare_reconciliation_snapshots(src, tgt)["ok"] is True

    drifted = ReconciliationSnapshot(12, 40, 499, 1200, Decimal("1234.56789010"), {"tier3": True})
    diff = compare_reconciliation_snapshots(src, drifted)
    assert diff["ok"] is False
    assert {m["field"] for m in diff["mismatches"]} == {"missions", "spend_total_usd"}


# ---------------------------------------------------------------------------
# 2. State machine, interrupted/resumed, crash_consistent, and AUD-40 rollback
# ---------------------------------------------------------------------------


def test_migration_state_interrupted_and_resumed_atomic(tmp_path: Path) -> None:
    state_path = tmp_path / "migration_state.json"
    state = _make_state(phase="inventoried", cutover_epoch=0)
    state.save_atomic(state_path)

    for next_phase in ("exported", "verified", "restoring", "reconciling"):
        reloaded = MigrationStateRecord.load(state_path)
        state = reloaded.transition_to(next_phase)  # type: ignore[arg-type]
        state.save_atomic(state_path)

    committed = state.transition_to(
        "committed",
        live_cutover=True,
        v3_terminal_seq=42,
        v3_terminal_hash=_HASH_B,
    )
    committed.save_atomic(state_path)

    final_loaded = MigrationStateRecord.load(state_path)
    assert final_loaded.phase == "committed"
    assert final_loaded.cutover_epoch == 1
    assert final_loaded.cutover_committed_at is not None

    # Validate full JSON Schema Draft 2020-12 compatibility if contract exists.
    schema_path = REPO_ROOT / "contracts" / "runtime" / "v1" / "migration-state.schema.json"
    if schema_path.exists():
        import jsonschema

        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        jsonschema.validate(instance=final_loaded.to_dict(), schema=schema)
        jsonschema.validate(instance=_make_state(phase="reconciling").to_dict(), schema=schema)

    # Reject invalid skip & transition out of committed.
    with pytest.raises(MigrationPolicyError):
        _make_state(phase="inventoried").transition_to("restoring")
    with pytest.raises(MigrationPolicyError):
        final_loaded.transition_to("aborted")


def test_crash_consistent_cutover_rejected_and_cold_recovery_mode(tmp_path: Path) -> None:
    state = _make_state(phase="reconciling", consistency="crash_consistent")
    pointer = tmp_path / "active.json"
    with pytest.raises(MigrationPolicyError):
        execute_cutover(
            state,
            active_pointer_path=pointer,
            v4_target="/v4",
            v3_terminal_seq=10,
            v3_terminal_hash=_HASH_B,
            reconciliation_ok=True,
            protections_ok=True,
        )
    assert not pointer.exists()

    ro_root = tmp_path / "surviving"
    ro_root.mkdir()
    vhdx = ro_root / "ext4.vhdx"
    vhdx.write_bytes(b"read-only-image")
    before_bytes = vhdx.read_bytes()

    recovery = build_cold_recovery_inventory(
        ro_root,
        installation_id="inst-cold",
        ambiguous_spend_missions=["m-amb-1"],
        in_flight_missions=["m-fly-2"],
    )
    assert recovery["consistency"] == "crash_consistent"
    assert recovery["source_read_only"] is True
    assert recovery["intake_enabled"] is False
    assert recovery["live_cutover_allowed"] is False
    assert recovery["requires_operator_review"] is True
    assert recovery["ambiguous_spend_missions"] == ["m-amb-1"]
    assert recovery["in_flight_missions"] == ["m-fly-2"]
    assert "vhdx_images_detected_read_only_do_not_mutate" in recovery["review_flags"]
    assert vhdx.read_bytes() == before_bytes


def test_pre_and_post_cutover_committed_at_rollback_aud40(tmp_path: Path) -> None:
    pointer = tmp_path / "active.json"
    fence = tmp_path / "fence.json"

    pre_state = _make_state(phase="reconciling", cutover_epoch=1)
    aborted = execute_rollback(
        pre_state,
        active_pointer_path=pointer,
        v3_target="/v3-data",
        fence_lock_path=fence,
    )
    assert aborted.phase == "aborted"
    assert json.loads(pointer.read_text(encoding="utf-8"))["active_version"] == "v3"
    assert WorkspaceFenceLock.load(fence).owner == "v3"

    committed, tombstone = execute_cutover(
        pre_state,
        active_pointer_path=pointer,
        v4_target="/v4-data",
        v3_terminal_seq=99,
        v3_terminal_hash=_HASH_B,
        reconciliation_ok=True,
        protections_ok=True,
        fence_lock_path=fence,
        signing_key=b"test-signing-key-32-bytes-length",
    )
    assert committed.phase == "committed"
    assert committed.cutover_committed_at is not None
    assert tombstone["event_type"] == "V3_TO_V4_MIGRATION_COMMITTED"
    assert "signature_hmac_sha256" in tombstone
    # Verify HMAC signature matches canonical payload.
    unsigned = {k: v for k, v in tombstone.items() if k not in {"tombstone_sha256", "signature_hmac_sha256"}}
    canonical = json.dumps(unsigned, sort_keys=True, separators=(",", ":")).encode("utf-8")
    assert tombstone["tombstone_sha256"] == hashlib.sha256(canonical).hexdigest()
    assert tombstone["signature_hmac_sha256"] == hmac.new(
        b"test-signing-key-32-bytes-length", canonical, hashlib.sha256
    ).hexdigest()

    standalone = build_migration_committed_tombstone(
        installation_id="inst-test-001",
        v3_terminal_seq=99,
        v3_terminal_hash=_HASH_B,
        archive_manifest_sha256=_HASH_A,
        cutover_epoch=2,
        committed_at=committed.cutover_committed_at,
        signing_key=b"test-signing-key-32-bytes-length",
    )
    assert standalone["tombstone_sha256"] == tombstone["tombstone_sha256"]
    assert standalone["signature_hmac_sha256"] == tombstone["signature_hmac_sha256"]

    # Post-commit rollback MUST fail closed (AUD-40).
    with pytest.raises(MigrationPolicyError, match="cutover_committed_at"):
        execute_rollback(committed, active_pointer_path=pointer, v3_target="/v3-data")


# ---------------------------------------------------------------------------
# 3. Quiesce, idempotency, disk space, schema range, crypto tamper, fencing
# ---------------------------------------------------------------------------


def test_quiesce_barrier_blocks_ambiguous_spend_and_unquiesced() -> None:
    ok_report = evaluate_quiesce_barrier(
        nightshift_paused=True,
        workers_drained=True,
        ambiguous_spend_reservations=0,
        snapshot_epoch=7,
        pg_lsn="0/1A2B3C",
    )
    assert ok_report.quiesced is True
    assert ok_report.consistency == "application_consistent"

    with pytest.raises(MigrationQuiesceError, match="ambiguous_spend_reservations"):
        evaluate_quiesce_barrier(
            nightshift_paused=True,
            workers_drained=True,
            ambiguous_spend_reservations=2,
            snapshot_epoch=7,
            pg_lsn="0/1A2B3C",
        )

    crash_report = evaluate_quiesce_barrier(
        nightshift_paused=False,
        workers_drained=True,
        ambiguous_spend_reservations=0,
        require_quiesced=False,
    )
    assert crash_report.quiesced is False
    assert crash_report.consistency == "crash_consistent"


def test_schema_range_disk_space_and_idempotent_double_import(tmp_path: Path) -> None:
    verify_schema_version_range(CURRENT_MAX_SCHEMA_VERSION)
    with pytest.raises(SchemaRangeError):
        verify_schema_version_range(CURRENT_MAX_SCHEMA_VERSION + 1)
    with pytest.raises(SchemaRangeError):
        verify_schema_version_range(0)

    check_free_disk_space(tmp_path, 1000, free_bytes_override=2500)
    with pytest.raises(InsufficientDiskSpaceError):
        check_free_disk_space(tmp_path, 1000, free_bytes_override=1500)

    manifest = _base_manifest()
    verified = verify_archive_manifest(manifest)
    digest = verified["archive_manifest_sha256"]
    assert digest == compute_manifest_sha256(manifest)

    assert check_import_action(tmp_path, digest) == "proceed"
    first = record_import_committed(tmp_path, digest, summary={"missions": 3})
    assert first["action"] == "imported"
    assert check_import_action(tmp_path, digest) == "noop_already_imported"
    second = record_import_committed(tmp_path, digest, summary={"missions": 3})
    assert second["action"] == "noop_already_imported"


def test_encrypted_archive_roundtrip_and_tamper_detection(tmp_path: Path) -> None:
    if not _has_backup_encryption():
        pytest.skip("shared_runtime.backup_encryption not yet installed on branch")
    src = tmp_path / "dump.sql"
    payload = b"-- large rehearsal payload\n" * 8000
    src.write_bytes(payload)
    enc = tmp_path / "dump.sql.enc"
    out = tmp_path / "restored.sql"
    kek = secrets.token_bytes(32)

    meta = encrypt_archive_artifact(
        src,
        enc,
        installation_id="inst-test-001",
        backup_ts=utc_now_iso(),
        artifact_name="dump.sql",
        kek=kek,
    )
    res = decrypt_and_verify_archive_artifact(
        enc, out, expected_sha256=meta["artifact_sha256"], kek=kek
    )
    assert out.read_bytes() == payload
    assert res["verified_plaintext_sha256"] == meta["artifact_sha256"]

    # Tamper ciphertext and confirm fail-closed rejection with no partial output.
    tampered = tmp_path / "tampered.enc"
    raw = bytearray(enc.read_bytes())
    raw[-1] ^= 0xFF
    tampered.write_bytes(bytes(raw))
    bad_out = tmp_path / "bad.sql"
    with pytest.raises(ArchiveIntegrityError):
        decrypt_and_verify_archive_artifact(tampered, bad_out, kek=kek)
    assert not bad_out.exists()


def test_dsar_erasure_replay_fence_lock_and_git_worktree_safety(tmp_path: Path) -> None:
    events = [
        {"event_id": "e1", "event_type": "STEP", "mission_id": "m-keep"},
        {"event_id": "e2", "event_type": "DSAR_MISSION_ERASED", "mission_id": "m-gone", "created_at": "2026-01-02T00:00:00Z"},
    ]
    tombstones = extract_dsar_erasure_tombstones(events)
    purged: list[str] = []
    report = replay_dsar_erasure_tombstones(
        tombstones,
        [{"mission_id": "m-keep"}, {"mission_id": "m-gone"}],
        purge_fn=purged.append,
    )
    assert purged == ["m-gone"]
    assert report["replayed_mission_ids"] == ["m-gone"]
    assert report["surviving_mission_ids"] == ["m-keep"]
    assert report["resurrections_prevented"] == 1

    lock = WorkspaceFenceLock(
        workspace_id="ws-01",
        owner="v4",
        cutover_epoch=5,
        acquired_at=utc_now_iso(),
        archive_manifest_sha256=_HASH_C,
    )
    check_fence_allows_write(lock, "v4", 5)
    check_fence_allows_write(lock, "v4", 4)
    check_fence_allows_write(lock, "v4", 0)
    with pytest.raises(MigrationFenceError):
        check_fence_allows_write(lock, "v3", 5)
    with pytest.raises(MigrationFenceError):
        check_fence_allows_write(lock, "v4", 6)

    ws = tmp_path / "workspaces" / "wt-1"
    ws.mkdir(parents=True)
    (ws / ".git").write_text("gitdir: C:/old/path/.git/worktrees/wt-1\n", encoding="utf-8")
    assert len(detect_worktree_git_pointers(tmp_path / "workspaces")) == 1
    with pytest.raises(MigrationWorktreeSafetyError):
        assert_no_raw_worktree_pointers(tmp_path / "workspaces")
    plan = rematerialize_worktree_plan(tmp_path / "repo.git", tmp_path / "wt-new", branch="main")
    assert plan["command"][:4] == ["git", "-C", str(tmp_path / "repo.git"), "worktree"]


def test_check_fence_allows_write_matches_supervisor_cli(tmp_path: Path) -> None:
    exe_name = "thefactory-supervisor.exe" if sys.platform == "win32" else "thefactory-supervisor"
    supervisor_bin = REPO_ROOT / "runtime" / "target" / "debug" / exe_name
    if not supervisor_bin.is_file():
        pytest.skip(f"supervisor binary not present: {supervisor_bin}")

    lock = WorkspaceFenceLock(
        workspace_id="ws-cross-01",
        owner="v4",
        cutover_epoch=5,
        acquired_at=utc_now_iso(),
        archive_manifest_sha256=_HASH_C,
    )
    fence_path = tmp_path / "fence.json"
    lock.save_atomic(fence_path)

    for owner, min_epoch, expected_allowed in (
        ("v4", 0, True),
        ("v4", 4, True),
        ("v4", 5, True),
        ("v4", 6, False),
        ("v3", 0, False),
        ("v3", 5, False),
    ):
        try:
            check_fence_allows_write(lock, owner, min_epoch)  # type: ignore[arg-type]
            py_allowed = True
        except MigrationFenceError:
            py_allowed = False

        proc = subprocess.run(  # noqa: S603
            [str(supervisor_bin), "--check-workspace-fence", str(fence_path), owner, str(min_epoch)],
            capture_output=True,
            check=False,
            timeout=15,
            shell=False,
        )
        rs_allowed = proc.returncode == 0
        assert py_allowed is expected_allowed, (owner, min_epoch, py_allowed)
        assert rs_allowed is expected_allowed, (owner, min_epoch, proc.returncode, proc.stderr)
        if rs_allowed:
            assert json.loads(proc.stdout.decode("utf-8"))["allowed"] is True


# ---------------------------------------------------------------------------
# 4. Audit hash chains, sequences, V016/V017/V021 protections, CLI dry-run smoke
# ---------------------------------------------------------------------------


def test_audit_chain_breaks_sequence_drift_and_trigger_detection() -> None:
    broken_chain = verify_agent_action_events_chain(
        [
            {"event_id": "e1", "project_id": "p1", "prev_event_digest_sha256": None, "event_digest_sha256": _HASH_A},
            {"event_id": "e2", "project_id": "p1", "prev_event_digest_sha256": _HASH_C, "event_digest_sha256": _HASH_B},
        ]
    )
    assert broken_chain["valid"] is False
    assert broken_chain["broken_events"][0]["reason"] == "prev_digest_mismatch"

    rep_ok = verify_audit_table_continuity(
        "mission_audit_reports",
        [{"id": 1, "audit_id": "a1"}, {"id": 2, "audit_id": "a2"}],
    )
    assert rep_ok["valid"] is True
    usage_bad = verify_audit_table_continuity(
        "llm_usage_events",
        [{"id": 5, "estimated_cost_usd": "1.0"}, {"id": 5, "estimated_cost_usd": "-0.1"}],
    )
    assert usage_bad["valid"] is False

    seq_check = check_sequences_past_max_id(
        [
            {"table": "t1", "column": "id", "sequence": "s1", "max_id": 10, "last_value": 10, "is_called": True},
            {"table": "t2", "column": "id", "sequence": "s2", "max_id": 10, "last_value": 9, "is_called": True},
            {"table": "t3", "column": "id", "sequence": "s3", "max_id": 10, "last_value": 10, "is_called": False},
        ]
    )
    assert seq_check["valid"] is False
    assert [d["sequence"] for d in seq_check["drifted_sequences"]] == ["s2", "s3"]

    prot = evaluate_audit_protections(
        [
            {"table": "agent_action_events", "v017_trigger_enabled": True, "v021_truncate_trigger_enabled": True, "privilege_issues": []},
            {"table": "llm_usage_events", "v017_trigger_enabled": False, "v021_truncate_trigger_enabled": False, "privilege_issues": ["llm_usage_events:DELETE:PUBLIC"]},
        ]
    )
    assert prot["valid"] is False
    assert prot["triggers_missing_v017"] == ["llm_usage_events"]
    assert prot["triggers_missing_v021"] == ["llm_usage_events"]
    assert prot["privilege_issues"] == ["llm_usage_events:DELETE:PUBLIC"]


def test_cli_dry_run_smoke_and_secret_argv_refusal(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(_base_manifest()), encoding="utf-8")
    state_path = tmp_path / "state.json"
    _make_state(phase="reconciling").save_atomic(state_path)
    src = tmp_path / "src.bin"
    src.write_bytes(b"data")
    ro = tmp_path / "ro"
    ro.mkdir()

    commands = [
        ["inventory", "--installation-id", "inst-cli"],
        ["export", "--installation-id", "inst-cli", "--src", str(src), "--dest", str(tmp_path / "out.bin")],
        ["verify", "--manifest", str(manifest_path)],
        ["restore", "--manifest", str(manifest_path), "--target-dir", str(tmp_path / "tgt")],
        ["reconcile", "--manifest", str(manifest_path)],
        ["cutover", "--state-file", str(state_path), "--active-pointer", str(tmp_path / "ptr.json"), "--v4-target", "/v4", "--v3-terminal-seq", "1", "--v3-terminal-hash", _HASH_B],
        ["rollback", "--state-file", str(state_path), "--active-pointer", str(tmp_path / "ptr.json"), "--v3-target", "/v3"],
        ["cold-recover", "--installation-id", "inst-cli", "--read-only-root", str(ro)],
    ]
    for argv in commands:
        assert migrate_cli.main(argv) == 0
        out = json.loads(capsys.readouterr().out)
        assert out["ok"] is True

    # Secrets passed on argv must be rejected with exit code 2.
    assert migrate_cli.main(["export", "--passphrase", "forbidden-arg"]) == 2
    err = json.loads(capsys.readouterr().err)
    assert err["ok"] is False


# ---------------------------------------------------------------------------
# 5. Live PostgreSQL 16 rehearsal (gated on STORAGE_SQL_POSTGRES_URL)
# ---------------------------------------------------------------------------


def _replace_pg_db(url: str, db_name: str) -> str:
    parsed = urlsplit(url)
    return urlunsplit((parsed.scheme, parsed.netloc, f"/{db_name}", parsed.query, parsed.fragment))


@pytest.mark.skipif(
    not os.getenv("STORAGE_SQL_POSTGRES_URL", "").strip(),
    reason="STORAGE_SQL_POSTGRES_URL not set; skipping live PG16 rehearsal",
)
def test_live_pg16_phase5_migration_rehearsal() -> None:
    import psycopg
    from psycopg import sql

    base_url = os.environ["STORAGE_SQL_POSTGRES_URL"].strip()
    temp_db = f"thefactory_p5_rehearsal_{secrets.token_hex(6)}"
    temp_url = _replace_pg_db(base_url, temp_db)
    migrations_dir = ORCH_ROOT / "orchestrator" / "migrations"

    with psycopg.connect(base_url, autocommit=True, connect_timeout=10) as admin:
        with admin.cursor() as cur:
            cur.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(temp_db)))
    try:
        with psycopg.connect(temp_url, autocommit=True, connect_timeout=10) as conn:
            with conn.cursor() as cur:
                for path in sorted(migrations_dir.glob("V*.sql")):
                    cur.execute(path.read_text(encoding="utf-8"))
                cur.execute(
                    "INSERT INTO missions (mission_id, project_id, prompt, state, created_at) "
                    "VALUES ('m-live-1', 'p-live', 'active mission', 'COMPLETE', NOW()), "
                    "('m-erased-1', 'p-live', 'secret prompt', 'COMPLETE', NOW())"
                )
                cur.execute(
                    "INSERT INTO agent_action_events (event_id, project_id, mission_id, agent_id, "
                    "service_name, event_type, status, started_at, prev_event_digest_sha256, event_digest_sha256) "
                    "VALUES ('ev-1', 'p-live', 'm-live-1', 'A1', 'orch', 'STEP', 'SUCCESS', NOW(), NULL, %s), "
                    "('ev-2', 'p-live', 'm-erased-1', 'A1', 'orch', 'DSAR_MISSION_ERASED', 'SUCCESS', NOW(), %s, %s)",
                    (_HASH_A, _HASH_A, _HASH_B),
                )
                cur.execute(
                    "INSERT INTO mission_audit_reports (mission_id, audit_id, status, created_at) "
                    "VALUES ('m-live-1', 'aud-1', 'PASS', NOW())"
                )
                cur.execute(
                    "INSERT INTO llm_usage_events (mission_id, agent_id, provider, model, estimated_cost_usd) "
                    "VALUES ('m-live-1', 'A1', 'test', 'm1', 0.25)"
                )

            assert verify_pg_audit_chains(conn)["valid"] is True
            assert verify_pg_sequences(conn)["valid"] is True
            protections = verify_pg_audit_protections(conn)
            assert protections["triggers_missing_v017"] == []
            assert protections["triggers_missing_v021"] == []

            quiesce = query_live_quiesce_state(conn)
            assert quiesce["ambiguous_spend_reservations"] == 0
            assert quiesce["pg_lsn"] is not None

            replay = replay_dsar_erasure_tombstones_pg(conn, dry_run=False)
            assert replay["replayed_mission_ids"] == ["m-erased-1"]
            assert replay_dsar_erasure_tombstones_pg(conn, dry_run=True)["replayed_mission_ids"] == []
    finally:
        with psycopg.connect(base_url, autocommit=True, connect_timeout=10) as admin:
            with admin.cursor() as cur:
                cur.execute(
                    sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                        sql.Identifier(temp_db)
                    )
                )
