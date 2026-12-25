// @vitest-environment node
import { EventEmitter } from "node:events";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const hoisted = vi.hoisted(() => ({
  userDataDir: "",
  appPath: "",
  spawnMock: vi.fn(),
  onBeforeSendHeadersMock: vi.fn(),
  recordProcessIncidentMock: vi.fn(),
  createServerMock: vi.fn(),
  safeStorageMock: {
    isEncryptionAvailable: vi.fn(() => true),
    encryptString: vi.fn((value: string) => Buffer.from(`enc:${value}`, "utf-8")),
    decryptString: vi.fn((buf: Buffer) => buf.toString("utf-8").replace(/^enc:/, "")),
  },
}));

vi.mock("child_process", () => ({
  spawn: (...args: unknown[]) => hoisted.spawnMock(...args),
}));

vi.mock("net", () => ({
  createServer: () => hoisted.createServerMock(),
}));

vi.mock("electron", () => ({
  app: {
    getPath: (name: string) => (name === "userData" ? hoisted.userDataDir : hoisted.userDataDir),
    getAppPath: () => hoisted.appPath,
  },
  safeStorage: hoisted.safeStorageMock,
  session: {
    defaultSession: {
      webRequest: {
        onBeforeSendHeaders: (...args: unknown[]) => hoisted.onBeforeSendHeadersMock(...args),
      },
    },
  },
}));

vi.mock("./diagnostics", () => ({
  recordProcessIncident: (...args: unknown[]) => hoisted.recordProcessIncidentMock(...args),
}));

import {
  DEFAULT_EMBEDDED_PORT,
  createEmbeddedServerController,
  embeddedServerConfig,
  installDesktopAuthHeaderInterceptor,
  resolveDesktopAdminKey,
  stableEmbeddedPort,
  standaloneServerPath,
  userDataEnvPath,
} from "./preview-auth";

type BeforeSendHandler = (
  details: {
    url: string;
    resourceType?: string;
    frame?: { parent?: object | null };
    requestHeaders: Record<string, string>;
  },
  callback: (response: { requestHeaders: Record<string, string> }) => void,
) => void;

class FakeChildProcess extends EventEmitter {
  stdout = new EventEmitter();
  stderr = new EventEmitter();
  killed = false;
  kill = vi.fn(() => {
    this.killed = true;
    return true;
  });
}

function makeServerStub(behavior: (port: number) => { ok: boolean; boundPort?: number }) {
  return () => {
    const emitter = new EventEmitter() as EventEmitter & {
      unref: ReturnType<typeof vi.fn>;
      listen: (port: number, host: string, cb?: () => void) => void;
      address: () => { port: number } | null;
      close: (cb?: () => void) => void;
    };
    let boundPort = 0;
    emitter.unref = vi.fn();
    emitter.address = () => (boundPort > 0 ? { port: boundPort } : null);
    emitter.close = (cb?: () => void) => {
      cb?.();
    };
    emitter.listen = (port: number, _host: string, cb?: () => void) => {
      const outcome = behavior(port);
      if (outcome.ok) {
        boundPort = outcome.boundPort ?? port;
        cb?.();
      } else {
        emitter.emit("error", new Error("EADDRINUSE"));
      }
    };
    return emitter;
  };
}

let tempDirs: string[] = [];

beforeEach(() => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "tf-preview-auth-"));
  tempDirs.push(dir);
  hoisted.userDataDir = dir;
  hoisted.appPath = path.join(dir, "app");
  fs.mkdirSync(hoisted.appPath, { recursive: true });
  hoisted.safeStorageMock.isEncryptionAvailable.mockReturnValue(true);
  hoisted.createServerMock.mockImplementation(
    makeServerStub((port) => ({ ok: true, boundPort: port === 0 ? 55123 : port })),
  );
  vi.spyOn(console, "log").mockImplementation(() => {});
  vi.spyOn(console, "error").mockImplementation(() => {});
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.clearAllMocks();
  for (const dir of tempDirs) {
    fs.rmSync(dir, { recursive: true, force: true });
  }
  tempDirs = [];
});

const VALID_HEX_KEY = "a".repeat(64);
const VALID_HEX_KEY_2 = "b".repeat(64);

describe("userDataEnvPath & standaloneServerPath", () => {
  it("resolves backend.env inside userData", () => {
    expect(userDataEnvPath()).toBe(path.join(hoisted.userDataDir, "backend.env"));
  });

  it("returns the first existing standalone server candidate or falls back to the first candidate", () => {
    const fallback = standaloneServerPath();
    expect(fallback).toContain(path.join(".next", "standalone", "server.js"));

    const existing = path.join(hoisted.appPath, ".next", "standalone", "server.js");
    fs.mkdirSync(path.dirname(existing), { recursive: true });
    fs.writeFileSync(existing, "// stub");
    expect(standaloneServerPath()).toBe(existing);
  });
});

describe("stableEmbeddedPort", () => {
  it("persists and returns the default port on first launch", async () => {
    const port = await stableEmbeddedPort();
    expect(port).toBe(DEFAULT_EMBEDDED_PORT);
    const saved = JSON.parse(
      fs.readFileSync(path.join(hoisted.userDataDir, "embedded-port.json"), "utf-8"),
    ) as { port: number };
    expect(saved.port).toBe(DEFAULT_EMBEDDED_PORT);
  });

  it("reuses a valid stored port without rewriting the file", async () => {
    const portFile = path.join(hoisted.userDataDir, "embedded-port.json");
    fs.writeFileSync(portFile, JSON.stringify({ port: 48123 }));
    const writeSpy = vi.spyOn(fs, "writeFileSync");

    const port = await stableEmbeddedPort();
    expect(port).toBe(48123);
    expect(writeSpy).not.toHaveBeenCalled();
  });

  it("ignores corrupted or out-of-range stored ports and falls back to default", async () => {
    const portFile = path.join(hoisted.userDataDir, "embedded-port.json");
    fs.writeFileSync(portFile, "{not-json");
    expect(await stableEmbeddedPort()).toBe(DEFAULT_EMBEDDED_PORT);

    fs.writeFileSync(portFile, JSON.stringify({ port: 80 }));
    expect(await stableEmbeddedPort()).toBe(DEFAULT_EMBEDDED_PORT);
  });

  it("falls back to a free port when stored and default ports are taken", async () => {
    const portFile = path.join(hoisted.userDataDir, "embedded-port.json");
    fs.writeFileSync(portFile, JSON.stringify({ port: 49111 }));
    hoisted.createServerMock.mockImplementation(
      makeServerStub((port) =>
        port === 0 ? { ok: true, boundPort: 56789 } : { ok: false },
      ),
    );

    const port = await stableEmbeddedPort();
    expect(port).toBe(56789);
    const saved = JSON.parse(fs.readFileSync(portFile, "utf-8")) as { port: number };
    expect(saved.port).toBe(56789);
  });

  it("rejects when the probe address cannot be determined", async () => {
    hoisted.createServerMock.mockImplementation(() => {
      const emitter = new EventEmitter() as EventEmitter & {
        unref: ReturnType<typeof vi.fn>;
        listen: (port: number, host: string, cb?: () => void) => void;
        address: () => null;
        close: (cb?: () => void) => void;
      };
      emitter.unref = vi.fn();
      emitter.address = () => null;
      emitter.close = (cb?: () => void) => cb?.();
      emitter.listen = (port: number, _host: string, cb?: () => void) => {
        if (port === 0) cb?.();
        else emitter.emit("error", new Error("EADDRINUSE"));
      };
      return emitter;
    });

    await expect(stableEmbeddedPort()).rejects.toThrow("Unable to determine a free port");
  });
});

describe("resolveDesktopAdminKey & embeddedServerConfig", () => {
  it("migrates plaintext MISSION_CONTROL_ADMIN_KEY into safeStorage and logs migration", () => {
    const envPath = userDataEnvPath();
    fs.writeFileSync(envPath, `MISSION_CONTROL_ADMIN_KEY=${VALID_HEX_KEY}\nAPI_GATEWAY_HOST_PORT=8100\n`);
    const logLine = vi.fn();

    expect(resolveDesktopAdminKey(logLine)).toBe(VALID_HEX_KEY);
    expect(logLine).toHaveBeenCalledWith(
      "migrated MISSION_CONTROL_ADMIN_KEY from backend.env into OS safeStorage",
    );
    expect(fs.readFileSync(envPath, "utf-8")).toContain("MISSION_CONTROL_ADMIN_KEY=\n");

    logLine.mockClear();
    expect(resolveDesktopAdminKey(logLine)).toBe(VALID_HEX_KEY);
    expect(logLine).not.toHaveBeenCalled();
  });

  it("falls back to plaintext env key when safeStorage encryption is unavailable", () => {
    hoisted.safeStorageMock.isEncryptionAvailable.mockReturnValue(false);
    fs.writeFileSync(userDataEnvPath(), `MISSION_CONTROL_ADMIN_KEY=${VALID_HEX_KEY_2}\n`);
    const logLine = vi.fn();

    expect(resolveDesktopAdminKey(logLine)).toBe(VALID_HEX_KEY_2);
    expect(logLine).not.toHaveBeenCalled();
  });

  it("returns undefined when no key is configured", () => {
    expect(resolveDesktopAdminKey(vi.fn())).toBeUndefined();
  });

  it("returns {} when backend.env is missing and builds full config when present", () => {
    const logLine = vi.fn();
    expect(embeddedServerConfig(logLine, "tok-1")).toEqual({});

    fs.writeFileSync(
      userDataEnvPath(),
      `API_GATEWAY_HOST_PORT=9100\nMISSION_CONTROL_ADMIN_KEY=${VALID_HEX_KEY}\n`,
    );
    const config = embeddedServerConfig(logLine, "tok-1");
    expect(config.MISSION_API_BASE_URL).toBe("http://localhost:9100");
    expect(config.MISSION_CONTROL_DESKTOP_TOKEN).toBe("tok-1");
    expect(config.MISSION_CONTROL_ADMIN_KEY).toBe(VALID_HEX_KEY);
    expect(config.VAULT_DATA_PATH).toBe(path.join(hoisted.userDataDir, "vault", "vault.json"));
    expect(fs.existsSync(path.join(hoisted.userDataDir, "vault"))).toBe(true);
  });

  it("omits MISSION_CONTROL_ADMIN_KEY from embeddedServerConfig when absent", () => {
    fs.writeFileSync(userDataEnvPath(), "API_GATEWAY_HOST_PORT=8100\n");
    const config = embeddedServerConfig(vi.fn(), "tok-2");
    expect(config.MISSION_CONTROL_ADMIN_KEY).toBeUndefined();
    expect(config.MISSION_CONTROL_DESKTOP_TOKEN).toBe("tok-2");
  });
});

describe("installDesktopAuthHeaderInterceptor", () => {
  function installAndGetHandler(baseUrl = "http://localhost:47631", token = "secret-token") {
    installDesktopAuthHeaderInterceptor(baseUrl, token);
    expect(hoisted.onBeforeSendHeadersMock).toHaveBeenCalledWith(
      { urls: [`${baseUrl}/*`] },
      expect.any(Function),
    );
    return hoisted.onBeforeSendHeadersMock.mock.calls.at(-1)?.[1] as BeforeSendHandler;
  }

  function invoke(
    handler: BeforeSendHandler,
    details: Parameters<BeforeSendHandler>[0],
  ): Record<string, string> {
    let headers: Record<string, string> = {};
    handler(details, (res) => {
      headers = res.requestHeaders;
    });
    return headers;
  }

  it("injects X-Desktop-Auth on normal main-frame app requests", () => {
    const handler = installAndGetHandler();
    expect(
      invoke(handler, {
        url: "http://localhost:47631/api/missions",
        resourceType: "xhr",
        requestHeaders: { Accept: "application/json" },
      }),
    ).toEqual({
      Accept: "application/json",
      "X-Desktop-Auth": "secret-token",
    });

    expect(
      invoke(handler, {
        url: "http://localhost:47631/api/local/preview-status",
        resourceType: "mainFrame",
        requestHeaders: {},
      }),
    ).toEqual({ "X-Desktop-Auth": "secret-token" });
  });

  it("excludes exact /api/local/preview, subpaths, duplicate slashes, subFrame, parent frame, and malformed URLs", () => {
    const handler = installAndGetHandler();
    const baseHeaders = { Accept: "*/*" };

    const excludedCases: Array<Parameters<BeforeSendHandler>[0]> = [
      { url: "http://localhost:47631/api/local/preview", requestHeaders: baseHeaders },
      { url: "http://localhost:47631/api/local/preview/index.html", requestHeaders: baseHeaders },
      { url: "http://localhost:47631//api//local//preview", requestHeaders: baseHeaders },
      { url: "http://localhost:47631//api//local//preview//bundle.js", requestHeaders: baseHeaders },
      {
        url: "http://localhost:47631/api/missions",
        resourceType: "subFrame",
        requestHeaders: baseHeaders,
      },
      {
        url: "http://localhost:47631/api/missions",
        resourceType: "xhr",
        frame: { parent: {} },
        requestHeaders: baseHeaders,
      },
      { url: "not a valid url", requestHeaders: baseHeaders },
    ];

    for (const details of excludedCases) {
      expect(invoke(handler, details)).toEqual(baseHeaders);
      expect(invoke(handler, details)).not.toHaveProperty("X-Desktop-Auth");
    }
  });
});

describe("createEmbeddedServerController", () => {
  function writeStubServer(): string {
    const serverPath = path.join(hoisted.appPath, ".next", "standalone", "server.js");
    fs.mkdirSync(path.dirname(serverPath), { recursive: true });
    fs.writeFileSync(serverPath, "// stub server");
    return serverPath;
  }

  it("throws when the standalone server file does not exist", async () => {
    vi.spyOn(fs, "existsSync").mockReturnValue(false);
    const controller = createEmbeddedServerController({ logLine: vi.fn(), isQuitting: () => false });
    await expect(controller.start()).rejects.toThrow("Embedded Next.js server not found");
  });

  it("starts cleanly, retries transient fetch failures, injects desktop token, and stops child", async () => {
    const serverPath = writeStubServer();
    const child = new FakeChildProcess();
    hoisted.spawnMock.mockReturnValue(child);
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockRejectedValueOnce(new Error("ECONNREFUSED"))
      .mockResolvedValueOnce({ status: 503 } as Response)
      .mockResolvedValueOnce({ status: 200 } as Response);
    vi.stubGlobal("fetch", fetchMock);

    vi.useFakeTimers();
    const controller = createEmbeddedServerController({ logLine: vi.fn(), isQuitting: () => false });
    const startPromise = controller.start();

    await vi.advanceTimersByTimeAsync(1_000);
    const url = await startPromise;

    expect(url).toBe(`http://localhost:${DEFAULT_EMBEDDED_PORT}`);
    expect(hoisted.spawnMock).toHaveBeenCalledWith(
      process.execPath,
      [serverPath],
      expect.objectContaining({
        cwd: path.dirname(serverPath),
        windowsHide: true,
        env: expect.objectContaining({
          PORT: String(DEFAULT_EMBEDDED_PORT),
          HOSTNAME: "localhost",
          NODE_ENV: "production",
          ELECTRON_RUN_AS_NODE: "1",
          MISSION_CONTROL_DESKTOP_TOKEN: expect.stringMatching(/^[0-9a-f]{64}$/),
        }),
      }),
    );

    child.stdout.emit("data", Buffer.from("listening\n"));
    child.stderr.emit("data", Buffer.from("warn\n"));

    controller.stop();
    expect(child.kill).toHaveBeenCalledTimes(1);
    controller.stop();
    expect(child.kill).toHaveBeenCalledTimes(1);
  });

  it("fast-fails immediately on child error without waiting 20s", async () => {
    writeStubServer();
    const child = new FakeChildProcess();
    hoisted.spawnMock.mockReturnValue(child);
    vi.stubGlobal("fetch", vi.fn<typeof fetch>(() => new Promise(() => {})));

    const controller = createEmbeddedServerController({ logLine: vi.fn(), isQuitting: () => false });
    const startedAt = Date.now();
    const startPromise = controller.start();
    setTimeout(() => child.emit("error", new Error("ENOENT")), 10);

    await expect(startPromise).rejects.toThrow(
      "Mission Control's built-in server could not start (ENOENT).",
    );
    expect(Date.now() - startedAt).toBeLessThan(2_000);
  });

  it("fast-fails immediately on premature child exit and records unexpected non-zero incidents", async () => {
    writeStubServer();
    const child = new FakeChildProcess();
    hoisted.spawnMock.mockReturnValue(child);
    vi.stubGlobal("fetch", vi.fn<typeof fetch>(() => new Promise(() => {})));
    const logLine = vi.fn();

    const controller = createEmbeddedServerController({ logLine, isQuitting: () => false });
    const startedAt = Date.now();
    const startPromise = controller.start();
    setTimeout(() => child.emit("exit", 1, null), 10);

    await expect(startPromise).rejects.toThrow("exited prematurely with code 1");
    expect(Date.now() - startedAt).toBeLessThan(2_000);
    expect(logLine).toHaveBeenCalledWith("embedded server exited unexpectedly with code 1");
    expect(hoisted.recordProcessIncidentMock).toHaveBeenCalledWith("embedded-server-exit", {
      exitCode: 1,
    });
  });

  it("reports signal exits without recording an incident when quitting", async () => {
    writeStubServer();
    const child = new FakeChildProcess();
    hoisted.spawnMock.mockReturnValue(child);
    vi.stubGlobal("fetch", vi.fn<typeof fetch>(() => new Promise(() => {})));
    const logLine = vi.fn();

    const controller = createEmbeddedServerController({ logLine, isQuitting: () => true });
    const startPromise = controller.start();
    setTimeout(() => child.emit("exit", null, "SIGTERM"), 10);

    await expect(startPromise).rejects.toThrow("exited prematurely with signal SIGTERM");
    expect(logLine).not.toHaveBeenCalled();
    expect(hoisted.recordProcessIncidentMock).not.toHaveBeenCalled();
  });

  it("times out cleanly when the server never responds", async () => {
    writeStubServer();
    const child = new FakeChildProcess();
    hoisted.spawnMock.mockReturnValue(child);
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>(() => Promise.reject(new Error("ECONNREFUSED"))),
    );

    vi.useFakeTimers();
    const controller = createEmbeddedServerController({ logLine: vi.fn(), isQuitting: () => false });
    const expectation = expect(controller.start()).rejects.toThrow(
      "Embedded Next.js server did not become ready in time.",
    );
    await vi.advanceTimersByTimeAsync(21_000);
    await expectation;
  });
});
