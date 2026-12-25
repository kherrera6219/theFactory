"""Authentication, RBAC, OIDC, CORS, and startup security helpers for api-gateway."""

from __future__ import annotations

import hmac
import re
import sys
from typing import Any

from fastapi import HTTPException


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
    if not authorization:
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
            decoded = gw.jwt.decode(token, signing_key.key, **decode_kwargs)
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

    if not isinstance(decoded, dict):
        raise HTTPException(status_code=401, detail="invalid bearer token")
    if gw.OIDC_STRICT_CLAIMS:
        gw.validate_strict_oidc_claims(
            decoded,
            expected_issuer=gw.OIDC_ISSUER_URL,
            expected_audience=gw.OIDC_AUDIENCE,
            required_tenant=gw.OIDC_REQUIRED_TENANT,
        )
    return decoded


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

    if mode == "hybrid":
        if bearer_token:
            claims = gw._decode_oidc_token(bearer_token)
            if not gw._claim_includes_required_role(claims, oidc_role):
                raise HTTPException(
                    status_code=403,
                    detail="insufficient oidc role for operator route",
                )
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
        claims = gw._decode_oidc_token(bearer_token)
        if not gw._claim_includes_required_role(claims, oidc_role):
            raise HTTPException(status_code=403, detail="insufficient oidc role for operator route")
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


def validate_startup_auth_config() -> None:
    """Fail fast or warn on insecure auth configuration at startup."""
    gw = _gw()
    if gw.AUTH_MODE not in gw.ALLOWED_AUTH_MODES:
        allowed = ", ".join(sorted(gw.ALLOWED_AUTH_MODES))
        raise RuntimeError(f"AUTH_MODE must be one of: {allowed}")

    if gw.ENVIRONMENT == "production" and "*" in gw._configured_cors_origins():
        raise RuntimeError("CORS_ALLOW_ORIGINS cannot include '*' in production")

    if gw.GATEWAY_ADMIN_BYPASS and gw.ENVIRONMENT == "production":
        raise RuntimeError(
            "GATEWAY_ADMIN_BYPASS=true in production — ALL operator route "
            "authorization would be DISABLED. Set GATEWAY_ADMIN_BYPASS=false."
        )

    if "HS256" in gw.OIDC_ALLOWED_ALGORITHMS:
        gw.LOGGER.warning(
            "OIDC_ALLOWED_ALGORITHMS includes HS256 — algorithm confusion attack "
            "risk (attacker uses the public key as the HMAC secret). Use RS256 only."
        )

    if gw.AUTH_MODE in {"hybrid", "oidc"}:
        if not gw.OIDC_AUDIENCE:
            gw.LOGGER.warning("OIDC_AUDIENCE not set — JWT audience verification disabled")
        if gw.AUTH_MODE == "oidc" and not gw.OIDC_ISSUER_URL:
            raise RuntimeError("OIDC_ISSUER_URL required when AUTH_MODE=oidc")
        if gw.ENVIRONMENT == "production" and not gw.OIDC_ENFORCE_OPERATOR_ROUTES:
            raise RuntimeError(
                "OIDC_ENFORCE_OPERATOR_ROUTES cannot be disabled in production "
                "when AUTH_MODE is hybrid or oidc"
            )


def classify_auth_failure_reason(status_code: int, detail: str) -> str:
    """Map an auth-related HTTP error to a factory_auth_failures_total reason.

    reason = invalid_key | expired_token | insufficient_role | missing_auth
    """
    text = (detail or "").lower()
    if status_code == 403 or "insufficient" in text:
        return "insufficient_role"
    if "expired" in text:
        return "expired_token"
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


def operator_header_from_auth(
    *,
    x_api_key: str | None,
    authorization: str | None,
    role: str = "admin",
) -> dict[str, str]:
    """Derive a sanitized x-operator-id header without ever forwarding secrets."""
    gw = _gw()
    bearer_token = gw._extract_bearer_token(authorization)
    if bearer_token:
        try:
            claims = gw._decode_oidc_token(bearer_token)
            raw_id = str(claims.get("email") or claims.get("sub") or "").strip()
            cleaned = re.sub(r"[^A-Za-z0-9_.@:-]", "", raw_id)[:128].strip()
            if cleaned:
                return {"x-operator-id": cleaned}
        except HTTPException:
            pass
    fallback = "gateway-admin" if role == "admin" else "gateway-reader"
    return {"x-operator-id": fallback}
