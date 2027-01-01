"""Universal 20-language tree-sitter and enhanced structural AST symbol/call extractor.

Provides opt-in/default-on ``projection_method="tree-sitter"`` extraction across all
20 factory specialist languages (TypeScript 5/6 + TSX, JavaScript, Python, Java 17+,
Rust, Go, C, C++, C#, Kotlin, Scala, Zig, Ruby, PHP, Haskell, OCaml, Julia, R,
MATLAB, Mathematica) without modifying ``pod-worker`` golden fixture extractors.

The shipped image installs no tree-sitter grammar packages, so the AST/structural fallback
is what runs by default. Installing ``tree-sitter`` plus a grammar package (for example
``tree-sitter-python``) switches that language over; ``projection_method`` records which ran.
"""

from __future__ import annotations

import logging
import os
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

LOGGER = logging.getLogger(__name__)

UNIVERSAL_TREESITTER_LANGUAGES: frozenset[str] = frozenset(
    {
        "python",
        "javascript",
        "typescript",
        "java",
        "rust",
        "go",
        "c",
        "cpp",
        "csharp",
        "kotlin",
        "scala",
        "zig",
        "ruby",
        "php",
        "haskell",
        "ocaml",
        "julia",
        "r",
        "matlab",
        "mathematica",
    }
)

_GRAMMAR_ALIASES: dict[str, tuple[str, str]] = {
    "python": ("python", "tree_sitter_python"),
    "javascript": ("javascript", "tree_sitter_javascript"),
    "typescript": ("typescript", "tree_sitter_typescript"),
    "tsx": ("tsx", "tree_sitter_typescript"),
    "java": ("java", "tree_sitter_java"),
    "rust": ("rust", "tree_sitter_rust"),
    "go": ("go", "tree_sitter_go"),
    "c": ("c", "tree_sitter_c"),
    "cpp": ("cpp", "tree_sitter_cpp"),
    "csharp": ("c_sharp", "tree_sitter_c_sharp"),
    "kotlin": ("kotlin", "tree_sitter_kotlin"),
    "scala": ("scala", "tree_sitter_scala"),
    "zig": ("zig", "tree_sitter_zig"),
    "ruby": ("ruby", "tree_sitter_ruby"),
    "php": ("php", "tree_sitter_php"),
    "haskell": ("haskell", "tree_sitter_haskell"),
    "ocaml": ("ocaml", "tree_sitter_ocaml"),
    "julia": ("julia", "tree_sitter_julia"),
    "r": ("r", "tree_sitter_r"),
    "matlab": ("matlab", "tree_sitter_matlab"),
}

_FN_NODE_TYPES: frozenset[str] = frozenset(
    {
        "function_definition",
        "function_declaration",
        "method_declaration",
        "method_definition",
        "function_item",
        "arrow_function",
        "compact_constructor_declaration",
        "constructor_declaration",
        "macro_definition",
        "method",
        "singleton_method",
        "subprogram_body",
        "value_definition",
        "function",
    }
)

_TYPE_NODE_TYPES: dict[str, str] = {
    "class_definition": "class",
    "class_declaration": "class",
    "class_specifier": "class",
    "abstract_class_declaration": "class",
    "object_declaration": "class",
    "interface_declaration": "interface",
    "type_alias_declaration": "type_alias",
    "type_item": "type_alias",
    "record_declaration": "record",
    "struct_item": "struct",
    "struct_specifier": "struct",
    "struct_declaration": "struct",
    "enum_item": "enum",
    "enum_declaration": "enum",
    "enum_specifier": "enum",
    "trait_item": "trait",
    "trait_declaration": "trait",
    "impl_item": "impl",
    "module": "module",
    "mod_item": "module",
    "namespace_definition": "module",
    "file_scoped_namespace_declaration": "module",
}

_IMPORT_NODE_TYPES: frozenset[str] = frozenset(
    {
        "import_statement",
        "import_from_statement",
        "import_declaration",
        "import_spec",
        "use_declaration",
        "preproc_include",
        "using_directive",
        "namespace_use_declaration",
        "open_module",
        "import",
    }
)

_CALL_NODE_TYPES: frozenset[str] = frozenset(
    {
        "call",
        "call_expression",
        "method_invocation",
        "invocation_expression",
        "scoped_call_expression",
        "macro_invocation",
        "function_call_expression",
        "member_call_expression",
    }
)

_CALL_STOPWORDS: frozenset[str] = frozenset(
    {
        "if",
        "for",
        "while",
        "switch",
        "catch",
        "return",
        "sizeof",
        "typeof",
        "new",
        "super",
        "this",
        "self",
        "Some",
        "None",
        "Ok",
        "Err",
    }
)

_IDENT_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_IMPORT_QUOTED_RE = re.compile(r"""['"<]([^'">\n]+)['">]""")
_RUST_USE_RE = re.compile(r"^\s*(?:pub\s+)?use\s+([^;]+);")
_DOTTED_IMPORT_RE = re.compile(
    r"^\s*(?:global\s+)?(?:import|using|open|package)\s+(?:static\s+|qualified\s+)?([A-Za-z0-9_.:/*]+)"
)


@dataclass
class UniversalAstUnit:
    """Extracted symbols, imports, and CST call graph for a workspace source file."""

    language: str
    projection_method: str
    symbols: list[dict[str, Any]] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)
    calls: list[str] = field(default_factory=list)


ParserFactory = Callable[[str, bool], Any]
_CUSTOM_PARSER_FACTORY: ParserFactory | None = None
_MISSING = object()
_PARSER_CACHE_LOCK = threading.Lock()
_PARSER_FACTORY_CACHE: dict[str, Any] = {}


def set_treesitter_parser_factory(factory: ParserFactory | None) -> None:
    """Override the tree-sitter parser loader (test seam for deterministic CST verification)."""
    global _CUSTOM_PARSER_FACTORY
    _CUSTOM_PARSER_FACTORY = factory
    with _PARSER_CACHE_LOCK:
        _PARSER_FACTORY_CACHE.clear()


def is_workspace_treesitter_enabled(settings: Any = None) -> bool:
    """Return True when universal workspace tree-sitter extraction is enabled (default True)."""
    if settings is not None and hasattr(settings, "workspace_indexer_treesitter_enabled"):
        return bool(settings.workspace_indexer_treesitter_enabled)
    raw = os.getenv("WORKSPACE_INDEXER_TREESITTER_ENABLED", "true").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _resolve_pack_getter(alias: str) -> Any:
    try:
        from tree_sitter_language_pack import (
            get_parser as get_pack_parser,  # type: ignore[import-not-found]
        )

        parser = get_pack_parser(alias)
        if parser is not None:
            return get_pack_parser, parser
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("tree_sitter_language_pack unavailable for %s: %s", alias, exc)
    try:
        from tree_sitter_languages import (
            get_parser as get_legacy_parser,  # type: ignore[import-not-found]
        )

        parser = get_legacy_parser(alias)
        if parser is not None:
            return get_legacy_parser, parser
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("tree_sitter_languages unavailable for %s: %s", alias, exc)
    return _MISSING, None


def _try_pack_parser(alias: str) -> Any:
    with _PARSER_CACHE_LOCK:
        cached = _PARSER_FACTORY_CACHE.get(alias)
    if cached is _MISSING:
        return None
    if cached is not None:
        try:
            return cached(alias)
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("cached tree-sitter parser factory failed for %s: %s", alias, exc)
            with _PARSER_CACHE_LOCK:
                _PARSER_FACTORY_CACHE[alias] = _MISSING
            return None

    getter, parser = _resolve_pack_getter(alias)
    with _PARSER_CACHE_LOCK:
        _PARSER_FACTORY_CACHE[alias] = getter
    return parser


def _resolve_native_parser(language: str, *, is_tsx: bool = False) -> Any:
    if _CUSTOM_PARSER_FACTORY is not None:
        return _CUSTOM_PARSER_FACTORY(language, is_tsx)
    grammar_key = "tsx" if (is_tsx and language in {"typescript", "javascript"}) else language
    alias, _wheel_mod = _GRAMMAR_ALIASES.get(
        grammar_key, (grammar_key, f"tree_sitter_{grammar_key}")
    )
    return _try_pack_parser(alias)


def _node_text(source_bytes: bytes, node: Any) -> str:
    start = int(getattr(node, "start_byte", 0))
    end = int(getattr(node, "end_byte", 0))
    return source_bytes[start:end].decode("utf-8", errors="replace").strip()


def _extract_node_name(source_bytes: bytes, node: Any) -> str:
    child_by_field = getattr(node, "child_by_field_name", None)
    if callable(child_by_field):
        for field_name in ("name", "declarator", "type", "trait"):
            target = child_by_field(field_name)
            if target is not None:
                raw = _node_text(source_bytes, target)
                tokens = _IDENT_TOKEN_RE.findall(raw)
                if tokens:
                    return str(tokens[0] if field_name != "declarator" else tokens[-1])
    for child in getattr(node, "children", ()) or ():
        ctype = str(getattr(child, "type", ""))
        if "identifier" in ctype or ctype in {"type_identifier", "field_identifier", "constant"}:
            txt = _node_text(source_bytes, child)
            if txt and _IDENT_TOKEN_RE.fullmatch(txt):
                return txt
    return ""


def _extract_callee_ident(source_bytes: bytes, call_node: Any) -> str:
    child_by_field = getattr(call_node, "child_by_field_name", None)
    target = child_by_field("function") if callable(child_by_field) else None
    if target is None and callable(child_by_field):
        target = child_by_field("name") or child_by_field("macro")
    raw = _node_text(source_bytes, target if target is not None else call_node)
    head = raw.split("(", 1)[0].split("<", 1)[0].strip().rstrip("!")
    parts = re.split(r"(?:\.|::|->)", head)
    cand = parts[-1].strip() if parts else ""
    return cand if (_IDENT_TOKEN_RE.fullmatch(cand) and cand not in _CALL_STOPWORDS) else ""


def _collect_subtree_calls(source_bytes: bytes, root_node: Any, own_name: str) -> list[str]:
    calls: set[str] = set()
    stack = list(getattr(root_node, "children", ()) or ())
    while stack:
        sub = stack.pop()
        stype = str(getattr(sub, "type", ""))
        if stype in _CALL_NODE_TYPES:
            ident = _extract_callee_ident(source_bytes, sub)
            if ident and ident != own_name:
                calls.add(ident)
        stack.extend(getattr(sub, "children", ()) or ())
    return sorted(calls)


def _parse_import_clause_targets(raw_stmt: str) -> list[str]:
    quoted = _IMPORT_QUOTED_RE.findall(raw_stmt)
    if quoted:
        return [q.strip() for q in quoted if q.strip()]
    rust_m = _RUST_USE_RE.match(raw_stmt)
    if rust_m:
        spec = rust_m.group(1).strip()
        if "{" in spec and "}" in spec:
            prefix, rest = spec.split("{", 1)
            base = prefix.strip().rstrip(":")
            items = [it.strip().split(" as ")[0].strip() for it in rest.split("}", 1)[0].split(",")]
            return [f"{base}::{it}" if base else it for it in items if it and it != "self"]
        return [spec.split(" as ")[0].strip()]
    dot_m = _DOTTED_IMPORT_RE.match(raw_stmt)
    if dot_m:
        return [dot_m.group(1).strip().rstrip(";")]
    return []


def _signature_preview(lines: list[str], start_line: int, fallback: str) -> str:
    if not (1 <= start_line <= len(lines)):
        return fallback[:240]
    first = lines[start_line - 1].strip()
    if len(first) < 80 and start_line < len(lines) and "(" in first and ")" not in first:
        second = lines[start_line].strip()
        first = f"{first} {second}"
    return (first.rstrip("{:").strip() or fallback)[:240]


def _qualify_symbol_name(name: str, parent_name: str, language: str) -> str:
    if not parent_name or name == parent_name:
        return name
    sep = "::" if language in {"rust", "cpp"} else "."
    return f"{parent_name}{sep}{name}"


def _visit_cst_node(
    node: Any,
    parent_type_name: str,
    source_bytes: bytes,
    lines: list[str],
    rel_path: str,
    language: str,
    symbols: list[dict[str, Any]],
    imports: list[str],
    all_calls: set[str],
    seen_keys: set[tuple[str, int]],
) -> str:
    ntype = str(getattr(node, "type", ""))
    start_pt = getattr(node, "start_point", (0, 0))
    end_pt = getattr(node, "end_point", start_pt)
    start_line = int(start_pt[0]) + 1
    end_line = max(start_line, int(end_pt[0]) + 1)

    if ntype in _IMPORT_NODE_TYPES:
        imports.extend(_parse_import_clause_targets(_node_text(source_bytes, node)))
        return parent_type_name
    if ntype in _CALL_NODE_TYPES:
        callee = _extract_callee_ident(source_bytes, node)
        if callee:
            all_calls.add(callee)
        return parent_type_name
    if ntype in _TYPE_NODE_TYPES:
        raw_name = _extract_node_name(source_bytes, node)
        if not raw_name:
            return parent_type_name
        kind = _TYPE_NODE_TYPES[ntype]
        q_name = raw_name if kind == "impl" else _qualify_symbol_name(raw_name, parent_type_name, language)
        if (q_name, start_line) not in seen_keys:
            seen_keys.add((q_name, start_line))
            symbols.append(
                {
                    "name": q_name,
                    "kind": kind,
                    "path": rel_path,
                    "line": start_line,
                    "end_line": end_line,
                    "signature": _signature_preview(lines, start_line, f"{kind} {q_name}"),
                    "calls": _collect_subtree_calls(source_bytes, node, raw_name),
                    "projection_method": "tree-sitter",
                }
            )
        return raw_name
    if ntype in _FN_NODE_TYPES:
        fn_name = _extract_node_name(source_bytes, node)
        if fn_name:
            kind = "method" if parent_type_name else "function"
            q_name = _qualify_symbol_name(fn_name, parent_type_name, language)
            if (q_name, start_line) not in seen_keys:
                seen_keys.add((q_name, start_line))
                fn_calls = _collect_subtree_calls(source_bytes, node, fn_name)
                all_calls.update(fn_calls)
                symbols.append(
                    {
                        "name": q_name,
                        "kind": kind,
                        "path": rel_path,
                        "line": start_line,
                        "end_line": end_line,
                        "signature": _signature_preview(lines, start_line, q_name),
                        "calls": fn_calls,
                        "projection_method": "tree-sitter",
                    }
                )
    return parent_type_name


def _walk_treesitter_cst(
    root: Any,
    source_bytes: bytes,
    lines: list[str],
    rel_path: str,
    language: str,
) -> UniversalAstUnit:
    symbols: list[dict[str, Any]] = []
    imports: list[str] = []
    all_calls: set[str] = set()
    seen_keys: set[tuple[str, int]] = set()

    stack: list[tuple[Any, str]] = [(root, "")]
    while stack:
        node, parent_type_name = stack.pop()
        next_parent = _visit_cst_node(
            node,
            parent_type_name,
            source_bytes,
            lines,
            rel_path,
            language,
            symbols,
            imports,
            all_calls,
            seen_keys,
        )
        for child in reversed(list(getattr(node, "children", ()) or ())):
            stack.append((child, next_parent))

    symbols.sort(key=lambda item: (int(item["line"]), int(item["end_line"])))
    return UniversalAstUnit(
        language=language,
        projection_method="tree-sitter",
        symbols=symbols,
        imports=sorted(set(imports)),
        calls=sorted(all_calls),
    )


def extract_treesitter_workspace_unit(
    rel_path: str,
    language: str,
    content: str,
    *,
    settings: Any = None,
) -> UniversalAstUnit | None:
    """Parse *content* via native tree-sitter CST when enabled and grammar is available."""
    norm_lang = str(language or "").strip().lower()
    if not is_workspace_treesitter_enabled(settings):
        return None
    if norm_lang not in UNIVERSAL_TREESITTER_LANGUAGES or not content.strip():
        return None

    suffix = Path(rel_path).suffix.lower()
    is_tsx = suffix in {".tsx", ".jsx"}
    parser = _resolve_native_parser(norm_lang, is_tsx=is_tsx)
    if parser is None:
        return None

    source_bytes = content.encode("utf-8", errors="replace")
    try:
        tree = parser.parse(source_bytes)
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("Native tree-sitter parse failed for %s (%s): %s", rel_path, norm_lang, exc)
        return None

    root = getattr(tree, "root_node", None)
    if root is None:
        return None
    unit = _walk_treesitter_cst(root, source_bytes, content.splitlines(), rel_path, norm_lang)
    if not unit.symbols and not unit.imports and getattr(root, "has_error", False):
        return None
    return unit
