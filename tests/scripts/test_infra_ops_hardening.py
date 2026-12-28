"""Tests for v3.0.0 infrastructure, Helm, observability, compliance bundle, mutation, and rotation hardening."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import export_compliance_bundle as bundle  # noqa: E402
from scripts import run_mutation_check as mc  # noqa: E402
from scripts import validate_helm_chart as helm_val  # noqa: E402
from shared_runtime import crypto_signing  # noqa: E402


def test_prod_compose_mtls_security_and_pitr_hardening() -> None:
    prod = yaml.safe_load((ROOT / "deploy" / "docker-compose.prod.yaml").read_text(encoding="utf-8"))
    services = prod["services"]

    gw_env = services["api-gateway"]["environment"]
    assert gw_env["ENVIRONMENT"] == "production"
    assert gw_env["OIDC_STRICT_CLAIMS"] == "true"
    assert "https://orchestrator:8001" in gw_env["ORCHESTRATOR_URL"]

    orch = services["orchestrator"]
    orch_env = orch["environment"]
    assert "PROMPT_GUARD_MODE" not in orch_env
    assert orch_env["PROMPT_GUARD_BLOCK_ENABLED"] == "true"
    assert orch_env["LLM_SAFETY_BLOCK_ENABLED"] == "true"
    assert orch_env["PROMPT_INTEGRITY_ENFORCED"] == "true"
    assert "sslmode=verify-full" in orch_env["POSTGRES_URL"]
    cmd = orch.get("command") or []
    assert "--ssl-certfile" in cmd
    assert "--ssl-keyfile" in cmd
    assert "--ssl-ca-certs" in cmd
    assert any("/run/internal-certs" in v for v in orch.get("volumes") or [])

    assert services["protocol-bus-mcp"]["environment"]["AGENT_HMAC_SIGNING_ENABLED"] == "true"
    assert "verify-ca" in services["pgbouncer"]["environment"]["CLIENT_TLS_SSLMODE"]

    mc_url = services["mission-control"]["environment"]["NEXT_PUBLIC_API_BASE_URL"]
    assert "localhost:8100" not in mc_url
    assert ":?" in mc_url

    pg_prod_conf = (ROOT / "deploy" / "postgres" / "postgresql.prod.conf").read_text(encoding="utf-8")
    assert "archive_mode = on" in pg_prod_conf
    assert "archive_command" in pg_prod_conf


def test_base_compose_and_dockerfile_and_env_example_hardening() -> None:
    base = yaml.safe_load((ROOT / "deploy" / "docker-compose.yaml").read_text(encoding="utf-8"))
    services = base["services"]

    orch = services["orchestrator"]
    orch_env = orch["environment"]
    for key in (
        "EXPANDED_ROSTER_ENABLED",
        "POD_E_LEGACY_ANALYSIS_ENABLED",
        "REQUIREMENT_VALIDATION_ENFORCEMENT_ENABLED",
        "EXPANDED_ROLES_LLM_ENABLED",
        "PROMPT_GUARD_BLOCK_ENABLED",
        "PROMPT_GUARD_BLOCK_LEVEL",
        "PROMPT_INTEGRITY_ENFORCED",
        "LOCAL_ONLY_LLM_ENFORCED",
        "DATA_CLASSIFICATION",
        "MISSION_FALLBACK_POLICY",
        "PROVIDER_PREFLIGHT_REQUIRED",
        "AGENT_MCP_SERVERS_JSON",
        "AGENT_SERVICE_KEY_MODE",
        "SANDBOX_RUNNER_API_KEY",
    ):
        assert key in orch_env, f"Missing {key} in orchestrator environment"

    assert "gpt-6.1-terrea" not in (ROOT / "deploy" / "docker-compose.yaml").read_text(encoding="utf-8")
    assert orch_env["MILVUS_VECTOR_SIZE"] == "${MILVUS_VECTOR_SIZE:-256}"
    assert orch["stop_grace_period"] == "60s"
    assert "SANDBOX_RUNNER_API_KEY" in services["sandbox-runner"]["environment"]

    mc_svc = services["mission-control"]
    assert "REDIS_URL" in mc_svc["environment"]
    assert any("/run/redis-certs" in v for v in mc_svc["volumes"])
    mc_hc = " ".join(mc_svc["healthcheck"]["test"])
    assert "/api/health" in mc_hc

    dockerfile = (ROOT / "services" / "orchestrator" / "Dockerfile").read_text(encoding="utf-8")
    assert "http://localhost:8001/livez" in dockerfile
    assert "http://localhost:8001/health" not in dockerfile

    env_example = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "PROMPT_GUARD_BLOCK_ENABLED=true" in env_example
    assert "OPENAI_MODEL=gpt-6.1-terra" in env_example
    assert "gpt-6.1-terrea" not in env_example
    assert "MILVUS_VECTOR_SIZE=256" in env_example
    assert "ANTHROPIC_API_KEY_ARCH=" not in env_example
    assert "SANDBOX_RUNNER_API_KEY=" in env_example
    assert "MISSION_VAULT_ENCRYPTION_KEY=" in env_example


def test_helm_chart_production_completeness_and_static_validation() -> None:
    chart_dir = ROOT / "deploy" / "helm" / "thefactory"
    result = helm_val.validate_chart(chart_dir, require_helm=False)
    assert result["ok"] is True, result["findings"]

    values = yaml.safe_load((chart_dir / "values.yaml").read_text(encoding="utf-8"))
    remote_keys = {entry["secretKey"] for entry in values["externalSecrets"]["remoteKeys"]}
    expected_new_keys = {
        "RATE_LIMIT_HMAC_KEY",
        "OIDC_ISSUER_URL",
        "OIDC_AUDIENCE",
        "GEMINI_API_KEY",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "AGENT_SERVICE_API_KEYS",
        "MCP_API_KEY",
        "MISSION_CONTROL_ADMIN_KEY",
        "MISSION_CONTROL_SESSION_SECRET",
        "APPROVAL_HMAC_SECRET",
        "NEO4J_PASSWORD",
    }
    assert expected_new_keys <= remote_keys
    assert "PROMPT_GUARD_MODE" not in values["orchestrator"]["env"]
    assert values["orchestrator"]["env"]["PROMPT_GUARD_BLOCK_ENABLED"] == "true"
    assert values["orchestrator"]["env"]["LLM_SAFETY_BLOCK_ENABLED"] == "true"
    assert values["orchestrator"]["env"]["PROMPT_INTEGRITY_ENFORCED"] == "true"
    assert values["orchestrator"]["terminationGracePeriodSeconds"] == 60

    tpl_dir = chart_dir / "templates"
    for name in (
        "sandbox-runner.yaml",
        "dependency-provisioner.yaml",
        "protocol-bus-mcp.yaml",
        "audit-retention-cronjob.yaml",
    ):
        assert (tpl_dir / name).is_file(), f"Missing Helm template: {name}"

    assert "not .Values.progressiveDelivery.canary.enabled" in (tpl_dir / "api-gateway.yaml").read_text(encoding="utf-8")
    assert "kind: Rollout" in (tpl_dir / "hpa.yaml").read_text(encoding="utf-8")
    orch_tpl = (tpl_dir / "orchestrator.yaml").read_text(encoding="utf-8")
    for token in ("--ssl-certfile", "--ssl-keyfile", "--ssl-ca-certs", "MISSION_CONSUMER_NAME", "ORCHESTRATOR_INSTANCE_ID"):
        assert token in orch_tpl
    assert "/api/health" in (tpl_dir / "mission-control.yaml").read_text(encoding="utf-8")


def test_observability_configs_promtail_grafana_prometheus_and_alerts() -> None:
    promtail_text = (ROOT / "deploy" / "monitoring" / "promtail" / "promtail-config.yml").read_text(encoding="utf-8")
    assert "source: message" not in promtail_text
    assert "structured_metadata:" in promtail_text
    assert "/var/lib/promtail/positions.yml" in promtail_text

    mon_compose = yaml.safe_load((ROOT / "deploy" / "docker-compose.monitoring.yaml").read_text(encoding="utf-8"))
    assert "hgr-app" in mon_compose["services"]["grafana"]["networks"]
    assert any("/var/lib/promtail" in v for v in mon_compose["services"]["promtail"]["volumes"])

    ds_yml = (ROOT / "deploy" / "monitoring" / "grafana" / "provisioning" / "datasources" / "datasources.yml").read_text(encoding="utf-8")
    assert "derivedFields:" in ds_yml
    jaeger_yml = (ROOT / "deploy" / "monitoring" / "grafana" / "provisioning" / "datasources" / "jaeger.yaml").read_text(encoding="utf-8")
    assert "tracesToLogsV2:" in jaeger_yml

    dash = json.loads((ROOT / "deploy" / "monitoring" / "grafana" / "provisioning" / "dashboards" / "json" / "llm-and-data-plane.json").read_text(encoding="utf-8"))
    dash_text = json.dumps(dash)
    assert "factory_llm_estimated_cost_usd_total" in dash_text
    assert "cached_input" in dash_text
    assert "llm_fallback_total" in dash_text

    prom_base = yaml.safe_load((ROOT / "deploy" / "monitoring" / "prometheus" / "prometheus.yml").read_text(encoding="utf-8"))
    base_jobs = {j["job_name"] for j in prom_base["scrape_configs"]}
    assert "dedicated-agent-runtime" not in base_jobs
    assert "dedicated-pod-workers" not in base_jobs
    assert {"qdrant", "milvus", "optional-db-exporters"} <= base_jobs

    prom_ded = yaml.safe_load((ROOT / "deploy" / "monitoring" / "prometheus" / "prometheus.dedicated.yml").read_text(encoding="utf-8"))
    ded_jobs = {j["job_name"] for j in prom_ded["scrape_configs"]}
    assert {"dedicated-agent-runtime", "dedicated-pod-workers"} <= ded_jobs

    alerts = (ROOT / "deploy" / "monitoring" / "prometheus" / "rules" / "thefactory-alerts.yml").read_text(encoding="utf-8")
    assert "factory_mission_oldest_running_seconds > 3600" in alerts


def test_compliance_bundle_ecdsa_signing_trusted_key_and_skipped_db_policy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    (repo / "docs" / "evidence").mkdir(parents=True)
    (repo / "docs" / "openapi").mkdir(parents=True)
    (repo / "pyproject.toml").write_text('[project]\nname = "thefactory"\nversion = "3.0.0"\n', encoding="utf-8")
    (repo / "docs" / "PRIVACY_POLICY.md").write_text("# Privacy\n", encoding="utf-8")

    monkeypatch.setattr(bundle, "collect_production_audit", lambda: {"passed": 1, "total": 1, "critical_failures": 0, "ok": True, "checks": []})
    monkeypatch.setattr(bundle, "collect_secret_rotation", lambda _r, **_kw: {"status": "checked", "ok": True, "checked_certs": 1, "checked_env_keys": 0, "findings": []})
    monkeypatch.setattr(bundle, "collect_helm_validation", lambda _r: {"ok": True, "mode": "static", "findings": []})
    monkeypatch.setattr(bundle, "collect_openapi_contract", lambda _r: {"ok": True, "mode": "static", "findings": [], "specs_checked": []})

    out_dir = tmp_path / "bundle"
    key_path = tmp_path / "signing-key.pem"
    pub_path = tmp_path / "trusted-pub.pem"

    bundle.export_compliance_bundle(
        out_dir,
        repo_root=repo,
        verify_db_audit_chain=False,
        signing_key_path=key_path,
        export_public_key_path=pub_path,
    )
    assert (out_dir / bundle.MANIFEST_SIGNATURE_FILENAME).is_file()
    assert pub_path.is_file()

    # Without allow_skipped_db, verification must fail even though signature is valid.
    res_no_skip = bundle.verify_compliance_bundle(out_dir, trusted_public_key_path=pub_path)
    assert res_no_skip["ok"] is False
    assert res_no_skip["signature_verified"] is True
    assert any("--allow-skipped-db" in err for err in res_no_skip["errors"])

    # With allow_skipped_db and matching trusted public key, verification passes.
    res_ok = bundle.verify_compliance_bundle(
        out_dir, trusted_public_key_path=pub_path, allow_skipped_db=True
    )
    assert res_ok["ok"] is True
    assert res_ok["signature_verified"] is True

    # With a different (untrusted) public key, verification must reject.
    other_pub = tmp_path / "other-pub.pem"
    other_pub.write_text(
        crypto_signing.public_key_to_pem(crypto_signing.generate_signing_key()).decode("ascii"),
        encoding="utf-8",
    )
    res_bad_key = bundle.verify_compliance_bundle(
        out_dir, trusted_public_key_path=other_pub, allow_skipped_db=True
    )
    assert res_bad_key["ok"] is False
    assert any("does not match trusted public key" in err for err in res_bad_key["errors"])


def test_mutation_check_expanded_targets_operators_and_timeout_gate() -> None:
    names = {t.module_name for t in mc.DEFAULT_TARGETS}
    assert {
        "orchestrator.llm_safety",
        "shared_runtime.pii_guard",
        "orchestrator.sandbox_validators",
        "orchestrator.llm_cost_ledger",
        "orchestrator.cross_file_check",
    } <= names
    for target in mc.DEFAULT_TARGETS:
        assert (mc.REPO_ROOT / target.relative_path).is_file()
        for tf in target.test_files:
            assert (mc.REPO_ROOT / tf).is_file()

    sample = "def f(x, y):\n    z = x + y\n    w = z * 2\n    if w >= 10:\n        return w - 1\n    return w // 2\n"
    muts = mc.generate_mutants(sample, max_mutants=50)
    ops = {m.operator for m in muts}
    assert {"arith_add_sub", "arith_sub_add", "arith_mul_floordiv", "arith_floordiv_mul", "boundary_int_inc"} <= ops

    # Excessive timeouts fail the gate even when non-timed-out mutants are 100% killed.
    rep = mc.ModuleReport(
        module_name="m.x",
        relative_path="m/x.py",
        test_files=("tests/t.py",),
        killed=2,
        survived=0,
        timeout=3,
        total=5,
        scored_total=2,
        score_pct=100.0,
        results=(),
    )
    summary = mc.summarize_results([rep], min_score=80.0, max_mutants_per_file=5, max_timeout_ratio=0.25)
    assert summary.timeout_limit_exceeded is True
    assert summary.passed is False


def test_rotate_secrets_script_hardening() -> None:
    text = (ROOT / "scripts" / "rotate_secrets.sh").read_text(encoding="utf-8")
    assert "umask 077" in text
    assert "chmod 600" in text
    assert "SECRET_ROTATED_AT" in text
    for key in (
        "MISSION_CONTROL_ADMIN_KEY",
        "MISSION_CONTROL_SESSION_SECRET",
        "APPROVAL_HMAC_SECRET",
        "RATE_LIMIT_HMAC_KEY",
        "MCP_API_KEY",
        "SANDBOX_RUNNER_API_KEY",
        "MISSION_VAULT_ENCRYPTION_KEY",
        "QDRANT_API_KEY",
        "NEO4J_PASSWORD",
        "OBJECT_STORAGE_SECRET_KEY",
    ):
        assert key in text
