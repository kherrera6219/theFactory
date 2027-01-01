import path from "path";
import { app, type BrowserWindow, dialog, ipcMain, shell } from "electron";

import { classifyNavigationUrl, resolveAllowedArtifactDir } from "./security";
import { isEmbeddedEngineAvailable } from "./backend-health";
import { generateDiagnostics } from "./diagnostics";
import {
  classifyTopologyRamEstimate,
  loadRuntimeConfig,
  saveRuntimeConfig,
} from "./runtime-provider";
import { IPC_CHANNELS } from "../app/lib/electron-bridge";
import { STARTING_WINDOW_ACTIONS } from "./wizard-ipc-channels";

export const RUNTIME_IPC_CHANNELS = {
  GET_CONFIG: IPC_CHANNELS.RUNTIME_GET_CONFIG,
  SET_CONFIG: IPC_CHANNELS.RUNTIME_SET_CONFIG,
} as const;

const ALLOWED_OPEN_DIALOG_PROPERTIES = new Set<
  "openFile" | "openDirectory" | "multiSelections"
>(["openFile", "openDirectory", "multiSelections"]);

type SenderFrameEvent = {
  senderFrame?: { url?: string } | null;
};

export function isTrustedIpcSender(
  event: SenderFrameEvent | undefined,
  allowedOrigin: string | null | undefined,
  options: { allowFileProtocol?: boolean } = {},
): boolean {
  if (!event || typeof event !== "object" || !event.senderFrame) {
    return false;
  }
  const rawUrl = typeof event.senderFrame.url === "string" ? event.senderFrame.url.trim() : "";
  if (!rawUrl) {
    return false;
  }
  let parsed: URL;
  try {
    parsed = new URL(rawUrl);
  } catch {
    return false;
  }
  if (parsed.protocol === "file:") {
    return options.allowFileProtocol === true && parsed.hostname === "";
  }
  const normalizedAllowed = typeof allowedOrigin === "string" ? allowedOrigin.trim() : "";
  if (!normalizedAllowed) {
    return false;
  }
  let allowed: URL;
  try {
    allowed = new URL(normalizedAllowed);
  } catch {
    return false;
  }
  if (allowed.protocol !== "http:" && allowed.protocol !== "https:") {
    return false;
  }
  if (parsed.origin === "null" || allowed.origin === "null") {
    return false;
  }
  const normalizedPath = parsed.pathname.replace(/\/+/g, "/");
  if (normalizedPath.startsWith("/api/local/preview/")) {
    return false;
  }
  if (
    parsed.protocol !== allowed.protocol ||
    parsed.hostname !== allowed.hostname ||
    parsed.port !== allowed.port
  ) {
    return false;
  }
  return classifyNavigationUrl(rawUrl, normalizedAllowed) === "allow-internal";
}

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
  getAllowedOrigin?: () => string | null;
}): void {
  const isTrusted = (
    event: SenderFrameEvent | undefined,
    options?: { allowFileProtocol?: boolean },
  ): boolean => isTrustedIpcSender(event, deps.getAllowedOrigin?.() ?? null, options);

  ipcMain.on(STARTING_WINDOW_ACTIONS.OPEN_LOGS, (event) => {
    if (!isTrusted(event, { allowFileProtocol: true })) return;
    deps.openLogs();
  });
  ipcMain.on(STARTING_WINDOW_ACTIONS.HIDE, (event) => {
    if (!isTrusted(event, { allowFileProtocol: true })) return;
    deps.getStatusWindow()?.hide();
  });

  // ── IPC: 7A Window controls ──────────────────────────────────────────────
  ipcMain.on(IPC_CHANNELS.WINDOW_MINIMIZE, (event) => {
    if (!isTrusted(event)) return;
    deps.getMainWindow()?.minimize();
  });

  ipcMain.on(IPC_CHANNELS.WINDOW_MAXIMIZE, (event) => {
    if (!isTrusted(event)) return;
    const mainWindow = deps.getMainWindow();
    if (mainWindow?.isMaximized()) {
      mainWindow.unmaximize();
    } else {
      mainWindow?.maximize();
    }
  });

  // The titlebar's close button follows the same rule as the window's own:
  // hide to tray, don't quit.
  ipcMain.on(IPC_CHANNELS.WINDOW_CLOSE, (event) => {
    if (!isTrusted(event)) return;
    deps.getMainWindow()?.close();
  });

  ipcMain.handle(IPC_CHANNELS.WINDOW_IS_MAXIMIZED, (event) => {
    if (!isTrusted(event)) return false;
    return deps.getMainWindow()?.isMaximized() ?? false;
  });

  // ── IPC: 7C File system dialogs ─────────────────────────────────────────
  ipcMain.handle(
    IPC_CHANNELS.FS_SHOW_OPEN,
    async (
      event,
      options: {
        title?: string;
        properties?: ("openFile" | "openDirectory" | "multiSelections")[];
        filters?: Array<{ name: string; extensions: string[] }>;
      } = {},
    ) => {
      if (!isTrusted(event)) return null;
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
      event,
      options: {
        title?: string;
        defaultPath?: string;
        filters?: Array<{ name: string; extensions: string[] }>;
      } = {},
    ) => {
      if (!isTrusted(event)) return null;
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
  ipcMain.handle(IPC_CHANNELS.SHELL_OPEN_ARTIFACT_DIR, async (event, dirPath: string) => {
    if (!isTrusted(event)) {
      return;
    }
    const allowedRoots = [
      path.join(app.getPath("userData"), "output"),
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
  ipcMain.handle(IPC_CHANNELS.APP_PLATFORM, (event) => {
    if (!isTrusted(event)) return null;
    return process.platform;
  });

  // ── IPC: A9 Offline diagnostics bundle ──────────────────────────────────
  ipcMain.handle(IPC_CHANNELS.DIAGNOSTICS_GENERATE, (event) => {
    if (!isTrusted(event)) return null;
    return generateDiagnostics();
  });

  // ── IPC: 7B Container Runtime & Company-Lite Topology Config ────────────
  ipcMain.handle(RUNTIME_IPC_CHANNELS.GET_CONFIG, (event) => {
    if (!isTrusted(event)) return null;
    const config = loadRuntimeConfig(app.getPath("userData"));
    return {
      ...config,
      embeddedEngineAvailable: isEmbeddedEngineAvailable(),
      ramEstimate: classifyTopologyRamEstimate(config.topologyProfile),
    };
  });

  ipcMain.handle(
    RUNTIME_IPC_CHANNELS.SET_CONFIG,
    (
      event,
      payload: { runtimeKind?: unknown; topologyProfile?: unknown } = {},
    ) => {
      if (!isTrusted(event)) return null;
      if (payload?.runtimeKind === "embedded-wsl2" && !isEmbeddedEngineAvailable()) return null;
      const runtimeKind =
        payload?.runtimeKind === "embedded-wsl2"
          ? ("embedded-wsl2" as const)
          : payload?.runtimeKind === "external-docker"
            ? ("external-docker" as const)
            : undefined;
      const topologyProfile =
        payload?.topologyProfile === "company-lite"
          ? ("company-lite" as const)
          : payload?.topologyProfile === "full"
            ? ("full" as const)
            : undefined;
      const saved = saveRuntimeConfig(app.getPath("userData"), {
        ...(runtimeKind ? { runtimeKind } : {}),
        ...(topologyProfile ? { topologyProfile } : {}),
      });
      return {
        ...saved,
        embeddedEngineAvailable: isEmbeddedEngineAvailable(),
        ramEstimate: classifyTopologyRamEstimate(saved.topologyProfile),
      };
    },
  );
}
