"""Protocol Bus producer helpers — POST typed messages to the protocol-bus-mcp
``/send`` endpoint.

The bus authenticates each request with the shared ``X-API-Key`` (validated via
``hmac.compare_digest`` against ``MCP_API_KEY``) and requires the ``X-Agent-Id``
header to equal the envelope ``sender``. Senders must match the bus
``AGENT_ID_PATTERN`` (``^AGENT-\\d{2}-[A-Z0-9-]+$``).

Sends remain non-raising by default. EDCP command paths can decide whether a
``False`` return should block their own progression once a lane becomes
load-bearing.
"""
from __future__ import annotations

import inspect
import json
import logging
import uuid
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen  # noqa: S310 — only http/https; patched in tests

from shared_runtime.agent_auth import agent_hmac_secret as _agent_hmac_secret
from shared_runtime.agent_auth import sign_agent_message
from shared_runtime.tracing import inject_trace_headers

LOGGER = logging.getLogger(__name__)


def _build_agent_signature(
    *,
    sender: str,
    secret: str,
    payload: dict[str, Any],
    request_body: dict[str, Any],
) -> str:
    """Sign outbound message, forwarding envelope routing/replay fields when supported."""
    params = inspect.signature(sign_agent_message).parameters
    kwargs: dict[str, Any] = {}
    for field in ("recipient", "protocol", "correlation_id", "schema_version", "priority"):
        if field in params:
            kwargs[field] = request_body.get(field)
    return sign_agent_message(sender, secret, payload, **kwargs)


def _protocol_bus_url(settings: Any) -> str | None:
    url = str(
        getattr(settings, "protocol_bus_url", "")
        or getattr(settings, "mcp_url", "")
        or ""
    ).strip()
    return url or None


def _protocol_bus_api_key(settings: Any) -> str:
    return str(
        getattr(settings, "protocol_bus_api_key", "")
        or getattr(settings, "mcp_api_key", "")
        or ""
    )


def send_protocol_message(
    *,
    settings: Any,
    protocol: str,
    sender: str,
    recipient: str | list[str],
    payload: dict[str, Any],
    priority: str = "normal",
    correlation_id: str | None = None,
    timeout: float = 5.0,
) -> bool:
    """POST a single message to the Protocol Bus ``/send`` endpoint.

    Returns True when the bus accepts the message (HTTP < 300). Returns False —
    never raises — on a missing URL, network error, or non-2xx response, so
    callers can treat this as fire-and-forget telemetry.
    """
    bus_url = _protocol_bus_url(settings)
    if not bus_url:
        LOGGER.debug(
            "protocol_bus_producer: Protocol Bus URL not configured, skipping %s send",
            protocol,
        )
        return False

    request_body: dict[str, Any] = {
        "schema_version": "v1",
        "protocol": protocol,
        "sender": sender,
        "recipient": recipient,
        "correlation_id": correlation_id or f"{protocol}-{uuid.uuid4()}",
        "priority": priority,
        "payload": payload,
    }
    trace_headers = inject_trace_headers({})
    if trace_headers.get("traceparent"):
        request_body["traceparent"] = trace_headers["traceparent"]
    if trace_headers.get("tracestate"):
        request_body["tracestate"] = trace_headers["tracestate"]

    try:
        body = json.dumps(request_body, separators=(",", ":")).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "X-API-Key": _protocol_bus_api_key(settings),
            "X-Agent-Id": sender,
        }
        headers.update(trace_headers)
        secret = _agent_hmac_secret(sender)
        if secret:
            headers["X-Agent-Signature"] = _build_agent_signature(
                sender=sender,
                secret=secret,
                payload=payload,
                request_body=request_body,
            )
        req = Request(
            f"{bus_url.rstrip('/')}/send",
            data=body,
            method="POST",
            headers=headers,
        )
        with urlopen(req, timeout=timeout) as resp:  # nosec B310
            status = resp.status
        if status < 300:
            LOGGER.info(
                "protocol_bus_producer: %s message sent sender=%s recipient=%s",
                protocol,
                sender,
                recipient,
            )
            return True
        LOGGER.warning(
            "protocol_bus_producer: %s send returned HTTP %s (sender=%s)",
            protocol,
            status,
            sender,
        )
        return False
    except Exception as exc:
        LOGGER.warning(
            "protocol_bus_producer: %s send failed (sender=%s): %s",
            protocol,
            sender,
            exc,
        )
        return False


def fetch_lane_activity(*, settings: Any, timeout: float = 3.0) -> dict[str, Any] | None:
    """GET the Protocol Bus MCP's read-only ``/lane-stats`` snapshot.

    PBLA-05 observability only — never raises, returns ``None`` on any
    missing URL, network error, or non-2xx response so callers (the
    operations-summary route) can treat a bus outage as "unknown" rather
    than fail the whole snapshot.
    """
    bus_url = _protocol_bus_url(settings)
    if not bus_url:
        return None
    try:
        req = Request(
            f"{bus_url.rstrip('/')}/lane-stats",
            method="GET",
            headers={
                "X-API-Key": _protocol_bus_api_key(settings),
                "X-Agent-Id": "AGENT-00-ORCHESTRATOR",
            },
        )
        with urlopen(req, timeout=timeout) as resp:  # nosec B310
            if resp.status >= 300:
                LOGGER.warning(
                    "protocol_bus_producer: lane-stats fetch returned HTTP %s",
                    resp.status,
                )
                return None
            data = json.loads(resp.read().decode("utf-8"))
            return data if isinstance(data, dict) else None
    except (URLError, TimeoutError, ValueError) as exc:
        LOGGER.warning("protocol_bus_producer: lane-stats fetch failed: %s", exc)
        return None
    except Exception as exc:
        LOGGER.warning("protocol_bus_producer: lane-stats fetch failed unexpectedly: %s", exc)
        return None


def send_alpha_directive(
    *,
    settings: Any,
    sender: str,
    recipient: str,
    target_pod: str,
    directive_type: str,
    directive: dict[str, Any],
    priority: str = "normal",
    global_style_directives: list[str] | None = None,
    correlation_id: str | None = None,
) -> bool:
    """Send a Protocol Alpha (directive) message — e.g. CEO → Pod Manager.

    Builds a bus-valid ``AlphaPayload`` (``schema_version``/``priority``/
    ``target_pod``/``directive_type``/``directive``/``global_style_directives``)
    and posts it to the recipient's Alpha lane. Fire-and-forget.
    """
    payload = {
        "schema_version": "v1",
        "priority": priority,
        "target_pod": target_pod,
        "directive_type": directive_type,
        "directive": directive,
        "global_style_directives": global_style_directives or [],
    }
    return send_protocol_message(
        settings=settings,
        protocol="alpha",
        sender=sender,
        recipient=recipient,
        payload=payload,
        priority=priority,
        correlation_id=correlation_id,
    )


def send_omega_message(
    *,
    settings: Any,
    sender: str,
    recipient: str | list[str],
    user_intent: str,
    feature_contract: dict[str, Any] | None = None,
    visual_blueprint: dict[str, Any] | None = None,
    attachments: list[dict[str, Any]] | None = None,
    global_style_directives: list[str] | None = None,
    priority: str = "normal",
    correlation_id: str | None = None,
) -> bool:
    """Send a Protocol Omega user-intent / planning-handoff message.

    Omega's current bus schema is intentionally user-intent oriented. Internal
    handoff metadata such as ``message_type`` should ride inside
    ``feature_contract`` until EDCP-02 promotes a specific charter-ready event.
    """
    payload = {
        "schema_version": "v1",
        "feature_contract": feature_contract or {},
        "visual_blueprint": visual_blueprint or {},
        "user_intent": user_intent or "mission handoff",
        "attachments": attachments or [],
        "global_style_directives": global_style_directives or [],
    }
    return send_protocol_message(
        settings=settings,
        protocol="omega",
        sender=sender,
        recipient=recipient,
        payload=payload,
        priority=priority,
        correlation_id=correlation_id,
    )


def send_beta_result(
    *,
    settings: Any,
    sender: str,
    recipient: str | list[str],
    logicnode_id: str,
    confidence_score: float,
    source_language: str,
    payload: dict[str, Any] | None = None,
    priority: str = "normal",
    correlation_id: str | None = None,
) -> bool:
    """Send a Protocol Beta work-product / LogicNode result message."""
    beta_payload = {
        "schema_version": "v1",
        "logicnode_id": logicnode_id,
        "confidence_score": float(confidence_score),
        "source_language": source_language,
        "payload": payload or {},
    }
    return send_protocol_message(
        settings=settings,
        protocol="beta",
        sender=sender,
        recipient=recipient,
        payload=beta_payload,
        priority=priority,
        correlation_id=correlation_id,
    )


_DELTA_AUDIT_RESULT_MAP: dict[str, str] = {
    "pass": "pass",
    "passed": "pass",
    "approved": "pass",
    "verified": "pass",
    "ok": "pass",
    "fail": "fail",
    "failed": "fail",
    "rejected": "fail",
    "error": "fail",
    "warn": "warning",
    "warning": "warning",
    "advisory": "warning",
    "skipped": "warning",
    "not_executed": "warning",
    "not_applicable": "warning",
    "dry_run": "warning",
}


def _normalize_delta_audit_result(value: Any) -> str:
    """Map producer verdict labels onto ``DeltaPayload.audit_result``."""
    raw = str(value or "").strip().lower()
    return _DELTA_AUDIT_RESULT_MAP.get(raw, raw or "warning")


def send_delta_audit(
    *,
    settings: Any,
    sender: str,
    recipient: str | list[str],
    audit_result: str,
    verification_method: str,
    tolerance_score: float,
    findings: dict[str, Any] | None = None,
    priority: str = "normal",
    correlation_id: str | None = None,
) -> bool:
    """Send a Protocol Delta audit/verification result message."""
    delta_payload = {
        "schema_version": "v1",
        "audit_result": _normalize_delta_audit_result(audit_result),
        "verification_method": verification_method,
        "tolerance_score": float(tolerance_score),
        "findings": findings or {},
    }
    return send_protocol_message(
        settings=settings,
        protocol="delta",
        sender=sender,
        recipient=recipient,
        payload=delta_payload,
        priority=priority,
        correlation_id=correlation_id,
    )


def send_sigma_knowledge(
    *,
    settings: Any,
    sender: str,
    recipient: str | list[str],
    knowledge_type: str,
    embedding_ref: str,
    relevance_scope: str,
    content: dict[str, Any] | None = None,
    priority: str = "normal",
    correlation_id: str | None = None,
) -> bool:
    """Send a Protocol Sigma knowledge/standards dissemination message."""
    sigma_payload = {
        "schema_version": "v1",
        "knowledge_type": knowledge_type,
        "embedding_ref": embedding_ref,
        "relevance_scope": relevance_scope,
        "content": content or {},
    }
    return send_protocol_message(
        settings=settings,
        protocol="sigma",
        sender=sender,
        recipient=recipient,
        payload=sigma_payload,
        priority=priority,
        correlation_id=correlation_id,
    )


def send_rho_control(
    *,
    settings: Any,
    sender: str,
    recipient: str | list[str],
    token_budget: int,
    rate_limit_action: str,
    agent_target: str,
    metadata: dict[str, Any] | None = None,
    priority: str = "normal",
    correlation_id: str | None = None,
) -> bool:
    """Send a Protocol Rho traffic-control/routing telemetry message."""
    rho_payload = {
        "schema_version": "v1",
        "token_budget": int(token_budget),
        "rate_limit_action": rate_limit_action,
        "agent_target": agent_target,
        "metadata": metadata or {},
    }
    return send_protocol_message(
        settings=settings,
        protocol="rho",
        sender=sender,
        recipient=recipient,
        payload=rho_payload,
        priority=priority,
        correlation_id=correlation_id,
    )
