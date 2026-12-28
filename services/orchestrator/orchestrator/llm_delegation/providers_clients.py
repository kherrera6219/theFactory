"""Direct single-turn provider clients for OpenAI, Ollama/vLLM, and Anthropic."""

from __future__ import annotations

import logging
import os
import re
from typing import Any

from .capabilities import _canonical_model_name
from .config import (
    ANTHROPIC_BASE_URL,
    ANTHROPIC_TIMEOUT_SECONDS,
    ANTHROPIC_VERSION,
    OLLAMA_BASE_URL,
    OLLAMA_TIMEOUT_SECONDS,
    OPENAI_BASE_URL,
    OPENAI_TIMEOUT_SECONDS,
    current_thinking_level,
)
from .providers_http import _LAST_NON_PROVIDER_FAILURE, _timeout_for_call
from .text import (
    _extract_anthropic_text,
    _extract_decision_payload,
    _extract_openai_text,
)

LOGGER = logging.getLogger(__name__)


def _providers_mod() -> Any:
    from . import providers as mod

    return mod


def _build_openai_input_messages(
    prompt: str, system_prompt: str | None
) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = (
        [{"role": "system", "content": system_prompt}] if system_prompt else []
    )
    pattern = re.compile(r"data:((?:image|application)/[a-zA-Z0-9.+-]+);base64,([a-zA-Z0-9+/=\s]+)")
    last_idx = 0
    openai_parts: list[dict[str, Any]] = []
    has_media = False
    for match in pattern.finditer(prompt):
        start, end = match.span()
        if text_before := prompt[last_idx:start].strip():
            openai_parts.append({"type": "text", "text": text_before})
        mime_type = match.group(1)
        if mime_type.startswith("image/"):
            b64 = re.sub(r"\s+", "", match.group(2))
            openai_parts.append({"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64}"}})
            has_media = True
        else:
            openai_parts.append({"type": "text", "text": f"\n[Attached file: {mime_type}]\n"})
        last_idx = end
    if text_after := prompt[last_idx:].strip():
        openai_parts.append({"type": "text", "text": text_after})
    messages.append({"role": "user", "content": openai_parts if has_media else prompt})
    return messages


def _resolve_openai_reasoning_effort() -> str:
    raw = (current_thinking_level.get() or os.getenv("OPENAI_REASONING_EFFORT", "") or "high").strip().lower()
    mapping = {"minimal": "low", "low": "low", "medium": "medium", "high": "high", "xhigh": "high"}
    return mapping.get(raw, "high")


async def _call_openai(
    model: str,
    prompt: str,
    *,
    call_context: str,
    system_prompt: str | None = None,
    max_tokens: int | None = None,
) -> dict[str, Any] | None:
    from .config import current_vault_secrets

    prov = _providers_mod()
    pkg = prov._pkg()
    vault_map = current_vault_secrets.get() or {}
    openai_api_key = vault_map.get("openai_api_key") or pkg.OPENAI_API_KEY
    if not openai_api_key:
        _LAST_NON_PROVIDER_FAILURE.set("missing_api_key")
        return None
    canonical_model = _canonical_model_name("openai", model)
    payload: dict[str, Any] = {
        "model": canonical_model,
        "input": _build_openai_input_messages(prompt, system_prompt),
        "reasoning": {"effort": _resolve_openai_reasoning_effort()},
    }
    if max_tokens is not None:
        payload["max_output_tokens"] = max(1, int(max_tokens))
    headers = {"Authorization": f"Bearer {openai_api_key}"}
    base_url = str(getattr(prov, "OPENAI_BASE_URL", OPENAI_BASE_URL))
    timeout = float(getattr(prov, "OPENAI_TIMEOUT_SECONDS", OPENAI_TIMEOUT_SECONDS))
    response = await pkg._post_with_retry(
        f"{base_url}/responses",
        json_payload=payload,
        headers=headers,
        timeout=_timeout_for_call(call_context, timeout),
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
        input_details = (
            usage.get("input_tokens_details") or usage.get("prompt_tokens_details") or {}
        )
        if isinstance(input_details, dict):
            parsed["__cached_input_tokens__"] = int(
                input_details.get("cached_tokens", 0) or 0
            )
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
    prov = _providers_mod()
    pkg = prov._pkg()
    base_url = str(getattr(prov, "OLLAMA_BASE_URL", OLLAMA_BASE_URL))
    timeout = float(getattr(prov, "OLLAMA_TIMEOUT_SECONDS", OLLAMA_TIMEOUT_SECONDS))
    # Try Ollama native /api/chat first
    response = await pkg._post_with_retry(
        f"{base_url}/api/chat",
        json_payload=payload,
        headers={"Content-Type": "application/json"},
        timeout=timeout,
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
            f"{base_url}/v1/chat/completions",
            json_payload=payload,
            headers={"Content-Type": "application/json"},
            timeout=timeout,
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


def _resolve_anthropic_thinking_budget(eff_max_tokens: int) -> int | None:
    level = (current_thinking_level.get() or "").strip().lower()
    if level in {"medium", "high"}:
        return 4096 if level == "high" else 2048
    env_mode = os.getenv("ANTHROPIC_THINKING_MODE", "").strip().lower()
    if env_mode in {"1", "true", "yes", "enabled", "on"}:
        try:
            budget = max(1024, int(os.getenv("ANTHROPIC_THINKING_BUDGET_TOKENS", "2048")))
        except ValueError:
            budget = 2048
        if eff_max_tokens > budget:
            return budget
    return None


async def _call_anthropic(
    model: str,
    prompt: str,
    *,
    call_context: str,
    system_prompt: str | None = None,
    max_tokens: int = 900,
) -> dict[str, Any] | None:
    from .config import current_vault_secrets

    prov = _providers_mod()
    pkg = prov._pkg()
    vault_map = current_vault_secrets.get() or {}
    anthropic_api_key = vault_map.get("anthropic_api_key") or pkg.ANTHROPIC_API_KEY
    if not anthropic_api_key:
        _LAST_NON_PROVIDER_FAILURE.set("missing_api_key")
        return None
    canonical_model = _canonical_model_name("anthropic", model)
    # Keep ephemeral prompt caching strictly on the stable system prompt,
    # never on dynamic per-call user turns (which otherwise incur 1.25x write surcharge).
    eff_max_tokens = max(1, int(max_tokens))
    payload: dict[str, Any] = {
        "model": canonical_model,
        "max_tokens": eff_max_tokens,
        "messages": [{"role": "user", "content": prompt}],
    }
    thinking_budget = _resolve_anthropic_thinking_budget(eff_max_tokens)
    if thinking_budget is not None:
        payload["thinking"] = {"type": "enabled", "budget_tokens": thinking_budget}
        payload["max_tokens"] = max(eff_max_tokens, thinking_budget + 2048)
    if system_prompt:
        payload["system"] = [
            {"type": "text", "text": system_prompt, "cache_control": {"type": "ephemeral"}}
        ]
    version = str(getattr(prov, "ANTHROPIC_VERSION", ANTHROPIC_VERSION))
    base_url = str(getattr(prov, "ANTHROPIC_BASE_URL", ANTHROPIC_BASE_URL))
    timeout = float(getattr(prov, "ANTHROPIC_TIMEOUT_SECONDS", ANTHROPIC_TIMEOUT_SECONDS))
    headers = {
        "x-api-key": anthropic_api_key,
        "anthropic-version": version,
        "anthropic-beta": "prompt-caching-2024-07-31",
        "content-type": "application/json",
    }
    response = await pkg._post_with_retry(
        f"{base_url}/messages",
        json_payload=payload,
        headers=headers,
        timeout=_timeout_for_call(call_context, timeout),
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
        parsed["__cached_input_tokens__"] = int(
            usage.get("cache_read_input_tokens", 0) or 0
        )
        parsed["__cache_write_tokens__"] = int(
            usage.get("cache_creation_input_tokens", 0) or 0
        )
    return parsed
