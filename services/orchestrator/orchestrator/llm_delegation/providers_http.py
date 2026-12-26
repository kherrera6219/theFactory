"""HTTP transport, retry/backoff, prompt-injection guard, and Rho telemetry helpers."""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import inspect
import logging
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
    prov = _providers_mod()
    pkg = prov._pkg()
    max_retries = pkg._LLM_MAX_RETRIES
    base_delay = pkg._LLM_RETRY_BASE_SECONDS
    async with pkg.httpx.AsyncClient(timeout=timeout) as client:
        for attempt in range(1, max_retries + 1):
            jittered_delay = compute_backoff_with_jitter(attempt - 1, base=base_delay, cap=30.0)
            try:
                response: httpx.Response = await client.post(
                    url, json=json_payload, headers=headers, params=params
                )
                if response.status_code == 429 and (
                    quota_reason := _hard_quota_reason(response)
                ):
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
                # str() of an httpx timeout is empty, which logged "network error ()"
                # and hid that every attempt was a timeout. Always name the type.
                error_label = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
                if isinstance(exc, pkg.httpx.ReadTimeout):
                    # The provider accepted the request but did not finish within
                    # the timeout. Re-sending the identical request takes just as
                    # long, so retrying only multiplies the wait (12 x 180 s on
                    # 2026-11-23). Connect/pool timeouts are still retried.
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
