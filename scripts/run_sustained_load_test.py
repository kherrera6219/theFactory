"""Sustained async load-test runner for theFactory API Gateway.

Supports live HTTP targets (``--base-url``) and zero-Docker in-process ASGI
runs (``--in-process``) that exercise the full FastAPI gateway middleware
stack (auth, rate limiting, idempotency, tracing, metrics, RFC 9457 error
handlers) against a stubbed Redis client and orchestrator upstream.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import math
import os
import secrets
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parents[1]
GATEWAY_ROOT = REPO_ROOT / "services" / "api-gateway"
for _path in (str(REPO_ROOT), str(GATEWAY_ROOT)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

_MIXED_PATTERN: tuple[str, ...] = (
    "GET /health",
    "GET /v1/missions?limit=20",
    "GET /v1/operations/summary",
    "GET /health",
    "GET /v1/missions?limit=20",
    "GET /v1/operations/summary",
    "GET /health",
    "GET /v1/missions?limit=20",
    "POST /v1/missions",
    "GET /health",
)


@dataclass(frozen=True)
class RequestSample:
    """Single HTTP request observation."""

    endpoint: str
    status_code: int
    latency_ms: float
    ok: bool
    error: str | None = None


@dataclass(frozen=True)
class CreatedMissionRef:
    """Tracks a successfully created mission for post-burst idempotency replay."""

    idempotency_key: str
    payload: dict[str, Any]
    mission_id: str


@dataclass(frozen=True)
class IdempotencySummary:
    """Verification outcome for replayed ``POST /v1/missions`` requests."""

    checked: int
    passed: int
    failed: int
    upstream_deduplicated: bool | None

    @property
    def ok(self) -> bool:
        if self.checked == 0:
            return True
        dedup_ok = self.upstream_deduplicated is not False
        return self.failed == 0 and dedup_ok


class _FakeRedisPipeline:
    """Minimal async Redis transaction pipeline for gateway rate limiting."""

    def __init__(self, store: _InMemoryAsyncRedis) -> None:
        self._store = store
        self._ops: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    async def __aenter__(self) -> _FakeRedisPipeline:
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        return None

    def incr(self, key: str) -> _FakeRedisPipeline:
        self._ops.append(("incr", (key,), {}))
        return self

    def expire(self, key: str, seconds: int, nx: bool = False) -> _FakeRedisPipeline:
        self._ops.append(("expire", (key, seconds), {"nx": nx}))
        return self

    async def execute(self) -> list[Any]:
        results: list[Any] = []
        for op, args, kwargs in self._ops:
            handler = getattr(self._store, op)
            results.append(await handler(*args, **kwargs))
        self._ops.clear()
        return results


class _InMemoryAsyncRedis:
    """In-memory async Redis stand-in for ``--in-process`` ASGI load tests."""

    def __init__(self) -> None:
        self._kv: dict[str, str] = {}
        self._counters: dict[str, int] = {}
        self._expiries: dict[str, float] = {}
        self.streams: dict[str, list[dict[str, str]]] = {}
        self._lock = asyncio.Lock()

    def _evict_if_expired(self, key: str) -> None:
        deadline = self._expiries.get(key)
        if deadline is not None and time.monotonic() >= deadline:
            self._expiries.pop(key, None)
            self._kv.pop(key, None)
            self._counters.pop(key, None)

    async def ping(self) -> bool:
        return True

    async def get(self, key: str) -> str | None:
        async with self._lock:
            self._evict_if_expired(key)
            return self._kv.get(key)

    async def set(
        self,
        key: str,
        value: str,
        *,
        ex: int | None = None,
        nx: bool = False,
    ) -> bool:
        async with self._lock:
            self._evict_if_expired(key)
            if nx and key in self._kv:
                return False
            self._kv[key] = value
            if ex is not None:
                self._expiries[key] = time.monotonic() + max(0, ex)
            return True

    async def delete(self, key: str) -> int:
        async with self._lock:
            removed = int(key in self._kv or key in self._counters)
            self._kv.pop(key, None)
            self._counters.pop(key, None)
            self._expiries.pop(key, None)
            return removed

    async def incr(self, key: str) -> int:
        async with self._lock:
            self._evict_if_expired(key)
            next_val = self._counters.get(key, 0) + 1
            self._counters[key] = next_val
            return next_val

    async def expire(self, key: str, seconds: int, nx: bool = False) -> bool:
        async with self._lock:
            if nx and key in self._expiries:
                return False
            self._expiries[key] = time.monotonic() + max(0, seconds)
            return True

    async def xadd(
        self,
        stream: str,
        fields: dict[str, str],
        *,
        maxlen: int | None = None,
        approximate: bool = True,
    ) -> str:
        _ = approximate
        async with self._lock:
            entries = self.streams.setdefault(stream, [])
            entry_id = f"{int(time.time() * 1000)}-{len(entries)}"
            entries.append(dict(fields))
            if maxlen is not None and len(entries) > maxlen:
                del entries[: len(entries) - maxlen]
            return entry_id

    def pipeline(self, transaction: bool = True) -> _FakeRedisPipeline:
        _ = transaction
        return _FakeRedisPipeline(self)

    async def aclose(self) -> None:
        return None


class _StubOrchestratorState:
    """In-memory orchestrator upstream backing ``--in-process`` runs."""

    def __init__(self) -> None:
        now = datetime.now(UTC).isoformat()
        self.missions: dict[str, dict[str, Any]] = {
            f"mission-seed-{idx:03d}": {
                "mission_id": f"mission-seed-{idx:03d}",
                "prompt": f"Seed mission {idx}",
                "requested_target_language": "python",
                "state": "COMPLETE",
                "project_id": "project-load-seed",
                "created_at": now,
                "metadata": {"source": "load-seed"},
            }
            for idx in range(20)
        }
        self.post_mission_calls = 0

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path == "/livez":
            return httpx.Response(200, json={"ok": True, "service": "orchestrator-stub"})
        if request.method == "GET" and path == "/missions":
            return self._handle_list_missions(request)
        if request.method == "GET" and path == "/internal/operations/summary":
            return httpx.Response(
                200,
                json={
                    "missions_total": len(self.missions),
                    "missions_active": 0,
                    "missions_failed": 0,
                    "stubbed": True,
                },
            )
        if request.method == "POST" and path == "/missions":
            return self._handle_create_mission(request)
        if request.method == "GET" and path.startswith("/missions/"):
            mission_id = path.removeprefix("/missions/").split("/", 1)[0]
            record = self.missions.get(mission_id)
            if record is None:
                return httpx.Response(404, json={"detail": "mission not found"})
            return httpx.Response(200, json=record)
        return httpx.Response(404, json={"detail": f"unhandled stub path: {path}"})

    def _handle_list_missions(self, request: httpx.Request) -> httpx.Response:
        raw_limit = request.url.params.get("limit", "20")
        try:
            limit = max(1, min(200, int(raw_limit)))
        except ValueError:
            limit = 20
        return httpx.Response(200, json=list(self.missions.values())[:limit])

    def _handle_create_mission(self, request: httpx.Request) -> httpx.Response:
        self.post_mission_calls += 1
        body = json.loads(request.content.decode("utf-8"))
        mission_id = str(body.get("mission_id") or f"mission-{uuid.uuid4()}")
        record = {
            "mission_id": mission_id,
            "prompt": str(body.get("prompt") or ""),
            "requested_target_language": body.get("requested_target_language") or "python",
            "state": "QUEUED",
            "project_id": body.get("project_id") or "project-load-test",
            "created_at": str(body.get("created_at") or datetime.now(UTC).isoformat()),
            "metadata": body.get("metadata") if isinstance(body.get("metadata"), dict) else {},
        }
        self.missions[mission_id] = record
        return httpx.Response(201, json=record)


def percentile(values: list[float], pct: float) -> float:
    """Compute linear-interpolated percentile ``pct`` in ``[0, 100]``."""
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(ordered[0], 3)
    clamped = max(0.0, min(100.0, pct))
    rank = (clamped / 100.0) * (len(ordered) - 1)
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return round(ordered[low], 3)
    weight = rank - low
    return round(ordered[low] + (ordered[high] - ordered[low]) * weight, 3)


def evaluate_slo(
    *,
    p95_ms: float,
    error_rate_pct: float,
    max_p95_ms: float,
    max_error_rate_pct: float,
    idempotency_ok: bool,
) -> bool:
    """Return True iff latency, error-rate, and idempotency checks all pass."""
    return (
        p95_ms <= max_p95_ms
        and error_rate_pct <= max_error_rate_pct
        and idempotency_ok
    )


def _summarize_latency(samples: list[RequestSample]) -> dict[str, Any]:
    latencies = [s.latency_ms for s in samples]
    success_count = sum(1 for s in samples if s.ok)
    error_count = len(samples) - success_count
    status_counts: dict[str, int] = {}
    for sample in samples:
        key = str(sample.status_code)
        status_counts[key] = status_counts.get(key, 0) + 1
    return {
        "count": len(samples),
        "success_count": success_count,
        "error_count": error_count,
        "error_rate_pct": round((error_count / len(samples)) * 100.0, 3) if samples else 0.0,
        "p50_ms": percentile(latencies, 50.0),
        "p95_ms": percentile(latencies, 95.0),
        "p99_ms": percentile(latencies, 99.0),
        "max_ms": round(max(latencies), 3) if latencies else 0.0,
        "status_counts": dict(sorted(status_counts.items())),
    }


def build_report(
    *,
    samples: list[RequestSample],
    duration_seconds: float,
    mode: str,
    concurrency: int,
    max_p95_ms: float,
    max_error_rate_pct: float,
    idempotency: IdempotencySummary,
    target: str,
) -> dict[str, Any]:
    """Assemble the structured JSON load-test evidence report."""
    overall = _summarize_latency(samples)
    grouped: dict[str, list[RequestSample]] = {}
    for sample in samples:
        grouped.setdefault(sample.endpoint, []).append(sample)
    per_endpoint = {
        endpoint: _summarize_latency(ep_samples)
        for endpoint, ep_samples in sorted(grouped.items())
    }
    safe_duration = max(duration_seconds, 1e-6)
    throughput_rps = round(len(samples) / safe_duration, 2)
    slo_passed = evaluate_slo(
        p95_ms=float(overall["p95_ms"]),
        error_rate_pct=float(overall["error_rate_pct"]),
        max_p95_ms=max_p95_ms,
        max_error_rate_pct=max_error_rate_pct,
        idempotency_ok=idempotency.ok,
    )
    in_process = mode == "in_process_asgi"
    return {
        "schema_version": "1.0",
        "generated_at": datetime.now(UTC).isoformat(),
        "mode": mode,
        "target": target,
        "live_cluster_verified": not in_process,
        "upstream_stubbed": in_process,
        "redis_stubbed": in_process,
        "note": (
            "In-process ASGI gateway load test with stubbed Redis and orchestrator upstream; "
            "measures gateway middleware/routing overhead without live cluster or DB network latency."
            if in_process
            else "Live HTTP sustained load test against target gateway endpoint."
        ),
        "concurrency": concurrency,
        "total_requests": overall["count"],
        "success_count": overall["success_count"],
        "error_count": overall["error_count"],
        "error_rate_pct": overall["error_rate_pct"],
        "duration_seconds": round(duration_seconds, 4),
        "throughput_rps": throughput_rps,
        "p50_ms": overall["p50_ms"],
        "p95_ms": overall["p95_ms"],
        "p99_ms": overall["p99_ms"],
        "max_ms": overall["max_ms"],
        "status_counts": overall["status_counts"],
        "slo_thresholds": {
            "max_p95_ms": max_p95_ms,
            "max_error_rate_pct": max_error_rate_pct,
        },
        "idempotency_verification": {
            "checked": idempotency.checked,
            "passed": idempotency.passed,
            "failed": idempotency.failed,
            "upstream_deduplicated": idempotency.upstream_deduplicated,
            "ok": idempotency.ok,
        },
        "endpoints": per_endpoint,
        "slo_passed": slo_passed,
    }


def render_markdown_report(report: dict[str, Any]) -> str:
    """Render a concise Markdown summary of a load-test report."""
    status = "PASS" if report.get("slo_passed") else "FAIL"
    idem = report.get("idempotency_verification", {})
    lines = [
        f"# Sustained Load Test Report ({status})",
        "",
        f"- **Mode**: `{report.get('mode')}`",
        f"- **Live cluster verified**: `{report.get('live_cluster_verified')}`",
        f"- **Generated at**: `{report.get('generated_at')}`",
        f"- **Concurrency**: `{report.get('concurrency')}`",
        f"- **Requests**: `{report.get('total_requests')}` ({report.get('success_count')} ok, {report.get('error_count')} errors, `{report.get('error_rate_pct')}%`)",
        f"- **Duration**: `{report.get('duration_seconds')}s` (`{report.get('throughput_rps')} rps`)",
        f"- **Latency (ms)**: p50=`{report.get('p50_ms')}`, p95=`{report.get('p95_ms')}`, p99=`{report.get('p99_ms')}`, max=`{report.get('max_ms')}`",
        f"- **Idempotency replay**: checked=`{idem.get('checked', 0)}`, passed=`{idem.get('passed', 0)}`, failed=`{idem.get('failed', 0)}`, upstream_deduplicated=`{idem.get('upstream_deduplicated')}`",
        "",
        f"> {report.get('note', '')}",
        "",
        "| Endpoint | Count | Errors | Error % | p50 (ms) | p95 (ms) | p99 (ms) | max (ms) |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    endpoints = report.get("endpoints", {})
    for name, stats in endpoints.items():
        lines.append(
            f"| `{name}` | {stats['count']} | {stats['error_count']} | {stats['error_rate_pct']} "
            f"| {stats['p50_ms']} | {stats['p95_ms']} | {stats['p99_ms']} | {stats['max_ms']} |"
        )
    lines.append("")
    return "\n".join(lines)


def _mission_payload(idem_key: str) -> dict[str, Any]:
    return {
        "prompt": "Sustained load test mission payload",
        "requested_target_language": "python",
        "metadata": {
            "source": "sustained-load-test",
            "idempotency_key": idem_key,
        },
    }


def _plan_requests(total_requests: int) -> tuple[list[str], int]:
    if total_requests < 10:
        return [_MIXED_PATTERN[i % len(_MIXED_PATTERN)] for i in range(total_requests)], 0
    replay_target = max(1, min(10, total_requests // 20))
    main_count = total_requests - replay_target
    endpoints = [_MIXED_PATTERN[i % len(_MIXED_PATTERN)] for i in range(main_count)]
    if "POST /v1/missions" not in endpoints:
        endpoints[-1] = "POST /v1/missions"
    return endpoints, replay_target


def _auth_headers(api_key: str | None, *, idempotency_key: str | None = None) -> dict[str, str]:
    headers: dict[str, str] = {}
    if api_key:
        headers["X-API-Key"] = api_key
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    return headers


async def _execute_one(
    client: httpx.AsyncClient,
    endpoint: str,
    api_key: str | None,
) -> tuple[RequestSample, CreatedMissionRef | None]:
    started = time.perf_counter()
    created: CreatedMissionRef | None = None
    try:
        if endpoint == "GET /health":
            resp = await client.get("/health")
            ok = resp.status_code == 200
        elif endpoint == "GET /v1/missions?limit=20":
            resp = await client.get("/v1/missions?limit=20", headers=_auth_headers(api_key))
            ok = resp.status_code == 200
        elif endpoint == "GET /v1/operations/summary":
            resp = await client.get("/v1/operations/summary", headers=_auth_headers(api_key))
            ok = resp.status_code == 200
        else:
            idem_key = f"load-{uuid.uuid4().hex}"
            payload = _mission_payload(idem_key)
            resp = await client.post(
                "/v1/missions",
                headers=_auth_headers(api_key, idempotency_key=idem_key),
                json=payload,
            )
            ok = resp.status_code in (200, 201)
            if ok:
                mission_id = str(resp.json().get("mission_id") or "")
                if mission_id:
                    created = CreatedMissionRef(idem_key, payload, mission_id)
                else:
                    ok = False
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        return RequestSample(endpoint, resp.status_code, elapsed_ms, ok), created
    except httpx.HTTPError as exc:
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        return RequestSample(endpoint, 0, elapsed_ms, False, str(exc)), None


async def _execute_replay(
    client: httpx.AsyncClient,
    ref: CreatedMissionRef,
    api_key: str | None,
) -> RequestSample:
    started = time.perf_counter()
    endpoint = "POST /v1/missions [replay]"
    try:
        resp = await client.post(
            "/v1/missions",
            headers=_auth_headers(api_key, idempotency_key=ref.idempotency_key),
            json=ref.payload,
        )
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        returned_id = ""
        if resp.status_code in (200, 201):
            returned_id = str(resp.json().get("mission_id") or "")
        ok = resp.status_code in (200, 201) and returned_id == ref.mission_id
        error = None if ok else f"expected mission_id={ref.mission_id}, got={returned_id}"
        return RequestSample(endpoint, resp.status_code, elapsed_ms, ok, error)
    except httpx.HTTPError as exc:
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        return RequestSample(endpoint, 0, elapsed_ms, False, str(exc))


async def _run_main_burst(
    client: httpx.AsyncClient,
    endpoints: list[str],
    *,
    concurrency: int,
    api_key: str | None,
) -> tuple[list[RequestSample], list[CreatedMissionRef]]:
    queue: asyncio.Queue[str] = asyncio.Queue()
    for ep in endpoints:
        queue.put_nowait(ep)
    samples: list[RequestSample] = []
    created_refs: list[CreatedMissionRef] = []

    async def worker() -> None:
        while True:
            try:
                ep = queue.get_nowait()
            except asyncio.QueueEmpty:
                return
            sample, created = await _execute_one(client, ep, api_key)
            samples.append(sample)
            if created is not None:
                created_refs.append(created)
            queue.task_done()

    worker_count = max(1, min(concurrency, len(endpoints)))
    await asyncio.gather(*(worker() for _ in range(worker_count)))
    return samples, created_refs


async def _run_replay_phase(
    client: httpx.AsyncClient,
    created_refs: list[CreatedMissionRef],
    *,
    replay_target: int,
    api_key: str | None,
    stub_state: _StubOrchestratorState | None,
) -> tuple[list[RequestSample], IdempotencySummary]:
    if replay_target <= 0 or not created_refs:
        return [], IdempotencySummary(checked=0, passed=0, failed=0, upstream_deduplicated=None)
    to_replay = [created_refs[i % len(created_refs)] for i in range(replay_target)]
    posts_before = stub_state.post_mission_calls if stub_state is not None else 0
    replay_samples = await asyncio.gather(
        *(_execute_replay(client, ref, api_key) for ref in to_replay)
    )
    posts_after = stub_state.post_mission_calls if stub_state is not None else 0
    dedup: bool | None = (posts_after == posts_before) if stub_state is not None else None
    passed = sum(1 for sample in replay_samples if sample.ok)
    failed = len(replay_samples) - passed
    return list(replay_samples), IdempotencySummary(
        checked=len(replay_samples),
        passed=passed,
        failed=failed,
        upstream_deduplicated=dedup,
    )


def _setup_in_process_gateway(
    *,
    total_requests: int,
    supplied_api_key: str | None,
) -> tuple[Any, _StubOrchestratorState, str]:
    api_key = supplied_api_key or secrets.token_urlsafe(24)
    internal_key = secrets.token_urlsafe(24)
    min_rate = max(1000, total_requests * 5)
    os.environ.setdefault("AUTH_MODE", "api_key")
    os.environ.setdefault("ENVIRONMENT", "development")
    os.environ.setdefault("ORCHESTRATOR_URL", "http://orchestrator-stub")
    os.environ.setdefault("API_RATE_LIMIT_PER_MINUTE", str(min_rate))
    os.environ.setdefault("API_READ_RATE_LIMIT_PER_MINUTE", str(min_rate))
    os.environ.setdefault("OTEL_TRACING_ENABLED", "false")

    import api_gateway.main as gw_main

    gw_main.ORCHESTRATOR_ADMIN_API_KEY = api_key
    gw_main.INTERNAL_SERVICE_API_KEY = internal_key
    gw_main.ORCHESTRATOR_URL = "http://orchestrator-stub"
    gw_main.API_RATE_LIMIT_PER_MINUTE = max(gw_main.API_RATE_LIMIT_PER_MINUTE, min_rate)
    gw_main.API_READ_RATE_LIMIT_PER_MINUTE = max(
        gw_main.API_READ_RATE_LIMIT_PER_MINUTE, min_rate
    )

    logging.getLogger("api_gateway").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    stub_state = _StubOrchestratorState()
    gw_main.app.state.redis = _InMemoryAsyncRedis()
    gw_main.app.state.redis_ready = True
    gw_main.app.state.http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(stub_state.handle),
        timeout=10.0,
    )
    gw_main.app.state.fallback_rate_limiter = gw_main.InMemorySlidingWindowLimiter()
    gw_main.app.state.active_sse_connections = 0
    return gw_main, stub_state, api_key


async def run_load_test(
    *,
    in_process: bool,
    base_url: str | None,
    concurrency: int,
    total_requests: int,
    max_p95_ms: float,
    max_error_rate_pct: float,
    api_key: str | None,
    timeout_seconds: float,
) -> dict[str, Any]:
    """Execute the configured load test and return the structured report."""
    endpoints, replay_target = _plan_requests(total_requests)
    stub_state: _StubOrchestratorState | None = None
    gw_main: Any = None
    active_key = api_key or os.getenv("LOAD_TEST_API_KEY", "").strip() or None

    if in_process:
        gw_main, stub_state, active_key = _setup_in_process_gateway(
            total_requests=total_requests,
            supplied_api_key=active_key,
        )
        transport: httpx.AsyncBaseTransport = httpx.ASGITransport(app=gw_main.app)
        client_kwargs: dict[str, Any] = {
            "transport": transport,
            "base_url": "http://api-gateway.local",
            "timeout": timeout_seconds,
        }
        mode = "in_process_asgi"
        target = "in-process://api_gateway.main:app"
    else:
        if not base_url:
            raise ValueError("base_url is required when in_process is False")
        client_kwargs = {"base_url": base_url.rstrip("/"), "timeout": timeout_seconds}
        mode = "live_http"
        target = base_url.rstrip("/")

    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(**client_kwargs) as client:
            samples, created_refs = await _run_main_burst(
                client, endpoints, concurrency=concurrency, api_key=active_key
            )
            replay_samples, idem_summary = await _run_replay_phase(
                client,
                created_refs,
                replay_target=replay_target,
                api_key=active_key,
                stub_state=stub_state,
            )
            samples.extend(replay_samples)
    finally:
        if gw_main is not None and getattr(gw_main.app.state, "http_client", None) is not None:
            await gw_main.app.state.http_client.aclose()
            gw_main.app.state.http_client = None

    duration_seconds = time.perf_counter() - started
    return build_report(
        samples=samples,
        duration_seconds=duration_seconds,
        mode=mode,
        concurrency=concurrency,
        max_p95_ms=max_p95_ms,
        max_error_rate_pct=max_error_rate_pct,
        idempotency=idem_summary,
        target=target,
    )


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run sustained async load tests against theFactory API Gateway."
    )
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--base-url", help="Live API gateway base URL (e.g. http://127.0.0.1:8100)")
    target.add_argument(
        "--in-process",
        action="store_true",
        help="Run against real api-gateway ASGI app with stubbed Redis and orchestrator.",
    )
    parser.add_argument("--concurrency", type=int, default=20, help="Concurrent worker count.")
    parser.add_argument("--requests", type=int, default=200, help="Total requests to execute.")
    parser.add_argument("--max-p95-ms", type=float, default=250.0, help="SLO p95 latency ceiling.")
    parser.add_argument(
        "--max-error-rate-pct", type=float, default=1.0, help="SLO error rate ceiling (%%)."
    )
    parser.add_argument("--api-key", default=None, help="Optional X-API-Key value.")
    parser.add_argument("--timeout-seconds", type=float, default=15.0, help="Per-request timeout.")
    parser.add_argument("--output-json", default=None, help="Optional path for JSON report.")
    parser.add_argument("--output-md", default=None, help="Optional path for Markdown report.")
    args = parser.parse_args(argv)
    if args.concurrency < 1:
        parser.error("--concurrency must be >= 1")
    if args.requests < 1:
        parser.error("--requests must be >= 1")
    return args


def _write_outputs(report: dict[str, Any], output_json: str | None, output_md: str | None) -> None:
    if output_json:
        json_path = Path(output_json)
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if output_md:
        md_path = Path(output_md)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(render_markdown_report(report), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint; exits 0 iff ``slo_passed`` is True."""
    args = _parse_args(argv)
    report = asyncio.run(
        run_load_test(
            in_process=bool(args.in_process),
            base_url=args.base_url,
            concurrency=args.concurrency,
            total_requests=args.requests,
            max_p95_ms=args.max_p95_ms,
            max_error_rate_pct=args.max_error_rate_pct,
            api_key=args.api_key,
            timeout_seconds=args.timeout_seconds,
        )
    )
    _write_outputs(report, args.output_json, args.output_md)
    print(
        json.dumps(
            {
                "mode": report["mode"],
                "total_requests": report["total_requests"],
                "error_rate_pct": report["error_rate_pct"],
                "throughput_rps": report["throughput_rps"],
                "p50_ms": report["p50_ms"],
                "p95_ms": report["p95_ms"],
                "p99_ms": report["p99_ms"],
                "max_ms": report["max_ms"],
                "idempotency_ok": report["idempotency_verification"]["ok"],
                "slo_passed": report["slo_passed"],
            },
            indent=2,
        )
    )
    return 0 if report["slo_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
