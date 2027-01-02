"""Per-installation ECDSA P-256 internal mTLS PKI bootstrap and rotation (GAP-21).

Generates a persistent root CA and service leaf certificates for local
``company-lite`` installations with RFC 5280 positive 16-byte CSPRNG serial
numbers, dual EKUs (``SERVER_AUTH`` + ``CLIENT_AUTH``), SANs covering
``127.0.0.1``, ``localhost``, and the service name, and zero-downtime CA
overlap rotation via ``ca-bundle.pem``.
"""

from __future__ import annotations

import ipaddress
import logging
import os
import re
import secrets
import shutil
import subprocess
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from shared_runtime.atomic_io import atomic_write_bytes

DEFAULT_INTERNAL_SERVICES: tuple[str, ...] = (
    "postgres",
    "redis",
    "qdrant",
    "seaweedfs",
    "orchestrator",
    "api-gateway",
    "protocol-bus-mcp",
    "pod-a-worker",
    "pod-b-worker",
    "pod-c-worker",
    "pod-d-worker",
    "audit-worker",
)

MIN_LEAF_TTL_DAYS = 90
MAX_LEAF_TTL_DAYS = 365
DEFAULT_LEAF_TTL_DAYS = 180
DEFAULT_ROTATE_THRESHOLD_DAYS = 30
DEFAULT_CA_TTL_DAYS = 3650

LOGGER = logging.getLogger(__name__)
_SERVICE_NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")
_WINDOWS_USERNAME_RE = re.compile(r"^[A-Za-z0-9._ -]+\Z")
_WINDOWS_SID_RE = re.compile(r"^S-1-\d+(?:-\d+)+\Z")


def _validate_service_name(service: str) -> str:
    if not isinstance(service, str) or not _SERVICE_NAME_RE.fullmatch(service):
        raise ValueError(f"invalid service name for PKI leaf: {service!r}")
    return service


def _service_paths(services_dir: Path, service: str) -> tuple[Path, Path]:
    safe_name = _validate_service_name(service)
    base = services_dir.resolve()
    key_path = (services_dir / f"{safe_name}.key").resolve()
    cert_path = (services_dir / f"{safe_name}.crt").resolve()
    if not key_path.is_relative_to(base) or not cert_path.is_relative_to(base):
        raise ValueError(f"service path escapes PKI services directory: {service!r}")
    return key_path, cert_path


def _validate_installation_id(installation_id: str) -> str:
    inst_id = str(installation_id or "").strip()
    if not inst_id:
        raise ValueError("installation_id must be non-empty")
    return inst_id


def _resolve_windows_user_sid() -> str | None:
    whoami_exe = shutil.which("whoami")
    if not whoami_exe:
        return None
    try:
        proc = subprocess.run(  # noqa: S603
            [whoami_exe, "/user", "/fo", "csv", "/nh"],
            shell=False,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    line = proc.stdout.strip().splitlines()
    if not line:
        return None
    parts = [part.strip().strip('"') for part in line[0].split(",")]
    if len(parts) >= 2 and _WINDOWS_SID_RE.fullmatch(parts[-1]):
        return parts[-1]
    return None


def _restrict_windows_key_acl(path: Path) -> None:
    icacls_exe = shutil.which("icacls")
    if not icacls_exe:
        LOGGER.warning("icacls not found; skipping Windows ACL restriction for %s", path)
        return
    sid = _resolve_windows_user_sid()
    if sid:
        grant_target = f"*{sid}:F"
    else:
        username = os.getenv("USERNAME", "").strip()
        if not username or not _WINDOWS_USERNAME_RE.fullmatch(username):
            LOGGER.warning("unable to resolve Windows principal for key ACL on %s", path)
            return
        grant_target = f"{username}:F"
    try:
        proc = subprocess.run(  # noqa: S603
            [icacls_exe, str(path), "/inheritance:r", "/grant:r", grant_target],
            shell=False,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        )
        if proc.returncode != 0:
            LOGGER.warning(
                "icacls failed (rc=%s) restricting ACL for %s: %s",
                proc.returncode,
                path,
                (proc.stderr or proc.stdout).strip()[:200],
            )
    except (OSError, subprocess.SubprocessError) as exc:
        LOGGER.warning("Windows ACL restriction failed for %s: %s", path, exc)


def _validate_leaf_ttl_days(leaf_ttl_days: int) -> int:
    ttl = int(leaf_ttl_days)
    if not (MIN_LEAF_TTL_DAYS <= ttl <= MAX_LEAF_TTL_DAYS):
        raise ValueError(
            f"leaf_ttl_days must be between {MIN_LEAF_TTL_DAYS} and {MAX_LEAF_TTL_DAYS}, got {ttl}"
        )
    return ttl


def _random_rfc5280_serial() -> int:
    """Return a positive CSPRNG serial number fitting in 16 octets (RFC 5280 §4.1.2.2)."""
    raw = int.from_bytes(secrets.token_bytes(16), "big") & ~(1 << 127)
    return raw or 1


def _utc_now(now: datetime | None) -> datetime:
    if now is None:
        return datetime.now(UTC)
    if now.tzinfo is None:
        return now.replace(tzinfo=UTC)
    return now.astimezone(UTC)


def _private_key_pem(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )


def _cert_pem(cert: x509.Certificate) -> bytes:
    return cert.public_bytes(encoding=serialization.Encoding.PEM)


def _write_private_key(path: Path, key: ec.EllipticCurvePrivateKey) -> None:
    atomic_write_bytes(path, _private_key_pem(key), backup=False, mode=0o600)
    if os.name == "nt":
        _restrict_windows_key_acl(path)
    else:
        os.chmod(path, 0o600)


def _load_ca(pki_path: Path) -> tuple[ec.EllipticCurvePrivateKey, x509.Certificate]:
    ca_key_raw = (pki_path / "ca.key").read_bytes()
    ca_cert_raw = (pki_path / "ca.crt").read_bytes()
    ca_key = serialization.load_pem_private_key(ca_key_raw, password=None)
    if not isinstance(ca_key, ec.EllipticCurvePrivateKey) or not isinstance(
        ca_key.curve, ec.SECP256R1
    ):
        raise TypeError("CA key must be an ECDSA P-256 private key")
    ca_cert = x509.load_pem_x509_certificate(ca_cert_raw)
    cert_pub = ca_cert.public_key()
    if not isinstance(cert_pub, ec.EllipticCurvePublicKey) or not isinstance(
        cert_pub.curve, ec.SECP256R1
    ):
        raise TypeError("CA certificate public key must be ECDSA P-256")
    if ca_key.public_key().public_numbers() != cert_pub.public_numbers():
        raise ValueError("CA private key does not match CA certificate public key")
    return ca_key, ca_cert


def _build_ca_cert(
    ca_key: ec.EllipticCurvePrivateKey,
    *,
    installation_id: str,
    now: datetime,
    ttl_days: int = DEFAULT_CA_TTL_DAYS,
) -> x509.Certificate:
    subject = x509.Name(
        [
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Holy Grail Refinery"),
            x509.NameAttribute(NameOID.COMMON_NAME, f"thefactory-root-ca-{installation_id}"),
        ]
    )
    ski = x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key())
    return (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(ca_key.public_key())
        .serial_number(_random_rfc5280_serial())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=ttl_days))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(ski, critical=False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_subject_key_identifier(ski),
            critical=False,
        )
        .sign(private_key=ca_key, algorithm=hashes.SHA256())
    )


def _issue_service_leaf(
    service: str,
    ca_key: ec.EllipticCurvePrivateKey,
    ca_cert: x509.Certificate,
    *,
    installation_id: str,
    now: datetime,
    leaf_ttl_days: int,
) -> tuple[ec.EllipticCurvePrivateKey, x509.Certificate]:
    safe_service = _validate_service_name(service)
    leaf_key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name(
        [
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Holy Grail Refinery"),
            x509.NameAttribute(NameOID.ORGANIZATIONAL_UNIT_NAME, installation_id),
            x509.NameAttribute(NameOID.COMMON_NAME, safe_service),
        ]
    )
    san = x509.SubjectAlternativeName(
        [
            x509.IPAddress(ipaddress.IPv4Address("127.0.0.1")),
            x509.DNSName("localhost"),
            x509.DNSName(safe_service),
        ]
    )
    try:
        ca_ski = ca_cert.extensions.get_extension_for_class(x509.SubjectKeyIdentifier).value
        issuer_aki = x509.AuthorityKeyIdentifier.from_issuer_subject_key_identifier(ca_ski)
    except x509.ExtensionNotFound:
        ca_pub = ca_cert.public_key()
        if not isinstance(ca_pub, ec.EllipticCurvePublicKey):
            raise TypeError("CA certificate public key must be ECDSA P-256") from None
        issuer_aki = x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_pub)
    leaf_cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(ca_cert.subject)
        .public_key(leaf_key.public_key())
        .serial_number(_random_rfc5280_serial())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=leaf_ttl_days))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=True,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(
            x509.ExtendedKeyUsage(
                [ExtendedKeyUsageOID.SERVER_AUTH, ExtendedKeyUsageOID.CLIENT_AUTH]
            ),
            critical=False,
        )
        .add_extension(san, critical=False)
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(leaf_key.public_key()),
            critical=False,
        )
        .add_extension(
            issuer_aki,
            critical=False,
        )
        .sign(private_key=ca_key, algorithm=hashes.SHA256())
    )
    return leaf_key, leaf_cert


def cert_needs_rotation(
    cert_pem: bytes | str,
    *,
    threshold_days: int = DEFAULT_ROTATE_THRESHOLD_DAYS,
    now: datetime | None = None,
) -> bool:
    """Return True when *cert_pem* expires within *threshold_days* (or is already expired)."""
    raw = cert_pem.encode("ascii") if isinstance(cert_pem, str) else bytes(cert_pem)
    cert = x509.load_pem_x509_certificate(raw)
    current = _utc_now(now)
    return (cert.not_valid_after_utc - current) <= timedelta(days=max(0, int(threshold_days)))


def _leaf_issued_by_ca(cert_pem: bytes, ca_cert: x509.Certificate) -> bool:
    """Return True when *cert_pem* has issuer and AKI matching *ca_cert*."""
    try:
        cert = x509.load_pem_x509_certificate(cert_pem)
    except ValueError:
        return False
    if cert.issuer != ca_cert.subject:
        return False
    try:
        ca_ski = ca_cert.extensions.get_extension_for_class(x509.SubjectKeyIdentifier).value
    except x509.ExtensionNotFound:
        ca_ski = x509.SubjectKeyIdentifier.from_public_key(ca_cert.public_key())
    try:
        leaf_aki = cert.extensions.get_extension_for_class(x509.AuthorityKeyIdentifier).value
    except x509.ExtensionNotFound:
        return False
    return leaf_aki.key_identifier == ca_ski.digest


def _write_service_leaf(
    services_dir: Path,
    service: str,
    ca_key: ec.EllipticCurvePrivateKey,
    ca_cert: x509.Certificate,
    *,
    installation_id: str,
    now: datetime,
    leaf_ttl_days: int,
) -> None:
    key_file, cert_file = _service_paths(services_dir, service)
    leaf_key, leaf_cert = _issue_service_leaf(
        service,
        ca_key,
        ca_cert,
        installation_id=installation_id,
        now=now,
        leaf_ttl_days=leaf_ttl_days,
    )
    _write_private_key(key_file, leaf_key)
    atomic_write_bytes(cert_file, _cert_pem(leaf_cert))


def _dedupe_ca_bundle(pem_blocks: Iterable[bytes]) -> bytes:
    unique: list[bytes] = []
    seen: set[bytes] = set()
    for block in pem_blocks:
        normalized = block.strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        unique.append(normalized + b"\n")
    return b"".join(unique)


def bootstrap_installation_pki(
    pki_dir: str | os.PathLike[str],
    *,
    installation_id: str,
    services: Iterable[str] = DEFAULT_INTERNAL_SERVICES,
    leaf_ttl_days: int = DEFAULT_LEAF_TTL_DAYS,
    rotate_threshold_days: int = DEFAULT_ROTATE_THRESHOLD_DAYS,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Create or reuse a persistent installation Root CA and issue service leaf certs."""
    ttl = _validate_leaf_ttl_days(leaf_ttl_days)
    inst_id = _validate_installation_id(installation_id)
    service_list = tuple(_validate_service_name(svc) for svc in services)

    current = _utc_now(now)
    root = Path(pki_dir)
    services_dir = root / "services"
    root.mkdir(parents=True, exist_ok=True)
    services_dir.mkdir(parents=True, exist_ok=True)

    ca_key_path = root / "ca.key"
    ca_cert_path = root / "ca.crt"
    ca_bundle_path = root / "ca-bundle.pem"
    ca_created = False

    has_key = ca_key_path.is_file()
    has_cert = ca_cert_path.is_file()
    if has_key != has_cert:
        raise RuntimeError(
            "Incomplete CA state: both ca.key and ca.crt must exist (or neither)"
        )
    if has_key and has_cert:
        ca_key, ca_cert = _load_ca(root)
    else:
        ca_key = ec.generate_private_key(ec.SECP256R1())
        ca_cert = _build_ca_cert(ca_key, installation_id=inst_id, now=current)
        _write_private_key(ca_key_path, ca_key)
        atomic_write_bytes(ca_cert_path, _cert_pem(ca_cert))
        ca_created = True

    if ca_created or not ca_bundle_path.is_file():
        atomic_write_bytes(ca_bundle_path, _cert_pem(ca_cert))

    issued: list[str] = []
    reused: list[str] = []
    for service in service_list:
        key_file, cert_file = _service_paths(services_dir, service)
        if key_file.is_file() and cert_file.is_file():
            cert_bytes = cert_file.read_bytes()
            if _leaf_issued_by_ca(cert_bytes, ca_cert) and not cert_needs_rotation(
                cert_bytes, threshold_days=rotate_threshold_days, now=current
            ):
                reused.append(service)
                continue
        _write_service_leaf(
            services_dir,
            service,
            ca_key,
            ca_cert,
            installation_id=inst_id,
            now=current,
            leaf_ttl_days=ttl,
        )
        issued.append(service)

    return {
        "pki_dir": str(root),
        "installation_id": inst_id,
        "ca_created": ca_created,
        "ca_cert_path": str(ca_cert_path),
        "ca_bundle_path": str(ca_bundle_path),
        "issued_services": issued,
        "reused_services": reused,
        "services": list(service_list),
    }


def rotate_expiring_leaves(
    pki_dir: str | os.PathLike[str],
    *,
    installation_id: str,
    services: Iterable[str] = DEFAULT_INTERNAL_SERVICES,
    leaf_ttl_days: int = DEFAULT_LEAF_TTL_DAYS,
    rotate_threshold_days: int = DEFAULT_ROTATE_THRESHOLD_DAYS,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Rotate any missing or expiring service leaf certificates using the existing CA."""
    ttl = _validate_leaf_ttl_days(leaf_ttl_days)
    inst_id = _validate_installation_id(installation_id)
    service_list = tuple(_validate_service_name(svc) for svc in services)
    current = _utc_now(now)
    root = Path(pki_dir)
    services_dir = root / "services"
    services_dir.mkdir(parents=True, exist_ok=True)
    ca_key, ca_cert = _load_ca(root)

    rotated: list[str] = []
    kept: list[str] = []
    for service in service_list:
        key_file, cert_file = _service_paths(services_dir, service)
        if key_file.is_file() and cert_file.is_file():
            cert_bytes = cert_file.read_bytes()
            if _leaf_issued_by_ca(cert_bytes, ca_cert) and not cert_needs_rotation(
                cert_bytes, threshold_days=rotate_threshold_days, now=current
            ):
                kept.append(service)
                continue
        _write_service_leaf(
            services_dir,
            service,
            ca_key,
            ca_cert,
            installation_id=inst_id,
            now=current,
            leaf_ttl_days=ttl,
        )
        rotated.append(service)

    return {"rotated_services": rotated, "kept_services": kept}


def rotate_ca_with_overlap(
    pki_dir: str | os.PathLike[str],
    *,
    installation_id: str,
    services: Iterable[str] = DEFAULT_INTERNAL_SERVICES,
    leaf_ttl_days: int = DEFAULT_LEAF_TTL_DAYS,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Rotate the Root CA while retaining the previous CA in ``ca-bundle.pem`` for overlap."""
    ttl = _validate_leaf_ttl_days(leaf_ttl_days)
    inst_id = _validate_installation_id(installation_id)
    service_list = tuple(_validate_service_name(svc) for svc in services)

    current = _utc_now(now)
    root = Path(pki_dir)
    services_dir = root / "services"
    root.mkdir(parents=True, exist_ok=True)
    services_dir.mkdir(parents=True, exist_ok=True)

    ca_key_path = root / "ca.key"
    ca_cert_path = root / "ca.crt"
    ca_bundle_path = root / "ca-bundle.pem"
    previous_ca_pem = ca_cert_path.read_bytes() if ca_cert_path.is_file() else b""

    new_ca_key = ec.generate_private_key(ec.SECP256R1())
    new_ca_cert = _build_ca_cert(new_ca_key, installation_id=inst_id, now=current)
    new_ca_pem = _cert_pem(new_ca_cert)

    bundle = _dedupe_ca_bundle([new_ca_pem, previous_ca_pem])
    atomic_write_bytes(ca_bundle_path, bundle)
    _write_private_key(ca_key_path, new_ca_key)
    atomic_write_bytes(ca_cert_path, new_ca_pem)

    for service in service_list:
        _write_service_leaf(
            services_dir,
            service,
            new_ca_key,
            new_ca_cert,
            installation_id=inst_id,
            now=current,
            leaf_ttl_days=ttl,
        )

    return {
        "pki_dir": str(root),
        "installation_id": inst_id,
        "ca_bundle_path": str(ca_bundle_path),
        "ca_count_in_bundle": bundle.count(b"-----BEGIN CERTIFICATE-----"),
        "reissued_services": list(service_list),
    }


__all__ = [
    "DEFAULT_INTERNAL_SERVICES",
    "DEFAULT_LEAF_TTL_DAYS",
    "DEFAULT_ROTATE_THRESHOLD_DAYS",
    "MAX_LEAF_TTL_DAYS",
    "MIN_LEAF_TTL_DAYS",
    "bootstrap_installation_pki",
    "cert_needs_rotation",
    "rotate_ca_with_overlap",
    "rotate_expiring_leaves",
]
