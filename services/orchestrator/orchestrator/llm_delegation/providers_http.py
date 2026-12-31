"""HTTP transport, retry/backoff, prompt-injection guard, and Rho telemetry helpers."""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import inspect
import logging
import re
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from shared_runtime.prompt_guard import check_prompt
from shared_runtime.redis_stream_consumer import compute_backoff_with_jitter

from .config import (
    _RETRYABLE_HTTP_ERRORS,
    PROMPT_GUARD_BLOCK_ENABLED,
    PROMPT_GUARD_BLOCK_LEVEL,
    current_agent_id,
)

LOGGER = logging.getLogger(__name__)
_MAX_RETRY_AFTER_SECONDS = 60.0
_ORIG_ASYNC_CLIENT = httpx.AsyncClient
_SHARED_HTTP_CLIENT: httpx.AsyncClient | None = None
_SHARED_HTTP_CLIENT_LOOP: asyncio.AbstractEventLoop | None = None


def _get_shared_http_client() -> httpx.AsyncClient:
    """Return a shared pooled AsyncClient bound to the current running event loop."""
    global _SHARED_HTTP_CLIENT, _SHARED_HTTP_CLIENT_LOOP
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if (
        _SHARED_HTTP_CLIENT is None
        or _SHARED_HTTP_CLIENT.is_closed
        or _SHARED_HTTP_CLIENT_LOOP is not loop
    ):
        _SHARED_HTTP_CLIENT = httpx.AsyncClient(
            limits=httpx.Limits(max_connections=100, max_keepalive_connections=30),
        )
        _SHARED_HTTP_CLIENT_LOOP = loop
    return _SHARED_HTTP_CLIENT


async def close_shared_http_client() -> None:
    """Close and clear the shared pooled LLM AsyncClient."""
    global _SHARED_HTTP_CLIENT, _SHARED_HTTP_CLIENT_LOOP
    client = _SHARED_HTTP_CLIENT
    _SHARED_HTTP_CLIENT = None
    _SHARED_HTTP_CLIENT_LOOP = None
    if client is not None and not client.is_closed:
        await client.aclose()


def reset_shared_http_client() -> None:
    """Synchronously reset the shared pooled client reference (for tests)."""
    global _SHARED_HTTP_CLIENT, _SHARED_HTTP_CLIENT_LOOP
    _SHARED_HTTP_CLIENT = None
    _SHARED_HTTP_CLIENT_LOOP = None


# Set when a provider call returned None due to local policy/config (missing
# key, spend cap, terminal mission, safety block) rather than a provider outage.
_LAST_NON_PROVIDER_FAILURE: contextvars.ContextVar[str] = contextvars.ContextVar(
    "llm_last_non_provider_failure", default=""
)

# Ordered severity for prompt-injection risk levels (OWASP LLM01).
_PROMPT_RISK_PRIORITY = {"low": 1, "medium": 2, "high": 3, "critical": 4}

_LOGGABLE_PROVIDERS: dict[str, str] = {
    "anthropic": "anthropic",
    "gemini": "gemini",
    "openai": "openai",
    "chatgpt": "chatgpt",
    "ollama": "ollama",
    "vllm": "vllm",
    "local": "local",
}

# Set when the last Gemini call in this context returned a reply that was cut
# off at the model's output cap. A truncated codegen reply is a request-size
# problem, not a provider outage, so it must not open the circuit breaker
# (five truncated "Dungeon Chomp" replies did, 2026-11-30).
_LAST_REPLY_TRUNCATED: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "llm_last_reply_truncated", default=False
)
_TRUNCATED_FINISH_REASONS = frozenset({"MAX_TOKENS", "CONTINUATION"})

# Set when the last provider call in this context was refused because the
# provider account itself is out of money -- a 429 that no retry can fix.
_LAST_QUOTA_EXHAUSTED: contextvars.ContextVar[str] = contextvars.ContextVar(
    "llm_last_quota_exhausted", default=""
)
# Deliberately narrow: an ordinary per-minute rate limit is also a 429 (and
# Gemini also calls it RESOURCE_EXHAUSTED); only account-level refusals match.
_HARD_QUOTA_MARKERS = (
    "spending cap",
    "spend cap",
    "insufficient_quota",
    "credit balance is too low",
    "billing hard limit",
)
_CODEGEN_MAX_CONTINUATIONS = 2

_PROSE_EXTENSIONS = (".md", ".markdown", ".txt", ".rst", ".tex", ".csv", ".log")
_HASH_COMMENT_EXTENSIONS = (".py", ".sh", ".bash", ".zsh", ".rb", ".yaml", ".yml", ".toml", ".ini")
_REGEX_PRECEDING_CHARS = frozenset("([{,;:=?!&|^~+-*%<>")
_REGEX_PRECEDING_KEYWORDS = frozenset(
    {
        "return", "throw", "case", "in", "of", "typeof", "void",
        "delete", "new", "else", "yield", "await", "do",
    }
)
_BOUNDARY_PREV_CHARS = frozenset(";{}),:")
_IDENT_CHAR_RE = re.compile(r"[A-Za-z0-9_$]")


def _should_skip_escape_repair(path: str) -> bool:
    norm = str(path or "").strip().lower()
    return bool(norm) and norm.endswith(_PROSE_EXTENSIONS)


def _is_js_regex_start(prev_nonspace: str, prev_word: str) -> bool:
    if not prev_nonspace:
        return True
    if prev_nonspace in _REGEX_PRECEDING_CHARS:
        return True
    return prev_word in _REGEX_PRECEDING_KEYWORDS


def _consume_quoted(text: str, start: int, quote: str) -> int:
    """Advance past a single-, double-, or backtick-quoted literal starting at *start*."""
    n = len(text)
    i = start + 1
    while i < n:
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == quote:
            return i + 1
        i += 1
    return n


def _consume_regex(text: str, start: int) -> int:
    """Advance past a JS/TS regex literal starting at *start*, or return *start* + 1 if unclosed."""
    n = len(text)
    i = start + 1
    in_class = False
    while i < n:
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "\n" or ch == "\r":
            return start + 1
        if ch == "[":
            in_class = True
        elif ch == "]":
            in_class = False
        elif ch == "/" and not in_class:
            i += 1
            while i < n and text[i].isalpha():
                i += 1
            return i
        i += 1
    return start + 1


def _is_escape_at_code_boundary(text: str, i: int, seq_len: int, prev_nonspace: str) -> bool:
    if i == 0 or prev_nonspace in _BOUNDARY_PREV_CHARS:
        return True
    if i > 0 and text[i - 1] in "\n\r\t ":
        return True
    after = text[i + seq_len : i + seq_len + 1]
    return after in {"", " ", "\t", "\n", "\r", "}", "{"}


def _scan_non_code_span(
    text: str, i: int, *, allow_hash_comment: bool, prev_nonspace: str, prev_word: str
) -> int | None:
    ch = text[i]
    nxt = text[i + 1 : i + 2]
    if ch in {"'", '"', "`"}:
        return _consume_quoted(text, i, ch)
    if ch == "/" and nxt == "/":
        nl = text.find("\n", i + 2)
        return len(text) if nl == -1 else nl
    if ch == "/" and nxt == "*":
        end = text.find("*/", i + 2)
        return len(text) if end == -1 else end + 2
    if allow_hash_comment and ch == "#":
        nl = text.find("\n", i + 1)
        return len(text) if nl == -1 else nl
    if ch == "/" and _is_js_regex_start(prev_nonspace, prev_word):
        return _consume_regex(text, i)
    return None


def _repair_leaked_literal_escapes_in_code(code: str, *, path: str = "") -> str:
    """Repair literal ``\\n`` / ``\\r\\n`` leaked outside strings, regexes, and comments.

    Leaves string literals (``"a\\n"``, ``'a\\n'``, ```a\\n` ``), regex literals
    (``/\\n/g``), comments, division expressions, and prose files untouched.
    """
    if not code or "\\n" not in code or _should_skip_escape_repair(path):
        return code
    allow_hash = str(path or "").strip().lower().endswith(_HASH_COMMENT_EXTENSIONS)
    n = len(code)
    out: list[str] = []
    i = 0
    prev_nonspace = ""
    prev_word = ""
    while i < n:
        span_end = _scan_non_code_span(
            code, i, allow_hash_comment=allow_hash, prev_nonspace=prev_nonspace, prev_word=prev_word
        )
        if span_end is not None:
            out.append(code[i:span_end])
            prev_nonspace = code[span_end - 1]
            prev_word = ""
            i = span_end
            continue
        if code[i : i + 4] == "\\r\\n" and _is_escape_at_code_boundary(code, i, 4, prev_nonspace):
            out.append("\n")
            i += 4
            prev_nonspace = "\n"
            prev_word = ""
            continue
        if code[i : i + 2] == "\\n" and _is_escape_at_code_boundary(code, i, 2, prev_nonspace):
            out.append("\n")
            i += 2
            prev_nonspace = "\n"
            prev_word = ""
            continue
        ch = code[i]
        out.append(ch)
        if _IDENT_CHAR_RE.match(ch):
            prev_word = f"{prev_word}{ch}" if prev_nonspace and _IDENT_CHAR_RE.match(prev_nonspace) else ch
        elif not ch.isspace():
            prev_word = ""
        if not ch.isspace() or ch == "\n":
            prev_nonspace = ch
        i += 1
    return "".join(out)


def _repair_leaked_escapes_in_payload(parsed: dict[str, Any]) -> None:
    """Repair leaked literal ``\\n`` in decoded codegen payload source fields."""
    top_path = str(parsed.get("filename") or parsed.get("path") or "")
    for key in ("generated_code", "code"):
        val = parsed.get(key)
        if isinstance(val, str) and "\\n" in val:
            parsed[key] = _repair_leaked_literal_escapes_in_code(val, path=top_path)
    files = parsed.get("files")
    if isinstance(files, list):
        for entry in files:
            if not isinstance(entry, dict):
                continue
            content = entry.get("content")
            if isinstance(content, str) and "\\n" in content:
                entry_path = str(entry.get("path") or entry.get("filename") or "")
                entry["content"] = _repair_leaked_literal_escapes_in_code(content, path=entry_path)


def _providers_mod() -> Any:
    from . import providers as mod

    return mod


def _safe_provider_log_name(provider: str) -> str:
    """Map provider names to static log-safe literals (CodeQL clear-text guard)."""
    return _LOGGABLE_PROVIDERS.get(str(provider or "").strip().lower(), "unknown")


def check_user_input(text: str, call_context: str) -> bool:
    """OWASP LLM01 — scan a *user-supplied* fragment for prompt injection.

    Returns True when the fragment is safe to embed in an outbound prompt, and
    False when it should be blocked. Apply this to untrusted free-text
    (mission/operator description, file content, chat messages) BEFORE it is
    interpolated into a prompt — never to system-authored prompt scaffolding,
    which legitimately contains agent IDs and instruction phrasing.

    Blocking is governed by ``PROMPT_GUARD_BLOCK_ENABLED`` and
    ``PROMPT_GUARD_BLOCK_LEVEL``; below the threshold the hit is logged only.
    """
    if not text:
        return True
    result = check_prompt(text)
    if not result.is_suspicious:
        return True
    LOGGER.warning("prompt injection detected [%s]: %s", call_context, result.summary)
    prov = _providers_mod()
    block_enabled = bool(getattr(prov, "PROMPT_GUARD_BLOCK_ENABLED", PROMPT_GUARD_BLOCK_ENABLED))
    block_level = str(getattr(prov, "PROMPT_GUARD_BLOCK_LEVEL", PROMPT_GUARD_BLOCK_LEVEL))
    block_threshold = _PROMPT_RISK_PRIORITY.get(block_level, 3)
    detected = _PROMPT_RISK_PRIORITY.get(result.risk_level, 0)
    return not (block_enabled and detected >= block_threshold)


def _retry_delay_for_response(response: httpx.Response, default_delay: float) -> float:
    retry_after = response.headers.get("Retry-After")
    if retry_after is None:
        return min(_MAX_RETRY_AFTER_SECONDS, max(0.0, float(default_delay)))
    raw = str(retry_after).strip()
    parsed_delay: float | None = None
    try:
        parsed_delay = float(raw)
    except ValueError:
        with contextlib.suppress(TypeError, ValueError, OverflowError):
            dt = parsedate_to_datetime(raw)
            if dt is not None:
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=UTC)
                parsed_delay = max(0.0, (dt - datetime.now(UTC)).total_seconds())
    if parsed_delay is None:
        return min(_MAX_RETRY_AFTER_SECONDS, max(0.0, float(default_delay)))
    return min(_MAX_RETRY_AFTER_SECONDS, max(float(default_delay), parsed_delay))


async def _send_rho_traffic_control(
    *,
    rate_limit_action: str,
    agent_target: str,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Emit a Protocol Rho traffic-control telemetry message (PBLA-04).

    Fire-and-forget. The transport layer has no ``settings`` in scope, so bus
    config is resolved via ``load_settings()`` — only reached on a real
    rate-limit event, which is rare and already gated behind backoff. Stamps the
    PBLA discriminator (``protocol_bus_emissions``) so a future EDCP Rho consumer
    can filter this shadow telemetry, and lets the producer mint a fresh
    correlation_id so distinct rate-limit events are each recorded, not deduped.
    """
    from ..broker_throttle import record_rho_throttle  # noqa: PLC0415
    from ..protocol_bus_emissions import (  # noqa: PLC0415
        EMISSION_KEY,
        PBLA_TRAFFIC_TELEMETRY,
    )
    from ..protocol_bus_producer import send_rho_control  # noqa: PLC0415
    from ..settings import load_settings  # noqa: PLC0415

    try:
        record_rho_throttle(
            rate_limit_action=rate_limit_action,
            agent_target=agent_target,
            metadata=metadata,
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug(
            "Broker throttle telemetry recording failed (non-blocking): target=%s err=%s",
            agent_target,
            exc,
        )

    try:
        await asyncio.to_thread(
            send_rho_control,
            settings=load_settings(),
            sender="AGENT-03-BROKER",
            recipient="broadcast",
            token_budget=0,
            rate_limit_action=rate_limit_action,
            agent_target=agent_target,
            metadata={
                EMISSION_KEY: PBLA_TRAFFIC_TELEMETRY,
                **(metadata or {}),
            },
        )
    except Exception:
        LOGGER.warning(
            "Rho traffic-control dispatch failed (non-blocking): target=%s",
            agent_target,
        )


def _hard_quota_reason(response: Any) -> str:
    """The provider's message when a 429 means the account is out of quota, else ''."""
    try:
        text = str(response.text or "")
    except Exception:  # noqa: BLE001 - a body we cannot read is not a quota signal
        return ""
    lowered = text.lower()
    if not any(marker in lowered for marker in _HARD_QUOTA_MARKERS):
        return ""
    with contextlib.suppress(ValueError, AttributeError, TypeError):
        body = response.json()
        error = body.get("error") if isinstance(body, dict) else None
        message = error.get("message") if isinstance(error, dict) else None
        if message:
            return str(message).strip()[:300]
    return text.strip()[:300]


def _timeout_for_call(call_context: str, provider_timeout: float) -> float:
    """Provider timeout, or the longer codegen timeout for code-generation calls."""
    if "codegen" in str(call_context or "").lower():
        from .config import LLM_CODEGEN_TIMEOUT_SECONDS

        return max(float(provider_timeout), float(LLM_CODEGEN_TIMEOUT_SECONDS))
    return float(provider_timeout)


def _accepts_kwarg(func: Any, name: str) -> bool:
    try:
        sig = inspect.signature(func)
    except (TypeError, ValueError):
        return False
    return any(
        param.name == name or param.kind == inspect.Parameter.VAR_KEYWORD
        for param in sig.parameters.values()
    )


async def _post_attempts(
    client: Any,
    *,
    url: str,
    json_payload: dict[str, Any],
    headers: dict[str, str],
    timeout: float,
    call_context: str,
    params: dict[str, str] | None,
    pass_timeout: bool,
) -> httpx.Response | None:
    prov = _providers_mod()
    pkg = prov._pkg()
    max_retries = pkg._LLM_MAX_RETRIES
    base_delay = pkg._LLM_RETRY_BASE_SECONDS
    for attempt in range(1, max_retries + 1):
        jittered_delay = compute_backoff_with_jitter(attempt - 1, base=base_delay, cap=30.0)
        try:
            post_kwargs: dict[str, Any] = {
                "json": json_payload,
                "headers": headers,
                "params": params,
            }
            if pass_timeout:
                post_kwargs["timeout"] = timeout
            response: httpx.Response = await client.post(url, **post_kwargs)
            if response.status_code == 429 and (quota_reason := _hard_quota_reason(response)):
                LOGGER.warning(
                    "%s refused: provider account quota exhausted (%s); not retrying",
                    call_context,
                    quota_reason,
                )
                _LAST_QUOTA_EXHAUSTED.set(quota_reason)
                return response
            if response.status_code == 429 or response.status_code >= 500:
                if response.status_code == 429:
                    await prov._send_rho_traffic_control(
                        rate_limit_action="retry_backoff",
                        agent_target=current_agent_id.get() or "unknown",
                        metadata={
                            "call_context": call_context,
                            "status_code": response.status_code,
                            "attempt": attempt,
                        },
                    )
                if attempt < max_retries:
                    retry_delay = _retry_delay_for_response(response, jittered_delay)
                    LOGGER.warning(
                        "%s attempt %d/%d returned %s — retrying in %.1fs",
                        call_context,
                        attempt,
                        max_retries,
                        response.status_code,
                        retry_delay,
                    )
                    await pkg.asyncio.sleep(retry_delay)
                    continue
            return response
        except _RETRYABLE_HTTP_ERRORS as exc:
            error_label = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
            if isinstance(exc, pkg.httpx.ReadTimeout):
                LOGGER.warning(
                    "%s timed out after %.0fs waiting for the response (%s); "
                    "not retrying an identical request",
                    call_context,
                    timeout,
                    error_label,
                )
                return None
            if attempt < max_retries:
                LOGGER.warning(
                    "%s attempt %d/%d network error (%s) — retrying in %.1fs",
                    call_context,
                    attempt,
                    max_retries,
                    error_label,
                    jittered_delay,
                )
                await pkg.asyncio.sleep(jittered_delay)
            else:
                LOGGER.warning(
                    "%s all %d attempts failed: %s", call_context, max_retries, error_label
                )
    return None


async def _post_with_retry(
    url: str,
    *,
    json_payload: dict[str, Any],
    headers: dict[str, str],
    timeout: float,
    call_context: str,
    params: dict[str, str] | None = None,
) -> httpx.Response | None:
    """POST *url* with exponential-backoff retry on transient failures using a pooled client."""
    prov = _providers_mod()
    pkg = prov._pkg()
    if pkg.httpx.AsyncClient is _ORIG_ASYNC_CLIENT:
        return await _post_attempts(
            _get_shared_http_client(),
            url=url,
            json_payload=json_payload,
            headers=headers,
            timeout=timeout,
            call_context=call_context,
            params=params,
            pass_timeout=True,
        )
    async with pkg.httpx.AsyncClient(timeout=timeout) as client:
        return await _post_attempts(
            client,
            url=url,
            json_payload=json_payload,
            headers=headers,
            timeout=timeout,
            call_context=call_context,
            params=params,
            pass_timeout=False,
        )
