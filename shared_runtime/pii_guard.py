"""pii_guard.py — PII detection and redaction for theFactory.

2026 standard: OWASP LLM Top 10 requires PII detection at all API boundaries.
This module provides:
  - detect_pii()          → list of PII matches with type and position
  - redact_pii()          → replace PII with safe placeholders
  - scan_dict_for_pii()   → recursively scan a dict/payload for PII

Patterns are regex-based; no external API calls are made.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class PiiMatch:
    """A single PII detection result."""

    pii_type: str
    start: int
    end: int
    placeholder: str


# ---------------------------------------------------------------------------
# PII pattern registry
# ---------------------------------------------------------------------------

_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    # (pii_type, compiled_pattern, placeholder)
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[REDACTED-SSN]"),
    ("CREDIT_CARD", re.compile(r"\b(?:4\d{12}(?:\d{3})?|5[1-5]\d{14}|3[47]\d{13}|6011\d{12})\b"), "[REDACTED-CC]"),  # noqa: E501
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"), "[REDACTED-EMAIL]"),  # noqa: E501
    ("PHONE_US", re.compile(r"\b(?:\+1[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b"), "[REDACTED-PHONE]"),  # noqa: E501
    ("PHONE_INTL", re.compile(r"\+\d{1,3}[-.\s]?\d{2,4}[-.\s]?\d{4,10}\b"), "[REDACTED-PHONE]"),
    ("AUTH_HEADER", re.compile(r"(?i)\bAuthorization\s*:\s*(?:Bearer|Basic)\s+[A-Za-z0-9._~+/=-]{4,}"), "[REDACTED-CREDENTIAL]"),  # noqa: E501
    ("JWT_TOKEN", re.compile(r"\beyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\b"), "[REDACTED-JWT]"),  # noqa: E501
    ("AWS_ACCESS_KEY", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), "[REDACTED-KEY]"),
    ("GITHUB_TOKEN", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"), "[REDACTED-KEY]"),  # noqa: E501
    ("SLACK_TOKEN", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"), "[REDACTED-KEY]"),
    (
        "PEM_PRIVATE_KEY",
        re.compile(
            r"-----BEGIN (?:[A-Z0-9]+ )?PRIVATE KEY-----"
            r"(?:[\s\S]*?-----END (?:[A-Z0-9]+ )?PRIVATE KEY-----"
            r"|(?:[\r\n]+[A-Za-z0-9+/=]{16,})+)?"
        ),
        "[REDACTED-KEY]",
    ),
    ("PROVIDER_API_KEY", re.compile(r"\b(?:sk-(?:ant|proj|live|test)-[A-Za-z0-9_\-]{16,}|sk-[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_\-]{20,})\b"), "[REDACTED-KEY]"),  # noqa: E501
    ("API_KEY_HEX", re.compile(r"\b[a-f0-9]{32,64}\b"), "[REDACTED-KEY]"),
    ("API_KEY_B64", re.compile(r"\b[A-Za-z0-9+/]{40,}={0,2}\b"), "[REDACTED-KEY]"),
    ("PASSWORD_KV", re.compile(r"(?i)(?:password|passwd|secret|token|api[_-]?key)\s*[=:]\s*\S+"), "[REDACTED-CREDENTIAL]"),  # noqa: E501
    ("IP_ADDRESS", re.compile(r"\b(?:25[0-5]|2[0-4]\d|1\d{2}|\d{1,2})(?:\.(?:25[0-5]|2[0-4]\d|1\d{2}|\d{1,2})){3}\b"), "[REDACTED-IP]"),  # noqa: E501
]

_DATA_URI_RE = re.compile(
    r"data:(?:image|application|text|audio|video)/[a-zA-Z0-9.+-]+;base64,[A-Za-z0-9+/=\r\n]+",
    re.IGNORECASE,
)
_FILE_PATH_TAIL_RE = re.compile(
    r"^[A-Za-z0-9._-]*\.(?:java|py|ts|tsx|js|jsx|mjs|cjs|go|rs|c|h|cc|hh|cpp|hpp|cs|rb|php|kt|kts|scala|jl|ml|mli|hs|zig|r|m|wl|md|txt|json|ya?ml|toml|xml|html|css|scss|sql|sh|ps1|bat|gradle|pom)\b",
    re.IGNORECASE,
)
_DATA_URI_EXEMPT_PII_TYPES = frozenset(
    {"API_KEY_B64", "API_KEY_HEX", "IP_ADDRESS", "PHONE_US", "PHONE_INTL", "CREDIT_CARD"}
)

# Fields that should NEVER be forwarded to LLM calls regardless of content
_FORBIDDEN_FORWARD_FIELDS = frozenset({"prompt", "source_code", "chain_trace"})
_MAX_CONTEXT_REDACTION_DEPTH = 12


def _inside_any_span(start: int, end: int, spans: list[tuple[int, int]]) -> bool:
    return any(span_start <= start and end <= span_end for span_start, span_end in spans)


def _is_source_file_path_match(text: str, match: re.Match[str]) -> bool:
    """Return True when an API_KEY_B64 match is actually a relative repo file path."""
    token = match.group(0)
    if "+" in token or "=" in token or token.count("/") < 2:
        return False
    tail = text[match.end():match.end() + 64]
    return bool(_FILE_PATH_TAIL_RE.match(tail))


_CORRELATION_ID_PREFIX_RE = re.compile(
    r"""(?i)(?:(?:correlation|request|trace|span|error|mission)[_-]?id|"""
    r"""(?:prev[_-]?)?(?:event[_-]?)?digest(?:[_-]?sha\d{1,3})?|"""
    r"""(?:content|file|artifact|bundle|commit|signature)[_-]?(?:hash|digest|sha\d{0,3})|"""
    r"""sha256|sha512|sha1|md5|checksum|etag|fingerprint|revision|commit)"""
    r"""\w{0,24}\s{0,8}(?:['"]\s{0,4})?[:=]\s{0,8}(?:['"]\s{0,4})?$"""
)
_HASH_SCHEME_PREFIX_RE = re.compile(r"(?i)(?:sha256|sha512|sha1|md5):$")
_TIMESTAMP_PREFIX_RE = re.compile(
    r"""(?i)(?:timestamp|unix[_-]?ts|epoch|created[_-]?at|updated[_-]?at|expires[_-]?at|ts)\s{0,8}(?:['"]\s{0,4})?[:=]\s{0,8}(?:['"]\s{0,4})?$"""
)
_CODE_NUMERIC_CONSTANTS = frozenset(
    {
        "4294967296",  # 2**32
        "4294967295",  # 2**32 - 1
        "2147483647",  # 2**31 - 1
        "2147483648",  # 2**31
        "2654435761",  # Knuth 32-bit multiplicative hash constant
        "2654435769",  # Golden ratio 32-bit hash constant
    }
)
_PHONE_LABEL_PREFIX_RE = re.compile(
    r"""(?i)\b(?:phone|tel|telephone|mobile|cell|fax|contact)\w{0,16}\s{0,6}[:=]\s{0,6}['"]?$"""
)
_MATH_OP_PREFIX_RE = re.compile(r"[/*%^+\-<>|&]\s*$")
_MATH_OP_SUFFIX_RE = re.compile(r"^\s*[/*%^+\-<>|&]")


def _passes_luhn(digits: str) -> bool:
    """Return True iff the digit sequence satisfies the Luhn checksum."""
    cleaned = [int(ch) for ch in digits if ch.isdigit()]
    if len(cleaned) < 13:
        return False
    total = 0
    for idx, digit in enumerate(reversed(cleaned)):
        if idx % 2 == 1:
            doubled = digit * 2
            total += doubled - 9 if doubled > 9 else doubled
        else:
            total += digit
    return total % 10 == 0


def _is_correlation_id_context(text: str, match: re.Match[str]) -> bool:
    """Return True when an API_KEY_HEX match is an ID or digest/hash field value."""
    prefix = text[max(0, match.start() - 48) : match.start()]
    return bool(_CORRELATION_ID_PREFIX_RE.search(prefix) or _HASH_SCHEME_PREFIX_RE.search(prefix))


def _is_unix_timestamp_false_positive(text: str, match: re.Match[str]) -> bool:
    """Return True when a PHONE_US match is actually an unformatted Unix timestamp."""
    token = match.group(0)
    if not (token.isdigit() and len(token) == 10):
        return False
    if token[0] in {"0", "1"}:
        return True
    prefix = text[max(0, match.start() - 32) : match.start()]
    if _TIMESTAMP_PREFIX_RE.search(prefix):
        return True
    val = int(token)
    return 1_000_000_000 <= val <= 2_999_999_999


def _is_code_numeric_constant_false_positive(text: str, match: re.Match[str]) -> bool:
    """Return True when a bare 10-digit PHONE_US match is a math/hash constant in code."""
    token = match.group(0)
    if not (token.isdigit() and len(token) == 10):
        return False
    prefix = text[max(0, match.start() - 32) : match.start()]
    if _PHONE_LABEL_PREFIX_RE.search(prefix):
        return False
    if token in _CODE_NUMERIC_CONSTANTS:
        return True
    suffix = text[match.end() : match.end() + 8]
    return bool(_MATH_OP_PREFIX_RE.search(prefix) or _MATH_OP_SUFFIX_RE.search(suffix))


def _should_skip_match(
    pii_type: str,
    text: str,
    match: re.Match[str],
    data_uri_spans: list[tuple[int, int]],
) -> bool:
    if (
        data_uri_spans
        and pii_type in _DATA_URI_EXEMPT_PII_TYPES
        and _inside_any_span(match.start(), match.end(), data_uri_spans)
    ):
        return True
    if pii_type == "CREDIT_CARD" and not _passes_luhn(match.group(0)):
        return True
    if pii_type == "PHONE_US" and (
        _is_unix_timestamp_false_positive(text, match)
        or _is_code_numeric_constant_false_positive(text, match)
    ):
        return True
    if pii_type == "API_KEY_B64" and (
        _is_source_file_path_match(text, match) or _is_correlation_id_context(text, match)
    ):
        return True
    return pii_type == "API_KEY_HEX" and _is_correlation_id_context(text, match)


def detect_pii(text: str) -> list[PiiMatch]:
    """Return all PII matches found in *text*, ordered by position."""
    if not text:
        return []
    data_uri_spans = [(m.start(), m.end()) for m in _DATA_URI_RE.finditer(text)]
    matches: list[PiiMatch] = []
    for pii_type, pattern, placeholder in _PATTERNS:
        for m in pattern.finditer(text):
            if _should_skip_match(pii_type, text, m, data_uri_spans):
                continue
            matches.append(
                PiiMatch(
                    pii_type=pii_type,
                    start=m.start(),
                    end=m.end(),
                    placeholder=placeholder,
                )
            )
    # Sort by start position, longest match wins on overlap
    matches.sort(key=lambda m: (m.start, -(m.end - m.start)))
    return _deduplicate_matches(matches)


def _deduplicate_matches(matches: list[PiiMatch]) -> list[PiiMatch]:
    """Remove overlapping matches — keep the first (highest priority by pattern order)."""
    result: list[PiiMatch] = []
    last_end = -1
    for match in matches:
        if match.start >= last_end:
            result.append(match)
            last_end = match.end
    return result


def redact_pii(text: str) -> tuple[str, list[PiiMatch]]:
    """Replace all PII in *text* with safe placeholders.

    Returns:
        (redacted_text, list_of_matches)
    """
    matches = detect_pii(text)
    if not matches:
        return text, []
    parts: list[str] = []
    cursor = 0
    for match in matches:
        parts.append(text[cursor:match.start])
        parts.append(match.placeholder)
        cursor = match.end
    parts.append(text[cursor:])
    return "".join(parts), matches


def has_pii(text: str) -> bool:
    """Quick check — True if any PII pattern matches in *text*."""
    return bool(detect_pii(text))


def scan_dict_for_pii(data: dict[str, Any], *, max_depth: int = 3) -> list[tuple[str, str]]:
    """Walk a dict and return (field_path, pii_type) for every PII hit.

    Used for scanning event envelope payloads before routing.
    """
    results: list[tuple[str, str]] = []
    _walk_dict(data, "", max_depth, results)
    return results


def _walk_dict(
    obj: Any,
    path: str,
    depth: int,
    results: list[tuple[str, str]],
) -> None:
    if depth <= 0:
        return
    if isinstance(obj, dict):
        for key, value in obj.items():
            child_path = f"{path}.{key}" if path else key
            _walk_dict(value, child_path, depth - 1, results)
    elif isinstance(obj, (list, tuple)):
        for i, item in enumerate(obj):
            _walk_dict(item, f"{path}[{i}]", depth - 1, results)
    elif isinstance(obj, str):
        for match in detect_pii(obj):
            results.append((path, match.pii_type))


def safe_context_json_redact(context: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of *context* with forbidden fields removed and remaining PII redacted.

    This is the 2026 standard pattern for safe LLM context forwarding:
    1. Strip fields that should never reach the LLM (prompt, source_code, chain_trace)
    2. Redact any PII remaining in allowed fields
    """
    redacted = _redact_context_value(context, depth=0, seen=set())
    return redacted if isinstance(redacted, dict) else {}


def _redact_context_value(value: Any, *, depth: int, seen: set[int]) -> Any:
    if isinstance(value, str):
        redacted, _ = redact_pii(value)
        return redacted
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if depth >= _MAX_CONTEXT_REDACTION_DEPTH:
        return "[REDACTED-DEPTH-LIMIT]"

    if isinstance(value, dict):
        object_id = id(value)
        if object_id in seen:
            return "[REDACTED-CYCLE]"
        seen.add(object_id)
        try:
            return {
                str(key): _redact_context_value(item, depth=depth + 1, seen=seen)
                for key, item in value.items()
                if str(key) not in _FORBIDDEN_FORWARD_FIELDS
            }
        finally:
            seen.remove(object_id)

    if isinstance(value, (list, tuple)):
        object_id = id(value)
        if object_id in seen:
            return "[REDACTED-CYCLE]"
        seen.add(object_id)
        try:
            return [
                _redact_context_value(item, depth=depth + 1, seen=seen)
                for item in value
            ]
        finally:
            seen.remove(object_id)

    return _redact_context_value(str(value), depth=depth + 1, seen=seen)
