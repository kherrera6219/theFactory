"""Unit tests for TRY004 exception contracts in crypto_signing and agent_keys."""

from __future__ import annotations

from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from shared_runtime import agent_keys, crypto_signing


def test_private_key_from_pem_raises_type_error_for_non_ec_and_non_p256() -> None:
    rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    rsa_pem = rsa_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    with pytest.raises(TypeError, match="not an EC private key"):
        crypto_signing.private_key_from_pem(rsa_pem)

    p384_key = ec.generate_private_key(ec.SECP384R1())
    p384_pem = crypto_signing.private_key_to_pem(p384_key)
    with pytest.raises(TypeError, match="P-256"):
        crypto_signing.private_key_from_pem(p384_pem)


def test_load_agent_service_key_file_rejects_non_object_json(tmp_path: Path) -> None:
    key_file = tmp_path / "keys.json"
    key_file.write_text('["not", "an", "object"]', encoding="utf-8")
    with pytest.raises(RuntimeError, match="must contain a JSON object"):
        agent_keys.load_agent_service_key_file(key_file)
