"""Concrete per-language regex and AST-backed extractors and registry."""

from __future__ import annotations

import logging
import re
from typing import Final

from .language_extractor_helpers import (
    _MAX_SOURCE_LENGTH,
    ClassInfo,
    ExtractionResult,
    FunctionInfo,
    LanguageExtractor,
    _analyse_typed_body,
    _parse_typed_signature,
    _split_haskell_type_signature,
)

LOGGER = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Typed regex extractor helper
# ---------------------------------------------------------------------------


class _TypedLanguageExtractor(LanguageExtractor):
    """LanguageExtractor subclass that enriches detected functions with declared types and ops."""

    def _detect_functions(self, source: str, lines: list[str]) -> list[FunctionInfo]:
        scan_source = source
        scan_lines = lines
        try:
            from .treesitter_extractor import (
                is_treesitter_enabled,
                strip_comments_preserving_lines,
            )

            if is_treesitter_enabled():
                scan_source = strip_comments_preserving_lines(source, self.language)
                scan_lines = scan_source.splitlines()
        except ImportError:
            pass

        base_fns = super()._detect_functions(scan_source, scan_lines)
        enriched: list[FunctionInfo] = []
        for fn in base_fns:
            raw_sig = lines[fn.line - 1].strip() if 1 <= fn.line <= len(lines) else fn.signature
            arg_types, return_type = _parse_typed_signature(self.language, raw_sig)
            side_effects, purity, ops = _analyse_typed_body(scan_source, fn.line)
            enriched.append(
                FunctionInfo(
                    name=fn.name,
                    line=fn.line,
                    signature=raw_sig,
                    arg_types=arg_types,
                    return_type=return_type,
                    side_effects=side_effects,
                    purity=purity,
                    ops=ops,
                )
            )
        return enriched


# ---------------------------------------------------------------------------
# Pod A — Dynamic Language Extractors
# ---------------------------------------------------------------------------


class PythonExtractor(LanguageExtractor):
    language = "python"
    _function_pattern = re.compile(r"^\s*(?:async\s+)?def\s+(\w+)\s*\(", re.MULTILINE)
    _class_pattern = re.compile(r"^\s*class\s+(\w+)", re.MULTILINE)
    _import_pattern = re.compile(
        r"^\s*(?:import\s+[\w.]+|from\s+[\w.]+\s+import\s+[\w., ]+)", re.MULTILINE
    )


class PythonAstExtractor(PythonExtractor):
    """Python extractor that uses AST for accurate structural analysis.

    Enable via ``PYTHON_AST_EXTRACTOR_ENABLED=true``.
    """

    def extract(
        self,
        source: str,
        focus_domains: list[str] | None = None,
        doc_context: str | None = None,
    ) -> ExtractionResult:
        result = super().extract(source, focus_domains=focus_domains, doc_context=doc_context)

        try:
            from .ast_extractor import extract_python_ast  # local import avoids circular dep
        except ImportError:
            LOGGER.warning("ast_extractor not available; using regex-only extraction")
            return result

        # Keep truncation consistent with super().extract() so line numbers and
        # ast.parse() cost match the regex pass.
        truncated_source = source[:_MAX_SOURCE_LENGTH]
        ast_result = extract_python_ast(truncated_source)
        if not ast_result.success:
            LOGGER.debug(
                "Python AST parse failed (%s) — regex structural info retained",
                ast_result.parse_error,
            )
            return result

        result.functions = [
            FunctionInfo(
                name=f.name,
                line=f.line,
                signature=f.signature,
                arg_types=tuple(f.arg_types or ()),
                return_type=f.return_annotation,
                side_effects=tuple(f.side_effects or ()),
                purity=f.purity,
                ops=tuple(f.ops or ()),
            )
            for f in ast_result.functions
        ]
        result.classes = [
            ClassInfo(name=c.name, line=c.line, parents=c.bases)
            for c in ast_result.classes
        ]
        result.imports = [
            (
                f"from {i.module} import {', '.join(i.names)}"
                if i.is_from
                else f"import {', '.join(i.names)}"
            )
            for i in ast_result.imports
        ]

        LOGGER.debug(
            "AST enrichment applied: %d functions, %d classes, %d imports",
            len(result.functions),
            len(result.classes),
            len(result.imports),
        )
        return result


class JavaScriptExtractor(LanguageExtractor):
    language = "javascript"
    _function_pattern = re.compile(
        r"(?:function\s+(\w+)\s*\(|(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s+)?"
        r"(?:\([^)]*\)\s*=>|\w+\s*=>|function))",
        re.MULTILINE,
    )
    _class_pattern = re.compile(r"\bclass\s+(\w+)", re.MULTILINE)
    _import_pattern = re.compile(
        r"(?:import\s+.*\s+from\s+['\"][\w./@-]+['\"]|(?:const|let|var)\s+.*=\s*require\s*\()",
        re.MULTILINE,
    )


class JavaScriptAstExtractor(JavaScriptExtractor):
    """JavaScript/TypeScript extractor with AST-backed structural enrichment."""

    def extract(
        self,
        source: str,
        focus_domains: list[str] | None = None,
        doc_context: str | None = None,
    ) -> ExtractionResult:
        result = super().extract(source, focus_domains=focus_domains, doc_context=doc_context)
        try:
            from .js_ast_extractor import extract_js_ast
        except ImportError:
            LOGGER.warning("js_ast_extractor not available; using regex-only extraction")
            return result

        ast_result = extract_js_ast(source)
        if not ast_result.success:
            LOGGER.debug(
                "JS AST parse failed (%s) — regex structural info retained",
                ast_result.error,
            )
            return result

        result.functions = [
            FunctionInfo(
                name=item.name,
                line=item.line,
                signature=item.signature,
                arg_types=tuple(getattr(item, "arg_types", ()) or ()),
                return_type=getattr(item, "return_type", None),
                side_effects=tuple(getattr(item, "side_effects", ()) or ()),
                purity=getattr(item, "purity", "UNKNOWN"),
                ops=tuple(getattr(item, "ops", ()) or ()),
            )
            for item in ast_result.functions
        ]
        result.classes = [
            ClassInfo(
                name=item.name,
                line=item.line,
                parents=() if item.extends is None else (item.extends,),
            )
            for item in ast_result.classes
        ]
        result.imports = [
            (
                f"import {', '.join(item.names)} from {item.module}"
                if item.names
                else f"import {item.module}"
            )
            for item in ast_result.imports
        ]
        return result


class RubyExtractor(LanguageExtractor):
    language = "ruby"
    _function_pattern = re.compile(r"^\s*def\s+(\w+)", re.MULTILINE)
    _class_pattern = re.compile(r"^\s*class\s+(\w+)", re.MULTILINE)
    _import_pattern = re.compile(r"^\s*require\s+['\"][\w/.-]+['\"]", re.MULTILINE)


class PhpExtractor(_TypedLanguageExtractor):
    language = "php"
    _function_pattern = re.compile(r"\bfunction\s+(\w+)\s*\(", re.MULTILINE)
    _class_pattern = re.compile(r"\bclass\s+(\w+)", re.MULTILINE)
    _import_pattern = re.compile(r"\b(?:use|require_once|include)\s+[\w\\/.]+", re.MULTILINE)


# ---------------------------------------------------------------------------
# Pod B — Systems Language Extractors
# ---------------------------------------------------------------------------


class CExtractor(_TypedLanguageExtractor):
    language = "c"
    _function_pattern = re.compile(
        r"^\s*(?:static\s+)?(?:void|int|char|float|double|long|unsigned|signed|size_t)\s+(\w+)\s*\(",
        re.MULTILINE,
    )
    _class_pattern = re.compile(r"\bstruct\s+(\w+)\s*\{", re.MULTILINE)
    _import_pattern = re.compile(r"#\s*include\s+[<\"][\w./]+[>\"]", re.MULTILINE)


class CppExtractor(_TypedLanguageExtractor):
    language = "cpp"
    _function_pattern = re.compile(
        r"^\s*(?:virtual\s+)?(?:static\s+)?(?:void|int|auto|bool|std::\w+|const\s+\w+&?)\s+(\w+)\s*\(",
        re.MULTILINE,
    )
    _class_pattern = re.compile(r"\bclass\s+(\w+)", re.MULTILINE)
    _import_pattern = re.compile(r"#\s*include\s+[<\"][\w./]+[>\"]", re.MULTILINE)


class RustExtractor(_TypedLanguageExtractor):
    language = "rust"
    _function_pattern = re.compile(r"^\s*(?:pub\s+)?(?:async\s+)?fn\s+(\w+)", re.MULTILINE)
    _class_pattern = re.compile(r"^\s*(?:pub\s+)?(?:struct|enum|trait)\s+(\w+)", re.MULTILINE)
    _import_pattern = re.compile(r"^\s*use\s+[\w:]+", re.MULTILINE)


class GoExtractor(LanguageExtractor):
    language = "go"
    _function_pattern = re.compile(
        r"^\s*func\s+(?:\(\s*\w+\s+\*?\w+\s*\)\s+)?(\w+)\s*\(",
        re.MULTILINE,
    )
    _class_pattern = re.compile(
        r"^\s*type\s+(\w+)\s+(?:struct|interface)\b",
        re.MULTILINE,
    )
    _import_pattern = re.compile(
        r'^\s*import\s+(?:"[\w./]+"|\()',
        re.MULTILINE,
    )


class ZigExtractor(_TypedLanguageExtractor):
    language = "zig"
    _function_pattern = re.compile(r"^\s*(?:pub\s+)?fn\s+(\w+)\s*\(", re.MULTILINE)
    _class_pattern = re.compile(
        r"(?:const|var)\s+(\w+)\s*=\s*(?:packed\s+)?(?:struct|union|enum)\s*\{",
        re.MULTILINE,
    )
    _import_pattern = re.compile(r'@import\s*\(\s*"[\w./]+"', re.MULTILINE)


# ---------------------------------------------------------------------------
# Pod C — Enterprise Language Extractors
# ---------------------------------------------------------------------------


class JavaExtractor(LanguageExtractor):
    language = "java"
    _function_pattern = re.compile(
        r"^\s*(?:public|private|protected)\s+(?:static\s+)?(?:final\s+)?(?:void|int|String|boolean|long|double|[\w<>]+)\s+(\w+)\s*\(",
        re.MULTILINE,
    )
    _class_pattern = re.compile(r"\b(?:class|interface)\s+(\w+)", re.MULTILINE)
    _import_pattern = re.compile(r"^\s*import\s+[\w.*]+;", re.MULTILINE)


class JavaAstExtractor(JavaExtractor):
    """Java extractor with AST-backed structural enrichment."""

    def extract(
        self,
        source: str,
        focus_domains: list[str] | None = None,
        doc_context: str | None = None,
    ) -> ExtractionResult:
        result = super().extract(source, focus_domains=focus_domains, doc_context=doc_context)
        try:
            from .java_ast_extractor import extract_java_ast
        except ImportError:
            LOGGER.warning("java_ast_extractor not available; using regex-only extraction")
            return result

        ast_result = extract_java_ast(source)
        if not ast_result.success:
            LOGGER.debug(
                "Java AST parse failed (%s) — regex structural info retained",
                ast_result.error,
            )
            return result

        result.functions = [
            FunctionInfo(
                name=item.name,
                line=item.line,
                signature=item.signature,
                arg_types=tuple(item.parameters or ()),
                return_type=item.return_type or None,
                side_effects=tuple(getattr(item, "side_effects", ()) or ()),
                purity=getattr(item, "purity", "UNKNOWN"),
                ops=tuple(getattr(item, "ops", ()) or ()),
            )
            for item in ast_result.methods
        ]
        result.classes = [
            ClassInfo(
                name=item.name,
                line=item.line,
                parents=tuple(parent for parent in (item.extends, *item.implements) if parent),
            )
            for item in ast_result.classes
        ]
        result.imports = [item.qualified_name for item in ast_result.imports if item.qualified_name]
        return result


class CSharpExtractor(_TypedLanguageExtractor):
    language = "csharp"
    _function_pattern = re.compile(
        r"^\s*(?:public|private|protected|internal)\s+(?:static\s+)?(?:async\s+)?(?:void|int|string|bool|Task|[\w<>]+)\s+(\w+)\s*\(",
        re.MULTILINE,
    )
    _class_pattern = re.compile(r"\bclass\s+(\w+)", re.MULTILINE)
    _import_pattern = re.compile(r"^\s*using\s+[\w.]+;", re.MULTILINE)


class ScalaExtractor(_TypedLanguageExtractor):
    language = "scala"
    _function_pattern = re.compile(r"^\s*def\s+(\w+)", re.MULTILINE)
    _class_pattern = re.compile(r"\b(?:class|object|trait|case\s+class)\s+(\w+)", re.MULTILINE)
    _import_pattern = re.compile(r"^\s*import\s+[\w._{}]+", re.MULTILINE)


class KotlinExtractor(_TypedLanguageExtractor):
    language = "kotlin"
    _function_pattern = re.compile(r"^\s*(?:suspend\s+)?fun\s+(\w+)", re.MULTILINE)
    _class_pattern = re.compile(r"\b(?:data\s+)?class\s+(\w+)", re.MULTILINE)
    _import_pattern = re.compile(r"^\s*import\s+[\w.]+", re.MULTILINE)


# ---------------------------------------------------------------------------
# Pod D — Mathematical & Functional Language Extractors
# ---------------------------------------------------------------------------


class MatlabExtractor(LanguageExtractor):
    language = "matlab"
    _function_pattern = re.compile(r"^\s*function\s+(?:[\w,\[\]\s]+=\s*)?(\w+)\s*\(", re.MULTILINE)
    _class_pattern = re.compile(r"^\s*classdef\s+(\w+)", re.MULTILINE)
    _import_pattern = None


class RExtractor(LanguageExtractor):
    language = "r"
    _function_pattern = re.compile(r"(\w+)\s*<-\s*function\s*\(", re.MULTILINE)
    _class_pattern = None
    _import_pattern = re.compile(
        r"\blibrary\s*\(\s*[\w.]+\s*\)|\brequire\s*\(\s*[\w.]+\s*\)", re.MULTILINE
    )


class JuliaExtractor(LanguageExtractor):
    language = "julia"
    _function_pattern = re.compile(r"^\s*function\s+(\w+)", re.MULTILINE)
    _class_pattern = re.compile(r"^\s*(?:mutable\s+)?struct\s+(\w+)", re.MULTILINE)
    _import_pattern = re.compile(r"^\s*(?:using|import)\s+[\w.]+", re.MULTILINE)


class MathematicaExtractor(LanguageExtractor):
    language = "mathematica"
    _function_pattern = re.compile(r"(\w+)\s*\[.*?\]\s*:=", re.MULTILINE)
    _class_pattern = None
    _import_pattern = re.compile(r"<<\s*[\w`]+|Needs\s*\[", re.MULTILINE)


class HaskellExtractor(LanguageExtractor):
    language = "haskell"
    _function_pattern = re.compile(r"^(\w+)\s*::\s*\S", re.MULTILINE)
    _class_pattern = re.compile(r"^\s*(?:data|newtype|type)\s+(\w+)", re.MULTILINE)
    _import_pattern = re.compile(r"^\s*import\s+(?:qualified\s+)?[\w.]+", re.MULTILINE)


class OCamlExtractor(LanguageExtractor):
    language = "ocaml"
    _function_pattern = re.compile(r"^\s*let\s+(?:rec\s+)?(\w+)\s+\w", re.MULTILINE)
    _class_pattern = re.compile(r"^\s*(?:type|module)\s+(\w+)", re.MULTILINE)
    _import_pattern = re.compile(r"^\s*open\s+[\w.]+", re.MULTILINE)


class GoAstExtractor(GoExtractor):
    """Go extractor with AST-backed structural enrichment."""

    def extract(
        self,
        source: str,
        focus_domains: list[str] | None = None,
        doc_context: str | None = None,
    ) -> ExtractionResult:
        result = super().extract(source, focus_domains=focus_domains, doc_context=doc_context)
        try:
            from .go_ast_extractor import extract_go_ast
        except ImportError:
            LOGGER.warning("go_ast_extractor not available; using regex-only extraction")
            return result

        ast_result = extract_go_ast(source)
        if not ast_result:
            return result

        result.functions = [
            FunctionInfo(
                name=item.name,
                line=item.line,
                signature=item.signature,
                arg_types=tuple(getattr(item, "arg_types", ()) or ()),
                return_type=getattr(item, "return_type", None),
                side_effects=tuple(getattr(item, "side_effects", ()) or ()),
                purity=getattr(item, "purity", "UNKNOWN"),
                ops=tuple(getattr(item, "ops", ()) or ()),
            )
            for item in ast_result.functions
        ]
        result.classes = [
            ClassInfo(name=item.name, line=item.line, parents=())
            for item in ast_result.structs
        ]
        result.imports = ast_result.imports
        return result


class HaskellAstExtractor(HaskellExtractor):
    """Haskell extractor with AST-backed structural enrichment."""

    def extract(
        self,
        source: str,
        focus_domains: list[str] | None = None,
        doc_context: str | None = None,
    ) -> ExtractionResult:
        result = super().extract(source, focus_domains=focus_domains, doc_context=doc_context)
        try:
            from .haskell_ast_extractor import extract_haskell_ast
        except ImportError:
            LOGGER.warning("haskell_ast_extractor not available; using regex-only extraction")
            return result

        ast_result = extract_haskell_ast(source)
        if not ast_result:
            return result

        haskell_functions: list[FunctionInfo] = []
        for item in ast_result.functions:
            arg_types, return_type = _split_haskell_type_signature(item.type_signature)
            haskell_functions.append(
                FunctionInfo(
                    name=item.name,
                    line=item.line,
                    signature=item.signature,
                    arg_types=arg_types,
                    return_type=return_type,
                    side_effects=tuple(getattr(item, "side_effects", ()) or ()),
                    purity=getattr(item, "purity", "UNKNOWN"),
                    ops=tuple(getattr(item, "ops", ()) or ()),
                )
            )
        result.functions = haskell_functions
        result.classes = [
            ClassInfo(name=item.name, line=item.line, parents=())
            for item in ast_result.types
        ]
        result.imports = ast_result.imports
        return result


class OCamlAstExtractor(OCamlExtractor):
    """OCaml extractor with AST-backed structural enrichment."""

    def extract(
        self,
        source: str,
        focus_domains: list[str] | None = None,
        doc_context: str | None = None,
    ) -> ExtractionResult:
        result = super().extract(source, focus_domains=focus_domains, doc_context=doc_context)
        try:
            from .ocaml_ast_extractor import extract_ocaml_ast
        except ImportError:
            LOGGER.warning("ocaml_ast_extractor not available; using regex-only extraction")
            return result

        ast_result = extract_ocaml_ast(source)
        if not ast_result:
            return result

        result.functions = [
            FunctionInfo(
                name=item.name,
                line=item.line,
                signature=item.signature,
                arg_types=tuple(getattr(item, "arg_types", ()) or ()),
                return_type=getattr(item, "return_type", None),
                side_effects=tuple(getattr(item, "side_effects", ()) or ()),
                purity=getattr(item, "purity", "UNKNOWN"),
                ops=tuple(getattr(item, "ops", ()) or ()),
            )
            for item in ast_result.functions
        ]
        result.classes = [
            ClassInfo(name=item.name, line=item.line, parents=())
            for item in ast_result.types
        ]
        result.imports = ast_result.imports
        return result


class JuliaAstExtractor(JuliaExtractor):
    """Julia extractor with AST-backed structural enrichment."""

    def extract(
        self,
        source: str,
        focus_domains: list[str] | None = None,
        doc_context: str | None = None,
    ) -> ExtractionResult:
        result = super().extract(source, focus_domains=focus_domains, doc_context=doc_context)
        try:
            from .julia_ast_extractor import extract_julia_ast
        except ImportError:
            LOGGER.warning("julia_ast_extractor not available; using regex-only extraction")
            return result

        ast_result = extract_julia_ast(source)
        if not ast_result:
            return result

        result.functions = [
            FunctionInfo(
                name=item.name,
                line=item.line,
                signature=item.signature,
                arg_types=tuple(getattr(item, "arg_types", ()) or ()),
                return_type=getattr(item, "return_type", None),
                side_effects=tuple(getattr(item, "side_effects", ()) or ()),
                purity=getattr(item, "purity", "UNKNOWN"),
                ops=tuple(getattr(item, "ops", ()) or ()),
            )
            for item in ast_result.functions
        ]
        result.classes = [
            ClassInfo(name=item.name, line=item.line, parents=())
            for item in ast_result.structs
        ]
        result.imports = ast_result.imports
        return result


# ---------------------------------------------------------------------------
# Extractor registry — language name → extractor class
# ---------------------------------------------------------------------------

_EXTRACTORS: Final[dict[str, type[LanguageExtractor]]] = {
    "python": PythonExtractor,
    "javascript": JavaScriptExtractor,
    "typescript": JavaScriptExtractor,
    "ruby": RubyExtractor,
    "php": PhpExtractor,
    "c": CExtractor,
    "cpp": CppExtractor,
    "rust": RustExtractor,
    "go": GoAstExtractor,
    "zig": ZigExtractor,
    "java": JavaExtractor,
    "csharp": CSharpExtractor,
    "scala": ScalaExtractor,
    "kotlin": KotlinExtractor,
    "matlab": MatlabExtractor,
    "r": RExtractor,
    "julia": JuliaAstExtractor,
    "mathematica": MathematicaExtractor,
    "haskell": HaskellAstExtractor,
    "ocaml": OCamlAstExtractor,
}
