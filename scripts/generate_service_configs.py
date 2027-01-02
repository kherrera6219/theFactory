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
import shlex
import sys
import tempfile
from pathlib import Path
from typing import Any

DEFAULT_MANIFEST_PATH = Path("contracts/runtime/v1/service-manifest.company-lite.json")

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
    lines = [
        "# Generated deterministically by scripts/generate_service_configs.py",
        f"bind {cfg['bind']}",
        f"maxmemory {cfg['maxmemory']}",
        f"maxmemory-policy {cfg['maxmemory_policy']}",
        f"port {int(cfg['port'])}",
        "protected-mode yes",
        "save \"\"",
    ]
    return "\n".join(lines) + "\n"


def _render_postgres_conf(manifest: dict[str, Any]) -> str:
    cfg = dict(DEFAULT_MANIFEST["postgres"])
    if isinstance(manifest.get("postgres"), dict):
        cfg.update(manifest["postgres"])
    lines = [
        "# Generated deterministically by scripts/generate_service_configs.py",
        f"listen_addresses = '{cfg['listen_addresses']}'",
        f"max_connections = {int(cfg['max_connections'])}",
        f"port = {int(cfg['port'])}",
        f"shared_buffers = '{cfg['shared_buffers']}'",
        f"work_mem = '{cfg['work_mem']}'",
    ]
    return "\n".join(lines) + "\n"


def _format_service_command(item: dict[str, Any], name: str) -> str:
    explicit_cmd = str(item.get("command") or "").strip()
    if explicit_cmd:
        return explicit_cmd
    executable = str(item.get("executable") or "").strip()
    if executable:
        raw_args = item.get("args")
        parts = [executable]
        if isinstance(raw_args, list):
            parts.extend(str(arg) for arg in raw_args)
        return " ".join(shlex.quote(part) for part in parts)
    return f"exec {name}"


def _service_entries(manifest: dict[str, Any]) -> list[dict[str, str]]:
    raw = manifest.get("services")
    if not isinstance(raw, list):
        raw = DEFAULT_MANIFEST["services"]
    entries: list[dict[str, str]] = []
    for item in raw:
        if isinstance(item, str) and item.strip():
            name = item.strip()
            entries.append({"name": name, "command": f"exec {name}"})
        elif isinstance(item, dict) and str(item.get("name") or "").strip():
            name = str(item["name"]).strip()
            entries.append({"name": name, "command": _format_service_command(item, name)})
    entries.sort(key=lambda entry: entry["name"])
    return entries


def _render_s6_run(name: str, command: str) -> str:
    return "\n".join(
        [
            "#!/bin/sh",
            f"# s6-rc run script for {name}",
            "set -eu",
            f"exec {command}" if not command.startswith("exec ") else command,
        ]
    ) + "\n"


def _render_s6_finish(name: str) -> str:
    return "\n".join(
        [
            "#!/bin/sh",
            f"# s6-rc finish script for {name}",
            "exit_code=\"${1:-0}\"",
            "printf '%s exited with code %s\\n' \"" + name + "\" \"$exit_code\" >&2",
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

    for entry in _service_entries(resolved_manifest):
        name = entry["name"]
        run_rel = f"s6-rc/{name}/run"
        finish_rel = f"s6-rc/{name}/finish"
        _write_lf(out / run_rel, _render_s6_run(name, entry["command"]))
        _write_lf(out / finish_rel, _render_s6_finish(name))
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
