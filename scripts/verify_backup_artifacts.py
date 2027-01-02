"""Verify legacy PostgreSQL and full-stack backup artifacts against their manifests."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
FULL_STACK_SCHEMA_VERSION = "full_stack_backup_manifest.v1"
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _resolve_decrypt_credentials() -> tuple[str | None, bytes | None]:
    passphrase = os.getenv("BACKUP_ENCRYPTION_PASSPHRASE", "")
    kek_hex = os.getenv("BACKUP_ENCRYPTION_KEK_HEX", "").strip()
    if bool(passphrase) == bool(kek_hex):
        raise RuntimeError(
            "set exactly one of BACKUP_ENCRYPTION_PASSPHRASE or BACKUP_ENCRYPTION_KEK_HEX "
            "to decrypt the manifest"
        )
    if kek_hex:
        try:
            kek = bytes.fromhex(kek_hex)
        except ValueError as exc:
            raise RuntimeError("BACKUP_ENCRYPTION_KEK_HEX must be valid hexadecimal") from exc
        if len(kek) != 32:
            raise RuntimeError("BACKUP_ENCRYPTION_KEK_HEX must decode to exactly 32 bytes")
        return None, kek
    return passphrase, None


def _load_manifest(manifest_file: Path, *, encrypted_manifest: bool) -> dict[str, Any]:
    if not manifest_file.is_file():
        raise RuntimeError(f"manifest file not found: {manifest_file}")
    if encrypted_manifest:
        passphrase, kek = _resolve_decrypt_credentials()
        if str(REPO_ROOT) not in sys.path:
            sys.path.insert(0, str(REPO_ROOT))
        from shared_runtime.backup_encryption import decrypt_file_envelope

        with tempfile.TemporaryDirectory(prefix="tf_verify_manifest_") as tmp_dir:
            dec_path = Path(tmp_dir) / "manifest.json"
            decrypt_file_envelope(manifest_file, dec_path, passphrase=passphrase, kek=kek)
            raw = dec_path.read_text(encoding="utf-8")
    else:
        raw = manifest_file.read_text(encoding="utf-8")
    try:
        manifest = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"backup manifest is not valid JSON: {exc}") from exc
    if not isinstance(manifest, dict):
        raise RuntimeError("backup manifest must be a JSON object")
    return manifest


def _is_valid_sha256_hex(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip().lower()
    return cleaned if _SHA256_RE.fullmatch(cleaned) else None


def _verify_single_artifact(artifact_path: Path, expected_size: object, expected_sha: object, *, label: str) -> tuple[int, str]:
    if not artifact_path.is_file() or artifact_path.is_symlink():
        raise RuntimeError(f"backup artifact not found or unsafe: {artifact_path}")
    if not isinstance(expected_size, int) or isinstance(expected_size, bool) or expected_size < 0:
        raise RuntimeError(f"{label} size_bytes is missing or invalid")
    actual_size = artifact_path.stat().st_size
    if expected_size != actual_size:
        raise RuntimeError(f"{label} size_bytes does not match the artifact size")
    recorded_sha256 = _is_valid_sha256_hex(expected_sha)
    if recorded_sha256 is None:
        raise RuntimeError(f"{label} sha256 does not match the artifact digest")
    actual_sha256 = _sha256(artifact_path)
    if recorded_sha256 != actual_sha256:
        raise RuntimeError(f"{label} sha256 does not match the artifact digest")
    return actual_size, actual_sha256


def _verify_full_stack_manifest(
    manifest: dict[str, Any],
    *,
    manifest_file: Path,
    backup_dir: Path,
    backup_file: Path | None,
) -> dict[str, object]:
    steps = manifest.get("steps")
    if not isinstance(steps, list):
        raise RuntimeError("full_stack_backup_manifest.v1 steps must be a list")
    verified_steps: list[dict[str, object]] = []
    skipped_steps: list[str] = []
    matched_target: dict[str, object] | None = None

    for idx, step in enumerate(steps):
        if not isinstance(step, dict):
            raise RuntimeError(f"manifest step {idx} must be a JSON object")
        name = str(step.get("name", f"step_{idx}"))
        status = step.get("status")
        if status in {"skipped", "dry_run"}:
            skipped_steps.append(name)
            continue
        if status != "ok":
            raise RuntimeError(f"backup step {name!r} has non-ok status: {status!r}")
        artifact = step.get("artifact")
        if (
            not isinstance(artifact, str)
            or not artifact
            or Path(artifact).name != artifact
            or ".." in artifact
            or "/" in artifact
            or "\\" in artifact
        ):
            raise RuntimeError(f"backup step {name!r} has invalid artifact name: {artifact!r}")
        if backup_file is not None and backup_file.name != artifact:
            continue
        artifact_path = backup_file if backup_file is not None else (backup_dir / artifact)
        actual_size, actual_sha256 = _verify_single_artifact(
            artifact_path,
            step.get("size_bytes"),
            step.get("sha256"),
            label=f"backup step {name!r}",
        )
        entry: dict[str, object] = {
            "name": name,
            "artifact": artifact,
            "size_bytes": actual_size,
            "sha256": actual_sha256,
        }
        verified_steps.append(entry)
        if backup_file is not None:
            matched_target = entry

    if backup_file is not None and matched_target is None:
        raise RuntimeError("backup manifest does not contain a matching ok step for the provided artifact")

    result: dict[str, object] = {
        "schema_version": FULL_STACK_SCHEMA_VERSION,
        "manifest_file": str(manifest_file),
        "backup_dir": str(backup_dir),
        "verified_steps": verified_steps,
        "skipped_steps": skipped_steps,
        "verified": True,
    }
    if matched_target is not None:
        result["backup_file"] = str(backup_file)
        result["size_bytes"] = matched_target["size_bytes"]
        result["sha256"] = matched_target["sha256"]
    return result


def verify_backup_artifacts(
    *,
    backup_file: Path | None = None,
    manifest_file: Path,
    backup_dir: Path | None = None,
    encrypted_manifest: bool = False,
) -> dict[str, object]:
    """Verify backup artifact sizes and SHA-256 digests against a manifest file."""
    manifest = _load_manifest(manifest_file, encrypted_manifest=encrypted_manifest)
    if manifest.get("schema_version") == FULL_STACK_SCHEMA_VERSION:
        return _verify_full_stack_manifest(
            manifest,
            manifest_file=manifest_file,
            backup_dir=backup_dir or manifest_file.parent,
            backup_file=backup_file,
        )

    if backup_file is None:
        raise RuntimeError("backup_file is required for legacy backup manifests")
    if not backup_file.is_file():
        raise RuntimeError(f"backup file not found: {backup_file}")

    recorded_file = Path(str(manifest.get("backup_file", "")))
    if recorded_file.name != backup_file.name:
        raise RuntimeError("backup manifest backup_file does not match the provided artifact")

    actual_size, actual_sha256 = _verify_single_artifact(
        backup_file,
        manifest.get("size_bytes"),
        manifest.get("sha256"),
        label="backup manifest",
    )
    return {
        "backup_file": str(backup_file),
        "manifest_file": str(manifest_file),
        "size_bytes": actual_size,
        "sha256": actual_sha256,
        "verified": True,
    }


def main() -> None:
    """Parse CLI arguments, verify backup artifacts, and print the JSON report."""
    parser = argparse.ArgumentParser(
        description="Verify PostgreSQL or full-stack backup artifacts against a manifest.",
    )
    parser.add_argument("--backup-file", type=Path, default=None)
    parser.add_argument("--backup-dir", type=Path, default=None)
    parser.add_argument("--manifest-file", required=True, type=Path)
    parser.add_argument(
        "--encrypted-manifest",
        action="store_true",
        default=False,
        help="Decrypt manifest via BACKUP_ENCRYPTION_PASSPHRASE or BACKUP_ENCRYPTION_KEK_HEX.",
    )
    parser.add_argument("--output-file", type=Path)
    args = parser.parse_args()

    try:
        result = verify_backup_artifacts(
            backup_file=args.backup_file,
            manifest_file=args.manifest_file,
            backup_dir=args.backup_dir,
            encrypted_manifest=bool(args.encrypted_manifest),
        )
    except (RuntimeError, ValueError, OSError) as exc:
        raise SystemExit(str(exc)) from exc

    if args.output_file is not None:
        args.output_file.parent.mkdir(parents=True, exist_ok=True)
        args.output_file.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
