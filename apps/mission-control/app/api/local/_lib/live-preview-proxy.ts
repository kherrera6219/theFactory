import crypto from "node:crypto";
import http, { type IncomingMessage, type ServerResponse } from "node:http";
import net, { type Socket } from "node:net";
import type { Duplex } from "node:stream";

import { validatePreviewTargetOrigin } from "./preview-inspector-bridge";
import type { PreviewSessionKind } from "./preview-sessions";

export const LIVE_PREVIEW_BIND_HOST = "127.0.0.1" as const;
export const LIVE_PREVIEW_MAX_TTL_MS = 15 * 60 * 1000;
export const LIVE_PREVIEW_DEFAULT_TTL_MS = LIVE_PREVIEW_MAX_TTL_MS;
export const LIVE_PREVIEW_TOKEN_RE = /^[a-f0-9]{64}$/;
export const LIVE_PREVIEW_TOKEN_HEADER = "x-live-preview-token";
export const LIVE_PREVIEW_MIN_PORT = 1024;
export const LIVE_PREVIEW_MAX_PORT = 65535;
export const LIVE_PREVIEW_UPSTREAM_TIMEOUT_MS = 30_000;

const ALLOWED_UPSTREAM_HOSTS = new Set(["127.0.0.1", "::1"]);

const STRIPPED_SENSITIVE_HEADERS = new Set([
  "x-desktop-auth",
  "authorization",
  "cookie",
  "proxy-authorization",
  LIVE_PREVIEW_TOKEN_HEADER,
]);

const HOP_BY_HOP_HEADERS = new Set([
  "connection",
  "keep-alive",
  "proxy-authenticate",
  "proxy-authorization",
  "proxy-connection",
  "te",
  "trailer",
  "transfer-encoding",
  "upgrade",
]);

export type LivePreviewTeardownReason = "stopped" | "expired" | "error";

export type LivePreviewProxyOptions = {
  /** Upstream loopback host (strictly "127.0.0.1" or "::1"). Defaults to "127.0.0.1". */
  upstreamHost?: string;
  /** Upstream loopback / vsock-tunnel port (1024..=65535). */
  upstreamPort: number;
  /** Exact host origin permitted to frame the preview and open WebSockets. */
  allowedHostOrigin: string;
  /** Optional 64-char lowercase hex token; generated with CSPRNG if omitted. */
  token?: string;
  /** Session lifetime in ms (1..=15*60*1000, default 15 min). */
  ttlMs?: number;
  /** Hard Job VM teardown callback, invoked at most once on stop/expiry/error. */
  onTeardown?: (reason: LivePreviewTeardownReason) => void | Promise<void>;
};

export type LivePreviewProxyHandle = {
  readonly kind: Extract<PreviewSessionKind, "live_vm">;
  readonly token: string;
  readonly bindHost: typeof LIVE_PREVIEW_BIND_HOST;
  readonly port: number;
  readonly origin: string;
  readonly entryUrl: string;
  readonly expiresAt: number;
  readonly upstreamHost: string;
  readonly upstreamPort: number;
  isExpired(now?: number): boolean;
  isStopped(): boolean;
  stop(reason?: LivePreviewTeardownReason): Promise<void>;
};

function normalizeUpstreamHost(rawHost: string | undefined): string {
  const host = (rawHost ?? "127.0.0.1").trim().toLowerCase();
  if (!ALLOWED_UPSTREAM_HOSTS.has(host)) {
    throw new Error("Live preview upstream host must be loopback (127.0.0.1 or ::1).");
  }
  return host;
}

function validateUpstreamPort(port: number): number {
  if (
    typeof port !== "number" ||
    !Number.isInteger(port) ||
    port < LIVE_PREVIEW_MIN_PORT ||
    port > LIVE_PREVIEW_MAX_PORT
  ) {
    throw new Error(
      `Live preview upstream port must be an integer between ${LIVE_PREVIEW_MIN_PORT} and ${LIVE_PREVIEW_MAX_PORT}.`,
    );
  }
  return port;
}

function validateTtlMs(rawTtlMs: number | undefined): number {
  const ttlMs = rawTtlMs ?? LIVE_PREVIEW_DEFAULT_TTL_MS;
  if (
    typeof ttlMs !== "number" ||
    !Number.isFinite(ttlMs) ||
    ttlMs <= 0 ||
    ttlMs > LIVE_PREVIEW_MAX_TTL_MS
  ) {
    throw new Error(
      `Live preview TTL must be between 1 and ${LIVE_PREVIEW_MAX_TTL_MS} milliseconds.`,
    );
  }
  return Math.floor(ttlMs);
}

function validateOrCreateToken(rawToken: string | undefined): string {
  if (rawToken === undefined) {
    return crypto.randomBytes(32).toString("hex");
  }
  if (typeof rawToken !== "string" || !LIVE_PREVIEW_TOKEN_RE.test(rawToken)) {
    throw new Error("Live preview token must be a 64-character lowercase hex string.");
  }
  return rawToken;
}

function formatHostHeader(host: string, port: number): string {
  return host.includes(":") ? `[${host}]:${port}` : `${host}:${port}`;
}

export function timingSafeTokenEqual(candidate: string, expectedToken: string): boolean {
  const cleanCandidate = candidate.trim().toLowerCase();
  const cleanExpected = expectedToken.trim().toLowerCase();
  if (!LIVE_PREVIEW_TOKEN_RE.test(cleanCandidate) || !LIVE_PREVIEW_TOKEN_RE.test(cleanExpected)) {
    return false;
  }
  const candidateBuf = Buffer.from(cleanCandidate, "hex");
  const expectedBuf = Buffer.from(cleanExpected, "hex");
  if (candidateBuf.length !== expectedBuf.length) {
    return false;
  }
  return crypto.timingSafeEqual(candidateBuf, expectedBuf);
}

function extractRequestTokenAndPath(
  rawUrl: string,
  headers: http.IncomingHttpHeaders,
  expectedToken: string,
): { authorized: boolean; upstreamPath: string; unsafePath: boolean } {
  if (!rawUrl || rawUrl.includes("\r") || rawUrl.includes("\n") || rawUrl.includes("\0")) {
    return { authorized: false, upstreamPath: "/", unsafePath: true };
  }
  const qIdx = rawUrl.indexOf("?");
  const pathname = qIdx === -1 ? rawUrl : rawUrl.slice(0, qIdx);
  const search = qIdx === -1 ? "" : rawUrl.slice(qIdx);

  if (pathname.startsWith("/")) {
    const rest = pathname.slice(1);
    const slashIdx = rest.indexOf("/");
    const firstSegment = slashIdx === -1 ? rest : rest.slice(0, slashIdx);
    if (LIVE_PREVIEW_TOKEN_RE.test(firstSegment.toLowerCase())) {
      const strippedPath = slashIdx === -1 ? "/" : rest.slice(slashIdx) || "/";
      return {
        authorized: timingSafeTokenEqual(firstSegment, expectedToken),
        upstreamPath: `${strippedPath}${search}`,
        unsafePath: false,
      };
    }
  }

  const headerValue = headers[LIVE_PREVIEW_TOKEN_HEADER];
  const headerToken = Array.isArray(headerValue) ? headerValue[0] : headerValue;
  if (typeof headerToken === "string" && headerToken.length > 0) {
    return {
      authorized: timingSafeTokenEqual(headerToken, expectedToken),
      upstreamPath: rawUrl.startsWith("/") ? rawUrl : `/${rawUrl}`,
      unsafePath: false,
    };
  }

  return { authorized: false, upstreamPath: "/", unsafePath: false };
}

export function buildLivePreviewSecurityHeaders(
  allowedHostOrigin: string,
  proxyPort: number,
): Record<string, string> {
  const csp =
    "sandbox allow-scripts allow-forms allow-pointer-lock allow-modals; " +
    "default-src 'self' 'unsafe-inline' 'unsafe-eval' data: blob:; " +
    `connect-src 'self' ws://${LIVE_PREVIEW_BIND_HOST}:${proxyPort} wss://${LIVE_PREVIEW_BIND_HOST}:${proxyPort} data: blob:; ` +
    "object-src 'none'; " +
    `frame-ancestors ${allowedHostOrigin};`;
  return {
    "Content-Security-Policy": csp,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
  };
}

function sendJsonError(
  res: ServerResponse,
  status: number,
  message: string,
  securityHeaders: Record<string, string>,
): void {
  if (res.headersSent || res.writableEnded) {
    return;
  }
  const body = JSON.stringify({ error: message });
  res.writeHead(status, {
    ...securityHeaders,
    "Content-Type": "application/json; charset=utf-8",
    "Content-Length": String(Buffer.byteLength(body)),
  });
  res.end(body);
}

function buildSanitizedHttpHeaders(
  incoming: http.IncomingHttpHeaders,
  upstreamHost: string,
  upstreamPort: number,
): http.OutgoingHttpHeaders {
  const out: http.OutgoingHttpHeaders = {};
  for (const [rawKey, value] of Object.entries(incoming)) {
    if (value === undefined) continue;
    const key = rawKey.toLowerCase();
    if (STRIPPED_SENSITIVE_HEADERS.has(key) || HOP_BY_HOP_HEADERS.has(key) || key === "host") {
      continue;
    }
    out[key] = value;
  }
  out.host = formatHostHeader(upstreamHost, upstreamPort);
  return out;
}

function writeRawHttpError(socket: Duplex, statusCode: number, statusText: string): void {
  if (socket.destroyed) return;
  try {
    socket.write(
      `HTTP/1.1 ${statusCode} ${statusText}\r\nConnection: close\r\nContent-Length: 0\r\n\r\n`,
    );
  } catch {
    // Socket may already be closed.
  }
  socket.destroy();
}

function hasUnsafeHeaderChars(value: string): boolean {
  return value.includes("\r") || value.includes("\n") || value.includes("\0");
}

function buildRawUpgradeRequest(
  req: IncomingMessage,
  upstreamPath: string,
  upstreamHost: string,
  upstreamPort: number,
): string | null {
  if (hasUnsafeHeaderChars(upstreamPath)) {
    return null;
  }
  const lines: string[] = [`GET ${upstreamPath} HTTP/1.1`];
  lines.push(`Host: ${formatHostHeader(upstreamHost, upstreamPort)}`);
  for (const [rawKey, rawValue] of Object.entries(req.headers)) {
    if (rawValue === undefined) continue;
    const key = rawKey.toLowerCase();
    if (STRIPPED_SENSITIVE_HEADERS.has(key) || key === "host" || key === "proxy-connection") {
      continue;
    }
    if (hasUnsafeHeaderChars(rawKey)) {
      return null;
    }
    const values = Array.isArray(rawValue) ? rawValue : [rawValue];
    for (const v of values) {
      if (hasUnsafeHeaderChars(v)) {
        return null;
      }
      lines.push(`${rawKey}: ${v}`);
    }
  }
  lines.push("", "");
  return lines.join("\r\n");
}

export async function createLivePreviewProxy(
  options: LivePreviewProxyOptions,
): Promise<LivePreviewProxyHandle> {
  const upstreamHost = normalizeUpstreamHost(options.upstreamHost);
  const upstreamPort = validateUpstreamPort(options.upstreamPort);
  const allowedHostOrigin = validatePreviewTargetOrigin(options.allowedHostOrigin);
  const token = validateOrCreateToken(options.token);
  const ttlMs = validateTtlMs(options.ttlMs);
  const createdAt = Date.now();
  const expiresAt = createdAt + ttlMs;

  const clientSockets = new Set<Socket>();
  const upstreamSockets = new Set<Socket>();
  const activeUpstreamRequests = new Set<http.ClientRequest>();

  let boundPort = 0;
  let stopped = false;
  let teardownInvoked = false;
  let stopPromise: Promise<void> | null = null;
  let expiryTimer: ReturnType<typeof setTimeout> | null = null;

  const invokeTeardown = async (reason: LivePreviewTeardownReason): Promise<void> => {
    if (teardownInvoked) return;
    teardownInvoked = true;
    if (!options.onTeardown) return;
    try {
      await options.onTeardown(reason);
    } catch {
      // Teardown failures must never prevent socket/server cleanup or leak stacks.
    }
  };

  const server = http.createServer((req, res) => {
    const securityHeaders = buildLivePreviewSecurityHeaders(allowedHostOrigin, boundPort);

    if (stopped || Date.now() >= expiresAt) {
      if (!stopped) {
        void stop("expired");
      }
      sendJsonError(res, 404, "Live preview session expired.", securityHeaders);
      return;
    }

    const { authorized, upstreamPath, unsafePath } = extractRequestTokenAndPath(
      req.url ?? "/",
      req.headers,
      token,
    );
    if (unsafePath) {
      sendJsonError(res, 400, "Invalid preview request path.", securityHeaders);
      return;
    }
    if (!authorized) {
      sendJsonError(res, 403, "Invalid or missing live preview token.", securityHeaders);
      return;
    }

    const upstreamReq = http.request(
      {
        hostname: upstreamHost,
        port: upstreamPort,
        method: req.method ?? "GET",
        path: upstreamPath,
        headers: buildSanitizedHttpHeaders(req.headers, upstreamHost, upstreamPort),
      },
      (proxyRes) => {
        const resHeaders: http.OutgoingHttpHeaders = {};
        for (const [rawKey, value] of Object.entries(proxyRes.headers)) {
          if (value === undefined) continue;
          const key = rawKey.toLowerCase();
          if (
            HOP_BY_HOP_HEADERS.has(key) ||
            key === "x-frame-options" ||
            key === "content-security-policy" ||
            key === "x-content-type-options" ||
            key === "referrer-policy" ||
            key === "cache-control"
          ) {
            continue;
          }
          resHeaders[key] = value;
        }
        Object.assign(resHeaders, securityHeaders);
        res.writeHead(proxyRes.statusCode ?? 502, resHeaders);
        proxyRes.pipe(res);
      },
    );

    activeUpstreamRequests.add(upstreamReq);
    upstreamReq.once("close", () => {
      activeUpstreamRequests.delete(upstreamReq);
    });
    upstreamReq.setTimeout(LIVE_PREVIEW_UPSTREAM_TIMEOUT_MS, () => {
      upstreamReq.destroy();
    });
    upstreamReq.on("error", () => {
      if (!res.headersSent) {
        sendJsonError(res, 502, "Live preview upstream unavailable.", securityHeaders);
      } else {
        res.destroy();
      }
    });

    res.once("close", () => {
      if (!res.writableEnded) {
        upstreamReq.destroy();
      }
    });

    req.pipe(upstreamReq);
  });

  server.on("connection", (socket) => {
    clientSockets.add(socket);
    socket.once("close", () => {
      clientSockets.delete(socket);
    });
    socket.on("error", () => {
      // Ignore abrupt client disconnects.
    });
  });

  server.on("upgrade", (req, rawSocket, head) => {
    const socket = rawSocket as Socket;
    clientSockets.add(socket);
    socket.once("close", () => {
      clientSockets.delete(socket);
    });
    socket.on("error", () => {
      // Ignore abrupt upgrade disconnects.
    });

    if (stopped || Date.now() >= expiresAt) {
      if (!stopped) {
        void stop("expired");
      }
      writeRawHttpError(socket, 404, "Not Found");
      return;
    }

    const origin = req.headers.origin;
    if (typeof origin !== "string" || origin !== allowedHostOrigin) {
      writeRawHttpError(socket, 403, "Forbidden");
      return;
    }

    const { authorized, upstreamPath, unsafePath } = extractRequestTokenAndPath(
      req.url ?? "/",
      req.headers,
      token,
    );
    if (unsafePath) {
      writeRawHttpError(socket, 400, "Bad Request");
      return;
    }
    if (!authorized) {
      writeRawHttpError(socket, 403, "Forbidden");
      return;
    }

    const upgradeRequest = buildRawUpgradeRequest(req, upstreamPath, upstreamHost, upstreamPort);
    if (!upgradeRequest) {
      writeRawHttpError(socket, 400, "Bad Request");
      return;
    }

    const upstream = net.connect({ host: upstreamHost, port: upstreamPort });
    upstreamSockets.add(upstream);

    let connected = false;
    const cleanupPair = () => {
      upstreamSockets.delete(upstream);
      if (!upstream.destroyed) upstream.destroy();
      if (!socket.destroyed) socket.destroy();
    };

    upstream.once("connect", () => {
      if (stopped || Date.now() >= expiresAt) {
        cleanupPair();
        return;
      }
      connected = true;
      upstream.write(upgradeRequest);
      if (head && head.length > 0) {
        upstream.write(head);
      }
      upstream.pipe(socket);
      socket.pipe(upstream);
    });

    upstream.on("error", () => {
      upstreamSockets.delete(upstream);
      if (!connected) {
        writeRawHttpError(socket, 502, "Bad Gateway");
      } else if (!socket.destroyed) {
        socket.destroy();
      }
    });

    upstream.once("close", () => {
      upstreamSockets.delete(upstream);
      if (!socket.destroyed) socket.destroy();
    });

    socket.once("close", () => {
      if (!upstream.destroyed) upstream.destroy();
    });
  });

  const stop = (reason: LivePreviewTeardownReason = "stopped"): Promise<void> => {
    if (stopPromise) return stopPromise;
    stopped = true;
    if (expiryTimer) {
      clearTimeout(expiryTimer);
      expiryTimer = null;
    }
    stopPromise = (async () => {
      for (const req of activeUpstreamRequests) {
        req.destroy();
      }
      activeUpstreamRequests.clear();

      for (const sock of upstreamSockets) {
        sock.destroy();
      }
      upstreamSockets.clear();

      for (const sock of clientSockets) {
        sock.destroy();
      }
      clientSockets.clear();

      await new Promise<void>((resolve) => {
        if (!server.listening) {
          resolve();
          return;
        }
        if (typeof server.closeAllConnections === "function") {
          server.closeAllConnections();
        }
        server.close(() => resolve());
      });

      await invokeTeardown(reason);
    })();
    return stopPromise;
  };

  await new Promise<void>((resolve, reject) => {
    const onListenError = (err: Error) => {
      server.removeListener("listening", onListening);
      reject(err);
    };
    const onListening = () => {
      server.removeListener("error", onListenError);
      resolve();
    };
    server.once("error", onListenError);
    server.once("listening", onListening);
    server.listen(0, LIVE_PREVIEW_BIND_HOST);
  }).catch(async (err) => {
    stopped = true;
    await invokeTeardown("error");
    throw err;
  });

  const address = server.address();
  if (!address || typeof address !== "object" || address.address !== LIVE_PREVIEW_BIND_HOST) {
    await stop("error");
    throw new Error("Live preview proxy failed to bind strictly to 127.0.0.1.");
  }
  boundPort = address.port;

  server.on("error", () => {
    void stop("error");
  });

  expiryTimer = setTimeout(() => {
    void stop("expired");
  }, ttlMs);
  expiryTimer.unref?.();

  const origin = `http://${LIVE_PREVIEW_BIND_HOST}:${boundPort}`;
  const entryUrl = `${origin}/${token}/`;

  return {
    kind: "live_vm",
    token,
    bindHost: LIVE_PREVIEW_BIND_HOST,
    port: boundPort,
    origin,
    entryUrl,
    expiresAt,
    upstreamHost,
    upstreamPort,
    isExpired: (now = Date.now()) => stopped || now >= expiresAt,
    isStopped: () => stopped,
    stop,
  };
}
