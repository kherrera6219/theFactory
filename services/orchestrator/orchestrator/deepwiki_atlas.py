"""100% local, commit-SHA-pinned Customer-Repo DeepWiki & Business-Rule Atlas synthesizer.

Combines ``workspace_indexer.py`` symbol/import/call graphs, ``aim_generator.py``
metadata, ``pod_e_business_atlas.py`` legacy/domain business rules, and optional
``neo4j_store.py`` graph projection (degrading cleanly to local index in ``company-lite``)
with zero external cloud data leakage.
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
import threading
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from shared_runtime.pii_guard import redact_pii

from .aim_generator import generate_workspace_aim, load_workspace_aim
from .indexer_ast_extractors import MAX_STORED_FILE_BYTES, chunk_workspace_file
from .indexer_dependency_graph import build_symbol_graph
from .pod_e_business_atlas import build_business_rule_atlas
from .workspace import WORKSPACE_INTERNAL_DIR, MissionWorkspace, WorkspaceError
from .workspace_git import _git_env, _resolve_git_timeout
from .workspace_indexer import index_workspace, load_workspace_index

LOGGER = logging.getLogger(__name__)

DEEPWIKI_SCHEMA_VERSION = "deepwiki_atlas.v1"
MAX_DEEPWIKI_TOTAL_BYTES = 25_000_000
_MAX_DIAGRAM_NODES = 18


def _safe_mermaid_label(text: str) -> str:
    cleaned = re.sub(r'["<>\[\]{}|`\r\n]+', " ", str(text or "")).strip()
    return cleaned[:64] or "node"


def _deepwiki_cache_path(ws: MissionWorkspace, commit_sha: str) -> Path:
    short_sha = re.sub(r"[^a-fA-F0-9]", "", commit_sha)[:12] or "head"
    return ws.workspace_dir / WORKSPACE_INTERNAL_DIR / f"deepwiki-{short_sha}.json"


def _resolve_commit_sha(ws: MissionWorkspace, revision: str | None) -> str:
    rev = str(revision or "").strip()
    if not rev or rev.lower() == "head":
        return ws.current_head()
    if rev.lower() == "baseline":
        return ws.base_commit
    return rev


def _read_exact_bytes(stream: Any, size: int) -> bytes:
    chunks: list[bytes] = []
    remaining = size
    while remaining > 0:
        chunk = stream.read(remaining)
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _parse_cat_file_stream(
    stdout: Any,
    rel_paths: list[str],
    max_total_bytes: int,
) -> dict[str, str]:
    files_map: dict[str, str] = {}
    total_bytes = 0
    for rel_path in rel_paths:
        header = stdout.readline()
        if not header:
            break
        parts = header.decode("utf-8", errors="replace").strip().split(" ")
        if len(parts) < 3 or parts[1] != "blob":
            if len(parts) >= 3:
                try:
                    skip_size = int(parts[2])
                except ValueError:
                    continue
                _read_exact_bytes(stdout, skip_size + 1)
            continue
        try:
            blob_size = int(parts[2])
        except ValueError:
            continue
        if blob_size > MAX_STORED_FILE_BYTES or total_bytes + blob_size > max_total_bytes:
            _read_exact_bytes(stdout, blob_size + 1)
            continue
        raw = _read_exact_bytes(stdout, blob_size)
        _read_exact_bytes(stdout, 1)  # trailing LF emitted by git cat-file --batch
        if b"\x00" in raw:
            continue
        files_map[rel_path] = raw.decode("utf-8", errors="replace")
        total_bytes += len(raw)
        if total_bytes >= max_total_bytes:
            LOGGER.warning("DeepWiki commit snapshot hit %d byte cap", max_total_bytes)
            break
    return files_map


def _read_cat_file_batch(
    ws_dir: Path,
    commit_sha: str,
    rel_paths: list[str],
    max_total_bytes: int,
) -> dict[str, str]:
    if not rel_paths or commit_sha.startswith("-"):
        return {}
    safe_paths = [p for p in rel_paths if p and "\n" not in p and "\x00" not in p]
    if not safe_paths:
        return {}
    cmd = [
        "git",
        "-c",
        "core.hooksPath=/dev/null",
        "-c",
        "core.fsmonitor=false",
        "cat-file",
        "--batch",
    ]
    payload = "".join(f"{commit_sha}:{p}\n" for p in safe_paths).encode("utf-8")
    timeout_s = _resolve_git_timeout()
    proc = subprocess.Popen(
        cmd,
        cwd=str(ws_dir),
        env=_git_env(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    timer = threading.Timer(timeout_s, proc.kill)
    timer.daemon = True
    timer.start()

    def _feed_stdin() -> None:
        assert proc.stdin is not None
        with suppress(OSError, BrokenPipeError):
            proc.stdin.write(payload)
            proc.stdin.close()

    writer = threading.Thread(target=_feed_stdin, daemon=True)
    writer.start()
    try:
        assert proc.stdout is not None
        return _parse_cat_file_stream(proc.stdout, safe_paths, max_total_bytes)
    finally:
        timer.cancel()
        if proc.stdout is not None:
            with suppress(OSError):
                proc.stdout.close()
        if proc.poll() is None:
            with suppress(OSError):
                proc.kill()
        with suppress(subprocess.TimeoutExpired, OSError):
            proc.wait(timeout=5.0)
        writer.join(timeout=1.0)


def _read_files_at_commit(
    ws: MissionWorkspace,
    commit_sha: str,
    current_head: str,
    *,
    max_total_bytes: int = MAX_DEEPWIKI_TOTAL_BYTES,
) -> dict[str, str]:
    candidates = [
        str(entry["path"])
        for entry in ws.list_files()
        if int(entry.get("size_bytes") or 0) <= MAX_STORED_FILE_BYTES
    ]
    if commit_sha != current_head:
        return _read_cat_file_batch(ws.workspace_dir, commit_sha, candidates, max_total_bytes)

    files_map: dict[str, str] = {}
    total_bytes = 0
    for rel_path in candidates:
        try:
            content = ws.read_file(rel_path)
        except (FileNotFoundError, WorkspaceError, OSError):
            continue
        if "\x00" in content:
            continue
        content_bytes = len(content.encode("utf-8"))
        if total_bytes + content_bytes > max_total_bytes:
            LOGGER.warning("DeepWiki working-tree snapshot hit %d byte cap", max_total_bytes)
            break
        files_map[rel_path] = content
        total_bytes += content_bytes
    return files_map


def _index_for_commit(
    ws: MissionWorkspace,
    commit_sha: str,
    current_head: str,
    files_map: dict[str, str],
    settings: Any,
) -> dict[str, Any]:
    if commit_sha == current_head:
        return load_workspace_index(ws) or index_workspace(ws, settings=settings)
    records = [
        chunk_workspace_file(rel_path, body, settings=settings)
        for rel_path, body in sorted(files_map.items())
    ]
    return {
        "workspace_id": ws.workspace_id,
        "base_commit": commit_sha,
        "files": [
            {
                "path": rec["path"],
                "language": rec["language"],
                "projection_method": rec["projection_method"],
                "size_bytes": len(files_map[rec["path"]].encode("utf-8")),
                "estimated_lines": len(files_map[rec["path"]].splitlines()),
                "symbol_count": len(rec["symbols"]),
                "imports": rec["imports"],
            }
            for rec in records
        ],
        "symbol_graph": build_symbol_graph(records),
        "test_discovery": {},
        "dependency_inventory": [],
    }


def _layout_grid_nodes(raw_nodes: list[dict[str, Any]], columns: int = 3) -> list[dict[str, Any]]:
    laid_out: list[dict[str, Any]] = []
    for idx, node in enumerate(raw_nodes):
        col = idx % columns
        row = idx // columns
        laid_out.append(
            {
                **node,
                "x": 160 + col * 310,
                "y": 80 + row * 124,
            }
        )
    return laid_out


def _build_module_mermaid_diagram(
    modules: list[dict[str, Any]],
    import_edges: list[dict[str, Any]],
    commit_sha: str,
) -> dict[str, Any]:
    ranked = sorted(
        modules,
        key=lambda m: (-int(m.get("fan_in") or 0), -len(m.get("symbols") or []), str(m["path"])),
    )[:_MAX_DIAGRAM_NODES]
    node_id_by_path = {str(m["path"]): f"m{idx}" for idx, m in enumerate(ranked)}

    raw_nodes: list[dict[str, Any]] = []
    mermaid_lines = ["flowchart LR"]
    for idx, mod in enumerate(ranked):
        nid = f"m{idx}"
        short_path = str(mod["path"])
        sym_cnt = len(mod.get("symbols") or [])
        rule_cnt = len(mod.get("business_rule_ids") or [])
        label = _safe_mermaid_label(f"{short_path} ({sym_cnt} syms)")
        mermaid_lines.append(f'    {nid}["{label}"]')
        raw_nodes.append(
            {
                "id": nid,
                "label": short_path,
                "subtitle": f"{mod.get('language', 'code')} · {sym_cnt} symbols · {rule_cnt} rules",
                "kind": "entrypoint" if mod.get("is_entrypoint") else "module",
                "path": short_path,
                "start_line": 1,
                "commit_sha": commit_sha,
                "fan_in": int(mod.get("fan_in") or 0),
                "rule_count": rule_cnt,
            }
        )

    edges: list[dict[str, str]] = []
    seen_edges: set[tuple[str, str]] = set()
    for edge in import_edges:
        if not edge.get("internal"):
            continue
        src_id = node_id_by_path.get(str(edge.get("source") or ""))
        dst_id = node_id_by_path.get(str(edge.get("target") or ""))
        if src_id and dst_id and src_id != dst_id and (src_id, dst_id) not in seen_edges:
            seen_edges.add((src_id, dst_id))
            edges.append({"from": src_id, "to": dst_id, "relation": "imports"})
            mermaid_lines.append(f"    {src_id} --> {dst_id}")

    laid_out = _layout_grid_nodes(raw_nodes, columns=3)
    rows = max(1, (len(laid_out) + 2) // 3)
    return {
        "diagram_id": "module_dependencies",
        "title": "Module & Call Dependency Graph",
        "mermaid": "\n".join(mermaid_lines) + "\n",
        "width": 980,
        "height": max(240, rows * 128 + 56),
        "nodes": laid_out,
        "edges": edges,
    }


def _build_data_flow_diagram(
    entrypoints: list[str],
    modules: list[dict[str, Any]],
    rules: list[dict[str, Any]],
    commit_sha: str,
) -> dict[str, Any]:
    raw_nodes: list[dict[str, Any]] = []
    edges: list[dict[str, str]] = []
    mermaid_lines = ["flowchart TD"]

    entry_list = entrypoints[:4] or [str(m["path"]) for m in modules[:2]]
    entry_ids: dict[str, str] = {}
    for idx, ep in enumerate(entry_list):
        nid = f"e{idx}"
        entry_ids[ep] = nid
        mermaid_lines.append(f'    {nid}["{_safe_mermaid_label(f"Entry: {ep}")}"]')
        raw_nodes.append(
            {
                "id": nid,
                "label": ep,
                "subtitle": "Entrypoint / Interface",
                "kind": "entrypoint",
                "path": ep,
                "start_line": 1,
                "commit_sha": commit_sha,
            }
        )

    top_rules = rules[:8]
    for idx, rl in enumerate(top_rules):
        rid = f"r{idx}"
        r_path = str(rl.get("source_path") or "")
        r_title = str(rl.get("title") or rl.get("rule_id") or "Rule")
        mermaid_lines.append(f'    {rid}["{_safe_mermaid_label(r_title)}"]')
        raw_nodes.append(
            {
                "id": rid,
                "label": r_title[:48],
                "subtitle": f"{rl.get('rule_id')} · {r_path}:{rl.get('start_line', 1)}",
                "kind": "legacy_rule" if rl.get("is_legacy_pod_e") else "business_rule",
                "path": r_path,
                "start_line": int(rl.get("start_line") or 1),
                "commit_sha": commit_sha,
            }
        )
        src_nid = entry_ids.get(r_path) or (next(iter(entry_ids.values()), None))
        if src_nid:
            edges.append({"from": src_nid, "to": rid, "relation": "enforces"})
            mermaid_lines.append(f"    {src_nid} --> {rid}")

    laid_out = _layout_grid_nodes(raw_nodes, columns=3)
    rows = max(1, (len(laid_out) + 2) // 3)
    return {
        "diagram_id": "business_data_flow",
        "title": "Entrypoint to Business-Rule Data Flow",
        "mermaid": "\n".join(mermaid_lines) + "\n",
        "width": 980,
        "height": max(240, rows * 128 + 56),
        "nodes": laid_out,
        "edges": edges,
    }


def _assemble_wiki_modules(
    files: list[dict[str, Any]],
    symbol_graph: dict[str, Any],
    entrypoints_set: set[str],
    rules: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    syms_by_path: dict[str, list[dict[str, Any]]] = {}
    for sym in symbol_graph.get("symbols") or []:
        if isinstance(sym, dict) and sym.get("path"):
            syms_by_path.setdefault(str(sym["path"]), []).append(
                {
                    "name": str(sym.get("name") or ""),
                    "kind": str(sym.get("kind") or "symbol"),
                    "line": int(sym.get("line") or 1),
                    "end_line": int(sym.get("end_line") or sym.get("line") or 1),
                    "signature": redact_pii(str(sym.get("signature") or ""))[0][:200],
                }
            )
    rules_by_path: dict[str, list[str]] = {}
    for rl in rules:
        s_path = str(rl.get("source_path") or "")
        if s_path and rl.get("rule_id"):
            rules_by_path.setdefault(s_path, []).append(str(rl["rule_id"]))

    imports_by_path = symbol_graph.get("imports_by_path") or {}
    importers_by_path = symbol_graph.get("importers_by_path") or {}
    callers_by_path = symbol_graph.get("callers_by_path") or {}
    callees_by_path: dict[str, set[str]] = {}
    for ce in symbol_graph.get("call_edges") or []:
        c_src = str(ce.get("caller_path") or "")
        c_dst = str(ce.get("callee_path") or "")
        if c_src and c_dst and c_src != c_dst:
            callees_by_path.setdefault(c_src, set()).add(c_dst)

    modules: list[dict[str, Any]] = []
    for f_entry in files:
        path = str(f_entry.get("path") or "")
        importers = list(importers_by_path.get(path) or [])
        callers = list(callers_by_path.get(path) or [])
        fan_in = len(set(importers) | set(callers))
        modules.append(
            {
                "path": path,
                "language": str(f_entry.get("language") or "text"),
                "projection_method": str(f_entry.get("projection_method") or "sliding_window"),
                "estimated_lines": int(f_entry.get("estimated_lines") or 0),
                "size_bytes": int(f_entry.get("size_bytes") or 0),
                "is_entrypoint": path in entrypoints_set,
                "fan_in": fan_in,
                "symbols": syms_by_path.get(path, [])[:40],
                "imports": list(imports_by_path.get(path) or []),
                "imported_by": importers,
                "callers": callers,
                "callees": sorted(callees_by_path.get(path, set())),
                "business_rule_ids": rules_by_path.get(path, []),
            }
        )
    return modules


def _try_sync_neo4j_graph(
    settings: Any,
    workspace_id: str,
    commit_sha: str,
    modules: list[dict[str, Any]],
    import_edges: list[dict[str, Any]],
    rules: list[dict[str, Any]],
    now_iso: str,
) -> str:
    if settings is None or not getattr(settings, "neo4j_enabled", False):
        return "local_index"
    try:
        from . import neo4j_store

        ok = neo4j_store.upsert_workspace_code_graph(
            settings,
            workspace_id=workspace_id,
            commit_sha=commit_sha,
            modules=modules,
            import_edges=import_edges,
            business_rules=rules,
            created_at=now_iso,
        )
        return "neo4j" if ok else "local_index"
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("DeepWiki Neo4j sync fell back to local_index: %s", exc)
        return "local_index"


def _build_focus_inspection(
    files_map: dict[str, str],
    modules: list[dict[str, Any]],
    rules: list[dict[str, Any]],
    focus_path: str | None,
    start_line: int = 1,
    end_line: int = 80,
) -> dict[str, Any] | None:
    clean_focus = str(focus_path or "").strip()
    if not clean_focus or clean_focus not in files_map:
        return None
    lines = files_map[clean_focus].splitlines()
    s_ln = max(1, min(int(start_line or 1), max(1, len(lines))))
    e_ln = max(s_ln, min(int(end_line or (s_ln + 79)), len(lines)))
    snippet, _ = redact_pii("\n".join(lines[s_ln - 1 : e_ln]))
    mod_meta = next((m for m in modules if m["path"] == clean_focus), None)
    mod_rules = [r for r in rules if r.get("source_path") == clean_focus]
    return {
        "path": clean_focus,
        "start_line": s_ln,
        "end_line": e_ln,
        "total_lines": len(lines),
        "snippet": snippet,
        "module": mod_meta,
        "business_rules": mod_rules,
    }


def _read_focus_file(
    ws: MissionWorkspace, commit_sha: str, current_head: str, focus_path: str | None
) -> dict[str, str]:
    """Read only the inspected file, so a cached wiki does not re-read the repository."""
    clean_focus = str(focus_path or "").strip()
    if not clean_focus:
        return {}
    revision = None if commit_sha == current_head else commit_sha
    try:
        content = ws.read_file(clean_focus, revision=revision)
    except (FileNotFoundError, WorkspaceError, ValueError, OSError):
        return {}
    if "\x00" in content or len(content.encode("utf-8")) > MAX_STORED_FILE_BYTES:
        return {}
    return {clean_focus: content}


def build_workspace_deepwiki(
    ws: MissionWorkspace,
    *,
    settings: Any = None,
    revision: str | None = None,
    focus_path: str | None = None,
    start_line: int = 1,
    end_line: int = 80,
    pod_e_dialects: list[str] | None = None,
    force_rebuild: bool = False,
) -> dict[str, Any]:
    """Synthesize a commit-SHA-pinned local Engineering Wiki & Business-Rule Dictionary."""
    if settings is not None and not getattr(settings, "project_deepwiki_enabled", True):
        return {
            "schema_version": DEEPWIKI_SCHEMA_VERSION,
            "enabled": False,
            "workspace_id": ws.workspace_id,
        }

    current_head = ws.current_head()
    commit_sha = _resolve_commit_sha(ws, revision)
    cache_path = _deepwiki_cache_path(ws, commit_sha)
    if not force_rebuild and cache_path.is_file():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(cached, dict) and cached.get("commit_sha") == commit_sha:
                cached["focus_inspect"] = _build_focus_inspection(
                    _read_focus_file(ws, commit_sha, current_head, focus_path),
                    cached.get("modules") or [],
                    (cached.get("business_rule_atlas") or {}).get("rules") or [],
                    focus_path,
                    start_line=start_line,
                    end_line=end_line,
                )
                return cached
        except (OSError, json.JSONDecodeError):
            pass

    files_map = _read_files_at_commit(ws, commit_sha, current_head)
    idx = _index_for_commit(ws, commit_sha, current_head, files_map, settings)
    aim = load_workspace_aim(ws) or generate_workspace_aim(ws, index_data=idx, settings=settings)
    symbol_graph = idx.get("symbol_graph") or {}
    test_disc = idx.get("test_discovery") or aim.get("test_discovery") or {}
    entrypoints = [str(e) for e in (aim.get("entrypoints") or test_disc.get("entrypoints") or [])]

    rule_atlas = build_business_rule_atlas(
        source_files=files_map,
        commit_sha=commit_sha,
        dialects=pod_e_dialects,
        test_files=[str(tf) for tf in (test_disc.get("test_files") or [])],
    )
    rules = rule_atlas["rules"]
    modules = _assemble_wiki_modules(
        list(idx.get("files") or []),
        symbol_graph,
        set(entrypoints),
        rules,
    )
    now_iso = datetime.now(UTC).isoformat()
    graph_backend = _try_sync_neo4j_graph(
        settings,
        ws.workspace_id,
        commit_sha,
        modules,
        list(symbol_graph.get("import_edges") or []),
        rules,
        now_iso,
    )

    payload: dict[str, Any] = {
        "schema_version": DEEPWIKI_SCHEMA_VERSION,
        "enabled": True,
        "local_only": True,
        "workspace_id": ws.workspace_id,
        "base_commit": ws.base_commit,
        "commit_sha": commit_sha,
        "graph_backend": graph_backend,
        "generated_at": now_iso,
        "overview": {
            "repository_summary": redact_pii(str(aim.get("repository_summary") or ""))[0],
            "primary_language": str(aim.get("primary_language") or "unknown"),
            "detected_languages": list(aim.get("detected_languages") or []),
            "frameworks": list(aim.get("frameworks") or []),
            "entrypoints": entrypoints,
            "complexity_assessment": str(aim.get("complexity_assessment") or "medium"),
            "total_files": len(modules),
            "total_symbols": len(symbol_graph.get("symbols") or []),
            "total_import_edges": len(symbol_graph.get("import_edges") or []),
            "total_call_edges": len(symbol_graph.get("call_edges") or []),
            "total_business_rules": rule_atlas["total_rules"],
            "pod_e_dialects": rule_atlas["pod_e_dialects"],
        },
        "hotspots": list(symbol_graph.get("hotspots") or []),
        "modules": modules,
        "business_rule_atlas": rule_atlas,
        "diagrams": {
            "module_graph": _build_module_mermaid_diagram(
                modules, list(symbol_graph.get("import_edges") or []), commit_sha
            ),
            "data_flow_graph": _build_data_flow_diagram(entrypoints, modules, rules, commit_sha),
        },
    }

    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        ws._write_git_exclude(ws.workspace_dir)
        cache_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    except OSError as exc:
        LOGGER.debug("DeepWiki cache persistence skipped: %s", exc)

    payload["focus_inspect"] = _build_focus_inspection(
        files_map, modules, rules, focus_path, start_line=start_line, end_line=end_line
    )
    return payload
