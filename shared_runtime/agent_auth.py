"""Per-agent HMAC-SHA256 message signing for the Protocol Bus.

Each agent holds a per-agent shared secret. A message is signed over
``{agent_id}:{timestamp}:{canonical_body}`` so a captured signature cannot be
replayed past ``max_age_seconds`` nor reused by a different agent identity.

The canonical body is the same compact, key-sorted JSON the rest of the codebase
uses for signing/digesting, so signer and verifier agree byte-for-byte.

This is intentionally separate from :mod:`shared_runtime.crypto_signing` (ECDSA
artifact signatures): HMAC is a cheap, symmetric, per-message authenticator for
the live message bus, not a long-lived artifact signature.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import time

logger = logging.getLogger(__name__)


def agent_hmac_secret(agent_id: str) -> str | None:
    """Resolve optional per-agent HMAC signing secret from environment variables.

    ``AGENT-31-PYTHON`` maps to ``AGENT_HMAC_SECRET_31_PYTHON``. Returns
    ``None`` when unset or blank.
    """
    short_code = agent_id.strip().upper()
    if short_code.startswith("AGENT-"):
        short_code = short_code[len("AGENT-"):]
    env_name = f"AGENT_HMAC_SECRET_{short_code.replace('-', '_')}"
    secret = os.getenv(env_name, "").strip()
    return secret or None


_V2_PREFIX = "v2:"


def _canonical_routing_json(
    *,
    recipient: str | None = None,
    protocol: str | None = None,
    correlation_id: str | None = None,
    schema_version: str | None = None,
    priority: str | None = None,
) -> str:
    fields = {
        "correlation_id": str(correlation_id or ""),
        "priority": str(priority or ""),
        "protocol": str(protocol or ""),
        "recipient": str(recipient or ""),
        "schema_version": str(schema_version or ""),
    }
    return json.dumps(fields, sort_keys=True, separators=(",", ":"))


def _has_routing_fields(
    *,
    recipient: str | None,
    protocol: str | None,
    correlation_id: str | None,
    schema_version: str | None,
    priority: str | None,
) -> bool:
    return any(
        val is not None
        for val in (recipient, protocol, correlation_id, schema_version, priority)
    )


def sign_agent_message(
    agent_id: str,
    agent_secret: str,
    payload: dict,
    *,
    recipient: str | None = None,
    protocol: str | None = None,
    correlation_id: str | None = None,
    schema_version: str | None = None,
    priority: str | None = None,
) -> str:
    """Return a signed header value for *payload*.

    When routing/replay metadata (``recipient``, ``protocol``, ``correlation_id``,
    ``schema_version``, ``priority``) is supplied, emits a ``v2:{timestamp}:{hex}``
    envelope-bound MAC; otherwise preserves the legacy ``{timestamp}:{hex}`` format.
    """
    if not agent_id.strip():
        raise ValueError("agent_id must not be empty")
    if not agent_secret:
        raise ValueError("agent_secret must not be empty")
    timestamp = str(int(time.time()))
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    if _has_routing_fields(
        recipient=recipient,
        protocol=protocol,
        correlation_id=correlation_id,
        schema_version=schema_version,
        priority=priority,
    ):
        routing_json = _canonical_routing_json(
            recipient=recipient,
            protocol=protocol,
            correlation_id=correlation_id,
            schema_version=schema_version,
            priority=priority,
        )
        message = f"{agent_id}:{timestamp}:{routing_json}:{body}"
        sig = hmac.new(agent_secret.encode(), message.encode(), hashlib.sha256).hexdigest()
        return f"{_V2_PREFIX}{timestamp}:{sig}"
    message = f"{agent_id}:{timestamp}:{body}"
    sig = hmac.new(agent_secret.encode(), message.encode(), hashlib.sha256).hexdigest()
    return f"{timestamp}:{sig}"


def _parse_signature_header(signature_header: str) -> tuple[bool, str, str] | None:
    is_v2 = signature_header.startswith(_V2_PREFIX)
    raw = signature_header[len(_V2_PREFIX) :] if is_v2 else signature_header
    if ":" not in raw:
        return None
    timestamp_str, provided_sig = raw.split(":", 1)
    if len(provided_sig) != 64 or any(ch not in "0123456789abcdef" for ch in provided_sig):
        return None
    return is_v2, timestamp_str, provided_sig


def verify_agent_message(
    agent_id: str,
    agent_secret: str,
    payload: dict,
    signature_header: str,
    max_age_seconds: int = 60,
    max_future_skew_seconds: int = 5,
    *,
    recipient: str | None = None,
    protocol: str | None = None,
    correlation_id: str | None = None,
    schema_version: str | None = None,
    priority: str | None = None,
    require_envelope: bool = False,
) -> bool:
    """Return True iff *signature_header* is a fresh, valid signature for *payload*.

    Rejects signatures older than ``max_age_seconds`` (replay window) and uses a
    constant-time comparison to avoid leaking the expected signature via timing.
    When ``signature_header`` uses the ``v2:`` format (or ``require_envelope=True``),
    routing and replay metadata fields are bound into the verified MAC.
    """
    if not agent_id.strip() or not agent_secret or not isinstance(signature_header, str):
        return False
    if max_age_seconds <= 0 or max_future_skew_seconds < 0:
        return False
    parsed = _parse_signature_header(signature_header)
    if parsed is None:
        return False
    is_v2, timestamp_str, provided_sig = parsed
    if require_envelope and not is_v2:
        return False
    try:
        timestamp = int(timestamp_str)
        age_seconds = time.time() - timestamp
        if age_seconds > max_age_seconds or age_seconds < -max_future_skew_seconds:
            return False
        body = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        if is_v2:
            routing_json = _canonical_routing_json(
                recipient=recipient,
                protocol=protocol,
                correlation_id=correlation_id,
                schema_version=schema_version,
                priority=priority,
            )
            message = f"{agent_id}:{timestamp_str}:{routing_json}:{body}"
        else:
            message = f"{agent_id}:{timestamp_str}:{body}"
        expected = hmac.new(
            agent_secret.encode(), message.encode(), hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(provided_sig, expected)
    except (TypeError, ValueError):
        return False
