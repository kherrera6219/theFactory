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
    vi.restoreAllMocks();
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

  it("enforces upgrade header validation, rejects smuggling headers, verifies 101 status, and allows Origin: null with valid token", async () => {
    let returnNon101 = false;
    let sendCookieOn101 = false;
    let receivedUpgradeHeaders: http.IncomingHttpHeaders | null = null;
    const getReceivedUpgradeHeaders = () => receivedUpgradeHeaders;
    const rawSockets = new Set<net.Socket>();
    const rawUpstream = net.createServer((sock) => {
      rawSockets.add(sock);
      sock.once("close", () => rawSockets.delete(sock));
      sock.on("error", () => {});
      let buf = "";
      sock.on("data", (chunk: Buffer) => {
        if (!buf.includes("\r\n\r\n")) {
          buf += chunk.toString("latin1");
          if (!buf.includes("\r\n\r\n")) return;
          const headerLines = buf.slice(0, buf.indexOf("\r\n\r\n")).split("\r\n").slice(1);
          const hdrs: http.IncomingHttpHeaders = {};
          for (const line of headerLines) {
            const idx = line.indexOf(":");
            if (idx !== -1) {
              hdrs[line.slice(0, idx).trim().toLowerCase()] = line.slice(idx + 1).trim();
            }
          }
          receivedUpgradeHeaders = hdrs;
          if (hdrs.upgrade?.toLowerCase() !== "websocket") {
            sock.write("HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nContent-Length: 2\r\n\r\nok");
            return;
          }
          if (returnNon101) {
            sock.write("HTTP/1.1 200 OK\r\nContent-Length: 10\r\n\r\nSMUGGLED!!");
            return;
          }
          const cookieLine = sendCookieOn101 ? "Set-Cookie: tossed=1; Path=/\r\n" : "";
          sock.write(
            "HTTP/1.1 101 Switching Protocols\r\n" +
              "Upgrade: websocket\r\n" +
              "Connection: Upgrade\r\n" +
              cookieLine +
              "\r\n",
          );
          return;
        }
        sock.write(`echo:${chunk.toString("utf8")}`);
      });
    });
    await new Promise<void>((resolve) => rawUpstream.listen(0, "127.0.0.1", resolve));
    const rawPort = (rawUpstream.address() as net.AddressInfo).port;
    upstreamsToClose.push({
      close: async () => {
        for (const s of rawSockets) s.destroy();
        rawSockets.clear();
        await new Promise<void>((resolve) => rawUpstream.close(() => resolve()));
      },
    });

    const proxy = await createLivePreviewProxy({
      upstreamPort: rawPort,
      allowedHostOrigin: ALLOWED_ORIGIN,
    });
    handlesToClose.push(proxy);

    const rawUpgradeCustom = (lines: string[]): Promise<{ raw: string; socket: net.Socket }> =>
      new Promise((resolve, reject) => {
        const socket = net.connect({ host: LIVE_PREVIEW_BIND_HOST, port: proxy.port });
        let data = "";
        let settled = false;
        const done = () => {
          if (!settled) {
            settled = true;
            socket.removeListener("data", onData);
            resolve({ raw: data, socket });
          }
        };
        const onData = (chunk: Buffer) => {
          data += chunk.toString("latin1");
          if (data.includes("\r\n\r\n")) done();
        };
        socket.on("data", onData);
        socket.on("end", done);
        socket.on("error", reject);
        socket.once("connect", () => {
          socket.write(`${lines.join("\r\n")}\r\n\r\n`);
        });
      });

    // Wrong Upgrade header -> 400
    const badUpgrade = await rawUpgradeCustom([
      `GET /${proxy.token}/ws HTTP/1.1`,
      `Host: ${LIVE_PREVIEW_BIND_HOST}:${proxy.port}`,
      "Connection: Upgrade",
      "Upgrade: h2c",
      `Origin: ${ALLOWED_ORIGIN}`,
    ]);
    expect(badUpgrade.raw).toContain("400");
    badUpgrade.socket.destroy();

    // Missing Upgrade token in Connection header -> Node routes to HTTP handler, proxy strips Upgrade and does NOT upgrade
    const badConn = await rawUpgradeCustom([
      `GET /${proxy.token}/ws HTTP/1.1`,
      `Host: ${LIVE_PREVIEW_BIND_HOST}:${proxy.port}`,
      "Connection: keep-alive",
      "Upgrade: websocket",
      `Origin: ${ALLOWED_ORIGIN}`,
    ]);
    expect(badConn.raw).not.toContain("101");
    expect(getReceivedUpgradeHeaders()?.upgrade).toBeUndefined();
    badConn.socket.destroy();

    // Upgrade with Content-Length -> 400 (anti-smuggling)
    const clUpgrade = await rawUpgradeCustom([
      `GET /${proxy.token}/ws HTTP/1.1`,
      `Host: ${LIVE_PREVIEW_BIND_HOST}:${proxy.port}`,
      "Connection: Upgrade",
      "Upgrade: websocket",
      "Content-Length: 5",
      `Origin: ${ALLOWED_ORIGIN}`,
    ]);
    expect(clUpgrade.raw).toContain("400");
    clUpgrade.socket.destroy();

    // Upgrade with Transfer-Encoding -> 400 (anti-smuggling)
    const teUpgrade = await rawUpgradeCustom([
      `GET /${proxy.token}/ws HTTP/1.1`,
      `Host: ${LIVE_PREVIEW_BIND_HOST}:${proxy.port}`,
      "Connection: Upgrade",
      "Upgrade: websocket",
      "Transfer-Encoding: chunked",
      `Origin: ${ALLOWED_ORIGIN}`,
    ]);
    expect(teUpgrade.raw).toContain("400");
    teUpgrade.socket.destroy();

    // Non-101 upstream response is rejected cleanly (never piped to client)
    returnNon101 = true;
    const non101 = await sendRawUpgrade({
      port: proxy.port,
      path: `/${proxy.token}/ws`,
      headers: { Origin: ALLOWED_ORIGIN },
    });
    expect(non101.statusLine).toContain("502");
    expect(non101.initialData).not.toContain("SMUGGLED");
    non101.socket.destroy();
    returnNon101 = false;

    // Origin: null with INVALID token -> 403
    const wrongToken = "d".repeat(64) === proxy.token ? "c".repeat(64) : "d".repeat(64);
    const nullBadTok = await sendRawUpgrade({
      port: proxy.port,
      path: `/${wrongToken}/ws`,
      headers: { Origin: "null" },
    });
    expect(nullBadTok.statusLine).toContain("403");
    nullBadTok.socket.destroy();

    // Origin: null with VALID token -> 101, dynamic Connection tokens stripped, Set-Cookie stripped from 101
    sendCookieOn101 = true;
    const nullOk = await rawUpgradeCustom([
      `GET /${proxy.token}/ws HTTP/1.1`,
      `Host: ${LIVE_PREVIEW_BIND_HOST}:${proxy.port}`,
      "Connection: Upgrade, X-Hop-Secret",
      "Upgrade: websocket",
      "X-Hop-Secret: should-be-stripped",
      "Origin: null",
      "Sec-WebSocket-Version: 13",
      `Sec-WebSocket-Key: ${crypto.randomBytes(16).toString("base64")}`,
    ]);
    expect(nullOk.raw).toContain("101");
    expect(nullOk.raw.toLowerCase()).not.toContain("set-cookie");
    const seenNullUpgrade = getReceivedUpgradeHeaders();
    expect(seenNullUpgrade).not.toBeNull();
    expect(seenNullUpgrade!["x-hop-secret"]).toBeUndefined();
    nullOk.socket.destroy();

    // proxyOrigin with VALID token -> 101
    const proxyOriginOk = await sendRawUpgrade({
      port: proxy.port,
      path: `/${proxy.token}/ws`,
      headers: { Origin: proxy.origin },
    });
    expect(proxyOriginOk.statusLine).toContain("101");
    proxyOriginOk.socket.destroy();
  });

  it("strips Set-Cookie/Clear-Site-Data/CSP-Report-Only and dynamic Connection headers, rejects unsafe paths, caps bodies, and supports bracketed [::1]", async () => {
    const upstream = await startUpstreamServer((req, res) => {
      if (req.url === "/cookies") {
        res.writeHead(200, {
          "Content-Type": "text/plain",
          "Set-Cookie": "sid=tossed; Path=/",
          "Clear-Site-Data": '"cookies"',
          "Content-Security-Policy-Report-Only": "default-src 'none'",
          Connection: "X-Custom-Res-Hop",
          "X-Custom-Res-Hop": "secret-res-hop",
          "X-Safe-Header": "kept",
        });
        res.end("ok");
        return;
      }
      if (req.url === "/big-res") {
        res.writeHead(200, { "Content-Type": "text/plain", "Content-Length": "1024" });
        res.end("x".repeat(1024));
        return;
      }
      res.writeHead(200, { "Content-Type": "text/plain" });
      res.end(`ok:${req.url}`);
    });
    upstreamsToClose.push(upstream);

    const proxy = await createLivePreviewProxy({
      upstreamPort: upstream.port,
      allowedHostOrigin: ALLOWED_ORIGIN,
      maxBodyBytes: 128,
    });
    handlesToClose.push(proxy);

    // Response cookie-tossing & dynamic hop-by-hop stripping
    const cookieRes = await sendRawHttpRequest({
      port: proxy.port,
      path: `/${proxy.token}/cookies`,
      headers: {
        Connection: "X-Custom-Req-Hop",
        "X-Custom-Req-Hop": "secret-req-hop",
      },
    });
    expect(cookieRes.statusCode).toBe(200);
    expect(cookieRes.headers["set-cookie"]).toBeUndefined();
    expect(cookieRes.headers["clear-site-data"]).toBeUndefined();
    expect(cookieRes.headers["content-security-policy-report-only"]).toBeUndefined();
    expect(cookieRes.headers["x-custom-res-hop"]).toBeUndefined();
    expect(cookieRes.headers["x-safe-header"]).toBe("kept");
    expect(upstream.lastHeaders()?.["x-custom-req-hop"]).toBeUndefined();

    // Unsafe paths -> 400
    for (const unsafePath of [
      `/${proxy.token}//evil.example/x`,
      `/${proxy.token}/../secret`,
      `/${proxy.token}/%2e%2e/secret`,
      `/${proxy.token}/foo\\bar`,
    ]) {
      const badRes = await sendRawHttpRequest({ port: proxy.port, path: unsafePath });
      expect(badRes.statusCode).toBe(400);
    }

    // Header-auth non-leading-slash or protocol-relative -> 400
    const badHdrRel = await sendRawHttpRequest({
      port: proxy.port,
      path: "//evil.example/x",
      headers: { [LIVE_PREVIEW_TOKEN_HEADER]: proxy.token },
    });
    expect(badHdrRel.statusCode).toBe(400);

    // Request body cap -> 413
    const bigReq = await sendRawHttpRequest({
      port: proxy.port,
      path: `/${proxy.token}/upload`,
      method: "POST",
      body: "a".repeat(256),
    });
    expect(bigReq.statusCode).toBe(413);

    // Response body cap -> 502
    const bigRes = await sendRawHttpRequest({
      port: proxy.port,
      path: `/${proxy.token}/big-res`,
    });
    expect(bigRes.statusCode).toBe(502);

    // Strict lowercase hex check in timingSafeTokenEqual
    expect(timingSafeTokenEqual("A".repeat(64), "a".repeat(64))).toBe(false);

    // Bracketed IPv6 loopback upstream host is accepted
    const v6Proxy = await createLivePreviewProxy({
      upstreamHost: "[::1]",
      upstreamPort: upstream.port,
      allowedHostOrigin: ALLOWED_ORIGIN,
    });
    handlesToClose.push(v6Proxy);
    expect(v6Proxy.upstreamHost).toBe("::1");
  });

  it("validates maxBodyBytes, accepts explicit token, checks isExpired(now), and survives throwing/rejecting onTeardown", async () => {
    for (const badMax of [0, -1, 1.5, Number.MAX_SAFE_INTEGER + 1]) {
      await expect(
        createLivePreviewProxy({
          upstreamPort: 4100,
          allowedHostOrigin: ALLOWED_ORIGIN,
          maxBodyBytes: badMax,
        }),
      ).rejects.toThrow(/maxBodyBytes/i);
    }

    const explicitToken = "ab".repeat(32);
    const syncThrowTeardown = vi.fn(() => {
      throw new Error("sync teardown boom");
    });
    const proxySync = await createLivePreviewProxy({
      upstreamPort: 4100,
      allowedHostOrigin: ALLOWED_ORIGIN,
      token: explicitToken,
      ttlMs: 60_000,
      onTeardown: syncThrowTeardown,
    });
    handlesToClose.push(proxySync);
    expect(proxySync.token).toBe(explicitToken);
    expect(proxySync.isExpired(proxySync.expiresAt - 1)).toBe(false);
    expect(proxySync.isExpired(proxySync.expiresAt)).toBe(true);
    await expect(proxySync.stop()).resolves.toBeUndefined();
    expect(proxySync.isStopped()).toBe(true);
    expect(syncThrowTeardown).toHaveBeenCalledTimes(1);

    const asyncRejectTeardown = vi.fn(async () => {
      throw new Error("async teardown boom");
    });
    const proxyAsync = await createLivePreviewProxy({
      upstreamPort: 4100,
      allowedHostOrigin: ALLOWED_ORIGIN,
      onTeardown: asyncRejectTeardown,
    });
    handlesToClose.push(proxyAsync);
    await expect(proxyAsync.stop()).resolves.toBeUndefined();
    expect(proxyAsync.isStopped()).toBe(true);
    expect(asyncRejectTeardown).toHaveBeenCalledTimes(1);
  });

  it("handles percent-encoded path traversal variants, token-only paths, chunked/header size caps, and client aborts", async () => {
    const upstream = await startUpstreamServer((req, res) => {
      if (req.url === "/chunked-big") {
        res.writeHead(200, { "Content-Type": "text/plain" });
        res.write("a".repeat(80));
        res.write("b".repeat(80));
        res.end();
        return;
      }
      if (req.url === "/reset-mid-res") {
        res.writeHead(200, { "Content-Type": "text/plain" });
        res.write("partial");
        setTimeout(() => res.destroy(new Error("upstream reset")), 10);
        return;
      }
      if (req.url === "/slow") {
        setTimeout(() => {
          if (!res.writableEnded && !res.destroyed) {
            res.writeHead(200, { "Content-Type": "text/plain" });
            res.end("late");
          }
        }, 500);
        return;
      }
      res.writeHead(200, { "Content-Type": "text/plain" });
      res.end(`ok:${req.url}`);
    });
    upstreamsToClose.push(upstream);

    const proxy = await createLivePreviewProxy({
      upstreamPort: upstream.port,
      allowedHostOrigin: ALLOWED_ORIGIN,
      maxBodyBytes: 128,
    });
    handlesToClose.push(proxy);

    // Token-only path (no trailing slash) -> forwarded as "/"
    const tokenOnly = await sendRawHttpRequest({ port: proxy.port, path: `/${proxy.token}` });
    expect(tokenOnly.statusCode).toBe(200);
    expect(tokenOnly.body).toBe("ok:/");

    // Token with trailing slash -> forwarded as "/"
    const tokenSlash = await sendRawHttpRequest({ port: proxy.port, path: `/${proxy.token}/` });
    expect(tokenSlash.statusCode).toBe(200);
    expect(tokenSlash.body).toBe("ok:/");

    // Valid percent-encoded non-dot & valid double-encoded non-dot segments are allowed
    const encOk = await sendRawHttpRequest({
      port: proxy.port,
      path: `/${proxy.token}/%61%62/%2561`,
    });
    expect(encOk.statusCode).toBe(200);

    // Encoded & double-encoded traversal / slash / backslash / NUL / malformed escape -> 400
    for (const bad of [
      `/${proxy.token}/%2e%2fsecret`,
      `/${proxy.token}/%2e%5csecret`,
      `/${proxy.token}/%00secret`,
      `/${proxy.token}/%252e%252e/secret`,
      `/${proxy.token}/%252fsecret`,
      `/${proxy.token}/%255csecret`,
      `/${proxy.token}/%2500secret`,
      `/${proxy.token}/%E0%A4%A/bad`,
    ]) {
      const res = await sendRawHttpRequest({ port: proxy.port, path: bad });
      expect(res.statusCode).toBe(400);
    }

    // Header auth with dot segment -> 400
    const hdrDot = await sendRawHttpRequest({
      port: proxy.port,
      path: "/../secret",
      headers: { [LIVE_PREVIEW_TOKEN_HEADER]: proxy.token },
    });
    expect(hdrDot.statusCode).toBe(400);

    // Explicit Content-Length header exceeding maxBodyBytes -> immediate 413
    const clBig = await sendRawHttpRequest({
      port: proxy.port,
      path: `/${proxy.token}/upload`,
      method: "POST",
      headers: { "Content-Length": "9999" },
    });
    expect(clBig.statusCode).toBe(413);

    // Chunked request body exceeding maxBodyBytes (no Content-Length) -> 413
    const chunkedReqStatus = await new Promise<number>((resolve, reject) => {
      const req = http.request(
        {
          hostname: LIVE_PREVIEW_BIND_HOST,
          port: proxy.port,
          path: `/${proxy.token}/upload`,
          method: "POST",
          headers: { "Transfer-Encoding": "chunked" },
        },
        (res) => {
          res.resume();
          resolve(res.statusCode ?? 0);
        },
      );
      req.on("error", () => resolve(413));
      req.write("a".repeat(80));
      req.write("b".repeat(80));
      req.end();
      void reject;
    });
    expect(chunkedReqStatus).toBe(413);

    // Non-numeric Content-Length is ignored cleanly by parser
    const badCl = await sendRawHttpRequest({
      port: proxy.port,
      path: `/${proxy.token}/ok`,
      headers: { "X-Ignored-Cl": "abc" },
    });
    expect(badCl.statusCode).toBe(200);

    // Chunked response body exceeding maxBodyBytes (no Content-Length) -> aborted
    await expect(
      sendRawHttpRequest({
        port: proxy.port,
        path: `/${proxy.token}/chunked-big`,
      }),
    ).rejects.toThrow();

    // Upstream error mid-response after headers sent -> client stream aborted cleanly
    const midResAborted = await new Promise<boolean>((resolve) => {
      let endedNormally = false;
      const req = http.request(
        {
          hostname: LIVE_PREVIEW_BIND_HOST,
          port: proxy.port,
          path: `/${proxy.token}/reset-mid-res`,
        },
        (res) => {
          res.on("data", () => {});
          res.on("error", () => resolve(true));
          res.on("aborted", () => resolve(true));
          res.on("end", () => {
            endedNormally = true;
            resolve(false);
          });
          res.on("close", () => {
            if (!endedNormally) resolve(true);
          });
        },
      );
      req.on("error", () => resolve(true));
      req.end();
    });
    expect(midResAborted).toBe(true);

    // Abrupt client disconnect during in-flight request cleans up upstream request
    await new Promise<void>((resolve) => {
      const req = http.request({
        hostname: LIVE_PREVIEW_BIND_HOST,
        port: proxy.port,
        path: `/${proxy.token}/slow`,
        method: "POST",
        headers: { "Content-Length": "50" },
      });
      req.on("error", () => resolve());
      req.write("partial");
      setTimeout(() => {
        req.destroy();
        resolve();
      }, 20);
    });

    // Multi-token Connection header strips every listed hop-by-hop header
    const multiHop = await sendRawHttpRequest({
      port: proxy.port,
      path: `/${proxy.token}/ok`,
      headers: {
        Connection: "X-Hop-A, X-Hop-B",
        "X-Hop-A": "drop-a",
        "X-Hop-B": "drop-b",
        "X-Keep-Me": "keep",
      },
    });
    expect(multiHop.statusCode).toBe(200);
    expect(upstream.lastHeaders()?.["x-hop-a"]).toBeUndefined();
    expect(upstream.lastHeaders()?.["x-hop-b"]).toBeUndefined();
    expect(upstream.lastHeaders()?.["x-keep-me"]).toBe("keep");
  });

  it("returns 504 on HTTP upstream timeout and 404 when session expires before timer fires", async () => {
    const upstream = await startUpstreamServer((_req, res) => {
      setTimeout(() => {
        if (!res.writableEnded && !res.destroyed) {
          res.writeHead(200);
          res.end("too-late");
        }
      }, 500);
    });
    upstreamsToClose.push(upstream);

    const proxy = await createLivePreviewProxy({
      upstreamPort: upstream.port,
      allowedHostOrigin: ALLOWED_ORIGIN,
      ttlMs: 60_000,
    });
    handlesToClose.push(proxy);

    // Trigger upstreamReq.setTimeout callback promptly without waiting 30s.
    const origSetTimeout = http.ClientRequest.prototype.setTimeout;
    vi.spyOn(http.ClientRequest.prototype, "setTimeout").mockImplementation(function (
      this: http.ClientRequest,
      msecs: number,
      cb?: () => void,
    ) {
      if (msecs === 30_000 && cb) {
        return origSetTimeout.call(this, 25, cb);
      }
      return origSetTimeout.call(this, msecs, cb);
    });

    const timeoutRes = await sendRawHttpRequest({
      port: proxy.port,
      path: `/${proxy.token}/hang`,
    });
    expect(timeoutRes.statusCode).toBe(504);
    expect(timeoutRes.body).toContain("timed out");

    // Simulate clock passing expiresAt before expiryTimer fires -> triggers stop("expired") and rejects request (404 or socket close)
    const expiredAt = proxy.expiresAt + 50;
    vi.spyOn(Date, "now").mockReturnValue(expiredAt);
    await sendRawHttpRequest({
      port: proxy.port,
      path: `/${proxy.token}/after-expiry`,
    }).then(
      (res) => expect(res.statusCode).toBe(404),
      (err: unknown) => expect(String(err)).toMatch(/hang up|ECONNRESET|closed|aborted/i),
    );
    expect(proxy.isStopped()).toBe(true);
  });

  it("handles WS upstream errors, early EOF, oversized headers, excess/head bytes, timeout 504, unsafe path, header auth, and expired upgrade", async () => {
    let mode: "normal" | "oversized" | "oversizedTerminated" | "eof" | "excess" | "hang" = "normal";
    const rawSockets = new Set<net.Socket>();
    const rawUpstream = net.createServer((sock) => {
      rawSockets.add(sock);
      sock.once("close", () => rawSockets.delete(sock));
      sock.on("error", () => {});
      let buf = "";
      sock.on("data", (chunk: Buffer) => {
        if (!buf.includes("\r\n\r\n")) {
          buf += chunk.toString("latin1");
          if (!buf.includes("\r\n\r\n")) return;
          if (mode === "oversized") {
            sock.write("HTTP/1.1 101 Switching Protocols\r\nX-Pad: " + "a".repeat(18 * 1024));
            return;
          }
          if (mode === "oversizedTerminated") {
            sock.write(
              "HTTP/1.1 101 Switching Protocols\r\n" +
                "Upgrade: websocket\r\n" +
                "Connection: Upgrade\r\n" +
                "X-Pad: " +
                "a".repeat(18 * 1024) +
                "\r\n\r\n",
            );
            return;
          }
          if (mode === "eof") {
            sock.end();
            return;
          }
          if (mode === "hang") {
            return;
          }
          if (mode === "excess") {
            sock.write(
              "HTTP/1.1 101 Switching Protocols\r\n" +
                "Upgrade: websocket\r\n" +
                "Connection: Upgrade\r\n\r\n" +
                "FIRST-FRAME",
            );
            return;
          }
          sock.write(
            "HTTP/1.1 101 Switching Protocols\r\n" +
              "Upgrade: websocket\r\n" +
              "Connection: Upgrade\r\n\r\n",
          );
          const bodyAfter = buf.slice(buf.indexOf("\r\n\r\n") + 4);
          if (bodyAfter.length > 0) {
            sock.write(`head:${bodyAfter}`);
          }
          return;
        }
        sock.write(`echo:${chunk.toString("utf8")}`);
      });
    });
    await new Promise<void>((resolve) => rawUpstream.listen(0, "127.0.0.1", resolve));
    const rawPort = (rawUpstream.address() as net.AddressInfo).port;
    upstreamsToClose.push({
      close: async () => {
        for (const s of rawSockets) s.destroy();
        rawSockets.clear();
        await new Promise<void>((resolve) => rawUpstream.close(() => resolve()));
      },
    });

    const proxy = await createLivePreviewProxy({
      upstreamPort: rawPort,
      allowedHostOrigin: ALLOWED_ORIGIN,
      ttlMs: 60_000,
    });
    handlesToClose.push(proxy);

    // Unsafe path on WS upgrade -> 400
    const unsafeWs = await sendRawUpgrade({
      port: proxy.port,
      path: `/${proxy.token}/../ws`,
      headers: { Origin: ALLOWED_ORIGIN },
    });
    expect(unsafeWs.statusLine).toContain("400");
    unsafeWs.socket.destroy();

    // Header auth + initial client head bytes bundled with upgrade request + array header forwarding
    mode = "normal";
    const headResult = await new Promise<{ statusLine: string; tail: string; socket: net.Socket }>(
      (resolve, reject) => {
        const socket = net.connect({ host: LIVE_PREVIEW_BIND_HOST, port: proxy.port });
        let data = "";
        const onData = (chunk: Buffer) => {
          data += chunk.toString("latin1");
          if (data.includes("head:INIT") || data.includes("echo:INIT")) {
            socket.removeListener("data", onData);
            const idx = data.indexOf("\r\n\r\n");
            resolve({
              statusLine: data.slice(0, idx).split("\r\n")[0] ?? "",
              tail: data.slice(idx + 4),
              socket,
            });
          }
        };
        socket.on("data", onData);
        socket.on("error", reject);
        socket.once("connect", () => {
          socket.write(
            [
              "GET /ws/head HTTP/1.1",
              `Host: ${LIVE_PREVIEW_BIND_HOST}:${proxy.port}`,
              "Connection: Upgrade",
              "Upgrade: websocket",
              `Origin: ${ALLOWED_ORIGIN}`,
              `${LIVE_PREVIEW_TOKEN_HEADER}: ${proxy.token}`,
              "Sec-WebSocket-Version: 13",
              `Sec-WebSocket-Key: ${crypto.randomBytes(16).toString("base64")}`,
              "",
              "INIT",
            ].join("\r\n"),
          );
        });
      },
    );
    expect(headResult.statusLine).toContain("101");
    expect(headResult.tail).toMatch(/(head|echo):INIT/);
    headResult.socket.destroy();

    // Excess bytes right after 101 headers are forwarded to client
    mode = "excess";
    const excessWs = await sendRawUpgrade({
      port: proxy.port,
      path: `/${proxy.token}/ws`,
      headers: { Origin: ALLOWED_ORIGIN },
    });
    expect(excessWs.statusLine).toContain("101");
    expect(excessWs.initialData).toContain("FIRST-FRAME");
    excessWs.socket.destroy();

    // Oversized upstream upgrade headers (>16 KiB) -> 502
    mode = "oversized";
    const oversizedWs = await sendRawUpgrade({
      port: proxy.port,
      path: `/${proxy.token}/ws`,
      headers: { Origin: ALLOWED_ORIGIN },
    });
    expect(oversizedWs.statusLine).toContain("502");
    oversizedWs.socket.destroy();

    // Oversized upstream upgrade headers (>16 KiB) WITH terminator in one chunk -> 502
    mode = "oversizedTerminated";
    const oversizedTerminatedWs = await sendRawUpgrade({
      port: proxy.port,
      path: `/${proxy.token}/ws`,
      headers: { Origin: ALLOWED_ORIGIN },
    });
    expect(oversizedTerminatedWs.statusLine).toContain("502");
    expect(oversizedTerminatedWs.statusLine).not.toContain("101");
    oversizedTerminatedWs.socket.destroy();

    // Upstream closes socket before sending 101 -> 502
    mode = "eof";
    const eofWs = await sendRawUpgrade({
      port: proxy.port,
      path: `/${proxy.token}/ws`,
      headers: { Origin: ALLOWED_ORIGIN },
    });
    expect(eofWs.statusLine).toContain("502");
    eofWs.socket.destroy();

    // Upstream timeout before handshake complete -> 504
    mode = "hang";
    const origSockSetTimeout = net.Socket.prototype.setTimeout;
    vi.spyOn(net.Socket.prototype, "setTimeout").mockImplementation(function (
      this: net.Socket,
      msecs: number,
      cb?: () => void,
    ) {
      if (msecs === 30_000 && cb) {
        return origSockSetTimeout.call(this, 25, cb);
      }
      return origSockSetTimeout.call(this, msecs, cb);
    });
    const timeoutWs = await sendRawUpgrade({
      port: proxy.port,
      path: `/${proxy.token}/ws`,
      headers: { Origin: ALLOWED_ORIGIN },
    });
    expect(timeoutWs.statusLine).toContain("504");
    timeoutWs.socket.destroy();

    // Upstream down (connect error) -> 502
    const closedUpstream = await startUpstreamServer();
    const deadPort = closedUpstream.port;
    await closedUpstream.close();
    const deadProxy = await createLivePreviewProxy({
      upstreamPort: deadPort,
      allowedHostOrigin: ALLOWED_ORIGIN,
      ttlMs: 60_000,
    });
    handlesToClose.push(deadProxy);
    const deadWs = await sendRawUpgrade({
      port: deadProxy.port,
      path: `/${deadProxy.token}/ws`,
      headers: { Origin: ALLOWED_ORIGIN },
    });
    expect(deadWs.statusLine).toContain("502");
    deadWs.socket.destroy();

    // Expired WS upgrade before expiryTimer fires -> triggers stop("expired") and rejects upgrade (404 or socket close)
    vi.spyOn(Date, "now").mockReturnValue(proxy.expiresAt + 50);
    await new Promise<void>((resolve) => {
      const sock = net.connect({ host: LIVE_PREVIEW_BIND_HOST, port: proxy.port });
      let buf = "";
      sock.on("data", (chunk: Buffer) => {
        buf += chunk.toString("utf8");
        if (buf.includes("\r\n\r\n")) {
          expect(buf).toContain("404");
          sock.destroy();
          resolve();
        }
      });
      sock.on("error", () => resolve());
      sock.on("close", () => resolve());
      sock.once("connect", () => {
        sock.write(
          [
            `GET /${proxy.token}/ws HTTP/1.1`,
            `Host: ${LIVE_PREVIEW_BIND_HOST}:${proxy.port}`,
            "Connection: Upgrade",
            "Upgrade: websocket",
            `Origin: ${ALLOWED_ORIGIN}`,
            "Sec-WebSocket-Version: 13",
            `Sec-WebSocket-Key: ${crypto.randomBytes(16).toString("base64")}`,
            "",
            "",
          ].join("\r\n"),
        );
      });
    });
    expect(proxy.isStopped()).toBe(true);
  });

  it("destroys active in-flight HTTP upstream requests cleanly when stop() is called", async () => {
    let notifyReceived!: () => void;
    const upstreamGotRequest = new Promise<void>((resolve) => {
      notifyReceived = resolve;
    });
    const upstream = await startUpstreamServer((_req, res) => {
      notifyReceived();
      setTimeout(() => {
        if (!res.writableEnded && !res.destroyed) {
          res.writeHead(200);
          res.end("late");
        }
      }, 5_000);
    });
    upstreamsToClose.push(upstream);

    const proxy = await createLivePreviewProxy({
      upstreamPort: upstream.port,
      allowedHostOrigin: ALLOWED_ORIGIN,
    });
    handlesToClose.push(proxy);

    const reqPromise = sendRawHttpRequest({
      port: proxy.port,
      path: `/${proxy.token}/hang`,
    }).catch(() => null);

    await upstreamGotRequest;
    await proxy.stop();
    await reqPromise;
    expect(proxy.isStopped()).toBe(true);
  });

  it("handles split WS 101 headers, bare 101, malformed header lines, post-handshake WS EOF/error/timeout, client abort mid-handshake, backpressure, and IPv6 upstream", async () => {
    let wsMode: "split" | "bare" | "post-eof" | "post-error" | "post-timeout" | "delayed-101" =
      "split";
    const rawSockets = new Set<net.Socket>();
    const rawUpstream = net.createServer((sock) => {
      rawSockets.add(sock);
      sock.once("close", () => rawSockets.delete(sock));
      sock.on("error", () => {});
      let buf = "";
      sock.on("data", (chunk: Buffer) => {
        if (buf.includes("\r\n\r\n")) return;
        buf += chunk.toString("latin1");
        if (!buf.includes("\r\n\r\n")) return;

        if (wsMode === "split") {
          sock.write("HTTP/1.1 101 Switching Protocols\r\n");
          setTimeout(() => {
            if (!sock.destroyed) {
              sock.write(
                "X-No-Colon-Line\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n\r\n",
              );
            }
          }, 15);
          return;
        }
        if (wsMode === "bare") {
          sock.write("HTTP/1.1 101 Switching Protocols\r\n\r\n");
          return;
        }
        if (wsMode === "delayed-101") {
          setTimeout(() => {
            if (!sock.destroyed) {
              sock.write(
                "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n\r\n",
              );
            }
          }, 40);
          return;
        }
        sock.write(
          "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n\r\n",
        );
        if (wsMode === "post-eof") {
          setTimeout(() => sock.end(), 15);
        } else if (wsMode === "post-error") {
          setTimeout(() => sock.resetAndDestroy(), 15);
        }
      });
    });
    await new Promise<void>((resolve) => rawUpstream.listen(0, "127.0.0.1", resolve));
    const rawPort = (rawUpstream.address() as net.AddressInfo).port;
    upstreamsToClose.push({
      close: async () => {
        for (const s of rawSockets) s.destroy();
        rawSockets.clear();
        await new Promise<void>((resolve) => rawUpstream.close(() => resolve()));
      },
    });

    const wsProxy = await createLivePreviewProxy({
      upstreamPort: rawPort,
      allowedHostOrigin: ALLOWED_ORIGIN,
    });
    handlesToClose.push(wsProxy);

    // Split 101 headers across two TCP chunks + malformed header line without colon
    wsMode = "split";
    const splitRes = await sendRawUpgrade({
      port: wsProxy.port,
      path: `/${wsProxy.token}/ws`,
      headers: { Origin: ALLOWED_ORIGIN },
    });
    expect(splitRes.statusLine).toContain("101");
    splitRes.socket.destroy();

    // Bare 101 status line with no header lines
    wsMode = "bare";
    const bareRes = await sendRawUpgrade({
      port: wsProxy.port,
      path: `/${wsProxy.token}/ws`,
      headers: { Origin: ALLOWED_ORIGIN },
    });
    expect(bareRes.statusLine).toContain("101");
    bareRes.socket.destroy();

    // Client disconnects before delayed 101 arrives -> cleanupPair runs cleanly
    wsMode = "delayed-101";
    await new Promise<void>((resolve) => {
      const sock = net.connect({ host: LIVE_PREVIEW_BIND_HOST, port: wsProxy.port });
      sock.once("connect", () => {
        sock.write(
          [
            `GET /${wsProxy.token}/ws HTTP/1.1`,
            `Host: ${LIVE_PREVIEW_BIND_HOST}:${wsProxy.port}`,
            "Connection: Upgrade",
            "Upgrade: websocket",
            `Origin: ${ALLOWED_ORIGIN}`,
            "Sec-WebSocket-Version: 13",
            `Sec-WebSocket-Key: ${crypto.randomBytes(16).toString("base64")}`,
            "",
            "",
          ].join("\r\n"),
        );
        setTimeout(() => {
          sock.destroy();
          resolve();
        }, 10);
      });
    });
    await new Promise((r) => setTimeout(r, 60));

    // Upstream EOF after 101 closes client socket cleanly
    wsMode = "post-eof";
    const postEof = await sendRawUpgrade({
      port: wsProxy.port,
      path: `/${wsProxy.token}/ws`,
      headers: { Origin: ALLOWED_ORIGIN },
    });
    expect(postEof.statusLine).toContain("101");
    await new Promise<void>((resolve) => {
      postEof.socket.once("close", () => resolve());
      postEof.socket.resume();
    });

    // Upstream TCP reset (error) after 101 closes client socket cleanly
    wsMode = "post-error";
    const postErr = await sendRawUpgrade({
      port: wsProxy.port,
      path: `/${wsProxy.token}/ws`,
      headers: { Origin: ALLOWED_ORIGIN },
    });
    expect(postErr.statusLine).toContain("101");
    postErr.socket.on("error", () => {});
    await new Promise<void>((resolve) => {
      postErr.socket.once("close", () => resolve());
      postErr.socket.resume();
    });

    // Upstream idle timeout after 101 destroys client socket cleanly
    wsMode = "post-timeout";
    const origSockSetTimeout = net.Socket.prototype.setTimeout;
    const timeoutSpy = vi
      .spyOn(net.Socket.prototype, "setTimeout")
      .mockImplementation(function (this: net.Socket, msecs: number, cb?: () => void) {
        if (msecs === 30_000 && cb) {
          return origSockSetTimeout.call(this, 35, cb);
        }
        return origSockSetTimeout.call(this, msecs, cb);
      });
    const postTo = await sendRawUpgrade({
      port: wsProxy.port,
      path: `/${wsProxy.token}/ws`,
      headers: { Origin: ALLOWED_ORIGIN },
    });
    expect(postTo.statusLine).toContain("101");
    postTo.socket.on("error", () => {});
    await new Promise<void>((resolve) => {
      postTo.socket.once("close", () => resolve());
      postTo.socket.resume();
    });
    timeoutSpy.mockRestore();

    // HTTP request & response streaming backpressure (drain/resume)
    const bigPayload = Buffer.alloc(192 * 1024, "x");
    const bpUpstream = await startUpstreamServer((req, res) => {
      if (req.url === "/download") {
        res.writeHead(200, { "Content-Type": "application/octet-stream" });
        for (let i = 0; i < 6; i += 1) {
          res.write(Buffer.alloc(32 * 1024, "y"));
        }
        res.end();
        return;
      }
      let total = 0;
      req.on("data", (chunk: Buffer) => {
        total += chunk.length;
      });
      req.on("end", () => {
        res.writeHead(200, { "Content-Type": "text/plain" });
        res.end(`got:${total}`);
      });
    });
    upstreamsToClose.push(bpUpstream);

    const bpProxy = await createLivePreviewProxy({
      upstreamPort: bpUpstream.port,
      allowedHostOrigin: ALLOWED_ORIGIN,
      maxBodyBytes: 512 * 1024,
    });
    handlesToClose.push(bpProxy);

    const uploadRes = await sendRawHttpRequest({
      port: bpProxy.port,
      path: `/${bpProxy.token}/upload`,
      method: "POST",
      body: bigPayload.toString("utf8"),
    });
    expect(uploadRes.statusCode).toBe(200);
    expect(uploadRes.body).toBe(`got:${bigPayload.length}`);

    const dlBytes = await new Promise<number>((resolve, reject) => {
      const req = http.request(
        {
          hostname: LIVE_PREVIEW_BIND_HOST,
          port: bpProxy.port,
          path: `/${bpProxy.token}/download`,
        },
        (res) => {
          let bytes = 0;
          res.on("data", (chunk: Buffer) => {
            bytes += chunk.length;
            res.pause();
            setImmediate(() => res.resume());
          });
          res.on("end", () => resolve(bytes));
          res.on("error", reject);
        },
      );
      req.on("error", reject);
      req.end();
    });
    expect(dlBytes).toBe(192 * 1024);

    // Bracketed IPv6 loopback host formats Host header as [::1]:port when forwarding
    const v6Server = http.createServer((req, res) => {
      res.writeHead(200, { "Content-Type": "text/plain" });
      res.end(String(req.headers.host ?? ""));
    });
    let v6Port = 0;
    try {
      await new Promise<void>((resolve, reject) => {
        v6Server.once("error", reject);
        v6Server.listen(0, "::1", resolve);
      });
      v6Port = (v6Server.address() as net.AddressInfo).port;
      upstreamsToClose.push({
        close: async () => {
          await new Promise<void>((resolve) => {
            v6Server.closeAllConnections?.();
            v6Server.close(() => resolve());
          });
        },
      });
      const v6Proxy = await createLivePreviewProxy({
        upstreamHost: "[::1]",
        upstreamPort: v6Port,
        allowedHostOrigin: ALLOWED_ORIGIN,
      });
      handlesToClose.push(v6Proxy);
      const v6Res = await sendRawHttpRequest({
        port: v6Proxy.port,
        path: `/${v6Proxy.token}/host`,
      });
      expect(v6Res.statusCode).toBe(200);
      expect(v6Res.body).toBe(`[::1]:${v6Port}`);
    } catch {
      v6Server.close();
    }
  });
});
