"""Serialize and parse multi-file delivery trees.

Used by specialist codegen and disk delivery so an imported or SOW-promised
tree is written as many files, not one invented blob. Paths are relative;
callers must still apply containment checks before writing to disk.
"""

from __future__ import annotations

import os
import re
from typing import Any

FILE_MARKER = re.compile(r"^## FILE:?\s+(.+)$", re.MULTILINE)
_MAX_FILES = 80
_MAX_PATH = 240
_MAX_CONTENT_CHARS = 200_000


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
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(source)
        content = source[start:end].lstrip("\r\n")[:_MAX_CONTENT_CHARS]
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
        content = str(item.get("content") or "")[:_MAX_CONTENT_CHARS]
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
        content = str(item.get("content") or item.get("code") or item.get("generated_code") or "")
        if len(content.strip()) < 1:
            continue
        if path in seen:
            continue
        seen.add(path)
        files.append({"path": path, "content": content[:_MAX_CONTENT_CHARS]})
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
})

_CONFIG_EXTS = frozenset({".json", ".toml", ".yaml", ".yml", ".md", ".txt", ".xml", ".csproj", ".fsproj", ".lock"})


def is_test_or_config_path(rel_path: str) -> bool:
    """Return True when a bundle path is a test file or build/config/doc file."""
    normalized = str(rel_path or "").replace("\\", "/").strip("/")
    if not normalized:
        return True
    parts = [part.lower() for part in normalized.split("/") if part]
    if any(part in {"test", "tests", "__tests__"} for part in parts[:-1]):
        return True
    name = parts[-1]
    if name in _CONFIG_FILENAMES or name.startswith("readme"):
        return True
    stem, ext = os.path.splitext(name)
    if ext in _CONFIG_EXTS:
        return True
    return (
        stem.startswith("test_")
        or stem.endswith(("_test", ".test", ".spec", "test", "tests", "suite"))
    )


_ENTRYPOINT_CONTENT_RE = re.compile(
    r"process\.argv|process\.stdin|readFileSync\(\s*0|readSync\(\s*0|import\.meta\.url"
    r"|if\s+__name__\s*==|\bfn\s+main\s*\(|\bfunc\s+main\s*\(|\bfun\s+main\s*\("
    r"|\bdef\s+main\s*\(|\bstatic\s+(?:async\s+)?(?:void|int|Task)\s+Main\s*\("
)
_ENTRYPOINT_STEMS = frozenset({"main", "cli", "index", "app", "program"})


def _entrypoint_score(item: dict[str, str]) -> int:
    """Rank likely executable entrypoint modules above pure helper libraries."""
    score = 0
    content = str(item.get("content") or "")
    if content and _ENTRYPOINT_CONTENT_RE.search(content):
        score += 2
    stem = os.path.splitext(os.path.basename(str(item.get("path") or "")))[0].lower()
    if stem in _ENTRYPOINT_STEMS or stem.endswith("_cli") or stem.startswith("cli_"):
        score += 1
    return score


def primary_source_filename(
    files: list[dict[str, str]],
    language: str,
    fallback: str,
) -> str:
    """Pick the primary deliverable source filename, skipping test and config files."""
    if not files:
        return os.path.basename(fallback) or "generated.txt"
    expected_exts = _SOURCE_EXTS_BY_LANGUAGE.get(str(language or "").strip().lower(), ())
    non_test = [f for f in files if not is_test_or_config_path(f["path"])]
    if expected_exts:
        candidates = [item for item in non_test if item["path"].lower().endswith(expected_exts)]
        if len(candidates) > 1:
            return os.path.basename(max(candidates, key=_entrypoint_score)["path"])
        if candidates:
            return os.path.basename(candidates[0]["path"])
    if non_test:
        return os.path.basename(max(non_test, key=_entrypoint_score)["path"])
    return first_filename(files, fallback)


def first_filename(files: list[dict[str, str]], fallback: str) -> str:
    if not files:
        return os.path.basename(fallback) or "generated.txt"
    return os.path.basename(files[0]["path"]) or fallback
