from __future__ import annotations

import asyncio
import logging
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services" / "orchestrator"))

from orchestrator import audit_events, auth, compliance_dsar, storage  # noqa: E402
from orchestrator.auth import (  # noqa: E402
    AuthContext,
    enforce_mission_tenant_access,
    require_roles,
)
from orchestrator.models import (  # noqa: E402
    MissionCreate,
    MissionRecord,
    MissionState,
    MissionStateUpdate,
)
from orchestrator.routes import missions as missions_facade  # noqa: E402
from orchestrator.routes import missions_crud, operations_projects  # noqa: E402
from orchestrator.settings import Settings, load_settings  # noqa: E402


def _make_settings(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "redis_url": "redis://localhost",
        "postgres_url": "postgresql://localhost",
        "intake_stream": "missions.intake",
        "state_stream": "missions.state",
        "max_stream_len": 1000,
        "consumer_group": "orchestrator",
        "consumer_name": "orchestrator-test",
        "auto_transition_enabled": True,
        "transition_step_seconds": 1.0,
        "intake_topic": "intake.feature_contract.created",
        "default_priority": "NORMAL",
        "producer_name": "orchestrator",
        "event_schema_path": Path("."),
        "topics_path": Path("."),
        "admin_api_key": "admin-key",
        "internal_service_api_key": "internal-key",
        "readonly_api_key": "read-key",
        "extra_api_keys": "worker-only=worker;auditor-key=compliance_auditor",
        "tenant_isolation_enabled": False,
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


def _make_mission(
    mission_id: str = "m-1",
    *,
    metadata: dict[str, object] | None = None,
    state: MissionState = MissionState.running,
) -> MissionRecord:
    return MissionRecord(
        mission_id=mission_id,
        prompt="build app",
        requested_target_language="python",
        metadata=metadata if metadata is not None else {"tenant_id": "tenant-a"},
        state=state,
        created_at=datetime.now(UTC),
    )


def _base_prod_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORCHESTRATOR_ADMIN_API_KEY", "admin-key-with-entropy-1234")
    monkeypatch.setenv("RQCA_ENFORCEMENT_ENABLED", "true")
    monkeypatch.setenv("LLM_SAFETY_BLOCK_ENABLED", "true")
    monkeypatch.setenv("OBJECT_STORAGE_ACCESS_KEY", "a-real-production-access-key")
    monkeypatch.setenv("OBJECT_STORAGE_SECRET_KEY", "a-real-production-secret")


# ---------------------------------------------------------------------------
# 1. AuthContext & identity header anti-spoofing
# ---------------------------------------------------------------------------


def test_auth_context_defaults_backward_compatible() -> None:
    ctx = AuthContext(api_key="k", roles={"read"})
    assert ctx.tenant_id is None
    assert ctx.operator_id is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "api_key,expected_role",
    [
        ("read-key", "read"),
        ("worker-only", "worker"),
        ("auditor-key", "compliance_auditor"),
    ],
)
async def test_identity_headers_ignored_for_untrusted_roles(
    api_key: str,
    expected_role: str,
) -> None:
    settings = _make_settings()
    dep = require_roles(settings, {expected_role})
    ctx = await dep(
        x_api_key=api_key,
        x_tenant_id="spoofed-tenant",
        x_operator_id="spoofed-op@example.com",
    )
    assert expected_role in ctx.roles
    assert ctx.tenant_id is None
    assert ctx.operator_id is None


@pytest.mark.asyncio
@pytest.mark.parametrize("api_key", ["admin-key", "internal-key"])
async def test_identity_headers_trusted_for_admin_and_internal(api_key: str) -> None:
    settings = _make_settings()
    dep = require_roles(settings, {"admin", "internal"})
    ctx = await dep(
        x_api_key=api_key,
        x_tenant_id="  tenant_01.prod-us  ",
        x_operator_id="  alice.smith@org:42-ops  ",
    )
    assert ctx.tenant_id == "tenant_01.prod-us"
    assert ctx.operator_id == "alice.smith@org:42-ops"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_tenant,bad_operator",
    [
        ("tenant/with/slash", "op with space"),
        ("a" * 65, "b" * 129),
        ("tenant;drop", "op<script>"),
        ("   ", ""),
        ("tenant@colon", "op/path"),
    ],
)
async def test_invalid_identity_headers_ignored(bad_tenant: str, bad_operator: str) -> None:
    settings = _make_settings()
    dep = require_roles(settings, {"admin"})
    ctx = await dep(
        x_api_key="admin-key",
        x_tenant_id=bad_tenant,
        x_operator_id=bad_operator,
    )
    assert ctx.tenant_id is None
    assert ctx.operator_id is None


# ---------------------------------------------------------------------------
# 2. enforce_mission_tenant_access
# ---------------------------------------------------------------------------


def test_enforce_mission_tenant_access_disabled_is_noop() -> None:
    settings = _make_settings(tenant_isolation_enabled=False)
    ctx = AuthContext(api_key="k", roles={"read"}, tenant_id="tenant-b")
    enforce_mission_tenant_access(settings, ctx, {"tenant_id": "tenant-a"})
    enforce_mission_tenant_access(settings, AuthContext(api_key="k", roles={"read"}), {"tenant_id": "tenant-a"})


def test_enforce_mission_tenant_access_enabled_cases() -> None:
    settings = _make_settings(tenant_isolation_enabled=True)

    # v3.0.0: missing/empty metadata or tenant_id fails closed for non-admins
    read_no_tenant = AuthContext(api_key="k", roles={"read"})
    scoped_internal = AuthContext(api_key="k", roles={"internal"}, tenant_id="tenant-a")
    for caller in (read_no_tenant, scoped_internal):
        for metadata in (None, {}, {"tenant_id": "   "}):
            with pytest.raises(HTTPException) as exc_untagged:
                enforce_mission_tenant_access(settings, caller, metadata)
            assert exc_untagged.value.status_code == 403
            assert "tenant_id is missing" in str(exc_untagged.value.detail)

    # Unscoped global admin may still access untagged missions
    global_admin = AuthContext(api_key="k", roles={"admin"}, tenant_id=None)
    for metadata in (None, {}, {"tenant_id": "   "}):
        enforce_mission_tenant_access(settings, global_admin, metadata)

    # Tenant-scoped admin is not exempt for untagged missions
    with pytest.raises(HTTPException):
        enforce_mission_tenant_access(
            settings, AuthContext(api_key="k", roles={"admin"}, tenant_id="tenant-b"), {}
        )

    # Same-tenant allow
    enforce_mission_tenant_access(
        settings,
        AuthContext(api_key="k", roles={"internal"}, tenant_id="tenant-a"),
        {"tenant_id": "tenant-a"},
    )

    # Admin without tenant_id -> cross-tenant allow
    enforce_mission_tenant_access(
        settings,
        AuthContext(api_key="k", roles={"admin"}, tenant_id=None),
        {"tenant_id": "tenant-a"},
    )

    # Scoped admin with mismatched tenant -> 403
    with pytest.raises(HTTPException) as exc_scoped_admin:
        enforce_mission_tenant_access(
            settings,
            AuthContext(api_key="k", roles={"admin"}, tenant_id="tenant-b"),
            {"tenant_id": "tenant-a"},
        )
    assert exc_scoped_admin.value.status_code == 403
    assert "cross-tenant" in str(exc_scoped_admin.value.detail)

    # Non-admin mismatched tenant -> 403
    with pytest.raises(HTTPException) as exc_mismatch:
        enforce_mission_tenant_access(
            settings,
            AuthContext(api_key="k", roles={"internal"}, tenant_id="tenant-b"),
            {"tenant_id": "tenant-a"},
        )
    assert exc_mismatch.value.status_code == 403

    # Non-admin missing tenant -> 403
    with pytest.raises(HTTPException) as exc_missing:
        enforce_mission_tenant_access(
            settings,
            AuthContext(api_key="k", roles={"read"}, tenant_id=None),
            {"tenant_id": "tenant-a"},
        )
    assert exc_missing.value.status_code == 403


# ---------------------------------------------------------------------------
# 3. settings.py strict prod agent service keys & tenant_isolation_enabled
# ---------------------------------------------------------------------------


def test_settings_tenant_isolation_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.delenv("TENANT_ISOLATION_ENABLED", raising=False)
    assert load_settings().tenant_isolation_enabled is False

    monkeypatch.setenv("TENANT_ISOLATION_ENABLED", "true")
    assert load_settings().tenant_isolation_enabled is True


def test_settings_production_fails_closed_without_strict_agent_key_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _base_prod_env(monkeypatch)
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv("ALLOW_SHARED_AGENT_KEY_IN_PROD", raising=False)

    monkeypatch.delenv("AGENT_SERVICE_KEY_MODE", raising=False)
    with pytest.raises(RuntimeError, match="AGENT_SERVICE_KEY_MODE=strict"):
        load_settings()

    monkeypatch.setenv("AGENT_SERVICE_KEY_MODE", "shared")
    with pytest.raises(RuntimeError, match="ALLOW_SHARED_AGENT_KEY_IN_PROD=true"):
        load_settings()


def test_settings_production_strict_and_break_glass(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _base_prod_env(monkeypatch)
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("AGENT_SERVICE_KEY_MODE", "strict")
    monkeypatch.delenv("ALLOW_SHARED_AGENT_KEY_IN_PROD", raising=False)
    assert load_settings().agent_service_key_mode == "strict"

    monkeypatch.setenv("AGENT_SERVICE_KEY_MODE", "shared")
    monkeypatch.setenv("ALLOW_SHARED_AGENT_KEY_IN_PROD", "true")
    with caplog.at_level(logging.WARNING, logger="orchestrator.settings"):
        settings = load_settings()
    assert settings.agent_service_key_mode == "shared"
    assert any("ALLOW_SHARED_AGENT_KEY_IN_PROD=true" in rec.message for rec in caplog.records)


# ---------------------------------------------------------------------------
# 4. operations_projects.py compliance auditor & internal RBAC
# ---------------------------------------------------------------------------


def _build_operations_app(settings: Settings) -> FastAPI:
    app = FastAPI()
    app.state.settings = settings
    app.include_router(operations_projects.router)
    app.dependency_overrides[operations_projects.ADMIN_AUTH] = require_roles(settings, {"admin"})
    app.dependency_overrides[operations_projects.COMPLIANCE_READ_AUTH] = require_roles(
        settings, {"admin", "compliance_auditor"}
    )
    app.dependency_overrides[operations_projects.COMPLIANCE_ERASE_AUTH] = require_roles(
        settings, {"admin"}
    )
    return app


def test_operations_projects_route_dependencies_wired_correctly() -> None:
    deps_by_path: dict[tuple[str, str], object] = {}
    for route in operations_projects.router.routes:
        if not hasattr(route, "dependant"):
            continue
        for method in getattr(route, "methods", set()):
            for dep in route.dependant.dependencies:
                if dep.call in {
                    operations_projects.ADMIN_AUTH,
                    operations_projects.COMPLIANCE_READ_AUTH,
                    operations_projects.COMPLIANCE_ERASE_AUTH,
                }:
                    deps_by_path[(method, route.path)] = dep.call

    assert deps_by_path[("GET", "/v1/audit/verify")] is operations_projects.COMPLIANCE_READ_AUTH
    assert deps_by_path[("GET", "/v1/compliance/dsar/export")] is operations_projects.COMPLIANCE_READ_AUTH
    assert deps_by_path[("DELETE", "/v1/compliance/missions/{mission_id}")] is operations_projects.COMPLIANCE_ERASE_AUTH
    assert deps_by_path[("POST", "/v1/maintenance/prune-audit")] is operations_projects.ADMIN_AUTH


def test_operations_projects_compliance_rbac_matrix(monkeypatch: pytest.MonkeyPatch) -> None:
    import orchestrator.main as orch_main

    monkeypatch.setattr(orch_main, "_ensure_db_ready", lambda _app: asyncio.sleep(0))
    monkeypatch.setattr(audit_events, "verify_audit_chain", lambda _s, pid: {"valid": True, "project_id": pid})
    monkeypatch.setattr(compliance_dsar, "export_subject_data", lambda _s, **kw: {"exported": True, **kw})
    monkeypatch.setattr(
        compliance_dsar, "erase_mission_data", lambda _s, mid, actor_id: {"erased": mid, "actor_id": actor_id}
    )
    monkeypatch.setattr(storage, "prune_audit_tables", lambda _s, _days: [{"table": "audit", "rows_deleted": 0}])
    monkeypatch.setattr(storage, "fetch_mission", lambda _s, _mid: None)

    client = TestClient(_build_operations_app(_make_settings()))

    # compliance_auditor: read audit/dsar allowed; erase & prune denied (403)
    assert client.get("/v1/audit/verify", headers={"x-api-key": "auditor-key"}).status_code == 200
    assert (
        client.get("/v1/compliance/dsar/export?subject_id=s1", headers={"x-api-key": "auditor-key"}).status_code
        == 200
    )
    assert (
        client.delete("/v1/compliance/missions/m-1", headers={"x-api-key": "auditor-key"}).status_code == 403
    )
    assert (
        client.post("/v1/maintenance/prune-audit", headers={"x-api-key": "auditor-key"}).status_code == 403
    )

    # internal (v3.0.0): compliance read, erase and prune all denied (403)
    assert client.get("/v1/audit/verify", headers={"x-api-key": "internal-key"}).status_code == 403
    assert (
        client.get("/v1/compliance/dsar/export?subject_id=s1", headers={"x-api-key": "internal-key"}).status_code
        == 403
    )
    assert client.delete("/v1/compliance/missions/m-1", headers={"x-api-key": "internal-key"}).status_code == 403
    assert client.post("/v1/maintenance/prune-audit", headers={"x-api-key": "internal-key"}).status_code == 403

    # read: denied on all 4
    assert client.get("/v1/audit/verify", headers={"x-api-key": "read-key"}).status_code == 403
    assert client.get("/v1/compliance/dsar/export?subject_id=s1", headers={"x-api-key": "read-key"}).status_code == 403
    assert client.delete("/v1/compliance/missions/m-1", headers={"x-api-key": "read-key"}).status_code == 403
    assert client.post("/v1/maintenance/prune-audit", headers={"x-api-key": "read-key"}).status_code == 403

    # admin: allowed on all 4
    assert client.get("/v1/audit/verify", headers={"x-api-key": "admin-key"}).status_code == 200
    assert client.get("/v1/compliance/dsar/export?subject_id=s1", headers={"x-api-key": "admin-key"}).status_code == 200
    erase = client.delete("/v1/compliance/missions/m-1", headers={"x-api-key": "admin-key"})
    assert erase.status_code == 200
    # DSAR actor is bound to verified auth (operator_id or "admin"), not a query param
    assert erase.json()["actor_id"] == "admin"
    spoofed = client.delete(
        "/v1/compliance/missions/m-1?actor_id=mallory", headers={"x-api-key": "admin-key"}
    )
    assert spoofed.json()["actor_id"] == "admin"
    with_operator = client.delete(
        "/v1/compliance/missions/m-1",
        headers={"x-api-key": "admin-key", "x-operator-id": "alice@org"},
    )
    assert with_operator.json()["actor_id"] == "alice@org"
    assert client.post("/v1/maintenance/prune-audit", headers={"x-api-key": "admin-key"}).status_code == 200


# ---------------------------------------------------------------------------
# 5. missions_crud.py tenant tagging, ABAC enforcement, and OpenAPI cleanliness
# ---------------------------------------------------------------------------


def _make_request(settings: Settings) -> SimpleNamespace:
    return SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                settings=settings,
                redis=object(),
                protocol_ready=False,
                envelope_validator=None,
                active_mission_tasks={},
            )
        )
    )


def _patch_crud_main(monkeypatch: pytest.MonkeyPatch, mission: MissionRecord) -> None:
    import orchestrator.main as orch_main

    monkeypatch.setattr(orch_main, "_ensure_db_ready", AsyncMock(return_value=(False, True)))
    monkeypatch.setattr(orch_main, "_fetch_existing_mission", AsyncMock(return_value=mission))
    monkeypatch.setattr(orch_main, "start_lifecycle_task", MagicMock())
    monkeypatch.setattr(missions_facade, "bind_mission_workspace", lambda *_a, **_kw: None)
    monkeypatch.setattr(missions_facade, "record_audit_event", AsyncMock())
    monkeypatch.setattr(missions_facade.storage, "upsert_mission", lambda *_a: None)
    monkeypatch.setattr(missions_facade.storage, "insert_mission_event", lambda *_a: None)


def test_create_mission_tags_tenant_and_rejects_mismatch(monkeypatch: pytest.MonkeyPatch) -> None:
    mission = _make_mission("m-1", metadata={"tenant_id": "tenant-a"})
    _patch_crud_main(monkeypatch, mission)

    # Tags metadata["tenant_id"] when absent
    req_disabled = _make_request(_make_settings(tenant_isolation_enabled=False))
    tenant_a_auth = AuthContext(api_key="internal-key", roles={"internal"}, tenant_id="tenant-a")
    created = asyncio.run(
        missions_crud.create_mission(
            req_disabled,  # type: ignore[arg-type]
            MissionCreate(mission_id="m-tag", prompt="build", metadata={}),
            _auth=tenant_a_auth,
        )
    )
    assert created.metadata["tenant_id"] == "tenant-a"

    # Preserves existing tenant_id when isolation is disabled
    preserved = asyncio.run(
        missions_crud.create_mission(
            req_disabled,  # type: ignore[arg-type]
            MissionCreate(mission_id="m-pres", prompt="build", metadata={"tenant_id": "tenant-b"}),
            _auth=tenant_a_auth,
        )
    )
    assert preserved.metadata["tenant_id"] == "tenant-b"

    # Rejects mismatch when isolation is enabled
    req_enabled = _make_request(_make_settings(tenant_isolation_enabled=True))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            missions_crud.create_mission(
                req_enabled,  # type: ignore[arg-type]
                MissionCreate(mission_id="m-bad", prompt="build", metadata={"tenant_id": "tenant-b"}),
                _auth=tenant_a_auth,
            )
        )
    assert exc.value.status_code == 403

    # Allows matching tenant when isolation is enabled
    matched = asyncio.run(
        missions_crud.create_mission(
            req_enabled,  # type: ignore[arg-type]
            MissionCreate(mission_id="m-ok", prompt="build", metadata={"tenant_id": "tenant-a"}),
            _auth=tenant_a_auth,
        )
    )
    assert matched.metadata["tenant_id"] == "tenant-a"


def test_mission_endpoints_enforce_tenant_isolation(monkeypatch: pytest.MonkeyPatch) -> None:
    mission = _make_mission("m-1", metadata={"tenant_id": "tenant-a"})
    _patch_crud_main(monkeypatch, mission)
    settings = _make_settings(tenant_isolation_enabled=True)
    req = _make_request(settings)

    tenant_a = AuthContext(api_key="internal-key", roles={"internal"}, tenant_id="tenant-a")
    tenant_b = AuthContext(api_key="internal-key", roles={"internal"}, tenant_id="tenant-b")
    global_admin = AuthContext(api_key="admin-key", roles={"admin"}, tenant_id=None)

    merge_mock = MagicMock(return_value=_make_mission("m-1", metadata={"tenant_id": "tenant-a", "name": "Renamed"}))
    transition_mock = MagicMock(
        return_value=_make_mission("m-1", metadata={"tenant_id": "tenant-a"}, state=MissionState.failed)
    )
    monkeypatch.setattr(storage, "merge_mission_metadata_fields", merge_mock)
    monkeypatch.setattr(storage, "transition_mission_state", transition_mock)

    # GET
    with pytest.raises(HTTPException) as exc_get:
        asyncio.run(missions_crud.get_mission(req, "m-1", _auth=tenant_b))  # type: ignore[arg-type]
    assert exc_get.value.status_code == 403
    assert asyncio.run(missions_crud.get_mission(req, "m-1", _auth=tenant_a)).mission_id == "m-1"  # type: ignore[arg-type]
    assert asyncio.run(missions_crud.get_mission(req, "m-1", _auth=global_admin)).mission_id == "m-1"  # type: ignore[arg-type]

    # PATCH (must not call storage on 403)
    with pytest.raises(HTTPException) as exc_patch:
        asyncio.run(
            missions_crud.patch_mission_metadata(
                req,  # type: ignore[arg-type]
                "m-1",
                missions_crud.MissionMetadataPatchRequest(metadata={"name": "Renamed"}),
                _auth=tenant_b,
            )
        )
    assert exc_patch.value.status_code == 403
    merge_mock.assert_not_called()
    patched = asyncio.run(
        missions_crud.patch_mission_metadata(
            req,  # type: ignore[arg-type]
            "m-1",
            missions_crud.MissionMetadataPatchRequest(metadata={"name": "Renamed"}),
            _auth=tenant_a,
        )
    )
    assert patched.metadata["name"] == "Renamed"
    merge_mock.assert_called_once()

    # POST /state (must not transition storage on 403)
    with patch("orchestrator.routes.missions_crud.record_audit_event", AsyncMock()):
        with pytest.raises(HTTPException) as exc_state:
            asyncio.run(
                missions_crud.update_mission_state(
                    req,  # type: ignore[arg-type]
                    "m-1",
                    MissionStateUpdate(new_state=MissionState.failed),
                    _auth=tenant_b,
                )
            )
        assert exc_state.value.status_code == 403
        transition_mock.assert_not_called()
        updated = asyncio.run(
            missions_crud.update_mission_state(
                req,  # type: ignore[arg-type]
                "m-1",
                MissionStateUpdate(new_state=MissionState.failed),
                _auth=tenant_a,
            )
        )
    assert updated.state == MissionState.failed
    transition_mock.assert_called_once()


def test_missions_crud_openapi_excludes_auth_param() -> None:
    app = FastAPI()
    app.include_router(missions_crud.router)
    schema = app.openapi()
    for path, method in (
        ("/missions", "post"),
        ("/missions/{mission_id}", "get"),
        ("/missions/{mission_id}", "patch"),
        ("/missions/{mission_id}/state", "post"),
    ):
        params = schema["paths"][path][method].get("parameters", [])
        param_names = {p["name"] for p in params}
        assert "_auth" not in param_names
        assert "auth" not in param_names
        assert "x-tenant-id" in param_names
        assert "x-operator-id" in param_names


def test_auth_module_imports_cleanly_for_smoke() -> None:
    assert callable(auth.enforce_mission_tenant_access)
