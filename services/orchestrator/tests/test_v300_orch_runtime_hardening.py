"""Comprehensive unit tests for v3.0.0 orchestrator runtime, routes, sandbox, and provisioner fixes."""

from __future__ import annotations

import asyncio
import io
import json
import tarfile
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from orchestrator import (
    app_lifecycle,
    auth,
    broker_throttle,
    dependency_provisioner,
    dependency_provisioner_ecosystems,
    dependency_provisioner_manifests,
    deploy_exporter,
    feature_flags,
    heartbeat_service,
    models,
    orchestrator_metrics,
    protocol_bus_consumer,
    protocol_bus_producer,
    runtime,
    sandbox_exec,
    sandbox_runner,
    sandbox_validators,
    tracing,
    workspace_git,
)
from orchestrator import main as orch_main
from orchestrator import settings as settings_mod
from orchestrator.auth import AuthContext, enforce_mission_tenant_access
from orchestrator.models import MissionRecord, MissionState, MissionStateUpdate
from orchestrator.routes import (
    internal_admin,
    internal_audits,
    missions_crud,
    operations_projects,
)


def _make_settings(**overrides: Any) -> settings_mod.Settings:
    base: dict[str, Any] = {
        "redis_url": "redis://localhost:6379/0",
        "postgres_url": "postgresql://localhost/ulr",
        "intake_stream": "missions.intake",
        "state_stream": "missions.state",
        "max_stream_len": 1000,
        "consumer_group": "orchestrator",
        "consumer_name": "orchestrator-test",
        "auto_transition_enabled": True,
        "transition_step_seconds": 0.1,
        "intake_topic": "intake.feature_contract.created",
        "default_priority": "NORMAL",
        "producer_name": "orchestrator",
        "event_schema_path": Path("schemas/event.envelope.schema.json"),
        "topics_path": Path("protocol/topics.yaml"),
        "admin_api_key": "admin-key-v300",
        "internal_service_api_key": "internal-key-v300",
        "readonly_api_key": "read-key-v300",
        "extra_api_keys": "auditor-key-v300=compliance_auditor",
        "tenant_isolation_enabled": True,
    }
    base.update(overrides)
    return settings_mod.Settings(**base)


def _mission(
    mission_id: str = "m-v300",
    *,
    state: MissionState = MissionState.running,
    metadata: dict[str, Any] | None = None,
    language: str = "python",
    created_at: datetime | None = None,
) -> MissionRecord:
    return MissionRecord(
        mission_id=mission_id,
        prompt="Build service",
        requested_target_language=language,
        metadata=metadata if metadata is not None else {"tenant_id": "tenant-a"},
        state=state,
        created_at=created_at or datetime.now(UTC),
    )


# ---------------------------------------------------------------------------
# 1. /readyz optional-store decoupling & background-loop monitoring
# ---------------------------------------------------------------------------


def test_readyz_decouples_optional_stores_and_checks_background_loops(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = orch_main.app
    orig = {
        k: getattr(app.state, k, None)
        for k in (
            "settings",
            "consumer_task",
            "protocol_ready",
            "protocol_bus_consumer_task",
            "lifecycle_recovery_task",
            "lifecycle_recovery_bootstrapped",
            "redis",
        )
    }
    try:
        app.state.settings = replace(
            app.state.settings,
            qdrant_enabled=True,
            milvus_enabled=True,
            neo4j_enabled=True,
            object_storage_enabled=True,
            protocol_bus_consumer_enabled=True,
        )
        app.state.protocol_ready = True
        app.state.consumer_task = SimpleNamespace(done=lambda: False)
        app.state.protocol_bus_consumer_task = SimpleNamespace(done=lambda: False)
        app.state.lifecycle_recovery_task = SimpleNamespace(done=lambda: False)
        app.state.redis = object()

        monkeypatch.setattr(orch_main, "ensure_runtime_ready", AsyncMock(return_value=(True, True)))
        monkeypatch.setattr(orch_main.qdrant_store, "qdrant_ready", lambda *_: False)
        monkeypatch.setattr(orch_main.milvus_store, "milvus_ready", lambda *_: False)
        monkeypatch.setattr(orch_main.neo4j_store, "neo4j_ready", lambda *_: False)
        monkeypatch.setattr(orch_main.object_store, "object_storage_ready", lambda *_: False)
        monkeypatch.setattr(orch_main.object_store, "object_lock_ready", lambda *_: False)

        client = TestClient(app)
        resp = client.get("/readyz")
        assert resp.status_code == 200
        body = resp.json()
        assert body["ready"] is True
        assert body["protocol_bus_consumer_running"] is True
        assert body["lifecycle_recovery_running"] is True
        assert sorted(body["degraded_optional_stores"]) == [
            "milvus",
            "neo4j",
            "object_storage",
            "qdrant",
        ]

        # When protocol_bus_consumer_task dies, /readyz returns 503
        app.state.protocol_bus_consumer_task = SimpleNamespace(done=lambda: True)
        resp_503 = client.get("/readyz")
        assert resp_503.status_code == 503
        assert resp_503.json()["detail"]["protocol_bus_consumer_running"] is False

        # Restore bus task; kill lifecycle_recovery_task -> 503
        app.state.protocol_bus_consumer_task = SimpleNamespace(done=lambda: False)
        app.state.lifecycle_recovery_task = SimpleNamespace(
            done=lambda: True, cancelled=lambda: False, exception=lambda: RuntimeError("boom")
        )
        resp_503_rec = client.get("/readyz")
        assert resp_503_rec.status_code == 503
        assert resp_503_rec.json()["detail"]["lifecycle_recovery_running"] is False
    finally:
        for k, v in orig.items():
            setattr(app.state, k, v)


# ---------------------------------------------------------------------------
# 2. consume_intake_stream single-pass PEL drain, XAUTOCLAIM cursor & backoff
# ---------------------------------------------------------------------------


def test_intake_single_pass_pel_drain_and_cursor_advancing_reclaim(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    class _FakeRedis:
        def __init__(self) -> None:
            self.acked: list[str] = []
            self.dlq: list[dict[str, Any]] = []
            self.xautoclaim_starts: list[str] = []

        async def xreadgroup(self, **kwargs: Any) -> list[Any]:
            stream_id = next(iter(kwargs["streams"].values()))
            calls.append(stream_id)
            if stream_id == "0":
                return [("missions.intake", [("1-0", {"payload": "bad"})])]
            return []

        async def xautoclaim(self, **kwargs: Any) -> tuple[str, list[Any]]:
            self.xautoclaim_starts.append(kwargs["start_id"])
            return ("2-0", [("2-0", {"payload": "{}"})])

        async def xpending_range(self, **_kwargs: Any) -> list[dict[str, Any]]:
            return [{"times_delivered": 5}]

        async def xadd(self, _stream: str, fields: dict[str, Any], **_kw: Any) -> str:
            self.dlq.append(fields)
            return "9-0"

        async def xack(self, _stream: str, _group: str, entry_id: str) -> int:
            self.acked.append(entry_id)
            return 1

    settings = _make_settings()
    fake_redis = _FakeRedis()

    # First read drains "0" once and sets pending_drained=True; second reads ">"
    streams1, drained1 = asyncio.run(
        runtime._read_intake_batch(fake_redis, settings, pending_drained=False)
    )
    assert drained1 is True
    assert len(streams1) == 1
    streams2, drained2 = asyncio.run(
        runtime._read_intake_batch(fake_redis, settings, pending_drained=drained1)
    )
    assert drained2 is True
    assert streams2 == []
    assert calls == ["0", ">"]

    # Cursor-advancing XAUTOCLAIM dead-letters poison entry with >=5 deliveries
    fake_app = SimpleNamespace(state=SimpleNamespace(settings=settings, redis=fake_redis))
    next_cursor = asyncio.run(
        runtime._reclaim_intake_pel(
            fake_app,  # type: ignore[arg-type]
            settings,
            SimpleNamespace(),  # type: ignore[arg-type]
            fake_redis,
            "0-0",
        )
    )
    assert next_cursor == "2-0"
    assert fake_redis.xautoclaim_starts == ["0-0"]
    assert fake_redis.acked == ["2-0"]
    assert len(fake_redis.dlq) == 1


# ---------------------------------------------------------------------------
# 3. app_lifecycle: bounded shutdown, row-locked delta merge, lease renewal
# ---------------------------------------------------------------------------


def test_handle_delta_audit_verdict_uses_row_locked_merge(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _make_settings(event_driven_control_plane_enabled=True)
    app = SimpleNamespace(state=SimpleNamespace(settings=settings))
    merged_calls: list[tuple[str, dict[str, Any]]] = []

    def _merge(_s: Any, mid: str, updates: dict[str, Any]) -> MissionRecord:
        merged_calls.append((mid, updates))
        return _mission(mid, metadata=updates)

    monkeypatch.setattr(app_lifecycle.storage, "merge_mission_metadata_fields", _merge)
    monkeypatch.setattr(
        app_lifecycle.storage,
        "update_mission_metadata",
        lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("must not call full overwrite")),
    )

    asyncio.run(
        app_lifecycle.handle_delta_audit_verdict(
            {
                "sender": "AGENT-13-PODA-AUDIT",
                "correlation_id": "delta-m-lock-poda",
                "payload": {"content": {"audit_result": "pass", "findings": {"pod": "podA"}}},
            },
            app=app,  # type: ignore[arg-type]
        )
    )
    assert len(merged_calls) == 1
    assert merged_calls[0][0] == "m-lock"
    assert merged_calls[0][1][app_lifecycle.DELTA_AUDIT_GATE_KEY]["passed"] is True


def test_shutdown_app_tasks_bounded_grace_and_pool_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ORCHESTRATOR_SHUTDOWN_GRACE_SECONDS", "2.0")
    closed = {"redis": False, "pg": False, "bg_drained": False}

    class _Redis:
        async def aclose(self) -> None:
            closed["redis"] = True

    monkeypatch.setattr(
        app_lifecycle.storage,
        "close_connection_pool",
        lambda: closed.__setitem__("pg", True),
    )

    async def _run() -> None:
        async def _slow() -> None:
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                return

        t_consumer = asyncio.create_task(_slow())
        t_mission = asyncio.create_task(_slow())
        app = SimpleNamespace(
            state=SimpleNamespace(
                consumer_task=t_consumer,
                lifecycle_tasks={"m-1": t_mission},
                redis=_Redis(),
            )
        )
        with patch.object(
            app_lifecycle,
            "_drain_llm_background_tasks",
            AsyncMock(side_effect=lambda **_kw: closed.__setitem__("bg_drained", True)),
        ):
            await app_lifecycle.shutdown_app_tasks(app)  # type: ignore[arg-type]

    asyncio.run(_run())
    assert closed == {"redis": True, "pg": True, "bg_drained": True}


def test_run_with_lease_renewal_renews_and_cancels_on_loss(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    renew_calls = 0

    async def _renew_fail(_client: Any, _lease: Any, _ttl: int) -> bool:
        nonlocal renew_calls
        renew_calls += 1
        return False

    monkeypatch.setattr(app_lifecycle, "renew_distributed_lease", _renew_fail)
    lease = SimpleNamespace(name="knowledge-pack-worker", mode="redis", acquired=True)

    async def _long_job() -> str:
        await asyncio.sleep(10)
        return "never"

    result = asyncio.run(
        app_lifecycle._run_with_lease_renewal(
            object(),
            lease,  # type: ignore[arg-type]
            _long_job(),
            ttl_seconds=3,
        )
    )
    assert result is None
    assert renew_calls == 1


# ---------------------------------------------------------------------------
# 4. broker_throttle Redis sync & per-provider RPM/TPM awareness
# ---------------------------------------------------------------------------


def test_broker_throttle_provider_rpm_tpm_and_redis_sync() -> None:
    broker_throttle.reset_throttle_state()
    store: dict[str, str] = {}

    class _SyncRedis:
        def set(self, k: str, v: str, ex: int | None = None) -> None:
            del ex
            store[k] = v

        def get(self, k: str) -> str | None:
            return store.get(k)

        def delete(self, k: str) -> None:
            store.pop(k, None)

    fake_redis = _SyncRedis()
    broker_throttle.configure_throttle_redis(fake_redis)

    res = broker_throttle.record_rho_throttle(
        rate_limit_action="retry_backoff",
        agent_target="global",
        cooldown_seconds=30.0,
    )
    assert res["active"] is True
    assert "factory:throttle:global" in store

    # Clear local memory and re-sync from Redis
    broker_throttle._THROTTLES.clear()
    synced = asyncio.run(broker_throttle.sync_throttles_from_redis(fake_redis))
    assert synced == 1
    assert broker_throttle.effective_parallel_workers(4) == 1

    # Provider RPM / TPM tracking
    u1 = broker_throttle.record_provider_usage("gemini", tokens=500, rpm_limit=2, tpm_limit=1000)
    assert u1["throttled"] is False
    assert broker_throttle.check_provider_rate_budget("gemini", estimated_tokens=400, rpm_limit=2, tpm_limit=1000) is True
    u2 = broker_throttle.record_provider_usage("gemini", tokens=600, rpm_limit=2, tpm_limit=1000)
    assert u2["throttled"] is True
    assert broker_throttle.check_provider_rate_budget("gemini", estimated_tokens=10, rpm_limit=2, tpm_limit=1000) is False
    snap = broker_throttle.get_throttle_snapshot()
    assert snap["redis_backed"] is True
    assert snap["provider_rates"]["gemini"]["rpm"] == 2
    broker_throttle.reset_throttle_state()


# ---------------------------------------------------------------------------
# 5. orchestrator_metrics DB refresh & AI/RQCA/RAG helpers
# ---------------------------------------------------------------------------


def test_orchestrator_metrics_refresh_and_helpers(monkeypatch: pytest.MonkeyPatch) -> None:
    now_dt = datetime.now(UTC)
    running_old = _mission("m-old", state=MissionState.running, created_at=now_dt - timedelta(seconds=120))
    queued = _mission("m-q", state=MissionState.queued, created_at=now_dt)

    monkeypatch.setattr(
        "orchestrator.storage.list_missions_in_states",
        lambda _s, _states, _lim: [running_old, queued],
    )
    res = orchestrator_metrics.refresh_active_mission_metrics(
        _make_settings(),
        force=True,
        now_epoch=now_dt.timestamp(),
    )
    assert res["refreshed"] is True
    assert res["counts"]["RUNNING"] == 1
    assert res["counts"]["QUEUED"] == 1
    assert res["oldest_running_seconds"] >= 119.0

    orchestrator_metrics.record_rqca_verdict(verdict="PASS", language="python")
    orchestrator_metrics.observe_rag_retrieval(backend="qdrant", status="ok", duration_seconds=0.05)
    orchestrator_metrics.observe_ai_mission_cost(outcome="complete", cost_usd=0.42)


# ---------------------------------------------------------------------------
# 6. Auth fail-closed tenant ABAC, routes cancellation, DSAR admin-only, pinning
# ---------------------------------------------------------------------------


def test_auth_tenant_isolation_fails_closed_on_missing_mission_tenant() -> None:
    settings = _make_settings(tenant_isolation_enabled=True)
    tenant_a = AuthContext(api_key="k", roles={"read"}, tenant_id="tenant-a")
    global_admin = AuthContext(api_key="k", roles={"admin"}, tenant_id=None)

    with pytest.raises(HTTPException) as exc:
        enforce_mission_tenant_access(settings, tenant_a, {})
    assert exc.value.status_code == 403
    assert "missing" in str(exc.value.detail)

    with pytest.raises(HTTPException):
        enforce_mission_tenant_access(settings, tenant_a, None)

    # Global unscoped admin still permitted
    enforce_mission_tenant_access(settings, global_admin, {})


def test_update_mission_state_cancels_real_lifecycle_task_and_purges_vault(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _make_settings(tenant_isolation_enabled=True)
    mission = _mission("m-cancel", metadata={"tenant_id": "tenant-a"})
    cancelled_task = MagicMock()
    redis_calls: list[tuple[str, Any]] = []

    class _FakeRedis:
        async def set(self, k: str, v: str, ex: int | None = None) -> None:
            redis_calls.append(("set", (k, v, ex)))

        async def delete(self, k: str) -> None:
            redis_calls.append(("delete", k))

    req = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                settings=settings,
                redis=_FakeRedis(),
                protocol_ready=False,
                envelope_validator=None,
                lifecycle_tasks={"m-cancel": cancelled_task},
            )
        )
    )
    monkeypatch.setattr(orch_main, "_ensure_db_ready", AsyncMock(return_value=(True, True)))
    monkeypatch.setattr(orch_main, "_fetch_existing_mission", AsyncMock(return_value=mission))
    monkeypatch.setattr(
        missions_crud.storage,
        "transition_mission_state",
        lambda *_a: _mission("m-cancel", state=MissionState.failed),
    )
    with patch("orchestrator.routes.missions_crud.record_audit_event", AsyncMock()):
        res = asyncio.run(
            missions_crud.update_mission_state(
                req,  # type: ignore[arg-type]
                "m-cancel",
                MissionStateUpdate(new_state=MissionState.failed),
                _auth=AuthContext(api_key="k", roles={"mutate", "internal"}, tenant_id="tenant-a"),
            )
        )
    assert res.state == MissionState.failed
    cancelled_task.cancel.assert_called_once()
    assert "m-cancel" not in req.app.state.lifecycle_tasks
    assert any(op == "set" and arg[0] == "factory:terminal:m-cancel" for op, arg in redis_calls)
    assert any(op == "delete" and "m-cancel" in str(arg) for op, arg in redis_calls)


def test_list_missions_events_runtime_qc_enforce_tenant_abac(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _make_settings(tenant_isolation_enabled=True)
    m_a = _mission("m-a", metadata={"tenant_id": "tenant-a"})
    m_b = _mission("m-b", metadata={"tenant_id": "tenant-b"})
    req = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(settings=settings)),
        url=SimpleNamespace(__str__=lambda _: "http://test/missions"),
    )
    monkeypatch.setattr(orch_main, "_ensure_db_ready", AsyncMock(return_value=(True, True)))
    monkeypatch.setattr(missions_crud.storage, "list_missions", lambda _s, _l: [m_a, m_b])

    auth_a = AuthContext(api_key="k", roles={"read"}, tenant_id="tenant-a")
    auth_b = AuthContext(api_key="k", roles={"read"}, tenant_id="tenant-b")

    listed = asyncio.run(missions_crud.list_missions(req, limit=20, _auth=auth_a))  # type: ignore[arg-type]
    assert [m.mission_id for m in listed] == ["m-a"]

    monkeypatch.setattr(orch_main, "_fetch_existing_mission", AsyncMock(return_value=m_a))
    with pytest.raises(HTTPException) as exc_ev:
        asyncio.run(missions_crud.get_mission_events(req, "m-a", limit=50, _auth=auth_b))  # type: ignore[arg-type]
    assert exc_ev.value.status_code == 403

    with pytest.raises(HTTPException) as exc_qc:
        asyncio.run(missions_crud.get_public_runtime_qc(req, "m-a", _auth=auth_b))  # type: ignore[arg-type]
    assert exc_qc.value.status_code == 403


def test_dsar_erasure_admin_only_and_binds_verified_operator_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _make_settings(tenant_isolation_enabled=True)
    app = FastAPI()
    app.state.settings = settings
    app.include_router(operations_projects.router)
    app.dependency_overrides[operations_projects.COMPLIANCE_ERASE_AUTH] = auth.require_roles(
        settings, {"admin"}
    )
    app.dependency_overrides[operations_projects.COMPLIANCE_READ_AUTH] = auth.require_roles(
        settings, {"admin", "compliance_auditor"}
    )

    monkeypatch.setattr(orch_main, "_ensure_db_ready", AsyncMock(return_value=(True, True)))
    monkeypatch.setattr(
        operations_projects.storage,
        "fetch_mission",
        lambda _s, _mid: _mission("m-dsar", metadata={"tenant_id": "tenant-a"}),
    )
    erased_actors: list[str] = []
    monkeypatch.setattr(
        operations_projects.compliance_dsar,
        "erase_mission_data",
        lambda _s, mid, actor_id: erased_actors.append(actor_id) or {"erased": mid, "actor_id": actor_id},
    )

    client = TestClient(app)
    # Broad internal key is forbidden on DSAR erasure
    resp_int = client.delete(
        "/v1/compliance/missions/m-dsar",
        headers={"x-api-key": "internal-key-v300"},
    )
    assert resp_int.status_code == 403

    # Scoped admin from wrong tenant is forbidden
    resp_wrong_t = client.delete(
        "/v1/compliance/missions/m-dsar",
        headers={
            "x-api-key": "admin-key-v300",
            "x-tenant-id": "tenant-b",
            "x-operator-id": "ops-b@corp",
        },
    )
    assert resp_wrong_t.status_code == 403

    # Matching tenant admin succeeds and binds verified X-Operator-Id (ignoring spoofed query param)
    resp_ok = client.delete(
        "/v1/compliance/missions/m-dsar?actor_id=spoofed-actor",
        headers={
            "x-api-key": "admin-key-v300",
            "x-tenant-id": "tenant-a",
            "x-operator-id": "verified-ops@corp",
        },
    )
    assert resp_ok.status_code == 200
    assert erased_actors == ["verified-ops@corp"]


def test_internal_audits_public_key_pinning_and_prompt_rollback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    from shared_runtime.crypto_signing import sign_payload

    trusted_key = ec.generate_private_key(ec.SECP256R1())
    rogue_key = ec.generate_private_key(ec.SECP256R1())
    trusted_pub_pem = trusted_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")

    monkeypatch.setenv("ARTIFACT_SIGNING_TRUSTED_PUBLIC_KEYS_PEM", trusted_pub_pem)
    settings = _make_settings(environment="production")
    good_sig = sign_payload(trusted_key, {"result": "PASS"})
    rogue_sig = sign_payload(rogue_key, {"result": "PASS"})

    assert internal_audits._verify_signed_payload({"result": "PASS"}, good_sig, settings=settings) is True
    assert internal_audits._verify_signed_payload({"result": "PASS"}, rogue_sig, settings=settings) is False

    # Prompt registry rollback endpoint
    fake_asset = SimpleNamespace(prompt_id="pm_intake", version="v1", sha256="abc123")
    with patch("orchestrator.prompt_registry.rollback_prompt_version", create=True, return_value=fake_asset):
        res = asyncio.run(
            internal_admin.rollback_prompt_registry_version(
                "pm_intake",
                {"version": "v1"},
                _auth=AuthContext(api_key="k", roles={"admin"}, operator_id="alice"),
            )
        )
    assert res["ok"] is True
    assert res["active_version"] == "v1"
    assert res["rolled_back_by"] == "alice"


# ---------------------------------------------------------------------------
# 7. Tracing, Protocol Bus Producer/Consumer, Heartbeat, Settings, Feature Flags, Models
# ---------------------------------------------------------------------------


def test_tracing_protocol_bus_heartbeat_settings_flags_and_models(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # tracing.configure_tracing passes instrument_httpx=True
    with (
        patch.object(tracing, "_enabled", return_value=True),
        patch.object(tracing, "_shared_configure_tracing", return_value=True) as mock_cfg,
    ):
        assert tracing.configure_tracing(object(), service_name="orchestrator") is True
        assert mock_cfg.call_args.kwargs["instrument_httpx"] is True

    # protocol_bus_producer injects W3C traceparent in headers AND body
    captured: dict[str, Any] = {}

    class _Resp:
        status = 200

        def __enter__(self) -> _Resp:
            return self

        def __exit__(self, *_a: Any) -> bool:
            return False

    def _urlopen(req: Any, timeout: float = 5.0) -> _Resp:
        del timeout
        captured["headers"] = dict(req.header_items())
        captured["body"] = json.loads(req.data.decode("utf-8"))
        return _Resp()

    tp = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
    with (
        patch.object(protocol_bus_producer, "urlopen", _urlopen),
        patch.object(
            protocol_bus_producer,
            "inject_trace_headers",
            return_value={"traceparent": tp, "tracestate": "congo=t61rcWkgMzE"},
        ),
    ):
        ok = protocol_bus_producer.send_protocol_message(
            settings=_make_settings(),
            protocol="delta",
            sender="AGENT-13-PODA-AUDIT",
            recipient="AGENT-03-BROKER",
            payload={"audit_result": "pass"},
        )
    assert ok is True
    assert captured["body"]["traceparent"] == tp
    assert captured["body"]["tracestate"] == "congo=t61rcWkgMzE"
    assert any(k.lower() == "traceparent" and v == tp for k, v in captured["headers"].items())

    # ProtocolBusConsumer startup group ensure survives initial Redis blip
    attempts = 0

    class _FlakyRedis:
        async def xgroup_create(self, **_kw: Any) -> None:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise ConnectionError("redis blip")

    consumer = protocol_bus_consumer.ProtocolBusConsumer(
        redis_client=_FlakyRedis(),
        agent_id="AGENT-03-BROKER",
        handlers={"delta": AsyncMock()},
        use_consumer_group=True,
    )
    consumer._running = True
    with patch("asyncio.sleep", AsyncMock()):
        assert asyncio.run(consumer._ensure_consumer_groups_resilient("delta", ["protocol:delta:broadcast"])) is True
    assert attempts == 2

    # Heartbeat reports unselected Support & Pod E agents as IDLE with workload_pct=0
    active_m = _mission(
        "m-py",
        state=MissionState.running,
        language="python",
        metadata={"expanded_role_plan": {"selected_roles": ["AGENT-44-ARCHITECT"]}},
    )
    payloads = heartbeat_service._build_non_pod_heartbeat_payloads(
        runtime={"redis_ready": True, "db_ready": True, "protocol_ready": True, "consumer_running": True},
        missions=[active_m],
    )
    by_id = {p.agent_id: p for p in payloads}
    assert by_id["AGENT-44-ARCHITECT"].queue_depth == 1
    assert by_id["AGENT-44-ARCHITECT"].state == "ACTIVE"
    assert by_id["AGENT-63-COBOL"].state == "IDLE"
    assert by_id["AGENT-63-COBOL"].workload_pct == 0
    assert by_id["AGENT-50-REVIEWER"].state == "IDLE"
    assert by_id["AGENT-50-REVIEWER"].workload_pct == 0

    # Settings: staging & prod require LLM_SAFETY_BLOCK_ENABLED=true and expose SANDBOX_RUNNER_API_KEY
    monkeypatch.setenv("ENVIRONMENT", "staging")
    monkeypatch.setenv("ORCHESTRATOR_ADMIN_API_KEY", "staging-admin-key")
    monkeypatch.setenv("AGENT_SERVICE_KEY_MODE", "strict")
    monkeypatch.setenv("RQCA_ENFORCEMENT_ENABLED", "true")
    monkeypatch.setenv("OBJECT_STORAGE_ACCESS_KEY", "real-key")
    monkeypatch.setenv("OBJECT_STORAGE_SECRET_KEY", "real-secret")
    monkeypatch.setenv("SANDBOX_RUNNER_API_KEY", "dedicated-sbx-key")
    monkeypatch.setenv("LLM_SAFETY_BLOCK_ENABLED", "false")
    with pytest.raises(RuntimeError, match="LLM_SAFETY_BLOCK_ENABLED"):
        settings_mod.load_settings()

    monkeypatch.delenv("LLM_SAFETY_BLOCK_ENABLED", raising=False)
    st = settings_mod.load_settings()
    assert st.llm_safety_block_enabled is True
    assert st.sandbox_runner_api_key == "dedicated-sbx-key"

    # Feature flags include mode_flags and security_posture
    ff = feature_flags.list_feature_flags(st)
    assert any(item["name"] == "research_mode" for item in ff["mode_flags"])
    assert ff["security_posture"]["sandbox_runner_api_key_configured"] is True
    assert feature_flags.get_feature_flag(st, "research_mode") is not None

    # Models EventType includes expanded-roster literals
    ev = models.MissionEvent(
        mission_id="m-1",
        new_state=MissionState.running,
        event_type="MISSION_EXPANDED_ROLES_PLANNED",
        ts=datetime.now(UTC),
    )
    assert ev.event_type == "MISSION_EXPANDED_ROLES_PLANNED"


# ---------------------------------------------------------------------------
# 8. Sandbox async httpx, 4 MiB stream cap, seccomp fail-closed, runner metrics & 503
# ---------------------------------------------------------------------------


def test_sandbox_exec_remote_httpx_trace_and_4mib_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tp = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
    monkeypatch.setenv("SANDBOX_RUNNER_API_KEY", "dedicated-runner-key")
    captured_headers: dict[str, str] = {}

    class _FakeResp:
        status_code = 200
        text = "{}"

        def json(self) -> dict[str, Any]:
            return {
                "exit_code": 0,
                "stdout": "ok",
                "stderr": "",
                "timed_out": False,
                "timeout_seconds": 30,
                "memory_limit_mb": 256,
                "base_image": "python:3.12-slim",
            }

    class _FakeClient:
        is_closed = False

        async def post(self, _url: str, *, json: Any, headers: dict[str, str], timeout: float) -> _FakeResp:
            del json, timeout
            captured_headers.update(headers)
            return _FakeResp()

    with (
        patch.object(sandbox_exec, "_get_sandbox_http_client", return_value=_FakeClient()),
        patch.object(sandbox_exec, "inject_trace_headers", side_effect=lambda h: {**h, "traceparent": tp}),
    ):
        res = asyncio.run(
            sandbox_exec.run_in_sandbox_remote(
                executor_url="http://sandbox-runner:8020",
                workspace_dir="/sandbox-workspace/job",
                base_image="python:3.12-slim",
                command="pytest -q",
            )
        )
    assert res.succeeded is True
    assert captured_headers["Authorization"] == "Bearer dedicated-runner-key"
    assert captured_headers["traceparent"] == tp

    # Stream cap at 4 MiB
    class _BigStream:
        def __init__(self, chunks: int) -> None:
            self._left = chunks

        async def read(self, n: int) -> bytes:
            if self._left <= 0:
                return b""
            self._left -= 1
            return b"A" * n

    capped = asyncio.run(sandbox_exec._read_stream_capped(_BigStream(5), max_bytes=128))
    assert len(capped) < 256
    assert b"truncated" in capped


def test_sandbox_validators_seccomp_fail_closed_in_prod(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("SANDBOX_SECCOMP_ENABLED", "false")
    with pytest.raises(ValueError, match="cannot be disabled"):
        sandbox_validators.configured_seccomp_profile()

    monkeypatch.delenv("SANDBOX_SECCOMP_ENABLED", raising=False)
    monkeypatch.delenv("SANDBOX_SECCOMP_PROFILE", raising=False)
    monkeypatch.setattr(
        sandbox_validators,
        "default_seccomp_profile_path",
        lambda: tmp_path / "missing.json",
    )
    with pytest.raises(ValueError, match="does not exist"):
        sandbox_validators.configured_seccomp_profile()


def test_sandbox_runner_metrics_auth_paths_and_503_semaphore(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SANDBOX_RUNNER_API_KEY", "sbx-dedicated-key")
    monkeypatch.delenv("SANDBOX_WORKSPACE_ROOT", raising=False)
    monkeypatch.delenv("SANDBOX_RUNNER_MODE", raising=False)
    monkeypatch.setenv("SANDBOX_SEMAPHORE_ACQUIRE_TIMEOUT_SECONDS", "0.05")
    monkeypatch.setenv("SANDBOX_MAX_CONCURRENT_RUNS", "1")

    # Tightened path checks even when SANDBOX_WORKSPACE_ROOT is unset
    with pytest.raises(ValueError, match="forbidden host path"):
        sandbox_runner._validate_runner_paths("/etc/passwd", None)

    client = TestClient(sandbox_runner.app)
    m_resp = client.get("/metrics")
    assert m_resp.status_code == 200
    assert "sandbox_runner_executions_total" in m_resp.text

    # Semaphore saturation returns 503 with Retry-After: 5
    fake_sem = asyncio.Semaphore(0)
    with patch.object(sandbox_runner, "_get_execution_semaphore", return_value=fake_sem):
        resp = client.post(
            "/internal/sandbox/execute",
            headers={"Authorization": "Bearer sbx-dedicated-key"},
            json={
                "workspace_dir": "/sandbox-workspace/job",
                "base_image": "python:3.12-slim",
                "command": "true",
            },
        )
    assert resp.status_code == 503
    assert resp.headers.get("retry-after") == "5"


# ---------------------------------------------------------------------------
# 9. Dependency Provisioner ecosystems, HTTP mirror fix, /metrics, Git & Deploy Exporter
# ---------------------------------------------------------------------------


def test_dependency_provisioner_ecosystems_and_metrics(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # validate_registry_url rejects http:// for public hosts even when internal mirror is set
    ok_pub, _ = dependency_provisioner_manifests.validate_registry_url(
        "http://pypi.org/simple",
        internal_mirror_url="http://mirror.internal:8080",
    )
    assert ok_pub is False
    ok_mirror, _ = dependency_provisioner_manifests.validate_registry_url(
        "http://mirror.internal:8080/simple",
        internal_mirror_url="http://mirror.internal:8080",
    )
    assert ok_mirror is True

    # Non-Python/JS ecosystems reject rogue registries
    (tmp_path / "pom.xml").write_text(
        "<project><repositories><repository><url>https://evil.example/repo</url></repository></repositories></project>",
        encoding="utf-8",
    )
    errs = dependency_provisioner_ecosystems.validate_ecosystem_manifest_registries(tmp_path, "java")
    assert errs and "evil.example" in errs[0]

    (tmp_path / "Gemfile").write_text('source "https://evil.ruby.example"\ngem "rack"\n', encoding="utf-8")
    rb_errs = dependency_provisioner_ecosystems.validate_ecosystem_manifest_registries(tmp_path, "ruby")
    assert rb_errs and "evil.ruby.example" in rb_errs[0]

    (tmp_path / "composer.json").write_text(
        json.dumps({"repositories": [{"type": "vcs", "url": "https://evil.php.example"}]}),
        encoding="utf-8",
    )
    php_errs = dependency_provisioner_ecosystems.validate_ecosystem_manifest_registries(tmp_path, "php")
    assert php_errs and "vcs" in php_errs[0]

    (tmp_path / "NuGet.Config").write_text(
        '<configuration><packageSources><add key="bad" value="https://evil.nuget.example/v3/index.json" /></packageSources></configuration>',
        encoding="utf-8",
    )
    cs_errs = dependency_provisioner_ecosystems.validate_ecosystem_manifest_registries(tmp_path, "csharp")
    assert cs_errs and "evil.nuget.example" in cs_errs[0]

    (tmp_path / "go.mod").write_text("module x\nreplace foo => ../outside\n", encoding="utf-8")
    go_errs = dependency_provisioner_ecosystems.validate_ecosystem_manifest_registries(tmp_path, "go")
    assert go_errs and "replace" in go_errs[0]

    (tmp_path / "Cargo.toml").write_text('[dependencies]\nfoo = { git = "https://evil.rs/repo" }\n', encoding="utf-8")
    rs_errs = dependency_provisioner_ecosystems.validate_ecosystem_manifest_registries(tmp_path, "rust")
    assert rs_errs

    # Mirror env overrides generated for Go, Rust, Java, C#, PHP, Ruby
    for lang in ("go", "rust", "java", "csharp", "php", "ruby"):
        env_map = dependency_provisioner_ecosystems.build_ecosystem_mirror_env(
            language=lang,
            mission_cache_dir=tmp_path / "cache",
            mirror="https://mirror.corp.internal",
        )
        assert env_map

    # Provisioner FastAPI app exposes /metrics
    client = TestClient(dependency_provisioner.app)
    m_resp = client.get("/metrics")
    assert m_resp.status_code == 200
    assert "dependency_provisioner_requests_total" in m_resp.text


def test_workspace_git_env_and_lock_and_deploy_exporter_hardening(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # workspace_git checks ENVIRONMENT=production
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv("FACTORY_ENV", raising=False)
    monkeypatch.setenv("WORKSPACE_ROOT", str(tmp_path / "allowed"))
    monkeypatch.delenv("WORKSPACE_LOCAL_IMPORT_ALLOWED_ROOTS", raising=False)
    outside = tmp_path / "outside"
    outside.mkdir()
    with pytest.raises(workspace_git.WorkspaceSecurityError):
        workspace_git._enforce_local_import_root(outside)

    # workspace_git_lock creates persistent OS advisory lock outside the workspace tree (never staged/exported)
    ws_dir = tmp_path / "ws"
    ws_dir.mkdir()
    lock_path = workspace_git._workspace_lock_path(ws_dir)
    with workspace_git.workspace_git_lock(ws_dir):
        assert lock_path.exists()
        assert list(ws_dir.iterdir()) == []
    # Lock file inode stays on disk (no TOCTOU unlink race) and is released cleanly for re-acquisition
    with workspace_git.workspace_git_lock(ws_dir):
        assert lock_path.exists()

    # deploy_exporter Helm chart, GHA workflow, and Dockerfiles are hardened
    chart_bytes = deploy_exporter.generate_helm_chart_archive("mission-v3", {"title": "Hardened App"})
    with tarfile.open(fileobj=io.BytesIO(chart_bytes), mode="r:gz") as tar:
        values_txt = tar.extractfile("hardened-app/values.yaml").read().decode("utf-8")  # type: ignore[union-attr]
        deploy_txt = tar.extractfile("hardened-app/templates/deployment.yaml").read().decode("utf-8")  # type: ignore[union-attr]
    assert 'tag: "latest"' not in values_txt
    assert 'tag: "1.0.0"' in values_txt
    assert "runAsNonRoot: true" in values_txt
    assert "readOnlyRootFilesystem: true" in values_txt
    assert "livenessProbe:" in deploy_txt
    assert "readinessProbe:" in deploy_txt
    assert "automountServiceAccountToken: false" in deploy_txt

    workflow = deploy_exporter.generate_github_actions_workflow("mission-v3", {"title": "Hardened App"})
    assert "actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683" in workflow
    assert "actions/checkout@v4" in workflow
    assert "permissions:" in workflow

    for lang in ("python", "javascript", "go", "rust", "java"):
        scaffold = deploy_exporter.generate_deploy_scaffold(
            mission_id="mission-v3",
            language=lang,
            generated_output={"filename": "app.py"},
        )
        df = scaffold["files"]["Dockerfile"]
        assert "USER 10001:10001" in df
        assert ":latest" not in df


# ---------------------------------------------------------------------------
# 10. Additional branch coverage for broker_throttle, ecosystems, metrics,
#     sandbox_runner, sandbox_exec, lifecycle_ownership, protocol_bus_consumer
# ---------------------------------------------------------------------------


def test_broker_throttle_full_branch_coverage(monkeypatch: pytest.MonkeyPatch) -> None:
    broker_throttle.reset_throttle_state()
    assert broker_throttle._action_to_worker_cap("pause") == 1
    assert broker_throttle._action_to_worker_cap("degrade") == 2
    assert broker_throttle._action_to_worker_cap("resume") is None
    assert broker_throttle._action_to_worker_cap("unknown_action") == 1

    # Async Redis mirror + read (bytes, error, expired, invalid JSON)
    async def _run_async_redis() -> None:
        stored: dict[str, bytes] = {}

        class _AsyncRedis:
            async def set(self, k: str, v: str, ex: int | None = None) -> None:
                del ex
                stored[k] = v.encode("utf-8")

            async def get(self, k: str) -> bytes | None:
                return stored.get(k)

            async def delete(self, k: str) -> None:
                stored.pop(k, None)

        client = _AsyncRedis()
        broker_throttle.configure_throttle_redis(client)
        r1 = broker_throttle.record_rho_throttle(
            rate_limit_action="throttle",
            agent_target="provider:openai",
            metadata={"retry_after_seconds": "45"},
        )
        assert r1["cooldown_seconds"] == 45.0
        await asyncio.sleep(0.02)
        assert "factory:throttle:provider:openai" in stored

        # Sync bytes back
        broker_throttle._THROTTLES.clear()
        assert (
            await broker_throttle.sync_throttles_from_redis(
                client, targets=("provider:openai",)
            )
            == 1
        )
        # Invalid JSON and expired entries ignored cleanly
        assert (
            broker_throttle._apply_redis_throttle_payload(
                "x", "not-json", now_mono=1.0, now_wall=100.0
            )
            is False
        )
        assert (
            broker_throttle._apply_redis_throttle_payload(
                "x", json.dumps({"expires_at": 1.0}), now_mono=1.0, now_wall=100.0
            )
            is False
        )
        # Resume clears target & global
        r_clear = broker_throttle.record_rho_throttle(
            rate_limit_action="resume", agent_target="global"
        )
        assert r_clear["active"] is False
        await asyncio.sleep(0.02)

        # Broken Redis fails gracefully
        class _BrokenRedis:
            async def get(self, _k: str) -> Any:
                raise ConnectionError("redis down")

            def set(self, *_a: Any, **_k: Any) -> Any:
                raise ConnectionError("redis down")

        assert await broker_throttle.sync_throttles_from_redis(_BrokenRedis()) == 0
        broker_throttle.record_rho_throttle(
            rate_limit_action="throttle",
            agent_target="global",
            metadata={"retry_after_seconds": "bad"},
            redis_client=_BrokenRedis(),
        )

    asyncio.run(_run_async_redis())

    monkeypatch.setenv("LLM_PROVIDER_ANTHROPIC_RPM_LIMIT", "1")
    monkeypatch.setenv("LLM_PROVIDER_ANTHROPIC_TPM_LIMIT", "100")
    assert broker_throttle.check_provider_rate_budget("anthropic", estimated_tokens=50) is True
    broker_throttle.record_provider_usage("anthropic", tokens=60)
    assert broker_throttle.check_provider_rate_budget("anthropic", estimated_tokens=10) is False
    broker_throttle.reset_throttle_state()


def test_dependency_provisioner_ecosystems_full_branch_coverage(tmp_path: Path) -> None:
    eco = dependency_provisioner_ecosystems

    # Regulated checks: missing mirror & mirror mismatch & valid mirror match
    assert eco._check_url(
        "https://pypi.org/simple",
        source_label="test",
        internal_mirror_url="",
        regulated=True,
    ) is not None
    assert eco._check_url(
        "https://pypi.org/simple",
        source_label="test",
        internal_mirror_url="https://mirror.corp/simple",
        regulated=True,
    ) is not None
    assert eco._check_url(
        "https://mirror.corp/simple",
        source_label="test",
        internal_mirror_url="https://mirror.corp/simple",
        regulated=True,
    ) is None

    # Empty workspace returns no errors for every ecosystem & unknown language
    empty_ws = tmp_path / "empty"
    empty_ws.mkdir()
    for lang in ("go", "rust", "java", "csharp", "php", "ruby", "unknown"):
        assert eco.validate_ecosystem_manifest_registries(empty_ws, lang) == []
    assert eco.build_ecosystem_mirror_env(language="go", mission_cache_dir=tmp_path, mirror="") == {}
    assert eco.build_ecosystem_mirror_env(language="unknown", mission_cache_dir=tmp_path, mirror="https://m") == {}

    # Go URL check, Rust .cargo/config.toml, Gradle URL, broken XML, NuGet non-HTTP, PHP dict/bad JSON, Ruby clean
    ws = tmp_path / "bad_all"
    ws.mkdir()
    (ws / "go.mod").write_text("module m\n// comment\nhttps://evil.go.example/mod\n", encoding="utf-8")
    assert eco.validate_ecosystem_manifest_registries(ws, "go")

    cargo_dir = ws / ".cargo"
    cargo_dir.mkdir()
    (cargo_dir / "config.toml").write_text('index = "https://evil.crates.example/index"\n', encoding="utf-8")
    assert eco.validate_ecosystem_manifest_registries(ws, "rust")

    (ws / "pom.xml").write_text("<not-valid-xml", encoding="utf-8")
    (ws / "build.gradle").write_text('maven { url = uri("https://evil.gradle.example/m2") }\n', encoding="utf-8")
    j_errs = eco.validate_ecosystem_manifest_registries(ws, "java")
    assert len(j_errs) >= 2

    (ws / "NuGet.Config").write_text(
        '<configuration><packageSources><add key="local" value="/tmp/local-pkgs" /></packageSources></configuration>',
        encoding="utf-8",
    )
    assert eco.validate_ecosystem_manifest_registries(ws, "csharp")
    (ws / "NuGet.Config").write_text("<broken-xml", encoding="utf-8")
    assert eco.validate_ecosystem_manifest_registries(ws, "csharp")

    (ws / "composer.json").write_text("{bad json", encoding="utf-8")
    assert eco.validate_ecosystem_manifest_registries(ws, "php")
    (ws / "composer.json").write_text(
        json.dumps({"repositories": {"custom": {"type": "composer", "url": "https://evil.packagist.example"}}}),
        encoding="utf-8",
    )
    assert eco.validate_ecosystem_manifest_registries(ws, "php")

    (ws / "Gemfile").write_text(
        '# comment\nsource "https://rubygems.org"\ngem "foo", git: "https://evil.git/repo"\n',
        encoding="utf-8",
    )
    assert eco.validate_ecosystem_manifest_registries(ws, "ruby")


def test_orchestrator_metrics_transitions_and_edge_cases(monkeypatch: pytest.MonkeyPatch) -> None:
    now_ts = datetime.now(UTC).timestamp()
    orchestrator_metrics.record_mission_transition(
        from_state=None, to_state="QUEUED", engine="v2"
    )
    orchestrator_metrics.record_mission_transition(
        from_state="QUEUED", to_state="RUNNING", engine="v2"
    )
    orchestrator_metrics.record_mission_transition(
        from_state="RUNNING", to_state="COMPLETE", engine="v2", started_at_epoch=now_ts - 10.0
    )
    orchestrator_metrics.record_mission_transition(
        from_state="RUNNING", to_state="FAILED", engine="v2", started_at_epoch=now_ts - 5.0
    )

    assert orchestrator_metrics._mission_age_seconds("2026-01-01T00:00:00Z", now_ts) > 0.0
    assert orchestrator_metrics._mission_age_seconds("not-a-date", now_ts) == 0.0
    assert orchestrator_metrics._mission_age_seconds(None, now_ts) == 0.0

    # Throttled refresh returns False when called immediately without force
    res_skip = orchestrator_metrics.refresh_active_mission_metrics(_make_settings(), force=False)
    assert res_skip["refreshed"] is False

    # DB failure returns refreshed=False cleanly
    monkeypatch.setattr(
        "orchestrator.storage.list_missions_in_states",
        lambda *_a: (_ for _ in ()).throw(RuntimeError("db offline")),
    )
    res_err = orchestrator_metrics.refresh_active_mission_metrics(_make_settings(), force=True)
    assert res_err["refreshed"] is False


def test_sandbox_runner_orphan_reaper_and_remote_error_branches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    removed: list[tuple[str, ...]] = []
    ref_now = datetime(2026, 12, 27, 22, 0, 0, tzinfo=UTC)

    class _PsProc:
        returncode = 0

        async def communicate(self) -> tuple[bytes, bytes]:
            return (
                b"sbx-stale-running\t2026-12-27 21:50:00 +0000 UTC\trunning\n"
                b"sbx-fresh-running\t2026-12-27 21:59:45 +0000 UTC\trunning\n"
                b"sbx-fresh-exited\t2026-12-27 21:59:55 +0000 UTC\texited\n"
                b"sbx-unparseable-running\tgarbage-ts\trunning\n"
                b"other-container\t2026-01-01 00:00:00 +0000 UTC\texited\n",
                b"",
            )

    async def _fake_exec(*_a: Any, **_k: Any) -> _PsProc:
        return _PsProc()

    async def _fake_quiet(_bin: str, *args: str, timeout: float = 5.0) -> tuple[int, str]:
        del timeout
        removed.append(args)
        return 0, ""

    monkeypatch.setattr(sandbox_runner.asyncio, "create_subprocess_exec", _fake_exec)
    monkeypatch.setattr(sandbox_runner, "_docker_quiet", _fake_quiet)
    count = asyncio.run(
        sandbox_runner.reap_orphan_sandbox_containers(
            "docker", min_age_seconds=300, now=ref_now
        )
    )
    # Only stale running (>300s) and exited sbx-* containers are reaped; fresh running & unparseable are kept!
    assert count == 2
    assert removed == [("rm", "-f", "sbx-stale-running"), ("rm", "-f", "sbx-fresh-exited")]


def test_dsar_export_tenant_filter_covers_state_usage_and_project_decisions() -> None:
    settings = _make_settings(tenant_isolation_enabled=True)
    auth_a = AuthContext(api_key="k", roles={"compliance_auditor"}, tenant_id="tenant-a")
    raw_bundle = {
        "missions": [
            {"mission_id": "m-a", "project_id": "p-a", "metadata": {"tenant_id": "tenant-a"}},
            {"mission_id": "m-b", "project_id": "p-b", "metadata": {"tenant_id": "tenant-b"}},
        ],
        "state_events": [
            {"mission_id": "m-a", "event_type": "MISSION_COMPLETE"},
            {"mission_id": "m-b", "event_type": "MISSION_COMPLETE"},
        ],
        "llm_usage_events": [
            {"mission_id": "m-a", "model": "gemini-4-neon"},
            {"mission_id": "m-b", "model": "gemini-4-carbon"},
        ],
        "project_decisions": [
            {"project_id": "p-a", "decision_key": "auth"},
            {"project_id": "p-b", "decision_key": "secret-decision"},
        ],
        "audit_reports": [
            {"mission_id": "m-a", "audit_id": "a1"},
            {"mission_id": "m-b", "audit_id": "a2"},
        ],
    }
    filtered = operations_projects._filter_dsar_export_for_tenant(
        raw_bundle, settings=settings, auth=auth_a
    )
    assert [m["mission_id"] for m in filtered["missions"]] == ["m-a"]
    assert [e["mission_id"] for e in filtered["state_events"]] == ["m-a"]
    assert [u["mission_id"] for u in filtered["llm_usage_events"]] == ["m-a"]
    assert [d["project_id"] for d in filtered["project_decisions"]] == ["p-a"]
    assert [a["mission_id"] for a in filtered["audit_reports"]] == ["m-a"]


def test_sandbox_remote_error_branches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    # Remote sandbox error paths (HTTP 503, ConnectError, invalid JSON, non-dict, check_docker_available)
    class _ErrClient:
        is_closed = False

        def __init__(self, mode: str) -> None:
            self.mode = mode

        async def post(self, *_a: Any, **_k: Any) -> Any:
            if self.mode == "connect":
                raise httpx.ConnectError("down")
            if self.mode == "503":
                return SimpleNamespace(status_code=503, text="busy")
            if self.mode == "bad_json":
                return SimpleNamespace(status_code=200, text="bad", json=lambda: (_ for _ in ()).throw(ValueError("bad")))
            return SimpleNamespace(status_code=200, text="[]", json=lambda: [])

        async def get(self, *_a: Any, **_k: Any) -> Any:
            if self.mode == "connect":
                raise httpx.ConnectError("down")
            return SimpleNamespace(status_code=200)

    for mode, expected_err in (
        ("connect", "unreachable"),
        ("503", "HTTP 503"),
        ("bad_json", "unreachable"),
        ("non_dict", "non-object"),
    ):
        with patch.object(sandbox_exec, "_get_sandbox_http_client", return_value=_ErrClient(mode)):
            res = asyncio.run(
                sandbox_exec.run_in_sandbox_remote(
                    executor_url="http://sandbox-runner:8020",
                    workspace_dir="/sandbox-workspace/job",
                    base_image="python:3.12-slim",
                    command="true",
                )
            )
        assert res.succeeded is False
        assert expected_err in str(res.infrastructure_error)

    monkeypatch.delenv("SANDBOX_RUNNER_MODE", raising=False)
    monkeypatch.setenv("SANDBOX_EXECUTOR_URL", "http://sandbox-runner:8020")
    with patch.object(sandbox_exec, "_get_sandbox_http_client", return_value=_ErrClient("ok")):
        assert asyncio.run(sandbox_exec.check_docker_available()) is True
    with patch.object(sandbox_exec, "_get_sandbox_http_client", return_value=_ErrClient("connect")):
        assert asyncio.run(sandbox_exec.check_docker_available()) is False


def test_protocol_bus_consumer_cursor_advance_and_poison_dlq() -> None:
    dlq_entries: list[dict[str, Any]] = []
    acked: list[str] = []

    class _Redis:
        async def xautoclaim(self, **kwargs: Any) -> tuple[str, list[Any]]:
            assert kwargs["start_id"] == "0-0"
            return ("10-0", [("10-0", {"envelope": "{}", "payload": "{}"})])

        async def xpending_range(self, **_kw: Any) -> list[dict[str, Any]]:
            return [{"times_delivered": 6}]

        async def xadd(self, _stream: str, fields: dict[str, Any], **_kw: Any) -> str:
            dlq_entries.append(fields)
            return "99-0"

        async def xack(self, _ch: str, _grp: str, entry_id: str) -> int:
            acked.append(entry_id)
            return 1

    consumer = protocol_bus_consumer.ProtocolBusConsumer(
        redis_client=_Redis(),
        agent_id="AGENT-03-BROKER",
        handlers={"delta": AsyncMock()},
        use_consumer_group=True,
    )
    had_fail = asyncio.run(
        consumer._reclaim_grouped_entries("delta", ["protocol:delta:broadcast"])
    )
    assert had_fail is False
    assert consumer._reclaim_cursors["protocol:delta:broadcast"] == "10-0"
    assert acked == ["10-0"]
    assert len(dlq_entries) == 1


def test_sandbox_runner_timestamp_parsing_reaper_loop_and_lifespan(monkeypatch) -> None:
    from orchestrator import sandbox_runner

    assert sandbox_runner._parse_docker_created_at("") is None
    assert sandbox_runner._parse_docker_created_at("2026-12-27T21:40:00Z") is not None
    assert sandbox_runner._parse_docker_created_at("2026-12-27T21:40:00") is not None
    assert sandbox_runner._parse_docker_created_at("2026-12-27 21:40:00 +0000 UTC") is not None
    assert sandbox_runner._parse_docker_created_at("2026-12-27 21:40:00") is not None
    assert sandbox_runner._parse_docker_created_at("not-a-timestamp") is None
    assert sandbox_runner._parse_docker_created_at("bad date with three parts") is None

    # Exercise _orphan_reaper_loop exception handling + cancellation
    orig_sleep = asyncio.sleep
    calls = 0

    async def _fake_sleep(_s: float) -> None:
        nonlocal calls
        calls += 1
        if calls >= 2:
            raise asyncio.CancelledError

    async def _boom() -> int:
        raise RuntimeError("docker unavailable")

    monkeypatch.setattr(sandbox_runner.asyncio, "sleep", _fake_sleep)
    monkeypatch.setattr(sandbox_runner, "reap_orphan_sandbox_containers", _boom)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(sandbox_runner._orphan_reaper_loop())

    # Exercise _lifespan with reaper enabled
    async def _run_lifespan() -> None:
        monkeypatch.setenv("SANDBOX_ORPHAN_REAPER_ENABLED", "true")

        async def _slow_sleep(_s: float) -> None:
            await orig_sleep(10.0)

        monkeypatch.setattr(sandbox_runner.asyncio, "sleep", _slow_sleep)
        async with sandbox_runner._lifespan(sandbox_runner.app):
            await orig_sleep(0)

    asyncio.run(_run_lifespan())

