"""Static OpenAPI contract validator and in-process property fuzzer."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, cast

from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
HTTP_METHODS = frozenset({"get", "post", "put", "delete", "patch", "head", "options"})
PUBLIC_PATHS = frozenset({"/", "/livez", "/health", "/readyz", "/metrics"})
AUTH_SCHEMES = frozenset({"api_key", "bearerAuth"})
LEAK_MARKERS = ("Traceback (most recent call last)", 'File "/')
PROBLEM_KEYS = frozenset({"type", "title", "status", "detail", "instance", "error_code", "correlation_id"})
MISSION_ID_PROBES = ("../etc/passwd", "m' OR 1=1--", "%00bad")
PAGINATION_PROBES = ({"limit": "0"}, {"limit": "99999"}, {"cursor": "!!!invalid!!!"}, {"sort_dir": "sideways"})


def _resolve_json_pointer(root: dict[str, Any], ref: str) -> bool:
    if ref == "#":
        return True
    if not ref.startswith("#/"):
        return False
    cur: Any = root
    for raw in ref[2:].split("/"):
        part = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return False
    return True


def _collect_internal_refs(node: Any, out: list[str]) -> None:
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#"):
            out.append(ref)
        for value in node.values():
            _collect_internal_refs(value, out)
    elif isinstance(node, list):
        for item in node:
            _collect_internal_refs(item, out)


def _default_gateway_tags() -> frozenset[str] | None:
    gw_root = str(ROOT / "services" / "api-gateway")
    if gw_root not in sys.path:
        sys.path.insert(0, gw_root)
    try:
        from api_gateway.openapi import OPENAPI_TAGS  # type: ignore[import-not-found]
    except Exception:
        return None
    return frozenset(str(t["name"]) for t in OPENAPI_TAGS if isinstance(t, dict) and "name" in t)

def _check_metadata(spec: dict[str, Any], name: str) -> list[str]:
    findings: list[str] = []
    ver = spec.get("openapi")
    if not isinstance(ver, str) or not ver.startswith("3."):
        findings.append(f"{name}: 'openapi' version must start with '3.' (got {ver!r})")
    info_ver = spec.get("info", {}).get("version") if isinstance(spec.get("info"), dict) else None
    if not isinstance(info_ver, str) or not info_ver.strip():
        findings.append(f"{name}: 'info.version' must be a non-empty string")
    return findings

def _check_gateway_op(name: str, path: str, method: str, op: dict[str, Any], tags: frozenset[str] | None) -> list[str]:
    label = f"{name}: {method.upper()} {path}"
    findings = [f"{label} uses unknown tag {t!r}" for t in op.get("tags", []) if tags is not None and t not in tags]
    if path in PUBLIC_PATHS:
        return findings
    sec = op.get("security")
    if not isinstance(sec, list) or not any(isinstance(e, dict) and AUTH_SCHEMES & e.keys() for e in sec):
        findings.append(f"{label} missing security requirement (api_key or bearerAuth)")
    keys = set(op["responses"].keys()) if isinstance(op.get("responses"), dict) else set()
    return [*findings, *(f"{label} missing '{c}' response" for c in ("401", "403") if c not in keys)]

def _validate_paths(spec: dict[str, Any], name: str, is_gateway: bool, tags: frozenset[str] | None) -> list[str]:
    paths = spec.get("paths")
    if not isinstance(paths, dict):
        return [f"{name}: 'paths' must be an object"]
    ops = [
        (p, m, op)
        for p, item in paths.items() if isinstance(item, dict)
        for m, op in item.items() if m.lower() in HTTP_METHODS and isinstance(op, dict)
    ]
    findings: list[str] = []
    seen_ids: dict[str, str] = {}
    for path, method, op in ops:
        op_id = op.get("operationId")
        if isinstance(op_id, str) and op_id:
            loc = f"{method.upper()} {path}"
            if op_id in seen_ids:
                findings.append(f"{name}: duplicate operationId {op_id!r} ({seen_ids[op_id]} vs {loc})")
            seen_ids[op_id] = loc
        if is_gateway:
            findings.extend(_check_gateway_op(name, path, method, op, tags))
    return findings


def validate_openapi_spec(
    spec: dict[str, Any],
    *,
    name: str,
    is_gateway: bool = False,
    allowed_tags: set[str] | frozenset[str] | None = None,
) -> list[str]:
    """Validate an OpenAPI 3.x document for structural and gateway contract rigor."""
    findings = _check_metadata(spec, name)
    refs: list[str] = []
    _collect_internal_refs(spec, refs)
    findings.extend(f"{name}: broken internal $ref {r!r}" for r in sorted(set(refs)) if not _resolve_json_pointer(spec, r))
    tags = frozenset(allowed_tags) if allowed_tags is not None else (_default_gateway_tags() if is_gateway else None)
    if is_gateway:
        schemas = spec.get("components", {}).get("schemas", {})
        if not isinstance(schemas, dict) or not isinstance(schemas.get("ProblemDetails"), dict):
            findings.append(f"{name}: missing components.schemas.ProblemDetails")
    findings.extend(_validate_paths(spec, name, is_gateway, tags))
    return findings


class _NoopRedis:
    """Network-free async Redis stub used during in-process contract fuzzing."""

    async def ping(self) -> bool: return True
    async def get(self, _key: str) -> None: return None
    async def set(self, *_args: Any, **_kwargs: Any) -> bool: return True
    async def delete(self, *_args: Any) -> int: return 0
    async def incr(self, _key: str) -> int: return 1
    async def expire(self, _key: str, _ttl: int) -> bool: return True
    async def ttl(self, _key: str) -> int: return 60
    async def aclose(self) -> None: return None
    async def close(self) -> None: return None


def _no_leak(label: str, resp: Any) -> list[str]:
    text = resp.text or ""
    return [f"{label}: leaked internal marker {m!r}" for m in LEAK_MARKERS if m in text]


def _check_auth(client: TestClient, label: str, headers: dict[str, str] | None = None) -> list[str]:
    resp = client.get("/v1/missions", headers=headers)
    findings = _no_leak(label, resp)
    if resp.status_code != 401:
        findings.append(f"{label}: expected 401, got {resp.status_code}")
    findings.extend(f"{label}: missing required header {h}" for h in ("X-Correlation-Id", "API-Version") if not resp.headers.get(h))
    return findings


def _check_problem_json(client: TestClient) -> list[str]:
    resp = client.get("/v1/missions", headers={"Accept": "application/problem+json"})
    findings = _no_leak("problem+json", resp)
    ctype = resp.headers.get("content-type", "")
    if "application/problem+json" not in ctype.lower():
        return [*findings, f"problem+json: expected application/problem+json Content-Type, got {ctype!r}"]
    try:
        body = resp.json()
    except ValueError:
        return [*findings, "problem+json: response body is not valid JSON"]
    if not isinstance(body, dict):
        return [*findings, "problem+json: response body must be a JSON object"]
    missing = sorted(PROBLEM_KEYS.difference(body.keys()))
    return [*findings, f"problem+json: missing RFC 9457 keys {missing}"] if missing else findings


def _load_spec(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"OpenAPI spec must be a JSON object: {path}")
    return data

def _load_gateway_app() -> FastAPI:
    for entry in (ROOT, ROOT / "shared_runtime", ROOT / "services" / "api-gateway"):
        if str(entry) not in sys.path:
            sys.path.insert(0, str(entry))
    from api_gateway.main import app as gateway_app  # type: ignore[import-not-found]
    return cast(FastAPI, gateway_app)

def _check_status_probe(client: TestClient, label: str, method: str, url: str, allowed: set[int] | None = None, **kw: Any) -> list[str]:
    resp = getattr(client, method)(url, **kw)
    findings = _no_leak(label, resp)
    if allowed is not None and resp.status_code not in allowed:
        findings.append(f"{label}: expected {sorted(allowed)}, got {resp.status_code}")
    elif allowed is None and resp.status_code >= 500:
        findings.append(f"{label}: returned {resp.status_code}")
    return findings

def _run_probes(client: TestClient) -> list[str]:
    findings: list[str] = []
    for path in ("/health", "/"):
        findings.extend(_check_status_probe(client, f"GET {path}", "get", path))
    findings.extend(_check_auth(client, "unauth GET /v1/missions"))
    findings.extend(_check_auth(client, "wrong-key GET /v1/missions", headers={"X-API-Key": "invalid-fuzz-key"}))
    for mid in MISSION_ID_PROBES:
        findings.extend(_check_status_probe(client, f"mission_id={mid!r}", "get", f"/v1/missions/{mid}"))
    for params in PAGINATION_PROBES:
        findings.extend(_check_status_probe(client, f"pagination {params}", "get", "/v1/missions", {400, 401, 422}, params=params))
    findings.extend(_check_status_probe(client, "malformed JSON POST /v1/missions", "post", "/v1/missions", content=b"{malformed-json", headers={"Content-Type": "application/json"}))
    return [*findings, *_check_problem_json(client)]

def run_live_contract_fuzz(app: FastAPI) -> list[str]:
    """Run deterministic in-process contract and error-consistency probes against an app."""
    saved = [(k, hasattr(app.state, k), getattr(app.state, k, None)) for k in ("redis", "redis_ready")]
    app.state.redis, app.state.redis_ready = _NoopRedis(), True
    try:
        return _run_probes(TestClient(app, raise_server_exceptions=False))
    finally:
        for key, existed, prev in saved:
            setattr(app.state, key, prev) if existed else delattr(app.state, key)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate OpenAPI specs and run contract fuzz probes.")
    parser.add_argument("--gateway-spec", type=Path, default=ROOT / "docs" / "openapi" / "api-gateway.v1.json")
    parser.add_argument("--orchestrator-spec", type=Path, default=ROOT / "docs" / "openapi" / "orchestrator.v1.json")
    parser.add_argument("--skip-live-fuzz", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)
    findings = [
        *validate_openapi_spec(_load_spec(args.gateway_spec), name="api-gateway", is_gateway=True),
        *validate_openapi_spec(_load_spec(args.orchestrator_spec), name="orchestrator", is_gateway=False),
        *([] if args.skip_live_fuzz else run_live_contract_fuzz(_load_gateway_app())),
    ]
    if args.as_json:
        print(json.dumps({"ok": not findings, "findings": findings}, indent=2))
    else:
        print("OpenAPI contract verification failed:\n" + "\n".join(f" - {f}" for f in findings) if findings else "OpenAPI contract verification passed.")
    return 1 if findings else 0

if __name__ == "__main__":
    raise SystemExit(main())
