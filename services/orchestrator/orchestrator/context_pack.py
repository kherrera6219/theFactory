"""Focused specialist retrieval context pack builder without 12 KB file truncation (Phase 5)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .workspace import MissionWorkspace

_FILE_BLOCK_RE = re.compile(r"^## FILE (.+)$", re.MULTILINE)


def parse_file_bundle(source_code: str) -> list[dict[str, str]]:
    """Parse ``## FILE <path>`` blocks into ordered ``{path, content}`` entries."""
    raw = str(source_code or "")
    if not raw.strip():
        return []
    matches = list(_FILE_BLOCK_RE.finditer(raw))
    if not matches:
        return [{"path": "inline_source.txt", "content": raw}]
    items: list[dict[str, str]] = []
    for idx, match in enumerate(matches):
        path = str(match.group(1) or "").strip() or f"file-{idx + 1}.txt"
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(raw)
        content = raw[start:end].lstrip("\r\n")
        items.append({"path": path, "content": content})
    return items


def _normalize_slice_paths(slice_spec: dict[str, Any] | None) -> list[str]:
    if not isinstance(slice_spec, dict):
        return []
    raw_files = slice_spec.get("files")
    if not isinstance(raw_files, list):
        return []
    cleaned: list[str] = []
    for item in raw_files:
        text = str(item or "").strip().replace("\\", "/").lstrip("./")
        if text and text not in cleaned:
            cleaned.append(text)
    return cleaned


def _collect_target_files(
    ws: MissionWorkspace | None,
    slice_paths: list[str],
    bundle_entries: list[dict[str, str]],
    bundle_by_path: dict[str, str],
) -> list[dict[str, str]]:
    if ws is None:
        selected = [
            {"path": rel, "content": bundle_by_path[rel]}
            for rel in slice_paths
            if rel in bundle_by_path
        ]
        return selected if selected else list(bundle_entries)
    ws_paths = [str(item["path"]) for item in ws.list_files()]
    chosen_paths = slice_paths if slice_paths else ws_paths
    target_files: list[dict[str, str]] = []
    for rel in chosen_paths:
        if rel in ws_paths:
            try:
                content = ws.read_file(rel)
            except (OSError, ValueError):
                content = bundle_by_path.get(rel, "")
            if "\x00" not in content:
                target_files.append({"path": rel, "content": content})
        elif rel in bundle_by_path:
            target_files.append({"path": rel, "content": bundle_by_path[rel]})
    return target_files


def _gather_neighbor_paths(
    graph: dict[str, Any], target_path_set: set[str]
) -> set[str]:
    neighbor_paths: set[str] = set()
    for map_key in ("imports_by_path", "importers_by_path", "callers_by_path"):
        mapping = graph.get(map_key) or {}
        for t_path in target_path_set:
            neighbor_paths.update(
                str(dep) for dep in (mapping.get(t_path) or []) if dep not in target_path_set
            )
    return neighbor_paths


def _gather_neighbor_signatures(
    symbols: list[Any], neighbor_paths: set[str], max_neighbors: int
) -> list[dict[str, Any]]:
    sigs: list[dict[str, Any]] = []
    for sym in symbols:
        if not isinstance(sym, dict):
            continue
        s_path = str(sym.get("path") or "")
        if s_path in neighbor_paths:
            sigs.append({
                "path": s_path,
                "line": int(sym.get("line") or 1),
                "kind": str(sym.get("kind") or "symbol"),
                "name": str(sym.get("name") or ""),
                "signature": str(sym.get("signature") or sym.get("name") or "")[:200],
            })
        if len(sigs) >= max_neighbors:
            break
    return sigs


def _collect_neighbors_from_index(
    resolved_index: dict[str, Any],
    ws: MissionWorkspace | None,
    target_path_set: set[str],
    query: str,
    max_neighbors: int,
) -> tuple[set[str], list[dict[str, Any]]]:
    graph = resolved_index.get("symbol_graph") or {}
    neighbor_paths = _gather_neighbor_paths(graph, target_path_set)
    if query and ws is not None:
        from .workspace_indexer import search_workspace_chunks

        for hit in search_workspace_chunks(ws, query, top_k=6, index_data=resolved_index):
            h_path = str(hit.get("path") or "")
            if h_path and h_path not in target_path_set:
                neighbor_paths.add(h_path)
    return neighbor_paths, _gather_neighbor_signatures(
        graph.get("symbols") or [], neighbor_paths, max_neighbors
    )


def build_specialist_context_pack(
    *,
    ws: MissionWorkspace | None = None,
    source_code: str = "",
    slice_spec: dict[str, Any] | None = None,
    aim: dict[str, Any] | None = None,
    index_data: dict[str, Any] | None = None,
    query: str = "",
    max_neighbors: int = 24,
) -> dict[str, Any]:
    """Assemble full-content target files plus 1-hop symbol/import neighbors for a specialist.

    Target/slice files are NEVER truncated at 12 KB — specialists always receive
    complete file bodies alongside symbol signatures of callers and imports.
    """
    bundle_entries = parse_file_bundle(source_code)
    bundle_by_path = {entry["path"]: entry["content"] for entry in bundle_entries}
    slice_paths = _normalize_slice_paths(slice_spec)
    target_files = _collect_target_files(ws, slice_paths, bundle_entries, bundle_by_path)
    target_path_set = {item["path"] for item in target_files}

    resolved_index = index_data
    if resolved_index is None and ws is not None:
        from .workspace_indexer import index_workspace, load_workspace_index

        resolved_index = load_workspace_index(ws) or index_workspace(ws)

    neighbor_paths: set[str] = set()
    neighbor_signatures: list[dict[str, Any]] = []
    if isinstance(resolved_index, dict):
        neighbor_paths, neighbor_signatures = _collect_neighbors_from_index(
            resolved_index, ws, target_path_set, query, max_neighbors
        )

    aim_excerpt: dict[str, Any] = {}
    if isinstance(aim, dict) and aim:
        for key in (
            "workspace_id", "primary_language", "detected_languages", "frameworks",
            "source_framework", "entrypoints", "test_discovery", "repository_summary",
        ):
            if aim.get(key) is not None:
                aim_excerpt[key] = aim.get(key)
        raw_td = aim.get("test_discovery")
        test_disc: dict[str, Any] = raw_td if isinstance(raw_td, dict) else {}
        for tf in test_disc.get("test_files") or []:
            tf_str = str(tf)
            if tf_str and tf_str not in target_path_set:
                neighbor_paths.add(tf_str)

    return {
        "schema_version": "specialist_context_pack.v1",
        "slice": slice_spec if isinstance(slice_spec, dict) else None,
        "target_files": target_files,
        "target_file_paths": [item["path"] for item in target_files],
        "neighbor_paths": sorted(neighbor_paths),
        "neighbor_signatures": neighbor_signatures,
        "aim_excerpt": aim_excerpt,
        "total_target_chars": sum(len(item["content"]) for item in target_files),
    }


def _render_slice_section(slice_spec: Any) -> str:
    if not (isinstance(slice_spec, dict) and slice_spec):
        return ""
    slice_id = str(slice_spec.get("id") or "slice")
    lines = [f"Active Execution Slice: {slice_id} — {str(slice_spec.get('title') or slice_id)}"]
    if slice_desc := str(slice_spec.get("description") or "").strip():
        lines.append(f"Slice scope: {slice_desc}")
    if isinstance(slice_files := slice_spec.get("files"), list) and slice_files:
        lines.append("Slice files: " + ", ".join(str(f) for f in slice_files))
    if isinstance(slice_ac := slice_spec.get("acceptance_criteria"), list) and slice_ac:
        lines.append("Slice acceptance criteria:")
        lines.extend(f"- {c}" for c in slice_ac)
    return "\n".join(lines)


def _render_aim_section(aim: Any) -> str:
    if not (isinstance(aim, dict) and aim):
        return ""
    aim_lines = ["Workspace Application Intelligence Map (AIM):"]
    if aim.get("primary_language"):
        aim_lines.append(f"- Primary language: {aim['primary_language']}")
    if aim.get("frameworks"):
        aim_lines.append("- Frameworks: " + ", ".join(str(f) for f in aim["frameworks"]))
    if aim.get("entrypoints"):
        aim_lines.append("- Entrypoints: " + ", ".join(str(e) for e in aim["entrypoints"]))
    td = aim.get("test_discovery")
    if isinstance(td, dict) and td.get("test_command"):
        aim_lines.append(f"- Discovered test command: {td['test_command']}")
    return "\n".join(aim_lines)


def _render_neighbors_section(context_pack: dict[str, Any]) -> str:
    neighbors = context_pack.get("neighbor_signatures") or []
    neighbor_paths = context_pack.get("neighbor_paths") or []
    if not (neighbors or neighbor_paths):
        return ""
    n_lines = ["Related 1-hop imports/callers (signatures only):"]
    if neighbor_paths:
        n_lines.append("- Neighbor files: " + ", ".join(str(p) for p in neighbor_paths[:20]))
    for sig in neighbors[:24]:
        if isinstance(sig, dict):
            n_lines.append(
                f"- {sig.get('path')}:{sig.get('line', 1)} [{sig.get('kind', 'symbol')}] "
                f"{sig.get('signature') or sig.get('name')}"
            )
    return "\n".join(n_lines)


_DEFAULT_MAX_CONTEXT_PACK_CHARS = 400_000


def render_context_pack_for_prompt(
    context_pack: dict[str, Any],
    *,
    max_total_chars: int = _DEFAULT_MAX_CONTEXT_PACK_CHARS,
) -> str:
    """Format a specialist context pack preserving complete target/slice file bodies within ceiling."""
    if not isinstance(context_pack, dict):
        return ""
    sections = [
        _render_slice_section(context_pack.get("slice")),
        _render_aim_section(context_pack.get("aim_excerpt")),
        _render_neighbors_section(context_pack),
    ]
    target_files = context_pack.get("target_files") or []
    if target_files:
        budget = max(4096, int(max_total_chars))
        used = sum(len(s) for s in sections if s)
        blocks = ["Imported project source (complete file contents; rewrite or extend these files in place):"]
        for entry in target_files:
            if not isinstance(entry, dict):
                continue
            path = str(entry.get("path") or Path("inline_source.txt"))
            body = str(entry.get("content") or "").rstrip()
            remaining = budget - used
            if remaining <= 256:
                blocks.append(f"## FILE {path}\n[omitted: context pack budget ({budget} chars) reached]\n")
                continue
            if len(body) > remaining:
                body = (
                    body[: max(256, remaining - 96)]
                    + f"\n...[truncated from {len(body)} chars to fit context pack budget]"
                )
            block_text = f"## FILE {path}\n{body}\n"
            used += len(block_text)
            blocks.append(block_text)
        sections.append("\n".join(blocks))
    non_empty = [part for part in sections if part.strip()]
    return "\n\n".join(non_empty) + ("\n" if non_empty else "")
