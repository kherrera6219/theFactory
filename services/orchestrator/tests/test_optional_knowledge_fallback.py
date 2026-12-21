"""Optional playbooks must not block planning or opt a mission into web research."""

import asyncio
from unittest.mock import AsyncMock, Mock, patch

import pytest
from orchestrator import standards_research
from orchestrator.knowledge_pack_importer import preview_lexical_query
from orchestrator.knowledge_pack_planning import assemble_planning_knowledge_context
from orchestrator.knowledge_pack_service import _rank_documents
from orchestrator.llm_delegation import config, generators
from orchestrator.settings import load_settings


@pytest.mark.parametrize(
    "response",
    [
        None,
        [],
        {},
        {"results": None},
        {"results": "error"},
        {"results": [False, {}, {"id": "bad", "full_text": []}]},
    ],
)
def test_invalid_results_cost_no_context(response):
    service = Mock()
    service.query.return_value = response
    ctx = assemble_planning_knowledge_context(
        query="ledger", provider="gemini", model="test", service=service
    )
    assert ctx["prompt_block"] == ""
    assert ctx["selected"] == []
    assert ctx["total_tokens"] == 0


def test_use_valid_siblings_and_only_real_summaries():
    service = Mock()
    service.query.return_value = {
        "results": [
            None,
            {"id": 12, "full_text": "bad ID"},
            {"id": "invalid", "full_text": {"bad": 1}},
            {"id": "summary", "summary": "Useful short guidance"},
            {"id": "valid", "full_text": "Useful body"},
            {"id": "oversized", "full_text": "x" * 200000},
        ]
    }
    ctx = assemble_planning_knowledge_context(
        query="ledger", provider="gemini", model="test", service=service, operator_cap_tokens=1000
    )
    assert [(x["id"], x["mode"]) for x in ctx["selected"]] == [
        ("summary", "summary"),
        ("valid", "full"),
    ]
    assert ctx["omitted_ids"] == ["oversized"]
    assert "Useful short guidance" in ctx["prompt_block"]
    assert "Useful body" in ctx["prompt_block"]
    assert "bad" not in ctx["prompt_block"]


@pytest.mark.parametrize("failure", [None, TimeoutError("offline")])
def test_pm_still_calls_model_when_knowledge_unavailable(failure):
    service = Mock()
    service.query.side_effect = failure
    service.query.return_value = None
    model = AsyncMock(return_value=(None, "gemini", "test", "test"))
    with patch.object(generators, "_call_with_agent_system", model):
        asyncio.run(
            generators.generate_pm_feature_contract(
                prompt="Build a local ledger preview",
                mission_type="BUILD_NEW",
                depth_mode="STANDARD",
                output_mode="FULL_BUILD",
                requested_target_language="python",
                knowledge_pack_service=service,
            )
        )
    service.query.assert_called_once()
    model.assert_awaited_once()
    prompt = model.await_args.kwargs["prompt"]
    assert "local ledger preview" in prompt
    assert "Reference Knowledge Lake Playbooks" not in prompt


def test_metadata_only_boosts_real_matches():
    common = dict(title="Ledger", language="python", revision_id="r", pack_key="p")
    docs = [
        dict(common, id=k, doc_version_id=k, logical_doc_id=k, agents=agents)
        for k, agents in [("A", []), ("B", ["AGENT-01-PM"])]
    ]
    for query, expected in [("zqxjvnonce874631", []), ("ledger", ["B", "A"])]:
        hits = _rank_documents(docs, query=query, language="python", agent_id="01")
        preview = preview_lexical_query({"documents": docs}, query, agent_id="01")
        assert [d["id"] for d in hits] == expected
        assert [d["id"] for d in preview] == expected


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize(
    "mode", [None, "", " OFFLINE ", "invalid", "restricted", "standard", "enterprise"]
)
def test_explicit_policy_controls_web_fetch_and_grounding(monkeypatch, mode, legacy):
    if mode is None:
        monkeypatch.delenv("RESEARCH_MODE", raising=False)
    else:
        monkeypatch.setenv("RESEARCH_MODE", mode)
    monkeypatch.setenv("STANDARDS_WEB_RESEARCH_ENABLED", str(legacy))
    settings = load_settings()
    online = mode in ("restricted", "standard", "enterprise")
    fetch = AsyncMock(return_value=[])
    with (
        patch.object(standards_research, "_fetch_optional_web_references", fetch),
        patch(
            "orchestrator.llm_delegation._agent_recommendation", side_effect=RuntimeError("test")
        ),
    ):
        result = asyncio.run(
            standards_research.generate_standards_dossier(
                mission_id="fixture", prompt="ledger", target_language="python", settings=settings
            )
        )
    assert fetch.await_count == int(online or (not mode and legacy))
    assert result["source_attribution"] == "internal_catalog_only"
    token = config.current_grounding_enabled.set(True)
    try:
        monkeypatch.setattr(config, "GEMINI_GROUNDING_ENABLED", True)
        assert config.grounding_allowed() == (online or not mode)
        monkeypatch.setattr(config, "GEMINI_GROUNDING_ENABLED", False)
        assert not config.grounding_allowed()
    finally:
        config.current_grounding_enabled.reset(token)
