'use strict';

const { contextBridge, ipcRenderer } = require('electron');

const SLOT_ID_PATTERN = /^[a-zA-Z0-9_-]{1,48}$/;
const MAX_SAVE_PAYLOAD_CHARS = 2 * 1024 * 1024;

const IPC_CHANNELS = Object.freeze({
  GET_APP_INFO: 'sovereigns:get-app-info',
  SAVE_SLOT: 'sovereigns:save-slot',
  LOAD_SLOT: 'sovereigns:load-slot',
  DELETE_SLOT: 'sovereigns:delete-slot',
  LIST_SLOTS: 'sovereigns:list-slots',
  TOGGLE_FULLSCREEN: 'sovereigns:toggle-fullscreen',
  QUIT_APP: 'sovereigns:quit-app',
});

function isValidSlotId(slotId) {
  return typeof slotId === 'string' && SLOT_ID_PATTERN.test(slotId);
}

function isValidPayloadJson(payloadJson) {
  return (
    typeof payloadJson === 'string' &&
    payloadJson.length > 0 &&
    payloadJson.length <= MAX_SAVE_PAYLOAD_CHARS
  );
}

function normalizeError(error) {
  if (error instanceof Error && typeof error.message === 'string') {
    return error.message;
  }
  return 'IPC request failed.';
}

const desktopBridge = Object.freeze({
  isDesktop: true,

  async getAppInfo() {
    try {
      const info = await ipcRenderer.invoke(IPC_CHANNELS.GET_APP_INFO);
      if (info && typeof info === 'object') {
        return {
          name: typeof info.name === 'string' ? info.name : 'Sovereigns of the Arcane',
          version: typeof info.version === 'string' ? info.version : '1.0.0',
          platform: typeof info.platform === 'string' ? info.platform : 'unknown',
          isDesktop: true,
        };
      }
    } catch {
      // Fall through to safe defaults.
    }
    return {
      name: 'Sovereigns of the Arcane',
      version: '1.0.0',
      platform: 'unknown',
      isDesktop: true,
    };
  },

  async saveSlot(slotId, payloadJson) {
    if (!isValidSlotId(slotId)) {
      return { ok: false, error: 'Invalid save slot identifier.' };
    }
    if (!isValidPayloadJson(payloadJson)) {
      return { ok: false, error: 'Invalid or oversized save payload.' };
    }
    try {
      const result = await ipcRenderer.invoke(IPC_CHANNELS.SAVE_SLOT, slotId, payloadJson);
      if (result && typeof result === 'object' && typeof result.ok === 'boolean') {
        return result;
      }
      return { ok: false, error: 'Malformed response from main process.' };
    } catch (error) {
      return { ok: false, error: normalizeError(error) };
    }
  },

  async loadSlot(slotId) {
    if (!isValidSlotId(slotId)) {
      return { ok: false, error: 'Invalid save slot identifier.' };
    }
    try {
      const result = await ipcRenderer.invoke(IPC_CHANNELS.LOAD_SLOT, slotId);
      if (result && typeof result === 'object' && typeof result.ok === 'boolean') {
        return result;
      }
      return { ok: false, error: 'Malformed response from main process.' };
    } catch (error) {
      return { ok: false, error: normalizeError(error) };
    }
  },

  async deleteSlot(slotId) {
    if (!isValidSlotId(slotId)) {
      return { ok: false, error: 'Invalid save slot identifier.' };
    }
    try {
      const result = await ipcRenderer.invoke(IPC_CHANNELS.DELETE_SLOT, slotId);
      if (result && typeof result === 'object' && typeof result.ok === 'boolean') {
        return result;
      }
      return { ok: false, error: 'Malformed response from main process.' };
    } catch (error) {
      return { ok: false, error: normalizeError(error) };
    }
  },

  async listSlots() {
    try {
      const result = await ipcRenderer.invoke(IPC_CHANNELS.LIST_SLOTS);
      if (result && typeof result === 'object' && typeof result.ok === 'boolean') {
        return result;
      }
      return { ok: false, error: 'Malformed response from main process.' };
    } catch (error) {
      return { ok: false, error: normalizeError(error) };
    }
  },

  async toggleFullscreen() {
    try {
      const result = await ipcRenderer.invoke(IPC_CHANNELS.TOGGLE_FULLSCREEN);
      return Boolean(result);
    } catch {
      return false;
    }
  },

  async quitApp() {
    try {
      await ipcRenderer.invoke(IPC_CHANNELS.QUIT_APP);
    } catch {
      // Ignore quit invocation errors during shutdown.
    }
  },
});

contextBridge.exposeInMainWorld('sovereignsDesktop', desktopBridge);

