from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import threading
import time
from collections import OrderedDict
from contextvars import ContextVar, Token
from typing import Any

import httpx

from ..agent_registry import AGENT_REGISTRY
from ..mission_flow import POD_MANAGER_BY_LANGUAGE, SPECIALIST_BY_LANGUAGE
from ..settings import resolve_research_mode

LOGGER = logging.getLogger(__name__)
_BACKGROUND_TASKS: set[asyncio.Task[Any]] = set()


def _on_background_task_done(task: asyncio.Task[Any]) -> None:
    _BACKGROUND_TASKS.discard(task)
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        LOGGER.warning("llm cost-ledger background task failed: %s", exc)
        try:
            from .metrics import record_ledger_write_failure  # noqa: PLC0415

            record_ledger_write_failure()
        except Exception:  # noqa: BLE001
            LOGGER.debug("failed to increment ledger failure metric", exc_info=True)


async def drain_background_tasks(timeout: float = 5.0) -> int:
    """Await in-flight background cost-ledger tasks up to *timeout* seconds."""
    pending = [task for task in list(_BACKGROUND_TASKS) if not task.done()]
    if not pending:
        return 0
    done, still_pending = await asyncio.wait(pending, timeout=max(0.0, float(timeout)))
    for task in still_pending:
        task.cancel()
    if still_pending:
        with contextlib.suppress(Exception):
            await asyncio.gather(*still_pending, return_exceptions=True)
    return len(done) + len(still_pending)


_TERMINAL_MISSION_LOCK = threading.Lock()
_TERMINAL_MISSION_IDS: set[str] = set()
_TERMINAL_MISSION_TIMESTAMPS: OrderedDict[str, float] = OrderedDict()
_MAX_TERMINAL_MISSION_IDS = 2048
_TERMINAL_MISSION_TTL_SECONDS = 86_400.0


def _prune_terminal_missions_locked(now: float) -> None:
    cutoff = now - _TERMINAL_MISSION_TTL_SECONDS
    while _TERMINAL_MISSION_TIMESTAMPS:
        oldest_mid, oldest_ts = next(iter(_TERMINAL_MISSION_TIMESTAMPS.items()))
        if oldest_ts >= cutoff and len(_TERMINAL_MISSION_TIMESTAMPS) <= _MAX_TERMINAL_MISSION_IDS:
            break
        _TERMINAL_MISSION_TIMESTAMPS.popitem(last=False)
        _TERMINAL_MISSION_IDS.discard(oldest_mid)


def mark_mission_terminal(mission_id: str) -> None:
    """Record a mission as FAILED/CANCELLED so in-flight LLM calls abort immediately."""
    mid = str(mission_id or "").strip()
    if mid:
        now = time.monotonic()
        with _TERMINAL_MISSION_LOCK:
            _TERMINAL_MISSION_IDS.add(mid)
            _TERMINAL_MISSION_TIMESTAMPS[mid] = now
            _TERMINAL_MISSION_TIMESTAMPS.move_to_end(mid)
            _prune_terminal_missions_locked(now)


def clear_mission_terminal(mission_id: str) -> None:
    """Clear terminal state marker when a mission is explicitly resumed/requeued."""
    mid = str(mission_id or "").strip()
    if mid:
        with _TERMINAL_MISSION_LOCK:
            _TERMINAL_MISSION_IDS.discard(mid)
            _TERMINAL_MISSION_TIMESTAMPS.pop(mid, None)


def is_mission_terminal(mission_id: str) -> bool:
    """Return True if *mission_id* was marked terminal (FAILED/CANCELLED)."""
    mid = str(mission_id or "").strip()
    if not mid:
        return False
    with _TERMINAL_MISSION_LOCK:
        _prune_terminal_missions_locked(time.monotonic())
        return mid in _TERMINAL_MISSION_IDS

LLM_SAFETY_BLOCK_ENABLED = (
    os.getenv("LLM_SAFETY_BLOCK_ENABLED", "false").strip().lower()
    in {"1", "true", "yes"}
)

# OWASP LLM01 (Prompt Injection) defense. When enabled, prompts whose injection
# risk meets PROMPT_GUARD_BLOCK_LEVEL are blocked before reaching any provider;
# otherwise the detection is logged and the call proceeds. Default: enabled.
PROMPT_GUARD_BLOCK_ENABLED = (
    os.getenv("PROMPT_GUARD_BLOCK_ENABLED", "true").strip().lower()
    in {"1", "true", "yes"}
)
# Minimum risk level (low < medium < high < critical) that triggers a block.
PROMPT_GUARD_BLOCK_LEVEL = os.getenv("PROMPT_GUARD_BLOCK_LEVEL", "high").strip().lower()

# Search grounding lets a Gemini call resolve facts it does not know rather than
# inventing them — the failure mode behind missions whose contract is built on a
# guess about an unfamiliar product name. It is opt-in per call site (see
# current_grounding_enabled) and this flag is the global kill switch, because
# grounding introduces an input channel the operator did not author.
GEMINI_GROUNDING_ENABLED = (
    os.getenv("GEMINI_GROUNDING_ENABLED", "true").strip().lower()
    in {"1", "true", "yes"}
)
GEMINI_EXPLICIT_CACHE_ENABLED = os.getenv(
    "GEMINI_EXPLICIT_CACHE_ENABLED", "true"
).strip().lower() in {"1", "true", "yes", "on"}
GEMINI_EXPLICIT_CACHE_MIN_CHARS = max(
    4096, int(os.getenv("GEMINI_EXPLICIT_CACHE_MIN_CHARS", "16000"))
)
GEMINI_EXPLICIT_CACHE_TTL_SECONDS = max(
    300, min(7200, int(os.getenv("GEMINI_EXPLICIT_CACHE_TTL_SECONDS", "1800")))
)

current_mission_id: ContextVar[str | None] = ContextVar("current_mission_id", default=None)
current_settings: ContextVar[Any | None] = ContextVar("current_settings", default=None)
current_agent_id: ContextVar[str | None] = ContextVar("current_agent_id", default=None)
current_data_classification: ContextVar[str] = ContextVar(
    "current_data_classification",
    default="",
)
current_prompt_metadata: ContextVar[dict[str, str] | None] = ContextVar(
    "current_prompt_metadata",
    default=None,
)
current_vault_secrets: ContextVar[dict[str, str] | None] = ContextVar(
    "current_vault_secrets",
    default=None,
)


def set_current_data_classification(value: str | None) -> Token[str]:
    """Bind the active mission data classification into the async execution context."""
    raw = getattr(value, "value", value)
    normalized = str(raw or "").strip().upper()
    return current_data_classification.set(normalized)


def reset_current_data_classification(token: Token[str]) -> None:
    """Reset the active mission data classification ContextVar using *token*."""
    current_data_classification.reset(token)


def bind_prompt_asset_metadata(
    prompt_id: str,
    version: str | None = None,
) -> dict[str, str] | None:
    """Resolve *prompt_id* via ``prompt_registry.get()`` and record active metadata."""
    try:
        from .. import prompt_registry  # noqa: PLC0415

        prompt_registry.ensure_prompt_assets_loaded()
        asset = prompt_registry.get(prompt_id, version=version)
        meta = {
            "prompt_id": asset.prompt_id,
            "version": asset.version,
            "sha256": asset.sha256,
        }
        current_prompt_metadata.set(meta)
        return meta
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("Prompt registry lookup skipped for %s: %s", prompt_id, exc)
        return None
# Opt-in per call site rather than per agent: only the call that writes the
# feature contract turns this on. Specialists generate executable code, so
# giving them their own retrieval path would widen the injection surface far
# more than it would improve correctness.
current_grounding_enabled: ContextVar[bool] = ContextVar(
    "current_grounding_enabled",
    default=False,
)


def grounding_allowed() -> bool:
    """Preserve the independent Gemini opt-in unless explicit research policy forbids it."""
    if not GEMINI_GROUNDING_ENABLED or not current_grounding_enabled.get():
        return False
    mode = os.getenv("RESEARCH_MODE", "").strip()
    return not mode or resolve_research_mode(mode, legacy_enabled=False) != "offline"


# Per-call adaptive reasoning effort (minimal | low | medium | high) and telemetry tags.
current_thinking_level: ContextVar[str | None] = ContextVar(
    "current_thinking_level",
    default=None,
)
current_phase_category: ContextVar[str] = ContextVar(
    "current_phase_category",
    default="general",
)

_HIGH_THINKING_FILE_TOKENS = (
    "simulation", "combat", "tactical", "pathfind", "ai.", "ai/",
    "crypto", "security", "auth", "cipher", "engine", "solver", "parser",
)
_MINIMAL_THINKING_FILES = (
    "package.json", "tsconfig.json", "vite.config", ".eslintrc", ".prettierrc",
    "index.html", ".gitignore", "dockerfile",
)
_LOW_THINKING_EXTS = (".md", ".txt", ".css", ".scss", ".svg", ".toml", ".yaml", ".yml")


def select_adaptive_thinking_level(
    target_files: list[str] | None = None,
    *,
    task_kind: str = "codegen",
) -> str:
    """Choose Gemini thinkingLevel based on task & file complexity."""
    kind = str(task_kind or "codegen").strip().lower()
    if kind in {"architecture", "planning", "security", "repair", "qc_research", "audit"}:
        return "high"
    files = [
        str(f or "").strip().lower().replace("\\", "/")
        for f in (target_files or [])
        if str(f or "").strip()
    ]
    if not files:
        return LLM_CODEGEN_THINKING_LEVEL
    if any(any(tok in f for tok in _HIGH_THINKING_FILE_TOKENS) for f in files):
        return "high"
    if all(
        any(f.endswith(name) or f"/{name}" in f for name in _MINIMAL_THINKING_FILES)
        for f in files
    ):
        return "minimal"
    if all(f.endswith(_LOW_THINKING_EXTS) for f in files):
        return "low"
    return "medium"

# Lazy import to avoid circular — resolved at call time.
def _record_usage_event(  # noqa: PLR0913
    settings, mission_id, agent_id, provider, model, inp, out, succeeded, route,
    *, thinking_tokens: int = 0, duration_ms: int = 0,
    phase_category: str | None = None, reasoning_effort: str | None = None,
    cached_input_tokens: int = 0, cache_write_tokens: int = 0,
    prompt_metadata: dict[str, str] | None = None,
):
    """Fire-and-forget token usage recording. Never raises."""
    if not settings:
        settings = current_settings.get()
    if not mission_id:
        mission_id = current_mission_id.get() or ""
    if not agent_id:
        agent_id = current_agent_id.get() or ""
    eff_phase = phase_category or current_phase_category.get() or "general"
    eff_reasoning = reasoning_effort or current_thinking_level.get()
    eff_route = route
    if isinstance(prompt_metadata, dict) and prompt_metadata.get("prompt_id"):
        pid = prompt_metadata.get("prompt_id", "")
        pver = prompt_metadata.get("version", "")
        psha = str(prompt_metadata.get("sha256", ""))[:12]
        eff_route = f"{route}|prompt={pid}@{pver}:{psha}" if route else f"prompt={pid}@{pver}:{psha}"

    # Prometheus token/cost metrics are independent of the per-mission DB
    # ledger and must be recorded even when mission_id is unknown.
    try:
        from .metrics import record_llm_usage as _record_metric_usage  # noqa: PLC0415

        _record_metric_usage(
            provider=provider, model=model,
            input_tokens=int(inp or 0), output_tokens=int(out or 0),
            thinking_tokens=int(thinking_tokens or 0),
            cached_input_tokens=int(cached_input_tokens or 0),
            cache_write_tokens=int(cache_write_tokens or 0),
        )
    except Exception as exc:
        LOGGER.debug("failed to record prometheus llm usage metric: %s", exc)

    if not mission_id:
        return
    try:
        from ..llm_cost_ledger import record_llm_usage as _record  # noqa: PLC0415
        coro = _record(
            settings=settings, mission_id=mission_id, agent_id=agent_id,
            provider=provider, model=model,
            input_tokens=inp, output_tokens=out,
            call_succeeded=succeeded, routing_source=eff_route,
            thinking_tokens=int(thinking_tokens or 0),
            duration_ms=int(duration_ms or 0),
            phase_category=eff_phase,
            reasoning_effort=eff_reasoning,
            cached_input_tokens=int(cached_input_tokens or 0),
            cache_write_tokens=int(cache_write_tokens or 0),
        )
        try:
            loop = asyncio.get_running_loop()
            task = loop.create_task(coro)
            _BACKGROUND_TASKS.add(task)
            task.add_done_callback(_on_background_task_done)
        except RuntimeError:
            # No running loop: close the coroutine so it is not left un-awaited.
            coro.close()
            LOGGER.warning("no running event loop; skipped cost-ledger write for %s", mission_id)
    except Exception as exc:
        LOGGER.warning("failed to schedule llm cost-ledger write: %s", exc)
        try:
            from .metrics import record_ledger_write_failure  # noqa: PLC0415

            record_ledger_write_failure()
        except Exception:  # noqa: BLE001
            LOGGER.debug("failed to increment ledger failure metric", exc_info=True)


OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
OPENAI_TIMEOUT_SECONDS = float(os.getenv("OPENAI_TIMEOUT_SECONDS", "180"))

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
OLLAMA_TIMEOUT_SECONDS = float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "60"))

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
ANTHROPIC_BASE_URL = os.getenv("ANTHROPIC_BASE_URL", "https://api.anthropic.com/v1").rstrip("/")
ANTHROPIC_TIMEOUT_SECONDS = float(os.getenv("ANTHROPIC_TIMEOUT_SECONDS", "180"))
ANTHROPIC_VERSION = os.getenv("ANTHROPIC_VERSION", "2023-06-01").strip()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_BASE_URL = os.getenv(
    "GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta"
).rstrip("/")
GEMINI_TIMEOUT_SECONDS = float(os.getenv("GEMINI_TIMEOUT_SECONDS", "180"))
# Code generation writes whole files (often several) with high-effort thinking;
# one substantial file routinely takes longer than the 180 s used for planning
# and review calls. "Dungeon Chomp" (2026-11-23) timed out on every attempt at
# exactly 180 s, including a single-file slice. Codegen calls get their own,
# longer read timeout; every other call keeps its provider timeout.
LLM_CODEGEN_TIMEOUT_SECONDS = float(os.getenv("LLM_CODEGEN_TIMEOUT_SECONDS", "600"))
# Gemini 3.5+ thinking level: minimal | low | medium | high (default: high).
# Replaces the old integer thinking_budget used in Gemini 2.x/3.0.
_GEMINI_THINKING_LEVEL = os.getenv("GEMINI_THINKING_LEVEL", "high").strip().lower()
_GEMINI_VALID_THINKING_LEVELS = {"minimal", "low", "medium", "high"}
if _GEMINI_THINKING_LEVEL not in _GEMINI_VALID_THINKING_LEVELS:
    _GEMINI_THINKING_LEVEL = "high"
# Codegen output budget and thinking level. Thinking tokens count against the
# output limit, so code generation uses lighter thinking than planning calls.
LLM_CODEGEN_MAX_OUTPUT_TOKENS = int(os.getenv("LLM_CODEGEN_MAX_OUTPUT_TOKENS", "65536"))
LLM_CODEGEN_THINKING_LEVEL = os.getenv("LLM_CODEGEN_THINKING_LEVEL", "medium").strip().lower()
if LLM_CODEGEN_THINKING_LEVEL not in _GEMINI_VALID_THINKING_LEVELS:
    LLM_CODEGEN_THINKING_LEVEL = "medium"


_VALID_AGENT_IDS = {agent.agent_id for agent in AGENT_REGISTRY}
_VALID_POD_MANAGER_IDS = set(POD_MANAGER_BY_LANGUAGE.values())
_VALID_SPECIALIST_IDS = set(SPECIALIST_BY_LANGUAGE.values())
_PROVIDER_HEALTH_WINDOW_SECONDS = 300.0
_PROVIDER_HEALTH_MAX_SAMPLES = 200

_LLM_MAX_RETRIES = int(os.getenv("LLM_MAX_RETRIES", "3"))
_LLM_RETRY_BASE_SECONDS = float(os.getenv("LLM_RETRY_BASE_SECONDS", "1.0"))

_RETRYABLE_HTTP_ERRORS = (
    httpx.TimeoutException,
    httpx.ConnectError,
    httpx.RemoteProtocolError,
)


# Maximum bytes allowed for serialized mission context embedded in prompts.
# Prevents oversized or adversarially crafted context from consuming the model
# context window or injecting rogue instructions.
_PROMPT_CONTEXT_MAX_BYTES = 4096

