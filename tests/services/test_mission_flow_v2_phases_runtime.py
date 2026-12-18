"""Tests for mission_flow_v2.phases_runtime PBLA Beta emission (PBLA-03)."""
from __future__ import annotations

import importlib
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services" / "orchestrator"))

phases_runtime = importlib.import_module("orchestrator.mission_flow_v2.phases_runtime")
protocol_bus_emissions = importlib.import_module("orchestrator.protocol_bus_emissions")

_send_beta_production_result = phases_runtime._send_beta_production_result
EMISSION_KEY = protocol_bus_emissions.EMISSION_KEY
PBLA_SPECIALIST_RESULT = protocol_bus_emissions.PBLA_SPECIALIST_RESULT


@pytest.mark.asyncio
async def test_send_beta_result_maps_and_stamps_discriminator() -> None:
    send_mock = MagicMock(return_value=True)
    with patch("orchestrator.protocol_bus_producer.send_beta_result", send_mock):
        await _send_beta_production_result(
            settings=object(),
            mission_id="mission-9",
            specialist_agent_id="AGENT-14-PYTHON",
            pod_manager_agent_id="AGENT-12-PODA-MGR",
            logicnode_id="ln-mission-9-fused",
            confidence_score=0.85,
            source_language="python",
            payload={"unified_node_count": 7},
        )

    send_mock.assert_called_once()

    kwargs = send_mock.call_args.kwargs
    assert kwargs["sender"] == "AGENT-14-PYTHON"
    assert kwargs["recipient"] == "AGENT-12-PODA-MGR"  # directed, not broadcast
    assert kwargs["logicnode_id"] == "ln-mission-9-fused"
    assert kwargs["source_language"] == "python"
    assert kwargs["confidence_score"] == pytest.approx(0.85)
    assert kwargs["correlation_id"] == "beta-mission-9-ln-mission-9-fused"
    payload = kwargs["payload"]
    assert payload[EMISSION_KEY] == PBLA_SPECIALIST_RESULT
    assert payload["unified_node_count"] == 7


@pytest.mark.parametrize(
    "raw,expected",
    [(1.5, 1.0), (-0.2, 0.0), (0.42, 0.42), (1.0, 1.0), (0.0, 0.0)],
)
@pytest.mark.asyncio
async def test_send_beta_result_clamps_confidence(raw, expected) -> None:
    send_mock = MagicMock(return_value=True)
    with patch("orchestrator.protocol_bus_producer.send_beta_result", send_mock):
        await _send_beta_production_result(
            settings=object(),
            mission_id="m",
            specialist_agent_id="AGENT-14-PYTHON",
            pod_manager_agent_id="AGENT-12-PODA-MGR",
            logicnode_id="ln-m-fused",
            confidence_score=raw,
            source_language="python",
        )
    assert send_mock.call_args.kwargs["confidence_score"] == pytest.approx(expected)


@pytest.mark.asyncio
async def test_send_beta_result_swallows_producer_failure() -> None:
    send_mock = MagicMock(side_effect=RuntimeError("bus down"))
    with patch("orchestrator.protocol_bus_producer.send_beta_result", send_mock):
        # Must not raise — a bus outage can never block fusion/codegen.
        await _send_beta_production_result(
            settings=object(),
            mission_id="m2",
            specialist_agent_id="AGENT-20-C",
            pod_manager_agent_id="AGENT-18-PODB-MGR",
            logicnode_id="ln-m2-fused",
            confidence_score=0.5,
            source_language="c",
        )
    send_mock.assert_called_once()


@pytest.mark.asyncio
async def test_ensure_workspace_dependencies_provisioned_wires_manifest(tmp_path: Path) -> None:
    ws_dir = tmp_path / "workspaces" / "ws-123"
    ws_dir.mkdir(parents=True)
    fake_ws = MagicMock(workspace_id="ws-123", workspace_dir=ws_dir)
    fake_manifest = {
        "schema_version": "provisioning_manifest.v1",
        "dep_cache_dir": "/dep-cache/mission-1",
        "provisioned_packages": ["flask"],
    }
    metadata: dict[str, object] = {"workspace": {"workspace_id": "ws-123"}}
    generated_output: dict[str, object] = {"filename": "app.py", "dependencies": ["flask"]}
    td_manifest: dict[str, object] = {"base_image": "python:3.11-slim"}

    with (
        patch("orchestrator.workspace.workspace_from_mission_metadata", return_value=fake_ws),
        patch(
            "orchestrator.dependency_provisioner.request_workspace_provisioning",
            return_value=fake_manifest,
        ) as prov_mock,
    ):
        result = await phases_runtime._ensure_workspace_dependencies_provisioned(
            metadata=metadata,
            generated_output=generated_output,
            manifest=td_manifest,
            mission_id="mission-1",
            target_language="python",
            settings=object(),
        )

    assert result == fake_manifest
    prov_mock.assert_called_once()
    assert prov_mock.call_args.args[0] == ws_dir
    assert metadata["dependency_provisioning"] == fake_manifest
    assert td_manifest["provisioning_manifest"] == fake_manifest
    assert generated_output["provisioning_manifest"] == fake_manifest

