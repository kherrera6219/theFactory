"""Shared cursor pagination, filtering, allowlisted sorting, and RFC 8288 Link headers."""

from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

MAX_CURSOR_LENGTH = 512
VALID_SORT_DIRS = frozenset({"asc", "desc"})


@dataclass(frozen=True)
class CursorState:
    """Decoded state carried inside an opaque pagination cursor."""

    offset: int
    sort_by: str | None = None
    sort_dir: str = "desc"


@dataclass(frozen=True)
class PageResult:
    """Paginated slice result along with cursor metadata for response headers."""

    items: list[Any]
    has_more: bool
    next_cursor: str | None
    offset: int
    sort_by: str | None
    sort_dir: str


def _validate_offset(offset: Any) -> int:
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ValueError("offset must be a non-negative integer")
    return offset


def _validate_sort_dir(sort_dir: str) -> str:
    if sort_dir not in VALID_SORT_DIRS:
        raise ValueError(f"sort_dir must be one of {sorted(VALID_SORT_DIRS)}")
    return sort_dir


def encode_cursor(offset: int, sort_by: str | None = None, sort_dir: str = "desc") -> str:
    """Encode pagination offset and sort metadata as URL-safe unpadded base64 JSON."""
    payload: dict[str, Any] = {"o": _validate_offset(offset), "d": _validate_sort_dir(sort_dir)}
    if sort_by is not None:
        payload["s"] = sort_by
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_cursor(raw: str) -> CursorState:
    """Decode and strictly validate an opaque pagination cursor."""
    if not isinstance(raw, str):
        raise ValueError("cursor must be a string")
    token = raw.strip()
    if not token or len(token) > MAX_CURSOR_LENGTH:
        raise ValueError("invalid cursor length")
    padded = token + ("=" * ((-len(token)) % 4))
    try:
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise ValueError("invalid cursor encoding") from exc
    if not isinstance(payload, dict) or "o" not in payload:
        raise ValueError("invalid cursor payload")
    sort_by = payload.get("s")
    if sort_by is not None and (not isinstance(sort_by, str) or not sort_by or len(sort_by) > 64):
        raise ValueError("invalid cursor sort_by")
    return CursorState(
        offset=_validate_offset(payload.get("o")),
        sort_by=sort_by,
        sort_dir=_validate_sort_dir(str(payload.get("d", "desc"))),
    )


def _extract_field(item: Any, field: str) -> Any:
    return item.get(field) if isinstance(item, Mapping) else getattr(item, field, None)


def _normalize_sort_value(value: Any) -> tuple[int, Any]:
    if isinstance(value, Enum):
        value = value.value
    if isinstance(value, datetime):
        dt = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
        return (0, dt.isoformat())
    if isinstance(value, bool):
        return (1, int(value))
    if isinstance(value, (int, float)):
        return (1, float(value))
    if isinstance(value, str):
        return (2, value.casefold())
    return (3, str(value))


def _sort_items(items: list[Any], sort_field: str, sort_dir: str) -> list[Any]:
    present = [item for item in items if _extract_field(item, sort_field) is not None]
    missing = [item for item in items if _extract_field(item, sort_field) is None]
    present.sort(
        key=lambda item: _normalize_sort_value(_extract_field(item, sort_field)),
        reverse=(sort_dir == "desc"),
    )
    return present + missing


def _resolve_query_state(
    *,
    offset: int,
    cursor: str | None,
    sort_by: str | None,
    sort_dir: str | None,
    allowed_sort_fields: Sequence[str],
    default_sort_field: str | None,
) -> tuple[int, str | None, str]:
    if cursor is not None:
        state = decode_cursor(cursor)
        if sort_by and state.sort_by is not None and sort_by != state.sort_by:
            raise ValueError("cursor sort_by does not match requested sort_by")
        if sort_dir and sort_dir != state.sort_dir:
            raise ValueError("cursor sort_dir does not match requested sort_dir")
        start, eff_sort_by, eff_sort_dir = state.offset, sort_by or state.sort_by or default_sort_field, sort_dir or state.sort_dir
    else:
        start, eff_sort_by, eff_sort_dir = _validate_offset(offset), sort_by or default_sort_field, sort_dir or "desc"
    _validate_sort_dir(eff_sort_dir)
    if eff_sort_by and allowed_sort_fields and eff_sort_by not in allowed_sort_fields:
        raise ValueError(f"unsupported sort_by field: {eff_sort_by}")
    return start, eff_sort_by, eff_sort_dir


def apply_collection_query(
    items: Sequence[Any],
    *,
    limit: int,
    offset: int = 0,
    cursor: str | None = None,
    sort_by: str | None = None,
    sort_dir: str | None = None,
    allowed_sort_fields: Sequence[str] = (),
    default_sort_field: str | None = None,
    field_aliases: Mapping[str, str] | None = None,
    filter_fn: Callable[[Any], bool] | None = None,
) -> PageResult:
    """Filter, sort, and cursor-paginate a collection in memory."""
    start, eff_sort_by, eff_sort_dir = _resolve_query_state(
        offset=offset, cursor=cursor, sort_by=sort_by, sort_dir=sort_dir,
        allowed_sort_fields=allowed_sort_fields, default_sort_field=default_sort_field,
    )
    filtered = [item for item in items if filter_fn(item)] if filter_fn is not None else list(items)
    if eff_sort_by:
        sort_field = field_aliases.get(eff_sort_by, eff_sort_by) if field_aliases else eff_sort_by
        filtered = _sort_items(filtered, sort_field, eff_sort_dir)
    end = start + max(0, int(limit))
    has_more = end < len(filtered)
    next_cursor = encode_cursor(end, sort_by=eff_sort_by, sort_dir=eff_sort_dir) if has_more else None
    return PageResult(filtered[start:end], has_more, next_cursor, start, eff_sort_by, eff_sort_dir)


def attach_pagination_headers(response: Any, request_url: Any, page: PageResult, *, limit: int) -> None:
    """Attach X-Has-More, X-Next-Cursor, and RFC 8288 Link rel='next' headers."""
    if response is None:
        return
    response.headers["X-Has-More"] = "true" if page.has_more else "false"
    if not (page.has_more and page.next_cursor):
        return
    response.headers["X-Next-Cursor"] = page.next_cursor
    parts = urlsplit(str(request_url))
    pairs = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k not in {"cursor", "offset", "limit"}]
    pairs.extend((("limit", str(limit)), ("cursor", page.next_cursor)))
    next_url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(pairs), parts.fragment))
    response.headers["Link"] = f'<{next_url}>; rel="next"'
