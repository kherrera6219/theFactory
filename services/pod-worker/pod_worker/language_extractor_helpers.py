"""Shared models, base extractor, and signature/body analysis helpers."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field, replace
from typing import Final

from .concept_catalog import ConceptPattern, get_patterns

LOGGER = logging.getLogger(__name__)

# Maximum source content length we'll scan (guard against huge files).
_MAX_SOURCE_LENGTH: Final[int] = 512_000  # ~500 KB

_C_STYLE_MODIFIERS: Final[frozenset[str]] = frozenset(
    {
        "public",
        "private",
        "protected",
        "internal",
        "static",
        "virtual",
        "inline",
        "async",
        "const",
        "constexpr",
    }
)

_TYPED_STDOUT_RE: Final[re.Pattern[str]] = re.compile(
    r"\b(printf|println!|eprintln!|std::cout|Console\.Write|std\.debug\.print|echo\b)"
)
_TYPED_FS_RE: Final[re.Pattern[str]] = re.compile(
    r"\b(std::fs::|fopen|ifstream|ofstream|File\.|Files\.)"
)
_TYPED_NET_RE: Final[re.Pattern[str]] = re.compile(
    r"\b(reqwest|HttpClient|curl_easy|socket)\b"
)
_TYPED_ASSIGN_RE: Final[re.Pattern[str]] = re.compile(r"\b(?:let|const|var|auto)\s+\w+\s*=")


@dataclass(frozen=True, slots=True)
class FunctionInfo:
    """Detected function/method definition.

    ``arg_types``/``return_type`` are populated only by AST-backed extractors
    that genuinely recover them (UPG-31). Regex extractors leave both empty.
    """

    name: str
    line: int
    signature: str
    arg_types: tuple[str, ...] = ()
    return_type: str | None = None
    # Side-effect analysis (UPG-41). ``purity`` is three-valued: "UNKNOWN" means
    # not analysed, and must never be read as "PURE".
    side_effects: tuple[str, ...] = ()
    purity: str = "UNKNOWN"
    # Ordered ("OPCODE", "detail") stream over the function body (UPG-41).
    ops: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class ClassInfo:
    """Detected class definition."""

    name: str
    line: int
    parents: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ExtractedConcept:
    """A single concept matched in source code."""

    concept_id: str
    domain: str
    concept: str
    intent: str
    source_language: str
    source_line: int
    confidence: float
    evidence: str
    # Provenance fields — populated by the extractor, forwarded to LogicNode payload.
    extraction_method: str = "regex"  # "regex" | "ast"
    source_range: tuple[int, int] | None = None  # (start_line, end_line); None = single-line


@dataclass
class ExtractionResult:
    """Aggregated extraction output for one source file."""

    language: str
    functions: list[FunctionInfo] = field(default_factory=list)
    classes: list[ClassInfo] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)
    concepts: list[ExtractedConcept] = field(default_factory=list)
    lines_scanned: int = 0
    error: str | None = None

    @property
    def summary(self) -> dict:
        return {
            "language": self.language,
            "functions_found": len(self.functions),
            "classes_found": len(self.classes),
            "imports_found": len(self.imports),
            "concepts_found": len(self.concepts),
            "lines_scanned": self.lines_scanned,
            "error": self.error,
        }


def _split_top_level_arrows(text: str) -> list[str] | None:
    """Split a Haskell type expression on top-level ``->``, dropping ``=>`` constraints."""
    parts: list[str] = []
    current: list[str] = []
    depth = 0
    index = 0
    while index < len(text):
        char = text[index]
        if char in "([":
            depth += 1
        elif char in ")]":
            depth -= 1
            if depth < 0:
                return None
        elif depth == 0 and text.startswith("=>", index):
            current = []
            parts = []
            index += 2
            continue
        elif depth == 0 and text.startswith("->", index):
            parts.append("".join(current).strip())
            current = []
            index += 2
            continue
        current.append(char)
        index += 1

    if depth != 0:
        return None
    parts.append("".join(current).strip())
    return [part for part in parts if part]


def _split_haskell_type_signature(
    type_signature: str | None,
) -> tuple[tuple[str, ...], str | None]:
    """Split a Haskell type signature into argument types and a return type.

    ``Int -> String -> Bool`` yields ``(("Int", "String"), "Bool")``.
    Splitting is depth-aware and conservative: unbalanced or absent input
    yields ``((), None)`` (UPG-31).
    """
    text = str(type_signature).strip() if type_signature else ""
    if not text:
        return (), None

    if "::" in text:
        text = text.split("::", 1)[1].strip()

    parts = _split_top_level_arrows(text)
    if parts is None:
        return (), None
    if len(parts) < 2:
        return ((), parts[0]) if parts else ((), None)
    return tuple(parts[:-1]), parts[-1]


def _extract_typed_param_types(params_raw: str) -> tuple[str, ...]:
    """Extract parameter types from a comma-separated parameter list."""
    if not params_raw or params_raw == "void":
        return ()
    arg_types: list[str] = []
    for raw_param in params_raw.split(","):
        p = raw_param.strip()
        if not p or p in {"self", "&self", "&mut self", "this"}:
            continue
        if ":" in p:
            tpart = p.split(":", 1)[1].split("=", 1)[0].strip()
        else:
            tokens = p.split("=")[0].strip().split()
            tpart = " ".join(tokens[:-1]).lstrip("$") if len(tokens) >= 2 else ""
        if tpart:
            arg_types.append(tpart)
    return tuple(arg_types)


def _extract_typed_return_type(language: str, before: str, after: str) -> str | None:
    """Extract explicit return type based on language signature syntax."""
    if language == "rust" and "->" in after:
        return after.split("->", 1)[1].split("where", 1)[0].strip() or None
    if language in {"scala", "kotlin", "php"} and ":" in after:
        return after.lstrip(":").split("=", 1)[0].strip() or None
    if language == "zig" and after:
        return after.split()[0].strip() or None
    if language in {"c", "cpp", "csharp"}:
        tokens = [t for t in before.split() if t not in _C_STYLE_MODIFIERS]
        if len(tokens) >= 2:
            return tokens[-2].strip() or None
    return None


def _parse_typed_signature(
    language: str,
    signature_line: str,
) -> tuple[tuple[str, ...], str | None]:
    """Recover explicit parameter and return types from a typed signature line."""
    line = signature_line.strip().rstrip("{;").strip()
    if "(" not in line or ")" not in line:
        return (), None
    open_p = line.find("(")
    close_p = line.rfind(")")
    params_raw = line[open_p + 1 : close_p].strip()
    after = line[close_p + 1 :].strip()
    before = line[:open_p].strip()
    return (
        _extract_typed_param_types(params_raw),
        _extract_typed_return_type(language, before, after),
    )


def _extract_brace_snippet(source: str, line_no: int) -> str:
    """Return the brace-delimited body starting near *line_no* (bounded to 40 lines)."""
    lines = source.splitlines()
    start_idx = max(0, line_no - 1)
    snippet = "\n".join(lines[start_idx : min(len(lines), start_idx + 40)])
    open_b = snippet.find("{")
    if open_b < 0:
        return snippet
    depth = 0
    for idx in range(open_b, len(snippet)):
        ch = snippet[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return snippet[open_b + 1 : idx]
    return snippet[open_b + 1 :]


def _detect_typed_effects(body: str) -> tuple[str, ...]:
    """Detect coarse I/O side effects in a typed-language function body."""
    checks = (
        (_TYPED_STDOUT_RE, "io.stdout"),
        (_TYPED_FS_RE, "io.filesystem"),
        (_TYPED_NET_RE, "io.network"),
    )
    return tuple(dict.fromkeys(label for pattern, label in checks if pattern.search(body)))


def _classify_typed_line_op(raw: str) -> tuple[str, str] | None:
    """Classify a single non-comment body line into an opcode tuple."""
    s = raw.strip()
    if not s or s.startswith("//"):
        return None
    if s.startswith(("if ", "if(", "match ", "switch ")):
        return ("BRANCH", s.split("(")[0].split()[0])
    if s.startswith(("for ", "for(", "while ", "while(", "loop ")):
        return ("LOOP", s.split("(")[0].split()[0])
    if s.startswith(("try ", "try{")):
        return ("TRY", "try")
    if s.startswith("return") and (len(s) == 6 or not s[6].isalnum()):
        return ("RETURN", s[6:].rstrip(";").strip() or "void")
    if _TYPED_ASSIGN_RE.search(s):
        return ("ASSIGN", "var")
    return None


def _analyse_typed_body(
    source: str,
    line_no: int,
) -> tuple[tuple[str, ...], str, tuple[tuple[str, str], ...]]:
    """Inspect the brace-delimited body starting near *line_no* for effects, purity, and ops."""
    body = _extract_brace_snippet(source, line_no)
    dedup_effects = _detect_typed_effects(body)
    ops = [op for raw in body.splitlines() if (op := _classify_typed_line_op(raw)) is not None]
    if not ops:
        ops.append(("RETURN", "expr"))
    purity = "IMPURE" if dedup_effects else "PURE"
    return dedup_effects, purity, tuple(ops[:32])


def _compute_confidence(pattern: ConceptPattern, line: str) -> float:
    """Heuristic confidence score for a pattern match.

    Longer matching evidence and more-specific patterns get higher scores.
    """
    base = 0.6
    if len(pattern.regex) > 30:
        base += 0.1
    if len(line) > 40:
        base += 0.05
    if len(line) < 10:
        base -= 0.15
    return round(min(max(base, 0.1), 1.0), 2)


# ---------------------------------------------------------------------------
# Base extractor
# ---------------------------------------------------------------------------


class LanguageExtractor:
    """Base language extractor using regex-based pattern detection."""

    language: str = "generic"

    _function_pattern: re.Pattern[str] | None = None
    _class_pattern: re.Pattern[str] | None = None
    _import_pattern: re.Pattern[str] | None = None

    def extract(
        self,
        source: str,
        focus_domains: list[str] | None = None,
        doc_context: str | None = None,
    ) -> ExtractionResult:
        """Run full extraction pipeline on *source* text."""
        result = ExtractionResult(language=self.language)

        if not source or not source.strip():
            result.error = "empty source"
            return result

        if len(source) > _MAX_SOURCE_LENGTH:
            source = source[:_MAX_SOURCE_LENGTH]
            LOGGER.warning(
                "source truncated to %d bytes for %s extraction",
                _MAX_SOURCE_LENGTH,
                self.language,
            )

        lines = source.splitlines()
        result.lines_scanned = len(lines)

        try:
            result.functions = self._detect_functions(source, lines)
            result.classes = self._detect_classes(source, lines)
            result.imports = self._detect_imports(source)
            result.concepts = self._apply_focus_domains(
                self._apply_doc_context(
                    self._detect_concepts(source, lines),
                    doc_context,
                ),
                focus_domains,
            )
        except Exception as exc:
            LOGGER.warning("extraction failed for %s: %s", self.language, exc)
            result.error = str(exc)

        return result

    def _detect_functions(self, _source: str, lines: list[str]) -> list[FunctionInfo]:
        if self._function_pattern is None:
            return []
        found: list[FunctionInfo] = []
        for idx, line in enumerate(lines, start=1):
            match = self._function_pattern.search(line)
            if match:
                name = next(
                    (g for g in match.groups() if g is not None),
                    match.group(0),
                )
                found.append(FunctionInfo(name=name.strip(), line=idx, signature=line.strip()))
        return found

    def _detect_classes(self, _source: str, lines: list[str]) -> list[ClassInfo]:
        if self._class_pattern is None:
            return []
        found: list[ClassInfo] = []
        for idx, line in enumerate(lines, start=1):
            match = self._class_pattern.search(line)
            if match:
                name = (
                    match.group(1) if match.lastindex and match.lastindex >= 1 else match.group(0)
                )
                found.append(ClassInfo(name=name.strip(), line=idx))
        return found

    def _detect_imports(self, source: str) -> list[str]:
        if self._import_pattern is None:
            return []
        return [m.group(0).strip() for m in self._import_pattern.finditer(source)]

    def _detect_concepts(self, _source: str, lines: list[str]) -> list[ExtractedConcept]:
        patterns = get_patterns(self.language)
        if not patterns:
            return []

        found: list[ExtractedConcept] = []
        seen_ids: set[str] = set()

        for idx, line in enumerate(lines, start=1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or stripped.startswith("//"):
                continue

            for pattern in patterns:
                key = f"{pattern.concept_id}:{idx}"
                if key in seen_ids:
                    continue
                try:
                    if re.search(pattern.regex, stripped, re.IGNORECASE):
                        found.append(
                            ExtractedConcept(
                                concept_id=pattern.concept_id,
                                domain=pattern.domain,
                                concept=pattern.concept,
                                intent=pattern.intent,
                                source_language=self.language,
                                source_line=idx,
                                confidence=_compute_confidence(pattern, stripped),
                                evidence=stripped[:120],
                            )
                        )
                        seen_ids.add(key)
                except re.error:
                    continue

        return found

    def _apply_focus_domains(
        self,
        concepts: list[ExtractedConcept],
        focus_domains: list[str] | None,
    ) -> list[ExtractedConcept]:
        normalized_focus = {
            str(domain).strip().lower()
            for domain in focus_domains or []
            if str(domain).strip()
        }
        if not normalized_focus:
            return concepts
        return [
            (
                replace(concept, confidence=round(min(concept.confidence + 0.15, 1.0), 2))
                if concept.domain.strip().lower() in normalized_focus
                else concept
            )
            for concept in concepts
        ]

    def _apply_doc_context(
        self,
        concepts: list[ExtractedConcept],
        doc_context: str | None,
    ) -> list[ExtractedConcept]:
        normalized_context = str(doc_context or "").strip().lower()
        if not normalized_context:
            return concepts
        boosted: list[ExtractedConcept] = []
        for concept in concepts:
            context_hit = (
                concept.domain.strip().lower() in normalized_context
                or concept.concept.strip().lower() in normalized_context
            )
            if context_hit:
                boosted.append(
                    replace(concept, confidence=round(min(concept.confidence + 0.05, 1.0), 2))
                )
            else:
                boosted.append(concept)
        return boosted
