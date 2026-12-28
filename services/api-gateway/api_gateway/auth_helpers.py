"""Authentication, RBAC, OIDC, CORS, and startup security helpers for api-gateway."""

from __future__ import annotations

import hmac
import re
import sys
from typing import Any, cast

from fastapi import HTTPException

COMPLIANCE_READ_ROLES = frozenset({"admin", "compliance_auditor"})
_DISALLOWED_OIDC_ALGORITHMS = frozenset({"HS256", "HS384", "HS512", "NONE"})
_STRICT_ENVIRONMENTS = frozenset({"production", "prod", "staging"})
_SAFE_TENANT_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_SAFE_OPERATOR_ID_RE = re.compile(r"[^A-Za-z0-9_.@:-]")
_SAFE_ROLE_TOKEN_RE = re.compile(r"[^a-z0-9_.:-]")


def _gw() -> Any:
    mod = sys.modules.get("api_gateway.main")
    if mod is None:
        import api_gateway.main as mod
    return mod


def gateway_api_key_roles() -> dict[str, set[str]]:
    """Build the gateway's API-key->roles map from configured keys.

    Mirrors the orchestrator's role model so api_key-mode callers are
    authorized at the gateway instead of being silently elevated with the
    privileged internal service key.
    """
    gw = _gw()
    mapping: dict[str, set[str]] = {}
    if gw.ORCHESTRATOR_ADMIN_API_KEY:
        mapping[gw.ORCHESTRATOR_ADMIN_API_KEY] = {"admin", "mutate", "internal", "read"}
    if gw.INTERNAL_SERVICE_API_KEY.strip():
        mapping.setdefault(
            gw.INTERNAL_SERVICE_API_KEY.strip(), {"worker", "mutate", "internal", "read"}
        )
    if gw.ORCHESTRATOR_READONLY_API_KEY:
        mapping.setdefault(gw.ORCHESTRATOR_READONLY_API_KEY, {"read"})
    for entry in (part.strip() for part in gw.ORCHESTRATOR_API_KEYS.split(";") if part.strip()):
        if "=" not in entry:
            continue
        key, roles_csv = entry.split("=", 1)
        roles = {role.strip().lower() for role in roles_csv.split(",") if role.strip()}
        if key.strip() and roles:
            mapping[key.strip()] = roles
    return mapping


def match_gateway_api_key(candidate: str) -> set[str] | None:
    # Constant-time compare against every configured key to avoid leaking which
    # keys exist via timing. Mirrors orchestrator.auth._match_api_key.
    gw = _gw()
    candidate_bytes = candidate.encode("utf-8")
    matched: set[str] | None = None
    for stored_key, roles in gw._gateway_api_key_roles().items():
        if hmac.compare_digest(candidate_bytes, stored_key.encode("utf-8")):
            matched = roles
    return matched


def require_api_key_role(x_api_key: str | None, required_role: str) -> None:
    """Validate ``X-API-Key`` against configured gateway keys for api_key mode.

    Raises 401 if the header is missing or unknown, 403 if the key lacks the
    required role.
    """
    gw = _gw()
    if not x_api_key:
        raise HTTPException(status_code=401, detail="x-api-key header is required")
    roles = gw._match_gateway_api_key(x_api_key)
    if roles is None:
        raise HTTPException(status_code=401, detail="invalid api key")
    if required_role and required_role not in roles:
        raise HTTPException(status_code=403, detail="insufficient role for endpoint")


def extract_bearer_token(authorization: str | None) -> str | None:
    if not isinstance(authorization, str) or not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.strip().lower() != "bearer":
        return None
    candidate = token.strip()
    return candidate or None


def tokens_from_claim_value(value: Any) -> set[str]:
    if isinstance(value, str):
        raw_items = value.replace(",", " ").split()
        return {item.strip().lower() for item in raw_items if item.strip()}
    if isinstance(value, list):
        normalized: set[str] = set()
        for item in value:
            if isinstance(item, str) and item.strip():
                normalized.add(item.strip().lower())
        return normalized
    return set()


def claim_includes_required_role(claims: dict[str, Any], required_role: str) -> bool:
    gw = _gw()
    required = required_role.strip().lower()
    if not required:
        return True

    tokens: set[str] = set()
    for claim_name in gw.OIDC_ROLE_CLAIMS + gw.OIDC_SCOPE_CLAIMS:
        tokens.update(gw._tokens_from_claim_value(claims.get(claim_name)))

    return required in tokens


def _decode_oidc_with_jwks(gw: Any, token: str, decode_kwargs: dict[str, Any]) -> Any:
    if gw.PyJWKClient is None:
        raise HTTPException(
            status_code=503,
            detail="oidc jwks validation is unavailable",
        )
    jwks_url = gw.OIDC_JWKS_URL
    if not jwks_url and gw.OIDC_ISSUER_URL:
        jwks_url = f"{gw.OIDC_ISSUER_URL.rstrip('/')}/.well-known/jwks.json"
    if not jwks_url:
        raise HTTPException(
            status_code=503,
            detail="oidc jwks configuration is missing",
        )
    if gw._OIDC_JWKS_CLIENT is None:
        gw._OIDC_JWKS_CLIENT = gw.PyJWKClient(jwks_url)
    signing_key = gw._OIDC_JWKS_CLIENT.get_signing_key_from_jwt(token)
    return gw.jwt.decode(token, signing_key.key, **decode_kwargs)


def _validate_decoded_oidc_token(gw: Any, decoded: Any) -> dict[str, Any]:
    if not isinstance(decoded, dict):
        raise HTTPException(status_code=401, detail="invalid bearer token")
    jti = decoded.get("jti")
    if isinstance(jti, str) and jti.strip() and gw._is_token_revoked(jti):
        raise HTTPException(status_code=401, detail="revoked bearer token")
    if gw.OIDC_STRICT_CLAIMS:
        gw.validate_strict_oidc_claims(
            decoded,
            expected_issuer=gw.OIDC_ISSUER_URL,
            expected_audience=gw.OIDC_AUDIENCE,
            required_tenant=gw.OIDC_REQUIRED_TENANT,
        )
    return decoded


def _extract_unverified_jti(gw: Any, token: str) -> str | None:
    if gw.jwt is None:
        return None
    try:
        unverified = gw.jwt.decode(
            token,
            options={"verify_signature": False, "verify_exp": False, "verify_aud": False},
        )
    except Exception:  # noqa: BLE001
        return None
    if isinstance(unverified, dict):
        jti = unverified.get("jti")
        if isinstance(jti, str) and jti.strip():
            return jti.strip()
    return None


async def ensure_bearer_not_revoked_async(
    authorization: str | None,
    *,
    redis_client: Any = None,
) -> None:
    """Check distributed Redis + local denylist for any Bearer JWT ``jti``."""
    gw = _gw()
    bearer_token = gw._extract_bearer_token(authorization)
    if not bearer_token:
        return
    jti = _extract_unverified_jti(gw, bearer_token)
    if not jti:
        return
    if await gw._is_token_revoked_async(jti, redis_client=redis_client):
        raise HTTPException(status_code=401, detail="revoked bearer token")


async def decode_oidc_token_async(
    token: str,
    *,
    redis_client: Any = None,
) -> dict[str, Any]:
    """Decode an OIDC bearer token and verify revocation against Redis + local denylist."""
    gw = _gw()
    decoded = gw._decode_oidc_token(token)
    jti = decoded.get("jti")
    if isinstance(jti, str) and jti.strip():
        if await gw._is_token_revoked_async(jti, redis_client=redis_client):
            raise HTTPException(status_code=401, detail="revoked bearer token")
    return cast(dict[str, Any], decoded)


def decode_oidc_token(token: str) -> dict[str, Any]:
    gw = _gw()
    if gw.jwt is None:
        raise HTTPException(status_code=503, detail="oidc auth dependencies are unavailable")

    decode_kwargs: dict[str, Any] = {
        "algorithms": gw.OIDC_ALLOWED_ALGORITHMS or ["RS256"],
        "leeway": gw.OIDC_LEEWAY_SECONDS,
        "options": {
            "verify_aud": bool(gw.OIDC_AUDIENCE),
            "verify_iss": bool(gw.OIDC_ISSUER_URL),
        },
    }
    if gw.OIDC_AUDIENCE:
        decode_kwargs["audience"] = gw.OIDC_AUDIENCE
    if gw.OIDC_ISSUER_URL:
        decode_kwargs["issuer"] = gw.OIDC_ISSUER_URL

    try:
        if gw.OIDC_SHARED_SECRET:
            decoded = gw.jwt.decode(token, gw.OIDC_SHARED_SECRET, **decode_kwargs)
        else:
            decoded = _decode_oidc_with_jwks(gw, token, decode_kwargs)
    except HTTPException:
        raise
    except Exception as exc:
        # PyJWT raises many subtypes (InvalidSignatureError, ExpiredSignatureError, etc.)
        # Log class only — the exception message may contain token fragments.
        gw.LOGGER.warning("oidc bearer token rejected: %s", type(exc).__name__)
        # Surface expiry distinctly so observability can separate expired tokens
        # from genuinely invalid ones (drives factory_auth_failures_total reason).
        if type(exc).__name__ == "ExpiredSignatureError":
            raise HTTPException(status_code=401, detail="expired bearer token") from exc
        raise HTTPException(status_code=401, detail="invalid bearer token") from exc

    return _validate_decoded_oidc_token(gw, decoded)


def resolve_mutation_forward_headers(
    *,
    x_api_key: str | None,
    authorization: str | None,
) -> dict[str, str]:
    gw = _gw()
    bearer_token = gw._extract_bearer_token(authorization)
    mode = gw.AUTH_MODE

    if mode == "api_key":
        if not x_api_key:
            raise HTTPException(status_code=401, detail="x-api-key header is required")
        return {"x-api-key": x_api_key}

    if mode == "hybrid":
        if bearer_token:
            claims = gw._decode_oidc_token(bearer_token)
            if not gw._claim_includes_required_role(claims, gw.OIDC_REQUIRED_ROLE):
                raise HTTPException(status_code=403, detail="insufficient oidc role for endpoint")
            return {"x-api-key": gw._require_internal_service_api_key()}
        if x_api_key:
            return {"x-api-key": x_api_key}
        raise HTTPException(
            status_code=401,
            detail="authorization bearer token or x-api-key header is required",
        )

    if mode == "oidc":
        if not bearer_token:
            raise HTTPException(status_code=401, detail="authorization bearer token is required")
        claims = gw._decode_oidc_token(bearer_token)
        if not gw._claim_includes_required_role(claims, gw.OIDC_REQUIRED_ROLE):
            raise HTTPException(status_code=403, detail="insufficient oidc role for endpoint")
        return {"x-api-key": gw._require_internal_service_api_key()}

    raise HTTPException(status_code=500, detail="gateway auth mode configuration error")


def require_internal_service_api_key() -> str:
    gw = _gw()
    configured_key = str(gw.INTERNAL_SERVICE_API_KEY).strip()
    if configured_key:
        return configured_key

    gw.LOGGER.error(
        "INTERNAL_SERVICE_API_KEY is required for internal gateway forwarding when AUTH_MODE=%s",
        gw.AUTH_MODE,
    )
    raise HTTPException(status_code=503, detail="gateway internal auth is not configured")


def _verify_bearer_role(gw: Any, bearer_token: str, required_oidc_role: str, detail: str) -> None:
    claims = gw._decode_oidc_token(bearer_token)
    if not gw._claim_includes_required_role(claims, required_oidc_role):
        raise HTTPException(status_code=403, detail=detail)


def require_operator_access(
    *,
    x_api_key: str | None,
    authorization: str | None,
    required_role: str = "read",
    required_oidc_role: str | None = None,
    enforce_oidc_regardless_of_operator_flag: bool = False,
) -> None:
    gw = _gw()
    if gw.GATEWAY_ADMIN_BYPASS:
        return

    mode = gw.AUTH_MODE
    if mode == "api_key":
        # Operator routes proxy to privileged internal orchestrator endpoints using
        # the gateway's internal key, so the gateway MUST authorize the caller here.
        gw._require_api_key_role(x_api_key, required_role)
        return

    if not enforce_oidc_regardless_of_operator_flag and not gw.OIDC_ENFORCE_OPERATOR_ROUTES:
        return

    bearer_token = gw._extract_bearer_token(authorization)
    oidc_role = required_oidc_role or gw.OIDC_OPERATOR_ROLE
    detail = "insufficient oidc role for operator route"

    if mode == "hybrid":
        if bearer_token:
            _verify_bearer_role(gw, bearer_token, oidc_role, detail)
            return
        if x_api_key:
            gw._require_api_key_role(x_api_key, required_role)
            return
        raise HTTPException(
            status_code=401,
            detail="authorization bearer token or x-api-key header is required",
        )

    if mode == "oidc":
        if not bearer_token:
            raise HTTPException(status_code=401, detail="authorization bearer token is required")
        _verify_bearer_role(gw, bearer_token, oidc_role, detail)
        return

    raise HTTPException(status_code=500, detail="gateway auth mode configuration error")


def require_mutation_access(
    *,
    x_api_key: str | None,
    authorization: str | None,
) -> None:
    gw = _gw()
    gw._require_operator_access(
        x_api_key=x_api_key,
        authorization=authorization,
        required_role="mutate",
        required_oidc_role=gw.OIDC_REQUIRED_ROLE,
        enforce_oidc_regardless_of_operator_flag=True,
    )


def require_admin_access(
    *,
    x_api_key: str | None,
    authorization: str | None,
) -> None:
    gw = _gw()
    gw._require_operator_access(
        x_api_key=x_api_key,
        authorization=authorization,
        required_role="admin",
        required_oidc_role="admin",
        enforce_oidc_regardless_of_operator_flag=True,
    )


def _require_api_key_any_role(
    gw: Any,
    x_api_key: str | None,
    allowed_roles: frozenset[str],
) -> None:
    if not x_api_key:
        raise HTTPException(status_code=401, detail="x-api-key header is required")
    roles = gw._match_gateway_api_key(x_api_key)
    if roles is None:
        raise HTTPException(status_code=401, detail="invalid api key")
    if not (roles & allowed_roles):
        raise HTTPException(status_code=403, detail="insufficient role for endpoint")


def _verify_bearer_any_role(
    gw: Any,
    bearer_token: str,
    allowed_roles: frozenset[str],
    detail: str,
) -> None:
    claims = gw._decode_oidc_token(bearer_token)
    if not any(gw._claim_includes_required_role(claims, role) for role in allowed_roles):
        raise HTTPException(status_code=403, detail=detail)


def require_compliance_read_access(
    *,
    x_api_key: str | None,
    authorization: str | None,
) -> None:
    """Permit least-privilege read access to audit and DSAR endpoints.

    Allows ``admin`` or ``compliance_auditor`` across ``api_key``, ``hybrid``,
    and ``oidc`` modes without granting destructive mutation permissions.
    """
    gw = _gw()
    if gw.GATEWAY_ADMIN_BYPASS:
        return

    mode = gw.AUTH_MODE
    if mode == "api_key":
        _require_api_key_any_role(gw, x_api_key, COMPLIANCE_READ_ROLES)
        return

    bearer_token = gw._extract_bearer_token(authorization)
    detail = "insufficient oidc role for compliance read endpoint"
    if mode == "hybrid":
        if bearer_token:
            _verify_bearer_any_role(gw, bearer_token, COMPLIANCE_READ_ROLES, detail)
            return
        if x_api_key:
            _require_api_key_any_role(gw, x_api_key, COMPLIANCE_READ_ROLES)
            return
        raise HTTPException(
            status_code=401,
            detail="authorization bearer token or x-api-key header is required",
        )

    if mode == "oidc":
        if not bearer_token:
            raise HTTPException(status_code=401, detail="authorization bearer token is required")
        _verify_bearer_any_role(gw, bearer_token, COMPLIANCE_READ_ROLES, detail)
        return

    raise HTTPException(status_code=500, detail="gateway auth mode configuration error")


def require_reader_access(
    *,
    x_api_key: str | None,
    authorization: str | None,
) -> None:
    """Require minimum read authorization for resource-read routes.

    Mission prompts, metadata, and source code must not be world-readable.
    Enforced across all auth modes (api_key validates X-API-Key with `read`
    role; hybrid/oidc validate a bearer token carrying the read role, or an
    X-API-Key in hybrid mode).
    """
    gw = _gw()
    if gw.GATEWAY_ADMIN_BYPASS:
        return

    mode = gw.AUTH_MODE

    if mode == "api_key":
        gw._require_api_key_role(x_api_key, "read")
        return

    bearer_token = gw._extract_bearer_token(authorization)

    if mode == "hybrid":
        if bearer_token:
            claims = gw._decode_oidc_token(bearer_token)
            if not gw._claim_includes_required_role(claims, "read"):
                raise HTTPException(
                    status_code=403, detail="insufficient oidc role for endpoint"
                )
            return
        if x_api_key:
            gw._require_api_key_role(x_api_key, "read")
            return
        raise HTTPException(
            status_code=401,
            detail="authorization bearer token or x-api-key header is required",
        )

    if mode == "oidc":
        if not bearer_token:
            raise HTTPException(status_code=401, detail="authorization bearer token is required")
        claims = gw._decode_oidc_token(bearer_token)
        if not gw._claim_includes_required_role(claims, "read"):
            raise HTTPException(status_code=403, detail="insufficient oidc role for endpoint")
        return

    raise HTTPException(status_code=500, detail="gateway auth mode configuration error")


def configured_cors_origins() -> list[str]:
    gw = _gw()
    return [origin.strip() for origin in gw.CORS_ALLOW_ORIGINS.split(",") if origin.strip()]


def _validate_production_auth_config(gw: Any) -> None:
    if gw.ENVIRONMENT not in _STRICT_ENVIRONMENTS:
        return
    if "*" in gw._configured_cors_origins():
        raise RuntimeError(f"CORS_ALLOW_ORIGINS cannot include '*' in {gw.ENVIRONMENT}")
    if gw.GATEWAY_ADMIN_BYPASS:
        raise RuntimeError(
            f"GATEWAY_ADMIN_BYPASS=true in {gw.ENVIRONMENT} — ALL operator route "
            "authorization would be DISABLED. Set GATEWAY_ADMIN_BYPASS=false."
        )
    if gw.AUTH_MODE in {"hybrid", "oidc"}:
        if not gw.OIDC_ENFORCE_OPERATOR_ROUTES:
            raise RuntimeError(
                f"OIDC_ENFORCE_OPERATOR_ROUTES cannot be disabled in {gw.ENVIRONMENT} "
                "when AUTH_MODE is hybrid or oidc"
            )
        bad_algs = [
            alg.strip().upper()
            for alg in gw.OIDC_ALLOWED_ALGORITHMS
            if alg.strip().upper() in _DISALLOWED_OIDC_ALGORITHMS
        ]
        if bad_algs:
            raise RuntimeError(
                f"OIDC_ALLOWED_ALGORITHMS cannot include {', '.join(bad_algs)} in "
                f"{gw.ENVIRONMENT} (algorithm confusion risk). Use asymmetric algorithms such as RS256."
            )
    if gw.AUTH_MODE == "oidc" and not gw.OIDC_AUDIENCE:
        raise RuntimeError(f"OIDC_AUDIENCE required when AUTH_MODE=oidc in {gw.ENVIRONMENT}")
    if gw.INTERNAL_MTLS_ENABLED and not all(
        str(val or "").strip()
        for val in (
            gw.INTERNAL_MTLS_CA_CERT,
            gw.INTERNAL_MTLS_CLIENT_CERT,
            gw.INTERNAL_MTLS_CLIENT_KEY,
        )
    ):
        raise RuntimeError(
            "INTERNAL_MTLS_CA_CERT, INTERNAL_MTLS_CLIENT_CERT, and INTERNAL_MTLS_CLIENT_KEY "
            f"must all be configured when INTERNAL_MTLS_ENABLED=true in {gw.ENVIRONMENT}"
        )


def validate_startup_auth_config() -> None:
    """Fail fast or warn on insecure auth configuration at startup."""
    gw = _gw()
    if gw.AUTH_MODE not in gw.ALLOWED_AUTH_MODES:
        allowed = ", ".join(sorted(gw.ALLOWED_AUTH_MODES))
        raise RuntimeError(f"AUTH_MODE must be one of: {allowed}")

    disallowed = [
        alg.strip().upper()
        for alg in gw.OIDC_ALLOWED_ALGORITHMS
        if alg.strip().upper() in _DISALLOWED_OIDC_ALGORITHMS
    ]
    if disallowed:
        gw.LOGGER.warning(
            "OIDC_ALLOWED_ALGORITHMS includes %s — algorithm confusion attack "
            "risk (attacker uses the public key as the HMAC secret). Use RS256 only.",
            ", ".join(disallowed),
        )

    if gw.AUTH_MODE in {"hybrid", "oidc"}:
        if not gw.OIDC_AUDIENCE:
            gw.LOGGER.warning("OIDC_AUDIENCE not set — JWT audience verification disabled")
        if gw.AUTH_MODE == "oidc" and not gw.OIDC_ISSUER_URL:
            raise RuntimeError("OIDC_ISSUER_URL required when AUTH_MODE=oidc")

    _validate_production_auth_config(gw)


def classify_auth_failure_reason(status_code: int, detail: str) -> str:
    """Map an auth-related HTTP error to a factory_auth_failures_total reason.

    reason = invalid_key | expired_token | revoked_token | insufficient_role | missing_auth
    """
    text = (detail or "").lower()
    if status_code == 403 or "insufficient" in text:
        return "insufficient_role"
    if "expired" in text:
        return "expired_token"
    if "revoked" in text:
        return "revoked_token"
    if "required" in text or "missing" in text:
        return "missing_auth"
    return "invalid_key"


def route_prefix(path: str) -> str:
    """Collapse a request path to a low-cardinality route prefix label."""
    parts = [p for p in path.split("/") if p]
    if not parts:
        return "/"
    if parts[0] == "v1" and len(parts) >= 2:
        return f"/v1/{parts[1]}"
    return f"/{parts[0]}"


def _safe_oidc_claims(gw: Any, authorization: str | None) -> dict[str, Any] | None:
    bearer_token = gw._extract_bearer_token(authorization)
    if not bearer_token:
        return None
    try:
        decoded = gw._decode_oidc_token(bearer_token)
        return decoded if isinstance(decoded, dict) else None
    except HTTPException:
        return None


def _extract_tenant_id(claims: dict[str, Any] | None) -> str | None:
    if not claims:
        return None
    for key in ("tid", "tenant_id", "org_id"):
        raw = claims.get(key)
        if not isinstance(raw, str):
            continue
        candidate = raw.strip()
        if _SAFE_TENANT_ID_RE.fullmatch(candidate):
            return candidate
    return None


def _extract_caller_roles(
    gw: Any,
    x_api_key: str | None,
    claims: dict[str, Any] | None,
    fallback_role: str,
) -> str:
    roles: set[str] = set()
    if claims:
        for claim_name in gw.OIDC_ROLE_CLAIMS + gw.OIDC_SCOPE_CLAIMS:
            roles.update(gw._tokens_from_claim_value(claims.get(claim_name)))
    elif isinstance(x_api_key, str) and x_api_key:
        matched = gw._match_gateway_api_key(x_api_key)
        if matched:
            roles.update(matched)
    if not roles and fallback_role:
        roles.add(fallback_role.strip().lower())
    sanitized = sorted(
        cleaned
        for item in roles
        if (cleaned := _SAFE_ROLE_TOKEN_RE.sub("", str(item).strip().lower()))
    )
    return ",".join(sanitized)[:256]


def operator_header_from_auth(
    *,
    x_api_key: str | None,
    authorization: str | None,
    role: str = "admin",
) -> dict[str, str]:
    """Derive a sanitized x-operator-id header without ever forwarding secrets."""
    gw = _gw()
    claims = _safe_oidc_claims(gw, authorization)
    if claims:
        raw_id = str(claims.get("email") or claims.get("sub") or "").strip()
        cleaned = _SAFE_OPERATOR_ID_RE.sub("", raw_id)[:128].strip()
        if cleaned:
            return {"x-operator-id": cleaned}
    fallback = "gateway-admin" if role == "admin" else "gateway-reader"
    return {"x-operator-id": fallback}


def caller_identity_headers(
    *,
    x_api_key: str | None,
    authorization: str | None,
    role: str = "admin",
) -> dict[str, str]:
    """Build sanitized identity propagation headers without forwarding secrets.

    Emits ``x-operator-id``, optional ``x-tenant-id`` (validated against
    ``^[A-Za-z0-9._-]{1,64}$``), and ``x-caller-roles``.
    """
    gw = _gw()
    claims = _safe_oidc_claims(gw, authorization)
    headers: dict[str, str] = {}
    if claims:
        raw_id = str(claims.get("email") or claims.get("sub") or "").strip()
        cleaned_id = _SAFE_OPERATOR_ID_RE.sub("", raw_id)[:128].strip()
        if cleaned_id:
            headers["x-operator-id"] = cleaned_id
    if "x-operator-id" not in headers:
        safe_role = _SAFE_ROLE_TOKEN_RE.sub("", (role or "reader").strip().lower()) or "reader"
        headers["x-operator-id"] = f"gateway-{safe_role}"
    tenant_id = _extract_tenant_id(claims)
    if tenant_id:
        headers["x-tenant-id"] = tenant_id
    caller_roles = _extract_caller_roles(gw, x_api_key, claims, role)
    if caller_roles:
        headers["x-caller-roles"] = caller_roles
    return headers
