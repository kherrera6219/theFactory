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
import weakref
from datetime import UTC, datetime
from typing import Any

from .storage_core import db_connect

# ---------------------------------------------------------------------------
# Pricing table — USD per 1 000 tokens (input, output)
# Update when providers publish new rates.
# ---------------------------------------------------------------------------
_PRICING: dict[str, dict[str, tuple[float, float]]] = {
    "openai": {
        # PLACEHOLDER RATE — mirrors gpt-5.5 so cost estimates stay populated
        # rather than counting as unknown_pricing. Replace with the published
        # gpt-5.6 rate before running spend against the OpenAI route.
        "gpt-6.1-terrea": (0.005, 0.015),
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
        "claude-opus-5-5": (0.015, 0.075),
        "claude-ops-5.5": (0.015, 0.075),
        "claude-opus-5.5": (0.015, 0.075),
        "claude-opus-4-8": (0.015, 0.075),
        "claude-opus-4-7": (0.015, 0.075),
        "claude-sonnet-4-6": (0.003, 0.015),
        "claude-haiku-4-5": (0.00025, 0.00125),
    },
    "gemini": {
        "gemini-4-carbon": (0.004, 0.020),              # $4.00/$20.00 per 1M
        "gemini-4-neon": (0.003, 0.015),                # $3.00/$15.00 per 1M
        "gemini-4-hydrogen": (0.0015, 0.0075),          # $1.50/$7.50 per 1M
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


def _estimate_cost(
    provider: str, model: str, input_tokens: int, output_tokens: int
) -> tuple[float | None, bool]:
    """Return (cost_usd, pricing_known)."""
    rates = _PRICING.get(provider.lower(), {})
    if model not in rates:
        # Try prefix match for versioned model strings
        for key, rate in rates.items():
            if model.startswith(key) or key.startswith(model):
                input_rate, output_rate = rate
                cost = (input_tokens * input_rate + output_tokens * output_rate) / 1000.0
                return round(cost, 8), True
        return None, False
    input_rate, output_rate = rates[model]
    cost = (input_tokens * input_rate + output_tokens * output_rate) / 1000.0
    return round(cost, 8), True


def _insert_usage_sync(
    settings: Any,
    mission_id: str,
    agent_id: str,
    provider: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    total: int,
    cost: float | None,
    pricing_known: bool,
    call_succeeded: bool,
    routing_source: str | None,
    created_at: datetime,
    thinking_tokens: int = 0,
    duration_ms: int = 0,
    phase_category: str = "general",
    reasoning_effort: str | None = None,
) -> None:
    """Synchronous DB write — called via asyncio.to_thread.

    Falls back gracefully to the pre-V013 column list if the migration has not
    yet been applied to a running database.
    """
    with db_connect(settings) as conn:
        with conn.cursor() as cur:
            try:
                cur.execute(
                    """
                    INSERT INTO llm_usage_events
                        (mission_id, agent_id, provider, model,
                         input_tokens, output_tokens, total_tokens,
                         estimated_cost_usd, pricing_known,
                         call_succeeded, routing_source, created_at,
                         thinking_tokens, duration_ms, phase_category, reasoning_effort)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    """,
                    (
                        mission_id, agent_id, provider, model,
                        input_tokens, output_tokens, total,
                        cost, pricing_known,
                        call_succeeded, routing_source, created_at,
                        int(thinking_tokens or 0), int(duration_ms or 0),
                        str(phase_category or "general"), reasoning_effort,
                    ),
                )
            except Exception:  # noqa: BLE001
                conn.rollback()
                cur.execute(
                    """
                    INSERT INTO llm_usage_events
                        (mission_id, agent_id, provider, model,
                         input_tokens, output_tokens, total_tokens,
                         estimated_cost_usd, pricing_known,
                         call_succeeded, routing_source, created_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    """,
                    (
                        mission_id, agent_id, provider, model,
                        input_tokens, output_tokens, total,
                        cost, pricing_known,
                        call_succeeded, routing_source, created_at,
                    ),
                )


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
) -> None:
    """Persist one LLM call event. Never raises — cost tracking must not break mission flow."""
    try:
        total = input_tokens + output_tokens
        cost, pricing_known = _estimate_cost(provider, model, input_tokens, output_tokens)
        if thinking_tokens or duration_ms or phase_category != "general" or reasoning_effort is not None:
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
    except Exception:  # noqa: BLE001
        pass  # Cost tracking failure must never break mission flow


def _fetch_usage_rows_sync(settings: Any, mission_id: str) -> list:
    """Synchronous DB read — called via asyncio.to_thread."""
    with db_connect(settings) as conn:
        with conn.cursor() as cur:
            try:
                cur.execute(
                    """
                    SELECT
                        agent_id, provider, model,
                        SUM(input_tokens)::int            AS input_tokens,
                        SUM(output_tokens)::int           AS output_tokens,
                        SUM(total_tokens)::int            AS total_tokens,
                        SUM(estimated_cost_usd)           AS cost_usd,
                        BOOL_AND(pricing_known)           AS pricing_known,
                        COUNT(*)::int                     AS call_count,
                        COALESCE(SUM(thinking_tokens), 0)::int AS thinking_tokens,
                        COALESCE(SUM(duration_ms), 0)::int     AS duration_ms
                    FROM llm_usage_events
                    WHERE mission_id = %s
                    GROUP BY agent_id, provider, model
                    ORDER BY SUM(total_tokens) DESC
                    """,
                    (mission_id,),
                )
                return cur.fetchall()
            except Exception:  # noqa: BLE001
                conn.rollback()
                cur.execute(
                    """
                    SELECT
                        agent_id, provider, model,
                        SUM(input_tokens)::int   AS input_tokens,
                        SUM(output_tokens)::int  AS output_tokens,
                        SUM(total_tokens)::int   AS total_tokens,
                        SUM(estimated_cost_usd)  AS cost_usd,
                        BOOL_AND(pricing_known)  AS pricing_known,
                        COUNT(*)::int            AS call_count
                    FROM llm_usage_events
                    WHERE mission_id = %s
                    GROUP BY agent_id, provider, model
                    ORDER BY SUM(total_tokens) DESC
                    """,
                    (mission_id,),
                )
                return cur.fetchall()


def _fetch_routing_sources_sync(settings: Any, mission_id: str) -> list[str]:
    with db_connect(settings) as conn:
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


def _fetch_activation_rows_sync(settings: Any, mission_id: str) -> list[dict[str, Any]]:
    with db_connect(settings) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT agent_id, provider, model, input_tokens, output_tokens,
                       total_tokens, estimated_cost_usd, pricing_known,
                       call_succeeded, routing_source, created_at
                FROM llm_usage_events
                WHERE mission_id = %s
                ORDER BY created_at ASC
                """,
                (mission_id,),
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
        routing_sources = await asyncio.to_thread(
            _fetch_routing_sources_sync, settings, mission_id
        )
    except Exception:  # noqa: BLE001
        routing_sources = []
    try:
        activations = await asyncio.to_thread(
            _fetch_activation_rows_sync, settings, mission_id
        )
    except Exception:  # noqa: BLE001
        activations = []

    by_agent: list[dict[str, Any]] = []
    by_provider: dict[str, dict[str, Any]] = {}
    total_input = total_output = total_tokens = total_thinking = total_duration_ms = 0
    total_cost: float | None = 0.0
    unknown_pricing = 0
    call_count = 0

    for row in rows:
        if len(row) >= 11:
            agent_id, provider, model, inp, out, tot, cost, pricing_known, calls, think_tok, dur_ms = row[:11]
        else:
            agent_id, provider, model, inp, out, tot, cost, pricing_known, calls = row[:9]
            think_tok = 0
            dur_ms = 0
        by_agent.append({
            "agent_id": agent_id,
            "provider": provider,
            "model": model,
            "input_tokens": inp or 0,
            "output_tokens": out or 0,
            "thinking_tokens": think_tok or 0,
            "duration_ms": dur_ms or 0,
            "call_count": calls or 0,
            "cost_usd": float(cost) if cost is not None else None,
        })
        total_input += inp or 0
        total_output += out or 0
        total_tokens += tot or 0
        total_thinking += think_tok or 0
        total_duration_ms += dur_ms or 0
        call_count += calls or 0
        if not pricing_known:
            unknown_pricing += 1
            total_cost = None
        elif total_cost is not None and cost is not None:
            total_cost += float(cost)

        pkey = f"{provider}::{model}"
        if pkey not in by_provider:
            by_provider[pkey] = {
                "provider": provider, "model": model,
                "input_tokens": 0, "output_tokens": 0, "estimated_cost_usd": 0.0,
            }
        by_provider[pkey]["input_tokens"] += inp or 0
        by_provider[pkey]["output_tokens"] += out or 0
        if cost is not None and by_provider[pkey]["estimated_cost_usd"] is not None:
            by_provider[pkey]["estimated_cost_usd"] += float(cost)
        else:
            by_provider[pkey]["estimated_cost_usd"] = None

    return {
        "mission_id": mission_id,
        "total_input_tokens": total_input,
        "total_output_tokens": total_output,
        "total_thinking_tokens": total_thinking,
        "total_duration_ms": total_duration_ms,
        "total_tokens": total_tokens,
        "estimated_cost_usd": round(total_cost, 6) if total_cost is not None else None,
        "unknown_pricing_count": unknown_pricing,
        "call_count": call_count,
        "by_provider": list(by_provider.values()),
        "by_agent": by_agent,
        "routing_sources": routing_sources,
        "activations": activations,
    }


# ---------------------------------------------------------------------------
# Atomic per-mission spend reservation guard (A10)
# ---------------------------------------------------------------------------

_SPEND_LOCKS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = (
    weakref.WeakKeyDictionary()
)
_FALLBACK_SPEND_LOCK: asyncio.Lock | None = None
_INFLIGHT_RESERVATIONS: dict[str, dict[str, float]] = {}
_MISSION_SPEND_POLICIES: dict[str, dict[str, Any]] = {}


def _get_spend_lock() -> asyncio.Lock:
    """Return a loop-scoped asyncio.Lock so parallel tests across event loops never collide."""
    global _FALLBACK_SPEND_LOCK
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        if _FALLBACK_SPEND_LOCK is None:
            _FALLBACK_SPEND_LOCK = asyncio.Lock()
        return _FALLBACK_SPEND_LOCK
    lock = _SPEND_LOCKS.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        _SPEND_LOCKS[loop] = lock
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


def has_mission_spend_policy(mission_id: str) -> bool:
    """Return True when *mission_id* has an active registered spend policy."""
    return str(mission_id or "").strip() in _MISSION_SPEND_POLICIES


def estimate_call_cost_usd(
    *,
    provider: str,
    model: str,
    prompt: str,
    max_tokens: int | None = None,
) -> float:
    """Conservatively estimate call cost before dispatch for budget reservation."""
    approx_input = max(1, len(prompt or "") // 4)
    approx_output = max(1, int(max_tokens)) if max_tokens is not None else 4096
    cost, pricing_known = _estimate_cost(provider, model, approx_input, approx_output)
    if pricing_known and cost is not None:
        return float(cost)
    return 0.02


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
    if not mid or not isinstance(policy_info, dict):
        return True, "ok"
    cap_usd = policy_info.get("cap_usd")
    operator_override = bool(policy_info.get("operator_override"))
    policy = str(policy_info.get("policy") or "pause").lower()
    if cap_usd is None or operator_override or policy == "continue":
        return True, "ok"

    async with _get_spend_lock():
        # Re-read under lock in case policy updated concurrently
        latest_policy = _MISSION_SPEND_POLICIES.get(mid) or policy_info
        latest_cap = latest_policy.get("cap_usd")
        if (
            latest_cap is None
            or bool(latest_policy.get("operator_override"))
            or str(latest_policy.get("policy") or "pause").lower() == "continue"
        ):
            return True, "ok"
        try:
            if "raise_on_error" in inspect.signature(get_mission_token_usage).parameters:
                usage = await get_mission_token_usage(
                    settings=settings, mission_id=mid, raise_on_error=True
                )
            else:
                usage = await get_mission_token_usage(settings=settings, mission_id=mid)
        except Exception:  # noqa: BLE001
            return False, "ledger_unavailable"
        actual = usage.get("estimated_cost_usd") if isinstance(usage, dict) else None
        if actual is None:
            return False, "ledger_unavailable"
        inflight_map = _INFLIGHT_RESERVATIONS.setdefault(mid, {})
        inflight_total = sum(v for k, v in inflight_map.items() if k != reservation_id)
        estimate = max(0.0, float(estimated_usd))
        projected = float(actual) + inflight_total + estimate
        if projected > float(latest_cap):
            return False, "spend_cap_exceeded"
        inflight_map[reservation_id] = estimate
        return True, "reserved"


async def release_mission_spend_reservation(mission_id: str, reservation_id: str) -> None:
    """Idempotently release an in-flight spend reservation after call completion or error."""
    mid = str(mission_id or "").strip()
    if not mid:
        return
    async with _get_spend_lock():
        inflight_map = _INFLIGHT_RESERVATIONS.get(mid)
        if not inflight_map:
            return
        inflight_map.pop(reservation_id, None)
        if not inflight_map:
            _INFLIGHT_RESERVATIONS.pop(mid, None)


# ---------------------------------------------------------------------------
# AGENT-04-ACCOUNTANT budget warnings & cost-efficiency reporting
# ---------------------------------------------------------------------------

def evaluate_mission_budget_status(
    usage_summary: dict[str, Any] | None,
    *,
    cap_usd: float | None = None,
    warn_threshold_pct: float = 75.0,
) -> dict[str, Any]:
    """Evaluate mission spend against its cap and flag warnings at >= 75%."""
    usage = usage_summary if isinstance(usage_summary, dict) else {}
    raw_cost = usage.get("estimated_cost_usd")
    spent_usd = float(raw_cost) if raw_cost is not None else 0.0
    effective_cap = float(cap_usd) if cap_usd is not None and float(cap_usd) > 0 else None
    pct_used = round((spent_usd / effective_cap) * 100.0, 2) if effective_cap else None
    warning = bool(pct_used is not None and pct_used >= float(warn_threshold_pct))
    exceeded = bool(pct_used is not None and pct_used >= 100.0)
    status = "exceeded" if exceeded else ("warning" if warning else "ok")
    return {
        "agent_id": "AGENT-04-ACCOUNTANT",
        "spent_usd": round(spent_usd, 6),
        "cap_usd": round(effective_cap, 6) if effective_cap is not None else None,
        "pct_used": pct_used,
        "warn_threshold_pct": float(warn_threshold_pct),
        "warning": warning,
        "exceeded": exceeded,
        "status": status,
        "unknown_pricing_count": int(usage.get("unknown_pricing_count") or 0),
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
        round((total_cost / total_tokens) * 1000.0, 6) if total_tokens > 0 else 0.0
    )
    variance_usd = (
        round(total_cost - float(estimated_cost_usd), 6)
        if estimated_cost_usd is not None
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
    return {
        "schema_version": "1.0.0",
        "agent_id": "AGENT-04-ACCOUNTANT",
        "mission_id": mission_id,
        "total_cost_usd": total_cost,
        "estimated_sow_cost_usd": (
            round(float(estimated_cost_usd), 6) if estimated_cost_usd is not None else None
        ),
        "variance_usd": variance_usd,
        "total_tokens": total_tokens,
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
