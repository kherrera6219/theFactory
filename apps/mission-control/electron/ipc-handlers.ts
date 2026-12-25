import path from "path";
import { app, type BrowserWindow, dialog, ipcMain, shell } from "electron";

import { resolveAllowedArtifactDir } from "./security";
import { generateDiagnostics } from "./diagnostics";
import { IPC_CHANNELS } from "../app/lib/electron-bridge";
import { STARTING_WINDOW_ACTIONS } from "./wizard-ipc-channels";

const ALLOWED_OPEN_DIALOG_PROPERTIES = new Set<
  "openFile" | "openDirectory" | "multiSelections"
>(["openFile", "openDirectory", "multiSelections"]);

function sanitizeDialogTitle(value: unknown, fallback?: string): string | undefined {
  if (typeof value !== "string") return fallback;
  const cleaned = value.replace(/\0/g, "").trim().slice(0, 120);
  return cleaned || fallback;
}

function sanitizeDialogFilters(
  value: unknown,
): Array<{ name: string; extensions: string[] }> | undefined {
  if (!Array.isArray(value)) return undefined;
  const out: Array<{ name: string; extensions: string[] }> = [];
  for (const item of value.slice(0, 20)) {
    if (!item || typeof item !== "object") continue;
    const candidate = item as { name?: unknown; extensions?: unknown };
    const name =
      typeof candidate.name === "string"
        ? candidate.name.replace(/\0/g, "").trim().slice(0, 80)
        : "";
    if (!name || !Array.isArray(candidate.extensions)) continue;
    const extensions = candidate.extensions
      .slice(0, 20)
      .filter((ext): ext is string => typeof ext === "string" && /^[a-zA-Z0-9]{1,16}$/.test(ext));
    if (extensions.length > 0) {
      out.push({ name, extensions });
    }
  }
  return out.length > 0 ? out : undefined;
}

function sanitizeDialogDefaultPath(value: unknown): string | undefined {
  if (typeof value !== "string") return undefined;
  const trimmed = value.trim();
  if (
    !trimmed ||
    trimmed.length > 260 ||
    trimmed.includes("\0") ||
    trimmed.startsWith("\\\\") ||
    trimmed.startsWith("//")
  ) {
    return undefined;
  }
  return trimmed;
}

export function registerIpcHandlers(deps: {
  getMainWindow: () => BrowserWindow | null;
  getStatusWindow: () => BrowserWindow | null;
  openLogs: () => void;
}): void {
  ipcMain.on(STARTING_WINDOW_ACTIONS.OPEN_LOGS, () => deps.openLogs());
  ipcMain.on(STARTING_WINDOW_ACTIONS.HIDE, () => deps.getStatusWindow()?.hide());

  // ── IPC: 7A Window controls ──────────────────────────────────────────────
  ipcMain.on(IPC_CHANNELS.WINDOW_MINIMIZE, () => deps.getMainWindow()?.minimize());

  ipcMain.on(IPC_CHANNELS.WINDOW_MAXIMIZE, () => {
    const mainWindow = deps.getMainWindow();
    if (mainWindow?.isMaximized()) {
      mainWindow.unmaximize();
    } else {
      mainWindow?.maximize();
    }
  });

  // The titlebar's close button follows the same rule as the window's own:
  // hide to tray, don't quit.
  ipcMain.on(IPC_CHANNELS.WINDOW_CLOSE, () => deps.getMainWindow()?.close());

  ipcMain.handle(IPC_CHANNELS.WINDOW_IS_MAXIMIZED, () => deps.getMainWindow()?.isMaximized() ?? false);

  // ── IPC: 7C File system dialogs ─────────────────────────────────────────
  ipcMain.handle(
    IPC_CHANNELS.FS_SHOW_OPEN,
    async (
      _,
      options: {
        title?: string;
        properties?: ("openFile" | "openDirectory" | "multiSelections")[];
        filters?: Array<{ name: string; extensions: string[] }>;
      } = {},
    ) => {
      const mainWindow = deps.getMainWindow();
      if (!mainWindow) return null;
      const rawOptions = options && typeof options === "object" ? options : {};
      const properties = Array.isArray(rawOptions.properties)
        ? rawOptions.properties.filter(
            (prop): prop is "openFile" | "openDirectory" | "multiSelections" =>
              typeof prop === "string" &&
              ALLOWED_OPEN_DIALOG_PROPERTIES.has(
                prop as "openFile" | "openDirectory" | "multiSelections",
              ),
          )
        : [];
      const result = await dialog.showOpenDialog(mainWindow, {
        title: sanitizeDialogTitle(rawOptions.title, "Select repository root"),
        properties: properties.length > 0 ? properties : ["openDirectory"],
        filters: sanitizeDialogFilters(rawOptions.filters),
      });
      return result.canceled ? null : result.filePaths;
    },
  );

  ipcMain.handle(
    IPC_CHANNELS.FS_SHOW_SAVE,
    async (
      _,
      options: {
        title?: string;
        defaultPath?: string;
        filters?: Array<{ name: string; extensions: string[] }>;
      } = {},
    ) => {
      const mainWindow = deps.getMainWindow();
      if (!mainWindow) return null;
      const rawOptions = options && typeof options === "object" ? options : {};
      const result = await dialog.showSaveDialog(mainWindow, {
        title: sanitizeDialogTitle(rawOptions.title),
        defaultPath: sanitizeDialogDefaultPath(rawOptions.defaultPath),
        filters: sanitizeDialogFilters(rawOptions.filters),
      });
      return result.canceled ? null : result.filePath;
    },
  );

  // ── IPC: 7F Shell artifact directory ────────────────────────────────────
  ipcMain.handle(IPC_CHANNELS.SHELL_OPEN_ARTIFACT_DIR, async (_, dirPath: string) => {
    const allowedRoots = [
      path.join(app.getPath("userData"), "output"),
      app.getPath("downloads"),
      app.getPath("documents"),
      process.env.MISSION_OUTPUT_ROOT || "",
      path.resolve(app.getAppPath(), "..", "..", "output"),
      path.resolve(app.getAppPath(), "..", "..", "workspaces"),
      path.resolve(process.cwd(), "output"),
      path.resolve(process.cwd(), "workspaces"),
    ];
    const targetDir = resolveAllowedArtifactDir(dirPath, allowedRoots);
    if (!targetDir) {
      return;
    }
    await shell.openPath(targetDir);
  });

  // ── IPC: 7E App info ────────────────────────────────────────────────────
  ipcMain.handle(IPC_CHANNELS.APP_PLATFORM, () => process.platform);

  // ── IPC: A9 Offline diagnostics bundle ──────────────────────────────────
  ipcMain.handle(IPC_CHANNELS.DIAGNOSTICS_GENERATE, () => generateDiagnostics());
}
