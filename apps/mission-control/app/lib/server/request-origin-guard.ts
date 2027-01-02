/**
 * Cross-site request guard for Mission Control (applied by `proxy.ts`).
 *
 * Mission Control is usually served on localhost with OPERATOR_SESSION_BYPASS
 * on (desktop embedded server, compose container on 127.0.0.1:3100), so every
 * request is treated as the operator and the server injects gateway / vault
 * credentials on the caller's behalf. "Only reachable on localhost" does not
 * stop a browser: any web page the operator visits can
 *
 *  - send requests to it (CSRF) -- a `text/plain` POST needs no CORS preflight;
 *  - read responses via DNS rebinding -- the attacker's own hostname is
 *    re-pointed at 127.0.0.1, so the browser treats it as same-origin and only
 *    the Host header still names the foreign site.
 *
 * The guard therefore (1) pins Host to loopback names (plus an explicit
 * allow-list) whenever the session bypass is on, and (2) refuses requests a
 * browser marks as coming from another site, for every route.
 */

const LOOPBACK_HOSTNAMES = new Set(["localhost", "127.0.0.1", "[::1]", "::1"]);
const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);
const PREVIEW_ASSET_PATH_RE = /^\/api\/local\/preview\/[a-f0-9]{64}\/mission-[a-zA-Z0-9-]+(?:\/|$)/;
const UNSAFE_HOST_HEADER_RE = /[@/\\?#\s]/;

export type GuardRequest = {
  method: string;
  /** Path portion of the URL, e.g. `/api/vault`. */
  pathname: string;
  /** Request URL protocol (e.g. `http:` or `https:`) when known. */
  protocol?: string;
  headers: { get(name: string): string | null };
};

export type GuardEnv = {
  bypassActive: boolean;
  /** Extra Host names (no port) accepted in addition to loopback. */
  allowedHosts: ReadonlySet<string>;
};

export type GuardDecision = { ok: true } | { ok: false; status: number; reason: string };

export function parseAllowedHosts(raw: string | undefined): Set<string> {
  const hosts = new Set<string>();
  for (const entry of (raw ?? "").split(",")) {
    const host = entry.trim().toLowerCase();
    if (host) hosts.add(host);
  }
  return hosts;
}

/** Parses and validates a raw Host header as a strict host[:port] authority URL. */
export function parseSafeHostUrl(hostHeader: string | null | undefined, protocol = "http:"): URL | null {
  if (!hostHeader) return null;
  if (UNSAFE_HOST_HEADER_RE.test(hostHeader)) return null;
  const lower = hostHeader.toLowerCase();
  if (!lower) return null;
  let candidate: URL;
  try {
    candidate = new URL(`${protocol}//${lower}`);
  } catch {
    return null;
  }
  if (
    candidate.username !== "" ||
    candidate.password !== "" ||
    candidate.pathname !== "/" ||
    candidate.search !== "" ||
    candidate.hash !== "" ||
    !candidate.hostname
  ) {
    return null;
  }
  return candidate;
}

/** Strips the port from a Host header value; keeps IPv6 brackets. */
export function hostnameOf(hostHeader: string): string {
  const value = hostHeader.trim().toLowerCase();
  if (value.startsWith("[")) {
    const end = value.indexOf("]");
    return end === -1 ? value : value.slice(0, end + 1);
  }
  const colon = value.indexOf(":");
  return colon === -1 ? value : value.slice(0, colon);
}

function isAllowedHost(hostHeader: string | null, env: GuardEnv): boolean {
  const candidate = parseSafeHostUrl(hostHeader);
  if (!candidate) return false;
  return LOOPBACK_HOSTNAMES.has(candidate.hostname) || env.allowedHosts.has(candidate.hostname);
}

function parseOriginUrl(origin: string): URL | null {
  try {
    return new URL(origin);
  } catch {
    return null;
  }
}

export function evaluateRequest(request: GuardRequest, env: GuardEnv): GuardDecision {
  const host = request.headers.get("host");
  const enforceHost = env.bypassActive || env.allowedHosts.size > 0;
  if (enforceHost && !isAllowedHost(host, env)) {
    return { ok: false, status: 421, reason: "Host not allowed." };
  }

  // Sec-Fetch-Site is set by every current browser and cannot be forged by
  // page script. "none" = typed URL / bookmark, "same-origin" = this app.
  // "same-site" is refused too: other localhost ports are other apps.
  const fetchSite = request.headers.get("sec-fetch-site")?.toLowerCase();
  if (fetchSite && fetchSite !== "same-origin" && fetchSite !== "none") {
    // Top-level navigations to pages (a link from elsewhere) stay allowed;
    // they cannot read the response, and pages hold no credentials.
    const isPageNavigation =
      !request.pathname.startsWith("/api/") &&
      SAFE_METHODS.has(request.method.toUpperCase()) &&
      request.headers.get("sec-fetch-mode")?.toLowerCase() === "navigate";
    const isPreviewAssetRead =
      SAFE_METHODS.has(request.method.toUpperCase()) &&
      PREVIEW_ASSET_PATH_RE.test(request.pathname);
    if (!isPageNavigation && !isPreviewAssetRead) {
      return { ok: false, status: 403, reason: "Cross-site request refused." };
    }
  }

  // Fallback for clients without Fetch Metadata: a browser always sends Origin
  // on a cross-origin state-changing request, so it must name this host.
  if (!SAFE_METHODS.has(request.method.toUpperCase())) {
    const origin = request.headers.get("origin");
    if (origin !== null) {
      const parsedOrigin = origin === "null" ? null : parseOriginUrl(origin);
      const parsedHost = parseSafeHostUrl(host, request.protocol);
      const protocolMatches =
        request.protocol === undefined ||
        (parsedOrigin !== null &&
          parsedHost !== null &&
          parsedOrigin.protocol.toLowerCase() === parsedHost.protocol.toLowerCase());
      if (
        !parsedOrigin ||
        !parsedHost ||
        !protocolMatches ||
        parsedOrigin.host.toLowerCase() !== parsedHost.host.toLowerCase()
      ) {
        return { ok: false, status: 403, reason: "Cross-origin request refused." };
      }
    }
  }

  return { ok: true };
}
