"""experience_design.py — User Stories, User Journeys, Visual Art Direction & Audio Briefs.

Owned by:
- ``AGENT-42-DESIGNER`` (Frontend UI/UX & Graphics Agent, ``gemini-4-carbon``):
  User stories, step-by-step user journeys, modern visual art direction,
  palette/typography/HUD layout, and layered Canvas/SVG/CSS graphics craft.
- ``AGENT-43-AUDIO`` (Sound, SFX & Music Agent, ``gemini-4-neon``):
  Procedural zero-dependency Web Audio API SFX palettes, adaptive looping
  background music mapped onto journey milestones, and volume/mute controls.

Both agents are task-activated strictly on UI, web app, dashboard, or game
missions — pure CLI tools, backend REST APIs, libraries, and analysis-only
missions pay zero latency or token cost.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime
from typing import Any

LOGGER = logging.getLogger(__name__)

VISUAL_BRIEF_SCHEMA_VERSION = "visual_design_brief.v1"
AUDIO_BRIEF_SCHEMA_VERSION = "audio_design_brief.v1"

_GAME_RE = re.compile(
    r"\b(game|arcade|rpg|tactics|strategy|hex|turn[- ]based|platformer|shooter|"
    r"puzzle|roguelike|chess|tetris|pac[- ]?man|snake|military\s+madness|lunar\s+tactics|"
    r"dungeon|canvas|sprite|board\s+game|card\s+game|tower\s+defense)\b",
    re.IGNORECASE,
)
_UI_RE = re.compile(
    r"\b(ui|ux|frontend|front[- ]end|web\s*app|website|landing\s*page|dashboard|"
    r"portal|admin\s*panel|browser|html|css|react|next\.?js|vue|svelte|chart|modal|"
    r"form|wizard|interactive\s+page|gui)\b",
    re.IGNORECASE,
)
_AUDIO_RE = re.compile(
    r"\b(sound|audio|sfx|sound\s*effects?|music|soundtrack|bgm|chime|volume|mute|"
    r"web\s*audio|synthesizer|synth|foley)\b",
    re.IGNORECASE,
)
_MODERN_RE = re.compile(
    r"\b(modern|modernize|remake|rebuild|remaster|redesign|polished|sleek|hd|"
    r"contemporary|next[- ]gen|upgrade\s+visuals|better\s+graphics|look\s+better)\b",
    re.IGNORECASE,
)
_BACKEND_ONLY_RE = re.compile(
    r"\b(cli|command[- ]line|library|sdk|parser|compiler|daemon|rest\s+api|"
    r"microservice|grpc|cron|batch\s+script|console\s+app)\b",
    re.IGNORECASE,
)
_UI_FILE_EXTS = (".html", ".htm", ".css", ".scss", ".tsx", ".jsx", ".vue", ".svelte")
_WEB_LANGS = frozenset({"javascript", "typescript"})
_NON_DESIGN_MISSION_TYPES = frozenset({"ANALYZE_ONLY", "RUN_QC", "ARCHITECTURE_DOCS", "SELF_ANALYZE"})


def _collect_text(
    *,
    prompt: str,
    feature_contract: dict[str, Any] | None,
    mission_contract: dict[str, Any] | None,
    deliverables: list[Any] | None,
) -> tuple[str, list[str]]:
    chunks: list[str] = [str(prompt or "")]
    deliv_paths: list[str] = []
    for src in (feature_contract, mission_contract):
        if not isinstance(src, dict):
            continue
        for key in ("title", "summary", "objective", "user_goal"):
            val = src.get(key)
            if val:
                chunks.append(str(val))
        for list_key in ("functional_requirements", "non_functional_requirements", "acceptance_criteria"):
            vals = src.get(list_key)
            if isinstance(vals, list):
                chunks.extend(str(item) for item in vals[:16])
        raw_delivs = src.get("deliverables")
        if isinstance(raw_delivs, list):
            for item in raw_delivs[:24]:
                if isinstance(item, dict):
                    hint = str(item.get("artifact_hint") or item.get("path") or item.get("name") or "")
                    if hint:
                        deliv_paths.append(hint)
                        chunks.append(hint)
                elif item:
                    text = str(item)
                    deliv_paths.append(text)
                    chunks.append(text)
    if isinstance(deliverables, list):
        for item in deliverables[:24]:
            if isinstance(item, dict):
                hint = str(item.get("artifact_hint") or item.get("path") or item.get("name") or "")
                if hint:
                    deliv_paths.append(hint)
                    chunks.append(hint)
            elif item:
                text = str(item)
                deliv_paths.append(text)
                chunks.append(text)
    return "\n".join(chunks), deliv_paths


def detect_experience_scope(
    *,
    prompt: str,
    target_language: str,
    mission_type: str = "BUILD_NEW",
    feature_contract: dict[str, Any] | None = None,
    mission_contract: dict[str, Any] | None = None,
    deliverables: list[Any] | None = None,
) -> dict[str, Any]:
    """Deterministically detect whether a mission needs UI/UX, User Journeys, and/or Audio."""
    mtype = str(mission_type or "BUILD_NEW").strip().upper()
    lang = str(target_language or "").strip().lower()
    if mtype in _NON_DESIGN_MISSION_TYPES:
        return {
            "needs_visual_design": False,
            "needs_audio_design": False,
            "experience_kind": "none",
            "modern_redesign_requested": False,
            "aesthetic_targets": [],
        }

    corpus, deliv_paths = _collect_text(
        prompt=prompt,
        feature_contract=feature_contract,
        mission_contract=mission_contract,
        deliverables=deliverables,
    )
    has_ui_file = any(
        path.strip().lower().endswith(_UI_FILE_EXTS)
        for path in deliv_paths
    )
    is_game = bool(_GAME_RE.search(corpus))
    is_ui = has_ui_file or bool(_UI_RE.search(corpus))
    explicit_audio = bool(_AUDIO_RE.search(corpus))
    modern_redesign = bool(_MODERN_RE.search(corpus))
    looks_backend_only = bool(_BACKEND_ONLY_RE.search(str(prompt or ""))) and not has_ui_file and not is_game

    # Pure JS/TS backend/library/CLI missions must not trigger design/audio agents.
    if looks_backend_only and not bool(_UI_RE.search(str(prompt or ""))):
        return {
            "needs_visual_design": False,
            "needs_audio_design": False,
            "experience_kind": "none",
            "modern_redesign_requested": modern_redesign,
            "aesthetic_targets": [],
        }

    if not is_game and not is_ui:
        return {
            "needs_visual_design": False,
            "needs_audio_design": False,
            "experience_kind": "none",
            "modern_redesign_requested": modern_redesign,
            "aesthetic_targets": [],
        }

    # For non-web languages without explicit UI file hints, skip unless prompt asks for a game/GUI.
    if lang not in _WEB_LANGS and not has_ui_file and not is_game:
        return {
            "needs_visual_design": False,
            "needs_audio_design": False,
            "experience_kind": "none",
            "modern_redesign_requested": modern_redesign,
            "aesthetic_targets": [],
        }

    if is_game:
        kind = "game"
    elif "dashboard" in corpus.lower() or "admin panel" in corpus.lower():
        kind = "dashboard"
    else:
        kind = "web_app"

    targets: list[str] = []
    if modern_redesign:
        targets.extend(["modern_visual_polish", "layered_depth_and_shading", "high_contrast_hud"])
    if is_game:
        targets.extend(["distinct_unit_silhouettes", "juice_particles_and_feedback", "clear_onboarding_flow"])
    else:
        targets.extend(["clear_information_hierarchy", "responsive_layout", "empty_loading_error_states"])
    if is_game or explicit_audio:
        targets.append("offline_web_audio_with_mute_controls")

    return {
        "needs_visual_design": True,
        "needs_audio_design": bool(is_game or explicit_audio),
        "experience_kind": kind,
        "modern_redesign_requested": modern_redesign,
        "aesthetic_targets": targets,
    }


def _fallback_visual_brief(
    *,
    mission_id: str,
    prompt: str,
    scope: dict[str, Any],
) -> dict[str, Any]:
    kind = str(scope.get("experience_kind") or "web_app")
    modern = bool(scope.get("modern_redesign_requested"))
    if kind == "game":
        stories = [
            {
                "id": "US-01",
                "persona": "Player",
                "goal": "Understand the objective, controls, and start playing within 5 seconds",
                "benefit": "Immediate engagement without confusion",
                "states": ["empty", "loading", "error", "success"],
                "acceptance_criteria": [
                    "Title/briefing screen clearly presents Play/Start CTA and control hints",
                    "Clicking Start transitions cleanly into active gameplay with zero errors",
                ],
            },
            {
                "id": "US-02",
                "persona": "Player",
                "goal": "Clearly distinguish terrain, friendly/enemy units, selection highlights, and actions",
                "benefit": "Confident tactical decisions on every turn or frame",
                "states": ["empty", "loading", "error", "success"],
                "acceptance_criteria": [
                    "Distinct layered unit silhouettes with directional lighting and team badges",
                    "Active selection, valid targets/moves, and HP/status bars are unmistakably readable",
                ],
            },
            {
                "id": "US-03",
                "persona": "Player",
                "goal": "Receive satisfying visual and audio feedback on actions, hits, turns, and win/loss",
                "benefit": "Modern arcade/tactical game feel and clear outcome",
                "states": ["empty", "loading", "error", "success"],
                "acceptance_criteria": [
                    "Particles, hit flashes, camera/float feedback, and audio cues accompany core actions",
                    "Victory/Defeat summary offers instant Retry/Next action without page reload",
                ],
            },
        ]
        journeys = [
            {
                "id": "UJ-01",
                "name": "Launch to First Playable Action",
                "entry_screen": "Title / Mission Briefing Overlay",
                "steps": [
                    {"action": "Open app", "expected_ui_feedback": "Styled title screen over live animated backdrop", "target_state": "title", "audio_cue": "ambient_menu_ready"},
                    {"action": "Click Start / Play", "expected_ui_feedback": "Overlay fades; game board/HUD renders cleanly with active turn/objective prompt", "target_state": "playing", "audio_cue": "ui_start_confirm"},
                    {"action": "Select unit / move / primary input", "expected_ui_feedback": "Immediate highlight, motion/particle response, and HUD counter update", "target_state": "active_play", "audio_cue": "action_select_confirm"},
                ],
                "exit_outcome": "Player completes first meaningful action with visible HUD and audio feedback",
            },
            {
                "id": "UJ-02",
                "name": "Core Loop to Completion & Replay",
                "entry_screen": "Active Playfield",
                "steps": [
                    {"action": "Execute core action / combat / scoring event", "expected_ui_feedback": "Impact VFX, floating numbers/status delta, updated score/HP", "target_state": "action_resolved", "audio_cue": "action_impact"},
                    {"action": "Toggle Audio Mute / Volume in HUD", "expected_ui_feedback": "Clear muted/unmuted icon state persisted in localStorage", "target_state": "audio_toggled", "audio_cue": "ui_toggle"},
                    {"action": "Reach Victory / Game Over and click Restart", "expected_ui_feedback": "Outcome modal with stats and clean state reset", "target_state": "replay_ready", "audio_cue": "victory_or_defeat_stinger"},
                ],
                "exit_outcome": "Clean end-to-end game cycle with instant replayability",
            },
        ]
        graphics = (
            "Modern layered rendering REQUIRED (NO flat unshaded rectangles or bare primitive polygons). "
            "Use multi-stop atmospheric gradients, subtle beveled hex/tile shading with elevation shadows, "
            "ambient occlusion/noise textures, multi-part detailed unit silhouettes with rim highlights, "
            "glowing selection/movement rings, muzzle/impact particle bursts, floating damage/status popups, "
            "and crisp translucent glassmorphic HUD panels anchored cleanly to viewport edges."
        )
        palette = {
            "background": "#0b1220",
            "surface": "rgba(15, 23, 42, 0.86)",
            "accent_primary": "#38bdf8",
            "accent_secondary": "#f59e0b",
            "friendly": "#22c55e",
            "enemy": "#ef4444",
            "text_primary": "#f8fafc",
            "text_muted": "#94a3b8",
        }
    else:
        stories = [
            {
                "id": "US-01",
                "persona": "Operator / User",
                "goal": "Immediately understand the primary workspace action and complete it with minimal friction",
                "benefit": "Fast onboarding and fewer user errors",
                "states": ["empty", "loading", "error", "success"],
                "acceptance_criteria": [
                    "Clear page hierarchy, prominent primary CTA, and labeled form/control affordances",
                    "Empty, loading, error, and success states are explicitly styled and actionable",
                ],
            },
            {
                "id": "US-02",
                "persona": "Operator / User",
                "goal": "Inspect status, filter or update records, and receive immediate visual confirmation",
                "benefit": "Reliable end-to-end workflow confidence",
                "states": ["empty", "loading", "error", "success"],
                "acceptance_criteria": [
                    "Responsive layout at 1280x800 and narrow widths with zero horizontal overflow",
                    "WCAG AA contrast and keyboard-accessible focus states across interactive elements",
                ],
            },
        ]
        journeys = [
            {
                "id": "UJ-01",
                "name": "First-Run Arrival to Primary Action",
                "entry_screen": "Primary Workspace View",
                "steps": [
                    {"action": "Open app", "expected_ui_feedback": "Polished layout with clear header, summary cards, and primary CTA", "target_state": "ready", "audio_cue": "none"},
                    {"action": "Trigger primary action / submit input", "expected_ui_feedback": "Inline validation or loading indicator followed by clear success feedback", "target_state": "action_complete", "audio_cue": "ui_confirm"},
                    {"action": "Inspect updated result / empty or error recovery", "expected_ui_feedback": "Updated data view with clear next steps and zero clipped controls", "target_state": "verified_state", "audio_cue": "none"},
                ],
                "exit_outcome": "User completes core task smoothly across all UI states",
            }
        ]
        graphics = (
            "Cohesive modern design system with CSS custom properties, subtle depth/border hierarchy, "
            "crisp SVG iconography, smooth micro-transitions (<=200ms), balanced whitespace, and responsive grid layout."
        )
        palette = {
            "background": "#0f172a",
            "surface": "#1e293b",
            "accent_primary": "#38bdf8",
            "accent_secondary": "#a78bfa",
            "success": "#22c55e",
            "danger": "#ef4444",
            "text_primary": "#f8fafc",
            "text_muted": "#94a3b8",
        }

    return {
        "schema_version": VISUAL_BRIEF_SCHEMA_VERSION,
        "mission_id": mission_id,
        "agent_id": "AGENT-42-DESIGNER",
        "source": "fallback",
        "experience_kind": kind,
        "modern_redesign_requested": modern,
        "art_direction_summary": (
            f"Modern, high-contrast {kind.replace('_', ' ')} aesthetic for: {str(prompt or '')[:180]}"
            if modern
            else f"Clean, cohesive {kind.replace('_', ' ')} visual system for: {str(prompt or '')[:180]}"
        ),
        "user_stories": stories,
        "user_journeys": journeys,
        "color_palette": palette,
        "typography": {
            "display": "system-ui, 'Segoe UI', Inter, sans-serif (bold, tight tracking)",
            "body": "system-ui, -apple-system, sans-serif (14-16px, 1.5 line-height)",
            "numeric": "tabular-nums monospace for counters, stats, scores, and telemetry",
        },
        "layout_and_hud": (
            "Full-viewport balanced layout at 1280x800 with zero horizontal overflow, clean edge-anchored HUD/nav, "
            "minimum 4.5:1 contrast, visible focus outlines, and explicit empty/loading/error/success states."
        ),
        "graphics_and_rendering": graphics,
        "visual_acceptance_criteria": [
            "No blank canvas, overlapping text, clipped buttons, or horizontal scroll at 1280x800",
            "Modern layered shading, silhouettes, contrast, and polish rather than raw unshaded placeholders",
            "All user journey screens transition cleanly via visible controls with clear feedback",
        ],
        "generated_at": datetime.now(UTC).isoformat(),
    }


def _fallback_audio_brief(
    *,
    mission_id: str,
    scope: dict[str, Any],
    visual_brief: dict[str, Any] | None = None,
) -> dict[str, Any]:
    kind = str(scope.get("experience_kind") or "game")
    journey_cues: list[str] = []
    if isinstance(visual_brief, dict):
        for journey in visual_brief.get("user_journeys") or []:
            if isinstance(journey, dict):
                for step in journey.get("steps") or []:
                    if isinstance(step, dict):
                        cue = str(step.get("audio_cue") or "").strip()
                        if cue and cue != "none" and cue not in journey_cues:
                            journey_cues.append(cue)

    sfx_catalog = [
        {"id": "ui_click", "trigger": "Button / tab / menu click", "recipe": "Short filtered sine/triangle blip (660Hz->880Hz, 65ms, exponential decay)"},
        {"id": "ui_start_confirm", "trigger": "Start / Play / Launch CTA", "recipe": "Warm ascending two-note triad chime (C5->G5, 180ms)"},
        {"id": "action_select_confirm", "trigger": "Unit select / move / item focus", "recipe": "Crisp mechanical tick + subtle bandpass noise click (50ms)"},
        {"id": "action_impact", "trigger": "Combat hit / action complete / collision", "recipe": "Low pitch-drop oscillator (160Hz->42Hz) layered with short lowpass noise burst (220ms)"},
        {"id": "error_invalid", "trigger": "Invalid action / blocked state / form error", "recipe": "Muted descending square pulse (240Hz->180Hz, 120ms)"},
        {"id": "victory_stinger", "trigger": "Level clear / victory / major milestone", "recipe": "Bright major arpeggio chord with gentle reverb-like tail (650ms)"},
        {"id": "defeat_stinger", "trigger": "Game over / failure state", "recipe": "Low minor descending triad with soft lowpass sweep (700ms)"},
    ]
    return {
        "schema_version": AUDIO_BRIEF_SCHEMA_VERSION,
        "mission_id": mission_id,
        "agent_id": "AGENT-43-AUDIO",
        "source": "fallback",
        "experience_kind": kind,
        "architecture": (
            "Create a dedicated zero-dependency Web Audio API module (e.g. `js/audio.js` or `src/audio.ts`). "
            "Do NOT reference external MP3/OGG URLs (they fail offline). Synthesize all SFX and music procedurally "
            "with master GainNode -> DynamicsCompressorNode -> destination plus separate `sfxGain` and `musicGain` buses."
        ),
        "autoplay_unlock_policy": (
            "Lazily instantiate and call `audioCtx.resume()` inside the first user gesture (click/keydown/pointerdown), "
            "wrapping all Web Audio calls in try/catch so environments without audio hardware never throw."
        ),
        "sfx_catalog": sfx_catalog,
        "journey_cues": journey_cues,
        "music_system": (
            "Procedural looping background music scheduler using lookahead Web Audio timing (bass pulse, soft pad chord progression, "
            "and subtle percussion/arpeggio texture). Switch mood/tempo cleanly between menu/title, active play, tension, and victory."
            if kind == "game"
            else "Subtle optional UI audio cues (background music off by default unless requested)."
        ),
        "controls_and_mix": (
            "Render visible, accessible HUD controls for Master Volume slider plus separate SFX Mute and Music Mute toggle buttons "
            "(`aria-pressed` / `aria-label` containing 'mute' or 'audio'), persisted in `localStorage`."
        ),
        "audio_acceptance_criteria": [
            "Dedicated procedural Web Audio module with zero external audio URL dependencies",
            "Safe AudioContext creation and resume on first user gesture with zero uncaught errors",
            "Visible mute/volume controls wired into the HUD and persisted via localStorage",
            "Distinct SFX cues mapped to user journey milestones and adaptive music loop for games",
        ],
        "generated_at": datetime.now(UTC).isoformat(),
    }


async def generate_visual_design_brief(
    *,
    mission_id: str,
    prompt: str,
    target_language: str,
    feature_contract: dict[str, Any] | None = None,
    mission_contract: dict[str, Any] | None = None,
    scope: dict[str, Any] | None = None,
    settings: Any = None,
) -> dict[str, Any]:
    """Generate User Stories, User Journeys, and Visual/Graphics Brief via AGENT-42-DESIGNER."""
    resolved_scope = scope or detect_experience_scope(
        prompt=prompt,
        target_language=target_language,
        feature_contract=feature_contract,
        mission_contract=mission_contract,
    )
    fallback = _fallback_visual_brief(mission_id=mission_id, prompt=prompt, scope=resolved_scope)

    try:
        from . import llm_delegation
        from .llm_delegation.config import current_mission_id
        from .llm_delegation.providers import _call_with_agent_system

        rec = llm_delegation._agent_recommendation("AGENT-42-DESIGNER")
        provider = str(rec.get("provider") or "gemini")
        model = str(rec.get("model") or "gemini-4-carbon")
        contract_summary = json.dumps(
            {
                "title": (feature_contract or {}).get("title") or (mission_contract or {}).get("title") or "",
                "summary": (feature_contract or {}).get("summary") or (mission_contract or {}).get("summary") or "",
                "functional_requirements": (
                    (mission_contract or {}).get("functional_requirements")
                    or (feature_contract or {}).get("functional_requirements")
                    or []
                )[:12],
            },
            ensure_ascii=True,
        )[:3000]
        kl_context = ""
        if settings is not None:
            import asyncio

            from .knowledge_lake import query_agent_context

            kl_context = await asyncio.to_thread(
                query_agent_context,
                settings=settings,
                language=target_language,
                query=f"ux design visual {prompt[:160]}",
                categories=["qc_repair_lesson", "documentation"],
            )
        llm_prompt = (
            (f"Knowledge Lake context:\n{kl_context}\n\n" if kl_context else "")
            + "You are AGENT-42-DESIGNER, Principal UI/UX, User Journey, Graphics & Visual QC Lead.\n"
            "Return ONLY a JSON object with keys:\n"
            "  art_direction_summary (string),\n"
            "  user_stories (array of {id, persona, goal, benefit, states, acceptance_criteria}),\n"
            "  user_journeys (array of {id, name, entry_screen, steps: [{action, expected_ui_feedback, target_state, audio_cue}], exit_outcome}),\n"
            "  color_palette (object of hex/rgba color tokens),\n"
            "  typography (object with display, body, numeric),\n"
            "  layout_and_hud (string),\n"
            "  graphics_and_rendering (string),\n"
            "  visual_acceptance_criteria (array of strings).\n\n"
            f"Experience kind: {resolved_scope.get('experience_kind')}\n"
            f"Modern redesign requested: {resolved_scope.get('modern_redesign_requested')}\n"
            f"Target language: {target_language}\n"
            f"User request: {str(prompt or '')[:1500]}\n"
            f"SOW context: {contract_summary}\n\n"
            "Design rules:\n"
            "- If this is a game remake or 'modern' request, demand genuinely modern layered graphics "
            "(gradients, bevel/elevation shadows, detailed multi-part silhouettes, particles, glowing selection rings, "
            "crisp glassmorphic HUD) — NEVER flat unshaded rectangles or retro bare polygons.\n"
            "- Map concrete user_stories (including empty/loading/error/success states) and step-by-step user_journeys "
            "with matching audio_cue names so AGENT-43-AUDIO can score every key transition.\n"
        )
        mission_token = current_mission_id.set(mission_id)
        try:
            raw, used_provider, used_model, _route = await _call_with_agent_system(
                recommendation=rec,
                prompt=llm_prompt,
                call_context="designer visual_design_brief",
                agent_id="AGENT-42-DESIGNER",
            )
        finally:
            current_mission_id.reset(mission_token)
        if isinstance(raw, dict) and (raw.get("art_direction_summary") or raw.get("user_journeys")):
            return {
                **fallback,
                **{
                    k: v
                    for k, v in raw.items()
                    if not str(k).startswith("__") and v is not None
                },
                "schema_version": VISUAL_BRIEF_SCHEMA_VERSION,
                "mission_id": mission_id,
                "agent_id": "AGENT-42-DESIGNER",
                "source": "llm",
                "model_provider": used_provider or provider,
                "model": used_model or model,
                "experience_kind": resolved_scope.get("experience_kind"),
                "modern_redesign_requested": bool(resolved_scope.get("modern_redesign_requested")),
                "generated_at": datetime.now(UTC).isoformat(),
            }
    except Exception as exc:
        LOGGER.warning("AGENT-42-DESIGNER visual brief fallback for %s: %s", mission_id, exc)
    return fallback


async def generate_audio_design_brief(
    *,
    mission_id: str,
    prompt: str,
    target_language: str,
    feature_contract: dict[str, Any] | None = None,
    mission_contract: dict[str, Any] | None = None,
    scope: dict[str, Any] | None = None,
    visual_brief: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate offline Web Audio SFX & adaptive music brief via AGENT-43-AUDIO."""
    resolved_scope = scope or detect_experience_scope(
        prompt=prompt,
        target_language=target_language,
        feature_contract=feature_contract,
        mission_contract=mission_contract,
    )
    fallback = _fallback_audio_brief(
        mission_id=mission_id,
        scope=resolved_scope,
        visual_brief=visual_brief,
    )

    try:
        from . import llm_delegation
        from .llm_delegation.config import current_mission_id
        from .llm_delegation.providers import _call_with_agent_system

        rec = llm_delegation._agent_recommendation("AGENT-43-AUDIO")
        provider = str(rec.get("provider") or "gemini")
        model = str(rec.get("model") or "gemini-4-neon")
        journeys_excerpt = json.dumps(
            (visual_brief or {}).get("user_journeys") or [],
            ensure_ascii=True,
        )[:2200]
        llm_prompt = (
            "You are AGENT-43-AUDIO, Sound Design, Procedural SFX & Adaptive Music Lead.\n"
            "Return ONLY a JSON object with keys:\n"
            "  architecture (string),\n"
            "  autoplay_unlock_policy (string),\n"
            "  sfx_catalog (array of {id, trigger, recipe}),\n"
            "  music_system (string),\n"
            "  controls_and_mix (string),\n"
            "  audio_acceptance_criteria (array of strings).\n\n"
            f"Experience kind: {resolved_scope.get('experience_kind')}\n"
            f"User request: {str(prompt or '')[:1200]}\n"
            f"User journeys & cues to score: {journeys_excerpt}\n\n"
            "Requirements:\n"
            "- Zero external MP3/WAV/OGG URLs (must work 100% offline in a sandbox via procedural Web Audio API).\n"
            "- Include DynamicsCompressorNode + master/sfx/music gain buses + safe first-gesture AudioContext.resume().\n"
            "- Require visible HUD mute/volume toggles persisted to localStorage.\n"
        )
        mission_token = current_mission_id.set(mission_id)
        try:
            raw, used_provider, used_model, _route = await _call_with_agent_system(
                recommendation=rec,
                prompt=llm_prompt,
                call_context="audio audio_design_brief",
                agent_id="AGENT-43-AUDIO",
            )
        finally:
            current_mission_id.reset(mission_token)
        if isinstance(raw, dict) and (raw.get("sfx_catalog") or raw.get("architecture")):
            return {
                **fallback,
                **{
                    k: v
                    for k, v in raw.items()
                    if not str(k).startswith("__") and v is not None
                },
                "schema_version": AUDIO_BRIEF_SCHEMA_VERSION,
                "mission_id": mission_id,
                "agent_id": "AGENT-43-AUDIO",
                "source": "llm",
                "model_provider": used_provider or provider,
                "model": used_model or model,
                "generated_at": datetime.now(UTC).isoformat(),
            }
    except Exception as exc:
        LOGGER.warning("AGENT-43-AUDIO audio brief fallback for %s: %s", mission_id, exc)
    return fallback


def format_experience_briefs_for_prompt(
    visual_brief: dict[str, Any] | None,
    audio_brief: dict[str, Any] | None,
) -> str:
    """Format compact, actionable User Stories, Journeys, Visual & Audio directives for prompts."""
    sections: list[str] = []
    if isinstance(visual_brief, dict) and visual_brief:
        lines = [
            "UI/UX, User Stories, User Journeys & Graphics Spec (AGENT-42-DESIGNER — REQUIRED):"
        ]
        if visual_brief.get("art_direction_summary"):
            lines.append(f"- Art Direction: {str(visual_brief['art_direction_summary'])[:400]}")
        palette = visual_brief.get("color_palette")
        if isinstance(palette, dict) and palette:
            pairs = ", ".join(f"{k}={v}" for k, v in list(palette.items())[:10])
            lines.append(f"- Palette Tokens: {pairs}")
        if visual_brief.get("typography"):
            typo = visual_brief["typography"]
            typo_str = json.dumps(typo, ensure_ascii=True) if isinstance(typo, dict) else str(typo)
            lines.append(f"- Typography: {typo_str[:300]}")
        if visual_brief.get("layout_and_hud"):
            lines.append(f"- Layout & HUD: {str(visual_brief['layout_and_hud'])[:400]}")
        if visual_brief.get("graphics_and_rendering"):
            lines.append(f"- Graphics & Rendering: {str(visual_brief['graphics_and_rendering'])[:600]}")

        stories = visual_brief.get("user_stories")
        if isinstance(stories, list) and stories:
            lines.append("- User Stories:")
            for st in stories[:6]:
                if isinstance(st, dict):
                    lines.append(
                        f"  * [{st.get('id', 'US')}] As {st.get('persona', 'user')}, "
                        f"{st.get('goal', '')} so that {st.get('benefit', '')}."
                    )
        journeys = visual_brief.get("user_journeys")
        if isinstance(journeys, list) and journeys:
            lines.append("- User Journeys (implement EVERY step & transition cleanly):")
            for j in journeys[:4]:
                if isinstance(j, dict):
                    steps_str = " -> ".join(
                        str(s.get("action") or "")
                        + (f" [{s.get('audio_cue')}]" if s.get("audio_cue") and s.get("audio_cue") != "none" else "")
                        for s in (j.get("steps") or [])[:5]
                        if isinstance(s, dict)
                    )
                    lines.append(f"  * [{j.get('id', 'UJ')}] {j.get('name', '')}: {steps_str}")
        criteria = visual_brief.get("visual_acceptance_criteria")
        if isinstance(criteria, list) and criteria:
            lines.append(
                "- Visual QC Acceptance: " + "; ".join(str(c)[:160] for c in criteria[:5])
            )
        sections.append("\n".join(lines))

    if isinstance(audio_brief, dict) and audio_brief:
        lines = [
            "Sound, Procedural SFX & Adaptive Music Spec (AGENT-43-AUDIO — REQUIRED):"
        ]
        if audio_brief.get("architecture"):
            lines.append(f"- Audio Architecture: {str(audio_brief['architecture'])[:450]}")
        if audio_brief.get("autoplay_unlock_policy"):
            lines.append(f"- Autoplay Unlock: {str(audio_brief['autoplay_unlock_policy'])[:300]}")
        if audio_brief.get("music_system"):
            lines.append(f"- Adaptive Music: {str(audio_brief['music_system'])[:350]}")
        if audio_brief.get("controls_and_mix"):
            lines.append(f"- HUD Audio Controls & Mix: {str(audio_brief['controls_and_mix'])[:350]}")
        sfx = audio_brief.get("sfx_catalog")
        if isinstance(sfx, list) and sfx:
            lines.append("- SFX Cues:")
            for item in sfx[:8]:
                if isinstance(item, dict):
                    lines.append(
                        f"  * {item.get('id', 'sfx')} ({item.get('trigger', '')}): {str(item.get('recipe', ''))[:180]}"
                    )
        sections.append("\n".join(lines))

    return ("\n\n".join(sections) + "\n\n") if sections else ""


__all__ = [
    "AUDIO_BRIEF_SCHEMA_VERSION",
    "VISUAL_BRIEF_SCHEMA_VERSION",
    "detect_experience_scope",
    "format_experience_briefs_for_prompt",
    "generate_audio_design_brief",
    "generate_visual_design_brief",
]
