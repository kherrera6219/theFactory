// @vitest-environment node
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const hoisted = vi.hoisted(() => {
  type Listener = (...args: unknown[]) => void;

  class SimpleEmitter {
    private listeners = new Map<string, Listener[]>();

    on(event: string, listener: Listener) {
      const list = this.listeners.get(event) ?? [];
      list.push(listener);
      this.listeners.set(event, list);
      return this;
    }

    once(event: string, listener: Listener) {
      const wrapped: Listener = (...args) => {
        this.removeListener(event, wrapped);
        listener(...args);
      };
      return this.on(event, wrapped);
    }

    removeListener(event: string, listener: Listener) {
      const list = this.listeners.get(event);
      if (!list) return this;
      this.listeners.set(
        event,
        list.filter((entry) => entry !== listener),
      );
      return this;
    }

    removeAllListeners() {
      this.listeners.clear();
      return this;
    }

    listenerCount(event: string) {
      return (this.listeners.get(event) ?? []).length;
    }

    emit(event: string, ...args: unknown[]) {
      for (const listener of [...(this.listeners.get(event) ?? [])]) {
        listener(...args);
      }
      return true;
    }
  }

  class MockWebContents extends SimpleEmitter {
    windowOpenHandler: ((details: { url: string }) => { action: "allow" | "deny" }) | null = null;
    send = vi.fn();
    openDevTools = vi.fn();
    setWindowOpenHandler = vi.fn(
      (handler: (details: { url: string }) => { action: "allow" | "deny" }) => {
        this.windowOpenHandler = handler;
      },
    );
  }

  class MockBrowserWindow extends SimpleEmitter {
    options: Record<string, unknown>;
    webContents = new MockWebContents();
    destroyed = false;
    show = vi.fn();
    focus = vi.fn();
    hide = vi.fn();
    loadFile = vi.fn(() => Promise.resolve());
    loadURL = vi.fn(() => Promise.resolve());
    close = vi.fn(() => {
      if (!this.destroyed) {
        this.destroyed = true;
        this.emit("closed");
      }
    });
    isDestroyed = () => this.destroyed;

    constructor(options: Record<string, unknown>) {
      super();
      this.options = options;
      state.windows.push(this);
    }
  }

  class MockNotification {
    static isSupported = () => state.notificationSupported;
    options: unknown;
    show = vi.fn();
    constructor(options: unknown) {
      this.options = options;
      state.notificationInstances.push(this);
    }
  }

  const state = {
    windows: [] as MockBrowserWindow[],
    appEmitter: new SimpleEmitter(),
    ipcEmitter: new SimpleEmitter(),
    openExternalMock: vi.fn(() => Promise.resolve()),
    showErrorBoxMock: vi.fn(),
    showMessageBoxMock: vi.fn(() => Promise.resolve({ response: 0 })),
    recordProcessIncidentMock: vi.fn(),
    notificationInstances: [] as Array<{ options: unknown; show: ReturnType<typeof vi.fn> }>,
    notificationSupported: true,
    MockWebContents,
    MockBrowserWindow,
    MockNotification,
  };
  return state;
});

type MockBrowserWindow = InstanceType<typeof hoisted.MockBrowserWindow>;
const { MockWebContents } = hoisted;

vi.mock("electron", () => ({
  app: {
    on: (event: string, listener: (...args: unknown[]) => void) =>
      hoisted.appEmitter.on(event, listener),
  },
  BrowserWindow: hoisted.MockBrowserWindow,
  dialog: {
    showErrorBox: (...args: unknown[]) => hoisted.showErrorBoxMock(...args),
    showMessageBox: (...args: unknown[]) =>
      (hoisted.showMessageBoxMock as (...a: unknown[]) => unknown)(...args),
  },
  ipcMain: {
    on: (event: string, listener: (...args: unknown[]) => void) =>
      hoisted.ipcEmitter.on(event, listener),
    removeListener: (event: string, listener: (...args: unknown[]) => void) =>
      hoisted.ipcEmitter.removeListener(event, listener),
    listenerCount: (event: string) => hoisted.ipcEmitter.listenerCount(event),
  },
  Notification: hoisted.MockNotification,
  shell: {
    openExternal: (...args: unknown[]) =>
      (hoisted.openExternalMock as (...a: unknown[]) => unknown)(...args),
  },
}));

vi.mock("./diagnostics", () => ({
  recordProcessIncident: (...args: unknown[]) => hoisted.recordProcessIncidentMock(...args),
  generateDiagnostics: vi.fn(() => ""),
}));

import { IPC_CHANNELS } from "../app/lib/electron-bridge";
import { STARTUP_STEPS } from "./factory-stack";
import { isTrustedIpcSender } from "./ipc-handlers";
import type { TrayController } from "./tray";
import {
  allowedBundledFileUrls,
  createMainWindow,
  createStatusWindowController,
  matchesBundledFileUrl,
  registerWebContentsSecurityGuard,
  runFirstRunWizard,
} from "./window-lifecycle";
import { SETUP_WIZARD_CHANNELS, STARTING_WINDOW_CHANNEL } from "./wizard-ipc-channels";

const STARTING_URL = pathToFileURL(path.join(__dirname, "starting.html")).href;
const WIZARD_URL = pathToFileURL(path.join(__dirname, "setup-wizard.html")).href;

beforeEach(() => {
  hoisted.windows = [];
  hoisted.appEmitter.removeAllListeners();
  hoisted.ipcEmitter.removeAllListeners();
  hoisted.notificationInstances = [];
  hoisted.notificationSupported = true;
  hoisted.showMessageBoxMock.mockResolvedValue({ response: 0 });
  vi.spyOn(console, "error").mockImplementation(() => {});
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

function createNavEvent() {
  return { preventDefault: vi.fn() };
}

describe("matchesBundledFileUrl", () => {
  it("matches exact URLs ignoring query/hash and rejects mismatches or malformed URLs", () => {
    expect(matchesBundledFileUrl(STARTING_URL, STARTING_URL)).toBe(true);
    expect(matchesBundledFileUrl(`${STARTING_URL}?step=1#top`, allowedBundledFileUrls)).toBe(true);
    expect(matchesBundledFileUrl(`${WIZARD_URL}#keys`, allowedBundledFileUrls)).toBe(true);
    expect(matchesBundledFileUrl("file:///evil/index.html", allowedBundledFileUrls)).toBe(false);
    expect(matchesBundledFileUrl("not-a-url", allowedBundledFileUrls)).toBe(false);
  });
});

describe("registerWebContentsSecurityGuard", () => {
  it("denies popups, allows bundled/internal URLs, and blocks external or preview navigations", () => {
    let activeAppUrl: string | null = "http://localhost:47631";
    registerWebContentsSecurityGuard(() => activeAppUrl);

    const contents = new MockWebContents();
    hoisted.appEmitter.emit("web-contents-created", {}, contents);

    expect(contents.windowOpenHandler?.({ url: "https://example.com" })).toEqual({
      action: "deny",
    });

    const bundledEvent = createNavEvent();
    contents.emit("will-navigate", bundledEvent, `${STARTING_URL}?x=1`);
    expect(bundledEvent.preventDefault).not.toHaveBeenCalled();

    const internalEvent = createNavEvent();
    contents.emit("will-navigate", internalEvent, "http://localhost:47631/missions");
    expect(internalEvent.preventDefault).not.toHaveBeenCalled();

    const previewEvent = createNavEvent();
    contents.emit("will-navigate", previewEvent, "http://localhost:47631/api/local/preview/index.html");
    expect(previewEvent.preventDefault).toHaveBeenCalledTimes(1);

    const externalEvent = createNavEvent();
    contents.emit("will-navigate", externalEvent, "https://evil.example/phish");
    expect(externalEvent.preventDefault).toHaveBeenCalledTimes(1);

    activeAppUrl = null;
    const noAppEvent = createNavEvent();
    contents.emit("will-navigate", noAppEvent, "http://localhost:47631/missions");
    expect(noAppEvent.preventDefault).toHaveBeenCalledTimes(1);
  });
});

describe("createStatusWindowController", () => {
  it("manages show/focus/report/stepReport/resetStatus/hide lifecycle and replays latest state", () => {
    const logLine = vi.fn();
    const ctrl = createStatusWindowController({ isE2E: false, logLine });

    expect(ctrl.getWindow()).toBeNull();
    ctrl.report({ detail: "Before open", log: "boot log" });
    expect(logLine).toHaveBeenCalledWith("boot log");

    ctrl.show();
    const win = hoisted.windows[0];
    expect(ctrl.getWindow()).toBe(win);
    expect(win.options.webPreferences).toMatchObject({
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    });
    expect(win.loadFile).toHaveBeenCalledWith(path.join(__dirname, "starting.html"));

    win.webContents.emit("did-finish-load");
    expect(win.webContents.send).toHaveBeenCalledWith(STARTING_WINDOW_CHANNEL, {
      detail: "Before open",
      log: undefined,
      steps: STARTUP_STEPS,
    });

    ctrl.show();
    expect(hoisted.windows).toHaveLength(1);
    expect(win.show).toHaveBeenCalledTimes(1);
    expect(win.focus).toHaveBeenCalledTimes(1);

    expect(win.webContents.windowOpenHandler?.({ url: "https://docs.docker.com" })).toEqual({
      action: "deny",
    });
    expect(hoisted.openExternalMock).toHaveBeenCalledWith("https://docs.docker.com");

    const allowedNav = createNavEvent();
    win.webContents.emit("will-navigate", allowedNav, `${STARTING_URL}#s`);
    expect(allowedNav.preventDefault).not.toHaveBeenCalled();

    const blockedNav = createNavEvent();
    win.webContents.emit("will-navigate", blockedNav, "https://github.com/kherrera6219/theFactory");
    expect(blockedNav.preventDefault).toHaveBeenCalledTimes(1);
    expect(hoisted.openExternalMock).toHaveBeenCalledWith(
      "https://github.com/kherrera6219/theFactory",
    );

    ctrl.stepReport("docker", "Checking Docker", 0.5);
    expect(logLine).toHaveBeenCalledWith("Checking Docker");
    expect(win.webContents.send).toHaveBeenLastCalledWith(STARTING_WINDOW_CHANNEL, {
      step: "docker",
      detail: "Checking Docker",
      progress: expect.any(Number),
      log: "Checking Docker",
      failed: false,
      steps: STARTUP_STEPS,
    });

    ctrl.resetStatus();
    ctrl.hide();
    expect(win.close).toHaveBeenCalledTimes(1);
    expect(ctrl.getWindow()).toBeNull();

    ctrl.show();
    const reopened = hoisted.windows[1];
    reopened.webContents.emit("did-finish-load");
    expect(reopened.webContents.send).toHaveBeenCalledWith(STARTING_WINDOW_CHANNEL, {
      steps: STARTUP_STEPS,
    });
  });

  it("suppresses external opens in E2E mode", () => {
    const ctrl = createStatusWindowController({ isE2E: true, logLine: vi.fn() });
    ctrl.show();
    const win = hoisted.windows[0];
    win.webContents.windowOpenHandler?.({ url: "https://docs.docker.com" });
    const nav = createNavEvent();
    win.webContents.emit("will-navigate", nav, "https://docs.docker.com");
    expect(nav.preventDefault).toHaveBeenCalledTimes(1);
    expect(hoisted.openExternalMock).not.toHaveBeenCalled();
  });
});

describe("runFirstRunWizard", () => {
  it("resolves submitted keys, closes window, and cleans up IPC and closed listeners", async () => {
    const onQuit = vi.fn();
    const promise = runFirstRunWizard({ isE2E: false, onQuit });
    const win = hoisted.windows[0];

    expect(win.options.webPreferences).toMatchObject({
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    });
    expect(win.loadFile).toHaveBeenCalledWith(path.join(__dirname, "setup-wizard.html"));

    win.webContents.windowOpenHandler?.({ url: "https://aistudio.google.com" });
    expect(hoisted.openExternalMock).toHaveBeenCalledWith("https://aistudio.google.com");

    const blockedNav = createNavEvent();
    win.webContents.emit("will-navigate", blockedNav, "https://example.com");
    expect(blockedNav.preventDefault).toHaveBeenCalledTimes(1);
    expect(hoisted.openExternalMock).toHaveBeenCalledWith("https://example.com");

    const allowedNav = createNavEvent();
    win.webContents.emit("will-navigate", allowedNav, WIZARD_URL);
    expect(allowedNav.preventDefault).not.toHaveBeenCalled();

    hoisted.ipcEmitter.emit(SETUP_WIZARD_CHANNELS.SUBMIT, {}, {
      gemini: "gem-key",
      openai: "",
      anthropic: "ant-key",
    });

    await expect(promise).resolves.toEqual({
      gemini: "gem-key",
      openai: undefined,
      anthropic: "ant-key",
    });
    expect(win.close).toHaveBeenCalledTimes(1);
    expect(onQuit).not.toHaveBeenCalled();
    expect(hoisted.ipcEmitter.listenerCount(SETUP_WIZARD_CHANNELS.SUBMIT)).toBe(0);
    expect(hoisted.ipcEmitter.listenerCount(SETUP_WIZARD_CHANNELS.QUIT)).toBe(0);
    expect(win.listenerCount("closed")).toBe(0);
  });

  it("cleans up listeners and invokes onQuit once when closed before completion", async () => {
    const onQuit = vi.fn();
    const promise = runFirstRunWizard({ isE2E: true, onQuit });
    const win = hoisted.windows[0];

    // E2E suppresses external link launches.
    win.webContents.windowOpenHandler?.({ url: "https://example.com" });
    expect(hoisted.openExternalMock).not.toHaveBeenCalled();

    win.emit("closed");
    // Late IPC events must be ignored by settled guard + listener cleanup.
    hoisted.ipcEmitter.emit(SETUP_WIZARD_CHANNELS.QUIT);
    hoisted.ipcEmitter.emit(SETUP_WIZARD_CHANNELS.SUBMIT, {}, {
      gemini: "late",
      openai: "",
      anthropic: "",
    });

    await expect(promise).rejects.toThrow("First-run setup wizard closed before completion.");
    expect(onQuit).toHaveBeenCalledTimes(1);
    expect(hoisted.ipcEmitter.listenerCount(SETUP_WIZARD_CHANNELS.SUBMIT)).toBe(0);
    expect(hoisted.ipcEmitter.listenerCount(SETUP_WIZARD_CHANNELS.QUIT)).toBe(0);
    expect(win.listenerCount("closed")).toBe(0);
  });

  it("rejects, cleans up closed listener, and invokes onQuit once on wizard QUIT", async () => {
    const onQuit = vi.fn();
    const promise = runFirstRunWizard({ isE2E: false, onQuit });
    const win = hoisted.windows[0];

    hoisted.ipcEmitter.emit(SETUP_WIZARD_CHANNELS.QUIT);
    win.emit("closed");

    await expect(promise).rejects.toThrow("First-run setup wizard cancelled.");
    expect(onQuit).toHaveBeenCalledTimes(1);
    expect(hoisted.ipcEmitter.listenerCount(SETUP_WIZARD_CHANNELS.SUBMIT)).toBe(0);
    expect(hoisted.ipcEmitter.listenerCount(SETUP_WIZARD_CHANNELS.QUIT)).toBe(0);
    expect(win.listenerCount("closed")).toBe(0);
  });
});

describe("createMainWindow", () => {
  function baseOptions(overrides: Partial<Parameters<typeof createMainWindow>[0]> = {}) {
    return {
      resolveAppUrl: vi.fn(() => Promise.resolve("http://localhost:47631")),
      setActiveAppUrl: vi.fn(),
      isDev: false,
      isE2E: false,
      startHidden: false,
      isQuitting: () => false,
      getTray: () => ({}) as TrayController,
      logLine: vi.fn(),
      openLogs: vi.fn(),
      onQuit: vi.fn(),
      onWindowCreated: vi.fn(),
      onWindowClosed: vi.fn(),
      ...overrides,
    };
  }

  it("enforces hardened webPreferences, handles navigation, maximize state, devTools, and hide-to-tray", async () => {
    const opts = baseOptions({ isDev: true });
    const win = (await createMainWindow(opts)) as unknown as MockBrowserWindow;

    expect(win.options.webPreferences).toMatchObject({
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      plugins: false,
    });
    expect(opts.onWindowCreated).toHaveBeenCalledWith(win);
    expect(opts.setActiveAppUrl).toHaveBeenCalledWith("http://localhost:47631");
    expect(win.webContents.openDevTools).toHaveBeenCalledWith({ mode: "detach" });

    win.emit("ready-to-show");
    expect(win.show).toHaveBeenCalledTimes(1);

    expect(win.webContents.windowOpenHandler?.({ url: "http://localhost:47631/chat" })).toEqual({
      action: "allow",
    });
    expect(win.webContents.windowOpenHandler?.({ url: "https://example.com" })).toEqual({
      action: "deny",
    });
    expect(hoisted.openExternalMock).toHaveBeenCalledWith("https://example.com");

    const internalNav = createNavEvent();
    win.webContents.emit("will-navigate", internalNav, "http://localhost:47631/missions");
    expect(internalNav.preventDefault).not.toHaveBeenCalled();

    const externalNav = createNavEvent();
    win.webContents.emit("will-navigate", externalNav, "https://github.com");
    expect(externalNav.preventDefault).toHaveBeenCalledTimes(1);
    expect(hoisted.openExternalMock).toHaveBeenCalledWith("https://github.com");

    win.emit("maximize");
    win.emit("unmaximize");
    expect(win.webContents.send).toHaveBeenNthCalledWith(1, IPC_CHANNELS.WINDOW_STATE_CHANGED, true);
    expect(win.webContents.send).toHaveBeenNthCalledWith(2, IPC_CHANNELS.WINDOW_STATE_CHANGED, false);

    // First close hides to tray and shows notification once.
    const close1 = createNavEvent();
    win.emit("close", close1);
    expect(close1.preventDefault).toHaveBeenCalledTimes(1);
    expect(win.hide).toHaveBeenCalledTimes(1);
    expect(hoisted.notificationInstances).toHaveLength(1);
    expect(hoisted.notificationInstances[0].show).toHaveBeenCalledTimes(1);

    const close2 = createNavEvent();
    win.emit("close", close2);
    expect(close2.preventDefault).toHaveBeenCalledTimes(1);
    expect(hoisted.notificationInstances).toHaveLength(1);

    win.emit("closed");
    expect(opts.onWindowClosed).toHaveBeenCalledTimes(1);
  });

  it("shows error box and calls onQuit when resolveAppUrl fails", async () => {
    const opts = baseOptions({
      resolveAppUrl: vi.fn(() => Promise.reject(new Error("boom"))),
    });
    const result = await createMainWindow(opts);
    expect(result).toBeNull();
    expect(hoisted.showErrorBoxMock).toHaveBeenCalledWith("Failed to Start Mission Control", "boom");
    expect(opts.onQuit).toHaveBeenCalledTimes(1);
  });

  it("allows closing directly when quitting, in E2E, or without a tray, and honors startHidden", async () => {
    const opts = baseOptions({ startHidden: true, getTray: () => null });
    const win = (await createMainWindow(opts)) as unknown as MockBrowserWindow;
    win.emit("ready-to-show");
    expect(win.show).not.toHaveBeenCalled();
    const closeEvent = createNavEvent();
    win.emit("close", closeEvent);
    expect(closeEvent.preventDefault).not.toHaveBeenCalled();
  });

  it("retries main-frame did-fail-load once and handles Reload, Open Logs, and Quit dialog choices", async () => {
    vi.useFakeTimers();
    const opts = baseOptions();
    const win = (await createMainWindow(opts)) as unknown as MockBrowserWindow;
    win.loadURL.mockClear();

    // Ignored: subframe & aborted (-3)
    win.webContents.emit("did-fail-load", {}, -105, "ERR_NAME", "http://localhost:47631", false);
    win.webContents.emit("did-fail-load", {}, -3, "ABORTED", "http://localhost:47631", true);
    expect(hoisted.recordProcessIncidentMock).not.toHaveBeenCalled();

    // First failure retries after 1500ms.
    win.webContents.emit("did-fail-load", {}, -102, "CONN_REFUSED", "http://localhost:47631", true);
    expect(hoisted.recordProcessIncidentMock).toHaveBeenCalledWith("did-fail-load", {
      errorCode: -102,
      errorDescription: "CONN_REFUSED",
      validatedURL: "http://localhost:47631",
    });
    await vi.advanceTimersByTimeAsync(1_500);
    expect(win.loadURL).toHaveBeenCalledTimes(1);

    // Second failure opens dialog -> response 0 reloads.
    hoisted.showMessageBoxMock.mockResolvedValueOnce({ response: 0 });
    win.webContents.emit("did-fail-load", {}, -102, "CONN_REFUSED", "http://localhost:47631", true);
    await Promise.resolve();
    await Promise.resolve();
    expect(win.loadURL).toHaveBeenCalledTimes(2);

    // did-finish-load resets retries; trigger 2 failures for Open Logs (1) and Quit (2).
    win.webContents.emit("did-finish-load");
    win.webContents.emit("did-fail-load", {}, -102, "CONN_REFUSED", "http://localhost:47631", true);
    hoisted.showMessageBoxMock.mockResolvedValueOnce({ response: 1 });
    win.webContents.emit("did-fail-load", {}, -102, "CONN_REFUSED", "http://localhost:47631", true);
    await Promise.resolve();
    await Promise.resolve();
    expect(opts.openLogs).toHaveBeenCalledTimes(1);

    hoisted.showMessageBoxMock.mockResolvedValueOnce({ response: 2 });
    win.webContents.emit("did-fail-load", {}, -102, "CONN_REFUSED", "http://localhost:47631", true);
    await Promise.resolve();
    await Promise.resolve();
    expect(opts.onQuit).toHaveBeenCalledTimes(1);
  });

  it("handles render-process-gone incidents and recovery actions while ignoring clean-exit", async () => {
    const opts = baseOptions();
    const win = (await createMainWindow(opts)) as unknown as MockBrowserWindow;
    win.loadURL.mockClear();

    win.webContents.emit("render-process-gone", {}, { reason: "clean-exit", exitCode: 0 });
    expect(hoisted.recordProcessIncidentMock).not.toHaveBeenCalled();

    hoisted.showMessageBoxMock.mockResolvedValueOnce({ response: 0 });
    win.webContents.emit("render-process-gone", {}, { reason: "crashed", exitCode: -1 });
    await Promise.resolve();
    await Promise.resolve();
    expect(hoisted.recordProcessIncidentMock).toHaveBeenCalledWith("render-process-gone", {
      reason: "crashed",
      exitCode: -1,
    });
    expect(win.loadURL).toHaveBeenCalledTimes(1);

    hoisted.showMessageBoxMock.mockResolvedValueOnce({ response: 1 });
    win.webContents.emit("render-process-gone", {}, { reason: "oom", exitCode: 137 });
    await Promise.resolve();
    await Promise.resolve();
    expect(opts.openLogs).toHaveBeenCalledTimes(1);

    hoisted.showMessageBoxMock.mockResolvedValueOnce({ response: 2 });
    win.webContents.emit("render-process-gone", {}, { reason: "killed", exitCode: 9 });
    await Promise.resolve();
    await Promise.resolve();
    expect(opts.onQuit).toHaveBeenCalledTimes(1);
  });
});

function findMatchingBrace(source: string, braceStart: number): number {
  let depth = 0;
  for (let i = braceStart; i < source.length; i += 1) {
    const ch = source[i];
    if (ch === '"' || ch === "'" || ch === "`") {
      const quote = ch;
      i += 1;
      while (i < source.length) {
        if (source[i] === "\\") {
          i += 2;
          continue;
        }
        if (source[i] === quote) break;
        i += 1;
      }
      continue;
    }
    if (ch === "{") depth += 1;
    else if (ch === "}") {
      depth -= 1;
      if (depth === 0) return i;
    }
  }
  return -1;
}

function extractBrowserWindowOptionBlocks(source: string): string[] {
  const scrubbed = stripTsComments(source);
  const blocks: string[] = [];
  const bwCallRe = /\bnew\s+(?:[A-Za-z_$][A-Za-z0-9_$]*\.)?BrowserWindow\s*\(/g;

  let match: RegExpExecArray | null;
  while ((match = bwCallRe.exec(scrubbed)) !== null) {
    let idx = match.index + match[0].length;
    while (idx < scrubbed.length && /\s/.test(scrubbed[idx])) {
      idx += 1;
    }
    if (scrubbed[idx] !== "{") continue;
    const endIdx = findMatchingBrace(scrubbed, idx);
    if (endIdx === -1) break;
    blocks.push(scrubbed.slice(idx, endIdx + 1));
    bwCallRe.lastIndex = endIdx + 1;
  }

  return blocks;
}

function extractNamedObjectBlock(block: string, key: string): string | null {
  const re = new RegExp(`\\b${key}\\s*:\\s*\\{`);
  const match = re.exec(block);
  if (!match) return null;
  const braceStart = match.index + match[0].length - 1;
  const braceEnd = findMatchingBrace(block, braceStart);
  if (braceEnd === -1) return null;
  return block.slice(braceStart, braceEnd + 1);
}

function stripTsComments(source: string): string {
  let out = "";
  let i = 0;
  while (i < source.length) {
    const ch = source[i];
    const next = source[i + 1];
    if (ch === "/" && next === "/") {
      while (i < source.length && source[i] !== "\n") i += 1;
      continue;
    }
    if (ch === "/" && next === "*") {
      i += 2;
      while (i < source.length && !(source[i] === "*" && source[i + 1] === "/")) i += 1;
      i += 2;
      continue;
    }
    if (ch === '"' || ch === "'" || ch === "`") {
      const quote = ch;
      out += ch;
      i += 1;
      while (i < source.length) {
        if (source[i] === "\\") {
          out += source.slice(i, i + 2);
          i += 2;
          continue;
        }
        out += source[i];
        if (source[i] === quote) {
          i += 1;
          break;
        }
        i += 1;
      }
      continue;
    }
    out += ch;
    i += 1;
  }
  return out;
}

function stripHtmlComments(source: string): string {
  let out = "";
  let i = 0;
  while (i < source.length) {
    if (source.startsWith("<!--", i)) {
      const stdEnd = source.indexOf("-->", i + 4);
      const bangEnd = source.indexOf("--!>", i + 4);
      let closeIdx = -1;
      let closeLen = 0;
      if (stdEnd !== -1 && (bangEnd === -1 || stdEnd < bangEnd)) {
        closeIdx = stdEnd;
        closeLen = 3;
      } else if (bangEnd !== -1) {
        closeIdx = bangEnd;
        closeLen = 4;
      }
      if (closeIdx === -1) break;
      i = closeIdx + closeLen;
      continue;
    }
    out += source[i];
    i += 1;
  }
  return out;
}

describe("Electron BrowserWindow hardening invariants (AUD-19)", () => {
  it("enforces hardened webPreferences on every new BrowserWindow call in window-lifecycle.ts", () => {
    const lifecycleSource = fs.readFileSync(path.join(__dirname, "window-lifecycle.ts"), "utf-8");
    const blocks = extractBrowserWindowOptionBlocks(lifecycleSource);

    expect(blocks.length).toBeGreaterThanOrEqual(3);
    for (const block of blocks) {
      const webPrefs = extractNamedObjectBlock(block, "webPreferences");
      expect(webPrefs).not.toBeNull();
      expect(webPrefs).toMatch(/contextIsolation\s*:\s*true/);
      expect(webPrefs).toMatch(/nodeIntegration\s*:\s*false/);
      expect(webPrefs).toMatch(/sandbox\s*:\s*true/);
      expect(webPrefs).not.toMatch(/webSecurity\s*:\s*false/);
      expect(webPrefs).not.toMatch(/webviewTag\s*:\s*true/);
      expect(webPrefs).not.toMatch(/allowRunningInsecureContent\s*:\s*true/);
      expect(webPrefs).not.toMatch(/nodeIntegrationInWorker\s*:\s*true/);
      expect(webPrefs).not.toMatch(/nodeIntegrationInSubFrames\s*:\s*true/);
      expect(webPrefs).not.toMatch(/experimentalFeatures\s*:\s*true/);
    }
  });

  it("handles HTML5 --!> comment close and TS comments / electron.BrowserWindow calls in scanners", () => {
    expect(stripHtmlComments("<!-- hide --!><webview src='https://evil'></webview>")).toBe(
      "<webview src='https://evil'></webview>",
    );
    expect(stripHtmlComments("a<!-- normal -->b")).toBe("ab");

    const synthetic = `
      // new BrowserWindow({ ignored: true })
      const win = new electron.BrowserWindow({
        // stray closing brace in comment: }
        width: 800,
        webPreferences: {
          contextIsolation: true,
          nodeIntegration: false,
          sandbox: true,
        },
      });
    `;
    const blocks = extractBrowserWindowOptionBlocks(synthetic);
    expect(blocks).toHaveLength(1);
    const prefs = extractNamedObjectBlock(blocks[0], "webPreferences");
    expect(prefs).toMatch(/contextIsolation\s*:\s*true/);
    expect(prefs).not.toContain("ignored");
  });

  it("contains zero <webview tags in electron/*.html and non-test electron/*.ts", () => {
    const entries = fs.readdirSync(__dirname);
    const targets = entries.filter(
      (name) =>
        name.endsWith(".html") || (name.endsWith(".ts") && !name.endsWith(".test.ts")),
    );
    expect(targets.length).toBeGreaterThan(0);

    for (const fileName of targets) {
      const raw = fs.readFileSync(path.join(__dirname, fileName), "utf-8");
      const scrubbed = fileName.endsWith(".html")
        ? stripHtmlComments(raw)
        : stripTsComments(raw);
      expect(scrubbed, `unexpected <webview tag in ${fileName}`).not.toMatch(/<webview\b/i);
    }
  });

  it("fails closed in isTrustedIpcSender on missing sender, null origin, cross-origin, and preview paths", () => {
    const allowedOrigin = "http://127.0.0.1:47631";

    expect(isTrustedIpcSender(undefined, allowedOrigin)).toBe(false);
    expect(isTrustedIpcSender({}, allowedOrigin)).toBe(false);
    expect(isTrustedIpcSender({ senderFrame: null }, allowedOrigin)).toBe(false);
    expect(isTrustedIpcSender({ senderFrame: { url: "" } }, allowedOrigin)).toBe(false);
    expect(isTrustedIpcSender({ senderFrame: { url: "null" } }, allowedOrigin)).toBe(false);
    expect(
      isTrustedIpcSender({ senderFrame: { url: `${allowedOrigin}/missions` } }, "null"),
    ).toBe(false);
    expect(
      isTrustedIpcSender({ senderFrame: { url: "https://evil.example/missions" } }, allowedOrigin),
    ).toBe(false);
    expect(
      isTrustedIpcSender(
        { senderFrame: { url: `${allowedOrigin}/api/local/preview/tok/mission-1/index.html` } },
        allowedOrigin,
      ),
    ).toBe(false);
    expect(
      isTrustedIpcSender({ senderFrame: { url: `${allowedOrigin}/missions` } }, allowedOrigin),
    ).toBe(true);
  });
});
