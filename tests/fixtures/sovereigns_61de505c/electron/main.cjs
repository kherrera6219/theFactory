'use strict';

const fs = require('node:fs/promises');
const path = require('node:path');
const process = require('node:process');
const { app, BrowserWindow, ipcMain, Menu, session } = require('electron');

const APP_TITLE = 'Sovereigns of the Arcane';
const BG_ABYSS = '#0B0E17';
const MIN_WIDTH = 1280;
const MIN_HEIGHT = 720;
const DEFAULT_WIDTH = 1440;
const DEFAULT_HEIGHT = 900;

const SLOT_ID_PATTERN = /^[a-zA-Z0-9_-]{1,48}$/;
const SAVE_EXTENSION = '.json';
const MAX_SAVE_PAYLOAD_BYTES = 5 * 1024 * 1024;

const IPC_CHANNELS = Object.freeze({
  GET_APP_INFO: 'sovereigns:get-app-info',
  SAVE_SLOT: 'sovereigns:save-slot',
  LOAD_SLOT: 'sovereigns:load-slot',
  DELETE_SLOT: 'sovereigns:delete-slot',
  LIST_SLOTS: 'sovereigns:list-slots',
  TOGGLE_FULLSCREEN: 'sovereigns:toggle-fullscreen',
  QUIT_APP: 'sovereigns:quit-app',
});

let mainWindow = null;

function getDevServerUrl() {
  const raw = process.env.VITE_DEV_SERVER_URL;
  if (typeof raw !== 'string' || raw.trim().length === 0) {
    return null;
  }
  try {
    const parsed = new URL(raw.trim());
    const isLocalHost =
      parsed.hostname === '127.0.0.1' ||
      parsed.hostname === 'localhost' ||
      parsed.hostname === '[::1]';
    if ((parsed.protocol === 'http:' || parsed.protocol === 'https:') && isLocalHost) {
      return parsed.toString();
    }
  } catch {
    return null;
  }
  return null;
}

function getSavesDirectory() {
  return path.join(app.getPath('userData'), 'saves');
}

async function ensureSavesDirectory() {
  const dir = getSavesDirectory();
  await fs.mkdir(dir, { recursive: true });
  return dir;
}

function isValidSlotId(slotId) {
  return typeof slotId === 'string' && SLOT_ID_PATTERN.test(slotId);
}

function resolveSafeSlotPath(slotId) {
  if (!isValidSlotId(slotId)) {
    return null;
  }
  const savesDir = path.resolve(getSavesDirectory());
  const targetPath = path.resolve(path.join(savesDir, `${slotId}${SAVE_EXTENSION}`));
  if (!targetPath.startsWith(`${savesDir}${path.sep}`)) {
    return null;
  }
  return targetPath;
}

function validateSavePayload(payloadJson) {
  if (typeof payloadJson !== 'string' || payloadJson.length === 0) {
    return { ok: false, error: 'Save payload must be a non-empty JSON string.' };
  }
  const byteLength = Buffer.byteLength(payloadJson, 'utf8');
  if (byteLength > MAX_SAVE_PAYLOAD_BYTES) {
    return { ok: false, error: 'Save payload exceeds maximum allowed size.' };
  }
  try {
    const parsed = JSON.parse(payloadJson);
    if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
      return { ok: false, error: 'Save payload root must be a JSON object.' };
    }
  } catch {
    return { ok: false, error: 'Save payload is not valid JSON.' };
  }
  return { ok: true };
}

function isAllowedRequestUrl(rawUrl, devServerUrl) {
  try {
    const parsed = new URL(rawUrl);
    if (parsed.protocol === 'file:' || parsed.protocol === 'data:' || parsed.protocol === 'blob:') {
      return true;
    }
    if (devServerUrl) {
      const devOrigin = new URL(devServerUrl).origin;
      if (parsed.origin === devOrigin) {
        return true;
      }
      if (parsed.protocol === 'ws:' || parsed.protocol === 'wss:') {
        const devHost = new URL(devServerUrl).hostname;
        if (parsed.hostname === devHost) {
          return true;
        }
      }
      if (parsed.protocol === 'devtools:') {
        return true;
      }
    }
  } catch {
    return false;
  }
  return false;
}

function buildContentSecurityPolicy(devServerUrl) {
  if (devServerUrl) {
    const devOrigin = new URL(devServerUrl).origin;
    const wsOrigin = devOrigin.replace(/^http/i, 'ws');
    return [
      `default-src 'self' ${devOrigin}`,
      `script-src 'self' 'unsafe-inline' ${devOrigin}`,
      `style-src 'self' 'unsafe-inline' ${devOrigin}`,
      `img-src 'self' data: blob: ${devOrigin}`,
      `font-src 'self' data: ${devOrigin}`,
      `connect-src 'self' ${devOrigin} ${wsOrigin}`,
      `media-src 'self' blob: data:`,
      `object-src 'none'`,
      `base-uri 'self'`,
      `form-action 'none'`,
    ].join('; ');
  }

  return [
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self' data:",
    "connect-src 'self'",
    "media-src 'self' blob: data:",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'none'",
  ].join('; ');
}

function configureSessionSecurity(devServerUrl) {
  const defaultSession = session.defaultSession;
  if (!defaultSession) {
    return;
  }

  defaultSession.webRequest.onBeforeRequest((details, callback) => {
    const allowed = isAllowedRequestUrl(details.url, devServerUrl);
    callback({ cancel: !allowed });
  });

  const cspHeader = buildContentSecurityPolicy(devServerUrl);
  defaultSession.webRequest.onHeadersReceived((details, callback) => {
    const responseHeaders = Object.assign({}, details.responseHeaders, {
      'Content-Security-Policy': [cspHeader],
    });
    callback({ responseHeaders });
  });
}

function createMainWindow(devServerUrl) {
  const preloadPath = path.join(__dirname, 'preload.cjs');

  const win = new BrowserWindow({
    title: APP_TITLE,
    width: DEFAULT_WIDTH,
    height: DEFAULT_HEIGHT,
    minWidth: MIN_WIDTH,
    minHeight: MIN_HEIGHT,
    backgroundColor: BG_ABYSS,
    show: false,
    autoHideMenuBar: true,
    webPreferences: {
      preload: preloadPath,
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      nodeIntegrationInWorker: false,
      nodeIntegrationInSubFrames: false,
      webSecurity: true,
      allowRunningInsecureContent: false,
      spellcheck: false,
    },
  });

  win.once('ready-to-show', () => {
    if (!win.isDestroyed()) {
      win.show();
    }
  });

  win.on('closed', () => {
    if (mainWindow === win) {
      mainWindow = null;
    }
  });

  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));

  win.webContents.on('will-navigate', (event, targetUrl) => {
    if (!isAllowedRequestUrl(targetUrl, devServerUrl)) {
      event.preventDefault();
    }
  });

  if (devServerUrl) {
    void win.loadURL(devServerUrl);
  } else {
    const indexHtmlPath = path.join(__dirname, '..', 'dist', 'index.html');
    void win.loadFile(indexHtmlPath);
  }

  mainWindow = win;
  return win;
}

function registerIpcHandlers() {
  ipcMain.handle(IPC_CHANNELS.GET_APP_INFO, () => ({
    name: app.getName() || APP_TITLE,
    version: app.getVersion() || '1.0.0',
    platform: process.platform,
    isDesktop: true,
  }));

  ipcMain.handle(IPC_CHANNELS.SAVE_SLOT, async (_event, slotId, payloadJson) => {
    const filePath = resolveSafeSlotPath(slotId);
    if (!filePath) {
      return { ok: false, error: 'Invalid save slot identifier.' };
    }
    const validation = validateSavePayload(payloadJson);
    if (!validation.ok) {
      return validation;
    }
    try {
      await ensureSavesDirectory();
      const tempPath = `${filePath}.tmp`;
      await fs.writeFile(tempPath, payloadJson, 'utf8');
      await fs.rename(tempPath, filePath);
      return { ok: true };
    } catch (err) {
      return {
        ok: false,
        error: err instanceof Error ? err.message : 'Failed to write save slot.',
      };
    }
  });

  ipcMain.handle(IPC_CHANNELS.LOAD_SLOT, async (_event, slotId) => {
    const filePath = resolveSafeSlotPath(slotId);
    if (!filePath) {
      return { ok: false, error: 'Invalid save slot identifier.' };
    }
    try {
      const stat = await fs.stat(filePath);
      if (!stat.isFile() || stat.size > MAX_SAVE_PAYLOAD_BYTES) {
        return { ok: false, error: 'Save slot file is invalid or exceeds size limit.' };
      }
      const raw = await fs.readFile(filePath, 'utf8');
      const validation = validateSavePayload(raw);
      if (!validation.ok) {
        return validation;
      }
      return { ok: true, data: raw };
    } catch (err) {
      return {
        ok: false,
        error: err instanceof Error ? err.message : 'Failed to load save slot.',
      };
    }
  });

  ipcMain.handle(IPC_CHANNELS.DELETE_SLOT, async (_event, slotId) => {
    const filePath = resolveSafeSlotPath(slotId);
    if (!filePath) {
      return { ok: false, error: 'Invalid save slot identifier.' };
    }
    try {
      await fs.unlink(filePath);
      return { ok: true };
    } catch (err) {
      if (err && typeof err === 'object' && err.code === 'ENOENT') {
        return { ok: true };
      }
      return {
        ok: false,
        error: err instanceof Error ? err.message : 'Failed to delete save slot.',
      };
    }
  });

  ipcMain.handle(IPC_CHANNELS.LIST_SLOTS, async () => {
    try {
      const dir = await ensureSavesDirectory();
      const entries = await fs.readdir(dir, { withFileTypes: true });
      const slots = [];

      for (const entry of entries) {
        if (!entry.isFile() || !entry.name.endsWith(SAVE_EXTENSION)) {
          continue;
        }
        const slotId = entry.name.slice(0, -SAVE_EXTENSION.length);
        if (!isValidSlotId(slotId)) {
          continue;
        }
        const fullPath = path.join(dir, entry.name);
        try {
          const stat = await fs.stat(fullPath);
          if (stat.isFile() && stat.size <= MAX_SAVE_PAYLOAD_BYTES) {
            slots.push({
              slotId,
              modifiedAt: stat.mtime.toISOString(),
              sizeBytes: stat.size,
            });
          }
        } catch {
          // Skip unreadable save entries without failing the listing.
        }
      }

      slots.sort((a, b) => b.modifiedAt.localeCompare(a.modifiedAt));
      return { ok: true, data: slots };
    } catch (err) {
      return {
        ok: false,
        error: err instanceof Error ? err.message : 'Failed to list save slots.',
      };
    }
  });

  ipcMain.handle(IPC_CHANNELS.TOGGLE_FULLSCREEN, (event) => {
    const win = BrowserWindow.fromWebContents(event.sender) || mainWindow;
    if (!win || win.isDestroyed()) {
      return false;
    }
    const nextState = !win.isFullScreen();
    win.setFullScreen(nextState);
    return nextState;
  });

  ipcMain.handle(IPC_CHANNELS.QUIT_APP, () => {
    app.quit();
  });
}

function bootstrapDesktopApp() {
  const singleInstanceLock = app.requestSingleInstanceLock();
  if (!singleInstanceLock) {
    app.quit();
    return;
  }

  app.on('second-instance', () => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      if (mainWindow.isMinimized()) {
        mainWindow.restore();
      }
      mainWindow.focus();
    }
  });

  app.whenReady().then(() => {
    const devServerUrl = getDevServerUrl();
    Menu.setApplicationMenu(null);
    configureSessionSecurity(devServerUrl);
    registerIpcHandlers();
    createMainWindow(devServerUrl);

    app.on('activate', () => {
      if (BrowserWindow.getAllWindows().length === 0) {
        createMainWindow(devServerUrl);
      }
    });
  });

  app.on('window-all-closed', () => {
    if (process.platform !== 'darwin') {
      app.quit();
    }
  });
}

bootstrapDesktopApp();

