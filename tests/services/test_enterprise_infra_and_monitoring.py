"""Enterprise infrastructure, monitoring, Helm chart, and load-test invariants."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
ALERTS_YML = ROOT / "deploy" / "monitoring" / "prometheus" / "rules" / "thefactory-alerts.yml"
ALERTMANAGER_YML = ROOT / "deploy" / "monitoring" / "alertmanager" / "alertmanager.yml"
PROMTAIL_YML = ROOT / "deploy" / "monitoring" / "promtail" / "promtail-config.yml"
LOKI_YML = ROOT / "deploy" / "monitoring" / "loki" / "loki-config.yml"
PROMETHEUS_YML = ROOT / "deploy" / "monitoring" / "prometheus" / "prometheus.yml"
MONITORING_COMPOSE = ROOT / "deploy" / "docker-compose.monitoring.yaml"
BASE_COMPOSE = ROOT / "deploy" / "docker-compose.yaml"
PROD_COMPOSE = ROOT / "deploy" / "docker-compose.prod.yaml"
REDIS_CONF = ROOT / "deploy" / "redis" / "redis.conf"
POSTGRES_CONF = ROOT / "deploy" / "postgres" / "postgresql.conf"
HELM_DIR = ROOT / "deploy" / "helm" / "thefactory"
LOCUSTFILE = ROOT / "tests" / "load" / "locustfile.py"

DIGEST_PIN_RE = re.compile(r"^[^@\s]+:[^@\s]+@sha256:[0-9a-f]{64}$")

APP_AND_WORKER_SERVICES = (
    "orchestrator",
    "api-gateway",
    "protocol-bus-mcp",
    "dashboard",
    "mission-control",
    "sandbox-runner",
    "dependency-provisioner",
    "pod-a-worker",
    "pod-b-worker",
    "pod-c-worker",
    "pod-d-worker",
    "pod-a-dedicated-mgr-worker",
    "pod-b-dedicated-mgr-worker",
    "pod-c-dedicated-mgr-worker",
    "pod-d-dedicated-mgr-worker",
    "audit-worker",
)


def _alerts_by_name() -> dict[str, dict]:
    data = yaml.safe_load(ALERTS_YML.read_text(encoding="utf-8"))
    alerts: dict[str, dict] = {}
    for group in data.get("groups") or []:
        for rule in group.get("rules") or []:
            if "alert" in rule:
                alerts[rule["alert"]] = rule
    return alerts


def test_prometheus_alerts_fix_mission_failure_ratio_and_cover_enterprise_signals() -> None:
    alerts = _alerts_by_name()

    mission_fail = alerts["MissionFailureRateHigh"]["expr"]
    assert 'factory_mission_outcomes_total{outcome="failed"}[15m]' in mission_fail
    assert "clamp_min(sum(rate(factory_mission_outcomes_total[15m])), 0.001)" in mission_fail
    assert "/" in mission_fail

    required_alerts = {
        "DashboardDown",
        "SandboxRunnerDown",
        "DependencyProvisionerDown",
        "DedicatedAgentRuntimeDown",
        "DedicatedPodWorkerDown",
        "ProtocolBusDlqWritesHigh",
        "AuditWorkerFailureRateHigh",
        "PodWorkerFailureRateHigh",
        "RedisOrPostgresReadinessDegraded",
        "VectorStoreAdapterNotReady",
    }
    assert required_alerts <= alerts.keys()
    for name in (
        "DashboardDown",
        "SandboxRunnerDown",
        "DependencyProvisionerDown",
        "DedicatedAgentRuntimeDown",
        "DedicatedPodWorkerDown",
    ):
        assert "up{" in alerts[name]["expr"]
        assert "== 0" in alerts[name]["expr"]


def test_alertmanager_uses_configurable_webhook_env_vars() -> None:
    raw = ALERTMANAGER_YML.read_text(encoding="utf-8")
    assert "http://localhost:9999/alert" not in raw
    data = yaml.safe_load(raw)
    receivers = {r["name"]: r for r in data.get("receivers") or []}
    assert receivers["default"]["webhook_configs"][0]["url"] == "${ALERTMANAGER_WEBHOOK_URL}"
    assert receivers["pager"]["webhook_configs"][0]["url"] == "${PAGER_WEBHOOK_URL}"
    routes = data["route"]["routes"]
    assert any(
        r.get("receiver") == "pager" and "severity =~ critical|high" in (r.get("matchers") or [])
        for r in routes
    )


def test_promtail_uses_docker_socket_proxy() -> None:
    raw = PROMTAIL_YML.read_text(encoding="utf-8")
    assert "unix:///var/run/docker.sock" not in raw
    data = yaml.safe_load(raw)
    docker_cfg = data["scrape_configs"][0]["docker_sd_configs"][0]
    assert docker_cfg["host"] == "tcp://monitoring-docker-proxy:2375"


def test_loki_uses_persistent_storage_retention_and_filesystem_compactor() -> None:
    data = yaml.safe_load(LOKI_YML.read_text(encoding="utf-8"))
    assert data["common"]["path_prefix"] == "/loki"
    assert data["storage_config"]["filesystem"]["directory"] == "/loki/chunks"
    assert data["limits_config"]["retention_period"] == "168h"
    assert data["compactor"]["retention_enabled"] is True
    assert data["compactor"]["delete_request_store"] == "filesystem"


def test_prometheus_scrapes_dashboard_sandbox_and_provisioner() -> None:
    data = yaml.safe_load(PROMETHEUS_YML.read_text(encoding="utf-8"))
    jobs = {job["job_name"]: job for job in data["scrape_configs"]}
    assert jobs["dashboard"]["static_configs"][0]["targets"] == ["dashboard:8080"]
    assert jobs["sandbox-runner"]["static_configs"][0]["targets"] == ["sandbox-runner:8020"]
    assert jobs["dependency-provisioner"]["static_configs"][0]["targets"] == [
        "dependency-provisioner:8025"
    ]


def test_monitoring_compose_hardening_and_loki_persistence() -> None:
    data = yaml.safe_load(MONITORING_COMPOSE.read_text(encoding="utf-8"))
    services = data["services"]

    loki = services["loki"]
    assert "127.0.0.1:3101:3100" in (loki.get("ports") or [])
    assert "loki-data:/loki" in (loki.get("volumes") or [])
    assert "loki-data" in (data.get("volumes") or {})
    assert "ALERTMANAGER_WEBHOOK_URL" in (services["alertmanager"].get("environment") or {})

    for name, spec in services.items():
        assert spec.get("mem_limit"), f"monitoring service '{name}' missing mem_limit"
        assert spec.get("restart") == "unless-stopped", (
            f"monitoring service '{name}' missing restart: unless-stopped"
        )
        image = spec.get("image", "")
        assert DIGEST_PIN_RE.match(image), f"monitoring image '{name}' not digest-pinned: {image}"


def test_redis_and_postgres_production_configs() -> None:
    redis_text = REDIS_CONF.read_text(encoding="utf-8")
    assert "maxmemory-policy noeviction" in redis_text
    assert "maxmemory-policy allkeys-lru" not in redis_text

    pg_text = POSTGRES_CONF.read_text(encoding="utf-8")
    expected_pg_lines = (
        "listen_addresses = '*'",
        "ssl = on",
        "ssl_cert_file = '/var/lib/postgresql/server.crt'",
        "ssl_key_file = '/var/lib/postgresql/server.key'",
        "shared_buffers = '512MB'",
        "work_mem = '16MB'",
        "effective_cache_size = '2GB'",
        "max_connections = 200",
        "statement_timeout = '30s'",
        "lock_timeout = '10s'",
        "idle_in_transaction_session_timeout = '60s'",
        "wal_level = replica",
    )
    for line in expected_pg_lines:
        assert line in pg_text, f"Missing expected postgresql.conf setting: {line}"


def test_base_compose_cpus_stop_grace_period_and_healthchecks() -> None:
    data = yaml.safe_load(BASE_COMPOSE.read_text(encoding="utf-8"))
    services = data["services"]

    for name, spec in services.items():
        if spec.get("profiles"):
            continue
        assert spec.get("cpus") is not None, f"always-on service '{name}' missing cpus:"
        assert float(spec["cpus"]) > 0

    for name in APP_AND_WORKER_SERVICES:
        # v3.0.0: orchestrator gets 60s to drain lifecycle tasks gracefully.
        expected_grace = "60s" if name == "orchestrator" else "30s"
        assert services[name].get("stop_grace_period") == expected_grace, (
            f"service '{name}' missing stop_grace_period: {expected_grace}"
        )

    for name in ("qdrant", "milvus", "jaeger"):
        hc = services[name].get("healthcheck") or {}
        assert hc.get("test"), f"service '{name}' missing healthcheck test"


def test_prod_compose_preserves_cert_vars_info_logging_and_api_url() -> None:
    data = yaml.safe_load(PROD_COMPOSE.read_text(encoding="utf-8"))
    services = data["services"]

    redis_vols = services["redis"].get("volumes") or []
    assert any("${FACTORY_REDIS_CERTS:-./.local/redis-certs}:/usr/local/etc/redis/certs:ro" == v for v in redis_vols)

    pg_vols = services["postgres"].get("volumes") or []
    assert any("${FACTORY_POSTGRES_CERTS:-./.local/postgres-certs}:/run/postgres-certs:ro" == v for v in pg_vols)

    for name, spec in services.items():
        env = spec.get("environment") or {}
        if "LOG_LEVEL" in env:
            assert env["LOG_LEVEL"] == "INFO", f"prod service '{name}' LOG_LEVEL must be INFO"

    mc_env = services["mission-control"].get("environment") or {}
    # v3.0.0: production requires an explicit API Gateway origin (no localhost default).
    assert mc_env.get("NEXT_PUBLIC_API_BASE_URL", "").startswith("${NEXT_PUBLIC_API_BASE_URL:?")
    assert "localhost" not in mc_env["NEXT_PUBLIC_API_BASE_URL"]


def test_helm_chart_structure_and_security_posture() -> None:
    required_files = (
        "Chart.yaml",
        "values.yaml",
        "templates/_helpers.tpl",
        "templates/api-gateway.yaml",
        "templates/orchestrator.yaml",
        "templates/workers.yaml",
        "templates/mission-control.yaml",
        "templates/pdb.yaml",
        "templates/hpa.yaml",
        "templates/networkpolicy.yaml",
    )
    for rel in required_files:
        assert (HELM_DIR / rel).is_file(), f"Missing Helm chart file: {rel}"

    chart = yaml.safe_load((HELM_DIR / "Chart.yaml").read_text(encoding="utf-8"))
    assert chart["apiVersion"] == "v2"
    assert chart["appVersion"] == "3.1.0"

    values = yaml.safe_load((HELM_DIR / "values.yaml").read_text(encoding="utf-8"))
    assert values["terminationGracePeriodSeconds"] == 30
    assert values["containerSecurityContext"]["readOnlyRootFilesystem"] is True
    assert values["containerSecurityContext"]["runAsNonRoot"] is True
    assert values["networkPolicy"]["enabled"] is True

    for workload in ("api-gateway.yaml", "orchestrator.yaml", "workers.yaml", "mission-control.yaml"):
        tpl = (HELM_DIR / "templates" / workload).read_text(encoding="utf-8")
        assert "runAsNonRoot: true" in tpl
        assert "readOnlyRootFilesystem: true" in tpl
        assert "allowPrivilegeEscalation: false" in tpl
        assert "livenessProbe:" in tpl
        assert "readinessProbe:" in tpl
        assert "terminationGracePeriodSeconds:" in tpl

    netpol = (HELM_DIR / "templates" / "networkpolicy.yaml").read_text(encoding="utf-8")
    assert "podSelector: {}" in netpol
    assert "- Ingress" in netpol
    assert "- Egress" in netpol


def test_locustfile_uses_auth_and_idempotency_headers() -> None:
    source = LOCUSTFILE.read_text(encoding="utf-8")
    ast.parse(source)
    assert "X-API-Key" in source
    assert "Idempotency-Key" in source
    assert '"/health"' in source
    assert '"/v1/missions?limit=20"' in source
    assert '"/v1/operations/summary"' in source
    assert '"/v1/missions"' in source
