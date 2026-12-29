"""Content-addressed shared dependency cache for parallel `git worktree` squads.

Allows concurrent missions sharing identical dependency manifests (`requirements.txt`,
`pyproject.toml`, `package.json`, `package-lock.json`, `go.mod`, `Cargo.toml`, etc.)
to mount a single immutable `/dep-cache/shared-<lang>-<sha24>` directory at `/deps:ro`
without lock contention or duplicate wheel/npm unpacking.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import threading
import time
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

SHARED_SENTINEL_FILENAME = ".thefactory_shared_manifest.json"
_SAFE_LANG_RE = re.compile(r"[^a-z0-9]+")
_SHARED_LOCKS_GUARD = threading.Lock()
_SHARED_THREAD_LOCKS: dict[str, threading.Lock] = {}


def _get_thread_lock(key: str) -> threading.Lock:
    with _SHARED_LOCKS_GUARD:
        lock = _SHARED_THREAD_LOCKS.get(key)
        if lock is None:
            if len(_SHARED_THREAD_LOCKS) >= 128:
                _SHARED_THREAD_LOCKS.clear()
            lock = threading.Lock()
            _SHARED_THREAD_LOCKS[key] = lock
        return lock


def is_shared_manifest_cache_enabled(explicit_flag: bool | None = None) -> bool:
    """Return True when manifest-addressed shared `/dep-cache` reuse is enabled."""
    if explicit_flag is not None:
        return bool(explicit_flag)
    raw = os.getenv("DEP_CACHE_SHARED_BY_MANIFEST_ENABLED", "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def compute_manifest_bundle_sha256(
    ws_dir: Path,
    manifests: list[str],
    *,
    inferred_lang: str,
    data_classification: str = "TIER_1_INTERNAL",
    declared_dependencies: Iterable[str] = (),
) -> str | None:
    """Hash all manifest file contents + ecosystem + classification into a stable digest."""
    entries: list[dict[str, str]] = []
    ws_real = Path(os.path.realpath(str(ws_dir)))
    for rel in sorted(set(manifests)):
        candidate = (ws_dir / rel).resolve()
        if candidate.is_symlink() or not candidate.is_file():
            continue
        if ws_real != candidate and ws_real not in candidate.parents:
            continue
        digest = hashlib.sha256(candidate.read_bytes()).hexdigest()
        entries.append({"path": rel.replace("\\", "/"), "sha256": digest})

    declared_sorted = sorted({str(d).strip() for d in declared_dependencies if str(d).strip()})
    if not entries and not declared_sorted:
        return None

    payload = {
        "language": str(inferred_lang or "python").strip().lower(),
        "data_classification": str(data_classification or "TIER_1_INTERNAL").strip().upper(),
        "manifests": entries,
        "declared_dependencies": declared_sorted,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def resolve_shared_manifest_cache_dir(
    ws_dir: Path,
    *,
    manifests: list[str],
    inferred_lang: str,
    data_classification: str,
    dep_cache_root: Path,
    declared_dependencies: Iterable[str] = (),
) -> tuple[Path, str] | None:
    """Return `(shared_cache_dir, bundle_sha256)` strictly contained under *dep_cache_root*."""
    bundle_sha = compute_manifest_bundle_sha256(
        ws_dir,
        manifests,
        inferred_lang=inferred_lang,
        data_classification=data_classification,
        declared_dependencies=declared_dependencies,
    )
    if not bundle_sha:
        return None
    safe_lang = _SAFE_LANG_RE.sub("", str(inferred_lang or "python").lower())[:16] or "lang"
    folder_name = f"shared-{safe_lang}-{bundle_sha[:24]}"
    root_abs = os.path.abspath(str(dep_cache_root))
    cand_abs = os.path.normpath(os.path.join(root_abs, folder_name))
    if not cand_abs.startswith(root_abs + os.sep):
        raise ValueError("Shared dependency cache path escapes dep_cache_root")
    return Path(cand_abs), bundle_sha


@contextlib.contextmanager
def shared_manifest_cache_lock(
    dep_cache_root: Path,
    bundle_sha: str,
    *,
    timeout_seconds: float = 60.0,
) -> Iterator[None]:
    """Serialize initial provisioning of a shared manifest cache directory across processes."""
    safe_sha = re.sub(r"[^a-f0-9]+", "", str(bundle_sha or "").lower())[:32]
    t_lock = _get_thread_lock(f"dep-shared:{safe_sha}")
    if not t_lock.acquire(timeout=max(1.0, float(timeout_seconds))):
        raise TimeoutError(f"Timed out acquiring thread lock for shared dep cache {safe_sha}")
    lock_dir = Path(dep_cache_root) / ".locks"
    lock_file = lock_dir / f"{safe_sha}.lock"
    fd: int | None = None
    try:
        with contextlib.suppress(OSError):
            lock_dir.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + max(1.0, float(timeout_seconds))
        while True:
            try:
                fd = os.open(str(lock_file), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, f"{os.getpid()}:{time.time()}\n".encode())
                break
            except FileExistsError:
                with contextlib.suppress(OSError):
                    if (time.time() - lock_file.stat().st_mtime) > 180.0:
                        lock_file.unlink(missing_ok=True)
                        continue
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Timed out waiting for shared dep cache lock {safe_sha}") from None
                time.sleep(0.05)
            except OSError:
                break
        yield
    finally:
        if fd is not None:
            with contextlib.suppress(OSError):
                os.close(fd)
            with contextlib.suppress(OSError):
                lock_file.unlink(missing_ok=True)
        t_lock.release()


def load_shared_manifest_result(
    shared_dir: Path,
    *,
    mission_id: str,
    workspace_id: str,
) -> dict[str, Any] | None:
    """Return cached provisioning manifest adapted for *mission_id* if complete."""
    sentinel = shared_dir / SHARED_SENTINEL_FILENAME
    if not sentinel.is_file():
        return None
    try:
        cached = json.loads(sentinel.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(cached, dict):
        return None
    return {
        **cached,
        "mission_id": mission_id,
        "workspace_id": workspace_id,
        "dep_cache_dir": os.path.abspath(str(shared_dir)),
        "shared_cache_hit": True,
    }


def save_shared_manifest_result(
    shared_dir: Path,
    bundle_sha: str,
    result: dict[str, Any],
) -> None:
    """Atomically write completion sentinel inside *shared_dir* after provisioning succeeds."""
    if not shared_dir.is_dir():
        return
    payload = {
        **result,
        "manifest_bundle_sha256": bundle_sha,
        "shared_cache_hit": False,
    }
    sentinel = shared_dir / SHARED_SENTINEL_FILENAME
    tmp = shared_dir / f".{SHARED_SENTINEL_FILENAME}.{os.getpid()}.tmp"
    with contextlib.suppress(OSError):
        tmp.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, sentinel)


def maybe_provision_via_shared_cache(
    *,
    ws: Path,
    manifests: list[str],
    inferred_lang: str,
    data_classification: str,
    dep_cache_root: Path,
    declared_dependencies: Iterable[str],
    mission_id: str,
    workspace_id: str,
    warnings: list[str],
    explicit_flag: bool | None,
    runner_fn: Any,
) -> dict[str, Any] | None:
    """Execute *runner_fn(shared_dir, cache_abs)* once under a shared manifest lock on cache miss."""
    if not is_shared_manifest_cache_enabled(explicit_flag):
        return None
    shared_target = resolve_shared_manifest_cache_dir(
        ws,
        manifests=manifests,
        inferred_lang=inferred_lang,
        data_classification=data_classification,
        dep_cache_root=dep_cache_root,
        declared_dependencies=declared_dependencies,
    )
    if shared_target is None:
        return None
    shared_dir, bundle_sha = shared_target
    with shared_manifest_cache_lock(dep_cache_root, bundle_sha):
        hit = load_shared_manifest_result(
            shared_dir, mission_id=mission_id, workspace_id=workspace_id
        )
        if hit is not None:
            return hit
        try:
            shared_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            warnings.append(f"shared dep cache not writable ({exc}); falling back")
            return None
        res: dict[str, Any] = runner_fn(shared_dir, os.path.abspath(str(shared_dir)))
        res["manifest_bundle_sha256"] = bundle_sha
        res["shared_cache_hit"] = False
        save_shared_manifest_result(shared_dir, bundle_sha, res)
        return res
