// @vitest-environment node
import path from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

const hoisted = vi.hoisted(() => {
  class MockTray {
    icon: unknown;
    setToolTip = vi.fn();
    setContextMenu = vi.fn();
    destroy = vi.fn();
    private listeners = new Map<string, Array<() => void>>();

    constructor(icon: unknown) {
      this.icon = icon;
      trayInstances.push(this);
    }

    on(event: string, listener: () => void) {
      const list = this.listeners.get(event) ?? [];
      list.push(listener);
      this.listeners.set(event, list);
      return this;
    }

    emit(event: string) {
      for (const listener of this.listeners.get(event) ?? []) {
        listener();
      }
    }
  }

  const trayInstances: MockTray[] = [];
  return {
    appPath: "/mock/app",
    buildFromTemplateMock: vi.fn((template: unknown) => ({ template })),
    createFromPathMock: vi.fn(),
    createEmptyMock: vi.fn(() => ({ isEmpty: () => true, tag: "empty" })),
    trayInstances,
    MockTray,
  };
});

vi.mock("electron", () => ({
  app: { getAppPath: () => hoisted.appPath },
  Menu: {
    buildFromTemplate: (...args: unknown[]) =>
      (hoisted.buildFromTemplateMock as (...a: unknown[]) => unknown)(...args),
  },
  nativeImage: {
    createFromPath: (...args: unknown[]) => hoisted.createFromPathMock(...args),
    createEmpty: () => hoisted.createEmptyMock(),
  },
  Tray: hoisted.MockTray,
}));

import { buildTrayTemplate, setupTray, type TrayActions } from "./tray";

function actions(autoStart = false): TrayActions {
  return {
    showWindow: vi.fn(),
    showStatus: vi.fn(),
    openLogs: vi.fn(),
    startFactory: vi.fn(),
    stopFactory: vi.fn(),
    isAutoStartEnabled: vi.fn(() => autoStart),
    setAutoStart: vi.fn(),
    quit: vi.fn(),
    quitAndStop: vi.fn(),
  };
}

const item = (template: ReturnType<typeof buildTrayTemplate>, label: string) => {
  const found = template.find((entry) => entry.label === label);
  if (!found) throw new Error(`no tray item "${label}"`);
  return found;
};

afterEach(() => {
  hoisted.trayInstances.length = 0;
  vi.clearAllMocks();
});

describe("tray menu", () => {
  it("shows the factory health as its first line", () => {
    expect(buildTrayTemplate("running", null, false, actions())[0].label).toBe("Factory running");
    expect(buildTrayTemplate("starting", null, false, actions())[0].label).toBe("Factory starting…");
    expect(buildTrayTemplate("unreachable", null, false, actions())[0].label).toBe(
      "Factory not reachable",
    );
    expect(buildTrayTemplate("stopped", "Stopping factory…", false, actions())[0].label).toBe(
      "Stopping factory…",
    );
  });

  it("offers start only when stopped and stop only when running", () => {
    const running = buildTrayTemplate("running", null, false, actions());
    expect(item(running, "Start factory").enabled).toBe(false);
    expect(item(running, "Stop factory").enabled).toBe(true);
    const stopped = buildTrayTemplate("stopped", null, false, actions());
    expect(item(stopped, "Start factory").enabled).toBe(true);
    expect(item(stopped, "Stop factory").enabled).toBe(false);
  });

  it("disables lifecycle actions while one is in progress", () => {
    const busy = buildTrayTemplate("stopped", "Factory starting…", false, actions());
    expect(item(busy, "Start factory").enabled).toBe(false);
    expect(item(busy, "Quit and stop factory").enabled).toBe(false);
  });

  it("makes quitting keep the factory running unless the operator says otherwise", () => {
    const a = actions();
    const template = buildTrayTemplate("running", null, false, a);
    item(template, "Quit (factory keeps running)").click?.({} as never, undefined, {} as never);
    expect(a.quit).toHaveBeenCalled();
    expect(a.quitAndStop).not.toHaveBeenCalled();

    item(template, "Quit and stop factory").click?.({} as never, undefined, {} as never);
    expect(a.quitAndStop).toHaveBeenCalledTimes(1);
  });

  it("reflects and toggles the opt-in Start with Windows setting", () => {
    const a = actions();
    const off = item(buildTrayTemplate("running", null, false, a), "Start with Windows");
    expect(off.checked).toBe(false);
    off.click?.({ checked: true } as never, undefined, {} as never);
    expect(a.setAutoStart).toHaveBeenCalledWith(true);
    expect(item(buildTrayTemplate("running", null, true, a), "Start with Windows").checked).toBe(true);
  });

  it("routes shortcuts and lifecycle clicks to the right callbacks", () => {
    const a = actions();
    const template = buildTrayTemplate("running", null, false, a);
    item(template, "Open Mission Control").click?.({} as never, undefined, {} as never);
    expect(a.showWindow).toHaveBeenLastCalledWith();
    item(template, "New Mission").click?.({} as never, undefined, {} as never);
    expect(a.showWindow).toHaveBeenLastCalledWith("/chat");
    item(template, "View Missions").click?.({} as never, undefined, {} as never);
    expect(a.showWindow).toHaveBeenLastCalledWith("/missions");
    item(template, "Show factory status").click?.({} as never, undefined, {} as never);
    expect(a.showStatus).toHaveBeenCalledTimes(1);
    item(template, "Start factory").click?.({} as never, undefined, {} as never);
    expect(a.startFactory).toHaveBeenCalledTimes(1);
    item(template, "Stop factory").click?.({} as never, undefined, {} as never);
    expect(a.stopFactory).toHaveBeenCalledTimes(1);
    item(template, "Open logs folder").click?.({} as never, undefined, {} as never);
    expect(a.openLogs).toHaveBeenCalledTimes(1);
  });
});

describe("setupTray", () => {
  it("loads the first non-empty platform icon and wires click/double-click handlers", () => {
    const expectedFile = process.platform === "win32" ? "tray-icon-win.ico" : "tray-icon.png";
    const foundIcon = { isEmpty: () => false, tag: "primary" };
    hoisted.createFromPathMock.mockReturnValueOnce(foundIcon);

    const a = actions(true);
    const controller = setupTray(a);
    const tray = hoisted.trayInstances[0];

    expect(hoisted.createFromPathMock).toHaveBeenCalledWith(
      path.join(hoisted.appPath, "public", expectedFile),
    );
    expect(tray.icon).toBe(foundIcon);
    expect(tray.setToolTip).toHaveBeenCalledWith("theFactory Mission Control — Factory starting…");
    expect(tray.setContextMenu).toHaveBeenCalledTimes(1);

    tray.emit("click");
    tray.emit("double-click");
    expect(a.showWindow).toHaveBeenCalledTimes(2);

    controller.destroy();
    expect(tray.destroy).toHaveBeenCalledTimes(1);
  });

  it("falls back to standalone icon and then empty image when assets are missing", () => {
    const emptyIcon = { isEmpty: () => true };
    const standaloneIcon = { isEmpty: () => false, tag: "standalone" };
    hoisted.createFromPathMock
      .mockReturnValueOnce(emptyIcon)
      .mockReturnValueOnce(standaloneIcon);

    setupTray(actions());
    expect(hoisted.trayInstances[0].icon).toBe(standaloneIcon);

    hoisted.createFromPathMock.mockReturnValue(emptyIcon);
    setupTray(actions());
    expect(hoisted.createEmptyMock).toHaveBeenCalledTimes(1);
    expect(hoisted.trayInstances[1].icon).toEqual(expect.objectContaining({ tag: "empty" }));
  });

  it("rebuilds menu on health change (deduplicated), busy updates, and explicit refresh", () => {
    hoisted.createFromPathMock.mockReturnValue({ isEmpty: () => false });
    let autoStart = false;
    const a = actions();
    a.isAutoStartEnabled = vi.fn(() => autoStart);

    const controller = setupTray(a);
    const tray = hoisted.trayInstances[0];
    expect(tray.setContextMenu).toHaveBeenCalledTimes(1);

    // Same health ("starting") does not rebuild.
    controller.setHealth("starting");
    expect(tray.setContextMenu).toHaveBeenCalledTimes(1);

    // New health rebuilds and updates tooltip.
    controller.setHealth("running");
    expect(tray.setContextMenu).toHaveBeenCalledTimes(2);
    expect(tray.setToolTip).toHaveBeenLastCalledWith("theFactory Mission Control — Factory running");

    // Busy overrides tooltip.
    controller.setBusy("Stopping factory…");
    expect(tray.setContextMenu).toHaveBeenCalledTimes(3);
    expect(tray.setToolTip).toHaveBeenLastCalledWith("theFactory Mission Control — Stopping factory…");

    // Clearing busy restores health label.
    controller.setBusy(null);
    expect(tray.setContextMenu).toHaveBeenCalledTimes(4);
    expect(tray.setToolTip).toHaveBeenLastCalledWith("theFactory Mission Control — Factory running");

    // Explicit refresh picks up updated auto-start value.
    autoStart = true;
    controller.refresh();
    expect(tray.setContextMenu).toHaveBeenCalledTimes(5);
    const lastTemplate = hoisted.buildFromTemplateMock.mock.calls.at(-1)?.[0] as ReturnType<
      typeof buildTrayTemplate
    >;
    expect(item(lastTemplate, "Start with Windows").checked).toBe(true);
  });
});
