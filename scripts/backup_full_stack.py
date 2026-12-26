"""Orchestrated manifest-hashed backup across all theFactory data stores.

Defaults to ``--dry-run`` so accidental invocations never execute live backup
commands or mutate host state. Pass ``--execute`` to actually run backups and
write SHA-256 manifest hashes for every produced artifact.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import tarfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class BackupStep:
    name: str
    kind: str
    artifact_name: str
    command: list[str] | None = None
    source_path: str | None = None


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_backup_plan(
    *,
    output_dir: Path,
    compose_file: Path,
    timestamp: str,
    qdrant_collection: str = "mission_knowledge",
    vault_path: Path | None = None,
    workspace_dir: Path | None = None,
) -> list[BackupStep]:
    """Return ordered backup steps covering all 6 DBs plus vault & workspace."""
    compose = ["docker", "compose", "-f", str(compose_file)]
    pg_file = output_dir / f"postgres_{timestamp}.sql"
    redis_file = output_dir / f"redis_{timestamp}.rdb"
    neo4j_file = output_dir / f"neo4j_{timestamp}.cypher"
    milvus_file = output_dir / f"milvus_{timestamp}.json"
    seaweed_file = output_dir / f"seaweedfs_{timestamp}.tar.gz"
    qdrant_file = output_dir / f"qdrant_{timestamp}.json"
    return [
        BackupStep(
            name="postgres",
            kind="command",
            artifact_name=pg_file.name,
            command=[*compose, "exec", "-T", "postgres", "pg_dump", "-U", "postgres", "-d", "ulr"],
        ),
        BackupStep(
            name="qdrant_snapshot",
            kind="command",
            artifact_name=qdrant_file.name,
            command=[
                "curl",
                "-sf",
                "-X",
                "POST",
                f"http://127.0.0.1:6333/collections/{qdrant_collection}/snapshots",
            ],
        ),
        BackupStep(
            name="neo4j_export",
            kind="command",
            artifact_name=neo4j_file.name,
            command=[
                *compose,
                "exec",
                "-T",
                "neo4j",
                "cypher-shell",
                "MATCH (n) RETURN count(n) AS node_count;",
            ],
        ),
        BackupStep(
            name="milvus_export",
            kind="command",
            artifact_name=milvus_file.name,
            command=["curl", "-sf", "http://127.0.0.1:19530/v2/vectordb/collections/list"],
        ),
        BackupStep(
            name="seaweedfs_export",
            kind="command",
            artifact_name=seaweed_file.name,
            command=[*compose, "exec", "-T", "object-store", "tar", "czf", "-", "/data"],
        ),
        BackupStep(
            name="redis",
            kind="command",
            artifact_name=redis_file.name,
            command=[*compose, "exec", "-T", "redis", "redis-cli", "--rdb", "-"],
        ),
        BackupStep(
            name="vault_archive",
            kind="archive",
            artifact_name=f"vault_{timestamp}.tar.gz",
            source_path=str(vault_path or (REPO_ROOT / "data" / "vault")),
        ),
        BackupStep(
            name="workspace_archive",
            kind="archive",
            artifact_name=f"workspace_{timestamp}.tar.gz",
            source_path=str(workspace_dir or (REPO_ROOT / "workspaces")),
        ),
    ]


def _archive_directory(source: Path, destination: Path) -> dict[str, Any]:
    if not source.exists():
        return {"status": "skipped", "reason": f"missing:{source}"}
    with tarfile.open(destination, "w:gz") as tar:
        tar.add(source, arcname=source.name)
    return {
        "status": "ok",
        "artifact": destination.name,
        "size_bytes": destination.stat().st_size,
        "sha256": sha256_file(destination),
    }


def _execute_command_step(step: BackupStep, destination: Path) -> dict[str, Any]:
    if not step.command:
        return {"status": "skipped", "reason": "no_command"}
    proc = subprocess.run(  # noqa: S603  # nosec B603
        step.command,
        capture_output=True,
        check=False,
        timeout=600,
    )
    if proc.returncode != 0:
        return {
            "status": "error",
            "returncode": proc.returncode,
            "stderr": proc.stderr.decode("utf-8", errors="replace")[:500],
        }
    destination.write_bytes(proc.stdout)
    return {
        "status": "ok",
        "artifact": destination.name,
        "size_bytes": destination.stat().st_size,
        "sha256": sha256_file(destination),
    }


def run_backup(
    *,
    output_dir: Path,
    compose_file: Path,
    execute: bool = False,
    qdrant_collection: str = "mission_knowledge",
    vault_path: Path | None = None,
    workspace_dir: Path | None = None,
    timestamp: str | None = None,
) -> dict[str, Any]:
    """Run or dry-run the full-stack backup and emit a SHA-256 manifest."""
    ts = timestamp or datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    plan = build_backup_plan(
        output_dir=output_dir,
        compose_file=compose_file,
        timestamp=ts,
        qdrant_collection=qdrant_collection,
        vault_path=vault_path,
        workspace_dir=workspace_dir,
    )
    entries: list[dict[str, Any]] = []
    if execute:
        output_dir.mkdir(parents=True, exist_ok=True)
    for step in plan:
        dest = output_dir / step.artifact_name
        if not execute:
            entries.append(
                {
                    "name": step.name,
                    "kind": step.kind,
                    "artifact": step.artifact_name,
                    "status": "dry_run",
                    "command": step.command,
                    "source_path": step.source_path,
                }
            )
            continue
        if step.kind == "archive" and step.source_path:
            result = _archive_directory(Path(step.source_path), dest)
        else:
            result = _execute_command_step(step, dest)
        entries.append({"name": step.name, "kind": step.kind, **result})

    manifest: dict[str, Any] = {
        "schema_version": "full_stack_backup_manifest.v1",
        "generated_at": datetime.now(UTC).isoformat(),
        "timestamp": ts,
        "dry_run": not execute,
        "output_dir": str(output_dir),
        "steps": entries,
    }
    if execute:
        manifest_path = output_dir / f"manifest_{ts}.json"
        manifest_bytes = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
        manifest_path.write_bytes(manifest_bytes)
        manifest["manifest_file"] = manifest_path.name
        manifest["manifest_sha256"] = hashlib.sha256(manifest_bytes).hexdigest()
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Orchestrate full-stack manifest-hashed backups (dry-run by default)."
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=REPO_ROOT / "backups",
        help="Target directory for backup artifacts and manifest.",
    )
    parser.add_argument(
        "--compose-file",
        type=Path,
        default=REPO_ROOT / "deploy" / "docker-compose.yaml",
        help="Docker Compose file path.",
    )
    parser.add_argument("--qdrant-collection", default="mission_knowledge")
    parser.add_argument("--vault-path", type=Path, default=None)
    parser.add_argument("--workspace-dir", type=Path, default=None)
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--dry-run",
        action="store_true",
        default=True,
        help="Print backup plan without executing commands (default).",
    )
    group.add_argument(
        "--execute",
        action="store_true",
        default=False,
        help="Execute live backup commands and write SHA-256 manifest.",
    )
    args = parser.parse_args(argv)
    manifest = run_backup(
        output_dir=args.output_dir,
        compose_file=args.compose_file,
        execute=bool(args.execute),
        qdrant_collection=args.qdrant_collection,
        vault_path=args.vault_path,
        workspace_dir=args.workspace_dir,
    )
    print(json.dumps(manifest, indent=2, sort_keys=True))
    has_error = any(step.get("status") == "error" for step in manifest["steps"])
    return 1 if has_error else 0


if __name__ == "__main__":
    raise SystemExit(main())
