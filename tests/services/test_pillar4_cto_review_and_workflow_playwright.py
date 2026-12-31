"""Comprehensive unit and integration tests for Pillar 4A (CTO Review) & Pillar 4B (Workflow Playwright)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import create_autospec

import pytest
from api_gateway.routers.mission_mutations import build_mission_mutations_router
from api_gateway.routers.workflows import build_workflows_router
from fastapi import FastAPI
from fastapi.testclient import TestClient
from orchestrator import (
    cto_review_repair,
    mission_flow_v2,
    sandbox_exec,
    storage,
    storage_epics,
    workflow_playwright,
)
from orchestrator.auth import AuthContext
from orchestrator.models import MissionRecord, MissionState, MissionType
from orchestrator.project_identity import normalize_project_id
from orchestrator.routes import missions_review
from orchestrator.routes import workflows as workflows_routes
from orchestrator.routes._deps import INTERNAL_AUTH, MUTATION_AUTH, READ_AUTH
from orchestrator.workspace import MissionWorkspace, workspace_from_mission_metadata

REPO_ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------------------
# 1. Pillar 4A — CTO Diff Hunks, Revision Fingerprint, and Surgical Repair
# ---------------------------------------------------------------------------


def test_compute_mission_revision_fingerprint_sha256_and_fnv_fallback() -> None:
    assert cto_review_repair.compute_mission_revision_fingerprint("m-1", None) == "m-1"

    fp_sha = cto_review_repair.compute_mission_revision_fingerprint(
        "m-1",
        {
            "artifact_id": "art-1",
            "artifact_type": "generated_code",
            "digest_sha256": "abcdef0123456789",
        },
    )
    assert fp_sha == "m-1:art-1:generated_code:abcdef0123456789"

    fp_fnv = cto_review_repair.compute_mission_revision_fingerprint(
        "m-1",
        {
            "artifact_id": "art-2",
            "artifact_type": "generated_code",
            "digest_sha256": "",
            "artifact_text": "print('hello')\n",
        },
    )
    assert fp_fnv.startswith("m-1:art-2:generated_code:")
    assert len(fp_fnv.split(":")[-1]) > 8


def test_build_diff_hunks_reverts_and_large_file_linear_fallback() -> None:
    assert cto_review_repair.build_diff_hunks("same\n", "same\n") == []

    base = "\n".join(f"line-{i}" for i in range(1, 16))
    edited_lines = base.splitlines()
    edited_lines[1] = "line-2-changed"
    edited_lines[13] = "line-14-changed"
    edited = "\n".join(edited_lines)

    hunks = cto_review_repair.build_diff_hunks(base, edited, context_lines=2)
    assert len(hunks) == 2

    reverted_first = cto_review_repair.apply_hunk_reverts_to_text(
        base, edited, {"hunk-1"}, context_lines=2
    )
    assert "line-2\n" in reverted_first
    assert "line-14-changed" in reverted_first
    assert cto_review_repair.apply_hunk_reverts_to_text(base, edited, set()) == edited
    assert cto_review_repair.apply_hunk_reverts_to_text(base, edited, {"hunk-999"}) == edited

    # > 1,400 combined lines exercises _linear_fallback_diff safely under O(N)
    big_old = "\n".join(f"row-{i}" for i in range(800))
    big_new = "\n".join(f"row-{i}" if i != 500 else "row-500-mod" for i in range(800))
    big_hunks = cto_review_repair.build_diff_hunks(big_old, big_new, context_lines=1)
    assert len(big_hunks) == 1


def test_format_review_directives_redacts_pii_and_wraps_untrusted_content() -> None:
    prompt_block, targets, tester_files = cto_review_repair._format_review_directives_for_prompt(
        [
            {
                "file_path": "src/auth.py",
                "start_line": 4,
                "end_line": 8,
                "mention_agent_id": "AGENT-05-SECURITY",
                "severity": "must_fix",
                "instruction": "Remove hardcoded email ops@acme.example.com and validate token.",
                "dom_context": {
                    "selector": "#login-btn",
                    "contrast_ratio": 2.9,
                    "computed_styles": {"color": "rgb(120,120,120)"},
                },
            },
            {
                "file_path": "tests/test_auth.py",
                "start_line": 1,
                "end_line": 5,
                "mention_agent_id": "AGENT-10-TESTER",
                "severity": "nit",
                "instruction": "Add boundary assertion for empty bearer header.",
            },
        ]
    )
    assert targets == ["src/auth.py", "tests/test_auth.py"]
    assert tester_files == {"tests/test_auth.py"}
    assert "AGENT-05-SECURITY" in prompt_block
    assert "ops@acme.example.com" not in prompt_block
    assert "<untrusted_external_content" in prompt_block
    assert "#login-btn" in prompt_block


def test_apply_cto_review_batch_and_routes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SANDBOX_WORKSPACE_ROOT", str(tmp_path / "workspaces"))
    monkeypatch.setenv("WORKSPACE_ROOT", str(tmp_path / "workspaces"))
    settings = SimpleNamespace(
        auth_enabled=False,
        mission_inline_diff_review_enabled=True,
        rqca_agent_enabled=True,
        rqca_enforcement_enabled=False,
        workspace_root=str(tmp_path / "workspaces"),
    )

    ws = MissionWorkspace.create_from_files(
        {
            "src/calc.py": "def add(a: int, b: int) -> int:\n    return a + b\n",
            "tests/test_calc.py": "from src.calc import add\ndef test_add():\n    assert add(1, 2) == 3\n",
        },
        display_name="m-rev-1",
        settings=settings,
    )
    ws.branch("m-rev-1")
    ws.write_files(
        {"src/calc.py": "def add(a: int, b: int) -> int:\n    return a + b + 999\n"},
        "buggy change",
    )

    initial_artifact = {
        "artifact_id": "art-100",
        "artifact_type": "generated_code",
        "digest_sha256": "1111222233334444",
        "artifact_text": "def add(a: int, b: int) -> int:\n    return a + b + 999\n",
    }
    artifacts_store: list[dict[str, Any]] = [initial_artifact]
    batches_store: list[dict[str, Any]] = []

    mission = MissionRecord(
        mission_id="m-rev-1",
        prompt="Implement deterministic adder",
        requested_target_language="python",
        mission_type=MissionType.build_new,
        state=MissionState.complete,
        created_at=datetime.now(UTC),
        metadata={
            "workspace": {
                "workspace_id": ws.workspace_id,
                "base_commit": ws.base_commit,
                "branch": ws.branch_name,
            },
            "feature_contract": {
                "title": "Adder",
                "deliverables": ["src/calc.py"],
                "acceptance_criteria": ["add(1, 2) returns 3"],
            },
            "generated_output": {
                "language": "python",
                "filename": "src/calc.py",
                "generated_code": "def add(a: int, b: int) -> int:\n    return a + b + 999\n",
            },
        },
    )
    missions_map = {"m-rev-1": mission}

    monkeypatch.setattr(storage, "fetch_mission", lambda _s, mid: missions_map.get(mid))
    monkeypatch.setattr(storage, "list_build_artifacts", lambda _s, _mid, _lim=25: list(artifacts_store))

    def fake_update_meta(_s: Any, mid: str, meta: dict[str, Any]) -> MissionRecord:
        missions_map[mid].metadata = meta
        new_dig = cto_review_repair.compute_artifact_digest(meta["generated_output"])
        artifacts_store[0] = {
            **artifacts_store[0],
            "digest_sha256": new_dig,
            "artifact_text": meta["generated_output"]["generated_code"],
        }
        return missions_map[mid]

    monkeypatch.setattr(storage, "update_mission_metadata", fake_update_meta)
    def fake_insert_batch(_s: Any, **kw: Any) -> dict[str, Any]:
        batches_store.append(kw)
        return kw

    monkeypatch.setattr(
        storage_epics,
        "insert_mission_review_batch",
        fake_insert_batch,
    )
    monkeypatch.setattr(
        storage_epics, "list_mission_review_batches", lambda _s, _mid, limit=30: batches_store[:limit]
    )
    monkeypatch.setattr(
        cto_review_repair,
        "record_audit_event",
        create_autospec(cto_review_repair.record_audit_event, spec_set=False),
    )
    monkeypatch.setattr(
        cto_review_repair.build_artifact_support, "mission_requires_build_artifact", lambda _m: False
    )
    monkeypatch.setattr(
        cto_review_repair,
        "run_runtime_qc",
        create_autospec(
            cto_review_repair.run_runtime_qc,
            spec_set=False,
            return_value={"verdict": "PASS", "exit_code": 0},
        ),
    )

    import orchestrator.main as orch_main

    monkeypatch.setattr(
        orch_main,
        "_ensure_db_ready",
        create_autospec(orch_main._ensure_db_ready, spec_set=False),
    )
    monkeypatch.setattr(
        orch_main,
        "_fetch_existing_mission",
        create_autospec(orch_main._fetch_existing_mission, spec_set=False, return_value=mission),
    )

    app = FastAPI()
    app.state.settings = settings

    def test_auth() -> AuthContext:
        return AuthContext(
            api_key="test", roles={"admin", "internal", "mutate", "read"}, operator_id="cto"
        )

    app.dependency_overrides[INTERNAL_AUTH] = test_auth
    app.dependency_overrides[MUTATION_AUTH] = test_auth
    app.dependency_overrides[READ_AUTH] = test_auth
    app.include_router(missions_review.router)
    client = TestClient(app)

    live_fp = cto_review_repair.compute_mission_revision_fingerprint("m-rev-1", initial_artifact)

    # Empty batch -> 400
    assert (
        client.post(
            "/missions/m-rev-1/apply-review-comments",
            json={"base_revision_fingerprint": live_fp},
        ).status_code
        == 400
    )

    # Stale revisionFingerprint -> 409 conflict
    assert (
        client.post(
            "/missions/m-rev-1/apply-review-comments",
            json={
                "base_revision_fingerprint": "m-rev-1:art-100:generated_code:stale0000",
                "hunk_reverts": [{"file_path": "src/calc.py", "hunk_id": "hunk-1"}],
            },
        ).status_code
        == 409
    )

    # 1) Pure hunk revert (0 LLM calls!) restores baseline in workspace and rotates fingerprint
    r_revert = client.post(
        "/missions/m-rev-1/apply-review-comments",
        json={
            "base_revision_fingerprint": live_fp,
            "hunk_reverts": [{"file_path": "src/calc.py", "hunk_id": "hunk-1"}],
        },
    )
    assert r_revert.status_code == 200
    rep1 = r_revert.json()["report"]
    assert rep1["reverted_hunk_count"] == 1
    assert rep1["qc_verdict"] == "PASS"
    assert rep1["new_revision_fingerprint"] != live_fp
    assert "999" not in ws.read_file("src/calc.py")
    assert isinstance(mission.metadata.get("security_compliance_report"), dict)

    # 2) Surgical @specialist + @AGENT-10-TESTER inline comment batch
    monkeypatch.setattr(
        mission_flow_v2,
        "generate_code_from_contract",
        create_autospec(
            mission_flow_v2.generate_code_from_contract,
            spec_set=False,
            return_value={
                "generated_code": (
                    "## FILE: src/calc.py\n"
                    "def add(a: int, b: int) -> int:\n    return int(a) + int(b)\n"
                    "## FILE: tests/test_calc.py\n"
                    "from src.calc import add\ndef test_add():\n    assert add(1, 2) == 3\n    assert add(0, 0) == 0\n"
                )
            },
        ),
    )
    r_cmt = client.post(
        "/missions/m-rev-1/apply-review-comments",
        json={
            "base_revision_fingerprint": rep1["new_revision_fingerprint"],
            "comments": [
                {
                    "file_path": "src/calc.py",
                    "start_line": 1,
                    "end_line": 2,
                    "mention_agent_id": "AGENT-12-PYTHON",
                    "severity": "must_fix",
                    "instruction": "Coerce inputs with int() before adding.",
                },
                {
                    "file_path": "tests/test_calc.py",
                    "start_line": 1,
                    "end_line": 3,
                    "mention_agent_id": "AGENT-10-TESTER",
                    "severity": "nit",
                    "instruction": "Add zero boundary assertion.",
                },
            ],
        },
    )
    assert r_cmt.status_code == 200
    assert "int(a)" in ws.read_file("src/calc.py")
    assert "add(0, 0)" in ws.read_file("tests/test_calc.py")
    assert len(client.get("/missions/m-rev-1/review-batches").json()) == 2

    # API Gateway proxy routes (including prompt-injection guard on review comments)
    import api_gateway.main as gw_main
    from api_gateway.routers import mission_mutations as gw_mut_mod

    monkeypatch.setattr(gw_main, "_require_reader_access", lambda **_k: None)
    monkeypatch.setattr(gw_main, "_require_mutation_access", lambda **_k: None)
    monkeypatch.setattr(
        gw_mut_mod,
        "call_proxy_post_with_identity",
        create_autospec(
            gw_mut_mod.call_proxy_post_with_identity,
            spec_set=False,
            return_value={"report": rep1},
        ),
    )
    monkeypatch.setattr(
        gw_mut_mod,
        "call_proxy_get_with_identity",
        create_autospec(gw_mut_mod.call_proxy_get_with_identity, spec_set=False, return_value=[]),
    )

    gw_app = FastAPI()
    gw_app.include_router(build_mission_mutations_router())
    gw_client = TestClient(gw_app)

    assert (
        gw_client.post(
            "/v1/missions/m-rev-1/apply-review-comments",
            json={
                "base_revision_fingerprint": live_fp,
                "comments": [{"file_path": "src/calc.py", "instruction": "Add type hints"}],
            },
        ).status_code
        == 200
    )
    assert gw_client.get("/v1/missions/m-rev-1/review-batches").status_code == 200


# ---------------------------------------------------------------------------
# 2. Pillar 4B — Workflow-to-Playwright Compiler, Sandbox Browser Replay & Routes
# ---------------------------------------------------------------------------


def test_browser_sandbox_workflow_replay_script_and_dockerfile_invariants() -> None:
    script_path = REPO_ROOT / "deploy" / "sandbox-images" / "browser" / "workflow-replay"
    dockerfile_path = REPO_ROOT / "deploy" / "sandbox-images" / "browser" / "Dockerfile"

    raw_bytes = script_path.read_bytes()
    assert b"\r" not in raw_bytes, "workflow-replay script inside Linux container must be pure LF"
    script_txt = raw_bytes.decode("utf-8")
    assert script_txt.startswith("#!/usr/bin/env node")
    assert "WORKFLOW_REPLAY_RESULT " in script_txt

    docker_txt = dockerfile_path.read_text(encoding="utf-8")
    assert "@sha256:" in docker_txt
    assert "COPY workflow-replay /opt/factory/workflow-replay" in docker_txt
    assert "chmod 0555" in docker_txt


def test_compile_workflow_to_playwright_and_stdout_parser() -> None:
    spec = workflow_playwright.compile_workflow_to_playwright(
        {
            "recording_id": "rec-99",
            "workflow_name": "Checkout Smoke",
            "backend_mode": "fixture",
            "steps": [
                {"action": "click", "target": {"testid": "open-cart"}},
                {
                    "action": "fill",
                    "value": "Widget",
                    "target": {"role": "textbox", "label": "Item Name"},
                },
                {
                    "action": "fill",
                    "value": "[OMITTED_AT_CAPTURE]",
                    "sensitive_omitted": True,
                    "target": {"label": "API Token"},
                },
                {"action": "select", "value": "express", "target": {"selector": "#shipping"}},
                {"action": "press_key", "key": "Enter", "target": {}},
                {
                    "action": "assert_text",
                    "expected_text": "Ready",
                    "target": {"selector": "#status"},
                },
                {"action": "assert_visible", "target": {"testid": "receipt"}},
            ],
            "expected_outcomes": {"ui_text_contains": "Thank you"},
        }
    )
    assert 'import { expect, test } from "@playwright/test";' in spec
    assert 'page.getByTestId("open-cart").click()' in spec
    assert 'page.getByRole("textbox", { name: "Item Name" })' in spec
    assert "process.env.TF_FIXTURE_SECRET" in spec
    assert '.selectOption("express")' in spec
    assert 'page.keyboard.press("Enter")' in spec
    assert '.toContainText("Ready")' in spec
    assert ".toBeVisible()" in spec
    assert '.toContainText("Thank you")' in spec

    parsed = workflow_playwright.parse_workflow_replay_stdout(
        "booting chromium\nWORKFLOW_REPLAY_RESULT "
        + json.dumps({"ui_text": "Thank you", "backend_mode": "fixture"})
    )
    assert parsed["ui_text"] == "Thank you"
    assert workflow_playwright.parse_workflow_replay_stdout("no marker here") == {}


def test_workflow_record_replay_selector_drift_commit_purge_and_routes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SANDBOX_WORKSPACE_ROOT", str(tmp_path / "workspaces"))
    monkeypatch.setenv("WORKSPACE_ROOT", str(tmp_path / "workspaces"))
    settings = SimpleNamespace(
        auth_enabled=False,
        preview_inspector_recorder_enabled=True,
        sandbox_browser_image="thefactory/sandbox-browser:1",
        docker_bin="docker",
        workspace_root=str(tmp_path / "workspaces"),
    )

    ws = MissionWorkspace.create_from_files(
        {
            "index.html": '<!doctype html><html><body><button id="go" aria-label="Submit">Submit</button></body></html>'
        },
        display_name="m-wf-1",
        settings=settings,
    )
    ws.branch("m-wf-1")

    mission = MissionRecord(
        mission_id="m-wf-1",
        prompt="Build checkout UI",
        requested_target_language="typescript",
        mission_type=MissionType.build_new,
        state=MissionState.complete,
        created_at=datetime.now(UTC),
        metadata={
            "project_id": "proj-wf",
            "workspace": {
                "workspace_id": ws.workspace_id,
                "base_commit": ws.base_commit,
                "branch": ws.branch_name,
            },
        },
    )

    wf_store: dict[str, dict[str, Any]] = {}

    def fake_upsert_wf(_s: Any, **kw: Any) -> dict[str, Any]:
        rec = kw["recording"]
        rid = rec["recording_id"]
        pid = normalize_project_id(kw["project_id"])
        prev = wf_store.get(rid, {})
        row = {
            "recording_id": rid,
            "project_id": pid,
            "mission_id": kw.get("mission_id") or prev.get("mission_id"),
            "workflow_name": rec.get("workflow_name", "workflow"),
            "backend_mode": rec.get("backend_mode", "fixture"),
            "recording": rec,
            "compiled_spec_text": kw.get("compiled_spec_text", prev.get("compiled_spec_text", "")),
            "last_replay": kw.get("last_replay") or prev.get("last_replay") or {},
            "retention_days": rec.get("retention_days", 30),
            "deleted": bool(rec.get("deleted", False)),
        }
        wf_store[rid] = row
        return row

    monkeypatch.setattr(storage_epics, "upsert_workflow_recording", fake_upsert_wf)
    monkeypatch.setattr(
        storage_epics,
        "fetch_workflow_recording",
        lambda _s, pid, rid: wf_store.get(rid)
        if wf_store.get(rid, {}).get("project_id") == normalize_project_id(pid)
        else None,
    )
    monkeypatch.setattr(
        storage_epics,
        "list_workflow_recordings",
        lambda _s, pid, mission_id=None, include_deleted=False, limit=50: [
            r
            for r in list(wf_store.values())[:limit]
            if r["project_id"] == normalize_project_id(pid)
            and (not mission_id or r["mission_id"] == mission_id)
            and (include_deleted or not r["deleted"])
        ],
    )
    monkeypatch.setattr(storage, "fetch_mission", lambda _s, mid: mission if mid == "m-wf-1" else None)
    def fake_update_wf_meta(_s: Any, _mid: str, meta: dict[str, Any]) -> MissionRecord:
        mission.metadata = meta
        return mission

    monkeypatch.setattr(storage, "update_mission_metadata", fake_update_wf_meta)
    monkeypatch.setattr(
        workflow_playwright,
        "record_audit_event",
        create_autospec(workflow_playwright.record_audit_event, spec_set=False),
    )

    import orchestrator.main as orch_main

    monkeypatch.setattr(
        orch_main,
        "_ensure_db_ready",
        create_autospec(orch_main._ensure_db_ready, spec_set=False),
    )

    app = FastAPI()
    app.state.settings = settings

    def test_auth() -> AuthContext:
        return AuthContext(
            api_key="test", roles={"admin", "internal", "mutate", "read"}, operator_id="cto"
        )

    app.dependency_overrides[INTERNAL_AUTH] = test_auth
    app.dependency_overrides[MUTATION_AUTH] = test_auth
    app.dependency_overrides[READ_AUTH] = test_auth
    app.include_router(workflows_routes.router)
    client = TestClient(app)

    base_payload = {
        "workflow_name": "Checkout Flow",
        "mission_id": "m-wf-1",
        "steps": [
            {
                "action": "click",
                "name": "submit_btn",
                "label": "Submit",
                "value": "contact alice@company.example.org",
                "target": {"role": "button", "label": "Submit", "selector": "#go", "tag": "button"},
            }
        ],
        "expected_outcomes": {"ui_text_contains": "Confirmed"},
        "consent_granted": False,
        "backend_mode": "fixture",
    }

    # 1. Without consent -> 403
    assert client.post("/internal/projects/proj-wf/workflows", json=base_payload).status_code == 403

    # 2. Dishonest real-integration claim under fixture mode -> 422
    assert (
        client.post(
            "/internal/projects/proj-wf/workflows",
            json={**base_payload, "consent_granted": True, "claimed_real_integration": True},
        ).status_code
        == 422
    )

    # 3. Valid consented recording scrubs PII and compiles Playwright spec
    r_save = client.post(
        "/internal/projects/proj-wf/workflows",
        json={**base_payload, "consent_granted": True},
    )
    assert r_save.status_code == 201
    saved = r_save.json()
    rid = saved["recording_id"]
    assert "alice@company.example.org" not in json.dumps(saved["recording"])
    assert 'test("Checkout Flow"' in saved["compiled_spec_text"]

    assert len(client.get("/internal/projects/proj-wf/workflows?mission_id=m-wf-1").json()) == 1
    assert client.get(f"/internal/projects/proj-wf/workflows/{rid}").status_code == 200

    # 4. Replay in sandbox-browser:1 with selector drift -> needs_remap_confirmation
    drift_stdout = "WORKFLOW_REPLAY_RESULT " + json.dumps(
        {
            "backend_mode": "fixture",
            "claimed_real_integration": False,
            "ui_text": "Confirmed",
            "stored_records": [],
            "available_controls": [{"role": "button", "label": "Renamed CTA", "selector": "#new"}],
        }
    )
    monkeypatch.setattr(
        workflow_playwright,
        "run_in_sandbox",
        create_autospec(
            sandbox_exec.run_in_sandbox,
            spec_set=False,
            return_value=sandbox_exec.SandboxResult(
                exit_code=0,
                stdout=drift_stdout,
                stderr="",
                timed_out=False,
                timeout_seconds=45,
                memory_limit_mb=512,
                base_image="thefactory/sandbox-browser:1",
            ),
        ),
    )
    r_drift = client.post(
        f"/internal/projects/proj-wf/workflows/{rid}/replay",
        json={"mission_id": "m-wf-1", "remap_confirmed": False},
    )
    assert r_drift.status_code == 200
    assert r_drift.json()["status"] == "needs_remap_confirmation"

    # 5. Replay with matching controls + commit_spec_to_workspace=True -> passes & writes .spec.ts!
    ok_stdout = "WORKFLOW_REPLAY_RESULT " + json.dumps(
        {
            "backend_mode": "fixture",
            "claimed_real_integration": False,
            "ui_text": "Confirmed",
            "stored_records": [],
            "available_controls": [
                {"name": "submit_btn", "role": "button", "label": "Submit", "selector": "#go"}
            ],
        }
    )
    monkeypatch.setattr(
        workflow_playwright,
        "run_in_sandbox",
        create_autospec(
            sandbox_exec.run_in_sandbox,
            spec_set=False,
            return_value=sandbox_exec.SandboxResult(
                exit_code=0,
                stdout=ok_stdout,
                stderr="",
                timed_out=False,
                timeout_seconds=45,
                memory_limit_mb=512,
                base_image="thefactory/sandbox-browser:1",
            ),
        ),
    )
    r_ok = client.post(
        f"/internal/projects/proj-wf/workflows/{rid}/replay",
        json={"mission_id": "m-wf-1", "commit_spec_to_workspace": True},
    )
    assert r_ok.status_code == 200
    body_ok = r_ok.json()
    assert body_ok["passed"] is True
    assert body_ok["committed_spec_path"] == "tests/e2e/checkout-flow.recorded.spec.ts"
    loaded_ws = workspace_from_mission_metadata(mission.metadata, settings=settings)
    assert loaded_ws is not None
    assert 'test("Checkout Flow"' in loaded_ws.read_file("tests/e2e/checkout-flow.recorded.spec.ts")

    # 6. Delete / purge recording -> clears steps and refuses replay
    r_del = client.delete(f"/internal/projects/proj-wf/workflows/{rid}")
    assert r_del.status_code == 200
    assert r_del.json()["deleted"] is True
    r_after_del = client.post(
        f"/internal/projects/proj-wf/workflows/{rid}/replay",
        json={"mission_id": "m-wf-1"},
    )
    assert r_after_del.json()["status"] == "deleted"

    # API Gateway proxy router verification
    import api_gateway.main as gw_main
    from api_gateway.routers import workflows as gw_wf_mod

    async def fake_wf_proxy_get(_gw: Any, path: str, **_kw: Any) -> Any:
        return [] if path.endswith("/workflows") else {"recording_id": rid}

    monkeypatch.setattr(gw_main, "_require_reader_access", lambda **_k: None)
    monkeypatch.setattr(gw_main, "_require_mutation_access", lambda **_k: None)
    monkeypatch.setattr(gw_wf_mod, "call_proxy_get_with_identity", fake_wf_proxy_get)
    monkeypatch.setattr(
        gw_wf_mod,
        "call_proxy_post_with_identity",
        create_autospec(
            gw_wf_mod.call_proxy_post_with_identity,
            spec_set=False,
            return_value={"recording_id": rid},
        ),
    )
    monkeypatch.setattr(
        gw_wf_mod,
        "proxy_delete_internal",
        create_autospec(
            gw_wf_mod.proxy_delete_internal, spec_set=False, return_value={"deleted": True}
        ),
    )

    gw_app = FastAPI()
    gw_app.include_router(build_workflows_router())
    gw_client = TestClient(gw_app)
    assert gw_client.get("/v1/projects/proj-wf/workflows?mission_id=m-wf-1").status_code == 200
    assert gw_client.post("/v1/projects/proj-wf/workflows", json=base_payload).status_code == 201
    assert gw_client.get(f"/v1/projects/proj-wf/workflows/{rid}").status_code == 200
    assert gw_client.post(f"/v1/projects/proj-wf/workflows/{rid}/replay").status_code == 200
    assert gw_client.delete(f"/v1/projects/proj-wf/workflows/{rid}").status_code == 200
