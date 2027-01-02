// @vitest-environment node
import crypto from "node:crypto";
import http from "node:http";
import net from "node:net";

import { afterEach, describe, expect, it, vi } from "vitest";

import {
  createLivePreviewProxy,
  LIVE_PREVIEW_BIND_HOST,
  LIVE_PREVIEW_MAX_TTL_MS,
  LIVE_PREVIEW_TOKEN_HEADER,
  timingSafeTokenEqual,
  type LivePreviewProxyHandle,
} from "./live-preview-proxy";

const ALLOWED_ORIGIN = "http://127.0.0.1:3100";

type RawHttpResponse = {
  statusCode: number;
  headers: http.IncomingHttpHeaders;
  body: string;
};

function sendRawHttpRequest(opts: {
  port: number;
  path: string;
  method?: string;
  headers?: Record<string, string>;
  body?: string;
}): Promise<RawHttpResponse> {
  return new Promise((resolve, reject) => {
    const req = http.request(
      {
        hostname: LIVE_PREVIEW_BIND_HOST,
        port: opts.port,
        path: opts.path,
        method: opts.method ?? "GET",
        headers: opts.headers,
      },
      (res) => {
        const chunks: Buffer[] = [];
        res.on("data", (chunk: Buffer) => chunks.push(chunk));
        res.on("end", () => {
          resolve({
            statusCode: res.statusCode ?? 0,
            headers: res.headers,
            body: Buffer.concat(chunks).toString("utf8"),
          });
        });
      },
    );
    req.on("error", reject);
    if (opts.body !== undefined) {
      req.write(opts.body);
    }
    req.end();
  });
}

function sendRawUpgrade(opts: {
  port: number;
  path: string;
  headers?: Record<string, string>;
}): Promise<{ statusLine: string; socket: net.Socket; initialData: string }> {
  return new Promise((resolve, reject) => {
    const socket = net.connect({ host: LIVE_PREVIEW_BIND_HOST, port: opts.port });
    let buffer = "";
    let settled = false;

    const cleanup = () => {
      socket.removeListener("data", onData);
      socket.removeListener("error", onError);
    };

    const onError = (err: Error) => {
      if (!settled) {
        settled = true;
        cleanup();
        reject(err);
      }
    };

    const onData = (chunk: Buffer) => {
      buffer += chunk.toString("utf8");
      const headerEnd = buffer.indexOf("\r\n\r\n");
      if (headerEnd !== -1 && !settled) {
        settled = true;
        cleanup();
        const headerPart = buffer.slice(0, headerEnd);
        const statusLine = headerPart.split("\r\n")[0] ?? "";
        const initialData = buffer.slice(headerEnd + 4);
        resolve({ statusLine, socket, initialData });
      }
    };

    socket.on("error", onError);
    socket.on("data", onData);
    socket.once("connect", () => {
      const wsKey = crypto.randomBytes(16).toString("base64");
      const headerLines = [
        `GET ${opts.path} HTTP/1.1`,
        `Host: ${LIVE_PREVIEW_BIND_HOST}:${opts.port}`,
        "Connection: Upgrade",
        "Upgrade: websocket",
        "Sec-WebSocket-Version: 13",
        `Sec-WebSocket-Key: ${wsKey}`,
      ];
      for (const [k, v] of Object.entries(opts.headers ?? {})) {
        headerLines.push(`${k}: ${v}`);
      }
      headerLines.push("", "");
      socket.write(headerLines.join("\r\n"));
    });
  });
}

function startUpstreamServer(
  onRequest?: (req: http.IncomingMessage, res: http.ServerResponse) => void,
): Promise<{
  port: number;
  server: http.Server;
  lastHeaders: () => http.IncomingHttpHeaders | null;
  lastUrl: () => string | null;
  lastUpgradeHeaders: () => http.IncomingHttpHeaders | null;
  lastUpgradeUrl: () => string | null;
  close: () => Promise<void>;
}> {
  let recordedHeaders: http.IncomingHttpHeaders | null = null;
  let recordedUrl: string | null = null;
  let recordedUpgradeHeaders: http.IncomingHttpHeaders | null = null;
  let recordedUpgradeUrl: string | null = null;
  const openSockets = new Set<net.Socket>();

  const server = http.createServer((req, res) => {
    recordedHeaders = { ...req.headers };
    recordedUrl = req.url ?? null;
    if (onRequest) {
      onRequest(req, res);
      return;
    }
    res.writeHead(200, {
      "Content-Type": "text/plain; charset=utf-8",
      "X-Frame-Options": "ALLOWALL",
    });
    res.end(`ok:${req.url}`);
  });

  server.on("connection", (sock) => {
    openSockets.add(sock);
    sock.once("close", () => openSockets.delete(sock));
  });

  server.on("upgrade", (req, socket) => {
    recordedUpgradeHeaders = { ...req.headers };
    recordedUpgradeUrl = req.url ?? null;
    const sock = socket as net.Socket;
    openSockets.add(sock);
    sock.once("close", () => openSockets.delete(sock));
    sock.write(
      "HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\n" +
        "Connection: Upgrade\r\n\r\n",
    );
    sock.on("data", (chunk: Buffer) => {
      sock.write(`echo:${chunk.toString("utf8")}`);
    });
  });

  return new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const addr = server.address();
      if (!addr || typeof addr !== "object") {
        reject(new Error("Upstream failed to bind"));
        return;
      }
      resolve({
        port: addr.port,
        server,
        lastHeaders: () => recordedHeaders,
        lastUrl: () => recordedUrl,
        lastUpgradeHeaders: () => recordedUpgradeHeaders,
        lastUpgradeUrl: () => recordedUpgradeUrl,
        close: async () => {
          for (const sock of openSockets) sock.destroy();
          openSockets.clear();
          await new Promise<void>((res) => {
            server.closeAllConnections?.();
            server.close(() => res());
          });
        },
      });
    });
  });
}

describe("live-preview-proxy (loopback-only Job VM preview)", () => {
  const handlesToClose: LivePreviewProxyHandle[] = [];
  const upstreamsToClose: Array<{ close: () => Promise<void> }> = [];

  afterEach(async () => {
    while (handlesToClose.length > 0) {
      await handlesToClose.pop()!.stop();
    }
    while (upstreamsToClose.length > 0) {
      await upstreamsToClose.pop()!.close();
    }
  });

  it("rejects non-loopback upstream hosts, out-of-range ports, bad TTL, bad origins, and bad tokens", async () => {
    for (const host of ["0.0.0.0", "localhost", "192.168.1.5", "169.254.169.254", "example.com"]) {
      await expect(
        createLivePreviewProxy({
          upstreamHost: host,
          upstreamPort: 4100,
          allowedHostOrigin: ALLOWED_ORIGIN,
        }),
      ).rejects.toThrow(/loopback/i);
    }

    for (const port of [0, 80, 1023, 65536, 4100.5]) {
      await expect(
        createLivePreviewProxy({
          upstreamPort: port,
          allowedHostOrigin: ALLOWED_ORIGIN,
        }),
      ).rejects.toThrow(/port/i);
    }

    for (const ttlMs of [0, -100, LIVE_PREVIEW_MAX_TTL_MS + 1]) {
      await expect(
        createLivePreviewProxy({
          upstreamPort: 4100,
          allowedHostOrigin: ALLOWED_ORIGIN,
          ttlMs,
        }),
      ).rejects.toThrow(/TTL/i);
    }

    await expect(
      createLivePreviewProxy({
        upstreamPort: 4100,
        allowedHostOrigin: "*",
      }),
    ).rejects.toThrow(/origin/i);

    await expect(
      createLivePreviewProxy({
        upstreamPort: 4100,
        allowedHostOrigin: ALLOWED_ORIGIN,
        token: "too-short",
      }),
    ).rejects.toThrow(/token/i);

    expect(timingSafeTokenEqual("a".repeat(64), "a".repeat(64))).toBe(true);
    expect(timingSafeTokenEqual("a".repeat(64), "b".repeat(64))).toBe(false);
    expect(timingSafeTokenEqual("short", "a".repeat(64))).toBe(false);
  });

  it("binds strictly to 127.0.0.1, validates token with timing-safe compare, strips sensitive headers, and injects strict CSP", async () => {
    const upstream = await startUpstreamServer();
    upstreamsToClose.push(upstream);

    const proxy = await createLivePreviewProxy({
      upstreamPort: upstream.port,
      allowedHostOrigin: ALLOWED_ORIGIN,
    });
    handlesToClose.push(proxy);

    expect(proxy.kind).toBe("live_vm");
    expect(proxy.bindHost).toBe("127.0.0.1");
    expect(proxy.origin).toBe(`http://127.0.0.1:${proxy.port}`);
    expect(proxy.token).toMatch(/^[a-f0-9]{64}$/);
    expect(proxy.entryUrl).toBe(`http://127.0.0.1:${proxy.port}/${proxy.token}/`);

    // Missing token -> 403 with strict security headers
    const missingRes = await sendRawHttpRequest({ port: proxy.port, path: "/hello" });
    expect(missingRes.statusCode).toBe(403);
    expect(missingRes.headers["x-content-type-options"]).toBe("nosniff");
    expect(missingRes.headers["referrer-policy"]).toBe("no-referrer");
    expect(missingRes.headers["cache-control"]).toBe("no-store");
    expect(missingRes.headers["content-security-policy"]).toContain(
      `frame-ancestors ${ALLOWED_ORIGIN};`,
    );

    // Invalid 64-hex token in path -> 403
    const wrongToken = "f".repeat(64) === proxy.token ? "e".repeat(64) : "f".repeat(64);
    const badPathRes = await sendRawHttpRequest({
      port: proxy.port,
      path: `/${wrongToken}/hello`,
    });
    expect(badPathRes.statusCode).toBe(403);

    // Valid path-prefix token strips token prefix, forwards request, strips sensitive headers, enforces CSP
    const okRes = await sendRawHttpRequest({
      port: proxy.port,
      path: `/${proxy.token}/app/data?foo=1`,
      headers: {
        "X-Desktop-Auth": "secret-desktop-cred",
        Authorization: "Bearer super-secret",
        Cookie: "session=top-secret",
        "X-Custom-App": "allowed-value",
      },
    });
    expect(okRes.statusCode).toBe(200);
    expect(okRes.body).toBe("ok:/app/data?foo=1");
    expect(upstream.lastUrl()).toBe("/app/data?foo=1");

    const seen = upstream.lastHeaders() ?? {};
    expect(seen["x-desktop-auth"]).toBeUndefined();
    expect(seen.authorization).toBeUndefined();
    expect(seen.cookie).toBeUndefined();
    expect(seen["x-custom-app"]).toBe("allowed-value");
    expect(seen.host).toBe(`127.0.0.1:${upstream.port}`);

    const csp = String(okRes.headers["content-security-policy"] ?? "");
    expect(csp).toContain(`frame-ancestors ${ALLOWED_ORIGIN};`);
    expect(csp).toContain("sandbox allow-scripts allow-forms allow-pointer-lock allow-modals;");
    expect(csp).not.toContain("allow-same-origin");
    expect(okRes.headers["x-frame-options"]).toBeUndefined();
    expect(okRes.headers["x-content-type-options"]).toBe("nosniff");
    expect(okRes.headers["referrer-policy"]).toBe("no-referrer");
    expect(okRes.headers["cache-control"]).toBe("no-store");

    // Valid token header also works and header itself is stripped before upstream
    const hdrRes = await sendRawHttpRequest({
      port: proxy.port,
      path: "/via-header",
      headers: { [LIVE_PREVIEW_TOKEN_HEADER]: proxy.token },
    });
    expect(hdrRes.statusCode).toBe(200);
    expect(hdrRes.body).toBe("ok:/via-header");
    expect(upstream.lastHeaders()?.[LIVE_PREVIEW_TOKEN_HEADER]).toBeUndefined();
  });

  it("guards WebSocket upgrades by exact Origin and valid token, and strips sensitive headers", async () => {
    const upstream = await startUpstreamServer();
    upstreamsToClose.push(upstream);

    const proxy = await createLivePreviewProxy({
      upstreamPort: upstream.port,
      allowedHostOrigin: ALLOWED_ORIGIN,
    });
    handlesToClose.push(proxy);

    // Reject missing Origin
    const noOrigin = await sendRawUpgrade({
      port: proxy.port,
      path: `/${proxy.token}/ws`,
    });
    expect(noOrigin.statusLine).toContain("403");
    noOrigin.socket.destroy();

    // Reject mismatched Origin
    const badOrigin = await sendRawUpgrade({
      port: proxy.port,
      path: `/${proxy.token}/ws`,
      headers: { Origin: "https://evil.example" },
    });
    expect(badOrigin.statusLine).toContain("403");
    badOrigin.socket.destroy();

    // Reject invalid token even with valid Origin
    const wrongToken = "0".repeat(64) === proxy.token ? "1".repeat(64) : "0".repeat(64);
    const badToken = await sendRawUpgrade({
      port: proxy.port,
      path: `/${wrongToken}/ws`,
      headers: { Origin: ALLOWED_ORIGIN },
    });
    expect(badToken.statusLine).toContain("403");
    badToken.socket.destroy();

    // Accept exact Origin + valid token and pipe bidirectionally with sensitive headers stripped
    const ok = await sendRawUpgrade({
      port: proxy.port,
      path: `/${proxy.token}/ws/chat`,
      headers: {
        Origin: ALLOWED_ORIGIN,
        "X-Desktop-Auth": "secret-desktop-cred",
        Authorization: "Bearer super-secret",
        Cookie: "sid=secret",
      },
    });
    expect(ok.statusLine).toContain("101");
    expect(upstream.lastUpgradeUrl()).toBe("/ws/chat");
    const upgradeHeaders = upstream.lastUpgradeHeaders() ?? {};
    expect(upgradeHeaders["x-desktop-auth"]).toBeUndefined();
    expect(upgradeHeaders.authorization).toBeUndefined();
    expect(upgradeHeaders.cookie).toBeUndefined();
    expect(upgradeHeaders.origin).toBe(ALLOWED_ORIGIN);

    const echoed = await new Promise<string>((resolve, reject) => {
      ok.socket.once("data", (chunk: Buffer) => resolve(chunk.toString("utf8")));
      ok.socket.once("error", reject);
      ok.socket.write("ping");
    });
    expect(echoed).toBe("echo:ping");
    ok.socket.destroy();
  });

  it("invokes onTeardown idempotently on stop and returns 502 without leaking details when upstream is down", async () => {
    const upstream = await startUpstreamServer();
    const upstreamPort = upstream.port;
    await upstream.close();

    const onTeardown = vi.fn();
    const proxy = await createLivePreviewProxy({
      upstreamPort,
      allowedHostOrigin: ALLOWED_ORIGIN,
      onTeardown,
    });
    handlesToClose.push(proxy);

    const errRes = await sendRawHttpRequest({
      port: proxy.port,
      path: `/${proxy.token}/`,
    });
    expect(errRes.statusCode).toBe(502);
    expect(errRes.body).toBe(JSON.stringify({ error: "Live preview upstream unavailable." }));
    expect(errRes.body).not.toContain("ECONNREFUSED");
    expect(errRes.body).not.toContain("at ");

    await Promise.all([proxy.stop(), proxy.stop(), proxy.stop("expired")]);
    expect(proxy.isStopped()).toBe(true);
    expect(proxy.isExpired()).toBe(true);
    expect(onTeardown).toHaveBeenCalledTimes(1);
    expect(onTeardown).toHaveBeenCalledWith("stopped");
  });

  it("enforces TTL expiry, tears down active sockets, and fires onTeardown exactly once", async () => {
    const upstream = await startUpstreamServer();
    upstreamsToClose.push(upstream);

    let teardownResolve!: (reason: string) => void;
    const teardownDone = new Promise<string>((resolve) => {
      teardownResolve = resolve;
    });
    const onTeardown = vi.fn((reason: string) => {
      teardownResolve(reason);
    });

    const proxy = await createLivePreviewProxy({
      upstreamPort: upstream.port,
      allowedHostOrigin: ALLOWED_ORIGIN,
      ttlMs: 120,
      onTeardown,
    });
    handlesToClose.push(proxy);

    const ws = await sendRawUpgrade({
      port: proxy.port,
      path: `/${proxy.token}/ws`,
      headers: { Origin: ALLOWED_ORIGIN },
    });
    expect(ws.statusLine).toContain("101");

    const socketClosed = new Promise<void>((resolve) => {
      ws.socket.once("close", () => resolve());
    });

    const reason = await teardownDone;
    await socketClosed;

    expect(reason).toBe("expired");
    expect(proxy.isExpired()).toBe(true);
    expect(proxy.isStopped()).toBe(true);

    // Calling stop() after TTL expiry is a no-op for onTeardown.
    await proxy.stop();
    expect(onTeardown).toHaveBeenCalledTimes(1);
  });
});
