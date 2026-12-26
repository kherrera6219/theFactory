from __future__ import annotations

import logging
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
# "half-open": a single probe call is allowed through (concurrent callers
# stay blocked until the probe settles) and a success closes it again,
# while a failure re-opens it. This stops every agent from hammering a dead
# provider once telemetry shows it is down.
# ---------------------------------------------------------------------------
CIRCUIT_OPEN_THRESHOLD = 5  # consecutive failures before opening
CIRCUIT_OPEN_SECONDS = 60.0  # time to stay open before half-open probe

_provider_failures: dict[str, int] = {}
_provider_open_until: dict[str, float] = {}
_provider_half_open_in_flight: set[str] = set()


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
    permits a single probe call; concurrent callers receive ``True`` until that
    probe calls :func:`record_success` or :func:`record_failure`.
    """
    provider_name = _normalize_provider(provider)
    timestamp = time.time() if now is None else now
    with _CIRCUIT_LOCK:
        if provider_name in _provider_half_open_in_flight:
            return True
        open_until = _provider_open_until.get(provider_name)
        if open_until is None:
            return False
        if timestamp < open_until:
            return True
        # Cooldown elapsed → half-open: admit exactly one probe call.
        _provider_open_until.pop(provider_name, None)
        _provider_failures[provider_name] = 0
        _provider_half_open_in_flight.add(provider_name)
        return False


def record_failure(provider: str, now: float | None = None) -> None:
    """Record a non-retryable failure for *provider*; open the circuit at threshold."""
    provider_name = _normalize_provider(provider)
    timestamp = time.time() if now is None else now
    with _CIRCUIT_LOCK:
        was_half_open = provider_name in _provider_half_open_in_flight
        _provider_half_open_in_flight.discard(provider_name)
        failures = _provider_failures.get(provider_name, 0) + 1
        if was_half_open:
            failures = max(failures, CIRCUIT_OPEN_THRESHOLD)
        _provider_failures[provider_name] = failures
        if failures >= CIRCUIT_OPEN_THRESHOLD:
            _provider_open_until[provider_name] = timestamp + CIRCUIT_OPEN_SECONDS
            LOGGER.warning(
                "Circuit breaker OPEN for provider %s (%d consecutive failures)",
                _LOGGABLE_PROVIDERS.get(provider_name, "unknown"),
                failures,
            )


def record_success(provider: str) -> None:
    """Record a successful call for *provider*; close the circuit."""
    provider_name = _normalize_provider(provider)
    with _CIRCUIT_LOCK:
        _provider_failures[provider_name] = 0
        _provider_open_until.pop(provider_name, None)
        _provider_quota_detail.pop(provider_name, None)
        _provider_half_open_in_flight.discard(provider_name)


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
    with _CIRCUIT_LOCK:
        _provider_half_open_in_flight.discard(key)
        _provider_open_until[key] = timestamp + QUOTA_OPEN_SECONDS
        _provider_failures[key] = CIRCUIT_OPEN_THRESHOLD
        _provider_quota_detail[key] = str(detail or "quota exhausted")[:300]
    # The provider's message is kept for the mission failure reason but never
    # logged: a provider error body can echo request details. The provider is
    # logged as a fixed label, not the caller's string, for the same reason.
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
        if key in _provider_half_open_in_flight:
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
        _provider_half_open_in_flight.clear()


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
    import os

    gemini_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    openai_key = (os.getenv("OPENAI_API_KEY") or "").strip()
    anthropic_key = (os.getenv("ANTHROPIC_API_KEY") or "").strip()

    gemini_base = os.getenv(
        "GEMINI_API_BASE",
        "https://generativelanguage.googleapis.com/v1beta",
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

