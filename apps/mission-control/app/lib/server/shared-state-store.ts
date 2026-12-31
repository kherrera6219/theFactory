import fs from "node:fs";
import net from "node:net";
import tls from "node:tls";

const DEFAULT_REDIS_PORT = 6379;
const REDIS_SOCKET_TIMEOUT_MS = 1_500;
const MAX_MEMORY_KEYS = 10_000;
const PROD_FALLBACK_WARN_INTERVAL_MS = 60_000;

const INCR_WINDOW_LUA = [
  "local count = redis.call('INCR', KEYS[1])",
  "if count == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end",
  "local ttl = redis.call('TTL', KEYS[1])",
  "return {count, ttl}",
].join("\n");

export type SharedStateBackend = "redis" | "memory";

export type WindowCounterResult = {
  count: number;
  limited: boolean;
  retryAfterSec: number;
  backend: SharedStateBackend;
};

type ParsedRedisConfig = {
  host: string;
  port: number;
  useTls: boolean;
  username: string | null;
  password: string | null;
  db: number;
  caCert: string | null;
};

const cachedCaCertByPath = new Map<string, string>();

function loadConfiguredRedisCaCert(): string | null {
  const raw =
    process.env.REDIS_CA_CERT?.trim() ||
    process.env.REDIS_TLS_CA_CERT?.trim() ||
    "";
  if (!raw) {
    return null;
  }
  if (raw.includes("-----BEGIN CERTIFICATE-----")) {
    return raw;
  }
  const cached = cachedCaCertByPath.get(raw);
  if (cached !== undefined) {
    return cached;
  }
  try {
    const content = fs.readFileSync(/* turbopackIgnore: true */ raw, "utf8");
    if (content.trim().length > 0) {
      cachedCaCertByPath.set(raw, content);
      return content;
    }
  } catch {
    // Fall through — TLS will either verify against system CAs or fail and degrade.
  }
  return null;
}

function redisConfigKey(config: ParsedRedisConfig): string {
  return [
    config.useTls ? "rediss" : "redis",
    config.username ?? "",
    config.password ?? "",
    config.host,
    String(config.port),
    String(config.db),
    config.caCert ? String(config.caCert.length) : "0",
  ].join("|");
}

type MemoryEntry = {
  value: string;
  expiresAtMs: number;
  counter?: number;
};

type RespValue = string | number | null | RespValue[];
type RespParseResult =
  | { complete: false }
  | { complete: true; value: RespValue; bytesConsumed: number };

export class SharedStateUnavailableError extends Error {
  readonly reason: string;

  constructor(reason: string, message = "Shared state store is unavailable.") {
    super(message);
    this.name = "SharedStateUnavailableError";
    this.reason = reason;
  }
}

class RespProtocolError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "RespProtocolError";
  }
}

const memoryStore = new Map<string, MemoryEntry>();
let lastMemoryPruneMs = -1;
let lastProdFallbackWarnMs = 0;

function getRawRedisUrl(): string {
  return (
    process.env.MISSION_CONTROL_REDIS_URL?.trim() ||
    process.env.REDIS_URL?.trim() ||
    ""
  );
}

function parseRedisConfig(rawUrl: string): ParsedRedisConfig | null {
  if (!rawUrl) {
    return null;
  }
  let parsed: URL;
  try {
    parsed = new URL(rawUrl);
  } catch {
    return null;
  }
  if (parsed.protocol !== "redis:" && parsed.protocol !== "rediss:") {
    return null;
  }
  const host = parsed.hostname;
  if (!host) {
    return null;
  }
  const port = parsed.port ? Number.parseInt(parsed.port, 10) : DEFAULT_REDIS_PORT;
  if (!Number.isInteger(port) || port < 1 || port > 65_535) {
    return null;
  }
  const rawDb = parsed.pathname.replace(/^\/+/, "");
  let db = 0;
  if (rawDb) {
    if (!/^\d+$/.test(rawDb)) {
      return null;
    }
    db = Number.parseInt(rawDb, 10);
  }
  let username: string | null = null;
  let password: string | null = null;
  try {
    username = parsed.username ? decodeURIComponent(parsed.username) : null;
    password = parsed.password ? decodeURIComponent(parsed.password) : null;
  } catch {
    return null;
  }
  return {
    host,
    port,
    useTls: parsed.protocol === "rediss:",
    username,
    password,
    db,
    caCert: parsed.protocol === "rediss:" ? loadConfiguredRedisCaCert() : null,
  };
}

function sanitizeErrorReason(error: unknown): string {
  if (error instanceof RespProtocolError) {
    return "resp_protocol_error";
  }
  if (error && typeof error === "object" && "code" in error) {
    const code = (error as { code?: unknown }).code;
    if (typeof code === "string" && /^[A-Z0-9_]+$/.test(code)) {
      return code;
    }
  }
  if (error instanceof Error && error.message === "redis_timeout") {
    return "redis_timeout";
  }
  return "redis_unavailable";
}

function logProdFallbackWarning(reason: string, nowMs = Date.now()): void {
  if (process.env.NODE_ENV !== "production" || !isSharedRedisConfigured()) {
    return;
  }
  if (lastProdFallbackWarnMs > 0 && nowMs - lastProdFallbackWarnMs < PROD_FALLBACK_WARN_INTERVAL_MS) {
    return;
  }
  lastProdFallbackWarnMs = nowMs;
  console.warn(
    JSON.stringify({
      level: "warn",
      component: "mission-control.shared-state-store",
      event: "redis_fallback_to_memory",
      backend: "memory",
      reason,
      ts: new Date(nowMs).toISOString(),
    }),
  );
}

function encodeRespCommand(args: readonly string[]): Buffer {
  const parts: Buffer[] = [Buffer.from(`*${args.length}\r\n`, "utf8")];
  for (const arg of args) {
    const argBuf = Buffer.from(arg, "utf8");
    parts.push(Buffer.from(`$${argBuf.length}\r\n`, "utf8"), argBuf, Buffer.from("\r\n", "utf8"));
  }
  return Buffer.concat(parts);
}

function parseRespValue(buffer: Buffer, offset = 0): RespParseResult {
  if (offset >= buffer.length) {
    return { complete: false };
  }
  const prefix = String.fromCharCode(buffer[offset]);
  const lineEnd = buffer.indexOf("\r\n", offset + 1);
  if (lineEnd === -1) {
    return { complete: false };
  }
  const line = buffer.toString("utf8", offset + 1, lineEnd);
  const nextOffset = lineEnd + 2;

  if (prefix === "+") {
    return { complete: true, value: line, bytesConsumed: nextOffset - offset };
  }
  if (prefix === "-") {
    throw new RespProtocolError(line || "Redis server returned an error response.");
  }
  if (prefix === ":") {
    const parsedInt = Number.parseInt(line, 10);
    if (!Number.isFinite(parsedInt)) {
      throw new RespProtocolError("Invalid RESP2 integer response.");
    }
    return { complete: true, value: parsedInt, bytesConsumed: nextOffset - offset };
  }
  if (prefix === "$") {
    const byteLen = Number.parseInt(line, 10);
    if (!Number.isFinite(byteLen)) {
      throw new RespProtocolError("Invalid RESP2 bulk string length.");
    }
    if (byteLen < 0) {
      return { complete: true, value: null, bytesConsumed: nextOffset - offset };
    }
    const payloadEnd = nextOffset + byteLen;
    if (buffer.length < payloadEnd + 2) {
      return { complete: false };
    }
    const value = buffer.toString("utf8", nextOffset, payloadEnd);
    return { complete: true, value, bytesConsumed: payloadEnd + 2 - offset };
  }
  if (prefix === "*") {
    const count = Number.parseInt(line, 10);
    if (!Number.isFinite(count)) {
      throw new RespProtocolError("Invalid RESP2 array length.");
    }
    if (count < 0) {
      return { complete: true, value: null, bytesConsumed: nextOffset - offset };
    }
    const items: RespValue[] = [];
    let cursor = nextOffset;
    for (let i = 0; i < count; i++) {
      const parsedItem = parseRespValue(buffer, cursor);
      if (!parsedItem.complete) {
        return { complete: false };
      }
      items.push(parsedItem.value);
      cursor += parsedItem.bytesConsumed;
    }
    return { complete: true, value: items, bytesConsumed: cursor - offset };
  }
  throw new RespProtocolError("Unsupported RESP2 response prefix.");
}

class RedisConnection {
  private readonly socket: net.Socket | tls.TLSSocket;
  private buffer: Buffer = Buffer.alloc(0);
  private pending: {
    resolve: (value: RespValue) => void;
    reject: (error: Error) => void;
  } | null = null;
  private closed = false;
  private fatalError: Error | null = null;

  constructor(config: ParsedRedisConfig) {
    this.socket = config.useTls
      ? tls.connect({
          host: config.host,
          port: config.port,
          servername: config.host,
          ...(config.caCert ? { ca: config.caCert } : {}),
        })
      : net.createConnection({
          host: config.host,
          port: config.port,
        });
    this.socket.setTimeout(REDIS_SOCKET_TIMEOUT_MS);
    if (typeof this.socket.unref === "function") {
      this.socket.unref();
    }
    this.socket.on("data", (chunk: Buffer | string) => {
      const chunkBuf = typeof chunk === "string" ? Buffer.from(chunk, "utf8") : chunk;
      this.buffer = this.buffer.length === 0 ? chunkBuf : Buffer.concat([this.buffer, chunkBuf]);
      this.flushPending();
    });
    this.socket.on("timeout", () => {
      this.fail(new Error("redis_timeout"));
    });
    this.socket.on("error", (err: Error) => {
      this.fail(err);
    });
    this.socket.on("close", () => {
      if (!this.closed) {
        this.fail(new Error("redis_connection_closed"));
      }
    });
  }

  isHealthy(): boolean {
    return !this.closed && this.fatalError === null && !this.socket.destroyed;
  }

  private flushPending(): void {
    if (!this.pending) {
      return;
    }
    let parsed: RespParseResult;
    try {
      parsed = parseRespValue(this.buffer, 0);
    } catch (err) {
      const respErr = err instanceof Error ? err : new RespProtocolError("RESP2 parse failed.");
      // RESP error replies ("-ERR ...") leave the stream framed cleanly; reject
      // the single pending command without destroying the pooled connection.
      if (respErr instanceof RespProtocolError && this.buffer.length > 0 && this.buffer[0] === 0x2d) {
        const lineEnd = this.buffer.indexOf("\r\n");
        if (lineEnd !== -1) {
          this.buffer = this.buffer.subarray(lineEnd + 2);
          const waiter = this.pending;
          this.pending = null;
          waiter.reject(respErr);
          return;
        }
      }
      this.fail(respErr);
      return;
    }
    if (!parsed.complete) {
      return;
    }
    this.buffer = this.buffer.subarray(parsed.bytesConsumed);
    const waiter = this.pending;
    this.pending = null;
    waiter.resolve(parsed.value);
  }

  private fail(error: Error): void {
    if (!this.fatalError) {
      this.fatalError = error;
    }
    if (this.pending) {
      const waiter = this.pending;
      this.pending = null;
      waiter.reject(this.fatalError);
    }
    this.close();
  }

  send(args: readonly string[]): Promise<RespValue> {
    if (this.fatalError || this.closed || this.socket.destroyed) {
      return Promise.reject(this.fatalError ?? new Error("redis_connection_closed"));
    }
    return new Promise<RespValue>((resolve, reject) => {
      this.pending = { resolve, reject };
      try {
        this.socket.write(encodeRespCommand(args));
      } catch (err) {
        this.fail(err instanceof Error ? err : new Error("redis_write_failed"));
      }
    });
  }

  close(): void {
    if (this.closed) {
      return;
    }
    this.closed = true;
    this.socket.destroy();
  }
}

type PooledRedisClient = {
  key: string;
  conn: RedisConnection;
  authenticated: boolean;
  queue: Promise<unknown>;
};

let pooledRedisClient: PooledRedisClient | null = null;

function destroyPooledRedisClient(): void {
  if (!pooledRedisClient) {
    return;
  }
  const current = pooledRedisClient;
  pooledRedisClient = null;
  current.conn.close();
}

async function ensurePooledConnection(config: ParsedRedisConfig): Promise<PooledRedisClient> {
  const key = redisConfigKey(config);
  if (pooledRedisClient && pooledRedisClient.key === key && pooledRedisClient.conn.isHealthy()) {
    return pooledRedisClient;
  }
  destroyPooledRedisClient();
  const client: PooledRedisClient = {
    key,
    conn: new RedisConnection(config),
    authenticated: false,
    queue: Promise.resolve(),
  };
  pooledRedisClient = client;
  return client;
}

async function withRedis<T>(
  config: ParsedRedisConfig,
  operation: (conn: RedisConnection) => Promise<T>,
): Promise<T> {
  const runOnce = async (): Promise<T> => {
    const client = await ensurePooledConnection(config);
    const task = client.queue.then(async () => {
      if (!client.conn.isHealthy()) {
        throw new Error("redis_connection_closed");
      }
      if (!client.authenticated) {
        if (config.password !== null) {
          if (config.username !== null) {
            await client.conn.send(["AUTH", config.username, config.password]);
          } else {
            await client.conn.send(["AUTH", config.password]);
          }
        }
        if (config.db > 0) {
          await client.conn.send(["SELECT", String(config.db)]);
        }
        client.authenticated = true;
      }
      return operation(client.conn);
    });
    client.queue = task.catch(() => undefined);
    return task;
  };

  try {
    return await runOnce();
  } catch (error) {
    // If a stale pooled socket closed between commands, reconnect once cleanly.
    const isSocketReset =
      error instanceof Error &&
      !(error instanceof RespProtocolError) &&
      (error.message === "redis_connection_closed" ||
        ("code" in error && (error as { code?: string }).code === "EPIPE"));
    if (isSocketReset) {
      destroyPooledRedisClient();
      return runOnce();
    }
    if (!(error instanceof RespProtocolError)) {
      destroyPooledRedisClient();
    }
    throw error;
  }
}

function pruneMemoryStore(nowMs: number): void {
  if (memoryStore.size < MAX_MEMORY_KEYS) {
    return;
  }
  if (lastMemoryPruneMs !== nowMs) {
    lastMemoryPruneMs = nowMs;
    for (const [key, entry] of memoryStore) {
      if (entry.expiresAtMs <= nowMs) {
        memoryStore.delete(key);
      }
    }
  }
  while (memoryStore.size >= MAX_MEMORY_KEYS) {
    const oldestKey = memoryStore.keys().next().value;
    if (oldestKey === undefined) break;
    memoryStore.delete(oldestKey);
  }
}

function memorySetEx(key: string, value: string, ttlSec: number, nowMs = Date.now()): void {
  pruneMemoryStore(nowMs);
  memoryStore.delete(key);
  memoryStore.set(key, {
    value,
    expiresAtMs: nowMs + ttlSec * 1_000,
  });
}

function memoryGet(key: string, nowMs = Date.now()): string | null {
  const entry = memoryStore.get(key);
  if (!entry) {
    return null;
  }
  if (entry.expiresAtMs <= nowMs) {
    memoryStore.delete(key);
    return null;
  }
  return entry.value;
}

function memoryIncrWindow(
  key: string,
  windowSec: number,
  maxLimit: number,
  nowMs = Date.now(),
): WindowCounterResult {
  const existing = memoryStore.get(key);
  if (!existing || existing.expiresAtMs <= nowMs) {
    pruneMemoryStore(nowMs);
    memoryStore.delete(key);
    memoryStore.set(key, {
      value: "1",
      counter: 1,
      expiresAtMs: nowMs + windowSec * 1_000,
    });
    return {
      count: 1,
      limited: 1 > maxLimit,
      retryAfterSec: windowSec,
      backend: "memory",
    };
  }
  const nextCount = (existing.counter ?? (Number.parseInt(existing.value, 10) || 0)) + 1;
  existing.counter = nextCount;
  existing.value = String(nextCount);
  const retryAfterSec = Math.max(1, Math.ceil((existing.expiresAtMs - nowMs) / 1_000));
  return {
    count: nextCount,
    limited: nextCount > maxLimit,
    retryAfterSec,
    backend: "memory",
  };
}

export function isSharedRedisConfigured(): boolean {
  return parseRedisConfig(getRawRedisUrl()) !== null;
}

export function getSharedStateMode(): SharedStateBackend {
  return isSharedRedisConfigured() ? "redis" : "memory";
}

function memorySetNxEx(
  key: string,
  value: string,
  ttlSec: number,
  nowMs = Date.now(),
): boolean {
  const existing = memoryStore.get(key);
  if (existing && existing.expiresAtMs > nowMs) {
    return false;
  }
  memorySetEx(key, value, ttlSec, nowMs);
  return true;
}

function isEvalUnsupportedError(error: unknown): boolean {
  if (!(error instanceof RespProtocolError)) {
    return false;
  }
  const msg = error.message.toLowerCase();
  return (
    msg.includes("unsupported command") ||
    msg.includes("unknown command") ||
    msg.includes("noscript")
  );
}

export async function incrWindowCounter(
  key: string,
  windowSec: number,
  maxLimit: number,
): Promise<WindowCounterResult> {
  const safeWindowSec = Math.max(1, Math.floor(windowSec));
  const safeMaxLimit = Math.max(1, Math.floor(maxLimit));
  const config = parseRedisConfig(getRawRedisUrl());
  if (!config) {
    return memoryIncrWindow(key, safeWindowSec, safeMaxLimit);
  }
  try {
    return await withRedis(config, async (conn) => {
      try {
        const evalReply = await conn.send([
          "EVAL",
          INCR_WINDOW_LUA,
          "1",
          key,
          String(safeWindowSec),
        ]);
        if (Array.isArray(evalReply) && evalReply.length >= 2) {
          const count =
            typeof evalReply[0] === "number"
              ? evalReply[0]
              : Number.parseInt(String(evalReply[0]), 10);
          const ttlRaw =
            typeof evalReply[1] === "number"
              ? evalReply[1]
              : Number.parseInt(String(evalReply[1]), 10);
          if (!Number.isFinite(count) || count < 1) {
            throw new RespProtocolError("Unexpected EVAL INCR response.");
          }
          const retryAfterSec =
            Number.isFinite(ttlRaw) && ttlRaw > 0 ? ttlRaw : safeWindowSec;
          return {
            count,
            limited: count > safeMaxLimit,
            retryAfterSec,
            backend: "redis" as const,
          };
        }
      } catch (evalErr) {
        if (!isEvalUnsupportedError(evalErr)) {
          throw evalErr;
        }
      }

      const incrReply = await conn.send(["INCR", key]);
      const count = typeof incrReply === "number" ? incrReply : Number.parseInt(String(incrReply), 10);
      if (!Number.isFinite(count) || count < 1) {
        throw new RespProtocolError("Unexpected INCR response.");
      }
      if (count === 1) {
        await conn.send(["EXPIRE", key, String(safeWindowSec)]);
      }
      let retryAfterSec = safeWindowSec;
      if (count > safeMaxLimit) {
        try {
          const ttlReply = await conn.send(["TTL", key]);
          if (typeof ttlReply === "number" && ttlReply > 0) {
            retryAfterSec = ttlReply;
          }
        } catch {
          retryAfterSec = safeWindowSec;
        }
      }
      return {
        count,
        limited: count > safeMaxLimit,
        retryAfterSec,
        backend: "redis" as const,
      };
    });
  } catch (err) {
    logProdFallbackWarning(sanitizeErrorReason(err));
    return memoryIncrWindow(key, safeWindowSec, safeMaxLimit);
  }
}

export async function setNxExKey(key: string, value: string, ttlSec: number): Promise<boolean> {
  const safeTtlSec = Math.floor(ttlSec);
  if (!key || !Number.isFinite(safeTtlSec) || safeTtlSec <= 0) {
    return false;
  }
  const config = parseRedisConfig(getRawRedisUrl());
  if (!config) {
    return memorySetNxEx(key, value, safeTtlSec);
  }
  try {
    return await withRedis(config, async (conn) => {
      const reply = await conn.send(["SET", key, value, "EX", String(safeTtlSec), "NX"]);
      return reply === "OK";
    });
  } catch (err) {
    logProdFallbackWarning(sanitizeErrorReason(err));
    return memorySetNxEx(key, value, safeTtlSec);
  }
}

export async function setExKey(key: string, value: string, ttlSec: number): Promise<boolean> {
  const safeTtlSec = Math.floor(ttlSec);
  if (!key || !Number.isFinite(safeTtlSec) || safeTtlSec <= 0) {
    return false;
  }
  const config = parseRedisConfig(getRawRedisUrl());
  if (!config) {
    memorySetEx(key, value, safeTtlSec);
    return true;
  }
  try {
    await withRedis(config, async (conn) => {
      await conn.send(["SET", key, value, "EX", String(safeTtlSec)]);
    });
    return true;
  } catch (err) {
    logProdFallbackWarning(sanitizeErrorReason(err));
    memorySetEx(key, value, safeTtlSec);
    return true;
  }
}

export type GetKeyOptions = {
  /**
   * When true and NODE_ENV === "production" with a configured Redis URL,
   * throw SharedStateUnavailableError instead of falling back to an empty
   * in-memory store on Redis outage.
   */
  failClosedInProd?: boolean;
};

function logProdFailClosedWarning(reason: string, nowMs = Date.now()): void {
  if (process.env.NODE_ENV !== "production" || !isSharedRedisConfigured()) {
    return;
  }
  console.warn(
    JSON.stringify({
      level: "warn",
      component: "mission-control.shared-state-store",
      event: "redis_fail_closed",
      backend: "unavailable",
      reason,
      ts: new Date(nowMs).toISOString(),
    }),
  );
}

export async function getKey(key: string, options?: GetKeyOptions): Promise<string | null> {
  if (!key) {
    return null;
  }
  const config = parseRedisConfig(getRawRedisUrl());
  if (!config) {
    return memoryGet(key);
  }
  try {
    return await withRedis(config, async (conn) => {
      const reply = await conn.send(["GET", key]);
      return typeof reply === "string" ? reply : null;
    });
  } catch (err) {
    const reason = sanitizeErrorReason(err);
    if (options?.failClosedInProd && process.env.NODE_ENV === "production") {
      logProdFailClosedWarning(reason);
      throw new SharedStateUnavailableError(reason);
    }
    logProdFallbackWarning(reason);
    return memoryGet(key);
  }
}

export async function deleteKey(key: string): Promise<void> {
  if (!key) {
    return;
  }
  memoryStore.delete(key);
  const config = parseRedisConfig(getRawRedisUrl());
  if (!config) {
    return;
  }
  try {
    await withRedis(config, async (conn) => {
      await conn.send(["DEL", key]);
    });
  } catch (err) {
    logProdFallbackWarning(sanitizeErrorReason(err));
  }
}

export function clearLocalSharedStateForTest(): void {
  destroyPooledRedisClient();
  cachedCaCertByPath.clear();
  memoryStore.clear();
  lastMemoryPruneMs = -1;
  lastProdFallbackWarnMs = 0;
}
