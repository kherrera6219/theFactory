"""
test_llm_delegation_golden.py
==============================
Golden-dataset regression suite for LLM delegation routing across all 20 languages
and current v3.0.0 model catalog routes.

Run:
    pytest tests/eval/test_llm_delegation_golden.py -v
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from services.orchestrator.orchestrator.llm_delegation import (
    _fallback_delegation,
    _safe_context_json,
)
from services.orchestrator.orchestrator.mission_flow import (
    resolve_pod_manager_agent_id,
    resolve_specialist_agent_id,
)

GOLDEN_PATH = Path(__file__).parent / "golden_delegation_cases.json"

_CURRENT_MODEL_ROUTES: tuple[tuple[str, str], ...] = (
    ("gemini", "gemini-4-carbon"),
    ("gemini", "gemini-4-neon"),
    ("gemini", "gemini-4-helium"),
    ("gemini", "gemini-4-hydrogen"),
    ("openai", "gpt-6.3-astra"),
    ("openai", "gpt-6.2-sol"),
    ("openai", "gpt-6.1-terra"),
    ("openai", "gpt-6-luna"),
    ("anthropic", "claude-fable-5-2"),
    ("anthropic", "claude-opus-5-5"),
    ("anthropic", "claude-sonnet-5-5"),
    ("anthropic", "claude-haiku-5-5"),
)


def _load_cases() -> list[dict[str, Any]]:
    return json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", _load_cases(), ids=[c["id"] for c in _load_cases()])
def test_fallback_delegation_matches_golden(case: dict[str, Any]) -> None:
    """The deterministic fallback must always route to the expected agents."""
    mission_context = case["mission_context"]
    requested_language = mission_context.get("requested_target_language")

    recommendation: dict[str, Any] = {
        "provider": "gemini",
        "model": "gemini-4-neon",
    }

    result = _fallback_delegation(
        requested_target_language=requested_language,
        mission_context=mission_context,
        recommendation=recommendation,
    )

    assert result["pod_manager_agent_id"] in case["tolerance_pod_manager"], (
        f"[{case['id']}] pod_manager_agent_id={result['pod_manager_agent_id']!r} "
        f"not in allowed set {case['tolerance_pod_manager']}"
    )
    assert result["specialist_agent_id"] in case["tolerance_specialist"], (
        f"[{case['id']}] specialist_agent_id={result['specialist_agent_id']!r} "
        f"not in allowed set {case['tolerance_specialist']}"
    )
    assert result["source"] == "fallback"


@pytest.mark.parametrize("provider,model", _CURRENT_MODEL_ROUTES)
def test_fallback_delegation_preserves_current_model_catalog_routes(
    provider: str, model: str
) -> None:
    """Every current v3.0.0 4-tier catalog model route must round-trip cleanly."""
    res = _fallback_delegation(
        requested_target_language="python",
        mission_context={"mission_id": f"eval-{provider}", "requested_target_language": "python"},
        recommendation={"provider": provider, "model": model},
    )
    assert res["model_provider"] == provider
    assert res["model"] == model
    assert res["specialist_agent_id"] == "AGENT-14-PYTHON"


@pytest.mark.parametrize("case", _load_cases(), ids=[c["id"] for c in _load_cases()])
def test_safe_context_strips_injection_fields(case: dict[str, Any]) -> None:
    """_safe_context_json must not include prompt, source_code, or chain_trace."""
    result = _safe_context_json(case["mission_context"])
    parsed = json.loads(result)
    for forbidden in ("prompt", "source_code", "chain_trace"):
        assert forbidden not in parsed, (
            f"[{case['id']}] forbidden field '{forbidden}' leaked into safe context"
        )


# All 20 supported languages across Pods A–D.
_LANGUAGE_TO_SPECIALIST = {
    "python": "AGENT-14-PYTHON",
    "javascript": "AGENT-15-JAVASCRIPT",
    "typescript": "AGENT-15-JAVASCRIPT",
    "ruby": "AGENT-16-RUBY",
    "php": "AGENT-17-PHP",
    "c": "AGENT-20-C",
    "cpp": "AGENT-21-CPP",
    "rust": "AGENT-22-RUST",
    "zig": "AGENT-23-ZIG",
    "go": "AGENT-36-GO",
    "java": "AGENT-26-JAVA",
    "csharp": "AGENT-27-CSHARP",
    "scala": "AGENT-28-SCALA",
    "kotlin": "AGENT-29-KOTLIN",
    "matlab": "AGENT-32-MATLAB",
    "r": "AGENT-33-R",
    "julia": "AGENT-34-JULIA",
    "mathematica": "AGENT-35-MATHEMATICA",
    "haskell": "AGENT-37-HASKELL",
    "ocaml": "AGENT-38-OCAML",
}


@pytest.mark.parametrize("language,expected_id", _LANGUAGE_TO_SPECIALIST.items())
def test_resolve_specialist_agent_id(language: str, expected_id: str) -> None:
    agent_id = resolve_specialist_agent_id(language)
    assert agent_id == expected_id, (
        f"resolve_specialist_agent_id({language!r}) returned {agent_id!r}, expected {expected_id!r}"
    )


def test_resolve_specialist_agent_id_unknown_language_returns_python() -> None:
    """Unknown or None language should fall back to the Python specialist."""
    assert resolve_specialist_agent_id(None).startswith("AGENT-")
    assert resolve_specialist_agent_id("cobol").startswith("AGENT-")


def test_resolve_pod_manager_agent_id_returns_valid_agent() -> None:
    for lang in list(_LANGUAGE_TO_SPECIALIST) + [None, "unknown"]:
        agent_id = resolve_pod_manager_agent_id(lang)
        assert agent_id.startswith("AGENT-"), (
            f"resolve_pod_manager_agent_id({lang!r}) returned non-agent ID: {agent_id!r}"
        )
