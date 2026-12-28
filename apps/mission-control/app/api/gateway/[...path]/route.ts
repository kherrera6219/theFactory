import { requireOperatorRequestSessionAsync } from "../../../lib/server/operator-session";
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

type RouteContext = {
  params: Promise<{ path?: string[] }>;
};

function targetUrl(pathSegments: string[] | undefined, requestUrl: string): string {
  const baseUrl = new URL(gatewayBase.endsWith("/") ? gatewayBase : `${gatewayBase}/`);
  const segments = (pathSegments ?? []).map((segment) => String(segment));
  if (
    segments.some(
      (segment) =>
        segment === "" ||
        segment === "." ||
        segment === ".." ||
        segment.includes("\\") ||
        segment.includes("\0") ||
        segment.startsWith("/"),
    )
  ) {
    throw new Error("Invalid gateway proxy path segment.");
  }
  const joined = segments.join("/");
  const request = new URL(requestUrl);
  const target = new URL(joined, baseUrl);
  if (target.origin !== baseUrl.origin) {
    throw new Error("Gateway proxy target origin mismatch.");
  }
  target.search = request.search;
  return target.toString();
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
  const method = request.method.toUpperCase();
  const body = method === "GET" || method === "HEAD" ? undefined : await request.arrayBuffer();

  const headers = forwardedHeaders(request);

  // Tracks whether we injected a vault operator key that differs from the
  // internal service key, so we can self-heal if the gateway rejects it. A
  // stale OPERATOR-API-KEY left in the local vault from a prior session (after
  // backend keys are rotated) would otherwise break every operator route.
  let injectedStaleableOperatorKey = false;

  if (!headers.has("x-api-key")) {
    // /internal/* routes are orchestrator-internal and require INTERNAL_SERVICE_API_KEY.
    const isInternalRoute = Array.isArray(path) && path[0] === "internal";
    const isAdminRoute = Array.isArray(path) && path[0] === "v1" && path[1] === "maintenance";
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
    } else if (INTERNAL_SERVICE_API_KEY) {
      // Local unlocked mode: no vault key, fallback to internal key for everything.
      headers.set("x-api-key", INTERNAL_SERVICE_API_KEY);
    }
  }

  let requestBody = body;
  if (method === "POST" && path && path.length === 2 && path[0] === "v1" && path[1] === "missions" && body) {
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

  let resolvedUrl: string;
  try {
    resolvedUrl = targetUrl(path, request.url);
  } catch (err) {
    return Response.json(
      { detail: err instanceof Error ? err.message : "Invalid gateway proxy path." },
      { status: 400 },
    );
  }

  const isSseStream =
    (Array.isArray(path) && path[0] === "v1" && path[1] === "stream") ||
    (request.headers.get("accept") ?? "").toLowerCase().includes("text/event-stream");
  const proxyTimeoutMs = Math.max(
    1_000,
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
        signal: buildUpstreamSignal(),
      });
    }

    // Forward the upstream response verbatim, preserving its HTTP status code
    // so callers can branch on it (404 → 404, 500 → 500, 503 → 503). The body
    // is streamed through unchanged for both success and error responses.
    const responseHeaders = new Headers(upstream.headers);
    responseHeaders.delete("content-encoding");
    responseHeaders.delete("content-length");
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
