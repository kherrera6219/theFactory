"""Orchestrated manifest-hashed backup across all theFactory data stores.

Defaults to ``--dry-run`` so accidental invocations never execute live backup
commands or mutate host state. Pass ``--execute`` to actually run backups and
write SHA-256 manifest hashes for every produced artifact.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import re
import secrets
import shlex
import stat
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
_SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_PG_LSN_RE = re.compile(r"^[0-9A-Fa-f]+/[0-9A-Fa-f]+$")
_URL_CREDS_RE = re.compile(r"(https?|rediss?|bolt(?:\+s)?|postgres(?:ql)?|neo4j(?:\+s)?)://[^\s/@]+@", re.IGNORECASE)
_FILE_ATTRIBUTE_REPARSE_POINT = 0x0400
_MAX_HOST_STATE_BYTES = 16 * 1024 * 1024
_MINIMAL_OS_ENV_VARS = (
    "PATH", "SYSTEMROOT", "SystemRoot", "COMSPEC", "WINDIR", "HOME", "USERPROFILE",
    "APPDATA", "LOCALAPPDATA", "TMP", "TEMP", "TMPDIR", "LANG", "LC_ALL",
    "DOCKER_HOST", "DOCKER_CONFIG", "DOCKER_CONTEXT", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH",
)
_SENSITIVE_ENV_PREFIXES = ("BACKUP_ENCRYPTION_",)
_SENSITIVE_ENV_KEYS = frozenset({
    "QDRANT_API_KEY", "MILVUS_TOKEN", "NEO4J_PASSWORD", "REDIS_PASSWORD",
    "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY",
    "GOOGLE_API_KEY", "OPENROUTER_API_KEY", "GITHUB_TOKEN",
})
_TRUTHY = frozenset({"1", "true", "yes", "on"})
_HOST_STATE_FILES: tuple[tuple[str, bool], ...] = (
    ("vault/vault.json", False),
    ("vault/vault-admin-key.dpapi", True),
    ("backend.env", False),
    ("embedded-port.json", False),
    ("bound-repos.json", False),
)


@dataclass(frozen=True)
class BackupStep:
    name: str
    kind: str
    artifact_name: str
    command: list[str] | None = None
    source_path: str | None = None
    env_forward: tuple[str, ...] = ()
    metadata: dict[str, Any] | None = None


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_safe_segment(value: str, *, label: str) -> str:
    cleaned = str(value or "").strip()
    if not _SAFE_SEGMENT_RE.fullmatch(cleaned) or ".." in cleaned:
        raise ValueError(f"invalid {label}: {value!r}")
    return cleaned


def _validate_cli_arg(value: str, *, label: str, port: bool = False) -> str:
    raw = str(value or "")
    if any(ord(c) < 32 or ord(c) == 127 for c in raw):
        raise ValueError(f"invalid {label}: {value!r}")
    cleaned = raw.strip()
    if not cleaned or cleaned.startswith("-") or ".." in cleaned:
        raise ValueError(f"invalid {label}: {value!r}")
    if port and (not cleaned.isdigit() or not (1 <= int(cleaned) <= 65535)):
        raise ValueError(f"invalid {label}: {value!r}")
    return cleaned


def _is_reparse_or_symlink(path: Path) -> bool:
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(st.st_mode) or bool(int(getattr(st, "st_file_attributes", 0) or 0) & _FILE_ATTRIBUTE_REPARSE_POINT)


def _open_unique_temp(dest: Path) -> tuple[int, Path]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    for _ in range(16):
        candidate = dest.parent / f".{dest.name}.{secrets.token_hex(8)}.tmp"
        try:
            fd = os.open(candidate, flags, 0o600)
        except FileExistsError:
            continue
        if hasattr(os, "fchmod"):
            os.fchmod(fd, 0o600)
        return fd, candidate
    raise OSError(f"unable to allocate unique temp file for {dest}")


def _tar_regular_or_dir_filter(tarinfo: tarfile.TarInfo) -> tarfile.TarInfo | None:
    return tarinfo if (tarinfo.isreg() or tarinfo.isdir()) else None


def _is_dest_inside_source(source: Path, destination: Path) -> bool:
    src_r, dst_r = source.resolve(), destination.resolve()
    return dst_r == src_r or src_r in dst_r.parents


def _redact_urls(value: Any) -> Any:
    if isinstance(value, str):
        return _URL_CREDS_RE.sub(r"\1://***@", value)
    if isinstance(value, list):
        return [_redact_urls(v) for v in value]
    if isinstance(value, dict):
        return {k: _redact_urls(v) for k, v in value.items()}
    return value


def _env_truthy(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in _TRUTHY


def _resolve_redis_auth_and_tls() -> tuple[dict[str, str], list[str], tuple[str, ...]]:
    """Build Redis subprocess env overrides and TLS flags without leaking secrets in argv."""
    env_overrides: dict[str, str] = {}
    env_forward: list[str] = []
    redis_auth = os.getenv("REDISCLI_AUTH", "").strip() or os.getenv("REDIS_PASSWORD", "").strip()
    if redis_auth:
        env_overrides["REDISCLI_AUTH"] = redis_auth
        env_forward.append("REDISCLI_AUTH")

    tls_flags: list[str] = []
    redis_url = os.getenv("REDIS_URL", "").strip().lower()
    cacert = os.getenv("REDIS_TLS_CACERT", "") or os.getenv("REDIS_CACERT", "")
    cert = os.getenv("REDIS_TLS_CERT", "")
    key = os.getenv("REDIS_TLS_KEY", "")
    tls_enabled = (
        _env_truthy("REDIS_TLS")
        or _env_truthy("REDIS_TLS_ENABLED")
        or redis_url.startswith("rediss://")
        or bool(cacert.strip())
    )
    if tls_enabled:
        tls_flags.append("--tls")
        for flag, val, lbl in (("--cacert", cacert, "REDIS_TLS_CACERT"), ("--cert", cert, "REDIS_TLS_CERT"), ("--key", key, "REDIS_TLS_KEY")):
            if val:
                tls_flags.extend([flag, _validate_cli_arg(val, label=lbl)])
    return env_overrides, tls_flags, tuple(env_forward)


def _env_host_port_args(host_key: str, port_key: str) -> list[str]:
    args: list[str] = []
    for env_key, flag, is_port in ((host_key, "-h", False), (port_key, "-p", True)):
        val = os.getenv(env_key, "")
        if val:
            args.extend([flag, _validate_cli_arg(val, label=env_key, port=is_port)])
    return args


def _build_postgres_command(
    compose: list[str] | None, *, postgres_user: str | None = None, postgres_db: str | None = None
) -> list[str]:
    raw_user = postgres_user if postgres_user is not None else os.getenv("POSTGRES_USER", "")
    raw_db = postgres_db if postgres_db is not None else os.getenv("POSTGRES_DB", "")
    user = _validate_cli_arg(raw_user, label="postgres_user") if raw_user else ""
    db = _validate_cli_arg(raw_db, label="postgres_db") if raw_db else ""
    if compose is None:
        cmd = ["pg_dump", *_env_host_port_args("POSTGRES_HOST", "POSTGRES_PORT")]
        if user:
            cmd.extend(["-U", user])
        if db:
            cmd.extend(["-d", db])
        return cmd
    if user and db:
        return [*compose, "exec", "-T", "postgres", "pg_dump", "-U", user, "-d", db]
    return [
        *compose, "exec", "-T", "postgres", "sh", "-c",
        'exec pg_dump -U "${POSTGRES_USER:?POSTGRES_USER is required}" -d "${POSTGRES_DB:?POSTGRES_DB is required}"',
    ]


def _build_neo4j_step(compose: list[str] | None, *, timestamp: str, neo4j_mode: str | None = None, neo4j_database: str | None = None) -> BackupStep:
    mode = (neo4j_mode or os.getenv("NEO4J_BACKUP_MODE", "") or "cypher_json").strip().lower()
    db = _validate_safe_segment(neo4j_database or os.getenv("NEO4J_DATABASE", "neo4j") or "neo4j", label="neo4j_database")
    if mode not in {"dump", "apoc_json", "cypher_json"}:
        raise ValueError(f"unsupported neo4j backup mode: {mode!r}")
    # Community Edition refuses to dump a database that is running, so "dump" is opt-in.
    if mode == "dump":
        prefix = [*compose, "exec", "-T", "neo4j"] if compose is not None else []
        return BackupStep(name="neo4j_export", kind="command", artifact_name=f"neo4j_{timestamp}.dump", command=[*prefix, "neo4j-admin", "database", "dump", db, "--to-stdout"], metadata={"mode": "dump", "database": db})
    if mode == "apoc_json":
        env_forward: list[str] = []
        exec_env_args: list[str] = []
        for var in ("NEO4J_USERNAME", "NEO4J_PASSWORD"):
            if os.getenv(var, "").strip():
                env_forward.append(var)
                if compose is not None:
                    exec_env_args.extend(["-e", var])
        prefix = [*compose, "exec", "-T", *exec_env_args, "neo4j"] if compose is not None else []
        cypher = "CALL apoc.export.json.all(null, {stream: true, useTypes: true}) YIELD data RETURN data;"
        return BackupStep(name="neo4j_export", kind="command", artifact_name=f"neo4j_{timestamp}.json", command=[*prefix, "cypher-shell", "--database", db, "--format", "plain", cypher], env_forward=tuple(env_forward), metadata={"mode": "apoc_json", "database": db})
    http_url = os.getenv("NEO4J_HTTP_URL", "http://127.0.0.1:7474").strip().rstrip("/")
    return BackupStep(name="neo4j_export", kind="neo4j_cypher_json", artifact_name=f"neo4j_{timestamp}.json", metadata={"mode": "cypher_json", "database": db, "url": http_url})


def _resolve_local_store_paths(
    *,
    workspace_dir: Path | None,
    delivery_dir: Path | None,
    repo_mirrors_dir: Path | None,
) -> tuple[Path, Path, Path]:
    # Same default as the bind mount in deploy/docker-compose.yaml.
    env_host_root = os.getenv("SANDBOX_WORKSPACE_HOST_ROOT", "").strip()
    host_root = Path(env_host_root) if env_host_root else REPO_ROOT / ".sandbox-workspace"
    if not host_root.is_absolute():
        host_root = (REPO_ROOT / "deploy" / host_root).resolve()
    resolved_ws = workspace_dir or (host_root / "workspaces")
    env_delivery = os.getenv("DELIVERY_DIR", "").strip()
    base_delivery = delivery_dir or (Path(env_delivery) if env_delivery else REPO_ROOT / "output")
    artifact_store = base_delivery / ".artifact-store"
    env_mirrors = os.getenv("REPO_MIRRORS_DIR", "").strip()
    env_sandbox = os.getenv("SANDBOX_WORKSPACE_ROOT", "").strip()
    if repo_mirrors_dir is not None:
        resolved_mirrors = repo_mirrors_dir
    elif env_mirrors:
        resolved_mirrors = Path(env_mirrors)
    elif env_sandbox:
        resolved_mirrors = Path(env_sandbox) / "repo-mirrors"
    else:
        resolved_mirrors = resolved_ws.parent / "repo-mirrors"
    return resolved_ws, artifact_store, resolved_mirrors


def _discover_host_state_dir(vault_path: Path | None, *, transport: str) -> Path | None:
    """Resolve host Mission Control state dir (GAP-27), preserving explicit --vault-path."""
    if vault_path is not None:
        return vault_path
    appdata = os.getenv("APPDATA", "").strip()
    if appdata:
        candidate = Path(appdata) / "theFactory Mission Control"
        if transport == "direct" or candidate.exists():
            return candidate
    return None


def _inspect_host_state(state_dir: Path | None) -> dict[str, Any]:
    """Enumerate expected host state files and annotate DPAPI portability."""
    files: list[dict[str, Any]] = []
    for rel_path, dpapi_only in _HOST_STATE_FILES:
        entry: dict[str, Any] = {"relative_path": rel_path, "exists": bool(state_dir is not None and (state_dir / rel_path).is_file())}
        if dpapi_only:
            entry["same_user_dpapi_only"] = True
        files.append(entry)
    return {"root": str(state_dir) if state_dir is not None else None, "files": files}


def _inspect_wal_archive(wal_archive_dir: Path | None) -> dict[str, Any]:
    """Inspect WAL archive directory read-only; never auto-delete segments."""
    if wal_archive_dir is None:
        env_wal = os.getenv("WAL_ARCHIVE_DIR", "").strip()
        wal_archive_dir = Path(env_wal) if env_wal else None
    if wal_archive_dir is None:
        return {"path": None, "exists": False, "file_count": 0, "auto_delete": False}
    exists = wal_archive_dir.is_dir()
    file_count = sum(1 for p in wal_archive_dir.iterdir() if p.is_file()) if exists else 0
    return {"path": str(wal_archive_dir), "exists": exists, "file_count": file_count, "auto_delete": False}


def _build_vault_step(compose: list[str] | None, *, timestamp: str, vault_path: Path | None, transport: str) -> BackupStep:
    """Archive host Mission Control state / vault (GAP-27) or Docker volume."""
    name, artifact = "vault_archive", f"vault_{timestamp}.tar.gz"
    if vault_path is not None:
        return BackupStep(name=name, kind="archive", artifact_name=artifact, source_path=str(vault_path), metadata=_inspect_host_state(vault_path))
    resolved = _discover_host_state_dir(None, transport=transport)
    if resolved is not None:
        return BackupStep(name=name, kind="host_state_archive", artifact_name=artifact, source_path=str(resolved), metadata=_inspect_host_state(resolved))
    if compose is None:
        return BackupStep(name=name, kind="archive", artifact_name=artifact, source_path=str(Path.home() / ".thefactory"), metadata=_inspect_host_state(None))
    return BackupStep(name=name, kind="command", artifact_name=artifact, command=[*compose, "exec", "-T", "mission-control", "tar", "czf", "-", "-C", "/home/node", ".thefactory"])


def _resolve_encryption_credentials() -> tuple[str | None, bytes | None, str]:
    """Read backup encryption key material from env vars only (never CLI argv)."""
    passphrase = os.getenv("BACKUP_ENCRYPTION_PASSPHRASE", "")
    kek_hex = os.getenv("BACKUP_ENCRYPTION_KEK_HEX", "").strip()
    key_id = os.getenv("BACKUP_ENCRYPTION_KEY_ID", "default").strip() or "default"
    has_pw = bool(passphrase)
    has_kek = bool(kek_hex)
    if has_pw == has_kek:
        raise ValueError(
            "when --encrypt is enabled, set exactly one of BACKUP_ENCRYPTION_PASSPHRASE or BACKUP_ENCRYPTION_KEK_HEX"
        )
    if has_kek:
        try:
            kek = bytes.fromhex(kek_hex)
        except ValueError as exc:
            raise ValueError("BACKUP_ENCRYPTION_KEK_HEX must be valid hexadecimal") from exc
        if len(kek) != 32:
            raise ValueError("BACKUP_ENCRYPTION_KEK_HEX must decode to exactly 32 bytes")
        return None, kek, key_id
    return passphrase, None, key_id


def _build_redis_step(compose: list[str] | None, *, timestamp: str) -> BackupStep:
    _, redis_tls_flags, redis_env_forward = _resolve_redis_auth_and_tls()
    if compose is None:
        host_args = _env_host_port_args("REDIS_HOST", "REDIS_PORT")
        cmd = ["redis-cli", *host_args, *redis_tls_flags, "--rdb", "-"]
    else:
        exec_env_args = [arg for var in redis_env_forward for arg in ("-e", var)]
        cmd = [*compose, "exec", "-T", *exec_env_args, "redis", "redis-cli", *redis_tls_flags, "--rdb", "-"]
    return BackupStep(
        name="redis", kind="command", artifact_name=f"redis_{timestamp}.rdb", command=cmd, env_forward=redis_env_forward,
    )


def _build_seaweedfs_step(
    compose: list[str] | None, *, timestamp: str, minio_data_dir: Path | None
) -> BackupStep:
    artifact = f"seaweedfs_{timestamp}.tar.gz"
    env_dir = (os.getenv("SEAWEEDFS_DATA_DIR", "") or os.getenv("MINIO_DATA_DIR", "")).strip()
    data_dir = minio_data_dir or (Path(env_dir) if env_dir else None)
    if data_dir is not None or compose is None:
        target = data_dir or (REPO_ROOT / ".sandbox-workspace" / "seaweedfs")
        return BackupStep(name="seaweedfs_export", kind="archive", artifact_name=artifact, source_path=str(target))
    return BackupStep(
        name="seaweedfs_export",
        kind="command",
        artifact_name=artifact,
        command=[*compose, "exec", "-T", "object-store", "tar", "czf", "-", "/data"],
    )


def build_backup_plan(
    *,
    output_dir: Path,
    compose_file: Path,
    timestamp: str,
    transport: str = "compose",
    qdrant_collection: str = "mission_knowledge",
    qdrant_url: str | None = None,
    milvus_url: str | None = None,
    milvus_db_name: str | None = None,
    milvus_backup_cmd: list[str] | None = None,
    neo4j_mode: str | None = None,
    neo4j_database: str | None = None,
    postgres_user: str | None = None,
    postgres_db: str | None = None,
    vault_path: Path | None = None,
    workspace_dir: Path | None = None,
    delivery_dir: Path | None = None,
    repo_mirrors_dir: Path | None = None,
    minio_data_dir: Path | None = None,
    wal_archive_dir: Path | None = None,
) -> list[BackupStep]:
    """Return ordered backup steps covering all 6 DBs plus local FS & git mirror stores."""
    if transport not in {"compose", "direct"}:
        raise ValueError(f"unsupported transport: {transport!r}")
    compose: list[str] | None = (
        ["docker", "compose", "-f", str(compose_file)] if transport == "compose" else None
    )
    safe_ts = _validate_safe_segment(timestamp, label="timestamp")
    safe_collection = _validate_safe_segment(qdrant_collection, label="qdrant_collection")
    resolved_qdrant_url = (qdrant_url or os.getenv("QDRANT_URL", "http://127.0.0.1:6333") or "").strip().rstrip("/")
    resolved_milvus_url = (milvus_url or os.getenv("MILVUS_URL", "http://127.0.0.1:19530") or "").strip().rstrip("/")
    resolved_milvus_db = (milvus_db_name or os.getenv("MILVUS_DB_NAME", "") or "").strip()
    env_milvus_cmd = os.getenv("MILVUS_BACKUP_CMD", "").strip()
    effective_milvus_cmd = (
        list(milvus_backup_cmd)
        if milvus_backup_cmd
        else (shlex.split(env_milvus_cmd, posix=(os.name != "nt")) if env_milvus_cmd else None)
    )
    resolved_ws, artifact_store_dir, mirrors_dir = _resolve_local_store_paths(
        workspace_dir=workspace_dir,
        delivery_dir=delivery_dir,
        repo_mirrors_dir=repo_mirrors_dir,
    )
    milvus_step = (
        BackupStep(name="milvus_export", kind="command", artifact_name=f"milvus_{safe_ts}.tar.gz", command=effective_milvus_cmd, metadata={"mode": "backup_cmd"})
        if effective_milvus_cmd
        else BackupStep(name="milvus_export", kind="milvus_export", artifact_name=f"milvus_{safe_ts}.json", metadata={"mode": "rest_export", "url": resolved_milvus_url, "db_name": resolved_milvus_db})
    )
    steps = [
        BackupStep(name="postgres", kind="command", artifact_name=f"postgres_{safe_ts}.sql", command=_build_postgres_command(compose, postgres_user=postgres_user, postgres_db=postgres_db)),
        BackupStep(name="qdrant_snapshot", kind="qdrant_snapshot", artifact_name=f"qdrant_{safe_ts}.snapshot", metadata={"url": resolved_qdrant_url, "collection": safe_collection}),
        _build_neo4j_step(compose, timestamp=safe_ts, neo4j_mode=neo4j_mode, neo4j_database=neo4j_database),
        milvus_step,
        _build_seaweedfs_step(compose, timestamp=safe_ts, minio_data_dir=minio_data_dir),
        _build_redis_step(compose, timestamp=safe_ts),
        _build_vault_step(compose, timestamp=safe_ts, vault_path=vault_path, transport=transport),
        BackupStep(name="workspace_archive", kind="archive", artifact_name=f"workspace_{safe_ts}.tar.gz", source_path=str(resolved_ws)),
        BackupStep(name="artifact_store_archive", kind="archive", artifact_name=f"artifact_store_{safe_ts}.tar.gz", source_path=str(artifact_store_dir)),
        BackupStep(name="repo_mirrors_archive", kind="archive", artifact_name=f"repo_mirrors_{safe_ts}.tar.gz", source_path=str(mirrors_dir)),
    ]
    wal_info = _inspect_wal_archive(wal_archive_dir)
    if wal_info["path"]:
        steps.append(BackupStep(name="wal_archive", kind="archive", artifact_name=f"wal_archive_{safe_ts}.tar.gz", source_path=str(wal_info["path"]), metadata=wal_info))
    return steps


def _write_tar_gz(destination: Path, writer: Any) -> tuple[int, str]:
    fd, tmp_path = _open_unique_temp(destination)
    try:
        with os.fdopen(fd, "wb") as raw_fh, tarfile.open(fileobj=raw_fh, mode="w:gz") as tar:
            writer(tar)
        os.replace(tmp_path, destination)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
    return destination.stat().st_size, sha256_file(destination)


def _archive_directory(source: Path, destination: Path) -> dict[str, Any]:
    if _is_reparse_or_symlink(source) or _is_reparse_or_symlink(destination):
        return {"status": "error", "error": f"unsafe_symlink_or_reparse:{source}"}
    if not source.exists():
        return {"status": "skipped", "reason": f"missing:{source}"}
    if _is_dest_inside_source(source, destination):
        return {"status": "error", "error": f"destination_inside_source:{destination}"}

    def _populate(tar: tarfile.TarFile) -> None:
        tar.add(source, arcname=source.name, recursive=False, filter=_tar_regular_or_dir_filter)
        if source.is_file():
            return
        for root, dirs, files in os.walk(source, followlinks=False):
            root_path = Path(root)
            for name in [*dirs, *files]:
                child = root_path / name
                if _is_reparse_or_symlink(child):
                    raise ValueError(f"unsafe_symlink_or_reparse:{child}")
                tar.add(child, arcname=(Path(source.name) / child.relative_to(source)).as_posix(), recursive=False, filter=_tar_regular_or_dir_filter)

    try:
        size_bytes, digest = _write_tar_gz(destination, _populate)
    except ValueError as exc:
        return {"status": "error", "error": str(exc)}
    return {"status": "ok", "artifact": destination.name, "size_bytes": size_bytes, "sha256": digest}


def _archive_host_state(source: Path, destination: Path) -> dict[str, Any]:
    """Archive only declared Mission Control state files (skips sandbox/dep-cache)."""
    if _is_reparse_or_symlink(source) or _is_reparse_or_symlink(destination):
        return {"status": "error", "error": f"unsafe_symlink_or_reparse:{source}"}
    if not source.exists():
        return {"status": "skipped", "reason": f"missing:{source}"}
    if _is_dest_inside_source(source, destination):
        return {"status": "error", "error": f"destination_inside_source:{destination}"}
    present: list[tuple[str, bool]] = []
    missing_files: list[str] = []
    total_bytes = 0
    for rel, dpapi in _HOST_STATE_FILES:
        candidate = source / rel
        if _is_reparse_or_symlink(candidate) or _is_reparse_or_symlink(candidate.parent):
            return {"status": "error", "error": f"unsafe_symlink_or_reparse:{candidate}"}
        if candidate.is_file():
            total_bytes += candidate.stat().st_size
            present.append((rel, dpapi))
        else:
            missing_files.append(rel)
    if not present:
        return {"status": "skipped", "reason": f"no_host_state_files:{source}", "missing_files": missing_files}
    if total_bytes > _MAX_HOST_STATE_BYTES:
        return {"status": "error", "error": f"host_state_archive_exceeds_limit:{total_bytes}"}

    def _populate(tar: tarfile.TarFile) -> None:
        for rel, _ in present:
            tar.add(source / rel, arcname=rel, recursive=False, filter=_tar_regular_or_dir_filter)

    size_bytes, digest = _write_tar_gz(destination, _populate)
    return {"status": "ok", "artifact": destination.name, "size_bytes": size_bytes, "sha256": digest, "files_archived": [rel for rel, _ in present], "missing_files": missing_files, "same_user_dpapi_only": any(dpapi for _, dpapi in present)}


def _http_json_request(
    url: str,
    *,
    method: str = "POST",
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = 120,
) -> dict[str, Any]:
    req_headers = {"Accept": "application/json", **(headers or {})}
    data: bytes | None = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        req_headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)  # noqa: S310
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310  # nosec B310
        body = resp.read()
    parsed = json.loads(body.decode("utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError(f"expected JSON object from {url}")
    return parsed


def _backup_qdrant_snapshot(step: BackupStep, destination: Path) -> dict[str, Any]:
    meta = step.metadata or {}
    base_url = str(meta.get("url", "http://127.0.0.1:6333")).rstrip("/")
    collection = _validate_safe_segment(str(meta.get("collection", "")), label="qdrant_collection")
    headers: dict[str, str] = {}
    api_key = os.getenv("QDRANT_API_KEY", "").strip()
    if api_key:
        headers["api-key"] = api_key
    quoted_col = urllib.parse.quote(collection, safe="")
    create_url = f"{base_url}/collections/{quoted_col}/snapshots"
    try:
        created = _http_json_request(create_url, method="POST", payload={}, headers=headers)
        snapshot_name = _validate_safe_segment(
            str((created.get("result") or {}).get("name", "")), label="qdrant_snapshot_name"
        )
        quoted_snap = urllib.parse.quote(snapshot_name, safe="")
        download_url = f"{base_url}/collections/{quoted_col}/snapshots/{quoted_snap}"
        req = urllib.request.Request(download_url, headers=headers, method="GET")  # noqa: S310
        with urllib.request.urlopen(req, timeout=600) as resp, destination.open("wb") as out:  # noqa: S310  # nosec B310
            while chunk := resp.read(1024 * 1024):
                out.write(chunk)
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ValueError, OSError) as exc:
        destination.unlink(missing_ok=True)
        return {"status": "error", "error": f"qdrant_snapshot_failed: {exc}"}
    size_bytes = destination.stat().st_size
    if size_bytes == 0:
        destination.unlink(missing_ok=True)
        return {"status": "error", "error": "qdrant_snapshot_empty"}
    return {
        "status": "ok",
        "artifact": destination.name,
        "snapshot_name": snapshot_name,
        "size_bytes": size_bytes,
        "sha256": sha256_file(destination),
    }


def _neo4j_auth_headers() -> dict[str, str]:
    import base64

    user = os.getenv("NEO4J_USERNAME", "").strip()
    password = os.getenv("NEO4J_PASSWORD", "").strip()
    if not (user and password):
        return {}
    token = base64.b64encode(f"{user}:{password}".encode()).decode("ascii")
    return {"Authorization": f"Basic {token}"}


def _backup_neo4j_cypher_json(step: BackupStep, destination: Path) -> dict[str, Any]:
    meta = step.metadata or {}
    base_url = str(meta.get("url", "http://127.0.0.1:7474")).rstrip("/")
    db = _validate_safe_segment(str(meta.get("database", "neo4j")), label="neo4j_database")
    tx_url = f"{base_url}/db/{urllib.parse.quote(db, safe='')}/tx/commit"
    payload = {"statements": [
        {"statement": "MATCH (n) RETURN elementId(n) AS id, labels(n) AS labels, properties(n) AS props"},
        {"statement": "MATCH (a)-[r]->(b) RETURN elementId(r) AS id, type(r) AS type, elementId(a) AS start_id, elementId(b) AS end_id, properties(r) AS props"},
    ]}
    try:
        data = _http_json_request(tx_url, method="POST", payload=payload, headers=_neo4j_auth_headers(), timeout=300)
        errors = data.get("errors") or []
        if errors:
            return {"status": "error", "error": f"neo4j_cypher_errors: {errors[:3]}"}
        results = data.get("results") or []
        if len(results) < 2:
            return {"status": "error", "error": "neo4j_cypher_incomplete_response"}
        nodes = [row.get("row") for row in (results[0].get("data") or [])]
        rels = [row.get("row") for row in (results[1].get("data") or [])]
        export_doc = {"schema_version": "neo4j_cypher_export.v1", "database": db, "nodes": nodes, "relationships": rels}
        destination.write_text(json.dumps(export_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ValueError, OSError) as exc:
        destination.unlink(missing_ok=True)
        return {"status": "error", "error": f"neo4j_export_failed: {exc}"}
    return {"status": "ok", "artifact": destination.name, "node_count": len(nodes), "relationship_count": len(rels), "size_bytes": destination.stat().st_size, "sha256": sha256_file(destination)}


def _milvus_post(url: str, payload: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
    resp = _http_json_request(url, method="POST", payload=payload, headers=headers, timeout=300)
    code = resp.get("code", 0)
    if code not in (0, None):
        raise ValueError(f"milvus error code {code} at {url}: {resp.get('message', '')}")
    return resp


def _export_milvus_collection(base_url: str, collection: str, *, db_name: str, headers: dict[str, str], batch_size: int = 1000) -> dict[str, Any]:
    base_payload: dict[str, Any] = {"collectionName": collection, **({"dbName": db_name} if db_name else {})}
    desc_resp = _milvus_post(f"{base_url}/v2/vectordb/collections/describe", base_payload, headers)
    entities: list[dict[str, Any]] = []
    offset = 0
    while True:
        page = _milvus_post(f"{base_url}/v2/vectordb/entities/query", {**base_payload, "filter": "", "outputFields": ["*"], "limit": batch_size, "offset": offset}, headers)
        rows = page.get("data")
        if not isinstance(rows, list):
            raise ValueError(f"invalid milvus query payload for collection {collection!r}")
        entities.extend(rows)
        if len(rows) < batch_size:
            break
        offset += len(rows)
    return {"name": collection, "schema": desc_resp.get("data") or {}, "entities": entities}


def _backup_milvus_export(step: BackupStep, destination: Path) -> dict[str, Any]:
    meta = step.metadata or {}
    base_url = str(meta.get("url", "http://127.0.0.1:19530")).rstrip("/")
    db_name = str(meta.get("db_name", "")).strip()
    token = os.getenv("MILVUS_TOKEN", "").strip()
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    list_payload: dict[str, Any] = {"dbName": db_name} if db_name else {}
    try:
        names = _milvus_post(f"{base_url}/v2/vectordb/collections/list", list_payload, headers).get("data")
        if not isinstance(names, list):
            return {"status": "error", "error": "milvus_invalid_collection_list"}
        collections = [_export_milvus_collection(base_url, str(name), db_name=db_name, headers=headers) for name in names]
        export_doc = {"schema_version": "milvus_export.v1", "database": db_name or "default", "collections": collections}
        destination.write_text(json.dumps(export_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ValueError, OSError) as exc:
        destination.unlink(missing_ok=True)
        return {"status": "error", "error": f"milvus_export_failed: {exc}"}
    return {"status": "ok", "artifact": destination.name, "collection_count": len(collections), "entity_count": sum(len(col["entities"]) for col in collections), "size_bytes": destination.stat().st_size, "sha256": sha256_file(destination)}


def _build_subprocess_env(step: BackupStep) -> dict[str, str]:
    env: dict[str, str] = {}
    allowed = set(_MINIMAL_OS_ENV_VARS) | set(step.env_forward)
    if step.name == "postgres":
        allowed.update(k for k in os.environ if k.startswith("PG"))
        allowed.update(("POSTGRES_USER", "POSTGRES_DB", "POSTGRES_PASSWORD", "POSTGRES_HOST", "POSTGRES_PORT"))
    for key in allowed:
        if any(key.startswith(p) for p in _SENSITIVE_ENV_PREFIXES):
            continue
        if key in _SENSITIVE_ENV_KEYS and key not in step.env_forward:
            continue
        val = os.environ.get(key)
        if val is not None:
            env[key] = val
    if step.name == "redis":
        redis_overrides, _, _ = _resolve_redis_auth_and_tls()
        env.update(redis_overrides)
    return env


def _execute_command_step(step: BackupStep, destination: Path) -> dict[str, Any]:
    if not step.command:
        return {"status": "skipped", "reason": "no_command"}
    fd, tmp_path = _open_unique_temp(destination)
    try:
        with os.fdopen(fd, "wb") as out_fh:
            proc = subprocess.run(  # noqa: S603  # nosec B603
                step.command,
                stdout=out_fh,
                stderr=subprocess.PIPE,
                check=False,
                timeout=600,
                env=_build_subprocess_env(step),
            )
        if proc.returncode != 0:
            tmp_path.unlink(missing_ok=True)
            return {
                "status": "error",
                "returncode": proc.returncode,
                "stderr": (proc.stderr or b"").decode("utf-8", errors="replace")[:500],
            }
        if tmp_path.stat().st_size == 0:
            tmp_path.unlink(missing_ok=True)
            return {"status": "error", "error": "empty_backup_artifact"}
        os.replace(tmp_path, destination)
    except (subprocess.TimeoutExpired, OSError) as exc:
        tmp_path.unlink(missing_ok=True)
        return {"status": "error", "error": f"command_failed: {exc}"}
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
    return {
        "status": "ok",
        "artifact": destination.name,
        "size_bytes": destination.stat().st_size,
        "sha256": sha256_file(destination),
    }


def _execute_step(step: BackupStep, destination: Path) -> dict[str, Any]:
    if step.kind == "host_state_archive" and step.source_path:
        return _archive_host_state(Path(step.source_path), destination)
    if step.kind == "archive" and step.source_path:
        return _archive_directory(Path(step.source_path), destination)
    if step.kind == "qdrant_snapshot":
        return _backup_qdrant_snapshot(step, destination)
    if step.kind == "neo4j_cypher_json":
        return _backup_neo4j_cypher_json(step, destination)
    if step.kind == "milvus_export":
        return _backup_milvus_export(step, destination)
    return _execute_command_step(step, destination)


def _encrypt_artifact(
    plaintext_path: Path,
    *,
    installation_id: str,
    backup_ts: str,
    passphrase: str | None,
    kek: bytes | None,
    key_id: str,
) -> tuple[Path, dict[str, Any]]:
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from shared_runtime.backup_encryption import encrypt_file_envelope

    enc_path = plaintext_path.with_name(f"{plaintext_path.name}.enc")
    try:
        meta = encrypt_file_envelope(
            plaintext_path,
            enc_path,
            installation_id=installation_id,
            backup_ts=backup_ts,
            artifact_name=plaintext_path.name,
            passphrase=passphrase,
            kek=kek,
            key_id=key_id,
        )
    except BaseException:
        enc_path.unlink(missing_ok=True)
        raise
    finally:
        plaintext_path.unlink(missing_ok=True)
    return enc_path, meta


def run_backup(
    *,
    output_dir: Path,
    compose_file: Path,
    execute: bool = False,
    transport: str = "compose",
    consistency: str = "crash_consistent",
    snapshot_epoch: str | None = None,
    pg_lsn: str | None = None,
    qdrant_collection: str = "mission_knowledge",
    qdrant_url: str | None = None,
    milvus_url: str | None = None,
    milvus_db_name: str | None = None,
    milvus_backup_cmd: list[str] | None = None,
    neo4j_mode: str | None = None,
    neo4j_database: str | None = None,
    postgres_user: str | None = None,
    postgres_db: str | None = None,
    vault_path: Path | None = None,
    workspace_dir: Path | None = None,
    delivery_dir: Path | None = None,
    repo_mirrors_dir: Path | None = None,
    minio_data_dir: Path | None = None,
    wal_archive_dir: Path | None = None,
    encrypt: bool = False,
    timestamp: str | None = None,
) -> dict[str, Any]:
    """Run or dry-run the full-stack backup and emit a SHA-256 manifest."""
    if consistency not in {"application_consistent", "crash_consistent"}:
        raise ValueError(f"unsupported consistency mode: {consistency!r}")
    clean_epoch: str | None = None
    if snapshot_epoch is not None:
        if any(ord(c) < 32 or ord(c) == 127 for c in snapshot_epoch):
            raise ValueError(f"invalid snapshot_epoch: {snapshot_epoch!r}")
        clean_epoch = snapshot_epoch.strip()
        if not clean_epoch:
            raise ValueError(f"invalid snapshot_epoch: {snapshot_epoch!r}")
    if consistency == "application_consistent" and not clean_epoch:
        raise ValueError("application_consistent backup requires --snapshot-epoch")
    clean_lsn: str | None = None
    if pg_lsn is not None:
        if any(ord(c) < 32 or ord(c) == 127 for c in pg_lsn):
            raise ValueError(f"invalid pg_lsn: {pg_lsn!r}")
        clean_lsn = pg_lsn.strip()
        if not _PG_LSN_RE.fullmatch(clean_lsn):
            raise ValueError(f"invalid pg_lsn: {pg_lsn!r}")
    passphrase, kek, key_id = (
        _resolve_encryption_credentials() if encrypt else (None, None, "default")
    )
    installation_id = os.getenv("INSTALLATION_ID", "local-default").strip() or "local-default"
    ts = _validate_safe_segment(
        timestamp if timestamp is not None else datetime.now(UTC).strftime("%Y%m%d_%H%M%S"),
        label="timestamp",
    )
    plan = build_backup_plan(
        output_dir=output_dir, compose_file=compose_file, timestamp=ts, transport=transport,
        qdrant_collection=qdrant_collection, qdrant_url=qdrant_url, milvus_url=milvus_url,
        milvus_db_name=milvus_db_name, milvus_backup_cmd=milvus_backup_cmd, neo4j_mode=neo4j_mode,
        neo4j_database=neo4j_database, postgres_user=postgres_user, postgres_db=postgres_db,
        vault_path=vault_path, workspace_dir=workspace_dir, delivery_dir=delivery_dir,
        repo_mirrors_dir=repo_mirrors_dir, minio_data_dir=minio_data_dir, wal_archive_dir=wal_archive_dir,
    )
    entries: list[dict[str, Any]] = []
    if execute:
        output_dir.mkdir(parents=True, exist_ok=True)
    for step in plan:
        dest = output_dir / step.artifact_name
        if not execute:
            entries.append({"name": step.name, "kind": step.kind, "artifact": f"{step.artifact_name}.enc" if encrypt else step.artifact_name, "status": "dry_run", "command": step.command, "source_path": step.source_path, "env_forward": list(step.env_forward), "metadata": step.metadata})
            continue
        try:
            result = _execute_step(step, dest)
        except BaseException:
            if encrypt:
                dest.unlink(missing_ok=True)
            raise
        if encrypt and result.get("status") == "ok" and dest.is_file():
            enc_path, enc_meta = _encrypt_artifact(dest, installation_id=installation_id, backup_ts=ts, passphrase=passphrase, kek=kek, key_id=key_id)
            result = {**result, "artifact": enc_path.name, "plaintext_sha256": enc_meta["artifact_sha256"], "sha256": enc_meta["ciphertext_sha256"], "size_bytes": enc_meta["ciphertext_bytes"], "encrypted": True, "encryption": enc_meta}
        elif encrypt:
            dest.unlink(missing_ok=True)
        entries.append({"name": step.name, "kind": step.kind, **result})

    host_state = _inspect_host_state(_discover_host_state_dir(vault_path, transport=transport))
    manifest: dict[str, Any] = {
        "schema_version": "full_stack_backup_manifest.v1", "generated_at": datetime.now(UTC).isoformat(),
        "timestamp": ts, "dry_run": not execute, "transport": transport, "consistency": consistency,
        "snapshot_epoch": clean_epoch, "pg_lsn": clean_lsn, "host_state": host_state,
        "wal_archive": _inspect_wal_archive(wal_archive_dir), "encrypted": encrypt,
        "output_dir": str(output_dir), "steps": entries,
    }
    if encrypt:
        manifest["encryption_mode"] = "kek" if kek is not None else "passphrase"
    if execute:
        manifest_name = f"manifest_{ts}.json"
        manifest_path = output_dir / manifest_name
        manifest_bytes = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
        if encrypt:
            final_enc = output_dir / f"{manifest_name}.enc"
            with tempfile.TemporaryDirectory(dir=output_dir, prefix=".tf_manifest_") as tmp_dir:
                tmp_manifest, tmp_enc = Path(tmp_dir) / manifest_name, Path(tmp_dir) / f"{manifest_name}.enc"
                try:
                    tmp_fd = os.open(tmp_manifest, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
                    with os.fdopen(tmp_fd, "wb") as fh:
                        fh.write(manifest_bytes)
                    enc_created, enc_meta = _encrypt_artifact(tmp_manifest, installation_id=installation_id, backup_ts=ts, passphrase=passphrase, kek=kek, key_id=key_id)
                    os.replace(enc_created, final_enc)
                except BaseException:
                    tmp_enc.unlink(missing_ok=True)
                    final_enc.unlink(missing_ok=True)
                    raise
                finally:
                    tmp_manifest.unlink(missing_ok=True)
            manifest["manifest_file"], manifest["manifest_sha256"] = final_enc.name, enc_meta["ciphertext_sha256"]
        else:
            fd, tmp_m = _open_unique_temp(manifest_path)
            try:
                with os.fdopen(fd, "wb") as fh:
                    fh.write(manifest_bytes)
                    fh.flush()
                    os.fsync(fh.fileno())
                os.replace(tmp_m, manifest_path)
            except BaseException:
                tmp_m.unlink(missing_ok=True)
                raise
            manifest["manifest_file"], manifest["manifest_sha256"] = manifest_path.name, hashlib.sha256(manifest_bytes).hexdigest()
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Orchestrate full-stack manifest-hashed backups (dry-run by default).")
    parser.add_argument("--output-dir", type=Path, default=REPO_ROOT / "backups", help="Target directory for backup artifacts and manifest.")
    parser.add_argument("--compose-file", type=Path, default=REPO_ROOT / "deploy" / "docker-compose.yaml", help="Docker Compose file path.")
    parser.add_argument("--transport", choices=("compose", "direct"), default="compose")
    parser.add_argument("--consistency", choices=("application_consistent", "crash_consistent"), default="crash_consistent")
    parser.add_argument("--snapshot-epoch", default=None)
    parser.add_argument("--pg-lsn", default=None)
    parser.add_argument("--minio-data-dir", type=Path, default=None)
    parser.add_argument("--wal-archive-dir", type=Path, default=None)
    parser.add_argument("--encrypt", action="store_true", default=False, help="Encrypt artifacts & manifest via BACKUP_ENCRYPTION_PASSPHRASE or BACKUP_ENCRYPTION_KEK_HEX.")
    parser.add_argument("--qdrant-collection", default="mission_knowledge")
    parser.add_argument("--qdrant-url", default=None)
    parser.add_argument("--milvus-url", default=None)
    parser.add_argument("--milvus-db-name", default=None)
    parser.add_argument("--neo4j-mode", choices=("dump", "apoc_json", "cypher_json"), default=None)
    parser.add_argument("--neo4j-database", default=None)
    parser.add_argument("--postgres-user", default=None)
    parser.add_argument("--postgres-db", default=None)
    parser.add_argument("--vault-path", type=Path, default=None)
    parser.add_argument("--workspace-dir", type=Path, default=None)
    parser.add_argument("--delivery-dir", type=Path, default=None)
    parser.add_argument("--repo-mirrors-dir", type=Path, default=None)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", default=True, help="Print backup plan without executing commands (default).")
    group.add_argument("--execute", action="store_true", default=False, help="Execute live backup commands and write SHA-256 manifest.")
    args = parser.parse_args(argv)
    try:
        manifest = run_backup(
            output_dir=args.output_dir, compose_file=args.compose_file, execute=bool(args.execute),
            transport=args.transport, consistency=args.consistency, snapshot_epoch=args.snapshot_epoch,
            pg_lsn=args.pg_lsn, qdrant_collection=args.qdrant_collection, qdrant_url=args.qdrant_url,
            milvus_url=args.milvus_url, milvus_db_name=args.milvus_db_name, neo4j_mode=args.neo4j_mode,
            neo4j_database=args.neo4j_database, postgres_user=args.postgres_user, postgres_db=args.postgres_db,
            vault_path=args.vault_path, workspace_dir=args.workspace_dir, delivery_dir=args.delivery_dir,
            repo_mirrors_dir=args.repo_mirrors_dir, minio_data_dir=args.minio_data_dir,
            wal_archive_dir=args.wal_archive_dir, encrypt=bool(args.encrypt),
        )
    except (ValueError, RuntimeError, OSError, tarfile.TarError) as exc:
        print(json.dumps({"error": _redact_urls(str(exc))}), file=sys.stderr)
        return 1
    if args.encrypt:
        output_doc: dict[str, Any] = {
            "schema_version": manifest["schema_version"],
            "timestamp": manifest["timestamp"],
            "dry_run": manifest["dry_run"],
            "encrypted": True,
            "encryption_mode": manifest.get("encryption_mode"),
            "manifest_file": manifest.get("manifest_file"),
            "manifest_sha256": manifest.get("manifest_sha256"),
            "steps": [
                {"name": s["name"], "kind": s["kind"], "status": s["status"], "artifact": s.get("artifact")}
                for s in manifest["steps"]
            ],
        }
    else:
        output_doc = _redact_urls(manifest)
    print(json.dumps(output_doc, indent=2, sort_keys=True))
    return 1 if any(step.get("status") == "error" for step in manifest["steps"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
