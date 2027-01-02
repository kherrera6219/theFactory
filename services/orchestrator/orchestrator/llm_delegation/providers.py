"""LLM provider routing, spend reservations, circuit breaking, and façade exports.

Transport and per-provider client logic lives in cohesive submodules:
- ``providers_http``    : retry/backoff transport, OWASP LLM01 prompt guard, Rho telemetry
- ``providers_gemini``  : Gemini REST client, explicit context caching, search grounding
- ``providers_clients`` : OpenAI, Ollama/vLLM, and Anthropic single-turn clients

Submodules resolve configuration flags and ``_pkg()`` dynamically through this
module so test monkeypatches on ``llm_delegation.providers`` remain active.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
import uuid
from typing import Any

from shared_runtime.pii_guard import redact_pii

from .agents import _system_prompt_for_agent
from .config import (
    _GEMINI_THINKING_LEVEL as _GEMINI_THINKING_LEVEL,
)
from .config import (
    _RETRYABLE_HTTP_ERRORS as _RETRYABLE_HTTP_ERRORS,
)
from .config import (
    ANTHROPIC_BASE_URL as ANTHROPIC_BASE_URL,
)
from .config import (
    ANTHROPIC_TIMEOUT_SECONDS as ANTHROPIC_TIMEOUT_SECONDS,
)
from .config import (
    ANTHROPIC_VERSION as ANTHROPIC_VERSION,
)
from .config import (
    GEMINI_BASE_URL as GEMINI_BASE_URL,
)
from .config import (
    GEMINI_EXPLICIT_CACHE_ENABLED as GEMINI_EXPLICIT_CACHE_ENABLED,
)
from .config import (
    GEMINI_EXPLICIT_CACHE_MIN_CHARS as GEMINI_EXPLICIT_CACHE_MIN_CHARS,
)
from .config import (
    GEMINI_EXPLICIT_CACHE_TTL_SECONDS as GEMINI_EXPLICIT_CACHE_TTL_SECONDS,
)
from .config import (
    GEMINI_TIMEOUT_SECONDS as GEMINI_TIMEOUT_SECONDS,
)
from .config import (
    LLM_SAFETY_BLOCK_ENABLED,
    _record_usage_event,
    current_agent_id,
    current_data_classification,
    current_mission_id,
    current_prompt_metadata,
    current_settings,
    current_vault_secrets,
)
from .config import (
    OLLAMA_BASE_URL as OLLAMA_BASE_URL,
)
from .config import (
    OLLAMA_TIMEOUT_SECONDS as OLLAMA_TIMEOUT_SECONDS,
)
from .config import (
    OPENAI_BASE_URL as OPENAI_BASE_URL,
)
from .config import (
    OPENAI_TIMEOUT_SECONDS as OPENAI_TIMEOUT_SECONDS,
)
from .config import (
    PROMPT_GUARD_BLOCK_ENABLED as PROMPT_GUARD_BLOCK_ENABLED,
)
from .config import (
    PROMPT_GUARD_BLOCK_LEVEL as PROMPT_GUARD_BLOCK_LEVEL,
)
from .health import (
    _record_provider_health,
    is_circuit_open,
    record_failure,
    record_quota_exhausted,
    record_success,
    release_half_open_probe,
)
from .providers_clients import (
    _call_anthropic as _call_anthropic,
)
from .providers_clients import (
    _call_ollama as _call_ollama,
)
from .providers_clients import (
    _call_openai as _call_openai,
)
from .providers_gemini import (
    _GEMINI_CACHE_LOCKS as _GEMINI_CACHE_LOCKS,
)
from .providers_gemini import (
    _GEMINI_EXPLICIT_CACHE_UNSUPPORTED as _GEMINI_EXPLICIT_CACHE_UNSUPPORTED,
)
from .providers_gemini import (
    _GEMINI_EXPLICIT_CACHE_UNSUPPORTED_MODELS as _GEMINI_EXPLICIT_CACHE_UNSUPPORTED_MODELS,
)
from .providers_gemini import (
    _GEMINI_EXPLICIT_CACHES as _GEMINI_EXPLICIT_CACHES,
)
from .providers_gemini import (
    _GEMINI_MAX_EXPLICIT_CACHES as _GEMINI_MAX_EXPLICIT_CACHES,
)
from .providers_gemini import (
    _call_gemini as _call_gemini,
)
from .providers_gemini import (
    _extract_gemini_cached_tokens as _extract_gemini_cached_tokens,
)
from .providers_gemini import (
    _extract_gemini_grounding_sources as _extract_gemini_grounding_sources,
)
from .providers_gemini import (
    _gemini_raw_text as _gemini_raw_text,
)
from .providers_gemini import (
    _get_or_create_gemini_explicit_cache as _get_or_create_gemini_explicit_cache,
)
from .providers_gemini import (
    reset_gemini_explicit_caches,
)
from .providers_http import (
    _CODEGEN_MAX_CONTINUATIONS as _CODEGEN_MAX_CONTINUATIONS,
)
from .providers_http import (
    _HARD_QUOTA_MARKERS as _HARD_QUOTA_MARKERS,
)
from .providers_http import (
    _LAST_NON_PROVIDER_FAILURE,
    _LAST_QUOTA_EXHAUSTED,
    _LAST_REPLY_TRUNCATED,
    _accepts_kwarg,
    _repair_leaked_escapes_in_payload,
    _safe_provider_log_name,
    check_user_input,
)
from .providers_http import (
    _LOGGABLE_PROVIDERS as _LOGGABLE_PROVIDERS,
)
from .providers_http import (
    _PROMPT_RISK_PRIORITY as _PROMPT_RISK_PRIORITY,
)
from .providers_http import (
    _TRUNCATED_FINISH_REASONS as _TRUNCATED_FINISH_REASONS,
)
from .providers_http import (
    _hard_quota_reason as _hard_quota_reason,
)
from .providers_http import (
    _post_with_retry as _post_with_retry,
)
from .providers_http import (
    _retry_delay_for_response as _retry_delay_for_response,
)
from .providers_http import (
    _send_rho_traffic_control as _send_rho_traffic_control,
)
from .providers_http import (
    _timeout_for_call as _timeout_for_call,
)

LOGGER = logging.getLogger(__name__)
_LOCAL_LLM_PROVIDERS = frozenset({"ollama", "vllm", "local"})
_TRUTHY_FLAGS = frozenset({"1", "true", "yes", "on"})


class LocalOnlyPolicyError(RuntimeError):
    """Raised when a TIER_3_REGULATED or LOCAL_ONLY_LLM_ENFORCED call attempts cloud egress."""


def _is_local_only_enforced(
    *,
    recommendation: dict[str, Any] | None = None,
    settings: Any | None = None,
) -> bool:
    if os.getenv("LOCAL_ONLY_LLM_ENFORCED", "").strip().lower() in _TRUTHY_FLAGS:
        return True
    active_settings = settings if settings is not None else current_settings.get()
    if getattr(active_settings, "local_only_llm_enforced", False) is True:
        return True
    candidates = [
        current_data_classification.get(),
        (recommendation or {}).get("data_classification"),
        (recommendation or {}).get("__data_classification__"),
        getattr(active_settings, "data_classification", None),
        os.getenv("DATA_CLASSIFICATION", ""),
    ]
    for raw in candidates:
        val = getattr(raw, "value", raw)
        if str(val or "").strip().upper() == "TIER_3_REGULATED":
            return True
    return False


def _enforce_local_only_policy(
    provider: str,
    *,
    recommendation: dict[str, Any] | None = None,
    call_context: str = "",
) -> bool:
    """Enforce local-only routing; returns whether local-only mode is active."""
    local_only = _is_local_only_enforced(recommendation=recommendation)
    if local_only and provider.strip().lower() not in _LOCAL_LLM_PROVIDERS:
        raise LocalOnlyPolicyError(
            f"External LLM provider {_safe_provider_log_name(provider)!r} blocked for "
            f"{call_context or 'llm_call'}: TIER_3_REGULATED/LOCAL_ONLY_LLM_ENFORCED "
            "allows only local ollama/vllm providers."
        )
    return local_only


def _pkg() -> Any:
    """Return the public ``llm_delegation`` package module.

    Transport helpers resolve a handful of mutable symbols (API keys, retry
    constants, ``httpx``/``asyncio``, and the provider call functions) through
    this accessor so that tests which ``monkeypatch.setattr`` them on the
    package namespace continue to affect the live call sites after the
    monolith was split into this package (issue #186).
    """
    from .. import llm_delegation as pkg

    return pkg


_AMBIGUOUS_ERROR_NAMES = frozenset({
    "TimeoutError",
    "ReadTimeout",
    "WriteTimeout",
    "TimeoutException",
    "RemoteProtocolError",
    "ConnectionResetError",
    "BrokenPipeError",
})


def _is_ambiguous_provider_error(exc: BaseException) -> bool:
    """Return True when a transport failure may have reached the provider mid-flight."""
    if isinstance(exc, (TimeoutError, ConnectionResetError, BrokenPipeError)):
        return True
    return type(exc).__name__ in _AMBIGUOUS_ERROR_NAMES


def _compute_actual_call_cost_usd(
    provider: str, model: str, result: dict[str, Any] | None
) -> float | None:
    """Return known actual USD cost for a completed provider response, else ``None``."""
    if not isinstance(result, dict):
        return None
    if "__input_tokens__" not in result and "__output_tokens__" not in result:
        return None
    from ..llm_cost_ledger import estimate_cost_with_cache_breakdown  # noqa: PLC0415

    breakdown = estimate_cost_with_cache_breakdown(
        provider,
        model,
        int(result.get("__input_tokens__", 0) or 0),
        int(result.get("__output_tokens__", 0) or 0),
        thinking_tokens=int(result.get("__thinking_tokens__", 0) or 0),
        cached_input_tokens=int(result.get("__cached_input_tokens__", 0) or 0),
        cache_write_tokens=int(result.get("__cache_write_tokens__", 0) or 0),
    )
    if breakdown.get("pricing_known") and breakdown.get("cost_usd") is not None:
        return float(breakdown["cost_usd"])
    return None


async def _settle_spend_reservation(
    *,
    normalized: str,
    model: str,
    result: dict[str, Any] | None,
    reservation_mission_id: str,
    reservation_id: str,
    ambiguous_reason: str = "",
) -> None:
    if not (reservation_mission_id and reservation_id):
        return
    active_settings = current_settings.get()
    from ..llm_cost_ledger import (  # noqa: PLC0415
        mark_mission_spend_ambiguous,
        release_mission_spend_reservation,
        settle_mission_spend_reservation,
    )

    if ambiguous_reason:
        marked = await mark_mission_spend_ambiguous(
            reservation_mission_id,
            reservation_id,
            reason=ambiguous_reason,
            settings=active_settings,
        )
        if not marked:
            LOGGER.warning(
                "holding spend reservation %s/%s as ambiguous after mark_mission_spend_ambiguous returned False (reason=%s)",
                reservation_mission_id,
                reservation_id,
                ambiguous_reason[:120],
            )
        return
    actual_cost = _compute_actual_call_cost_usd(normalized, model, result)
    if actual_cost is not None:
        await settle_mission_spend_reservation(
            reservation_mission_id,
            reservation_id,
            actual_usd=actual_cost,
            settings=active_settings,
        )
        return
    await release_mission_spend_reservation(
        reservation_mission_id,
        reservation_id,
        settings=active_settings,
    )


async def _reserve_mission_spend_if_needed(
    normalized: str,
    model: str,
    prompt: str,
    max_tokens: int | None,
    call_context: str,
    system_prompt: str | None = None,
) -> tuple[bool, str, str]:
    """Return ``(allowed, reservation_mission_id, reservation_id)``."""
    if normalized in {"ollama", "vllm", "local"}:
        return True, "", ""
    active_mission_id = str(current_mission_id.get() or "").strip()
    if not active_mission_id:
        return True, "", ""
    from .config import is_mission_terminal

    if is_mission_terminal(active_mission_id):
        _LAST_NON_PROVIDER_FAILURE.set("mission_terminal")
        LOGGER.warning(
            "%s aborted %s/%s call because mission %s is terminal",
            call_context, _safe_provider_log_name(normalized), model, active_mission_id,
        )
        return False, "", ""
    from ..llm_cost_ledger import (
        estimate_call_cost_usd,
        has_mission_spend_policy,
        try_reserve_mission_spend,
    )

    if not has_mission_spend_policy(active_mission_id):
        return True, "", ""
    est_usd = estimate_call_cost_usd(
        provider=normalized,
        model=model,
        prompt=prompt,
        max_tokens=max_tokens,
        system_prompt=system_prompt,
    )
    candidate_res_id = str(uuid.uuid4())
    allowed, reason = await try_reserve_mission_spend(
        settings=current_settings.get(), mission_id=active_mission_id,
        estimated_usd=est_usd, reservation_id=candidate_res_id,
    )
    if not allowed:
        _LAST_NON_PROVIDER_FAILURE.set(str(reason or "spend_blocked"))
        LOGGER.warning(
            "%s blocked %s/%s call for mission %s (%s)",
            call_context, _safe_provider_log_name(normalized), model, active_mission_id, reason,
        )
        return False, "", ""
    if reason in {"reserved", "already_reserved"}:
        return True, active_mission_id, candidate_res_id
    return True, "", ""


async def _finalize_provider_call(
    *,
    normalized: str,
    model: str,
    started: float,
    result: dict[str, Any] | None,
    reservation_mission_id: str,
    reservation_id: str,
    ambiguous_reason: str = "",
) -> None:
    if reservation_mission_id and reservation_id:
        try:
            await _settle_spend_reservation(
                normalized=normalized,
                model=model,
                result=result,
                reservation_mission_id=reservation_mission_id,
                reservation_id=reservation_id,
                ambiguous_reason=ambiguous_reason,
            )
        except Exception:
            LOGGER.warning("failed to release mission spend reservation", exc_info=True)
    elapsed_seconds = time.perf_counter() - started
    if isinstance(result, dict) and ("__input_tokens__" in result or "__output_tokens__" in result):
        result["__duration_ms__"] = int(round(elapsed_seconds * 1000))
    try:
        _record_provider_health(
            provider=normalized or "openai", model=model,
            latency_ms=elapsed_seconds * 1000, success=isinstance(result, dict),
        )
    except Exception:
        LOGGER.warning("failed to record provider health telemetry", exc_info=True)
    try:
        from .metrics import record_llm_request

        record_llm_request(
            provider=normalized or "openai", model=model,
            agent_id=current_agent_id.get() or "unknown",
            status="success" if isinstance(result, dict) else "error",
            duration_seconds=elapsed_seconds,
        )
    except Exception:
        LOGGER.warning("failed to record llm request metric", exc_info=True)


def _fit_prompt_to_context_window(
    *,
    provider: str,
    model: str,
    prompt: str,
    system_prompt: str | None,
    max_tokens: int | None,
    call_context: str,
) -> str:
    """Guard against exceeding model context windows before provider dispatch."""
    from .capabilities import get_model_capabilities

    caps = get_model_capabilities(provider, model)
    window = max(4096, int(caps.context_window or 32_768))
    reserve = min(window // 4, int(max_tokens or min(8192, caps.max_output_tokens or 4096)))
    available_input_tokens = max(1024, window - reserve)
    sys_tokens = len(system_prompt or "") // 4
    prompt_tokens = len(prompt or "") // 4
    if sys_tokens + prompt_tokens <= available_input_tokens:
        return prompt
    remaining_prompt_chars = max(2048, (available_input_tokens - sys_tokens) * 4)
    LOGGER.warning(
        "%s prompt+system (~%d tokens) exceeds %s/%s context window (%d); bounding prompt to %d chars",
        call_context,
        sys_tokens + prompt_tokens,
        _safe_provider_log_name(provider),
        caps.model,
        window,
        remaining_prompt_chars,
    )
    if len(prompt) <= remaining_prompt_chars:
        return prompt
    notice = "\n\n[NOTE: Prompt trimmed to fit model context window.]"
    return prompt[: max(512, remaining_prompt_chars - len(notice))] + notice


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
    _enforce_local_only_policy(normalized, call_context=call_context)
    prompt = _fit_prompt_to_context_window(
        provider=normalized,
        model=model,
        prompt=prompt,
        system_prompt=system_prompt,
        max_tokens=max_tokens,
        call_context=call_context,
    )
    pkg = _pkg()
    backends: dict[str, Any] = {
        "anthropic": pkg._call_anthropic,
        "gemini": pkg._call_gemini,
        "openai": pkg._call_openai,
        "chatgpt": pkg._call_openai,
        "ollama": pkg._call_ollama,
        "vllm": pkg._call_ollama,
        "local": pkg._call_ollama,
    }
    backend = backends.get(normalized)
    if backend is None:
        raise ValueError(f"Unsupported LLM provider: {provider}")
    allowed, reservation_mission_id, reservation_id = await _reserve_mission_spend_if_needed(
        normalized, model, prompt, max_tokens, call_context, system_prompt=system_prompt
    )
    if not allowed:
        return None
    kwargs: dict[str, Any] = {"call_context": call_context}
    if _accepts_kwarg(backend, "system_prompt"):
        kwargs["system_prompt"] = system_prompt
    if max_tokens is not None and _accepts_kwarg(backend, "max_tokens"):
        kwargs["max_tokens"] = max_tokens
    started = time.perf_counter()
    result: dict[str, Any] | None = None
    ambiguous_reason = ""
    cancelled = False
    try:
        res = await backend(model, prompt, **kwargs)
        result = res if isinstance(res, dict) else None
        return result
    except BaseException as exc:
        if isinstance(exc, asyncio.CancelledError):
            cancelled = True
            ambiguous_reason = "CancelledError: cancelled mid-flight"
        elif _is_ambiguous_provider_error(exc):
            ambiguous_reason = f"{type(exc).__name__}: {str(exc)[:200]}"
        raise
    finally:
        finalize_coro = _finalize_provider_call(
            normalized=normalized,
            model=model,
            started=started,
            result=result,
            reservation_mission_id=reservation_mission_id,
            reservation_id=reservation_id,
            ambiguous_reason=ambiguous_reason,
        )
        if cancelled:
            try:
                await asyncio.shield(finalize_coro)
            except asyncio.CancelledError:
                pass
        else:
            await finalize_coro


def _extract_response_text(value: Any, *, max_chars: int = 200_000) -> str:
    """Collect text leaves from a parsed provider payload for inbound safety scanning."""
    parts: list[str] = []
    remaining = max_chars

    def _walk(item: Any) -> None:
        nonlocal remaining
        if remaining <= 0:
            return
        if isinstance(item, str):
            snippet = item[:remaining]
            parts.append(snippet)
            remaining -= len(snippet)
        elif isinstance(item, dict):
            for key, val in item.items():
                if str(key).startswith("__"):
                    continue
                _walk(val)
        elif isinstance(item, list):
            for elem in item:
                _walk(elem)

    _walk(value)
    return "\n".join(parts)


def _scan_inbound_safety(parsed: dict[str, Any], call_context: str) -> tuple[list[str], bool]:
    """Scan model response text for injection indicators; return (flags, should_block)."""
    from ..llm_safety import check_inbound_response, get_blocking_inbound_flags  # noqa: PLC0415

    text = _extract_response_text(parsed)
    if not text:
        return [], False
    flags = check_inbound_response(text, call_context)
    if flags:
        LOGGER.warning("LLM safety inbound flags [%s]: %s", call_context, flags)
        parsed["__inbound_safety_flags__"] = flags
        blocking = get_blocking_inbound_flags(flags)
        if blocking and LLM_SAFETY_BLOCK_ENABLED:
            LOGGER.warning("LLM safety inbound BLOCK [%s]: %s", call_context, blocking)
            return flags, True
    return flags, False


def _consume_prompt_metadata(recommendation: dict[str, Any]) -> dict[str, str] | None:
    prompt_meta = current_prompt_metadata.get()
    if isinstance(prompt_meta, dict) and prompt_meta.get("prompt_id"):
        meta_copy = dict(prompt_meta)
        current_prompt_metadata.set(None)
        if isinstance(recommendation, dict):
            recommendation["__prompt_metadata__"] = meta_copy
        return meta_copy
    return None


def _record_parsed_usage(
    recommendation: dict[str, Any],
    parsed: dict[str, Any],
    *,
    provider: str,
    model: str,
    route: str,
) -> None:
    prompt_meta = _consume_prompt_metadata(recommendation)
    usage_kwargs: dict[str, Any] = {}
    think = int(parsed.pop("__thinking_tokens__", 0) or 0)
    dur = int(parsed.pop("__duration_ms__", 0) or 0)
    cached = int(parsed.pop("__cached_input_tokens__", 0) or 0)
    cwrite = int(parsed.pop("__cache_write_tokens__", 0) or 0)
    if _accepts_kwarg(_record_usage_event, "thinking_tokens"):
        usage_kwargs["thinking_tokens"] = think
    if _accepts_kwarg(_record_usage_event, "duration_ms"):
        usage_kwargs["duration_ms"] = dur
    if _accepts_kwarg(_record_usage_event, "cached_input_tokens"):
        usage_kwargs["cached_input_tokens"] = cached
    if _accepts_kwarg(_record_usage_event, "cache_write_tokens"):
        usage_kwargs["cache_write_tokens"] = cwrite
    if prompt_meta and _accepts_kwarg(_record_usage_event, "prompt_metadata"):
        usage_kwargs["prompt_metadata"] = prompt_meta
    _record_usage_event(
        getattr(recommendation, "__settings__", None),
        str(recommendation.get("__mission_id__", "") or ""),
        str(recommendation.get("__agent_id__", "") or ""),
        provider,
        model,
        int(parsed.pop("__input_tokens__", 0) or 0),
        int(parsed.pop("__output_tokens__", 0) or 0),
        True,
        route,
        **usage_kwargs,
    )


def _provider_has_configured_key(provider: str) -> bool:
    norm = str(provider or "").strip().lower()
    if norm in _LOCAL_LLM_PROVIDERS:
        return True
    vault = current_vault_secrets.get() or {}
    pkg = _pkg()
    if norm == "gemini":
        return bool(vault.get("gemini_api_key") or vault.get("google_api_key") or getattr(pkg, "GEMINI_API_KEY", "") or os.getenv("GEMINI_API_KEY", "").strip())
    if norm in {"openai", "chatgpt"}:
        return bool(vault.get("openai_api_key") or getattr(pkg, "OPENAI_API_KEY", "") or os.getenv("OPENAI_API_KEY", "").strip())
    if norm == "anthropic":
        return bool(vault.get("anthropic_api_key") or getattr(pkg, "ANTHROPIC_API_KEY", "") or os.getenv("ANTHROPIC_API_KEY", "").strip())
    return False


def _should_skip_fallback(
    provider: str, model: str, fallback_provider: str, fallback_model: str, call_context: str
) -> bool:
    if not fallback_provider or not fallback_model:
        return True
    if fallback_provider == provider and fallback_model == model:
        return True
    explicit_provider = os.getenv("LLM_PROVIDER", "").strip().lower()
    if explicit_provider in {"", "auto"}:
        explicit_provider = ""
    if explicit_provider and fallback_provider != explicit_provider:
        # Allow cross-provider failover when a backup provider key is configured
        # and local-only enforcement is not active.
        if _is_local_only_enforced() or not _provider_has_configured_key(fallback_provider):
            return True
    if is_circuit_open(fallback_provider):
        LOGGER.warning(
            "%s skipping fallback provider %s — circuit breaker open",
            call_context, _safe_provider_log_name(fallback_provider),
        )
        return True
    return False


def _record_primary_failure(provider: str, call_context: str) -> None:
    if _LAST_QUOTA_EXHAUSTED.get():
        record_quota_exhausted(provider, _LAST_QUOTA_EXHAUSTED.get())
    elif non_provider_reason := _LAST_NON_PROVIDER_FAILURE.get():
        release_half_open_probe(provider)
        LOGGER.info(
            "%s skipped/blocked (%s); not counted as a provider failure",
            call_context,
            non_provider_reason,
        )
    elif _LAST_REPLY_TRUNCATED.get():
        release_half_open_probe(provider)
        LOGGER.warning(
            "%s reply was truncated at the provider's output cap; not counted as a provider failure",
            call_context,
        )
    else:
        record_failure(provider)


def _sanitize_outbound_text_channel(
    text: str, *, call_context: str, channel: str
) -> tuple[str, bool]:
    from ..llm_safety import check_outbound_prompt, sanitize_outbound_prompt  # noqa: PLC0415

    if LLM_SAFETY_BLOCK_ENABLED:
        if raw_violations := check_outbound_prompt(text, f"{call_context}:{channel}"):
            LOGGER.warning("LLM safety outbound violations [%s:%s]: %s", call_context, channel, raw_violations)
            return "", False
    redacted, pii_matches = redact_pii(text)
    if pii_matches:
        LOGGER.info(
            "PII redaction active for %s (%s): %d matches scrubbed",
            call_context, channel, len(pii_matches),
        )
        text = redacted
    if violations := check_outbound_prompt(text, f"{call_context}:{channel}"):
        LOGGER.warning("LLM safety outbound violations [%s:%s]: %s", call_context, channel, violations)
        if LLM_SAFETY_BLOCK_ENABLED:
            return "", False
        text = sanitize_outbound_prompt(text)
    return text, True


async def _invoke_provider_route(
    *,
    route_provider: str,
    route_model: str,
    prompt: str,
    route_context: str,
    system_prompt: str | None,
    max_tokens: int | None,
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
    res = await call_provider(**kwargs)
    return res if isinstance(res, dict) else None


def _sanitize_outbound_channels(
    prompt: str, system_prompt: str | None, call_context: str
) -> tuple[str, str | None, bool]:
    prompt, prompt_ok = _sanitize_outbound_text_channel(
        prompt, call_context=call_context, channel="prompt"
    )
    if not prompt_ok:
        return "", system_prompt, False
    if system_prompt:
        clean_sys, sys_ok = _sanitize_outbound_text_channel(
            system_prompt, call_context=call_context, channel="system_prompt"
        )
        if not sys_ok:
            return prompt, None, False
        return prompt, clean_sys, True
    return prompt, system_prompt, True


async def _attempt_route_call(
    *,
    recommendation: dict[str, Any],
    route_provider: str,
    route_model: str,
    prompt: str,
    system_prompt: str | None,
    max_tokens: int | None,
    call_context: str,
    route_label: str,
) -> tuple[dict[str, Any] | None, str]:
    """Execute one route attempt with guaranteed half-open probe release on cancel/abort."""
    _LAST_QUOTA_EXHAUSTED.set("")
    _LAST_NON_PROVIDER_FAILURE.set("")
    _LAST_REPLY_TRUNCATED.set(False)
    settled = False
    try:
        parsed = await _invoke_provider_route(
            route_provider=route_provider,
            route_model=route_model,
            prompt=prompt,
            route_context=call_context,
            system_prompt=system_prompt,
            max_tokens=max_tokens,
        )
        if isinstance(parsed, dict):
            record_success(route_provider)
            settled = True
            if "codegen" in str(call_context or "").lower():
                _repair_leaked_escapes_in_payload(parsed)
            _, should_block = _scan_inbound_safety(parsed, call_context)
            if should_block:
                return None, "blocked_inbound_safety"
            _record_parsed_usage(
                recommendation, parsed, provider=route_provider, model=route_model, route=route_label
            )
            return parsed, route_label
        _record_primary_failure(route_provider, call_context)
        settled = True
        return None, route_label
    finally:
        if not settled:
            release_half_open_probe(route_provider)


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
    local_only = _enforce_local_only_policy(
        provider, recommendation=recommendation, call_context=call_context
    )
    prompt, system_prompt, safe_ok = _sanitize_outbound_channels(
        prompt, system_prompt, call_context
    )
    if not safe_ok:
        return None, provider, model, "blocked_safety"

    if is_circuit_open(provider):
        LOGGER.warning("%s skipping provider %s — circuit breaker open", call_context, _safe_provider_log_name(provider))
    else:
        parsed, status = await _attempt_route_call(
            recommendation=recommendation,
            route_provider=provider,
            route_model=model,
            prompt=prompt,
            system_prompt=system_prompt,
            max_tokens=max_tokens,
            call_context=call_context,
            route_label="primary",
        )
        if status == "blocked_inbound_safety":
            return None, provider, model, "blocked_inbound_safety"
        if isinstance(parsed, dict):
            return parsed, provider, model, "primary"

    if local_only:
        raise LocalOnlyPolicyError(
            f"Local LLM provider {_safe_provider_log_name(provider)!r} unavailable for "
            f"{call_context}: external fallback is forbidden under "
            "TIER_3_REGULATED/LOCAL_ONLY_LLM_ENFORCED."
        )

    fallback_provider = str(recommendation.get("fallback_provider", "")).strip().lower()
    fallback_model = str(recommendation.get("fallback_model", "")).strip()
    if _should_skip_fallback(provider, model, fallback_provider, fallback_model, call_context):
        return None, provider, model, "primary"
    fallback, fb_status = await _attempt_route_call(
        recommendation=recommendation,
        route_provider=fallback_provider,
        route_model=fallback_model,
        prompt=prompt,
        system_prompt=system_prompt,
        max_tokens=max_tokens,
        call_context=f"{call_context} (fallback)",
        route_label="fallback",
    )
    if fb_status == "blocked_inbound_safety":
        return None, fallback_provider, fallback_model, "blocked_inbound_safety"
    if isinstance(fallback, dict):
        return fallback, fallback_provider, fallback_model, "fallback"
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
    call_with_recommendation = _pkg()._call_with_recommendation
    token = current_agent_id.set(agent_id)
    try:
        kwargs: dict[str, Any] = {
            "recommendation": recommendation,
            "prompt": prompt,
            "call_context": call_context,
        }
        if _accepts_kwarg(call_with_recommendation, "system_prompt"):
            rec_provider = str(recommendation.get("provider") or "").strip().lower() or None
            rec_model = str(recommendation.get("model") or "").strip() or None
            base_sys = (
                _system_prompt_for_agent(agent_id, provider=rec_provider, model=rec_model)
                if _accepts_kwarg(_system_prompt_for_agent, "provider")
                else _system_prompt_for_agent(agent_id)
            ) or ""
            extra_sys = str(extra_system_prompt or "").strip()
            combined_sys = f"{base_sys}\n\n{extra_sys}".strip() if extra_sys else base_sys
            kwargs["system_prompt"] = combined_sys or None
        if max_tokens is not None and _accepts_kwarg(call_with_recommendation, "max_tokens"):
            kwargs["max_tokens"] = max_tokens
        res: tuple[dict[str, Any] | None, str, str, str] = await call_with_recommendation(**kwargs)
        return res
    finally:
        current_agent_id.reset(token)


__all__ = [
    "LocalOnlyPolicyError",
    "check_user_input",
    "reset_gemini_explicit_caches",
]
