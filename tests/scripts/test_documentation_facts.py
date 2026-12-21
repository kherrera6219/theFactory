"""Use fixture sources so drift tests never import production code or read local keys."""

from pathlib import Path

import pytest

from scripts.validate_documentation_facts import validate


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    files = {
        "pyproject.toml": '[project]\nversion = "9.1.0"',
        "apps/mission-control/package.json": '{"version":"9.1.0"}',
        "README.md": "/badge/release-v9.1.0-blue\n/badge/agents-1%20roles-red",
        "services/orchestrator/orchestrator/agent_registry.py": (
            "raise AssertionError('never execute source')\n"
            'AGENT_REGISTRY: tuple = (AgentDefinition(agent_id="AGENT-01-PM"),)'
        ),
        "docs/engineering-drafts/ROLES.md": "| [AGENT-01-PM](#agent-01-pm) |",
        "services/protocol-bus-mcp/protocol_bus/mcp_server.py": 'ALLOWED_PROTOCOLS = ("gamma",)',
        "docs/PROTOCOL_ENVELOPES.md": "| **Gamma** |",
        "services/orchestrator/orchestrator/models.py": (
            'class MissionState:\n    queued = "QUEUED"\n    complete = "COMPLETE"'
        ),
        "services/orchestrator/orchestrator/mission_flow_v2/transitions.py": (
            'V2_EVENT_TO_PHASE = {"MISSION_QUEUED": MissionState.queued}\n'
            'V2_TRANSITIONS = ((MissionState.queued, MissionState.complete, "MISSION_COMPLETE"),)'
        ),
        "docs/MISSION_FLOW_V2.md": (
            "| 1 | `QUEUED` | `MISSION_QUEUED` |\n| 2 | `COMPLETE` | `MISSION_COMPLETE` |"
        ),
        ".env.example": "SERVICE_PORT=8100\n#DISABLED_PORT=8101",
        "deploy/docker-compose.yaml": "port: ${SERVICE_PORT:-8100}",
        "docs/engineering-drafts/ENVIRONMENT.md": "| `SERVICE_PORT` | E C | 8100 |",
        "knowledge/packs/phase-01/manifest.json": (
            '{"status":"draft","entries":[{"id":"P1-01","file":"guide.md"}]}'
        ),
        "knowledge/packs/phase-01/guide.md": "Guide",
        "docs/knowledge/README.md": (
            "1 playbooks across 1 draft packs\n"
            "| [manifest](../../knowledge/packs/phase-01/manifest.json) | 1 | draft |\n"
            "| P1-01 | [guide](../../knowledge/packs/phase-01/guide.md) |"
        ),
    }
    for path, content in files.items():
        file = tmp_path / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content, encoding="utf-8")
    return tmp_path


def test_values_come_from_source_without_loading_application(repo: Path) -> None:
    assert validate(repo) == []


@pytest.mark.parametrize(
    "path,old,new,diagnostic",
    [
        ("README.md", "v9.1.0", "v9.0.0", "release badge"),
        ("README.md", "agents-1", "agents-2", "agents badge"),
        ("apps/mission-control/package.json", "9.1.0", "9.0.0", "Mission Control version"),
        ("docs/engineering-drafts/ROLES.md", "AGENT-01-PM", "AGENT-02-CEO", "ROLES.md"),
        ("docs/PROTOCOL_ENVELOPES.md", "Gamma", "Alpha", "lanes"),
        ("docs/MISSION_FLOW_V2.md", "MISSION_COMPLETE", "MISSION_RUNNING", "event"),
        ("docs/engineering-drafts/ENVIRONMENT.md", "E C", "E", "C vs deploy"),
        ("docs/engineering-drafts/ENVIRONMENT.md", "E C", "C", "E vs .env"),
        ("docs/knowledge/README.md", "1 playbooks", "500 playbooks", "expected 1"),
        ("docs/knowledge/README.md", "| draft |", "| published |", "packs"),
        ("docs/knowledge/README.md", "guide.md", "wrong.md", "files"),
        ("knowledge/packs/phase-01/manifest.json", "guide.md", "missing.md", "missing.md"),
    ],
)
def test_drift_has_actionable_location(
    repo: Path, path: str, old: str, new: str, diagnostic: str
) -> None:
    target = repo / path
    target.write_text(target.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
    assert any(diagnostic in error for error in validate(repo))


def test_missing_sources_are_reported_together(repo: Path) -> None:
    (repo / "docs/PROTOCOL_ENVELOPES.md").unlink()
    (repo / "apps/mission-control/package.json").write_text("invalid", encoding="utf-8")
    assert len(validate(repo)) == 2
