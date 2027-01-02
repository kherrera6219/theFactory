"""Unit and integration tests for Pillar 7A (Night Shift & Decision Inbox) and Pillar 7B (company-lite)."""

from __future__ import annotations

import asyncio
import types
from contextlib import asynccontextmanager, contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, create_autospec

import pytest
import yaml
from api_gateway.routers import nightshift as gw_nightshift
from fastapi import FastAPI, HTTPException
from orchestrator import (
    knowledge_pack_worker,
    local_artifact_store,
    milvus_store,
    mission_attention,
    nightshift_budget,
    nightshift_jobs,
    nightshift_scheduler,
    storage_artifacts,
    storage_nightshift,
)
from orchestrator.auth import AuthContext
from orchestrator.llm_cost_ledger import has_mission_spend_policy
from orchestrator.llm_delegation.config import current_data_classification, current_mission_id
from orchestrator.maintenance_intake import intake_sanitized_issue_report
from orchestrator.models import MissionRecord, MissionState
from orchestrator.routes import internal_audits
from orchestrator.routes import nightshift as nightshift_routes
from orchestrator.sandbox_exec import SandboxResult
from orchestrator.settings import load_settings
from orchestrator.workflow_replay import record_sample_workflow
from orchestrator.workspace import MissionWorkspace

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_mission_attention_excludes_nightshift_system_missions() -> None:
    assert mission_attention.is_system_mission("__knowledge_lake__") is True
    assert mission_attention.is_system_mission("system-knowledge-lake") is True
    assert mission_attention.is_system_mission("system-nightshift-nsr-abc123") is True
    assert mission_attention.is_system_mission("mission-123456") is False
    assert mission_attention.is_completion_blocked(
        MissionState.verified, {"last_chain_event_type": "MISSION_COMPLETION_BLOCKED"}
    ) is True
    assert mission_attention.is_completion_blocked(MissionState.complete, {}) is False
    blocked_obj = types.SimpleNamespace(
        state=MissionState.verified, metadata={"last_chain_event_type": "MISSION_COMPLETION_BLOCKED"}
    )
    assert mission_attention.mission_is_blocked(blocked_obj) is True


def test_company_lite_compose_overlay_sleeps_three_stores_without_touching_base() -> None:
    base_data = yaml.safe_load((REPO_ROOT / "deploy" / "docker-compose.yaml").read_text(encoding="utf-8"))
    lite_data = yaml.safe_load((REPO_ROOT / "deploy" / "docker-compose.company-lite.yaml").read_text(encoding="utf-8"))
    for db in ("postgres", "redis", "qdrant", "milvus", "neo4j", "object-store"):
        assert "profiles" not in base_data["services"][db]

    lite_svcs = lite_data["services"]
    for sleeping in ("milvus", "neo4j", "object-store"):
        assert lite_svcs[sleeping]["profiles"] == ["full-6db-stores"]

    orch_env = lite_svcs["orchestrator"]["environment"]
    assert orch_env["TOPOLOGY_MODE"] == "company-lite"
    assert orch_env["MILVUS_ENABLED"] == "false"
    assert orch_env["NEO4J_ENABLED"] == "false"
    assert orch_env["OBJECT_STORAGE_ENABLED"] == "false"
    assert orch_env["OBJECT_STORAGE_LOCAL_FALLBACK_ENABLED"] == "true"


def test_company_lite_redis_maxmemory_is_strictly_below_mem_limit() -> None:
    """00.5c-1: company-lite parameterizes --maxmemory (default 640mb < 1g) and validates password."""
    import re

    def _to_bytes(raw: str) -> int:
        m = re.fullmatch(r"(\d+)(b|kb|k|mb|m|gb|g)", raw.strip().lower())
        assert m, f"Unexpected memory size format: {raw!r}"
        val = int(m.group(1))
        unit = m.group(2)
        if unit in {"g", "gb"}:
            return val * 1024**3
        if unit in {"m", "mb"}:
            return val * 1024**2
        if unit in {"k", "kb"}:
            return val * 1024
        return val

    redis_conf = (REPO_ROOT / "deploy" / "redis" / "redis.conf").read_text(encoding="utf-8")
    assert "maxmemory 3gb" in redis_conf
    assert "maxmemory-policy noeviction" in redis_conf

    lite_data = yaml.safe_load(
        (REPO_ROOT / "deploy" / "docker-compose.company-lite.yaml").read_text(encoding="utf-8")
    )
    redis_svc = lite_data["services"]["redis"]
    raw_limit = str(redis_svc["mem_limit"])
    default_limit = raw_limit.split(":-", 1)[1].rstrip("}") if ":-" in raw_limit else raw_limit
    raw_maxmem = str(redis_svc["environment"]["REDIS_MAXMEMORY"])
    assert "COMPANY_LITE_REDIS_MAXMEMORY" in raw_maxmem
    default_maxmem = raw_maxmem.split(":-", 1)[1].rstrip("}") if ":-" in raw_maxmem else raw_maxmem
    assert default_maxmem == "640mb"
    assert _to_bytes(default_maxmem) < _to_bytes(default_limit)

    entrypoint_script = str((redis_svc.get("entrypoint") or [])[-1])
    assert '--maxmemory "$$REDIS_MAXMEMORY"' in entrypoint_script
    assert "[[:space:]]" in entrypoint_script
    assert "[[:cntrl:]]" in entrypoint_script
    assert "REDIS_PASSWORD contains disallowed" in entrypoint_script
    assert "invalid REDIS_MAXMEMORY" in entrypoint_script


def test_write_ci_env_refuses_symlinks_and_avoids_bare_0777() -> None:
    script = (REPO_ROOT / "scripts" / "write_ci_env.sh").read_text(encoding="utf-8")
    assert "chmod 0777" not in script
    assert '[ -L "$sandbox_dir" ]' in script
    assert "chown 10001:10001" in script
    assert "chmod 0750" in script
    assert "chmod 1777" in script


@pytest.mark.asyncio
async def test_nightshift_verify_trial_rejects_unpinned_python_image(
    tmp_path: Path,
) -> None:
    base = replace(load_settings(), workspace_root=tmp_path)
    ws = MissionWorkspace.create_from_files({"app.py": b"x = 1\n"}, root=tmp_path, settings=base)
    unpinned_settings = types.SimpleNamespace(
        sandbox_python_image="python:3.12-slim",
        docker_bin="docker",
    )
    with pytest.raises(ValueError, match="Unpinned sandbox_python_image"):
        await nightshift_jobs._verify_trial_in_sandbox(
            disposable_ws=ws,
            modified_source="a = 1\n",
            language="python",
            settings=unpinned_settings,
        )


@pytest.mark.asyncio
async def test_nightshift_verify_trial_uses_pinned_image_digests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """00.5b-3: default JS and Python NightShift trial images must use pinned SHA-256 digests."""
    from orchestrator import rqca_agent

    settings = replace(load_settings(), workspace_root=tmp_path)
    ws = MissionWorkspace.create_from_files({"app.py": b"x = 1\n"}, root=tmp_path, settings=settings)
    seen_images: list[str] = []

    async def _capture_sandbox(**kwargs: Any) -> SandboxResult:
        seen_images.append(str(kwargs["base_image"]))
        return SandboxResult(
            exit_code=0, stdout="", stderr="", timed_out=False,
            timeout_seconds=20, memory_limit_mb=256, base_image=str(kwargs["base_image"]),
        )

    monkeypatch.setattr(nightshift_jobs, "run_in_sandbox", _capture_sandbox)
    assert await nightshift_jobs._verify_trial_in_sandbox(
        disposable_ws=ws, modified_source="const a = 1;\n", language="javascript", settings=settings
    ) is True
    assert await nightshift_jobs._verify_trial_in_sandbox(
        disposable_ws=ws, modified_source="a = 1\n", language="python", settings=settings
    ) is True
    assert seen_images == [
        rqca_agent._PINNED_OFFICIAL_IMAGE_DIGESTS["node:20-slim"],
        rqca_agent._PINNED_OFFICIAL_IMAGE_DIGESTS["python:3.11-slim"],
    ]
    for img in seen_images:
        assert "@sha256:" in img


def test_local_artifact_store_roundtrip_tamper_and_legal_hold(tmp_path: Path) -> None:
    base_settings = load_settings()
    lite_settings = replace(
        base_settings,
        delivery_dir=tmp_path,
        object_storage_enabled=False,
        object_storage_local_fallback_enabled=True,
        environment="development",
    )
    assert local_artifact_store.local_fallback_active(lite_settings) is True
    assert local_artifact_store.local_fallback_active(replace(lite_settings, environment="production")) is False
    assert local_artifact_store.local_fallback_active(replace(lite_settings, object_storage_enabled=True)) is False
    assert local_artifact_store.local_fallback_active(
        replace(lite_settings, object_storage_local_fallback_enabled=False)
    ) is False
    with pytest.raises(RuntimeError):
        local_artifact_store.put_local_object(
            replace(lite_settings, object_storage_enabled=True), key="missions/m/a.txt", body=b"x"
        )

    for bad_key in ("", "../escape.txt", "a/../escape.txt", "bad\x00key.txt"):
        with pytest.raises(ValueError):
            local_artifact_store.put_local_object(lite_settings, key=bad_key, body=b"bad")

    assert local_artifact_store.get_local_object(lite_settings, "missions/m-1/missing.txt") is None
    assert local_artifact_store.list_local_audit_artifacts(lite_settings, "m-empty") == []

    stored = local_artifact_store.put_local_object(
        lite_settings,
        key="missions/m-1/artifacts/a-1.txt",
        body=b"verified text payload",
        content_type="text/plain",
        metadata={"mission-id": "m-1"},
    )
    assert stored["backend"] == "local_fs"
    loaded = local_artifact_store.get_local_object(
        lite_settings,
        "missions/m-1/artifacts/a-1.txt",
        expected_sha256=stored["content_sha256"],
    )
    assert loaded is not None
    assert loaded[0] == b"verified text payload"
    assert local_artifact_store.get_local_object(lite_settings, "missions/m-1/artifacts/a-1.txt") is not None

    # Sidecar fallback + tamper detection fails closed
    Path(stored["path"]).write_bytes(b"corrupted payload")
    with pytest.raises(ValueError, match="SHA-256 verification failed"):
        local_artifact_store.get_local_object(
            lite_settings, "missions/m-1/artifacts/a-1.txt", expected_sha256=stored["content_sha256"]
        )

    # Legal hold blocks overwrite on failed audit report, passes non-hold report
    ok_rep = local_artifact_store.put_local_audit_report(
        lite_settings, "m-1", "aud-ok-1", "PASS", {"verdict": "PASS"}, datetime.now(UTC).isoformat()
    )
    assert ok_rep["legal_hold"] is False
    rep = local_artifact_store.put_local_audit_report(
        lite_settings, "m-1", "aud-fail-1", "FAIL", {"verdict": "FAIL"}, datetime.now(UTC).isoformat()
    )
    assert rep["legal_hold"] is True
    with pytest.raises(PermissionError, match="legal-hold"):
        local_artifact_store.put_local_object(lite_settings, key=rep["key"], body=b"{}")
    listed = local_artifact_store.list_local_audit_artifacts(lite_settings, "m-1", limit=10)
    assert len(listed) == 2
    assert listed[0]["bucket"] == "local_fs"


@pytest.mark.asyncio
async def test_hydrate_local_fs_build_artifact_and_offload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lite_settings = replace(
        load_settings(),
        delivery_dir=tmp_path,
        object_storage_enabled=False,
        object_storage_local_fallback_enabled=True,
        object_storage_size_threshold_bytes=64,
        environment="development",
    )
    captured_params: list[Any] = []

    class FakeCursor:
        def execute(self, _sql: str, params: tuple[Any, ...]) -> None:
            captured_params.extend(params)

        def fetchone(self) -> tuple[Any, ...]:
            now = datetime.now(UTC)
            return (
                captured_params[0], captured_params[1], captured_params[2], captured_params[3],
                captured_params[4], captured_params[5], captured_params[6], captured_params[7],
                captured_params[8], {}, {}, "", captured_params[12], now, now,
            )

        def __enter__(self) -> FakeCursor:
            return self

        def __exit__(self, *args: object) -> None:
            return None

    class FakeConn:
        def cursor(self) -> FakeCursor:
            return FakeCursor()

        def __enter__(self) -> FakeConn:
            return self

        def __exit__(self, *args: object) -> None:
            return None

    monkeypatch.setattr(storage_artifacts, "get_connection", lambda: FakeConn())
    big_text = "x" * 200
    rec = storage_artifacts.upsert_build_artifact(
        lite_settings, "m-lite", "art-1", "source_bundle", "delivery", "verified", "postgres",
        None, None, len(big_text), {}, {}, "", big_text, datetime.now(UTC).isoformat(),
    )
    assert rec["storage_backend"] == "local_fs"
    assert rec["artifact_text"] is None
    hydrated = await internal_audits._hydrate_local_fs_build_artifact(lite_settings, rec)
    assert hydrated["artifact_text"] == big_text


def test_milvus_and_knowledge_pack_worker_clean_company_lite_degradation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lite_settings = replace(load_settings(), milvus_enabled=False, neo4j_enabled=False, qdrant_enabled=True)
    monkeypatch.setattr(
        milvus_store, "_client", lambda _s: (_ for _ in ()).throw(AssertionError("Milvus disabled"))
    )
    milvus_store.upsert_knowledge(
        lite_settings, "m-1", "k-1", {"combined_text": "hi"}, datetime.now(UTC).isoformat()
    )

    fake_store = MagicMock()
    fake_store.list_jobs.side_effect = [
        [
            {"job_id": "j-milvus", "target_store": "milvus", "doc_version_id": "dv1", "retry_count": 0},
            {"job_id": "j-neo4j", "target_store": "neo4j", "doc_version_id": "dv1", "retry_count": 0},
        ],
        [],
    ]
    del fake_store.claim_pending_jobs
    stats = knowledge_pack_worker.process_pending_jobs(fake_store, settings=lite_settings)
    assert stats["skipped"] == 2
    assert stats["processed"] == 0
    assert stats["dead_letter"] == 0
    fake_store.update_job_state.assert_not_called()


@pytest.mark.asyncio
async def test_nightshift_budget_routing_sovereignty_and_reservations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = load_settings()
    ollama_route = nightshift_budget.resolve_nightshift_llm_route(
        settings=settings, routing_mode="local_ollama", agent_id="AGENT-05-SECURITY", ollama_model="qwen2.5-coder:14b"
    )
    assert ollama_route["provider"] == "ollama"
    assert ollama_route["model"] == "qwen2.5-coder:14b"
    assert ollama_route["marginal_cost_zero"] is True

    regulated_route = nightshift_budget.resolve_nightshift_llm_route(
        settings=settings, routing_mode="tiered_standard", agent_id="AGENT-05-SECURITY",
        project_data_classification="TIER_3_REGULATED",
    )
    assert regulated_route["provider"] == "ollama"
    assert regulated_route["routing_mode"] == "local_ollama"

    std_route = nightshift_budget.resolve_nightshift_llm_route(
        settings=settings, routing_mode="tiered_standard", agent_id="AGENT-05-SECURITY"
    )
    assert std_route["routing_mode"] == "tiered_standard"

    economy_route = nightshift_budget.resolve_nightshift_llm_route(
        settings=settings, routing_mode="invalid_mode", agent_id="AGENT-05-SECURITY"
    )
    assert economy_route["model"] in {"gemini-4-hydrogen", "gpt-6-luna", "claude-haiku-5-5"}

    sys_mid = "system-nightshift-nsr-budget1"
    async with nightshift_budget.bind_nightshift_budget_context(
        settings=settings, system_mission_id=sys_mid, allocated_cap_usd=0.45,
        routing_mode="tier4_economy", project_data_classification="TIER_3_REGULATED",
    ) as ctx:
        assert ctx["sovereignty_local_only"] is True
        assert current_mission_id.get() == sys_mid
        assert current_data_classification.get() == "TIER_3_REGULATED"
        assert has_mission_spend_policy(sys_mid) is True

    async with nightshift_budget.bind_nightshift_budget_context(
        settings=settings, system_mission_id=sys_mid, allocated_cap_usd=0.45, routing_mode="tier4_economy"
    ) as ctx2:
        assert ctx2["sovereignty_local_only"] is False
        assert has_mission_spend_policy(sys_mid) is True

    monkeypatch.setattr(
        nightshift_budget, "get_mission_token_usage",
        AsyncMock(return_value={"estimated_cost_usd": 0.12, "total_tokens": 1200, "call_count": 2}),
    )
    cfo = await nightshift_budget.summarize_nightshift_cfo_spend(
        settings=settings, system_mission_id=sys_mid, allocated_cap_usd=0.45, routing_mode="tier4_economy"
    )
    assert cfo["spent_usd"] == pytest.approx(0.12)
    assert has_mission_spend_policy(sys_mid) is False


@pytest.mark.asyncio
async def test_nightshift_five_disposable_worktree_jobs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = replace(load_settings(), workspace_root=tmp_path)
    ws = MissionWorkspace.create_from_files(
        {
            "requirements.txt": b"pypdf==6.0.0\nslugify\n",
            "app.py": (
                b"from slugify import slugify\n"
                b"API_SECRET = 'supersecretkey123456'\n"
                b"print(slugify('Hello World'))\n"
            ),
            "LICENSE": b"GNU AFFERO GENERAL PUBLIC LICENSE AGPL-3.0\n",
        },
        root=tmp_path,
        settings=settings,
    )
    head = ws.current_head()
    disp_ws, disp_root = nightshift_jobs.create_disposable_nightshift_worktree(
        source_ws=ws, target_commit=head, run_id="nsr-jobs1", settings=settings
    )
    try:
        gen_out, lang = nightshift_jobs._collect_workspace_generated_output(disp_ws)
        assert lang == "python"

        j1 = nightshift_jobs.run_cve_and_dep_hygiene_job(run_id="nsr-jobs1", generated_output=gen_out, language=lang)
        assert len(j1) == 1
        assert j1[0]["severity"] == "critical"
        assert nightshift_jobs.run_cve_and_dep_hygiene_job(
            run_id="nsr-clean", generated_output={"files": [], "generated_code": ""}, language="python"
        ) == []

        monkeypatch.setattr(
            nightshift_jobs,
            "run_in_sandbox",
            AsyncMock(
                return_value=SandboxResult(
                    exit_code=0, stdout="", stderr="", timed_out=False,
                    timeout_seconds=20, memory_limit_mb=256, base_image="python:3.12-slim",
                )
            ),
        )
        j2 = await nightshift_jobs.run_dep_absorption_trial_job(
            run_id="nsr-jobs1", disposable_ws=disp_ws, generated_output=gen_out,
            language=lang, settings=settings, allow_llm=False,
        )
        assert len(j2) == 1
        assert j2[0]["proposal_kind"] == "dep_absorption_patch"
        assert "def slugify" in (j2[0]["proposed_patch_text"] or "")

        monkeypatch.setattr(nightshift_jobs, "run_in_sandbox", lambda **_kw: {"verdict": "PASS"})
        assert await nightshift_jobs._verify_trial_in_sandbox(
            disposable_ws=disp_ws, modified_source="const x = 1;\n", language="javascript", settings=settings
        ) is True
        monkeypatch.setattr(nightshift_jobs, "run_in_sandbox", MagicMock(side_effect=RuntimeError("no docker")))
        assert await nightshift_jobs._verify_trial_in_sandbox(
            disposable_ws=disp_ws, modified_source="x = 1\n", language="python", settings=settings
        ) is False

        monkeypatch.setattr(
            nightshift_jobs, "run_security_qc_audit",
            AsyncMock(return_value={"findings": [{"id": "SEC-1", "severity": "HIGH"}], "remediation_actions": ["fix"]}),
        )
        j3 = await nightshift_jobs.run_security_and_license_job(
            run_id="nsr-jobs1", generated_output=gen_out, language=lang,
            build_tier="enterprise_grade", allow_llm=True,
        )
        assert len(j3) == 1
        assert j3[0]["severity"] in {"high", "critical"}

        rec = record_sample_workflow(
            project_id="proj-1", workflow_name="checkout",
            steps=[{"action": "click", "target": {"role": "button", "label": "Pay Now"}}],
            expected_outcomes={"ui_text_contains": "Confirmed"},
            fixture_identity="fix-1", consent_granted=True,
        )
        j4 = nightshift_jobs.run_workflow_replay_job(
            recordings=[rec], available_controls=[{"role": "button", "label": "Cancel"}]
        )
        assert len(j4) == 1
        j4_exec = nightshift_jobs.run_workflow_replay_job(
            recordings=[rec],
            execution_results_by_id={rec["recording_id"]: {"ui_text": "Error 500"}},
            available_controls=[{"role": "button", "label": "Pay Now"}],
        )
        assert len(j4_exec) == 1

        issue = intake_sanitized_issue_report(
            project_id="proj-1", release_version="1.0.0",
            summary="Crash on null email user@example.com", steps_to_reproduce=["Submit empty form"],
        )
        j5 = nightshift_jobs.run_issue_reproduction_job(
            open_issues=[issue], source_ws=ws, release_commit=head,
            disposable_root=disp_root,
            repro_runner=lambda _w: {"reproduced": True, "failing_case": "test_empty_form"},
        )
        assert len(j5) == 1
        assert j5[0]["proposal_kind"] == "bug_fix_change_order"
    finally:
        nightshift_jobs.cleanup_disposable_nightshift_root(disp_root)
    assert not disp_root.exists()


def test_storage_nightshift_full_crud_and_budget_lock(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = load_settings()
    default_pol = storage_nightshift.default_nightshift_policy("Proj Alpha", settings=settings)
    assert default_pol["enabled"] is False
    assert default_pol["project_id"] == "project-proj-alpha"

    with pytest.raises(ValueError, match="Manual reproduction"):
        storage_nightshift.upsert_nightshift_policy(
            settings, project_id="proj-alpha", enabled=True, manual_path_verified=False
        )
    with pytest.raises(ValueError, match="routing_mode"):
        storage_nightshift.upsert_nightshift_policy(
            settings, project_id="proj-alpha", enabled=False, routing_mode="bad"
        )
    with pytest.raises(ValueError, match="Invalid proposal decision"):
        storage_nightshift.update_nightshift_proposal_decision(
            settings, proposal_id="nsp-1", state="invalid", decided_by="cto"
        )

    now = datetime.now(UTC)
    pol_row = (
        "project-proj-alpha", True, True, "0 2 * * *", "UTC", 0.5, 2.5,
        "tier4_economy", None, '["cve_dep_hygiene"]', True, False, '["suppressed-fp"]', now, now, now, now,
    )
    run_row = (
        "nsr-1", "system-nightshift-nsr-1", "project-proj-alpha", "v1", "abc123",
        "tier4_economy", 0.35, 0.05, "completed", '{"ok":true}', now, now,
    )
    prop_row = (
        "nsp-1", "nsr-1", "project-proj-alpha", "v1", "abc123", "fp-1", "cve_dep_hygiene",
        "high", "Title", "Summary", "AGENT-39-DEPABS", '{"k":1}', None, 0.25, 0.05,
        "pending_cto", None, "cto", now, "hmac-1", now, now,
    )
    fake_cursor = MagicMock()
    fake_cursor.fetchone.side_effect = [
        None,  # get_nightshift_policy -> default
        pol_row,  # get_nightshift_policy -> row
        pol_row,  # upsert_nightshift_policy
        # create_nightshift_run_with_budget_lock: policy, rolling 24h ledger, 24h run, 7d ledger, 7d run, insert run
        pol_row, (0.15, True), (0.10,), (0.40, True), (0.30,), run_row,
        run_row,  # finalize_nightshift_run
        ('["suppressed-fp"]',),  # insert_nightshift_proposal suppressed check -> suppressed!
        ("[]",), None, prop_row,  # insert_nightshift_proposal -> inserted
        prop_row,  # get_nightshift_proposal
        prop_row,  # update_nightshift_proposal_decision
        (2, 1, 1), (1, 0.5, 2.5), (0.12, 0.45, 1),  # get_nightshift_global_digest
    ]
    fake_cursor.fetchall.side_effect = [
        [pol_row],  # list_due_nightshift_policies
        [prop_row],  # list_nightshift_proposals
    ]

    class DummyConn:
        @contextmanager
        def transaction(self):
            yield

        @contextmanager
        def cursor(self):
            yield fake_cursor

        def __enter__(self):
            return self

        def __exit__(self, *args: object):
            return None

    monkeypatch.setattr(storage_nightshift, "get_connection", lambda: DummyConn())
    monkeypatch.setattr(storage_nightshift, "get_read_connection", lambda: DummyConn())

    assert storage_nightshift.get_nightshift_policy(settings, "proj-alpha")["enabled"] is False
    assert storage_nightshift.get_nightshift_policy(settings, "proj-alpha")["enabled"] is True
    assert storage_nightshift.upsert_nightshift_policy(
        settings, project_id="proj-alpha", enabled=True, manual_path_verified=True
    )["enabled"] is True
    assert len(storage_nightshift.list_due_nightshift_policies(settings)) == 1

    created_run, snap = storage_nightshift.create_nightshift_run_with_budget_lock(
        settings, project_id="proj-alpha", base_version_id="v1", base_git_commit="abc123"
    )
    assert created_run["run_id"] == "nsr-1"
    assert snap["allocated_cap_usd"] == pytest.approx(0.35)
    assert storage_nightshift.finalize_nightshift_run(
        settings, run_id="nsr-1", project_id="proj-alpha", status="completed", spent_usd=0.05, jobs_summary={"ok": True}
    ) is not None

    # Suppressed non-critical fingerprint returns None
    assert storage_nightshift.insert_nightshift_proposal(
        settings, run_id="nsr-1", project_id="proj-alpha", finding_fingerprint="suppressed-fp",
        proposal_kind="cve_dep_hygiene", severity="medium", title="T", summary="S", agent_id="A",
    ) is None
    inserted = storage_nightshift.insert_nightshift_proposal(
        settings, run_id="nsr-1", project_id="proj-alpha", finding_fingerprint="fp-1",
        proposal_kind="cve_dep_hygiene", severity="high", title="T", summary="S", agent_id="A",
    )
    assert inserted is not None and inserted["proposal_id"] == "nsp-1"
    assert storage_nightshift.get_nightshift_proposal(settings, "nsp-1") is not None
    assert len(storage_nightshift.list_nightshift_proposals(settings, project_id="proj-alpha", state="pending_cto")) == 1
    assert storage_nightshift.update_nightshift_proposal_decision(
        settings, proposal_id="nsp-1", state="dismissed", decided_by="cto", suppress_fingerprint=True
    ) is not None
    digest = storage_nightshift.get_nightshift_global_digest(settings)
    assert digest["pending_proposals_count"] == 2
    assert digest["budget_capped_runs_24h"] == 1


@pytest.mark.asyncio
async def test_nightshift_scheduler_routes_and_gateway_end_to_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import orchestrator.main as _main

    settings = replace(load_settings(), workspace_root=tmp_path, nightshift_scheduler_enabled=True)
    app = FastAPI()
    app.state.settings = settings
    app.state.redis = None
    monkeypatch.setattr(_main, "_ensure_db_ready", AsyncMock(return_value=(True, True)))

    ws = MissionWorkspace.create_from_files(
        {"requirements.txt": b"pypdf==6.0.0\n", "main.py": b"API_SECRET = 'supersecretkey123456'\n"},
        root=tmp_path,
        settings=settings,
    )
    head = ws.current_head()

    # Active daytime mission yielding + emergency stop checks
    monkeypatch.setattr(
        nightshift_scheduler.storage,
        "list_missions_summary",
        lambda _s, limit=50, exclude_system=True: [
            MissionRecord(
                mission_id="mission-live-1", prompt="run", requested_target_language="python",
                state=MissionState.running, metadata={}, created_at=datetime.now(UTC), updated_at=datetime.now(UTC),
            )
        ],
    )
    assert nightshift_scheduler.has_active_daytime_missions(settings) is True

    monkeypatch.setattr(
        storage_nightshift, "get_nightshift_policy",
        lambda _s, pid: {**storage_nightshift.default_nightshift_policy(pid, _s), "emergency_stopped": True},
    )
    stopped_res = await nightshift_scheduler.execute_project_nightshift_run(app, project_id="proj-e2e")
    assert stopped_res["reason"] == "emergency_stopped"

    monkeypatch.setattr(
        storage_nightshift, "get_nightshift_policy",
        lambda _s, pid: {
            **storage_nightshift.default_nightshift_policy(pid, _s),
            "enabled": True, "manual_path_verified": True,
            "enabled_jobs": ["cve_dep_hygiene", "security_license_scan"],
        },
    )
    yield_res = await nightshift_scheduler.execute_project_nightshift_run(app, project_id="proj-e2e")
    assert yield_res["reason"] == "yielded_to_active_missions"

    monkeypatch.setattr(nightshift_scheduler.storage_projects, "list_accepted_versions", lambda _s, _p, limit=10: [])
    no_ws_res = await nightshift_scheduler.execute_project_nightshift_run(
        app, project_id="proj-e2e", ignore_active_missions=True
    )
    assert no_ws_res["reason"] == "no_accepted_workspace"

    monkeypatch.setattr(
        nightshift_scheduler.storage_projects, "list_accepted_versions",
        lambda _s, _p, limit=10: [
            {"version_id": "ver-bad", "workspace_id": "nonexistent-ws", "git_commit": head},
            {"version_id": "ver-1", "workspace_id": ws.workspace_id, "git_commit": head},
        ],
    )
    monkeypatch.setattr(
        storage_nightshift, "create_nightshift_run_with_budget_lock",
        lambda _s, **kw: (
            {
                "run_id": "nsr-e2e1", "system_mission_id": "system-nightshift-nsr-e2e1",
                "project_id": kw["project_id"], "base_version_id": "ver-1", "base_git_commit": head,
                "routing_mode": "local_ollama", "allocated_cap_usd": 0.5, "spent_usd": 0.0,
                "status": "running", "jobs_summary": {}, "started_at": datetime.now(UTC).isoformat(), "completed_at": None,
            },
            {"allocated_cap_usd": 0.5},
        ),
    )
    monkeypatch.setattr(
        nightshift_scheduler.storage_projects, "get_accepted_version", lambda *_a: None
    )
    monkeypatch.setattr(
        nightshift_scheduler.storage_epics, "list_workflow_recordings", lambda *_a, **_k: []
    )
    saved_proposals: list[dict[str, Any]] = []

    def _fake_insert_prop(_s: Any, **kw: Any) -> dict[str, Any]:
        rec = {"proposal_id": f"nsp-{len(saved_proposals) + 1}", "state": "pending_cto", **kw}
        saved_proposals.append(rec)
        return rec

    monkeypatch.setattr(storage_nightshift, "insert_nightshift_proposal", _fake_insert_prop)
    monkeypatch.setattr(
        storage_nightshift, "finalize_nightshift_run",
        lambda _s, **kw: {"run_id": kw["run_id"], "status": kw["status"]},
    )

    outcome = await nightshift_scheduler.execute_project_nightshift_run(
        app, project_id="proj-e2e", ignore_active_missions=True
    )
    assert outcome["executed"] is True
    assert outcome["read_only"] is True
    assert len(saved_proposals) >= 1

    # Exercise all 5 jobs + audit action + failure fallback in execute_project_nightshift_run
    monkeypatch.setattr(
        storage_nightshift, "get_nightshift_policy",
        lambda _s, pid: {
            **storage_nightshift.default_nightshift_policy(pid, _s),
            "enabled": True, "manual_path_verified": True,
            "enabled_jobs": list(storage_nightshift.DEFAULT_ENABLED_JOBS),
        },
    )
    audit_spy = create_autospec(
        nightshift_scheduler.audit_events.record_support_agent_action,
        spec_set=True,
    )
    audit_spy.return_value = {"event_id": "evt-ns-1"}
    monkeypatch.setattr(nightshift_scheduler.audit_events, "record_support_agent_action", audit_spy)
    rec_e2e = record_sample_workflow(
        project_id="proj-e2e", workflow_name="login",
        steps=[{"action": "click", "target": {"role": "button", "label": "Sign In"}}],
        expected_outcomes={"ui_text_contains": "Welcome"}, fixture_identity="f1", consent_granted=True,
    )
    issue_e2e = intake_sanitized_issue_report(
        project_id="proj-e2e", release_version="1.0.0", summary="Bug", steps_to_reproduce=["Click"],
    )
    all5 = await nightshift_scheduler.execute_project_nightshift_run(
        app, project_id="proj-e2e", source_ws=ws, target_commit=head,
        workflow_recordings=[rec_e2e], open_issues=[issue_e2e],
        repro_runner=lambda _w: {"reproduced": True, "failing_case": "test_login"},
        ignore_active_missions=True,
    )
    assert all5["executed"] is True
    audit_spy.assert_awaited_once()
    audit_call = audit_spy.await_args
    assert audit_call.args[0] is app
    assert audit_call.kwargs["mission_id"] == "system-nightshift-nsr-e2e1"
    assert audit_call.kwargs["agent_id"] == "AGENT-04-ACCOUNTANT"
    assert audit_call.kwargs["event_type"] == "NIGHTSHIFT_RUN_COMPLETED"

    monkeypatch.setattr(
        storage_nightshift, "create_nightshift_run_with_budget_lock",
        lambda _s, **kw: (
            {
                "run_id": "nsr-cap", "system_mission_id": "system-nightshift-nsr-cap",
                "project_id": kw["project_id"], "base_version_id": "ver-1", "base_git_commit": head,
                "routing_mode": "tier4_economy", "allocated_cap_usd": 0.0, "spent_usd": 0.0,
                "status": "running", "jobs_summary": {}, "started_at": datetime.now(UTC).isoformat(), "completed_at": None,
            },
            {"allocated_cap_usd": 0.0},
        ),
    )
    capped_out = await nightshift_scheduler.execute_project_nightshift_run(
        app, project_id="proj-e2e", source_ws=ws, target_commit=head, ignore_active_missions=True
    )
    assert capped_out["run"]["status"] == "budget_capped"

    orig_create = nightshift_scheduler.create_disposable_nightshift_worktree
    monkeypatch.setattr(
        nightshift_scheduler, "create_disposable_nightshift_worktree",
        MagicMock(side_effect=RuntimeError("disk full")),
    )
    failed_out = await nightshift_scheduler.execute_project_nightshift_run(
        app, project_id="proj-e2e", source_ws=ws, target_commit=head, ignore_active_missions=True
    )
    assert failed_out["executed"] is False and failed_out["reason"] == "run_failed"
    monkeypatch.setattr(nightshift_scheduler, "create_disposable_nightshift_worktree", orig_create)

    # Orchestrator Night Shift routes
    req = MagicMock()
    req.app = app
    auth = AuthContext(api_key="test-key", roles={"admin", "mutate"}, operator_id="cto")

    with pytest.raises(HTTPException) as exc400:
        await nightshift_routes.get_project_nightshift_policy(req, "../bad", auth)
    assert exc400.value.status_code == 400

    pol_resp = await nightshift_routes.get_project_nightshift_policy(req, "proj-e2e", auth)
    assert pol_resp["project_id"] == "project-proj-e2e"

    monkeypatch.setattr(storage_nightshift, "upsert_nightshift_policy", lambda _s, **kw: {**kw})
    up_resp = await nightshift_routes.put_project_nightshift_policy(
        req, "proj-e2e", nightshift_routes.NightShiftPolicyUpsertRequest(enabled=True, manual_path_verified=True), auth
    )
    assert up_resp["enabled"] is True

    dry_resp = await nightshift_routes.trigger_project_nightshift_dry_run(req, "proj-e2e", auth)
    assert dry_resp["executed"] is True

    monkeypatch.setattr(
        storage_nightshift, "get_nightshift_global_digest",
        lambda _s: {
            "scheduler_enabled": True, "enabled_projects_count": 1, "pending_proposals_count": 2,
            "high_critical_pending_count": 1, "approved_missions_count": 0, "spent_24h_usd": 0.1,
            "spent_7d_usd": 0.4, "total_nightly_cap_usd": 0.5, "total_weekly_cap_usd": 2.5,
            "budget_capped_runs_24h": 1,
        },
    )
    monkeypatch.setattr(storage_nightshift, "list_nightshift_proposals", lambda _s, **kw: saved_proposals)
    inbox_resp = await nightshift_routes.get_nightshift_inbox(
        req, project_id="proj-e2e", state="pending_cto", limit=25, _=auth
    )
    assert len(inbox_resp["proposals"]) >= 1

    alerts: list[dict[str, Any]] = []
    await nightshift_routes.append_nightshift_operational_alerts(app, alerts, ack_states={})
    assert {a["alert_id"] for a in alerts} == {"nightshift-proposals-pending", "nightshift-budget-cap-reached"}

    monkeypatch.setattr(storage_nightshift, "get_nightshift_proposal", lambda _s, _id: saved_proposals[0])
    monkeypatch.setattr(
        nightshift_routes, "create_mission",
        AsyncMock(
            return_value=MissionRecord(
                mission_id="mission-fix-001", prompt="fix", requested_target_language="python",
                state=MissionState.queued, metadata={}, created_at=datetime.now(UTC), updated_at=datetime.now(UTC),
            )
        ),
    )
    monkeypatch.setattr(
        storage_nightshift, "update_nightshift_proposal_decision",
        lambda _s, **kw: {**saved_proposals[0], "state": kw["state"], "spawned_mission_id": kw.get("spawned_mission_id")},
    )
    approved = await nightshift_routes.approve_nightshift_proposal(
        req, "nsp-1", nightshift_routes.ProposalApproveRequest(decided_by="cto", operator_note="Ship cleanly"), _auth=auth
    )
    assert approved["spawned_mission_id"] == "mission-fix-001"

    dismissed = await nightshift_routes.dismiss_nightshift_proposal(
        req, "nsp-1", nightshift_routes.ProposalDismissRequest(action="snoozed", decided_by="cto"), _=auth
    )
    assert dismissed["proposal"]["state"] == "snoozed"

    # Scheduler loop single tick cancellation test
    sleep_calls = 0

    async def _fast_sleep(_sec: float) -> None:
        nonlocal sleep_calls
        sleep_calls += 1
        if sleep_calls > 1:
            raise asyncio.CancelledError()

    @asynccontextmanager
    async def _fake_lease(*_a: Any, **_kw: Any):
        yield types.SimpleNamespace(acquired=True, mode="redis")

    app.state.redis = MagicMock()
    monkeypatch.setattr(nightshift_scheduler.asyncio, "sleep", _fast_sleep)
    monkeypatch.setattr(nightshift_scheduler, "acquire_distributed_lease", _fake_lease)
    monkeypatch.setattr(nightshift_scheduler, "renew_distributed_lease", AsyncMock(return_value=True))
    monkeypatch.setattr(nightshift_scheduler, "ensure_runtime_ready", AsyncMock(return_value=(True, True)))
    monkeypatch.setattr(
        storage_nightshift, "list_due_nightshift_policies",
        lambda *_a, **_kw: [{"project_id": "proj-e2e"}],
    )
    monkeypatch.setattr(nightshift_scheduler, "execute_project_nightshift_run", AsyncMock(return_value={"executed": True}))
    with pytest.raises(asyncio.CancelledError):
        await nightshift_scheduler.nightshift_scheduler_loop(app)

    # API Gateway Night Shift proxy router tests
    fake_gw = types.SimpleNamespace(
        _require_operator_access=lambda **_kw: None,
        _require_mutation_access=lambda **_kw: None,
        _validate_path_identifier=lambda v, _n: v,
        _caller_identity_headers=lambda **_kw: {"X-Operator-Id": "cto"},
    )
    monkeypatch.setattr(gw_nightshift, "_gw", lambda: fake_gw)
    monkeypatch.setattr(gw_nightshift, "call_proxy_get_with_identity", AsyncMock(return_value={"ok": True}))
    monkeypatch.setattr(gw_nightshift, "call_proxy_post_with_identity", AsyncMock(return_value={"ok": True}))

    router = gw_nightshift.build_nightshift_router()
    assert len(router.routes) == 6
    assert (await gw_nightshift.get_project_nightshift_policy("p1"))["ok"] is True
    assert (await gw_nightshift.put_project_nightshift_policy("p1", gw_nightshift.NightShiftPolicyBody()))["ok"] is True
    assert (await gw_nightshift.trigger_project_nightshift_dry_run("p1"))["ok"] is True
    assert (await gw_nightshift.get_nightshift_inbox(project_id="p1", state="pending_cto", limit=20))["ok"] is True
    assert (await gw_nightshift.approve_nightshift_proposal("nsp-1", gw_nightshift.ProposalApproveBody()))["ok"] is True
    assert (await gw_nightshift.dismiss_nightshift_proposal("nsp-1", gw_nightshift.ProposalDismissBody()))["ok"] is True


@pytest.mark.asyncio
async def test_nightshift_keeps_the_chosen_routing_mode() -> None:
    async with nightshift_budget.bind_nightshift_budget_context(
        settings=load_settings(), system_mission_id="system-mode", allocated_cap_usd=1.0,
        routing_mode="standard",
    ) as bound:
        assert bound["effective_routing_mode"] == "standard"


@pytest.mark.asyncio
@pytest.mark.parametrize(("mode", "expected"), [("local_ollama", 0), ("tier4_economy", 2)])
async def test_only_local_models_may_have_no_known_price(
    monkeypatch: pytest.MonkeyPatch, mode: str, expected: int
) -> None:
    seen: list[dict[str, Any]] = []
    monkeypatch.setattr(
        nightshift_budget, "get_mission_token_usage",
        AsyncMock(return_value={"unknown_pricing_count": 2}),
    )
    evaluate = nightshift_budget.evaluate_mission_budget_status

    def record(usage: dict[str, Any], **kwargs: Any) -> Any:
        seen.append(usage)
        return evaluate(usage, **kwargs)

    monkeypatch.setattr(nightshift_budget, "evaluate_mission_budget_status", record)
    await nightshift_budget.summarize_nightshift_cfo_spend(
        settings=load_settings(), system_mission_id="s", allocated_cap_usd=1.0, routing_mode=mode
    )
    assert seen[0]["unknown_pricing_count"] == expected


def test_retention_deadline_treats_a_missing_timezone_as_utc() -> None:
    deadline = local_artifact_store._retention_deadline_iso
    assert deadline("2026-01-01T00:00:00", 2) == "2026-01-03T00:00:00+00:00"
    assert deadline("2026-01-01T00:00:00+05:00", 1) == "2026-01-02T00:00:00+05:00"


def test_damaged_sidecar_does_not_block_a_new_write(tmp_path: Path) -> None:
    settings = replace(
        load_settings(), object_storage_enabled=False, object_storage_local_fallback_enabled=True,
        delivery_dir=tmp_path, environment="development",
    )
    first = local_artifact_store.put_local_object(settings, key="a/b.txt", body=b"one")
    Path(f"{first['path']}.meta.json").write_text("[]", encoding="utf-8")
    local_artifact_store.put_local_object(settings, key="a/b.txt", body=b"two")
    assert b"".join(local_artifact_store.iter_local_object_chunks(settings, "a/b.txt")) == b"two"
    with pytest.raises(ValueError, match="SHA-256"):
        list(
            local_artifact_store.iter_local_object_chunks(
                settings, "a/b.txt", expected_sha256="0" * 64
            )
        )


def test_local_artifact_store_truthy_stored_at_and_hmac_verification(tmp_path: Path) -> None:
    import json

    # 1) _is_truthy handles truthy and falsy string/None values accurately
    for truthy in ("true", "1", "yes", "on", " TRUE "):
        assert local_artifact_store._is_truthy(truthy) is True
    for falsy in ("false", "0", "", None, "no"):
        assert local_artifact_store._is_truthy(falsy) is False

    # 2) list_local_audit_artifacts preserves sidecar stored_at over filesystem mtime
    settings = replace(
        load_settings(),
        delivery_dir=tmp_path,
        object_storage_enabled=False,
        object_storage_local_fallback_enabled=True,
        environment="development",
    )
    rep = local_artifact_store.put_local_audit_report(
        settings, "m-stored-at", "aud-ts-1", "PASS", {"verdict": "PASS"}, "2025-01-02T03:04:05+00:00"
    )
    meta_path = Path(f"{rep['path']}.meta.json")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    explicit_stored_at = "2024-06-15T12:34:56+00:00"
    meta["stored_at"] = explicit_stored_at
    meta_path.write_text(json.dumps(meta), encoding="utf-8")

    listed = local_artifact_store.list_local_audit_artifacts(settings, "m-stored-at", limit=10)
    assert len(listed) == 1
    assert listed[0]["last_modified"] == explicit_stored_at

    # 3) _verify_sidecar_hmac returns (True, None) for valid signature and rejects tampering
    unsigned = {"content_sha256": "a" * 64, "stored_at": explicit_stored_at}
    key = "unit-test-hmac-secret"
    signed = {
        **unsigned,
        "meta_hmac_sha256": local_artifact_store._compute_meta_hmac(unsigned, key),
    }
    assert local_artifact_store._verify_sidecar_hmac(signed, key) == (True, None)
    tampered = {**signed, "content_sha256": "b" * 64}
    assert local_artifact_store._verify_sidecar_hmac(tampered, key) == (False, "hmac_mismatch")

