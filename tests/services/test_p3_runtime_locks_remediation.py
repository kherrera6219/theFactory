"""Targeted tests for Phase 3 runtime recovery, advisory locks, and lifecycle consistency."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services" / "orchestrator"))

from orchestrator import (  # noqa: E402
    app_lifecycle,
    runtime,
    runtime_intake_helpers,
    storage_missions,
    workspace_git,
    workspace_git_worktree,
)
from orchestrator import (  # noqa: E402
    dependency_provisioner_shared_cache as shared_cache,
)
from orchestrator.llm_delegation import health as llm_health  # noqa: E402
from orchestrator.mission_flow_v2 import lifecycle as v2_lifecycle  # noqa: E402
from orchestrator.models import MissionRecord, MissionState  # noqa: E402
from orchestrator.settings import Settings  # noqa: E402


def _make_settings(tmp_path: Path | None = None) -> Settings:
    return Settings(
        redis_url="redis://redis:6379/0",
        postgres_url="postgresql://postgres:postgres@postgres:5432/ulr",
        intake_stream="missions.intake",
        state_stream="missions.state",
        max_stream_len=1000,
        consumer_group="orchestrator",
        consumer_name="orchestrator-test",
        auto_transition_enabled=True,
        transition_step_seconds=0.0,
        intake_topic="intake.feature_contract.created",
        default_priority="NORMAL",
        producer_name="orchestrator",
        event_schema_path=ROOT / "schemas" / "event.envelope.schema.json",
        topics_path=ROOT / "protocol" / "topics.yaml",
        admin_api_key="admin-key",
        internal_service_api_key="worker-key",
        readonly_api_key="viewer-key",
        extra_api_keys="operator-key=mutate,read",
        workspace_root=tmp_path / "workspaces" if tmp_path else Path("workspaces"),
        event_driven_control_plane_enabled=True,
    )


def _mission(mission_id: str = "m-p3", state: MissionState = MissionState.running) -> MissionRecord:
    return MissionRecord(
        mission_id=mission_id,
        prompt="Build widget",
        requested_target_language="python",
        metadata={"source": "test"},
        state=state,
        created_at="2026-03-01T00:00:00+00:00",
    )


class _DummyValidator:
    def parse_intake_envelope(self, _fields: dict[str, Any], _payload: dict[str, Any]) -> None:
        return None


# ---------------------------------------------------------------------------
# H-09: Intake PEL recovery, delivery count error handling & per-entry isolation
# ---------------------------------------------------------------------------


def test_h09_intake_delivery_count_returns_none_and_warns_on_redis_error(caplog) -> None:
    class _BrokenPendingRedis:
        async def xpending_range(self, **_kwargs: Any) -> Any:
            raise RuntimeError("redis timeout")

    with caplog.at_level("WARNING"):
        count = asyncio.run(
            runtime._intake_delivery_count(_BrokenPendingRedis(), _make_settings(), "1-0")
        )
    assert count is None
    assert "xpending_range failed" in caplog.text


def test_h09_handle_intake_entry_dead_letters_pending_poison_entry(monkeypatch) -> None:
    monkeypatch.setenv("INTAKE_MAX_DELIVERIES", "3")
    dlq_calls: list[tuple[str, str]] = []
    ack_calls: list[tuple[str, str, str]] = []

    class _PoisonRedis:
        async def xpending_range(self, **_kwargs: Any) -> list[dict[str, Any]]:
            return [{"times_delivered": 3}]

        async def xadd(self, stream: str, payload: dict[str, Any], **_kwargs: Any) -> str:
            dlq_calls.append((stream, payload["error"]))
            return "9-0"

        async def xack(self, stream: str, group: str, entry_id: str) -> int:
            ack_calls.append((stream, group, entry_id))
            return 1

    app = SimpleNamespace(state=SimpleNamespace(settings=_make_settings(), lifecycle_tasks={}))
    storage_called = False

    def _should_not_run(*_args: Any) -> Any:
        nonlocal storage_called
        storage_called = True
        return None

    monkeypatch.setattr(runtime.storage, "fetch_mission", _should_not_run)
    payload = {
        "mission_id": "m-poison",
        "prompt": "boom",
        "requested_target_language": "python",
        "metadata": {},
    }
    asyncio.run(
        runtime._handle_intake_entry(
            app,
            app.state.settings,
            _DummyValidator(),
            _PoisonRedis(),
            "42-0",
            {"payload": json.dumps(payload), "envelope": "{}"},
            is_pending=True,
        )
    )
    assert not storage_called
    assert dlq_calls == [(app.state.settings.intake_dlq_stream, "max_deliveries_exceeded:3")]
    assert ack_calls == [("missions.intake", "orchestrator", "42-0")]


def test_h09_reclaim_intake_pel_isolates_failing_entry_and_returns_cursor(monkeypatch) -> None:
    monkeypatch.setenv("INTAKE_MAX_DELIVERIES", "5")
    seen: list[str] = []

    class _ReclaimRedis:
        async def xautoclaim(self, **_kwargs: Any) -> tuple[bytes, list[tuple[str, dict[str, Any]]]]:
            return (
                b"100-0",
                [
                    ("1-0", {"payload": "{}"}),
                    ("2-0", {"payload": "{}"}),
                ],
            )

        async def xpending_range(self, **_kwargs: Any) -> list[dict[str, Any]]:
            return [{"times_delivered": 1}]

    async def _handle(_app: Any, _s: Any, _v: Any, _r: Any, entry_id: str, _fields: dict[str, Any]) -> None:
        seen.append(entry_id)
        if entry_id == "1-0":
            raise RuntimeError("transient db error")

    monkeypatch.setattr(runtime, "_handle_intake_entry", _handle)
    app = SimpleNamespace(state=SimpleNamespace(settings=_make_settings()))
    cursor = asyncio.run(
        runtime._reclaim_intake_pel(
            app, app.state.settings, _DummyValidator(), _ReclaimRedis(), "0-0"
        )
    )
    assert cursor == "100-0"
    assert seen == ["1-0", "2-0"]


def test_h09_consume_intake_does_not_reset_pending_drained_on_entry_error(monkeypatch) -> None:
    read_streams: list[dict[str, str]] = []
    calls = 0

    class _StreamRedis:
        async def xreadgroup(self, **kwargs: Any) -> Any:
            nonlocal calls
            calls += 1
            read_streams.append(kwargs["streams"])
            if calls == 1:
                return [("missions.intake", [("1-0", {"payload": "{}"})])]
            if calls == 2:
                return []
            raise asyncio.CancelledError

    async def _boom(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("entry failure")

    monkeypatch.setattr(runtime, "_handle_intake_entry", _boom)
    app = SimpleNamespace(
        state=SimpleNamespace(
            settings=_make_settings(),
            envelope_validator=_DummyValidator(),
            redis=_StreamRedis(),
            redis_ready=True,
        )
    )
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(runtime.consume_intake_stream(app))
    # Pass 1 drains "0"; after per-entry error, pass 2 must advance to ">" (not loop on "0").
    assert read_streams[0] == {"missions.intake": "0"}
    assert read_streams[1] == {"missions.intake": ">"}


def test_h09_maybe_dead_letter_skips_dlq_when_delivery_count_unknown() -> None:
    called = False

    async def _unknown(*_args: Any) -> int | None:
        return None

    async def _dlq(*_args: Any) -> None:
        nonlocal called
        called = True

    result = asyncio.run(
        runtime_intake_helpers.maybe_dead_letter_intake_entry(
            _make_settings(),
            SimpleNamespace(),
            "1-0",
            {},
            write_dlq_fn=_dlq,
            delivery_count_fn=_unknown,
        )
    )
    assert result is False
    assert called is False


# ---------------------------------------------------------------------------
# H-10: Never delete vault or mark terminal before DB confirms terminal state
# ---------------------------------------------------------------------------


def test_h10_advance_lifecycle_preserves_vault_when_db_transition_fails(monkeypatch) -> None:
    events: list[str] = []
    mission = _mission("m-h10", MissionState.running)
    settings = _make_settings()
    app = SimpleNamespace(state=SimpleNamespace(settings=settings, redis=SimpleNamespace()))

    class _CrashingEngine:
        async def advance(self, _app: Any, _mid: str) -> None:
            raise RuntimeError("transient LLM network drop")

    monkeypatch.setattr(runtime, "get_lifecycle_engine", lambda _s: _CrashingEngine())
    monkeypatch.setattr(runtime.storage, "fetch_mission", lambda _s, _mid: mission)
    monkeypatch.setattr(
        runtime.storage,
        "update_mission_metadata",
        lambda *_a: (_ for _ in ()).throw(RuntimeError("postgres unavailable")),
    )
    monkeypatch.setattr(
        runtime.storage,
        "transition_mission_state",
        lambda *_a: (_ for _ in ()).throw(RuntimeError("postgres unavailable")),
    )

    async def _load_vault(_r: Any, _mid: str) -> dict[str, Any]:
        return {"openai_api_key": "sk-test"}

    async def _mark_terminal(_r: Any, _mid: str) -> None:
        events.append("terminal_marker")

    async def _delete_vault(_r: Any, _mid: str) -> None:
        events.append("delete_vault")

    monkeypatch.setattr(runtime, "load_vault", _load_vault)
    import orchestrator.lifecycle_ownership as lo

    monkeypatch.setattr(lo, "publish_terminal_mission_marker", _mark_terminal)
    monkeypatch.setattr(lo, "delete_mission_vault", _delete_vault)

    asyncio.run(runtime.advance_mission_lifecycle(app, "m-h10"))
    assert events == []


def test_h10_advance_lifecycle_deletes_vault_only_after_db_confirms_failed(monkeypatch) -> None:
    events: list[str] = []
    state = {"current": MissionState.running}
    settings = _make_settings()
    app = SimpleNamespace(state=SimpleNamespace(settings=settings, redis=SimpleNamespace()))

    class _CrashingEngine:
        async def advance(self, _app: Any, _mid: str) -> None:
            raise RuntimeError("fatal error")

    def _fetch(_s: Any, _mid: str) -> MissionRecord:
        return _mission("m-h10-ok", state["current"])

    def _transition(_s: Any, _mid: str, _old: MissionState, new: MissionState, _ev: str) -> MissionRecord:
        events.append(f"db_transition:{new.value}")
        state["current"] = new
        return _mission("m-h10-ok", new)

    async def _mark_terminal(_r: Any, _mid: str) -> None:
        events.append("terminal_marker")

    async def _delete_vault(_r: Any, _mid: str) -> None:
        events.append("delete_vault")

    async def _load_vault(_r: Any, _mid: str) -> dict[str, Any]:
        return {}

    monkeypatch.setattr(runtime, "get_lifecycle_engine", lambda _s: _CrashingEngine())
    monkeypatch.setattr(runtime.storage, "fetch_mission", _fetch)
    monkeypatch.setattr(runtime.storage, "update_mission_metadata", lambda _s, _m, _md: _fetch(_s, _m))
    monkeypatch.setattr(runtime.storage, "transition_mission_state", _transition)
    monkeypatch.setattr(runtime, "load_vault", _load_vault)
    import orchestrator.lifecycle_ownership as lo

    monkeypatch.setattr(lo, "publish_terminal_mission_marker", _mark_terminal)
    monkeypatch.setattr(lo, "delete_mission_vault", _delete_vault)

    asyncio.run(runtime.advance_mission_lifecycle(app, "m-h10-ok"))
    assert events == ["db_transition:FAILED", "terminal_marker", "delete_vault"]


# ---------------------------------------------------------------------------
# H-11 & P5-13: OS advisory locks, fail-closed, no unlink, no active eviction
# ---------------------------------------------------------------------------


def test_h11_advisory_lock_does_not_unlink_and_fails_closed(tmp_path: Path, monkeypatch) -> None:
    lock_file = tmp_path / "locks" / "repo.lock"
    fd = workspace_git._acquire_cross_process_lock_file(lock_file, tmp_path, timeout_seconds=2.0)
    try:
        assert lock_file.is_file()
        assert isinstance(fd, int)
    finally:
        workspace_git._release_cross_process_lock_file(fd)
    # Lock file must remain on disk (no POSIX inode-replacement race).
    assert lock_file.is_file()

    # Fail closed on OSError instead of returning None and running unlocked.
    def _deny_open(*_args: Any, **_kwargs: Any) -> int:
        raise OSError("permission denied")

    monkeypatch.setattr(os, "open", _deny_open)
    with pytest.raises(workspace_git.WorkspaceError, match="Failed to open cross-process lock"):
        workspace_git._acquire_cross_process_lock_file(
            tmp_path / "locks" / "denied.lock", tmp_path, timeout_seconds=1.0
        )


def test_h11_keyed_thread_lock_pool_never_evicts_active_lock() -> None:
    pool = workspace_git.KeyedThreadLockPool(max_size=4)
    active_first = pool.get("key-0")
    active_cm = pool.acquire("key-0", timeout_seconds=2.0, label="test")
    active_cm.__enter__()
    try:
        for i in range(1, 20):
            with pool.acquire(f"key-{i}", timeout_seconds=2.0, label="test"):
                pass
        # Active entry must retain the exact same Lock object!
        assert pool.get("key-0") is active_first
    finally:
        active_cm.__exit__(None, None, None)


def test_p5_13_shared_cache_lock_no_split_above_128_keys(tmp_path: Path) -> None:
    dc_root = tmp_path / "dep-cache"
    entered = threading.Event()
    release = threading.Event()
    overlap = False
    state_lock = threading.Lock()
    in_cs = 0

    def _hold_first() -> None:
        nonlocal in_cs, overlap
        with shared_cache.shared_manifest_cache_lock(dc_root, "aaaa" * 8, timeout_seconds=5.0):
            with state_lock:
                in_cs += 1
                if in_cs > 1:
                    overlap = True
            entered.set()
            release.wait(timeout=2.0)
            with state_lock:
                in_cs -= 1

    def _contend_first() -> None:
        nonlocal in_cs, overlap
        entered.wait(timeout=2.0)
        with shared_cache.shared_manifest_cache_lock(dc_root, "aaaa" * 8, timeout_seconds=5.0):
            with state_lock:
                in_cs += 1
                if in_cs > 1:
                    overlap = True
                in_cs -= 1

    t1 = threading.Thread(target=_hold_first)
    t2 = threading.Thread(target=_contend_first)
    t1.start()
    entered.wait(timeout=2.0)
    # Churn >140 distinct keys while key "aaaa"*8 is actively held.
    for i in range(140):
        with shared_cache.shared_manifest_cache_lock(dc_root, f"{i:032x}", timeout_seconds=5.0):
            pass
    t2.start()
    time.sleep(0.05)
    release.set()
    t1.join(timeout=5.0)
    t2.join(timeout=5.0)
    assert overlap is False


def test_h11_hub_lock_keeps_backing_file(tmp_path: Path) -> None:
    hub_dir = tmp_path / "hub.git"
    hub_dir.mkdir()
    lock_file = workspace_git_worktree._hub_lock_path(hub_dir)
    with workspace_git_worktree.project_repo_hub_lock(hub_dir, timeout_seconds=2.0):
        assert lock_file.is_file()
    assert lock_file.is_file()


# ---------------------------------------------------------------------------
# VM-19: Unified block recorders in mission_flow_v2/lifecycle.py
# ---------------------------------------------------------------------------


def test_vm19_block_recorders_merge_quarantine_and_emit_events(monkeypatch, tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    merged_calls: list[dict[str, Any]] = []
    quarantined: list[str] = []
    emitted: list[str] = []
    db_events: list[str] = []
    neo4j_calls: list[str] = []

    fake_storage = SimpleNamespace(
        merge_mission_metadata_fields=lambda _s, _mid, patch: merged_calls.append(patch),
        update_mission_metadata=lambda *_a: (_ for _ in ()).throw(AssertionError("full overwrite used")),
        insert_mission_event=lambda _s, _mid, _p, _n, ev: db_events.append(ev),
    )

    async def _emit(**kwargs: Any) -> None:
        emitted.append(kwargs["event_type"])

    async def _neo4j(_s: Any, _mid: str, report_id: str, _d: dict[str, Any]) -> None:
        neo4j_calls.append(report_id)

    app = SimpleNamespace(state=SimpleNamespace(redis_ready=True, redis=SimpleNamespace()))
    mission = _mission("m-vm19", MissionState.verified)

    monkeypatch.setattr(v2_lifecycle, "_pkg", lambda: SimpleNamespace(storage=fake_storage))
    monkeypatch.setattr(v2_lifecycle, "quarantine_blocked_delivery", lambda _s, mid: quarantined.append(mid))
    monkeypatch.setattr(v2_lifecycle, "_sync_blocked_report_to_neo4j", _neo4j)

    # 1. verified gate block
    asyncio.run(
        v2_lifecycle._record_verified_gate_block(
            app=app,
            settings=settings,
            validator=_DummyValidator(),
            emit_state_event_fn=_emit,
            mission=mission,
            mission_id="m-vm19",
            gate_name="security_compliance",
            event_type="MISSION_SECURITY_COMPLIANCE_BLOCKED",
            report={"summary": "sec fail", "report_id": "r-1", "status": "FAIL"},
            default_reason="default",
        )
    )
    # 2. completion check block (must quarantine!)
    asyncio.run(
        v2_lifecycle._record_completion_check_block(
            app=app,
            settings=settings,
            validator=_DummyValidator(),
            emit_state_event_fn=_emit,
            mission=mission,
            mission_id="m-vm19",
            details={"gate": "delta_audit", "reason": "missing verdict"},
        )
    )
    # 3. runtime QC block (must emit Redis event!)
    asyncio.run(
        v2_lifecycle._record_runtime_qc_block(
            app=app,
            settings=settings,
            validator=_DummyValidator(),
            emit_state_event_fn=_emit,
            mission=mission,
            mission_id="m-vm19",
            runtime_qc_report={"verdict": "FAIL", "exit_code": 1},
        )
    )

    assert len(merged_calls) == 3
    assert quarantined == ["m-vm19", "m-vm19", "m-vm19"]
    assert emitted == [
        "MISSION_SECURITY_COMPLIANCE_BLOCKED",
        "MISSION_COMPLETION_BLOCKED",
        "MISSION_COMPLETION_BLOCKED",
    ]
    assert neo4j_calls == [
        "blocked-security_compliance",
        "blocked-delta_audit",
        "blocked-runtime_qc",
    ]
    assert "MISSION_RUNTIME_QC_BLOCKED" in db_events


# ---------------------------------------------------------------------------
# VM-20: Concurrent support_delta_verdicts do not lose updates
# ---------------------------------------------------------------------------


def test_vm20_concurrent_support_delta_verdicts_preserve_both_keys() -> None:
    store: dict[str, Any] = {"support_delta_verdicts": {"existing": {"passed": True}}}
    settings = _make_settings()
    app = SimpleNamespace(state=SimpleNamespace(settings=settings))

    def _fetch(_s: Any, mid: str) -> MissionRecord:
        time.sleep(0.02)
        return MissionRecord(
            mission_id=mid,
            prompt="p",
            state=MissionState.verified,
            metadata=json.loads(json.dumps(store)),
            created_at="2026-03-01T00:00:00+00:00",
        )

    def _merge(_s: Any, mid: str, updates: dict[str, Any]) -> MissionRecord:
        store.update(updates)
        return MissionRecord(
            mission_id=mid,
            prompt="p",
            state=MissionState.verified,
            metadata=json.loads(json.dumps(store)),
            created_at="2026-03-01T00:00:00+00:00",
        )

    async def _run() -> None:
        with (
            patch.object(app_lifecycle.storage, "fetch_mission", side_effect=_fetch),
            patch.object(app_lifecycle.storage, "merge_mission_metadata_fields", side_effect=_merge),
        ):
            await asyncio.gather(
                app_lifecycle.handle_delta_audit_verdict(
                    {
                        "sender": "AGENT-05-SECURITY",
                        "correlation_id": "delta-m-c-security-qc",
                        "payload": {"content": {"audit_result": "pass", "findings": {"mission_id": "m-c"}}},
                    },
                    app=app,
                ),
                app_lifecycle.handle_delta_audit_verdict(
                    {
                        "sender": "AGENT-10-TESTER",
                        "correlation_id": "delta-m-c-code-review",
                        "payload": {"content": {"audit_result": "fail", "verification_method": "code_review", "findings": {"mission_id": "m-c"}}},
                    },
                    app=app,
                ),
            )

    asyncio.run(_run())
    support = store["support_delta_verdicts"]
    assert support["existing"]["passed"] is True
    assert support["security_qc"]["passed"] is True
    assert support["code_review"]["passed"] is False


def test_vm20_support_delta_verdict_uses_pg_locked_updater_when_unpatched(monkeypatch) -> None:
    store: dict[str, Any] = {"support_delta_verdicts": {"code_review": {"passed": True}}}
    settings = _make_settings()
    app = SimpleNamespace(state=SimpleNamespace(settings=settings))

    def _fake_locked(_s: Any, mid: str, updater: Any) -> MissionRecord:
        updated = updater(dict(store), _mission(mid, MissionState.verified))
        store.clear()
        store.update(updated)
        return _mission(mid, MissionState.verified)

    monkeypatch.setattr(storage_missions, "_locked_mission_metadata_update", _fake_locked)
    monkeypatch.setattr(app_lifecycle.storage, "merge_mission_metadata_fields", storage_missions.merge_mission_metadata_fields)

    asyncio.run(
        app_lifecycle.handle_delta_audit_verdict(
            {
                "sender": "AGENT-05-SECURITY",
                "correlation_id": "delta-m-pg-security-qc",
                "payload": {"content": {"audit_result": "fail", "findings": {"mission_id": "m-pg"}}},
            },
            app=app,
        )
    )
    assert store["support_delta_verdicts"]["code_review"]["passed"] is True
    assert store["support_delta_verdicts"]["security_qc"]["passed"] is False


# ---------------------------------------------------------------------------
# VM-21: Non-blocking circuit breaker Redis sync on async hot path
# ---------------------------------------------------------------------------


def test_vm21_is_circuit_open_does_not_block_async_event_loop() -> None:
    calls: list[str] = []
    release_get = threading.Event()

    class _SlowSyncRedis:
        def get(self, key: str) -> str:
            calls.append(key)
            release_get.wait(timeout=1.0)
            return f"{time.time() + 120.0:.3f}"

        def set(self, *_args: Any, **_kwargs: Any) -> None:
            release_get.wait(timeout=1.0)

        def delete(self, *_args: Any, **_kwargs: Any) -> None:
            release_get.wait(timeout=1.0)

    llm_health.reset_circuit_breakers()
    llm_health.configure_circuit_breaker_redis(_SlowSyncRedis())
    try:
        async def _check() -> bool:
            t0 = time.monotonic()
            opened = llm_health.is_circuit_open("gemini")
            elapsed = time.monotonic() - t0
            assert elapsed < 0.25, f"is_circuit_open blocked event loop for {elapsed:.3f}s"
            await asyncio.sleep(0.05)
            release_get.set()
            await asyncio.gather(*list(llm_health._background_tasks), return_exceptions=True)
            return opened

        assert asyncio.run(_check()) is False
        assert calls == ["factory:cb:gemini"]
        # Subsequent call reads the refreshed snapshot without issuing another Redis GET.
        assert llm_health.is_circuit_open("gemini") is True
        assert len(calls) == 1
    finally:
        release_get.set()
        llm_health.configure_circuit_breaker_redis(None)
        llm_health.reset_circuit_breakers()


def test_worktree_rejects_unsafe_branch_names(tmp_path: Path) -> None:
    from orchestrator import workspace_git_worktree as wt
    from orchestrator.workspace_git import WorkspaceSecurityError

    for bad_branch in ("-bad", "feature..escape"):
        with pytest.raises(WorkspaceSecurityError):
            wt.create_worktree_workspace(
                object,
                project_id="proj-1",
                hub_dir=tmp_path / "hub.git",
                base_commit="HEAD",
                mission_id="m-bad",
                ws_root=tmp_path / "ws",
                branch_name=bad_branch,
            )

