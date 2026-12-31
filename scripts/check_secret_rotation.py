"""Check TLS certificate expiry and .env secret strength/rotation hygiene."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cryptography import x509

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shared_runtime.agent_keys import (  # noqa: E402
    PLACEHOLDER_SERVICE_API_KEYS,
    validate_key_strength,
)

SECRET_KEY_RE = re.compile(r"(KEY|SECRET|PASSWORD|TOKEN)", re.IGNORECASE)
NON_SECRET_SUFFIX_RE = re.compile(r"(?:_AT|_MODE|_SOURCE|_PATH|_FILE|_DIR|_ENABLED|_COUNT|_LIMIT|_TIMEOUT|_TTL|_SECONDS|_DAYS|_HEADER|_ALG|_ALGORITHM|_ALGORITHMS)$", re.IGNORECASE)
PLACEHOLDER_SUBSTRINGS = ("change_me", "change-me", "changeme", "replace_me", "replace-me", "placeholder", "your_", "your-")
CERT_BEGIN_MARKER = b"-----BEGIN CERTIFICATE-----"
PEM_BEGIN_MARKER = b"-----BEGIN "
_ENTRY_FINDING_MESSAGES: dict[str, str] = {
    "empty_secret": "Secret value is empty in strict-prod mode",
    "placeholder_secret": "Secret contains a placeholder value",
    "weak_secret": "Secret fails minimum length/entropy requirements",
}


def _finding(kind: str, target: str, message: str) -> dict[str, str]:
    return {"kind": kind, "target": target, "message": message}


def _parse_env_file(path: Path) -> dict[str, str]:
    entries: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            continue
        raw_name, raw_entry = line.split("=", 1)
        clean_name = raw_name.strip()
        entry_val = raw_entry.strip()
        if len(entry_val) >= 2 and entry_val[0] == entry_val[-1] and entry_val[0] in ("'", '"'):
            entry_val = entry_val[1:-1]
        if clean_name:
            entries[clean_name] = entry_val
    return entries


def _is_secret_key(entry_name: str) -> bool:
    return (
        entry_name != "SECRET_ROTATED_AT"
        and bool(SECRET_KEY_RE.search(entry_name))
        and not NON_SECRET_SUFFIX_RE.search(entry_name)
    )


def _is_placeholder(entry_val: str) -> bool:
    lowered = entry_val.strip().lower()
    return lowered in PLACEHOLDER_SERVICE_API_KEYS or any(m in lowered for m in PLACEHOLDER_SUBSTRINGS)


def _check_rotation_date(
    source: str, raw_entry: str, age_limit_days: int, now: datetime
) -> dict[str, str] | None:
    normalized = raw_entry.strip()
    if normalized.endswith("Z"):
        normalized = f"{normalized[:-1]}+00:00"
    try:
        rotated_at = datetime.fromisoformat(normalized)
    except ValueError:
        return _finding("invalid_rotation_date", f"{source}:SECRET_ROTATED_AT", "Invalid ISO-8601 date")
    if rotated_at.tzinfo is None:
        rotated_at = rotated_at.replace(tzinfo=UTC)
    age_days = (now - rotated_at.astimezone(UTC)).total_seconds() / 86400.0
    if age_days > age_limit_days:
        return _finding(
            "stale_secret_rotation",
            f"{source}:SECRET_ROTATED_AT",
            f"Rotation age {int(age_days)}d exceeds configured limit",
        )
    return None


def _evaluate_env_entry(
    source: str, entry_name: str, entry_val: str, strict_prod: bool
) -> dict[str, str] | None:
    target = f"{source}:{entry_name}"
    kind: str | None = None
    if not entry_val.strip():
        if strict_prod:
            kind = "empty_secret"
    elif _is_placeholder(entry_val):
        kind = "placeholder_secret"
    elif not validate_key_strength(entry_val, entry_name):
        kind = "weak_secret"
    if kind is None:
        return None
    return _finding(kind, target, _ENTRY_FINDING_MESSAGES[kind])


def check_env_file(
    path: Path,
    *,
    max_secret_age_days: int = 90,
    max_age_days: int | None = None,
    strict_prod: bool,
    now: datetime,
) -> tuple[list[dict[str, str]], int]:
    """Validate secret strength and rotation age for a single .env file."""
    age_limit_days = int(max_age_days if max_age_days is not None else max_secret_age_days)
    if not path.is_file():
        return ([_finding("env_file_missing", str(path), "Env file does not exist")], 0)
    entries = _parse_env_file(path)
    findings: list[dict[str, str]] = []
    if "SECRET_ROTATED_AT" in entries:
        rot = _check_rotation_date(str(path), entries["SECRET_ROTATED_AT"], age_limit_days, now)
        if rot is not None:
            findings.append(rot)
    checked_entries = 0
    for entry_name, entry_val in entries.items():
        if not _is_secret_key(entry_name):
            continue
        checked_entries += 1
        item = _evaluate_env_entry(str(path), entry_name, entry_val, strict_prod)
        if item is not None:
            findings.append(item)
    return (findings, checked_entries)


def _check_single_cert(path: Path, min_cert_days: int, now: datetime) -> tuple[dict[str, str] | None, bool]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return (_finding("cert_unreadable", str(path), f"Cannot read cert ({type(exc).__name__})"), True)
    is_key_pem = path.suffix.lower() == ".pem" and "key" in path.name.lower()
    if is_key_pem or (PEM_BEGIN_MARKER in raw and CERT_BEGIN_MARKER not in raw):
        return (None, False)
    try:
        cert = x509.load_pem_x509_certificate(raw)
    except ValueError as exc:
        return (_finding("cert_unreadable", str(path), f"Invalid certificate ({type(exc).__name__})"), True)
    remaining_days = (cert.not_valid_after_utc - now).total_seconds() / 86400.0
    if remaining_days <= 0:
        return (_finding("cert_expired", str(path), "Certificate has expired"), True)
    if remaining_days < min_cert_days:
        return (
            _finding("cert_expiring_soon", str(path), f"Expires in {int(remaining_days)}d (< {min_cert_days}d)"),
            True,
        )
    return (None, True)


def check_cert_dir(cert_dir: Path, *, min_cert_days: int, now: datetime) -> tuple[list[dict[str, str]], int]:
    """Validate certificate readability and expiry across a directory."""
    if not cert_dir.is_dir():
        return ([_finding("cert_dir_missing", str(cert_dir), "Cert directory does not exist")], 0)
    findings: list[dict[str, str]] = []
    checked = 0
    for path in sorted(p for p in cert_dir.iterdir() if p.is_file() and p.suffix.lower() in {".crt", ".pem"}):
        item, was_checked = _check_single_cert(path, min_cert_days, now)
        checked += int(was_checked)
        if item is not None:
            findings.append(item)
    return (findings, checked)


def run_checks(
    *, env_files: Sequence[Path], cert_dirs: Sequence[Path],
    min_cert_days: int = 30, max_secret_age_days: int = 90,
    max_age_days: int | None = None,
    strict_prod: bool = False, now: datetime | None = None,
) -> dict[str, Any]:
    """Run all certificate and env-file checks and return a structured report."""
    age_limit_days = int(max_age_days if max_age_days is not None else max_secret_age_days)
    current = now if now is not None else datetime.now(UTC)
    findings: list[dict[str, str]] = []
    checked_certs = 0
    checked_entries = 0
    for cert_dir in cert_dirs:
        dir_findings, count = check_cert_dir(cert_dir, min_cert_days=min_cert_days, now=current)
        findings.extend(dir_findings)
        checked_certs += count
    for env_file in env_files:
        env_findings, count = check_env_file(
            env_file, max_age_days=age_limit_days, strict_prod=strict_prod, now=current
        )
        findings.extend(env_findings)
        checked_entries += count
    return {"ok": not findings, "findings": findings, "checked_certs": checked_certs, "checked_env_keys": checked_entries}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check TLS certificate expiry and .env secret rotation/strength.")
    parser.add_argument("--env-file", action="append", default=[])
    parser.add_argument("--cert-dir", action="append", default=[])
    parser.add_argument("--min-cert-days", type=int, default=30)
    parser.add_argument("--max-secret-age-days", type=int, default=90, dest="age_limit_days")
    parser.add_argument("--strict-prod", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)
    report = run_checks(
        env_files=[Path(p) for p in args.env_file], cert_dirs=[Path(p) for p in args.cert_dir],
        min_cert_days=args.min_cert_days, max_age_days=int(args.age_limit_days), strict_prod=args.strict_prod,
    )
    if args.as_json:
        print(json.dumps(report, indent=2))
    else:
        status = "OK" if report["ok"] else "FAILED"
        lines = [f"Secret/Cert Rotation Check: {status} (certs={report['checked_certs']}, env_keys={report['checked_env_keys']}, findings={len(report['findings'])})"]
        lines.extend(f"- [{f['kind']}] {f['target']}: {f['message']}" for f in report["findings"])
        print("\n".join(lines))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
