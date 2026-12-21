"""Permanent regression test suite backed by the Sovereigns of the Arcane fixture (mission-61de505c)."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from orchestrator.dependency_provisioner import provision_workspace_dependencies
from orchestrator.file_tree import serialize_file_tree
from orchestrator.mission_flow_v2.phases_build import _earlier_slice_files_for_prompt
from orchestrator.rqca_agent import run_typescript_compile_check
from orchestrator.workspace import (
    MissionWorkspace,
    sync_generated_output_to_workspace,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
FIXTURE_DIR = REPO_ROOT / "tests" / "fixtures" / "sovereigns_61de505c"
MANIFEST_PATH = FIXTURE_DIR / "fixture_manifest.json"


def _load_fixture_files(*, include_placeholder: bool = True) -> dict[str, str]:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    placeholder = str(manifest.get("synthetic_placeholder_file") or "")
    files: dict[str, str] = {}
    for path in sorted(FIXTURE_DIR.rglob("*")):
        if not path.is_file() or path == MANIFEST_PATH:
            continue
        rel = path.relative_to(FIXTURE_DIR).as_posix()
        if not include_placeholder and placeholder and rel == placeholder:
            continue
        files[rel] = path.read_text(encoding="utf-8", errors="replace")
    return files


def test_fixture_manifest_and_file_inventory_are_intact() -> None:
    assert MANIFEST_PATH.is_file(), f"missing manifest: {MANIFEST_PATH}"
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    assert manifest["mission_id"] == "mission-61de505c-ba80-4448-b8f3-5e0b1474e5b1"
    assert manifest["planned_file_count"] == 58
    assert manifest["synthetic_placeholder_file"] == "generated.typescript"

    all_files = _load_fixture_files(include_placeholder=True)
    planned_files = _load_fixture_files(include_placeholder=False)
    assert len(planned_files) == 58
    assert len(all_files) == 59
    assert "generated.typescript" in all_files
    assert "package.json" in planned_files
    assert "tsconfig.json" in planned_files
    types_files = [p for p in planned_files if p.startswith("src/types/") and p.endswith(".ts")]
    assert len(types_files) >= 3
    assert not (FIXTURE_DIR / ".git").exists()


def test_earlier_slice_files_propagates_all_types_verbatim() -> None:
    planned_files = _load_fixture_files(include_placeholder=False)
    selected = _earlier_slice_files_for_prompt(planned_files, exclude=set())
    types_files = [p for p in planned_files if p.startswith("src/types/") and p.endswith(".ts")]
    assert types_files
    for rel in (*types_files, "package.json", "tsconfig.json"):
        assert rel in selected, f"missing contract/config file in prompt context: {rel}"
        assert selected[rel] == planned_files[rel], f"file was truncated or altered: {rel}"


def test_placeholder_purge_removes_synthetic_file_and_preserves_baseline(tmp_path: Path) -> None:
    all_files = _load_fixture_files(include_placeholder=True)
    planned_files = _load_fixture_files(include_placeholder=False)
    settings = SimpleNamespace(workspace_root=str(tmp_path))

    # Seed baseline with a legitimate customer file named generated.ts.
    ws = MissionWorkspace.create_from_files(
        {"generated.ts": "export const customerOwned = true;\n"},
        workspace_id="ws-sovereigns-regression",
        display_name="sovereigns-regression",
        settings=settings,
    )
    ws.branch("m-sovereigns-regression")
    metadata: dict = {
        "workspace": {
            "workspace_id": ws.workspace_id,
            "branch": ws.branch_name,
            "base_commit": ws.base_commit,
        }
    }
    sync_generated_output_to_workspace(
        "m-sovereigns-regression",
        metadata,
        {"files": [{"path": rel, "content": content} for rel, content in all_files.items()]},
        settings=settings,
    )
    assert not (ws.workspace_dir / "generated.typescript").exists()
    assert (ws.workspace_dir / "generated.ts").exists()
    for rel in planned_files:
        assert (ws.workspace_dir / rel).is_file(), f"planned file missing after sync: {rel}"


def test_dependency_provisioner_parses_fixture_package_json(tmp_path: Path) -> None:
    manifest = provision_workspace_dependencies(
        FIXTURE_DIR,
        mission_id="fixture-61de505c",
        workspace_id="ws-fixture-61de505c",
        language="typescript",
        dep_cache_root=tmp_path / "dep-cache",
        execute_fetch=False,
    )
    dep_names = {str(item.get("name") or "").lower() for item in (manifest.get("packages") or [])}
    for expected in ("phaser", "electron", "vite", "typescript"):
        assert expected in dep_names, f"expected {expected!r} in parsed packages: {sorted(dep_names)}"


def test_run_typescript_compile_check_returns_blocked_when_docker_unavailable() -> None:
    planned_files = _load_fixture_files(include_placeholder=False)
    bundle = serialize_file_tree(
        [{"path": rel, "content": content} for rel, content in planned_files.items()]
    )
    settings = SimpleNamespace(
        docker_bin="docker",
        sandbox_vendored_test_images_enabled=True,
        sandbox_test_image_node="thefactory/sandbox-test-node:1",
    )
    with patch("orchestrator.rqca_agent._check_docker_available", new=AsyncMock(return_value=False)):
        result = asyncio.run(
            run_typescript_compile_check(
                mission_id="fixture-61de505c-offline",
                generated_output={
                    "filename": "vite.config.ts",
                    "language": "typescript",
                    "generated_code": bundle,
                },
                language="typescript",
                settings=settings,
            )
        )
    assert result["status"] == "BLOCKED"
    assert result["reason"] == "docker_unavailable"


@pytest.mark.skipif(
    os.getenv("RUN_SANDBOX_FIXTURE_TESTS") != "1",
    reason="set RUN_SANDBOX_FIXTURE_TESTS=1 for Docker sandbox check",
)
def test_live_sandbox_typecheck_stubs_external_deps_and_counts_all_errors() -> None:
    from orchestrator.settings import load_settings  # noqa: PLC0415

    planned_files = _load_fixture_files(include_placeholder=False)
    bundle = serialize_file_tree(
        [{"path": rel, "content": content} for rel, content in planned_files.items()]
    )
    settings = load_settings()
    result = asyncio.run(
        run_typescript_compile_check(
            mission_id="fixture-61de505c-sandbox",
            generated_output={
                "filename": "vite.config.ts",
                "language": "typescript",
                "generated_code": bundle,
            },
            language="typescript",
            settings=settings,
        )
    )
    assert result["status"] == "FAIL"
    stubbed = set(result.get("external_deps_stubbed") or [])
    assert "phaser" in stubbed
    assert "electron" in stubbed

    full_diag = str(result.get("stdout") or "") + "\n" + str(result.get("stderr") or "")
    for pkg in ("phaser", "electron"):
        bad_lines = [
            line for line in full_diag.splitlines() if "TS2307" in line and pkg in line.lower()
        ]
        assert not bad_lines, f"unexpected TS2307 for stubbed dep {pkg}: {bad_lines[:5]}"

    error_count = int(result.get("diagnostic_error_count") or 0)
    by_file = dict(result.get("diagnostic_errors_by_file") or {})
    assert error_count >= 300
    assert sum(int(v) for v in by_file.values()) == error_count
