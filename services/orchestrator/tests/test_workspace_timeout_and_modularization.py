"""Unit tests for workspace git timeouts, TRY400 logging, and modularization parity."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import orchestrator.main as _orchestrator_main  # initializes auth deps before routes
import pytest
from orchestrator import (
    indexer_ast_extractors,
    indexer_dependency_graph,
    workspace,
    workspace_archive,
    workspace_git,
    workspace_indexer,
    workspace_versions,
)
from orchestrator.mission_flow_v2 import (
    delivery_artifacts,
    delivery_docs_and_exports,
    phases_delivery,
)
from orchestrator.routes import (
    internal,
    internal_admin,
    internal_audits,
    internal_knowledge,
    internal_logicnodes,
    internal_missions,
    internal_workspaces,
)


def test_run_git_passes_default_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, object] = {}

    def _fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        captured["cmd"] = cmd
        captured["timeout"] = kwargs.get("timeout")
        return subprocess.CompletedProcess(cmd, 0, stdout="ok\n", stderr="")

    monkeypatch.delenv("WORKSPACE_GIT_TIMEOUT_SECONDS", raising=False)
    monkeypatch.setattr(subprocess, "run", _fake_run)

    proc = workspace._run_git(tmp_path, ["status", "--porcelain"])
    assert proc.stdout == "ok\n"
    assert captured["timeout"] == workspace.GIT_COMMAND_TIMEOUT_SECONDS
    assert workspace.GIT_COMMAND_TIMEOUT_SECONDS == 60.0


def test_run_git_explicit_and_env_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    observed_timeouts: list[object] = []

    def _fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        observed_timeouts.append(kwargs.get("timeout"))
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", _fake_run)

    # Environment variable override
    monkeypatch.setenv("WORKSPACE_GIT_TIMEOUT_SECONDS", "12.5")
    workspace._run_git(tmp_path, ["rev-parse", "HEAD"])
    assert observed_timeouts[-1] == 12.5

    # Explicit timeout parameter takes precedence over env var
    workspace._run_git(tmp_path, ["rev-parse", "HEAD"], timeout=3.25)
    assert observed_timeouts[-1] == 3.25

    # Invalid / non-positive env value falls back to default constant
    monkeypatch.setenv("WORKSPACE_GIT_TIMEOUT_SECONDS", "not-a-number")
    workspace._run_git(tmp_path, ["rev-parse", "HEAD"])
    assert observed_timeouts[-1] == workspace.GIT_COMMAND_TIMEOUT_SECONDS

    monkeypatch.setenv("WORKSPACE_GIT_TIMEOUT_SECONDS", "-5")
    workspace._run_git(tmp_path, ["rev-parse", "HEAD"])
    assert observed_timeouts[-1] == workspace.GIT_COMMAND_TIMEOUT_SECONDS


def test_run_git_timeout_expired_raises_workspace_error_with_command_and_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _timeout_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=float(kwargs["timeout"]))

    monkeypatch.setattr(subprocess, "run", _timeout_run)

    with pytest.raises(workspace.WorkspaceError) as exc_info:
        workspace._run_git(
            tmp_path,
            ["clone", "--depth", "1", "https://example.test/r.git"],
            timeout=1.5,
        )

    message = str(exc_info.value)
    assert "clone" in message
    assert "1.5s" in message
    assert isinstance(exc_info.value.__cause__, subprocess.TimeoutExpired)


def test_create_from_git_surfaces_timeout_as_workspace_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _timeout_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=float(kwargs["timeout"]))

    monkeypatch.setattr(subprocess, "run", _timeout_run)
    monkeypatch.setenv("WORKSPACE_GIT_ALLOW_PRIVATE_HOSTS", "true")

    with pytest.raises(workspace.WorkspaceError, match="clone.*timed out"):
        workspace.MissionWorkspace.create_from_git(
            "https://example.test/slow-repo.git",
            workspace_id="ws-slow",
            root=tmp_path,
        )


def test_workspace_reexport_and_monkeypatch_parity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected_from_git = (
        "GIT_COMMAND_TIMEOUT_SECONDS",
        "MAX_WORKSPACE_ENTRIES",
        "MAX_WORKSPACE_UNCOMPRESSED_BYTES",
        "WORKSPACE_META_FILENAME",
        "WORKSPACE_INTERNAL_DIR",
        "DEFAULT_SUBDIRECTORY",
        "WorkspaceError",
        "WorkspaceSecurityError",
        "resolve_workspace_root",
        "validate_workspace_id",
        "validate_workspace_rel_path",
        "_ensure_contained_path",
        "_run_git",
        "_validate_git_source",
        "url_to_path_compat",
    )
    for name in expected_from_git:
        assert hasattr(workspace, name), f"workspace missing {name}"
        assert getattr(workspace, name) is getattr(workspace_git, name)

    expected_from_archive = (
        "_validate_zip_entry_name",
        "_detect_common_root_prefix",
        "extract_zip_into_workspace",
        "copy_plain_directory",
        "verify_no_escaping_symlinks",
        "export_workspace_zip_bytes",
        "build_source_bundle_excerpt",
    )
    for name in expected_from_archive:
        assert hasattr(workspace, name), f"workspace missing {name}"
        assert getattr(workspace, name) is getattr(workspace_archive, name)

    expected_from_versions = (
        "workspace_from_mission_metadata",
        "resolve_prior_mission_workspace_id",
        "bind_mission_workspace",
        "ensure_mission_workspace",
        "_is_synthetic_generated_placeholder",
        "_baseline_file_set",
        "sync_generated_output_to_workspace",
        "build_version_restore_plan",
    )
    for name in expected_from_versions:
        assert hasattr(workspace, name), f"workspace missing {name}"
        assert getattr(workspace, name) is getattr(workspace_versions, name)

    # Dynamic monkeypatch safety: patching workspace.bind_mission_workspace reaches
    # ensure_mission_workspace in workspace_versions.
    sentinel = object()
    monkeypatch.setattr(workspace, "bind_mission_workspace", lambda *_a, **_kw: sentinel)
    assert (
        workspace.ensure_mission_workspace(
            "mission-x", {}, settings=SimpleNamespace(workspace_root=tmp_path)
        )
        is sentinel
    )


def test_workspace_indexer_reexport_parity() -> None:
    expected_from_extractors = (
        "DEFAULT_CHUNK_CHARS",
        "DEFAULT_CHUNK_OVERLAP",
        "MAX_STORED_FILE_BYTES",
        "_pod_worker_root",
        "_ensure_pod_worker_on_path",
        "_infer_file_language",
        "_sha256_text",
        "_sliding_window_spans",
        "_make_chunk",
        "_extract_calls_from_text",
        "_extract_python_structural_units",
        "_extract_generic_code_units",
        "chunk_workspace_file",
    )
    for name in expected_from_extractors:
        assert hasattr(workspace_indexer, name), f"workspace_indexer missing {name}"
        assert getattr(workspace_indexer, name) is getattr(indexer_ast_extractors, name)

    expected_from_graph = (
        "_resolve_relative_import",
        "build_symbol_graph",
        "_read_text_map",
        "_parse_csproj_metadata",
        "discover_workspace_tests",
        "_annotate_dependencies",
    )
    for name in expected_from_graph:
        assert hasattr(workspace_indexer, name), f"workspace_indexer missing {name}"
        assert getattr(workspace_indexer, name) is getattr(indexer_dependency_graph, name)


def test_internal_routes_reexport_and_router_parity() -> None:
    submodule_handlers = [
        (internal_logicnodes, ("upsert_logicnode", "get_logicnodes")),
        (
            internal_missions,
            (
                "upsert_pod_assignment",
                "create_pm_feature_contract",
                "create_approved_sow",
                "get_approved_sow",
                "get_broker_provider_health",
                "get_pod_assignment",
                "get_chain_trace",
                "get_mission_testdata_manifest",
                "get_mission_runtime_qc",
                "record_refined_ir_module",
                "upsert_partition_result",
                "_REFINED_IR_MAX_FUNCTIONS",
                "_REFINED_IR_MAX_VECTORS_PER_FN",
            ),
        ),
        (
            internal_knowledge,
            (
                "upsert_knowledge",
                "get_knowledge",
                "_repo_chunk_batch_items",
                "_persist_repo_chunk_batch",
                "upsert_repo_import_index",
                "get_knowledge_graph",
            ),
        ),
        (
            internal_audits,
            (
                "create_audit_event",
                "get_mission_audit_events",
                "upsert_audit_report",
                "create_review_approval",
                "get_review_approval",
                "get_audit_reports",
                "get_audit_artifacts",
                "get_build_artifacts",
                "get_build_artifact",
            ),
        ),
        (
            internal_admin,
            (
                "upsert_agent_heartbeat",
                "get_prompt_registry",
                "create_diagnostics",
                "trigger_backup",
            ),
        ),
        (internal_workspaces, ("create_workspace", "review_workspace")),
    ]
    for mod, names in submodule_handlers:
        for name in names:
            assert hasattr(internal, name), f"routes.internal missing {name}"
            assert getattr(internal, name) is getattr(mod, name)

    openapi_paths = set(_orchestrator_main.app.openapi()["paths"])
    router_paths: set[str] = set()
    stack = list(internal.router.routes)
    while stack:
        entry = stack.pop()
        path = getattr(entry, "path", "")
        if path:
            router_paths.add(path)
        nested = getattr(entry, "original_router", None)
        if nested is not None:
            stack.extend(nested.routes)

    for expected_path in (
        "/internal/logicnodes",
        "/internal/pod-assignment",
        "/internal/pm/feature-contract",
        "/internal/sows",
        "/internal/sows/{sow_id}",
        "/internal/broker/provider-health",
        "/internal/missions/{mission_id}/chain-trace",
        "/internal/missions/{mission_id}/refined-ir",
        "/internal/missions/{mission_id}/partition-results",
        "/internal/knowledge",
        "/internal/missions/{mission_id}/repo-import-index",
        "/internal/missions/{mission_id}/knowledge-graph",
        "/internal/audit-events",
        "/internal/audit-reports",
        "/internal/review-approvals",
        "/internal/missions/{mission_id}/build-artifacts/{artifact_id}",
        "/internal/agents/heartbeat",
        "/internal/prompt-registry",
        "/internal/maintenance/diagnostics",
        "/internal/maintenance/backup",
        "/internal/workspaces",
        "/internal/workspaces/{workspace_id}/review",
    ):
        assert expected_path in openapi_paths, f"missing OpenAPI route {expected_path}"
        assert expected_path in router_paths, f"missing router route {expected_path}"

    for hidden_alias in (
        "/missions/{mission_id}/logicnodes",
        "/missions/{mission_id}/knowledge",
        "/missions/{mission_id}/knowledge-graph",
        "/missions/{mission_id}/audit-events",
        "/missions/{mission_id}/audit-reports",
        "/missions/{mission_id}/audit-artifacts",
        "/missions/{mission_id}/build-artifacts",
        "/missions/{mission_id}/build-artifacts/{artifact_id}",
    ):
        assert hidden_alias in router_paths, f"missing hidden alias {hidden_alias}"


@pytest.mark.asyncio
async def test_internal_routes_monkeypatch_and_try400_exception_logging(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    # Patching get_provider_health_summary on routes.internal reaches internal_missions handler.
    monkeypatch.setattr(
        internal,
        "get_provider_health_summary",
        lambda: {"status": "patched-ok"},
    )
    res = await internal_missions.get_broker_provider_health()
    assert res == {"status": "patched-ok"}

    # Verify TRY400 fix: internal_logicnodes logs with exc_info via LOGGER.exception
    import orchestrator.main as orch_main

    monkeypatch.setattr(orch_main, "_ensure_db_ready", AsyncMock())
    fake_mission = SimpleNamespace(mission_id="m-try400", metadata={})
    monkeypatch.setattr(orch_main, "_fetch_existing_mission", AsyncMock(return_value=fake_mission))
    monkeypatch.setattr(
        internal_logicnodes,
        "validate_logicnode",
        lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("schema boom")),
    )
    monkeypatch.setattr(
        internal_logicnodes.storage,
        "upsert_logicnode",
        lambda *_a, **_kw: {"mission_id": "m-try400", "node_id": "n-1"},
    )
    monkeypatch.setattr(internal_logicnodes, "record_audit_event", AsyncMock())

    from orchestrator.models import LogicNodeUpsert

    req = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                settings=SimpleNamespace(logicnode_schema_path="missing.json")
            )
        )
    )
    payload = LogicNodeUpsert(mission_id="m-try400", node_id="n-1", node={"kind": "fn"})
    with caplog.at_level(logging.ERROR, logger=internal_logicnodes.__name__):
        out = await internal_logicnodes.upsert_logicnode(req, payload)
    assert out["node_id"] == "n-1"
    exc_records = [
        rec for rec in caplog.records if "logicnode schema unavailable" in rec.getMessage()
    ]
    assert len(exc_records) == 1
    assert exc_records[0].exc_info is not None

    # Verify TRY400 fix: internal_audits logs LegalHoldUnavailableError via LOGGER.exception
    from orchestrator.models import AuditReportUpsert

    async def _raise_legal_hold(**_kwargs: object) -> None:
        raise internal.object_store.LegalHoldUnavailableError("bucket locked")

    monkeypatch.setattr(orch_main, "_run_optional_mirror_write", _raise_legal_hold)
    monkeypatch.setattr(
        internal.storage,
        "upsert_audit_report",
        lambda *_a, **_kw: {"mission_id": "m-try400", "audit_id": "a-1", "status": "PASS"},
    )
    monkeypatch.setattr(internal, "record_audit_event", AsyncMock())
    audit_req = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                settings=SimpleNamespace(
                    environment="development",
                    neo4j_enabled=False,
                    object_storage_enabled=True,
                )
            )
        )
    )
    audit_payload = AuditReportUpsert(
        mission_id="m-try400",
        audit_id="a-1",
        status="PASS",
        report={"ok": True},
    )
    with caplog.at_level(logging.ERROR, logger=internal_audits.__name__):
        audit_out = await internal_audits.upsert_audit_report(audit_req, audit_payload)
    assert audit_out["object_storage_mirror"]["legal_hold_refused"] is True
    lh_records = [
        rec for rec in caplog.records if "legal-hold audit artifact" in rec.getMessage()
    ]
    assert len(lh_records) == 1
    assert lh_records[0].exc_info is not None


@pytest.mark.asyncio
async def test_phases_delivery_reexport_and_monkeypatch_parity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in (
        "_record_delivery_cost_and_clarification",
        "_run_behavioural_equivalence",
        "_run_concurrent_delivery_analyses",
        "_run_contract_equivalence",
        "_run_pre_analysis_gates",
    ):
        assert hasattr(phases_delivery, name)
        assert getattr(phases_delivery, name) is getattr(delivery_artifacts, name)

    for name in (
        "_append_files_to_generated_output",
        "_generate_delivery_docs_and_exports",
        "_sync_delivered_mission_to_neo4j",
    ):
        assert hasattr(phases_delivery, name)
        assert getattr(phases_delivery, name) is getattr(delivery_docs_and_exports, name)

    # Patching generate_security_analysis on phases_delivery reaches delivery_artifacts.
    sec_payload = {
        "risk_level": "low",
        "deployment_safe": True,
        "passed": True,
        "source": "test",
    }
    sec_mock = AsyncMock(return_value=sec_payload)
    monkeypatch.setattr(phases_delivery, "generate_security_analysis", sec_mock)
    monkeypatch.setattr(
        "orchestrator.audit_events.record_support_agent_action", AsyncMock()
    )
    metadata: dict[str, object] = {
        "vc_commit_strategy": {"cached": True},
        "integration_tests": {"cached": True},
        "compliance_assessment": {"cached": True},
    }
    mission = SimpleNamespace(mission_id="m-deliv-1", requested_target_language="python")
    await delivery_artifacts._run_concurrent_delivery_analyses(
        app=SimpleNamespace(),
        mission=mission,
        metadata=metadata,
        mission_context={},
        generated_output={},
        mission_contract={},
        delivery_summary={},
        build_tier="full_v1",
        license_scan=None,
        boundary_vectors=None,
    )
    assert sec_mock.await_count == 1
    assert metadata["security_analysis"] == {
        "risk_level": "low",
        "deployment_safe": True,
        "passed": True,
        "source": "test",
    }
