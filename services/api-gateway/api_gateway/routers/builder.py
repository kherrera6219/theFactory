"""Builder authoring preview router."""

from __future__ import annotations

import os
import sys
from typing import Any, cast

from fastapi import APIRouter, Header, HTTPException

from ..schemas import BuilderPreviewRequest, MissionCreate

_CLOUD_PREVIEW_PROVIDERS = frozenset({"openai", "anthropic", "gemini"})


def _gw() -> Any:
    mod = sys.modules.get("api_gateway.main")
    if mod is None:
        import api_gateway.main as mod
    return mod


def _is_local_only_enforced(gw: Any, payload: BuilderPreviewRequest) -> bool:
    if bool(getattr(gw, "LOCAL_ONLY_LLM_ENFORCED", False)):
        return True
    if os.getenv("LOCAL_ONLY_LLM_ENFORCED", "").strip().lower() in {"1", "true", "yes", "on"}:
        return True
    env_class = os.getenv("DATA_CLASSIFICATION", "").strip().upper()
    payload_class = str(getattr(payload, "data_classification", "") or "").strip().upper()
    return env_class == "TIER_3_REGULATED" or payload_class == "TIER_3_REGULATED"


async def create_builder_preview(
    payload: BuilderPreviewRequest,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    gw = _gw()
    gw._require_mutation_access(x_api_key=x_api_key, authorization=authorization)
    normalized_request = gw._normalize_builder_text(payload.request)
    if len(normalized_request) < 3:
        raise HTTPException(status_code=400, detail="request must be at least 3 characters")

    scan_payload = MissionCreate(prompt=normalized_request)
    prompt_scan = gw._build_prompt_input_scan(scan_payload)
    if gw._should_block_prompt_input_scan(prompt_scan):
        raise HTTPException(
            status_code=422,
            detail=(
                "builder prompt failed prompt-injection validation "
                f"({prompt_scan['max_risk_level']} risk)"
            ),
        )

    provider, selected_model = gw._resolve_preview_model_route(
        (payload.provider or gw.LLM_PROVIDER).strip().lower(),
        payload.model,
    )

    if _is_local_only_enforced(gw, payload) and provider in _CLOUD_PREVIEW_PROVIDERS:
        raise HTTPException(
            status_code=403,
            detail=(
                "cloud LLM builder preview is blocked under "
                "LOCAL_ONLY_LLM_ENFORCED / TIER_3_REGULATED sovereignty policy"
            ),
        )

    normalized_payload = payload.model_copy(
        update={
            "request": normalized_request,
            "provider": provider,
            "model": selected_model,
        }
    )

    if provider != "offline":
        # Check whether the provider's API key is configured before dispatching.
        key_map = {
            "openai": gw.OPENAI_API_KEY,
            "anthropic": gw.ANTHROPIC_API_KEY,
            "gemini": gw.GEMINI_API_KEY,
        }
        if not key_map.get(provider):
            return cast(
                dict[str, Any],
                gw._build_offline_builder_preview(
                    normalized_payload,
                    source="offline",
                    notice="provider not configured — returned deterministic preview.",
                ),
            )
        generated = await gw._dispatch_llm_preview(normalized_payload, provider, selected_model)
        if generated:
            return cast(dict[str, Any], generated)
        # Key was present but the live request failed — return provider-labelled fallback.
        source_map = {
            "openai": "openai-fallback",
            "anthropic": "anthropic-fallback",
            "gemini": "gemini-fallback",
        }
        return cast(
            dict[str, Any],
            gw._build_offline_builder_preview(
                normalized_payload,
                source=source_map.get(provider, "offline"),
                notice="Live LLM request failed. Returned deterministic preview.",
            ),
        )

    return cast(
        dict[str, Any],
        gw._build_offline_builder_preview(
            normalized_payload,
            source="offline",
            notice="Deterministic preview requested.",
        ),
    )


def build_builder_router() -> APIRouter:
    router = APIRouter(tags=["builder"])
    router.post("/v1/builder/preview")(create_builder_preview)
    return router
