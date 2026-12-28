"""Tests for Phase 1 prod mTLS/TLS overlays, Helm zero-trust defaults, and secret rotation."""

from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import pytest
import yaml
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_secret_rotation as rotation  # noqa: E402

BASE_COMPOSE = ROOT / "deploy" / "docker-compose.yaml"
PROD_COMPOSE = ROOT / "deploy" / "docker-compose.prod.yaml"
HELM_DIR = ROOT / "deploy" / "helm" / "thefactory"


def _write_self_signed_cert(
    cert_path: Path,
    *,
    days_valid: int,
    key_path: Path | None = None,
) -> None:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = dt.datetime.now(dt.UTC)
    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "thefactory.internal")])
    not_before = now - dt.timedelta(days=1)
    not_after = now + dt.timedelta(days=days_valid)
    if not_after <= not_before:
        not_before = not_after - dt.timedelta(days=1)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(not_before)
        .not_valid_after(not_after)
        .sign(private_key, hashes.SHA256())
    )
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    if key_path is not None:
        key_path.write_bytes(
            private_key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.TraditionalOpenSSL,
                encryption_algorithm=serialization.NoEncryption(),
            )
        )


def test_prod_compose_enables_internal_mtls_tenant_isolation_and_pgbouncer_tls() -> None:
    prod = yaml.safe_load(PROD_COMPOSE.read_text(encoding="utf-8"))
    base = yaml.safe_load(BASE_COMPOSE.read_text(encoding="utf-8"))
    prod_services = prod["services"]
    base_services = base["services"]

    gw = prod_services["api-gateway"]
    gw_env = gw["environment"]
    assert gw_env["INTERNAL_MTLS_ENABLED"] == "${INTERNAL_MTLS_ENABLED:-true}"
    assert gw_env["INTERNAL_MTLS_CA_CERT"] == "/run/internal-certs/ca.crt"
    assert gw_env["INTERNAL_MTLS_CLIENT_CERT"] == "/run/internal-certs/client.crt"
    assert gw_env["INTERNAL_MTLS_CLIENT_KEY"] == "/run/internal-certs/client.key"
    assert (
        "${FACTORY_INTERNAL_CERTS:-./.local/internal-certs}:/run/internal-certs:ro"
        in gw["volumes"]
    )

    orch_env = prod_services["orchestrator"]["environment"]
    assert orch_env["TENANT_ISOLATION_ENABLED"] == "${TENANT_ISOLATION_ENABLED:-true}"

    pgb = prod_services["pgbouncer"]
    pgb_env = pgb["environment"]
    # v3.0.0: pgbouncer verifies client certificates against the CA by default.
    assert pgb_env["CLIENT_TLS_SSLMODE"] == "${PGBOUNCER_CLIENT_TLS_SSLMODE:-verify-ca}"
    assert pgb_env["CLIENT_TLS_CA_FILE"] == "/run/postgres-certs/ca.crt"
    assert pgb_env["CLIENT_TLS_CERT_FILE"] == "/run/postgres-certs/server.crt"
    assert pgb_env["CLIENT_TLS_KEY_FILE"] == "/run/postgres-certs/server.key"
    assert (
        "${FACTORY_POSTGRES_CERTS:-./.local/postgres-certs}:/run/postgres-certs:ro"
        in pgb["volumes"]
    )

    assert "INTERNAL_MTLS_ENABLED" not in (base_services["api-gateway"].get("environment") or {})
    assert "CLIENT_TLS_SSLMODE" not in (base_services["pgbouncer"].get("environment") or {})


def test_helm_zero_trust_mtls_and_tenant_isolation_defaults() -> None:
    values = yaml.safe_load((HELM_DIR / "values.yaml").read_text(encoding="utf-8"))
    assert values["mtls"] == {
        "enabled": True,
        "existingSecretName": "thefactory-internal-mtls",
        "mountPath": "/run/internal-certs",
    }
    assert values["apiGateway"]["env"]["OIDC_ENFORCE_OPERATOR_ROUTES"] == "true"
    assert values["orchestrator"]["env"]["TENANT_ISOLATION_ENABLED"] == "true"

    gw_tpl = (HELM_DIR / "templates" / "api-gateway.yaml").read_text(encoding="utf-8")
    assert "{{- if .Values.mtls.enabled }}" in gw_tpl
    assert "INTERNAL_MTLS_ENABLED" in gw_tpl
    assert "INTERNAL_MTLS_CA_CERT" in gw_tpl
    assert "INTERNAL_MTLS_CLIENT_CERT" in gw_tpl
    assert "INTERNAL_MTLS_CLIENT_KEY" in gw_tpl
    assert "mountPath: {{ .Values.mtls.mountPath }}" in gw_tpl
    assert "secretName: {{ .Values.mtls.existingSecretName }}" in gw_tpl
    assert "readOnly: true" in gw_tpl

    orch_tpl = (HELM_DIR / "templates" / "orchestrator.yaml").read_text(encoding="utf-8")
    assert "{{- if .Values.mtls.enabled }}" in orch_tpl
    assert "mountPath: {{ .Values.mtls.mountPath }}" in orch_tpl
    assert "secretName: {{ .Values.mtls.existingSecretName }}" in orch_tpl
    assert "readOnly: true" in orch_tpl


def test_check_secret_rotation_passes_on_valid_cert_and_strong_env(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cert_dir = tmp_path / "certs"
    cert_dir.mkdir()
    _write_self_signed_cert(
        cert_dir / "client.crt",
        days_valid=90,
        key_path=cert_dir / "client-key.pem",
    )
    # Non-cert PEM should be skipped cleanly.
    (cert_dir / "dhparams.pem").write_text(
        "-----BEGIN DH PARAMETERS-----\nMII=\n-----END DH PARAMETERS-----\n",
        encoding="utf-8",
    )

    recent_date = (dt.datetime.now(dt.UTC) - dt.timedelta(days=10)).date().isoformat()
    env_file = tmp_path / "prod.env"
    env_file.write_text(
        "\n".join(
            [
                "# Production secrets",
                "",
                f"SECRET_ROTATED_AT={recent_date}",
                "AGENT_SERVICE_KEY_MODE=strict",
                "export API_KEY='X9k!mP2qR7vL4wZ8nT6yB3'",
                'DB_PASSWORD="aB3$cD5^eF7*gH9(jK2)mN4"',
                "MILVUS_TOKEN=pQ8rS2tU6vW4xY9zA1bC3dE5fG7",
                "OPTIONAL_EMPTY_TOKEN=",
            ]
        ),
        encoding="utf-8",
    )

    exit_code = rotation.main(
        ["--env-file", str(env_file), "--cert-dir", str(cert_dir), "--json"]
    )
    assert exit_code == 0
    report = json.loads(capsys.readouterr().out)
    assert report == {
        "ok": True,
        "findings": [],
        "checked_certs": 1,
        "checked_env_keys": 4,
    }


def test_check_secret_rotation_flags_expiring_placeholder_weak_stale_and_strict_empty(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cert_dir = tmp_path / "certs"
    cert_dir.mkdir()
    _write_self_signed_cert(cert_dir / "expiring.crt", days_valid=10)
    _write_self_signed_cert(cert_dir / "expired.pem", days_valid=-5)
    (cert_dir / "corrupt.crt").write_text("not-a-certificate", encoding="utf-8")

    stale_date = (dt.datetime.now(dt.UTC) - dt.timedelta(days=120)).isoformat().replace(
        "+00:00", "Z"
    )
    env_file = tmp_path / "bad.env"
    env_file.write_text(
        "\n".join(
            [
                f"SECRET_ROTATED_AT={stale_date}",
                "POSTGRES_PASSWORD=CHANGE_ME_local_dev_password_123456",
                "SERVICE_API_KEY=short",
                "EMPTY_JWT_SECRET=",
            ]
        ),
        encoding="utf-8",
    )

    exit_code = rotation.main(
        [
            "--env-file",
            str(env_file),
            "--cert-dir",
            str(cert_dir),
            "--strict-prod",
            "--json",
        ]
    )
    assert exit_code == 1
    report = json.loads(capsys.readouterr().out)
    assert report["ok"] is False
    assert report["checked_certs"] == 3
    assert report["checked_env_keys"] == 3
    kinds = {item["kind"] for item in report["findings"]}
    assert kinds == {
        "cert_expiring_soon",
        "cert_expired",
        "cert_unreadable",
        "stale_secret_rotation",
        "placeholder_secret",
        "weak_secret",
        "empty_secret",
    }


def test_check_secret_rotation_human_output_and_missing_paths(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad_env = tmp_path / "invalid_date.env"
    bad_env.write_text("SECRET_ROTATED_AT=not-a-date\n", encoding="utf-8")

    exit_code = rotation.main(
        [
            "--env-file",
            str(tmp_path / "missing.env"),
            "--env-file",
            str(bad_env),
            "--cert-dir",
            str(tmp_path / "missing-certs"),
        ]
    )
    assert exit_code == 1
    output = capsys.readouterr().out
    assert "Secret/Cert Rotation Check: FAILED" in output
    assert "env_file_missing" in output
    assert "cert_dir_missing" in output
    assert "invalid_rotation_date" in output
