"""ECDSA P-256 digital signatures (Local-First Security Standard §6).

Signs artifacts / reports / audit bundles so importers can verify authenticity, and
verifies signatures before trusting imported data.

Key points:

- Algorithm is **ECDSA over NIST P-256 (secp256r1) with SHA-256** — recorded as
  ``ECDSA-P256-SHA256`` in every signature record.
- ECDSA is **non-deterministic** (a random nonce is used), so signing the same payload
  twice produces different bytes — both valid. Verification therefore *checks validity*,
  it never compares signature bytes.
- A signature record pairs the signature with the SHA-256 digest of the canonical payload,
  giving both tamper-evidence (hash) and authenticity (signature).

Depends on the already-present ``cryptography`` package.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import sys
import tempfile
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import Prehashed

ALGORITHM = "ECDSA-P256-SHA256"

LOGGER = logging.getLogger(__name__)

# Default on-disk location of the protected ECDSA signing key. Overridable so
# each service can point at its mounted secret / KMS-provisioned key.
_DEFAULT_KEYSTORE_PATH = "/app/secrets/artifact-signing-key.pem"
# Sidecar suffix appended to an artifact path to hold its signature record.
SIGNATURE_SUFFIX = ".sig.json"


def generate_signing_key() -> ec.EllipticCurvePrivateKey:
    """Generate a fresh ECDSA P-256 (secp256r1) private key."""
    return ec.generate_private_key(ec.SECP256R1())


def private_key_to_pem(key: ec.EllipticCurvePrivateKey) -> bytes:
    """Serialise a private key to unencrypted PKCS8 PEM (protect at rest via keystore)."""
    return key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )


def private_key_from_pem(pem: bytes) -> ec.EllipticCurvePrivateKey:
    """Load a private key from PEM."""
    key = serialization.load_pem_private_key(pem, password=None)
    if not isinstance(key, ec.EllipticCurvePrivateKey):
        raise TypeError("not an EC private key")
    if not isinstance(key.curve, ec.SECP256R1):
        raise TypeError("EC private key must use P-256")
    return key


def public_key_to_pem(key: ec.EllipticCurvePrivateKey) -> bytes:
    """Serialise the public half of a key pair to PEM (distributed with signatures)."""
    return key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )


def _canonical_bytes(payload: Any) -> bytes:
    """Deterministic byte representation of a payload for signing/verifying."""
    if isinstance(payload, (bytes, bytearray)):
        return bytes(payload)
    if isinstance(payload, str):
        return payload.encode("utf-8")
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sign(private_key: ec.EllipticCurvePrivateKey, data: bytes) -> str:
    """Sign raw bytes; return a base64-encoded DER signature."""
    digest = hashlib.sha256(data).digest()
    signature = private_key.sign(digest, ec.ECDSA(Prehashed(hashes.SHA256())))
    return base64.b64encode(signature).decode("ascii")


def verify(public_key_pem: bytes, data: bytes, signature_b64: str) -> bool:
    """Return True iff ``signature_b64`` is a valid signature of ``data``."""
    try:
        public_key = serialization.load_pem_public_key(public_key_pem)
        if not isinstance(public_key, ec.EllipticCurvePublicKey):
            return False
        if not isinstance(public_key.curve, ec.SECP256R1):
            return False
        signature = base64.b64decode(signature_b64, validate=True)
        digest = hashlib.sha256(data).digest()
        public_key.verify(signature, digest, ec.ECDSA(Prehashed(hashes.SHA256())))
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def sign_payload(private_key: ec.EllipticCurvePrivateKey, payload: Any) -> dict[str, str]:
    """Sign a JSON-serialisable payload (or str/bytes) and return a signature record.

    The record carries everything an importer needs to verify: the algorithm, the
    base64 signature, the signer's public key (PEM), the canonical SHA-256 digest, and
    a timestamp.
    """
    data = _canonical_bytes(payload)
    return {
        "algorithm": ALGORITHM,
        "signature": sign(private_key, data),
        "public_key_pem": public_key_to_pem(private_key).decode("ascii"),
        "digest_sha256": hashlib.sha256(data).hexdigest(),
        "signed_at": datetime.now(UTC).isoformat(),
    }


_PEM_PUBLIC_KEY_MARKER = "-----BEGIN PUBLIC KEY-----"
_PEM_PUBLIC_KEY_END = "-----END PUBLIC KEY-----"
_STRICT_ENVS = frozenset({"production", "prod", "staging"})


def _canonical_public_key_pem(raw_pem: bytes | str) -> bytes | None:
    pem_bytes = raw_pem.encode("ascii") if isinstance(raw_pem, str) else bytes(raw_pem)
    try:
        public_key = serialization.load_pem_public_key(pem_bytes)
        if not isinstance(public_key, ec.EllipticCurvePublicKey):
            return None
        if not isinstance(public_key.curve, ec.SECP256R1):
            return None
        return public_key.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    except (ValueError, TypeError):
        return None


def _split_pem_blocks(bundle_text: str) -> list[bytes]:
    blocks: list[bytes] = []
    pos = 0
    while True:
        start = bundle_text.find(_PEM_PUBLIC_KEY_MARKER, pos)
        if start == -1:
            break
        end = bundle_text.find(_PEM_PUBLIC_KEY_END, start)
        if end == -1:
            break
        block_end = end + len(_PEM_PUBLIC_KEY_END)
        canonical = _canonical_public_key_pem(bundle_text[start:block_end])
        if canonical is not None:
            blocks.append(canonical)
        pos = block_end
    return blocks


def _resolve_trusted_public_keys(
    trusted_public_keys_pem: Iterable[bytes | str] | bytes | str | None,
) -> tuple[bool, list[bytes]]:
    """Return ``(enforce_trust_anchor, canonical_trusted_pems)``."""
    if trusted_public_keys_pem is not None:
        items: list[bytes | str] = (
            [trusted_public_keys_pem]
            if isinstance(trusted_public_keys_pem, (bytes, str))
            else list(trusted_public_keys_pem)
        )
        canonical_list: list[bytes] = []
        for item in items:
            text = item.decode("ascii", errors="ignore") if isinstance(item, bytes) else item
            canonical_list.extend(_split_pem_blocks(text))
        return True, canonical_list

    env_pem = os.getenv("ARTIFACT_TRUSTED_PUBLIC_KEYS_PEM", "").strip()
    env_path = os.getenv("ARTIFACT_TRUSTED_PUBLIC_KEY_PATH", "").strip()
    if not env_pem and not env_path:
        return False, []

    collected: list[bytes] = []
    if env_pem:
        collected.extend(_split_pem_blocks(env_pem.replace("\\n", "\n")))
    if env_path:
        try:
            collected.extend(_split_pem_blocks(Path(env_path).read_text(encoding="utf-8")))
        except OSError as exc:
            LOGGER.warning("failed to read ARTIFACT_TRUSTED_PUBLIC_KEY_PATH %s: %s", env_path, exc)
    return True, collected


def _is_trusted_public_key(pem: str, trusted_pems: list[bytes]) -> bool:
    candidate = _canonical_public_key_pem(pem)
    if candidate is None:
        return False
    return any(hmac.compare_digest(candidate, trusted) for trusted in trusted_pems)


def verify_payload(
    payload: Any,
    signature_record: dict[str, Any],
    *,
    trusted_public_keys_pem: Iterable[bytes | str] | bytes | str | None = None,
) -> bool:
    """Verify a payload against a signature record produced by :func:`sign_payload`.

    Checks the SHA-256 digest (tamper-evidence), optional trust-anchor pinning
    (when *trusted_public_keys_pem* is passed or configured via
    ``ARTIFACT_TRUSTED_PUBLIC_KEYS_PEM`` / ``ARTIFACT_TRUSTED_PUBLIC_KEY_PATH``),
    and the ECDSA signature (authenticity). Returns False on any mismatch,
    untrusted key, or malformed record.
    """
    if not isinstance(signature_record, dict):
        return False
    if signature_record.get("algorithm") != ALGORITHM:
        return False
    data = _canonical_bytes(payload)
    expected_digest = signature_record.get("digest_sha256")
    if not isinstance(expected_digest, str):
        return False
    if not hmac.compare_digest(hashlib.sha256(data).hexdigest(), expected_digest):
        return False
    pem = signature_record.get("public_key_pem")
    signature = signature_record.get("signature")
    if not isinstance(pem, str) or not isinstance(signature, str):
        return False
    enforce_trust, trusted_pems = _resolve_trusted_public_keys(trusted_public_keys_pem)
    if enforce_trust and not _is_trusted_public_key(pem, trusted_pems):
        return False
    return verify(pem.encode("ascii"), data, signature)


def _keystore_path() -> str:
    from shared_runtime.paths import resolve_signing_key_path

    if (
        os.getenv("ARTIFACT_SIGNING_KEY_PATH", "").strip()
        or os.getenv("FACTORY_SECRETS_DIR", "").strip()
    ):
        return resolve_signing_key_path()
    if sys.platform != "win32":
        default_path = Path(_DEFAULT_KEYSTORE_PATH)
        if default_path.exists() or (
            default_path.parent.is_dir() and os.access(default_path.parent, os.W_OK)
        ):
            return _DEFAULT_KEYSTORE_PATH
    env = os.getenv("ENVIRONMENT", "development").strip().lower()
    if env in _STRICT_ENVS:
        raise RuntimeError(
            "ARTIFACT_SIGNING_KEY_PATH must be configured in production/staging; "
            "temporary directory keystore fallback is disallowed"
        )
    return str(Path(tempfile.gettempdir()) / "thefactory-secrets" / "artifact-signing-key.pem")


def sign_artifact(
    artifact_path: str | os.PathLike[str],
    *,
    keystore_path: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Sign the file at *artifact_path*, writing a ``<path>.sig.json`` sidecar.

    The signature record (see :func:`sign_payload`) is computed over the artifact's
    raw bytes so an importer can later verify the file on disk byte-for-byte. The
    signing key is loaded (or created on first use) via the protected keystore.
    Returns the signature record.
    """
    from shared_runtime.crypto_keystore import load_or_create_signing_key

    path = Path(artifact_path)
    key = load_or_create_signing_key(keystore_path or _keystore_path())
    record = sign_payload(key, path.read_bytes())
    sidecar = Path(str(path) + SIGNATURE_SUFFIX)
    from shared_runtime.atomic_io import atomic_write_json

    atomic_write_json(sidecar, record)
    return record


def verify_artifact(
    artifact_path: str | os.PathLike[str],
    *,
    trusted_public_keys_pem: Iterable[bytes | str] | bytes | str | None = None,
) -> bool:
    """Verify the file at *artifact_path* against its ``<path>.sig.json`` sidecar.

    Returns False if the sidecar is missing, malformed, untrusted, or the signature
    does not match the current file bytes.
    """
    path = Path(artifact_path)
    sidecar = Path(str(path) + SIGNATURE_SUFFIX)
    if not sidecar.exists():
        return False
    try:
        record = json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return verify_payload(
        path.read_bytes(),
        record,
        trusted_public_keys_pem=trusted_public_keys_pem,
    )
