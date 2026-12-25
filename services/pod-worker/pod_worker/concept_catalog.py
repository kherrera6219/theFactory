"""Concept catalog — maps regex patterns to LogicNode concept IDs.

Derived from the legacy Pod A/B/C/D specification documents.
Each language group has pattern entries that the ``LanguageExtractor``
uses to detect computational intent in source code.
"""

from __future__ import annotations

from typing import Final

from .concept_catalog_data import (
    _POD_A_JAVASCRIPT,
    _POD_A_PHP,
    _POD_A_PYTHON,
    _POD_A_RUBY,
    _POD_B_C,
    _POD_B_CPP,
    _POD_B_GO,
    _POD_B_RUST,
    _POD_B_ZIG,
    ConceptPattern,
)
from .concept_catalog_data_extra import (
    _POD_C_CSHARP,
    _POD_C_JAVA,
    _POD_C_KOTLIN,
    _POD_C_SCALA,
    _POD_D_HASKELL,
    _POD_D_JULIA,
    _POD_D_MATHEMATICA,
    _POD_D_MATLAB,
    _POD_D_OCAML,
    _POD_D_R,
)

__all__ = [
    "ConceptPattern",
    "LANGUAGE_PATTERNS",
    "_POD_A_JAVASCRIPT",
    "_POD_A_PHP",
    "_POD_A_PYTHON",
    "_POD_A_RUBY",
    "_POD_B_C",
    "_POD_B_CPP",
    "_POD_B_GO",
    "_POD_B_RUST",
    "_POD_B_ZIG",
    "_POD_C_CSHARP",
    "_POD_C_JAVA",
    "_POD_C_KOTLIN",
    "_POD_C_SCALA",
    "_POD_D_HASKELL",
    "_POD_D_JULIA",
    "_POD_D_MATHEMATICA",
    "_POD_D_MATLAB",
    "_POD_D_OCAML",
    "_POD_D_R",
    "all_languages",
    "get_patterns",
]

# ---------------------------------------------------------------------------
# Public lookup — language name → pattern tuple
# ---------------------------------------------------------------------------

LANGUAGE_PATTERNS: Final[dict[str, tuple[ConceptPattern, ...]]] = {
    # Pod A — Dynamic
    "python": _POD_A_PYTHON,
    "javascript": _POD_A_JAVASCRIPT,
    "typescript": _POD_A_JAVASCRIPT,  # shares JS patterns
    "ruby": _POD_A_RUBY,
    "php": _POD_A_PHP,
    # Pod B — Systems
    "c": _POD_B_C,
    "cpp": _POD_B_CPP,
    "rust": _POD_B_RUST,
    "go": _POD_B_GO,
    "zig": _POD_B_ZIG,
    # Pod C — Enterprise
    "java": _POD_C_JAVA,
    "csharp": _POD_C_CSHARP,
    "scala": _POD_C_SCALA,
    "kotlin": _POD_C_KOTLIN,
    # Pod D — Mathematical / Functional
    "matlab": _POD_D_MATLAB,
    "r": _POD_D_R,
    "julia": _POD_D_JULIA,
    "mathematica": _POD_D_MATHEMATICA,
    "haskell": _POD_D_HASKELL,
    "ocaml": _POD_D_OCAML,
}


def get_patterns(language: str) -> tuple[ConceptPattern, ...]:
    """Return concept patterns for a given language, or empty tuple if unknown."""
    return LANGUAGE_PATTERNS.get(language.strip().lower(), ())


def all_languages() -> list[str]:
    """Return sorted list of all supported language keys."""
    return sorted(LANGUAGE_PATTERNS.keys())
