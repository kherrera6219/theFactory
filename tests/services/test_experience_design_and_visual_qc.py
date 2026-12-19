"""Unit tests for experience_design, visual_qc, prompt injection, and polish rollback."""

from __future__ import annotations

import base64
import json
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services.orchestrator.orchestrator import experience_design, visual_qc
from services.orchestrator.orchestrator.llm_delegation import prompts as llm_prompts
from services.orchestrator.orchestrator.llm_delegation import providers as llm_providers
from services.orchestrator.orchestrator.mission_flow_v2 import phases_runtime

_PROVIDER_MEDIA_RE = re.compile(
    r"data:((?:image|application)/[a-zA-Z0-9.+-]+);base64,([a-zA-Z0-9+/=\s]+)"
)


def test_detect_experience_scope_routes_game_dashboard_and_backend() -> None:
    game_scope = experience_design.detect_experience_scope(
        prompt="Rebuild Military Madness with modern graphics and sound effects",
        target_language="typescript",
        mission_type="BUILD_NEW",
    )
    assert game_scope["needs_visual_design"] is True
    assert game_scope["needs_audio_design"] is True
    assert game_scope["experience_kind"] == "game"
    assert game_scope["modern_redesign_requested"] is True

    dash_scope = experience_design.detect_experience_scope(
        prompt="Build an operations dashboard web app with React charts",
        target_language="typescript",
        mission_type="BUILD_NEW",
    )
    assert dash_scope["needs_visual_design"] is True
    assert dash_scope["needs_audio_design"] is False
    assert dash_scope["experience_kind"] == "dashboard"

    cli_scope = experience_design.detect_experience_scope(
        prompt="Build a fast CLI parser library in TypeScript",
        target_language="typescript",
        mission_type="BUILD_NEW",
    )
    assert cli_scope["needs_visual_design"] is False
    assert cli_scope["needs_audio_design"] is False

    api_scope = experience_design.detect_experience_scope(
        prompt="Create a REST API microservice for invoices",
        target_language="python",
        mission_type="BUILD_NEW",
    )
    assert api_scope["needs_visual_design"] is False
    assert api_scope["needs_audio_design"] is False

    analyze_scope = experience_design.detect_experience_scope(
        prompt="Rebuild Military Madness with modern graphics",
        target_language="typescript",
        mission_type="ANALYZE_ONLY",
    )
    assert analyze_scope["needs_visual_design"] is False
    assert analyze_scope["needs_audio_design"] is False


@pytest.mark.asyncio
async def test_generate_briefs_llm_and_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_visual_llm = AsyncMock(
        return_value=(
            {
                "art_direction_summary": "Tactical glassmorphic hex battlefield",
                "color_palette": {"bg": "#0b1120", "accent": "#38bdf8"},
                "user_stories": [
                    {
                        "id": "US-01",
                        "persona": "Commander",
                        "goal": "launch a skirmish immediately",
                        "benefit": "zero onboarding friction",
                    }
                ],
                "user_journeys": [
                    {
                        "id": "UJ-01",
                        "name": "Boot to First Turn",
                        "steps": [
                            {"action": "Click Play", "audio_cue": "ui_start_confirm"}
                        ],
                    }
                ],
                "visual_acceptance_criteria": ["Layered unit sprites with shadows"],
            },
            "gemini",
            "gemini-4-carbon",
            "primary",
        )
    )
    monkeypatch.setattr(llm_providers, "_call_with_agent_system", mock_visual_llm)

    visual_brief = await experience_design.generate_visual_design_brief(
        mission_id="mission-exp-1",
        prompt="Modernize Military Madness hex tactics game",
        target_language="typescript",
    )
    assert visual_brief["source"] == "llm"
    assert visual_brief["agent_id"] == "AGENT-42-DESIGNER"
    assert visual_brief["model"] == "gemini-4-carbon"
    assert visual_brief["user_journeys"][0]["id"] == "UJ-01"
    call_kwargs = mock_visual_llm.await_args.kwargs
    assert call_kwargs["agent_id"] == "AGENT-42-DESIGNER"

    mock_audio_llm = AsyncMock(
        return_value=(
            {
                "architecture": "Offline Web Audio engine with DynamicsCompressorNode",
                "sfx_catalog": [{"id": "ui_start_confirm", "trigger": "Play click", "recipe": "sine triad"}],
            },
            "gemini",
            "gemini-4-neon",
            "primary",
        )
    )
    monkeypatch.setattr(llm_providers, "_call_with_agent_system", mock_audio_llm)
    audio_brief = await experience_design.generate_audio_design_brief(
        mission_id="mission-exp-1",
        prompt="Modernize Military Madness hex tactics game",
        target_language="typescript",
        visual_brief=visual_brief,
    )
    assert audio_brief["source"] == "llm"
    assert audio_brief["agent_id"] == "AGENT-43-AUDIO"
    assert audio_brief["model"] == "gemini-4-neon"

    # Fallback path when provider raises
    monkeypatch.setattr(
        llm_providers,
        "_call_with_agent_system",
        AsyncMock(side_effect=RuntimeError("provider offline")),
    )
    fb_visual = await experience_design.generate_visual_design_brief(
        mission_id="mission-exp-2",
        prompt="Modernize Military Madness hex tactics game",
        target_language="typescript",
    )
    assert fb_visual["source"] == "fallback"
    assert fb_visual["user_stories"]
    assert fb_visual["user_journeys"]

    fb_audio = await experience_design.generate_audio_design_brief(
        mission_id="mission-exp-2",
        prompt="Modernize Military Madness hex tactics game",
        target_language="typescript",
        visual_brief=fb_visual,
    )
    assert fb_audio["source"] == "fallback"
    assert fb_audio["sfx_catalog"]


def test_prompts_inject_experience_briefs_and_visual_feedback() -> None:
    visual_brief = {
        "art_direction_summary": "High-contrast tactical sci-fi UI",
        "color_palette": {"primary": "#0f172a"},
        "user_stories": [
            {"id": "US-01", "persona": "Player", "goal": "start fast", "benefit": "fun"}
        ],
        "user_journeys": [
            {"id": "UJ-01", "name": "Start Flow", "steps": [{"action": "Click Play", "audio_cue": "start_chime"}]}
        ],
    }
    audio_brief = {
        "architecture": "Procedural Web Audio bus",
        "sfx_catalog": [{"id": "start_chime", "trigger": "start", "recipe": "triangle sweep"}],
    }
    mission_context = {
        "prompt": "Build a modern tactics game",
        "visual_design_brief": visual_brief,
        "audio_design_brief": audio_brief,
        "visual_qc_feedback": {
            "visual_score": 52,
            "ux_journey_score": 61,
            "modernity_grade": "basic",
            "audio_verdict": "MISSING",
            "layout_defects": ["Horizontal overflow of 64px"],
            "journey_findings": ["Start button did not update DOM"],
            "visual_upgrade_actions": ["Add layered gradients and sprites"],
            "audio_findings": ["Missing AudioContext engine"],
        },
    }
    contract = {
        "contract_summary": "Hex tactics web game",
        "acceptance_criteria": ["Starts cleanly"],
    }
    specialist_prompt = llm_prompts._build_specialist_prompt(
        mission_context={
            **mission_context,
            "requested_target_language": "typescript",
            "mission_contract": contract,
        },
        specialist_agent_id="AGENT-12-TS",
        pod_manager_agent_id="AGENT-20-POD-A",
        recommended_provider="gemini",
        recommended_model="gemini-4-neon",
    )
    assert "AGENT-42-DESIGNER" in specialist_prompt
    assert "AGENT-43-AUDIO" in specialist_prompt
    assert "US-01" in specialist_prompt
    assert "UJ-01" in specialist_prompt
    assert "start_chime" in specialist_prompt

    codegen_prompt = llm_prompts._build_codegen_prompt(
        mission_context=mission_context,
        mission_contract=contract,
        logicnodes=[],
        target_language="typescript",
        specialist_agent_id="AGENT-12-TS",
        recommended_provider="gemini",
        recommended_model="gemini-4-neon",
    )
    assert "AGENT-42-DESIGNER" in codegen_prompt
    assert "AGENT-43-AUDIO" in codegen_prompt
    assert "Visual, UX Journey & Audio Polish Pass" in codegen_prompt
    assert "Horizontal overflow of 64px" in codegen_prompt
    assert "Missing AudioContext engine" in codegen_prompt


def test_parse_visual_qc_result_and_static_audit() -> None:
    payload = {"verdict": "PASS", "canvasNonBlank": True, "distinctColors": 18, "journeyChanged": True}
    stdout = f"booting chromium\n{visual_qc.VISUAL_QC_RESULT_PREFIX}{json.dumps(payload)}\n"
    parsed = visual_qc.parse_visual_qc_result(stdout)
    assert parsed == payload
    assert visual_qc.parse_visual_qc_result("no marker here") == {}

    output = {
        "files": [
            {
                "path": "index.html",
                "content": (
                    "<meta name='viewport' content='width=device-width'>"
                    "<canvas id='board'></canvas>"
                    "<button id='play'>Play</button>"
                    "<button id='mute'>Mute</button>"
                    "<style>body{background:linear-gradient(#000,#111);box-shadow:0 4px 12px #000;}</style>"
                    "<script>const ctx = new AudioContext(); ctx.createDynamicsCompressor(); "
                    "ctx.createOscillator(); ctx.resume(); localStorage.setItem('mute','0');</script>"
                ),
            }
        ]
    }
    audit = visual_qc.static_visual_audio_audit(output, needs_audio_design=True)
    assert audit["has_canvas"] is True
    assert audit["has_gradients"] is True
    assert audit["has_shadows_or_glow"] is True
    assert audit["has_cta"] is True
    assert audit["audio"]["contexts"] == 1
    assert audit["audio"]["hasCompressor"] is True
    assert audit["audio"]["muteControlDetected"] is True
    assert audit["audio"]["persistsAudioPrefs"] is True


@pytest.mark.asyncio
async def test_review_visual_and_audio_quality_multimodal_delimiters_and_persistence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    img1 = base64.b64encode(b"\xff\xd8\xff\xe0FIRST_JPEG_BYTES").decode("ascii")
    img2 = base64.b64encode(b"\xff\xd8\xff\xe0SECOND_JPEG_BYTES").decode("ascii")
    captured_prompt: dict[str, str] = {}

    async def fake_call_with_agent_system(
        *, recommendation, prompt, call_context, agent_id, max_tokens=None
    ):
        captured_prompt["text"] = prompt
        captured_prompt["agent_id"] = agent_id
        return (
            {
                "visual_score": 88,
                "ux_journey_score": 84,
                "modernity_grade": "modern_studio",
                "layout_defects": [],
                "journey_findings": [],
                "visual_upgrade_actions": [],
                "needs_visual_repair": False,
            },
            "gemini",
            "gemini-4-carbon",
            "primary",
        )

    monkeypatch.setattr(llm_providers, "_call_with_agent_system", fake_call_with_agent_system)

    telemetry = {
        "capture_mode": "chromium_live",
        "page": "index.html",
        "screenshots": [
            {"label": "initial", "mime_type": "image/jpeg", "base64": img1},
            {"label": "active", "mime_type": "image/jpeg", "base64": img2},
        ],
        "metrics": {
            "overflowPx": 0,
            "clippedButtons": [],
            "canvasCount": 1,
            "canvasNonBlank": True,
            "distinctColors": 24,
            "clickedLabels": ["Play"],
            "journeyChanged": True,
            "pageErrors": [],
        },
        "audio": {"contexts": 1, "muteControlDetected": True},
        "static_audit": {"has_canvas": True, "audio": {"contexts": 1, "muteControlDetected": True}},
    }

    report = await visual_qc.review_visual_and_audio_quality(
        mission_id="mission-vis-1",
        telemetry=telemetry,
        visual_brief={"modern_redesign_requested": True, "user_stories": [{}], "user_journeys": [{}, {}]},
        audio_brief={"sfx_catalog": [{}]},
        output_dir=tmp_path,
    )

    assert captured_prompt["agent_id"] == "AGENT-42-DESIGNER"
    matches = list(_PROVIDER_MEDIA_RE.finditer(captured_prompt["text"]))
    assert len(matches) == 2
    assert matches[0].group(1) == "image/jpeg"
    assert matches[0].group(2) == img1
    assert matches[1].group(1) == "image/jpeg"
    assert matches[1].group(2) == img2

    # Persisted on disk and stripped of raw base64 in returned report
    assert len(report["screenshot_files"]) == 2
    for path_str in report["screenshot_files"]:
        assert Path(path_str).exists()
        assert ".visual-qc" in path_str
    serialized = json.dumps(report)
    assert img1 not in serialized
    assert img2 not in serialized
    assert report["visual_score"] == 88
    assert report["ux_journey_score"] == 84
    assert report["modernity_grade"] == "modern_studio"
    assert report["audio_verdict"] == "PASS"
    assert report["user_story_count"] == 1
    assert report["user_journey_count"] == 2


@pytest.mark.asyncio
async def test_maybe_run_visual_audio_qc_polish_success_and_rollback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def make_mission(mission_id: str) -> SimpleNamespace:
        return SimpleNamespace(
            mission_id=mission_id,
            prompt="Modernize Military Madness game",
            requested_target_language="typescript",
            metadata={},
        )

    settings = SimpleNamespace(
        delivery_dir=str(tmp_path),
        visual_qc_enabled=True,
        visual_qc_enforcement_enabled=False,
    )

    monkeypatch.setattr(
        phases_runtime._pkg().storage,
        "update_mission_metadata",
        lambda _s, _mid, meta: SimpleNamespace(
            mission_id=_mid,
            requested_target_language="typescript",
            metadata=dict(meta),
        ),
    )

    # Case 1: Polish succeeds and keeps functional QC green
    qc_reports = [
        {
            "verdict": "WARN",
            "visual_score": 55,
            "ux_journey_score": 60,
            "modernity_grade": "basic",
            "audio_verdict": "MISSING",
            "needs_visual_repair": True,
            "layout_defects": ["Flat canvas"],
            "journey_findings": [],
            "visual_upgrade_actions": ["Add gradients + audio"],
            "audio_findings": ["Missing AudioContext"],
            "mute_control_detected": False,
        },
        {
            "verdict": "PASS",
            "visual_score": 86,
            "ux_journey_score": 84,
            "modernity_grade": "modern_studio",
            "audio_verdict": "PASS",
            "needs_visual_repair": False,
            "layout_defects": [],
            "journey_findings": [],
            "visual_upgrade_actions": [],
            "audio_findings": [],
            "mute_control_detected": True,
        },
    ]
    monkeypatch.setattr(
        visual_qc,
        "run_visual_audio_qc",
        AsyncMock(side_effect=qc_reports),
    )
    monkeypatch.setattr(
        phases_runtime._pkg(),
        "generate_code_from_contract",
        AsyncMock(
            return_value={
                "generated_code": "## FILE index.html\n<canvas></canvas><button>Mute</button><script>new AudioContext()</script>\n"
            }
        ),
    )
    monkeypatch.setattr(
        phases_runtime,
        "run_runtime_qc",
        AsyncMock(return_value={"verdict": "PASS", "browser_smoke": {"audio": {"contexts": 1}}}),
    )
    monkeypatch.setattr(
        phases_runtime,
        "_ensure_verified_build_artifact",
        AsyncMock(side_effect=lambda **kw: kw["mission"]),
    )

    orig_output = {
        "generated_code": "## FILE index.html\n<canvas></canvas>\n",
        "files": [{"path": "index.html", "content": "<canvas></canvas>\n"}],
    }
    meta1 = {
        "visual_design_brief": {"modern_redesign_requested": True},
        "audio_design_brief": {"sfx_catalog": []},
        "generated_output": dict(orig_output),
    }
    updated1, blocked1 = await phases_runtime._maybe_run_visual_audio_qc_and_polish(
        app=SimpleNamespace(),
        settings=settings,
        mission=make_mission("mission-polish-ok"),
        metadata=meta1,
        generated_output=dict(orig_output),
        manifest={},
        execution={},
        target_language="typescript",
    )
    assert blocked1 is False
    assert updated1.metadata["visual_qc_repair_attempted"] is True
    assert updated1.metadata["visual_qc_repair_rolled_back"] is False
    assert updated1.metadata["visual_qc_report"]["verdict"] == "PASS"
    assert "AudioContext" in updated1.metadata["generated_output"]["generated_code"]

    # Case 2: Functional QC regresses -> rolls back cleanly to original output
    monkeypatch.setattr(
        visual_qc,
        "run_visual_audio_qc",
        AsyncMock(return_value=qc_reports[0]),
    )
    monkeypatch.setattr(
        phases_runtime,
        "run_runtime_qc",
        AsyncMock(return_value={"verdict": "FAIL"}),
    )
    meta2 = {
        "visual_design_brief": {"modern_redesign_requested": True},
        "audio_design_brief": {"sfx_catalog": []},
        "generated_output": dict(orig_output),
    }
    updated2, blocked2 = await phases_runtime._maybe_run_visual_audio_qc_and_polish(
        app=SimpleNamespace(),
        settings=settings,
        mission=make_mission("mission-polish-rollback"),
        metadata=meta2,
        generated_output=dict(orig_output),
        manifest={},
        execution={},
        target_language="typescript",
    )
    assert blocked2 is False
    assert updated2.metadata["visual_qc_repair_rolled_back"] is True
    assert updated2.metadata["generated_output"]["generated_code"] == orig_output["generated_code"]

    # Case 3: Enforcement mode blocks only on FAIL verdict
    enforce_settings = SimpleNamespace(
        delivery_dir=str(tmp_path),
        visual_qc_enabled=True,
        visual_qc_enforcement_enabled=True,
    )
    monkeypatch.setattr(
        visual_qc,
        "run_visual_audio_qc",
        AsyncMock(
            return_value={
                "verdict": "FAIL",
                "visual_score": 30,
                "ux_journey_score": 40,
                "modernity_grade": "poor",
                "audio_verdict": "MISSING",
                "needs_visual_repair": False,
                "mute_control_detected": False,
            }
        ),
    )
    meta3 = {
        "visual_design_brief": {"modern_redesign_requested": True},
        "visual_qc_repair_attempted": True,
        "generated_output": dict(orig_output),
    }
    _updated3, blocked3 = await phases_runtime._maybe_run_visual_audio_qc_and_polish(
        app=SimpleNamespace(),
        settings=enforce_settings,
        mission=make_mission("mission-polish-block"),
        metadata=meta3,
        generated_output=dict(orig_output),
        manifest={},
        execution={},
        target_language="typescript",
    )
    assert blocked3 is True
