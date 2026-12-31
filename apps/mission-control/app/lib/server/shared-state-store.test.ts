// @vitest-environment node
import net from "node:net";

import { afterEach, describe, expect, it, vi } from "vitest";

import {
  clearLocalSharedStateForTest,
  deleteKey,
  getKey,
  getSharedStateMode,
  incrWindowCounter,
  isSharedRedisConfigured,
  setExKey,
  setNxExKey,
  SharedStateUnavailableError,
} from "./shared-state-store";

type MockRedisOptions = {
  expectedAuth?: string[];
  expectedDb?: string;
  failTtl?: boolean;
  failSet?: boolean;
  supportEval?: boolean;
  chunkedBulk?: boolean;
  store?: Map<string, string>;
  commands?: string[][];
};

function parseRespCommandArray(buf: Buffer): { args: string[]; rest: Buffer } | null {
  if (buf.length === 0 || String.fromCharCode(buf[0]) !== "*") return null;
  const headerEnd = buf.indexOf("\r\n");
  if (headerEnd === -1) return null;
  const count = Number.parseInt(buf.toString("utf8", 1, headerEnd), 10);
  let cursor = headerEnd + 2;
  const args: string[] = [];
  for (let i = 0; i < count; i++) {
    if (cursor >= buf.length || String.fromCharCode(buf[cursor]) !== "$") return null;
    const lenEnd = buf.indexOf("\r\n", cursor + 1);
    if (lenEnd === -1) return null;
    const len = Number.parseInt(buf.toString("utf8", cursor + 1, lenEnd), 10);
    const start = lenEnd + 2;
    const end = start + len;
    if (buf.length < end + 2) return null;
    args.push(buf.toString("utf8", start, end));
    cursor = end + 2;
  }
  return { args, rest: buf.subarray(cursor) };
}

function encodeBulk(value: string | null): Buffer {
  if (value === null) return Buffer.from("$-1\r\n", "utf8");
  const payload = Buffer.from(value, "utf8");
  return Buffer.concat([
    Buffer.from(`$${payload.length}\r\n`, "utf8"),
    payload,
    Buffer.from("\r\n", "utf8"),
  ]);
}

async function startMockRedisServer(options: MockRedisOptions = {}): Promise<{
  port: number;
  store: Map<string, string>;
  commands: string[][];
  getConnectionCount: () => number;
  close: () => Promise<void>;
}> {
  const store = options.store ?? new Map<string, string>();
  const commands = options.commands ?? [];
  const ttls = new Map<string, number>();
  let connectionCount = 0;

  const server = net.createServer((socket) => {
    connectionCount += 1;
    let buffer: Buffer = Buffer.alloc(0);
    socket.on("data", (chunk: Buffer) => {
      buffer = Buffer.concat([buffer, chunk]);
      while (true) {
        const parsed = parseRespCommandArray(buffer);
        if (!parsed) break;
        buffer = parsed.rest;
        const args = parsed.args;
        commands.push(args);
        const cmd = args[0]?.toUpperCase();

        if (cmd === "AUTH") {
          const supplied = args.slice(1);
          const ok =
            !options.expectedAuth ||
            (supplied.length === options.expectedAuth.length &&
              supplied.every((v, i) => v === options.expectedAuth![i]));
          socket.write(ok ? "+OK\r\n" : "-WRONGPASS invalid credentials\r\n");
          continue;
        }
        if (cmd === "SELECT") {
          const ok = !options.expectedDb || args[1] === options.expectedDb;
          socket.write(ok ? "+OK\r\n" : "-ERR invalid DB index\r\n");
          continue;
        }
        if (cmd === "INCR") {
          const key = args[1] ?? "";
          const next = (Number.parseInt(store.get(key) ?? "0", 10) || 0) + 1;
          store.set(key, String(next));
          socket.write(`:${next}\r\n`);
          continue;
        }
        if (cmd === "EXPIRE") {
          const key = args[1] ?? "";
          const sec = Number.parseInt(args[2] ?? "0", 10);
          ttls.set(key, sec);
          socket.write(":1\r\n");
          continue;
        }
        if (cmd === "TTL") {
          if (options.failTtl) {
            socket.write("-ERR unknown command 'TTL'\r\n");
          } else {
            const key = args[1] ?? "";
            socket.write(`:${ttls.get(key) ?? 42}\r\n`);
          }
          continue;
        }
        if (cmd === "EVAL") {
          if (!options.supportEval) {
            socket.write("-ERR unsupported command EVAL\r\n");
            continue;
          }
          const key = args[3] ?? "";
          const winSec = Number.parseInt(args[4] ?? "60", 10);
          const next = (Number.parseInt(store.get(key) ?? "0", 10) || 0) + 1;
          store.set(key, String(next));
          if (next === 1) {
            ttls.set(key, winSec);
          }
          const ttlVal = ttls.get(key) ?? winSec;
          socket.write(`*2\r\n:${next}\r\n:${ttlVal}\r\n`);
          continue;
        }
        if (cmd === "SET") {
          if (options.failSet) {
            socket.write("-ERR readonly\r\n");
            continue;
          }
          const key = args[1] ?? "";
          const val = args[2] ?? "";
          const upperOpts = args.slice(3).map((item) => item.toUpperCase());
          const hasNx = upperOpts.includes("NX");
          if (hasNx && store.has(key)) {
            socket.write("$-1\r\n");
            continue;
          }
          store.set(key, val);
          const exIdx = upperOpts.indexOf("EX");
          if (exIdx !== -1 && args[3 + exIdx + 1]) {
            ttls.set(key, Number.parseInt(args[3 + exIdx + 1], 10));
          }
          socket.write("+OK\r\n");
          continue;
        }
        if (cmd === "GET") {
          const key = args[1] ?? "";
          const encoded = encodeBulk(store.has(key) ? (store.get(key) ?? null) : null);
          if (options.chunkedBulk && encoded.length > 4) {
            socket.write(encoded.subarray(0, 3));
            setTimeout(() => socket.write(encoded.subarray(3)), 5);
          } else {
            socket.write(encoded);
          }
          continue;
        }
        if (cmd === "DEL") {
          const key = args[1] ?? "";
          const deleted = store.delete(key) ? 1 : 0;
          ttls.delete(key);
          socket.write(`:${deleted}\r\n`);
          continue;
        }
        socket.write(`-ERR unsupported command ${cmd}\r\n`);
      }
    });
  });

  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const address = server.address() as net.AddressInfo;
  return {
    port: address.port,
    store,
    commands,
    getConnectionCount: () => connectionCount,
    close: () => new Promise<void>((resolve) => server.close(() => resolve())),
  };
}

describe("shared-state-store", () => {
  const originalNodeEnv = process.env.NODE_ENV;

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    clearLocalSharedStateForTest();
    delete process.env.MISSION_CONTROL_REDIS_URL;
    delete process.env.REDIS_URL;
    delete process.env.REDIS_CA_CERT;
    delete process.env.REDIS_TLS_CA_CERT;
    (process.env as Record<string, string | undefined>).NODE_ENV = originalNodeEnv;
  });

  it("validates Redis URL configuration and defaults to memory mode", () => {
    expect(isSharedRedisConfigured()).toBe(false);
    expect(getSharedStateMode()).toBe("memory");

    process.env.REDIS_URL = "http://not-redis:6379";
    expect(isSharedRedisConfigured()).toBe(false);

    process.env.REDIS_URL = "not a url";
    expect(isSharedRedisConfigured()).toBe(false);

    process.env.REDIS_URL = "redis://127.0.0.1:99999";
    expect(isSharedRedisConfigured()).toBe(false);

    process.env.REDIS_URL = "redis://127.0.0.1:6379/not-a-db";
    expect(isSharedRedisConfigured()).toBe(false);

    process.env.REDIS_URL = "redis://:bad%E0%A4%A@127.0.0.1:6379";
    expect(isSharedRedisConfigured()).toBe(false);

    process.env.REDIS_URL = "rediss://127.0.0.1:6380/2";
    expect(isSharedRedisConfigured()).toBe(true);
    expect(getSharedStateMode()).toBe("redis");
  });

  it("supports memory fallback TTL, window counters, deletion, and bounded eviction", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-26T00:00:00.000Z"));

    expect(await setExKey("", "v", 60)).toBe(false);
    expect(await setExKey("k", "v", 0)).toBe(false);
    expect(await getKey("")).toBeNull();
    await deleteKey("");

    expect(await setExKey("mc:test", "hello", 10)).toBe(true);
    expect(await getKey("mc:test")).toBe("hello");

    vi.advanceTimersByTime(10_001);
    expect(await getKey("mc:test")).toBeNull();

    expect(await setExKey("mc:del", "bye", 60)).toBe(true);
    await deleteKey("mc:del");
    expect(await getKey("mc:del")).toBeNull();

    // Window counter increments, marks limited past maxLimit, and resets after expiry
    const r1 = await incrWindowCounter("mc:rl:1", 60, 2);
    expect(r1).toEqual({ count: 1, limited: false, retryAfterSec: 60, backend: "memory" });
    vi.advanceTimersByTime(15_000);
    const r2 = await incrWindowCounter("mc:rl:1", 60, 2);
    expect(r2).toEqual({ count: 2, limited: false, retryAfterSec: 45, backend: "memory" });
    const r3 = await incrWindowCounter("mc:rl:1", 60, 2);
    expect(r3).toEqual({ count: 3, limited: true, retryAfterSec: 45, backend: "memory" });

    vi.advanceTimersByTime(46_000);
    const r4 = await incrWindowCounter("mc:rl:1", 60, 2);
    expect(r4.count).toBe(1);
    expect(r4.limited).toBe(false);

    // Bounded eviction caps store at 10_000 keys
    await setExKey("oldest-key", "v", 300);
    for (let i = 0; i < 10_005; i++) {
      await setExKey(`k-${i}`, "1", 300);
    }
    expect(await getKey("oldest-key")).toBeNull();
    expect(await getKey("k-10004")).toBe("1");
  });

  it("performs loopback RESP2 AUTH, SELECT, INCR, EXPIRE, TTL, SET EX, GET (chunked/UTF-8), and DEL", async () => {
    const server = await startMockRedisServer({
      expectedAuth: ["op", "s3cr3t!pass"],
      expectedDb: "3",
      chunkedBulk: true,
    });
    try {
      process.env.MISSION_CONTROL_REDIS_URL = `redis://op:${encodeURIComponent("s3cr3t!pass")}@127.0.0.1:${server.port}/3`;
      expect(isSharedRedisConfigured()).toBe(true);
      expect(getSharedStateMode()).toBe("redis");

      expect(await setExKey("mc:utf8", "héllo-🚀", 120)).toBe(true);
      expect(await getKey("mc:utf8")).toBe("héllo-🚀");
      expect(await getKey("mc:missing")).toBeNull();

      const c1 = await incrWindowCounter("mc:win", 90, 2);
      expect(c1).toEqual({ count: 1, limited: false, retryAfterSec: 90, backend: "redis" });
      const c2 = await incrWindowCounter("mc:win", 90, 2);
      expect(c2).toEqual({ count: 2, limited: false, retryAfterSec: 90, backend: "redis" });
      const c3 = await incrWindowCounter("mc:win", 90, 2);
      expect(c3).toEqual({ count: 3, limited: true, retryAfterSec: 90, backend: "redis" });

      await deleteKey("mc:utf8");
      expect(await getKey("mc:utf8")).toBeNull();

      const sentOps = server.commands.map((cmd) => cmd[0]);
      expect(sentOps).toContain("AUTH");
      expect(sentOps).toContain("SELECT");
      expect(sentOps).toContain("INCR");
      expect(sentOps).toContain("EXPIRE");
      expect(sentOps).toContain("TTL");
      expect(sentOps).toContain("SET");
      expect(sentOps).toContain("GET");
      expect(sentOps).toContain("DEL");
    } finally {
      await server.close();
    }
  });

  it("supports password-only AUTH and tolerates unsupported TTL command", async () => {
    const server = await startMockRedisServer({
      expectedAuth: ["only-pass"],
      failTtl: true,
    });
    try {
      process.env.REDIS_URL = `redis://:only-pass@127.0.0.1:${server.port}`;

      const c1 = await incrWindowCounter("mc:notll", 45, 1);
      expect(c1).toEqual({ count: 1, limited: false, retryAfterSec: 45, backend: "redis" });
      const c2 = await incrWindowCounter("mc:notll", 45, 1);
      expect(c2).toEqual({ count: 2, limited: true, retryAfterSec: 45, backend: "redis" });
    } finally {
      await server.close();
    }
  });

  it("falls back to memory on unreachable Redis and logs a single throttled JSON warning in production without leaking secrets", async () => {
    // Grab an ephemeral closed port
    const probe = net.createServer();
    await new Promise<void>((resolve) => probe.listen(0, "127.0.0.1", resolve));
    const closedPort = (probe.address() as net.AddressInfo).port;
    await new Promise<void>((resolve) => probe.close(() => resolve()));

    const secret = "TOP_SECRET_REDIS_PASSWORD_XYZ";
    process.env.MISSION_CONTROL_REDIS_URL = `redis://admin:${secret}@127.0.0.1:${closedPort}/1`;
    (process.env as Record<string, string | undefined>).NODE_ENV = "production";

    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});

    const counter = await incrWindowCounter("mc:down", 60, 5);
    expect(counter.backend).toBe("memory");
    expect(counter.count).toBe(1);

    await setExKey("mc:down:k", "val", 60);
    expect(await getKey("mc:down:k")).toBe("val");
    await deleteKey("mc:down:k");

    // Throttled: only one structured warning emitted inside 60s window
    expect(warnSpy).toHaveBeenCalledTimes(1);
    const loggedLine = String(warnSpy.mock.calls[0]?.[0] ?? "");
    expect(loggedLine).not.toContain(secret);
    expect(loggedLine).not.toContain("redis://");
    const parsed = JSON.parse(loggedLine) as Record<string, unknown>;
    expect(parsed.level).toBe("warn");
    expect(parsed.event).toBe("redis_fallback_to_memory");
    expect(parsed.backend).toBe("memory");
  });

  it("falls back to memory when Redis returns a protocol error response", async () => {
    const server = await startMockRedisServer({ failSet: true });
    try {
      process.env.MISSION_CONTROL_REDIS_URL = `redis://127.0.0.1:${server.port}`;
      expect(await setExKey("mc:err", "fallback-val", 60)).toBe(true);
      // Reading from reachable Redis returns null since SET errored on server
      expect(await getKey("mc:err")).toBeNull();
    } finally {
      await server.close();
    }
  });

  it("reuses one pooled Redis connection across operations, runs atomic Lua EVAL incrWindowCounter, and supports SET NX EX", async () => {
    const server = await startMockRedisServer({ supportEval: true });
    try {
      process.env.MISSION_CONTROL_REDIS_URL = `redis://127.0.0.1:${server.port}`;

      const r1 = await incrWindowCounter("mc:lua:win", 120, 2);
      const r2 = await incrWindowCounter("mc:lua:win", 120, 2);
      const r3 = await incrWindowCounter("mc:lua:win", 120, 2);
      expect(r1).toEqual({ count: 1, limited: false, retryAfterSec: 120, backend: "redis" });
      expect(r2).toEqual({ count: 2, limited: false, retryAfterSec: 120, backend: "redis" });
      expect(r3).toEqual({ count: 3, limited: true, retryAfterSec: 120, backend: "redis" });

      expect(await setNxExKey("mc:totp:step1", "1", 90)).toBe(true);
      expect(await setNxExKey("mc:totp:step1", "1", 90)).toBe(false);
      expect(await setNxExKey("", "1", 90)).toBe(false);
      expect(await setNxExKey("mc:totp:step1", "1", 0)).toBe(false);

      // Pooled connection reused across all 5 commands!
      expect(server.getConnectionCount()).toBe(1);
      expect(server.commands.some((cmd) => cmd[0] === "EVAL")).toBe(true);
    } finally {
      await server.close();
    }
  });

  it("supports setNxExKey in memory mode", async () => {
    expect(await setNxExKey("mc:mem:nx", "1", 60)).toBe(true);
    expect(await setNxExKey("mc:mem:nx", "1", 60)).toBe(false);
  });

  it("throws SharedStateUnavailableError on failClosedInProd reads when Redis is unreachable in production", async () => {
    const probe = net.createServer();
    await new Promise<void>((resolve) => probe.listen(0, "127.0.0.1", resolve));
    const closedPort = (probe.address() as net.AddressInfo).port;
    await new Promise<void>((resolve) => probe.close(() => resolve()));

    const secret = "PROD_STRICT_REDIS_SECRET";
    process.env.MISSION_CONTROL_REDIS_URL = `redis://admin:${secret}@127.0.0.1:${closedPort}/0`;
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});

    // Non-production keeps memory fallback
    (process.env as Record<string, string | undefined>).NODE_ENV = "test";
    expect(await getKey("mc:revoked:sid:abc", { failClosedInProd: true })).toBeNull();

    // Production fails closed
    (process.env as Record<string, string | undefined>).NODE_ENV = "production";
    await expect(
      getKey("mc:revoked:sid:abc", { failClosedInProd: true }),
    ).rejects.toBeInstanceOf(SharedStateUnavailableError);

    expect(warnSpy).toHaveBeenCalledTimes(1);
    const logged = String(warnSpy.mock.calls[0]?.[0] ?? "");
    expect(logged).not.toContain(secret);
    expect(JSON.parse(logged)).toMatchObject({
      level: "warn",
      event: "redis_fail_closed",
      backend: "unavailable",
    });
  });
});
