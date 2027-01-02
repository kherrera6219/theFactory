"""spend_reservations_db.py — Durable write-ahead LLM spend reservations (V022).

Provides cross-process, transactional spend reservation accounting backed by
PostgreSQL ``llm_spend_reservations``. Reservations are serialized per mission
with ``pg_advisory_xact_lock(hashtextextended(mission_id, 0))`` so PgBouncer
transaction pooling remains safe and concurrent workers cannot exceed a mission
spend cap. Estimates are quantized to 8 decimal places with ``ROUND_CEILING``
(worst-case reserve, aligned with ``V007`` ``NUMERIC(12, 8)``), while settled
actual amounts and caps use ``ROUND_HALF_UP``.
"""
from __future__ import annotations

import math
from collections.abc import Callable
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from . import storage_core
from .storage_core import _to_iso, db_connect, get_connection

_USD_QUANT = Decimal("0.00000001")
_MAX_USD = Decimal("9999.99999999")
_ORIG_DB_CONNECT = db_connect
_VALID_FINAL_STATES = frozenset({"settled", "released"})
_MAX_AMBIGUITY_REASON_LEN = 1000

ConnectFn = Callable[[Any], Any]


def _open_conn(settings: Any, connect: ConnectFn | None = None) -> Any:
    """Open a primary-DB connection, preserving PgBouncer compatibility.

    Uses an explicit ``connect`` factory when supplied, honors monkeypatches on
    ``db_connect``, uses the initialized pool via ``get_connection()`` when
    available, and otherwise opens a direct connection to
    ``settings.postgres_url`` with ``prepare_threshold=None`` and no startup
    ``options`` (PgBouncer transaction-mode compatible).
    """
    if connect is not None:
        return connect(settings)
    if db_connect is not _ORIG_DB_CONNECT:
        return db_connect(settings)
    if storage_core._pool is not None:
        return get_connection()
    if storage_core.psycopg is None:
        raise RuntimeError("psycopg dependency is not installed")
    return storage_core.psycopg.connect(
        settings.postgres_url,
        autocommit=True,
        prepare_threshold=None,
        connect_timeout=10,
    )


def _require_non_empty(value: str, field_name: str) -> str:
    cleaned = str(value or "").strip()
    if not cleaned:
        raise ValueError(f"{field_name} must be a non-empty string")
    return cleaned


def _to_usd(
    value: float | int | Decimal,
    field_name: str,
    *,
    rounding: str = ROUND_HALF_UP,
) -> Decimal:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be a valid decimal, not bool")
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be a valid decimal") from exc
    if not dec.is_finite():
        raise ValueError(f"{field_name} must be finite")
    if dec < 0:
        raise ValueError(f"{field_name} must be non-negative")
    if dec > _MAX_USD:
        raise ValueError(f"{field_name} exceeds maximum {_MAX_USD}")
    quantized = dec.quantize(_USD_QUANT, rounding=rounding)
    if quantized > _MAX_USD:
        raise ValueError(f"{field_name} exceeds maximum {_MAX_USD}")
    return quantized


def _row_to_dict(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "mission_id": str(row[0]),
        "request_id": str(row[1]),
        "tenant_id": str(row[2]),
        "state": str(row[3]),
        "reserved_usd": float(row[4]),
        "settled_usd": float(row[5]) if row[5] is not None else None,
        "provider_idempotency_key": str(row[6]) if row[6] is not None else None,
        "fencing_epoch": int(row[7]),
        "lease_expires_at": _to_iso(row[8]),
        "ambiguity_reason": str(row[9]) if row[9] is not None else None,
        "created_at": _to_iso(row[10]),
        "updated_at": _to_iso(row[11]),
    }


def _check_existing_reservation(cur: Any, mission_id: str, request_id: str) -> tuple[bool, str] | None:
    cur.execute(
        """
        SELECT state, (lease_expires_at > NOW()) AS lease_active
        FROM llm_spend_reservations
        WHERE mission_id = %s AND request_id = %s
        """,
        (mission_id, request_id),
    )
    row = cur.fetchone()
    if row is None:
        return None
    existing_state = str(row[0])
    if existing_state == "reserved":
        lease_active = len(row) >= 2 and row[1] is True
        if not lease_active:
            return False, "reservation_expired"
        return True, "already_reserved"
    return False, f"duplicate_{existing_state}"


def _fetch_committed_spend(cur: Any, mission_id: str) -> tuple[Decimal, Decimal]:
    cur.execute(
        """
        SELECT COALESCE(SUM(estimated_cost_usd), 0)
        FROM llm_usage_events
        WHERE mission_id = %s
        """,
        (mission_id,),
    )
    actual_row = cur.fetchone()
    actual = Decimal(str(actual_row[0])) if actual_row and actual_row[0] is not None else Decimal("0")

    cur.execute(
        """
        SELECT COALESCE(SUM(reserved_usd), 0)
        FROM llm_spend_reservations
        WHERE mission_id = %s
          AND (
              (state = 'reserved' AND lease_expires_at > NOW())
              OR state = 'ambiguous'
          )
        """,
        (mission_id,),
    )
    inflight_row = cur.fetchone()
    inflight = (
        Decimal(str(inflight_row[0])) if inflight_row and inflight_row[0] is not None else Decimal("0")
    )
    return actual, inflight


def reserve_spend_durable(
    settings: Any,
    *,
    mission_id: str,
    request_id: str,
    estimated_usd: float | int | Decimal,
    cap_usd: float | int | Decimal | None,
    tenant_id: str = "default",
    lease_seconds: float | int = 120,
    fencing_epoch: int = 0,
    provider_idempotency_key: str | None = None,
    connect: ConnectFn | None = None,
) -> tuple[bool, str]:
    """Atomically reserve worst-case spend in ``llm_spend_reservations``.

    Uses a mission-scoped transaction advisory lock so concurrent processes
    cannot overspend ``cap_usd``. Counts both unexpired ``reserved`` rows and
    all ``ambiguous`` rows toward in-flight spend.
    """
    mid = _require_non_empty(mission_id, "mission_id")
    rid = _require_non_empty(request_id, "request_id")
    tenant = _require_non_empty(tenant_id, "tenant_id")
    estimate = _to_usd(estimated_usd, "estimated_usd", rounding=ROUND_CEILING)
    cap = _to_usd(cap_usd, "cap_usd") if cap_usd is not None else None
    raw_lease = float(lease_seconds)
    if not math.isfinite(raw_lease):
        raise ValueError("lease_seconds must be finite")
    lease_secs = max(1.0, raw_lease)
    epoch = max(0, int(fencing_epoch))

    with _open_conn(settings, connect) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (mid,))

                existing = _check_existing_reservation(cur, mid, rid)
                if existing is not None:
                    return existing

                actual, inflight = _fetch_committed_spend(cur, mid)
                if cap is not None and (actual + inflight + estimate) > cap:
                    return False, "spend_cap_exceeded"

                cur.execute(
                    """
                    INSERT INTO llm_spend_reservations (
                        mission_id, request_id, tenant_id, state, reserved_usd,
                        provider_idempotency_key, fencing_epoch, lease_expires_at,
                        created_at, updated_at
                    ) VALUES (
                        %s, %s, %s, 'reserved', %s,
                        %s, %s, NOW() + make_interval(secs => %s),
                        NOW(), NOW()
                    )
                    ON CONFLICT (mission_id, request_id) DO NOTHING
                    """,
                    (mid, rid, tenant, estimate, provider_idempotency_key, epoch, lease_secs),
                )
                return (True, "reserved") if cur.rowcount == 1 else (False, "duplicate_request")


def settle_spend_reservation(
    settings: Any,
    *,
    mission_id: str,
    request_id: str,
    actual_usd: float | int | Decimal,
    connect: ConnectFn | None = None,
) -> bool:
    """Transition a ``reserved`` row to ``settled`` with its actual cost."""
    mid = _require_non_empty(mission_id, "mission_id")
    rid = _require_non_empty(request_id, "request_id")
    settled = _to_usd(actual_usd, "actual_usd")

    with _open_conn(settings, connect) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE llm_spend_reservations
                    SET state = 'settled',
                        settled_usd = %s,
                        updated_at = NOW()
                    WHERE mission_id = %s
                      AND request_id = %s
                      AND state = 'reserved'
                    """,
                    (settled, mid, rid),
                )
                return bool(cur.rowcount == 1)


def release_spend_reservation(
    settings: Any,
    *,
    mission_id: str,
    request_id: str,
    connect: ConnectFn | None = None,
) -> bool:
    """Transition a ``reserved`` row to ``released``."""
    mid = _require_non_empty(mission_id, "mission_id")
    rid = _require_non_empty(request_id, "request_id")

    with _open_conn(settings, connect) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE llm_spend_reservations
                    SET state = 'released',
                        updated_at = NOW()
                    WHERE mission_id = %s
                      AND request_id = %s
                      AND state = 'reserved'
                    """,
                    (mid, rid),
                )
                return bool(cur.rowcount == 1)


def mark_spend_reservation_ambiguous(
    settings: Any,
    *,
    mission_id: str,
    request_id: str,
    reason: str = "",
    connect: ConnectFn | None = None,
) -> bool:
    """Transition a ``reserved`` row to ``ambiguous`` so it is never auto-retried."""
    mid = _require_non_empty(mission_id, "mission_id")
    rid = _require_non_empty(request_id, "request_id")
    safe_reason = str(reason or "")[:_MAX_AMBIGUITY_REASON_LEN]

    with _open_conn(settings, connect) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE llm_spend_reservations
                    SET state = 'ambiguous',
                        ambiguity_reason = %s,
                        updated_at = NOW()
                    WHERE mission_id = %s
                      AND request_id = %s
                      AND state = 'reserved'
                    """,
                    (safe_reason, mid, rid),
                )
                return bool(cur.rowcount == 1)


def list_ambiguous_reservations(
    settings: Any,
    *,
    mission_id: str | None = None,
    tenant_id: str | None = None,
    connect: ConnectFn | None = None,
) -> list[dict[str, Any]]:
    """List ``ambiguous`` reservations from the primary DB (non-empty blocks cutover)."""
    clauses = ["state = 'ambiguous'"]
    params: list[Any] = []
    if mission_id is not None:
        clauses.append("mission_id = %s")
        params.append(_require_non_empty(mission_id, "mission_id"))
    if tenant_id is not None:
        clauses.append("tenant_id = %s")
        params.append(_require_non_empty(tenant_id, "tenant_id"))

    where_sql = " AND ".join(clauses)
    sql = (
        "SELECT mission_id, request_id, tenant_id, state, reserved_usd, settled_usd, "
        "provider_idempotency_key, fencing_epoch, lease_expires_at, ambiguity_reason, "
        "created_at, updated_at "
        f"FROM llm_spend_reservations WHERE {where_sql} "  # nosec B608
        "ORDER BY created_at ASC, mission_id ASC, request_id ASC"
    )
    with _open_conn(settings, connect) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, tuple(params))
            return [_row_to_dict(row) for row in (cur.fetchall() or [])]


def reconcile_ambiguous_reservation(
    settings: Any,
    *,
    mission_id: str,
    request_id: str,
    final_state: str,
    actual_usd: float | int | Decimal | None = None,
    connect: ConnectFn | None = None,
) -> bool:
    """Resolve an ``ambiguous`` reservation into ``settled`` or ``released``."""
    mid = _require_non_empty(mission_id, "mission_id")
    rid = _require_non_empty(request_id, "request_id")
    target = str(final_state or "").strip().lower()
    if target not in _VALID_FINAL_STATES:
        raise ValueError(f"final_state must be one of {sorted(_VALID_FINAL_STATES)}")
    settled: Decimal | None = None
    if target == "settled" and actual_usd is not None:
        settled = _to_usd(actual_usd, "actual_usd")

    with _open_conn(settings, connect) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE llm_spend_reservations
                    SET state = %s,
                        settled_usd = %s,
                        updated_at = NOW()
                    WHERE mission_id = %s
                      AND request_id = %s
                      AND state = 'ambiguous'
                    """,
                    (target, settled, mid, rid),
                )
                return bool(cur.rowcount == 1)
