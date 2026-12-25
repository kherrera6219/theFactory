"""AST, tree-sitter, and sliding-window file chunking and symbol extraction helpers."""

from __future__ import annotations

import ast
import hashlib
import logging
import re
import sys
from pathlib import Path
from typing import Any

LOGGER = logging.getLogger(__name__)

DEFAULT_CHUNK_CHARS = 6_000
DEFAULT_CHUNK_OVERLAP = 600
MAX_STORED_FILE_BYTES = 2_000_000

_LANGUAGE_BY_SUFFIX: dict[str, str] = {
    ".py": "python",
    ".pyw": "python",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".mts": "typescript",
    ".cs": "csharp",
    ".csproj": "csharp",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
    ".hxx": "cpp",
    ".java": "java",
    ".php": "php",
    ".go": "go",
    ".rs": "rust",
    ".rb": "ruby",
    ".kt": "kotlin",
    ".kts": "kotlin",
    ".scala": "scala",
    ".hs": "haskell",
    ".ml": "ocaml",
    ".mli": "ocaml",
    ".r": "r",
    ".jl": "julia",
    ".zig": "zig",
}

_SOURCE_CODE_LANGUAGES = frozenset(_LANGUAGE_BY_SUFFIX.values())
_CALL_IDENT_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_CALL_STOPWORDS = frozenset(
    {
        "if",
        "for",
        "while",
        "switch",
        "catch",
        "return",
        "sizeof",
        "typeof",
        "function",
        "def",
        "class",
        "struct",
        "new",
        "print",
        "len",
        "range",
        "super",
    }
)
_MANIFEST_NAMES = frozenset(
    {
        "package.json",
        "pom.xml",
        "composer.json",
        "go.mod",
        "cargo.toml",
        "pyproject.toml",
        "requirements.txt",
        "makefile",
        "gemfile",
    }
)


def _pod_worker_root() -> Path | None:
    here = Path(__file__).resolve()
    candidates = (
        here.parents[2] / "pod-worker",
        here.parents[1],
    )
    for candidate in candidates:
        if (candidate / "pod_worker" / "language_extractor.py").is_file():
            return candidate
    return None


def _ensure_pod_worker_on_path() -> bool:
    root = _pod_worker_root()
    if root is None:
        return False
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    return True


def _infer_file_language(rel_path: str, declared: str | None = None) -> str:
    low = rel_path.lower()
    suffix = Path(low).suffix
    if suffix in _LANGUAGE_BY_SUFFIX:
        return _LANGUAGE_BY_SUFFIX[suffix]
    name = Path(low).name
    if name in {"makefile", "gnumakefile"}:
        return "c"
    norm = str(declared or "").strip().lower()
    return norm or "text"


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def _sliding_window_spans(
    lines: list[str],
    *,
    max_chars: int = DEFAULT_CHUNK_CHARS,
    overlap_chars: int = DEFAULT_CHUNK_OVERLAP,
) -> list[tuple[int, int, str]]:
    """Split *lines* into overlapping character-bounded line windows."""
    if not lines:
        return [(1, 1, "")]
    spans: list[tuple[int, int, str]] = []
    idx = 0
    total = len(lines)
    while idx < total:
        buf: list[str] = []
        chars = 0
        start_idx = idx
        while idx < total:
            line = lines[idx]
            addition = len(line) + 1
            if buf and chars + addition > max_chars:
                break
            buf.append(line)
            chars += addition
            idx += 1
        end_idx = idx
        spans.append((start_idx + 1, end_idx, "\n".join(buf)))
        if idx >= total:
            break
        # Step backwards by overlap_chars (at least 1 line forward guaranteed).
        back = 0
        overlap_idx = idx
        while overlap_idx > start_idx + 1 and back < overlap_chars:
            overlap_idx -= 1
            back += len(lines[overlap_idx]) + 1
        idx = max(start_idx + 1, overlap_idx)
    return spans


def _make_chunk(
    *,
    rel_path: str,
    language: str,
    chunk_type: str,
    symbol_name: str,
    start_line: int,
    end_line: int,
    text: str,
    signature: str,
    projection_method: str,
) -> dict[str, Any]:
    digest = _sha256_text(text)
    chunk_id = _sha256_text(f"{rel_path}:{start_line}:{end_line}:{digest}")[:24]
    return {
        "chunk_id": chunk_id,
        "path": rel_path,
        "language": language,
        "chunk_type": chunk_type,
        "symbol_name": symbol_name,
        "start_line": int(start_line),
        "end_line": int(end_line),
        "signature": signature,
        "content_sha256": digest,
        "char_count": len(text),
        "projection_method": projection_method,
        "text": text,
    }


def _extract_calls_from_text(
    text: str, defined_names: set[str] | None = None
) -> list[str]:
    found = {m.group(1) for m in _CALL_IDENT_RE.finditer(text)} - _CALL_STOPWORDS
    if defined_names:
        found -= defined_names
    return sorted(found)


def _extract_python_structural_units(
    rel_path: str,
    content: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str], list[str], str] | None:
    """Use stdlib ``ast`` to extract chunks, symbols, imports, and calls for Python."""
    try:
        tree = ast.parse(content, filename=rel_path)
    except SyntaxError:
        return None

    lines = content.splitlines()
    imports: list[str] = []
    calls: set[str] = set()
    symbols: list[dict[str, Any]] = []
    chunks: list[dict[str, Any]] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name:
                    imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module)
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                calls.add(node.func.id)
            elif isinstance(node.func, ast.Attribute):
                calls.add(node.func.attr)

    def _node_calls(node: ast.AST) -> list[str]:
        found: set[str] = set()
        for sub in ast.walk(node):
            if isinstance(sub, ast.Call):
                if isinstance(sub.func, ast.Name):
                    found.add(sub.func.id)
                elif isinstance(sub.func, ast.Attribute):
                    found.add(sub.func.attr)
        return sorted(found - _CALL_STOPWORDS)

    top_ranges: list[tuple[int, int]] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            start = int(getattr(node, "lineno", 1))
            end = int(getattr(node, "end_lineno", start) or start)
            top_ranges.append((start, end))
            kind = "class" if isinstance(node, ast.ClassDef) else "function"
            if isinstance(node, ast.ClassDef):
                bases = (
                    [ast.unparse(b) for b in node.bases] if hasattr(ast, "unparse") else []
                )
                sig = (
                    f"class {node.name}({', '.join(bases)})"
                    if bases
                    else f"class {node.name}"
                )
            else:
                args = ast.unparse(node.args) if hasattr(ast, "unparse") else "..."
                prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
                sig = f"{prefix} {node.name}({args})"
            node_calls = _node_calls(node)
            symbols.append(
                {
                    "name": node.name,
                    "kind": kind,
                    "path": rel_path,
                    "line": start,
                    "end_line": end,
                    "signature": sig[:240],
                    "calls": node_calls,
                    "projection_method": "ast",
                }
            )
            if isinstance(node, ast.ClassDef):
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        m_start = int(getattr(item, "lineno", start))
                        m_end = int(getattr(item, "end_lineno", m_start) or m_start)
                        symbols.append(
                            {
                                "name": f"{node.name}.{item.name}",
                                "kind": "method",
                                "path": rel_path,
                                "line": m_start,
                                "end_line": m_end,
                                "signature": f"def {item.name}(...)"[:240],
                                "calls": _node_calls(item),
                                "projection_method": "ast",
                            }
                        )
            unit_lines = lines[max(0, start - 1) : end]
            unit_text = "\n".join(unit_lines)
            if len(unit_text) <= DEFAULT_CHUNK_CHARS:
                chunks.append(
                    _make_chunk(
                        rel_path=rel_path,
                        language="python",
                        chunk_type=kind,
                        symbol_name=node.name,
                        start_line=start,
                        end_line=end,
                        text=unit_text,
                        signature=sig[:240],
                        projection_method="ast",
                    )
                )
            else:
                for sub_idx, (w_start, w_end, w_text) in enumerate(
                    _sliding_window_spans(unit_lines)
                ):
                    chunks.append(
                        _make_chunk(
                            rel_path=rel_path,
                            language="python",
                            chunk_type=f"{kind}_window",
                            symbol_name=f"{node.name}#part{sub_idx + 1}",
                            start_line=start + w_start - 1,
                            end_line=start + w_end - 1,
                            text=w_text,
                            signature=sig[:240],
                            projection_method="ast",
                        )
                    )

    # Capture module header / top-level statements before or between definitions.
    if not chunks:
        for idx_w, (w_start, w_end, w_text) in enumerate(_sliding_window_spans(lines)):
            chunks.append(
                _make_chunk(
                    rel_path=rel_path,
                    language="python",
                    chunk_type="module",
                    symbol_name=f"{Path(rel_path).stem}#part{idx_w + 1}",
                    start_line=w_start,
                    end_line=w_end,
                    text=w_text,
                    signature=f"module {rel_path}",
                    projection_method="ast",
                )
            )
    elif top_ranges and top_ranges[0][0] > 1:
        header_end = top_ranges[0][0] - 1
        header_text = "\n".join(lines[:header_end]).strip()
        if header_text:
            chunks.insert(
                0,
                _make_chunk(
                    rel_path=rel_path,
                    language="python",
                    chunk_type="module_header",
                    symbol_name=f"{Path(rel_path).stem}#header",
                    start_line=1,
                    end_line=header_end,
                    text=header_text[:DEFAULT_CHUNK_CHARS],
                    signature=f"imports/header {rel_path}",
                    projection_method="ast",
                ),
            )

    unique_imports = sorted({imp for imp in imports if imp})
    return chunks, symbols, unique_imports, sorted(calls - _CALL_STOPWORDS), "ast"


def _extract_generic_code_units(
    rel_path: str,
    language: str,
    content: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str], list[str], str]:
    """Use ``pod_worker`` tree-sitter / language extractors with sliding-window chunking."""
    symbols: list[dict[str, Any]] = []
    imports: list[str] = []
    projection_method = "regex"

    if _ensure_pod_worker_on_path():
        try:
            from pod_worker.treesitter_extractor import (
                TREESITTER_SUPPORTED_LANGUAGES,
                extract_treesitter_ast,
            )

            if language in TREESITTER_SUPPORTED_LANGUAGES:
                ts_res = extract_treesitter_ast(content, language)
                if getattr(ts_res, "success", False):
                    projection_method = (
                        "tree-sitter"
                        if getattr(ts_res, "backend", "") == "tree_sitter"
                        else "structural_ast"
                    )
                    imports.extend(
                        str(imp) for imp in getattr(ts_res, "imports", []) if imp
                    )
                    for cls in getattr(ts_res, "classes", []):
                        symbols.append(
                            {
                                "name": str(cls.name),
                                "kind": "class",
                                "path": rel_path,
                                "line": int(getattr(cls, "line", 1) or 1),
                                "end_line": int(getattr(cls, "line", 1) or 1),
                                "signature": f"class {cls.name}",
                                "calls": [],
                                "projection_method": projection_method,
                            }
                        )
                    for fn in getattr(ts_res, "functions", []):
                        sig_val = str(getattr(fn, "signature", fn.name) or fn.name)
                        symbols.append(
                            {
                                "name": str(fn.name),
                                "kind": "function",
                                "path": rel_path,
                                "line": int(getattr(fn, "line", 1) or 1),
                                "end_line": int(getattr(fn, "line", 1) or 1),
                                "signature": sig_val[:240],
                                "calls": [],
                                "projection_method": projection_method,
                            }
                        )
        except Exception as exc:
            LOGGER.debug("treesitter extraction skipped for %s: %s", rel_path, exc)

        if not imports or not symbols:
            try:
                from pod_worker.language_extractor import get_extractor

                res = get_extractor(language).extract(content)
                for imp in getattr(res, "imports", []) or []:
                    if imp and str(imp) not in imports:
                        imports.append(str(imp))
                existing_names = {s["name"] for s in symbols}
                fallback_proj = (
                    projection_method
                    if projection_method in {"tree-sitter", "structural_ast"}
                    else "regex"
                )
                for cls in getattr(res, "classes", []) or []:
                    name = str(getattr(cls, "name", "") or "")
                    if name and name not in existing_names:
                        symbols.append(
                            {
                                "name": name,
                                "kind": "class",
                                "path": rel_path,
                                "line": int(getattr(cls, "line", 1) or 1),
                                "end_line": int(getattr(cls, "line", 1) or 1),
                                "signature": f"class {name}",
                                "calls": [],
                                "projection_method": fallback_proj,
                            }
                        )
                        existing_names.add(name)
                for fn in getattr(res, "functions", []) or []:
                    name = str(getattr(fn, "name", "") or "")
                    if name and name not in existing_names:
                        sig_val = str(getattr(fn, "signature", name) or name)
                        symbols.append(
                            {
                                "name": name,
                                "kind": "function",
                                "path": rel_path,
                                "line": int(getattr(fn, "line", 1) or 1),
                                "end_line": int(getattr(fn, "line", 1) or 1),
                                "signature": sig_val[:240],
                                "calls": [],
                                "projection_method": fallback_proj,
                            }
                        )
                        existing_names.add(name)
            except Exception as exc:
                LOGGER.debug("regex language extractor failed for %s: %s", rel_path, exc)

    # Supplement imports/calls accurately for CommonJS / PHP / Go / C# / C where regex misses.
    if language == "javascript" and not imports:
        imports.extend(re.findall(r"""require\(\s*['"]([^'"]+)['"]\s*\)""", content))
        imports.extend(re.findall(r"""from\s+['"]([^'"]+)['"]""", content))
    elif language == "c" and not imports:
        imports.extend(re.findall(r'#include\s+[<"]([^>"]+)[>"]', content))
    elif language == "php" and not imports:
        imports.extend(
            re.findall(
                r"(?:require|require_once|include|use)\s+['\"]?([^'\";\s]+)", content
            )
        )
    elif language == "csharp" and not imports:
        imports.extend(
            re.findall(r"^\s*using\s+([A-Za-z0-9_.]+)\s*;", content, re.MULTILINE)
        )
    elif language == "go" and not imports:
        imports.extend(re.findall(r'"([^"]+)"', content))

    lines = content.splitlines()
    calls = _extract_calls_from_text(content)
    chunks: list[dict[str, Any]] = []
    if symbols and len(lines) > 0:
        sorted_syms = sorted(symbols, key=lambda s: int(s.get("line") or 1))
        first_line = max(1, int(sorted_syms[0].get("line") or 1))
        if first_line > 1:
            header_text = "\n".join(lines[: first_line - 1]).strip()
            if header_text:
                chunks.append(
                    _make_chunk(
                        rel_path=rel_path,
                        language=language,
                        chunk_type="module_header",
                        symbol_name=f"{Path(rel_path).stem}#header",
                        start_line=1,
                        end_line=first_line - 1,
                        text=header_text[:DEFAULT_CHUNK_CHARS],
                        signature=f"header {rel_path}",
                        projection_method=projection_method,
                    )
                )
        for idx, sym in enumerate(sorted_syms):
            start_ln = max(1, int(sym.get("line") or 1))
            next_ln = (
                int(sorted_syms[idx + 1].get("line") or len(lines) + 1) - 1
                if idx + 1 < len(sorted_syms)
                else len(lines)
            )
            end_ln = max(start_ln, min(len(lines), next_ln))
            sym["end_line"] = end_ln
            unit_lines = lines[start_ln - 1 : end_ln]
            sym["calls"] = _extract_calls_from_text("\n".join(unit_lines), {sym["name"]})
            unit_text = "\n".join(unit_lines)
            if len(unit_text) <= DEFAULT_CHUNK_CHARS:
                chunks.append(
                    _make_chunk(
                        rel_path=rel_path,
                        language=language,
                        chunk_type=str(sym.get("kind") or "symbol"),
                        symbol_name=str(sym["name"]),
                        start_line=start_ln,
                        end_line=end_ln,
                        text=unit_text,
                        signature=str(sym.get("signature") or sym["name"]),
                        projection_method=projection_method,
                    )
                )
            else:
                for sub_i, (ws_l, we_l, w_text) in enumerate(
                    _sliding_window_spans(unit_lines)
                ):
                    chunks.append(
                        _make_chunk(
                            rel_path=rel_path,
                            language=language,
                            chunk_type=f"{sym.get('kind', 'symbol')}_window",
                            symbol_name=f"{sym['name']}#part{sub_i + 1}",
                            start_line=start_ln + ws_l - 1,
                            end_line=start_ln + we_l - 1,
                            text=w_text,
                            signature=str(sym.get("signature") or sym["name"]),
                            projection_method=projection_method,
                        )
                    )

    if not chunks:
        proj = (
            projection_method
            if language in _SOURCE_CODE_LANGUAGES
            else "sliding_window"
        )
        for idx_w, (w_start, w_end, w_text) in enumerate(_sliding_window_spans(lines)):
            chunks.append(
                _make_chunk(
                    rel_path=rel_path,
                    language=language,
                    chunk_type="file_window",
                    symbol_name=f"{Path(rel_path).name}#part{idx_w + 1}",
                    start_line=w_start,
                    end_line=w_end,
                    text=w_text,
                    signature=f"file {rel_path}",
                    projection_method=proj,
                )
            )

    return chunks, symbols, sorted(set(imports)), calls, projection_method


def chunk_workspace_file(rel_path: str, content: str) -> dict[str, Any]:
    """Produce syntax-aware chunks, symbols, imports, and calls for a single file."""
    language = _infer_file_language(rel_path)
    if language == "python":
        py_result = _extract_python_structural_units(rel_path, content)
        if py_result is not None:
            chunks, symbols, imports, calls, projection_method = py_result
            return {
                "path": rel_path,
                "language": language,
                "projection_method": projection_method,
                "chunks": chunks,
                "symbols": symbols,
                "imports": imports,
                "calls": calls,
            }

    if language != "python" and language in _SOURCE_CODE_LANGUAGES:
        chunks, symbols, imports, calls, projection_method = _extract_generic_code_units(
            rel_path, language, content
        )
    else:
        lines = content.splitlines()
        chunk_kind = (
            "config" if Path(rel_path).name.lower() in _MANIFEST_NAMES else "text"
        )
        chunks = [
            _make_chunk(
                rel_path=rel_path,
                language=language,
                chunk_type=chunk_kind,
                symbol_name=f"{Path(rel_path).name}#part{idx + 1}",
                start_line=w_start,
                end_line=w_end,
                text=w_text,
                signature=f"file {rel_path}",
                projection_method="sliding_window",
            )
            for idx, (w_start, w_end, w_text) in enumerate(_sliding_window_spans(lines))
        ]
        symbols, imports, calls, projection_method = [], [], [], "sliding_window"

    return {
        "path": rel_path,
        "language": language,
        "projection_method": projection_method,
        "chunks": chunks,
        "symbols": symbols,
        "imports": imports,
        "calls": calls,
    }
