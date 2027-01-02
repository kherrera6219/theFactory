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
export const LIVE_PREVIEW_MAX_BODY_BYTES = 16 * 1024 * 1024;
const MAX_UPGRADE_RESPONSE_HEADER_BYTES = 16 * 1024;

const ALLOWED_UPSTREAM_HOSTS = new Set(["127.0.0.1", "::1"]);

const STRIPPED_SENSITIVE_HEADERS = new Set([
  "x-desktop-auth",
  "authorization",
  "cookie",
  "proxy-authorization",
  LIVE_PREVIEW_TOKEN_HEADER,
]);

const STRIPPED_RESPONSE_HEADERS = new Set([
  "x-frame-options",
  "content-security-policy",
  "content-security-policy-report-only",
  "x-content-type-options",
  "referrer-policy",
  "cache-control",
  "set-cookie",
  "clear-site-data",
]);

const STRIPPED_UPGRADE_RESPONSE_HEADERS = new Set([
  "set-cookie",
  "clear-site-data",
  "content-security-policy-report-only",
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
  /** Upstream loopback host (strictly "127.0.0.1", "::1", or "[::1]"). Defaults to "127.0.0.1". */
  upstreamHost?: string;
  /** Upstream loopback / vsock-tunnel port (1024..=65535). */
  upstreamPort: number;
  /** Exact host origin permitted to frame the preview and open WebSockets. */
  allowedHostOrigin: string;
  /** Optional 64-char lowercase hex token; generated with CSPRNG if omitted. */
  token?: string;
  /** Session lifetime in ms (1..=15*60*1000, default 15 min). */
  ttlMs?: number;
  /** Maximum HTTP request/response body size in bytes (default 16 MiB). */
  maxBodyBytes?: number;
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
  let host = (rawHost ?? "127.0.0.1").trim().toLowerCase();
  if (host.startsWith("[") && host.endsWith("]")) {
    host = host.slice(1, -1);
  }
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

function validateMaxBodyBytes(rawMaxBytes: number | undefined): number {
  const maxBodyBytes = rawMaxBytes ?? LIVE_PREVIEW_MAX_BODY_BYTES;
  if (
    typeof maxBodyBytes !== "number" ||
    !Number.isSafeInteger(maxBodyBytes) ||
    maxBodyBytes <= 0
  ) {
    throw new Error("Live preview maxBodyBytes must be a positive safe integer.");
  }
  return maxBodyBytes;
}

function formatHostHeader(host: string, port: number): string {
  return host.includes(":") ? `[${host}]:${port}` : `${host}:${port}`;
}

export function timingSafeTokenEqual(candidate: string, expectedToken: string): boolean {
  const cleanCandidate = candidate.trim();
  const cleanExpected = expectedToken.trim();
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

function hasUnsafePathChars(value: string): boolean {
  for (let i = 0; i < value.length; i += 1) {
    const code = value.charCodeAt(i);
    if (code <= 0x20 || code === 0x7f || code === 0x5c) {
      return true;
    }
  }
  return false;
}

function hasDotSegment(pathname: string): boolean {
  const segments = pathname.split("/");
  for (const seg of segments) {
    if (!seg) continue;
    if (seg === ".." || seg.toLowerCase() === "%2e%2e") {
      return true;
    }
    if (seg.includes("%")) {
      try {
        const decoded = decodeURIComponent(seg);
        if (
          decoded === ".." ||
          decoded.toLowerCase() === "%2e%2e" ||
          decoded.includes("/") ||
          decoded.includes("\\") ||
          decoded.includes("\0")
        ) {
          return true;
        }
        if (decoded.includes("%")) {
          const twice = decodeURIComponent(decoded);
          if (twice === ".." || twice.includes("/") || twice.includes("\\") || twice.includes("\0")) {
            return true;
          }
        }
      } catch {
        return true;
      }
    }
  }
  return false;
}

function collectConnectionTokens(headers: http.IncomingHttpHeaders): Set<string> {
  const tokens = new Set<string>();
  const raw = headers.connection;
  if (!raw) return tokens;
  const values = Array.isArray(raw) ? raw : [raw];
  for (const val of values) {
    for (const part of val.split(",")) {
      const token = part.trim().toLowerCase();
      if (token) tokens.add(token);
    }
  }
  return tokens;
}

function extractRequestTokenAndPath(
  rawUrl: string,
  headers: http.IncomingHttpHeaders,
  expectedToken: string,
): { authorized: boolean; upstreamPath: string; unsafePath: boolean } {
  if (!rawUrl || hasUnsafePathChars(rawUrl)) {
    return { authorized: false, upstreamPath: "/", unsafePath: true };
  }
  const qIdx = rawUrl.indexOf("?");
  const pathname = qIdx === -1 ? rawUrl : rawUrl.slice(0, qIdx);
  const search = qIdx === -1 ? "" : rawUrl.slice(qIdx);

  if (pathname.startsWith("//")) {
    return { authorized: false, upstreamPath: "/", unsafePath: true };
  }

  if (pathname.startsWith("/")) {
    const rest = pathname.slice(1);
    const slashIdx = rest.indexOf("/");
    const firstSegment = slashIdx === -1 ? rest : rest.slice(0, slashIdx);
    if (LIVE_PREVIEW_TOKEN_RE.test(firstSegment)) {
      const strippedPath = slashIdx === -1 ? "/" : rest.slice(slashIdx) || "/";
      if (strippedPath.startsWith("//") || hasDotSegment(strippedPath)) {
        return { authorized: false, upstreamPath: "/", unsafePath: true };
      }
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
    if (!rawUrl.startsWith("/") || rawUrl.startsWith("//") || hasDotSegment(pathname)) {
      return { authorized: false, upstreamPath: "/", unsafePath: true };
    }
    return {
      authorized: timingSafeTokenEqual(headerToken, expectedToken),
      upstreamPath: rawUrl,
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
  closeConnection = false,
): void {
  if (res.headersSent || res.writableEnded) {
    return;
  }
  const body = JSON.stringify({ error: message });
  res.writeHead(status, {
    ...securityHeaders,
    ...(closeConnection ? { Connection: "close" } : {}),
    "Content-Type": "application/json; charset=utf-8",
    "Content-Length": String(Buffer.byteLength(body)),
  });
  res.end(body);
}

function parseContentLength(raw: string | string[] | undefined): number | null {
  if (raw === undefined) return null;
  const val = Array.isArray(raw) ? raw[0] : raw;
  if (typeof val !== "string" || !/^\d+$/.test(val.trim())) return null;
  const parsed = Number(val.trim());
  return Number.isSafeInteger(parsed) ? parsed : null;
}

function buildSanitizedHttpHeaders(
  incoming: http.IncomingHttpHeaders,
  upstreamHost: string,
  upstreamPort: number,
): http.OutgoingHttpHeaders {
  const dynamicHopByHop = collectConnectionTokens(incoming);
  const out: http.OutgoingHttpHeaders = {};
  for (const [rawKey, value] of Object.entries(incoming)) {
    if (value === undefined) continue;
    const key = rawKey.toLowerCase();
    if (
      STRIPPED_SENSITIVE_HEADERS.has(key) ||
      HOP_BY_HOP_HEADERS.has(key) ||
      dynamicHopByHop.has(key) ||
      key === "host"
    ) {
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
  const dynamicHopByHop = collectConnectionTokens(req.headers);
  const lines: string[] = [
    `GET ${upstreamPath} HTTP/1.1`,
    `Host: ${formatHostHeader(upstreamHost, upstreamPort)}`,
    "Connection: Upgrade",
    "Upgrade: websocket",
  ];
  for (const [rawKey, rawValue] of Object.entries(req.headers)) {
    if (rawValue === undefined) continue;
    const key = rawKey.toLowerCase();
    if (
      STRIPPED_SENSITIVE_HEADERS.has(key) ||
      HOP_BY_HOP_HEADERS.has(key) ||
      dynamicHopByHop.has(key) ||
      key === "host" ||
      key === "content-length" ||
      key === "transfer-encoding"
    ) {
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

function sanitizeUpgradeResponseHeaders(headerBlock: string): string {
  const lines = headerBlock.split("\r\n");
  if (lines.length === 0) return "";
  const sanitized: string[] = [lines[0]!];
  for (let i = 1; i < lines.length; i += 1) {
    const line = lines[i]!;
    const colonIdx = line.indexOf(":");
    if (colonIdx === -1) continue;
    const key = line.slice(0, colonIdx).trim().toLowerCase();
    if (STRIPPED_UPGRADE_RESPONSE_HEADERS.has(key)) {
      continue;
    }
    sanitized.push(line);
  }
  return `${sanitized.join("\r\n")}\r\n\r\n`;
}

export async function createLivePreviewProxy(
  options: LivePreviewProxyOptions,
): Promise<LivePreviewProxyHandle> {
  const upstreamHost = normalizeUpstreamHost(options.upstreamHost);
  const upstreamPort = validateUpstreamPort(options.upstreamPort);
  const allowedHostOrigin = validatePreviewTargetOrigin(options.allowedHostOrigin);
  const token = validateOrCreateToken(options.token);
  const ttlMs = validateTtlMs(options.ttlMs);
  const maxBodyBytes = validateMaxBodyBytes(options.maxBodyBytes);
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

    const reqContentLength = parseContentLength(req.headers["content-length"]);
    if (reqContentLength !== null && reqContentLength > maxBodyBytes) {
      sendJsonError(res, 413, "Live preview request body too large.", securityHeaders, true);
      return;
    }

    let upstreamTimedOut = false;
    let resRejectedForSize = false;
    const upstreamReq = http.request(
      {
        hostname: upstreamHost,
        port: upstreamPort,
        method: req.method ?? "GET",
        path: upstreamPath,
        headers: buildSanitizedHttpHeaders(req.headers, upstreamHost, upstreamPort),
      },
      (proxyRes) => {
        const resContentLength = parseContentLength(proxyRes.headers["content-length"]);
        if (resContentLength !== null && resContentLength > maxBodyBytes) {
          resRejectedForSize = true;
          sendJsonError(res, 502, "Live preview response body too large.", securityHeaders);
          proxyRes.destroy();
          upstreamReq.destroy();
          return;
        }

        const dynamicResHopByHop = collectConnectionTokens(proxyRes.headers);
        const resHeaders: http.OutgoingHttpHeaders = {};
        for (const [rawKey, value] of Object.entries(proxyRes.headers)) {
          if (value === undefined) continue;
          const key = rawKey.toLowerCase();
          if (
            HOP_BY_HOP_HEADERS.has(key) ||
            dynamicResHopByHop.has(key) ||
            STRIPPED_RESPONSE_HEADERS.has(key)
          ) {
            continue;
          }
          resHeaders[key] = value;
        }
        Object.assign(resHeaders, securityHeaders);
        res.writeHead(proxyRes.statusCode ?? 502, resHeaders);

        let resBytes = 0;
        let resAborted = false;
        proxyRes.on("error", () => {
          if (resRejectedForSize || res.writableEnded) return;
          if (!res.headersSent) {
            sendJsonError(res, 502, "Live preview upstream unavailable.", securityHeaders);
          } else {
            res.destroy();
          }
        });
        proxyRes.on("data", (chunk: Buffer) => {
          if (resAborted || res.destroyed || res.writableEnded) return;
          resBytes += chunk.length;
          if (resBytes > maxBodyBytes) {
            resAborted = true;
            proxyRes.destroy();
            res.destroy();
            return;
          }
          if (!res.write(chunk)) {
            proxyRes.pause();
            res.once("drain", () => {
              if (!resAborted && !proxyRes.destroyed) proxyRes.resume();
            });
          }
        });
        proxyRes.on("end", () => {
          if (!resAborted && !res.writableEnded) {
            res.end();
          }
        });
      },
    );

    activeUpstreamRequests.add(upstreamReq);
    upstreamReq.once("close", () => {
      activeUpstreamRequests.delete(upstreamReq);
    });
    upstreamReq.setTimeout(LIVE_PREVIEW_UPSTREAM_TIMEOUT_MS, () => {
      upstreamTimedOut = true;
      upstreamReq.destroy();
    });
    upstreamReq.on("error", () => {
      if (resRejectedForSize || res.writableEnded) return;
      if (!res.headersSent) {
        if (upstreamTimedOut) {
          sendJsonError(res, 504, "Live preview upstream timed out.", securityHeaders);
        } else {
          sendJsonError(res, 502, "Live preview upstream unavailable.", securityHeaders);
        }
      } else {
        res.destroy();
      }
    });

    req.on("error", () => {
      upstreamReq.destroy();
      if (!res.headersSent) {
        res.destroy();
      }
    });

    res.once("close", () => {
      if (!res.writableEnded) {
        upstreamReq.destroy();
      }
    });

    let reqBytes = 0;
    let reqAborted = false;
    req.on("data", (chunk: Buffer) => {
      if (reqAborted || upstreamReq.destroyed) return;
      reqBytes += chunk.length;
      if (reqBytes > maxBodyBytes) {
        reqAborted = true;
        upstreamReq.destroy();
        if (!res.headersSent) {
          sendJsonError(res, 413, "Live preview request body too large.", securityHeaders, true);
        } else {
          res.destroy();
        }
        req.destroy();
        return;
      }
      if (!upstreamReq.write(chunk)) {
        req.pause();
        upstreamReq.once("drain", () => {
          if (!reqAborted && !req.destroyed) req.resume();
        });
      }
    });
    req.on("end", () => {
      if (!reqAborted && !upstreamReq.destroyed) {
        upstreamReq.end();
      }
    });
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

    const upgradeHeader = req.headers.upgrade;
    const connectionTokens = collectConnectionTokens(req.headers);
    if (
      typeof upgradeHeader !== "string" ||
      upgradeHeader.toLowerCase() !== "websocket" ||
      !connectionTokens.has("upgrade")
    ) {
      writeRawHttpError(socket, 400, "Bad Request");
      return;
    }

    if (
      req.headers["content-length"] !== undefined ||
      req.headers["transfer-encoding"] !== undefined
    ) {
      writeRawHttpError(socket, 400, "Bad Request");
      return;
    }

    // Trust model for sandboxed preview WebSockets:
    // Sandboxed iframes (CSP `sandbox allow-scripts ...` without `allow-same-origin`)
    // always emit an opaque `Origin: null`. We accept `origin === "null"` strictly
    // when paired with the valid 256-bit session token verified below (which serves as
    // the capability bearer). Any foreign explicit origin (e.g. `https://evil.example`)
    // or missing Origin header is always rejected with 403.
    const proxyOrigin = `http://${LIVE_PREVIEW_BIND_HOST}:${boundPort}`;
    const origin = req.headers.origin;
    if (
      typeof origin !== "string" ||
      (origin !== allowedHostOrigin && origin !== proxyOrigin && origin !== "null")
    ) {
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
    let handshakeComplete = false;
    let responseHeaderChunks: Buffer[] = [];
    let responseHeaderBytes = 0;

    const cleanupPair = () => {
      upstreamSockets.delete(upstream);
      if (!upstream.destroyed) upstream.destroy();
      if (!socket.destroyed) socket.destroy();
    };

    const onHandshakeData = (chunk: Buffer) => {
      if (handshakeComplete) return;
      responseHeaderChunks.push(chunk);
      responseHeaderBytes += chunk.length;

      const combined =
        responseHeaderChunks.length === 1
          ? responseHeaderChunks[0]!
          : Buffer.concat(responseHeaderChunks);
      const headerEnd = combined.indexOf("\r\n\r\n");
      if (
        headerEnd > MAX_UPGRADE_RESPONSE_HEADER_BYTES ||
        (headerEnd === -1 && responseHeaderBytes > MAX_UPGRADE_RESPONSE_HEADER_BYTES)
      ) {
        upstream.removeListener("data", onHandshakeData);
        responseHeaderChunks = [];
        upstreamSockets.delete(upstream);
        upstream.destroy();
        writeRawHttpError(socket, 502, "Bad Gateway");
        return;
      }
      if (headerEnd === -1) {
        return;
      }

      upstream.removeListener("data", onHandshakeData);
      responseHeaderChunks = [];

      const headerBlock = combined.subarray(0, headerEnd).toString("latin1");
      const firstCrLf = headerBlock.indexOf("\r\n");
      const statusLine = firstCrLf === -1 ? headerBlock : headerBlock.slice(0, firstCrLf);

      if (!/^HTTP\/1\.[01] 101(?:\s|$)/i.test(statusLine)) {
        upstreamSockets.delete(upstream);
        upstream.destroy();
        writeRawHttpError(socket, 502, "Bad Gateway");
        return;
      }

      if (stopped || Date.now() >= expiresAt || socket.destroyed) {
        cleanupPair();
        return;
      }

      handshakeComplete = true;
      const sanitizedHeaders = sanitizeUpgradeResponseHeaders(headerBlock);
      socket.write(sanitizedHeaders, "latin1");
      const excess = combined.subarray(headerEnd + 4);
      if (excess.length > 0 && !socket.destroyed) {
        socket.write(excess);
      }
      if (head && head.length > 0 && !upstream.destroyed) {
        upstream.write(head);
      }
      upstream.pipe(socket);
      socket.pipe(upstream);
    };

    upstream.setTimeout(LIVE_PREVIEW_UPSTREAM_TIMEOUT_MS, () => {
      upstreamSockets.delete(upstream);
      upstream.destroy();
      if (!handshakeComplete) {
        writeRawHttpError(socket, 504, "Gateway Timeout");
      } else if (!socket.destroyed) {
        socket.destroy();
      }
    });

    upstream.once("connect", () => {
      if (stopped || Date.now() >= expiresAt) {
        cleanupPair();
        return;
      }
      connected = true;
      upstream.on("data", onHandshakeData);
      upstream.write(upgradeRequest);
    });

    upstream.on("error", () => {
      upstreamSockets.delete(upstream);
      if (!connected || !handshakeComplete) {
        writeRawHttpError(socket, 502, "Bad Gateway");
      } else if (!socket.destroyed) {
        socket.destroy();
      }
    });

    upstream.once("close", () => {
      upstreamSockets.delete(upstream);
      if (!handshakeComplete && !socket.destroyed) {
        writeRawHttpError(socket, 502, "Bad Gateway");
      } else if (!socket.destroyed) {
        socket.destroy();
      }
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
