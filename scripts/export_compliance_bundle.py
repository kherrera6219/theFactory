#!/usr/bin/env python3
"""Export and verify a cryptographically signed compliance evidence bundle."""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from shared_runtime import crypto_keystore, crypto_signing  # noqa: E402

SCHEMA_VERSION = "compliance_bundle.v1"
MANIFEST_FILENAME = "bundle_manifest.json"
MANIFEST_SIGNATURE_FILENAME = f"{MANIFEST_FILENAME}{crypto_signing.SIGNATURE_SUFFIX}"
TRUSTED_PUBKEY_ENV_VAR = "COMPLIANCE_BUNDLE_TRUSTED_PUBKEY_PATH"
DEFAULT_POLICY_AND_EVIDENCE_PATHS: tuple[str, ...] = (
    "docs/COMPLIANCE_EVIDENCE_MAPPING.md",
    "docs/PRIVACY_POLICY.md",
    "deploy/promotion-policy.json",
    "docs/evidence/reliability_qualification_baseline_2026-06-26.json",
    "docs/evidence/sustained_load_latest.json",
)
DEFAULT_CERT_DIR_PATHS: tuple[str, ...] = (
    "deploy/.local/redis-certs",
    "deploy/.local/postgres-certs",
    "deploy/.local/internal-certs",
)


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _read_application_version(repo_root: Path) -> str:
    pyproject_path = repo_root / "pyproject.toml"
    if not pyproject_path.is_file():
        return "unknown"
    try:
        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return "unknown"
    project = data.get("project")
    version = project.get("version") if isinstance(project, dict) else None
    return str(version) if version else "unknown"


def _read_git_commit(repo_root: Path) -> str:
    git_bin = shutil.which("git")
    if not git_bin:
        return "unknown"
    try:
        proc = subprocess.run(
            [git_bin, "rev-parse", "HEAD"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    commit = proc.stdout.strip()
    return commit if proc.returncode == 0 and commit else "unknown"


def collect_production_audit() -> dict[str, Any]:
    """Run repository production review audit checks in-process."""
    from scripts import production_review_audit

    results = production_review_audit.run_audit()
    checks = [asdict(item) for item in results]
    passed = sum(1 for item in results if item.passed)
    critical_failures = sum(
        1 for item in results if item.priority == "CRITICAL" and not item.passed
    )
    return {
        "passed": passed,
        "total": len(results),
        "critical_failures": critical_failures,
        "ok": critical_failures == 0,
        "checks": checks,
    }


def collect_secret_rotation(
    repo_root: Path,
    *,
    env_files: Sequence[Path] | None = None,
    cert_dirs: Sequence[Path] | None = None,
    strict_prod: bool = False,
) -> dict[str, Any]:
    """Run secret/cert rotation hygiene checks without emitting secret values."""
    from scripts import check_secret_rotation

    resolved_envs = list(env_files) if env_files is not None else []
    resolved_certs = (
        list(cert_dirs)
        if cert_dirs is not None
        else [repo_root / rel for rel in DEFAULT_CERT_DIR_PATHS if (repo_root / rel).is_dir()]
    )
    if not resolved_envs and not resolved_certs:
        return {
            "status": "skipped",
            "reason": "no_env_or_cert_targets_present",
            "ok": not strict_prod,
            "strict_prod": strict_prod,
            "checked_certs": 0,
            "checked_env_keys": 0,
            "findings": (
                ["strict-prod requires at least one env or cert target for rotation checks"]
                if strict_prod
                else []
            ),
        }
    report = check_secret_rotation.run_checks(
        env_files=resolved_envs,
        cert_dirs=resolved_certs,
        strict_prod=strict_prod,
    )
    return {
        "status": "checked",
        "ok": bool(report["ok"]),
        "strict_prod": strict_prod,
        "checked_certs": int(report["checked_certs"]),
        "checked_env_keys": int(report["checked_env_keys"]),
        "findings": list(report["findings"]),
    }


def collect_helm_validation(repo_root: Path) -> dict[str, Any]:
    """Run static Helm chart and PSS restricted validation."""
    from scripts import validate_helm_chart

    chart_dir = repo_root / "deploy" / "helm" / "thefactory"
    report = validate_helm_chart.validate_chart(chart_dir, require_helm=False)
    return dict(report)


def _load_json_dict(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    if not path.is_file():
        return None, f"missing JSON file: {path.name}"
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"invalid JSON in {path.name}: {exc}"
    if not isinstance(parsed, dict):
        return None, f"JSON file must contain an object: {path.name}"
    return parsed, None


def collect_openapi_contract(repo_root: Path) -> dict[str, Any]:
    """Run static OpenAPI contract verification on checked-in v1 specs."""
    from scripts import verify_openapi_contract

    specs = (
        ("api-gateway", repo_root / "docs" / "openapi" / "api-gateway.v1.json", True),
        ("orchestrator", repo_root / "docs" / "openapi" / "orchestrator.v1.json", False),
    )
    findings: list[str] = []
    specs_checked: list[str] = []
    for name, path, is_gateway in specs:
        doc, err = _load_json_dict(path)
        if err or doc is None:
            findings.append(err or f"failed to load {name}")
            continue
        specs_checked.append(str(path.relative_to(repo_root).as_posix()))
        findings.extend(
            verify_openapi_contract.validate_openapi_spec(doc, name=name, is_gateway=is_gateway)
        )
    return {
        "mode": "static",
        "specs_checked": specs_checked,
        "findings": findings,
        "ok": not findings,
    }


def collect_audit_chain(*, verify_db: bool) -> dict[str, Any]:
    """Verify the database SHA-256 audit chain or report an honest skip."""
    if not verify_db:
        return {"status": "skipped", "reason": "database_not_requested"}

    orch_root = str(REPO_ROOT / "services" / "orchestrator")
    if orch_root not in sys.path:
        sys.path.insert(0, orch_root)

    try:
        from orchestrator import audit_events, storage_core
        from orchestrator.settings import load_settings

        settings = load_settings()
        storage_core.init_connection_pool(settings)
        try:
            result = audit_events.verify_audit_chain(settings)
        finally:
            storage_core.close_connection_pool()
    except Exception as exc:
        return {
            "status": "error",
            "valid": False,
            "reason": f"{type(exc).__name__}: {exc}",
        }

    return {
        "status": "verified" if bool(result.get("valid")) else "failed",
        **dict(result),
    }


def _copy_canonical_files(repo_root: Path, output_dir: Path) -> list[str]:
    copied: list[str] = []
    for rel in DEFAULT_POLICY_AND_EVIDENCE_PATHS:
        src = repo_root / rel
        if not src.is_file():
            continue
        dst = output_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        copied.append(rel)
    return copied


def _collect_artifact_entries(bundle_dir: Path) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for path in sorted(bundle_dir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(bundle_dir).as_posix()
        if rel in {MANIFEST_FILENAME, MANIFEST_SIGNATURE_FILENAME}:
            continue
        entries.append(
            {
                "path": rel,
                "sha256": _sha256_file(path),
                "size_bytes": path.stat().st_size,
            }
        )
    return entries


_ROTATION_STATUS_LABELS: dict[str, str] = {
    "checked": "checked",
    "skipped": "skipped",
}


def _build_controls_summary(
    *,
    prod_audit: dict[str, Any],
    rotation_report: dict[str, Any],
    helm_report: dict[str, Any],
    openapi_report: dict[str, Any],
    audit_chain: dict[str, Any],
    copied_files: list[str],
) -> dict[str, Any]:
    raw_valid = audit_chain.get("valid")
    chain_valid: bool | None = raw_valid if isinstance(raw_valid, bool) else None
    rotation_status = _ROTATION_STATUS_LABELS.get(str(rotation_report.get("status", "")), "unknown")
    raw_findings = rotation_report.get("findings")
    findings_count = len(raw_findings) if isinstance(raw_findings, list) else 0
    return {
        "production_audit": {
            "passed": int(prod_audit["passed"]),
            "total": int(prod_audit["total"]),
            "ok": bool(prod_audit["ok"]),
        },
        "secret_rotation": {
            "status": rotation_status,
            "ok": bool(rotation_report["ok"]),
            "findings_count": int(findings_count),
            "checked_certs": int(rotation_report["checked_certs"]),
            "checked_env_keys": int(rotation_report["checked_env_keys"]),
        },
        "helm_pss_validation": {
            "ok": bool(helm_report.get("ok")),
            "mode": str(helm_report.get("mode", "static")),
            "findings_count": len(helm_report.get("findings", [])),
        },
        "openapi_contract": {
            "ok": bool(openapi_report["ok"]),
            "findings_count": len(openapi_report.get("findings", [])),
        },
        "audit_chain": {
            "status": str(audit_chain["status"]),
            "valid": chain_valid,
        },
        "policy_evidence_files": list(copied_files),
    }


def _sign_manifest_file(
    manifest_path: Path,
    *,
    signing_key_path: Path | None = None,
    export_public_key_path: Path | None = None,
) -> dict[str, str]:
    """Sign ``bundle_manifest.json`` with ECDSA P-256 and write sidecar signature."""
    keystore_target = str(signing_key_path) if signing_key_path is not None else crypto_signing._keystore_path()
    key = crypto_keystore.load_or_create_signing_key(keystore_target)
    signature_record = crypto_signing.sign_payload(key, manifest_path.read_bytes())
    sig_path = manifest_path.parent / MANIFEST_SIGNATURE_FILENAME
    _write_json(sig_path, signature_record)
    if export_public_key_path is not None:
        export_public_key_path.parent.mkdir(parents=True, exist_ok=True)
        export_public_key_path.write_text(signature_record["public_key_pem"], encoding="utf-8")
    return signature_record


def export_compliance_bundle(
    output_dir: Path,
    *,
    repo_root: Path = REPO_ROOT,
    verify_db_audit_chain: bool = False,
    strict_prod: bool = False,
    env_files: Sequence[Path] | None = None,
    signing_key_path: Path | None = None,
    export_public_key_path: Path | None = None,
) -> dict[str, Any]:
    """Export a self-contained, ECDSA-signed compliance evidence bundle and manifest."""
    output_dir.mkdir(parents=True, exist_ok=True)
    prod_audit = collect_production_audit()
    try:
        rotation_report = collect_secret_rotation(
            repo_root,
            env_files=env_files,
            strict_prod=strict_prod,
        )
    except TypeError:
        rotation_report = collect_secret_rotation(repo_root)
    helm_report = collect_helm_validation(repo_root)
    openapi_report = collect_openapi_contract(repo_root)
    audit_chain = collect_audit_chain(verify_db=verify_db_audit_chain)

    _write_json(output_dir / "production_audit.json", prod_audit)
    _write_json(output_dir / "secret_rotation.json", rotation_report)
    _write_json(output_dir / "helm_pss_validation.json", helm_report)
    _write_json(output_dir / "openapi_contract.json", openapi_report)
    _write_json(output_dir / "audit_chain.json", audit_chain)

    copied_files = _copy_canonical_files(repo_root, output_dir)
    manifest: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": _utc_now_iso(),
        "git_commit": _read_git_commit(repo_root),
        "application_version": _read_application_version(repo_root),
        "strict_prod": strict_prod,
        "controls_summary": _build_controls_summary(
            prod_audit=prod_audit,
            rotation_report=rotation_report,
            helm_report=helm_report,
            openapi_report=openapi_report,
            audit_chain=audit_chain,
            copied_files=copied_files,
        ),
        "artifacts": _collect_artifact_entries(output_dir),
    }
    manifest_path = output_dir / MANIFEST_FILENAME
    _write_json(manifest_path, manifest)
    _sign_manifest_file(
        manifest_path,
        signing_key_path=signing_key_path,
        export_public_key_path=export_public_key_path,
    )
    return manifest


def _is_safe_artifact_relpath(raw_path: Any) -> bool:
    if not isinstance(raw_path, str) or not raw_path or "\\" in raw_path:
        return False
    parsed = PurePosixPath(raw_path)
    if parsed.is_absolute() or ".." in parsed.parts or "." in parsed.parts:
        return False
    return parsed.as_posix() == raw_path and raw_path not in {
        MANIFEST_FILENAME,
        MANIFEST_SIGNATURE_FILENAME,
    }


def _is_valid_sha256(value: Any) -> bool:
    if not isinstance(value, str) or len(value) != 64:
        return False
    return all(ch in "0123456789abcdef" for ch in value)


def _validate_artifact_entry(
    bundle_root: Path,
    entry: Any,
    seen: set[str],
) -> tuple[str | None, list[str]]:
    if not isinstance(entry, dict):
        return None, ["manifest artifact entry must be an object"]
    rel_path = entry.get("path")
    expected_sha = entry.get("sha256")
    expected_size = entry.get("size_bytes")
    if not _is_safe_artifact_relpath(rel_path):
        return None, [f"invalid artifact path in manifest: {rel_path!r}"]
    assert isinstance(rel_path, str)
    if rel_path in seen:
        return rel_path, [f"duplicate artifact path in manifest: {rel_path}"]
    seen.add(rel_path)
    errors = _check_entry_metadata(rel_path, expected_sha, expected_size)
    if errors:
        return rel_path, errors
    if not isinstance(expected_sha, str) or not isinstance(expected_size, int):
        return rel_path, [f"invalid artifact metadata types for {rel_path}"]
    return rel_path, _verify_artifact_file(
        bundle_root, rel_path, expected_sha, expected_size
    )


def _check_entry_metadata(rel_path: str, expected_sha: Any, expected_size: Any) -> list[str]:
    errors: list[str] = []
    if not _is_valid_sha256(expected_sha):
        errors.append(f"invalid sha256 digest for {rel_path}")
    if isinstance(expected_size, bool) or not isinstance(expected_size, int) or expected_size < 0:
        errors.append(f"invalid size_bytes for {rel_path}")
    return errors


def _verify_artifact_file(
    bundle_root: Path,
    rel_path: str,
    expected_sha: str,
    expected_size: int,
) -> list[str]:
    target = bundle_root / rel_path
    if target.is_symlink():
        return [f"artifact must not be a symlink: {rel_path}"]
    if not target.is_file():
        return [f"missing artifact file: {rel_path}"]
    resolved = target.resolve()
    if not resolved.is_relative_to(bundle_root):
        return [f"artifact escapes bundle directory: {rel_path}"]
    actual_size = target.stat().st_size
    if actual_size != expected_size:
        return [f"size mismatch for {rel_path}: expected {expected_size}, got {actual_size}"]
    actual_sha = _sha256_file(target)
    if actual_sha != expected_sha:
        return [f"sha256 mismatch for {rel_path}: expected {expected_sha}, got {actual_sha}"]
    return []


def _find_unexpected_files(bundle_root: Path, expected_paths: set[str]) -> list[str]:
    errors: list[str] = []
    for path in sorted(bundle_root.rglob("*")):
        if path.is_dir():
            continue
        rel = path.relative_to(bundle_root).as_posix()
        if rel in {MANIFEST_FILENAME, MANIFEST_SIGNATURE_FILENAME} or rel in expected_paths:
            continue
        errors.append(f"unexpected extra file in bundle: {rel}")
    return errors


def _resolve_trusted_public_key_pem(
    *,
    trusted_public_key_path: Path | None,
    trusted_public_key_pem: str | None,
) -> tuple[str | None, str | None]:
    if trusted_public_key_pem and trusted_public_key_pem.strip():
        return trusted_public_key_pem.strip(), None
    resolved_path = trusted_public_key_path
    if resolved_path is None:
        env_path = os.getenv(TRUSTED_PUBKEY_ENV_VAR, "").strip()
        if env_path:
            resolved_path = Path(env_path)
    if resolved_path is None:
        return None, None
    if not resolved_path.is_file():
        return None, "trusted public key file not found"
    try:
        pem_text = resolved_path.read_text(encoding="utf-8").strip()
    except OSError:
        return None, "cannot read trusted public key file"
    if "BEGIN PUBLIC KEY" not in pem_text:
        return None, "trusted public key file is not a valid PEM public key"
    return pem_text, None


def _verify_manifest_signature(
    bundle_root: Path,
    *,
    trusted_public_key_path: Path | None,
    trusted_public_key_pem: str | None,
) -> tuple[bool, list[str]]:
    manifest_path = bundle_root / MANIFEST_FILENAME
    sig_path = bundle_root / MANIFEST_SIGNATURE_FILENAME
    if not sig_path.is_file():
        return False, [f"missing manifest signature file: {MANIFEST_SIGNATURE_FILENAME}"]
    sig_record, load_err = _load_json_dict(sig_path)
    if load_err or sig_record is None:
        return False, [load_err or "manifest signature could not be loaded"]

    trusted_pem, pem_err = _resolve_trusted_public_key_pem(
        trusted_public_key_path=trusted_public_key_path,
        trusted_public_key_pem=trusted_public_key_pem,
    )
    if pem_err:
        return False, [pem_err]

    manifest_bytes = manifest_path.read_bytes()
    if not crypto_signing.verify_payload(manifest_bytes, sig_record):
        return False, ["manifest ECDSA signature verification failed"]

    if trusted_pem is not None:
        embedded_pem = str(sig_record.get("public_key_pem") or "").strip()
        if not hmac.compare_digest(embedded_pem.encode("utf-8"), trusted_pem.encode("utf-8")):
            return False, ["manifest signature public key does not match trusted public key"]
    return True, []


def _verify_controls_policy(
    manifest: dict[str, Any],
    *,
    allow_skipped_db: bool,
    strict_prod: bool,
) -> list[str]:
    errors: list[str] = []
    controls = manifest.get("controls_summary")
    if not isinstance(controls, dict):
        return errors
    chain = controls.get("audit_chain")
    if isinstance(chain, dict):
        chain_status = str(chain.get("status") or "")
        if chain_status == "skipped" and not allow_skipped_db:
            errors.append(
                "database audit chain verification was skipped "
                "(pass --allow-skipped-db to permit offline verification)"
            )
        elif chain_status in {"failed", "error"} or chain.get("valid") is False:
            errors.append(f"database audit chain verification failed (status={chain_status!r})")
    if strict_prod or bool(manifest.get("strict_prod")):
        for control_name in (
            "production_audit",
            "secret_rotation",
            "helm_pss_validation",
            "openapi_contract",
        ):
            section = controls.get(control_name)
            if isinstance(section, dict) and section.get("ok") is not True:
                errors.append(f"strict-prod control failed: {control_name}")
    return errors


def verify_compliance_bundle(
    bundle_dir: Path,
    *,
    trusted_public_key_path: Path | None = None,
    trusted_public_key_pem: str | None = None,
    allow_skipped_db: bool = False,
    strict_prod: bool = False,
) -> dict[str, Any]:
    """Validate compliance bundle manifest schema, ECDSA signature, digests, sizes, and policy."""
    if not bundle_dir.is_dir():
        return {
            "ok": False,
            "bundle_dir": str(bundle_dir),
            "checked_artifacts": 0,
            "signature_verified": False,
            "errors": [f"bundle directory does not exist: {bundle_dir}"],
        }
    manifest, load_err = _load_json_dict(bundle_dir / MANIFEST_FILENAME)
    if load_err or manifest is None:
        return {
            "ok": False,
            "bundle_dir": str(bundle_dir),
            "checked_artifacts": 0,
            "signature_verified": False,
            "errors": [load_err or "manifest could not be loaded"],
        }
    errors: list[str] = []
    schema_version = manifest.get("schema_version")
    if schema_version != SCHEMA_VERSION:
        errors.append(f"unsupported schema_version: {schema_version!r} (expected {SCHEMA_VERSION!r})")
    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        errors.append("manifest 'artifacts' must be a non-empty list")
        return {
            "ok": False,
            "bundle_dir": str(bundle_dir),
            "schema_version": schema_version,
            "checked_artifacts": 0,
            "signature_verified": False,
            "errors": errors,
        }
    bundle_root = bundle_dir.resolve()
    sig_ok, sig_errors = _verify_manifest_signature(
        bundle_root,
        trusted_public_key_path=trusted_public_key_path,
        trusted_public_key_pem=trusted_public_key_pem,
    )
    errors.extend(sig_errors)
    seen: set[str] = set()
    for entry in artifacts:
        _, entry_errors = _validate_artifact_entry(bundle_root, entry, seen)
        errors.extend(entry_errors)
    errors.extend(_find_unexpected_files(bundle_root, seen))
    errors.extend(
        _verify_controls_policy(
            manifest,
            allow_skipped_db=allow_skipped_db,
            strict_prod=strict_prod,
        )
    )
    return {
        "ok": not errors,
        "bundle_dir": str(bundle_dir),
        "schema_version": schema_version,
        "checked_artifacts": len(seen),
        "signature_verified": sig_ok,
        "errors": errors,
    }


def build_parser() -> argparse.ArgumentParser:
    """Construct CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Export and verify a self-contained, ECDSA-signed compliance evidence bundle."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output-dir", type=Path, help="Export bundle into target directory.")
    mode.add_argument("--verify", type=Path, help="Verify an existing compliance bundle directory.")
    parser.add_argument(
        "--verify-db-audit-chain",
        action="store_true",
        help="Verify database audit hash chain via audit_events.verify_audit_chain.",
    )
    parser.add_argument(
        "--allow-skipped-db",
        action="store_true",
        help="Explicitly allow verification/export to succeed when DB audit chain check is skipped.",
    )
    parser.add_argument(
        "--strict-prod",
        action="store_true",
        help="Enforce strict production secret-rotation and control-gate checks.",
    )
    parser.add_argument(
        "--env-file",
        action="append",
        type=Path,
        default=None,
        help="Optional .env file(s) to evaluate for secret-rotation hygiene.",
    )
    parser.add_argument(
        "--signing-key",
        type=Path,
        default=None,
        help="Optional path to ECDSA P-256 signing keystore for bundle export.",
    )
    parser.add_argument(
        "--export-public-key",
        type=Path,
        default=None,
        help="Optional path to write the signer's ECDSA public key PEM on export.",
    )
    parser.add_argument(
        "--trusted-public-key",
        type=Path,
        default=None,
        help="Trusted ECDSA public key PEM file to pin against during --verify.",
    )
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output.")
    return parser


def _emit_report(payload: dict[str, Any], *, as_json: bool, label: str) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, sort_keys=True))
        return
    status = "PASS" if payload.get("ok") else "FAIL"
    print(
        f"{label}: {status} "
        f"(checked_artifacts={payload.get('checked_artifacts', 0)}, "
        f"signature_verified={payload.get('signature_verified', False)})"
    )
    for err in payload.get("errors", []):
        print(f" - {err}", file=sys.stderr)


def _build_cli_export_summary(
    manifest: dict[str, Any],
    verification: dict[str, Any],
) -> dict[str, Any]:
    summary = manifest["controls_summary"]
    audit_summary = summary["production_audit"]
    rot_summary = summary["secret_rotation"]
    helm_summary = summary["helm_pss_validation"]
    openapi_summary = summary["openapi_contract"]
    chain_summary = summary["audit_chain"]
    raw_chain_valid = chain_summary.get("valid")
    ver_payload: dict[str, Any] = {
        "ok": bool(verification["ok"]),
        "bundle_dir": str(verification["bundle_dir"]),
        "checked_artifacts": int(verification["checked_artifacts"]),
        "signature_verified": bool(verification.get("signature_verified", False)),
        "errors": [str(err) for err in verification["errors"]],
    }
    if "schema_version" in verification:
        ver_payload["schema_version"] = verification["schema_version"]
    return {
        "ok": bool(verification["ok"]),
        "schema_version": str(manifest["schema_version"]),
        "application_version": str(manifest["application_version"]),
        "git_commit": str(manifest["git_commit"]),
        "strict_prod": bool(manifest.get("strict_prod", False)),
        "controls_summary": {
            "production_audit": {
                "passed": int(audit_summary["passed"]),
                "total": int(audit_summary["total"]),
                "ok": bool(audit_summary["ok"]),
            },
            "secret_rotation": {
                "status": _ROTATION_STATUS_LABELS.get(str(rot_summary.get("status", "")), "unknown"),
                "ok": bool(rot_summary["ok"]),
                "findings_count": int(rot_summary["findings_count"]),
                "checked_certs": int(rot_summary["checked_certs"]),
                "checked_env_keys": int(rot_summary["checked_env_keys"]),
            },
            "helm_pss_validation": {
                "ok": bool(helm_summary["ok"]),
                "mode": str(helm_summary["mode"]),
                "findings_count": int(helm_summary["findings_count"]),
            },
            "openapi_contract": {
                "ok": bool(openapi_summary["ok"]),
                "findings_count": int(openapi_summary["findings_count"]),
            },
            "audit_chain": {
                "status": str(chain_summary["status"]),
                "valid": raw_chain_valid if isinstance(raw_chain_valid, bool) else None,
            },
            "policy_evidence_files": [str(item) for item in summary["policy_evidence_files"]],
        },
        "verification": ver_payload,
    }


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint returning 0 on success and 1 on verification failure."""
    args = build_parser().parse_args(argv)
    if args.verify is not None:
        result = verify_compliance_bundle(
            args.verify,
            trusted_public_key_path=args.trusted_public_key,
            allow_skipped_db=args.allow_skipped_db,
            strict_prod=args.strict_prod,
        )
        _emit_report(result, as_json=args.as_json, label="Compliance bundle verify")
        return 0 if result["ok"] else 1

    manifest = export_compliance_bundle(
        args.output_dir,
        repo_root=REPO_ROOT,
        verify_db_audit_chain=args.verify_db_audit_chain,
        strict_prod=args.strict_prod,
        env_files=args.env_file,
        signing_key_path=args.signing_key,
        export_public_key_path=args.export_public_key,
    )
    verification = verify_compliance_bundle(
        args.output_dir,
        trusted_public_key_path=args.trusted_public_key or args.export_public_key,
        allow_skipped_db=args.allow_skipped_db,
        strict_prod=args.strict_prod,
    )
    if args.as_json:
        print(json.dumps(_build_cli_export_summary(manifest, verification), indent=2, sort_keys=True))
    else:
        _emit_report(verification, as_json=False, label="Compliance bundle export")
    return 0 if verification["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
