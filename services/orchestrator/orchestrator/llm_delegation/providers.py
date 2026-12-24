from __future__ import annotations

import asyncio
import contextlib
import contextvars
import hashlib
import importlib
import inspect
import logging
import os
import re
import time
import uuid
from typing import Any

import httpx

from shared_runtime.pii_guard import redact_pii
from shared_runtime.prompt_guard import check_prompt

from .agents import _system_prompt_for_agent
from .config import (
    _GEMINI_THINKING_LEVEL,
    _RETRYABLE_HTTP_ERRORS,
    ANTHROPIC_BASE_URL,
    ANTHROPIC_TIMEOUT_SECONDS,
    ANTHROPIC_VERSION,
    GEMINI_BASE_URL,
    GEMINI_EXPLICIT_CACHE_ENABLED,
    GEMINI_EXPLICIT_CACHE_MIN_CHARS,
    GEMINI_EXPLICIT_CACHE_TTL_SECONDS,
    GEMINI_TIMEOUT_SECONDS,
    LLM_SAFETY_BLOCK_ENABLED,
    OLLAMA_BASE_URL,
    OLLAMA_TIMEOUT_SECONDS,
    OPENAI_BASE_URL,
    OPENAI_TIMEOUT_SECONDS,
    PROMPT_GUARD_BLOCK_ENABLED,
    PROMPT_GUARD_BLOCK_LEVEL,
    _record_usage_event,
    current_agent_id,
    current_mission_id,
    current_settings,
)
from .health import (
    _record_provider_health,
    is_circuit_open,
    record_failure,
    record_quota_exhausted,
    record_success,
)
from .text import (
    _extract_anthropic_text,
    _extract_decision_payload,
    _extract_gemini_text,
    _extract_openai_text,
    extract_recovered_file_content,
)

LOGGER = logging.getLogger(__name__)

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
    block_threshold = _PROMPT_RISK_PRIORITY.get(PROMPT_GUARD_BLOCK_LEVEL, 3)
    detected = _PROMPT_RISK_PRIORITY.get(result.risk_level, 0)
    return not (PROMPT_GUARD_BLOCK_ENABLED and detected >= block_threshold)


def _pkg() -> Any:
    """Return the public ``llm_delegation`` package module.

    Transport helpers resolve a handful of mutable symbols (API keys, retry
    constants, ``httpx``/``asyncio``, and the provider call functions) through
    this accessor so that tests which ``monkeypatch.setattr`` them on the
    package namespace continue to affect the live call sites after the
    monolith was split into this package (issue #186).
    """
    return importlib.import_module(__package__)

def _retry_delay_for_response(response: httpx.Response, default_delay: float) -> float:
    retry_after = response.headers.get("Retry-After")
    if retry_after is None:
        return default_delay
    try:
        parsed_delay = float(retry_after)
    except ValueError:
        return default_delay
    return max(default_delay, parsed_delay)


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
    import asyncio  # noqa: PLC0415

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
    except Exception:  # noqa: BLE001
        pass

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
_CODEGEN_MAX_CONTINUATIONS = 2


def _gemini_raw_text(body: dict[str, Any]) -> tuple[str, str | None]:
    """Concatenated text of the first candidate (unstripped) and its finish reason."""
    candidates = body.get("candidates") if isinstance(body, dict) else None
    if not isinstance(candidates, list) or not candidates or not isinstance(candidates[0], dict):
        return "", None
    candidate = candidates[0]
    parts = (candidate.get("content") or {}).get("parts") if isinstance(candidate.get("content"), dict) else None
    text = "".join(
        str(part.get("text") or "")
        for part in (parts or [])
        if isinstance(part, dict) and not part.get("thought")
    )
    return text, candidate.get("finishReason")


def _timeout_for_call(call_context: str, provider_timeout: float) -> float:
    """Provider timeout, or the longer codegen timeout for code-generation calls."""
    if "codegen" in str(call_context or "").lower():
        from .config import LLM_CODEGEN_TIMEOUT_SECONDS

        return max(float(provider_timeout), float(LLM_CODEGEN_TIMEOUT_SECONDS))
    return float(provider_timeout)


async def _post_with_retry(
    url: str,
    *,
    json_payload: dict[str, Any],
    headers: dict[str, str],
    timeout: float,
    call_context: str,
    params: dict[str, str] | None = None,
) -> httpx.Response | None:
    """POST *url* with exponential-backoff retry on transient failures.

    Returns the response on success (any status code), or ``None`` after all
    retry attempts are exhausted.  The caller is responsible for checking the
    status code and treating non-2xx as an error.
    """
    pkg = _pkg()
    max_retries = pkg._LLM_MAX_RETRIES
    delay = pkg._LLM_RETRY_BASE_SECONDS
    for attempt in range(1, max_retries + 1):
        try:
            async with pkg.httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(url, json=json_payload, headers=headers, params=params)
            if response.status_code == 429 and (quota_reason := _hard_quota_reason(response)):
                # The account is out of money: no retry can succeed.
                LOGGER.warning(
                    "%s refused: provider account quota exhausted (%s); not retrying",
                    call_context,
                    quota_reason,
                )
                _LAST_QUOTA_EXHAUSTED.set(quota_reason)
                return response
            # Retry on 429 and 5xx responses only.
            if response.status_code == 429 or response.status_code >= 500:
                if response.status_code == 429:
                    # PBLA-04: a 429 is the canonical traffic-control signal —
                    # emit it on the Rho lane (fire-and-forget telemetry).
                    await _send_rho_traffic_control(
                        rate_limit_action="retry_backoff",
                        agent_target=current_agent_id.get() or "unknown",
                        metadata={
                            "call_context": call_context,
                            "status_code": response.status_code,
                            "attempt": attempt,
                        },
                    )
                if attempt < max_retries:
                    retry_delay = _retry_delay_for_response(response, delay)
                    LOGGER.warning(
                        "%s attempt %d/%d returned %s — retrying in %.1fs",
                        call_context,
                        attempt,
                        max_retries,
                        response.status_code,
                        retry_delay,
                    )
                    await pkg.asyncio.sleep(retry_delay)
                    delay *= 2
                    continue
            return response
        except _RETRYABLE_HTTP_ERRORS as exc:
            # str() of an httpx timeout is empty, which logged "network error ()"
            # and hid that every attempt was a timeout. Always name the type.
            error_label = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
            if isinstance(exc, pkg.httpx.ReadTimeout):
                # The provider accepted the request but did not finish within
                # the timeout. Re-sending the identical request takes just as
                # long, so retrying only multiplies the wait (12 x 180 s on
                # 2026-11-23). Connect/pool timeouts are still retried.
                LOGGER.warning(
                    "%s timed out after %.0fs waiting for the response (%s); not retrying "
                    "an identical request",
                    call_context,
                    timeout,
                    error_label,
                )
                return None
            if attempt < max_retries:
                LOGGER.warning(
                    "%s attempt %d/%d network error (%s) — retrying in %.1fs",
                    call_context, attempt, max_retries, error_label, delay,
                )
                await pkg.asyncio.sleep(delay)
                delay *= 2
            else:
                LOGGER.warning(
                    "%s all %d attempts failed: %s", call_context, max_retries, error_label
                )
    return None


async def _call_openai(
    model: str,
    prompt: str,
    *,
    call_context: str,
    system_prompt: str | None = None,
) -> dict[str, Any] | None:
    # Per-mission vault keys set by runtime.py from the Mission Control vault take
    # precedence over the process-level .env keys. This is what lets operators
    # manage provider keys entirely from the Settings page (required for the
    # packaged Windows app, where editing .env is not an option). Read the
    # ContextVar directly from .config so it works regardless of package exports.
    from .config import current_vault_secrets
    vault_map = current_vault_secrets.get() or {}
    openai_api_key = vault_map.get("openai_api_key") or _pkg().OPENAI_API_KEY
    if not openai_api_key:
        return None
    messages: list[dict[str, Any]] = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    
    # Regex to find: data:<mime>;base64,<data>
    pattern = re.compile(r"data:((?:image|application)/[a-zA-Z0-9.+-]+);base64,([a-zA-Z0-9+/=\s]+)")
    last_idx = 0
    openai_parts = []
    has_media = False

    for match in pattern.finditer(prompt):
        start, end = match.span()
        text_before = prompt[last_idx:start].strip()
        if text_before:
            openai_parts.append({"type": "text", "text": text_before})

        mime_type = match.group(1)
        base64_data = re.sub(r"\s+", "", match.group(2))

        if mime_type.startswith("image/"):
            openai_parts.append({
                "type": "image_url",
                "image_url": {
                    "url": f"data:{mime_type};base64,{base64_data}"
                }
            })
            has_media = True
        else:
            openai_parts.append({
                "type": "text",
                "text": f"\n[Attached file: {mime_type}]\n"
            })
        last_idx = end

    text_after = prompt[last_idx:].strip()
    if text_after:
        openai_parts.append({"type": "text", "text": text_after})

    if has_media:
        messages.append({"role": "user", "content": openai_parts})
    else:
        messages.append({"role": "user", "content": prompt})

    payload = {
        "model": model,
        "input": messages,
        "reasoning": {"effort": "high"},
    }
    headers = {"Authorization": f"Bearer {openai_api_key}"}
    response = await _pkg()._post_with_retry(
        f"{OPENAI_BASE_URL}/responses",
        json_payload=payload,
        headers=headers,
        timeout=_timeout_for_call(call_context, OPENAI_TIMEOUT_SECONDS),
        call_context=f"{call_context} openai",
    )
    if response is None:
        return None
    if response.status_code >= 400:
        LOGGER.warning("%s openai status=%s", call_context, response.status_code)
        return None
    try:
        body = response.json()
    except ValueError:
        return None
    text = _extract_openai_text(body)
    parsed = _extract_decision_payload(text)
    if isinstance(parsed, dict):
        usage = body.get("usage") or {}
        parsed["__input_tokens__"] = int(
            usage.get("input_tokens", 0) or usage.get("prompt_tokens", 0) or 0
        )
        parsed["__output_tokens__"] = int(
            usage.get("output_tokens", 0) or usage.get("completion_tokens", 0) or 0
        )
        input_details = usage.get("input_tokens_details") or usage.get("prompt_tokens_details") or {}
        if isinstance(input_details, dict):
            parsed["__cached_input_tokens__"] = int(input_details.get("cached_tokens", 0) or 0)
    return parsed


async def _call_ollama(
    model: str,
    prompt: str,
    *,
    call_context: str,
    system_prompt: str | None = None,
) -> dict[str, Any] | None:
    """Call a local Ollama or OpenAI-compatible local model instance."""
    messages: list[dict[str, Any]] = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": prompt})

    payload = {
        "model": model,
        "messages": messages,
        "stream": False,
    }
    pkg = _pkg()
    # Try Ollama native /api/chat first
    response = await pkg._post_with_retry(
        f"{OLLAMA_BASE_URL}/api/chat",
        json_payload=payload,
        headers={"Content-Type": "application/json"},
        timeout=OLLAMA_TIMEOUT_SECONDS,
        call_context=f"{call_context} ollama",
    )
    raw_text = ""
    prompt_tokens = 0
    completion_tokens = 0

    if response is not None and response.status_code == 200:
        try:
            body = response.json()
            raw_text = body.get("message", {}).get("content", "")
            prompt_tokens = int(body.get("prompt_eval_count", 0) or 0)
            completion_tokens = int(body.get("eval_count", 0) or 0)
        except ValueError:
            return None
    else:
        # Fallback to OpenAI-compatible /v1/chat/completions (e.g. vLLM or Ollama v1 route)
        response_v1 = await pkg._post_with_retry(
            f"{OLLAMA_BASE_URL}/v1/chat/completions",
            json_payload=payload,
            headers={"Content-Type": "application/json"},
            timeout=OLLAMA_TIMEOUT_SECONDS,
            call_context=f"{call_context} ollama-v1",
        )
        if response_v1 is None or response_v1.status_code >= 400:
            LOGGER.warning(
                "%s ollama failed status=%s",
                call_context,
                response_v1.status_code if response_v1 else "timeout",
            )
            return None
        try:
            body = response_v1.json()
            choices = body.get("choices") or []
            if choices and isinstance(choices, list):
                raw_text = choices[0].get("message", {}).get("content", "")
            usage = body.get("usage") or {}
            prompt_tokens = int(usage.get("prompt_tokens", 0) or 0)
            completion_tokens = int(usage.get("completion_tokens", 0) or 0)
        except ValueError:
            return None

    parsed = _extract_decision_payload(raw_text)
    if isinstance(parsed, dict):
        parsed["__input_tokens__"] = prompt_tokens
        parsed["__output_tokens__"] = completion_tokens
        return parsed
    return {
        "raw_response": raw_text,
        "__input_tokens__": prompt_tokens,
        "__output_tokens__": completion_tokens,
    }


async def _call_anthropic(
    model: str,
    prompt: str,
    *,
    call_context: str,
    system_prompt: str | None = None,
    max_tokens: int = 900,
) -> dict[str, Any] | None:
    # Per-mission vault keys set by runtime.py from the Mission Control vault take
    # precedence over the process-level .env keys. This is what lets operators
    # manage provider keys entirely from the Settings page (required for the
    # packaged Windows app, where editing .env is not an option). Read the
    # ContextVar directly from .config so it works regardless of package exports.
    from .config import current_vault_secrets
    vault_map = current_vault_secrets.get() or {}
    anthropic_api_key = vault_map.get("anthropic_api_key") or _pkg().ANTHROPIC_API_KEY
    if not anthropic_api_key:
        return None
    # S4-01: Prompt cache optimization — mark the system prompt and first user
    # turn as ephemeral cache breakpoints for high-frequency CEO/PM calls.
    # The anthropic-beta header enables the prompt-caching feature.
    user_content: list[dict[str, Any]] | str
    if len(prompt) > 1024:
        # Only cache large prompts; small ones don't benefit enough to justify
        # the cache-write token overhead.
        user_content = [{"type": "text", "text": prompt, "cache_control": {"type": "ephemeral"}}]
    else:
        user_content = prompt
    payload: dict[str, Any] = {
        "model": model,
        "max_tokens": max(1, int(max_tokens)),
        "messages": [{"role": "user", "content": user_content}],
    }
    if system_prompt:
        payload["system"] = [
            {"type": "text", "text": system_prompt, "cache_control": {"type": "ephemeral"}}
        ]
    headers = {
        "x-api-key": anthropic_api_key,
        "anthropic-version": ANTHROPIC_VERSION,
        "anthropic-beta": "prompt-caching-2024-07-31",
        "content-type": "application/json",
    }
    response = await _pkg()._post_with_retry(
        f"{ANTHROPIC_BASE_URL}/messages",
        json_payload=payload,
        headers=headers,
        timeout=_timeout_for_call(call_context, ANTHROPIC_TIMEOUT_SECONDS),
        call_context=f"{call_context} anthropic",
    )
    if response is None:
        return None
    if response.status_code >= 400:
        LOGGER.warning("%s anthropic status=%s", call_context, response.status_code)
        return None
    try:
        body = response.json()
    except ValueError:
        return None
    text = _extract_anthropic_text(body)
    parsed = _extract_decision_payload(text)
    if isinstance(parsed, dict):
        usage = body.get("usage") or {}
        parsed["__input_tokens__"] = int(usage.get("input_tokens", 0) or 0)
        parsed["__output_tokens__"] = int(usage.get("output_tokens", 0) or 0)
        parsed["__cached_input_tokens__"] = int(usage.get("cache_read_input_tokens", 0) or 0)
        parsed["__cache_write_tokens__"] = int(usage.get("cache_creation_input_tokens", 0) or 0)
    return parsed


_GEMINI_EXPLICIT_CACHES: dict[tuple[str, str, str], tuple[str, float]] = {}
_GEMINI_EXPLICIT_CACHE_UNSUPPORTED: dict[tuple[str, str], float] = {}
_GEMINI_EXPLICIT_CACHE_UNSUPPORTED_MODELS: set[str] = set()
_GEMINI_CACHE_LOCKS: dict[tuple[str, str, str], asyncio.Lock] = {}
_GEMINI_MAX_EXPLICIT_CACHES = 64


def reset_gemini_explicit_caches() -> None:
    """Clear in-process explicit Gemini context caches (used by tests)."""
    _GEMINI_EXPLICIT_CACHES.clear()
    _GEMINI_EXPLICIT_CACHE_UNSUPPORTED.clear()
    _GEMINI_EXPLICIT_CACHE_UNSUPPORTED_MODELS.clear()
    _GEMINI_CACHE_LOCKS.clear()


async def _get_or_create_gemini_explicit_cache(
    *,
    model: str,
    system_prompt: str,
    prefix_sha: str,
    gemini_api_key: str,
    call_context: str,
) -> str | None:
    """Create or reuse a shared Gemini ``cachedContents`` handle for ``prefix_sha``."""
    key_fingerprint = hashlib.sha256(gemini_api_key.encode("utf-8")).hexdigest()[:8]
    cache_key = (model, prefix_sha, key_fingerprint)
    unsupported_key = (model, prefix_sha)
    now = time.monotonic()

    cached = _GEMINI_EXPLICIT_CACHES.get(cache_key)
    if cached and cached[1] > now:
        return cached[0]
    if model in _GEMINI_EXPLICIT_CACHE_UNSUPPORTED_MODELS:
        return None
    unsupported_until = _GEMINI_EXPLICIT_CACHE_UNSUPPORTED.get(unsupported_key)
    if unsupported_until and unsupported_until > now:
        return None

    lock = _GEMINI_CACHE_LOCKS.setdefault(cache_key, asyncio.Lock())
    async with lock:
        now = time.monotonic()
        cached = _GEMINI_EXPLICIT_CACHES.get(cache_key)
        if cached and cached[1] > now:
            return cached[0]
        if model in _GEMINI_EXPLICIT_CACHE_UNSUPPORTED_MODELS:
            return None
        unsupported_until = _GEMINI_EXPLICIT_CACHE_UNSUPPORTED.get(unsupported_key)
        if unsupported_until and unsupported_until > now:
            return None

        ttl_str = f"{GEMINI_EXPLICIT_CACHE_TTL_SECONDS}s"
        headers = {"content-type": "application/json", "x-goog-api-key": gemini_api_key}
        cache_url = f"{GEMINI_BASE_URL}/cachedContents"
        cache_payload: dict[str, Any] = {
            "model": f"models/{model}",
            "displayName": f"thefactory-{prefix_sha}",
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "ttl": ttl_str,
        }
        resp = await _pkg()._post_with_retry(
            cache_url,
            json_payload=cache_payload,
            headers=headers,
            timeout=min(60.0, GEMINI_TIMEOUT_SECONDS),
            call_context=f"{call_context} gemini cache-create",
        )
        if resp is not None and resp.status_code == 400:
            err_text = ""
            try:
                err_text = resp.text[:400]
            except Exception:  # noqa: BLE001
                err_text = ""
            if "contents" in err_text.lower():
                fallback_payload: dict[str, Any] = {
                    "model": f"models/{model}",
                    "displayName": f"thefactory-{prefix_sha}",
                    "systemInstruction": {
                        "parts": [
                            {
                                "text": (
                                    "Follow all role, architecture, and mission contract "
                                    "instructions in the cached context below."
                                )
                            }
                        ]
                    },
                    "contents": [{"role": "user", "parts": [{"text": system_prompt}]}],
                    "ttl": ttl_str,
                }
                resp = await _pkg()._post_with_retry(
                    cache_url,
                    json_payload=fallback_payload,
                    headers=headers,
                    timeout=min(60.0, GEMINI_TIMEOUT_SECONDS),
                    call_context=f"{call_context} gemini cache-create-contents",
                )
        if resp is None:
            _GEMINI_EXPLICIT_CACHE_UNSUPPORTED[unsupported_key] = time.monotonic() + 1800
            return None
        if resp.status_code >= 400:
            err_body = ""
            try:
                err_body = resp.text[:240]
            except Exception:  # noqa: BLE001
                err_body = "<unreadable body>"
            if "not supported" in err_body.lower():
                _GEMINI_EXPLICIT_CACHE_UNSUPPORTED_MODELS.add(model)
                LOGGER.info(
                    "%s gemini explicit cache not supported for model=%s; using inline systemInstruction for process lifetime",
                    call_context,
                    model,
                )
            else:
                LOGGER.warning(
                    "%s gemini explicit cache failed status=%s model=%s prefix_sha=%s body=%s",
                    call_context,
                    resp.status_code,
                    model,
                    prefix_sha,
                    err_body,
                )
                _GEMINI_EXPLICIT_CACHE_UNSUPPORTED[unsupported_key] = time.monotonic() + 1800
            return None
        try:
            cache_body = resp.json()
        except ValueError:
            _GEMINI_EXPLICIT_CACHE_UNSUPPORTED[unsupported_key] = time.monotonic() + 1800
            return None
        cache_name = str(cache_body.get("name") or "").strip()
        if not cache_name.startswith("cachedContents/"):
            LOGGER.warning(
                "%s gemini explicit cache returned unexpected name=%r model=%s prefix_sha=%s",
                call_context,
                cache_name,
                model,
                prefix_sha,
            )
            _GEMINI_EXPLICIT_CACHE_UNSUPPORTED[unsupported_key] = time.monotonic() + 1800
            return None
        if len(_GEMINI_EXPLICIT_CACHES) >= _GEMINI_MAX_EXPLICIT_CACHES:
            oldest_key = min(_GEMINI_EXPLICIT_CACHES, key=lambda k: _GEMINI_EXPLICIT_CACHES[k][1])
            _GEMINI_EXPLICIT_CACHES.pop(oldest_key, None)
        _GEMINI_EXPLICIT_CACHES[cache_key] = (
            cache_name,
            time.monotonic() + max(60, GEMINI_EXPLICIT_CACHE_TTL_SECONDS - 60),
        )
        LOGGER.info(
            "%s gemini explicit cache created: name=%s model=%s prefix_sha=%s chars=%d usage=%s",
            call_context,
            cache_name,
            model,
            prefix_sha,
            len(system_prompt),
            cache_body.get("usageMetadata"),
        )
        return cache_name


def _extract_gemini_cached_tokens(usage_meta: Any) -> int:
    """Defensively extract cached input token counts across Gemini REST schema variants."""
    if not isinstance(usage_meta, dict):
        return 0
    details = usage_meta.get("cacheTokensDetails")
    detail_sum = 0
    if isinstance(details, list):
        for item in details:
            if isinstance(item, dict):
                detail_sum += int(item.get("tokenCount") or 0)
    return max(
        int(usage_meta.get("cachedContentTokenCount") or 0),
        int(usage_meta.get("totalCachedTokens") or 0),
        detail_sum,
    )


async def _call_gemini(
    model: str,
    prompt: str,
    *,
    call_context: str,
    system_prompt: str | None = None,
) -> dict[str, Any] | None:
    # Per-mission vault keys set by runtime.py from the Mission Control vault take
    # precedence over the process-level .env keys. This is what lets operators
    # manage provider keys entirely from the Settings page (required for the
    # packaged Windows app, where editing .env is not an option). Read the
    # ContextVar directly from .config so it works regardless of package exports.
    from .capabilities import get_model_capabilities
    from .config import current_vault_secrets

    if str(model or "").strip().lower() in {"", "auto", "tiered", "gemini-4-tiered"}:
        model = "gemini-4-neon"
    vault_map = current_vault_secrets.get() or {}
    gemini_api_key = vault_map.get("gemini_api_key") or _pkg().GEMINI_API_KEY
    if not gemini_api_key:
        return None
    # Parse prompt for base64 parts
    pattern = re.compile(r"data:((?:image|application)/[a-zA-Z0-9.+-]+);base64,([a-zA-Z0-9+/=\s]+)")
    last_idx = 0
    gemini_parts = []

    for match in pattern.finditer(prompt):
        start, end = match.span()
        text_before = prompt[last_idx:start].strip()
        if text_before:
            gemini_parts.append({"text": text_before})

        mime_type = match.group(1)
        base64_data = re.sub(r"\s+", "", match.group(2))

        gemini_parts.append({
            "inlineData": {
                "mimeType": mime_type,
                "data": base64_data
            }
        })
        last_idx = end

    text_after = prompt[last_idx:].strip()
    if text_after:
        gemini_parts.append({"text": text_after})

    if not gemini_parts:
        gemini_parts.append({"text": prompt})

    from .config import grounding_allowed

    is_codegen = "codegen" in str(call_context or "").lower()
    grounding_requested = grounding_allowed()
    _prefix_chars = len(system_prompt) if system_prompt else 0
    _prefix_sha = (
        hashlib.sha256(system_prompt.encode("utf-8")).hexdigest()[:12]
        if system_prompt
        else "none"
    )
    explicit_cache_name: str | None = None
    explicit_cache_key: tuple[str, str, str] | None = None
    if (
        is_codegen
        and system_prompt
        and not grounding_requested
        and GEMINI_EXPLICIT_CACHE_ENABLED
        and len(system_prompt) >= GEMINI_EXPLICIT_CACHE_MIN_CHARS
    ):
        key_fingerprint = hashlib.sha256(gemini_api_key.encode("utf-8")).hexdigest()[:8]
        explicit_cache_key = (model, _prefix_sha, key_fingerprint)
        explicit_cache_name = await _get_or_create_gemini_explicit_cache(
            model=model,
            system_prompt=system_prompt,
            prefix_sha=_prefix_sha,
            gemini_api_key=gemini_api_key,
            call_context=call_context,
        )

    payload: dict[str, Any] = {"contents": [{"role": "user", "parts": gemini_parts}]}
    if explicit_cache_name:
        payload["cachedContent"] = explicit_cache_name
    elif system_prompt:
        payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}
    # Gemini 3.x sets thinking via generationConfig.thinkingConfig.thinkingLevel
    # (camelCase REST fields; valid levels: minimal | low | medium | high). The
    # earlier flat snake_case "thinking_level" was rejected with HTTP 400.
    payload["generationConfig"] = {
        "thinkingConfig": {"thinkingLevel": _GEMINI_THINKING_LEVEL},
    }
    if is_codegen:
        # Thinking tokens share the output budget. Use adaptive reasoning effort
        # when set per-slice/file, falling back to LLM_CODEGEN_THINKING_LEVEL.
        from .config import (
            LLM_CODEGEN_MAX_OUTPUT_TOKENS,
            LLM_CODEGEN_THINKING_LEVEL,
            current_thinking_level,
        )

        model_caps = get_model_capabilities("gemini", model)
        max_output_tokens = min(
            int(LLM_CODEGEN_MAX_OUTPUT_TOKENS),
            int(model_caps.max_output_tokens or LLM_CODEGEN_MAX_OUTPUT_TOKENS),
        )
        effective_thinking = (
            current_thinking_level.get() or LLM_CODEGEN_THINKING_LEVEL
        ).strip().lower()
        if effective_thinking not in {"minimal", "low", "medium", "high"}:
            effective_thinking = LLM_CODEGEN_THINKING_LEVEL
        payload["generationConfig"] = {
            "thinkingConfig": {"thinkingLevel": effective_thinking},
            "maxOutputTokens": max_output_tokens,
        }
    # Search grounding is a server-side tool: the model decides whether to
    # search, Google runs the query, and the answer comes back with
    # groundingMetadata naming the sources. No crawler and no new egress host —
    # this is the same endpoint every call already uses.
    if grounding_requested:
        payload["tools"] = [{"google_search": {}}]
    # Pass the API key via the x-goog-api-key header rather than a ?key= query
    # param so it never lands in request-URL logs (httpx logs the full URL).
    response = await _pkg()._post_with_retry(
        f"{GEMINI_BASE_URL}/models/{model}:generateContent",
        json_payload=payload,
        headers={"content-type": "application/json", "x-goog-api-key": gemini_api_key},
        timeout=_timeout_for_call(call_context, GEMINI_TIMEOUT_SECONDS),
        call_context=f"{call_context} gemini",
    )
    if (
        explicit_cache_name
        and response is not None
        and response.status_code in {400, 404}
    ):
        err_body = ""
        try:
            err_body = response.text[:240]
        except Exception:  # noqa: BLE001
            err_body = "<unreadable body>"
        LOGGER.warning(
            "%s gemini cachedContent %s rejected (status=%s); falling back to inline systemInstruction: %s",
            call_context,
            explicit_cache_name,
            response.status_code,
            err_body,
        )
        if explicit_cache_key is not None:
            _GEMINI_EXPLICIT_CACHES.pop(explicit_cache_key, None)
        if response.status_code == 400:
            _GEMINI_EXPLICIT_CACHE_UNSUPPORTED[(model, _prefix_sha)] = time.monotonic() + 1800
        explicit_cache_name = None
        payload.pop("cachedContent", None)
        if system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}
        response = await _pkg()._post_with_retry(
            f"{GEMINI_BASE_URL}/models/{model}:generateContent",
            json_payload=payload,
            headers={"content-type": "application/json", "x-goog-api-key": gemini_api_key},
            timeout=_timeout_for_call(call_context, GEMINI_TIMEOUT_SECONDS),
            call_context=f"{call_context} gemini inline-fallback",
        )
    if response is None:
        return None
    if response.status_code >= 400:
        # Include a truncated response body so misconfigured model/payload
        # errors are diagnosable from the log without a separate live call.
        _body = ""
        try:
            _body = response.text[:300]
        except Exception:  # noqa: BLE001
            _body = "<unreadable body>"
        LOGGER.warning("%s gemini status=%s body=%s", call_context, response.status_code, _body)
        return None
    try:
        body = response.json()
    except ValueError:
        return None
    text = _extract_gemini_text(body)
    parsed = _extract_decision_payload(text)
    _LAST_REPLY_TRUNCATED.set(False)
    is_codegen = "codegen" in str(call_context or "").lower()
    raw_text, finish_reason = _gemini_raw_text(body)
    _initial_meta = body.get("usageMetadata") if isinstance(body, dict) else None
    _accum_cached_tokens = _extract_gemini_cached_tokens(_initial_meta)
    if is_codegen and not isinstance(parsed, dict) and finish_reason in _TRUNCATED_FINISH_REASONS:
        # The model caps one reply (32,768 tokens for gemini-4-argon) whatever
        # maxOutputTokens says, and reports CONTINUATION / MAX_TOKENS. Ask it to
        # continue from where it stopped and join the parts.
        combined = raw_text
        for round_index in range(1, _CODEGEN_MAX_CONTINUATIONS + 1):
            continuation_payload = {
                **payload,
                "contents": [
                    {"role": "user", "parts": gemini_parts},
                    {"role": "model", "parts": [{"text": combined}]},
                    {
                        "role": "user",
                        "parts": [
                            {
                                "text": (
                                    "Your previous reply was cut off. Continue EXACTLY where it "
                                    "stopped: output only the remaining characters of the same "
                                    "JSON, with no repetition, preamble, or code fences."
                                )
                            }
                        ],
                    },
                ],
            }
            more = await _pkg()._post_with_retry(
                f"{GEMINI_BASE_URL}/models/{model}:generateContent",
                json_payload=continuation_payload,
                headers={"content-type": "application/json", "x-goog-api-key": gemini_api_key},
                timeout=_timeout_for_call(call_context, GEMINI_TIMEOUT_SECONDS),
                call_context=f"{call_context} gemini continuation {round_index}",
            )
            if more is None or more.status_code >= 400:
                break
            try:
                more_body = more.json()
            except ValueError:
                break
            more_text, finish_reason = _gemini_raw_text(more_body)
            _more_meta = more_body.get("usageMetadata") if isinstance(more_body, dict) else None
            if isinstance(_more_meta, dict):
                _accum_cached_tokens += _extract_gemini_cached_tokens(_more_meta)
            combined += more_text
            parsed = _extract_decision_payload(combined)
            LOGGER.info(
                "%s gemini continuation %d added %d chars (finish=%s, parsed=%s)",
                call_context,
                round_index,
                len(more_text),
                finish_reason,
                isinstance(parsed, dict),
            )
            if isinstance(parsed, dict) or finish_reason not in _TRUNCATED_FINISH_REASONS:
                body = more_body
                text = combined
                break
        if not isinstance(parsed, dict) and finish_reason in _TRUNCATED_FINISH_REASONS:
            _LAST_REPLY_TRUNCATED.set(True)
    if not isinstance(parsed, dict):
        # Attempt raw/fenced code recovery for single-file codegen replies before
        # discarding paid tokens.
        if is_codegen and text:
            recovered = extract_recovered_file_content(text)
            if recovered:
                LOGGER.info(
                    "%s gemini recovered raw/fenced source (%d chars) after JSON parse failure",
                    call_context,
                    len(recovered),
                )
                parsed = {"generated_code": recovered, "code": recovered, "_recovered_from_raw": True}
    if not isinstance(parsed, dict):
        # Callers fall back to deterministic output on None; without this line
        # a fallback left no trace of why.
        candidate = (body.get("candidates") or [{}])[0] if isinstance(body, dict) else {}
        usage = body.get("usageMetadata") if isinstance(body, dict) else None
        usage = usage if isinstance(usage, dict) else {}
        LOGGER.warning(
            "%s gemini reply was not a JSON object (chars=%d finish=%s grounded=%s "
            "output_tokens=%s thinking_tokens=%s)",
            call_context,
            len(text or ""),
            candidate.get("finishReason") if isinstance(candidate, dict) else None,
            grounding_requested,
            usage.get("candidatesTokenCount"),
            usage.get("thoughtsTokenCount"),
        )
    if isinstance(parsed, dict):
        meta = body.get("usageMetadata") or {}
        prompt_tokens = int(meta.get("promptTokenCount", 0) or 0)
        cached_tokens = max(
            _extract_gemini_cached_tokens(meta),
            _accum_cached_tokens,
        )
        parsed["__input_tokens__"] = prompt_tokens
        parsed["__output_tokens__"] = int(meta.get("candidatesTokenCount", 0) or 0)
        parsed["__thinking_tokens__"] = int(meta.get("thoughtsTokenCount", 0) or 0)
        parsed["__cached_input_tokens__"] = cached_tokens
        if is_codegen:
            LOGGER.debug(
                "%s gemini codegen cache stats: prompt_tokens=%d cached=%d prefix_sha=%s prefix_chars=%d",
                call_context,
                prompt_tokens,
                cached_tokens,
                _prefix_sha,
                _prefix_chars,
            )
        if prompt_tokens >= 4096 and cached_tokens == 0:
            LOGGER.info(
                "%s gemini prompt_tokens=%d cached=0 prefix_sha=%s prefix_chars=%d usage_keys=%s",
                call_context,
                prompt_tokens,
                _prefix_sha,
                _prefix_chars,
                sorted(meta.keys()) if isinstance(meta, dict) else [],
            )
        if grounding_requested:
            parsed["__grounding_sources__"] = _extract_gemini_grounding_sources(body)
    return parsed


def _extract_gemini_grounding_sources(body: dict[str, Any]) -> list[dict[str, str]]:
    """Return the sources a grounded answer was built from, newest schema first.

    Recorded so a grounded contract can be audited after the fact: without the
    sources, a looked-up fact and an invented one are indistinguishable in the
    mission record — which is the ambiguity grounding is meant to remove.
    """
    sources: list[dict[str, str]] = []
    seen: set[str] = set()
    for candidate in body.get("candidates") or []:
        if not isinstance(candidate, dict):
            continue
        grounding = candidate.get("groundingMetadata")
        if not isinstance(grounding, dict):
            continue
        for chunk in grounding.get("groundingChunks") or []:
            web = chunk.get("web") if isinstance(chunk, dict) else None
            if not isinstance(web, dict):
                continue
            uri = str(web.get("uri") or "").strip()
            title = str(web.get("title") or "").strip()
            if not uri or uri in seen:
                continue
            seen.add(uri)
            sources.append({"uri": uri[:500], "title": title[:200]})
            if len(sources) >= 10:
                return sources
    return sources


def _accepts_kwarg(func: Any, name: str) -> bool:
    try:
        sig = inspect.signature(func)
    except (TypeError, ValueError):
        return False
    return any(
        param.name == name or param.kind == inspect.Parameter.VAR_KEYWORD
        for param in sig.parameters.values()
    )


async def _call_provider(
    *,
    provider: str,
    model: str,
    prompt: str,
    call_context: str,
    system_prompt: str | None = None,
    max_tokens: int | None = None,
) -> dict[str, Any] | None:
    normalized = provider.strip().lower()
    reservation_mission_id = ""
    reservation_id = ""
    if normalized not in {"ollama", "vllm", "local"}:
        active_mission_id = str(current_mission_id.get() or "").strip()
        if active_mission_id:
            from .config import is_mission_terminal

            if is_mission_terminal(active_mission_id):
                LOGGER.warning(
                    "%s aborted %s/%s call because mission %s is terminal",
                    call_context,
                    _safe_provider_log_name(normalized),
                    model,
                    active_mission_id,
                )
                return None
            from ..llm_cost_ledger import (
                estimate_call_cost_usd,
                has_mission_spend_policy,
                release_mission_spend_reservation,
                try_reserve_mission_spend,
            )

            if has_mission_spend_policy(active_mission_id):
                est_usd = estimate_call_cost_usd(
                    provider=normalized,
                    model=model,
                    prompt=prompt,
                    max_tokens=max_tokens,
                )
                candidate_res_id = str(uuid.uuid4())
                allowed, reason = await try_reserve_mission_spend(
                    settings=current_settings.get(),
                    mission_id=active_mission_id,
                    estimated_usd=est_usd,
                    reservation_id=candidate_res_id,
                )
                if not allowed:
                    LOGGER.warning(
                        "%s blocked %s/%s call for mission %s (%s)",
                        call_context,
                        _safe_provider_log_name(normalized),
                        model,
                        active_mission_id,
                        reason,
                    )
                    return None
                if reason == "reserved":
                    reservation_mission_id = active_mission_id
                    reservation_id = candidate_res_id

    async def _call_backend(func: Any) -> dict[str, Any] | None:
        kwargs: dict[str, Any] = {"call_context": call_context}
        if _accepts_kwarg(func, "system_prompt"):
            kwargs["system_prompt"] = system_prompt
        if max_tokens is not None and _accepts_kwarg(func, "max_tokens"):
            kwargs["max_tokens"] = max_tokens
        return await func(model, prompt, **kwargs)

    pkg = _pkg()
    started = time.perf_counter()
    result: dict[str, Any] | None = None
    try:
        if normalized == "anthropic":
            result = await _call_backend(pkg._call_anthropic)
        elif normalized == "gemini":
            result = await _call_backend(pkg._call_gemini)
        elif normalized in {"openai", "chatgpt"}:
            result = await _call_backend(pkg._call_openai)
        elif normalized in {"ollama", "vllm", "local"}:
            result = await _call_backend(pkg._call_ollama)
        else:
            raise ValueError(f"Unsupported LLM provider: {provider}")
        return result
    finally:
        if reservation_mission_id and reservation_id:
            try:
                from ..llm_cost_ledger import release_mission_spend_reservation

                await release_mission_spend_reservation(reservation_mission_id, reservation_id)
            except Exception:
                LOGGER.warning("failed to release mission spend reservation", exc_info=True)
        elapsed_seconds = time.perf_counter() - started
        if isinstance(result, dict) and (
            "__input_tokens__" in result or "__output_tokens__" in result
        ):
            result["__duration_ms__"] = int(round(elapsed_seconds * 1000))
        try:
            _record_provider_health(
                provider=normalized or "openai",
                model=model,
                latency_ms=elapsed_seconds * 1000,
                success=isinstance(result, dict),
            )
        except Exception:
            LOGGER.warning("failed to record provider health telemetry", exc_info=True)
        try:
            from .metrics import record_llm_request

            record_llm_request(
                provider=normalized or "openai",
                model=model,
                agent_id=current_agent_id.get() or "unknown",
                status="success" if isinstance(result, dict) else "error",
                duration_seconds=elapsed_seconds,
            )
        except Exception:
            LOGGER.warning("failed to record llm request metric", exc_info=True)


async def _call_with_recommendation(
    *,
    recommendation: dict[str, Any],
    prompt: str,
    call_context: str,
    system_prompt: str | None = None,
    max_tokens: int | None = None,
) -> tuple[dict[str, Any] | None, str, str, str]:
    provider = str(recommendation.get("provider", "gemini")).strip().lower()
    model = str(recommendation.get("model", "gemini-4-neon")).strip()


    # Security Hardening: redact PII from the prompt before sending to any
    # provider. Placed here (not in _call_with_agent_system) so that ALL callers
    # benefit, including the direct _call_with_recommendation paths.
    redacted_prompt, pii_matches = redact_pii(prompt)
    if pii_matches:
        LOGGER.info(
            "PII redaction active for %s: %d matches scrubbed",
            call_context,
            len(pii_matches),
        )
        prompt = redacted_prompt

    # Safety envelope — scan outbound prompt before any LLM call
    from ..llm_safety import (  # noqa: PLC0415
        check_outbound_prompt,
        sanitize_outbound_prompt,
    )
    _safety_violations = check_outbound_prompt(prompt, call_context)
    if _safety_violations:
        LOGGER.warning("LLM safety outbound violations [%s]: %s", call_context, _safety_violations)
        if LLM_SAFETY_BLOCK_ENABLED:
            return None, provider, model, "blocked_safety"
        prompt = sanitize_outbound_prompt(prompt)  # noqa: PLW2901

    async def _provider_call(
        *,
        route_provider: str,
        route_model: str,
        route_context: str,
    ) -> dict[str, Any] | None:
        call_provider = _pkg()._call_provider
        kwargs: dict[str, Any] = {
            "provider": route_provider,
            "model": route_model,
            "prompt": prompt,
            "call_context": route_context,
        }
        if _accepts_kwarg(call_provider, "system_prompt"):
            kwargs["system_prompt"] = system_prompt
        if max_tokens is not None and _accepts_kwarg(call_provider, "max_tokens"):
            kwargs["max_tokens"] = max_tokens
        return await call_provider(**kwargs)

    # Circuit breaker: skip the primary provider entirely while its circuit is
    # open, routing straight to the fallback instead of issuing a doomed call.
    primary_circuit_open = is_circuit_open(provider)
    if primary_circuit_open:
        LOGGER.warning(
            "%s skipping provider %s — circuit breaker open",
            call_context,
            _safe_provider_log_name(provider),
        )
        parsed = None
    else:
        _LAST_QUOTA_EXHAUSTED.set("")
        parsed = await _provider_call(
            route_provider=provider,
            route_model=model,
            route_context=call_context,
        )
        if isinstance(parsed, dict):
            record_success(provider)
        elif _LAST_QUOTA_EXHAUSTED.get():
            record_quota_exhausted(provider, _LAST_QUOTA_EXHAUSTED.get())
        elif _LAST_REPLY_TRUNCATED.get():
            # The provider answered; the reply was too long for one response.
            LOGGER.warning(
                "%s reply was truncated at the provider's output cap; not counted as a "
                "provider failure",
                call_context,
            )
        else:
            record_failure(provider)

    if isinstance(parsed, dict):
        _usage_kwargs: dict[str, Any] = {}
        _think = int(parsed.pop("__thinking_tokens__", 0) or 0)
        _dur = int(parsed.pop("__duration_ms__", 0) or 0)
        _cached = int(parsed.pop("__cached_input_tokens__", 0) or 0)
        _cwrite = int(parsed.pop("__cache_write_tokens__", 0) or 0)
        if _accepts_kwarg(_record_usage_event, "thinking_tokens"):
            _usage_kwargs["thinking_tokens"] = _think
        if _accepts_kwarg(_record_usage_event, "duration_ms"):
            _usage_kwargs["duration_ms"] = _dur
        if _accepts_kwarg(_record_usage_event, "cached_input_tokens"):
            _usage_kwargs["cached_input_tokens"] = _cached
        if _accepts_kwarg(_record_usage_event, "cache_write_tokens"):
            _usage_kwargs["cache_write_tokens"] = _cwrite
        _record_usage_event(
            getattr(recommendation, "__settings__", None),
            str(recommendation.get("__mission_id__", "") or ""),
            str(recommendation.get("__agent_id__", "") or ""),
            provider, model,
            int(parsed.pop("__input_tokens__", 0) or 0),
            int(parsed.pop("__output_tokens__", 0) or 0),
            True, "primary",
            **_usage_kwargs,
        )
        return parsed, provider, model, "primary"

    fallback_provider = str(recommendation.get("fallback_provider", "")).strip().lower()
    fallback_model = str(recommendation.get("fallback_model", "")).strip()
    if not fallback_provider or not fallback_model:
        return None, provider, model, "primary"

    if fallback_provider == provider and fallback_model == model:
        return None, provider, model, "primary"

    # Do not cascade to a different provider than the one the operator explicitly
    # pinned via LLM_PROVIDER. Otherwise a primary failure routes to a secondary
    # provider that may be misconfigured (e.g. gemini-mode cascading to OpenAI
    # gpt-5.5), producing doomed calls that trip the shared circuit breaker and
    # silently degrade every agent. When a provider is pinned, fail straight to
    # the deterministic fallback instead.
    explicit_provider = os.getenv("LLM_PROVIDER", "").strip().lower()
    if explicit_provider in {"", "auto"}:
        explicit_provider = ""
    if explicit_provider and fallback_provider != explicit_provider:
        return None, provider, model, "primary"

    if is_circuit_open(fallback_provider):
        LOGGER.warning(
            "%s skipping fallback provider %s — circuit breaker open",
            call_context,
            _safe_provider_log_name(fallback_provider),
        )
        return None, provider, model, "primary"

    _LAST_QUOTA_EXHAUSTED.set("")
    fallback = await _provider_call(
        route_provider=fallback_provider,
        route_model=fallback_model,
        route_context=f"{call_context} (fallback)",
    )
    if isinstance(fallback, dict):
        record_success(fallback_provider)
        _fb_usage_kwargs: dict[str, Any] = {}
        _fb_think = int(fallback.pop("__thinking_tokens__", 0) or 0)
        _fb_dur = int(fallback.pop("__duration_ms__", 0) or 0)
        _fb_cached = int(fallback.pop("__cached_input_tokens__", 0) or 0)
        _fb_cwrite = int(fallback.pop("__cache_write_tokens__", 0) or 0)
        if _accepts_kwarg(_record_usage_event, "thinking_tokens"):
            _fb_usage_kwargs["thinking_tokens"] = _fb_think
        if _accepts_kwarg(_record_usage_event, "duration_ms"):
            _fb_usage_kwargs["duration_ms"] = _fb_dur
        if _accepts_kwarg(_record_usage_event, "cached_input_tokens"):
            _fb_usage_kwargs["cached_input_tokens"] = _fb_cached
        if _accepts_kwarg(_record_usage_event, "cache_write_tokens"):
            _fb_usage_kwargs["cache_write_tokens"] = _fb_cwrite
        _record_usage_event(
            getattr(recommendation, "__settings__", None),
            str(recommendation.get("__mission_id__", "") or ""),
            str(recommendation.get("__agent_id__", "") or ""),
            fallback_provider, fallback_model,
            int(fallback.pop("__input_tokens__", 0) or 0),
            int(fallback.pop("__output_tokens__", 0) or 0),
            True, "fallback",
            **_fb_usage_kwargs,
        )
        return fallback, fallback_provider, fallback_model, "fallback"
    if _LAST_QUOTA_EXHAUSTED.get():
        record_quota_exhausted(fallback_provider, _LAST_QUOTA_EXHAUSTED.get())
    else:
        record_failure(fallback_provider)
    return None, provider, model, "primary"


async def _call_with_agent_system(
    *,
    recommendation: dict[str, Any],
    prompt: str,
    call_context: str,
    agent_id: str,
    max_tokens: int | None = None,
    extra_system_prompt: str | None = None,
) -> tuple[dict[str, Any] | None, str, str, str]:
    """Call the recommendation helper with persona system prompt when supported."""
    # PII redaction and OWASP LLM01 prompt-injection scanning happen at the
    # _call_with_recommendation chokepoint below, so all callers are covered.
    call_with_recommendation = _pkg()._call_with_recommendation
    token = current_agent_id.set(agent_id)
    try:
        kwargs: dict[str, Any] = {
            "recommendation": recommendation,
            "prompt": prompt,
            "call_context": call_context,
        }
        if _accepts_kwarg(call_with_recommendation, "system_prompt"):
            base_sys = _system_prompt_for_agent(agent_id) or ""
            extra_sys = str(extra_system_prompt or "").strip()
            combined_sys = f"{base_sys}\n\n{extra_sys}".strip() if extra_sys else base_sys
            kwargs["system_prompt"] = combined_sys or None
        if max_tokens is not None and _accepts_kwarg(call_with_recommendation, "max_tokens"):
            kwargs["max_tokens"] = max_tokens
        return await call_with_recommendation(**kwargs)
    finally:
        current_agent_id.reset(token)

