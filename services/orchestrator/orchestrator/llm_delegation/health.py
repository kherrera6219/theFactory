from __future__ import annotations

import asyncio
import logging
import os
import threading
import time
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from .text import _clean_text

LOGGER = logging.getLogger(__name__)

_PROVIDER_HEALTH_WINDOW_SECONDS = 300.0
_PROVIDER_HEALTH_MAX_SAMPLES = 200
_CIRCUIT_LOCK = threading.Lock()
_provider_health_samples: dict[str, list[dict[str, Any]]] = defaultdict(list)

# ---------------------------------------------------------------------------
# Per-provider circuit breaker.
#
# When a provider returns enough consecutive non-retryable failures, the
# circuit "opens" and callers skip it (routing straight to the fallback
# provider) until a cooldown elapses. After the cooldown the circuit is
# "half-open": a single probe call is allowed through with a hard deadline
# (concurrent callers stay blocked until the probe settles or expires) and a
# success closes it again, while a failure re-opens it.
# ---------------------------------------------------------------------------
CIRCUIT_OPEN_THRESHOLD = max(1, int(os.getenv("CIRCUIT_FAILURE_THRESHOLD", "5")))
CIRCUIT_OPEN_SECONDS = max(1.0, float(os.getenv("CIRCUIT_RECOVERY_SECONDS", "60.0")))
HALF_OPEN_PROBE_SECONDS = 60.0

_provider_failures: dict[str, int] = {}
_provider_open_until: dict[str, float] = {}
_provider_half_open_deadlines: dict[str, float] = {}
_provider_half_open_in_flight: set[str] = set()
_circuit_redis_client: Any = None
_CIRCUIT_REDIS_PREFIX = "factory:cb:"
_CIRCUIT_REDIS_CACHE_TTL_SECONDS = max(
    0.5, float(os.getenv("CIRCUIT_REDIS_CACHE_TTL_SECONDS", "5.0"))
)
_redis_open_until_cache: dict[str, tuple[float | None, float]] = {}
_redis_refresh_in_flight: set[str] = set()
_background_tasks: set[asyncio.Task[Any]] = set()


def configure_circuit_breaker_redis(redis_client: Any | None) -> None:
    """Attach (or detach) an optional sync Redis client for shared circuit state.

    NOTE: Production defaults to per-replica in-memory breakers (this client is
    intentionally unwired by default). When a sync Redis client is attached,
    hot-path ``is_circuit_open()`` calls never perform blocking Redis I/O inside
    an active asyncio event loop; they consult a short-TTL in-memory snapshot
    and refresh via the event loop's executor.
    """
    global _circuit_redis_client
    with _CIRCUIT_LOCK:
        _circuit_redis_client = redis_client
        _redis_open_until_cache.clear()
        _redis_refresh_in_flight.clear()


def _running_event_loop() -> asyncio.AbstractEventLoop | None:
    try:
        return asyncio.get_running_loop()
    except RuntimeError:
        return None


def _dispatch_redis_write(coro_fn: Any, *args: Any) -> None:
    loop = _running_event_loop()
    if loop is None:
        coro_fn(*args)
        return
    task = loop.create_task(asyncio.to_thread(coro_fn, *args))
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)


def _redis_write_open_until(provider_name: str, open_until: float, ttl_seconds: float) -> None:
    client = _circuit_redis_client
    if client is None:
        return
    try:
        ttl = max(1, int(ttl_seconds))
        client.set(f"{_CIRCUIT_REDIS_PREFIX}{provider_name}", f"{open_until:.3f}", ex=ttl)
    except Exception as exc:  # noqa: BLE001
        safe_provider = _LOGGABLE_PROVIDERS.get(provider_name, "other")
        LOGGER.debug(
            "Circuit breaker Redis write skipped for %s (%s)", safe_provider, type(exc).__name__
        )
    else:
        with _CIRCUIT_LOCK:
            _redis_open_until_cache[provider_name] = (open_until, time.monotonic())


def _redis_clear_open_until(provider_name: str) -> None:
    client = _circuit_redis_client
    if client is None:
        return
    try:
        client.delete(f"{_CIRCUIT_REDIS_PREFIX}{provider_name}")
    except Exception as exc:  # noqa: BLE001
        safe_provider = _LOGGABLE_PROVIDERS.get(provider_name, "other")
        LOGGER.debug(
            "Circuit breaker Redis clear skipped for %s (%s)", safe_provider, type(exc).__name__
        )
    else:
        with _CIRCUIT_LOCK:
            _redis_open_until_cache[provider_name] = (None, time.monotonic())


def _redis_read_open_until(provider_name: str) -> float | None:
    """Explicit blocking Redis read for sync callers and background thread workers."""
    client = _circuit_redis_client
    if client is None:
        return None
    try:
        raw = client.get(f"{_CIRCUIT_REDIS_PREFIX}{provider_name}")
        value = (
            float(raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else raw)
            if raw is not None
            else None
        )
    except Exception as exc:  # noqa: BLE001
        safe_provider = _LOGGABLE_PROVIDERS.get(provider_name, "other")
        LOGGER.debug(
            "Circuit breaker Redis read skipped for %s (%s)", safe_provider, type(exc).__name__
        )
        return None
    with _CIRCUIT_LOCK:
        _redis_open_until_cache[provider_name] = (value, time.monotonic())
    return value


def sync_circuit_from_redis(provider: str) -> float | None:
    """Explicitly refresh *provider*'s cached circuit deadline from sync Redis."""
    return _redis_read_open_until(_normalize_provider(provider))


async def async_sync_circuit_from_redis(provider: str) -> float | None:
    """Refresh *provider*'s cached circuit deadline off the asyncio event loop."""
    return await asyncio.to_thread(sync_circuit_from_redis, provider)


def _refresh_cached_remote_open_until(provider_name: str) -> float | None:
    """Return cached Redis deadline without blocking an active asyncio event loop."""
    with _CIRCUIT_LOCK:
        client = _circuit_redis_client
        cached = _redis_open_until_cache.get(provider_name)
    if client is None:
        return None
    mono_now = time.monotonic()
    if cached is not None and (mono_now - cached[1]) < _CIRCUIT_REDIS_CACHE_TTL_SECONDS:
        return cached[0]
    loop = _running_event_loop()
    if loop is None:
        return _redis_read_open_until(provider_name)
    with _CIRCUIT_LOCK:
        if provider_name not in _redis_refresh_in_flight:
            _redis_refresh_in_flight.add(provider_name)

            async def _bg_refresh() -> None:
                try:
                    await asyncio.to_thread(_redis_read_open_until, provider_name)
                finally:
                    with _CIRCUIT_LOCK:
                        _redis_refresh_in_flight.discard(provider_name)

            task = loop.create_task(_bg_refresh())
            _background_tasks.add(task)
            task.add_done_callback(_background_tasks.discard)
    return cached[0] if cached is not None else None


def _prune_expired_half_open_locked(provider_name: str, timestamp: float) -> None:
    deadline = _provider_half_open_deadlines.get(provider_name)
    if deadline is not None and timestamp >= deadline:
        _provider_half_open_deadlines.pop(provider_name, None)
        _provider_half_open_in_flight.discard(provider_name)


def _clear_half_open_locked(provider_name: str) -> None:
    _provider_half_open_deadlines.pop(provider_name, None)
    _provider_half_open_in_flight.discard(provider_name)


def release_half_open_probe(provider: str) -> None:
    """Release any in-flight half-open probe slot without counting as a failure."""
    provider_name = _normalize_provider(provider)
    with _CIRCUIT_LOCK:
        _clear_half_open_locked(provider_name)


_LOGGABLE_PROVIDERS: dict[str, str] = {
    "anthropic": "anthropic",
    "gemini": "gemini",
    "openai": "openai",
    "chatgpt": "chatgpt",
    "ollama": "ollama",
    "vllm": "vllm",
    "local": "local",
}


def _normalize_provider(provider: str) -> str:
    return str(provider or "openai").strip().lower() or "openai"


def is_circuit_open(provider: str, now: float | None = None) -> bool:
    """Return True when *provider*'s circuit is open and calls should be skipped.

    Once the cooldown window elapses the circuit transitions to half-open and
    permits a single probe call bounded by ``HALF_OPEN_PROBE_SECONDS``.
    """
    provider_name = _normalize_provider(provider)
    timestamp = time.time() if now is None else now
    remote_open_until = _refresh_cached_remote_open_until(provider_name)
    with _CIRCUIT_LOCK:
        _prune_expired_half_open_locked(provider_name, timestamp)
        if remote_open_until is not None and remote_open_until > _provider_open_until.get(
            provider_name, 0.0
        ):
            _provider_open_until[provider_name] = remote_open_until
        if provider_name in _provider_half_open_deadlines:
            return True
        open_until = _provider_open_until.get(provider_name)
        if open_until is None:
            return False
        if timestamp < open_until:
            return True
        # Cooldown elapsed -> half-open: admit exactly one probe call with deadline.
        _provider_open_until.pop(provider_name, None)
        _provider_failures[provider_name] = 0
        _provider_half_open_deadlines[provider_name] = timestamp + HALF_OPEN_PROBE_SECONDS
        _provider_half_open_in_flight.add(provider_name)
        return False


def record_failure(provider: str, now: float | None = None) -> None:
    """Record a non-retryable failure for *provider*; open the circuit at threshold."""
    provider_name = _normalize_provider(provider)
    timestamp = time.time() if now is None else now
    opened_until: float | None = None
    with _CIRCUIT_LOCK:
        was_half_open = provider_name in _provider_half_open_deadlines
        _clear_half_open_locked(provider_name)
        failures = _provider_failures.get(provider_name, 0) + 1
        if was_half_open:
            failures = max(failures, CIRCUIT_OPEN_THRESHOLD)
        _provider_failures[provider_name] = failures
        if failures >= CIRCUIT_OPEN_THRESHOLD:
            opened_until = timestamp + CIRCUIT_OPEN_SECONDS
            _provider_open_until[provider_name] = opened_until
            LOGGER.warning(
                "Circuit breaker OPEN for provider %s (%d consecutive failures)",
                _LOGGABLE_PROVIDERS.get(provider_name, "unknown"),
                failures,
            )
    if opened_until is not None:
        _dispatch_redis_write(_redis_write_open_until, provider_name, opened_until, CIRCUIT_OPEN_SECONDS)


def record_success(provider: str) -> None:
    """Record a successful call for *provider*; close the circuit."""
    provider_name = _normalize_provider(provider)
    with _CIRCUIT_LOCK:
        _provider_failures[provider_name] = 0
        _provider_open_until.pop(provider_name, None)
        _provider_quota_detail.pop(provider_name, None)
        _clear_half_open_locked(provider_name)
    _dispatch_redis_write(_redis_clear_open_until, provider_name)


# A provider account out of money (a monthly spend cap, no credit) refuses every
# call until a person acts. Retrying it, and counting it as five ordinary
# failures, only hid the cause: the mission said "no files" (2026-11-30).
QUOTA_OPEN_SECONDS = 900.0
_provider_quota_detail: dict[str, str] = {}
_QUOTA_LOG_LABELS = {
    "gemini": "gemini",
    "openai": "openai",
    "anthropic": "anthropic",
    "claude": "claude",
}


def record_quota_exhausted(provider: str, detail: str, now: float | None = None) -> None:
    """Open *provider*'s circuit at once, for longer, and remember why."""
    key = _normalize_provider(provider)
    timestamp = time.time() if now is None else now
    opened_until = timestamp + QUOTA_OPEN_SECONDS
    with _CIRCUIT_LOCK:
        _clear_half_open_locked(key)
        _provider_open_until[key] = opened_until
        _provider_failures[key] = CIRCUIT_OPEN_THRESHOLD
        _provider_quota_detail[key] = str(detail or "quota exhausted")[:300]
    _dispatch_redis_write(_redis_write_open_until, key, opened_until, QUOTA_OPEN_SECONDS)
    LOGGER.warning(
        "Circuit breaker OPEN for provider %s: account quota exhausted",
        _QUOTA_LOG_LABELS.get(key, "other"),
    )


def quota_exhausted_providers(now: float | None = None) -> dict[str, str]:
    """Providers currently refused for an exhausted account quota, with the reason."""
    timestamp = time.time() if now is None else now
    with _CIRCUIT_LOCK:
        return {
            key: detail
            for key, detail in _provider_quota_detail.items()
            if (open_until := _provider_open_until.get(key)) is not None
            and timestamp < open_until
        }


def get_circuit_state(provider: str, now: float | None = None) -> str:
    """Return ``"open"``, ``"half_open"``, or ``"closed"`` for *provider*."""
    key = _normalize_provider(provider)
    timestamp = time.time() if now is None else now
    with _CIRCUIT_LOCK:
        _prune_expired_half_open_locked(key, timestamp)
        if key in _provider_half_open_deadlines:
            return "half_open"
        open_until = _provider_open_until.get(key)
        if open_until is None:
            return "closed"
        return "open" if timestamp < open_until else "half_open"


def reset_circuit_breakers() -> None:
    """Clear all circuit-breaker state. Intended for test isolation."""
    with _CIRCUIT_LOCK:
        _provider_failures.clear()
        _provider_open_until.clear()
        _provider_quota_detail.clear()
        _provider_half_open_deadlines.clear()
        _provider_half_open_in_flight.clear()
        _redis_open_until_cache.clear()
        _redis_refresh_in_flight.clear()


def _record_provider_health(
    *,
    provider: str,
    model: str,
    latency_ms: float,
    success: bool,
    now: float | None = None,
) -> None:
    normalized_provider = str(provider or "openai").strip().lower() or "openai"
    timestamp = time.time() if now is None else now
    cutoff = timestamp - _PROVIDER_HEALTH_WINDOW_SECONDS
    with _CIRCUIT_LOCK:
        samples = _provider_health_samples[normalized_provider]
        samples[:] = [
            sample
            for sample in samples[-_PROVIDER_HEALTH_MAX_SAMPLES:]
            if float(sample.get("ts", 0.0)) >= cutoff
        ]
        samples.append(
            {
                "ts": timestamp,
                "model": _clean_text(model, max_length=96),
                "latency_ms": max(0.0, float(latency_ms)),
                "success": bool(success),
            }
        )


def get_provider_health_summary(now: float | None = None) -> dict[str, Any]:
    timestamp = time.time() if now is None else now
    cutoff = timestamp - _PROVIDER_HEALTH_WINDOW_SECONDS
    providers: dict[str, Any] = {}
    with _CIRCUIT_LOCK:
        tracked_providers = set(_provider_health_samples) | set(_provider_open_until)
        snapshots: list[tuple[str, list[dict[str, Any]], int]] = []
        for provider in tracked_providers:
            raw_samples = _provider_health_samples.get(provider, [])
            samples = [
                sample
                for sample in raw_samples[-_PROVIDER_HEALTH_MAX_SAMPLES:]
                if float(sample.get("ts", 0.0)) >= cutoff
            ]
            raw_samples[:] = samples
            failures = _provider_failures.get(_normalize_provider(provider), 0)
            snapshots.append((provider, list(samples), failures))
    for provider, samples, failures in snapshots:
        latencies = sorted(
            float(sample.get("latency_ms", 0.0))
            for sample in samples
            if isinstance(sample.get("latency_ms"), (int, float))
        )
        error_count = sum(1 for sample in samples if not bool(sample.get("success", False)))
        model_counts: dict[str, int] = {}
        for sample in samples:
            model_name = str(sample.get("model") or "unknown")
            model_counts[model_name] = model_counts.get(model_name, 0) + 1
        p95_index = min(len(latencies) - 1, int(len(latencies) * 0.95)) if latencies else 0
        providers[provider] = {
            "call_count": len(samples),
            "error_count": error_count,
            "success_rate": round((len(samples) - error_count) / len(samples), 4)
            if samples
            else None,
            "avg_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else None,
            "p95_latency_ms": round(latencies[p95_index], 2) if latencies else None,
            "models": model_counts,
            "circuit_state": get_circuit_state(provider, now=timestamp),
            "consecutive_failures": failures,
        }
    return {
        "schema_version": "provider_health.v2",
        "window_seconds": int(_PROVIDER_HEALTH_WINDOW_SECONDS),
        "providers": providers,
        "generated_at": datetime.now(UTC).isoformat(),
    }


_PROVIDER_PREFLIGHT_STATE = {
    "schema_version": "provider_preflight.v1",
    "checked": False,
    "checked_at": None,
    "any_provider_ready": False,
    "configured_count": 0,
    "ready_count": 0,
    "providers": {},
}


def get_provider_preflight_status() -> dict:
    """Return a copy of the latest non-generative LLM provider preflight snapshot."""
    from copy import deepcopy

    return deepcopy(_PROVIDER_PREFLIGHT_STATE)


def _probe_specs() -> list[tuple[str, str, str, dict[str, str]]]:
    from .config import current_vault_secrets

    vault = current_vault_secrets.get() or {}
    gemini_key = (
        str(vault.get("gemini_api_key") or vault.get("google_api_key") or "").strip()
        or (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    )
    openai_key = (
        str(vault.get("openai_api_key") or "").strip()
        or (os.getenv("OPENAI_API_KEY") or "").strip()
    )
    anthropic_key = (
        str(vault.get("anthropic_api_key") or "").strip()
        or (os.getenv("ANTHROPIC_API_KEY") or "").strip()
    )

    gemini_base = (
        os.getenv("GEMINI_BASE_URL")
        or os.getenv("GEMINI_API_BASE")
        or "https://generativelanguage.googleapis.com/v1beta"
    ).rstrip("/")
    openai_base = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    anthropic_base = os.getenv("ANTHROPIC_BASE_URL", "https://api.anthropic.com/v1").rstrip("/")

    return [
        (
            "gemini",
            gemini_key,
            f"{gemini_base}/models",
            {"x-goog-api-key": gemini_key} if gemini_key else {},
        ),
        (
            "openai",
            openai_key,
            f"{openai_base}/models",
            {"Authorization": f"Bearer {openai_key}"} if openai_key else {},
        ),
        (
            "anthropic",
            anthropic_key,
            f"{anthropic_base}/models",
            {"x-api-key": anthropic_key, "anthropic-version": "2023-06-01"}
            if anthropic_key
            else {},
        ),
    ]


async def run_provider_preflight(
    settings: object = None,
    *,
    timeout_seconds: float = 4.0,
    client_factory: object = None,
) -> dict:
    """Run lightweight non-generative metadata probes against configured LLM providers."""
    del settings
    from copy import deepcopy

    import httpx

    providers: dict[str, dict[str, object]] = {}
    client_cm = (
        client_factory(timeout=timeout_seconds)
        if callable(client_factory)
        else httpx.AsyncClient(timeout=timeout_seconds)
    )

    async with client_cm as client:
        for name, api_key, url, headers in _probe_specs():
            if not api_key:
                providers[name] = {
                    "configured": False,
                    "reachable": False,
                    "ready": False,
                    "status_code": None,
                    "detail": "missing_api_key",
                }
                continue

            try:
                resp = await client.get(url, headers=headers)
                code = int(getattr(resp, "status_code", 0) or 0)
                is_ready = 200 <= code < 300
                providers[name] = {
                    "configured": True,
                    "reachable": True,
                    "ready": is_ready,
                    "status_code": code,
                    "detail": "ok" if is_ready else f"http_{code}",
                }
            except Exception as exc:
                providers[name] = {
                    "configured": True,
                    "reachable": False,
                    "ready": False,
                    "status_code": None,
                    "detail": f"probe_error:{type(exc).__name__}",
                }

    configured_count = sum(1 for item in providers.values() if item["configured"])
    ready_count = sum(1 for item in providers.values() if item["ready"])
    from .capabilities import confirm_capabilities_from_preflight  # noqa: PLC0415

    confirmed_caps = confirm_capabilities_from_preflight({"providers": providers})
    for prov_name, prov_entry in providers.items():
        if prov_name in confirmed_caps:
            prov_entry["capabilities"] = confirmed_caps[prov_name].to_dict()

    _PROVIDER_PREFLIGHT_STATE.update(
        {
            "schema_version": "provider_preflight.v1",
            "checked": True,
            "checked_at": datetime.now(UTC).isoformat(),
            "any_provider_ready": ready_count > 0,
            "configured_count": configured_count,
            "ready_count": ready_count,
            "providers": providers,
        }
    )
    return deepcopy(_PROVIDER_PREFLIGHT_STATE)

