"""Tests for opt-in ``company-lite`` detection and switching in topology scripts."""

from __future__ import annotations

from typing import Sequence

import pytest

from scripts import compose_topology, manage_topology


def test_compose_topology_detects_company_lite_and_guards_mismatch() -> None:
    assert (
        compose_topology.detect_topology(
            config_files=["deploy/docker-compose.yaml,deploy/docker-compose.company-lite.yaml"]
        )
        == compose_topology.COMPANY_LITE
    )
    assert (
        compose_topology.detect_topology(config_files=["deploy/docker-compose.yaml"])
        == compose_topology.CONDENSED
    )
    assert (
        compose_topology.check_mismatch(
            compose_topology.COMPANY_LITE, compose_topology.COMPANY_LITE
        )
        is None
    )
    mismatch = compose_topology.check_mismatch(
        compose_topology.CONDENSED, compose_topology.COMPANY_LITE
    )
    assert mismatch is not None
    assert "company-lite" in mismatch


def test_manage_topology_switches_to_company_lite_and_sleeps_three_stores(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorded_cmds: list[list[str]] = []

    def _fake_run_command(cmd: Sequence[str], dry_run: bool = False) -> tuple[int, str]:
        del dry_run
        recorded_cmds.append(list(cmd))
        return 0, "ok"

    monkeypatch.setattr(manage_topology, "check_docker_available", lambda _b="docker": True)
    monkeypatch.setattr(manage_topology, "current_topology", lambda _b="docker": "condensed")
    monkeypatch.setattr(manage_topology, "update_env_autofill", lambda **_kw: None)
    monkeypatch.setattr(manage_topology, "run_command", _fake_run_command)

    rc = manage_topology.switch_topology("company-lite", no_build=True)
    assert rc == 0
    assert len(recorded_cmds) == 2
    assert any("docker-compose.company-lite.yaml" in arg for arg in recorded_cmds[0])
    assert "--no-build" in recorded_cmds[0]
    assert recorded_cmds[1][-4:] == ["stop", "milvus", "neo4j", "object-store"]


def test_manage_topology_noop_when_already_company_lite(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(manage_topology, "check_docker_available", lambda _b="docker": True)
    monkeypatch.setattr(manage_topology, "current_topology", lambda _b="docker": "company-lite")
    assert manage_topology.switch_topology("company-lite", dry_run=True) == 0
