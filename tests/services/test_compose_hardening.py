"""Hardening checks for deploy/docker-compose.yaml and .github/workflows/release.yml."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
BASE_COMPOSE = ROOT / "deploy" / "docker-compose.yaml"
RELEASE_WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"

DIGEST_PIN_RE = re.compile(r"^[^@\s]+:[^@\s]+@sha256:[0-9a-f]{64}$")
MEM_LIMIT_RE = re.compile(r"^\d+(?:\.\d+)?[bkmgtBKMGT]?$")
ATTEST_SHA_RE = re.compile(r"^actions/attest-build-provenance@[0-9a-f]{40}$")
ALWAYS_ON_DATABASES = ("postgres", "redis", "qdrant", "milvus", "neo4j", "object-store")


def _load_compose_services() -> dict[str, dict]:
    data = yaml.safe_load(BASE_COMPOSE.read_text(encoding="utf-8"))
    return data["services"]


def test_third_party_images_are_pinned_by_sha256_digest() -> None:
    """Every third-party image in base compose must be pinned by a 64-hex sha256 digest."""
    services = _load_compose_services()
    third_party_images: dict[str, str] = {}
    for name, spec in services.items():
        image = spec.get("image")
        if not isinstance(image, str):
            continue
        if image.startswith("thefactory/") or "${" in image:
            continue
        third_party_images[name] = image

    assert len(third_party_images) >= 9, (
        f"Expected at least 9 third-party images, found {sorted(third_party_images)}"
    )
    unpinned = {
        name: image
        for name, image in third_party_images.items()
        if not DIGEST_PIN_RE.match(image)
    }
    assert not unpinned, f"Unpinned third-party compose images: {unpinned}"


def test_every_non_profile_service_defines_mem_limit() -> None:
    """Every always-on (non-profile) service in base compose must declare a mem_limit."""
    services = _load_compose_services()
    non_profile = {name: spec for name, spec in services.items() if not spec.get("profiles")}
    assert non_profile, "Expected non-profile services in base compose"

    missing = []
    invalid = {}
    for name, spec in non_profile.items():
        limit = spec.get("mem_limit")
        if limit is None or str(limit).strip() == "":
            missing.append(name)
        elif not MEM_LIMIT_RE.match(str(limit).strip()):
            invalid[name] = limit

    assert not missing, f"Always-on services missing mem_limit: {sorted(missing)}"
    assert not invalid, f"Always-on services with invalid mem_limit: {invalid}"


def test_all_six_databases_are_always_on_without_profiles() -> None:
    """All 6 data stores must stay always-on (no profiles key)."""
    services = _load_compose_services()
    for db in ALWAYS_ON_DATABASES:
        assert db in services, f"Missing required always-on database service: {db}"
        assert "profiles" not in services[db], (
            f"Database service '{db}' must not be gated behind profiles"
        )


def test_engine_memory_caps_configured_for_neo4j_and_jaeger() -> None:
    """Neo4j JVM/pagecache and Jaeger trace-buffer caps must match compose ceilings."""
    services = _load_compose_services()

    neo4j_env = services["neo4j"].get("environment") or {}
    assert neo4j_env.get("NEO4J_server_memory_heap_initial__size") == "256m"
    assert neo4j_env.get("NEO4J_server_memory_heap_max__size") == "512m"
    assert neo4j_env.get("NEO4J_server_memory_pagecache_size") == "256m"
    assert services["neo4j"].get("mem_limit") == "1g"

    jaeger_cmd = services["jaeger"].get("command") or []
    assert "--memory.max-traces=5000" in jaeger_cmd
    assert services["jaeger"].get("mem_limit") == "512m"


def test_release_workflow_attests_build_provenance_with_scoped_permissions() -> None:
    """Release workflow must pin SLSA attestation to a commit SHA with job-scoped permissions."""
    workflow = yaml.safe_load(RELEASE_WORKFLOW.read_text(encoding="utf-8"))

    top_perms = workflow.get("permissions") or {}
    assert "id-token" not in top_perms, "id-token permission must not be granted workflow-wide"
    assert "attestations" not in top_perms, (
        "attestations permission must not be granted workflow-wide"
    )

    jobs = workflow["jobs"]
    assert {"staging-validation", "staging-live-gate", "publish-images", "release"} <= jobs.keys()

    staging_perms = jobs["staging-validation"].get("permissions") or {}
    assert "id-token" not in staging_perms
    assert "attestations" not in staging_perms

    attested_jobs = []
    for job_name, job in jobs.items():
        steps = job.get("steps") or []
        attest_steps = [
            step
            for step in steps
            if isinstance(step.get("uses"), str)
            and step["uses"].startswith("actions/attest-build-provenance@")
        ]
        if not attest_steps:
            continue
        attested_jobs.append(job_name)
        perms = job.get("permissions") or {}
        assert perms.get("id-token") == "write", f"{job_name} missing id-token: write"
        assert perms.get("attestations") == "write", f"{job_name} missing attestations: write"
        for step in attest_steps:
            assert ATTEST_SHA_RE.match(step["uses"]), (
                f"{job_name} attest action must be pinned to a 40-char commit SHA: {step['uses']}"
            )

    assert set(attested_jobs) == {"publish-images", "release"}


def test_provisioner_net_isolates_dependency_provisioner_from_data_plane() -> None:
    """dependency-provisioner must only join provisioner-net, shared only with orchestrator."""
    data = yaml.safe_load(BASE_COMPOSE.read_text(encoding="utf-8"))
    services = data["services"]
    networks = data.get("networks") or {}
    assert "provisioner-net" in networks

    prov_nets = services["dependency-provisioner"].get("networks") or []
    assert list(prov_nets) == ["provisioner-net"]
    assert "hgr-network" not in prov_nets

    members = sorted(
        name
        for name, spec in services.items()
        if "provisioner-net" in (spec.get("networks") or {})
        or "provisioner-net" in (spec.get("networks") or [])
    )
    assert members == ["dependency-provisioner", "orchestrator"]


def test_sandbox_runner_defaults_seccomp_enabled_and_mounts_profile() -> None:
    """sandbox-runner must default seccomp on, disable image pulls, and mount the profile."""
    services = _load_compose_services()
    runner = services["sandbox-runner"]
    env = runner.get("environment") or {}
    assert env.get("SANDBOX_SECCOMP_ENABLED") == "${SANDBOX_SECCOMP_ENABLED:-true}"
    assert env.get("SANDBOX_ALLOW_IMAGE_PULL") == "${SANDBOX_ALLOW_IMAGE_PULL:-false}"
    volumes = runner.get("volumes") or []
    assert "./sandbox-seccomp.json:/app/deploy/sandbox-seccomp.json:ro" in volumes


def test_base_compose_excludes_hs256_from_oidc_algorithms() -> None:
    """Base compose must not default OIDC_ALLOWED_ALGORITHMS to HS256."""
    services = _load_compose_services()
    api_env = services["api-gateway"].get("environment") or {}
    alg_default = str(api_env.get("OIDC_ALLOWED_ALGORITHMS", ""))
    assert alg_default == "${OIDC_ALLOWED_ALGORITHMS:-RS256}"
    assert "HS256" not in alg_default


def test_redis_does_not_pass_password_on_command_line() -> None:
    """Redis startup and healthcheck must not expose password flags in process args."""
    services = _load_compose_services()
    redis = services["redis"]
    assert not redis.get("command"), "redis must not pass --requirepass via command args"
    env = redis.get("environment") or {}
    assert "REDISCLI_AUTH" in env
    assert "REDIS_PASSWORD" in env
    health_cmd = " ".join(str(part) for part in (redis.get("healthcheck") or {}).get("test") or [])
    assert " -a " not in health_cmd
    assert "--pass" not in health_cmd


def test_docker_proxy_and_mission_control_runtime_hardening() -> None:
    """docker-proxy and mission-control must enforce read_only, tmpfs, and cap_drop."""
    services = _load_compose_services()

    proxy = services["docker-proxy"]
    assert proxy.get("cap_drop") == ["ALL"]
    assert proxy.get("read_only") is True
    assert set(proxy.get("tmpfs") or []) >= {"/tmp", "/run"}

    mc = services["mission-control"]
    assert mc.get("read_only") is True
    assert set(mc.get("tmpfs") or []) >= {"/tmp", "/app/.next/cache"}


def test_dedicated_provisioner_runner_and_vault_keys_in_compose() -> None:
    """Base and prod compose isolate provisioner/runner keys and require vault key in prod."""
    base_services = _load_compose_services()
    prov_env = base_services["dependency-provisioner"]["environment"]
    assert "INTERNAL_SERVICE_API_KEY" not in prov_env
    assert "DEPENDENCY_PROVISIONER_API_KEY" in prov_env
    assert "DEPENDENCY_PROVISIONER_API_KEY" in base_services["orchestrator"]["environment"]

    prod_compose = yaml.safe_load((ROOT / "deploy" / "docker-compose.prod.yaml").read_text(encoding="utf-8"))
    prod_services = prod_compose["services"]

    for svc_name, var_name in (
        ("sandbox-runner", "SANDBOX_RUNNER_API_KEY"),
        ("dependency-provisioner", "DEPENDENCY_PROVISIONER_API_KEY"),
        ("api-gateway", "MISSION_VAULT_ENCRYPTION_KEY"),
        ("orchestrator", "MISSION_VAULT_ENCRYPTION_KEY"),
        ("orchestrator", "SANDBOX_RUNNER_API_KEY"),
        ("orchestrator", "DEPENDENCY_PROVISIONER_API_KEY"),
    ):
        val = str(prod_services[svc_name]["environment"].get(var_name, ""))
        assert val.startswith(f"${{{var_name}:?"), (svc_name, var_name, val)

    assert prod_services["sandbox-runner"]["environment"].get("INTERNAL_SERVICE_API_KEY") == ""


def test_render_hardened_compose_enforces_zero_swap_and_ulimits_parity(tmp_path: Path) -> None:
    """Every multi-service sandbox compose entry enforces memswap_limit==mem_limit and ulimits."""
    from orchestrator import sandbox_compose

    ws = tmp_path / "ws"
    ws.mkdir()
    spec = sandbox_compose.SandboxComposeSpec(
        workspace_dir=ws,
        services=(
            sandbox_compose.ComposeServiceSpec(
                name="api",
                base_image="python:3.12-slim",
                command="python -V",
                memory_mb=256,
            ),
            sandbox_compose.ComposeServiceSpec(
                name="worker",
                base_image="python:3.12-slim",
                command="python -V",
                memory_mb=192,
            ),
        ),
        runner_service="api",
        timeout_seconds=30,
        memory_mb=256,
    )
    manifest = sandbox_compose.render_hardened_compose_manifest(
        spec,
        run_token="p4tok",
        daemon_workspace_fn=lambda p: f"/var/tmp/sbx/{Path(p).name}",
        daemon_deps_fn=lambda d: str(d),
        seccomp_profile="",
    )
    assert manifest["networks"]["epic_internal"] == {"internal": True}
    for name, expected_mem in (("api", "256m"), ("worker", "192m")):
        svc = manifest["services"][name]
        assert "mem_swap_limit" not in svc
        assert svc["mem_limit"] == expected_mem
        assert svc["memswap_limit"] == expected_mem
        assert svc["ulimits"] == {
            "nofile": {"soft": 1024, "hard": 2048},
            "nproc": {"soft": 512, "hard": 512},
        }
