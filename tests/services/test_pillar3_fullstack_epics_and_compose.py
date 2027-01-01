"""Comprehensive unit and integration tests for Pillar 3 (Full-Stack Epics & Declarative Compose)."""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock, create_autospec

import httpx
import pytest
import yaml
from api_gateway.routers.epics import build_epics_router
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway_contract import forwarding_to
from orchestrator import (
    epic_contracts,
    epic_orchestrator,
    sandbox_compose,
    sandbox_exec,
    sandbox_runner,
    sandbox_validators,
    storage,
    storage_epics,
    storage_missions,
    storage_projects,
)
from orchestrator.auth import AuthContext
from orchestrator.mission_flow import resolve_specialist_agent_id
from orchestrator.models import MissionRecord, MissionState
from orchestrator.project_identity import normalize_project_id
from orchestrator.routes import epics as epics_routes
from orchestrator.routes._deps import INTERNAL_AUTH, MUTATION_AUTH, READ_AUTH
from orchestrator.settings import Settings
from orchestrator.workspace import workspace_from_mission_metadata

REPO_ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------------------
# 1. Mutant-killing tests for sandbox_validators (/workspace:ro + /deps:ro)
# ---------------------------------------------------------------------------


def test_extract_workspace_ro_source_accepts_workspace_and_deps_ro_only() -> None:
    assert (
        sandbox_validators._extract_workspace_ro_source("api", "/var/tmp/ws:/workspace:ro")
        == "/var/tmp/ws"
    )
    assert (
        sandbox_validators._extract_workspace_ro_source("api", "/var/tmp/deps:/deps:ro")
        == "/var/tmp/deps"
    )
    assert (
        sandbox_validators._extract_workspace_ro_source(
            "api",
            {"type": "bind", "source": "/var/tmp/ws", "target": "/workspace", "read_only": True},
        )
        == "/var/tmp/ws"
    )
    assert (
        sandbox_validators._extract_workspace_ro_source(
            "api",
            {"source": "/var/tmp/deps", "target": "/deps", "read_only": True},
        )
        == "/var/tmp/deps"
    )

    for bad_vol in (
        "/var/tmp/ws:/workspace:rw",
        "/var/tmp/deps:/deps:rw",
        "/var/tmp/ws:/workspace",
        "/var/tmp/other:/other:ro",
        {"type": "volume", "source": "named", "target": "/workspace", "read_only": True},
        {"type": "bind", "source": "/var/tmp/ws", "target": "/workspace", "read_only": False},
        {"type": "bind", "source": "/var/tmp/deps", "target": "/deps"},
        {"type": "bind", "source": "/var/tmp/ws", "target": "/other", "read_only": True},
    ):
        with pytest.raises(ValueError, match="forbids"):
            sandbox_validators._extract_workspace_ro_source("api", bad_vol)


# ---------------------------------------------------------------------------
# 2. Declarative SandboxComposeSpec + Local/Remote + sandbox-runner endpoint
# ---------------------------------------------------------------------------


def test_render_hardened_compose_manifest_passes_rqca_validator(tmp_path: Path) -> None:
    ws = tmp_path / "epic_ws"
    (ws / "backend").mkdir(parents=True)
    (ws / "frontend").mkdir(parents=True)

    spec = sandbox_compose.SandboxComposeSpec(
        workspace_dir=ws,
        services=(
            sandbox_compose.ComposeServiceSpec(
                name="api",
                base_image="thefactory/sandbox-test-python:1",
                command="python3 -m http.server 8000",
                subpath="backend",
                deps_dir="/var/tmp/pydeps",
                env_vars={"PORT": "8000", "BAD-KEY!": "dropped"},
            ),
            sandbox_compose.ComposeServiceSpec(
                name="e2e",
                base_image="thefactory/sandbox-browser:1",
                command="pytest -q",
                subpath="frontend",
            ),
        ),
        runner_service="e2e",
        timeout_seconds=30,
        memory_mb=256,
    )
    manifest = sandbox_compose.render_hardened_compose_manifest(
        spec,
        run_token="tok123",
        daemon_workspace_fn=lambda p: f"/var/tmp/sbx/{Path(p).name}",
        daemon_deps_fn=lambda d: str(d),
        seccomp_profile="",
    )
    assert manifest["networks"]["epic_internal"]["internal"] is True
    api_svc = manifest["services"]["api"]
    assert api_svc["memswap_limit"] == api_svc["mem_limit"]
    assert "mem_swap_limit" not in api_svc
    assert api_svc["environment"] == {"PORT": "8000"}
    assert "/var/tmp/pydeps:/deps:ro" in api_svc["volumes"]

    compose_yaml = tmp_path / "rendered-compose.yaml"
    compose_yaml.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
    sandbox_validators._validate_rqca_compose_file(compose_yaml)


def test_render_and_run_compose_propagates_validated_runtime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = tmp_path / "rt_ws"
    ws.mkdir()
    spec = sandbox_compose.SandboxComposeSpec(
        workspace_dir=ws,
        services=(
            sandbox_compose.ComposeServiceSpec(
                name="api",
                base_image="thefactory/sandbox-test-python:1",
                command="true",
            ),
        ),
        runner_service="api",
    )

    manifest_default = sandbox_compose.render_hardened_compose_manifest(
        spec,
        run_token="tokrt1",
        daemon_workspace_fn=lambda _p: "/var/tmp/ws",
        daemon_deps_fn=str,
        runtime="",
        seccomp_profile="",
    )
    assert "runtime" not in manifest_default["services"]["api"]

    manifest_gvisor = sandbox_compose.render_hardened_compose_manifest(
        spec,
        run_token="tokrt2",
        daemon_workspace_fn=lambda _p: "/var/tmp/ws",
        daemon_deps_fn=str,
        runtime="runsc",
        seccomp_profile="",
    )
    assert manifest_gvisor["services"]["api"]["runtime"] == "runsc"

    with pytest.raises(ValueError, match="Disallowed sandbox runtime"):
        sandbox_compose.render_hardened_compose_manifest(
            spec,
            run_token="tokrt3",
            daemon_workspace_fn=lambda _p: "/var/tmp/ws",
            daemon_deps_fn=str,
            runtime="runc --privileged",
            seccomp_profile="",
        )

    monkeypatch.setenv("SANDBOX_EXECUTOR_URL", "http://sandbox-runner:8090")
    captured_payload: dict[str, Any] = {}

    class FakeClient:
        async def post(self, url: str, *, json: dict[str, Any], **_kwargs: Any) -> httpx.Response:
            captured_payload.update(json)
            return httpx.Response(
                200,
                json={"exit_code": 0, "stdout": "ok", "stderr": ""},
                request=httpx.Request("POST", url),
            )

    monkeypatch.setattr(sandbox_exec, "_get_sandbox_http_client", lambda: FakeClient())
    res = asyncio.run(sandbox_compose.run_compose_spec_in_sandbox(spec, runtime="kata"))
    assert res.succeeded is True
    assert captured_payload["runtime"] == "kata"


def test_render_hardened_compose_manifest_rejects_invalid_specs(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="1..6 services"):
        sandbox_compose.render_hardened_compose_manifest(
            sandbox_compose.SandboxComposeSpec(
                workspace_dir=tmp_path, services=(), runner_service="a"
            ),
            run_token="t1",
            daemon_workspace_fn=str,
            daemon_deps_fn=str,
            seccomp_profile="",
        )

    dup_svc = sandbox_compose.ComposeServiceSpec(
        name="dup", base_image="thefactory/sandbox-test-python:1", command="true"
    )
    with pytest.raises(ValueError, match="Duplicate"):
        sandbox_compose.render_hardened_compose_manifest(
            sandbox_compose.SandboxComposeSpec(
                workspace_dir=tmp_path, services=(dup_svc, dup_svc), runner_service="dup"
            ),
            run_token="t1",
            daemon_workspace_fn=str,
            daemon_deps_fn=str,
            seccomp_profile="",
        )

    with pytest.raises(ValueError, match="not present in services"):
        sandbox_compose.render_hardened_compose_manifest(
            sandbox_compose.SandboxComposeSpec(
                workspace_dir=tmp_path, services=(dup_svc,), runner_service="missing"
            ),
            run_token="t1",
            daemon_workspace_fn=str,
            daemon_deps_fn=str,
            seccomp_profile="",
        )

    trav_svc = sandbox_compose.ComposeServiceSpec(
        name="api",
        base_image="thefactory/sandbox-test-python:1",
        command="true",
        subpath="../escape",
    )
    with pytest.raises(ValueError, match="traversal"):
        sandbox_compose.render_hardened_compose_manifest(
            sandbox_compose.SandboxComposeSpec(
                workspace_dir=tmp_path, services=(trav_svc,), runner_service="api"
            ),
            run_token="t1",
            daemon_workspace_fn=str,
            daemon_deps_fn=str,
            seccomp_profile="",
        )


def test_run_compose_spec_in_sandbox_local_and_remote(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert sandbox_exec.run_compose_spec_in_sandbox is sandbox_compose.run_compose_spec_in_sandbox
    ws = tmp_path / "ws"
    ws.mkdir()
    spec = sandbox_compose.SandboxComposeSpec(
        workspace_dir=ws,
        services=(
            sandbox_compose.ComposeServiceSpec(
                name="runner",
                base_image="thefactory/sandbox-test-python:1",
                command="echo ok",
            ),
        ),
        runner_service="runner",
    )

    # 1. Local execution path (SANDBOX_EXECUTOR_URL unset)
    monkeypatch.setenv("SANDBOX_EXECUTOR_URL", "")
    monkeypatch.setattr(sandbox_exec, "daemon_workspace_path", lambda _p: "/var/tmp/ws")
    calls: list[tuple[Any, ...]] = []

    async def fake_subproc(*args: Any, **_kwargs: Any) -> Any:
        calls.append(args)
        proc = MagicMock()
        proc.returncode = 0
        proc.communicate = AsyncMock(return_value=(b"ALL_E2E_OK\n", b""))
        proc.wait = AsyncMock(return_value=0)
        proc.kill = MagicMock()
        return proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_subproc)
    res_local = asyncio.run(sandbox_compose.run_compose_spec_in_sandbox(spec, seccomp_profile=""))
    assert res_local.succeeded is True
    assert "ALL_E2E_OK" in res_local.stdout
    assert any("up" in c for c in calls)
    assert any("down" in c for c in calls)

    # 2. Remote execution path via SANDBOX_EXECUTOR_URL
    monkeypatch.setenv("SANDBOX_EXECUTOR_URL", "http://sandbox-runner:8090")

    class FakeClient:
        def __init__(self, mode: str) -> None:
            self.mode = mode

        async def post(self, url: str, **_kwargs: Any) -> httpx.Response:
            req = httpx.Request("POST", url)
            if self.mode == "ok":
                return httpx.Response(
                    200,
                    json={
                        "exit_code": 0,
                        "stdout": "REMOTE_COMPOSE_OK",
                        "stderr": "",
                        "timed_out": False,
                        "timeout_seconds": 45,
                        "memory_limit_mb": 256,
                        "base_image": "compose",
                    },
                    request=req,
                )
            if self.mode == "503":
                return httpx.Response(503, text="busy", request=req)
            if self.mode == "bad_json":
                return httpx.Response(200, content=b"{bad", request=req)
            if self.mode == "non_dict":
                return httpx.Response(200, json=["not-an-object"], request=req)
            raise httpx.ConnectError("refused", request=req)

    for mode, expected_ok in (
        ("ok", True),
        ("503", False),
        ("bad_json", False),
        ("non_dict", False),
        ("err", False),
    ):
        monkeypatch.setattr(sandbox_exec, "_get_sandbox_http_client", lambda m=mode: FakeClient(m))
        res_rem = asyncio.run(sandbox_compose.run_compose_spec_in_sandbox(spec))
        assert res_rem.succeeded is expected_ok
        if not expected_ok:
            assert res_rem.infrastructure_error


def test_sandbox_runner_execute_compose_endpoint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws_root = tmp_path / "workspaces"
    job_dir = ws_root / "epic-1"
    job_dir.mkdir(parents=True)

    monkeypatch.setenv("SANDBOX_RUNNER_API_KEY", "secret-compose-token")
    monkeypatch.setenv("SANDBOX_WORKSPACE_ROOT", str(ws_root))
    monkeypatch.setenv("SANDBOX_SECCOMP_ENABLED", "false")
    monkeypatch.setenv("ENVIRONMENT", "development")

    from orchestrator import sandbox_runner_compose

    captured_kwargs: list[dict[str, Any]] = []

    async def fake_run_compose(spec: Any, **kwargs: Any) -> sandbox_exec.SandboxResult:
        captured_kwargs.append(dict(kwargs))
        return sandbox_exec.SandboxResult(
            exit_code=0,
            stdout=f"RAN:{spec.runner_service}",
            stderr="",
            timed_out=False,
            timeout_seconds=spec.timeout_seconds,
            memory_limit_mb=spec.memory_mb,
            base_image="compose",
        )

    monkeypatch.setattr(sandbox_runner_compose, "run_compose_spec_in_sandbox", fake_run_compose)

    client = TestClient(sandbox_runner.app)
    body = {
        "workspace_dir": str(job_dir),
        "runner_service": "tester",
        "docker_bin": "/usr/bin/docker",
        "runtime": "runsc",
        "services": [
            {
                "name": "tester",
                "base_image": "thefactory/sandbox-test-python:1",
                "command": "pytest",
            }
        ],
    }

    # Missing auth -> 401
    r_unauth = client.post("/internal/sandbox/execute-compose", json=body)
    assert r_unauth.status_code == 401

    # Disallowed image -> 400
    bad_body = {
        **body,
        "services": [{"name": "tester", "base_image": "evil/rootkit:1", "command": "sh"}],
    }
    r_bad = client.post(
        "/internal/sandbox/execute-compose",
        json=bad_body,
        headers={"Authorization": "Bearer secret-compose-token"},
    )
    assert r_bad.status_code == 400

    # Valid call -> 200
    r_ok = client.post(
        "/internal/sandbox/execute-compose",
        json=body,
        headers={
            "Authorization": "Bearer secret-compose-token",
            "traceparent": "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01",
        },
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["stdout"] == "RAN:tester"
    assert captured_kwargs[-1]["runtime"] == "runsc"

    # Semaphore saturation -> 503
    saturated_sem = asyncio.Semaphore(0)
    monkeypatch.setattr(sandbox_runner, "_get_execution_semaphore", lambda: saturated_sem)
    monkeypatch.setattr(sandbox_runner, "_semaphore_acquire_timeout_seconds", lambda: 0.01)
    r_503 = client.post(
        "/internal/sandbox/execute-compose",
        json=body,
        headers={"Authorization": "Bearer secret-compose-token"},
    )
    assert r_503.status_code == 503


# ---------------------------------------------------------------------------
# 3. Epic Contracts, Storage Epics, Epic Orchestrator & FastAPI Routes
# ---------------------------------------------------------------------------


def test_epic_contracts_validation_materialization_and_ownership() -> None:
    with pytest.raises(ValueError, match="contracts/"):
        epic_contracts.normalize_component_subpath("contracts/sub", "api")

    with pytest.raises(ValueError, match="overlapping subpaths"):
        epic_contracts.validate_disjoint_subpaths({"a": "services", "b": "services/api"})

    contract = epic_contracts.draft_epic_interface_contract(
        project_id="proj-epic",
        title="Orders Platform",
        prompt="Build orders service and React UI",
        components=[
            {"component_id": "api", "target_language": "python", "subpath": "backend"},
            {
                "component_id": "web",
                "target_language": "typescript",
                "subpath": "frontend",
                "depends_on": ["api"],
            },
        ],
        api_endpoints=[
            {
                "method": "GET",
                "path": "/api/items",
                "response_fields": {"id": "string", "count": "integer"},
            },
            {
                "method": "POST",
                "path": "/api/items",
                "request_fields": {"title": "string"},
                "response_fields": {"id": "string", "active": "boolean"},
            },
        ],
        sql_migrations=[
            {
                "version": "001_orders",
                "up_sql": "CREATE TABLE IF NOT EXISTS orders (id TEXT PRIMARY KEY);",
                "down_sql": "DROP TABLE IF EXISTS orders;",
            }
        ],
    )
    assert contract["openapi_spec"]["openapi"] == "3.1.0"
    assert len(contract["contract_digest"]) == 64

    frozen = epic_contracts.materialize_frozen_contract_files(contract)
    assert set(frozen.keys()) == {
        "contracts/openapi.json",
        "contracts/schema.sql",
        "contracts/types.d.ts",
        "contracts/schemas.py",
    }

    consumers = epic_contracts.extract_ui_api_consumers_from_files(
        {
            "frontend/App.tsx": "async function load(){ await fetch('/api/items'); await fetch('/api/items', { method: 'POST' }); }"
        },
        component_id="web",
        fallback_consumers=contract["ui_consumers"],
    )
    assert {(c["method"], c["path"]) for c in consumers} == {
        ("GET", "/api/items"),
        ("POST", "/api/items"),
    }

    ok_own = epic_contracts.verify_disjoint_component_ownership(
        subpath="backend", modified_paths=["backend/app.py", "backend/db.py"]
    )
    assert ok_own["passed"] is True

    bad_own = epic_contracts.verify_disjoint_component_ownership(
        subpath="backend",
        modified_paths=["backend/app.py", "contracts/openapi.json", "frontend/index.ts"],
    )
    assert bad_own["passed"] is False
    assert len(bad_own["violations"]) == 2


def test_storage_epics_crud_and_v019_migration_schema(monkeypatch: pytest.MonkeyPatch) -> None:
    v019 = REPO_ROOT / "services/orchestrator/orchestrator/migrations/V019_project_epics_reviews_and_workflows.sql"
    sql_text = v019.read_text(encoding="utf-8")
    for tbl in ("project_epics", "project_epic_components", "mission_review_batches", "project_workflow_recordings"):
        assert f"CREATE TABLE IF NOT EXISTS {tbl}" in sql_text

    now = datetime.now(UTC)
    fake_rows: dict[str, Any] = {
        "epic": ("epic-1", "proj-1", "Epic One", "DRAFT_RFC", True, False, 5.0, "digest123",
                 {"schema_version": "epic_interface_contract.v1"}, {}, {}, {}, {}, now, now),
        "comp": ("epic-1", "api", "API", "python", "backend", [], 0.4, 0.5, "digest123",
                 None, "m-1", "sow-1", "queued", True, {}, now),
        "batch": ("revbatch-1", "m-1", "fp-old", "fp-new", "dig-old", "dig-new", "applied",
                  [], [], {"qc_verdict": "PASS"}, "operator", now),
        "wf": ("rec-1", "proj-1", "m-1", "Smoke", "fixture", {"recording_id": "rec-1"},
               "test('Smoke', ...)", {}, 30, False, now, now),
    }

    class FakeCursor:
        def __init__(self) -> None:
            self.last_sql = ""

        def __enter__(self) -> FakeCursor:
            return self

        def __exit__(self, *_: Any) -> None:
            return None

        def execute(self, sql: str, _params: Any = None) -> None:
            self.last_sql = sql

        def fetchone(self) -> Any:
            if "project_epics" in self.last_sql:
                return fake_rows["epic"]
            if "project_epic_components" in self.last_sql:
                return fake_rows["comp"]
            if "mission_review_batches" in self.last_sql:
                return fake_rows["batch"]
            if "project_workflow_recordings" in self.last_sql:
                return fake_rows["wf"]
            return ("proj-1",)

        def fetchall(self) -> list[Any]:
            row = self.fetchone()
            return [row] if row else []

    class FakeConn:
        @contextmanager
        def transaction(self) -> Any:
            yield

        def cursor(self) -> FakeCursor:
            return FakeCursor()

    @contextmanager
    def fake_get_conn() -> Any:
        yield FakeConn()

    monkeypatch.setattr(storage_epics, "get_connection", fake_get_conn)
    monkeypatch.setattr(storage_epics, "_ensure_project_row", lambda *_a, **_k: None)
    dummy_settings = cast(Settings, SimpleNamespace())

    ep = storage_epics.upsert_project_epic(dummy_settings, project_id="proj-1", title="Epic One")
    assert ep["epic_id"] == "epic-1"
    comp = storage_epics.upsert_epic_component(
        dummy_settings,
        epic_id="epic-1",
        component_id="api",
        title="API",
        target_language="python",
        subpath="backend",
    )
    assert comp["component_id"] == "api"
    fetched_ep = storage_epics.fetch_project_epic(dummy_settings, "proj-1", "epic-1")
    assert fetched_ep is not None and len(fetched_ep["components"]) == 1
    assert len(storage_epics.list_project_epics(dummy_settings, "proj-1")) == 1

    b = storage_epics.insert_mission_review_batch(
        dummy_settings,
        mission_id="m-1",
        base_revision_fingerprint="fp-old",
        new_revision_fingerprint="fp-new",
        old_artifact_digest="dig-old",
        new_artifact_digest="dig-new",
    )
    assert b["review_batch_id"] == "revbatch-1"
    assert len(storage_epics.list_mission_review_batches(dummy_settings, "m-1")) == 1

    wf = storage_epics.upsert_workflow_recording(
        dummy_settings,
        project_id="proj-1",
        recording={"recording_id": "rec-1", "workflow_name": "Smoke"},
        compiled_spec_text="test('Smoke', ...)",
        mission_id="m-1",
    )
    assert wf["recording_id"] == "rec-1"
    assert storage_epics.fetch_workflow_recording(dummy_settings, "proj-1", "rec-1") is not None
    assert (
        len(storage_epics.list_workflow_recordings(dummy_settings, "proj-1", mission_id="m-1")) == 1
    )


def _install_inmemory_epic_stores(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> dict[str, Any]:
    monkeypatch.setenv("SANDBOX_WORKSPACE_ROOT", str(tmp_path / "workspaces"))
    monkeypatch.setenv("WORKSPACE_ROOT", str(tmp_path / "workspaces"))
    epics_db: dict[str, dict[str, Any]] = {}
    comps_db: dict[tuple[str, str], dict[str, Any]] = {}
    decisions_db: list[dict[str, Any]] = []
    missions_db: dict[str, MissionRecord] = {}

    def fake_upsert_epic(_s: Any, **kw: Any) -> dict[str, Any]:
        eid = kw["epic_id"]
        pid = normalize_project_id(kw["project_id"])
        existing = epics_db.get(eid, {})
        rec = {
            **existing,
            "epic_id": eid,
            "project_id": pid,
            "title": kw["title"],
            "state": kw.get("state", existing.get("state", "DRAFT_RFC")),
            "require_human_rfc_approval": kw.get(
                "require_human_rfc_approval", existing.get("require_human_rfc_approval", True)
            ),
            "enable_designer_prototype": kw.get(
                "enable_designer_prototype", existing.get("enable_designer_prototype", False)
            ),
            "budget_cap_usd": kw.get("budget_cap_usd", existing.get("budget_cap_usd")),
            "contract_digest": kw.get("contract_digest") or existing.get("contract_digest"),
            "contract": kw.get("contract") or existing.get("contract") or {},
            "prototype": kw.get("prototype") or existing.get("prototype") or {},
            "component_plan": kw.get("component_plan") or existing.get("component_plan") or {},
            "integration_report": kw.get("integration_report")
            or existing.get("integration_report")
            or {},
            "metadata": {**(existing.get("metadata") or {}), **(kw.get("metadata") or {})},
        }
        epics_db[eid] = rec
        return rec

    def fake_upsert_comp(_s: Any, **kw: Any) -> dict[str, Any]:
        key = (kw["epic_id"], kw["component_id"])
        prev = comps_db.get(key, {})
        rec = {
            **prev,
            **kw,
            "child_mission_id": kw.get("child_mission_id") or prev.get("child_mission_id"),
            "sow_id": kw.get("sow_id") or prev.get("sow_id"),
            "unit_passed": bool(kw.get("unit_passed", prev.get("unit_passed", False))),
        }
        comps_db[key] = rec
        return rec

    def fake_list_comps(_s: Any, epic_id: str) -> list[dict[str, Any]]:
        return [v for (eid, _), v in sorted(comps_db.items()) if eid == epic_id]

    def fake_fetch_epic(_s: Any, project_id: str, epic_id: str) -> dict[str, Any] | None:
        pid = normalize_project_id(project_id)
        ep = epics_db.get(epic_id)
        if not ep or ep["project_id"] != pid:
            return None
        return {**ep, "components": fake_list_comps(None, epic_id)}

    def fake_list_epics(_s: Any, project_id: str, limit: int = 50) -> list[dict[str, Any]]:
        pid = normalize_project_id(project_id)
        return [
            {**e, "components": fake_list_comps(None, e["epic_id"])}
            for e in list(epics_db.values())[:limit]
            if e["project_id"] == pid
        ]

    monkeypatch.setattr(storage_epics, "upsert_project_epic", fake_upsert_epic)
    monkeypatch.setattr(storage_epics, "upsert_epic_component", fake_upsert_comp)
    monkeypatch.setattr(storage_epics, "list_epic_components", fake_list_comps)
    monkeypatch.setattr(storage_epics, "fetch_project_epic", fake_fetch_epic)
    monkeypatch.setattr(storage_epics, "list_project_epics", fake_list_epics)
    def fake_upsert_decision(_s: Any, **kw: Any) -> dict[str, Any]:
        decisions_db.append(kw)
        return kw

    monkeypatch.setattr(
        storage_projects,
        "upsert_project_decision",
        fake_upsert_decision,
    )
    monkeypatch.setattr(
        storage_projects, "list_project_decisions", lambda _s, _pid: list(decisions_db)
    )
    monkeypatch.setattr(
        epic_orchestrator,
        "save_approved_sow",
        lambda _s, _fc, **_kw: {"sow_id": f"sow-{len(missions_db) + 1}"},
    )
    monkeypatch.setattr(
        storage, "upsert_mission", lambda _s, rec, _idem=None: missions_db.__setitem__(rec.mission_id, rec)
    )
    monkeypatch.setattr(
        storage_missions,
        "persist_intake_mission",
        lambda _s, rec, _idem=None: missions_db.setdefault(rec.mission_id, rec) is rec,
    )
    monkeypatch.setattr(storage, "insert_mission_event", lambda *_a, **_k: None)
    monkeypatch.setattr(storage, "fetch_mission", lambda _s, mid: missions_db.get(mid))
    monkeypatch.setattr(
        epic_orchestrator,
        "record_audit_event",
        create_autospec(epic_orchestrator.record_audit_event, spec_set=False),
    )
    return {"epics": epics_db, "missions": missions_db}


def test_fullstack_epic_lifecycle_routes_and_gateway_proxy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stores = _install_inmemory_epic_stores(monkeypatch, tmp_path)
    import orchestrator.main as orch_main

    monkeypatch.setattr(
        orch_main,
        "_ensure_db_ready",
        create_autospec(orch_main._ensure_db_ready, spec_set=False),
    )

    app = FastAPI()
    app.state.settings = SimpleNamespace(
        auth_enabled=False,
        multi_department_epics_enabled=False,
        epic_compose_e2e_enabled=False,
        docker_bin="docker",
        workspace_root=str(tmp_path / "workspaces"),
    )

    def test_auth() -> AuthContext:
        return AuthContext(
            api_key="test", roles={"admin", "internal", "mutate", "read"}, operator_id="cto"
        )

    app.dependency_overrides[INTERNAL_AUTH] = test_auth
    app.dependency_overrides[MUTATION_AUTH] = test_auth
    app.dependency_overrides[READ_AUTH] = test_auth
    app.include_router(epics_routes.router)
    client = TestClient(app)

    create_payload = {
        "title": "Inventory Full-Stack Epic",
        "prompt": "Build Python items API and TypeScript dashboard",
        "require_human_rfc_approval": True,
        "enable_designer_prototype": True,
        "prototype_views": [{"view_id": "dashboard", "title": "Dashboard"}],
        "components": [
            {
                "component_id": "api",
                "title": "Python API",
                "target_language": "python",
                "subpath": "backend",
                "estimated_usd": 0.4,
            },
            {
                "component_id": "ui",
                "title": "React UI",
                "target_language": "typescript",
                "subpath": "frontend",
                "estimated_usd": 0.5,
            },
        ],
    }

    # Feature flag off -> 409
    assert client.post("/internal/projects/proj-1/epics", json=create_payload).status_code == 409

    # Enable Multi-Department Epics
    app.state.settings.multi_department_epics_enabled = True
    r_create = client.post("/internal/projects/proj-1/epics", json=create_payload)
    assert r_create.status_code == 201
    epic = r_create.json()
    epic_id = epic["epic_id"]
    assert epic["state"] == "AWAITING_RFC_APPROVAL"

    # List & Get
    assert len(client.get("/internal/projects/proj-1/epics").json()) == 1
    assert client.get(f"/internal/projects/proj-1/epics/{epic_id}").status_code == 200
    assert client.get("/internal/projects/proj-1/epics/missing").status_code == 404

    # Approve RFC -> advances to AWAITING_PROTOTYPE_SIGNOFF because prototype not signed off yet
    r_rfc = client.post(
        f"/internal/projects/proj-1/epics/{epic_id}/approve-rfc",
        json={"approved_by": "cto-user"},
    )
    assert r_rfc.status_code == 200
    assert r_rfc.json()["state"] == "AWAITING_PROTOTYPE_SIGNOFF"

    # Approve prototype view -> spawns 2 single-specialist Decision-D1 child missions!
    r_proto = client.post(
        f"/internal/projects/proj-1/epics/{epic_id}/prototype/review",
        json={"view_id": "dashboard", "decision": "approved", "reviewer": "cto-user"},
    )
    assert r_proto.status_code == 200
    spawned_epic = r_proto.json()
    assert spawned_epic["state"] == "IN_PROGRESS"
    assert len(stores["missions"]) == 2

    # Verify Decision D1 (single specialist per child mission) & write disjoint component files
    for comp in spawned_epic["components"]:
        child_mid = comp["child_mission_id"]
        assert child_mid is not None
        mrec = stores["missions"][child_mid]
        ws = workspace_from_mission_metadata(mrec.metadata, settings=app.state.settings)
        assert ws is not None
        assert "contracts/openapi.json" in [f["path"] for f in ws.list_files()]
        if comp["target_language"] == "python":
            assert mrec.metadata["assigned_specialist_agent_id"] == resolve_specialist_agent_id(
                "python"
            )
            ws.write_files({"backend/app.py": "def get_items(): return []\n"}, "impl api")
        else:
            assert mrec.metadata["assigned_specialist_agent_id"] == resolve_specialist_agent_id(
                "typescript"
            )
            ws.write_files(
                {"frontend/App.tsx": "export async function load(){ return fetch('/api/items'); }\n"},
                "impl ui",
            )
        mrec.state = MissionState.complete

    # The reserved amount is enforced on each child mission.
    for comp in spawned_epic["components"]:
        child = stores["missions"][comp["child_mission_id"]]
        assert child.metadata["spend_cap_usd"] == comp["reserved_usd"] > 0

    # Run AGENT-10-TESTER integration verification (both single-container and compose E2E modes)
    ok_sbx = sandbox_exec.SandboxResult(
        exit_code=0, stdout="OK", stderr="", timed_out=False,
        timeout_seconds=25, memory_limit_mb=256, base_image="thefactory/sandbox-test-python:1",
    )
    monkeypatch.setattr(
        epic_orchestrator,
        "run_in_sandbox",
        create_autospec(epic_orchestrator.run_in_sandbox, spec_set=False, return_value=ok_sbx),
    )
    r_ver = client.post(f"/internal/projects/proj-1/epics/{epic_id}/verify-integration")
    assert r_ver.status_code == 200
    assert r_ver.json()["state"] == "COMPLETE"
    assert r_ver.json()["integration_report"]["integration_passed"] is True

    app.state.settings.epic_compose_e2e_enabled = True
    cmp_sbx = sandbox_exec.SandboxResult(
        exit_code=0, stdout="COMPOSE_E2E_OK", stderr="", timed_out=False,
        timeout_seconds=45, memory_limit_mb=256, base_image="compose",
    )
    monkeypatch.setattr(
        epic_orchestrator,
        "run_compose_spec_in_sandbox",
        create_autospec(
            epic_orchestrator.run_compose_spec_in_sandbox, spec_set=False, return_value=cmp_sbx
        ),
    )
    r_ver_cmp = client.post(f"/internal/projects/proj-1/epics/{epic_id}/verify-integration")
    assert r_ver_cmp.status_code == 200
    assert r_ver_cmp.json()["integration_report"]["e2e_check"]["real_integration_verified"] is False

    # Contract amendment: stale digest -> 409; valid digest -> updates contract
    r_stale = client.post(
        f"/internal/projects/proj-1/epics/{epic_id}/amend-contract",
        json={"changed_component_id": "api", "base_contract_digest": "0" * 64,
              "proposed_endpoints": [{"method": "GET", "path": "/api/v2/items"}]},
    )
    assert r_stale.status_code == 409
    r_amend = client.post(
        f"/internal/projects/proj-1/epics/{epic_id}/amend-contract",
        json={"changed_component_id": "api", "base_contract_digest": spawned_epic["contract_digest"],
              "proposed_endpoints": [{"method": "GET", "path": "/api/v2/items"}]},
    )
    assert r_amend.status_code == 200
    assert r_amend.json()["contract_digest"] != spawned_epic["contract_digest"]

    # API Gateway proxy router verification
    import api_gateway.main as gw_main
    from api_gateway.routers import epics as gw_epics_mod

    async def fake_epics_proxy_get(_gw: Any, path: str, **_kw: Any) -> Any:
        return [] if path.endswith("/epics") else {"epic_id": epic_id}

    monkeypatch.setattr(gw_main, "_require_reader_access", lambda **_k: None)
    monkeypatch.setattr(gw_main, "_require_mutation_access", lambda **_k: None)
    monkeypatch.setattr(gw_epics_mod, "call_proxy_get_with_identity", fake_epics_proxy_get)
    monkeypatch.setattr(
        gw_epics_mod, "call_proxy_post_with_identity", forwarding_to(app, {"epic_id": epic_id})
    )

    gw_app = FastAPI()
    gw_app.include_router(build_epics_router())
    gw_client = TestClient(gw_app)
    assert gw_client.get("/v1/projects/proj-1/epics").status_code == 200
    assert gw_client.post("/v1/projects/proj-1/epics", json=create_payload).status_code == 201
    assert gw_client.get(f"/v1/projects/proj-1/epics/{epic_id}").status_code == 200
    assert gw_client.post(f"/v1/projects/proj-1/epics/{epic_id}/approve-rfc").status_code == 200
    assert gw_client.post(f"/v1/projects/proj-1/epics/{epic_id}/prototype/review",
                          json={"view_id": "dashboard", "decision": "approved"}).status_code == 200
    assert gw_client.post(f"/v1/projects/proj-1/epics/{epic_id}/amend-contract",
                          json={"changed_component_id": "api", "base_contract_digest": "0" * 64,
                                "proposed_endpoints": [{"method": "GET", "path": "/api/v2/items"}]}).status_code == 200
    assert gw_client.post(f"/v1/projects/proj-1/epics/{epic_id}/verify-integration").status_code == 200

    # Exercise non-RFC-gated creation, spawn_children=False approval, SQL migration error, & missing epic 404s
    ep2 = client.post(
        "/internal/projects/proj-1/epics",
        json={"title": "Auto-Pinned Epic", "prompt": "Build Go microservice",
              "require_human_rfc_approval": False, "enable_designer_prototype": False,
              "components": [{"component_id": "svc", "target_language": "go", "subpath": "svc"}]},
    ).json()
    assert ep2["state"] == "DRAFT_RFC"
    r_nos = client.post(f"/internal/projects/proj-1/epics/{ep2['epic_id']}/approve-rfc",
                        json={"approved_by": "cto", "spawn_children": False})
    assert r_nos.status_code == 200 and r_nos.json()["state"] == "IN_PROGRESS"
    assert epic_orchestrator._verify_sql_migrations_locally(
        [{"version": "001_bad", "up_sql": "SELEC BROKEN SYNTAX;", "down_sql": ""}]
    )["passed"] is False
    assert client.post("/internal/projects/proj-1/epics/missing/approve-rfc", json={"approved_by": "cto"}).status_code == 404
    assert client.post("/internal/projects/proj-1/epics/missing/verify-integration").status_code == 404

