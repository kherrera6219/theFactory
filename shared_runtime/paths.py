"""Cross-platform path and endpoint resolvers for containerized and desktop modes.

Avoids hardcoded ``/app/...`` assumptions so services work identically inside
Docker images, Windows/macOS/Linux developer checkouts, and ``company-lite``
supervised desktop installs.
"""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlparse

_DEFAULT_CONTAINER_ROOT = Path("/app")
_DEFAULT_SECRETS_DIR = "/app/secrets"
_VALID_OTLP_SCHEMES = frozenset({"http", "https"})
_DEFAULT_OTLP_PORT = 4318


def _env_non_empty(name: str) -> str:
    return (os.getenv(name) or "").strip()


def _has_repo_markers(candidate: Path) -> bool:
    return (candidate / "schemas").exists() and (candidate / "protocol").exists()


def resolve_repo_root(anchor_file: Path | None = None) -> Path:
    """Resolve the repository or installed app root.

    Resolution order:
    1. ``FACTORY_APP_ROOT`` environment variable.
    2. ``FACTORY_REPO_ROOT`` environment variable.
    3. ``/app`` only when both ``/app/schemas`` and ``/app/protocol`` exist.
    4. Parent directory relative to *anchor_file* (searching ancestors for
       ``schemas/`` and ``protocol/``) or ``Path(__file__).resolve().parents[1]``.
    """
    for env_name in ("FACTORY_APP_ROOT", "FACTORY_REPO_ROOT"):
        configured = _env_non_empty(env_name)
        if configured:
            return Path(configured)

    if _has_repo_markers(_DEFAULT_CONTAINER_ROOT):
        return _DEFAULT_CONTAINER_ROOT

    if anchor_file is not None:
        resolved = Path(anchor_file).resolve()
        for parent in resolved.parents:
            if _has_repo_markers(parent):
                return parent
        return resolved.parents[1] if len(resolved.parents) > 1 else resolved.parent

    return Path(__file__).resolve().parents[1]


def resolve_schema_path(filename: str, *, anchor_file: Path | None = None) -> Path:
    """Resolve a JSON schema path, honoring ``EVENT_SCHEMA_PATH`` for event envelopes."""
    if filename == "event.envelope.schema.json":
        override = _env_non_empty("EVENT_SCHEMA_PATH")
        if override:
            return Path(override)
    return resolve_repo_root(anchor_file) / "schemas" / filename


def resolve_protocol_path(filename: str, *, anchor_file: Path | None = None) -> Path:
    """Resolve a protocol config path, honoring ``TOPICS_PATH`` for ``topics.yaml``."""
    if filename == "topics.yaml":
        override = _env_non_empty("TOPICS_PATH")
        if override:
            return Path(override)
    return resolve_repo_root(anchor_file) / "protocol" / filename


def resolve_signing_key_path(default_filename: str = "artifact-signing-key.pem") -> str:
    """Resolve the ECDSA artifact signing key path across container and desktop layouts.

    Checks ``ARTIFACT_SIGNING_KEY_PATH``, then ``FACTORY_SECRETS_DIR``, and falls
    back to ``/app/secrets/<default_filename>`` only when neither is configured.
    """
    explicit = _env_non_empty("ARTIFACT_SIGNING_KEY_PATH")
    if explicit:
        return explicit
    secrets_dir = _env_non_empty("FACTORY_SECRETS_DIR")
    if secrets_dir:
        return str(Path(secrets_dir) / default_filename)
    return f"{_DEFAULT_SECRETS_DIR}/{default_filename}"


def _valid_port(port: int | None) -> int | None:
    if port is None or not (1 <= port <= 65535):
        return None
    return port


def _is_valid_host(host: str | None) -> bool:
    if not host:
        return False
    return not any(ch.isspace() or ord(ch) < 32 for ch in host)


def _parse_otlp_url_with_scheme(raw: str) -> tuple[str, int] | None:
    try:
        parsed = urlparse(raw)
        explicit_port = parsed.port
    except ValueError:
        return None
    scheme = parsed.scheme.lower()
    if scheme not in _VALID_OTLP_SCHEMES:
        return None
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        return None
    host = parsed.hostname
    if not _is_valid_host(host):
        return None
    default_port = 443 if scheme == "https" else 80
    port = _valid_port(explicit_port if explicit_port is not None else default_port)
    return (host, port) if host and port is not None else None


def parse_otlp_host_port(endpoint: str | None) -> tuple[str, int] | None:
    """Parse an OTLP endpoint URL or ``host[:port]`` into ``(host, port)``.

    Returns ``None`` on empty, missing, or invalid inputs. Uses default ports
    ``443`` for ``https://``, ``80`` for ``http://``, and ``4318`` for bare
    scheme-less hosts.
    """
    raw = str(endpoint or "").strip()
    if not raw or any(ord(ch) < 32 for ch in raw):
        return None

    if "://" in raw:
        return _parse_otlp_url_with_scheme(raw)

    if any(ch in raw for ch in ("/", "\\", "?", "#", "@")):
        return None
    try:
        parsed = urlparse(f"http://{raw}")
        host = parsed.hostname
        explicit_port = parsed.port
    except ValueError:
        return None
    if not _is_valid_host(host):
        return None
    port = _valid_port(explicit_port if explicit_port is not None else _DEFAULT_OTLP_PORT)
    return (host, port) if host and port is not None else None


__all__ = [
    "parse_otlp_host_port",
    "resolve_protocol_path",
    "resolve_repo_root",
    "resolve_schema_path",
    "resolve_signing_key_path",
]
