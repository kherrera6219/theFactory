"""Workspace inspection, file mutation, symbol extraction, and sandbox tool handlers."""

from __future__ import annotations

import ast
import asyncio
import fnmatch
import json
import logging
import re
import time
from typing import Any

from .rqca_agent import (
    _DEFAULT_TEST_COMMAND_TEMPLATES,
    _LANGUAGE_RUNTIMES,
    _vendored_test_runtime,
)
from .tools_types import (
    _DEFAULT_WORKSPACE_IMAGE,
    _MAX_READ_CHARS,
    ToolExecutionContext,
    ToolResult,
    _is_untrusted_doc_path,
    wrap_untrusted_content,
)
from .workspace import MissionWorkspace, WorkspaceError, validate_workspace_rel_path

LOGGER = logging.getLogger(__name__)

_SYMBOL_RE = re.compile(
    r"^\s*(?:export\s+)?(?:async\s+)?"
    r"(def|class|function|interface|type|struct|enum|fn|func|impl)\s+"
    r"([A-Za-z_][A-Za-z0-9_]*)",
    re.MULTILINE,
)


def _agent_tools() -> Any:
    from . import agent_tools as _mod

    return _mod


def _resolve_sandbox_runtime(
    workspace: MissionWorkspace | None,
    language: str,
    settings: Any,
) -> tuple[str, str]:
    norm_lang = str(language or "python").strip().lower() or "python"
    vendored = _vendored_test_runtime(norm_lang, settings)
    if vendored is not None:
        base_image = str(vendored["image"])
    else:
        runtime_entry = _LANGUAGE_RUNTIMES.get(norm_lang) or {}
        base_image = str(runtime_entry.get("base_image") or _DEFAULT_WORKSPACE_IMAGE)

    test_command = ""
    if norm_lang == "python" and workspace is not None:
        test_command = "python -m pytest -q"
    elif norm_lang in _DEFAULT_TEST_COMMAND_TEMPLATES:
        test_command = (
            _DEFAULT_TEST_COMMAND_TEMPLATES[norm_lang]
            .replace("{test_filename}", "")
            .strip()
        )
    if not test_command:
        test_command = "pytest -q" if norm_lang == "python" else "true"
    return base_image, test_command


async def _tool_workspace_list(
    args: dict[str, Any],
    ctx: ToolExecutionContext,
) -> ToolResult:
    call_id = str(args.get("_call_id") or "")
    if ctx.workspace is None:
        return ToolResult(call_id, "workspace.list", "No workspace bound.", is_error=True)
    subdir = str(args.get("subdirectory") or "/")
    limit = max(1, min(500, int(args.get("limit") or 200)))
    entries = await asyncio.to_thread(ctx.workspace.list_files, subdirectory=subdir)
    compact = entries[:limit]
    payload_json = json.dumps({"total": len(entries), "files": compact}, indent=2)
    return ToolResult(
        call_id,
        "workspace.list",
        wrap_untrusted_content(
            payload_json,
            source=f"workspace.list:{subdir[:60]}",
            kind="workspace_listing",
        ),
        output_data={"total": len(entries), "files": compact},
    )


async def _tool_workspace_read(
    args: dict[str, Any],
    ctx: ToolExecutionContext,
) -> ToolResult:
    call_id = str(args.get("_call_id") or "")
    if ctx.workspace is None:
        return ToolResult(call_id, "workspace.read", "No workspace bound.", is_error=True)
    rel_path = str(args.get("path") or "").strip()
    revision = args.get("revision")
    start_line = max(1, int(args.get("start_line") or 1))
    end_line = args.get("end_line")
    try:
        content = await asyncio.to_thread(
            ctx.workspace.read_file,
            rel_path,
            revision=str(revision) if revision else None,
        )
    except (FileNotFoundError, WorkspaceError, OSError) as exc:
        return ToolResult(
            call_id, "workspace.read", f"Error reading {rel_path}: {exc}", is_error=True
        )

    lines = content.splitlines()
    last_idx = (
        int(end_line)
        if isinstance(end_line, int) and end_line >= start_line
        else len(lines)
    )
    sliced = "\n".join(lines[start_line - 1 : last_idx])
    if len(sliced) > _MAX_READ_CHARS:
        sliced = sliced[:_MAX_READ_CHARS] + "\n...[truncated]"
    kind = "workspace_doc" if _is_untrusted_doc_path(rel_path) else "workspace_file"
    sliced = wrap_untrusted_content(sliced, source=rel_path, kind=kind)
    return ToolResult(
        call_id,
        "workspace.read",
        sliced,
        output_data={
            "path": rel_path,
            "start_line": start_line,
            "end_line": min(last_idx, len(lines)),
            "total_lines": len(lines),
            "content": sliced,
        },
    )


_MAX_SEARCH_REGEX_LEN = 256
_SEARCH_WALL_DEADLINE_SECONDS = 5.0


def _search_file_lines(
    rel_path: str,
    text: str,
    *,
    query_lower: str,
    compiled: re.Pattern[str] | None,
    remaining: int,
    deadline: float | None = None,
) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    is_doc = _is_untrusted_doc_path(rel_path)
    for lineno, line in enumerate(text.splitlines(), start=1):
        if deadline is not None and lineno % 64 == 0 and time.monotonic() >= deadline:
            break
        hit = bool(compiled.search(line)) if compiled else (query_lower in line.lower())
        if not hit:
            continue
        snippet = line[:240]
        if is_doc:
            snippet = wrap_untrusted_content(snippet, source=rel_path, kind="workspace_doc")
        hits.append({"path": rel_path, "line": lineno, "text": snippet})
        if len(hits) >= remaining:
            break
    return hits


async def _tool_workspace_search(
    args: dict[str, Any],
    ctx: ToolExecutionContext,
) -> ToolResult:
    call_id = str(args.get("_call_id") or "")
    if ctx.workspace is None:
        return ToolResult(call_id, "workspace.search", "No workspace bound.", is_error=True)
    query = str(args.get("query") or "").strip()
    if not query:
        return ToolResult(
            call_id, "workspace.search", "Search query is empty.", is_error=True
        )
    glob_pattern = str(args.get("path_glob") or "").strip()
    max_matches = max(1, min(100, int(args.get("max_matches") or 40)))
    use_regex = bool(args.get("is_regex", False))
    if use_regex and len(query) > _MAX_SEARCH_REGEX_LEN:
        return ToolResult(
            call_id,
            "workspace.search",
            f"Regex query exceeds max length of {_MAX_SEARCH_REGEX_LEN} characters.",
            is_error=True,
        )
    try:
        compiled = re.compile(query, re.IGNORECASE) if use_regex else None
    except re.error as exc:
        return ToolResult(
            call_id, "workspace.search", f"Invalid regex: {exc}", is_error=True
        )

    entries = await asyncio.to_thread(ctx.workspace.list_files)
    matches: list[dict[str, Any]] = []
    query_lower = query.lower()
    deadline = time.monotonic() + _SEARCH_WALL_DEADLINE_SECONDS
    for entry in entries:
        if time.monotonic() >= deadline:
            break
        rel_path = str(entry.get("path") or "")
        if glob_pattern and not fnmatch.fnmatch(rel_path, glob_pattern):
            continue
        try:
            text = await asyncio.to_thread(ctx.workspace.read_file, rel_path)
            file_hits = await asyncio.wait_for(
                asyncio.to_thread(
                    _search_file_lines,
                    rel_path,
                    text,
                    query_lower=query_lower,
                    compiled=compiled,
                    remaining=max_matches - len(matches),
                    deadline=deadline,
                ),
                timeout=max(0.1, deadline - time.monotonic()),
            )
        except (TimeoutError, Exception) as exc:  # noqa: BLE001
            LOGGER.debug(
                "Skipping workspace file %s during search: %s",
                rel_path,
                exc,
            )
            continue
        matches.extend(file_hits)
        if len(matches) >= max_matches:
            break

    payload_json = json.dumps({"query": query, "matches": matches}, indent=2)
    return ToolResult(
        call_id,
        "workspace.search",
        wrap_untrusted_content(
            payload_json,
            source=f"workspace.search:{query[:60]}",
            kind="workspace_search",
        ),
        output_data={"query": query, "matches": matches},
    )


def _extract_symbols_from_text(rel_path: str, text: str) -> list[dict[str, Any]]:
    symbols: list[dict[str, Any]] = []
    if rel_path.endswith(".py"):
        try:
            tree = ast.parse(text)
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    kind = "class" if isinstance(node, ast.ClassDef) else "function"
                    symbols.append(
                        {
                            "path": rel_path,
                            "kind": kind,
                            "name": node.name,
                            "line": node.lineno,
                        }
                    )
            return sorted(symbols, key=lambda item: int(item["line"]))
        except SyntaxError:
            pass
    for match in _SYMBOL_RE.finditer(text):
        line_no = text.count("\n", 0, match.start()) + 1
        symbols.append(
            {
                "path": rel_path,
                "kind": match.group(1),
                "name": match.group(2),
                "line": line_no,
            }
        )
    return symbols


async def _tool_workspace_symbols(
    args: dict[str, Any],
    ctx: ToolExecutionContext,
) -> ToolResult:
    call_id = str(args.get("_call_id") or "")
    if ctx.workspace is None:
        return ToolResult(
            call_id, "workspace.symbols", "No workspace bound.", is_error=True
        )
    target_path = str(args.get("path") or "").strip()
    entries = (
        [{"path": target_path}]
        if target_path
        else (await asyncio.to_thread(ctx.workspace.list_files))[:50]
    )
    symbols: list[dict[str, Any]] = []
    for entry in entries:
        rel_path = str(entry.get("path") or "")
        try:
            text = await asyncio.to_thread(ctx.workspace.read_file, rel_path)
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug(
                "Skipping unreadable workspace file %s during symbol scan: %s",
                rel_path,
                exc,
            )
            continue
        symbols.extend(await asyncio.to_thread(_extract_symbols_from_text, rel_path, text))
    payload_json = json.dumps({"symbols": symbols[:200]}, indent=2)
    return ToolResult(
        call_id,
        "workspace.symbols",
        wrap_untrusted_content(
            payload_json,
            source=f"workspace.symbols:{(target_path or 'workspace')[:60]}",
            kind="workspace_symbols",
        ),
        output_data={"symbols": symbols[:200]},
    )


def _collect_proposed_changes(args: dict[str, Any]) -> dict[str, str | bytes]:
    raw_changes = args.get("changes")
    raw_files = args.get("files")
    file_map: dict[str, str | bytes] = {}
    if isinstance(raw_changes, list):
        for item in raw_changes:
            if isinstance(item, dict) and item.get("path") is not None:
                clean = validate_workspace_rel_path(str(item["path"]))
                file_map[clean] = str(item.get("content") or "")
        return file_map
    if isinstance(raw_files, dict):
        for path_key, content in raw_files.items():
            clean = validate_workspace_rel_path(str(path_key))
            file_map[clean] = str(content or "")
        return file_map
    if isinstance(args.get("path"), str):
        clean = validate_workspace_rel_path(str(args["path"]))
        file_map[clean] = str(args.get("content") or "")
    return file_map


async def _tool_workspace_propose_change(
    args: dict[str, Any],
    ctx: ToolExecutionContext,
) -> ToolResult:
    call_id = str(args.get("_call_id") or "")
    if ctx.workspace is None:
        return ToolResult(
            call_id, "workspace.propose_change", "No workspace bound.", is_error=True
        )
    try:
        file_map = _collect_proposed_changes(args)
    except (WorkspaceError, ValueError) as exc:
        return ToolResult(
            call_id,
            "workspace.propose_change",
            f"Workspace write rejected: {exc}",
            is_error=True,
        )
    if not file_map:
        return ToolResult(
            call_id,
            "workspace.propose_change",
            "No file changes specified.",
            is_error=True,
        )

    if ctx.slice_files:
        try:
            allowed_set = {validate_workspace_rel_path(p) for p in ctx.slice_files}
        except (WorkspaceError, ValueError) as exc:
            return ToolResult(
                call_id,
                "workspace.propose_change",
                f"Workspace write rejected: {exc}",
                is_error=True,
            )
        disallowed = [p for p in file_map if p not in allowed_set]
        if disallowed:
            return ToolResult(
                call_id,
                "workspace.propose_change",
                f"Files outside allowed slice scope: {disallowed}",
                is_error=True,
            )

    commit_msg = str(
        args.get("commit_message") or f"mission {ctx.mission_id}: {ctx.agent_id} edit"
    )
    try:
        head = await asyncio.to_thread(
            ctx.workspace.write_files, file_map, message=commit_msg
        )
        modified = await asyncio.to_thread(ctx.workspace.modified_files, "baseline")
        diff_text = await asyncio.to_thread(ctx.workspace.diff, "baseline")
    except (WorkspaceError, OSError) as exc:
        return ToolResult(
            call_id,
            "workspace.propose_change",
            f"Workspace write rejected: {exc}",
            is_error=True,
        )

    return ToolResult(
        call_id,
        "workspace.propose_change",
        json.dumps(
            {
                "head_commit": head,
                "written_files": sorted(file_map),
                "modified_files": modified,
                "diff_preview": diff_text[:4000],
            },
            indent=2,
        ),
        output_data={
            "head_commit": head,
            "written_files": sorted(file_map),
            "modified_files": modified,
        },
        is_mutating=True,
    )


async def _tool_sandbox_run_tests(
    args: dict[str, Any],
    ctx: ToolExecutionContext,
) -> ToolResult:
    call_id = str(args.get("_call_id") or "")
    if ctx.workspace is None:
        return ToolResult(
            call_id, "sandbox.run_tests", "No workspace bound.", is_error=True
        )
    default_image, default_cmd = _resolve_sandbox_runtime(
        ctx.workspace, ctx.target_language, ctx.settings
    )
    command = str(args.get("command") or default_cmd).strip() or default_cmd
    # Always ignore any caller-supplied base_image; use the runtime-resolved image.
    base_image = default_image
    timeout_s = int(args.get("timeout_seconds") or 30)
    docker_bin = str(getattr(ctx.settings, "docker_bin", "docker") or "docker")

    facade = _agent_tools()
    result = await facade.run_in_sandbox(
        docker_bin=docker_bin,
        workspace_dir=ctx.workspace.workspace_dir,
        base_image=base_image,
        command=command,
        timeout_seconds=timeout_s,
    )
    payload = {
        "exit_code": result.exit_code,
        "succeeded": result.succeeded,
        "timed_out": result.timed_out,
        "infrastructure_error": result.infrastructure_error,
        "base_image": result.base_image,
        "command": command,
        "stdout": result.stdout[-8000:],
        "stderr": result.stderr[-8000:],
    }
    return ToolResult(
        call_id,
        "sandbox.run_tests",
        wrap_untrusted_content(
            json.dumps(payload, indent=2),
            source="sandbox.run_tests",
            kind="sandbox_output",
        ),
        output_data=payload,
        is_error=bool(result.infrastructure_error),
        is_sandbox=True,
    )


async def _tool_sandbox_run(
    args: dict[str, Any],
    ctx: ToolExecutionContext,
) -> ToolResult:
    call_id = str(args.get("_call_id") or "")
    if ctx.workspace is None:
        return ToolResult(call_id, "sandbox.run", "No workspace bound.", is_error=True)
    command = str(args.get("command") or "").strip()
    if not command:
        return ToolResult(call_id, "sandbox.run", "Command is required.", is_error=True)
    default_image, _ = _resolve_sandbox_runtime(
        ctx.workspace, ctx.target_language, ctx.settings
    )
    # Always ignore any caller-supplied base_image; use the runtime-resolved image.
    base_image = default_image
    timeout_s = int(args.get("timeout_seconds") or 30)
    docker_bin = str(getattr(ctx.settings, "docker_bin", "docker") or "docker")

    facade = _agent_tools()
    result = await facade.run_in_sandbox(
        docker_bin=docker_bin,
        workspace_dir=ctx.workspace.workspace_dir,
        base_image=base_image,
        command=command,
        timeout_seconds=timeout_s,
    )
    payload = {
        "exit_code": result.exit_code,
        "succeeded": result.succeeded,
        "timed_out": result.timed_out,
        "infrastructure_error": result.infrastructure_error,
        "stdout": result.stdout[-8000:],
        "stderr": result.stderr[-8000:],
    }
    return ToolResult(
        call_id,
        "sandbox.run",
        wrap_untrusted_content(
            json.dumps(payload, indent=2),
            source="sandbox.run",
            kind="sandbox_output",
        ),
        output_data=payload,
        is_error=bool(result.infrastructure_error),
        is_sandbox=True,
    )
