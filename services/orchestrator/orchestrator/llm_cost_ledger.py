"""llm_cost_ledger.py — Token usage recording and cost summarisation.

Records every LLM call outcome into ``llm_usage_events`` and exposes a
per-mission summary consumed by the Mission Control cost panel and the
``GET /v1/missions/{id}/token-usage`` endpoint.

Pricing table is best-effort and may lag provider changes.  Any call whose
model is not in the table is recorded with ``pricing_known=False`` and
``estimated_cost_usd=NULL``.
"""
from __future__ import annotations

import asyncio
import inspect
import logging
import os
import weakref
from datetime import UTC, datetime
from typing import Any

from . import storage_core
from .spend_reservations_db import (
    mark_spend_reservation_ambiguous,
    release_spend_reservation,
    reserve_spend_durable,
    settle_spend_reservation,
)
from .storage_core import db_connect, get_connection, get_read_connection

LOGGER = logging.getLogger(__name__)
PRICING_TABLE_UPDATED_AT = "2026-12-26"
_ORIG_DB_CONNECT = db_connect


def _open_write_conn(settings: Any) -> Any:
    """Use pooled get_connection() when initialized; honor db_connect monkeypatches."""
    if db_connect is not _ORIG_DB_CONNECT:
        return db_connect(settings)
    if storage_core._pool is not None:
        return get_connection()
    return db_connect(settings)


def _open_read_conn(settings: Any) -> Any:
    """Use pooled get_read_connection() when initialized; honor db_connect monkeypatches."""
    if db_connect is not _ORIG_DB_CONNECT:
        return db_connect(settings)
    if storage_core._read_pool is not None or storage_core._pool is not None:
        return get_read_connection()
    return db_connect(settings)

# ---------------------------------------------------------------------------
# Pricing table — USD per 1 000 tokens (input, output)
# Update when providers publish new rates.
# ---------------------------------------------------------------------------
_PRICING: dict[str, dict[str, tuple[float, float]]] = {
    "openai": {
        "gpt-6.3-astra": (0.010, 0.030),                # T1 Flagship — $10.00/$30.00 per 1M
        "gpt-6.2-sol": (0.005, 0.015),                  # T2 Advanced — $5.00/$15.00 per 1M
        "gpt-6.1-terra": (0.0025, 0.010),               # T3 Production — $2.50/$10.00 per 1M
        "gpt-6.1-terrea": (0.0025, 0.010),              # Legacy alias for gpt-6.1-terra
        "gpt-6-luna": (0.0005, 0.002),                  # T4 Economy — $0.50/$2.00 per 1M
        "gpt-5.6": (0.005, 0.015),
        "gpt-5.5": (0.005, 0.015),
        "gpt-5.3-codex": (0.010, 0.030),
        "gpt-4o": (0.0025, 0.010),
        "gpt-4o-mini": (0.000150, 0.000600),
        "o3": (0.010, 0.040),
        "o4-mini": (0.0011, 0.0044),
        "text-embedding-3-large": (0.00013, 0.0),
        "text-embedding-3-small": (0.00002, 0.0),
    },
    "anthropic": {
        "claude-fable-5-2": (0.015, 0.075),             # T1 Flagship — $15.00/$75.00 per 1M
        "claude-opus-5-5": (0.010, 0.050),              # T2 Advanced — $10.00/$50.00 per 1M
        "claude-ops-5.5": (0.010, 0.050),               # Compatibility alias
        "claude-opus-5.5": (0.010, 0.050),              # Compatibility alias
        "claude-sonnet-5-5": (0.003, 0.015),            # T3 Production — $3.00/$15.00 per 1M
        "claude-haiku-5-5": (0.0008, 0.004),            # T4 Economy — $0.80/$4.00 per 1M
        "claude-opus-4-8": (0.015, 0.075),
        "claude-opus-4-7": (0.015, 0.075),
        "claude-sonnet-4-6": (0.003, 0.015),
        "claude-haiku-4-5": (0.00025, 0.00125),
    },
    "gemini": {
        "gemini-4-carbon": (0.004, 0.020),              # T1 Flagship — $4.00/$20.00 per 1M
        "gemini-4-neon": (0.003, 0.015),                # T2 Advanced — $3.00/$15.00 per 1M
        "gemini-4-helium": (0.002, 0.010),              # T3 Production — $2.00/$10.00 per 1M
        "gemini-helium": (0.002, 0.010),                # Alias for gemini-4-helium
        "gemini-4-hydrogen": (0.0015, 0.0075),          # T4 Economy — $1.50/$7.50 per 1M
        "gemini-4-argon": (0.00075, 0.00375),           # kept for legacy recorded events
        "gemini-3.8-flash": (0.00075, 0.00375),
        "gemini-3.7-flash": (0.00075, 0.00375),        # superseded 2026-09-27; kept for recorded events
        "gemini-3.6-flash": (0.00075, 0.00375),        # intro price aligned with 3.7 through 2026-12-31
        "gemini-3.5-flash": (0.00150, 0.009),          # GA May 2026 — $1.50/$9.00 per 1M
        "gemini-3.1-pro-preview": (0.00200, 0.012),    # $2.00/$12.00 per 1M (≤200K ctx)
        "gemini-3.1-flash-lite": (0.000075, 0.0003),   # kept for legacy recorded events
        "gemini-embedding-2": (0.000025, 0.0),
        "gemini-embedding-001": (0.000025, 0.0),
    },
}

# Prompt-cache rate multipliers relative to standard input rate:
#   (cache_read_multiplier, cache_write_multiplier)
_CACHE_MULTIPLIERS: dict[str, tuple[float, float]] = {
    "gemini": (0.05, 1.0),      # 95% discount on cached reads
    "openai": (0.50, 1.0),      # 50% discount on cached reads
    "anthropic": (0.10, 1.25),  # 90% discount on cached reads, 1.25x on cache writes
}


def _lookup_rate(provider: str, model: str) -> tuple[float, float] | None:
    rates = _PRICING.get(str(provider or "").strip().lower(), {})
    norm_model = str(model or "").strip()
    if norm_model in rates:
        return rates[norm_model]
    lower_model = norm_model.lower()
    best_match: tuple[int, tuple[float, float]] | None = None
    for key, rate in rates.items():
        if lower_model.startswith(key.lower()):
            if best_match is None or len(key) > best_match[0]:
                best_match = (len(key), rate)
    return best_match[1] if best_match is not None else None


def estimate_cost_with_cache_breakdown(
    provider: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    *,
    thinking_tokens: int = 0,
    cached_input_tokens: int = 0,
    cache_write_tokens: int = 0,
) -> dict[str, Any]:
    """Compute cache-aware and thinking-token-aware cost, baseline, and savings in USD."""
    rate = _lookup_rate(provider, model)
    if rate is None:
        return {
            "cost_usd": None,
            "uncached_cost_usd": None,
            "cache_savings_usd": 0.0,
            "pricing_known": False,
        }
    input_rate, output_rate = rate
    norm_provider = provider.strip().lower()
    read_mult, write_mult = _CACHE_MULTIPLIERS.get(norm_provider, (1.0, 1.0))
    inp = max(0, int(input_tokens or 0))
    out = max(0, int(output_tokens or 0))
    # Gemini reports thoughtsTokenCount separately from candidatesTokenCount,
    # billed at the output token rate.
    think = max(0, int(thinking_tokens or 0)) if norm_provider == "gemini" else 0
    billable_out = out + think
    cached_read = max(0, int(cached_input_tokens or 0))
    cache_write = max(0, int(cache_write_tokens or 0))

    if norm_provider == "anthropic":
        cost = (
            inp * input_rate
            + cached_read * input_rate * read_mult
            + cache_write * input_rate * write_mult
            + billable_out * output_rate
        ) / 1000.0
        uncached_cost = (
            (inp + cached_read + cache_write) * input_rate + billable_out * output_rate
        ) / 1000.0
    else:
        effective_cached = min(cached_read, inp)
        uncached_in = max(0, inp - effective_cached)
        cost = (
            uncached_in * input_rate
            + effective_cached * input_rate * read_mult
            + cache_write * input_rate * write_mult
            + billable_out * output_rate
        ) / 1000.0
        uncached_cost = (inp * input_rate + billable_out * output_rate) / 1000.0

    savings = max(0.0, uncached_cost - cost)
    return {
        "cost_usd": round(cost, 8),
        "uncached_cost_usd": round(uncached_cost, 8),
        "cache_savings_usd": round(savings, 8),
        "pricing_known": True,
    }


def _estimate_cost(
    provider: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    *,
    thinking_tokens: int = 0,
    cached_input_tokens: int = 0,
    cache_write_tokens: int = 0,
) -> tuple[float | None, bool]:
    """Return (cost_usd, pricing_known)."""
    breakdown = estimate_cost_with_cache_breakdown(
        provider,
        model,
        input_tokens,
        output_tokens,
        thinking_tokens=thinking_tokens,
        cached_input_tokens=cached_input_tokens,
        cache_write_tokens=cache_write_tokens,
    )
    return breakdown["cost_usd"], bool(breakdown["pricing_known"])


_INSERT_BASE_COLS = (
    "mission_id, agent_id, provider, model, input_tokens, output_tokens, total_tokens, "
    "estimated_cost_usd, pricing_known, call_succeeded, routing_source, created_at"
)
_INSERT_V013_COLS = f"{_INSERT_BASE_COLS}, thinking_tokens, duration_ms, phase_category, reasoning_effort"
_INSERT_V014_COLS = f"{_INSERT_V013_COLS}, cached_input_tokens, cache_write_tokens, uncached_cost_usd"


def _is_undefined_column_error(exc: BaseException) -> bool:
    """Return True only for PostgreSQL missing/undefined-column errors (SQLSTATE 42703)."""
    try:
        import psycopg.errors  # noqa: PLC0415

        if isinstance(exc, psycopg.errors.UndefinedColumn):
            return True
    except ImportError:
        LOGGER.debug("psycopg.errors unavailable while classifying DB error", exc_info=True)
    if getattr(exc, "sqlstate", None) == "42703":
        return True
    msg = str(exc).lower()
    return "undefinedcolumn" in msg or ("column" in msg and "does not exist" in msg)


def _rollback_if_needed(conn: Any) -> None:
    """Rollback only when connection is not in autocommit mode."""
    if getattr(conn, "autocommit", False) is True:
        return
    rollback = getattr(conn, "rollback", None)
    if callable(rollback):
        rollback()


def _insert_usage_sync(
    settings: Any, mission_id: str, agent_id: str, provider: str, model: str,
    input_tokens: int, output_tokens: int, total: int, cost: float | None,
    pricing_known: bool, call_succeeded: bool, routing_source: str | None,
    created_at: datetime, thinking_tokens: int = 0, duration_ms: int = 0,
    phase_category: str = "general", reasoning_effort: str | None = None,
    cached_input_tokens: int = 0, cache_write_tokens: int = 0,
    uncached_cost: float | None = None,
) -> None:
    """Synchronous DB write with V014 -> V013 -> base schema fallback."""
    base_params = (
        mission_id, agent_id, provider, model, input_tokens, output_tokens, total,
        cost, pricing_known, call_succeeded, routing_source, created_at,
    )
    v013_params = base_params + (
        int(thinking_tokens or 0), int(duration_ms or 0),
        str(phase_category or "general"), reasoning_effort,
    )
    v014_params = v013_params + (
        int(cached_input_tokens or 0), int(cache_write_tokens or 0), uncached_cost,
    )
    variants = (
        (_INSERT_V014_COLS, v014_params),
        (_INSERT_V013_COLS, v013_params),
        (_INSERT_BASE_COLS, base_params),
    )
    with _open_write_conn(settings) as conn:
        with conn.cursor() as cur:
            for idx, (cols, params) in enumerate(variants):
                placeholders = ",".join(["%s"] * len(params))
                sql = f"INSERT INTO llm_usage_events ({cols}) VALUES ({placeholders})"  # nosec B608
                try:
                    cur.execute(sql, params)
                    return
                except Exception as exc:  # noqa: BLE001
                    if idx == len(variants) - 1 or not _is_undefined_column_error(exc):
                        raise
                    _rollback_if_needed(conn)


async def record_llm_usage(
    *,
    settings: Any,
    mission_id: str,
    agent_id: str,
    provider: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    call_succeeded: bool = True,
    routing_source: str | None = None,
    thinking_tokens: int = 0,
    duration_ms: int = 0,
    phase_category: str = "general",
    reasoning_effort: str | None = None,
    cached_input_tokens: int = 0,
    cache_write_tokens: int = 0,
) -> None:
    """Persist one LLM call event. Never raises — cost tracking must not break mission flow."""
    try:
        total = input_tokens + output_tokens + (
            int(thinking_tokens or 0) if str(provider or "").strip().lower() == "gemini" else 0
        )
        breakdown = estimate_cost_with_cache_breakdown(
            provider,
            model,
            input_tokens,
            output_tokens,
            thinking_tokens=thinking_tokens,
            cached_input_tokens=cached_input_tokens,
            cache_write_tokens=cache_write_tokens,
        )
        cost = breakdown["cost_usd"]
        uncached_cost = breakdown["uncached_cost_usd"]
        pricing_known = bool(breakdown["pricing_known"])
        if (
            thinking_tokens
            or duration_ms
            or phase_category != "general"
            or reasoning_effort is not None
            or cached_input_tokens
            or cache_write_tokens
        ):
            await asyncio.to_thread(
                _insert_usage_sync,
                settings, mission_id, agent_id, provider, model,
                input_tokens, output_tokens, total,
                cost, pricing_known,
                call_succeeded, routing_source,
                datetime.now(UTC),
                int(thinking_tokens or 0),
                int(duration_ms or 0),
                str(phase_category or "general"),
                reasoning_effort,
                int(cached_input_tokens or 0),
                int(cache_write_tokens or 0),
                uncached_cost,
            )
        else:
            await asyncio.to_thread(
                _insert_usage_sync,
                settings, mission_id, agent_id, provider, model,
                input_tokens, output_tokens, total,
                cost, pricing_known,
                call_succeeded, routing_source,
                datetime.now(UTC),
            )
    except Exception as exc:  # noqa: BLE001
        safe_mission = str(mission_id).replace("\r", " ").replace("\n", " ")[:128]
        safe_agent = str(agent_id).replace("\r", " ").replace("\n", " ")[:128]
        safe_model = str(model).replace("\r", " ").replace("\n", " ")[:128]
        safe_detail = str(exc).replace("\r", " ").replace("\n", " ")[:200]
        LOGGER.warning(
            "failed to record LLM usage event (mission=%s agent=%s model=%s error=%s: %s)",
            safe_mission,
            safe_agent,
            safe_model,
            type(exc).__name__,
            safe_detail,
        )
        try:
            from .llm_delegation.metrics import record_ledger_write_failure  # noqa: PLC0415

            record_ledger_write_failure()
        except Exception:  # noqa: BLE001
            LOGGER.debug("failed to increment ledger failure metric", exc_info=True)


_SELECT_BASE_EXPR = (
    "agent_id, provider, model, SUM(input_tokens)::int AS input_tokens, "
    "SUM(output_tokens)::int AS output_tokens, SUM(total_tokens)::int AS total_tokens, "
    "SUM(estimated_cost_usd) AS cost_usd, BOOL_AND(pricing_known) AS pricing_known, "
    "COUNT(*)::int AS call_count"
)
_SELECT_V013_EXPR = (
    f"{_SELECT_BASE_EXPR}, COALESCE(SUM(thinking_tokens), 0)::int AS thinking_tokens, "
    "COALESCE(SUM(duration_ms), 0)::int AS duration_ms"
)
_SELECT_V014_EXPR = (
    f"{_SELECT_V013_EXPR}, COALESCE(SUM(cached_input_tokens), 0)::int AS cached_input_tokens, "
    "COALESCE(SUM(cache_write_tokens), 0)::int AS cache_write_tokens, "
    "SUM(COALESCE(uncached_cost_usd, estimated_cost_usd)) AS uncached_cost_usd"
)


def _fetch_usage_rows_sync(settings: Any, mission_id: str) -> list:
    """Synchronous DB read with V014 -> V013 -> base schema fallback."""
    variants = (_SELECT_V014_EXPR, _SELECT_V013_EXPR, _SELECT_BASE_EXPR)
    with _open_read_conn(settings) as conn:
        with conn.cursor() as cur:
            for idx, expr in enumerate(variants):
                sql = (
                    f"SELECT {expr} FROM llm_usage_events WHERE mission_id = %s "  # nosec B608
                    "GROUP BY agent_id, provider, model ORDER BY SUM(total_tokens) DESC"
                )
                try:
                    cur.execute(sql, (mission_id,))
                    return list(cur.fetchall())
                except Exception:  # noqa: BLE001
                    if idx == len(variants) - 1:
                        raise
                    conn.rollback()
    return []


def _fetch_mission_spend_total_sync(settings: Any, mission_id: str) -> float | None:
    """Single-query primary-DB SUM(estimated_cost_usd) for atomic spend reservations."""
    with _open_write_conn(settings) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT COALESCE(SUM(estimated_cost_usd), 0.0),
                       COALESCE(BOOL_AND(pricing_known), TRUE)
                FROM llm_usage_events
                WHERE mission_id = %s
                """,
                (mission_id,),
            )
            row = cur.fetchone()
            if not row:
                return 0.0
            total_cost, all_known = row[0], row[1]
            if all_known is False:
                return None
            return float(total_cost or 0.0)


def _fetch_routing_sources_sync(settings: Any, mission_id: str) -> list[str]:
    with _open_read_conn(settings) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT DISTINCT routing_source
                FROM llm_usage_events
                WHERE mission_id = %s AND routing_source IS NOT NULL
                ORDER BY routing_source
                """,
                (mission_id,),
            )
            return [str(row[0]) for row in cur.fetchall() if row and row[0]]


_MAX_ACTIVATION_ROWS = 500


def _fetch_activation_rows_sync(
    settings: Any, mission_id: str, limit: int = _MAX_ACTIVATION_ROWS
) -> list[dict[str, Any]]:
    safe_limit = max(1, min(int(limit or _MAX_ACTIVATION_ROWS), 2000))
    with _open_read_conn(settings) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT agent_id, provider, model, input_tokens, output_tokens,
                       total_tokens, estimated_cost_usd, pricing_known,
                       call_succeeded, routing_source, created_at
                FROM llm_usage_events
                WHERE mission_id = %s
                ORDER BY created_at ASC
                LIMIT %s
                """,
                (mission_id, safe_limit),
            )
            activations: list[dict[str, Any]] = []
            for row in cur.fetchall():
                (
                    agent_id,
                    provider,
                    model,
                    inp,
                    out,
                    tot,
                    cost,
                    pricing_known,
                    call_succeeded,
                    routing_source,
                    created_at,
                ) = row
                activations.append(
                    {
                        "agent_id": agent_id,
                        "provider": provider,
                        "model": model,
                        "input_tokens": int(inp or 0),
                        "output_tokens": int(out or 0),
                        "total_tokens": int(tot or 0),
                        "cost_usd": float(cost) if cost is not None else None,
                        "pricing_known": bool(pricing_known),
                        "call_succeeded": bool(call_succeeded),
                        "source": str(routing_source) if routing_source else None,
                        "routing_source": routing_source,
                        "created_at": created_at.isoformat()
                        if hasattr(created_at, "isoformat")
                        else (str(created_at) if created_at else None),
                    }
                )
            return activations


def _unpack_usage_row(row: Any) -> tuple[Any, ...]:
    if len(row) >= 14:
        return tuple(row[:14])
    if len(row) >= 11:
        return (*row[:11], 0, 0, row[6])
    return (*row[:9], 0, 0, 0, 0, row[6])


def _accumulate_usage_row(
    row: Any, by_agent: list[dict[str, Any]], by_provider: dict[str, dict[str, Any]], totals: dict[str, Any]
) -> None:
    (
        agent_id, provider, model, inp, out, tot, cost, pricing_known,
        calls, think_tok, dur_ms, cached_inp, cache_wr, uncached_c,
    ) = _unpack_usage_row(row)
    agent_cost = float(cost) if cost is not None else None
    agent_uncached = float(uncached_c) if uncached_c is not None else agent_cost
    agent_savings = (
        round(max(0.0, agent_uncached - agent_cost), 6)
        if agent_cost is not None and agent_uncached is not None
        else 0.0
    )
    by_agent.append({
        "agent_id": agent_id, "provider": provider, "model": model,
        "input_tokens": inp or 0, "output_tokens": out or 0,
        "thinking_tokens": think_tok or 0, "cached_input_tokens": cached_inp or 0,
        "cache_write_tokens": cache_wr or 0, "cache_savings_usd": agent_savings,
        "duration_ms": dur_ms or 0, "call_count": calls or 0, "cost_usd": agent_cost,
    })
    for k, v in (
        ("input", inp), ("output", out), ("tokens", tot), ("thinking", think_tok),
        ("duration_ms", dur_ms), ("cached_input", cached_inp),
        ("cache_write", cache_wr), ("calls", calls),
    ):
        totals[k] += v or 0
    totals["cache_denom"] += (
        (inp or 0) + (cached_inp or 0)
        if str(provider or "").strip().lower() == "anthropic"
        else (inp or 0)
    )
    if not pricing_known:
        totals["unknown_pricing"] += 1
        totals["cost"] = totals["uncached_cost"] = None
    elif totals["cost"] is not None and cost is not None:
        totals["cost"] += float(cost)
        if totals["uncached_cost"] is not None and agent_uncached is not None:
            totals["uncached_cost"] += agent_uncached
    entry = by_provider.setdefault(f"{provider}::{model}", {
        "provider": provider, "model": model, "input_tokens": 0, "output_tokens": 0,
        "thinking_tokens": 0, "cached_input_tokens": 0, "cache_write_tokens": 0,
        "call_count": 0, "duration_ms": 0, "estimated_cost_usd": 0.0,
    })
    entry["input_tokens"] += inp or 0
    entry["output_tokens"] += out or 0
    entry["thinking_tokens"] += think_tok or 0
    entry["cached_input_tokens"] += cached_inp or 0
    entry["cache_write_tokens"] += cache_wr or 0
    entry["call_count"] += calls or 0
    entry["duration_ms"] += dur_ms or 0
    entry["estimated_cost_usd"] = (
        entry["estimated_cost_usd"] + float(cost)
        if cost is not None and entry["estimated_cost_usd"] is not None
        else None
    )


async def get_mission_token_usage(
    *, settings: Any, mission_id: str, raise_on_error: bool = False
) -> dict[str, Any]:
    """Return aggregated token usage summary for a mission."""
    try:
        rows = await asyncio.to_thread(_fetch_usage_rows_sync, settings, mission_id)
    except Exception:  # noqa: BLE001
        if raise_on_error:
            raise
        rows = []
    try:
        routing_sources = await asyncio.to_thread(_fetch_routing_sources_sync, settings, mission_id)
    except Exception:  # noqa: BLE001
        routing_sources = []
    try:
        activations = await asyncio.to_thread(_fetch_activation_rows_sync, settings, mission_id)
    except Exception:  # noqa: BLE001
        activations = []

    by_agent: list[dict[str, Any]] = []
    by_provider: dict[str, dict[str, Any]] = {}
    totals: dict[str, Any] = {
        "input": 0, "output": 0, "tokens": 0, "thinking": 0, "duration_ms": 0,
        "cached_input": 0, "cache_write": 0, "cache_denom": 0,
        "calls": 0, "unknown_pricing": 0, "cost": 0.0, "uncached_cost": 0.0,
    }
    for row in rows:
        _accumulate_usage_row(row, by_agent, by_provider, totals)

    cache_denom = int(totals["cache_denom"])
    cache_hit_pct = round((totals["cached_input"] / cache_denom) * 100.0, 2) if cache_denom > 0 else 0.0
    total_cost, total_uncached_cost = totals["cost"], totals["uncached_cost"]
    cache_savings_usd = (
        round(max(0.0, total_uncached_cost - total_cost), 6)
        if total_cost is not None and total_uncached_cost is not None
        else 0.0
    )
    return {
        "mission_id": mission_id,
        "total_input_tokens": totals["input"],
        "total_output_tokens": totals["output"],
        "total_thinking_tokens": totals["thinking"],
        "total_cached_input_tokens": totals["cached_input"],
        "total_cache_write_tokens": totals["cache_write"],
        "cache_hit_pct": cache_hit_pct,
        "total_duration_ms": totals["duration_ms"],
        "total_tokens": totals["tokens"],
        "estimated_cost_usd": round(total_cost, 6) if total_cost is not None else None,
        "estimated_uncached_cost_usd": round(total_uncached_cost, 6) if total_uncached_cost is not None else None,
        "estimated_cache_savings_usd": cache_savings_usd,
        "unknown_pricing_count": totals["unknown_pricing"],
        "call_count": totals["calls"],
        "by_provider": list(by_provider.values()),
        "by_agent": by_agent,
        "routing_sources": routing_sources,
        "activations": activations,
    }


# ---------------------------------------------------------------------------
# Atomic per-mission spend reservation guard (A10)
# ---------------------------------------------------------------------------

_ORIG_GET_MISSION_TOKEN_USAGE = get_mission_token_usage

_SPEND_LOCKS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, asyncio.Lock]] = (
    weakref.WeakKeyDictionary()
)
_FALLBACK_SPEND_LOCKS: dict[str, asyncio.Lock] = {}
_INFLIGHT_RESERVATIONS: dict[str, dict[str, float]] = {}
_MISSION_SPEND_POLICIES: dict[str, dict[str, Any]] = {}


def _get_spend_lock(mission_id: str = "__global__") -> asyncio.Lock:
    """Return a loop- and mission-scoped asyncio.Lock (eliminating cross-mission contention)."""
    key = str(mission_id or "__global__").strip() or "__global__"
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        lock = _FALLBACK_SPEND_LOCKS.get(key)
        if lock is None:
            lock = asyncio.Lock()
            _FALLBACK_SPEND_LOCKS[key] = lock
        return lock
    loop_locks = _SPEND_LOCKS.get(loop)
    if loop_locks is None:
        loop_locks = {}
        _SPEND_LOCKS[loop] = loop_locks
    lock = loop_locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        loop_locks[key] = lock
    return lock


def register_mission_spend_policy(
    mission_id: str,
    *,
    cap_usd: float | None,
    policy: str = "pause",
    operator_override: bool = False,
) -> None:
    """Register active spend policy/cap so outbound provider calls reserve atomically."""
    mid = str(mission_id or "").strip()
    if not mid:
        return
    _MISSION_SPEND_POLICIES[mid] = {
        "cap_usd": float(cap_usd) if cap_usd is not None else None,
        "policy": str(policy or "pause").strip().lower() or "pause",
        "operator_override": bool(operator_override),
    }


def clear_mission_spend_policy(mission_id: str) -> None:
    """Clear registered spend policy and any residual reservations for *mission_id*."""
    mid = str(mission_id or "").strip()
    if not mid:
        return
    _MISSION_SPEND_POLICIES.pop(mid, None)
    _INFLIGHT_RESERVATIONS.pop(mid, None)
    _FALLBACK_SPEND_LOCKS.pop(mid, None)
    try:
        loop = asyncio.get_running_loop()
        loop_locks = _SPEND_LOCKS.get(loop)
        if loop_locks is not None:
            loop_locks.pop(mid, None)
    except RuntimeError:
        pass


def has_mission_spend_policy(mission_id: str) -> bool:
    """Return True when *mission_id* has an active registered spend policy."""
    return str(mission_id or "").strip() in _MISSION_SPEND_POLICIES


def get_mission_spend_cap_block(mission_id: str) -> dict[str, Any] | None:
    """Return details if an outbound call for *mission_id* was blocked by spend_cap_exceeded."""
    policy_info = _MISSION_SPEND_POLICIES.get(str(mission_id or "").strip())
    if not isinstance(policy_info, dict) or not policy_info.get("spend_cap_exceeded"):
        return None
    return {
        "cap_usd": policy_info.get("last_cap_usd", policy_info.get("cap_usd")),
        "actual_usd": policy_info.get("last_actual_usd"),
        "projected_usd": policy_info.get("last_projected_usd"),
        "policy": policy_info.get("policy", "pause"),
    }


def estimate_call_cost_usd(
    *,
    provider: str,
    model: str,
    prompt: str,
    max_tokens: int | None = None,
    system_prompt: str | None = None,
    thinking_tokens: int = 0,
) -> float:
    """Conservatively estimate call cost before dispatch (including system_prompt & thinking)."""
    total_chars = len(prompt or "") + len(system_prompt or "")
    approx_input = max(1, total_chars // 4)
    approx_output = max(1, int(max_tokens)) if max_tokens is not None else 4096
    norm_provider = str(provider or "").strip().lower()
    est_thinking = int(thinking_tokens or 0)
    if est_thinking <= 0 and norm_provider == "gemini":
        est_thinking = approx_output // 2
    cost, pricing_known = _estimate_cost(
        provider,
        model,
        approx_input,
        approx_output,
        thinking_tokens=est_thinking,
    )
    if pricing_known and cost is not None:
        return float(cost)
    return 0.02


async def _fetch_actual_mission_spend(settings: Any, mid: str) -> float | None:
    if get_mission_token_usage is _ORIG_GET_MISSION_TOKEN_USAGE:
        return await asyncio.to_thread(_fetch_mission_spend_total_sync, settings, mid)
    if "raise_on_error" in inspect.signature(get_mission_token_usage).parameters:
        usage = await get_mission_token_usage(settings=settings, mission_id=mid, raise_on_error=True)
    else:
        usage = await get_mission_token_usage(settings=settings, mission_id=mid)
    raw = usage.get("estimated_cost_usd") if isinstance(usage, dict) else None
    return float(raw) if raw is not None else None


_TRUTHY_FLAG_VALUES = frozenset({"1", "true", "yes", "on"})


def _durable_reservations_enabled(settings: Any) -> bool:
    """Return True when write-ahead durable spend reservations are enabled."""
    configured = getattr(settings, "durable_spend_reservations_enabled", None)
    if isinstance(configured, bool):
        return configured
    if isinstance(configured, int):
        return bool(configured)
    if isinstance(configured, str) and configured.strip():
        return configured.strip().lower() in _TRUTHY_FLAG_VALUES
    return os.getenv("DURABLE_SPEND_RESERVATIONS_ENABLED", "").strip().lower() in _TRUTHY_FLAG_VALUES


def _policy_allows_bypass(policy_info: dict[str, Any]) -> bool:
    cap = policy_info.get("cap_usd")
    return (
        cap is None
        or bool(policy_info.get("operator_override"))
        or str(policy_info.get("policy") or "pause").lower() == "continue"
    )


async def _try_reserve_durable(
    *,
    settings: Any,
    mission_id: str,
    reservation_id: str,
    estimated_usd: float,
    latest_policy: dict[str, Any],
) -> tuple[bool, str]:
    cap_value = float(latest_policy["cap_usd"])
    estimate = max(0.0, float(estimated_usd))
    try:
        allowed, reason = await asyncio.to_thread(
            reserve_spend_durable,
            settings,
            mission_id=mission_id,
            request_id=reservation_id,
            estimated_usd=estimate,
            cap_usd=cap_value,
        )
    except Exception:  # noqa: BLE001
        return False, "ledger_unavailable"
    if not allowed and reason == "spend_cap_exceeded":
        latest_policy["spend_cap_exceeded"] = True
        latest_policy["last_cap_usd"] = cap_value
    return allowed, reason


def _pop_inflight_reservation(mission_id: str, reservation_id: str) -> bool:
    inflight_map = _INFLIGHT_RESERVATIONS.get(mission_id)
    if not inflight_map or reservation_id not in inflight_map:
        return False
    inflight_map.pop(reservation_id, None)
    if not inflight_map:
        _INFLIGHT_RESERVATIONS.pop(mission_id, None)
    return True


async def try_reserve_mission_spend(
    *,
    settings: Any,
    mission_id: str,
    estimated_usd: float,
    reservation_id: str,
) -> tuple[bool, str]:
    """Atomically reserve worst-case call cost against the active mission spend cap."""
    mid = str(mission_id or "").strip()
    policy_info = _MISSION_SPEND_POLICIES.get(mid)
    if not mid or not isinstance(policy_info, dict) or _policy_allows_bypass(policy_info):
        return True, "ok"

    async with _get_spend_lock(mid):
        latest_policy = _MISSION_SPEND_POLICIES.get(mid) or policy_info
        if _policy_allows_bypass(latest_policy):
            return True, "ok"
        if _durable_reservations_enabled(settings):
            return await _try_reserve_durable(
                settings=settings,
                mission_id=mid,
                reservation_id=reservation_id,
                estimated_usd=estimated_usd,
                latest_policy=latest_policy,
            )
        try:
            actual = await _fetch_actual_mission_spend(settings, mid)
        except Exception:  # noqa: BLE001
            return False, "ledger_unavailable"
        if actual is None:
            return False, "ledger_unavailable"
        inflight_map = _INFLIGHT_RESERVATIONS.setdefault(mid, {})
        inflight_total = sum(v for k, v in inflight_map.items() if k != reservation_id)
        estimate = max(0.0, float(estimated_usd))
        projected = float(actual) + inflight_total + estimate
        latest_cap = float(latest_policy["cap_usd"])
        if projected > latest_cap:
            latest_policy["spend_cap_exceeded"] = True
            latest_policy["last_actual_usd"] = float(actual)
            latest_policy["last_projected_usd"] = float(projected)
            latest_policy["last_cap_usd"] = latest_cap
            return False, "spend_cap_exceeded"
        inflight_map[reservation_id] = estimate
        return True, "reserved"


async def release_mission_spend_reservation(
    mission_id: str,
    reservation_id: str,
    *,
    settings: Any = None,
) -> None:
    """Idempotently release an in-flight spend reservation after call completion or error."""
    mid = str(mission_id or "").strip()
    if not mid:
        return
    async with _get_spend_lock(mid):
        if settings is not None and _durable_reservations_enabled(settings):
            await asyncio.to_thread(
                release_spend_reservation,
                settings,
                mission_id=mid,
                request_id=reservation_id,
            )
        _pop_inflight_reservation(mid, reservation_id)


async def settle_mission_spend_reservation(
    mission_id: str,
    reservation_id: str,
    *,
    actual_usd: float,
    settings: Any = None,
) -> bool:
    """Settle an in-flight spend reservation with its actual cost."""
    mid = str(mission_id or "").strip()
    if not mid:
        return False
    async with _get_spend_lock(mid):
        settled = False
        if settings is not None and _durable_reservations_enabled(settings):
            settled = await asyncio.to_thread(
                settle_spend_reservation,
                settings,
                mission_id=mid,
                request_id=reservation_id,
                actual_usd=max(0.0, float(actual_usd)),
            )
        removed_mem = _pop_inflight_reservation(mid, reservation_id)
        return settled or removed_mem


async def mark_mission_spend_ambiguous(
    mission_id: str,
    reservation_id: str,
    *,
    reason: str = "",
    settings: Any = None,
) -> bool:
    """Mark an in-flight spend reservation as ambiguous (never auto-retried)."""
    mid = str(mission_id or "").strip()
    if not mid:
        return False
    async with _get_spend_lock(mid):
        if settings is not None and _durable_reservations_enabled(settings):
            return await asyncio.to_thread(
                mark_spend_reservation_ambiguous,
                settings,
                mission_id=mid,
                request_id=reservation_id,
                reason=reason,
            )
        return False


# ---------------------------------------------------------------------------
# AGENT-04-ACCOUNTANT budget warnings & cost-efficiency reporting
# ---------------------------------------------------------------------------

def evaluate_mission_budget_status(
    usage_summary: dict[str, Any] | None,
    *,
    cap_usd: float | None = None,
    warn_threshold_pct: float = 75.0,
) -> dict[str, Any]:
    """Evaluate mission spend against its cap and flag warnings at >= 75% or unknown pricing."""
    usage = usage_summary if isinstance(usage_summary, dict) else {}
    raw_cost = usage.get("estimated_cost_usd")
    unknown_count = int(usage.get("unknown_pricing_count") or 0)
    pricing_unknown = unknown_count > 0 or (
        "estimated_cost_usd" in usage and raw_cost is None
    )
    spent_usd: float | None = (
        float(raw_cost) if raw_cost is not None else (None if pricing_unknown else 0.0)
    )
    effective_cap = float(cap_usd) if cap_usd is not None and float(cap_usd) > 0 else None
    pct_used = (
        round((spent_usd / effective_cap) * 100.0, 2)
        if effective_cap and spent_usd is not None and not pricing_unknown
        else None
    )
    exceeded = bool(
        not pricing_unknown and pct_used is not None and pct_used >= 100.0
    )
    warning = bool(
        pricing_unknown or (pct_used is not None and pct_used >= float(warn_threshold_pct))
    )
    if exceeded:
        status = "exceeded"
    elif pricing_unknown:
        status = "unknown"
    elif warning:
        status = "warning"
    else:
        status = "ok"
    return {
        "agent_id": "AGENT-04-ACCOUNTANT",
        "spent_usd": round(spent_usd, 6) if spent_usd is not None else None,
        "cap_usd": round(effective_cap, 6) if effective_cap is not None else None,
        "pct_used": pct_used,
        "warn_threshold_pct": float(warn_threshold_pct),
        "warning": warning,
        "exceeded": exceeded,
        "status": status,
        "unknown_pricing_count": unknown_count,
    }


def build_cost_efficiency_report(
    *,
    mission_id: str,
    usage_summary: dict[str, Any] | None,
    cap_usd: float | None = None,
    estimated_cost_usd: float | None = None,
) -> dict[str, Any]:
    """Build AGENT-04-ACCOUNTANT delivery cost-efficiency summary."""
    usage = usage_summary if isinstance(usage_summary, dict) else {}
    budget = evaluate_mission_budget_status(usage, cap_usd=cap_usd)
    by_agent = [row for row in (usage.get("by_agent") or []) if isinstance(row, dict)]
    by_agent_sorted = sorted(
        by_agent,
        key=lambda r: float(r.get("cost_usd") or 0.0),
        reverse=True,
    )
    top_spenders = [
        {
            "agent_id": str(r.get("agent_id") or "unknown"),
            "provider": str(r.get("provider") or ""),
            "model": str(r.get("model") or ""),
            "cost_usd": round(float(r.get("cost_usd") or 0.0), 6)
            if r.get("cost_usd") is not None
            else None,
            "input_tokens": int(r.get("input_tokens") or 0),
            "output_tokens": int(r.get("output_tokens") or 0),
        }
        for r in by_agent_sorted[:5]
    ]
    total_cost = budget["spent_usd"]
    total_tokens = int(usage.get("total_tokens") or 0)
    call_count = int(usage.get("call_count") or 0)
    cost_per_1k_tokens = (
        round((total_cost / total_tokens) * 1000.0, 6)
        if total_cost is not None and total_tokens > 0
        else None
    )
    variance_usd = (
        round(total_cost - float(estimated_cost_usd), 6)
        if total_cost is not None and estimated_cost_usd is not None
        else None
    )
    recommendations: list[str] = []
    if budget["exceeded"]:
        recommendations.append("Mission exceeded configured budget cap; review retry/repair loops.")
    elif budget["warning"]:
        recommendations.append(
            f"Mission reached {budget['pct_used']}% of cap; consider smaller slice scope or Hydrogen routing for helper steps."
        )
    if int(usage.get("unknown_pricing_count") or 0) > 0:
        recommendations.append("One or more model calls lacked pricing metadata; update _PRICING table.")
    if call_count >= 20 and total_tokens > 0:
        recommendations.append("High call count observed; check whether slice batching or cached context can reduce turns.")
    total_input_tokens = int(usage.get("total_input_tokens") or 0)
    total_cached_tokens = int(usage.get("total_cached_input_tokens") or 0)
    cache_hit_pct = float(usage.get("cache_hit_pct") or 0.0)
    cache_savings_usd = float(usage.get("estimated_cache_savings_usd") or 0.0)
    if total_input_tokens >= 50_000 and cache_hit_pct < 15.0:
        recommendations.append(
            f"Prompt cache hit rate is {cache_hit_pct:.1f}% across {total_input_tokens:,} input tokens; keep mission-wide context in the stable prefix."
        )
    return {
        "schema_version": "1.1.0",
        "agent_id": "AGENT-04-ACCOUNTANT",
        "mission_id": mission_id,
        "total_cost_usd": total_cost,
        "estimated_sow_cost_usd": (
            round(float(estimated_cost_usd), 6) if estimated_cost_usd is not None else None
        ),
        "variance_usd": variance_usd,
        "total_tokens": total_tokens,
        "total_cached_input_tokens": total_cached_tokens,
        "cache_hit_pct": cache_hit_pct,
        "estimated_cache_savings_usd": round(cache_savings_usd, 6),
        "call_count": call_count,
        "cost_per_1k_tokens_usd": cost_per_1k_tokens,
        "budget_status": budget,
        "top_spenders": top_spenders,
        "recommendations": recommendations,
    }


def compute_planning_effectiveness_score(
    *,
    mission_id: str,
    planned_files: int,
    delivered_files: int,
    missing_files: int,
    truncated_files: int,
    rework_tokens: int = 0,
    total_tokens: int = 0,
    thinking_tokens: int = 0,
    output_tokens: int = 0,
    estimated_minutes_high: float | None = None,
    actual_minutes: float | None = None,
) -> dict[str, Any]:
    """Compute AGENT-04-ACCOUNTANT's Planning Effectiveness Score (0..100)."""
    planned = max(1, int(planned_files or 1))
    coverage_ratio = min(1.0, max(0.0, (delivered_files - missing_files) / planned))
    integrity_penalty = min(35.0, (missing_files * 8.0) + (truncated_files * 12.0))
    rework_pct = round((rework_tokens / total_tokens) * 100.0, 2) if total_tokens > 0 else 0.0
    rework_penalty = min(25.0, rework_pct * 0.6)
    eta_overrun_ratio = None
    eta_penalty = 0.0
    if estimated_minutes_high and estimated_minutes_high > 0 and actual_minutes is not None:
        eta_overrun_ratio = round(actual_minutes / estimated_minutes_high, 2)
        if eta_overrun_ratio > 1.0:
            eta_penalty = min(20.0, (eta_overrun_ratio - 1.0) * 10.0)
    raw_score = 100.0 - ((1.0 - coverage_ratio) * 20.0) - integrity_penalty - rework_penalty - eta_penalty
    score = round(max(0.0, min(100.0, raw_score)), 1)
    thinking_vs_output = (
        round(thinking_tokens / output_tokens, 2) if output_tokens > 0 else None
    )
    return {
        "schema_version": "1.0.0",
        "agent_id": "AGENT-04-ACCOUNTANT",
        "mission_id": mission_id,
        "score": score,
        "planned_files": planned_files,
        "delivered_files": delivered_files,
        "missing_files": missing_files,
        "truncated_files": truncated_files,
        "rework_token_pct": rework_pct,
        "thinking_vs_output_ratio": thinking_vs_output,
        "eta_overrun_ratio": eta_overrun_ratio,
        "measured_fields": ["planned_files", "delivered_files", "missing_files", "truncated_files", "thinking_tokens"],
    }
