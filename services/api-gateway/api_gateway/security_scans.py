"""PII and prompt-injection input scanning helpers for api-gateway."""

from __future__ import annotations

from typing import Any

from shared_runtime.pii_guard import detect_pii, redact_pii, scan_dict_for_pii
from shared_runtime.prompt_guard import check_prompt

from .schemas import MissionCreate

_PROMPT_RISK_PRIORITY = {"low": 1, "medium": 2, "high": 3, "critical": 4}
_MAX_SOURCE_CODE_SCAN_CHARS = 262_144
_PII_REDACT_SKIP_KEYS = frozenset(
    {"vault", "sensitive_input_scan", "prompt_input_scan", "chain_trace"}
)


def build_sensitive_input_scan(payload: MissionCreate) -> dict[str, Any]:
    """Return deterministic PII/secret scan metadata for user mission input.

    This intentionally records only field names, PII types, and counts. It never
    stores the matched values, which keeps the audit trail useful without
    duplicating sensitive input in metadata.
    """
    field_counts: dict[tuple[str, str], int] = {}

    def _record(field: str, text: str | None) -> None:
        if not text:
            return
        for match in detect_pii(text):
            key = (field, match.pii_type)
            field_counts[key] = field_counts.get(key, 0) + 1

    _record("prompt", payload.prompt)
    _record("source_code", payload.source_code)
    for index, directive in enumerate(payload.global_style_directives):
        _record(f"global_style_directives[{index}]", directive)
    for index, attachment in enumerate(payload.attachments):
        _record(f"attachments[{index}].filename", attachment.filename)
        _record(f"attachments[{index}].content_type", attachment.content_type)

    metadata = payload.metadata if isinstance(payload.metadata, dict) else {}
    for field_path, pii_type in scan_dict_for_pii(metadata, max_depth=4):
        if field_path in {"source_code", "prompt", "chain_trace"} or field_path.startswith("vault"):
            continue
        key = (f"metadata.{field_path}", pii_type)
        field_counts[key] = field_counts.get(key, 0) + 1

    fields: list[dict[str, Any]] = [
        {"field": field, "pii_type": pii_type, "match_count": count}
        for (field, pii_type), count in sorted(field_counts.items())
    ]
    pii_types = sorted({str(field["pii_type"]) for field in fields})
    total_matches = sum(int(field["match_count"]) for field in fields)
    return {
        "schema_version": "sensitive_input_scan.v1",
        "scanner": "shared_runtime.pii_guard",
        "has_sensitive_input": total_matches > 0,
        "total_matches": total_matches,
        "pii_types": pii_types,
        "fields": fields,
    }


def metadata_prompt_fields(
    value: Any,
    *,
    prefix: str = "metadata",
    depth: int = 0,
    max_depth: int = 4,
) -> list[tuple[str, str]]:
    if depth > max_depth:
        return []
    fields: list[tuple[str, str]] = []
    if isinstance(value, str):
        fields.append((prefix, value))
    elif isinstance(value, dict):
        for key, child in value.items():
            if not isinstance(key, str):
                continue
            if key in {"source_code", "prompt", "chain_trace", "vault"}:
                continue
            fields.extend(
                metadata_prompt_fields(
                    child,
                    prefix=f"{prefix}.{key}",
                    depth=depth + 1,
                    max_depth=max_depth,
                )
            )
    elif isinstance(value, list):
        for index, child in enumerate(value[:20]):
            fields.extend(
                metadata_prompt_fields(
                    child,
                    prefix=f"{prefix}[{index}]",
                    depth=depth + 1,
                    max_depth=max_depth,
                )
            )
    return fields


def _record_prompt_findings(
    findings: dict[tuple[str, str], dict[str, Any]],
    field: str,
    text: str | None,
) -> None:
    if not text:
        return
    result = check_prompt(text)
    if not result.is_suspicious:
        return
    for match in result.matches:
        key = (field, match.attack_type)
        row = findings.setdefault(
            key,
            {
                "field": field,
                "attack_type": match.attack_type,
                "risk_level": result.risk_level,
                "count": 0,
            },
        )
        row["count"] += 1
        if _PROMPT_RISK_PRIORITY.get(result.risk_level, 0) > _PROMPT_RISK_PRIORITY.get(
            str(row["risk_level"]), 0
        ):
            row["risk_level"] = result.risk_level


def _max_prompt_risk_level(finding_rows: list[dict[str, Any]]) -> str:
    return max(
        (str(row["risk_level"]) for row in finding_rows),
        key=lambda level: _PROMPT_RISK_PRIORITY.get(level, 0),
        default="low",
    )


def build_prompt_input_scan(payload: MissionCreate) -> dict[str, Any]:
    """Return prompt-injection scan metadata without copying matched text."""
    findings: dict[tuple[str, str], dict[str, Any]] = {}

    _record_prompt_findings(findings, "prompt", payload.prompt)
    if payload.source_code:
        _record_prompt_findings(
            findings,
            "source_code",
            payload.source_code[:_MAX_SOURCE_CODE_SCAN_CHARS],
        )
    for index, directive in enumerate(payload.global_style_directives):
        _record_prompt_findings(findings, f"global_style_directives[{index}]", directive)
    for index, attachment in enumerate(payload.attachments):
        _record_prompt_findings(findings, f"attachments[{index}].filename", attachment.filename)
        _record_prompt_findings(
            findings, f"attachments[{index}].content_type", attachment.content_type
        )

    metadata = payload.metadata if isinstance(payload.metadata, dict) else {}
    meta_source = metadata.get("source_code")
    if isinstance(meta_source, str) and meta_source and meta_source != payload.source_code:
        _record_prompt_findings(
            findings,
            "metadata.source_code",
            meta_source[:_MAX_SOURCE_CODE_SCAN_CHARS],
        )
    for field_path, text in metadata_prompt_fields(metadata):
        _record_prompt_findings(findings, field_path, text)

    finding_rows = sorted(findings.values(), key=lambda row: (row["field"], row["attack_type"]))
    return {
        "schema_version": "prompt_input_scan.v1",
        "scanner": "shared_runtime.prompt_guard",
        "has_prompt_injection_risk": bool(finding_rows),
        "max_risk_level": _max_prompt_risk_level(finding_rows),
        "attack_types": sorted({str(row["attack_type"]) for row in finding_rows}),
        "total_matches": sum(int(row["count"]) for row in finding_rows),
        "fields": finding_rows,
    }


def _redact_metadata_value(value: Any, *, depth: int = 0) -> Any:
    if depth > 6:
        return value
    if isinstance(value, str):
        cleaned, _ = redact_pii(value)
        return cleaned
    if isinstance(value, dict):
        return {
            key: (
                child
                if key in _PII_REDACT_SKIP_KEYS
                else _redact_metadata_value(child, depth=depth + 1)
            )
            for key, child in value.items()
        }
    if isinstance(value, list):
        return [_redact_metadata_value(item, depth=depth + 1) for item in value]
    return value


def redact_mission_input_pii(
    payload: MissionCreate,
    metadata: dict[str, Any],
) -> tuple[MissionCreate, dict[str, Any]]:
    """Redact PII from mission prompt, source_code, directives, and metadata."""
    redacted_prompt, _ = redact_pii(payload.prompt)
    redacted_source: str | None = payload.source_code
    if isinstance(payload.source_code, str) and payload.source_code:
        redacted_source, _ = redact_pii(payload.source_code)
    redacted_directives = [redact_pii(item)[0] for item in payload.global_style_directives]
    redacted_metadata = _redact_metadata_value(metadata)
    if not isinstance(redacted_metadata, dict):
        redacted_metadata = dict(metadata)
    if redacted_source is not None and "source_code" in redacted_metadata:
        redacted_metadata["source_code"] = redacted_source
    updated_payload = payload.model_copy(
        update={
            "prompt": redacted_prompt,
            "source_code": redacted_source,
            "global_style_directives": redacted_directives,
            "metadata": redacted_metadata,
        }
    )
    return updated_payload, redacted_metadata
