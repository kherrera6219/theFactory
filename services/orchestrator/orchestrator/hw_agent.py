"""Portable target runtime & resource-budget advisor (AGENT-09-HW).

Provides hardware/runtime target guidance for specialist prompts without
assuming a single developer workstation unless explicitly configured via
``HW_TARGET_PROFILE=aw1``. Does NOT perform compilation or binary/LLVM
synthesis (ADR D2).
"""

from __future__ import annotations

import os
from typing import Any

_TARGET_PROFILES: dict[str, dict[str, str]] = {
    "browser_60fps": {
        "profile_id": "browser_60fps",
        "label": "Browser 60fps",
        "cpu": "Client multi-core CPU (single JS main thread budget: <=16.6ms/frame)",
        "gpu": "Integrated or mid-tier WebGL/Canvas 2D accelerator",
        "ram": "512MB–2GB per tab heap budget",
        "storage": "localStorage/IndexedDB bounded client storage",
        "os": "Cross-platform modern Chromium/Firefox/Safari",
        "llm_inference": "off-device via API (no local GPU inference)",
        "guidance": (
            "Keep main-thread frames under 16ms, avoid per-frame allocations inside "
            "requestAnimationFrame loops, and ensure responsive layouts with zero overflow."
        ),
    },
    "container_standard": {
        "profile_id": "container_standard",
        "label": "Container Standard",
        "cpu": "2–4 vCPU container baseline",
        "gpu": "None (CPU-only runtime)",
        "ram": "1–4GB container memory limit",
        "storage": "Ephemeral root FS; write transient data under /tmp",
        "os": "Linux container (x86_64/arm64)",
        "llm_inference": "off-device via API (no local GPU inference)",
        "guidance": (
            "Design stateless, bounded-memory services with explicit timeouts, "
            "graceful shutdown on SIGTERM, and portable POSIX paths."
        ),
    },
    "systems_native": {
        "profile_id": "systems_native",
        "label": "Systems Native",
        "cpu": "Portable multi-core CPU (4–16 cores; scale via explicit concurrency)",
        "gpu": "Optional (never require CUDA/vendor GPU unless requested)",
        "ram": "4–16GB typical host working set with bounded allocations",
        "storage": "NVMe/SSD sequential & buffered I/O",
        "os": "Portable Linux/macOS/Windows",
        "llm_inference": "off-device via API (no local GPU inference)",
        "guidance": (
            "Write portable, memory-safe code with bounded buffers, zero unsafe "
            "workstation-specific assumptions, and clean error handling."
        ),
    },
    "mobile_constrained": {
        "profile_id": "mobile_constrained",
        "label": "Mobile / Edge Constrained",
        "cpu": "2–4 low-power ARM/efficiency cores",
        "gpu": "Mobile-class integrated GPU (strict fill-rate budget)",
        "ram": "256MB–1GB active memory budget",
        "storage": "Limited flash storage; minimize bundle size",
        "os": "Mobile/embedded/edge runtime",
        "llm_inference": "off-device via API (no local GPU inference)",
        "guidance": (
            "Minimize allocations, bundle size, polling frequency, and battery/CPU "
            "wakeups; degrade gracefully under memory pressure."
        ),
    },
    "aw1": {
        "profile_id": "aw1",
        "label": "AW1",
        "cpu": "Intel i7-14700F (20 cores, 28 threads, 5.4GHz boost)",
        "gpu": "NVIDIA RTX 4060 Ti (8GB VRAM, CUDA 12.x)",
        "ram": "64GB DDR5",
        "storage": "1TB NVMe SSD",
        "os": "Windows 11 / WSL2",
        "llm_inference": "off-device via API (no local GPU inference)",
        "guidance": (
            "Optimize generated code for this explicitly configured AW1 host profile "
            "when relevant while preserving clean resource limits."
        ),
    },
}

_PERFORMANCE_SENSITIVE_TYPES = {
    "BUILD_NEW",
    "PORT",
    "IMPORT_MODERNIZE",
    "REDUCE_DEPENDENCIES",
}
_PERFORMANCE_SENSITIVE_DOMAINS = {
    "numerical_computation",
    "matrix_operations",
    "parallel_processing",
    "gpu_acceleration",
    "memory_management",
    "io_operations",
    "system_calls",
    "crypto",
}
_SYSTEMS_LANGUAGES = {"c", "cpp", "rust", "go", "zig", "julia", "matlab"}
_WEB_LANGUAGES = {"javascript", "typescript", "js", "ts"}
_MOBILE_KEYWORDS = ("mobile", "ios", "android", "embedded", "iot", "edge", "raspberry", "low-memory", "low memory")
_BROWSER_KEYWORDS = ("browser", "canvas", "game", "webapp", "web app", "frontend", "ui", "html", "svg", "css", "dashboard", "react", "vite")


def resolve_hw_target_profile(
    *,
    language: str,
    mission_type: str = "BUILD_NEW",
    prompt: str = "",
    target_profile: str | None = None,
    logic_clusters: dict[str, Any] | None = None,
) -> dict[str, str]:
    """Resolve a portable hardware/runtime target profile for AGENT-09-HW."""
    requested = str(
        target_profile
        or os.getenv("HW_TARGET_PROFILE", "")
        or ""
    ).strip().lower()
    if requested in _TARGET_PROFILES:
        return dict(_TARGET_PROFILES[requested])

    text = f"{prompt or ''}".lower()
    lang = str(language or "").strip().lower()
    if any(kw in text for kw in _MOBILE_KEYWORDS):
        return dict(_TARGET_PROFILES["mobile_constrained"])
    if lang in _WEB_LANGUAGES and any(kw in text for kw in _BROWSER_KEYWORDS):
        return dict(_TARGET_PROFILES["browser_60fps"])

    raw_clusters = logic_clusters.get("clusters") if isinstance(logic_clusters, dict) else None
    clusters: list[Any] = raw_clusters if isinstance(raw_clusters, list) else []
    cluster_domains = {
        str(cluster.get("domain") or "").strip().lower()
        for cluster in clusters
        if isinstance(cluster, dict)
    }
    if lang in _SYSTEMS_LANGUAGES or bool(cluster_domains & _PERFORMANCE_SENSITIVE_DOMAINS):
        return dict(_TARGET_PROFILES["systems_native"])
    if lang in _WEB_LANGUAGES:
        return dict(_TARGET_PROFILES["browser_60fps"])
    return dict(_TARGET_PROFILES["container_standard"])


def build_hw_context_block(
    *,
    mission_type: str,
    language: str,
    logic_clusters: dict[str, Any] | None,
    prompt: str = "",
    target_profile: str | None = None,
) -> str:
    """Return hardware/runtime target guidance when the mission likely benefits from it."""
    if str(mission_type or "").strip().upper() not in _PERFORMANCE_SENSITIVE_TYPES:
        return ""

    explicit = str(target_profile or os.getenv("HW_TARGET_PROFILE", "") or "").strip().lower()
    raw_clusters = logic_clusters.get("clusters") if isinstance(logic_clusters, dict) else None
    clusters: list[Any] = raw_clusters if isinstance(raw_clusters, list) else []
    cluster_domains = {
        str(cluster.get("domain") or "").strip().lower()
        for cluster in clusters
        if isinstance(cluster, dict)
    }
    has_perf_domain = bool(cluster_domains & _PERFORMANCE_SENSITIVE_DOMAINS)
    lang = str(language or "").strip().lower()
    is_systems_language = lang in _SYSTEMS_LANGUAGES
    is_browser_workload = lang in _WEB_LANGUAGES and any(
        kw in str(prompt or "").lower() for kw in _BROWSER_KEYWORDS
    )
    if not (explicit in _TARGET_PROFILES or has_perf_domain or is_systems_language or is_browser_workload):
        return ""

    profile = resolve_hw_target_profile(
        language=language,
        mission_type=mission_type,
        prompt=prompt,
        target_profile=target_profile,
        logic_clusters=logic_clusters,
    )
    return (
        f"\nRuntime hardware context ({profile['label']}):\n"
        f"  Profile: {profile['profile_id']}\n"
        f"  CPU: {profile['cpu']}\n"
        f"  GPU: {profile['gpu']}\n"
        f"  RAM: {profile['ram']}\n"
        f"  Storage: {profile['storage']}\n"
        f"  OS/Runtime: {profile['os']}\n"
        f"  LLM inference: {profile['llm_inference']}\n"
        f"  Guidance: {profile['guidance']}\n"
    )
