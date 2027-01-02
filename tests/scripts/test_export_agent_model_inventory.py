import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT / "scripts" / "export_agent_model_inventory.py"

spec = importlib.util.spec_from_file_location("export_agent_model_inventory", MODULE_PATH)
assert spec is not None and spec.loader is not None
inventory = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = inventory
spec.loader.exec_module(inventory)

_SECRET_TOKEN_RE = re.compile(
    r"(?:"
    r"sk-[A-Za-z0-9_-]{12,}"
    r"|AIza[0-9A-Za-z_-]{20,}"
    r"|ghp_[0-9A-Za-z]{20,}"
    r"|github_pat_[0-9A-Za-z_]{20,}"
    r"|AKIA[0-9A-Z]{16}"
    r"|xox[baprs]-[0-9A-Za-z-]{10,}"
    r"|-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"
    r")"
)
_SECRET_KEY_SUBSTRINGS = (
    "api_key",
    "apikey",
    "password",
    "secret",
    "access_token",
    "auth_token",
    "private_key",
    "bearer",
)


def _iter_keys(obj: object):
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield str(key).lower()
            yield from _iter_keys(value)
    elif isinstance(obj, list):
        for item in obj:
            yield from _iter_keys(item)


def test_build_inventory_classifies_preview_and_stable_routes(monkeypatch) -> None:
    monkeypatch.setattr(
        inventory,
        "build_agent_integrations_snapshot",
        lambda: {
            "agents": [
                {
                    "agent_id": "AGENT-01-PM",
                    "llm_recommendation": {
                        "provider": "openai",
                        "model": "gpt-5.5",
                    },
                },
                {
                    "agent_id": "AGENT-30-PODD-MGR",
                    "llm_recommendation": {
                        "provider": "some-vendor",
                        "model": "some-vendor-next-9.0-preview",
                        "fallback_provider": "openai",
                        "fallback_model": "gpt-5.5",
                    },
                },
            ]
        },
    )

    payload = inventory.build_inventory()
    assert payload["summary"]["total_agents"] == 2
    assert payload["summary"]["blocked_agent_count"] == 1
    assert payload["summary"]["lifecycle_counts"]["preview"] == 1


def test_export_script_standalone_without_pythonpath(tmp_path: Path) -> None:
    output_file = tmp_path / "agent_model_inventory.json"
    env = {k: v for k, v in os.environ.items() if k.upper() != "PYTHONPATH"}

    proc = subprocess.run(
        [sys.executable, str(MODULE_PATH), "--output-file", str(output_file)],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert proc.returncode == 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"
    assert output_file.is_file()

    raw_bytes = output_file.read_bytes()
    assert b"\r\n" not in raw_bytes
    raw = raw_bytes.decode("utf-8")
    payload = json.loads(raw)
    assert isinstance(payload, dict)

    summary = payload["summary"]
    agents = payload["agents"]
    assert summary["total_agents"] == 70
    assert len(agents) == 70
    assert summary["blocked_agent_count"] == 0
    assert summary["blocked_agents"] == []

    assert _SECRET_TOKEN_RE.search(raw) is None
    leaked_keys = [
        key for key in _iter_keys(payload) if any(tok in key for tok in _SECRET_KEY_SUBSTRINGS)
    ]
    assert leaked_keys == []
