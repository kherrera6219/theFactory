// @vitest-environment node
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const hoisted = vi.hoisted(() => ({
  userDataDir: "",
  downloadsDir: "",
  documentsDir: "",
  appPath: "",
  onHandlers: new Map<string, (...args: unknown[]) => unknown>(),
  handleHandlers: new Map<string, (...args: unknown[]) => unknown>(),
  showOpenDialogMock: vi.fn(),
  showSaveDialogMock: vi.fn(),
  openPathMock: vi.fn(() => Promise.resolve("")),
  generateDiagnosticsMock: vi.fn(() => ({ ok: true, bundle: "diag.json" })),
}));

vi.mock("electron", () => ({
  app: {
    getPath: (name: string) => {
      if (name === "userData") return hoisted.userDataDir;
      if (name === "downloads") return hoisted.downloadsDir;
      if (name === "documents") return hoisted.documentsDir;
      return hoisted.userDataDir;
    },
    getAppPath: () => hoisted.appPath,
  },
  dialog: {
    showOpenDialog: (...args: unknown[]) => hoisted.showOpenDialogMock(...args),
    showSaveDialog: (...args: unknown[]) => hoisted.showSaveDialogMock(...args),
  },
  ipcMain: {
    on: (channel: string, handler: (...args: unknown[]) => unknown) => {
      hoisted.onHandlers.set(channel, handler);
    },
    handle: (channel: string, handler: (...args: unknown[]) => unknown) => {
      hoisted.handleHandlers.set(channel, handler);
    },
  },
  shell: {
    openPath: (...args: unknown[]) =>
      (hoisted.openPathMock as (...a: unknown[]) => Promise<string>)(...args),
  },
}));

vi.mock("./diagnostics", () => ({
  generateDiagnostics: () => hoisted.generateDiagnosticsMock(),
}));

import { IPC_CHANNELS } from "../app/lib/electron-bridge";
import { isTrustedIpcSender, registerIpcHandlers } from "./ipc-handlers";
import { STARTING_WINDOW_ACTIONS } from "./wizard-ipc-channels";

let tempDirs: string[] = [];

beforeEach(() => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "tf-ipc-handlers-"));
  tempDirs.push(root);
  hoisted.userDataDir = path.join(root, "userData");
  hoisted.downloadsDir = path.join(root, "downloads");
  hoisted.documentsDir = path.join(root, "documents");
  hoisted.appPath = path.join(root, "app");
  fs.mkdirSync(path.join(hoisted.userDataDir, "output"), { recursive: true });
  fs.mkdirSync(hoisted.downloadsDir, { recursive: true });
  fs.mkdirSync(hoisted.documentsDir, { recursive: true });
  fs.mkdirSync(hoisted.appPath, { recursive: true });
  hoisted.onHandlers.clear();
  hoisted.handleHandlers.clear();
});

afterEach(() => {
  vi.clearAllMocks();
  for (const dir of tempDirs) {
    fs.rmSync(dir, { recursive: true, force: true });
  }
  tempDirs = [];
});

const TEST_ORIGIN = "http://127.0.0.1:3100";
const BUNDLED_STARTING_URL = pathToFileURL(path.join(__dirname, "starting.html")).href;
const BUNDLED_WIZARD_URL = pathToFileURL(path.join(__dirname, "setup-wizard.html")).href;
const TRUSTED_EVENT = { senderFrame: { url: `${TEST_ORIGIN}/settings` } };
const STARTING_EVENT = { senderFrame: { url: BUNDLED_STARTING_URL } };

function setup(
  options: {
    maximized?: boolean;
    hasMain?: boolean;
    hasStatus?: boolean;
    allowedOrigin?: string | null;
  } = {},
) {
  const mainWindow =
    options.hasMain === false
      ? null
      : {
          minimize: vi.fn(),
          maximize: vi.fn(),
          unmaximize: vi.fn(),
          close: vi.fn(),
          isMaximized: vi.fn(() => options.maximized ?? false),
        };
  const statusWindow = options.hasStatus === false ? null : { hide: vi.fn() };
  const openLogs = vi.fn();

  registerIpcHandlers({
    getMainWindow: () => mainWindow as never,
    getStatusWindow: () => statusWindow as never,
    openLogs,
    getAllowedOrigin: () => (options.allowedOrigin === undefined ? TEST_ORIGIN : options.allowedOrigin),
  });

  return { mainWindow, statusWindow, openLogs };
}

describe("registerIpcHandlers — window & status actions", () => {
  it("routes starting-window and window control events", async () => {
    const { mainWindow, statusWindow, openLogs } = setup({ maximized: false });

    hoisted.onHandlers.get(STARTING_WINDOW_ACTIONS.OPEN_LOGS)?.(STARTING_EVENT);
    hoisted.onHandlers.get(STARTING_WINDOW_ACTIONS.HIDE)?.(STARTING_EVENT);
    expect(openLogs).toHaveBeenCalledTimes(1);
    expect(statusWindow?.hide).toHaveBeenCalledTimes(1);

    hoisted.onHandlers.get(IPC_CHANNELS.WINDOW_MINIMIZE)?.(TRUSTED_EVENT);
    hoisted.onHandlers.get(IPC_CHANNELS.WINDOW_MAXIMIZE)?.(TRUSTED_EVENT);
    hoisted.onHandlers.get(IPC_CHANNELS.WINDOW_CLOSE)?.(TRUSTED_EVENT);
    expect(mainWindow?.minimize).toHaveBeenCalledTimes(1);
    expect(mainWindow?.maximize).toHaveBeenCalledTimes(1);
    expect(mainWindow?.unmaximize).not.toHaveBeenCalled();
    expect(mainWindow?.close).toHaveBeenCalledTimes(1);
    expect(await hoisted.handleHandlers.get(IPC_CHANNELS.WINDOW_IS_MAXIMIZED)?.(TRUSTED_EVENT)).toBe(false);
  });

  it("unmaximizes when already maximized and tolerates null windows", async () => {
    const max = setup({ maximized: true });
    hoisted.onHandlers.get(IPC_CHANNELS.WINDOW_MAXIMIZE)?.(TRUSTED_EVENT);
    expect(max.mainWindow?.unmaximize).toHaveBeenCalledTimes(1);
    expect(await hoisted.handleHandlers.get(IPC_CHANNELS.WINDOW_IS_MAXIMIZED)?.(TRUSTED_EVENT)).toBe(true);

    setup({ hasMain: false, hasStatus: false });
    hoisted.onHandlers.get(STARTING_WINDOW_ACTIONS.HIDE)?.(STARTING_EVENT);
    hoisted.onHandlers.get(IPC_CHANNELS.WINDOW_MINIMIZE)?.(TRUSTED_EVENT);
    hoisted.onHandlers.get(IPC_CHANNELS.WINDOW_MAXIMIZE)?.(TRUSTED_EVENT);
    hoisted.onHandlers.get(IPC_CHANNELS.WINDOW_CLOSE)?.(TRUSTED_EVENT);
    expect(await hoisted.handleHandlers.get(IPC_CHANNELS.WINDOW_IS_MAXIMIZED)?.(TRUSTED_EVENT)).toBe(false);
  });
});

describe("registerIpcHandlers — FS dialogs", () => {
  it("sanitizes FS_SHOW_OPEN options, handles cancel, and returns null without a window", async () => {
    setup({ hasMain: false });
    expect(await hoisted.handleHandlers.get(IPC_CHANNELS.FS_SHOW_OPEN)?.(TRUSTED_EVENT, {})).toBeNull();

    const { mainWindow } = setup();
    hoisted.showOpenDialogMock.mockResolvedValueOnce({
      canceled: false,
      filePaths: ["C:\\repo"],
    });

    const result = await hoisted.handleHandlers.get(IPC_CHANNELS.FS_SHOW_OPEN)?.(TRUSTED_EVENT, {
      title: `  ${"x".repeat(140)}\0  `,
      properties: ["openFile", "showHiddenFiles", 123, "multiSelections"],
      filters: [
        null,
        { name: "", extensions: ["ts"] },
        { name: "Bad\0Exts", extensions: ["../exe", "ts-x", ""] },
        { name: "Code\0Files", extensions: ["ts", "json", "bad.ext"] },
      ],
    });

    expect(result).toEqual(["C:\\repo"]);
    expect(hoisted.showOpenDialogMock).toHaveBeenCalledWith(mainWindow, {
      title: "x".repeat(120),
      properties: ["openFile", "multiSelections"],
      filters: [{ name: "CodeFiles", extensions: ["ts", "json"] }],
    });

    hoisted.showOpenDialogMock.mockResolvedValueOnce({ canceled: true, filePaths: [] });
    const canceled = await hoisted.handleHandlers.get(IPC_CHANNELS.FS_SHOW_OPEN)?.(TRUSTED_EVENT, {
      title: "   \0  ",
      properties: "invalid",
      filters: "invalid",
    });
    expect(canceled).toBeNull();
    expect(hoisted.showOpenDialogMock).toHaveBeenLastCalledWith(mainWindow, {
      title: "Select repository root",
      properties: ["openDirectory"],
      filters: undefined,
    });
  });

  it("sanitizes FS_SHOW_SAVE options and rejects unsafe defaultPath values", async () => {
    setup({ hasMain: false });
    expect(await hoisted.handleHandlers.get(IPC_CHANNELS.FS_SHOW_SAVE)?.(TRUSTED_EVENT, {})).toBeNull();

    const { mainWindow } = setup();
    hoisted.showSaveDialogMock.mockResolvedValueOnce({ canceled: false, filePath: "C:\\out.zip" });
    expect(
      await hoisted.handleHandlers.get(IPC_CHANNELS.FS_SHOW_SAVE)?.(TRUSTED_EVENT, {
        title: "Save\0 Archive",
        defaultPath: "  archive.zip  ",
        filters: [{ name: "Zip", extensions: ["zip"] }],
      }),
    ).toBe("C:\\out.zip");
    expect(hoisted.showSaveDialogMock).toHaveBeenCalledWith(mainWindow, {
      title: "Save Archive",
      defaultPath: "archive.zip",
      filters: [{ name: "Zip", extensions: ["zip"] }],
    });

    for (const unsafePath of [
      "\\\\server\\share\\file.zip",
      "//server/share/file.zip",
      "bad\0name.zip",
      "a".repeat(261),
      "   ",
      42,
    ]) {
      hoisted.showSaveDialogMock.mockResolvedValueOnce({ canceled: true, filePath: undefined });
      expect(
        await hoisted.handleHandlers.get(IPC_CHANNELS.FS_SHOW_SAVE)?.(TRUSTED_EVENT, {
          title: 123,
          defaultPath: unsafePath,
        }),
      ).toBeNull();
      expect(hoisted.showSaveDialogMock).toHaveBeenLastCalledWith(mainWindow, {
        title: undefined,
        defaultPath: undefined,
        filters: undefined,
      });
    }
  });
});

describe("registerIpcHandlers — artifact dir containment, platform, and diagnostics", () => {
  it("opens legitimate dirs/files inside userData/output and refuses traversal, UNC, and outside paths", async () => {
    setup();
    const outputRoot = path.join(hoisted.userDataDir, "output");
    const validSubdir = path.join(outputRoot, "mission-123");
    const validFile = path.join(validSubdir, "README.md");
    const outsideDir = path.join(path.dirname(hoisted.userDataDir), "outside");
    fs.mkdirSync(validSubdir, { recursive: true });
    fs.writeFileSync(validFile, "hello");
    fs.mkdirSync(outsideDir, { recursive: true });

    const openArtifact = hoisted.handleHandlers.get(IPC_CHANNELS.SHELL_OPEN_ARTIFACT_DIR);

    const rejected = [
      "",
      path.join(outputRoot, "..", "outside"),
      "\\\\evil-server\\share\\folder",
      "//evil-server/share/folder",
      outsideDir,
      hoisted.downloadsDir,
      hoisted.documentsDir,
      "relative/path",
      `${validSubdir}\0`,
      path.join(outputRoot, "does-not-exist"),
    ];
    for (const candidate of rejected) {
      await openArtifact?.(TRUSTED_EVENT, candidate);
    }
    expect(hoisted.openPathMock).not.toHaveBeenCalled();

    await openArtifact?.(TRUSTED_EVENT, validSubdir);
    expect(hoisted.openPathMock).toHaveBeenCalledWith(fs.realpathSync(validSubdir));

    await openArtifact?.(TRUSTED_EVENT, validFile);
    expect(hoisted.openPathMock).toHaveBeenLastCalledWith(fs.realpathSync(validSubdir));
  });

  it("exposes APP_PLATFORM and DIAGNOSTICS_GENERATE", async () => {
    setup();
    expect(await hoisted.handleHandlers.get(IPC_CHANNELS.APP_PLATFORM)?.(TRUSTED_EVENT)).toBe(process.platform);
    expect(await hoisted.handleHandlers.get(IPC_CHANNELS.DIAGNOSTICS_GENERATE)?.(TRUSTED_EVENT)).toEqual({
      ok: true,
      bundle: "diag.json",
    });
    expect(hoisted.generateDiagnosticsMock).toHaveBeenCalledTimes(1);
  });

  it("fails closed when allowedOrigin, senderFrame, port, host, or scheme do not match", async () => {
    // Missing event / missing senderFrame
    expect(isTrustedIpcSender(undefined, TEST_ORIGIN)).toBe(false);
    expect(isTrustedIpcSender(undefined, null)).toBe(false);
    expect(isTrustedIpcSender({}, null)).toBe(false);
    expect(isTrustedIpcSender({}, TEST_ORIGIN)).toBe(false);
    expect(isTrustedIpcSender({ senderFrame: null }, TEST_ORIGIN)).toBe(false);
    expect(isTrustedIpcSender({ senderFrame: null }, null)).toBe(false);
    expect(isTrustedIpcSender({ senderFrame: {} }, TEST_ORIGIN)).toBe(false);

    // Null/empty/invalid allowedOrigin — no loopback wildcard fallback
    expect(isTrustedIpcSender(TRUSTED_EVENT, null)).toBe(false);
    expect(isTrustedIpcSender(TRUSTED_EVENT, undefined)).toBe(false);
    expect(isTrustedIpcSender(TRUSTED_EVENT, "")).toBe(false);
    expect(isTrustedIpcSender(TRUSTED_EVENT, "   ")).toBe(false);
    expect(isTrustedIpcSender(TRUSTED_EVENT, "not-a-url")).toBe(false);
    expect(isTrustedIpcSender(TRUSTED_EVENT, "file://invalid")).toBe(false);
    expect(isTrustedIpcSender({ senderFrame: { url: "http://localhost:9999/" } }, null)).toBe(false);
    expect(isTrustedIpcSender({ senderFrame: { url: "http://127.0.0.1:3100/" } }, "")).toBe(false);
    expect(isTrustedIpcSender({ senderFrame: { url: "http://[::1]:3100/" } }, null)).toBe(false);

    // Exact scheme + host + port enforcement
    expect(
      isTrustedIpcSender({ senderFrame: { url: "http://127.0.0.1:3100/missions" } }, TEST_ORIGIN),
    ).toBe(true);
    expect(
      isTrustedIpcSender({ senderFrame: { url: "http://127.0.0.1:9999/missions" } }, TEST_ORIGIN),
    ).toBe(false);
    expect(
      isTrustedIpcSender({ senderFrame: { url: "http://localhost:3100/missions" } }, TEST_ORIGIN),
    ).toBe(false);
    expect(
      isTrustedIpcSender({ senderFrame: { url: "https://127.0.0.1:3100/missions" } }, TEST_ORIGIN),
    ).toBe(false);
    expect(
      isTrustedIpcSender({ senderFrame: { url: "https://evil.example/phish" } }, TEST_ORIGIN),
    ).toBe(false);
    expect(
      isTrustedIpcSender(
        { senderFrame: { url: "http://127.0.0.1:3100/api/local/preview/tok/m1/index.html" } },
        TEST_ORIGIN,
      ),
    ).toBe(false);
    expect(
      isTrustedIpcSender(
        { senderFrame: { url: "http://127.0.0.1:3100/api/local/preview" } },
        TEST_ORIGIN,
      ),
    ).toBe(false);
    expect(
      isTrustedIpcSender(
        { senderFrame: { url: "http://127.0.0.1:3100/api/local/preview%2ftok/m1/index.html" } },
        TEST_ORIGIN,
      ),
    ).toBe(false);
    expect(
      isTrustedIpcSender(
        { senderFrame: { url: "http://127.0.0.1:3100/api/local/preview%252ftok/m1/index.html" } },
        TEST_ORIGIN,
      ),
    ).toBe(false);
    expect(
      isTrustedIpcSender(
        { senderFrame: { url: "http://127.0.0.1:3100/api/local/%E0%A4%A" } },
        TEST_ORIGIN,
      ),
    ).toBe(false);
    expect(
      isTrustedIpcSender(
        { senderFrame: { url: "http://user:pass@127.0.0.1:3100/settings" } },
        TEST_ORIGIN,
      ),
    ).toBe(false);
    expect(
      isTrustedIpcSender(
        { senderFrame: { url: "http://user@127.0.0.1:3100/settings" } },
        TEST_ORIGIN,
      ),
    ).toBe(false);
    expect(isTrustedIpcSender({ senderFrame: { url: "not-a-url" } }, TEST_ORIGIN)).toBe(false);

    // Subframes rejected when sender.mainFrame is present
    const mainFrame = { url: `${TEST_ORIGIN}/settings` };
    const subFrame = { url: `${TEST_ORIGIN}/settings` };
    expect(
      isTrustedIpcSender({ senderFrame: mainFrame, sender: { mainFrame } }, TEST_ORIGIN),
    ).toBe(true);
    expect(
      isTrustedIpcSender({ senderFrame: subFrame, sender: { mainFrame } }, TEST_ORIGIN),
    ).toBe(false);

    // file: protocol only when explicitly allowed and strictly matches bundled HTML pages
    expect(
      isTrustedIpcSender(
        { senderFrame: { url: BUNDLED_STARTING_URL } },
        TEST_ORIGIN,
        { allowFileProtocol: true },
      ),
    ).toBe(true);
    expect(
      isTrustedIpcSender(
        { senderFrame: { url: `${BUNDLED_WIZARD_URL}?step=1#top` } },
        null,
        { allowFileProtocol: true },
      ),
    ).toBe(true);
    expect(
      isTrustedIpcSender(
        { senderFrame: { url: "file:///C:/evil.html" } },
        TEST_ORIGIN,
        { allowFileProtocol: true },
      ),
    ).toBe(false);
    expect(
      isTrustedIpcSender(
        { senderFrame: { url: "file:///app/starting.html" } },
        TEST_ORIGIN,
        { allowFileProtocol: true },
      ),
    ).toBe(false);
    expect(
      isTrustedIpcSender(
        { senderFrame: { url: "file://attacker.example/share/starting.html" } },
        TEST_ORIGIN,
        { allowFileProtocol: true },
      ),
    ).toBe(false);
    expect(
      isTrustedIpcSender(
        { senderFrame: { url: BUNDLED_STARTING_URL } },
        TEST_ORIGIN,
        { allowFileProtocol: false },
      ),
    ).toBe(false);
    expect(
      isTrustedIpcSender({ senderFrame: { url: BUNDLED_STARTING_URL } }, TEST_ORIGIN),
    ).toBe(false);

    const openLogs = vi.fn();
    registerIpcHandlers({
      getMainWindow: () => null,
      getStatusWindow: () => null,
      openLogs,
      getAllowedOrigin: () => TEST_ORIGIN,
    });

    // Untrusted frame or missing senderFrame cannot trigger handlers
    hoisted.onHandlers.get(STARTING_WINDOW_ACTIONS.OPEN_LOGS)?.({
      senderFrame: { url: "https://evil.example/" },
    });
    hoisted.onHandlers.get(STARTING_WINDOW_ACTIONS.OPEN_LOGS)?.();
    expect(openLogs).not.toHaveBeenCalled();
    expect(
      await hoisted.handleHandlers.get(IPC_CHANNELS.APP_PLATFORM)?.({
        senderFrame: { url: "https://evil.example/" },
      }),
    ).toBeNull();
    expect(await hoisted.handleHandlers.get(IPC_CHANNELS.APP_PLATFORM)?.()).toBeNull();
    expect(
      await hoisted.handleHandlers.get(IPC_CHANNELS.APP_PLATFORM)?.(TRUSTED_EVENT),
    ).toBe(process.platform);

    // Handler with no allowedOrigin fails closed even for loopback callers
    setup({ allowedOrigin: null });
    expect(await hoisted.handleHandlers.get(IPC_CHANNELS.APP_PLATFORM)?.(TRUSTED_EVENT)).toBeNull();
  });
});
