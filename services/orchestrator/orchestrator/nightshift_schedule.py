"""Next-run calculation for the five-field cron schedules used by Night Shift policies."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_FIELD_RANGES: tuple[tuple[str, int, int], ...] = (
    ("minute", 0, 59),
    ("hour", 0, 23),
    ("day of month", 1, 31),
    ("month", 1, 12),
    ("day of week", 0, 7),
)
# Long enough to reach the next 29 February across a skipped leap year.
_MAX_SEARCH_DAYS = 366 * 8 + 2


def _parse_number(raw: str, label: str) -> int:
    if not raw.isdigit():
        raise ValueError(f"Invalid {label} in schedule: {raw!r}")
    return int(raw)


def _parse_field(raw: str, label: str, low: int, high: int) -> set[int]:
    values: set[int] = set()
    for part in raw.split(","):
        body, _, step_raw = part.partition("/")
        step = _parse_number(step_raw, label) if "/" in part else 1
        if body == "*":
            start, end = low, high
        elif "-" in body:
            first, _, last = body.partition("-")
            start, end = _parse_number(first, label), _parse_number(last, label)
        else:
            start = _parse_number(body, label)
            end = high if "/" in part else start
        if step < 1 or start < low or end > high or start > end:
            raise ValueError(f"Invalid {label} in schedule: {part!r}")
        values.update(range(start, end + 1, step))
    return values


def _parse_cron(expression: str) -> list[set[int]]:
    fields = str(expression or "").split()
    if len(fields) != len(_FIELD_RANGES):
        raise ValueError("A schedule needs five fields: minute hour day month weekday.")
    return [
        _parse_field(raw, label, low, high)
        for raw, (label, low, high) in zip(fields, _FIELD_RANGES, strict=True)
    ]


def _day_matches(day: date, parsed: list[set[int]], *, any_dom: bool, any_dow: bool) -> bool:
    if day.month not in parsed[3]:
        return False
    in_dom = day.day in parsed[2]
    # Cron counts Sunday as both 0 and 7.
    weekday = day.isoweekday() % 7
    in_dow = weekday in parsed[4] or (weekday == 0 and 7 in parsed[4])
    if any_dom or any_dow:
        return in_dom and in_dow
    return in_dom or in_dow


def next_scheduled_run(
    cron_expr: str, timezone: str = "UTC", *, after: datetime | None = None
) -> datetime:
    """Return the first time after *after* that matches *cron_expr* in *timezone*, in UTC.

    Raises ``ValueError`` for a schedule or timezone that cannot be used.
    """
    parsed = _parse_cron(cron_expr)
    try:
        zone = ZoneInfo(str(timezone or "UTC").strip()) if timezone != "UTC" else UTC
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise ValueError(f"Unknown timezone: {timezone!r}") from exc
    start = (after or datetime.now(UTC)).astimezone(UTC)
    fields = str(cron_expr).split()
    any_dom, any_dow = fields[2].startswith("*"), fields[4].startswith("*")
    first_day = start.astimezone(zone).date()
    for offset in range(_MAX_SEARCH_DAYS):
        day = first_day + timedelta(days=offset)
        if not _day_matches(day, parsed, any_dom=any_dom, any_dow=any_dow):
            continue
        candidates = (
            datetime.combine(day, time(hour, minute), tzinfo=zone).astimezone(UTC)
            for hour in parsed[1]
            for minute in parsed[0]
        )
        upcoming = min((c for c in candidates if c > start), default=None)
        if upcoming is not None:
            return upcoming
    raise ValueError(f"Schedule {cron_expr!r} never runs.")


__all__ = ["next_scheduled_run"]
