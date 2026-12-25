"""Compact, bounded payload summarization helpers shared across runtime services."""

from __future__ import annotations

from typing import Any

_SUMMARY_STRING_LIMIT = 240
_SUMMARY_COLLECTION_LIMIT = 8


def summarize_value(value: Any) -> Any:
    """Return a bounded, JSON-friendly summary of *value* for audit and telemetry logs."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        compact = " ".join(value.split())
        if len(compact) <= _SUMMARY_STRING_LIMIT:
            return compact
        return f"{compact[:_SUMMARY_STRING_LIMIT]}..."
    if isinstance(value, dict):
        items = list(value.items())[:_SUMMARY_COLLECTION_LIMIT]
        summarized_dict: dict[str, Any] = {
            str(key): summarize_value(item) for key, item in items
        }
        if len(value) > _SUMMARY_COLLECTION_LIMIT:
            summarized_dict["_truncated_keys"] = len(value) - _SUMMARY_COLLECTION_LIMIT
        return summarized_dict
    if isinstance(value, list):
        summarized_list: list[Any] = [
            summarize_value(item) for item in value[:_SUMMARY_COLLECTION_LIMIT]
        ]
        if len(value) > _SUMMARY_COLLECTION_LIMIT:
            summarized_list.append(
                {"_truncated_items": len(value) - _SUMMARY_COLLECTION_LIMIT}
            )
        return summarized_list
    return str(value)


def summarize_mapping(value: Any) -> dict[str, Any]:
    """Return a bounded summary dictionary when *value* is a dict, else an empty dict."""
    if not isinstance(value, dict):
        return {}
    summarized = summarize_value(value)
    return summarized if isinstance(summarized, dict) else {}
