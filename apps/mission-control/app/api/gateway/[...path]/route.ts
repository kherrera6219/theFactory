import {
  getOperatorSessionFromRequestAsync,
  requireOperatorRequestSessionAsync,
  type OperatorSessionRole,
} from "../../../lib/server/operator-session";
import { isUpstreamTimeoutError } from "../../../lib/server/upstream-fetch";
import { getMissionVaultContext, getVaultSecret } from "../../../lib/server/vault";

function isLocalDevKeySelfHealAllowed(): boolean {
  const env = process.env.ENVIRONMENT?.trim().toLowerCase();
  const appEnv = process.env.APP_ENV?.trim().toLowerCase();
  const factoryEnv = process.env.FACTORY_ENV?.trim().toLowerCase();
  const runtimeEnv = process.env.NEXT_PUBLIC_RUNTIME_ENV?.trim().toLowerCase();
  return (
    process.env.NODE_ENV !== "production" &&
    env !== "production" &&
    appEnv !== "production" &&
    factoryEnv !== "production" &&
    runtimeEnv !== "production"
  );
}

const DEFAULT_GATEWAY_BASE = "http://127.0.0.1:8100";
const gatewayBase = (process.env.MISSION_API_BASE_URL ?? DEFAULT_GATEWAY_BASE).trim();

// Server-side internal service key — used for /internal/* routes that require
// orchestrator-level auth rather than a user-facing operator key.
const INTERNAL_SERVICE_API_KEY = (process.env.INTERNAL_SERVICE_API_KEY ?? "").trim();

// Above the gateway's 270 s limit for reviews and merges, below the browser's 290 s.
const LONG_PROXY_TIMEOUT_MS = 280_000;

const READ_ONLY_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);
const SSE_LEAF_SEGMENTS = new Set(["state-events", "stream", "events", "sse"]);
const STRIPPED_RESPONSE_HEADERS = [
  "content-encoding",
  "content-length",
  "transfer-encoding",
  "connection",
  "keep-alive",
  "set-cookie",
  "content-security-policy",
  "content-security-policy-report-only",
  "x-api-key",
  "authorization",
  "proxy-authorization",
];

type RouteContext = {
  params: Promise<{ path?: string[] }>;
};

function hasControlChar(value: string): boolean {
  for (let i = 0; i < value.length; i++) {
    const code = value.charCodeAt(i);
    if (code <= 0x1f || code === 0x7f) {
      return true;
    }
  }
  return false;
}

function isInvalidDecodedSegment(segment: string): boolean {
  return (
    segment === "" ||
    segment === "." ||
    segment === ".." ||
    segment.includes("/") ||
    segment.includes("\\") ||
    hasControlChar(segment)
  );
}

function normalizeAndValidatePathSegments(pathSegments: string[] | undefined): string[] {
  const rawSegments = (pathSegments ?? []).map((segment) => String(segment));
  const normalized: string[] = [];
  for (const raw of rawSegments) {
    if (
      raw === "" ||
      raw === "." ||
      raw === ".." ||
      raw.includes("/") ||
      raw.includes("\\") ||
      hasControlChar(raw)
    ) {
      throw new Error("Invalid gateway proxy path segment.");
    }
    let decoded: string;
    try {
      decoded = decodeURIComponent(raw);
    } catch {
      throw new Error("Invalid gateway proxy path encoding.");
    }
    if (isInvalidDecodedSegment(decoded)) {
      throw new Error("Invalid gateway proxy path segment.");
    }
    // Reject double-encoded traversal, separators, or control characters.
    let twiceDecoded = decoded;
    try {
      twiceDecoded = decodeURIComponent(decoded);
    } catch {
      throw new Error("Invalid gateway proxy path encoding.");
    }
    if (twiceDecoded !== decoded && isInvalidDecodedSegment(twiceDecoded)) {
      throw new Error("Invalid gateway proxy path segment.");
    }
    normalized.push(decoded);
  }
  return normalized;
}

function targetUrl(normalizedSegments: string[], requestUrl: string): string {
  const baseUrl = new URL(gatewayBase.endsWith("/") ? gatewayBase : `${gatewayBase}/`);
  const joined = normalizedSegments.map((segment) => encodeURIComponent(segment)).join("/");
  const request = new URL(requestUrl);
  const target = new URL(joined, baseUrl);
  if (target.origin !== baseUrl.origin) {
    throw new Error("Gateway proxy target origin mismatch.");
  }
  target.search = request.search;
  return target.toString();
}

function isKnownSseStreamPath(segments: string[]): boolean {
  if (segments.length === 0) {
    return false;
  }
  if (segments[0] === "v1" && segments[1] === "stream") {
    return true;
  }
  return SSE_LEAF_SEGMENTS.has(segments[segments.length - 1]);
}

/** ``v1/projects/{id}/merge-queue/process-next``: rebases and re-runs the project's checks. */
function isMergePath(segments: string[]): boolean {
  return (
    segments.length === 5 &&
    segments[1] === "projects" &&
    segments[3] === "merge-queue" &&
    segments[4] === "process-next"
  );
}

/** ``v1/missions/{id}/apply-review-comments``: runs a model call plus re-verification. */
function isReviewBatchPath(segments: string[]): boolean {
  return (
    segments.length === 4 &&
    segments[0] === "v1" &&
    segments[1] === "missions" &&
    segments[3] === "apply-review-comments"
  );
}

function isRoleAllowed(
  role: OperatorSessionRole,
  params: { isAdminRoute: boolean; isInternalRoute: boolean; method: string },
): boolean {
  if (params.isAdminRoute || params.isInternalRoute) {
    return role === "admin";
  }
  if (!READ_ONLY_METHODS.has(params.method)) {
    return role === "admin" || role === "operator";
  }
  return true;
}

function sanitizeResponseHeaders(upstreamHeaders: Headers, status: number): Headers {
  const responseHeaders = new Headers(upstreamHeaders);
  for (const name of STRIPPED_RESPONSE_HEADERS) {
    responseHeaders.delete(name);
  }
  if (status >= 300 && status < 400) {
    const location = responseHeaders.get("location");
    if (location !== null) {
      const trimmed = location.trim();
      if (trimmed.startsWith("/") && !trimmed.startsWith("//")) {
        responseHeaders.set("location", trimmed);
      } else {
        try {
          const parsed = new URL(trimmed);
          if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
            responseHeaders.delete("location");
          }
        } catch {
          responseHeaders.delete("location");
        }
      }
    }
  }
  return responseHeaders;
}

function forwardedHeaders(request: Request): Headers {
  const headers = new Headers(request.headers);
  headers.delete("host");
  headers.delete("connection");
  headers.delete("content-length");
  headers.delete("cookie");
  headers.delete("x-desktop-auth");
  return headers;
}

async function proxy(request: Request, context: RouteContext): Promise<Response> {
  // This catch-all proxy is the path the browser client uses for nearly all
  // backend traffic (see lib/api-client.ts), including mission creation and
  // /internal/* routes -- unlike every sibling privileged route in this app
  // (local/*, repo/*), it previously had no operator-session gate at all, so
  // any caller able to reach this Next.js server could create/list/modify
  // missions with no Mission Control session, since the route injects the
  // operator/internal API key itself regardless of caller identity.
  const unauthorized = await requireOperatorRequestSessionAsync(request);
  if (unauthorized) {
    return unauthorized;
  }

  const { path } = await context.params;
  let normalizedPath: string[];
  try {
    normalizedPath = normalizeAndValidatePathSegments(path);
  } catch (err) {
    return Response.json(
      { detail: err instanceof Error ? err.message : "Invalid gateway proxy path." },
      { status: 400 },
    );
  }

  const method = request.method.toUpperCase();
  const isInternalRoute = normalizedPath[0] === "internal";
  const isAdminRoute = normalizedPath[0] === "v1" && normalizedPath[1] === "maintenance";

  const session = await getOperatorSessionFromRequestAsync(request);
  if (
    session?.role &&
    !isRoleAllowed(session.role, { isAdminRoute, isInternalRoute, method })
  ) {
    return Response.json(
      { detail: "Insufficient operator role for this route." },
      { status: 403 },
    );
  }

  const body = method === "GET" || method === "HEAD" ? undefined : await request.arrayBuffer();

  const headers = forwardedHeaders(request);

  // Tracks whether we injected a vault operator key that differs from the
  // internal service key, so we can self-heal if the gateway rejects it. A
  // stale OPERATOR-API-KEY left in the local vault from a prior session (after
  // backend keys are rotated) would otherwise break every operator route.
  let injectedStaleableOperatorKey = false;

  if (!headers.has("x-api-key")) {
    const adminApiKey = (process.env.ORCHESTRATOR_ADMIN_API_KEY ?? "").trim();
    const operatorKey = await getVaultSecret("OPERATOR-API-KEY");

    if (isAdminRoute && adminApiKey) {
      headers.set("x-api-key", adminApiKey);
    } else if (isInternalRoute && INTERNAL_SERVICE_API_KEY) {
      // Hard requirement: orchestrator-internal routes MUST use the internal key.
      headers.set("x-api-key", INTERNAL_SERVICE_API_KEY);
    } else if (operatorKey) {
      // User-facing route with a vault key configured.
      headers.set("x-api-key", operatorKey);
      injectedStaleableOperatorKey =
        Boolean(INTERNAL_SERVICE_API_KEY) && operatorKey !== INTERNAL_SERVICE_API_KEY;
    } else if (INTERNAL_SERVICE_API_KEY && isLocalDevKeySelfHealAllowed()) {
      // Local unlocked dev mode only: no vault key, fallback to internal key.
      headers.set("x-api-key", INTERNAL_SERVICE_API_KEY);
    }
  }

  let requestBody = body;
  if (
    method === "POST" &&
    normalizedPath.length === 2 &&
    normalizedPath[0] === "v1" &&
    normalizedPath[1] === "missions" &&
    body
  ) {
    try {
      const decoder = new TextDecoder("utf-8");
      const text = decoder.decode(body);
      const parsed: unknown = JSON.parse(text);
      if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
        return Response.json({ detail: "Invalid JSON mission payload." }, { status: 400 });
      }
      const payload = parsed as Record<string, unknown>;

      const vaultContext = await getMissionVaultContext();

      const metadata =
        typeof payload.metadata === "object" && payload.metadata !== null && !Array.isArray(payload.metadata)
          ? (payload.metadata as Record<string, unknown>)
          : {};
      metadata.vault = vaultContext;
      payload.metadata = metadata;

      const encoder = new TextEncoder();
      requestBody = encoder.encode(JSON.stringify(payload)).buffer;
    } catch (err) {
      console.error("Failed to inject vault secrets in proxy route:", err);
      return Response.json({ detail: "Invalid JSON mission payload." }, { status: 400 });
    }
  }

  // Completed missions no longer hold the operator's provider keys, so a review sends
  // them again. Any caller-supplied value is overwritten.
  if (method === "POST" && isReviewBatchPath(normalizedPath) && body) {
    try {
      const parsed: unknown = JSON.parse(new TextDecoder("utf-8").decode(body));
      if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
        return Response.json({ detail: "Invalid JSON review payload." }, { status: 400 });
      }
      const payload = { ...parsed, vault: await getMissionVaultContext() };
      requestBody = new TextEncoder().encode(JSON.stringify(payload)).buffer;
    } catch (err) {
      console.error("Failed to prepare review request in proxy route:", err);
      return Response.json({ detail: "Invalid JSON review payload." }, { status: 400 });
    }
  }

  let resolvedUrl: string;
  try {
    resolvedUrl = targetUrl(normalizedPath, request.url);
  } catch (err) {
    return Response.json(
      { detail: err instanceof Error ? err.message : "Invalid gateway proxy path." },
      { status: 400 },
    );
  }

  const isSseStream = isKnownSseStreamPath(normalizedPath);
  const proxyTimeoutMs = Math.max(
    isReviewBatchPath(normalizedPath) || isMergePath(normalizedPath)
      ? LONG_PROXY_TIMEOUT_MS
      : 1_000,
    Number(process.env.GATEWAY_PROXY_TIMEOUT_MS ?? 120_000) || 120_000,
  );
  const buildUpstreamSignal = (): AbortSignal | undefined => {
    if (isSseStream || typeof AbortSignal?.timeout !== "function") {
      return request.signal;
    }
    const timeoutSignal = AbortSignal.timeout(proxyTimeoutMs);
    if (request.signal && typeof AbortSignal.any === "function") {
      return AbortSignal.any([request.signal, timeoutSignal]);
    }
    return timeoutSignal;
  };

  try {
    let upstream = await fetch(resolvedUrl, {
      method,
      headers,
      body: requestBody,
      cache: "no-store",
      redirect: "manual",
      signal: buildUpstreamSignal(),
    });

    // Self-heal strictly on HTTP 401 (never 403 Forbidden!) in explicit
    // non-production local-dev mode so an operator-role 403 is NEVER escalated
    // to INTERNAL_SERVICE_API_KEY or ORCHESTRATOR_ADMIN_API_KEY.
    if (
      injectedStaleableOperatorKey &&
      upstream.status === 401 &&
      isLocalDevKeySelfHealAllowed() &&
      INTERNAL_SERVICE_API_KEY
    ) {
      const retryHeaders = new Headers(headers);
      retryHeaders.set("x-api-key", INTERNAL_SERVICE_API_KEY);
      upstream = await fetch(resolvedUrl, {
        method,
        headers: retryHeaders,
        body: requestBody,
        cache: "no-store",
        redirect: "manual",
        signal: buildUpstreamSignal(),
      });
    }

    // Forward the upstream response preserving its HTTP status code
    // (404 -> 404, 500 -> 500, 503 -> 503, 3xx returned safely without
    // following cross-origin redirects with x-api-key), while stripping
    // cookies, CSP overrides, hop-by-hop headers, and credential headers.
    const responseHeaders = sanitizeResponseHeaders(upstream.headers, upstream.status);
    return new Response(upstream.body, {
      status: upstream.status,
      statusText: upstream.statusText,
      headers: responseHeaders,
    });
  } catch (err) {
    if (request.signal?.aborted) {
      return new Response(null, { status: 499 });
    }
    console.error("Gateway proxy request failed:", err);
    if (isUpstreamTimeoutError(err)) {
      return Response.json(
        {
          detail: {
            user_message: "The local runtime gateway timed out while handling this request.",
            recovery_action: "Check service health in Operations or wait a moment and retry.",
            error_code: "GATEWAY_PROXY_TIMEOUT",
          },
        },
        { status: 504 },
      );
    }
    // The backend is unreachable (connection refused, DNS failure).
    // Report it as a genuine 503 so the client treats it as a service outage.
    return Response.json(
      {
        detail:
          "Local runtime gateway is unavailable. Start the runtime or update MISSION_API_BASE_URL to enable live data.",
      },
      { status: 503 },
    );
  }
}

export async function GET(request: Request, context: RouteContext) {
  return proxy(request, context);
}

export async function POST(request: Request, context: RouteContext) {
  return proxy(request, context);
}

export async function PUT(request: Request, context: RouteContext) {
  return proxy(request, context);
}

export async function PATCH(request: Request, context: RouteContext) {
  return proxy(request, context);
}

export async function DELETE(request: Request, context: RouteContext) {
  return proxy(request, context);
}
