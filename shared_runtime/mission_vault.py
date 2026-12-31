"""Per-mission provider credentials, kept out of Postgres, streams, and idempotency keys.

The Mission Control gateway forwards the operator's provider API keys with each
mission so the orchestrator can call the operator's chosen LLM. They used to be
stored in ``missions.metadata_json["vault"]`` -- plaintext in the database, returned
by mission reads, and retained forever. They now live in Redis under
``mission-vault:<mission_id>`` with a TTL that is refreshed on every lifecycle
advance, so a finished or abandoned mission's keys expire on their own.

Nothing here logs or returns secret values.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
from typing import Any

LOGGER = logging.getLogger(__name__)

VAULT_METADATA_KEY = "vault"
VAULT_TTL_SECONDS = 72 * 3600
_ENVELOPE_PREFIX = "enc:v1:"
_AES_NONCE_BYTES = 12
_STRICT_ENVIRONMENTS = frozenset({"production", "prod", "staging"})


def _is_strict_environment() -> bool:
    """Return True when ``ENVIRONMENT`` indicates production or staging."""
    return os.getenv("ENVIRONMENT", "development").strip().lower() in _STRICT_ENVIRONMENTS


def _require_vault_key(*, strict_env: bool) -> bytes | None:
    """Resolve the AES-256 vault key; fail closed in production/staging if unset."""
    key = _resolve_encryption_key()
    if key is None and strict_env:
        raise RuntimeError(
            "MISSION_VAULT_ENCRYPTION_KEY must be set in production/staging environments"
        )
    return key


def _decode_raw_vault(mission_id: str, raw_str: str, key: bytes | None) -> dict[str, str]:
    if raw_str.startswith(_ENVELOPE_PREFIX):
        return _decrypt_vault_payload(mission_id, raw_str, key)
    parsed = json.loads(raw_str)
    return {str(k): str(v) for k, v in parsed.items()} if isinstance(parsed, dict) else {}


def _resolve_encryption_key() -> bytes | None:
    """Return a 32-byte AES-256 key from ``MISSION_VAULT_ENCRYPTION_KEY``, or None."""
    raw = os.getenv("MISSION_VAULT_ENCRYPTION_KEY", "").strip()
    if not raw:
        return None
    if len(raw) == 64:
        try:
            return bytes.fromhex(raw)
        except ValueError:
            pass
    try:
        padded = raw + ("=" * ((4 - len(raw) % 4) % 4))
        decoded = base64.urlsafe_b64decode(padded.encode("ascii"))
        if len(decoded) == 32:
            return decoded
    except (ValueError, TypeError) as exc:
        LOGGER.debug("mission vault encryption key not raw 32-byte base64; deriving via sha256: %s", exc)
    return hashlib.sha256(b"thefactory:mission-vault:v1:" + raw.encode("utf-8")).digest()


def _encrypt_vault_payload(mission_id: str, serialized: str, key: bytes) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    nonce = os.urandom(_AES_NONCE_BYTES)
    ciphertext = AESGCM(key).encrypt(
        nonce,
        serialized.encode("utf-8"),
        mission_id.encode("utf-8"),
    )
    encoded = base64.b64encode(nonce + ciphertext).decode("ascii")
    return f"{_ENVELOPE_PREFIX}{encoded}"


def _decrypt_vault_payload(mission_id: str, raw_str: str, key: bytes | None) -> dict[str, str]:
    if key is None:
        LOGGER.warning("mission vault encrypted for %s but MISSION_VAULT_ENCRYPTION_KEY is unset", mission_id)
        return {}
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    blob = base64.b64decode(raw_str[len(_ENVELOPE_PREFIX) :].encode("ascii"), validate=True)
    if len(blob) <= _AES_NONCE_BYTES:
        return {}
    nonce = blob[:_AES_NONCE_BYTES]
    ciphertext = blob[_AES_NONCE_BYTES:]
    plaintext = AESGCM(key).decrypt(nonce, ciphertext, mission_id.encode("utf-8"))
    parsed = json.loads(plaintext.decode("utf-8"))
    return {str(k): str(v) for k, v in parsed.items()} if isinstance(parsed, dict) else {}


def vault_key(mission_id: str) -> str:
    """Return the Redis key used to store the per-mission credential vault."""
    return f"mission-vault:{mission_id}"


def split_vault(metadata: dict[str, Any] | None) -> tuple[dict[str, Any], dict[str, str]]:
    """Return ``(metadata without vault, vault secrets)``. Never mutates the input."""
    clean = dict(metadata or {})
    raw = clean.pop(VAULT_METADATA_KEY, None)
    vault = {str(k): str(v) for k, v in raw.items() if v} if isinstance(raw, dict) else {}
    return clean, vault


def strip_vault(metadata: dict[str, Any]) -> dict[str, Any]:
    """Defensive scrub used by every metadata write path."""
    if VAULT_METADATA_KEY not in metadata:
        return metadata
    return {k: v for k, v in metadata.items() if k != VAULT_METADATA_KEY}


def scrub_intake_payload_raw(payload_raw: str) -> str:
    """Strip ``metadata.vault`` from a serialized intake payload before DLQ persistence."""
    if not payload_raw or VAULT_METADATA_KEY not in payload_raw:
        return payload_raw
    try:
        parsed = json.loads(payload_raw)
    except Exception:  # noqa: BLE001
        return payload_raw
    if not isinstance(parsed, dict):
        return payload_raw
    changed = False
    if VAULT_METADATA_KEY in parsed:
        parsed = strip_vault(parsed)
        changed = True
    metadata = parsed.get("metadata")
    if isinstance(metadata, dict) and VAULT_METADATA_KEY in metadata:
        parsed = dict(parsed)
        parsed["metadata"] = strip_vault(metadata)
        changed = True
    return json.dumps(parsed) if changed else payload_raw


async def store_vault(redis_client: Any, mission_id: str, vault: dict[str, str]) -> bool:
    """Persist ``vault`` for ``mission_id`` with a TTL. Returns False if nothing stored.

    When ``MISSION_VAULT_ENCRYPTION_KEY`` is set, stores an AES-256-GCM envelope
    authenticated with ``mission_id`` as AAD. In production/staging environments,
    raises ``RuntimeError`` when ``MISSION_VAULT_ENCRYPTION_KEY`` is unset.
    """
    if not vault or redis_client is None:
        return False
    key = _require_vault_key(strict_env=_is_strict_environment())
    try:
        serialized = json.dumps(vault)
        stored_value = (
            _encrypt_vault_payload(mission_id, serialized, key) if key is not None else serialized
        )
        await redis_client.set(vault_key(mission_id), stored_value, ex=VAULT_TTL_SECONDS)
    except Exception as exc:  # noqa: BLE001 - never leak values; log the type only
        LOGGER.warning("mission vault store failed for %s: %s", mission_id, type(exc).__name__)
        return False
    return True


async def load_vault(redis_client: Any, mission_id: str) -> dict[str, str]:
    """Load and TTL-refresh the vault for ``mission_id``; empty dict when absent.

    In production/staging environments, requires ``MISSION_VAULT_ENCRYPTION_KEY``
    and refuses unencrypted payloads lacking the ``enc:v1:`` envelope prefix.
    """
    if redis_client is None:
        return {}
    strict_env = _is_strict_environment()
    key = _require_vault_key(strict_env=strict_env)
    try:
        raw = await redis_client.get(vault_key(mission_id))
        if not raw:
            return {}
        raw_str = raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else str(raw)
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("mission vault load failed for %s: %s", mission_id, type(exc).__name__)
        return {}
    if not raw_str.startswith(_ENVELOPE_PREFIX) and strict_env:
        raise RuntimeError(
            f"Refusing unencrypted mission vault payload for {mission_id} in production/staging"
        )
    try:
        await redis_client.expire(vault_key(mission_id), VAULT_TTL_SECONDS)
        return _decode_raw_vault(mission_id, raw_str, key)
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("mission vault load failed for %s: %s", mission_id, type(exc).__name__)
        return {}


async def delete_vault(redis_client: Any, mission_id: str) -> bool:
    """Explicitly purge the per-mission credential vault from Redis."""
    if redis_client is None or not str(mission_id or "").strip():
        return False
    delete_fn = getattr(redis_client, "delete", None)
    if not callable(delete_fn):
        return False
    try:
        await delete_fn(vault_key(mission_id))
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("mission vault delete failed for %s: %s", mission_id, type(exc).__name__)
        return False
    return True
