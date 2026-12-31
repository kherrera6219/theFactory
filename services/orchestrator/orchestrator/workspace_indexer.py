"""Full-repo workspace code indexer, symbol/call graph builder, and test discovery (Phase 5).

Indexes every tracked file inside a ``MissionWorkspace`` without the legacy
100-file / 12 KB prompt truncation limits:
- Syntax-aware chunking using Python ``ast`` and ``pod_worker`` tree-sitter /
  structural extractors, with sliding-window chunking for configs or oversized
  units (~6,000 chars / ~1,500 tokens with 600-char overlap).
- Incremental ``content_sha256`` deduplication persisted under
  ``<workspace>/.thefactory/index.json`` so unchanged re-imports re-embed 0 chunks.
- Explicit per-file ``projection_method`` (``ast``, ``tree-sitter``,
  ``structural_ast``, ``regex``, or ``sliding_window``).
- Cross-file symbol table, import/call graph, reverse importers/callers, and
  hotspot metrics.
- Multi-ecosystem framework, entrypoint, and test command discovery across
  Python, C#/.NET, C/C++, JavaScript/TypeScript, Java/Maven/Gradle, PHP, Go,
  Rust, and Ruby.

Cohesive submodules:
- ``indexer_ast_extractors``  : Python AST, tree-sitter/regex symbol & chunk extractors,
                                sliding-window splitting, and language inference.
- ``indexer_dependency_graph``: import/call graph builder, hotspot scoring, multi-ecosystem
                                test discovery, and dependency risk annotation.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .dependency_provisioner import normalize_package_name, scan_workspace_manifests  # noqa: F401
from .indexer_ast_extractors import (  # noqa: F401
    _CALL_IDENT_RE,
    _CALL_STOPWORDS,
    _LANGUAGE_BY_SUFFIX,
    _MANIFEST_NAMES,
    _SOURCE_CODE_LANGUAGES,
    DEFAULT_CHUNK_CHARS,
    DEFAULT_CHUNK_OVERLAP,
    MAX_STORED_FILE_BYTES,
    _ensure_pod_worker_on_path,
    _extract_calls_from_text,
    _extract_generic_code_units,
    _extract_python_structural_units,
    _infer_file_language,
    _make_chunk,
    _pod_worker_root,
    _sha256_text,
    _sliding_window_spans,
    chunk_workspace_file,
)
from .indexer_dependency_graph import (  # noqa: F401
    _annotate_dependencies,
    _parse_csproj_metadata,
    _read_text_map,
    _resolve_relative_import,
    build_symbol_graph,
    discover_workspace_tests,
)
from .workspace import WORKSPACE_INTERNAL_DIR, MissionWorkspace

LOGGER = logging.getLogger(__name__)

INDEX_SCHEMA_VERSION = "workspace_index.v1"
INDEX_FILENAME = "index.json"


def _index_file_path(ws: MissionWorkspace) -> Path:
    return ws.workspace_dir / WORKSPACE_INTERNAL_DIR / INDEX_FILENAME


def load_workspace_index(ws: MissionWorkspace) -> dict[str, Any] | None:
    """Load persisted ``.thefactory/index.json`` for *ws* if present and valid."""
    path = _index_file_path(ws)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _persist_workspace_index(ws: MissionWorkspace, payload: dict[str, Any]) -> Path:
    internal_dir = ws.workspace_dir / WORKSPACE_INTERNAL_DIR
    internal_dir.mkdir(parents=True, exist_ok=True)
    ws._write_git_exclude(ws.workspace_dir)
    out = _index_file_path(ws)
    out.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    return out


def _sync_new_chunks_to_knowledge_lake(
    chunks: list[dict[str, Any]],
    *,
    workspace_id: str,
    settings: Any,
) -> int:
    """Persist private workspace code chunks under a workspace-scoped namespace.

    Fixes the prior bug where this helper ``await``ed the synchronous
    ``knowledge_lake.index_documentation(settings, language, library, content)``
    function with mismatched kwargs and risked leaking private workspace code
    into the global ``__knowledge_lake__`` namespace.
    """
    if not chunks or settings is None:
        return 0
    from . import storage

    scope_id = f"workspace:{workspace_id}"
    mirrored = 0
    for chunk in chunks:
        chunk_id = str(chunk.get("chunk_id") or "").strip()
        if not chunk_id:
            continue
        payload = {
            "scope": "workspace",
            "workspace_id": workspace_id,
            "language": str(chunk.get("language") or "text"),
            "kind": "workspace_code",
            "concept": str(chunk.get("symbol_name") or chunk.get("path") or "code"),
            "source": f"workspace:{workspace_id}:{chunk.get('path')}",
            "combined_text": str(chunk.get("text") or ""),
        }
        try:
            storage.upsert_knowledge(
                settings,
                scope_id,
                f"ws.{workspace_id}.{chunk_id}",
                payload,
                datetime.now(UTC).isoformat(),
            )
            mirrored += 1
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("workspace chunk mirror skipped for %s: %s", chunk_id, exc)
    return mirrored


def _dedup_unit_chunks(
    rel_path: str,
    unit_chunks: list[dict[str, Any]],
    prior_chunks_by_sha: dict[str, dict[str, Any]],
    embed_fn: Callable[[str], list[float] | None] | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int, int]:
    deduped_chunks: list[dict[str, Any]] = []
    new_chunks: list[dict[str, Any]] = []
    reused_count = 0
    reembedded_count = 0
    for chunk in unit_chunks:
        sha = str(chunk["content_sha256"])
        prior = prior_chunks_by_sha.get(sha)
        if prior is not None and str(prior.get("path") or "") == rel_path:
            reused_chunk = dict(prior)
            reused_chunk["chunk_id"] = chunk["chunk_id"]
            reused_chunk["start_line"] = chunk["start_line"]
            reused_chunk["end_line"] = chunk["end_line"]
            deduped_chunks.append(reused_chunk)
            reused_count += 1
            continue
        if embed_fn is not None:
            vec = embed_fn(str(chunk["text"]))
            if vec is not None:
                chunk["embedding_dim"] = len(vec)
            reembedded_count += 1
        elif prior is None:
            reembedded_count += 1
        else:
            reused_count += 1
        deduped_chunks.append(chunk)
        new_chunks.append(chunk)
    return deduped_chunks, new_chunks, reused_count, reembedded_count


def _read_indexable_file(ws: MissionWorkspace, entry: dict[str, Any]) -> str | None:
    if int(entry.get("size_bytes") or 0) > MAX_STORED_FILE_BYTES:
        return None
    try:
        content = ws.read_file(str(entry["path"]))
    except OSError:
        return None
    return None if "\x00" in content else content


def index_workspace(
    ws: MissionWorkspace,
    *,
    settings: Any = None,
    embed_fn: Callable[[str], list[float] | None] | None = None,
    mirror_knowledge: bool = False,
) -> dict[str, Any]:
    """Index every file in *ws* with SHA-256 deduplication, symbol graph, and test discovery."""
    existing = load_workspace_index(ws) or {}
    prior_chunks_by_sha: dict[str, dict[str, Any]] = {
        str(chunk["content_sha256"]): chunk
        for chunk in (existing.get("chunks") or [])
        if isinstance(chunk, dict) and chunk.get("content_sha256")
    }

    entries = ws.list_files()
    files_by_path: dict[str, str] = {}
    file_records: list[dict[str, Any]] = []
    all_chunks: list[dict[str, Any]] = []
    new_chunks: list[dict[str, Any]] = []
    reused_count = 0
    reembedded_count = 0

    for entry in entries:
        rel_path = str(entry["path"])
        content = _read_indexable_file(ws, entry)
        if content is None:
            continue
        files_by_path[rel_path] = content
        unit = chunk_workspace_file(rel_path, content, settings=settings)
        deduped_chunks, fresh_chunks, reused, reembedded = _dedup_unit_chunks(
            rel_path, unit["chunks"], prior_chunks_by_sha, embed_fn
        )
        reused_count += reused
        reembedded_count += reembedded
        new_chunks.extend(fresh_chunks)
        unit["chunks"] = deduped_chunks
        unit["file_sha256"] = str(entry.get("sha256") or _sha256_text(content))
        unit["size_bytes"] = int(entry.get("size_bytes") or len(content.encode("utf-8")))
        unit["estimated_lines"] = int(
            entry.get("estimated_lines") or len(content.splitlines())
        )
        file_records.append(unit)
        all_chunks.extend(deduped_chunks)

    if mirror_knowledge and new_chunks and settings is not None:
        _sync_new_chunks_to_knowledge_lake(
            new_chunks,
            workspace_id=ws.workspace_id,
            settings=settings,
        )

    symbol_graph = build_symbol_graph(file_records)
    test_discovery = discover_workspace_tests(ws, files_by_path=files_by_path)
    raw_deps, manifests_found, manifest_warnings = scan_workspace_manifests(
        ws.workspace_dir,
        language_hint=test_discovery.get("primary_language"),
    )
    dependency_inventory = _annotate_dependencies(
        raw_deps,
        language_versions=test_discovery.get("language_versions") or {},
    )

    index_stats = {
        "total_files": len(file_records),
        "total_chunks": len(all_chunks),
        "new_chunks": len(new_chunks),
        "reused_chunks": reused_count,
        "chunks_reembedded": reembedded_count,
        "dedup_hit_ratio": (
            round(reused_count / max(len(all_chunks), 1), 4) if all_chunks else 1.0
        ),
        "total_symbols": len(symbol_graph["symbols"]),
        "total_import_edges": len(symbol_graph["import_edges"]),
        "total_call_edges": len(symbol_graph["call_edges"]),
    }

    payload: dict[str, Any] = {
        "schema_version": INDEX_SCHEMA_VERSION,
        "workspace_id": ws.workspace_id,
        "base_commit": ws.base_commit,
        "indexed_commit": ws.current_head(),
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
        "dependency_inventory": dependency_inventory,
    }
    _persist_workspace_index(ws, payload)
    return payload


def search_workspace_chunks(
    ws: MissionWorkspace,
    query: str,
    *,
    top_k: int = 12,
    path_filter: list[str] | None = None,
    index_data: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Retrieve relevant workspace chunks ranked by lexical overlap and symbol match."""
    data = index_data if isinstance(index_data, dict) else load_workspace_index(ws)
    if not isinstance(data, dict):
        data = index_workspace(ws)

    chunks = data.get("chunks") or []
    allowed = {str(p).strip() for p in (path_filter or []) if str(p).strip()}
    tokens = {tok for tok in re.findall(r"[A-Za-z0-9_]{2,}", str(query or "").lower())}
    scored: list[tuple[float, dict[str, Any]]] = []
    for chunk in chunks:
        if not isinstance(chunk, dict):
            continue
        path = str(chunk.get("path") or "")
        if allowed and path not in allowed:
            continue
        haystack = " ".join(
            [
                path.lower(),
                str(chunk.get("symbol_name") or "").lower(),
                str(chunk.get("signature") or "").lower(),
                str(chunk.get("text") or "").lower()[:3000],
            ]
        )
        chunk_tokens = set(re.findall(r"[A-Za-z0-9_]{2,}", haystack))
        overlap = len(tokens & chunk_tokens) if tokens else 1
        sym_name_lower = str(chunk.get("symbol_name") or "").lower()
        sym_bonus = 2.5 if tokens and any(t in sym_name_lower for t in tokens) else 0.0
        path_bonus = 2.0 if tokens and any(t in path.lower() for t in tokens) else 0.0
        score = overlap + sym_bonus + path_bonus
        if score > 0 or allowed:
            scored.append((score, chunk))

    scored.sort(
        key=lambda item: (
            -item[0],
            str(item[1].get("path") or ""),
            int(item[1].get("start_line") or 0),
        )
    )
    return [item for _, item in scored[:top_k]]


def refresh_workspace_index_files(
    ws: MissionWorkspace,
    modified_paths: list[str],
    *,
    settings: Any = None,
) -> dict[str, Any]:
    """Refresh ``.thefactory/index.json`` after hunk edits, parsing only files that changed."""
    from .indexer_delta_sync import index_workspace_delta

    existing = load_workspace_index(ws)
    if existing is None:
        return index_workspace(ws, settings=settings)
    if not modified_paths:
        return existing
    return index_workspace_delta(
        ws,
        old_commit=str(existing.get("indexed_commit") or existing.get("base_commit") or "") or None,
        new_commit=ws.current_head(),
        prior_index=existing,
        settings=settings,
    )
