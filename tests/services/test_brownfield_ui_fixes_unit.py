"""Regression tests for bugs found during 2026-12-11 live human-user UI testing."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

from orchestrator.equivalence_verifier import _check_language_content_signature
from orchestrator.llm_delegation.text import _pm_product_clarifying_questions
from orchestrator.mission_flow_v2.phases_build import _execute_sliced_specialist_codegen
from orchestrator.sliced_execution import generate_migration_notes
from orchestrator.workspace import MissionWorkspace


def test_workspace_bundle_skips_pycache_and_pyc(tmp_path: Path) -> None:
    ws = MissionWorkspace.create_from_files(
        {
            "app.py": b"def create_app():\n    return None\n",
            "__pycache__/app.cpython-313.pyc": b"pyc_binary_text_marker",
        },
        workspace_id="m-ws-pyc",
        root=tmp_path / "workspaces",
    )
    bundle = ws.build_source_bundle_excerpt()
    assert "## FILE app.py" in bundle
    assert "__pycache__" not in bundle
    assert ".pyc" not in bundle


def test_sliced_brownfield_codegen_preserves_full_workspace_bundle(
    tmp_path: Path, monkeypatch
) -> None:
    import orchestrator.mission_flow_v2.phases_build as phases_build

    src = tmp_path / "flask_app"
    src.mkdir()
    (src / "app.py").write_text("def create_app():\n    return 'v1'\n", encoding="utf-8")
    (src / "test_app.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    ws = MissionWorkspace.create_from_local(
        str(src),
        workspace_id="m-slice-full",
        root=tmp_path / "workspaces",
    )

    async def fake_generate_code_from_contract(**kwargs):
        slice_files = kwargs["mission_context"]["active_slice"]["files"]
        if slice_files == ["app.py"]:
            return {
                "filename": "app.py",
                "generated_code": "def create_app():\n    return 'v2'\n",
                "files": [{"path": "app.py", "content": "def create_app():\n    return 'v2'\n"}],
                "source": "llm",
            }
        return {
            "filename": "test_app.py",
            "generated_code": "## FILE test_app.py\ndef test_ok():\n    assert True\n",
            "files": [{"path": "test_app.py", "content": "def test_ok():\n    assert True\n"}],
            "source": "llm",
        }

    monkeypatch.setattr(
        phases_build._pkg(),
        "generate_code_from_contract",
        fake_generate_code_from_contract,
    )
    monkeypatch.setattr(
        phases_build._pkg().storage,
        "update_mission_metadata",
        lambda *a, **kw: {"mission_id": "m-slice-full"},
    )
    monkeypatch.setattr(
        phases_build._pkg().storage,
        "merge_mission_metadata_fields",
        lambda *a, **kw: {"mission_id": "m-slice-full"},
    )
    monkeypatch.setattr(phases_build, "ensure_mission_workspace", lambda *a, **kw: ws, raising=False)
    import orchestrator.workspace as ws_mod

    monkeypatch.setattr(ws_mod, "ensure_mission_workspace", lambda *a, **kw: ws)

    mission = SimpleNamespace(mission_id="m-slice-full", prompt="update", requested_target_language="python")
    metadata = {
        "mission_type": "FEATURE_ADD",
        "source_code": "## FILE app.py\n...",
        "workspace_id": ws.workspace_id,
        "workspace_path": str(ws.root),
        "slices": [
            {"id": "slice-1", "title": "Update app", "files": ["app.py"]},
            {"id": "slice-2", "title": "Update tests", "files": ["test_app.py"]},
        ],
    }

    output, stopped = asyncio.run(
        _execute_sliced_specialist_codegen(
            mission=mission,
            mission_id="m-slice-full",
            metadata=metadata,
            settings=SimpleNamespace(workspaces_root=str(tmp_path / "workspaces")),
            mission_contract={"title": "Flask update"},
            normalized_plan={},
            specialist_agent_id="AGENT-14-PYTHON",
            target_lang="python",
            port_source_logicnodes=None,
        )
    )
    assert stopped is False
    assert output is not None
    assert output["filename"] == "app.py"
    assert "## FILE app.py" in output["generated_code"]
    assert "## FILE test_app.py" in output["generated_code"]
    assert "return 'v2'" in output["generated_code"]
    assert output["file_count"] == 2


def test_pm_clarification_skips_ui_questions_for_headless_api_and_cli() -> None:
    flask_qs = _pm_product_clarifying_questions(
        prompt="Update app.py in Flask REST API with GET /items pagination and PATCH endpoint.",
        contract={"summary": "Flask orders backend", "functional_requirements": []},
        requested_target_language="python",
    )
    assert flask_qs == []

    cli_qs = _pm_product_clarifying_questions(
        prompt="Port Python JSONL event metrics aggregator CLI (app.py) to Go with --input flag.",
        contract={"summary": "CLI port to Go", "functional_requirements": []},
        requested_target_language="go",
    )
    assert cli_qs == []

    game_qs = _pm_product_clarifying_questions(
        prompt="Build an HTML5 browser game with a dashboard UI.",
        contract={"summary": "Browser arcade game", "functional_requirements": []},
        requested_target_language="javascript",
    )
    assert any("visual direction" in q.lower() for q in game_qs)


def test_generate_migration_notes_uses_actual_language_and_preservation() -> None:
    notes = generate_migration_notes(
        "m-c-1",
        {
            "mission_type": "DEBUG_REPAIR",
            "requested_target_language": "c",
            "generated_output": {"language": "c"},
            "runtime_qc_report": {
                "preservation": {"verdict": "PRESERVED", "regressions": [], "reason": "ok"}
            },
        },
    )
    assert "- **Target Language**: `c`" in notes
    assert "- **Preservation Verdict**: `PRESERVED`" in notes


def test_language_content_signature_ignores_untouched_py_files_in_go_port_bundle() -> None:
    mixed_port_bundle = (
        "## FILE app.py\n"
        "from __future__ import annotations\n"
        "import json\n"
        "def summarize(lines: list[str]) -> dict:\n"
        "    return {'ok': True}\n\n"
        "## FILE reference_go/main.go\n"
        "package main\n"
        "import \"fmt\"\n"
        "func main() { fmt.Println(\"ok\") }\n"
    )
    res = _check_language_content_signature(
        {"generated_code": mixed_port_bundle, "language": "go"},
        "go",
    )
    assert res["status"] == "pass"

    fake_go_in_python = (
        "## FILE main.py\n"
        "from __future__ import annotations\n"
        "import sys\n"
        "def run() -> int:\n"
        "    return 0\n"
    )
    bad = _check_language_content_signature(
        {"generated_code": fake_go_in_python, "language": "go"},
        "go",
    )
    assert bad["status"] == "fail"
