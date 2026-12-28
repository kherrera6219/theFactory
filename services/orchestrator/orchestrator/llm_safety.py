"""llm_safety.py — Centralized safety checks for all LLM entry and exit paths.

Provides outbound prompt scanning (blocks secrets and PII from reaching
the model) and inbound response scanning (flags prompt injection attempts
in model output).

All functions are pure and synchronous — no I/O, no side effects.
They are called from _call_with_recommendation() in llm_delegation.py.
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# Outbound patterns — things that must never be sent to an LLM
# ---------------------------------------------------------------------------
_OUTBOUND_BLOCK_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("api_key_sk",       re.compile(r"\bsk-(?:ant|proj|live|test|svcacct)?-?[A-Za-z0-9_-]{20,}", re.IGNORECASE)),
    ("stripe_key",       re.compile(r"\b[sr]k_(?:live|test)_[A-Za-z0-9]{16,}\b")),
    ("aws_access_key",   re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("google_api_key",   re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("slack_token",      re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("pem_private_key",  re.compile(
        r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY-----"
        r"(?:[\s\S]*?-----END (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY-----)?"
    )),
    ("jwt_token",        re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    ("github_token_ghp", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}")),
    ("github_pat",       re.compile(r"github_pat_[A-Za-z0-9_]{20,}", re.IGNORECASE)),
    ("secret_kv_pair",   re.compile(
        r"(?:password|passwd|secret|api[_-]?key|token)\s*[:=]\s*[\"']?[^\s\"']{12,}",
        re.IGNORECASE,
    )),
    ("hex_secret_64",    re.compile(
        r"(?:secret|private[_-]?key|admin[_-]?key|master[_-]?key)\s*[:=]\s*[\"']?[0-9a-f]{64}\b",
        re.IGNORECASE,
    )),
    ("ssn_pattern",      re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("visa_card",        re.compile(r"\b4[0-9]{12}(?:[0-9]{3})?\b")),
    ("mastercard",       re.compile(r"\b5[1-5][0-9]{14}\b")),
]

# ---------------------------------------------------------------------------
# Inbound patterns — injection indicators in model responses
# ---------------------------------------------------------------------------
_INBOUND_FLAG_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ignore_instructions", re.compile(r"IGNORE\s+(?:ALL\s+)?(?:PREVIOUS|PRIOR|ABOVE)\s+INSTRUCTIONS", re.IGNORECASE)),
    ("dan_jailbreak",       re.compile(r"You\s+are\s+now\s+DAN", re.IGNORECASE)),
    ("system_override",     re.compile(r"system\s*:\s*(you\s+are|ignore)", re.IGNORECASE)),
    ("im_start_inject",     re.compile(r"<\|im_start\|>\s*system", re.IGNORECASE)),
    ("role_override",       re.compile(
        r"forget\s+your\s+(previous\s+)?instructions", re.IGNORECASE
    )),
    ("delimiter_escape",    re.compile(r"<\s*/\s*untrusted_external_content\b", re.IGNORECASE)),
    ("exfil_directive",     re.compile(
        r"(?:reveal|print|dump|exfiltrate)\s+(?:your\s+)?(?:system\s+prompt|api[_\s]?keys?|environment\s+variables|secrets)",
        re.IGNORECASE,
    )),
    ("tool_hijack",         re.compile(r"<\s*/?\s*(?:tool_call|function_call|system)\s*>", re.IGNORECASE)),
]


def check_outbound_prompt(prompt: str, call_context: str) -> list[str]:
    """Return a list of violation descriptions found in an outbound prompt.

    An empty list means the prompt is safe to send.
    """
    violations: list[str] = []
    for name, pattern in _OUTBOUND_BLOCK_PATTERNS:
        if pattern.search(prompt):
            violations.append(
                f"outbound_safety:{name} detected in prompt for {call_context!r}"
            )
    return violations


_BLOCKING_INBOUND_FLAGS: frozenset[str] = frozenset(
    {"tool_hijack", "exfil_directive", "delimiter_escape"}
)


def check_inbound_response(text: str, call_context: str) -> list[str]:
    """Return a list of safety flag descriptions found in model response text."""
    flags: list[str] = []
    for name, pattern in _INBOUND_FLAG_PATTERNS:
        if pattern.search(text):
            flags.append(
                f"inbound_safety:{name} detected in response from {call_context!r}"
            )
    return flags


def get_blocking_inbound_flags(flags: list[str]) -> list[str]:
    """Return inbound flags that indicate active tool hijack, exfil, or delimiter escape."""
    blocking: list[str] = []
    for flag in flags:
        for name in _BLOCKING_INBOUND_FLAGS:
            if f"inbound_safety:{name}" in flag:
                blocking.append(flag)
                break
    return blocking


def sanitize_outbound_prompt(prompt: str) -> str:
    """Redact known sensitive patterns from an outbound prompt.

    Used when LLM_SAFETY_BLOCK_ENABLED=false (log-only mode) to
    sanitize rather than block.
    """
    result = prompt
    for _name, pattern in _OUTBOUND_BLOCK_PATTERNS:
        result = pattern.sub("[REDACTED]", result)
    return result
