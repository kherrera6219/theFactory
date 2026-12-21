import { AppController } from './AppController';
import { audioManager } from './audio/audioManager';

declare global {
  interface Window {
    __sovereignsApp?: AppController;
  }
}

interface DisposableController {
  dispose?: () => void;
  destroy?: () => void;
}

interface ViteHotContext {
  dispose(callback: () => void): void;
}

interface ExtendedImportMeta extends ImportMeta {
  hot?: ViteHotContext;
}

let activeController: AppController | null = null;

function ensureMountContainer(id: string, parent: HTMLElement, ariaLabel?: string): HTMLElement {
  const existing = document.getElementById(id);
  if (existing) {
    return existing;
  }
  const element = document.createElement('div');
  element.id = id;
  if (ariaLabel) {
    element.setAttribute('aria-label', ariaLabel);
  }
  parent.appendChild(element);
  return element;
}

function resolveMountPoints(): { gameContainer: HTMLElement; hudRoot: HTMLElement } {
  const appRoot = document.getElementById('app') ?? document.body;
  const gameContainer = ensureMountContainer(
    'game-container',
    appRoot,
    'Hexagonal tactical battlefield'
  );
  const hudRoot = ensureMountContainer('hud-root', appRoot);
  return { gameContainer, hudRoot };
}

function renderFatalBootError(message: string): void {
  const hudRoot = document.getElementById('hud-root') ?? document.body;
  const banner = document.createElement('div');
  banner.setAttribute('role', 'alert');
  banner.style.position = 'fixed';
  banner.style.inset = '24px';
  banner.style.margin = 'auto';
  banner.style.maxWidth = '560px';
  banner.style.maxHeight = '220px';
  banner.style.padding = '24px';
  banner.style.borderRadius = '12px';
  banner.style.border = '1px solid #d4af37';
  banner.style.background = 'rgba(17, 23, 38, 0.96)';
  banner.style.color = '#f4f6fb';
  banner.style.pointerEvents = 'auto';
  banner.style.fontFamily = "'Plus Jakarta Sans', system-ui, sans-serif";
  banner.style.boxShadow = '0 18px 48px rgba(0, 0, 0, 0.65)';

  const heading = document.createElement('h1');
  heading.textContent = 'Sovereigns of the Arcane — Initialization Error';
  heading.style.margin = '0 0 12px 0';
  heading.style.fontSize = '18px';
  heading.style.color = '#d4af37';

  const body = document.createElement('p');
  body.textContent = message;
  body.style.margin = '0';
  body.style.fontSize = '14px';
  body.style.lineHeight = '1.5';
  body.style.color = '#b4c0d9';

  banner.appendChild(heading);
  banner.appendChild(body);
  hudRoot.appendChild(banner);
}

function disposeController(controller: AppController | null): void {
  if (!controller) {
    return;
  }
  const target = controller as unknown as DisposableController;
  if (typeof target.dispose === 'function') {
    target.dispose();
  } else if (typeof target.destroy === 'function') {
    target.destroy();
  }
}

function applyEnvironmentMetadata(): void {
  const desktop = window.sovereignsDesktop;
  if (desktop?.isDesktop) {
    document.documentElement.dataset.runtime = 'electron';
    void desktop.getAppInfo().then((info) => {
      document.documentElement.dataset.platform = info.platform;
    }).catch(() => {
      // Ignore metadata query failures in restricted contexts.
    });
  } else {
    document.documentElement.dataset.runtime = 'browser';
  }
}

export function getAppController(): AppController | null {
  return activeController;
}

export function bootstrapApp(): AppController | null {
  if (activeController) {
    return activeController;
  }

  try {
    applyEnvironmentMetadata();
    const { gameContainer, hudRoot } = resolveMountPoints();
    const controller = new AppController(gameContainer, hudRoot);
    controller.boot();
    activeController = controller;
    window.__sovereignsApp = controller;
    return controller;
  } catch (error: unknown) {
    const message = error instanceof Error ? error.message : 'Unexpected startup error.';
    console.error('[Sovereigns] Failed to bootstrap application:', error);
    renderFatalBootError(message);
    return null;
  }
}

export function shutdownApp(): void {
  disposeController(activeController);
  activeController = null;
  if (window.__sovereignsApp) {
    delete window.__sovereignsApp;
  }
  try {
    audioManager.dispose();
  } catch {
    // Ignore audio teardown errors during page unload.
  }
}

if (typeof window !== 'undefined' && typeof document !== 'undefined') {
  const onReady = (): void => {
    bootstrapApp();
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', onReady, { once: true });
  } else {
    onReady();
  }

  window.addEventListener('beforeunload', () => {
    shutdownApp();
  });

  const hot = (import.meta as ExtendedImportMeta).hot;
  if (hot) {
    hot.dispose(() => {
      shutdownApp();
    });
  }
}

