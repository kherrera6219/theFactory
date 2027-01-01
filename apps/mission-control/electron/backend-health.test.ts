// @vitest-environment node
import { EventEmitter } from "node:events";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const hoisted = vi.hoisted(() => ({
  userDataDir: "",
  appPath: "",
  resourcesPath: "",
  isPackaged: true,
  appVersion: "2.8.0",
  spawnMock: vi.fn(),
  showMessageBoxMock: vi.fn(),
  openExternalMock: vi.fn(() => Promise.resolve()),
  resolveDesktopAdminKeyMock: vi.fn<() => string | undefined>(() => "a".repeat(64)),
  desktopTlsMountsMock: vi.fn(() => ({ TLS_CA_PATH: "/tls/ca.pem" })),
  backfillMissingEnvSecretsMock: vi.fn(() => []),
  generateEnvFileMock: vi.fn(),
  upsertEnvValuesMock: vi.fn(),
  releaseModelDefaultsMock: vi.fn(() => ({ DEFAULT_LLM_MODEL: "gemini-4-neon" })),
}));

vi.mock("child_process", () => ({
  spawn: (...args: unknown[]) => hoisted.spawnMock(...args),
}));

vi.mock("electron", () => ({
  app: {
    get isPackaged() {
      return hoisted.isPackaged;
    },
    getPath: () => hoisted.userDataDir,
    getAppPath: () => hoisted.appPath,
    getVersion: () => hoisted.appVersion,
  },
  dialog: {
    showMessageBox: (...args: unknown[]) => hoisted.showMessageBoxMock(...args),
  },
  shell: {
    openExternal: (...args: unknown[]) =>
      (hoisted.openExternalMock as (...a: unknown[]) => unknown)(...args),
  },
}));

vi.mock("./preview-auth", () => ({
  userDataEnvPath: () => path.join(hoisted.userDataDir, "backend.env"),
  resolveDesktopAdminKey: (...args: unknown[]) =>
    (hoisted.resolveDesktopAdminKeyMock as (...a: unknown[]) => string | undefined)(...args),
}));

vi.mock("./tls-certs", () => ({
  desktopTlsMounts: (...args: unknown[]) =>
    (hoisted.desktopTlsMountsMock as (...a: unknown[]) => Record<string, string>)(...args),
}));

vi.mock("./env-generator", () => ({
  backfillMissingEnvSecrets: (...args: unknown[]) =>
    (hoisted.backfillMissingEnvSecretsMock as (...a: unknown[]) => unknown)(...args),
  generateEnvFile: (...args: unknown[]) => hoisted.generateEnvFileMock(...args),
  upsertEnvValues: (...args: unknown[]) =>
    (hoisted.upsertEnvValuesMock as (...a: unknown[]) => unknown)(...args),
  releaseModelDefaults: (...args: unknown[]) =>
    (hoisted.releaseModelDefaultsMock as (...a: unknown[]) => unknown)(...args),
}));

import {
  createBackendHealthController,
  isBackendReady,
  type BackendHealthDeps,
} from "./backend-health";
import { imagesToPull, localImageCandidates, sandboxRetags } from "./factory-stack";
import type { TrayController } from "./tray";

type DockerResponder = (
  args: string[],
  env?: Record<string, string | undefined>,
) => {
  code?: number | null;
  stdout?: string[];
  stderr?: string[];
  error?: Error;
};

function installDockerMock(responder: DockerResponder) {
  hoisted.spawnMock.mockImplementation(
    (_cmd: string, args: string[], opts?: { env?: Record<string, string | undefined> }) => {
      const child = new EventEmitter() as EventEmitter & {
        stdout: EventEmitter;
        stderr: EventEmitter;
      };
      child.stdout = new EventEmitter();
      child.stderr = new EventEmitter();
      queueMicrotask(() => {
        const res = responder(args, opts?.env);
        for (const line of res.stdout ?? []) {
          child.stdout.emit("data", Buffer.from(`${line}\n`));
        }
        for (const line of res.stderr ?? []) {
          child.stderr.emit("data", Buffer.from(`${line}\n`));
        }
        if (res.error) {
          child.emit("error", res.error);
        } else {
          child.emit("exit", res.code ?? 0);
        }
      });
      return child;
    },
  );
}

function makeTray(): TrayController & {
  setHealth: ReturnType<typeof vi.fn<TrayController["setHealth"]>>;
  setBusy: ReturnType<typeof vi.fn<TrayController["setBusy"]>>;
} {
  return {
    setHealth: vi.fn<TrayController["setHealth"]>(),
    setBusy: vi.fn<TrayController["setBusy"]>(),
    refresh: vi.fn(),
    destroy: vi.fn(),
  };
}

function makeDeps(overrides: Partial<BackendHealthDeps> = {}) {
  const tray = makeTray();
  const deps: BackendHealthDeps = {
    logLine: vi.fn(),
    getTray: () => tray,
    showStatusWindow: vi.fn(),
    hideStatusWindow: vi.fn(),
    resetStatus: vi.fn(),
    report: vi.fn(),
    stepReport: vi.fn(),
    runFirstRunWizard: vi.fn(() => Promise.resolve({ gemini: "gk" })),
    ...overrides,
  };
  return { deps, tray };
}

let tempDirs: string[] = [];
const originalResourcesPath = Object.getOwnPropertyDescriptor(process, "resourcesPath");

function setupDeployAndTemplate(options: { withEnv?: boolean; withTemplate?: boolean } = {}) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "tf-backend-health-"));
  tempDirs.push(root);
  hoisted.userDataDir = path.join(root, "userData");
  hoisted.appPath = path.join(root, "app", "ui");
  hoisted.resourcesPath = path.join(root, "resources");
  fs.mkdirSync(hoisted.userDataDir, { recursive: true });
  fs.mkdirSync(path.join(hoisted.resourcesPath, "deploy"), { recursive: true });
  Object.defineProperty(process, "resourcesPath", {
    value: hoisted.resourcesPath,
    configurable: true,
    writable: true,
  });
  if (options.withTemplate !== false) {
    fs.writeFileSync(path.join(hoisted.resourcesPath, ".env.example"), "DEFAULT_LLM_MODEL=old\n");
  }
  if (options.withEnv) {
    fs.writeFileSync(
      path.join(hoisted.userDataDir, "backend.env"),
      "API_GATEWAY_HOST_PORT=8100\n",
    );
  }
  return root;
}

beforeEach(() => {
  hoisted.isPackaged = true;
  hoisted.appVersion = "2.8.0";
  hoisted.resolveDesktopAdminKeyMock.mockReturnValue("a".repeat(64));
  setupDeployAndTemplate();
  vi.spyOn(console, "warn").mockImplementation(() => {});
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
  if (originalResourcesPath) {
    Object.defineProperty(process, "resourcesPath", originalResourcesPath);
  }
  for (const dir of tempDirs) {
    fs.rmSync(dir, { recursive: true, force: true });
  }
  tempDirs = [];
});

describe("isBackendReady", () => {
  it("returns true when readyz is ok, false on non-ok or error, and reads backend.env port", async () => {
    fs.writeFileSync(
      path.join(hoisted.userDataDir, "backend.env"),
      "API_GATEWAY_HOST_PORT=9200\n",
    );
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce({ ok: true } as Response)
      .mockResolvedValueOnce({ ok: false } as Response)
      .mockRejectedValueOnce(new Error("ECONNREFUSED"));
    vi.stubGlobal("fetch", fetchMock);

    expect(await isBackendReady()).toBe(true);
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:9200/readyz",
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );
    expect(await isBackendReady()).toBe(false);
    expect(await isBackendReady()).toBe(false);
  });
});

describe("createBackendHealthController.ensureBackendReady", () => {
  it("returns true immediately when backend is already ready", async () => {
    vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockResolvedValue({ ok: true } as Response));
    const { deps, tray } = makeDeps();
    const ctrl = createBackendHealthController(deps);

    expect(await ctrl.ensureBackendReady({ interactive: true })).toBe(true);
    expect(tray.setHealth).toHaveBeenCalledWith("running");
    expect(deps.showStatusWindow).not.toHaveBeenCalled();
  });

  it("shows dev stack dialog and returns false when unpackaged", async () => {
    hoisted.isPackaged = false;
    vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockRejectedValue(new Error("down")));
    const { deps } = makeDeps();
    const ctrl = createBackendHealthController(deps);

    expect(await ctrl.ensureBackendReady({ interactive: true })).toBe(false);
    expect(hoisted.showMessageBoxMock).toHaveBeenCalledWith(
      expect.objectContaining({ title: "Backend not running" }),
    );
  });

  it("guides missing Docker Desktop, opens download link, retries, and allows quitting", async () => {
    vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockRejectedValue(new Error("down")));
    installDockerMock(() => ({ error: new Error("ENOENT docker") }));
    hoisted.showMessageBoxMock
      .mockResolvedValueOnce({ response: 0 }) // Get Docker Desktop
      .mockResolvedValueOnce({ response: 2 }); // Quit

    const { deps, tray } = makeDeps();
    const ctrl = createBackendHealthController(deps);

    expect(await ctrl.ensureBackendReady({ interactive: true })).toBe(false);
    expect(deps.showStatusWindow).toHaveBeenCalledTimes(1);
    expect(hoisted.openExternalMock).toHaveBeenCalledWith(
      "https://docs.docker.com/desktop/setup/install/windows-install/",
    );
    expect(tray.setBusy).toHaveBeenCalledWith("Factory starting…");
    expect(tray.setBusy).toHaveBeenLastCalledWith(null);
  });

  it("retries when Docker is not running and stops on Quit", async () => {
    vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockRejectedValue(new Error("down")));
    installDockerMock(() => ({ code: 1, stderr: ["daemon down"] }));
    hoisted.showMessageBoxMock
      .mockResolvedValueOnce({ response: 0 }) // Retry
      .mockResolvedValueOnce({ response: 1 }); // Quit

    const { deps, tray } = makeDeps();
    const ctrl = createBackendHealthController(deps);

    expect(await ctrl.ensureBackendReady({ interactive: false })).toBe(false);
    expect(deps.showStatusWindow).not.toHaveBeenCalled();
    expect(hoisted.showMessageBoxMock).toHaveBeenCalledTimes(2);
    expect(tray.setBusy).toHaveBeenLastCalledWith(null);
  });

  it("reports failure when backend.env and .env.example are both missing", async () => {
    setupDeployAndTemplate({ withEnv: false, withTemplate: false });
    vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockRejectedValue(new Error("down")));
    installDockerMock(() => ({ code: 0, stdout: ["27.0.0"] }));

    const { deps, tray } = makeDeps();
    const ctrl = createBackendHealthController(deps);

    expect(await ctrl.ensureBackendReady({ interactive: true })).toBe(false);
    expect(deps.report).toHaveBeenCalledWith(
      expect.objectContaining({
        step: "configure",
        failed: true,
        detail: "Bundled configuration template is missing.",
      }),
    );
    expect(tray.setBusy).toHaveBeenLastCalledWith(null);
  });

  it("releases tray busy state when the first-run wizard rejects", async () => {
    vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockRejectedValue(new Error("down")));
    installDockerMock(() => ({ code: 0, stdout: ["27.0.0"] }));
    const { deps, tray } = makeDeps({
      runFirstRunWizard: vi.fn(() => Promise.reject(new Error("cancelled"))),
    });
    const ctrl = createBackendHealthController(deps);

    await expect(ctrl.ensureBackendReady({ interactive: true })).rejects.toThrow("cancelled");
    expect(deps.hideStatusWindow).toHaveBeenCalledTimes(1);
    expect(tray.setBusy).toHaveBeenCalledWith("Factory starting…");
    expect(tray.setBusy).toHaveBeenLastCalledWith(null);
  });

  it("runs first-run wizard, copies legacy output, retags cached images, pulls missing with progress, starts stack, and waits for health", async () => {
    const root = setupDeployAndTemplate({ withEnv: false, withTemplate: true });
    const legacyOut = path.join(root, "resources", "output");
    fs.mkdirSync(legacyOut, { recursive: true });
    fs.writeFileSync(path.join(legacyOut, "old.txt"), "legacy");

    const tag = "v2.8.0";
    const images = imagesToPull(tag);
    const exactPresent = images[0];
    const cacheRetagTarget = images[1];
    const cacheCandidate = localImageCandidates(cacheRetagTarget, tag)[0];

    const seenDockerArgs: string[][] = [];
    let composeEnv: Record<string, string | undefined> | undefined;

    installDockerMock((args, env) => {
      seenDockerArgs.push(args);
      if (args[0] === "version") return { code: 0, stdout: ["27.0.0"] };
      if (args[0] === "image" && args[1] === "inspect") {
        const ref = args[4];
        if (ref === exactPresent || ref === cacheCandidate) return { code: 0, stdout: ["sha256:abc"] };
        return { code: 1 };
      }
      if (args[0] === "tag") return { code: 0 };
      if (args[0] === "pull") {
        return {
          code: 0,
          stdout: [
            "abcdef012345: Downloading [=====> ] 10MB/100MB",
            "abcdef012345: Downloading [=========> ] 50MB/100MB",
            "Status: Downloaded newer image",
          ],
        };
      }
      if (args[0] === "compose") {
        composeEnv = env;
        return { code: 0, stdout: ["Container started"] };
      }
      return { code: 0 };
    });

    hoisted.generateEnvFileMock.mockImplementation(({ outputEnvPath }: { outputEnvPath: string }) => {
      fs.writeFileSync(outputEnvPath, "API_GATEWAY_HOST_PORT=8100\n");
    });

    vi.useFakeTimers();
    let nowMs = 1_000;
    vi.spyOn(Date, "now").mockImplementation(() => {
      nowMs += 1_000;
      return nowMs;
    });

    const fetchMock = vi
      .fn<typeof fetch>()
      .mockRejectedValueOnce(new Error("still starting")) // initial ready check
      .mockResolvedValueOnce({ ok: false } as Response) // first health poll after compose up
      .mockResolvedValueOnce({ ok: true } as Response); // second health poll succeeds
    vi.stubGlobal("fetch", fetchMock);

    const { deps, tray } = makeDeps();
    const ctrl = createBackendHealthController(deps);

    const readyPromise = ctrl.ensureBackendReady({ interactive: true });
    await vi.advanceTimersByTimeAsync(4_000);
    expect(await readyPromise).toBe(true);

    expect(deps.runFirstRunWizard).toHaveBeenCalledTimes(1);
    expect(deps.hideStatusWindow).toHaveBeenCalledTimes(1);
    expect(deps.showStatusWindow).toHaveBeenCalledTimes(2);
    expect(
      fs.existsSync(path.join(hoisted.userDataDir, "output", "old.txt")),
    ).toBe(true);
    expect(hoisted.backfillMissingEnvSecretsMock).toHaveBeenCalledWith(
      path.join(hoisted.userDataDir, "backend.env"),
    );
    expect(hoisted.upsertEnvValuesMock).toHaveBeenCalledWith(
      path.join(hoisted.userDataDir, "backend.env"),
      expect.objectContaining({
        FACTORY_IMAGE_TAG: "v2.8.0",
        TLS_CA_PATH: "/tls/ca.pem",
        DEFAULT_LLM_MODEL: "gemini-4-neon",
      }),
    );
    expect(seenDockerArgs).toContainEqual(["tag", cacheCandidate, cacheRetagTarget]);
    for (const [src, dst] of sandboxRetags(tag)) {
      expect(seenDockerArgs).toContainEqual(["tag", src, dst]);
    }
    expect(composeEnv?.MISSION_CONTROL_ADMIN_KEY).toBe("a".repeat(64));
    expect(deps.report).toHaveBeenCalledWith(
      expect.objectContaining({
        step: "images",
        imageProgress: expect.stringContaining("Image 3"),
      }),
    );
    expect(deps.report).toHaveBeenCalledWith(
      expect.objectContaining({ log: "Status: Downloaded newer image" }),
    );
    expect(tray.setHealth).toHaveBeenCalledWith("running");
    expect(tray.setBusy).toHaveBeenLastCalledWith(null);
  });

  it("handles image pull failure cleanly", async () => {
    setupDeployAndTemplate({ withEnv: true });
    vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockRejectedValue(new Error("down")));
    installDockerMock((args) => {
      if (args[0] === "version") return { code: 0, stdout: ["27.0.0"] };
      if (args[0] === "image" && args[1] === "inspect") return { code: 1 };
      if (args[0] === "pull") return { code: 1, stderr: ["line1", "line2", "denied"] };
      return { code: 0 };
    });

    const { deps, tray } = makeDeps();
    const ctrl = createBackendHealthController(deps);

    expect(await ctrl.ensureBackendReady({ interactive: true })).toBe(false);
    expect(deps.report).toHaveBeenCalledWith(
      expect.objectContaining({
        step: "images",
        failed: true,
        detail: expect.stringContaining("Could not download"),
        log: "line1 | line2 | denied",
      }),
    );
    expect(tray.setBusy).toHaveBeenLastCalledWith(null);
  });

  it("handles docker compose up failure cleanly", async () => {
    setupDeployAndTemplate({ withEnv: true });
    hoisted.resolveDesktopAdminKeyMock.mockReturnValue(undefined);
    vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockRejectedValue(new Error("down")));
    installDockerMock((args) => {
      if (args[0] === "compose") return { code: 1, stderr: ["port busy"] };
      return { code: 0, stdout: ["ok"] };
    });

    const { deps } = makeDeps();
    const ctrl = createBackendHealthController(deps);

    expect(await ctrl.ensureBackendReady({ interactive: true })).toBe(false);
    expect(deps.report).toHaveBeenCalledWith(
      expect.objectContaining({
        step: "start",
        failed: true,
        detail: "Services failed to start. See the log below.",
      }),
    );
  });

  it("times out when services never report healthy", async () => {
    setupDeployAndTemplate({ withEnv: true });
    vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockRejectedValue(new Error("down")));
    installDockerMock(() => ({ code: 0, stdout: ["ok"] }));

    vi.useFakeTimers();
    let fakeNow = 0;
    vi.spyOn(Date, "now").mockImplementation(() => {
      fakeNow += 11 * 60 * 1000;
      return fakeNow;
    });

    const { deps } = makeDeps();
    const ctrl = createBackendHealthController(deps);
    const promise = ctrl.ensureBackendReady({ interactive: true });
    await vi.advanceTimersByTimeAsync(10_000);

    expect(await promise).toBe(false);
    expect(deps.report).toHaveBeenCalledWith(
      expect.objectContaining({
        step: "health",
        failed: true,
        detail: "Services did not become healthy in time.",
      }),
    );
  });
});

describe("stopFactory & pollHealth", () => {
  it("stops the factory stack and updates tray state", async () => {
    installDockerMock(() => ({ code: 0, stdout: ["stopped container"] }));
    const { deps, tray } = makeDeps();
    const ctrl = createBackendHealthController(deps);

    await ctrl.stopFactory();

    expect(tray.setBusy).toHaveBeenNthCalledWith(1, "Stopping factory…");
    expect(tray.setBusy).toHaveBeenNthCalledWith(2, null);
    expect(tray.setHealth).toHaveBeenCalledWith("stopped");
    expect(deps.logLine).toHaveBeenCalledWith("stopped container");
  });

  it("polls health and distinguishes running, stopped, unreachable, and missing tray", async () => {
    const noTray = makeDeps({ getTray: () => null });
    await createBackendHealthController(noTray.deps).pollHealth();

    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce({ ok: true } as Response)
      .mockResolvedValueOnce({ ok: false } as Response)
      .mockResolvedValueOnce({ ok: false } as Response);
    vi.stubGlobal("fetch", fetchMock);

    let dockerCode = 0;
    installDockerMock(() => ({ code: dockerCode }));

    const { deps, tray } = makeDeps();
    const ctrl = createBackendHealthController(deps);

    await ctrl.pollHealth();
    expect(tray.setHealth).toHaveBeenLastCalledWith("running");

    dockerCode = 0;
    await ctrl.pollHealth();
    expect(tray.setHealth).toHaveBeenLastCalledWith("stopped");

    dockerCode = 1;
    await ctrl.pollHealth();
    expect(tray.setHealth).toHaveBeenLastCalledWith("unreachable");
  });

  it("guards pollHealth against overlapping in-flight polls and resets after errors", async () => {
    let resolveFirst!: (res: Response) => void;
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockImplementationOnce(
        () =>
          new Promise<Response>((resolve) => {
            resolveFirst = resolve;
          }),
      )
      .mockResolvedValueOnce({ ok: true } as Response)
      .mockResolvedValueOnce({ ok: true } as Response);
    vi.stubGlobal("fetch", fetchMock);

    const { deps, tray } = makeDeps();
    tray.setHealth
      .mockImplementationOnce(() => undefined)
      .mockImplementationOnce(() => {
        throw new Error("tray failure");
      });
    const ctrl = createBackendHealthController(deps);

    const first = ctrl.pollHealth();
    const second = ctrl.pollHealth();
    expect(fetchMock).toHaveBeenCalledTimes(1);

    resolveFirst({ ok: true } as Response);
    await Promise.all([first, second]);
    expect(tray.setHealth).toHaveBeenCalledTimes(1);
    expect(tray.setHealth).toHaveBeenCalledWith("running");

    // Rejection inside pollHealth still releases pollInFlight via finally.
    await expect(ctrl.pollHealth()).rejects.toThrow("tray failure");
    await ctrl.pollHealth();
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });
});
