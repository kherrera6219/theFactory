"""go_ast_extractor.py — Structural and signature extraction for Go.

Recovers package, import, struct, interface, method/function signatures
(parameter types + return types), side effects, purity, and statement opcodes.
"""
from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field

LOGGER = logging.getLogger(__name__)

# Control feature flag
GO_AST_EXTRACTOR_ENABLED: bool = (
    os.getenv("GO_AST_EXTRACTOR_ENABLED", "true").strip().lower()
    in {"1", "true", "yes", "on"}
)


@dataclass(frozen=True, slots=True)
class GoFunctionInfo:
    name: str
    line: int
    receiver: str | None
    signature: str
    arg_types: tuple[str, ...] = ()
    return_type: str | None = None
    side_effects: tuple[str, ...] = ()
    purity: str = "UNKNOWN"
    ops: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class GoStructInfo:
    name: str
    line: int
    is_interface: bool
    fields_or_methods: tuple[str, ...] = ()


@dataclass
class GoAstExtractionResult:
    """Full structural extraction result for one Go/Systems source file."""

    package: str | None = None
    functions: list[GoFunctionInfo] = field(default_factory=list)
    structs: list[GoStructInfo] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)


_GO_IGNORED_CALLEES = frozenset({
    "if", "for", "switch", "func", "make", "len", "cap", "append", "new",
    "int", "int8", "int16", "int32", "int64", "uint", "uint8", "uint16",
    "uint32", "uint64", "uintptr", "float32", "float64", "string", "bool",
    "byte", "rune", "complex", "real", "imag", "min", "max",
})
_GO_PURE_PREFIXES = ("math.", "strings.", "strconv.", "errors.", "fmt.Sprintf", "fmt.Errorf")


def _find_matching_paren(text: str) -> int:
    depth = 0
    for idx, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return idx
    return -1


def _parse_go_params(params_raw: str) -> tuple[str, ...]:
    if not params_raw:
        return ()
    arg_types: list[str] = []
    pending_names = 0
    for part in params_raw.split(","):
        tokens = part.strip().split()
        if not tokens:
            continue
        if len(tokens) == 1:
            pending_names += 1
            continue
        type_name = " ".join(tokens[1:]).lstrip(".")
        arg_types.extend([type_name] * (pending_names + 1))
        pending_names = 0
    return tuple(arg_types)


def _parse_go_return_type(ret_raw: str) -> str | None:
    if not ret_raw:
        return None
    if ret_raw.startswith("(") and ret_raw.endswith(")"):
        parts = [p.strip().split()[-1] for p in ret_raw[1:-1].strip().split(",") if p.strip()]
        return parts[0] if parts else None
    return ret_raw.split()[0].strip()


def _parse_go_signature(sig_rest: str) -> tuple[tuple[str, ...], str | None]:
    """Parse Go parameter list and return type from ``(a int, b string) (int, error)``."""
    text = sig_rest.strip()
    if not text.startswith("("):
        return (), None
    close_idx = _find_matching_paren(text)
    if close_idx < 0:
        return (), None
    params_raw = text[1:close_idx].strip()
    ret_raw = text[close_idx + 1 :].strip()
    return _parse_go_params(params_raw), _parse_go_return_type(ret_raw)


def _extract_brace_body(source: str, start_pos: int) -> str:
    open_brace = source.find("{", start_pos)
    if open_brace < 0:
        return ""
    depth = 0
    for idx in range(open_brace, min(len(source), open_brace + 16384)):
        ch = source[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return source[open_brace + 1 : idx]
    return ""


def _record_go_line_op(line: str, ops: list[tuple[str, str]], effects: list[str]) -> None:
    if line.startswith(("if ", "switch ", "select ")):
        ops.append(("BRANCH", line.split()[0]))
    elif line.startswith("for ") or line == "for {":
        ops.append(("LOOP", "for"))
    elif line.startswith("defer "):
        ops.append(("CALL", "defer"))
    elif line.startswith("go "):
        ops.append(("CALL", "goroutine"))
        effects.append("concurrency.goroutine")
    elif "<-" in line:
        ops.append(("CALL", "chan_op"))
        effects.append("concurrency.channel")
    elif line.startswith("return") and (len(line) == 6 or line[6].isspace()):
        ops.append(("RETURN", line[6:].strip() or "void"))
    elif ":=" in line or re.search(r"[^=!<>]=(?!=)", line):
        lhs = re.split(r":=|=", line, maxsplit=1)[0].strip()
        ops.append(("ASSIGN", lhs))


def _scan_go_line_calls(line: str, ops: list[tuple[str, str]], effects: list[str]) -> bool:
    has_unknown_call = False
    for call_match in re.finditer(r"\b([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?)\s*\(", line):
        callee = call_match.group(1)
        if callee in _GO_IGNORED_CALLEES:
            continue
        ops.append(("CALL", callee))
        if callee.startswith(("fmt.Print", "log.")):
            effects.append("io.stdout")
        elif callee.startswith(("os.", "io.", "bufio.", "filepath.")):
            effects.append("io.filesystem")
        elif callee.startswith(("http.", "net.")):
            effects.append("io.network")
        elif not callee.startswith(_GO_PURE_PREFIXES):
            has_unknown_call = True
    return has_unknown_call


def _analyse_go_body(body: str) -> tuple[tuple[str, ...], str, tuple[tuple[str, str], ...]]:
    if not body.strip():
        return (), "PURE", ()
    effects: list[str] = []
    ops: list[tuple[str, str]] = []
    has_unknown_call = False

    for raw_line in body.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("//"):
            continue
        _record_go_line_op(line, ops, effects)
        has_unknown_call = _scan_go_line_calls(line, ops, effects) or has_unknown_call

    dedup_effects = tuple(dict.fromkeys(effects))
    purity = "IMPURE" if dedup_effects else ("UNKNOWN" if has_unknown_call else "PURE")
    return dedup_effects, purity, tuple(ops[:32])


def _extract_go_imports(source: str) -> list[str]:
    imports = [
        match.group(1)
        for match in re.finditer(
            r'^\s*import\s+(?:[A-Za-z0-9_.]+\s+)?["`]([^"`]+)["`]', source, re.MULTILINE
        )
    ]
    for block in re.finditer(r"import\s*\(([^)]+)\)", source, re.DOTALL):
        for line in block.group(1).splitlines():
            imp_match = re.search(r'["`]([^"`]+)["`]', line)
            if imp_match:
                imports.append(imp_match.group(1))
    return imports


def extract_go_ast(source: str) -> GoAstExtractionResult | None:
    """Extract structural definitions from Go source code.

    Returns None if parsing fails or if source is invalid.
    """
    if not GO_AST_EXTRACTOR_ENABLED or not source or not source.strip():
        return None

    try:
        result = GoAstExtractionResult()
        pkg_match = re.search(r"^\s*package\s+([A-Za-z0-9_]+)", source, re.MULTILINE)
        if pkg_match:
            result.package = pkg_match.group(1)
        result.imports.extend(_extract_go_imports(source))

        for match in re.finditer(
            r"^\s*type\s+([A-Za-z0-9_]+)\s+(struct|interface)\b", source, re.MULTILINE
        ):
            line_no = source[: match.start()].count("\n") + 1
            result.structs.append(
                GoStructInfo(
                    name=match.group(1),
                    line=line_no,
                    is_interface=(match.group(2) == "interface"),
                )
            )

        for match in re.finditer(
            r"^\s*func\s*(?:\(([^)]+)\)\s*)?([A-Za-z0-9_]+)\s*(\([^)]*\)(?:\s*[^{;\n]+)?)",
            source,
            re.MULTILINE,
        ):
            receiver = match.group(1).strip() if match.group(1) else None
            fn_name = match.group(2)
            sig_rest = match.group(3).strip()
            line_no = source[: match.start()].count("\n") + 1
            full_sig = (
                f"func ({receiver}) {fn_name}{sig_rest}"
                if receiver
                else f"func {fn_name}{sig_rest}"
            )
            arg_types, return_type = _parse_go_signature(sig_rest)
            side_effects, purity, ops = _analyse_go_body(_extract_brace_body(source, match.end()))
            result.functions.append(
                GoFunctionInfo(
                    name=fn_name,
                    line=line_no,
                    receiver=receiver,
                    signature=full_sig,
                    arg_types=arg_types,
                    return_type=return_type,
                    side_effects=side_effects,
                    purity=purity,
                    ops=ops,
                )
            )
        return result
    except Exception as exc:
        LOGGER.warning("extract_go_ast failed: %s", exc)
        return None
