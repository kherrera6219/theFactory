"""Knowledge-lake embedding configuration and vector generation."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import os
from typing import Any
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from shared_runtime.pii_guard import redact_pii

LOGGER = logging.getLogger(__name__)
_BACKGROUND_TASKS: set[asyncio.Task[Any]] = set()


def _on_background_task_done(task: asyncio.Task[Any]) -> None:
    _BACKGROUND_TASKS.discard(task)
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        LOGGER.debug("embedding cost ledger background task failed: %s", exc)


DEFAULT_EMBEDDING_PROVIDER = "deterministic"
DEFAULT_EMBEDDING_MODEL = "deterministic-hash-v1"
OPENAI_EMBEDDING_MODEL = "text-embedding-3-large"
GEMINI_EMBEDDING_MODEL = "gemini-embedding-2"


def _is_truthy_env(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _is_local_only_enforced(
    settings: Any,
    *,
    content: dict[str, Any] | None = None,
    data_classification: str | None = None,
) -> bool:
    """Return True when TIER_3_REGULATED / LOCAL_ONLY_LLM_ENFORCED blocks external APIs."""
    if _is_truthy_env("LOCAL_ONLY_LLM_ENFORCED"):
        return True
    if getattr(settings, "local_only_llm_enforced", False):
        return True
    candidates: list[Any] = [
        data_classification,
        os.getenv("DATA_CLASSIFICATION", ""),
        getattr(settings, "data_classification", None),
    ]
    if isinstance(content, dict):
        candidates.append(content.get("data_classification"))
        candidates.append(content.get("__data_classification__"))
    try:
        from .llm_delegation import config as llm_config

        ctx_var = getattr(llm_config, "current_data_classification", None)
        if ctx_var is not None:
            candidates.append(ctx_var.get(None))
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("current_data_classification lookup skipped: %s", exc)
    for raw in candidates:
        val = getattr(raw, "value", raw)
        if str(val or "").strip().upper() == "TIER_3_REGULATED":
            return True
    return False


def embedding_config(settings: Any, *, vector_size: int) -> dict[str, Any]:
    provider = str(
        getattr(settings, "knowledge_embedding_provider", DEFAULT_EMBEDDING_PROVIDER)
        or DEFAULT_EMBEDDING_PROVIDER
    ).strip().lower()
    if provider not in {"deterministic", "openai", "gemini"}:
        provider = DEFAULT_EMBEDDING_PROVIDER

    configured_model = str(getattr(settings, "knowledge_embedding_model", "") or "").strip()
    model = configured_model or _default_model(provider)
    return {
        "provider": provider,
        "model": model,
        "dimensions": vector_size,
        "source": "provider" if provider != "deterministic" else "deterministic",
    }


def _record_embedding_usage(
    settings: Any,
    mission_id: str,
    provider: str,
    model: str,
    text: str,
    succeeded: bool,
) -> None:
    try:
        from .llm_cost_ledger import record_llm_usage

        tokens = max(1, len(text) // 4)
        try:
            loop = asyncio.get_running_loop()
            if loop.is_running():
                task = loop.create_task(
                    record_llm_usage(
                        settings=settings,
                        mission_id=mission_id,
                        agent_id="system-knowledge-lake",
                        provider=provider,
                        model=model,
                        input_tokens=tokens,
                        output_tokens=0,
                        call_succeeded=succeeded,
                        routing_source="knowledge-lake-embedding",
                    )
                )
                _BACKGROUND_TASKS.add(task)
                task.add_done_callback(_on_background_task_done)
        except RuntimeError:
            pass  # no running event loop — cost ledger skipped
    except Exception as exc:
        LOGGER.debug("embedding cost ledger skipped: %s", exc)


def vector_for_content(
    settings: Any,
    *,
    mission_id: str,
    knowledge_id: str,
    content: dict[str, Any],
    vector_size: int,
    task_type: str = "RETRIEVAL_DOCUMENT",
    data_classification: str | None = None,
) -> list[float] | None:
    """Return an embedding vector for *content*, or ``None`` on external provider failure.

    Never silently substitutes SHA-256 hash noise when ``provider`` is
    ``"gemini"`` or ``"openai"``. Blocks external API calls under
    ``TIER_3_REGULATED`` / ``LOCAL_ONLY_LLM_ENFORCED`` and redacts PII before
    outbound embedding requests.
    """
    config = embedding_config(settings, vector_size=vector_size)
    provider = config["provider"]
    if provider == "deterministic":
        return _deterministic_vector(
            mission_id=mission_id,
            knowledge_id=knowledge_id,
            content=content,
            vector_size=vector_size,
        )

    if _is_local_only_enforced(
        settings, content=content, data_classification=data_classification
    ):
        LOGGER.warning(
            "blocked external %s embedding call for %s/%s under TIER_3_REGULATED / local-only lock",
            provider,
            mission_id,
            knowledge_id,
        )
        return None

    raw_text = _content_text(content)
    safe_text, _ = redact_pii(raw_text)
    if provider == "openai":
        vector = _openai_embedding(settings, text=safe_text, dimensions=vector_size)
    elif provider == "gemini":
        vector = _gemini_embedding(
            settings, text=safe_text, dimensions=vector_size, task_type=task_type
        )
    else:
        return None

    _record_embedding_usage(
        settings,
        mission_id,
        provider,
        config["model"],
        safe_text,
        vector is not None,
    )
    if vector is None:
        return None
    return _fit_dimensions(vector, vector_size)


def payload_embedding_metadata(settings: Any, *, vector_size: int) -> dict[str, Any]:
    config = embedding_config(settings, vector_size=vector_size)
    return {
        "embedding_provider": config["provider"],
        "embedding_model": config["model"],
        "embedding_dimensions": config["dimensions"],
    }


def _default_model(provider: str) -> str:
    if provider == "openai":
        return OPENAI_EMBEDDING_MODEL
    if provider == "gemini":
        return GEMINI_EMBEDDING_MODEL
    return DEFAULT_EMBEDDING_MODEL


def _content_text(content: dict[str, Any]) -> str:
    combined = content.get("combined_text")
    if isinstance(combined, str) and combined.strip():
        return combined
    return json.dumps(content, sort_keys=True, separators=(",", ":"))


def _parse_float_vector(raw: Any) -> list[float] | None:
    if not isinstance(raw, list) or not raw:
        return None
    vector: list[float] = []
    for item in raw:
        try:
            vector.append(float(item))
        except (TypeError, ValueError):
            return None
    return vector or None


def _openai_embedding(settings: Any, *, text: str, dimensions: int) -> list[float] | None:
    if _is_local_only_enforced(settings):
        return None
    api_key = (
        str(getattr(settings, "knowledge_embedding_api_key", "") or "").strip()
        or os.getenv("OPENAI_API_KEY", "").strip()
    )
    if not api_key:
        return None
    base_url = str(
        getattr(settings, "knowledge_embedding_openai_base_url", "")
        or os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
    ).rstrip("/")
    if not _valid_http_base(base_url):
        return None

    safe_text, _ = redact_pii(text)
    model = str(
        getattr(settings, "knowledge_embedding_model", "") or OPENAI_EMBEDDING_MODEL
    ).strip()
    payload = {
        "model": model,
        "input": safe_text,
        "dimensions": dimensions,
    }
    request = Request(
        f"{base_url}/embeddings",
        data=json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    timeout = max(
        1.0,
        float(getattr(settings, "knowledge_embedding_timeout_seconds", 10.0) or 10.0),
    )
    try:
        with urlopen(request, timeout=timeout) as response:  # nosec B310
            body = json.loads(response.read().decode("utf-8"))
    except (OSError, URLError, ValueError):
        return None

    data = body.get("data") if isinstance(body, dict) else None
    if not isinstance(data, list) or not data or not isinstance(data[0], dict):
        return None
    return _parse_float_vector(data[0].get("embedding"))


def _gemini_embedding(
    settings: Any, *, text: str, dimensions: int, task_type: str = "RETRIEVAL_DOCUMENT"
) -> list[float] | None:
    if _is_local_only_enforced(settings):
        return None
    api_key = (
        str(getattr(settings, "knowledge_embedding_api_key", "") or "").strip()
        or os.getenv("GEMINI_API_KEY", "").strip()
    )
    if not api_key:
        return None
    base_url = str(
        getattr(settings, "knowledge_embedding_gemini_base_url", "")
        or os.getenv(
            "GEMINI_BASE_URL",
            "https://generativelanguage.googleapis.com/v1beta",
        )
    ).rstrip("/")
    if not _valid_http_base(base_url):
        return None
    safe_text, _ = redact_pii(text)
    model = str(
        getattr(settings, "knowledge_embedding_model", "") or GEMINI_EMBEDDING_MODEL
    ).strip()
    payload: dict[str, Any] = {
        "model": model,
        "content": {"parts": [{"text": safe_text}]},
        "task_type": task_type,
    }
    if dimensions and dimensions != 768:
        payload["output_dimensionality"] = dimensions
    url = f"{base_url}/models/{model}:embedContent"
    request = Request(
        url,
        data=json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )
    timeout = max(
        1.0,
        float(getattr(settings, "knowledge_embedding_timeout_seconds", 10.0) or 10.0),
    )
    try:
        with urlopen(request, timeout=timeout) as response:  # nosec B310
            body = json.loads(response.read().decode("utf-8"))
    except (OSError, URLError, ValueError):
        return None
    embedding = body.get("embedding") if isinstance(body, dict) else None
    if not isinstance(embedding, dict):
        return None
    return _parse_float_vector(embedding.get("values"))


def _valid_http_base(base_url: str) -> bool:
    parsed = urlparse(base_url)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _l2_normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vector))
    if norm <= 0.0 or not math.isfinite(norm):
        return vector
    return [v / norm for v in vector]


def _fit_dimensions(vector: list[float], vector_size: int) -> list[float]:
    if len(vector) == vector_size:
        return vector
    if len(vector) > vector_size:
        return _l2_normalize(vector[:vector_size])
    return [*vector, *([0.0] * (vector_size - len(vector)))]


def _deterministic_vector(
    *,
    mission_id: str,
    knowledge_id: str,
    content: dict[str, Any],
    vector_size: int,
) -> list[float]:
    seed = (
        f"{mission_id}:{knowledge_id}:"
        f"{json.dumps(content, sort_keys=True, separators=(',', ':'))}"
    ).encode("utf-8")
    digest = hashlib.sha256(seed).digest()
    vector: list[float] = []
    while len(vector) < vector_size:
        for byte in digest:
            vector.append((byte / 255.0) * 2.0 - 1.0)
            if len(vector) >= vector_size:
                break
        digest = hashlib.sha256(digest).digest()
    return vector
