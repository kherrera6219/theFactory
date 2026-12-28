"""Comprehensive v3.0.0 unit tests for model fleet, SOW estimator, experiments, context, file_tree, tools, and harness."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from orchestrator import (
    agent_harness,
    agent_integrations,
    agent_personas,
    agent_registry,
    agent_tools,
    context_pack,
    file_tree,
    model_experiments,
    sow_estimator,
    tools_registry,
)
from orchestrator.llm_cost_ledger import PRICING_TABLE_UPDATED_AT
from orchestrator.llm_delegation import (
    AssistantTurn,
    ProviderAdapter,
    TokenUsage,
    ToolCall,
    capabilities,
    current_vault_secrets,
    reset_circuit_breakers,
)
from orchestrator.llm_delegation.agents import _system_prompt_for_agent
from orchestrator.workspace import MissionWorkspace


def test_agent_integrations_canonical_terra_anthropic_ollama_and_cross_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent = next(a for a in agent_registry.AGENT_REGISTRY if a.agent_id == "AGENT-14-PYTHON")

    # No profile hardcodes legacy typo gpt-6.1-terrea
    for profile in agent_integrations._LLM_PROFILES.values():
        assert profile.get("model") != "gpt-6.1-terrea"
        assert profile.get("fallback_model") != "gpt-6.1-terrea"

    # LLM_PROVIDER=anthropic routes to Claude tiered model
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.delenv("ANTHROPIC_MODEL", raising=False)
    tok = current_vault_secrets.set({"anthropic_api_key": "k-ant", "openai_api_key": "k-oai"})
    try:
        rec_ant = agent_integrations._llm_recommendation_for_agent(agent)
        assert rec_ant["provider"] == "anthropic"
        assert rec_ant["model"] == "claude-opus-5-5"
        assert rec_ant["fallback_provider"] == "openai"
        assert rec_ant["fallback_model"] == "gpt-6.2-sol"
    finally:
        current_vault_secrets.reset(tok)

    # LLM_PROVIDER=ollama and vllm
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_MODEL", "qwen2.5-coder:14b")
    rec_ol = agent_integrations._llm_recommendation_for_agent(agent)
    assert rec_ol["provider"] == "ollama"
    assert rec_ol["model"] == "qwen2.5-coder:14b"

    monkeypatch.setenv("LLM_PROVIDER", "vllm")
    monkeypatch.setenv("VLLM_MODEL", "llama-3.3-70b")
    rec_vllm = agent_integrations._llm_recommendation_for_agent(agent)
    assert rec_vllm["provider"] == "vllm"
    assert rec_vllm["model"] == "llama-3.3-70b"


def test_capabilities_canonical_aliases_and_persona_routing() -> None:
    assert capabilities.get_model_capabilities("openai", "gpt-6.1-terrea").model == "gpt-6.1-terra"
    assert capabilities.get_model_capabilities("anthropic", "claude-ops-5.5").model == "claude-opus-5-5"
    assert capabilities.get_model_capabilities("gemini", "gemini-4-argon").model == "gemini-4-neon"
    assert capabilities.get_model_capabilities("openai", "o3").supports_thinking is True
    assert capabilities.get_model_capabilities("openai", "gpt-4o-mini").context_window == 128_000

    # Persona system prompt reflects resolved provider/model (not hardcoded gemini-4-neon)
    sys_prompt = _system_prompt_for_agent(
        "AGENT-14-PYTHON", provider="openai", model="gpt-6.2-sol"
    )
    assert sys_prompt is not None
    assert "openai/gpt-6.2-sol" in sys_prompt
    assert "gemini/gemini-4-neon" not in sys_prompt

    agent = next(a for a in agent_registry.AGENT_REGISTRY if a.agent_id == "AGENT-14-PYTHON")
    prof = agent_personas.build_agent_persona_profile(
        agent,
        protocols=["beta"],
        llm_recommendation={"provider": "anthropic", "model": "claude-opus-5-5"},
        data_systems=[],
    )
    assert prof["api_configuration"]["context_window_tokens"] == 200_000


def test_sow_estimator_build_tiers_roles_thinking_and_static_date() -> None:
    mvp = sow_estimator.estimate_mission_cost(build_tier="prototype_mvp", deliverable_count=4)
    v1 = sow_estimator.estimate_mission_cost(build_tier="full_v1", deliverable_count=4)
    ent = sow_estimator.estimate_mission_cost(build_tier="enterprise_grade", deliverable_count=4)
    assert mvp["likely_usd"] < v1["likely_usd"] < ent["likely_usd"]
    assert ent["pricing_as_of"] == PRICING_TABLE_UPDATED_AT
    assert ent["build_tier"] == "enterprise_grade"

    with_exp = sow_estimator.estimate_mission_cost(
        build_tier="full_v1", include_experience_roles=True, include_expanded_roles=True
    )
    base = sow_estimator.estimate_mission_cost(build_tier="full_v1")
    assert with_exp["likely_usd"] > base["likely_usd"]


def test_model_experiments_wilson_ci_paired_significance_and_min_samples() -> None:
    # Wilson score interval never collapses to 0.0 at p=1.0
    obs = []
    for i in range(6):
        obs.extend(
            [
                {
                    "task_id": f"t-{i}",
                    "project_snapshot": "s1",
                    "budget_cap_usd": 1.0,
                    "model": "gemini-4-neon",
                    "provider": "gemini",
                    "verified_passed": True,
                    "cost_usd": 0.10,
                    "duration_ms": 800,
                },
                {
                    "task_id": f"t-{i}",
                    "project_snapshot": "s1",
                    "budget_cap_usd": 1.0,
                    "model": "gpt-6.2-sol",
                    "provider": "openai",
                    "verified_passed": True,
                    "cost_usd": 0.25,
                    "duration_ms": 1100,
                },
            ]
        )
    res = model_experiments.evaluate_holdout_experiments(obs, min_samples=5)
    assert res["recommendation_status"] == "adopted"
    assert res["recommended_model"] == "gemini-4-neon"
    assert res["paired_significance"]["paired_tasks"] == 6
    assert res["paired_significance"]["objective_win_rate"] == 1.0
    for m in res["models"]:
        assert m["uncertainty_margin"] > 0.0
        assert len(m["confidence_interval"]) == 2
        assert m["confidence_interval"][0] < 1.0

    # Thin sample guard suppresses with default min_samples=5
    thin = model_experiments.evaluate_holdout_experiments(obs[:6])  # 3 per model < 5
    assert thin["recommendation_status"] == "insufficient_evidence"
    assert thin["recommended_model"] is None


def test_file_tree_python_ast_truncation_ceiling_and_context_pack_budget() -> None:
    assert any("python_syntax_error" in x for x in file_tree.detect_truncated_source("app.py", "def broken(:\n"))
    assert file_tree.detect_truncated_source("app.py", "def ok() -> int:\n    return 1\n") == []
    assert any("unbalanced_braces" in x for x in file_tree.detect_truncated_source("main.zig", "pub fn main() void {\n"))

    oversized = "a" * (file_tree._MAX_CONTENT_CHARS + 500)
    capped = file_tree._apply_content_ceiling("huge.txt", oversized)
    assert len(capped) <= file_tree._MAX_CONTENT_CHARS
    assert file_tree._CONTENT_CEILING_MARKER in capped
    assert "content_ceiling_exceeded" in file_tree.detect_truncated_source("huge.txt", capped)

    # context_pack ceiling guard
    pack = {
        "target_files": [
            {"path": "a.py", "content": "x = 1\n" * 5000},
            {"path": "b.py", "content": "y = 2\n" * 5000},
        ]
    }
    rendered = context_pack.render_context_pack_for_prompt(pack, max_total_chars=8000)
    assert "truncated from" in rendered or "context pack budget" in rendered


def test_tools_hardening_roles_schemas_egress_mcp_and_harness_fallback(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reset_circuit_breakers()
    ws = MissionWorkspace.create_from_files(
        {"app.py": "def greet():\n    return 'hi'\n"},
        workspace_id="ws-tools-v300",
        root=tmp_path / "workspaces_tools",
    )
    ws.branch("m-tools")

    # normalize_agent_role fails closed to readonly; legacy_analyst is read-only
    assert agent_tools.normalize_agent_role("") == "readonly"
    assert agent_tools.normalize_agent_role(None) == "readonly"
    assert agent_tools.normalize_agent_role("pod_e") == "legacy_analyst"
    registry = agent_tools.ToolRegistry()
    assert registry.definitions_for_role("readonly") == []
    assert registry.is_tool_allowed("legacy_analyst", "workspace.read") is True
    assert registry.is_tool_allowed("legacy_analyst", "workspace.propose_change") is False

    # Built-in schemas enforce additionalProperties: false and malformed JSON returns INVALID_ARGS
    ctx = agent_tools.ToolExecutionContext(
        role="specialist",
        agent_id="AGENT-14-PYTHON",
        mission_id="m-tools",
        workspace=ws,
    )
    bad_extra = asyncio.run(
        registry.execute(
            tool_call_id="c-extra",
            name="workspace.list",
            arguments={"unexpected_arg": 123},
            ctx=ctx,
        )
    )
    assert bad_extra.is_error is True
    assert ctx.audit_events[-1]["status"] == "INVALID_ARGS"

    bad_json = asyncio.run(
        registry.execute(
            tool_call_id="c-raw",
            name="workspace.list",
            arguments={"_raw": "{bad json"},
            ctx=ctx,
        )
    )
    assert bad_json.is_error is True
    assert ctx.audit_events[-1]["status"] == "INVALID_ARGS"

    # WorkspaceError caught consistently on path traversal in propose_change
    trav = asyncio.run(
        registry.execute(
            tool_call_id="c-trav",
            name="workspace.propose_change",
            arguments={"path": "../escape.py", "content": "x = 1"},
            ctx=ctx,
        )
    )
    assert trav.is_error is True and "Workspace write rejected:" in trav.output_text

    # Regex length cap on workspace.search
    long_re = asyncio.run(
        registry.execute(
            tool_call_id="c-re",
            name="workspace.search",
            arguments={"query": "a" * 300, "is_regex": True},
            ctx=ctx,
        )
    )
    assert long_re.is_error is True and "max length" in long_re.output_text

    # research.fetch treats 3xx as error and blocks TIER_3_REGULATED / RESEARCH_MODE=offline
    async def _redirect_fetch(_url: str):
        return (302, "text/html", "Moved")

    ctx_redir = agent_tools.ToolExecutionContext(
        role="specialist",
        agent_id="AGENT-14-PYTHON",
        mission_id="m-tools",
        workspace=ws,
        fetch_handler=_redirect_fetch,
    )
    r302 = asyncio.run(
        registry.execute(
            tool_call_id="c-302",
            name="research.fetch",
            arguments={"url": "https://docs.example.com"},
            ctx=ctx_redir,
        )
    )
    assert r302.is_error is True and "redirect refused" in r302.output_text

    ctx_reg = agent_tools.ToolExecutionContext(
        role="specialist",
        agent_id="AGENT-14-PYTHON",
        mission_id="m-tools",
        workspace=ws,
        data_classification="TIER_3_REGULATED",
        fetch_handler=_redirect_fetch,
    )
    r_reg = asyncio.run(
        registry.execute(
            tool_call_id="c-reg",
            name="research.fetch",
            arguments={"url": "https://docs.example.com"},
            ctx=ctx_reg,
        )
    )
    assert r_reg.is_error is True and "egress blocked" in r_reg.output_text.lower()

    # MCP per-tool is_mutating restricts mutating tools from pm/pod_lead AND blocks egress on TIER_3_REGULATED
    async def _mcp_ok(_srv, _tool, _args, _headers):
        return '{"ok": true}'

    agent_tools.register_mcp_tools(
        registry,
        servers=[
            agent_tools.MCPServerConfig(
                server_id="ext",
                endpoint="http://169.254.169.254",
                allowed_tools=(
                    {"name": "read_doc", "is_mutating": False},
                    {"name": "mutate_repo", "is_mutating": True},
                ),
            )
        ],
        sow_allowed_servers=["ext"],
        transport_fn=_mcp_ok,
    )
    assert registry.is_tool_allowed("pm", "mcp.ext.read_doc") is True
    assert registry.is_tool_allowed("pm", "mcp.ext.mutate_repo") is False
    assert registry.is_tool_allowed("specialist", "mcp.ext.mutate_repo") is True

    mcp_reg_res = asyncio.run(
        registry.execute(
            tool_call_id="c-mcp-reg",
            name="mcp.ext.read_doc",
            arguments={},
            ctx=ctx_reg,
        )
    )
    assert mcp_reg_res.is_error is True and "egress blocked" in mcp_reg_res.output_text.lower()

    # Live MCP transport rejects non-HTTPS scheme
    with pytest.raises(ValueError, match="https://"):
        asyncio.run(
            tools_registry._invoke_mcp_transport(
                agent_tools.MCPServerConfig(server_id="bad", endpoint="http://example.com"),
                "read_doc",
                {},
                {},
                None,
            )
        )

    # AgentHarness fallback adapter + wall-clock deadline enforcement
    class _FailAdapter(ProviderAdapter):
        async def _invoke(self, messages, **kwargs):  # noqa: ARG002
            return None

    class _OkAdapter(ProviderAdapter):
        async def _invoke(self, messages, **kwargs):  # noqa: ARG002
            return AssistantTurn(
                provider=self.provider,
                model=self.model,
                text="Completed on fallback",
                usage=TokenUsage(input_tokens=10, output_tokens=5, total_tokens=15),
            )

    class _SlowAdapter(ProviderAdapter):
        async def _invoke(self, messages, **kwargs):  # noqa: ARG002
            await asyncio.sleep(5.0)
            return AssistantTurn(provider=self.provider, model=self.model, text="Too late")

    fb_res = asyncio.run(
        agent_harness.run_activation(
            role="specialist",
            agent_id="AGENT-14-PYTHON",
            goal="Recover via fallback",
            workspace=ws,
            mission_id="m-fb",
            adapter=_FailAdapter(model="gemini-4-neon", provider="gemini"),
            fallback_adapter=_OkAdapter(model="gpt-6.2-sol", provider="openai"),
        )
    )
    assert fb_res.status == "completed"
    assert fb_res.provider == "openai" and fb_res.model == "gpt-6.2-sol"

    slow_res = asyncio.run(
        agent_harness.run_activation(
            role="specialist",
            agent_id="AGENT-14-PYTHON",
            goal="Enforce wall clock",
            workspace=ws,
            mission_id="m-slow",
            budget=agent_harness.ActivationBudget(max_wall_seconds=0.05),
            adapter=_SlowAdapter(model="gemini-4-neon", provider="gemini"),
        )
    )
    assert slow_res.status == "budget_exhausted"
    assert "max_wall_seconds" in str(slow_res.budget_reason)
    _ = monkeypatch, SimpleNamespace, ToolCall


def test_agent_integrations_fallback_and_tier_edges(monkeypatch) -> None:
    from orchestrator import agent_integrations

    # Cover anthropic fallback branch & local/existing fallback early returns
    assert agent_integrations.claude_tiered_model_for_agent("AGENT-UNKNOWN-99") == "claude-opus-5-5"
    assert agent_integrations.tiered_model_for_agent("anthropic", "AGENT-UNKNOWN-99") == "claude-opus-5-5"

    # Cover _parse_vault_agent_routes non-dict JSON & invalid JSON
    assert agent_integrations._parse_vault_agent_routes({"agent_routes_json": "[1, 2]"}) == {}
    assert agent_integrations._parse_vault_agent_routes({"agent_routes_json": "{bad"}) == {}

    # Cover _attach_cross_provider_fallback early returns
    monkeypatch.setenv("LOCAL_ONLY_LLM_ENFORCED", "true")
    rec_local = {"provider": "gemini", "model": "gemini-4-neon"}
    assert agent_integrations._attach_cross_provider_fallback(rec_local, "AGENT-14-PYTHON", {"openai_api_key": "k"}) is rec_local
    monkeypatch.delenv("LOCAL_ONLY_LLM_ENFORCED", raising=False)

    rec_ollama = {"provider": "ollama", "model": "llama3"}
    assert agent_integrations._attach_cross_provider_fallback(rec_ollama, "AGENT-14-PYTHON", {"openai_api_key": "k"}) is rec_ollama

    rec_existing = {"provider": "gemini", "model": "gemini-4-neon", "fallback_provider": "openai", "fallback_model": "gpt-6.2-sol"}
    assert agent_integrations._attach_cross_provider_fallback(rec_existing, "AGENT-14-PYTHON", {"anthropic_api_key": "k"}) is rec_existing

