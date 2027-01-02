import fs from "fs";
import path from "path";
import { app, BrowserWindow, dialog, shell } from "electron";

import { setupTray, type TrayController } from "./tray";
import { setupUpdater } from "./updater"; // version IPC only — auto-update disabled
import { installCrashHandlers, recordProcessIncident } from "./diagnostics";
import { createEmbeddedServerController } from "./preview-auth";
import {
  createBackendHealthController,
  HEALTH_POLL_MS,
  resolveActiveRuntimeProvider,
} from "./backend-health";
import { acquireRuntimeLock, type RuntimeLockHandle } from "./runtime-provider";
import {
  createMainWindow,
  createStatusWindowController,
  registerWebContentsSecurityGuard,
  runFirstRunWizard,
} from "./window-lifecycle";
import { registerIpcHandlers } from "./ipc-handlers";

/**
 * Product name, and therefore the user-data folder. Electron otherwise names
 * the folder after package.json "name" (mission-control), which is not where
 * the docs point operators for logs, nor where the uninstaller's "Remove
 * everything" deletes app data ($APPDATA\${PRODUCT_NAME} in installer.nsh).
 * Must run before anything calls app.getPath("userData").
 */
export const PRODUCT_NAME = "theFactory Mission Control";
app.setName(PRODUCT_NAME);
app.setPath("userData", path.join(app.getPath("appData"), PRODUCT_NAME));

// A8 — install application-boundary crash handlers before anything else can throw.
installCrashHandlers();

const isDev = process.env.ELECTRON_DEV === "1";
const isE2E = process.env.ELECTRON_E2E === "1";
/** Launched by "Start with Windows": come up in the tray, no window. */
const startHidden = process.argv.includes("--hidden");
const NEXT_DEV_PORT = 3100; // Match next dev --port in package.json
/**
 * Registry value name for "Start with Windows". Must match the value the NSIS
 * finish page writes (build/installer.nsh) and the appId electron-builder uses
 * as the AppUserModelID, so the app and the installer see one setting.
 */
const AUTOSTART_NAME = "com.holygrail.mission-control";

let mainWindow: BrowserWindow | null = null;
let tray: TrayController | null = null;
let runtimeLock: RuntimeLockHandle | null = null;
let isQuitting = false;
let activeAppUrl: string | null = null;

// Second launch (desktop shortcut while already in the tray): surface the
// running instance instead of starting a second copy of everything.
if (!isE2E && !app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => showMainWindow());
}

// ── Logging ─────────────────────────────────────────────────────────────────
function logsDir(): string {
  const dir = path.join(app.getPath("userData"), "Logs");
  fs.mkdirSync(dir, { recursive: true });
  return dir;
}

const MAX_LOG_BYTES = 10 * 1024 * 1024;
const MAX_LOG_BACKUPS = 3;

function rotateLogFileIfNeeded(logFilePath: string): void {
  try {
    if (!fs.existsSync(logFilePath)) return;
    const stats = fs.statSync(logFilePath);
    if (stats.size < MAX_LOG_BYTES) return;
    for (let idx = MAX_LOG_BACKUPS; idx >= 1; idx -= 1) {
      const src = idx === 1 ? logFilePath : `${logFilePath}.${idx - 1}`;
      const dst = `${logFilePath}.${idx}`;
      if (!fs.existsSync(src)) continue;
      if (idx === MAX_LOG_BACKUPS && fs.existsSync(dst)) {
        fs.rmSync(dst, { force: true });
      }
      fs.renameSync(src, dst);
    }
  } catch {
    // Best-effort log rotation; never fail startup or runtime logging.
  }
}

function logLine(line: string): void {
  const stamped = `${new Date().toISOString()} ${line}`;
  console.log(stamped);
  try {
    const logPath = path.join(logsDir(), "factory.log");
    rotateLogFileIfNeeded(logPath);
    fs.appendFileSync(logPath, stamped + "\n", "utf-8");
  } catch {
    // Logging must never break startup.
  }
}

function openLogs(): void {
  void shell.openPath(logsDir());
}

// ── Controllers ─────────────────────────────────────────────────────────────
const statusWindow = createStatusWindowController({ isE2E, logLine });
const embeddedServer = createEmbeddedServerController({
  logLine,
  isQuitting: () => isQuitting,
});
const backend = createBackendHealthController({
  logLine,
  getTray: () => tray,
  showStatusWindow: () => statusWindow.show(),
  hideStatusWindow: () => statusWindow.hide(),
  resetStatus: () => statusWindow.resetStatus(),
  report: (update) => statusWindow.report(update),
  stepReport: (step, detail, fraction, log) => statusWindow.stepReport(step, detail, fraction, log),
  runFirstRunWizard: () =>
    runFirstRunWizard({
      isE2E,
      onQuit: () => {
        isQuitting = true;
        app.quit();
      },
    }),
});

// ── Start with Windows (opt-in, off by default) ────────────────────────────
function loginItemQuery() {
  return { path: process.execPath, args: ["--hidden"], name: AUTOSTART_NAME };
}

function isAutoStartEnabled(): boolean {
  if (process.platform !== "win32" || !app.isPackaged) return false;
  return app.getLoginItemSettings(loginItemQuery()).openAtLogin;
}

function setAutoStart(enabled: boolean): void {
  if (process.platform !== "win32" || !app.isPackaged) return;
  app.setLoginItemSettings({ ...loginItemQuery(), openAtLogin: enabled });
  logLine(`start with Windows ${enabled ? "enabled" : "disabled"}`);
  tray?.refresh();
}

// ── Window lifecycle ────────────────────────────────────────────────────────
async function openMainWindow(): Promise<void> {
  await createMainWindow({
    resolveAppUrl: () =>
      isDev ? Promise.resolve(`http://localhost:${NEXT_DEV_PORT}`) : embeddedServer.start(),
    setActiveAppUrl: (url) => {
      activeAppUrl = url;
    },
    isDev,
    isE2E,
    startHidden,
    isQuitting: () => isQuitting,
    getTray: () => tray,
    logLine,
    openLogs,
    onQuit: () => {
      isQuitting = true;
      app.quit();
    },
    onWindowCreated: (win) => {
      mainWindow = win;
    },
    onWindowClosed: () => {
      mainWindow = null;
    },
  });
}

let openingMainWindow: Promise<void> | null = null;
let healthPollInFlight = false;
let healthPollTimer: ReturnType<typeof setInterval> | null = null;

function focusMainWindow(route?: string): void {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  if (mainWindow.isMinimized()) mainWindow.restore();
  mainWindow.show();
  mainWindow.focus();
  if (route) mainWindow.webContents.send("navigate", route);
}

function showMainWindow(route?: string): void {
  if (!mainWindow) {
    if (openingMainWindow || isQuitting) return;
    openingMainWindow = openMainWindow()
      .catch((error) => {
        logLine(`openMainWindow failed: ${String(error)}`);
      })
      .finally(() => {
        openingMainWindow = null;
        if (!isQuitting) focusMainWindow(route);
      });
    return;
  }
  focusMainWindow(route);
}

// ── App lifecycle ───────────────────────────────────────────────────────────
app.whenReady().then(async () => {
  if (!isE2E) {
    const activeRuntime = resolveActiveRuntimeProvider();
    runtimeLock = acquireRuntimeLock(app.getPath("userData"), activeRuntime.config.runtimeKind);
    if (!runtimeLock.acquired) {
      logLine(
        `runtime lock conflict: ${runtimeLock.conflictBackend ?? "other"} already owns this installation`,
      );
    }
    tray = setupTray({
      showWindow: (route) => showMainWindow(route),
      showStatus: () => statusWindow.show(),
      openLogs,
      startFactory: () => {
        void backend.ensureBackendReady({ interactive: true }).then((ok) => {
          if (ok) statusWindow.hide();
        });
      },
      stopFactory: () => void backend.stopFactory(),
      isAutoStartEnabled,
      setAutoStart,
      quit: () => {
        isQuitting = true;
        app.quit();
      },
      quitAndStop: () => {
        void backend.stopFactory().finally(() => {
          isQuitting = true;
          app.quit();
        });
      },
    });
    const backendReady = await backend.ensureBackendReady({ interactive: !startHidden });
    if (!backendReady && !startHidden) {
      const { response } = await dialog.showMessageBox({
        type: "error",
        title: "theFactory could not start",
        message: "The factory backend did not start.",
        detail: "The status window and the logs folder show what happened. You can retry from the tray.",
        buttons: ["Open logs folder", "Keep in tray", "Quit"],
        defaultId: 1,
        cancelId: 2,
        noLink: true,
      });
      if (response === 0) openLogs();
      if (response === 2) {
        isQuitting = true;
        app.quit();
        return;
      }
    } else {
      statusWindow.hide();
    }
    healthPollTimer = setInterval(() => {
      if (healthPollInFlight) return;
      healthPollInFlight = true;
      void backend.pollHealth().finally(() => {
        healthPollInFlight = false;
      });
    }, HEALTH_POLL_MS);
  }
  await openMainWindow();

  setupUpdater(() => activeAppUrl);

  registerIpcHandlers({
    getMainWindow: () => mainWindow,
    getStatusWindow: () => statusWindow.getWindow(),
    openLogs,
    getAllowedOrigin: () => activeAppUrl,
  });
});

registerWebContentsSecurityGuard(() => activeAppUrl);

// macOS: re-open window when dock icon is clicked and no windows are open.
app.on("activate", () => {
  if (BrowserWindow.getAllWindows().length === 0) {
    void openMainWindow();
  }
});

// The tray keeps the app alive with no windows open; without a tray (E2E),
// closing the last window quits as before.
app.on("window-all-closed", () => {
  if (!tray && process.platform !== "darwin") {
    app.quit();
  }
});

app.on("child-process-gone", (_event, details) => {
  logLine(`child-process-gone: type=${details.type} reason=${details.reason} exitCode=${details.exitCode}`);
  recordProcessIncident("child-process-gone", {
    type: details.type,
    reason: details.reason,
    exitCode: details.exitCode,
  });
});

app.on("before-quit", () => {
  isQuitting = true;
  if (healthPollTimer) {
    clearInterval(healthPollTimer);
    healthPollTimer = null;
  }
  embeddedServer.stop();
  tray?.destroy();
  runtimeLock?.release();
});
