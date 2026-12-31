"""Google Gemini provider client, explicit context caching, and grounding helpers."""

from __future__ import annotations

import asyncio
import functools
import hashlib
import logging
import re
import time
from typing import Any

from .capabilities import _canonical_model_name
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
    _LAST_NON_PROVIDER_FAILURE,
    _LAST_REPLY_TRUNCATED,
    _TRUNCATED_FINISH_REASONS,
    _repair_leaked_literal_escapes_in_code,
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
_GEMINI_MAX_UNSUPPORTED_ENTRIES = 256
_GEMINI_KEY_FINGERPRINT_CACHE: dict[str, str] = {}


def _prune_gemini_cache_bookkeeping(now: float) -> None:
    expired_unsupported = [
        k for k, until in _GEMINI_EXPLICIT_CACHE_UNSUPPORTED.items() if until <= now
    ]
    for k in expired_unsupported:
        _GEMINI_EXPLICIT_CACHE_UNSUPPORTED.pop(k, None)
    if len(_GEMINI_EXPLICIT_CACHE_UNSUPPORTED) > _GEMINI_MAX_UNSUPPORTED_ENTRIES:
        oldest = sorted(
            _GEMINI_EXPLICIT_CACHE_UNSUPPORTED.items(), key=lambda item: item[1]
        )[: len(_GEMINI_EXPLICIT_CACHE_UNSUPPORTED) - _GEMINI_MAX_UNSUPPORTED_ENTRIES]
        for k, _ in oldest:
            _GEMINI_EXPLICIT_CACHE_UNSUPPORTED.pop(k, None)
    if len(_GEMINI_CACHE_LOCKS) > _GEMINI_MAX_EXPLICIT_CACHES * 2:
        stale_locks = [
            k
            for k, lock in list(_GEMINI_CACHE_LOCKS.items())
            if k not in _GEMINI_EXPLICIT_CACHES and not lock.locked()
        ]
        for lock_key in stale_locks[: len(_GEMINI_CACHE_LOCKS) - _GEMINI_MAX_EXPLICIT_CACHES]:
            _GEMINI_CACHE_LOCKS.pop(lock_key, None)


async def _delete_gemini_explicit_cache(
    *,
    pkg: Any,
    base_url: str,
    cache_name: str,
    gemini_api_key: str,
    timeout: float,
) -> None:
    if not cache_name.startswith("cachedContents/"):
        return
    try:
        async with pkg.httpx.AsyncClient(timeout=min(15.0, timeout)) as client:
            await client.delete(
                f"{base_url.rstrip('/')}/{cache_name}",
                headers={"x-goog-api-key": gemini_api_key},
            )
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("Best-effort Gemini cache DELETE skipped for %s: %s", cache_name, exc)


def _providers_mod() -> Any:
    from . import providers as mod

    return mod


def reset_gemini_explicit_caches() -> None:
    """Clear in-process explicit Gemini context caches (used by tests)."""
    _GEMINI_EXPLICIT_CACHES.clear()
    _GEMINI_EXPLICIT_CACHE_UNSUPPORTED.clear()
    _GEMINI_EXPLICIT_CACHE_UNSUPPORTED_MODELS.clear()
    _GEMINI_CACHE_LOCKS.clear()
    _GEMINI_KEY_FINGERPRINT_CACHE.clear()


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


_GEMINI_CACHE_TRANSIENT_BACKOFF_SECONDS = 60
_GEMINI_CACHE_ERROR_BACKOFF_SECONDS = 1800
_GEMINI_ERROR_SECRET_RE = re.compile(
    r"(AIza[0-9A-Za-z_\-]{10,}|sk-[0-9A-Za-z_\-]{8,}|Bearer\s+[A-Za-z0-9._\-]+)"
)
_GEMINI_ERROR_QUERY_KEY_RE = re.compile(r"([?&](?:key|api_key|token)=)[^&\s\"']+", re.IGNORECASE)
_GEMINI_MODEL_CACHE_UNSUPPORTED_RE = re.compile(
    r"(?:"
    r"(?:explicit\s+|context\s+)?cach(?:e|ing)\s+(?:is\s+)?not\s+supported\s+for"
    r"|cachedcontent(?:s)?\s+(?:is|are)\s+not\s+supported\s+for"
    r"|not\s+supported\s+for\s+(?:this\s+)?model"
    r"|does\s+not\s+support\s+(?:explicit\s+|context\s+)?cach(?:e|ing)"
    r")",
    re.IGNORECASE,
)
_GEMINI_CACHE_CONTENTS_REQUIRED_RE = re.compile(
    r"\bcontents\b|\bat\s+least\s+one\s+content\b"
    r"|\bcontent\s+(?:is\s+required|must\s+not\s+be\s+empty|field\s+is\s+required)\b",
    re.IGNORECASE,
)


def _sanitize_gemini_error_body(resp: Any, *, max_chars: int = 400) -> str:
    """Return a whitespace-collapsed, secret-redacted snippet of a Gemini error body."""
    try:
        raw = str(resp.text or "")
    except Exception:  # noqa: BLE001
        return "<unreadable body>"
    collapsed = " ".join(raw.split())
    redacted = _GEMINI_ERROR_SECRET_RE.sub("[redacted]", collapsed)
    redacted = _GEMINI_ERROR_QUERY_KEY_RE.sub(r"\1[redacted]", redacted)
    return redacted[:max_chars]


def _is_gemini_model_cache_unsupported(err_body: str) -> bool:
    """True only when the API explicitly rejects caching for the model itself."""
    return bool(_GEMINI_MODEL_CACHE_UNSUPPORTED_RE.search(err_body or ""))


def _should_retry_cache_with_contents(err_body: str) -> bool:
    """True when a 400 response indicates ``contents`` must accompany ``systemInstruction``."""
    return bool(_GEMINI_CACHE_CONTENTS_REQUIRED_RE.search(err_body or ""))


async def _send_gemini_cache_create(
    *,
    pkg: Any,
    cache_url: str,
    model: str,
    prefix_sha: str,
    system_prompt: str,
    ttl_str: str,
    headers: dict[str, str],
    gemini_timeout: float,
    call_context: str,
) -> Any:
    model_id = str(model or "").strip().removeprefix("models/")
    cache_payload: dict[str, Any] = {
        "model": f"models/{model_id}",
        "displayName": f"thefactory-{prefix_sha}",
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "ttl": ttl_str,
    }
    resp = await pkg._post_with_retry(
        cache_url, json_payload=cache_payload, headers=headers,
        timeout=min(60.0, gemini_timeout), call_context=f"{call_context} gemini cache-create",
    )
    if resp is None or resp.status_code != 400:
        return resp
    err_text = _sanitize_gemini_error_body(resp, max_chars=400)
    if not _should_retry_cache_with_contents(err_text):
        return resp
    fallback_payload: dict[str, Any] = {
        "model": f"models/{model_id}",
        "displayName": f"thefactory-{prefix_sha}",
        "systemInstruction": {
            "parts": [{"text": "Follow all role, architecture, and mission contract instructions in the cached context below."}]
        },
        "contents": [{"role": "user", "parts": [{"text": system_prompt}]}],
        "ttl": ttl_str,
    }
    return await pkg._post_with_retry(
        cache_url, json_payload=fallback_payload, headers=headers,
        timeout=min(60.0, gemini_timeout), call_context=f"{call_context} gemini cache-create-contents",
    )


def _lookup_gemini_cache(
    cache_key: tuple[str, str, str], unsupported_key: tuple[str, str], model: str
) -> tuple[str | None, bool]:
    now = time.monotonic()
    cached = _GEMINI_EXPLICIT_CACHES.get(cache_key)
    if cached and cached[1] > now:
        return cached[0], True
    if model in _GEMINI_EXPLICIT_CACHE_UNSUPPORTED_MODELS:
        return None, True
    unsupported_until = _GEMINI_EXPLICIT_CACHE_UNSUPPORTED.get(unsupported_key)
    if unsupported_until and unsupported_until > now:
        return None, True
    return None, False


def _handle_gemini_cache_error(
    resp: Any, model: str, prefix_sha: str, unsupported_key: tuple[str, str], call_context: str
) -> None:
    if resp is None:
        LOGGER.warning(
            "%s gemini explicit cache transport error model=%s prefix_sha=%s; backing off %ds",
            call_context, model, prefix_sha, _GEMINI_CACHE_TRANSIENT_BACKOFF_SECONDS,
        )
        _GEMINI_EXPLICIT_CACHE_UNSUPPORTED[unsupported_key] = (
            time.monotonic() + _GEMINI_CACHE_TRANSIENT_BACKOFF_SECONDS
        )
        return
    err_body = _sanitize_gemini_error_body(resp, max_chars=400)
    status_code = int(getattr(resp, "status_code", 0) or 0)
    if status_code >= 500 or status_code == 429:
        LOGGER.warning(
            "%s gemini explicit cache transient error status=%s model=%s prefix_sha=%s body=%s; backing off %ds",
            call_context, status_code, model, prefix_sha, err_body, _GEMINI_CACHE_TRANSIENT_BACKOFF_SECONDS,
        )
        _GEMINI_EXPLICIT_CACHE_UNSUPPORTED[unsupported_key] = (
            time.monotonic() + _GEMINI_CACHE_TRANSIENT_BACKOFF_SECONDS
        )
    elif _is_gemini_model_cache_unsupported(err_body):
        _GEMINI_EXPLICIT_CACHE_UNSUPPORTED_MODELS.add(model)
        LOGGER.info(
            "%s gemini explicit cache not supported for model=%s (status=%s body=%s); using inline systemInstruction for process lifetime",
            call_context, model, status_code, err_body,
        )
    else:
        LOGGER.warning(
            "%s gemini explicit cache failed status=%s model=%s prefix_sha=%s body=%s",
            call_context, status_code, model, prefix_sha, err_body,
        )
        _GEMINI_EXPLICIT_CACHE_UNSUPPORTED[unsupported_key] = (
            time.monotonic() + _GEMINI_CACHE_ERROR_BACKOFF_SECONDS
        )


@functools.lru_cache(maxsize=64)
def _gemini_key_fingerprint(gemini_api_key: str) -> str:
    """Domain-separated PBKDF2-SHA256 fingerprint for operator API-key-scoped cache keys."""
    return hashlib.pbkdf2_hmac(
        "sha256",
        gemini_api_key.encode("utf-8"),
        b"thefactory:gemini-cache-key:v1",
        100_000,
    ).hex()[:8]


async def _gemini_key_fingerprint_async(gemini_api_key: str) -> str:
    """Offload PBKDF2-SHA256 derivation off the event loop on first cache miss."""
    cached = _GEMINI_KEY_FINGERPRINT_CACHE.get(gemini_api_key)
    if cached is not None:
        return cached
    fp = await asyncio.to_thread(_gemini_key_fingerprint, gemini_api_key)
    if len(_GEMINI_KEY_FINGERPRINT_CACHE) >= 64:
        _GEMINI_KEY_FINGERPRINT_CACHE.pop(next(iter(_GEMINI_KEY_FINGERPRINT_CACHE)), None)
    _GEMINI_KEY_FINGERPRINT_CACHE[gemini_api_key] = fp
    return fp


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
    ttl_seconds = int(getattr(prov, "GEMINI_EXPLICIT_CACHE_TTL_SECONDS", GEMINI_EXPLICIT_CACHE_TTL_SECONDS))
    base_url = str(getattr(prov, "GEMINI_BASE_URL", GEMINI_BASE_URL))
    gemini_timeout = float(getattr(prov, "GEMINI_TIMEOUT_SECONDS", GEMINI_TIMEOUT_SECONDS))
    _prune_gemini_cache_bookkeeping(time.monotonic())
    key_fingerprint = await _gemini_key_fingerprint_async(gemini_api_key)
    cache_key = (model, prefix_sha, key_fingerprint)
    unsupported_key = (model, prefix_sha)

    hit, done = _lookup_gemini_cache(cache_key, unsupported_key, model)
    if done:
        return hit
    lock = _GEMINI_CACHE_LOCKS.setdefault(cache_key, asyncio.Lock())
    async with lock:
        hit, done = _lookup_gemini_cache(cache_key, unsupported_key, model)
        if done:
            return hit
        resp = await _send_gemini_cache_create(
            pkg=prov._pkg(), cache_url=f"{base_url}/cachedContents", model=model,
            prefix_sha=prefix_sha, system_prompt=system_prompt, ttl_str=f"{ttl_seconds}s",
            headers={"content-type": "application/json", "x-goog-api-key": gemini_api_key},
            gemini_timeout=gemini_timeout, call_context=call_context,
        )
        if resp is None or resp.status_code >= 400:
            _handle_gemini_cache_error(resp, model, prefix_sha, unsupported_key, call_context)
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
        evicted_name = ""
        if len(_GEMINI_EXPLICIT_CACHES) >= _GEMINI_MAX_EXPLICIT_CACHES:
            oldest_key = min(
                _GEMINI_EXPLICIT_CACHES, key=lambda k: _GEMINI_EXPLICIT_CACHES[k][1]
            )
            evicted = _GEMINI_EXPLICIT_CACHES.pop(oldest_key, None)
            _GEMINI_CACHE_LOCKS.pop(oldest_key, None)
            if evicted:
                evicted_name = evicted[0]
        _GEMINI_EXPLICIT_CACHES[cache_key] = (
            cache_name,
            time.monotonic() + max(60, ttl_seconds - 60),
        )
        if evicted_name:
            await _delete_gemini_explicit_cache(
                pkg=prov._pkg(),
                base_url=base_url,
                cache_name=evicted_name,
                gemini_api_key=gemini_api_key,
                timeout=gemini_timeout,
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


def _parse_gemini_prompt_parts(prompt: str) -> list[dict[str, Any]]:
    pattern = re.compile(r"data:((?:image|application)/[a-zA-Z0-9.+-]+);base64,([a-zA-Z0-9+/=\s]+)")
    last_idx = 0
    gemini_parts: list[dict[str, Any]] = []
    for match in pattern.finditer(prompt):
        start, end = match.span()
        if text_before := prompt[last_idx:start].strip():
            gemini_parts.append({"text": text_before})
        gemini_parts.append({"inlineData": {"mimeType": match.group(1), "data": re.sub(r"\s+", "", match.group(2))}})
        last_idx = end
    if text_after := prompt[last_idx:].strip():
        gemini_parts.append({"text": text_after})
    return gemini_parts or [{"text": prompt}]


def _build_gemini_generation_config(
    *,
    model: str,
    is_codegen: bool,
    thinking_level: str,
    grounding_requested: bool,
    max_tokens: int | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]] | None]:
    from .capabilities import get_model_capabilities
    from .config import (
        LLM_CODEGEN_MAX_OUTPUT_TOKENS,
        LLM_CODEGEN_THINKING_LEVEL,
        current_thinking_level,
    )

    model_caps = get_model_capabilities("gemini", model)
    valid_levels = {"minimal", "low", "medium", "high"}
    override_thinking = (current_thinking_level.get() or "").strip().lower()
    if not is_codegen:
        eff_thinking = override_thinking if override_thinking in valid_levels else thinking_level
        cfg: dict[str, Any] = {"thinkingConfig": {"thinkingLevel": eff_thinking}}
        if max_tokens is not None:
            cap_limit = int(model_caps.max_output_tokens or max_tokens)
            cfg["maxOutputTokens"] = min(max(1, int(max_tokens)), cap_limit)
    else:
        cap_limit = int(model_caps.max_output_tokens or LLM_CODEGEN_MAX_OUTPUT_TOKENS)
        configured_codegen_max = max(1, int(LLM_CODEGEN_MAX_OUTPUT_TOKENS))
        desired_max = int(max_tokens) if max_tokens is not None else configured_codegen_max
        eff_thinking = (
            override_thinking if override_thinking in valid_levels else LLM_CODEGEN_THINKING_LEVEL
        )
        # Thinking tokens count against maxOutputTokens on Gemini 4+. Callers like
        # generators.py pass max_tokens=16384 as a legacy ceiling, which lets
        # medium/high thinking exhaust the entire budget and return 0 visible chars.
        target_floor = min(cap_limit, configured_codegen_max)
        if eff_thinking in {"medium", "high"} and desired_max < target_floor:
            desired_max = target_floor
        max_output_tokens = min(max(1, desired_max), cap_limit)
        # When the model's hard cap leaves tight room, step down thinking level
        # so code output always has guaranteed headroom.
        if max_output_tokens <= 8192 and eff_thinking in {"medium", "high"}:
            eff_thinking = "low"
        elif max_output_tokens < 32768 and eff_thinking == "high":
            eff_thinking = "medium"
        cfg = {"thinkingConfig": {"thinkingLevel": eff_thinking}, "maxOutputTokens": max_output_tokens}
    tools: list[dict[str, Any]] | None = [{"google_search": {}}] if grounding_requested else None
    return cfg, tools


async def _post_gemini_with_cache_fallback(
    *,
    pkg: Any,
    base_url: str,
    model: str,
    payload: dict[str, Any],
    system_prompt: str | None,
    gemini_api_key: str,
    gemini_timeout: float,
    call_context: str,
    explicit_cache_name: str | None,
    explicit_cache_key: tuple[str, str, str] | None,
    prefix_sha: str,
) -> Any:
    url = f"{base_url}/models/{model}:generateContent"
    headers = {"content-type": "application/json", "x-goog-api-key": gemini_api_key}
    timeout = _timeout_for_call(call_context, gemini_timeout)
    response = await pkg._post_with_retry(
        url, json_payload=payload, headers=headers, timeout=timeout, call_context=f"{call_context} gemini"
    )
    if not (explicit_cache_name and response is not None and response.status_code in {400, 404}):
        return response
    try:
        err_body = response.text[:240]
    except Exception:  # noqa: BLE001
        err_body = "<unreadable body>"
    LOGGER.warning(
        "%s gemini cachedContent %s rejected (status=%s); falling back to inline systemInstruction: %s",
        call_context, explicit_cache_name, response.status_code, err_body,
    )
    if explicit_cache_key is not None:
        _GEMINI_EXPLICIT_CACHES.pop(explicit_cache_key, None)
    if response.status_code == 400:
        _GEMINI_EXPLICIT_CACHE_UNSUPPORTED[(model, prefix_sha)] = time.monotonic() + 1800
    payload.pop("cachedContent", None)
    if system_prompt:
        payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}
    return await pkg._post_with_retry(
        url, json_payload=payload, headers=headers, timeout=timeout, call_context=f"{call_context} gemini inline-fallback"
    )


async def _run_gemini_continuations(
    *,
    pkg: Any,
    base_url: str,
    model: str,
    payload: dict[str, Any],
    gemini_parts: list[dict[str, Any]],
    gemini_api_key: str,
    gemini_timeout: float,
    call_context: str,
    body: Any,
    text: str | None,
    raw_text: str,
    finish_reason: str | None,
    accum_cached: int,
) -> tuple[Any, str | None, dict[str, Any] | None, int]:
    combined = raw_text
    parsed: dict[str, Any] | None = None
    if finish_reason in _TRUNCATED_FINISH_REASONS and not combined.strip():
        raw_usage = body.get("usageMetadata") if isinstance(body, dict) else None
        usage: dict[str, Any] = raw_usage if isinstance(raw_usage, dict) else {}
        gen_cfg = payload.get("generationConfig") if isinstance(payload, dict) else {}
        think_cfg = gen_cfg.get("thinkingConfig") if isinstance(gen_cfg, dict) else {}
        LOGGER.warning(
            "%s gemini starved output (chars=0 finish=%s output_tokens=%s thinking_tokens=%s max_output_tokens=%s thinking_level=%s); skipping blind continuations",
            call_context,
            finish_reason,
            usage.get("candidatesTokenCount"),
            usage.get("thoughtsTokenCount"),
            gen_cfg.get("maxOutputTokens") if isinstance(gen_cfg, dict) else None,
            think_cfg.get("thinkingLevel") if isinstance(think_cfg, dict) else None,
        )
        _LAST_REPLY_TRUNCATED.set(True)
        return body, text, None, accum_cached
    for round_index in range(1, _CODEGEN_MAX_CONTINUATIONS + 1):
        continuation_payload = {
            **payload,
            "contents": [
                {"role": "user", "parts": gemini_parts},
                {"role": "model", "parts": [{"text": combined}]},
                {
                    "role": "user",
                    "parts": [{"text": (
                        "Your previous reply was cut off. Continue EXACTLY where it stopped: "
                        "output only the remaining characters of the same JSON, with no repetition, "
                        "preamble, or code fences."
                    )}],
                },
            ],
        }
        more = await pkg._post_with_retry(
            f"{base_url}/models/{model}:generateContent",
            json_payload=continuation_payload,
            headers={"content-type": "application/json", "x-goog-api-key": gemini_api_key},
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
        more_meta = more_body.get("usageMetadata") if isinstance(more_body, dict) else None
        if isinstance(more_meta, dict):
            accum_cached += _extract_gemini_cached_tokens(more_meta)
        combined += more_text
        parsed = _extract_decision_payload(combined)
        LOGGER.info(
            "%s gemini continuation %d added %d chars (finish=%s, parsed=%s)",
            call_context, round_index, len(more_text), finish_reason, isinstance(parsed, dict),
        )
        if not more_text and finish_reason in _TRUNCATED_FINISH_REASONS:
            LOGGER.warning(
                "%s gemini continuation %d added 0 chars (finish=%s); aborting remaining continuations",
                call_context, round_index, finish_reason,
            )
            _LAST_REPLY_TRUNCATED.set(True)
            return more_body, combined, parsed, accum_cached
        if isinstance(parsed, dict) or finish_reason not in _TRUNCATED_FINISH_REASONS:
            return more_body, combined, parsed, accum_cached
    if not isinstance(parsed, dict) and finish_reason in _TRUNCATED_FINISH_REASONS:
        _LAST_REPLY_TRUNCATED.set(True)
    return body, text, parsed, accum_cached


def _attach_gemini_usage_metadata(
    *,
    parsed: dict[str, Any],
    body: Any,
    accum_cached: int,
    is_codegen: bool,
    call_context: str,
    prefix_sha: str,
    prefix_chars: int,
    grounding_requested: bool,
    prov: Any,
) -> None:
    meta = body.get("usageMetadata") or {}
    prompt_tokens = int(meta.get("promptTokenCount", 0) or 0)
    cached_tokens = max(_extract_gemini_cached_tokens(meta), accum_cached)
    parsed["__input_tokens__"] = prompt_tokens
    parsed["__output_tokens__"] = int(meta.get("candidatesTokenCount", 0) or 0)
    parsed["__thinking_tokens__"] = int(meta.get("thoughtsTokenCount", 0) or 0)
    parsed["__cached_input_tokens__"] = cached_tokens
    if is_codegen:
        LOGGER.debug(
            "%s gemini codegen cache stats: prompt_tokens=%d cached=%d prefix_sha=%s prefix_chars=%d",
            call_context, prompt_tokens, cached_tokens, prefix_sha, prefix_chars,
        )
    if prompt_tokens >= 4096 and cached_tokens == 0:
        LOGGER.info(
            "%s gemini prompt_tokens=%d cached=0 prefix_sha=%s prefix_chars=%d usage_keys=%s",
            call_context, prompt_tokens, prefix_sha, prefix_chars,
            sorted(meta.keys()) if isinstance(meta, dict) else [],
        )
    if grounding_requested:
        parsed["__grounding_sources__"] = prov._extract_gemini_grounding_sources(body)


def _recover_or_warn_gemini_reply(
    *,
    body: Any,
    text: str | None,
    is_codegen: bool,
    call_context: str,
    grounding_requested: bool,
) -> dict[str, Any] | None:
    if is_codegen and text and (recovered := extract_recovered_file_content(text)):
        recovered = _repair_leaked_literal_escapes_in_code(recovered)
        LOGGER.info("%s gemini recovered raw/fenced source (%d chars) after JSON parse failure", call_context, len(recovered))
        return {"generated_code": recovered, "code": recovered, "_recovered_from_raw": True}
    candidate = (body.get("candidates") or [{}])[0] if isinstance(body, dict) else {}
    raw_usage = body.get("usageMetadata") if isinstance(body, dict) else None
    usage: dict[str, Any] = raw_usage if isinstance(raw_usage, dict) else {}
    LOGGER.warning(
        "%s gemini reply was not a JSON object (chars=%d finish=%s grounded=%s output_tokens=%s thinking_tokens=%s)",
        call_context, len(text or ""),
        candidate.get("finishReason") if isinstance(candidate, dict) else None,
        grounding_requested, usage.get("candidatesTokenCount"), usage.get("thoughtsTokenCount"),
    )
    return None


async def _build_gemini_request_payload(
    *,
    prov: Any,
    model: str,
    prompt: str,
    system_prompt: str | None,
    gemini_api_key: str,
    call_context: str,
    is_codegen: bool,
    grounding_requested: bool,
    cache_enabled: bool,
    cache_min_chars: int,
    thinking_level: str,
    prefix_sha: str,
    prefix_chars: int,
    max_tokens: int | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]], str | None, tuple[str, str, str] | None]:
    gemini_parts = _parse_gemini_prompt_parts(prompt)
    explicit_cache_name: str | None = None
    explicit_cache_key: tuple[str, str, str] | None = None
    if is_codegen and system_prompt and not grounding_requested and cache_enabled and prefix_chars >= cache_min_chars:
        key_fp = await _gemini_key_fingerprint_async(gemini_api_key)
        explicit_cache_key = (model, prefix_sha, key_fp)
        explicit_cache_name = await prov._get_or_create_gemini_explicit_cache(
            model=model, system_prompt=system_prompt, prefix_sha=prefix_sha,
            gemini_api_key=gemini_api_key, call_context=call_context,
        )
    payload: dict[str, Any] = {"contents": [{"role": "user", "parts": gemini_parts}]}
    if explicit_cache_name:
        payload["cachedContent"] = explicit_cache_name
    elif system_prompt:
        payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}
    gen_cfg, tools = _build_gemini_generation_config(
        model=model,
        is_codegen=is_codegen,
        thinking_level=thinking_level,
        grounding_requested=grounding_requested,
        max_tokens=max_tokens,
    )
    payload["generationConfig"] = gen_cfg
    if tools is not None:
        payload["tools"] = tools
    return payload, gemini_parts, explicit_cache_name, explicit_cache_key


def _parse_gemini_json_response(response: Any, call_context: str) -> Any | None:
    if response is None:
        return None
    if response.status_code >= 400:
        try:
            err_text = response.text[:300]
        except Exception:  # noqa: BLE001
            err_text = "<unreadable body>"
        LOGGER.warning("%s gemini status=%s body=%s", call_context, response.status_code, err_text)
        return None
    try:
        return response.json()
    except ValueError:
        return None


async def _call_gemini(
    model: str,
    prompt: str,
    *,
    call_context: str,
    system_prompt: str | None = None,
    max_tokens: int | None = None,
) -> dict[str, Any] | None:
    from .config import current_vault_secrets, grounding_allowed

    prov = _providers_mod()
    pkg = prov._pkg()
    cache_enabled = bool(getattr(prov, "GEMINI_EXPLICIT_CACHE_ENABLED", GEMINI_EXPLICIT_CACHE_ENABLED))
    cache_min_chars = int(getattr(prov, "GEMINI_EXPLICIT_CACHE_MIN_CHARS", GEMINI_EXPLICIT_CACHE_MIN_CHARS))
    base_url = str(getattr(prov, "GEMINI_BASE_URL", GEMINI_BASE_URL))
    gemini_timeout = float(getattr(prov, "GEMINI_TIMEOUT_SECONDS", GEMINI_TIMEOUT_SECONDS))
    thinking_level = str(getattr(prov, "_GEMINI_THINKING_LEVEL", _GEMINI_THINKING_LEVEL))
    if str(model or "").strip().lower() in {"", "auto", "tiered", "gemini-4-tiered"}:
        model = "gemini-4-neon"
    model = _canonical_model_name("gemini", model)
    gemini_api_key = (current_vault_secrets.get() or {}).get("gemini_api_key") or pkg.GEMINI_API_KEY
    if not gemini_api_key:
        _LAST_NON_PROVIDER_FAILURE.set("missing_api_key")
        return None
    is_codegen = "codegen" in str(call_context or "").lower()
    grounding_requested = grounding_allowed()
    prefix_chars = len(system_prompt) if system_prompt else 0
    prefix_sha = hashlib.sha256(system_prompt.encode("utf-8")).hexdigest()[:12] if system_prompt else "none"
    payload, gemini_parts, explicit_cache_name, explicit_cache_key = await _build_gemini_request_payload(
        prov=prov, model=model, prompt=prompt, system_prompt=system_prompt, gemini_api_key=gemini_api_key,
        call_context=call_context, is_codegen=is_codegen, grounding_requested=grounding_requested,
        cache_enabled=cache_enabled, cache_min_chars=cache_min_chars, thinking_level=thinking_level,
        prefix_sha=prefix_sha, prefix_chars=prefix_chars, max_tokens=max_tokens,
    )
    response = await _post_gemini_with_cache_fallback(
        pkg=pkg, base_url=base_url, model=model, payload=payload, system_prompt=system_prompt,
        gemini_api_key=gemini_api_key, gemini_timeout=gemini_timeout, call_context=call_context,
        explicit_cache_name=explicit_cache_name, explicit_cache_key=explicit_cache_key, prefix_sha=prefix_sha,
    )
    body = _parse_gemini_json_response(response, call_context)
    if body is None:
        return None
    text = _extract_gemini_text(body)
    parsed = _extract_decision_payload(text)
    _LAST_REPLY_TRUNCATED.set(False)
    raw_text, finish_reason = _gemini_raw_text(body)
    accum_cached = _extract_gemini_cached_tokens(body.get("usageMetadata") if isinstance(body, dict) else None)
    if is_codegen and not isinstance(parsed, dict) and finish_reason in _TRUNCATED_FINISH_REASONS:
        body, text, parsed, accum_cached = await _run_gemini_continuations(
            pkg=pkg, base_url=base_url, model=model, payload=payload, gemini_parts=gemini_parts,
            gemini_api_key=gemini_api_key, gemini_timeout=gemini_timeout, call_context=call_context,
            body=body, text=text, raw_text=raw_text, finish_reason=finish_reason, accum_cached=accum_cached,
        )
    if not isinstance(parsed, dict):
        parsed = _recover_or_warn_gemini_reply(
            body=body, text=text, is_codegen=is_codegen, call_context=call_context,
            grounding_requested=grounding_requested,
        )
    if isinstance(parsed, dict):
        _attach_gemini_usage_metadata(
            parsed=parsed, body=body, accum_cached=accum_cached, is_codegen=is_codegen,
            call_context=call_context, prefix_sha=prefix_sha, prefix_chars=prefix_chars,
            grounding_requested=grounding_requested, prov=prov,
        )
    return parsed
