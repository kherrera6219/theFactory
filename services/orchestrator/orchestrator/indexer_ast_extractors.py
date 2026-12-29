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
    ".m": "matlab",
    ".wl": "mathematica",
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


def _build_unit_chunks(
    *,
    rel_path: str,
    language: str,
    kind: str,
    symbol_name: str,
    start_line: int,
    end_line: int,
    unit_lines: list[str],
    signature: str,
    projection_method: str,
) -> list[dict[str, Any]]:
    unit_text = "\n".join(unit_lines)
    if len(unit_text) <= DEFAULT_CHUNK_CHARS:
        return [
            _make_chunk(
                rel_path=rel_path,
                language=language,
                chunk_type=kind,
                symbol_name=symbol_name,
                start_line=start_line,
                end_line=end_line,
                text=unit_text,
                signature=signature,
                projection_method=projection_method,
            )
        ]
    return [
        _make_chunk(
            rel_path=rel_path,
            language=language,
            chunk_type=f"{kind}_window",
            symbol_name=f"{symbol_name}#part{sub_idx + 1}",
            start_line=start_line + w_start - 1,
            end_line=start_line + w_end - 1,
            text=w_text,
            signature=signature,
            projection_method=projection_method,
        )
        for sub_idx, (w_start, w_end, w_text) in enumerate(_sliding_window_spans(unit_lines))
    ]


def _collect_py_node_calls(node: ast.AST) -> list[str]:
    found: set[str] = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call):
            if isinstance(sub.func, ast.Name):
                found.add(sub.func.id)
            elif isinstance(sub.func, ast.Attribute):
                found.add(sub.func.attr)
    return sorted(found - _CALL_STOPWORDS)


def _collect_py_imports_and_calls(tree: ast.AST) -> tuple[list[str], set[str]]:
    imports: list[str] = []
    calls: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(alias.name for alias in node.names if alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module)
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                calls.add(node.func.id)
            elif isinstance(node.func, ast.Attribute):
                calls.add(node.func.attr)
    return imports, calls


def _python_node_signature(
    node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef,
) -> tuple[str, str]:
    if isinstance(node, ast.ClassDef):
        bases = [ast.unparse(b) for b in node.bases] if hasattr(ast, "unparse") else []
        sig = f"class {node.name}({', '.join(bases)})" if bases else f"class {node.name}"
        return "class", sig
    args = ast.unparse(node.args) if hasattr(ast, "unparse") else "..."
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    return "function", f"{prefix} {node.name}({args})"


def _extract_py_class_methods(
    node: ast.ClassDef, rel_path: str, class_start: int
) -> list[dict[str, Any]]:
    methods: list[dict[str, Any]] = []
    for item in node.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            m_start = int(getattr(item, "lineno", class_start))
            m_end = int(getattr(item, "end_lineno", m_start) or m_start)
            methods.append(
                {
                    "name": f"{node.name}.{item.name}",
                    "kind": "method",
                    "path": rel_path,
                    "line": m_start,
                    "end_line": m_end,
                    "signature": f"def {item.name}(...)"[:240],
                    "calls": _collect_py_node_calls(item),
                    "projection_method": "ast",
                }
            )
    return methods


def _finalize_py_chunks(
    chunks: list[dict[str, Any]],
    top_ranges: list[tuple[int, int]],
    lines: list[str],
    rel_path: str,
) -> None:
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
    imports, calls = _collect_py_imports_and_calls(tree)
    symbols: list[dict[str, Any]] = []
    chunks: list[dict[str, Any]] = []
    top_ranges: list[tuple[int, int]] = []

    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        start = int(getattr(node, "lineno", 1))
        end = int(getattr(node, "end_lineno", start) or start)
        top_ranges.append((start, end))
        kind, sig = _python_node_signature(node)
        symbols.append(
            {
                "name": node.name,
                "kind": kind,
                "path": rel_path,
                "line": start,
                "end_line": end,
                "signature": sig[:240],
                "calls": _collect_py_node_calls(node),
                "projection_method": "ast",
            }
        )
        if isinstance(node, ast.ClassDef):
            symbols.extend(_extract_py_class_methods(node, rel_path, start))
        chunks.extend(
            _build_unit_chunks(
                rel_path=rel_path,
                language="python",
                kind=kind,
                symbol_name=node.name,
                start_line=start,
                end_line=end,
                unit_lines=lines[max(0, start - 1) : end],
                signature=sig[:240],
                projection_method="ast",
            )
        )

    _finalize_py_chunks(chunks, top_ranges, lines, rel_path)
    unique_imports = sorted({imp for imp in imports if imp})
    return chunks, symbols, unique_imports, sorted(calls - _CALL_STOPWORDS), "ast"


def _make_symbol_entry(
    *,
    name: str,
    kind: str,
    rel_path: str,
    line: Any,
    signature: str,
    projection_method: str,
) -> dict[str, Any]:
    ln = int(line or 1)
    return {
        "name": name,
        "kind": kind,
        "path": rel_path,
        "line": ln,
        "end_line": ln,
        "signature": signature[:240],
        "calls": [],
        "projection_method": projection_method,
    }


def _extract_via_treesitter(
    content: str,
    language: str,
    rel_path: str,
    symbols: list[dict[str, Any]],
    imports: list[str],
) -> str:
    try:
        from pod_worker.treesitter_extractor import (
            TREESITTER_SUPPORTED_LANGUAGES,
            extract_treesitter_ast,
        )

        if language not in TREESITTER_SUPPORTED_LANGUAGES:
            return "regex"
        ts_res = extract_treesitter_ast(content, language)
        if not getattr(ts_res, "success", False):
            return "regex"
        proj = (
            "tree-sitter"
            if getattr(ts_res, "backend", "") == "tree_sitter"
            else "structural_ast"
        )
        imports.extend(str(imp) for imp in getattr(ts_res, "imports", []) if imp)
        for cls in getattr(ts_res, "classes", []):
            symbols.append(
                _make_symbol_entry(
                    name=str(cls.name),
                    kind="class",
                    rel_path=rel_path,
                    line=getattr(cls, "line", 1),
                    signature=f"class {cls.name}",
                    projection_method=proj,
                )
            )
        for fn in getattr(ts_res, "functions", []):
            sig_val = str(getattr(fn, "signature", fn.name) or fn.name)
            symbols.append(
                _make_symbol_entry(
                    name=str(fn.name),
                    kind="function",
                    rel_path=rel_path,
                    line=getattr(fn, "line", 1),
                    signature=sig_val,
                    projection_method=proj,
                )
            )
        return proj
    except Exception as exc:
        LOGGER.debug("treesitter extraction skipped for %s: %s", rel_path, exc)
        return "regex"


def _extract_via_regex_backend(
    content: str,
    language: str,
    rel_path: str,
    projection_method: str,
    symbols: list[dict[str, Any]],
    imports: list[str],
) -> None:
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
        for kind, attr in (("class", "classes"), ("function", "functions")):
            for item in getattr(res, attr, []) or []:
                name = str(getattr(item, "name", "") or "")
                if not name or name in existing_names:
                    continue
                sig_val = (
                    f"class {name}"
                    if kind == "class"
                    else str(getattr(item, "signature", name) or name)
                )
                symbols.append(
                    _make_symbol_entry(
                        name=name,
                        kind=kind,
                        rel_path=rel_path,
                        line=getattr(item, "line", 1),
                        signature=sig_val,
                        projection_method=fallback_proj,
                    )
                )
                existing_names.add(name)
    except Exception as exc:
        LOGGER.debug("regex language extractor failed for %s: %s", rel_path, exc)


_SUPPLEMENTAL_IMPORT_PATTERNS: dict[str, tuple[tuple[str, int], ...]] = {
    "javascript": (
        (r"""require\(\s*['"]([^'"]+)['"]\s*\)""", 0),
        (r"""from\s+['"]([^'"]+)['"]""", 0),
    ),
    "c": ((r'#include\s+[<"]([^>"]+)[>"]', 0),),
    "php": ((r"(?:require|require_once|include|use)\s+['\"]?([^'\";\s]+)", 0),),
    "csharp": ((r"^\s*using\s+([A-Za-z0-9_.]+)\s*;", re.MULTILINE),),
    "go": ((r'"([^"]+)"', 0),),
}


def _supplement_generic_imports(
    content: str, language: str, imports: list[str]
) -> None:
    if imports:
        return
    for pattern, flags in _SUPPLEMENTAL_IMPORT_PATTERNS.get(language, ()):
        imports.extend(re.findall(pattern, content, flags))


def _build_generic_chunks(
    lines: list[str],
    rel_path: str,
    language: str,
    symbols: list[dict[str, Any]],
    projection_method: str,
) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    if symbols and lines:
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
            explicit_end = int(sym.get("end_line") or 0)
            if sym.get("projection_method") == "tree-sitter" and explicit_end >= start_ln:
                end_ln = min(len(lines), explicit_end)
            else:
                next_ln = (
                    int(sorted_syms[idx + 1].get("line") or len(lines) + 1) - 1
                    if idx + 1 < len(sorted_syms)
                    else len(lines)
                )
                end_ln = max(start_ln, min(len(lines), next_ln))
                sym["end_line"] = end_ln
            unit_lines = lines[start_ln - 1 : end_ln]
            if not (sym.get("projection_method") == "tree-sitter" and sym.get("calls")):
                sym["calls"] = _extract_calls_from_text("\n".join(unit_lines), {sym["name"]})
            chunks.extend(
                _build_unit_chunks(
                    rel_path=rel_path,
                    language=language,
                    kind=str(sym.get("kind") or "symbol"),
                    symbol_name=str(sym["name"]),
                    start_line=start_ln,
                    end_line=end_ln,
                    unit_lines=unit_lines,
                    signature=str(sym.get("signature") or sym["name"]),
                    projection_method=projection_method,
                )
            )
    if chunks:
        return chunks
    proj = projection_method if language in _SOURCE_CODE_LANGUAGES else "sliding_window"
    return [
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
        for idx_w, (w_start, w_end, w_text) in enumerate(_sliding_window_spans(lines))
    ]


def _extract_generic_code_units(
    rel_path: str,
    language: str,
    content: str,
    *,
    settings: Any = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str], list[str], str]:
    """Use universal tree-sitter CST, ``pod_worker`` extractors, and sliding-window chunking."""
    from .indexer_treesitter import extract_treesitter_workspace_unit

    ts_unit = extract_treesitter_workspace_unit(
        rel_path, language, content, settings=settings
    )
    if ts_unit is not None and (ts_unit.symbols or ts_unit.imports):
        lines = content.splitlines()
        chunks = _build_generic_chunks(
            lines, rel_path, language, ts_unit.symbols, "tree-sitter"
        )
        calls = ts_unit.calls or _extract_calls_from_text(content)
        return chunks, ts_unit.symbols, ts_unit.imports, calls, "tree-sitter"

    symbols: list[dict[str, Any]] = []
    imports: list[str] = []
    projection_method = "regex"

    if _ensure_pod_worker_on_path():
        projection_method = _extract_via_treesitter(
            content, language, rel_path, symbols, imports
        )
        if not imports or not symbols:
            _extract_via_regex_backend(
                content, language, rel_path, projection_method, symbols, imports
            )

    _supplement_generic_imports(content, language, imports)
    lines = content.splitlines()
    calls = _extract_calls_from_text(content)
    chunks = _build_generic_chunks(lines, rel_path, language, symbols, projection_method)
    return chunks, symbols, sorted(set(imports)), calls, projection_method


def chunk_workspace_file(
    rel_path: str, content: str, *, settings: Any = None
) -> dict[str, Any]:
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

    if language in _SOURCE_CODE_LANGUAGES and language != "python":
        chunks, symbols, imports, calls, projection_method = _extract_generic_code_units(
            rel_path, language, content, settings=settings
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
