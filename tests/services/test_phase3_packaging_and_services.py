"""Unit tests for Phase 03 Stage 1 Worker B (packaging, paths, PKI, hardening)."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import stat
import sys
import tomllib
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from api_gateway import proxy_helpers
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.x509.oid import ExtendedKeyUsageOID
from orchestrator import app_lifecycle, local_artifact_store
from orchestrator.llm_delegation import adapters_ollama
from orchestrator.settings import load_settings

from shared_runtime import crypto_signing, paths, pki_bootstrap, tracing

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_config_generator_module() -> Any:
    script_path = REPO_ROOT / "scripts" / "generate_service_configs.py"
    spec = importlib.util.spec_from_file_location("generate_service_configs", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------------------
# 1. pyproject.toml packaging (GAP-06)
# ---------------------------------------------------------------------------


def test_pyproject_has_setuptools_build_system_for_shared_runtime() -> None:
    data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["build-system"]["build-backend"] == "setuptools.build_meta"
    assert any("setuptools" in req for req in data["build-system"]["requires"])
    assert data["tool"]["setuptools"]["packages"] == ["shared_runtime"]
    assert data["tool"]["setuptools"]["include-package-data"] is False
    # Existing sections preserved
    for key in ("pytest", "ruff", "coverage", "mypy"):
        assert key in data["tool"]


# ---------------------------------------------------------------------------
# 2. shared_runtime/paths.py + crypto_signing wiring
# ---------------------------------------------------------------------------


def test_resolve_repo_root_env_and_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FACTORY_APP_ROOT", str(tmp_path / "app_root"))
    monkeypatch.setenv("FACTORY_REPO_ROOT", str(tmp_path / "repo_root"))
    assert paths.resolve_repo_root() == tmp_path / "app_root"

    monkeypatch.delenv("FACTORY_APP_ROOT", raising=False)
    assert paths.resolve_repo_root() == tmp_path / "repo_root"

    monkeypatch.delenv("FACTORY_REPO_ROOT", raising=False)
    fake_repo = tmp_path / "checkout"
    (fake_repo / "schemas").mkdir(parents=True)
    (fake_repo / "protocol").mkdir(parents=True)
    anchor = fake_repo / "services" / "svc" / "main.py"
    anchor.parent.mkdir(parents=True)
    anchor.write_text("# anchor", encoding="utf-8")

    # Force /app marker check off on all platforms
    real_has = paths._has_repo_markers
    monkeypatch.setattr(
        paths,
        "_has_repo_markers",
        lambda candidate: False if candidate == Path("/app") else real_has(candidate),
    )
    assert paths.resolve_repo_root(anchor) == fake_repo.resolve()

    # Anchor without markers falls back to parents[1]
    bare_anchor = tmp_path / "a" / "b" / "c.py"
    bare_anchor.parent.mkdir(parents=True)
    bare_anchor.write_text("", encoding="utf-8")
    assert paths.resolve_repo_root(bare_anchor) == (tmp_path / "a").resolve()

    # No anchor resolves repo root containing schemas/protocol
    resolved_default = paths.resolve_repo_root()
    assert resolved_default.exists()


def test_resolve_repo_root_uses_app_when_markers_exist(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FACTORY_APP_ROOT", raising=False)
    monkeypatch.delenv("FACTORY_REPO_ROOT", raising=False)
    monkeypatch.setattr(paths, "_has_repo_markers", lambda candidate: candidate == Path("/app"))
    assert paths.resolve_repo_root() == Path("/app")


def test_resolve_schema_protocol_and_signing_key_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FACTORY_REPO_ROOT", str(tmp_path))
    monkeypatch.delenv("EVENT_SCHEMA_PATH", raising=False)
    monkeypatch.delenv("TOPICS_PATH", raising=False)

    assert (
        paths.resolve_schema_path("event.envelope.schema.json")
        == tmp_path / "schemas" / "event.envelope.schema.json"
    )
    assert paths.resolve_schema_path("logicnode.schema.json") == (
        tmp_path / "schemas" / "logicnode.schema.json"
    )
    assert paths.resolve_protocol_path("topics.yaml") == tmp_path / "protocol" / "topics.yaml"

    override_schema = tmp_path / "custom.schema.json"
    override_topics = tmp_path / "custom.topics.yaml"
    monkeypatch.setenv("EVENT_SCHEMA_PATH", str(override_schema))
    monkeypatch.setenv("TOPICS_PATH", str(override_topics))
    assert paths.resolve_schema_path("event.envelope.schema.json") == override_schema
    assert paths.resolve_protocol_path("topics.yaml") == override_topics

    # Signing key path resolution
    monkeypatch.delenv("ARTIFACT_SIGNING_KEY_PATH", raising=False)
    monkeypatch.delenv("FACTORY_SECRETS_DIR", raising=False)
    assert paths.resolve_signing_key_path() == "/app/secrets/artifact-signing-key.pem"

    monkeypatch.setenv("FACTORY_SECRETS_DIR", str(tmp_path / "secrets"))
    expected_from_dir = str(tmp_path / "secrets" / "artifact-signing-key.pem")
    assert paths.resolve_signing_key_path() == expected_from_dir
    assert crypto_signing._keystore_path() == expected_from_dir

    explicit_key = str(tmp_path / "explicit.pem")
    monkeypatch.setenv("ARTIFACT_SIGNING_KEY_PATH", explicit_key)
    assert paths.resolve_signing_key_path() == explicit_key
    assert crypto_signing._keystore_path() == explicit_key


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("ftp://jaeger:4318", None),
        ("http://:4318/v1/traces", None),
        ("http://jaeger:99999/v1/traces", None),
        ("http://jaeger:notaport/v1/traces", None),
        ("jaeger/v1/traces", None),
        ("jaeger:bad", None),
        ("http://bad\nhost:4318", None),
        ("http://jaeger:4318/v1/traces", ("jaeger", 4318)),
        ("https://otel.example.com/v1/traces", ("otel.example.com", 443)),
        ("http://otel.example.com/v1/traces", ("otel.example.com", 80)),
        ("127.0.0.1:14318", ("127.0.0.1", 14318)),
        ("collector.local", ("collector.local", 4318)),
    ],
)
def test_parse_otlp_host_port(raw: str | None, expected: tuple[str, int] | None) -> None:
    assert paths.parse_otlp_host_port(raw) == expected


# ---------------------------------------------------------------------------
# 3. Optional store probes & forced-failure tracing (03.2, AUD-37)
# ---------------------------------------------------------------------------


def test_probe_jaeger_and_ready_respect_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OTEL_TRACING_ENABLED", "true")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "")
    assert asyncio.run(app_lifecycle.probe_jaeger_ready()) is None
    with patch.object(app_lifecycle.socket, "create_connection") as mock_conn:
        assert app_lifecycle.probe_jaeger() is False
        mock_conn.assert_not_called()

    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "https://otel.internal/v1/traces")
    mock_ctx = MagicMock()
    mock_ctx.__enter__.return_value = mock_ctx
    mock_ctx.__exit__.return_value = False
    with patch.object(
        app_lifecycle.socket, "create_connection", return_value=mock_ctx
    ) as mock_conn:
        assert app_lifecycle.probe_jaeger() is True
        mock_conn.assert_called_once_with(("otel.internal", 443), timeout=0.5)


def test_is_internal_object_store_url_disabled_no_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OBJECT_STORAGE_ENDPOINT", raising=False)
    monkeypatch.setenv("OBJECT_STORAGE_ENABLED", "false")
    assert proxy_helpers.is_internal_object_store_url("http://object-store:9000/b/k") is False

    monkeypatch.setenv("OBJECT_STORAGE_ENDPOINT", "http://127.0.0.1:8333")
    assert proxy_helpers.is_internal_object_store_url("http://127.0.0.1:8333/b/k") is True
    assert proxy_helpers.is_internal_object_store_url("http://evil.example.com:8333/b/k") is False


def test_tracing_empty_endpoint_forced_failure_span_and_flush(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OTEL_TRACING_ENABLED", "true")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "")
    assert tracing.configure_tracing(object(), service_name="svc-test") is False

    assert tracing.FORCED_FAILURE_SPAN_REASONS == frozenset(
        {"error", "spend_cap_exceeded", "security_block", "vm_live_failure"}
    )
    assert tracing.should_force_sample_span("error") is True
    assert tracing.should_force_sample_span("SPEND_CAP_EXCEEDED") is True
    assert tracing.should_force_sample_span("security_block") is True
    assert tracing.should_force_sample_span("vm_live_failure") is True
    assert tracing.should_force_sample_span("info") is False

    ignored = tracing.record_forced_failure_span("op.ok", reason="info")
    assert ignored["force_sampled"] is False
    assert ignored["recorded"] is False

    fake_span = MagicMock()
    fake_ctx = MagicMock(is_valid=True, trace_id=0x1234, span_id=0x5678)
    fake_span.get_span_context.return_value = fake_ctx
    fake_cm = MagicMock()
    fake_cm.__enter__.return_value = fake_span
    fake_cm.__exit__.return_value = False
    fake_tracer = MagicMock()
    fake_tracer.start_as_current_span.return_value = fake_cm
    fake_provider = MagicMock()
    fake_provider.force_flush.return_value = True

    with (
        patch("opentelemetry.trace.get_tracer", return_value=fake_tracer),
        patch("opentelemetry.trace.get_tracer_provider", return_value=fake_provider),
    ):
        rec = tracing.record_forced_failure_span(
            "op.fail", reason="security_block", attributes={"mission_id": "m-1"}
        )
        assert rec["force_sampled"] is True
        assert rec["recorded"] is True
        assert rec["trace_id"] == f"{0x1234:032x}"
        assert rec["span_id"] == f"{0x5678:016x}"
        assert tracing.flush_traces(timeout_millis=1500) is True
        fake_provider.force_flush.assert_called_once_with(timeout_millis=1500)

    # Provider without force_flush returns False cleanly
    with patch("opentelemetry.trace.get_tracer_provider", return_value=object()):
        assert tracing.flush_traces() is False


# ---------------------------------------------------------------------------
# 4. local_artifact_store.py hardening (AUD-06)
# ---------------------------------------------------------------------------


def test_local_artifact_store_desktop_prod_hmac_and_strict_perms(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = load_settings()
    prod_base = replace(
        base,
        delivery_dir=tmp_path,
        object_storage_enabled=False,
        object_storage_local_fallback_enabled=True,
        environment="production",
        topology_mode="condensed",
    )
    monkeypatch.delenv("LOCAL_SINGLE_TENANT_DESKTOP", raising=False)
    assert local_artifact_store.local_fallback_active(prod_base) is False

    # Even in company-lite, production stays blocked without single-tenant desktop flag
    lite_prod = replace(prod_base, topology_mode="company-lite")
    assert local_artifact_store.local_fallback_active(lite_prod) is False

    # Allowed when company-lite + single-tenant desktop env or attribute
    monkeypatch.setenv("LOCAL_SINGLE_TENANT_DESKTOP", "true")
    assert local_artifact_store.local_fallback_active(lite_prod) is True
    assert local_artifact_store.local_fallback_active(prod_base) is False

    monkeypatch.delenv("LOCAL_SINGLE_TENANT_DESKTOP", raising=False)
    monkeypatch.setenv("LOCAL_ARTIFACT_HMAC_KEY", "test-hmac-secret-key-01")

    dev_settings = replace(
        base,
        delivery_dir=tmp_path,
        object_storage_enabled=False,
        object_storage_local_fallback_enabled=True,
        environment="development",
    )
    stored = local_artifact_store.put_local_object(
        dev_settings,
        key="missions/m-1/report.json",
        body=b'{"ok":true}',
        content_type="application/json",
        metadata={"mission-id": "m-1"},
    )
    assert stored["worm_compliance_tier"] == "best_effort_tamper_detection_only"
    assert stored["sec_17a4_compliant"] is False

    meta_path = Path(f"{stored['path']}.meta.json")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    assert meta["worm_compliance_tier"] == "best_effort_tamper_detection_only"
    assert meta["sec_17a4_compliant"] is False
    assert isinstance(meta.get("meta_hmac_sha256"), str) and len(meta["meta_hmac_sha256"]) == 64

    # Valid integrity check
    ok_check = local_artifact_store.verify_local_object_integrity(
        dev_settings, "missions/m-1/report.json"
    )
    assert ok_check["ok"] is True
    assert ok_check["sha256_ok"] is True
    assert ok_check["hmac_ok"] is True
    assert ok_check["sec_17a4_compliant"] is False

    # Missing file
    missing = local_artifact_store.verify_local_object_integrity(
        dev_settings, "missions/m-1/nope.json"
    )
    assert missing["ok"] is False
    assert missing["reason"] == "missing"

    # Tampering with metadata invalidates HMAC
    meta["metadata"]["mission-id"] = "tampered"
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    bad_hmac = local_artifact_store.verify_local_object_integrity(
        dev_settings, "missions/m-1/report.json"
    )
    assert bad_hmac["ok"] is False
    assert bad_hmac["sha256_ok"] is True
    assert bad_hmac["hmac_ok"] is False
    assert bad_hmac["reason"] == "hmac_mismatch"

    # Missing HMAC key when sidecar is signed
    monkeypatch.delenv("LOCAL_ARTIFACT_HMAC_KEY", raising=False)
    no_key = local_artifact_store.verify_local_object_integrity(
        dev_settings, "missions/m-1/report.json"
    )
    assert no_key["ok"] is False
    assert no_key["reason"] == "hmac_key_missing"

    # strict_permissions=True raises OSError instead of swallowing chmod failure
    target = tmp_path / "perm-test.bin"
    with patch.object(local_artifact_store.os, "chmod", side_effect=OSError("denied")):
        with pytest.raises(OSError, match="denied"):
            local_artifact_store._atomic_write_bytes(
                target, b"data", read_only=True, strict_permissions=True
            )
        # Non-strict mode swallows cleanly
        local_artifact_store._atomic_write_bytes(
            target, b"data", read_only=True, strict_permissions=False
        )


# ---------------------------------------------------------------------------
# 5. Ollama loopback guard (GAP-22)
# ---------------------------------------------------------------------------


def test_validate_ollama_base_url_and_allowed_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    assert adapters_ollama.ALLOWED_OLLAMA_API_PATHS == frozenset(
        {"/api/chat", "/api/generate", "/api/tags", "/api/embeddings"}
    )
    monkeypatch.delenv("LOCAL_ONLY_LLM_ENFORCED", raising=False)
    assert (
        adapters_ollama.validate_ollama_base_url("http://localhost:11434/")
        == "http://localhost:11434"
    )
    assert (
        adapters_ollama.validate_ollama_base_url("http://127.0.0.1:11434")
        == "http://127.0.0.1:11434"
    )
    assert (
        adapters_ollama.validate_ollama_base_url("http://ollama.internal:11434")
        == "http://ollama.internal:11434"
    )

    with pytest.raises(ValueError, match="non-empty"):
        adapters_ollama.validate_ollama_base_url("")
    with pytest.raises(ValueError, match="scheme"):
        adapters_ollama.validate_ollama_base_url("ftp://localhost:11434")
    with pytest.raises(ValueError, match="credentials"):
        adapters_ollama.validate_ollama_base_url("http://user:pass@localhost:11434")
    with pytest.raises(ValueError, match="hostname"):
        adapters_ollama.validate_ollama_base_url("http://:11434")

    with pytest.raises(ValueError, match="non-loopback"):
        adapters_ollama.validate_ollama_base_url(
            "https://remote-llm.example.com", local_only_enforced=True
        )

    monkeypatch.setenv("LOCAL_ONLY_LLM_ENFORCED", "true")
    with pytest.raises(ValueError, match="non-loopback"):
        adapters_ollama.validate_ollama_base_url("http://10.0.0.5:11434")
    assert (
        adapters_ollama.validate_ollama_base_url("http://[::1]:11434")
        == "http://[::1]:11434"
    )


# ---------------------------------------------------------------------------
# 6. shared_runtime/pki_bootstrap.py (GAP-21)
# ---------------------------------------------------------------------------


def test_pki_bootstrap_and_rotation(tmp_path: Path) -> None:
    assert len(pki_bootstrap.DEFAULT_INTERNAL_SERVICES) == 12
    assert "postgres" in pki_bootstrap.DEFAULT_INTERNAL_SERVICES
    assert "audit-worker" in pki_bootstrap.DEFAULT_INTERNAL_SERVICES

    with pytest.raises(ValueError, match="leaf_ttl_days"):
        pki_bootstrap.bootstrap_installation_pki(
            tmp_path / "bad", installation_id="inst-1", leaf_ttl_days=30
        )
    with pytest.raises(ValueError, match="leaf_ttl_days"):
        pki_bootstrap.bootstrap_installation_pki(
            tmp_path / "bad", installation_id="inst-1", leaf_ttl_days=400
        )
    with pytest.raises(ValueError, match="installation_id"):
        pki_bootstrap.bootstrap_installation_pki(tmp_path / "bad", installation_id=" ")

    pki_dir = tmp_path / "pki"
    t0 = datetime(2027, 1, 1, tzinfo=UTC)
    result = pki_bootstrap.bootstrap_installation_pki(
        pki_dir, installation_id="inst-demo", leaf_ttl_days=180, now=t0
    )
    assert result["ca_created"] is True
    assert len(result["issued_services"]) == 12
    assert result["reused_services"] == []

    ca_key_path = pki_dir / "ca.key"
    ca_cert_path = pki_dir / "ca.crt"
    bundle_path = pki_dir / "ca-bundle.pem"
    assert ca_key_path.is_file() and ca_cert_path.is_file() and bundle_path.is_file()
    if sys.platform != "win32":
        assert stat.S_IMODE(ca_key_path.stat().st_mode) == 0o600

    # Verify CA cert properties
    ca_cert = x509.load_pem_x509_certificate(ca_cert_path.read_bytes())
    assert ca_cert.serial_number > 0
    assert ca_cert.serial_number.bit_length() <= 127
    ca_key = serialization.load_pem_private_key(ca_key_path.read_bytes(), password=None)
    assert isinstance(ca_cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca, bool)
    assert ca_cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca is True
    assert ca_key is not None

    # Verify leaf cert EKUs and SANs
    orch_cert = x509.load_pem_x509_certificate(
        (pki_dir / "services" / "orchestrator.crt").read_bytes()
    )
    eku = orch_cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    assert ExtendedKeyUsageOID.SERVER_AUTH in eku
    assert ExtendedKeyUsageOID.CLIENT_AUTH in eku
    san = orch_cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert "localhost" in san.get_values_for_type(x509.DNSName)
    assert "orchestrator" in san.get_values_for_type(x509.DNSName)
    assert "127.0.0.1" in [str(ip) for ip in san.get_values_for_type(x509.IPAddress)]
    assert 0 < orch_cert.serial_number and orch_cert.serial_number.bit_length() <= 127

    # Re-run reuses existing CA and leaves
    second = pki_bootstrap.bootstrap_installation_pki(
        pki_dir, installation_id="inst-demo", leaf_ttl_days=180, now=t0 + timedelta(days=10)
    )
    assert second["ca_created"] is False
    assert second["issued_services"] == []
    assert len(second["reused_services"]) == 12

    # Rotation triggers when within threshold window
    assert (
        pki_bootstrap.cert_needs_rotation(
            (pki_dir / "services" / "orchestrator.crt").read_bytes(),
            threshold_days=30,
            now=t0 + timedelta(days=10),
        )
        is False
    )
    assert (
        pki_bootstrap.cert_needs_rotation(
            (pki_dir / "services" / "orchestrator.crt").read_bytes(),
            threshold_days=30,
            now=t0 + timedelta(days=160),
        )
        is True
    )
    rotated = pki_bootstrap.rotate_expiring_leaves(
        pki_dir,
        installation_id="inst-demo",
        leaf_ttl_days=180,
        rotate_threshold_days=30,
        now=t0 + timedelta(days=160),
    )
    assert len(rotated["rotated_services"]) == 12
    assert rotated["kept_services"] == []

    # Dual-CA overlap rotation preserves previous CA in ca-bundle.pem
    old_ca_pem = ca_cert_path.read_bytes()
    overlap = pki_bootstrap.rotate_ca_with_overlap(
        pki_dir,
        installation_id="inst-demo",
        leaf_ttl_days=180,
        now=t0 + timedelta(days=170),
    )
    assert overlap["ca_count_in_bundle"] == 2
    bundle_bytes = bundle_path.read_bytes()
    assert old_ca_pem.strip() in bundle_bytes
    assert ca_cert_path.read_bytes().strip() in bundle_bytes
    assert ca_cert_path.read_bytes() != old_ca_pem


# ---------------------------------------------------------------------------
# 7. scripts/generate_service_configs.py (03.1, AUD-18)
# ---------------------------------------------------------------------------


def test_generate_service_configs_deterministic_and_cli(tmp_path: Path) -> None:
    mod = _load_config_generator_module()
    out_dir = tmp_path / "configs"
    manifest_file = tmp_path / "manifest.json"
    manifest_file.write_text(json.dumps(mod.DEFAULT_MANIFEST), encoding="utf-8")

    exit_code = mod.main(
        ["--manifest", str(manifest_file), "--output-dir", str(out_dir), "--verify-deterministic"]
    )
    assert exit_code == 0

    redis_conf = (out_dir / "redis.conf").read_bytes()
    pg_conf = (out_dir / "postgresql.auto.conf").read_bytes()
    sha_manifest = (out_dir / "MANIFEST.sha256").read_bytes()
    for blob in (redis_conf, pg_conf, sha_manifest):
        assert b"\r" not in blob

    redis_text = redis_conf.decode("utf-8")
    assert "maxmemory 256mb" in redis_text
    assert "maxmemory-policy noeviction" in redis_text

    pg_text = pg_conf.decode("utf-8")
    assert "shared_buffers = '256MB'" in pg_text
    assert "work_mem = '8MB'" in pg_text
    assert "max_connections = 40" in pg_text

    assert (out_dir / "s6-rc" / "orchestrator" / "run").is_file()
    assert (out_dir / "s6-rc" / "orchestrator" / "finish").is_file()

    # Deterministic check returns True
    ok, sha_a = mod.verify_deterministic(mod.DEFAULT_MANIFEST)
    assert ok is True
    assert sha_a == sha_manifest.decode("utf-8")
    lines = sha_a.strip().splitlines()
    assert [line.split("  ", 1)[1] for line in lines] == sorted(
        line.split("  ", 1)[1] for line in lines
    )

    with pytest.raises(FileNotFoundError):
        mod.load_manifest(tmp_path / "does-not-exist.json")
