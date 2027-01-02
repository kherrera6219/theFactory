import { NextResponse, type NextRequest } from "next/server";

import { getDesktopAuthToken, isOperatorSessionBypassed } from "./app/lib/server/operator-session";
import { evaluateRequest, parseAllowedHosts } from "./app/lib/server/request-origin-guard";

function generateCspNonce(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  let binary = "";
  for (const byte of bytes) {
    binary += String.fromCharCode(byte);
  }
  return btoa(binary);
}

/**
 * Build the Mission Control Content-Security-Policy header value.
 * Production drops `'unsafe-inline'` and `'unsafe-eval'` from `script-src` in
 * favor of a per-request cryptographic nonce + `'strict-dynamic'`.
 */
export function buildAppCsp(nonce: string, isProd: boolean = process.env.NODE_ENV === "production"): string {
  const scriptSrc = isProd
    ? `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'`
    : "script-src 'self' 'unsafe-inline' 'unsafe-eval'";
  const connectSrc = isProd
    ? "connect-src 'self'"
    : "connect-src 'self' http://localhost:* http://127.0.0.1:* ws://localhost:* ws://127.0.0.1:*";
  return [
    "default-src 'self'",
    scriptSrc,
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self' data:",
    connectSrc,
    "media-src 'self' data: blob:",
    "frame-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
    "report-uri /api/security/csp-report",
    "report-to csp-endpoint",
  ].join("; ");
}

/**
 * Refuses DNS-rebinding and cross-site requests before any route runs; see
 * app/lib/server/request-origin-guard.ts. MISSION_CONTROL_ALLOWED_HOSTS
 * (comma-separated hostnames) admits non-loopback names, e.g. a LAN or
 * reverse-proxy hostname.
 *
 * Also attaches a per-request nonce Content-Security-Policy header on all
 * non-preview responses (preview routes emit their own sandboxed PREVIEW_CSP).
 */
export function proxy(request: NextRequest) {
  const decision = evaluateRequest(
    {
      method: request.method,
      pathname: request.nextUrl.pathname,
      protocol: request.nextUrl.protocol,
      headers: request.headers,
    },
    {
      bypassActive: isOperatorSessionBypassed() || getDesktopAuthToken().length > 0,
      allowedHosts: parseAllowedHosts(process.env.MISSION_CONTROL_ALLOWED_HOSTS),
    },
  );
  if (!decision.ok) {
    return NextResponse.json({ detail: decision.reason }, { status: decision.status });
  }

  if (request.nextUrl.pathname.startsWith("/api/local/preview/")) {
    return NextResponse.next();
  }

  const nonce = generateCspNonce();
  const csp = buildAppCsp(nonce);
  const requestHeaders = new Headers(request.headers);
  requestHeaders.set("x-nonce", nonce);
  requestHeaders.set("Content-Security-Policy", csp);

  const response = NextResponse.next({
    request: { headers: requestHeaders },
  });
  response.headers.set("Content-Security-Policy", csp);
  response.headers.set("Reporting-Endpoints", 'csp-endpoint="/api/security/csp-report"');
  return response;
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"],
};
