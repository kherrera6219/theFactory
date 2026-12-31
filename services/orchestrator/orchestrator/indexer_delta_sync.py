"""Incremental Git tree-diff workspace indexing (`git diff --name-status`).

Avoids re-reading and re-parsing untouched repository files when syncing incremental
`git fetch` updates from a local bound mirror or shared Project Bare Hub.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .workspace import MissionWorkspace
from .workspace_git_worktree import diff_mirror_commits
from .workspace_indexer import (
    _MANIFEST_NAMES,
    INDEX_SCHEMA_VERSION,
    _annotate_dependencies,
    _dedup_unit_chunks,
    _persist_workspace_index,
    _read_indexable_file,
    _sha256_text,
    build_symbol_graph,
    chunk_workspace_file,
    discover_workspace_tests,
    index_workspace,
    load_workspace_index,
    scan_workspace_manifests,
)


def _rebuild_untouched_unit(
    meta: dict[str, Any],
    chunks_for_path: list[dict[str, Any]],
    symbols: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "path": str(meta.get("path") or ""),
        "language": str(meta.get("language") or "Text"),
        "projection_method": str(meta.get("projection_method") or "sliding_window"),
        "file_sha256": str(meta.get("file_sha256") or ""),
        "size_bytes": int(meta.get("size_bytes") or 0),
        "estimated_lines": int(meta.get("estimated_lines") or 0),
        "imports": list(meta.get("imports") or []),
        "symbols": symbols,
        "calls": list(meta["calls"]),
        "chunks": chunks_for_path,
    }


def _prior_symbols_by_path(prior_index: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """Group the full index's own symbol records; chunks do not carry paths or calls."""
    graph = prior_index.get("symbol_graph")
    grouped: dict[str, list[dict[str, Any]]] = {}
    for symbol in (graph.get("symbols") if isinstance(graph, dict) else None) or []:
        if isinstance(symbol, dict) and symbol.get("path") and symbol.get("name"):
            grouped.setdefault(str(symbol["path"]), []).append(symbol)
    return grouped


def _group_prior_index(
    prior_index: dict[str, Any],
) -> tuple[
    dict[str, dict[str, Any]],
    dict[str, list[dict[str, Any]]],
    dict[str, dict[str, Any]],
]:
    files_by_path: dict[str, dict[str, Any]] = {}
    for item in prior_index.get("files") or []:
        if isinstance(item, dict) and item.get("path"):
            files_by_path[str(item["path"])] = item

    chunks_by_path: dict[str, list[dict[str, Any]]] = {}
    chunks_by_sha: dict[str, dict[str, Any]] = {}
    for chunk in prior_index.get("chunks") or []:
        if not isinstance(chunk, dict):
            continue
        p = str(chunk.get("path") or "")
        if p:
            chunks_by_path.setdefault(p, []).append(chunk)
        sha = str(chunk.get("content_sha256") or "")
        if sha:
            chunks_by_sha[sha] = chunk
    return files_by_path, chunks_by_path, chunks_by_sha


def _manifests_touched(changed_paths: set[str]) -> bool:
    for rel in changed_paths:
        name = Path(rel).name.lower()
        if name in _MANIFEST_NAMES or name.endswith(".csproj"):
            return True
    return False


def index_workspace_delta(
    ws: MissionWorkspace,
    *,
    old_commit: str | None,
    new_commit: str,
    prior_index: dict[str, Any] | None = None,
    git_dir_for_diff: Path | None = None,
    settings: Any = None,
    embed_fn: Callable[[str], list[float] | None] | None = None,
) -> dict[str, Any]:
    """Incrementally update `workspace_index.v1` using `git diff --name-status`."""
    existing = prior_index if isinstance(prior_index, dict) else load_workspace_index(ws)
    if not isinstance(existing, dict) or not existing.get("files") or not old_commit:
        full = index_workspace(ws, settings=settings, embed_fn=embed_fn)
        full["indexed_commit"] = new_commit
        _persist_workspace_index(ws, full)
        return full

    prior_commit = str(existing.get("indexed_commit") or existing.get("base_commit") or "").strip()
    if old_commit == new_commit and prior_commit == new_commit:
        reused = {
            **existing,
            "workspace_id": ws.workspace_id,
            "indexed_commit": new_commit,
            "index_stats": {
                **(existing.get("index_stats") or {}),
                "delta_sync": True,
                "files_reparsed": 0,
                "files_deleted": 0,
                "files_reused": len(existing.get("files") or []),
            },
        }
        _persist_workspace_index(ws, reused)
        return reused

    delta = diff_mirror_commits(git_dir_for_diff or ws.workspace_dir, old_commit, new_commit)
    dirty_paths = set(delta["added"]) | set(delta["modified"])
    deleted_paths = set(delta["deleted"]) - dirty_paths
    all_touched = dirty_paths | deleted_paths

    prior_files_map, prior_chunks_by_path, prior_chunks_by_sha = _group_prior_index(existing)
    prior_symbols_by_path = _prior_symbols_by_path(existing)
    current_entries = {str(e["path"]): e for e in ws.list_files()}

    file_records: list[dict[str, Any]] = []
    all_chunks: list[dict[str, Any]] = []
    files_reparsed = 0
    files_reused = 0
    reused_chunks = 0
    reembedded_chunks = 0

    for rel_path in sorted(current_entries):
        entry = current_entries[rel_path]
        prior_meta = prior_files_map.get(rel_path)
        # An index saved before "calls" was recorded cannot rebuild call edges: parse again.
        if (
            rel_path not in dirty_paths
            and prior_meta is not None
            and isinstance(prior_meta.get("calls"), list)
            and prior_meta.get("file_sha256") in (None, entry.get("sha256"))
        ):
            prior_chunks = prior_chunks_by_path.get(rel_path, [])
            unit = _rebuild_untouched_unit(
                prior_meta, prior_chunks, prior_symbols_by_path.get(rel_path, [])
            )
            file_records.append(unit)
            all_chunks.extend(prior_chunks)
            files_reused += 1
            reused_chunks += len(prior_chunks)
            continue

        content = _read_indexable_file(ws, entry)
        if content is None:
            continue
        files_reparsed += 1
        unit = chunk_workspace_file(rel_path, content, settings=settings)
        deduped, _fresh, r_cnt, e_cnt = _dedup_unit_chunks(
            rel_path, unit["chunks"], prior_chunks_by_sha, embed_fn
        )
        reused_chunks += r_cnt
        reembedded_chunks += e_cnt
        unit["chunks"] = deduped
        unit["file_sha256"] = str(entry.get("sha256") or _sha256_text(content))
        unit["size_bytes"] = int(entry.get("size_bytes") or len(content.encode("utf-8")))
        unit["estimated_lines"] = int(entry.get("estimated_lines") or len(content.splitlines()))
        file_records.append(unit)
        all_chunks.extend(deduped)

    symbol_graph = build_symbol_graph(file_records)
    test_discovery = discover_workspace_tests(ws)
    if _manifests_touched(all_touched) or "dependency_inventory" not in existing:
        raw_deps, manifests_found, manifest_warnings = scan_workspace_manifests(
            ws.workspace_dir,
            language_hint=test_discovery.get("primary_language"),
        )
        dep_inventory = _annotate_dependencies(
            raw_deps,
            language_versions=test_discovery.get("language_versions") or {},
        )
    else:
        manifests_found = list(existing.get("manifests_found") or [])
        manifest_warnings = list(existing.get("manifest_warnings") or [])
        dep_inventory = list(existing.get("dependency_inventory") or [])

    index_stats = {
        "total_files": len(file_records),
        "total_chunks": len(all_chunks),
        "new_chunks": reembedded_chunks,
        "reused_chunks": reused_chunks,
        "chunks_reembedded": reembedded_chunks,
        "dedup_hit_ratio": round(reused_chunks / max(len(all_chunks), 1), 4) if all_chunks else 1.0,
        "total_symbols": len(symbol_graph["symbols"]),
        "total_import_edges": len(symbol_graph["import_edges"]),
        "total_call_edges": len(symbol_graph["call_edges"]),
        "delta_sync": True,
        "files_reparsed": files_reparsed,
        "files_reused": files_reused,
        "files_deleted": len(deleted_paths),
    }
    payload: dict[str, Any] = {
        "schema_version": INDEX_SCHEMA_VERSION,
        "workspace_id": ws.workspace_id,
        "base_commit": ws.base_commit,
        "indexed_commit": new_commit,
        "indexed_at": datetime.now(UTC).isoformat(),
        "index_stats": index_stats,
        "files": [
            {
                "path": r["path"],
                "language": r["language"],
                "projection_method": r["projection_method"],
                "file_sha256": r["file_sha256"],
                "size_bytes": r["size_bytes"],
                "estimated_lines": r["estimated_lines"],
                "chunk_count": len(r["chunks"]),
                "symbol_count": len(r["symbols"]),
                "imports": r["imports"],
                "calls": r["calls"],
            }
            for r in file_records
        ],
        "chunks": all_chunks,
        "symbol_graph": symbol_graph,
        "test_discovery": test_discovery,
        "manifests_found": manifests_found,
        "manifest_warnings": manifest_warnings,
        "dependency_inventory": dep_inventory,
    }
    _persist_workspace_index(ws, payload)
    return payload
