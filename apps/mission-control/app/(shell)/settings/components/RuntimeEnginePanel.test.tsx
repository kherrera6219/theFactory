import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { RuntimeEnginePanel } from "./RuntimeEnginePanel";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

describe("RuntimeEnginePanel", () => {
  let container: HTMLDivElement;
  let root: Root;
  const origElectronAPI = window.electronAPI;

  beforeEach(() => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    delete (window as { electronAPI?: unknown }).electronAPI;
  });

  afterEach(async () => {
    window.electronAPI = origElectronAPI;
    await act(async () => {
      root.unmount();
    });
    container.remove();
  });

  it("renders read-only disabled controls without fake saved notice on non-Electron web builds", async () => {
    await act(async () => {
      root.render(
        <RuntimeEnginePanel
          runtimeSummary={{ topology_mode: "company-lite" } as never}
        />,
      );
      await Promise.resolve();
    });

    const buttons = Array.from(container.querySelectorAll("button"));
    expect(buttons.length).toBe(2);
    expect(buttons.every((b) => b.disabled)).toBe(true);
    expect(container.textContent).toContain("Read-only on web deployments");
    expect(container.textContent).toContain("company-lite");
    expect(container.textContent).toContain("manage_topology.py");
    expect(container.textContent).not.toContain("Saved runtime preference");
    expect(container.textContent).not.toContain("system tray");
  });

  it("persists runtime config in Electron and surfaces errors honestly", async () => {
    const getRuntimeConfig = vi.fn().mockResolvedValue({
      runtimeKind: "external-docker",
      topologyProfile: "full",
    });
    const setRuntimeConfig = vi
      .fn()
      .mockResolvedValueOnce({
        runtimeKind: "external-docker",
        topologyProfile: "company-lite",
      })
      .mockRejectedValueOnce(new Error("IPC write denied"));

    (window as unknown as { electronAPI: unknown }).electronAPI = {
      getRuntimeConfig,
      setRuntimeConfig,
    };

    await act(async () => {
      root.render(<RuntimeEnginePanel runtimeSummary={null} />);
      await Promise.resolve();
      await Promise.resolve();
    });

    const liteBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Company-Lite"),
    )!;
    expect(liteBtn.disabled).toBe(false);

    await act(async () => {
      liteBtn.click();
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(setRuntimeConfig).toHaveBeenCalledWith({ topologyProfile: "company-lite" });
    expect(container.textContent).toContain("Saved runtime preference");

    const fullBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Enterprise Full Stack"),
    )!;
    await act(async () => {
      fullBtn.click();
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(container.textContent).toContain("Runtime configuration not saved");
    expect(container.textContent).toContain("IPC write denied");
    expect(container.textContent).not.toContain("Saved runtime preference");
  });
});
