"""Deterministic pure-stdlib generator for company-lite service configs.

Reads a service manifest JSON (defaulting to
``contracts/runtime/v1/service-manifest.company-lite.json`` when present) and
emits LF-normalized, sorted outputs:
- ``redis.conf`` (profile-tuned ``maxmemory`` + ``noeviction``)
- ``postgresql.auto.conf`` (``shared_buffers``, ``work_mem``, ``max_connections``)
- ``s6-rc/<service>/{run,finish}``
- ``MANIFEST.sha256``
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shlex
import sys
import tempfile
from pathlib import Path
from typing import Any

DEFAULT_MANIFEST_PATH = (
    Path(__file__).resolve().parents[1]
    / "contracts"
    / "runtime"
    / "v1"
    / "service-manifest.company-lite.json"
)
_SERVICE_NAME_RE = re.compile(r"^[a-z][a-z0-9-]{0,63}\Z")


def _validate_service_name(name: str) -> str:
    if "\r" in name or "\n" in name or not _SERVICE_NAME_RE.fullmatch(name):
        raise ValueError(f"invalid service name: {name!r}")
    return name


def _validate_no_newlines(value: str, field_name: str) -> str:
    if "\r" in value or "\n" in value or "\x00" in value:
        raise ValueError(f"{field_name} must not contain control newlines or NUL bytes")
    return value


def _validate_scalar(
    value: Any,
    field_name: str,
    *,
    forbid_single_quote: bool = False,
    forbid_whitespace_or_hash: bool = False,
) -> str:
    text = _validate_no_newlines(str(value), field_name)
    if forbid_single_quote and "'" in text:
        raise ValueError(f"{field_name} must not contain single quotes")
    if forbid_whitespace_or_hash and (
        not text or "#" in text or any(ch.isspace() for ch in text)
    ):
        raise ValueError(f"{field_name} must not be empty or contain whitespace or '#'")
    return text


def _validate_int_range(value: Any, field_name: str, lo: int, hi: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field_name} must be an integer, got {value!r}")
    if not (lo <= value <= hi):
        raise ValueError(f"{field_name} must be in [{lo}, {hi}], got {value}")
    return value

DEFAULT_MANIFEST: dict[str, Any] = {
    "profile": "company-lite",
    "redis": {
        "maxmemory": "256mb",
        "maxmemory_policy": "noeviction",
        "bind": "127.0.0.1",
        "port": 6379,
    },
    "postgres": {
        "shared_buffers": "256MB",
        "work_mem": "8MB",
        "max_connections": 40,
        "listen_addresses": "127.0.0.1",
        "port": 5432,
    },
    "services": [
        {"name": "api-gateway", "command": "python -m api_gateway"},
        {"name": "audit-worker", "command": "python -m audit_worker"},
        {"name": "orchestrator", "command": "python -m orchestrator"},
        {"name": "pod-a-worker", "command": "python -m pod_worker"},
        {"name": "pod-b-worker", "command": "python -m pod_worker"},
        {"name": "pod-c-worker", "command": "python -m pod_worker"},
        {"name": "pod-d-worker", "command": "python -m pod_worker"},
        {"name": "postgres", "command": "postgres -D /var/lib/postgresql/data"},
        {"name": "protocol-bus-mcp", "command": "python -m protocol_bus"},
        {"name": "qdrant", "command": "qdrant"},
        {"name": "redis", "command": "redis-server /etc/redis/redis.conf"},
        {"name": "seaweedfs", "command": "weed server -s3"},
    ],
}


def _normalize_lf(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _write_lf(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = _normalize_lf(content)
    if not normalized.endswith("\n"):
        normalized += "\n"
    path.write_bytes(normalized.encode("utf-8"))


def load_manifest(manifest_path: Path | None = None, *, allow_default: bool = True) -> dict[str, Any]:
    """Load a service manifest JSON file, falling back to ``DEFAULT_MANIFEST`` if allowed."""
    if manifest_path is not None:
        target = Path(manifest_path)
        if not target.is_file():
            raise FileNotFoundError(f"service manifest not found: {target}")
        data = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"service manifest must be a JSON object: {target}")
        return data
    if DEFAULT_MANIFEST_PATH.is_file():
        data = json.loads(DEFAULT_MANIFEST_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"service manifest must be a JSON object: {DEFAULT_MANIFEST_PATH}")
        return data
    if allow_default:
        return dict(DEFAULT_MANIFEST)
    raise FileNotFoundError(f"service manifest not found: {DEFAULT_MANIFEST_PATH}")


def _render_redis_conf(manifest: dict[str, Any]) -> str:
    cfg = dict(DEFAULT_MANIFEST["redis"])
    if isinstance(manifest.get("redis"), dict):
        cfg.update(manifest["redis"])
    bind = _validate_scalar(
        cfg["bind"], "redis.bind", forbid_single_quote=True, forbid_whitespace_or_hash=True
    )
    maxmemory = _validate_scalar(
        cfg["maxmemory"],
        "redis.maxmemory",
        forbid_single_quote=True,
        forbid_whitespace_or_hash=True,
    )
    maxmemory_policy = _validate_scalar(
        cfg["maxmemory_policy"],
        "redis.maxmemory_policy",
        forbid_single_quote=True,
        forbid_whitespace_or_hash=True,
    )
    port = _validate_int_range(cfg["port"], "redis.port", 1, 65535)
    lines = [
        "# Generated deterministically by scripts/generate_service_configs.py",
        f"bind {bind}",
        f"maxmemory {maxmemory}",
        f"maxmemory-policy {maxmemory_policy}",
        f"port {port}",
        "protected-mode yes",
        "save \"\"",
    ]
    return "\n".join(lines) + "\n"


def _render_postgres_conf(manifest: dict[str, Any]) -> str:
    cfg = dict(DEFAULT_MANIFEST["postgres"])
    if isinstance(manifest.get("postgres"), dict):
        cfg.update(manifest["postgres"])
    listen = _validate_scalar(
        cfg["listen_addresses"], "postgres.listen_addresses", forbid_single_quote=True
    )
    shared_buffers = _validate_scalar(
        cfg["shared_buffers"], "postgres.shared_buffers", forbid_single_quote=True
    )
    work_mem = _validate_scalar(
        cfg["work_mem"], "postgres.work_mem", forbid_single_quote=True
    )
    max_connections = _validate_int_range(
        cfg["max_connections"], "postgres.max_connections", 1, 10000
    )
    port = _validate_int_range(cfg["port"], "postgres.port", 1, 65535)
    lines = [
        "# Generated deterministically by scripts/generate_service_configs.py",
        f"listen_addresses = '{listen}'",
        f"max_connections = {max_connections}",
        f"port = {port}",
        f"shared_buffers = '{shared_buffers}'",
        f"work_mem = '{work_mem}'",
    ]
    return "\n".join(lines) + "\n"


def _format_service_command(item: dict[str, Any], name: str) -> str:
    raw_cmd = item.get("command")
    if raw_cmd is not None and not isinstance(raw_cmd, str):
        raise ValueError(f"service[{name}].command must be a string")
    explicit_cmd = (raw_cmd or "").strip()
    if explicit_cmd:
        return _validate_no_newlines(explicit_cmd, f"service[{name}].command")
    raw_exe = item.get("executable")
    if raw_exe is not None and not isinstance(raw_exe, str):
        raise ValueError(f"service[{name}].executable must be a string")
    executable = (raw_exe or "").strip()
    if executable:
        _validate_no_newlines(executable, f"service[{name}].executable")
        raw_args = item.get("args")
        parts = [executable]
        if raw_args is not None:
            if not isinstance(raw_args, list):
                raise ValueError(f"service[{name}].args must be a list")
            for arg in raw_args:
                if not isinstance(arg, str):
                    raise ValueError(f"service[{name}].args entries must be strings")
                parts.append(_validate_no_newlines(arg, f"service[{name}].args"))
        return " ".join(shlex.quote(part) for part in parts)
    return f"exec {name}"


def _service_entries(manifest: dict[str, Any]) -> list[dict[str, str]]:
    raw = manifest.get("services")
    if not isinstance(raw, list):
        raw = DEFAULT_MANIFEST["services"]
    entries: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in raw:
        if isinstance(item, str):
            name = _validate_service_name(item)
            if name in seen:
                raise ValueError(f"duplicate service name: {name!r}")
            seen.add(name)
            entries.append({"name": name, "command": f"exec {name}"})
        elif isinstance(item, dict):
            if item.get("enabled") is False:
                continue
            raw_name = item.get("name")
            if not isinstance(raw_name, str):
                raise ValueError(f"invalid service name: {raw_name!r}")
            name = _validate_service_name(raw_name)
            if name in seen:
                raise ValueError(f"duplicate service name: {name!r}")
            seen.add(name)
            entries.append({"name": name, "command": _format_service_command(item, name)})
    entries.sort(key=lambda entry: entry["name"])
    return entries


def _render_s6_run(name: str, command: str) -> str:
    safe_name = _validate_service_name(name)
    safe_cmd = _validate_no_newlines(command, f"service[{safe_name}].command")
    return "\n".join(
        [
            "#!/bin/sh",
            f"# s6-rc run script for {safe_name}",
            "set -eu",
            f"exec {safe_cmd}" if not safe_cmd.startswith("exec ") else safe_cmd,
        ]
    ) + "\n"


def _render_s6_finish(name: str) -> str:
    safe_name = _validate_service_name(name)
    return "\n".join(
        [
            "#!/bin/sh",
            f"# s6-rc finish script for {safe_name}",
            "exit_code=\"${1:-0}\"",
            f"printf '%s exited with code %s\\n' {shlex.quote(safe_name)} \"$exit_code\" >&2",
            "exit 0",
        ]
    ) + "\n"


def _build_manifest_sha256(output_dir: Path, rel_paths: list[str]) -> str:
    lines: list[str] = []
    for rel in sorted(rel_paths):
        digest = hashlib.sha256((output_dir / rel).read_bytes()).hexdigest()
        lines.append(f"{digest}  {rel}")
    return "\n".join(lines) + "\n"


def generate_configs(
    output_dir: str | Path,
    *,
    manifest: dict[str, Any] | None = None,
) -> Path:
    """Write deterministic service config artifacts and ``MANIFEST.sha256``."""
    resolved_manifest = manifest if manifest is not None else load_manifest()
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    written: list[str] = []
    _write_lf(out / "redis.conf", _render_redis_conf(resolved_manifest))
    written.append("redis.conf")

    _write_lf(out / "postgresql.auto.conf", _render_postgres_conf(resolved_manifest))
    written.append("postgresql.auto.conf")

    out_resolved = out.resolve()
    for entry in _service_entries(resolved_manifest):
        name = _validate_service_name(entry["name"])
        run_rel = f"s6-rc/{name}/run"
        finish_rel = f"s6-rc/{name}/finish"
        run_path = (out / run_rel).resolve()
        finish_path = (out / finish_rel).resolve()
        if not run_path.is_relative_to(out_resolved) or not finish_path.is_relative_to(
            out_resolved
        ):
            raise ValueError(f"service output path escapes output_dir: {name!r}")
        _write_lf(run_path, _render_s6_run(name, entry["command"]))
        _write_lf(finish_path, _render_s6_finish(name))
        written.extend([run_rel, finish_rel])

    manifest_path = out / "MANIFEST.sha256"
    _write_lf(manifest_path, _build_manifest_sha256(out, written))
    return manifest_path


def verify_deterministic(manifest: dict[str, Any] | None = None) -> tuple[bool, str]:
    """Generate configs twice in isolated temp dirs and verify identical ``MANIFEST.sha256``."""
    resolved_manifest = manifest if manifest is not None else load_manifest()
    with tempfile.TemporaryDirectory() as dir_a, tempfile.TemporaryDirectory() as dir_b:
        sha_a = generate_configs(dir_a, manifest=resolved_manifest).read_text(encoding="utf-8")
        sha_b = generate_configs(dir_b, manifest=resolved_manifest).read_text(encoding="utf-8")
    return sha_a == sha_b, sha_a


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate deterministic company-lite service configuration files."
    )
    parser.add_argument("--manifest", type=Path, default=None, help="Path to manifest JSON")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Destination directory for generated configuration files",
    )
    parser.add_argument(
        "--verify-deterministic",
        action="store_true",
        help="Build into two temp directories and assert identical MANIFEST.sha256",
    )
    args = parser.parse_args(argv)
    manifest = load_manifest(args.manifest)

    if args.verify_deterministic:
        ok, sha_text = verify_deterministic(manifest)
        if not ok:
            print("ERROR: non-deterministic config generation detected", file=sys.stderr)
            return 1
        print(f"OK: deterministic MANIFEST.sha256 verified ({len(sha_text.splitlines())} files)")

    if args.output_dir is not None:
        manifest_path = generate_configs(args.output_dir, manifest=manifest)
        print(f"Wrote {manifest_path}")
    elif not args.verify_deterministic:
        parser.error("either --output-dir or --verify-deterministic is required")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
