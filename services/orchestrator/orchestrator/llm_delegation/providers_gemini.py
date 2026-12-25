"""Google Gemini provider client, explicit context caching, and grounding helpers."""

from __future__ import annotations

import asyncio
import hashlib
import importlib
import logging
import re
import time
from typing import Any

from .config import (
    _GEMINI_THINKING_LEVEL,
    GEMINI_BASE_URL,
    GEMINI_EXPLICIT_CACHE_ENABLED,
    GEMINI_EXPLICIT_CACHE_MIN_CHARS,
    GEMINI_EXPLICIT_CACHE_TTL_SECONDS,
    GEMINI_TIMEOUT_SECONDS,
)
from .providers_http import (
    _CODEGEN_MAX_CONTINUATIONS,
    _LAST_REPLY_TRUNCATED,
    _TRUNCATED_FINISH_REASONS,
    _timeout_for_call,
)
from .text import (
    _extract_decision_payload,
    _extract_gemini_text,
    extract_recovered_file_content,
)

LOGGER = logging.getLogger(__name__)

_GEMINI_EXPLICIT_CACHES: dict[tuple[str, str, str], tuple[str, float]] = {}
_GEMINI_EXPLICIT_CACHE_UNSUPPORTED: dict[tuple[str, str], float] = {}
_GEMINI_EXPLICIT_CACHE_UNSUPPORTED_MODELS: set[str] = set()
_GEMINI_CACHE_LOCKS: dict[tuple[str, str, str], asyncio.Lock] = {}
_GEMINI_MAX_EXPLICIT_CACHES = 64


def _providers_mod() -> Any:
    return importlib.import_module(f"{__package__}.providers")


def reset_gemini_explicit_caches() -> None:
    """Clear in-process explicit Gemini context caches (used by tests)."""
    _GEMINI_EXPLICIT_CACHES.clear()
    _GEMINI_EXPLICIT_CACHE_UNSUPPORTED.clear()
    _GEMINI_EXPLICIT_CACHE_UNSUPPORTED_MODELS.clear()
    _GEMINI_CACHE_LOCKS.clear()


def _gemini_raw_text(body: dict[str, Any]) -> tuple[str, str | None]:
    """Concatenated text of the first candidate (unstripped) and its finish reason."""
    candidates = body.get("candidates") if isinstance(body, dict) else None
    if (
        not isinstance(candidates, list)
        or not candidates
        or not isinstance(candidates[0], dict)
    ):
        return "", None
    candidate = candidates[0]
    content = candidate.get("content")
    parts = content.get("parts") if isinstance(content, dict) else None
    text = "".join(
        str(part.get("text") or "")
        for part in (parts or [])
        if isinstance(part, dict) and not part.get("thought")
    )
    return text, candidate.get("finishReason")


async def _get_or_create_gemini_explicit_cache(
    *,
    model: str,
    system_prompt: str,
    prefix_sha: str,
    gemini_api_key: str,
    call_context: str,
) -> str | None:
    """Create or reuse a shared Gemini ``cachedContents`` handle for ``prefix_sha``."""
    prov = _providers_mod()
    ttl_seconds = int(
        getattr(prov, "GEMINI_EXPLICIT_CACHE_TTL_SECONDS", GEMINI_EXPLICIT_CACHE_TTL_SECONDS)
    )
    base_url = str(getattr(prov, "GEMINI_BASE_URL", GEMINI_BASE_URL))
    gemini_timeout = float(getattr(prov, "GEMINI_TIMEOUT_SECONDS", GEMINI_TIMEOUT_SECONDS))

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

        ttl_str = f"{ttl_seconds}s"
        headers = {"content-type": "application/json", "x-goog-api-key": gemini_api_key}
        cache_url = f"{base_url}/cachedContents"
        cache_payload: dict[str, Any] = {
            "model": f"models/{model}",
            "displayName": f"thefactory-{prefix_sha}",
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "ttl": ttl_str,
        }
        resp = await prov._pkg()._post_with_retry(
            cache_url,
            json_payload=cache_payload,
            headers=headers,
            timeout=min(60.0, gemini_timeout),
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
                resp = await prov._pkg()._post_with_retry(
                    cache_url,
                    json_payload=fallback_payload,
                    headers=headers,
                    timeout=min(60.0, gemini_timeout),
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
                    "%s gemini explicit cache not supported for model=%s; "
                    "using inline systemInstruction for process lifetime",
                    call_context,
                    model,
                )
            else:
                LOGGER.warning(
                    "%s gemini explicit cache failed status=%s model=%s "
                    "prefix_sha=%s body=%s",
                    call_context,
                    resp.status_code,
                    model,
                    prefix_sha,
                    err_body,
                )
                _GEMINI_EXPLICIT_CACHE_UNSUPPORTED[unsupported_key] = (
                    time.monotonic() + 1800
                )
            return None
        try:
            cache_body = resp.json()
        except ValueError:
            _GEMINI_EXPLICIT_CACHE_UNSUPPORTED[unsupported_key] = time.monotonic() + 1800
            return None
        cache_name = str(cache_body.get("name") or "").strip()
        if not cache_name.startswith("cachedContents/"):
            LOGGER.warning(
                "%s gemini explicit cache returned unexpected name=%r "
                "model=%s prefix_sha=%s",
                call_context,
                cache_name,
                model,
                prefix_sha,
            )
            _GEMINI_EXPLICIT_CACHE_UNSUPPORTED[unsupported_key] = time.monotonic() + 1800
            return None
        if len(_GEMINI_EXPLICIT_CACHES) >= _GEMINI_MAX_EXPLICIT_CACHES:
            oldest_key = min(
                _GEMINI_EXPLICIT_CACHES, key=lambda k: _GEMINI_EXPLICIT_CACHES[k][1]
            )
            _GEMINI_EXPLICIT_CACHES.pop(oldest_key, None)
        _GEMINI_EXPLICIT_CACHES[cache_key] = (
            cache_name,
            time.monotonic() + max(60, ttl_seconds - 60),
        )
        LOGGER.info(
            "%s gemini explicit cache created: name=%s model=%s prefix_sha=%s "
            "chars=%d usage=%s",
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
    from .config import current_vault_secrets, grounding_allowed

    prov = _providers_mod()
    pkg = prov._pkg()
    cache_enabled = bool(
        getattr(prov, "GEMINI_EXPLICIT_CACHE_ENABLED", GEMINI_EXPLICIT_CACHE_ENABLED)
    )
    cache_min_chars = int(
        getattr(prov, "GEMINI_EXPLICIT_CACHE_MIN_CHARS", GEMINI_EXPLICIT_CACHE_MIN_CHARS)
    )
    base_url = str(getattr(prov, "GEMINI_BASE_URL", GEMINI_BASE_URL))
    gemini_timeout = float(getattr(prov, "GEMINI_TIMEOUT_SECONDS", GEMINI_TIMEOUT_SECONDS))
    thinking_level = str(getattr(prov, "_GEMINI_THINKING_LEVEL", _GEMINI_THINKING_LEVEL))

    if str(model or "").strip().lower() in {"", "auto", "tiered", "gemini-4-tiered"}:
        model = "gemini-4-neon"
    vault_map = current_vault_secrets.get() or {}
    gemini_api_key = vault_map.get("gemini_api_key") or pkg.GEMINI_API_KEY
    if not gemini_api_key:
        return None
    # Parse prompt for base64 parts
    pattern = re.compile(
        r"data:((?:image|application)/[a-zA-Z0-9.+-]+);base64,([a-zA-Z0-9+/=\s]+)"
    )
    last_idx = 0
    gemini_parts = []

    for match in pattern.finditer(prompt):
        start, end = match.span()
        text_before = prompt[last_idx:start].strip()
        if text_before:
            gemini_parts.append({"text": text_before})

        mime_type = match.group(1)
        base64_data = re.sub(r"\s+", "", match.group(2))

        gemini_parts.append(
            {
                "inlineData": {
                    "mimeType": mime_type,
                    "data": base64_data,
                }
            }
        )
        last_idx = end

    text_after = prompt[last_idx:].strip()
    if text_after:
        gemini_parts.append({"text": text_after})

    if not gemini_parts:
        gemini_parts.append({"text": prompt})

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
        and cache_enabled
        and len(system_prompt) >= cache_min_chars
    ):
        key_fingerprint = hashlib.sha256(gemini_api_key.encode("utf-8")).hexdigest()[:8]
        explicit_cache_key = (model, _prefix_sha, key_fingerprint)
        explicit_cache_name = await prov._get_or_create_gemini_explicit_cache(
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
        "thinkingConfig": {"thinkingLevel": thinking_level},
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
            (current_thinking_level.get() or LLM_CODEGEN_THINKING_LEVEL).strip().lower()
        )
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
    response = await pkg._post_with_retry(
        f"{base_url}/models/{model}:generateContent",
        json_payload=payload,
        headers={"content-type": "application/json", "x-goog-api-key": gemini_api_key},
        timeout=_timeout_for_call(call_context, gemini_timeout),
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
            "%s gemini cachedContent %s rejected (status=%s); "
            "falling back to inline systemInstruction: %s",
            call_context,
            explicit_cache_name,
            response.status_code,
            err_body,
        )
        if explicit_cache_key is not None:
            _GEMINI_EXPLICIT_CACHES.pop(explicit_cache_key, None)
        if response.status_code == 400:
            _GEMINI_EXPLICIT_CACHE_UNSUPPORTED[(model, _prefix_sha)] = (
                time.monotonic() + 1800
            )
        explicit_cache_name = None
        payload.pop("cachedContent", None)
        if system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}
        response = await pkg._post_with_retry(
            f"{base_url}/models/{model}:generateContent",
            json_payload=payload,
            headers={"content-type": "application/json", "x-goog-api-key": gemini_api_key},
            timeout=_timeout_for_call(call_context, gemini_timeout),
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
        LOGGER.warning(
            "%s gemini status=%s body=%s", call_context, response.status_code, _body
        )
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
    if (
        is_codegen
        and not isinstance(parsed, dict)
        and finish_reason in _TRUNCATED_FINISH_REASONS
    ):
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
                                    "Your previous reply was cut off. Continue EXACTLY "
                                    "where it stopped: output only the remaining "
                                    "characters of the same JSON, with no repetition, "
                                    "preamble, or code fences."
                                )
                            }
                        ],
                    },
                ],
            }
            more = await pkg._post_with_retry(
                f"{base_url}/models/{model}:generateContent",
                json_payload=continuation_payload,
                headers={
                    "content-type": "application/json",
                    "x-goog-api-key": gemini_api_key,
                },
                timeout=_timeout_for_call(call_context, gemini_timeout),
                call_context=f"{call_context} gemini continuation {round_index}",
            )
            if more is None or more.status_code >= 400:
                break
            try:
                more_body = more.json()
            except ValueError:
                break
            more_text, finish_reason = _gemini_raw_text(more_body)
            _more_meta = (
                more_body.get("usageMetadata") if isinstance(more_body, dict) else None
            )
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
                    "%s gemini recovered raw/fenced source (%d chars) "
                    "after JSON parse failure",
                    call_context,
                    len(recovered),
                )
                parsed = {
                    "generated_code": recovered,
                    "code": recovered,
                    "_recovered_from_raw": True,
                }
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
                "%s gemini codegen cache stats: prompt_tokens=%d cached=%d "
                "prefix_sha=%s prefix_chars=%d",
                call_context,
                prompt_tokens,
                cached_tokens,
                _prefix_sha,
                _prefix_chars,
            )
        if prompt_tokens >= 4096 and cached_tokens == 0:
            LOGGER.info(
                "%s gemini prompt_tokens=%d cached=0 prefix_sha=%s "
                "prefix_chars=%d usage_keys=%s",
                call_context,
                prompt_tokens,
                _prefix_sha,
                _prefix_chars,
                sorted(meta.keys()) if isinstance(meta, dict) else [],
            )
        if grounding_requested:
            parsed["__grounding_sources__"] = prov._extract_gemini_grounding_sources(body)
    return parsed
