# API Versioning, Pagination, Idempotency & Error Contract

Document version: 2026.12.25  
Last updated: 2026-12-25  
Status: Active  
Audience: Operators, integrators, and contributors

---

## 1. Overview

This document defines the HTTP contract guarantees for the theFactory `api-gateway`
(`v1` public surface) and the internal `orchestrator` list APIs. Breaking changes
require a new major URL prefix (`/v2/...`). Additive, backward-compatible changes are
shipped within the current major version.

---

## 2. Semantic API Versioning & Deprecation Lifecycle

Every response served under `/v1/*` includes version identification headers:

| Header | Example | Meaning |
| --- | --- | --- |
| `API-Version` | `2.8.0` | Current schema/release version serving the request. |
| `X-API-Major-Version` | `v1` | Major contract family (matches the URL prefix). |

### Deprecation and Sunset Policy

When a `/v1/*` route is scheduled for retirement, the gateway emits standardized
deprecation metadata until removal:

| Header | Example | Meaning |
| --- | --- | --- |
| `Deprecation` | `true` | Marks the endpoint as deprecated. |
| `Sunset` | `Wed, 26 Mar 2027 00:00:00 GMT` | RFC 7231 HTTP-date after which the route may be removed. |
| `Link` | `</v2/missions>; rel="successor-version"` | Points callers to the replacement endpoint. |

- **Minimum sunset window:** deprecated routes remain operational for at least **90 days**
  from the date the `Deprecation` and `Sunset` headers are first published in a release.
- Deprecation policies are declared in `services/api-gateway/api_gateway/versioning.py`
  (`DEPRECATED_ROUTES` mapping to `DeprecatedRoutePolicy`).

---

## 3. Cursor Pagination, Filtering & Allowlisted Sorting

Collection endpoints preserve backward-compatible `list[...]` JSON response bodies
while exposing uniform query parameters and pagination headers.

### Query Parameters

| Parameter | Type | Constraints / Behavior |
| --- | --- | --- |
| `limit` | integer | Maximum items returned per page (endpoint-bounded). |
| `offset` | integer | Zero-based starting index (`>= 0`). |
| `cursor` | string | Opaque URL-safe base64 JSON cursor (`<= 512` chars). Invalid cursors return `400`. |
| `sort_by` | string | Must match the endpoint's allowlisted sort fields. Unknown fields return `400`. |
| `sort_dir` | string | `"asc"` or `"desc"`. Other values return `400`/`422`. |

Selected endpoints also support safe equality filters (for example `state`, `project_id`,
`language` on `/v1/missions`, and `event_type` on `/v1/missions/{mission_id}/events`).

### Response Headers

| Header | Example | Meaning |
| --- | --- | --- |
| `X-Has-More` | `true` / `false` | Indicates whether another page exists after the returned slice. |
| `X-Next-Cursor` | `eyJvZmZzZXQiOjIwfQ` | Present when `X-Has-More` is `true`; pass verbatim as `cursor` for the next page. |
| `Link` | `<https://host/v1/missions?cursor=...&limit=20>; rel="next"` | RFC 8288 next-page link (replaces any prior `cursor`/`offset` parameter). |

Pagination helpers live in `shared_runtime/pagination.py`.

---

## 4. Universal Caller-Scoped `Idempotency-Key` Contract

All mutating HTTP methods (`POST`, `PATCH`, `PUT`, `DELETE`) on `api-gateway` accept an
optional `Idempotency-Key` header (implemented in
`services/api-gateway/api_gateway/idempotency.py`). `POST /v1/missions` uses its own
dedicated mission-reconciliation idempotency pipeline.

### Key Rules & Scoping

- **Format:** `1..128` printable non-whitespace ASCII characters (`0x21..0x7E`). Invalid
  keys return `400`.
- **Caller scope:** keys are namespaced per authenticated caller using
  `derive_caller_scope(x_api_key=..., authorization=...)` so distinct API keys or
  bearer tokens never collide.
- **Payload fingerprint:** each request stores the SHA-256 digest of
  `"<METHOD>\n<PATH>\n" + raw_body`.
- **Redis storage:** `factory:idemp:http:v1:<caller_scope>:<method>:<path_hash>:<key_hash>`
  with configurable TTL `GATEWAY_IDEMPOTENCY_TTL_SECONDS` (default `86400`, minimum `60`),
  falling back to a bounded thread-safe local TTL cache when Redis is unavailable.

### Conflict & Replay Semantics

| Scenario | Status | Behavior |
| --- | --- | --- |
| First request | Upstream status | Atomically reserves the key in-flight (`SET ... NX EX 60`), executes handler, caches responses `< 500` up to 1 MiB. |
| Exact replay (completed, same fingerprint) | Original status | Returns cached status, `Content-Type`, and body with `X-Idempotency-Replayed: true`. |
| Reused key with different payload | `409 Conflict` | Rejected because SHA-256 fingerprint differs. |
| Duplicate while first is still in flight | `409 Conflict` | Rejected until the active request completes or fails. |
| Upstream `5xx` or unhandled exception | Original error | In-flight reservation is **released without caching**, allowing safe retry. |

---

## 5. RFC 9457 `application/problem+json` Error Negotiation

`shared_runtime/http_errors.py` installs consistent error handlers for `FactoryError`,
`RequestValidationError`, `StarletteHTTPException`, and uncaught exceptions.

- **Opt-in negotiation:** clients requesting `Accept: application/problem+json` receive
  RFC 9457 Problem Details responses. Operators may make RFC 9457 the default by setting
  `API_PROBLEM_JSON_DEFAULT=true`.
- **Backward compatibility:** when neither condition is set, legacy `{"detail": ...}`
  JSON responses are preserved.
- **Headers:** every error response carries `X-Correlation-Id` (and preserves exception
  headers such as `Retry-After` on HTTP `429` / `503`).

### Required RFC 9457 Fields

```json
{
  "type": "https://thefactory.local/problems/unauthorized",
  "title": "Unauthorized",
  "status": 401,
  "detail": "Missing or invalid X-API-Key header.",
  "instance": "/v1/missions",
  "error_code": "UNAUTHORIZED",
  "correlation_id": "req-1234567890"
}
```

| Field | Description |
| --- | --- |
| `type` | Stable problem URI identifying the error category. |
| `title` | Short, human-readable summary of the error type. |
| `status` | HTTP status code. |
| `detail` | Specific explanation safe for external callers (no stack traces or secrets). |
| `instance` | Request path associated with the error. |
| `error_code` | Stable machine-readable code for client branching. |
| `correlation_id` | Matches the `X-Correlation-Id` response header for log lookup. |

---

## 6. Automated Contract Verification

Run the static OpenAPI validator and in-process property fuzzer locally or in CI:

```bash
python scripts/verify_openapi_contract.py --skip-live-fuzz
python scripts/verify_openapi_contract.py --json
```

The verifier validates OpenAPI `3.x` metadata, internal `$ref` integrity, unique
`operationId`s, gateway security schemes (`api_key` / `bearerAuth`), `401`/`403`
declarations, `components.schemas.ProblemDetails`, tag allowlists, and in-process fuzz
probes covering auth headers, path-traversal/SQLi-like mission IDs, boundary pagination,
malformed JSON, traceback-leak detection, and RFC 9457 payloads.
