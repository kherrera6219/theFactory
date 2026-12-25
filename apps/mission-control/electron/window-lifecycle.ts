import path from "path";
import { pathToFileURL } from "url";
import { app, BrowserWindow, dialog, ipcMain, Notification, shell } from "electron";

import { classifyNavigationUrl } from "./security";
import { recordProcessIncident } from "./diagnostics";
import { IPC_CHANNELS } from "../app/lib/electron-bridge";
import type { LlmProviderKeys } from "./env-generator";
import { SETUP_WIZARD_CHANNELS, STARTING_WINDOW_CHANNEL } from "./wizard-ipc-channels";
import { STARTUP_STEPS, overallProgress, type StartupStepId } from "./factory-stack";
import type { StatusUpdate } from "./starting-preload";
import type { TrayController } from "./tray";

export const allowedBundledFileUrls = new Set<string>([
  pathToFileURL(path.join(__dirname, "starting.html")).href,
  pathToFileURL(path.join(__dirname, "setup-wizard.html")).href,
]);

export function matchesBundledFileUrl(
  rawUrl: string,
  expected: string | ReadonlySet<string>,
): boolean {
  try {
    const parsed = new URL(rawUrl);
    parsed.search = "";
    parsed.hash = "";
    return typeof expected === "string" ? parsed.href === expected : expected.has(parsed.href);
  } catch {
    return false;
  }
}

/**
 * Enforce deny-by-default navigation and popup handling on every WebContents,
 * including child windows and popups created dynamically.
 */
export function registerWebContentsSecurityGuard(
  getActiveAppUrl: () => string | null,
): void {
  app.on("web-contents-created", (_event, contents) => {
    contents.setWindowOpenHandler(() => ({ action: "deny" }));
    contents.on("will-navigate", (event, url) => {
      if (matchesBundledFileUrl(url, allowedBundledFileUrls)) {
        return;
      }
      const activeAppUrl = getActiveAppUrl();
      if (activeAppUrl && classifyNavigationUrl(url, activeAppUrl) === "allow-internal") {
        return;
      }
      event.preventDefault();
    });
  });
}

export type StatusWindowController = {
  getWindow(): BrowserWindow | null;
  show(): void;
  hide(): void;
  resetStatus(): void;
  report(update: StatusUpdate): void;
  stepReport(step: StartupStepId, detail: string, fraction?: number, log?: string): void;
};

export function createStatusWindowController(options: {
  isE2E: boolean;
  logLine: (line: string) => void;
}): StatusWindowController {
  let statusWindow: BrowserWindow | null = null;
  let lastStatus: StatusUpdate = {};

  function show(): void {
    if (statusWindow && !statusWindow.isDestroyed()) {
      statusWindow.show();
      statusWindow.focus();
      return;
    }
    statusWindow = new BrowserWindow({
      width: 560,
      height: 520,
      resizable: false,
      frame: false,
      title: "theFactory — Status",
      backgroundColor: "#0d1117",
      webPreferences: {
        preload: path.join(__dirname, "starting-preload.js"),
        contextIsolation: true,
        nodeIntegration: false,
        sandbox: true,
      },
    });
    const statusHtmlPath = path.join(__dirname, "starting.html");
    const statusHtmlUrl = pathToFileURL(statusHtmlPath).href;
    void statusWindow.loadFile(statusHtmlPath);
    statusWindow.webContents.setWindowOpenHandler(({ url }) => {
      const decision = classifyNavigationUrl(url, "file://invalid");
      if (decision === "open-external" && !options.isE2E) {
        void shell.openExternal(url);
      }
      return { action: "deny" };
    });
    statusWindow.webContents.on("will-navigate", (event, url) => {
      if (!matchesBundledFileUrl(url, statusHtmlUrl)) {
        event.preventDefault();
        if (classifyNavigationUrl(url, "file://invalid") === "open-external" && !options.isE2E) {
          void shell.openExternal(url);
        }
      }
    });
    statusWindow.webContents.once("did-finish-load", () => {
      // Replay the latest state so a window reopened from the tray is current.
      statusWindow?.webContents.send(STARTING_WINDOW_CHANNEL, { ...lastStatus, steps: STARTUP_STEPS });
    });
    statusWindow.on("closed", () => {
      statusWindow = null;
    });
  }

  function hide(): void {
    if (statusWindow && !statusWindow.isDestroyed()) {
      statusWindow.close();
    }
    statusWindow = null;
  }

  function report(update: StatusUpdate): void {
    if (update.log) options.logLine(update.log);
    lastStatus = { ...lastStatus, ...update, log: undefined };
    statusWindow?.webContents.send(STARTING_WINDOW_CHANNEL, { ...update, steps: STARTUP_STEPS });
  }

  function stepReport(step: StartupStepId, detail: string, fraction = 0, log?: string): void {
    report({
      step,
      detail,
      progress: overallProgress(step, fraction),
      log: log ?? detail,
      failed: false,
    });
  }

  return {
    getWindow: () => statusWindow,
    show,
    hide,
    resetStatus: () => {
      lastStatus = {};
    },
    report,
    stepReport,
  };
}

export async function runFirstRunWizard(options: {
  isE2E: boolean;
  onQuit: () => void;
}): Promise<LlmProviderKeys> {
  return new Promise((resolve, reject) => {
    let settled = false;
    const wizardWindow = new BrowserWindow({
      width: 640,
      height: 680,
      resizable: false,
      frame: false,
      backgroundColor: "#0d1117",
      webPreferences: {
        preload: path.join(__dirname, "setup-preload.js"),
        contextIsolation: true,
        nodeIntegration: false,
        sandbox: true,
      },
    });
    const wizardHtmlPath = path.join(__dirname, "setup-wizard.html");
    const wizardHtmlUrl = pathToFileURL(wizardHtmlPath).href;
    void wizardWindow.loadFile(wizardHtmlPath);
    wizardWindow.webContents.setWindowOpenHandler(({ url }) => {
      if (classifyNavigationUrl(url, "file://invalid") === "open-external" && !options.isE2E) {
        void shell.openExternal(url);
      }
      return { action: "deny" };
    });
    wizardWindow.webContents.on("will-navigate", (event, url) => {
      if (!matchesBundledFileUrl(url, wizardHtmlUrl)) {
        event.preventDefault();
        if (classifyNavigationUrl(url, "file://invalid") === "open-external" && !options.isE2E) {
          void shell.openExternal(url);
        }
      }
    });

    const cleanup = () => {
      ipcMain.removeListener(SETUP_WIZARD_CHANNELS.SUBMIT, handleSubmit);
      ipcMain.removeListener(SETUP_WIZARD_CHANNELS.QUIT, handleQuit);
      wizardWindow.removeListener("closed", handleClosed);
    };
    const handleSubmit = (
      _event: unknown,
      keys: { gemini: string; openai: string; anthropic: string },
    ) => {
      if (settled) return;
      settled = true;
      cleanup();
      if (!wizardWindow.isDestroyed()) wizardWindow.close();
      resolve({
        gemini: keys.gemini || undefined,
        openai: keys.openai || undefined,
        anthropic: keys.anthropic || undefined,
      });
    };
    const handleQuit = () => {
      if (settled) return;
      settled = true;
      cleanup();
      options.onQuit();
      reject(new Error("First-run setup wizard cancelled."));
    };
    const handleClosed = () => {
      if (settled) return;
      settled = true;
      cleanup();
      options.onQuit();
      reject(new Error("First-run setup wizard closed before completion."));
    };
    ipcMain.on(SETUP_WIZARD_CHANNELS.SUBMIT, handleSubmit);
    ipcMain.on(SETUP_WIZARD_CHANNELS.QUIT, handleQuit);
    wizardWindow.on("closed", handleClosed);
  });
}

export type CreateMainWindowOptions = {
  resolveAppUrl: () => Promise<string>;
  setActiveAppUrl: (url: string) => void;
  isDev: boolean;
  isE2E: boolean;
  startHidden: boolean;
  isQuitting: () => boolean;
  getTray: () => TrayController | null;
  logLine: (line: string) => void;
  openLogs: () => void;
  onQuit: () => void;
  onWindowCreated: (win: BrowserWindow) => void;
  onWindowClosed: () => void;
};

export async function createMainWindow(options: CreateMainWindowOptions): Promise<BrowserWindow | null> {
  let trayHintShown = false;

  const mainWindow = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1024,
    minHeight: 640,
    show: false,
    // 7A — Hide native frame; ElectronTitlebar component draws its own.
    frame: false,
    // Matches --hgr-bg token so there's no flash of white on load.
    backgroundColor: "#0d1117",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,   // Mandatory — prevents prototype-pollution attacks.
      nodeIntegration: false,   // Never enable — direct Node access in renderer is unsafe.
      sandbox: true,            // Renderer can only use contextBridge APIs.
      spellcheck: true,         // 4F — Screen reader / accessibility aid.
      plugins: false,
    },
  });
  options.onWindowCreated(mainWindow);

  let appUrl: string;
  try {
    appUrl = await options.resolveAppUrl();
    options.setActiveAppUrl(appUrl);
  } catch (error) {
    console.error("Failed to start embedded Next.js server:", error);
    dialog.showErrorBox(
      "Failed to Start Mission Control",
      error instanceof Error ? error.message : "Unknown error starting the embedded server.",
    );
    options.onQuit();
    return null;
  }

  let loadRetries = 0;
  mainWindow.webContents.on("did-finish-load", () => {
    loadRetries = 0;
  });
  mainWindow.webContents.on(
    "did-fail-load",
    (_event, errorCode, errorDescription, validatedURL, isMainFrame) => {
      if (!isMainFrame || errorCode === -3 || options.isQuitting()) return;
      options.logLine(`renderer did-fail-load (${errorCode}): ${errorDescription} [${validatedURL}]`);
      recordProcessIncident("did-fail-load", { errorCode, errorDescription, validatedURL });
      if (loadRetries < 1) {
        loadRetries += 1;
        setTimeout(() => {
          if (!options.isQuitting() && !mainWindow.isDestroyed()) {
            void mainWindow.loadURL(appUrl).catch((error) => {
              options.logLine(`retry loadURL failed: ${String(error)}`);
            });
          }
        }, 1_500);
        return;
      }
      if (options.isE2E || mainWindow.isDestroyed()) return;
      void dialog
        .showMessageBox(mainWindow, {
          type: "error",
          title: "Mission Control failed to load",
          message: "The interface could not load from the local server.",
          detail: `${errorDescription} (code ${errorCode})`,
          buttons: ["Reload Mission Control", "Open Logs Folder", "Quit"],
          defaultId: 0,
          cancelId: 2,
          noLink: true,
        })
        .then(({ response }) => {
          if (response === 0 && !mainWindow.isDestroyed()) {
            loadRetries = 0;
            void mainWindow.loadURL(appUrl).catch((error) => {
              options.logLine(`manual reload failed: ${String(error)}`);
            });
          } else if (response === 1) {
            options.openLogs();
          } else if (response === 2) {
            options.onQuit();
          }
        });
    },
  );

  mainWindow.webContents.on("render-process-gone", (_event, details) => {
    if (options.isQuitting() || details.reason === "clean-exit") return;
    options.logLine(`render-process-gone: reason=${details.reason} exitCode=${details.exitCode}`);
    recordProcessIncident("render-process-gone", {
      reason: details.reason,
      exitCode: details.exitCode,
    });
    if (options.isE2E || mainWindow.isDestroyed()) return;
    void dialog
      .showMessageBox(mainWindow, {
        type: "error",
        title: "Mission Control crashed",
        message: "The Mission Control window stopped unexpectedly.",
        detail: `Reason: ${details.reason} (exit code ${details.exitCode}).`,
        buttons: ["Reload Mission Control", "Open Logs Folder", "Quit"],
        defaultId: 0,
        cancelId: 2,
        noLink: true,
      })
      .then(({ response }) => {
        if (response === 0 && !mainWindow.isDestroyed()) {
          loadRetries = 0;
          void mainWindow.loadURL(appUrl).catch((error) => {
            options.logLine(`reload after renderer crash failed: ${String(error)}`);
          });
        } else if (response === 1) {
          options.openLogs();
        } else if (response === 2) {
          options.onQuit();
        }
      });
  });

  mainWindow.once("ready-to-show", () => {
    if (!options.startHidden) mainWindow.show();
  });
  void mainWindow.loadURL(appUrl).catch((error) => {
    console.error(`Failed to load Mission Control UI from ${appUrl}:`, error);
  });

  // Security — allow only exact app-origin navigation; only http(s) may open externally.
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    const decision = classifyNavigationUrl(url, appUrl);
    if (decision === "allow-internal") {
      return { action: "allow" };
    }
    if (decision === "open-external" && !options.isE2E) {
      void shell.openExternal(url);
    }
    return { action: "deny" };
  });

  mainWindow.webContents.on("will-navigate", (event, url) => {
    const decision = classifyNavigationUrl(url, appUrl);
    if (decision === "allow-internal") {
      return;
    }
    event.preventDefault();
    if (decision === "open-external" && !options.isE2E) {
      void shell.openExternal(url);
    }
  });

  if (options.isDev) {
    mainWindow.webContents.openDevTools({ mode: "detach" });
  }

  mainWindow.on("maximize", () =>
    mainWindow.webContents.send(IPC_CHANNELS.WINDOW_STATE_CHANGED, true),
  );
  mainWindow.on("unmaximize", () =>
    mainWindow.webContents.send(IPC_CHANNELS.WINDOW_STATE_CHANGED, false),
  );

  // Operator decision (2026-09-27): closing the window keeps theFactory
  // running in the tray. Only an explicit quit ends the app.
  mainWindow.on("close", (event) => {
    if (options.isQuitting() || options.isE2E || !options.getTray()) return;
    event.preventDefault();
    mainWindow.hide();
    if (!trayHintShown && Notification.isSupported()) {
      trayHintShown = true;
      new Notification({
        title: "theFactory is still running",
        body: "Missions keep running. Use the tray icon to reopen, stop the factory, or quit.",
      }).show();
    }
  });

  mainWindow.on("closed", () => {
    options.onWindowClosed();
  });

  return mainWindow;
}
