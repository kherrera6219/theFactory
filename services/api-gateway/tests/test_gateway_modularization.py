"""Unit tests verifying api-gateway modularization, re-exports, and admin/knowledge-pack routes."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[3]
for _entry in (str(ROOT), str(ROOT / "shared_runtime"), str(ROOT / "services" / "api-gateway")):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

api_gateway_main = importlib.import_module("api_gateway.main")


def test_main_reexports_all_extracted_helpers_and_routes() -> None:
    expected_symbols = [
        # auth_helpers
        "_gateway_api_key_roles",
        "_match_gateway_api_key",
        "_require_api_key_role",
        "_extract_bearer_token",
        "_tokens_from_claim_value",
        "_claim_includes_required_role",
        "_decode_oidc_token",
        "_resolve_mutation_forward_headers",
        "_require_internal_service_api_key",
        "_require_operator_access",
        "_require_mutation_access",
        "_require_admin_access",
        "_require_reader_access",
        "_configured_cors_origins",
        "_validate_startup_auth_config",
        "_classify_auth_failure_reason",
        "_route_prefix",
        "_operator_header_from_auth",
        # llm_preview_helpers
        "_normalize_builder_text",
        "_collect_distinct_lines",
        "_build_offline_builder_preview",
        "_extract_openai_text",
        "_build_builder_prompt",
        "_extract_anthropic_text",
        "_extract_gemini_text",
        "_is_gemini_3_model",
        "_to_gemini_thinking_level",
        "_resolve_preview_model_route",
        "_openai_builder_preview",
        "_anthropic_builder_preview",
        "_gemini_builder_preview",
        "_dispatch_llm_preview",
        # mission_helpers
        "_env_bool",
        "_active_lifecycle_engine_name",
        "_parse_date_time",
        "_load_event_schema",
        "_load_topics",
        "_validate_envelope",
        "_build_envelope",
        "_request_hash",
        "_normalize_agent_id",
        "_normalize_language",
        "_normalize_project_id",
        "_resolve_project_id",
        "_resolve_pod_manager_agent",
        "_normalize_mission_metadata",
        "_apply_mission_classification",
        "_should_block_prompt_input_scan",
        "_idempotency_redis_key",
        "_load_idempotency_record",
        "_save_idempotency_record",
        "_reconcile_idempotent_mission",
        "_prepare_initial_mission_payload",
        "_emit_intake_telemetry",
        "_handle_mission_idempotency",
        # proxy_helpers
        "_dependency_status",
        "_client_identifier",
        "_check_rate_limit",
        "_create_internal_client",
        "_is_internal_object_store_url",
        "_extract_upstream_detail",
        "_proxy_get_internal",
        "_proxy_post_internal",
        "_proxy_patch_internal",
        # metrics & openapi
        "REQUEST_COUNTER",
        "REQUEST_LATENCY",
        "LIVE_STREAM_CONNECTIONS",
        "LIVE_STREAM_EVENTS",
        "LIVE_STREAM_ERRORS",
        "AUTH_FAILURES_TOTAL",
        "_OPENAPI_TAGS",
        "_PUBLIC_PATHS",
        "_openapi_tag_for_path",
        "_custom_openapi",
        # route handlers
        "create_mission",
        "update_mission_state",
        "stream_state_events",
        "create_builder_preview",
        "create_gateway_diagnostics",
        "trigger_gateway_backup",
        "list_knowledge_packs_proxy",
        "get_knowledge_pack_revisions_proxy",
        "preview_knowledge_pack_proxy",
        "stage_knowledge_pack_proxy",
        "approve_knowledge_pack_proxy",
        "publish_knowledge_pack_proxy",
        "query_knowledge_packs_proxy",
        "rollback_knowledge_pack_proxy",
        "revoke_knowledge_pack_proxy",
        "upload_knowledge_pack_proxy",
        "process_knowledge_pack_jobs_proxy",
    ]
    missing = [name for name in expected_symbols if not hasattr(api_gateway_main, name)]
    assert missing == []


def test_operator_header_from_auth_sanitizes_oidc_identity_and_falls_back(monkeypatch) -> None:
    monkeypatch.setattr(
        api_gateway_main,
        "_decode_oidc_token",
        lambda _token: {"email": "alice+ops@example.com\r\nX-Injected: bad"},
    )
    header = api_gateway_main._operator_header_from_auth(
        x_api_key=None,
        authorization="Bearer valid-token",
        role="admin",
    )
    assert header["x-operator-id"].startswith("aliceops@example.com")
    assert "\r" not in header["x-operator-id"]
    assert "\n" not in header["x-operator-id"]

    assert api_gateway_main._operator_header_from_auth(
        x_api_key="raw-secret-key",
        authorization=None,
        role="admin",
    ) == {"x-operator-id": "gateway-admin"}
    assert api_gateway_main._operator_header_from_auth(
        x_api_key="raw-secret-key",
        authorization=None,
        role="reader",
    ) == {"x-operator-id": "gateway-reader"}


def test_knowledge_packs_proxy_routes_enforce_rbac_and_forward(monkeypatch) -> None:
    calls: list[tuple[str, str, dict[str, Any] | None, dict[str, str] | None]] = []

    async def _fake_get(path: str, *, params: dict[str, Any] | None = None) -> Any:
        calls.append(("GET", path, params, None))
        return {"ok": True, "path": path}

    async def _fake_post(
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        timeout: float = 4.0,
        extra_headers: dict[str, str] | None = None,
    ) -> Any:
        calls.append(("POST", path, json_body, extra_headers))
        return {"ok": True, "path": path}

    monkeypatch.setattr(api_gateway_main, "AUTH_MODE", "api_key")
    monkeypatch.setattr(api_gateway_main, "GATEWAY_ADMIN_BYPASS", False)
    monkeypatch.setattr(
        api_gateway_main,
        "_gateway_api_key_roles",
        lambda: {
            "read-key": {"read"},
            "admin-key": {"admin", "mutate", "read"},
        },
    )
    monkeypatch.setattr(api_gateway_main, "_proxy_get_internal", _fake_get)
    monkeypatch.setattr(api_gateway_main, "_proxy_post_internal", _fake_post)

    with TestClient(api_gateway_main.app) as client:
        # Reader routes succeed with read-key
        assert (
            client.get("/v1/knowledge-packs", headers={"x-api-key": "read-key"}).status_code == 200
        )
        assert (
            client.get(
                "/v1/knowledge-packs/python-pack/revisions?scope=organization&owner=default",
                headers={"x-api-key": "read-key"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/v1/knowledge-packs/preview",
                json={"pack": "p"},
                headers={"x-api-key": "read-key"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/v1/knowledge-packs/query",
                json={"q": "python"},
                headers={"x-api-key": "read-key"},
            ).status_code
            == 200
        )

        # Admin routes reject read-key and allow admin-key with x-operator-id
        admin_paths = [
            "/v1/knowledge-packs/stage",
            "/v1/knowledge-packs/approve",
            "/v1/knowledge-packs/publish",
            "/v1/knowledge-packs/rollback",
            "/v1/knowledge-packs/revoke",
            "/v1/knowledge-packs/upload",
            "/v1/knowledge-packs/jobs/process",
        ]
        for path in admin_paths:
            assert (
                client.post(path, json={"pack": "p"}, headers={"x-api-key": "read-key"}).status_code
                == 403
            )
            res = client.post(path, json={"pack": "p"}, headers={"x-api-key": "admin-key"})
            assert res.status_code == 200
            assert calls[-1][3] == {"x-operator-id": "gateway-admin"}
