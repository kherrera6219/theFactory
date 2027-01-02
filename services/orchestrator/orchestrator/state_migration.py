"""Phase 05 reversible v3-to-v4 state migration engine."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import subprocess
import uuid
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

MIGRATION_STATE_SCHEMA_VERSION = "1.0.0"
CURRENT_MAX_SCHEMA_VERSION = 22
MAX_STATE_FILE_BYTES = 1024 * 1024
_FILE_ATTRIBUTE_REPARSE_POINT = 0x0400

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_OPAQUE_ID_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]{0,62}[A-Za-z0-9])?$")

MigrationPhase = Literal[
    "inventoried", "exported", "verified", "restoring", "reconciling", "committed", "aborted"
]
ConsistencyLevel = Literal["application_consistent", "crash_consistent"]
FenceOwner = Literal["v3", "v4"]
Neo4jStrategy = Literal["dump", "rebuild_from_git"]

VALID_PHASES: frozenset[str] = frozenset(
    {"inventoried", "exported", "verified", "restoring", "reconciling", "committed", "aborted"}
)
VALID_CONSISTENCY_LEVELS: frozenset[str] = frozenset({"application_consistent", "crash_consistent"})
VALID_FENCE_OWNERS: frozenset[str] = frozenset({"v3", "v4"})
VALID_TRANSITIONS: dict[str, frozenset[str]] = {
    "inventoried": frozenset({"exported", "aborted"}),
    "exported": frozenset({"verified", "aborted"}),
    "verified": frozenset({"restoring", "aborted"}),
    "restoring": frozenset({"reconciling", "aborted"}),
    "reconciling": frozenset({"committed", "aborted"}),
    "committed": frozenset(),
    "aborted": frozenset(),
}

PILLAR_TABLE_GROUPS: dict[str, tuple[str, ...]] = {
    "pillar_1_git_bindings": ("project_repo_bindings",),
    "pillar_2_sprints_merge_queue": ("project_sprints", "project_sprint_items", "project_merge_queue"),
    "pillar_3_contract_epics": ("project_epics", "project_epic_components"),
    "pillar_4_reviews_workflows": ("mission_review_batches", "project_workflow_recordings"),
    "pillar_5_to_7_nightshift": ("nightshift_project_policies", "nightshift_runs", "nightshift_proposals"),
    "v022_spend_reservations": ("llm_spend_reservations",),
}
PILLAR_V018_V022_TABLES: tuple[str, ...] = tuple(
    tbl for group in PILLAR_TABLE_GROUPS.values() for tbl in group
)
APPDATA_HOST_FILES: tuple[str, ...] = (
    "vault/vault.json", "vault/vault-admin-key.dpapi", "backend.env", "embedded-port.json", "bound-repos.json",
)
_DPAPI_ONLY_FILES: frozenset[str] = frozenset({"vault/vault-admin-key.dpapi"})
_UNDECLARED_STORE_DIRS: tuple[str, ...] = ("minio-data", "postgres-wal-archive")
_TERMINAL_MISSION_STATES: frozenset[str] = frozenset({"COMPLETE", "FAILED", "CANCELLED", "ERASED"})


class MigrationError(RuntimeError):
    """Base error for Phase 05 state migration failures."""


class MigrationPolicyError(MigrationError):
    """Raised when a migration policy gate rejects an unsafe transition or cutover."""


class MigrationQuiesceError(MigrationError):
    """Raised when quiesce barrier preconditions are not satisfied."""


class MigrationFenceError(MigrationError):
    """Raised when a stale or unauthorized writer violates workspace fencing."""


class MigrationWorktreeSafetyError(MigrationError):
    """Raised when raw Git worktree pointer files would be copied unsafely."""


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def validate_hex64(value: str, *, label: str) -> str:
    """Validate a 64-character lowercase SHA-256 hex digest."""
    if not isinstance(value, str) or not _HEX64_RE.fullmatch(value):
        raise MigrationPolicyError(f"{label} must be 64 lowercase hex characters")
    return value


def validate_opaque_id(value: str, *, label: str) -> str:
    """Validate a safe identifier without path separators or control characters."""
    if not isinstance(value, str) or not _OPAQUE_ID_RE.fullmatch(value):
        raise MigrationPolicyError(f"invalid {label}: {value!r}")
    return value


def is_reparse_or_symlink(path: Path) -> bool:
    """Return True if path is a symlink or Windows NTFS reparse point."""
    try:
        st = os.lstat(path)
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    file_attrs = getattr(st, "st_file_attributes", 0)
    return bool(file_attrs & _FILE_ATTRIBUTE_REPARSE_POINT)


def _reject_symlink_chain(path: Path) -> None:
    """Raise MigrationPolicyError if path or any existing ancestor is a symlink/reparse point."""
    candidate = path.expanduser()
    for part in (candidate, *candidate.parents):
        if is_reparse_or_symlink(part):
            raise MigrationPolicyError(f"refusing symlink or reparse point: {part}")


def _sha256_file_if_regular(path: Path) -> tuple[int, str | None]:
    if is_reparse_or_symlink(path) or not path.is_file():
        return 0, None
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            size += len(chunk)
            digest.update(chunk)
    return size, digest.hexdigest()


def write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    """Atomically write JSON with fsync and symlink/reparse protection."""
    _reject_symlink_chain(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    raw = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    flags |= getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(tmp_path, flags, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        if os.name == "posix":
            os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, path)
    except BaseException:
        if tmp_path.exists() or is_reparse_or_symlink(tmp_path):
            tmp_path.unlink(missing_ok=True)
        raise


def read_json_safe(path: Path, *, max_bytes: int = MAX_STATE_FILE_BYTES) -> dict[str, Any]:
    """Read a regular non-symlink JSON file capped at ``max_bytes``."""
    _reject_symlink_chain(path)
    st = os.lstat(path)
    if not stat.S_ISREG(st.st_mode):
        raise MigrationPolicyError(f"expected regular file: {path}")
    if st.st_size > max_bytes:
        raise MigrationPolicyError(f"file exceeds size cap ({st.st_size} > {max_bytes}): {path}")
    raw = path.read_bytes()
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise MigrationPolicyError(f"expected JSON object in {path}")
    return data


def _check_non_negative_int(value: Any, *, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise MigrationPolicyError(f"{label} must be a non-negative integer")
    return value


def _validate_iso_timestamp(value: str, *, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise MigrationPolicyError(f"{label} must be a non-empty ISO-8601 timestamp")
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise MigrationPolicyError(f"invalid {label}: {value!r}") from exc
    return value


@dataclass(frozen=True)
class HostStateArtifact:
    rel_path: str
    exists: bool
    size_bytes: int
    sha256: str | None
    same_user_dpapi_only: bool
    note: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class GitStoreInventory:
    bare_mirrors: tuple[str, ...]
    workspaces: tuple[str, ...]
    unsafe_worktree_pointers: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "bare_mirrors": list(self.bare_mirrors),
            "workspaces": list(self.workspaces),
            "unsafe_worktree_pointers": list(self.unsafe_worktree_pointers),
        }


@dataclass(frozen=True)
class InstallationInventory:
    installation_id: str
    collected_at: str
    consistency: ConsistencyLevel
    schema_version: int
    pillar_tables: dict[str, bool]
    git_stores: GitStoreInventory
    appdata_dir: str | None
    host_state_artifacts: tuple[HostStateArtifact, ...]
    undeclared_stores: dict[str, str | None]
    neo4j_strategy: Neo4jStrategy
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "installation_id": self.installation_id,
            "collected_at": self.collected_at,
            "consistency": self.consistency,
            "schema_version": self.schema_version,
            "pillar_table_groups": {k: list(v) for k, v in PILLAR_TABLE_GROUPS.items()},
            "pillar_tables": dict(self.pillar_tables),
            "git_stores": self.git_stores.to_dict(),
            "appdata_dir": self.appdata_dir,
            "host_state_artifacts": [item.to_dict() for item in self.host_state_artifacts],
            "undeclared_stores": dict(self.undeclared_stores),
            "neo4j_strategy": self.neo4j_strategy,
            "notes": list(self.notes),
        }


def discover_appdata_dir(explicit: Path | None = None) -> Path | None:
    """Locate ``%APPDATA%\\theFactory Mission Control`` when present."""
    if explicit is not None:
        return explicit
    appdata = os.getenv("APPDATA", "").strip()
    if appdata:
        candidate = Path(appdata) / "theFactory Mission Control"
        if candidate.exists():
            return candidate
    return None


def _is_git_pointer_file(path: Path) -> bool:
    if is_reparse_or_symlink(path) or not path.is_file():
        return False
    try:
        head = path.read_bytes()[:256].decode("utf-8", errors="ignore").lstrip()
    except OSError:
        return False
    return head.lower().startswith("gitdir:")


def detect_worktree_git_pointers(root: Path) -> list[Path]:
    """Detect raw ``git worktree`` `.git` pointer files without following symlinks."""
    if not root.exists() or is_reparse_or_symlink(root):
        return []
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        current = Path(dirpath)
        dirnames[:] = sorted(
            d for d in dirnames if not is_reparse_or_symlink(current / d) and d != "objects"
        )
        if ".git" in filenames:
            candidate = current / ".git"
            if _is_git_pointer_file(candidate):
                found.append(candidate)
    return sorted(found)


def assert_no_raw_worktree_pointers(root: Path) -> None:
    """Refuse copying raw Git worktree `.git` pointer files across OS/drive paths."""
    pointers = detect_worktree_git_pointers(root)
    if pointers:
        listed = ", ".join(str(p) for p in pointers[:10])
        raise MigrationWorktreeSafetyError(
            f"refusing verbatim copy of {len(pointers)} raw git worktree .git pointer file(s): {listed}"
        )


def verify_bare_repo_fsck(
    repo_path: Path, *, git_bin: str = "git", timeout: int = 120
) -> dict[str, Any]:
    """Run ``git fsck --full --no-dangling`` on a bare repository mirror."""
    _reject_symlink_chain(repo_path)
    if not (repo_path / "HEAD").is_file():
        return {"repo_path": str(repo_path), "ok": False, "reason": "missing_HEAD"}
    proc = subprocess.run(  # noqa: S603  # nosec B603
        [git_bin, "-C", str(repo_path), "fsck", "--full", "--no-dangling"],
        capture_output=True,
        check=False,
        timeout=timeout,
    )
    stderr = proc.stderr.decode("utf-8", errors="replace").strip()[:500]
    return {
        "repo_path": str(repo_path),
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "stderr": stderr,
    }


def rematerialize_worktree_plan(
    bare_repo: Path, worktree_dest: Path, *, branch: str = "main"
) -> dict[str, Any]:
    """Return a safe worktree re-materialization plan avoiding raw `.git` pointer copies."""
    if not branch or branch.startswith("-") or ".." in branch:
        raise MigrationPolicyError(f"invalid branch name: {branch!r}")
    return {
        "bare_repo": str(bare_repo),
        "worktree_dest": str(worktree_dest),
        "branch": branch,
        "strategy": "rematerialize_from_bare_hub",
        "command": ["git", "-C", str(bare_repo), "worktree", "add", str(worktree_dest), branch],
    }


def _scan_git_stores(sandbox_root: Path | None) -> GitStoreInventory:
    if sandbox_root is None or not sandbox_root.exists() or is_reparse_or_symlink(sandbox_root):
        return GitStoreInventory((), (), ())
    mirrors_dir, workspaces_dir = sandbox_root / "repo-mirrors", sandbox_root / "workspaces"
    bare_mirrors = (
        tuple(sorted(p.name for p in mirrors_dir.iterdir() if not is_reparse_or_symlink(p) and p.is_dir() and p.name.endswith(".git")))
        if mirrors_dir.is_dir() and not is_reparse_or_symlink(mirrors_dir) else ()
    )
    workspaces = (
        tuple(sorted(p.name for p in workspaces_dir.iterdir() if not is_reparse_or_symlink(p) and p.is_dir()))
        if workspaces_dir.is_dir() and not is_reparse_or_symlink(workspaces_dir) else ()
    )
    pointers = tuple(str(p) for p in detect_worktree_git_pointers(workspaces_dir))
    return GitStoreInventory(bare_mirrors=bare_mirrors, workspaces=workspaces, unsafe_worktree_pointers=pointers)


def _scan_host_state_artifacts(appdata_dir: Path | None) -> tuple[HostStateArtifact, ...]:
    artifacts: list[HostStateArtifact] = []
    for rel in APPDATA_HOST_FILES:
        dpapi_only = rel in _DPAPI_ONLY_FILES
        note = "bound to originating Windows user DPAPI scope" if dpapi_only else None
        if appdata_dir is None:
            artifacts.append(HostStateArtifact(rel, False, 0, None, dpapi_only, note))
            continue
        target = appdata_dir / Path(rel)
        if is_reparse_or_symlink(target):
            artifacts.append(
                HostStateArtifact(rel, False, 0, None, dpapi_only, "skipped_symlink_or_reparse")
            )
            continue
        size, digest = _sha256_file_if_regular(target)
        artifacts.append(
            HostStateArtifact(rel, target.is_file(), size, digest, dpapi_only, note)
        )
    return tuple(artifacts)


def _detect_undeclared_stores(
    data_root: Path | None,
    minio_data_dir: Path | None,
    wal_archive_dir: Path | None,
) -> dict[str, str | None]:
    result: dict[str, str | None] = {}
    explicit_map = {"minio-data": minio_data_dir, "postgres-wal-archive": wal_archive_dir}
    for key in _UNDECLARED_STORE_DIRS:
        candidate = explicit_map.get(key)
        if candidate is None and data_root is not None:
            fallback = data_root / key
            candidate = fallback if fallback.exists() else None
        result[key] = str(candidate) if (candidate is not None and candidate.exists()) else None
    return result


def collect_installation_inventory(
    *,
    installation_id: str,
    sandbox_root: Path | None = None,
    appdata_dir: Path | None = None,
    data_root: Path | None = None,
    minio_data_dir: Path | None = None,
    wal_archive_dir: Path | None = None,
    detected_tables: Iterable[str] | None = None,
    schema_version: int = CURRENT_MAX_SCHEMA_VERSION,
    consistency: ConsistencyLevel = "crash_consistent",
    neo4j_strategy: Neo4jStrategy = "rebuild_from_git",
) -> InstallationInventory:
    """Build a complete Phase 05.1 installation inventory."""
    validate_opaque_id(installation_id, label="installation_id")
    if consistency not in VALID_CONSISTENCY_LEVELS:
        raise MigrationPolicyError(f"invalid consistency level: {consistency!r}")
    if neo4j_strategy not in ("dump", "rebuild_from_git"):
        raise MigrationPolicyError(f"invalid neo4j_strategy: {neo4j_strategy!r}")
    resolved_appdata = discover_appdata_dir(appdata_dir)
    present_set = set(detected_tables) if detected_tables is not None else set()
    pillar_tables = {tbl: (tbl in present_set) for tbl in PILLAR_V018_V022_TABLES}
    git_stores = _scan_git_stores(sandbox_root)
    host_artifacts = _scan_host_state_artifacts(resolved_appdata)
    undeclared = _detect_undeclared_stores(data_root, minio_data_dir, wal_archive_dir)
    notes: list[str] = []
    if git_stores.unsafe_worktree_pointers:
        notes.append("raw git worktree .git pointer files detected; rematerialize instead of copy")
    if undeclared.get("minio-data") or undeclared.get("postgres-wal-archive"):
        notes.append("undeclared legacy store directories detected; preserved without auto-delete")
    return InstallationInventory(
        installation_id=installation_id,
        collected_at=utc_now_iso(),
        consistency=consistency,
        schema_version=schema_version,
        pillar_tables=pillar_tables,
        git_stores=git_stores,
        appdata_dir=str(resolved_appdata) if resolved_appdata is not None else None,
        host_state_artifacts=host_artifacts,
        undeclared_stores=undeclared,
        neo4j_strategy=neo4j_strategy,
        notes=tuple(notes),
    )


@dataclass(frozen=True)
class QuiesceReport:
    quiesced: bool
    consistency: ConsistencyLevel
    nightshift_paused: bool
    workers_drained: bool
    ambiguous_spend_reservations: int
    in_flight_missions: int
    snapshot_epoch: int | None
    pg_lsn: str | None
    blockers: tuple[str, ...]
    checked_at: str

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "blockers": list(self.blockers)}


def evaluate_quiesce_barrier(
    *,
    nightshift_paused: bool,
    workers_drained: bool,
    ambiguous_spend_reservations: int,
    in_flight_missions: int = 0,
    snapshot_epoch: int | None = None,
    pg_lsn: str | None = None,
    require_quiesced: bool = True,
) -> QuiesceReport:
    """Enforce AUD-21 quiesce barrier preconditions before export or live cutover."""
    blockers: list[str] = []
    if not nightshift_paused:
        blockers.append("nightshift_not_paused")
    if not workers_drained:
        blockers.append("workers_not_drained")
    if ambiguous_spend_reservations > 0:
        blockers.append(f"ambiguous_spend_reservations:{ambiguous_spend_reservations}")
    if in_flight_missions > 0:
        blockers.append(f"in_flight_missions:{in_flight_missions}")
    if snapshot_epoch is None or snapshot_epoch < 0:
        blockers.append("missing_snapshot_epoch")
    if not pg_lsn or not pg_lsn.strip():
        blockers.append("missing_pg_lsn")
    quiesced = len(blockers) == 0
    consistency: ConsistencyLevel = "application_consistent" if quiesced else "crash_consistent"
    report = QuiesceReport(
        quiesced=quiesced,
        consistency=consistency,
        nightshift_paused=nightshift_paused,
        workers_drained=workers_drained,
        ambiguous_spend_reservations=max(0, int(ambiguous_spend_reservations)),
        in_flight_missions=max(0, int(in_flight_missions)),
        snapshot_epoch=snapshot_epoch,
        pg_lsn=pg_lsn.strip() if pg_lsn else None,
        blockers=tuple(blockers),
        checked_at=utc_now_iso(),
    )
    if require_quiesced and not quiesced:
        raise MigrationQuiesceError(
            f"quiesce barrier blocked ({consistency}): {', '.join(blockers)}"
        )
    return report


def _table_exists(cur: Any, table_name: str) -> bool:
    cur.execute("SELECT to_regclass(%s)", (f"public.{table_name}",))
    row = cur.fetchone()
    return bool(row is not None and row[0] is not None)


def query_live_quiesce_state(conn: Any) -> dict[str, Any]:
    """Query live PostgreSQL tables for AUD-21 quiesce readiness and current WAL LSN."""
    with conn.cursor() as cur:
        active_nightshift = 0
        if _table_exists(cur, "nightshift_runs"):
            cur.execute("SELECT COUNT(*) FROM public.nightshift_runs WHERE status = 'running'")
            active_nightshift = int(cur.fetchone()[0])
        active_workers = 0
        if _table_exists(cur, "agent_runtime_heartbeats"):
            cur.execute(
                "SELECT COUNT(*) FROM public.agent_runtime_heartbeats "
                "WHERE queue_depth > 0 OR jsonb_array_length(active_mission_ids_json) > 0"
            )
            active_workers = int(cur.fetchone()[0])
        ambiguous_spend = 0
        if _table_exists(cur, "llm_spend_reservations"):
            cur.execute("SELECT COUNT(*) FROM public.llm_spend_reservations WHERE state = 'ambiguous'")
            ambiguous_spend = int(cur.fetchone()[0])
        in_flight_missions = 0
        if _table_exists(cur, "missions"):
            cur.execute("SELECT COUNT(*) FROM public.missions WHERE state <> ALL(%s)", (list(_TERMINAL_MISSION_STATES),))
            in_flight_missions = int(cur.fetchone()[0])
        cur.execute("SELECT pg_current_wal_lsn()::text")
        lsn_row = cur.fetchone()
    return {
        "nightshift_paused": active_nightshift == 0,
        "workers_drained": active_workers == 0,
        "ambiguous_spend_reservations": ambiguous_spend,
        "in_flight_missions": in_flight_missions,
        "pg_lsn": str(lsn_row[0]) if lsn_row and lsn_row[0] else None,
    }


def extract_dsar_erasure_tombstones(
    events: Iterable[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Extract deduplicated ``DSAR_MISSION_ERASED`` tombstones keyed by ``mission_id``."""
    latest: dict[str, dict[str, Any]] = {}
    for event in events:
        if str(event.get("event_type") or "") != "DSAR_MISSION_ERASED":
            continue
        summary = event.get("payload_summary") or {}
        mission_id = str(
            event.get("mission_id")
            or event.get("object_id")
            or (summary.get("mission_id") if isinstance(summary, Mapping) else "")
            or ""
        ).strip()
        if not mission_id:
            continue
        entry = {
            "mission_id": mission_id,
            "event_id": str(event.get("event_id") or ""),
            "erased_at": str(event.get("created_at") or event.get("started_at") or ""),
        }
        prev = latest.get(mission_id)
        if prev is None or (entry["erased_at"], entry["event_id"]) >= (
            prev["erased_at"],
            prev["event_id"],
        ):
            latest[mission_id] = entry
    return [latest[key] for key in sorted(latest)]


def replay_dsar_erasure_tombstones(
    tombstones: Iterable[Mapping[str, Any]],
    restored_missions: Iterable[Mapping[str, Any]],
    *,
    purge_fn: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Replay ``DSAR_MISSION_ERASED`` tombstones so erased data never resurrects."""
    erased_ids = {
        str(t.get("mission_id") or "").strip()
        for t in tombstones
        if str(t.get("mission_id") or "").strip()
    }
    replayed: list[str] = []
    surviving: list[str] = []
    for mission in restored_missions:
        mission_id = str(mission.get("mission_id") or "").strip()
        if not mission_id:
            continue
        if mission_id in erased_ids:
            if purge_fn is not None:
                purge_fn(mission_id)
            replayed.append(mission_id)
        else:
            surviving.append(mission_id)
    return {
        "tombstone_count": len(erased_ids),
        "replayed_mission_ids": sorted(replayed),
        "surviving_mission_ids": sorted(surviving),
        "resurrections_prevented": len(replayed),
    }


def replay_dsar_erasure_tombstones_pg(conn: Any, *, dry_run: bool = True) -> dict[str, Any]:
    """Replay PostgreSQL ``DSAR_MISSION_ERASED`` tombstones against restored missions."""
    empty = {"tombstone_count": 0, "replayed_mission_ids": [], "resurrections_prevented": 0, "dry_run": dry_run}
    with conn.cursor() as cur:
        if not _table_exists(cur, "agent_action_events") or not _table_exists(cur, "missions"):
            return empty
        cur.execute("SELECT DISTINCT mission_id FROM public.agent_action_events WHERE event_type = 'DSAR_MISSION_ERASED' ORDER BY mission_id ASC")
        tombstone_ids = [str(row[0]) for row in (cur.fetchall() or [])]
        if not tombstone_ids:
            return empty
        cur.execute("SELECT mission_id FROM public.missions WHERE mission_id = ANY(%s) AND state <> 'ERASED' ORDER BY mission_id ASC", (tombstone_ids,))
        resurrected = [str(row[0]) for row in (cur.fetchall() or [])]
        if not dry_run and resurrected:
            cur.execute(
                "UPDATE public.missions SET prompt = '[ERASED_BY_DSAR_TOMBSTONE]', "
                "metadata_json = jsonb_build_object('dsar_erased', true), state = 'ERASED', updated_at = NOW() "
                "WHERE mission_id = ANY(%s)",
                (resurrected,),
            )
    return {
        "tombstone_count": len(tombstone_ids),
        "replayed_mission_ids": resurrected,
        "resurrections_prevented": len(resurrected),
        "dry_run": dry_run,
    }


@dataclass(frozen=True)
class MigrationStateRecord:
    """Matches ``contracts/runtime/v1/migration-state.schema.json`` exactly."""

    schema_version: str
    installation_id: str
    phase: MigrationPhase
    consistency: ConsistencyLevel
    archive_manifest_sha256: str
    cutover_epoch: int
    cutover_committed_at: str | None
    v3_terminal_seq: int | None
    v3_terminal_hash: str | None
    updated_at: str

    def validate(self) -> None:
        if self.schema_version != MIGRATION_STATE_SCHEMA_VERSION:
            raise MigrationPolicyError(
                f"unsupported migration state schema_version: {self.schema_version!r}"
            )
        validate_opaque_id(self.installation_id, label="installation_id")
        if self.phase not in VALID_PHASES:
            raise MigrationPolicyError(f"invalid migration phase: {self.phase!r}")
        if self.consistency not in VALID_CONSISTENCY_LEVELS:
            raise MigrationPolicyError(f"invalid consistency level: {self.consistency!r}")
        validate_hex64(self.archive_manifest_sha256, label="archive_manifest_sha256")
        _check_non_negative_int(self.cutover_epoch, label="cutover_epoch")
        _validate_iso_timestamp(self.updated_at, label="updated_at")
        self._validate_commit_fields()

    def _validate_commit_fields(self) -> None:
        if self.phase == "committed":
            if self.consistency != "application_consistent":
                raise MigrationPolicyError("crash_consistent migration cannot be committed")
            if self.cutover_committed_at is None:
                raise MigrationPolicyError("committed migration requires cutover_committed_at")
            _validate_iso_timestamp(self.cutover_committed_at, label="cutover_committed_at")
        elif self.cutover_committed_at is not None:
            raise MigrationPolicyError(
                f"cutover_committed_at is forbidden before committed phase (phase={self.phase})"
            )
        if self.v3_terminal_seq is not None:
            _check_non_negative_int(self.v3_terminal_seq, label="v3_terminal_seq")
        if self.v3_terminal_hash is not None:
            validate_hex64(self.v3_terminal_hash, label="v3_terminal_hash")

    def transition_to(
        self,
        new_phase: MigrationPhase,
        *,
        live_cutover: bool = False,
        cutover_committed_at: str | None = None,
        v3_terminal_seq: int | None = None,
        v3_terminal_hash: str | None = None,
        updated_at: str | None = None,
    ) -> MigrationStateRecord:
        self.validate()
        if new_phase not in VALID_TRANSITIONS[self.phase]:
            raise MigrationPolicyError(
                f"invalid migration state transition: {self.phase} -> {new_phase}"
            )
        if (live_cutover or new_phase == "committed") and self.consistency != "application_consistent":
            raise MigrationPolicyError(
                f"cannot perform live cutover or commit with consistency={self.consistency}"
            )
        ts = updated_at or utc_now_iso()
        committed_at = (cutover_committed_at or ts) if new_phase == "committed" else None
        next_record = MigrationStateRecord(
            schema_version=self.schema_version,
            installation_id=self.installation_id,
            phase=new_phase,
            consistency=self.consistency,
            archive_manifest_sha256=self.archive_manifest_sha256,
            cutover_epoch=self.cutover_epoch + (1 if new_phase == "committed" else 0),
            cutover_committed_at=committed_at,
            v3_terminal_seq=self.v3_terminal_seq if v3_terminal_seq is None else v3_terminal_seq,
            v3_terminal_hash=(
                self.v3_terminal_hash if v3_terminal_hash is None else v3_terminal_hash
            ),
            updated_at=ts,
        )
        next_record.validate()
        return next_record

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        doc: dict[str, Any] = {
            "schema_version": self.schema_version,
            "installation_id": self.installation_id,
            "phase": self.phase,
            "consistency": self.consistency,
            "archive_manifest_sha256": self.archive_manifest_sha256,
            "cutover_epoch": self.cutover_epoch,
            "updated_at": self.updated_at,
        }
        if self.cutover_committed_at is not None:
            doc["cutover_committed_at"] = self.cutover_committed_at
        if self.v3_terminal_seq is not None:
            doc["v3_terminal_seq"] = self.v3_terminal_seq
        if self.v3_terminal_hash is not None:
            doc["v3_terminal_hash"] = self.v3_terminal_hash
        return doc

    def save_atomic(self, path: Path) -> None:
        write_json_atomic(path, self.to_dict())

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> MigrationStateRecord:
        allowed_keys = {
            "schema_version", "installation_id", "phase", "consistency", "archive_manifest_sha256",
            "cutover_epoch", "cutover_committed_at", "v3_terminal_seq", "v3_terminal_hash", "updated_at",
        }
        extra = set(data.keys()) - allowed_keys
        if extra:
            raise MigrationPolicyError(f"unexpected migration state fields: {sorted(extra)}")
        record = cls(
            schema_version=str(data.get("schema_version") or ""),
            installation_id=str(data.get("installation_id") or ""),
            phase=data.get("phase"),  # type: ignore[arg-type]
            consistency=data.get("consistency"),  # type: ignore[arg-type]
            archive_manifest_sha256=str(data.get("archive_manifest_sha256") or ""),
            cutover_epoch=data.get("cutover_epoch"),  # type: ignore[arg-type]
            cutover_committed_at=data.get("cutover_committed_at"),
            v3_terminal_seq=data.get("v3_terminal_seq"),
            v3_terminal_hash=data.get("v3_terminal_hash"),
            updated_at=str(data.get("updated_at") or ""),
        )
        record.validate()
        return record

    @classmethod
    def load(cls, path: Path) -> MigrationStateRecord:
        return cls.from_dict(read_json_safe(path))


@dataclass(frozen=True)
class WorkspaceFenceLock:
    """Exclusive v3/v4 workspace fencing record (AUD-35)."""

    workspace_id: str
    owner: FenceOwner
    cutover_epoch: int
    acquired_at: str
    archive_manifest_sha256: str

    def validate(self) -> None:
        validate_opaque_id(self.workspace_id, label="workspace_id")
        if self.owner not in VALID_FENCE_OWNERS:
            raise MigrationFenceError(f"invalid fence owner: {self.owner!r}")
        _check_non_negative_int(self.cutover_epoch, label="cutover_epoch")
        _validate_iso_timestamp(self.acquired_at, label="acquired_at")
        validate_hex64(self.archive_manifest_sha256, label="archive_manifest_sha256")

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        return asdict(self)

    def save_atomic(self, path: Path) -> None:
        write_json_atomic(path, self.to_dict())

    @classmethod
    def load(cls, path: Path) -> WorkspaceFenceLock:
        data = read_json_safe(path)
        lock = cls(
            workspace_id=str(data.get("workspace_id") or ""),
            owner=data.get("owner"),  # type: ignore[arg-type]
            cutover_epoch=data.get("cutover_epoch"),  # type: ignore[arg-type]
            acquired_at=str(data.get("acquired_at") or ""),
            archive_manifest_sha256=str(data.get("archive_manifest_sha256") or ""),
        )
        lock.validate()
        return lock


def check_fence_allows_write(
    lock: WorkspaceFenceLock,
    caller_owner: FenceOwner,
    min_epoch: int,
) -> None:
    """Reject writes from a wrong owner or when lock ``cutover_epoch`` < ``min_epoch``."""
    lock.validate()
    if caller_owner not in VALID_FENCE_OWNERS:
        raise MigrationFenceError(f"invalid caller_owner: {caller_owner!r}")
    _check_non_negative_int(min_epoch, label="min_epoch")
    if caller_owner != lock.owner:
        raise MigrationFenceError(
            f"fence rejects {caller_owner} write on workspace {lock.workspace_id} "
            f"(owner={lock.owner}, cutover_epoch={lock.cutover_epoch})"
        )
    if lock.cutover_epoch < min_epoch:
        raise MigrationFenceError(
            f"stale lock cutover_epoch {lock.cutover_epoch} < min_epoch {min_epoch} "
            f"on workspace {lock.workspace_id}"
        )


def _scan_read_only_artifacts(root: Path) -> list[dict[str, Any]]:
    artifacts: list[dict[str, Any]] = []
    if not root.exists() or is_reparse_or_symlink(root):
        return artifacts
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        current = Path(dirpath)
        dirnames[:] = sorted(d for d in dirnames if not is_reparse_or_symlink(current / d))
        for name in sorted(filenames):
            candidate = current / name
            if is_reparse_or_symlink(candidate):
                continue
            rel = candidate.relative_to(root).as_posix()
            st = os.lstat(candidate)
            artifacts.append(
                {
                    "rel_path": rel,
                    "size_bytes": int(st.st_size),
                    "is_vhdx": name.lower().endswith(".vhdx"),
                    "is_wal": name.lower().endswith(".wal") or "pg_wal" in rel,
                }
            )
    return artifacts


def build_cold_recovery_inventory(
    read_only_root: Path,
    *,
    installation_id: str,
    appdata_dir: Path | None = None,
    minio_data_dir: Path | None = None,
    wal_archive_dir: Path | None = None,
    ambiguous_spend_missions: Iterable[str] = (),
    in_flight_missions: Iterable[str] = (),
) -> dict[str, Any]:
    """Build a strictly ``crash_consistent`` GAP-28 cold/offline recovery inventory.

    Never writes to or modifies ``read_only_root``, VHDX images, or surviving volumes.
    """
    validate_opaque_id(installation_id, label="installation_id")
    _reject_symlink_chain(read_only_root)
    surviving = _scan_read_only_artifacts(read_only_root)
    ambiguous_list = sorted({str(m).strip() for m in ambiguous_spend_missions if str(m).strip()})
    in_flight_list = sorted({str(m).strip() for m in in_flight_missions if str(m).strip()})
    host_artifacts = [item.to_dict() for item in _scan_host_state_artifacts(discover_appdata_dir(appdata_dir))]
    undeclared = _detect_undeclared_stores(read_only_root, minio_data_dir, wal_archive_dir)
    review_flags: list[str] = ["crash_consistent_recovery_requires_operator_signoff"]
    if ambiguous_list:
        review_flags.append(f"ambiguous_spend_missions:{len(ambiguous_list)}")
    if in_flight_list:
        review_flags.append(f"in_flight_missions:{len(in_flight_list)}")
    if any(item["is_vhdx"] for item in surviving):
        review_flags.append("vhdx_images_detected_read_only_do_not_mutate")
    return {
        "mode": "cold_recovery",
        "installation_id": installation_id,
        "collected_at": utc_now_iso(),
        "consistency": "crash_consistent",
        "source_root": str(read_only_root),
        "source_read_only": True,
        "intake_enabled": False,
        "requires_operator_review": True,
        "live_cutover_allowed": False,
        "surviving_artifacts": surviving,
        "host_state_artifacts": host_artifacts,
        "undeclared_stores": undeclared,
        "ambiguous_spend_missions": ambiguous_list,
        "in_flight_missions": in_flight_list,
        "review_flags": review_flags,
    }
