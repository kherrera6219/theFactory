"""Direct single-turn provider clients for OpenAI, Ollama/vLLM, and Anthropic."""

from __future__ import annotations

import importlib
import logging
import re
from typing import Any

from .config import (
    ANTHROPIC_BASE_URL,
    ANTHROPIC_TIMEOUT_SECONDS,
    ANTHROPIC_VERSION,
    OLLAMA_BASE_URL,
    OLLAMA_TIMEOUT_SECONDS,
    OPENAI_BASE_URL,
    OPENAI_TIMEOUT_SECONDS,
)
from .providers_http import _timeout_for_call
from .text import (
    _extract_anthropic_text,
    _extract_decision_payload,
    _extract_openai_text,
)

LOGGER = logging.getLogger(__name__)


def _providers_mod() -> Any:
    return importlib.import_module(f"{__package__}.providers")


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

    prov = _providers_mod()
    pkg = prov._pkg()
    vault_map = current_vault_secrets.get() or {}
    openai_api_key = vault_map.get("openai_api_key") or pkg.OPENAI_API_KEY
    if not openai_api_key:
        return None
    messages: list[dict[str, Any]] = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})

    # Regex to find: data:<mime>;base64,<data>
    pattern = re.compile(
        r"data:((?:image|application)/[a-zA-Z0-9.+-]+);base64,([a-zA-Z0-9+/=\s]+)"
    )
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
            openai_parts.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime_type};base64,{base64_data}"},
                }
            )
            has_media = True
        else:
            openai_parts.append(
                {"type": "text", "text": f"\n[Attached file: {mime_type}]\n"}
            )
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

    prov = _providers_mod()
    pkg = prov._pkg()
    vault_map = current_vault_secrets.get() or {}
    anthropic_api_key = vault_map.get("anthropic_api_key") or pkg.ANTHROPIC_API_KEY
    if not anthropic_api_key:
        return None
    # S4-01: Prompt cache optimization — mark the system prompt and first user
    # turn as ephemeral cache breakpoints for high-frequency CEO/PM calls.
    # The anthropic-beta header enables the prompt-caching feature.
    user_content: list[dict[str, Any]] | str
    if len(prompt) > 1024:
        # Only cache large prompts; small ones don't benefit enough to justify
        # the cache-write token overhead.
        user_content = [
            {"type": "text", "text": prompt, "cache_control": {"type": "ephemeral"}}
        ]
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
