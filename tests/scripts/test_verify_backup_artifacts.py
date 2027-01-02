"""Regression tests for PostgreSQL backup artifact verification."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT / "scripts" / "verify_backup_artifacts.py"

spec = importlib.util.spec_from_file_location("verify_backup_artifacts", MODULE_PATH)
assert spec is not None and spec.loader is not None
verify_backup_artifacts = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = verify_backup_artifacts
spec.loader.exec_module(verify_backup_artifacts)


def test_verify_backup_artifacts_accepts_matching_manifest(tmp_path: Path) -> None:
    backup = tmp_path / "ulr_20260329_000000.sql"
    backup.write_text("-- backup\nCREATE TABLE missions(id text);\n", encoding="utf-8")
    digest = verify_backup_artifacts._sha256(backup)
    manifest = tmp_path / "ulr_20260329_000000.sql.json"
    manifest.write_text(
        json.dumps(
            {
                "backup_file": str(backup),
                "size_bytes": backup.stat().st_size,
                "sha256": digest,
            }
        )
        + "\n",
        encoding="utf-8",
    )

    result = verify_backup_artifacts.verify_backup_artifacts(
        backup_file=backup,
        manifest_file=manifest,
    )

    assert result["verified"] is True
    assert result["sha256"] == digest


def test_verify_backup_artifacts_rejects_digest_mismatch(tmp_path: Path) -> None:
    backup = tmp_path / "ulr_20260329_000000.sql"
    backup.write_text("-- backup\nCREATE TABLE missions(id text);\n", encoding="utf-8")
    manifest = tmp_path / "ulr_20260329_000000.sql.json"
    manifest.write_text(
        json.dumps(
            {
                "backup_file": str(backup),
                "size_bytes": backup.stat().st_size,
                "sha256": "deadbeef",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    with pytest.raises(RuntimeError, match="sha256"):
        verify_backup_artifacts.verify_backup_artifacts(
            backup_file=backup,
            manifest_file=manifest,
        )


def test_verify_full_stack_manifest_plain_and_encrypted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os

    from shared_runtime.backup_encryption import encrypt_file_envelope

    pg = tmp_path / "postgres_20270102.sql"
    pg.write_bytes(b"-- full stack sql dump\n")
    pg_sha = verify_backup_artifacts._sha256(pg)
    ws = tmp_path / "workspace_20270102.tar.gz"
    ws.write_bytes(b"tar-bytes")
    ws_sha = verify_backup_artifacts._sha256(ws)

    manifest_doc = {
        "schema_version": "full_stack_backup_manifest.v1",
        "steps": [
            {
                "name": "postgres",
                "status": "ok",
                "artifact": pg.name,
                "size_bytes": pg.stat().st_size,
                "sha256": pg_sha,
            },
            {
                "name": "workspace_archive",
                "status": "ok",
                "artifact": ws.name,
                "size_bytes": ws.stat().st_size,
                "sha256": ws_sha,
            },
            {"name": "qdrant_snapshot", "status": "skipped"},
        ],
    }
    manifest = tmp_path / "manifest_20270102.json"
    manifest.write_text(json.dumps(manifest_doc), encoding="utf-8")

    # Verify all steps
    res_all = verify_backup_artifacts.verify_backup_artifacts(manifest_file=manifest)
    assert res_all["verified"] is True
    assert len(res_all["verified_steps"]) == 2
    assert res_all["skipped_steps"] == ["qdrant_snapshot"]

    # Verify single targeted artifact
    res_one = verify_backup_artifacts.verify_backup_artifacts(
        backup_file=pg, manifest_file=manifest
    )
    assert res_one["verified"] is True
    assert res_one["sha256"] == pg_sha

    # Verify encrypted manifest using KEK env var
    kek = os.urandom(32)
    enc_manifest = tmp_path / "manifest_20270102.json.enc"
    encrypt_file_envelope(
        manifest,
        enc_manifest,
        installation_id="inst-1",
        backup_ts="20270102",
        artifact_name=manifest.name,
        kek=kek,
    )
    manifest.unlink()
    monkeypatch.delenv("BACKUP_ENCRYPTION_PASSPHRASE", raising=False)
    monkeypatch.setenv("BACKUP_ENCRYPTION_KEK_HEX", kek.hex())
    res_enc = verify_backup_artifacts.verify_backup_artifacts(
        manifest_file=enc_manifest, encrypted_manifest=True
    )
    assert res_enc["verified"] is True
    assert len(res_enc["verified_steps"]) == 2

    # Missing credentials fail closed
    monkeypatch.delenv("BACKUP_ENCRYPTION_KEK_HEX", raising=False)
    with pytest.raises(RuntimeError, match="BACKUP_ENCRYPTION_PASSPHRASE"):
        verify_backup_artifacts.verify_backup_artifacts(
            manifest_file=enc_manifest, encrypted_manifest=True
        )


def test_verify_full_stack_manifest_rejects_bad_entries(tmp_path: Path) -> None:
    pg = tmp_path / "pg.sql"
    pg.write_bytes(b"abc")
    bad_cases = [
        {"name": "pg", "status": "ok", "artifact": "../pg.sql", "size_bytes": 3, "sha256": verify_backup_artifacts._sha256(pg)},
        {"name": "pg", "status": "ok", "artifact": "pg.sql", "size_bytes": 999, "sha256": verify_backup_artifacts._sha256(pg)},
        {"name": "pg", "status": "ok", "artifact": "pg.sql", "size_bytes": 3, "sha256": "0" * 64},
        {"name": "pg", "status": "error", "artifact": "pg.sql"},
        {"name": "pg", "status": "ok", "artifact": "missing.sql", "size_bytes": 3, "sha256": verify_backup_artifacts._sha256(pg)},
    ]
    for idx, step in enumerate(bad_cases):
        m = tmp_path / f"bad_{idx}.json"
        m.write_text(json.dumps({"schema_version": "full_stack_backup_manifest.v1", "steps": [step]}), encoding="utf-8")
        with pytest.raises(RuntimeError):
            verify_backup_artifacts.verify_backup_artifacts(manifest_file=m)
