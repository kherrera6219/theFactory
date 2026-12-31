"""Fast incremental compiler and typecheck diagnostics routed via sandbox_exec."""

from __future__ import annotations

import asyncio
import json
import logging
import posixpath
import re
import shlex
from pathlib import Path
from typing import Any

from shared_runtime.pii_guard import redact_pii

from .cross_file_check import check_browser_bundle
from .indexer_ast_extractors import _infer_file_language
from .llm_delegation.adapters import ToolDefinition
from .rqca_agent import _LANGUAGE_RUNTIMES, _vendored_test_runtime
from .rqca_sandbox_commands import (
    _TS_COMPILE_CHECK_COMMAND,
    _extract_stubbed_deps_from_stderr,
)
from .tools_types import (
    _DEFAULT_WORKSPACE_IMAGE,
    ToolExecutionContext,
    ToolResult,
    ToolSpec,
    wrap_untrusted_content,
)
from .workspace import MissionWorkspace, WorkspaceError, validate_workspace_rel_path

LOGGER = logging.getLogger(__name__)

_MAX_DIAGNOSTICS = 100
_TSC_DIAG_RE = re.compile(r"^(.+?)\((\d+),(\d+)\):\s+(error|warning)\s+([A-Z]+\d+):\s+(.+)$")
_COLON_DIAG_RE = re.compile(
    r"^([^:\n]+):(\d+)(?::(\d+))?:\s*(?:(error|warning|fatal error|note):\s*)?(.+)$",
    re.IGNORECASE,
)

_SECONDARY_TEMPLATES: dict[str, tuple[tuple[str, ...], str, str]] = {
    "c": ((".c", ".h"), "gcc -fsyntax-only -Wall -Wextra -fno-diagnostics-show-caret -I/workspace {paths}", "gcc_syntax"),
    "cpp": ((".cpp", ".cc", ".cxx", ".hpp", ".h"), "g++ -std=c++20 -fsyntax-only -Wall -Wextra -fno-diagnostics-show-caret -I/workspace {paths}", "gxx_syntax"),
    "c++": ((".cpp", ".cc", ".cxx", ".hpp", ".h"), "g++ -std=c++20 -fsyntax-only -Wall -Wextra -fno-diagnostics-show-caret -I/workspace {paths}", "gxx_syntax"),
    "java": ((".java",), "mkdir -p /tmp/jclasses && javac -Xlint:all -d /tmp/jclasses -cp /workspace {paths}", "javac"),
    "php": ((".php",), 'for f in {paths}; do [ -f "$f" ] && php -l "$f" >/dev/null || exit $?; done', "php_lint"),
    "ruby": ((".rb",), 'for f in {paths}; do [ -f "$f" ] && ruby -c "$f" >/dev/null || exit $?; done', "ruby_syntax"),
    "zig": ((".zig",), 'for f in {paths}; do [ -f "$f" ] && env HOME=/tmp zig ast-check "$f" || exit $?; done', "zig_ast_check"),
    "haskell": ((".hs",), "env HOME=/tmp ghc -fno-code -i/workspace -outputdir /tmp {paths}", "ghc_typecheck"),
    "ocaml": ((".mli", ".ml"), "export HOME=/tmp; mkdir -p /tmp/oc && cp -R /workspace/. /tmp/oc/ && ocamlc -stop-after typing -I /tmp/oc {oc_paths}", "ocamlc_typecheck"),
}


def _agent_tools() -> Any:
    from . import agent_tools as _mod

    return _mod


def _resolve_diagnostic_image(language: str, settings: Any) -> str:
    norm = str(language or "python").strip().lower() or "python"
    vendored = _vendored_test_runtime(norm, settings)
    if vendored is not None:
        return str(vendored["image"])
    if norm in {"typescript", "javascript"}:
        return "thefactory/sandbox-test-node:1"
    runtime_entry = _LANGUAGE_RUNTIMES.get(norm) or {}
    return str(runtime_entry.get("base_image") or _DEFAULT_WORKSPACE_IMAGE)


def _select_target_paths(ws: MissionWorkspace, raw_paths: list[Any] | None) -> list[str]:
    if raw_paths:
        cleaned: list[str] = []
        for item in raw_paths[:50]:
            rel = validate_workspace_rel_path(str(item or ""))
            if rel not in cleaned:
                cleaned.append(rel)
        return cleaned
    modified = [p for p in ws.modified_files("baseline") if not p.startswith(".thefactory/")]
    return modified[:50] if modified else [str(entry["path"]) for entry in ws.list_files()[:50]]


def _infer_diagnostics_language(explicit_lang: str, target_lang: str, paths: list[str]) -> str:
    if explicit_lang:
        return explicit_lang.strip().lower()
    for rel in paths:
        inferred = _infer_file_language(rel)
        if inferred and inferred != "text":
            return inferred
    return (target_lang or "python").strip().lower() or "python"


def _quoted_workspace_paths(paths: list[str], *, exts: tuple[str, ...]) -> str:
    chosen = [p for p in paths if not exts or p.lower().endswith(exts)]
    return " ".join(shlex.quote(f"/workspace/{p}") for p in chosen[:40])


def _go_package_targets(paths: list[str]) -> str:
    dirs: list[str] = []
    for rel in paths:
        if rel.endswith(".go"):
            parent = posixpath.dirname(rel)
            pkg = "./" if not parent else f"./{parent}"
            if pkg not in dirs:
                dirs.append(pkg)
    return " ".join(shlex.quote(d) for d in (dirs or ["./..."]))


def _build_secondary_command(lang: str, paths: list[str]) -> tuple[str, str]:
    """Return ``(command, tool)``; the command is empty when nothing can be checked."""
    if lang in {"csharp", "c#"}:
        return (
            "mkdir -p /tmp/cswork && cp -R /workspace/. /tmp/cswork/ && cd /tmp/cswork && env HOME=/tmp DOTNET_CLI_HOME=/tmp dotnet build --no-restore -v quiet -clp:NoSummary",
            "dotnet_build",
        )
    spec = _SECONDARY_TEMPLATES.get(lang)
    if spec is None:
        return "", "noop"
    exts, tmpl, tool_kind = spec
    q_paths = _quoted_workspace_paths(paths, exts=exts)
    if not q_paths:
        return "", tool_kind
    return tmpl.format(paths=q_paths, oc_paths=q_paths.replace("/workspace/", "/tmp/oc/")), tool_kind  # nosec B108


def _build_diagnostic_command(language: str, paths: list[str], all_ws_paths: set[str]) -> tuple[str, str]:
    lang = language.lower()
    if lang == "typescript":
        fast_ts = _TS_COMPILE_CHECK_COMMAND.replace(
            "--noEmit --skipLibCheck",
            "--noEmit --skipLibCheck --pretty false --incremental --tsBuildInfoFile /tmp/tsc.tsbuildinfo",
        )
        return fast_ts, "tsc"
    if lang == "javascript":
        q_paths = _quoted_workspace_paths(paths, exts=(".js", ".mjs", ".cjs"))
        return (f'for f in {q_paths}; do [ -f "$f" ] && node --check "$f" || exit $?; done' if q_paths else "", "node_check")
    if lang == "python":
        q_paths = _quoted_workspace_paths(paths, exts=(".py",))
        if not q_paths:
            return "", "python"
        cmd = (
            "export PYTHONPYCACHEPREFIX=/tmp/pycache; "
            f"if command -v ruff >/dev/null 2>&1; then ruff check --output-format=json --no-cache {q_paths}; "
            f"else python -m py_compile {q_paths}; fi"
        )
        return cmd, "ruff_or_pycompile"
    if lang == "rust":
        if "Cargo.toml" in all_ws_paths:
            return (
                "mkdir -p /tmp/rsw && cp -R /workspace/. /tmp/rsw/ && cd /tmp/rsw && "
                "env HOME=/tmp CARGO_HOME=/tmp/cargo CARGO_TARGET_DIR=/tmp/target cargo check --offline --message-format=json",
                "cargo_check",
            )
        rust_paths = [p for p in paths if p.lower().endswith(".rs")]
        if not rust_paths:
            return "", "rustc_check"
        q_first = _quoted_workspace_paths(rust_paths[:1], exts=(".rs",))
        return f"rustc --crate-type=lib --emit=metadata --error-format=json --out-dir /tmp {q_first}", "rustc_check"
    if lang == "go":
        pkgs = _go_package_targets(paths)
        return (
            f"mkdir -p /tmp/gow && cp -R /workspace/. /tmp/gow/ && cd /tmp/gow && env HOME=/tmp GOCACHE=/tmp/gocache GOPATH=/tmp/gopath go vet {pkgs}",
            "go_vet",
        )
    return _build_secondary_command(lang, paths)


def _clean_diag_path(raw_path: str) -> str:
    cleaned = raw_path.strip().replace("\\", "/")
    for prefix in ("/workspace/", "/tmp/tscw/", "/tmp/rsw/", "/tmp/gow/", "/tmp/cswork/", "/tmp/oc/", "./"):  # nosec B108
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :]
    return cleaned


def _parse_ruff_json(stdout: str) -> list[dict[str, Any]] | None:
    stripped = stdout.strip()
    if not stripped.startswith("["):
        return None
    try:
        items = json.loads(stripped)
    except json.JSONDecodeError:
        return None
    if not isinstance(items, list):
        return None
    diags: list[dict[str, Any]] = []
    for item in items[:_MAX_DIAGNOSTICS]:
        if isinstance(item, dict):
            loc = item.get("location") or {}
            diags.append(
                {
                    "file": _clean_diag_path(str(item.get("filename") or "")),
                    "line": int(loc.get("row") or 1),
                    "column": int(loc.get("column") or 1),
                    "severity": "error",
                    "code": str(item.get("code") or "RUFF"),
                    "message": redact_pii(str(item.get("message") or ""))[0][:300],
                }
            )
    return diags


def _parse_cargo_json_lines(combined: str) -> list[dict[str, Any]]:
    diags: list[dict[str, Any]] = []
    for line in combined.splitlines():
        text = line.strip()
        if not text.startswith("{"):
            continue
        try:
            obj = json.loads(text)
        except json.JSONDecodeError:
            continue
        msg_obj = obj.get("message") if isinstance(obj, dict) and obj.get("reason") == "compiler-message" else obj
        if not isinstance(msg_obj, dict) or not msg_obj.get("spans"):
            continue
        level = str(msg_obj.get("level") or "error").lower()
        if level not in {"error", "warning"}:
            continue
        primary = next((sp for sp in msg_obj["spans"] if isinstance(sp, dict) and sp.get("is_primary")), msg_obj["spans"][0])
        if not isinstance(primary, dict):
            continue
        code_obj = msg_obj.get("code")
        code_str = str(code_obj.get("code") or "") if isinstance(code_obj, dict) else ""
        diags.append(
            {
                "file": _clean_diag_path(str(primary.get("file_name") or "")),
                "line": int(primary.get("line_start") or 1),
                "column": int(primary.get("column_start") or 1),
                "severity": "warning" if level == "warning" else "error",
                "code": code_str or "RUSTC",
                "message": redact_pii(str(msg_obj.get("message") or ""))[0][:300],
            }
        )
        if len(diags) >= _MAX_DIAGNOSTICS:
            break
    return diags


def _parse_single_text_diag_line(line: str, tool_kind: str) -> dict[str, Any] | None:
    tsc_m = _TSC_DIAG_RE.match(line)
    if tsc_m:
        return {
            "file": _clean_diag_path(tsc_m.group(1)),
            "line": int(tsc_m.group(2)),
            "column": int(tsc_m.group(3)),
            "severity": tsc_m.group(4).lower(),
            "code": tsc_m.group(5),
            "message": redact_pii(tsc_m.group(6))[0][:300],
        }
    col_m = _COLON_DIAG_RE.match(line)
    if col_m and not line.startswith("http"):
        sev_raw = str(col_m.group(4) or "error").lower()
        if sev_raw == "note":
            return None
        return {
            "file": _clean_diag_path(col_m.group(1)),
            "line": int(col_m.group(2)),
            "column": int(col_m.group(3) or 1),
            "severity": "warning" if "warn" in sev_raw else "error",
            "code": tool_kind.upper(),
            "message": redact_pii(col_m.group(5))[0][:300],
        }
    return None


def _parse_line_diagnostics(combined: str, tool_kind: str) -> list[dict[str, Any]]:
    if tool_kind == "ruff_or_pycompile":
        ruff_diags = _parse_ruff_json(combined)
        if ruff_diags is not None:
            return ruff_diags
    if tool_kind in {"cargo_check", "rustc_check"}:
        cargo_diags = _parse_cargo_json_lines(combined)
        if cargo_diags:
            return cargo_diags

    diags: list[dict[str, Any]] = []
    for raw_line in combined.splitlines():
        line = raw_line.strip()
        if line:
            parsed = _parse_single_text_diag_line(line, tool_kind)
            if parsed is not None:
                diags.append(parsed)
            if len(diags) >= _MAX_DIAGNOSTICS:
                break
    return diags


def _static_browser_bundle_diagnostics(ws: MissionWorkspace, language: str) -> list[dict[str, Any]]:
    if language not in {"javascript", "typescript"}:
        return []
    findings = check_browser_bundle(ws.build_source_bundle_excerpt(max_chars=300_000))
    return [
        {
            "file": str(f.get("file") or ""),
            "line": int(f.get("line") or 1),
            "column": 1,
            "severity": "error",
            "code": f"BUNDLE_{str(f.get('kind') or 'SEAM').upper()}",
            "message": redact_pii(str(f.get("message") or ""))[0][:300],
        }
        for f in findings[:25]
    ]


def _resolve_workspace_deps_dir(ws: MissionWorkspace, settings: Any) -> str | None:
    dep_root = str(getattr(settings, "dep_cache_root", "") or "").strip()
    if not dep_root:
        return None
    candidate = Path(dep_root) / ws.workspace_id
    return str(candidate) if candidate.is_dir() else None


def _not_checked_result(call_id: str, language: str, tool_kind: str, paths: list[str]) -> ToolResult:
    """Say plainly that nothing was checked; a pass here would hide broken code."""
    reason = (
        f"No diagnostic tool is configured for {language!r}."
        if tool_kind == "noop"
        else f"None of the selected files can be checked as {language!r}."
    )
    payload = {
        "status": "NOT_CHECKED",
        "language": language,
        "tool": tool_kind,
        "reason": reason,
        "checked_paths": [],
        "skipped_paths": paths,
        "error_count": 0,
        "warning_count": 0,
        "diagnostics": [],
    }
    return ToolResult(
        call_id, "sandbox.diagnostics", json.dumps(payload, indent=2), output_data=payload, is_sandbox=True
    )


async def _tool_sandbox_diagnostics(args: dict[str, Any], ctx: ToolExecutionContext) -> ToolResult:
    """Run fast incremental compiler/typecheck/lint diagnostics inside the hardened sandbox."""
    call_id = str(args.get("_call_id") or "")
    if ctx.settings is not None and not getattr(ctx.settings, "agent_tools_sandbox_diagnostics_enabled", True):
        return ToolResult(
            call_id,
            "sandbox.diagnostics",
            "Tool sandbox.diagnostics is disabled by AGENT_TOOLS_SANDBOX_DIAGNOSTICS_ENABLED=false.",
            is_error=True,
        )
    if ctx.workspace is None:
        return ToolResult(call_id, "sandbox.diagnostics", "No workspace bound.", is_error=True)

    try:
        target_paths = await asyncio.to_thread(_select_target_paths, ctx.workspace, args.get("paths"))
        all_entries = await asyncio.to_thread(ctx.workspace.list_files)
    except (WorkspaceError, ValueError, OSError) as exc:
        return ToolResult(call_id, "sandbox.diagnostics", f"Invalid diagnostic paths: {exc}", is_error=True)

    all_ws_paths = {str(e["path"]) for e in all_entries}
    language = _infer_diagnostics_language(str(args.get("language") or ""), ctx.target_language, target_paths)
    command, tool_kind = _build_diagnostic_command(language, target_paths, all_ws_paths)
    if not command:
        return _not_checked_result(call_id, language, tool_kind, target_paths)
    base_image = _resolve_diagnostic_image(language, ctx.settings)
    timeout_s = max(3, min(45, int(args.get("timeout_seconds") or 25)))
    docker_bin = str(getattr(ctx.settings, "docker_bin", "docker") or "docker")
    deps_dir = _resolve_workspace_deps_dir(ctx.workspace, ctx.settings)

    static_diags = await asyncio.to_thread(_static_browser_bundle_diagnostics, ctx.workspace, language)
    sandbox_res = await _agent_tools().run_in_sandbox(
        docker_bin=docker_bin,
        workspace_dir=ctx.workspace.workspace_dir,
        base_image=base_image,
        command=command,
        timeout_seconds=timeout_s,
        deps_dir=deps_dir,
    )

    clean_stderr, stubbed_deps = _extract_stubbed_deps_from_stderr(sandbox_res.stderr)
    combined_out = "\n".join(p for p in (sandbox_res.stdout, clean_stderr) if p).strip()
    parsed_diags = (static_diags + _parse_line_diagnostics(combined_out, tool_kind))[:_MAX_DIAGNOSTICS]

    error_count = sum(1 for d in parsed_diags if d.get("severity") == "error")
    warning_count = sum(1 for d in parsed_diags if d.get("severity") == "warning")
    if sandbox_res.infrastructure_error:
        status = "INFRA_ERROR"
    elif sandbox_res.timed_out:
        status = "TIMEOUT"
    elif sandbox_res.exit_code == 127 and error_count == 0:
        # The checker itself is missing from the image, which says nothing about the code.
        status = "NOT_CHECKED"
    elif sandbox_res.exit_code == 0 and error_count == 0:
        status = "PASS"
    else:
        status = "FAIL"
        error_count = max(1, error_count) if sandbox_res.exit_code != 0 else error_count

    payload = {
        "status": status,
        "language": language,
        "tool": tool_kind,
        "base_image": sandbox_res.base_image,
        "checked_paths": target_paths,
        "exit_code": sandbox_res.exit_code,
        "timed_out": sandbox_res.timed_out,
        "infrastructure_error": sandbox_res.infrastructure_error,
        "warm_pool_hit": sandbox_res.warm_pool_hit,
        "error_count": error_count,
        "warning_count": warning_count,
        "external_deps_stubbed": stubbed_deps,
        "diagnostics": parsed_diags,
        "raw_output_preview": redact_pii(combined_out[-4000:])[0],
    }
    return ToolResult(
        call_id,
        "sandbox.diagnostics",
        wrap_untrusted_content(json.dumps(payload, indent=2), source="sandbox.diagnostics", kind="sandbox_output"),
        output_data=payload,
        is_error=bool(sandbox_res.infrastructure_error),
        is_sandbox=True,
    )


def build_sandbox_diagnostics_tool_spec() -> ToolSpec:
    """Build the ToolRegistry specification for ``sandbox.diagnostics``."""
    return ToolSpec(
        ToolDefinition(
            name="sandbox.diagnostics",
            description=(
                "Run fast incremental compiler, typecheck, and linter diagnostics "
                "(tsc --noEmit, ruff, cargo check, go vet, gcc/javac/dotnet) inside the sandbox."
            ),
            parameters={
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "paths": {"type": "array", "maxItems": 50, "items": {"type": "string"}},
                    "language": {"type": "string"},
                    "timeout_seconds": {"type": "integer", "minimum": 3, "maximum": 45},
                },
            },
        ),
        _tool_sandbox_diagnostics,
        is_mutating=False,
        is_sandbox=True,
    )
