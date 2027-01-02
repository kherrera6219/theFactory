// @vitest-environment node
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

const hoisted = vi.hoisted(() => ({
  userDataDir: "",
  handleMap: new Map<string, (...args: unknown[]) => unknown>(),
}));

vi.mock("electron", () => ({
  app: {
    getPath: () => hoisted.userDataDir || os.tmpdir(),
    getAppPath: () => os.tmpdir(),
    getVersion: () => "3.0.0",
    isPackaged: false,
  },
  dialog: {
    showOpenDialog: vi.fn(),
    showSaveDialog: vi.fn(),
    showMessageBox: vi.fn(() => Promise.resolve({ response: 1 })),
  },
  ipcMain: {
    on: vi.fn(),
    handle: (channel: string, handler: (...args: unknown[]) => unknown) => {
      hoisted.handleMap.set(channel, handler);
    },
  },
  shell: {
    openPath: vi.fn(() => Promise.resolve("")),
    openExternal: vi.fn(),
  },
}));

import * as backendHealth from "./backend-health";
import { resolveActiveRuntimeProvider } from "./backend-health";
import { classifyRuntimeFailure } from "./diagnostics";
import { RUNTIME_IPC_CHANNELS, registerIpcHandlers } from "./ipc-handlers";
import {
  COMPANY_LITE_SLEEPING_SERVICES,
  composeBase,
  embeddedServerEnv,
  readPersistedRuntimeConfigFile,
  stackCommands,
  wslDockerInvocation,
} from "./factory-stack";
import { ExternalDockerDesktopRuntime } from "./runtime-external-docker";
import {
  acquireRuntimeLock,
  classifyTopologyRamEstimate,
  loadRuntimeConfig,
  saveRuntimeConfig,
} from "./runtime-provider";

let tempDirs: string[] = [];

function makeTempDir(): string {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "tf-runtime-prov-"));
  tempDirs.push(dir);
  return dir;
}

afterEach(() => {
  for (const dir of tempDirs) {
    fs.rmSync(dir, { recursive: true, force: true });
  }
  tempDirs = [];
});

describe("factory-stack company-lite & Pillar 1 env forwarding", () => {
  it("keeps full 6-DB default untouched and appends company-lite overlay when opted in", () => {
    const paths = { deployDir: "/app/deploy", envPath: "/data/backend.env" };
    const fullBase = composeBase(paths);
    expect(fullBase.some((a) => a.includes("company-lite"))).toBe(false);

    const liteBase = composeBase(paths, "company-lite");
    expect(liteBase.some((a) => a.includes("docker-compose.company-lite.yaml"))).toBe(true);

    const upCmds = stackCommands("up", paths, "v3.0.0", "company-lite");
    expect(upCmds).toHaveLength(2);
    expect(upCmds[1].slice(-4)).toEqual(["stop", ...COMPANY_LITE_SLEEPING_SERVICES]);
  });

  it("forwards SANDBOX_WORKSPACE_HOST_ROOT into embeddedServerEnv alongside vault/output", () => {
    const env = embeddedServerEnv(
      {
        API_GATEWAY_HOST_PORT: "8100",
        MISSION_OUTPUT_HOST_ROOT: "C:\\Data\\output",
        SANDBOX_WORKSPACE_HOST_ROOT: "C:\\Data\\sandbox-workspace",
      },
      "C:\\Data\\vault\\vault.json",
      "secret-token",
      "win32",
    );
    expect(env.SANDBOX_WORKSPACE_HOST_ROOT).toBe("C:\\Data\\sandbox-workspace");
    expect(env.MISSION_OUTPUT_ROOT).toBe("C:\\Data\\output");

    const leakedPosix = embeddedServerEnv(
      {
        API_GATEWAY_HOST_PORT: "8100",
        SANDBOX_WORKSPACE_HOST_ROOT: "/home/factory-engine/sandbox-workspace",
      },
      "C:\\Data\\vault\\vault.json",
      "secret-token",
      "win32",
    );
    expect(leakedPosix.SANDBOX_WORKSPACE_HOST_ROOT).toBeUndefined();
  });

  it("builds fixed-argv wsl.exe docker invocations without shell interpolation", () => {
    const inv = wslDockerInvocation(["compose", "ps"]);
    expect(inv.command.toLowerCase()).toContain("wsl.exe");
    expect(inv.args).toEqual([
      "--distribution",
      "theFactory-Engine",
      "--user",
      "factory-engine",
      "--",
      "/usr/bin/docker",
      "compose",
      "ps",
    ]);
  });
});

describe("runtime-provider config, locking, RAM estimates & ExternalDockerDesktopRuntime", () => {
  it("defaults missing or corrupt runtime-config.json to external-docker + full", () => {
    const dir = makeTempDir();
    expect(loadRuntimeConfig(dir)).toEqual({
      runtimeKind: "external-docker",
      topologyProfile: "full",
    });
    const corruptPath = path.join(dir, "runtime-config.json");
    fs.writeFileSync(corruptPath, "{not-json");
    expect(readPersistedRuntimeConfigFile(corruptPath)).toEqual({
      runtimeKind: "external-docker",
      topologyProfile: "full",
    });

    const saved = saveRuntimeConfig(dir, {
      runtimeKind: "embedded-wsl2",
      topologyProfile: "company-lite",
    });
    expect(saved.runtimeKind).toBe("embedded-wsl2");
    expect(saved.topologyProfile).toBe("company-lite");
    expect(saved.engineInstallId).toBeTruthy();
    expect(loadRuntimeConfig(dir).topologyProfile).toBe("company-lite");
  });

  it("prevents concurrent conflicting runtime backends via per-installation lock", () => {
    const dir = makeTempDir();
    const lockA = acquireRuntimeLock(dir, "external-docker", process.pid);
    expect(lockA.acquired).toBe(true);

    const conflict = acquireRuntimeLock(dir, "embedded-wsl2", process.pid);
    expect(conflict.acquired).toBe(false);
    expect(conflict.conflictBackend).toBe("external-docker");

    lockA.release();
    const lockB = acquireRuntimeLock(dir, "embedded-wsl2", process.pid);
    expect(lockB.acquired).toBe(true);
    lockB.release();
  });

  it("reports RAM estimates and classifies engine diagnostics accurately", () => {
    const lite = classifyTopologyRamEstimate("company-lite");
    const full = classifyTopologyRamEstimate("full");
    expect(lite.estimatedIdleRamGb).toBeLessThan(full.estimatedIdleRamGb);
    expect(lite.activeDatabases).toContain("Qdrant");
    expect(classifyRuntimeFailure("wsl-missing").category).toBe("missing_wsl");
    expect(classifyRuntimeFailure("daemon-stopped", "No space left on device").category).toBe(
      "disk_exhaustion",
    );
    expect(classifyRuntimeFailure("daemon-stopped", "port is already allocated").category).toBe(
      "port_conflict",
    );
  });

  it("probes and resolves host mounts cleanly in ExternalDockerDesktopRuntime", async () => {
    const dir = makeTempDir();
    const execMock = vi
      .fn()
      .mockResolvedValueOnce({ code: 0, output: "27.4.1\n" })
      .mockResolvedValueOnce({ code: null, output: "ENOENT" })
      .mockResolvedValueOnce({ code: 1, output: "Cannot connect" });

    const runtime = new ExternalDockerDesktopRuntime({ exec: execMock });
    expect((await runtime.probe()).state).toBe("ready");
    expect((await runtime.probe()).state).toBe("cli-missing");
    expect((await runtime.probe()).state).toBe("daemon-stopped");

    const mounts = await runtime.resolveHostMounts({
      userDataDir: dir,
      deployDir: path.join(dir, "deploy"),
      envPath: path.join(dir, "backend.env"),
      tlsMounts: { FACTORY_REDIS_CERTS: "/tls/redis", FACTORY_POSTGRES_CERTS: "/tls/pg" },
    });
    expect(mounts.envOverrides.SANDBOX_WORKSPACE_HOST_ROOT).toBe(
      path.join(dir, "sandbox-workspace"),
    );
    expect(mounts.envOverrides.FACTORY_REDIS_CERTS).toBe("/tls/redis");
    execMock.mockResolvedValue({ code: 0, output: "27.4.1\n" });
    expect(await runtime.provision()).toBe(true);
    expect(await runtime.repair()).toBe(true);
    expect((await runtime.runDocker(["ps"])).code).toBe(0);
  });

  it("enforces trusted sender checks on runtime IPC handlers and resolves embedded-wsl2 provider", () => {
    const dir = makeTempDir();
    hoisted.userDataDir = dir;
    hoisted.handleMap.clear();
    registerIpcHandlers({
      getMainWindow: () => null,
      getStatusWindow: () => null,
      openLogs: () => {},
      getAllowedOrigin: () => "http://127.0.0.1:3100",
    });

    const getHandler = hoisted.handleMap.get(RUNTIME_IPC_CHANNELS.GET_CONFIG);
    const setHandler = hoisted.handleMap.get(RUNTIME_IPC_CHANNELS.SET_CONFIG);
    expect(getHandler).toBeDefined();
    expect(setHandler).toBeDefined();

    const untrustedEvent = { senderFrame: { url: "https://evil.example" } };
    expect(getHandler?.(untrustedEvent)).toBeNull();
    expect(setHandler?.(untrustedEvent, { topologyProfile: "company-lite" })).toBeNull();
    expect(getHandler?.({})).toBeNull();
    expect(setHandler?.({ senderFrame: { url: "http://127.0.0.1:9999/settings" } }, { topologyProfile: "company-lite" })).toBeNull();
    expect(getHandler?.({ senderFrame: { url: "http://localhost:3100/settings" } })).toBeNull();

    const trustedEvent = { senderFrame: { url: "http://127.0.0.1:3100/settings" } };
    const initial = getHandler?.(trustedEvent) as { runtimeKind: string; topologyProfile: string };
    expect(initial.runtimeKind).toBe("external-docker");
    expect(initial.topologyProfile).toBe("full");

    // This build ships no embedded engine, so choosing it is refused and nothing is saved.
    expect(
      setHandler?.(trustedEvent, { runtimeKind: "embedded-wsl2", topologyProfile: "company-lite" }),
    ).toBeNull();
    expect((getHandler?.(trustedEvent) as { runtimeKind: string }).runtimeKind).toBe(
      "external-docker",
    );

    // Invalid non-undefined enum payloads and non-object payloads are rejected cleanly.
    expect(setHandler?.(trustedEvent, { runtimeKind: "podman" })).toBeNull();
    expect(setHandler?.(trustedEvent, { runtimeKind: 123 })).toBeNull();
    expect(setHandler?.(trustedEvent, { topologyProfile: "minimal" })).toBeNull();
    expect(setHandler?.(trustedEvent, { topologyProfile: null })).toBeNull();
    expect(setHandler?.(trustedEvent, null)).toBeNull();
    expect((getHandler?.(trustedEvent) as { topologyProfile: string }).topologyProfile).toBe(
      "full",
    );

    // When embedded engine is available, SET_CONFIG accepts embedded-wsl2 and persists it.
    const embeddedSpy = vi.spyOn(backendHealth, "isEmbeddedEngineAvailable").mockReturnValue(true);
    try {
      const enabled = setHandler?.(trustedEvent, {
        runtimeKind: "embedded-wsl2",
        topologyProfile: "company-lite",
      }) as {
        runtimeKind: string;
        topologyProfile: string;
        embeddedEngineAvailable: boolean;
      };
      expect(enabled.runtimeKind).toBe("embedded-wsl2");
      expect(enabled.topologyProfile).toBe("company-lite");
      expect(enabled.embeddedEngineAvailable).toBe(true);
    } finally {
      embeddedSpy.mockRestore();
    }

    // A config saved by an earlier version still resolves to its own provider.
    saveRuntimeConfig(dir, { runtimeKind: "embedded-wsl2", topologyProfile: "company-lite" });
    expect(resolveActiveRuntimeProvider().provider.kind).toBe("embedded-wsl2");

    const reverted = setHandler?.(trustedEvent, {
      runtimeKind: "external-docker",
      topologyProfile: "full",
    }) as { runtimeKind: string; topologyProfile: string };
    expect(reverted.runtimeKind).toBe("external-docker");
    expect(resolveActiveRuntimeProvider().provider.kind).toBe("external-docker");

    // FS persistence errors are caught and return null without leaking raw paths.
    const blockingFile = path.join(dir, "not-a-dir");
    fs.writeFileSync(blockingFile, "block");
    hoisted.userDataDir = blockingFile;
    const errSpy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    try {
      expect(setHandler?.(trustedEvent, { topologyProfile: "company-lite" })).toBeNull();
      expect(errSpy).toHaveBeenCalled();
    } finally {
      errSpy.mockRestore();
      hoisted.userDataDir = dir;
    }

    hoisted.handleMap.clear();
    registerIpcHandlers({
      getMainWindow: () => null,
      getStatusWindow: () => null,
      openLogs: () => {},
      getAllowedOrigin: () => null,
    });
    expect(hoisted.handleMap.get(RUNTIME_IPC_CHANNELS.GET_CONFIG)?.(trustedEvent)).toBeNull();
    expect(
      hoisted.handleMap.get(RUNTIME_IPC_CHANNELS.SET_CONFIG)?.(trustedEvent, {
        topologyProfile: "company-lite",
      }),
    ).toBeNull();
  });
});
