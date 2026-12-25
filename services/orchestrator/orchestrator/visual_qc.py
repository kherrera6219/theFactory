"""visual_qc.py — Multimodal Visual, User-Journey & Web Audio QC Gate.

Captures real headless Chromium screenshots + layout/canvas/journey/Web Audio
telemetry inside the hardened offline ``thefactory/sandbox-browser:1`` image
(via ``sandbox_exec.run_in_sandbox`` — never a second docker command and never
relaxing ``SANDBOX_SECURITY_FLAGS``), falls back cleanly to ``browser_smoke``
telemetry + deterministic static bundle audit when Chromium image is absent,
saves screenshots under ``<delivery_dir>/.visual-qc/`` (never persisting raw
base64 blobs in PostgreSQL), and invokes ``AGENT-42-DESIGNER`` (multimodal
``gemini-4-carbon``) to grade visual modernity, UX journeys, and audio wiring.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import shlex
import tempfile
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .sandbox_exec import run_in_sandbox, workspace_root

LOGGER = logging.getLogger(__name__)

VISUAL_QC_SCHEMA_VERSION = "visual_qc_report.v1"
VISUAL_QC_RESULT_PREFIX = "VISUAL_QC_RESULT "
VISUAL_QC_SCREENSHOT_PREFIX = "VISUAL_QC_SCREENSHOT "
_MAX_SCREENSHOT_BYTES = 2 * 1024 * 1024
_HTML_EXTS = (".html", ".htm")
_WEB_LANGS = frozenset({"javascript", "typescript"})
_MUTE_RE = re.compile(r"\b(mute|unmute|sound|audio|sfx|music|volume)\b", re.IGNORECASE)
_EXTERNAL_AUDIO_RE = re.compile(
    r"https?://[^\s\"'()]+\.(?:mp3|wav|ogg|m4a)(?:[?#][^\s\"'()]*)?",
    re.IGNORECASE,
)


def _collect_html_pages(generated_output: dict[str, Any]) -> list[str]:
    pages: list[str] = []
    files = generated_output.get("files")
    if isinstance(files, list):
        for item in files:
            if isinstance(item, dict):
                p = str(item.get("path") or "").strip().replace("\\", "/")
                if p.lower().endswith(_HTML_EXTS):
                    pages.append(p)
    bundle = str(generated_output.get("generated_code") or generated_output.get("code") or "")
    if not pages and bundle:
        pages = [
            str(m.group(1)).strip().replace("\\", "/")
            for m in re.finditer(r"(?m)^##\s*FILE\s+([^\r\n]+)$", bundle)
            if str(m.group(1)).strip().lower().endswith(_HTML_EXTS)
        ]
    if not pages:
        fn = str(generated_output.get("filename") or "").strip().replace("\\", "/")
        if fn.lower().endswith(_HTML_EXTS):
            pages.append(fn)
    return pages


def _find_browser_page_in_output(generated_output: dict[str, Any] | None) -> str | None:
    if not isinstance(generated_output, dict):
        return None
    pages = _collect_html_pages(generated_output)
    if not pages:
        return None
    pages.sort(key=lambda p: (Path(p).name.lower() != "index.html", p.count("/"), p))
    return pages[0]


def _extract_files_list(raw_files: list[Any]) -> dict[str, str]:
    files_map: dict[str, str] = {}
    for item in raw_files:
        if not isinstance(item, dict):
            continue
        path = str(item.get("path") or "").strip().replace("\\", "/").lstrip("/")
        if path and ".." not in Path(path).parts:
            files_map[path] = str(item.get("content") or "")
    return files_map


def _extract_bundle_files(generated_output: dict[str, Any] | None) -> dict[str, str]:
    if not isinstance(generated_output, dict):
        return {}
    raw_files = generated_output.get("files")
    if isinstance(raw_files, list):
        files_map = _extract_files_list(raw_files)
        if files_map:
            return files_map
    bundle = str(generated_output.get("generated_code") or generated_output.get("code") or "")
    if not bundle:
        return {}
    parts = list(re.finditer(r"(?m)^##\s*FILE\s+([^\r\n]+)$", bundle))
    if not parts:
        fn = str(generated_output.get("filename") or "index.html").strip().replace("\\", "/").lstrip("/")
        return {fn: bundle}
    files_map = {}
    for idx, m in enumerate(parts):
        path = str(m.group(1)).strip().replace("\\", "/").lstrip("/")
        start = m.end()
        end = parts[idx + 1].start() if idx + 1 < len(parts) else len(bundle)
        if path and ".." not in Path(path).parts:
            files_map[path] = bundle[start:end].lstrip("\r\n")
    return files_map


def static_visual_audio_audit(
    generated_output: dict[str, Any] | None,
    *,
    needs_audio_design: bool = False,
) -> dict[str, Any]:
    """Deterministic static audit for CSS craft, Canvas layering, Web Audio, and mute UX."""
    files = _extract_bundle_files(generated_output)
    combined = "\n".join(files.values())
    lower = combined.lower()
    has_canvas = "<canvas" in lower or "getcontext('2d')" in lower or 'getcontext("2d")' in lower
    has_gradients = any(
        tok in lower for tok in ("createlinergradient", "createlineargradient", "createradialgradient", "linear-gradient", "radial-gradient")
    )
    has_shadows_or_glow = any(
        tok in lower for tok in ("shadowblur", "box-shadow", "text-shadow", "backdrop-filter")
    )
    has_animations = any(
        tok in lower for tok in ("requestanimationframe", "@keyframes", "transition:", "particle")
    )
    has_web_audio = any(
        tok in combined for tok in ("AudioContext", "webkitAudioContext", "createOscillator", "createGain")
    )
    has_audio_resume = ".resume(" in combined
    has_compressor = "createDynamicsCompressor" in combined
    has_mute_control = bool(
        re.search(
            r"(?:<button|<input)[^>]*(?:mute|sound|audio|sfx|music|volume)|id=['\"][^'\"]*(?:mute|audio|sound|volume)",
            combined,
            re.IGNORECASE,
        )
    )
    has_local_storage_audio = "localstorage" in lower and bool(_MUTE_RE.search(combined))
    external_audio_urls = _EXTERNAL_AUDIO_RE.findall(combined)
    has_cta = bool(
        re.search(r"<button[^>]*>\s*(?:start|play|launch|begin|new game|enter|submit|continue)", combined, re.IGNORECASE)
    )
    has_responsive_meta = "viewport" in lower
    return {
        "file_count": len(files),
        "has_canvas": has_canvas,
        "has_gradients": has_gradients,
        "has_shadows_or_glow": has_shadows_or_glow,
        "has_animations": has_animations,
        "has_cta": has_cta,
        "has_responsive_meta": has_responsive_meta,
        "audio": {
            "contexts": 1 if has_web_audio else 0,
            "oscillatorStarts": 1 if "createOscillator" in combined else 0,
            "bufferStarts": 1 if "createBufferSource" in combined else 0,
            "resumes": 1 if has_audio_resume else 0,
            "hasCompressor": has_compressor,
            "muteControlDetected": has_mute_control,
            "persistsAudioPrefs": has_local_storage_audio,
            "externalAudioUrls": external_audio_urls[:5],
            "needsAudioDesign": needs_audio_design,
        },
    }


def parse_visual_qc_result(stdout: str) -> dict[str, Any]:
    lines = str(stdout or "").splitlines()
    parsed: dict[str, Any] = {}
    for line in reversed(lines):
        if line.startswith(VISUAL_QC_RESULT_PREFIX):
            with suppress(ValueError):
                candidate = json.loads(line[len(VISUAL_QC_RESULT_PREFIX) :])
                if isinstance(candidate, dict):
                    parsed = candidate
                    break
    if not parsed:
        return {}
    extra_shots: list[dict[str, str]] = []
    for line in lines:
        if not line.startswith(VISUAL_QC_SCREENSHOT_PREFIX):
            continue
        parts = line[len(VISUAL_QC_SCREENSHOT_PREFIX) :].split(" ", 2)
        if len(parts) == 3:
            label, mime_type, b64_data = parts[0].strip(), parts[1].strip(), parts[2].strip()
            if label and mime_type and b64_data and len(b64_data) % 4 == 0:
                extra_shots.append(
                    {"label": label, "mime_type": mime_type, "base64": b64_data}
                )
    if extra_shots and not parsed.get("screenshots"):
        parsed["screenshots"] = extra_shots
    return parsed


def _stage_bundle_to_dir(target_dir: Path, files: dict[str, str]) -> None:
    target_dir.mkdir(parents=True, exist_ok=True)
    base = target_dir.resolve()
    for rel, content in files.items():
        clean_rel = str(rel).strip().replace("\\", "/").lstrip("/")
        if not clean_rel or ".." in Path(clean_rel).parts:
            continue
        dest = (base / clean_rel).resolve()
        if base not in dest.parents:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")


async def capture_visual_audio_telemetry(
    *,
    mission_id: str,
    generated_output: dict[str, Any],
    language: str,
    settings: Any,
    browser_smoke_audio: dict[str, Any] | None = None,
    needs_audio_design: bool = False,
) -> dict[str, Any]:
    """Capture Chromium screenshots + DOM/Canvas/Audio telemetry via sandbox_exec."""
    page = _find_browser_page_in_output(generated_output)
    static_audit = static_visual_audio_audit(
        generated_output,
        needs_audio_design=needs_audio_design,
    )
    if page is None or str(language or "").strip().lower() not in _WEB_LANGS:
        return {
            "capture_mode": "static_audit",
            "page": page,
            "screenshots": [],
            "metrics": static_audit,
            "audio": browser_smoke_audio or static_audit.get("audio") or {},
            "static_audit": static_audit,
        }

    files = _extract_bundle_files(generated_output)
    browser_image = str(
        getattr(settings, "sandbox_browser_image", "thefactory/sandbox-browser:1")
        or "thefactory/sandbox-browser:1"
    ).strip()
    docker_bin = str(getattr(settings, "docker_bin", "docker") or "docker")

    if files and browser_image:
        ws_parent = workspace_root()
        tmp_dir_obj = tempfile.TemporaryDirectory(
            prefix=f"visual-qc-{mission_id[:12]}-",
            dir=ws_parent,
        )
        try:
            stage_path = Path(tmp_dir_obj.name)
            await asyncio.to_thread(_stage_bundle_to_dir, stage_path, files)
            prov_manifest = (
                generated_output.get("provisioning_manifest")
                if isinstance(generated_output.get("provisioning_manifest"), dict)
                else None
            )
            deps_dir = str((prov_manifest or {}).get("dep_cache_dir") or "").strip() or None
            result = await run_in_sandbox(
                workspace_dir=stage_path,
                base_image=browser_image,
                command=f"/opt/factory/visual-qc {shlex.quote(page)}",
                timeout_seconds=45,
                memory_mb=512,
                docker_bin=docker_bin,
                deps_dir=deps_dir,
                env_vars={
                    "HOME": "/tmp",  # nosec B108 — container-internal tmpfs mount
                    "TMPDIR": "/tmp",  # nosec B108 — container-internal tmpfs mount
                    "XDG_CONFIG_HOME": "/tmp",  # nosec B108 — container-internal tmpfs mount
                    "XDG_CACHE_HOME": "/tmp",  # nosec B108 — container-internal tmpfs mount
                },
            )
            parsed = parse_visual_qc_result(result.stdout)
            if not result.infrastructure_error and parsed:
                return {
                    "capture_mode": "chromium_live",
                    "page": parsed.get("page") or page,
                    "verdict": parsed.get("verdict") or ("PASS" if result.succeeded else "FAIL"),
                    "screenshots": parsed.get("screenshots") if isinstance(parsed.get("screenshots"), list) else [],
                    "metrics": {
                        "viewport": parsed.get("viewport") or "1280x800",
                        "overflowPx": int(parsed.get("overflowPx") or 0),
                        "clippedButtons": list(parsed.get("clippedButtons") or [])[:10],
                        "lowContrastControls": list(parsed.get("lowContrastControls") or [])[:10],
                        "canvasCount": int(parsed.get("canvasCount") or 0),
                        "canvasNonBlank": bool(parsed.get("canvasNonBlank")),
                        "distinctColors": int(parsed.get("distinctColors") or 0),
                        "clickedLabels": list(parsed.get("clickedLabels") or [])[:6],
                        "interactionSweep": list(parsed.get("interactionSweep") or [])[:6],
                        "deadClicks": list(parsed.get("deadClicks") or [])[:6],
                        "errorSweepVerdict": str(
                            parsed.get("errorSweepVerdict")
                            or (
                                "FAIL"
                                if (
                                    parsed.get("pageErrors")
                                    or parsed.get("consoleErrors")
                                    or parsed.get("deadClicks")
                                )
                                else "PASS"
                            )
                        ).upper(),
                        "journeyChanged": bool(parsed.get("journeyChanged")),
                        "consoleErrors": list(parsed.get("consoleErrors") or [])[:10],
                        "pageErrors": list(parsed.get("pageErrors") or [])[:10],
                        "failedRequests": list(parsed.get("failedRequests") or [])[:10],
                    },
                    "audio": parsed.get("audio") if isinstance(parsed.get("audio"), dict) else (browser_smoke_audio or static_audit.get("audio") or {}),
                    "static_audit": static_audit,
                }
        except Exception as exc:
            LOGGER.info("visual_qc chromium capture unavailable for %s (%s); using fallback", mission_id, exc)
        finally:
            with suppress(OSError):
                tmp_dir_obj.cleanup()

    mode = "jsdom_fallback" if isinstance(browser_smoke_audio, dict) and browser_smoke_audio else "static_audit"
    return {
        "capture_mode": mode,
        "page": page,
        "screenshots": [],
        "metrics": static_audit,
        "audio": browser_smoke_audio or static_audit.get("audio") or {},
        "static_audit": static_audit,
    }


def _save_screenshots(
    screenshots: list[Any],
    *,
    output_dir: Path | None,
    mission_id: str,
    settings: Any = None,
) -> tuple[list[str], list[tuple[str, str, str]], list[dict[str, Any]]]:
    """Persist JPEGs under ``<output_dir>/.visual-qc/<mission_id>/`` and mirror to SeaweedFS/S3."""
    saved_paths: list[str] = []
    inline_items: list[tuple[str, str, str]] = []
    object_refs: list[dict[str, Any]] = []
    safe_mission = re.sub(r"[^a-zA-Z0-9_-]", "", mission_id)
    for idx, item in enumerate(screenshots[:3]):
        if not isinstance(item, dict):
            continue
        b64 = str(item.get("base64") or "").strip()
        mime = str(item.get("mime_type") or "image/jpeg").strip()
        label = re.sub(r"[^a-zA-Z0-9_-]", "", str(item.get("label") or f"frame-{idx}")) or f"frame-{idx}"
        if not b64 or not mime.startswith("image/"):
            continue
        try:
            raw_bytes = base64.b64decode(b64, validate=False)
        except Exception as exc:
            LOGGER.warning(
                "skipping corrupt base64 visual QC screenshot %s for mission %s: %s",
                label,
                mission_id,
                exc,
            )
            continue
        if not raw_bytes or len(raw_bytes) > _MAX_SCREENSHOT_BYTES:
            continue
        inline_items.append((label, mime, b64))
        ext = ".png" if "png" in mime else ".jpg"
        if output_dir is not None:
            dest_dir = output_dir / ".visual-qc" / safe_mission
            try:
                dest_dir.mkdir(parents=True, exist_ok=True)
                dest = dest_dir / f"{label}{ext}"
                dest.write_bytes(raw_bytes)
                saved_paths.append(str(dest))
            except OSError as exc:
                LOGGER.warning("could not persist visual QC screenshot %s: %s", label, exc)
        if settings is not None and bool(getattr(settings, "object_storage_enabled", False)):
            try:
                from .object_store import put_object

                obj_key = f"visual-qc/{safe_mission}/{label}{ext}"
                ref = put_object(
                    settings,
                    obj_key,
                    raw_bytes,
                    content_type=mime,
                    metadata={"mission_id": mission_id, "label": label},
                )
                object_refs.append({"label": label, **ref})
            except Exception as exc:  # noqa: BLE001
                LOGGER.debug("could not mirror visual QC screenshot %s to object storage: %s", label, type(exc).__name__)
    return saved_paths, inline_items, object_refs


def _eval_live_visual_metrics(
    metrics: dict[str, Any],
    static_audit: dict[str, Any],
    modern: bool,
    layout_defects: list[str],
    journey_findings: list[str],
    visual_upgrade_actions: list[str],
) -> tuple[int, int]:
    visual_delta = 0
    journey_delta = 0
    overflow = int(metrics.get("overflowPx") or 0)
    if overflow > 32:
        layout_defects.append(f"Horizontal overflow of {overflow}px at 1280x800 viewport.")
        visual_delta -= 20
        visual_upgrade_actions.append("Constrain layout width to 100% / max-width: 100vw and fix overflowing containers.")
    elif overflow > 4:
        layout_defects.append(f"Minor horizontal overflow of {overflow}px at 1280x800.")
        visual_delta -= 6
    if clipped := metrics.get("clippedButtons") or []:
        layout_defects.append(f"Clipped buttons outside viewport: {', '.join(str(c) for c in clipped[:4])}.")
        visual_delta -= 15
        visual_upgrade_actions.append("Reposition or wrap HUD/header buttons so all controls fit cleanly inside 1280x800.")
    if low_contrast := metrics.get("lowContrastControls") or []:
        layout_defects.append(f"Low-contrast form/button controls (<3:1): {', '.join(str(c) for c in low_contrast[:5])}.")
        visual_delta -= min(25, 6 * len(low_contrast))
        visual_upgrade_actions.append(
            "Ensure inputs, textareas, selects, radio cards, and buttons explicitly set matching dark/light background and foreground colors with WCAG contrast >= 4.5:1."
        )
    visual_delta += _eval_live_canvas_and_errors(metrics, modern, layout_defects, visual_upgrade_actions)
    journey_delta += _eval_live_journey_metrics(metrics, static_audit, journey_findings)
    return visual_delta, journey_delta


def _eval_live_canvas_and_errors(
    metrics: dict[str, Any],
    modern: bool,
    layout_defects: list[str],
    visual_upgrade_actions: list[str],
) -> int:
    delta = 0
    canvas_count = int(metrics.get("canvasCount") or 0)
    if canvas_count > 0 and not metrics.get("canvasNonBlank"):
        layout_defects.append("Canvas element rendered blank (<=2 distinct colors sampled).")
        delta -= 35
        visual_upgrade_actions.append("Ensure canvas initializes immediately and renders visible layered scene/sprites.")
    elif canvas_count > 0 and int(metrics.get("distinctColors") or 0) < 8 and modern:
        delta -= 16
        visual_upgrade_actions.append("Upgrade flat low-color canvas graphics with multi-stop gradients, shaded tiles/sprites, lighting, and particles.")
    if page_errors := metrics.get("pageErrors"):
        layout_defects.append(f"Uncaught page errors during render: {page_errors[0]}")
        delta -= 25
    return delta


def _eval_live_journey_metrics(
    metrics: dict[str, Any],
    static_audit: dict[str, Any],
    journey_findings: list[str],
) -> int:
    delta = 0
    if console_errs := metrics.get("consoleErrors") or []:
        journey_findings.append(f"Console error(s) during live sweep: {str(console_errs[0])[:160]}")
        delta -= min(20, 8 * len(console_errs))
    if dead_clicks := metrics.get("deadClicks") or []:
        journey_findings.append(f"Dead/errored UI control(s) during live sweep: {', '.join(str(d) for d in dead_clicks[:4])}.")
        delta -= 25
    elif metrics.get("clickedLabels") and not metrics.get("journeyChanged"):
        journey_findings.append("Clicking primary CTA did not visibly update DOM/canvas state.")
        delta -= 25
    elif not metrics.get("clickedLabels") and static_audit.get("has_canvas"):
        journey_findings.append("No visible Start/Play CTA detected for initial user journey entry.")
        delta -= 12
    return delta


def _eval_static_visual_metrics(
    static_audit: dict[str, Any],
    layout_defects: list[str],
    journey_findings: list[str],
    visual_upgrade_actions: list[str],
) -> tuple[int, int]:
    visual_delta = 0
    journey_delta = 0
    if not static_audit.get("has_gradients"):
        visual_delta -= 10
        visual_upgrade_actions.append("Add layered gradients and depth/surface contrast tokens instead of flat fills.")
    if not static_audit.get("has_shadows_or_glow"):
        visual_delta -= 6
        visual_upgrade_actions.append("Add subtle elevation shadows/glows and rim lighting for modern visual polish.")
    if not static_audit.get("has_responsive_meta"):
        layout_defects.append("Missing responsive viewport meta tag.")
        visual_delta -= 8
    if static_audit.get("has_canvas") and not static_audit.get("has_cta"):
        journey_findings.append("Game/canvas app lacks an explicit Start/Play onboarding button.")
        journey_delta -= 10
    return visual_delta, journey_delta


def _eval_audio_verdict(
    needs_audio: bool,
    audio: dict[str, Any],
    static_audio: dict[str, Any],
    audio_findings: list[str],
    visual_upgrade_actions: list[str],
) -> str:
    if not needs_audio:
        return "NOT_APPLICABLE"
    audio_verdict = "NOT_APPLICABLE"
    has_engine = int(audio.get("contexts") or 0) > 0 or int(static_audio.get("contexts") or 0) > 0
    has_mute = bool(audio.get("muteControlDetected") or static_audio.get("muteControlDetected"))
    if ext_urls := static_audio.get("externalAudioUrls") or []:
        audio_findings.append(f"External audio URLs fail offline: {', '.join(ext_urls[:2])}.")
        audio_verdict = "WARN"
    if not has_engine:
        audio_findings.append("Missing procedural Web Audio API engine (no AudioContext / SFX synthesis detected).")
        visual_upgrade_actions.append("Add a dedicated zero-dependency Web Audio module synthesizing SFX and looping music offline.")
        return "MISSING"
    if not has_mute:
        audio_findings.append("Missing visible audio Mute/Volume control in HUD.")
        visual_upgrade_actions.append("Add accessible HUD Mute / Volume controls persisted in localStorage.")
        return "WARN"
    return "PASS" if audio_verdict == "NOT_APPLICABLE" else audio_verdict


def _grade_visual_score(visual_score: int) -> str:
    if visual_score >= 85:
        return "modern_studio"
    if visual_score >= 70:
        return "polished"
    return "basic" if visual_score >= 50 else "poor"


def _deterministic_evaluation(
    *,
    telemetry: dict[str, Any],
    visual_brief: dict[str, Any] | None,
    audio_brief: dict[str, Any] | None,
) -> dict[str, Any]:
    raw_metrics = telemetry.get("metrics")
    metrics: dict[str, Any] = raw_metrics if isinstance(raw_metrics, dict) else {}
    raw_static_audit = telemetry.get("static_audit")
    static_audit: dict[str, Any] = raw_static_audit if isinstance(raw_static_audit, dict) else {}
    raw_audio = telemetry.get("audio")
    audio: dict[str, Any] = raw_audio if isinstance(raw_audio, dict) else {}
    raw_static_audio = static_audit.get("audio")
    static_audio: dict[str, Any] = raw_static_audio if isinstance(raw_static_audio, dict) else {}
    modern = bool((visual_brief or {}).get("modern_redesign_requested"))
    needs_audio = isinstance(audio_brief, dict) and bool(audio_brief)

    layout_defects: list[str] = []
    journey_findings: list[str] = []
    visual_upgrade_actions: list[str] = []
    audio_findings: list[str] = []
    is_live = telemetry.get("capture_mode") == "chromium_live"
    v_delta, j_delta = (
        _eval_live_visual_metrics(metrics, static_audit, modern, layout_defects, journey_findings, visual_upgrade_actions)
        if is_live
        else _eval_static_visual_metrics(static_audit, layout_defects, journey_findings, visual_upgrade_actions)
    )
    audio_verdict = _eval_audio_verdict(needs_audio, audio, static_audio, audio_findings, visual_upgrade_actions)
    visual_score = max(0, min(100, 72 + v_delta))
    ux_journey_score = max(0, min(100, 74 + j_delta))
    needs_repair = bool(
        (is_live and int(metrics.get("canvasCount") or 0) > 0 and not metrics.get("canvasNonBlank"))
        or (int(metrics.get("overflowPx") or 0) > 32)
        or bool(metrics.get("pageErrors"))
        or bool(metrics.get("consoleErrors"))
        or bool(metrics.get("deadClicks"))
        or (audio_verdict == "MISSING")
        or (modern and visual_score < 70)
        or (ux_journey_score < 70)
    )
    verdict = "FAIL" if needs_repair and visual_score < 50 else ("WARN" if (needs_repair or layout_defects or audio_findings) else "PASS")
    return {
        "verdict": verdict,
        "visual_score": visual_score,
        "ux_journey_score": ux_journey_score,
        "modernity_grade": _grade_visual_score(visual_score),
        "layout_defects": layout_defects,
        "journey_findings": journey_findings,
        "visual_upgrade_actions": visual_upgrade_actions,
        "audio_verdict": audio_verdict,
        "audio_findings": audio_findings,
        "needs_visual_repair": needs_repair,
    }


async def review_visual_and_audio_quality(
    *,
    mission_id: str,
    telemetry: dict[str, Any],
    visual_brief: dict[str, Any] | None = None,
    audio_brief: dict[str, Any] | None = None,
    generated_output: dict[str, Any] | None = None,
    output_dir: Path | None = None,
    settings: Any = None,
) -> dict[str, Any]:
    """Grade screenshots, UX journeys, and audio telemetry via AGENT-42-DESIGNER."""
    raw_screenshots = telemetry.get("screenshots")
    screenshots: list[Any] = raw_screenshots if isinstance(raw_screenshots, list) else []
    saved_paths, inline_images, object_refs = await asyncio.to_thread(
        _save_screenshots,
        screenshots,
        output_dir=output_dir,
        mission_id=mission_id,
        settings=settings,
    )
    det = _deterministic_evaluation(
        telemetry=telemetry,
        visual_brief=visual_brief,
        audio_brief=audio_brief,
    )
    source = "deterministic"
    model_used: str | None = None
    provider_used: str | None = None

    if inline_images:
        try:
            from . import llm_delegation
            from .llm_delegation.config import current_mission_id
            from .llm_delegation.providers import _call_with_agent_system

            rec = llm_delegation._agent_recommendation("AGENT-42-DESIGNER")
            provider = str(rec.get("provider") or "gemini")
            model = str(rec.get("model") or "gemini-4-carbon")
            image_blocks = "\n".join(
                f"Screenshot ({label}): [data:{mime};base64,{b64}]"
                for label, mime, b64 in inline_images
            )
            prompt = (
                "You are AGENT-42-DESIGNER, Principal UI/UX, User Journey, Graphics & Visual QC Lead.\n"
                "Inspect the rendered headless Chromium screenshots below alongside the design brief, user journeys, "
                "and Web Audio telemetry. Grade honestly — do NOT flatter flat placeholder graphics.\n"
                "Return ONLY JSON with keys:\n"
                "  visual_score (integer 0-100),\n"
                "  ux_journey_score (integer 0-100),\n"
                "  modernity_grade ('poor'|'basic'|'polished'|'modern_studio'),\n"
                "  layout_defects (array of strings),\n"
                "  journey_findings (array of strings),\n"
                "  visual_upgrade_actions (array of concrete CSS/Canvas/UX/audio fixes),\n"
                "  needs_visual_repair (boolean).\n\n"
                f"Modern redesign requested: {bool((visual_brief or {}).get('modern_redesign_requested'))}\n"
                f"Art direction: {str((visual_brief or {}).get('art_direction_summary') or '')[:400]}\n"
                f"Telemetry metrics: {json.dumps(telemetry.get('metrics') or {}, ensure_ascii=True)[:1200]}\n"
                f"Audio telemetry: {json.dumps(telemetry.get('audio') or {}, ensure_ascii=True)[:600]}\n"
                f"Deterministic findings: {json.dumps(det, ensure_ascii=True)[:1000]}\n\n"
                f"{image_blocks}"
            )
            mission_token = current_mission_id.set(mission_id)
            try:
                raw, used_provider, used_model, _route = await _call_with_agent_system(
                    recommendation=rec,
                    prompt=prompt,
                    call_context="designer visual_qc_review",
                    agent_id="AGENT-42-DESIGNER",
                )
            finally:
                current_mission_id.reset(mission_token)
            if isinstance(raw, dict) and raw.get("visual_score") is not None:
                source = "llm_vision"
                provider_used = used_provider or provider
                model_used = used_model or model
                try:
                    det["visual_score"] = max(0, min(100, int(raw["visual_score"])))
                except (TypeError, ValueError):
                    pass
                try:
                    if raw.get("ux_journey_score") is not None:
                        det["ux_journey_score"] = max(0, min(100, int(raw["ux_journey_score"])))
                except (TypeError, ValueError):
                    pass
                grade = str(raw.get("modernity_grade") or "").strip().lower()
                if grade in {"poor", "basic", "polished", "modern_studio"}:
                    det["modernity_grade"] = grade
                for key in ("layout_defects", "journey_findings", "visual_upgrade_actions"):
                    if isinstance(raw.get(key), list):
                        det[key] = [str(item)[:280] for item in raw[key][:8] if str(item).strip()]
                modern = bool((visual_brief or {}).get("modern_redesign_requested"))
                det["needs_visual_repair"] = bool(
                    raw.get("needs_visual_repair")
                    or det["needs_visual_repair"]
                    or (modern and det["visual_score"] < 70)
                    or det["ux_journey_score"] < 70
                )
                det["verdict"] = (
                    "FAIL"
                    if det["needs_visual_repair"] and det["visual_score"] < 50
                    else ("WARN" if (det["needs_visual_repair"] or det["layout_defects"] or det["audio_findings"]) else "PASS")
                )
        except Exception as exc:
            LOGGER.warning("AGENT-42-DESIGNER vision critique fallback for %s: %s", mission_id, exc)

    raw_audio_out = telemetry.get("audio")
    audio: dict[str, Any] = raw_audio_out if isinstance(raw_audio_out, dict) else {}
    return {
        "schema_version": VISUAL_QC_SCHEMA_VERSION,
        "mission_id": mission_id,
        "agent_id": "AGENT-42-DESIGNER",
        "audio_agent_id": "AGENT-43-AUDIO" if isinstance(audio_brief, dict) and audio_brief else None,
        "source": source,
        "model_provider": provider_used,
        "model": model_used,
        "capture_mode": telemetry.get("capture_mode") or "static_audit",
        "page": telemetry.get("page"),
        "screenshot_files": saved_paths,
        "object_storage_refs": object_refs,
        "user_story_count": len((visual_brief or {}).get("user_stories") or []),
        "user_journey_count": len((visual_brief or {}).get("user_journeys") or []),
        "mute_control_detected": bool(audio.get("muteControlDetected")),
        "metrics": telemetry.get("metrics") or {},
        "audio_metrics": audio,
        "evaluated_at": datetime.now(UTC).isoformat(),
        **det,
    }


async def run_visual_audio_qc(
    *,
    mission_id: str,
    generated_output: dict[str, Any],
    language: str,
    settings: Any,
    visual_brief: dict[str, Any] | None = None,
    audio_brief: dict[str, Any] | None = None,
    browser_smoke_audio: dict[str, Any] | None = None,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    """Capture telemetry/screenshots and execute AGENT-42-DESIGNER / AGENT-43-AUDIO QC."""
    telemetry = await capture_visual_audio_telemetry(
        mission_id=mission_id,
        generated_output=generated_output,
        language=language,
        settings=settings,
        browser_smoke_audio=browser_smoke_audio,
        needs_audio_design=isinstance(audio_brief, dict) and bool(audio_brief),
    )
    return await review_visual_and_audio_quality(
        mission_id=mission_id,
        telemetry=telemetry,
        visual_brief=visual_brief,
        audio_brief=audio_brief,
        generated_output=generated_output,
        output_dir=output_dir,
        settings=settings,
    )


__all__ = [
    "VISUAL_QC_RESULT_PREFIX",
    "VISUAL_QC_SCHEMA_VERSION",
    "capture_visual_audio_telemetry",
    "parse_visual_qc_result",
    "review_visual_and_audio_quality",
    "run_visual_audio_qc",
    "static_visual_audio_audit",
]
