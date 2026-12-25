"""Language extraction engine — detects computational concepts in source code.

Each ``LanguageExtractor`` scans source text using the concept catalog patterns
and produces a list of ``ExtractedConcept`` entries compatible with the
LogicNode schema.

This module is the public façade re-exporting all models, helpers, regex
extractors, and AST-backed extractors split across
``language_extractor_helpers.py`` and ``language_extractor_rules.py``.
"""

from __future__ import annotations

from .language_extractor_helpers import (
    _MAX_SOURCE_LENGTH,
    ClassInfo,
    ExtractedConcept,
    ExtractionResult,
    FunctionInfo,
    LanguageExtractor,
    _analyse_typed_body,
    _compute_confidence,
    _parse_typed_signature,
    _split_haskell_type_signature,
)
from .language_extractor_rules import (
    _EXTRACTORS,
    CExtractor,
    CppExtractor,
    CSharpExtractor,
    GoAstExtractor,
    GoExtractor,
    HaskellAstExtractor,
    HaskellExtractor,
    JavaAstExtractor,
    JavaExtractor,
    JavaScriptAstExtractor,
    JavaScriptExtractor,
    JuliaAstExtractor,
    JuliaExtractor,
    KotlinExtractor,
    MathematicaExtractor,
    MatlabExtractor,
    OCamlAstExtractor,
    OCamlExtractor,
    PhpExtractor,
    PythonAstExtractor,
    PythonExtractor,
    RExtractor,
    RubyExtractor,
    RustExtractor,
    ScalaExtractor,
    ZigExtractor,
    _TypedLanguageExtractor,
)

__all__ = [
    "CExtractor",
    "CSharpExtractor",
    "ClassInfo",
    "CppExtractor",
    "ExtractedConcept",
    "ExtractionResult",
    "FunctionInfo",
    "GoAstExtractor",
    "GoExtractor",
    "HaskellAstExtractor",
    "HaskellExtractor",
    "JavaAstExtractor",
    "JavaExtractor",
    "JavaScriptAstExtractor",
    "JavaScriptExtractor",
    "JuliaAstExtractor",
    "JuliaExtractor",
    "KotlinExtractor",
    "LanguageExtractor",
    "MathematicaExtractor",
    "MatlabExtractor",
    "OCamlAstExtractor",
    "OCamlExtractor",
    "PhpExtractor",
    "PythonAstExtractor",
    "PythonExtractor",
    "RExtractor",
    "RubyExtractor",
    "RustExtractor",
    "ScalaExtractor",
    "ZigExtractor",
    "_EXTRACTORS",
    "_MAX_SOURCE_LENGTH",
    "_TypedLanguageExtractor",
    "_analyse_typed_body",
    "_compute_confidence",
    "_parse_typed_signature",
    "_split_haskell_type_signature",
    "get_extractor",
    "supported_languages",
]


def get_extractor(language: str) -> LanguageExtractor:
    """Return the appropriate extractor for *language*, or a generic one."""
    normalized = language.strip().lower()
    cls = _EXTRACTORS.get(normalized, LanguageExtractor)
    return cls()


def supported_languages() -> list[str]:
    """Return sorted list of languages with dedicated extractors."""
    return sorted(_EXTRACTORS.keys())
