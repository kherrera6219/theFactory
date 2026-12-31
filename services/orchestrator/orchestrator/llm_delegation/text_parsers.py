"""Core text sanitizers, JSON/code extraction helpers, and LogicNode parsers."""

from __future__ import annotations

import json
import re
from typing import Any

JSON_OBJECT_PATTERN = re.compile(r"\{.*\}", re.DOTALL)
_CONTROL_CHAR_PATTERN = re.compile(r"[\u0000-\u001F\u007F]")
_LANGUAGE_PATTERN = re.compile(r"^[a-z0-9#+-]{1,32}$")
_ROUTING_VERSION_PATTERN = re.compile(r"^[a-z0-9._-]{1,32}$")
_EMAIL_PATTERN = re.compile(
    r"(?<![\w.+-])[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63})*\.[A-Za-z]{2,24}"
)
_SECRET_LIKE_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_-])(sk-[A-Za-z0-9_-]{8,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})"
)

# Hard cap on the string length fed to the redaction regexes. Inputs are
# uncontrolled (LLM output, mission context) and the email pattern can backtrack
# super-linearly, so we bound the scan length before any regex runs (ReDoS guard).
_MAX_CLEAN_INPUT_CHARS = 120_000

# Everything _CONTROL_CHAR_PATTERN covers except tab, newline and carriage
# return. Built from ranges rather than written as a literal class so the source
# of this file never contains a control character itself.
_CODE_CONTROL_CHARS = "".join(
    chr(code) for code in list(range(0x00, 0x20)) + [0x7F] if code not in (0x09, 0x0A, 0x0D)
)
_CODE_CONTROL_CHAR_PATTERN = re.compile(f"[{re.escape(_CODE_CONTROL_CHARS)}]")

_FENCED_BLOCK_RE = re.compile(r"```[A-Za-z0-9_+-]*\r?\n([\s\S]*?)```")
_JSON_CONTENT_FIELD_RE = re.compile(
    r'"(?:content|code|generated_code)"\s*:\s*"((?:\\.|[^"\\])*)"'
)
_LOOSE_JSON_CONTENT_FIELD_RE = re.compile(
    r'"(?:content|generated_code|code)"\s*:\s*"([\s\S]+?)"\s*(?:,\s*"(?:filename|path|language|description|dependencies|usage_example|files)"|\s*\})',
)
_JSON_UNESCAPE_MAP = {
    "n": "\n",
    "r": "\r",
    "t": "\t",
    '"': '"',
    "\\": "\\",
}
_JSON_UNESCAPE_RE = re.compile(r'\\([nrt"\\])')


def _clean_text(value: Any, *, max_length: int = 160, preserve_newlines: bool = False) -> str:
    text = str(value)[:_MAX_CLEAN_INPUT_CHARS]
    pattern = _CODE_CONTROL_CHAR_PATTERN if preserve_newlines else _CONTROL_CHAR_PATTERN
    text = pattern.sub("" if preserve_newlines else " ", text).strip()
    text = _EMAIL_PATTERN.sub("[redacted-email]", text)
    text = _SECRET_LIKE_PATTERN.sub("[redacted-secret]", text)
    return text[:max_length]


def _clean_prompt_with_truncation_notice(
    value: Any,
    *,
    max_length: int = 64_000,
) -> tuple[str, bool, int]:
    """Sanitize a user prompt while reporting whether length clamping occurred."""
    raw = str(value or "")
    original_chars = len(raw)
    cleaned = _clean_text(raw, max_length=max_length, preserve_newlines=True)
    was_truncated = len(raw.strip()) > max_length or (
        original_chars > _MAX_CLEAN_INPUT_CHARS
    )
    return cleaned, was_truncated, original_chars


def _clean_code(value: Any, *, max_length: int = 10000) -> str:
    """Sanitize a generated *source code* field without destroying its layout.

    ``_clean_text`` collapses every control character to a space. That is right
    for a label and catastrophic for code, because the newline is the statement
    separator. Generated unit tests were stored through it, so every test file
    began ``import inspect import pytest from sum_integers import sum_integers``
    on one line and no generated test could be imported. The mission still
    reported COMPLETE, because a test that cannot load looks much like a test
    that failed on its own merits.

    Tab, newline and carriage return are preserved; every other control
    character is still removed, and the same email/secret redaction and ReDoS
    input cap apply. Per-line trailing whitespace is trimmed so the length cap
    is not spent on padding.
    """
    text = str(value)[:_MAX_CLEAN_INPUT_CHARS]
    text = _CODE_CONTROL_CHAR_PATTERN.sub(" ", text)
    text = _EMAIL_PATTERN.sub("[redacted-email]", text)
    text = _SECRET_LIKE_PATTERN.sub("[redacted-secret]", text)
    normalized = text.replace("\r\n", "\n")
    return "\n".join(line.rstrip() for line in normalized.split("\n")).strip("\n")[:max_length]


def _unescape_loose_json_string(raw: str) -> str:
    return _JSON_UNESCAPE_RE.sub(lambda m: _JSON_UNESCAPE_MAP[m.group(1)], raw)


def _recover_json_content_field(text: str) -> str:
    best = ""
    for match in _JSON_CONTENT_FIELD_RE.finditer(text):
        raw_escaped = match.group(1)
        try:
            unescaped = json.loads(f'"{raw_escaped}"')
        except Exception:  # noqa: BLE001
            unescaped = _unescape_loose_json_string(raw_escaped)
        if len(unescaped) > len(best):
            best = unescaped
    return best


def _recover_loose_json_content_field(text: str) -> str:
    best = ""
    for match in _LOOSE_JSON_CONTENT_FIELD_RE.finditer(text):
        unescaped = _unescape_loose_json_string(match.group(1))
        if len(unescaped) > len(best):
            best = unescaped
    return best


_CODE_RECOVERY_MARKERS = (
    "import ", "export ", "function ", "class ", "const ", "def ", "package ", "<!doctype", "<html",
)


def extract_recovered_file_content(raw_text: str, target_path: str = "") -> str | None:
    """Best-effort recovery of source code from a reply whose JSON wrapper broke.

    Only returns recovered text when it looks substantial (> 100 chars).
    """
    text = str(raw_text or "").strip()
    if len(text) < 100:
        return None
    if len((best_json := _recover_json_content_field(text)).strip()) >= 100:
        return best_json
    if len((best_loose := _recover_loose_json_content_field(text)).strip()) >= 100:
        return best_loose
    if fences := [m.group(1) for m in _FENCED_BLOCK_RE.finditer(text) if len(m.group(1).strip()) >= 100]:
        return max(fences, key=len)
    if not text.lstrip().startswith(("{", "[")) and any(m in text.lower() for m in _CODE_RECOVERY_MARKERS):
        return text
    return None


def _extract_choice_message_text(choices: Any) -> str | None:
    if not isinstance(choices, list):
        return None
    for choice in choices:
        message = choice.get("message") if isinstance(choice, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, str) and content.strip():
            return content.strip()
    return None


def _extract_output_block_texts(output: Any) -> str | None:
    if not isinstance(output, list):
        return None
    chunks = [
        block["text"].strip()
        for item in output
        if isinstance(item, dict) and isinstance(item.get("content"), list)
        for block in item["content"]
        if isinstance(block, dict) and isinstance(block.get("text"), str) and block["text"].strip()
    ]
    return "\n".join(chunks) if chunks else None


def _extract_openai_text(payload: dict[str, Any]) -> str | None:
    output_text = payload.get("output_text")
    if isinstance(output_text, str) and output_text.strip():
        return output_text.strip()
    return _extract_choice_message_text(payload.get("choices")) or _extract_output_block_texts(payload.get("output"))


def _extract_anthropic_text(payload: dict[str, Any]) -> str | None:
    content = payload.get("content")
    if not isinstance(content, list):
        return None
    parts: list[str] = []
    for block in content:
        if not isinstance(block, dict):
            continue
        if block.get("type") != "text":
            continue
        text = block.get("text")
        if isinstance(text, str) and text.strip():
            parts.append(text.strip())
    if not parts:
        return None
    return "\n".join(parts)


def _extract_gemini_text(payload: dict[str, Any]) -> str | None:
    candidates = payload.get("candidates")
    if not isinstance(candidates, list):
        return None
    lines: list[str] = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        content = candidate.get("content")
        if not isinstance(content, dict):
            continue
        parts = content.get("parts")
        if not isinstance(parts, list):
            continue
        for part in parts:
            if not isinstance(part, dict) or part.get("thought"):
                continue
            text = part.get("text")
            if isinstance(text, str) and text.strip():
                lines.append(text.strip())
    if not lines:
        return None
    return "\n".join(lines)


def _advance_json_string(in_string: bool, escaped: bool, char: str) -> tuple[bool, bool]:
    if escaped:
        return True, False
    if char == "\\":
        return True, True
    if char == '"':
        return False, False
    return in_string, False


def _find_balanced_json_objects(text: str) -> list[str]:
    """Return every top-level balanced ``{...}`` span in ``text``, in order,
    honoring string literals and escapes so braces inside quoted values don't
    prematurely close a span.
    """
    spans: list[str] = []
    depth = 0
    in_string = False
    escaped = False
    start = -1
    for index, char in enumerate(text):
        if in_string:
            in_string, escaped = _advance_json_string(in_string, escaped, char)
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            start = index if depth == 0 else start
            depth += 1
        elif char == "}" and depth > 0:
            depth -= 1
            if depth == 0 and start != -1:
                spans.append(text[start : index + 1])
                start = -1
    return spans


def _extract_decision_payload(raw_text: str | None) -> dict[str, Any] | None:
    if not isinstance(raw_text, str) or not raw_text.strip():
        return None
    candidate = raw_text.strip()
    spans = _find_balanced_json_objects(candidate)
    # LLMs typically emit reasoning/preamble (which may itself contain example
    # JSON or braces) before the actual decision object, so the answer is most
    # often the LAST top-level object, not the first. Try from the end,
    # falling back through earlier spans, then the raw text itself.
    candidates = list(reversed(spans)) or [candidate]
    for text_candidate in candidates:
        try:
            parsed = json.loads(text_candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed
    return None


def _normalize_text_list(value: Any, *, limit: int = 5) -> list[str]:
    items: list[str] = []
    if isinstance(value, str) and value.strip():
        items = [_clean_text(value)]
    elif isinstance(value, list):
        items = [_clean_text(item) for item in value if _clean_text(item)]
    return items[:limit]


def _string_list(value: Any, *, limit: int, max_length: int = 1000) -> list[str]:
    if not isinstance(value, list):
        return []
    return [
        cleaned
        for item in value[:limit]
        if (cleaned := _clean_text(item, max_length=max_length, preserve_newlines=True))
    ]


def _normalize_agent_choice(raw_value: Any, *, allowed_ids: set[str], fallback: str) -> str:
    candidate = _clean_text(raw_value, max_length=32).upper()
    return candidate if candidate in allowed_ids else fallback


def _strip_code_fences(value: str) -> str:
    text = value.strip()
    if not text.startswith("```"):
        return text
    lines = text.splitlines()
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines).strip()


def _safe_filename(value: Any, fallback: str) -> str:
    filename = _clean_text(value or fallback, max_length=96)
    filename = filename.replace("\\", "_").replace("/", "_").replace("..", "_").strip()
    return filename or fallback


def _priority(value: Any) -> str:
    priority = _clean_text(value or "MEDIUM", max_length=16).upper()
    if priority not in {"HIGH", "MEDIUM", "LOW"}:
        return "MEDIUM"
    return priority


def _cluster_id(index: int, domain: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", domain.strip().lower()).strip("-")
    return f"cluster-{index:02d}-{slug or 'general'}"


def _logicnode_payload(record: Any) -> dict[str, Any]:
    if not isinstance(record, dict):
        return {}
    nested = record.get("node")
    if isinstance(nested, dict):
        return nested
    return record


def _logicnode_text(value: Any, *keys: str, fallback: str = "") -> str:
    if not isinstance(value, dict):
        return fallback
    for key in keys:
        raw_candidate = value.get(key)
        if raw_candidate is None:
            continue
        candidate = _clean_text(raw_candidate, max_length=120)
        if candidate:
            return candidate
    nested = value.get("payload")
    if isinstance(nested, dict):
        for key in keys:
            raw_candidate = nested.get(key)
            if raw_candidate is None:
                continue
            candidate = _clean_text(raw_candidate, max_length=120)
            if candidate:
                return candidate
    return fallback


def _logicnode_sources(record: Any, payload: dict[str, Any]) -> list[str]:
    sources: list[str] = []
    for container in (record, payload):
        if not isinstance(container, dict):
            continue
        for key in ("node_id", "id", "logicnode_id"):
            raw_candidate = container.get(key)
            if raw_candidate is None:
                continue
            candidate = _clean_text(raw_candidate, max_length=96)
            if candidate and candidate not in sources:
                sources.append(candidate)
    return sources or ["unidentified-logicnode"]


def _logicnode_languages(record: Any, payload: dict[str, Any]) -> list[str]:
    languages: list[str] = []
    for container in (record, payload):
        if not isinstance(container, dict):
            continue
        for key in ("language", "target_language", "requested_target_language", "source_language"):
            raw_candidate = container.get(key)
            if raw_candidate is None:
                continue
            candidate = _clean_text(raw_candidate, max_length=32).lower()
            if candidate and candidate not in languages:
                languages.append(candidate)
    return languages[:6]


def _standard_node_id(index: int, domain: str, concept: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", f"{domain}-{concept}".strip().lower()).strip("-")
    return f"standard-node-{index:02d}-{slug or 'general'}"


def _pod_standard_coverage_verdict(
    *,
    logicnodes: list[dict[str, Any]],
    canonical_logicnodes: list[dict[str, Any]],
    source_code: str | None = None,
) -> dict[str, Any]:
    raw_count = len([node for node in logicnodes if isinstance(node, dict)])
    canonical_count = len(canonical_logicnodes)
    source_line_count = len([line for line in str(source_code or "").splitlines() if line.strip()])
    expected_minimum = max(1, min(20, source_line_count // 25)) if source_line_count else 1
    coverage_thin = canonical_count < expected_minimum or (raw_count > 0 and canonical_count == 0)
    duplicate_ratio = (
        round((max(0, raw_count - canonical_count) / raw_count), 4) if raw_count else 0.0
    )
    findings: list[str] = []
    if coverage_thin:
        findings.append(
            "Canonical LogicNode coverage is thin for the available source and pod evidence."
        )
    if raw_count > 0 and duplicate_ratio >= 0.85:
        findings.append("High duplicate-elimination ratio requires pod-manager review.")
    if not findings:
        findings.append("Canonical LogicNode coverage meets deterministic pod standard checks.")
    return {
        "schema_version": "pod_standard_coverage.v1",
        "raw_logicnode_count": raw_count,
        "canonical_logicnode_count": canonical_count,
        "source_line_count": source_line_count,
        "expected_minimum_canonical_logicnodes": expected_minimum,
        "duplicate_ratio": duplicate_ratio,
        "coverage_thin": coverage_thin,
        "findings": findings,
    }
