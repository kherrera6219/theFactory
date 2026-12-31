"""Serialize and parse multi-file delivery trees.

Used by specialist codegen and disk delivery so an imported or SOW-promised
tree is written as many files, not one invented blob. Paths are relative;
callers must still apply containment checks before writing to disk.
"""

from __future__ import annotations

import ast
import logging
import os
import re
from typing import Any

from .source_literals import (
    RUST_RAW_PREFIXES,
    skip_jsx_element,
    skip_rust_quote,
    skip_rust_raw_string,
)

LOGGER = logging.getLogger(__name__)

FILE_MARKER = re.compile(r"^## FILE:?\s+(.+)$", re.MULTILINE)
_REDACTED_PLACEHOLDER_MARKER = "[REDACTED-"
_CONTENT_CEILING_MARKER = "[CONTENT_CEILING_EXCEEDED:"
_MAX_FILES = 250
_MAX_PATH = 240
# Raised from 200k to 2M chars to eliminate silent mid-expression truncation of
# large generated files (e.g. GameSimulation.ts / HudController.ts at exactly 200,000 chars).
_MAX_CONTENT_CHARS = 2_000_000


def _apply_content_ceiling(path: str, content: str) -> str:
    """Cap and explicitly flag runaway blobs exceeding the 2 MB safety ceiling."""
    if len(content) > _MAX_CONTENT_CHARS:
        LOGGER.error(
            "file_tree: content exceeded safety ceiling for %s (%d chars > %d); capping with explicit marker",
            path,
            len(content),
            _MAX_CONTENT_CHARS,
        )
        notice = (
            f"\n{_CONTENT_CEILING_MARKER} truncated from {len(content)} to {_MAX_CONTENT_CHARS} chars]"
        )
        return content[: max(0, _MAX_CONTENT_CHARS - len(notice))] + notice
    return content


_JS_TS_EXTS = (".ts", ".tsx", ".mts", ".js", ".jsx", ".mjs", ".cjs")
# ``.ts`` and ``.mts`` cannot hold JSX, and ``<T>x`` there is a type assertion.
_JSX_EXTS = (".tsx", ".js", ".jsx", ".mjs", ".cjs")
_BRACE_LANG_EXTS = _JS_TS_EXTS + (".go", ".rs", ".java", ".kt", ".cs", ".c", ".cpp", ".cc", ".h", ".hpp", ".php", ".zig")
_REGEX_PRECEDING_CHARS = frozenset("([{},;:?=!&|^~+-*%<>/")
_REGEX_PRECEDING_KEYWORDS = frozenset({
    "return",
    "throw",
    "case",
    "delete",
    "void",
    "typeof",
    "yield",
    "await",
    "new",
    "in",
    "instanceof",
    "of",
    "else",
    "do",
    "export",
    "default",
})
_TRUNCATION_MARKER_RE = re.compile(
    r"(?:\.\.\.\s*\[truncated\]|\[truncated\s+at\s+\d+)",
    re.IGNORECASE,
)
_HTML_OPEN_STYLE_RE = re.compile(r"<style\b[^>]*>", re.IGNORECASE)
_HTML_CLOSE_STYLE_RE = re.compile(r"</style\s*>", re.IGNORECASE)
_HTML_OPEN_SCRIPT_RE = re.compile(r"<script\b[^>]*>", re.IGNORECASE)
_HTML_CLOSE_SCRIPT_RE = re.compile(r"</script\s*>", re.IGNORECASE)
_TRAILING_INCOMPLETE_RE = re.compile(
    r"(?:\b(?:const|let|var|return|import|export|if|else|for|while|new|typeof|await|yield)\s*|"
    r"[,(+\-*/&|=?:]|=>|\.\s*)$"
)


def _check_html_completeness(stripped: str) -> list[str]:
    issues: list[str] = []
    lower = stripped.lower()
    open_styles = len(_HTML_OPEN_STYLE_RE.findall(stripped))
    close_styles = len(_HTML_CLOSE_STYLE_RE.findall(stripped))
    if open_styles > close_styles:
        issues.append(f"unclosed_style_tag:{open_styles - close_styles}")
    open_scripts = len(_HTML_OPEN_SCRIPT_RE.findall(stripped))
    close_scripts = len(_HTML_CLOSE_SCRIPT_RE.findall(stripped))
    if open_scripts > close_scripts:
        issues.append(f"unclosed_script_tag:{open_scripts - close_scripts}")
    if ("<!doctype" in lower or "<html" in lower) and "</html>" not in lower and "</body>" not in lower:
        issues.append("missing_closing_html_tag")
    return issues


_BRACE_DELIM_DELTAS: dict[str, tuple[int, int, int]] = {
    "{": (1, 0, 0),
    "}": (-1, 0, 0),
    "(": (0, 1, 0),
    ")": (0, -1, 0),
    "[": (0, 0, 1),
    "]": (0, 0, -1),
}


def _skip_block_comment(text: str, start: int) -> tuple[int, bool]:
    end = text.find("*/", start + 2)
    if end == -1:
        return len(text), False
    return end + 2, True


def _skip_line_comment(text: str, start: int) -> int:
    end = text.find("\n", start + 2)
    return len(text) if end == -1 else end + 1


def _skip_quoted(text: str, start: int, quote: str) -> tuple[int, bool]:
    n = len(text)
    i = start + 1
    escaped = False
    while i < n:
        ch = text[i]
        if escaped:
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == quote:
            return i + 1, True
        i += 1
    return n, False


def _check_css_completeness(stripped: str) -> list[str]:
    issues: list[str] = []
    brace = 0
    unclosed_comment = False
    i = 0
    n = len(stripped)
    while i < n:
        ch = stripped[i]
        if ch == "/" and i + 1 < n and stripped[i + 1] == "*":
            i, closed = _skip_block_comment(stripped, i)
            unclosed_comment = not closed
            continue
        if ch in ("'", '"'):
            i, _ = _skip_quoted(stripped, i, ch)
            continue
        if ch == "{":
            brace += 1
        elif ch == "}":
            brace -= 1
        i += 1
    if unclosed_comment:
        issues.append("unclosed_block_comment")
    if brace != 0:
        issues.append(f"unbalanced_css_braces:{brace}")
    return issues


def _check_json_completeness(stripped: str) -> list[str]:
    import json as _json

    try:
        _json.loads(stripped)
    except Exception as exc:  # noqa: BLE001
        return [f"invalid_json:{exc}"]
    return []


def _collect_brace_source_issues(
    *,
    brace: int,
    paren: int,
    bracket: int,
    unclosed_str: str | None,
    unclosed_comment: bool,
    stripped: str,
) -> list[str]:
    issues: list[str] = []
    if unclosed_str is not None:
        issues.append(f"unclosed_string:{unclosed_str}")
    if unclosed_comment:
        issues.append("unclosed_block_comment")
    for label, count in (
        ("unbalanced_braces", brace),
        ("unbalanced_parens", paren),
        ("unbalanced_brackets", bracket),
    ):
        if count != 0:
            issues.append(f"{label}:{count}")
    lines = stripped.splitlines()
    last_line = lines[-1].strip() if lines else ""
    if last_line and not last_line.startswith(("//", "/*", "*")) and _TRAILING_INCOMPLETE_RE.search(last_line):
        issues.append(f"abrupt_eof:{last_line[-40:]}")
    return issues


def _skip_regex_literal(text: str, start: int) -> tuple[int, bool]:
    """Advance past a JS/TS regex literal starting at ``start``; bail on newline/EOF."""
    n = len(text)
    i = start + 1
    in_class = False
    escaped = False
    while i < n:
        ch = text[i]
        if escaped:
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch in ("\n", "\r"):
            return start + 1, False
        elif ch == "[" and not in_class:
            in_class = True
        elif ch == "]" and in_class:
            in_class = False
        elif ch == "/" and not in_class:
            return i + 1, True
        i += 1
    return start + 1, False


def _can_start_regex_literal(prev_char: str | None, prev_word: str) -> bool:
    if prev_char is None:
        return True
    if prev_char in _REGEX_PRECEDING_CHARS:
        return True
    return prev_word in _REGEX_PRECEDING_KEYWORDS


def _skip_template_expression(
    text: str, start: int, *, allow_jsx: bool = False
) -> tuple[int, bool]:
    """Advance from ``${`` in a JS/TS template literal to its matching ``}``."""
    n = len(text)
    i = start
    depth = 1
    prev_char: str | None = "{"
    prev_word = ""
    while i < n and depth > 0:
        i, prev_char, prev_word, _unclosed_str, _unclosed_comment, deltas = _step_brace_token(
            text, i, prev_char, prev_word, allow_js_literals=True, allow_jsx=allow_jsx
        )
        depth += deltas[0]
    return i, depth == 0


def _skip_template_literal(text: str, start: int) -> tuple[int, bool]:
    """Advance past a JS/TS template literal handling ``${...}`` interpolations."""
    n = len(text)
    i = start + 1
    escaped = False
    while i < n:
        ch = text[i]
        if escaped:
            escaped = False
            i += 1
            continue
        if ch == "\\":
            escaped = True
            i += 1
            continue
        if ch == "`":
            return i + 1, True
        if ch == "$" and i + 1 < n and text[i + 1] == "{":
            i, expr_closed = _skip_template_expression(text, i + 2)
            if not expr_closed:
                return n, False
            continue
        i += 1
    return n, False


_BraceStep = tuple[int, str | None, str, str | None, bool, tuple[int, int, int]]


def _skip_jsx_expression(text: str, start: int) -> tuple[int, bool]:
    return _skip_template_expression(text, start, allow_jsx=True)


def _step_dialect_token(
    text: str, i: int, prev_char: str | None, prev_word: str, *, allow_jsx: bool, rust: bool
) -> _BraceStep | None:
    """Step over JSX or a Rust literal, which ordinary quote matching would misread."""
    ch = text[i]
    if allow_jsx and ch == "<" and _can_start_regex_literal(prev_char, prev_word):
        element = skip_jsx_element(text, i, _skip_jsx_expression)
        if element is not None:
            return element[0], ")", "", None if element[1] else "<", False, (0, 0, 0)
    if rust and ch == "'":
        return skip_rust_quote(text, i), ch, "", None, False, (0, 0, 0)
    if rust and ch in ('"', "#") and prev_word in RUST_RAW_PREFIXES:
        raw = skip_rust_raw_string(text, i)
        if raw is not None:
            return raw[0], '"', "", None if raw[1] else '"', False, (0, 0, 0)
    return None


def _step_brace_token(
    text: str,
    i: int,
    prev_char: str | None,
    prev_word: str,
    *,
    allow_js_literals: bool,
    allow_jsx: bool = False,
    rust: bool = False,
) -> _BraceStep:
    if allow_jsx or rust:
        step = _step_dialect_token(text, i, prev_char, prev_word, allow_jsx=allow_jsx, rust=rust)
        if step is not None:
            return step
    return _step_common_token(text, i, prev_char, prev_word, allow_js_literals=allow_js_literals)


def _step_common_token(
    text: str,
    i: int,
    prev_char: str | None,
    prev_word: str,
    *,
    allow_js_literals: bool,
) -> _BraceStep:
    n = len(text)
    ch = text[i]
    if ch == "/" and i + 1 < n and text[i + 1] in ("/", "*"):
        if text[i + 1] == "/":
            return _skip_line_comment(text, i), prev_char, prev_word, None, False, (0, 0, 0)
        next_i, closed = _skip_block_comment(text, i)
        return next_i, prev_char, prev_word, None, not closed, (0, 0, 0)
    if ch == "/" and allow_js_literals and _can_start_regex_literal(prev_char, prev_word):
        next_i, matched = _skip_regex_literal(text, i)
        if matched:
            return next_i, "r", "", None, False, (0, 0, 0)
    if ch == "`" and allow_js_literals:
        next_i, closed = _skip_template_literal(text, i)
        return next_i, "`", "", None if closed else "`", False, (0, 0, 0)
    if ch in ("'", '"', "`"):
        next_i, closed = _skip_quoted(text, i, ch)
        return next_i, ch, "", None if closed else ch, False, (0, 0, 0)
    if ch.isalnum() or ch in ("_", "$"):
        end = i + 1
        while end < n and (text[end].isalnum() or text[end] in ("_", "$")):
            end += 1
        return end, ch, text[i:end], None, False, (0, 0, 0)
    if ch.isspace():
        return i + 1, prev_char, prev_word, None, False, (0, 0, 0)
    return i + 1, ch, "", None, False, _BRACE_DELIM_DELTAS.get(ch, (0, 0, 0))


def _check_brace_source_completeness(
    stripped: str, *, allow_js_literals: bool = True, allow_jsx: bool = False, rust: bool = False
) -> list[str]:
    brace = paren = bracket = 0
    unclosed_str: str | None = None
    unclosed_comment = False
    prev_char: str | None = None
    prev_word = ""
    i = 0
    n = len(stripped)
    while i < n:
        i, prev_char, prev_word, str_err, comment_err, (db, dp, dk) = _step_brace_token(
            stripped,
            i,
            prev_char,
            prev_word,
            allow_js_literals=allow_js_literals,
            allow_jsx=allow_jsx,
            rust=rust,
        )
        if str_err is not None:
            unclosed_str = str_err
        if comment_err:
            unclosed_comment = True
        brace += db
        paren += dp
        bracket += dk
    return _collect_brace_source_issues(
        brace=brace,
        paren=paren,
        bracket=bracket,
        unclosed_str=unclosed_str,
        unclosed_comment=unclosed_comment,
        stripped=stripped,
    )


def _check_python_completeness(stripped: str) -> list[str]:
    try:
        ast.parse(stripped)
    except SyntaxError as exc:
        return [f"python_syntax_error:{exc.msg or 'invalid syntax'}:L{exc.lineno or 0}"]
    return []


def detect_truncated_source(path: str, content: str) -> list[str]:
    """Deterministic zero-token check for truncated or structurally broken source files."""
    issues: list[str] = []
    text = str(content or "")
    stripped = text.rstrip()
    if not stripped:
        return ["empty_file"]
    if _REDACTED_PLACEHOLDER_MARKER in text:
        issues.append("contains_redacted_placeholder")
    if _CONTENT_CEILING_MARKER in text or len(text) > _MAX_CONTENT_CHARS:
        issues.append("content_ceiling_exceeded")
    if _TRUNCATION_MARKER_RE.search(text):
        issues.append("contains_truncation_marker")
    lower_path = str(path or "").lower()
    if lower_path.endswith(".py"):
        issues.extend(_check_python_completeness(stripped))
    elif lower_path.endswith((".html", ".htm")):
        issues.extend(_check_html_completeness(stripped))
    elif lower_path.endswith(".css"):
        issues.extend(_check_css_completeness(stripped))
    elif lower_path.endswith(_BRACE_LANG_EXTS):
        issues.extend(
            _check_brace_source_completeness(
                stripped,
                allow_js_literals=lower_path.endswith(_JS_TS_EXTS),
                allow_jsx=lower_path.endswith(_JSX_EXTS),
                rust=lower_path.endswith(".rs"),
            )
        )
    elif lower_path.endswith(".json"):
        issues.extend(_check_json_completeness(stripped))
    return issues


def scan_bundle_truncation(source: str | list[dict[str, str]]) -> list[dict[str, Any]]:
    """Run ``detect_truncated_source`` across every file in a bundle string or file list."""
    if isinstance(source, list):
        entries = [
            {"path": str(item.get("path") or ""), "content": str(item.get("content") or "")}
            for item in source
            if isinstance(item, dict) and str(item.get("path") or "").strip()
        ]
    else:
        entries = parse_file_tree(str(source or ""))
    findings: list[dict[str, Any]] = []
    for entry in entries:
        file_path = entry["path"]
        issues = detect_truncated_source(file_path, entry["content"])
        if issues:
            findings.append({"file": file_path, "issues": issues})
    return findings


def sanitize_rel_path(path: Any) -> str:
    """Return a relative path fragment with traversal and drive prefixes removed."""
    raw = str(path or "").strip().replace("\\", "/")
    raw = re.sub(r"^[A-Za-z]:", "", raw)
    raw = raw.lstrip("/")
    parts = [part for part in raw.split("/") if part and part not in {".", ".."}]
    cleaned = "/".join(parts)[:_MAX_PATH]
    return cleaned or "generated.txt"


def parse_file_tree(text: str, *, max_files: int = _MAX_FILES) -> list[dict[str, str]]:
    """Parse a ``## FILE path`` bundle into ``[{path, content}, ...]``."""
    source = str(text or "")
    matches = list(FILE_MARKER.finditer(source))
    if not matches:
        return []
    files: list[dict[str, str]] = []
    limit = _MAX_FILES if max_files is None else max(1, int(max_files))
    for index, match in enumerate(matches[:limit]):
        path = sanitize_rel_path(match.group(1))
        if _REDACTED_PLACEHOLDER_MARKER in path:
            continue
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(source)
        content = _apply_content_ceiling(path, source[start:end].lstrip("\r\n"))
        files.append({"path": path, "content": content})
    return files


def serialize_file_tree(
    files: list[dict[str, str]],
    *,
    max_files: int = _MAX_FILES,
) -> str:
    """Render files as a ``## FILE`` bundle for storage and disk splitting."""
    chunks: list[str] = []
    limit = _MAX_FILES if max_files is None else max(1, int(max_files))
    for item in files[:limit]:
        path = sanitize_rel_path(item.get("path"))
        content = _apply_content_ceiling(path, str(item.get("content") or ""))
        chunks.append(f"## FILE {path}\n{content.rstrip()}\n")
    return "\n".join(chunks).rstrip() + ("\n" if chunks else "")


def normalize_codegen_files(raw_files: Any) -> list[dict[str, str]]:
    """Accept LLM ``files`` arrays; drop empty or unreadable entries."""
    if not isinstance(raw_files, list):
        return []
    files: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in raw_files[:_MAX_FILES]:
        if not isinstance(item, dict):
            continue
        path = sanitize_rel_path(item.get("path") or item.get("filename") or item.get("name"))
        if _REDACTED_PLACEHOLDER_MARKER in path:
            continue
        content = str(item.get("content") or item.get("code") or item.get("generated_code") or "")
        if len(content.strip()) < 1:
            continue
        if path in seen:
            continue
        seen.add(path)
        files.append({"path": path, "content": _apply_content_ceiling(path, content)})
    return files


def codegen_bundle_from_result(raw: dict[str, Any], generated_code: str) -> tuple[str, list[dict[str, str]]]:
    """Prefer an explicit files array; otherwise parse a ``## FILE`` bundle."""
    files = normalize_codegen_files(raw.get("files"))
    if not files:
        files = parse_file_tree(generated_code)
    if files:
        return serialize_file_tree(files), files
    return generated_code, []


_SOURCE_EXTS_BY_LANGUAGE: dict[str, tuple[str, ...]] = {
    "python": (".py",),
    "javascript": (".js", ".mjs", ".cjs"),
    "typescript": (".ts", ".tsx", ".mts"),
    "go": (".go",),
    "rust": (".rs",),
    "java": (".java",),
    "kotlin": (".kt", ".kts"),
    "scala": (".scala",),
    "csharp": (".cs",),
    "c#": (".cs",),
    "php": (".php",),
    "ruby": (".rb",),
    "c": (".c",),
    "cpp": (".cpp", ".cc", ".cxx"),
    "c++": (".cpp", ".cc", ".cxx"),
    "r": (".r",),
    "julia": (".jl",),
    "haskell": (".hs",),
    "ocaml": (".ml",),
    "zig": (".zig",),
    "matlab": (".m",),
    "mathematica": (".wls", ".wl", ".m"),
}

_CONFIG_FILENAMES = frozenset({
    "package.json",
    "package-lock.json",
    "tsconfig.json",
    "cargo.toml",
    "cargo.lock",
    "go.mod",
    "go.sum",
    "build.gradle",
    "build.gradle.kts",
    "settings.gradle",
    "settings.gradle.kts",
    "pom.xml",
    "composer.json",
    "gemfile",
    "build.sbt",
    "makefile",
    "gnumakefile",
    "cmakelists.txt",
    "meson.build",
    "build.zig",
    "build.zig.zon",
    "dune",
    "dune-project",
    "package.yaml",
    "stack.yaml",
    "cabal.project",
})

_CONFIG_EXTS = frozenset({
    ".json", ".toml", ".yaml", ".yml", ".md", ".txt", ".xml", ".csproj", ".fsproj", ".lock",
    ".cabal", ".mk", ".cmake",
})


def is_test_or_config_path(rel_path: str) -> bool:
    """Return True when a bundle path is a test file or build/config/doc file."""
    normalized = str(rel_path or "").replace("\\", "/").strip("/")
    if not normalized:
        return True
    parts = [part.lower() for part in normalized.split("/") if part]
    if any(part in {"test", "tests", "__tests__"} for part in parts[:-1]):
        return True
    raw_name = normalized.split("/")[-1]
    raw_stem = os.path.splitext(raw_name)[0]
    name = raw_name.lower()
    if name in _CONFIG_FILENAMES or name.startswith("readme"):
        return True
    stem, ext = os.path.splitext(name)
    if ext in _CONFIG_EXTS:
        return True
    return bool(
        re.match(r"^[Tt]est(?:[A-Z0-9_-]|$)", raw_stem)
        or stem.startswith("test_")
        or stem.endswith(("_test", ".test", ".spec", "test", "tests", "suite"))
    )


_ENTRYPOINT_CONTENT_RE = re.compile(
    r"process\.argv|process\.stdin|readFileSync\(\s*0|readSync\(\s*0|import\.meta\.url"
    r"|if\s+__name__\s*==|\bfn\s+main\s*\(|\bfunc\s+main\s*\(|\bfun\s+main\s*\("
    r"|\bdef\s+main\s*\(|\bstatic\s+(?:async\s+)?(?:void|int|Task)\s+Main\s*\("
    r"|\bint\s+main\s*\("
    r"|\bmodule\s+Main\b|\bmain\s*::\s*IO\b"
    r"|\blet\s*\(\s*\)\s*=|\bSys\.argv\b|\bIn_channel\b|\binput_line\s+stdin\b|\binput\s+stdin\b"
    r'|\bReadList\s*\[\s*"/dev/stdin"|\bReadString\s*\[\s*"stdin"|\bWriteString\s*\[\s*"stdout"'
    r"|\bExit\s*\[\s*0\s*\]|\$ScriptCommandLine"
)
_ENTRYPOINT_STEMS = frozenset({"main", "cli", "index", "app", "program"})


def _entrypoint_score(item: dict[str, str]) -> int:
    """Rank likely executable entrypoint modules above pure helper libraries."""
    score = 0
    path = str(item.get("path") or "")
    content = str(item.get("content") or "")
    if content and _ENTRYPOINT_CONTENT_RE.search(content):
        score += 2
    if path.lower().endswith(".wls"):
        score += 1
    stem = os.path.splitext(os.path.basename(path))[0].lower()
    if stem in _ENTRYPOINT_STEMS or stem.endswith("_cli") or stem.startswith("cli_"):
        score += 1
    return score


def _language_candidates(files: list[dict[str, str]], language: str) -> list[dict[str, str]]:
    expected_exts = _SOURCE_EXTS_BY_LANGUAGE.get(str(language or "").strip().lower(), ())
    non_test = [f for f in files if not is_test_or_config_path(f["path"])]
    if expected_exts:
        candidates = [item for item in non_test if item["path"].lower().endswith(expected_exts)]
        if candidates:
            return candidates
    return non_test


def primary_source_filename(
    files: list[dict[str, str]],
    language: str,
    fallback: str,
) -> str:
    """Pick the primary deliverable source filename, skipping test and config files."""
    if not files:
        return os.path.basename(fallback) or "generated.txt"
    candidates = _language_candidates(files, language)
    if candidates:
        return os.path.basename(max(candidates, key=_entrypoint_score)["path"])
    return first_filename(files, fallback)


def resolve_primary_filename(
    files: list[dict[str, str]],
    language: str,
    chosen: str,
    fallback: str,
) -> str:
    """Keep a valid chosen filename unless another bundle file is a stronger entrypoint."""
    chosen_clean = str(chosen or "").strip()
    if not files:
        return chosen_clean or fallback
    chosen_item = next(
        (
            item
            for item in files
            if chosen_clean
            in {
                str(item.get("path") or ""),
                os.path.basename(str(item.get("path") or "")),
                str(item.get("path") or "").replace("\\", "_").replace("/", "_"),
            }
        ),
        None,
    )
    if (
        not chosen_clean
        or is_test_or_config_path(chosen_clean)
        or (chosen_item is not None and is_test_or_config_path(str(chosen_item.get("path") or "")))
    ):
        return primary_source_filename(files, language, fallback)
    chosen_score = _entrypoint_score(chosen_item) if chosen_item is not None else 0
    candidates = _language_candidates(files, language)
    if candidates:
        best_item = max(candidates, key=_entrypoint_score)
        if chosen_score == 0 and _entrypoint_score(best_item) > 0:
            return os.path.basename(best_item["path"])
    return chosen_clean


def first_filename(files: list[dict[str, str]], fallback: str) -> str:
    if not files:
        return os.path.basename(fallback) or "generated.txt"
    return os.path.basename(files[0]["path"]) or fallback
