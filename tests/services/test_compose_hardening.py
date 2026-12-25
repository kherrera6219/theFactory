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
