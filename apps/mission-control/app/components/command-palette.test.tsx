import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const pushMock = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock }),
}));

vi.mock("../lib/api-client", () => ({
  listMissions: vi.fn().mockResolvedValue([]),
  getOperationsAgents: vi.fn().mockResolvedValue({ agents: [] }),
  listOperationsLogicNodes: vi.fn().mockResolvedValue([]),
}));

import { CommandPalette } from "./command-palette";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function setInputValue(el: HTMLInputElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(
    window.HTMLInputElement.prototype,
    "value",
  )?.set;
  setter?.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
}

describe("CommandPalette", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    vi.useFakeTimers();
    pushMock.mockReset();
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
  });

  afterEach(async () => {
    vi.useRealTimers();
    await act(async () => {
      root.unmount();
    });
    container.remove();
  });

  it("includes v3.1.0 project and Night Shift deep links and navigates on selection", async () => {
    await act(async () => {
      root.render(<CommandPalette />);
    });

    await act(async () => {
      document.dispatchEvent(new Event("command-palette-open"));
    });

    expect(container.textContent).toContain("CEO Sprint Board");
    expect(container.textContent).toContain("Merge Queue (VC)");
    expect(container.textContent).toContain("Full-Stack Epics");
    expect(container.textContent).toContain("DeepWiki & Business Rules");
    expect(container.textContent).toContain("Local Git Binding");
    expect(container.textContent).toContain("Executive Decision Inbox");
    expect(container.textContent).toContain("Night Shift Console");

    const input = container.querySelector<HTMLInputElement>("input")!;
    await act(async () => {
      setInputValue(input, "night shift console");
      await vi.advanceTimersByTimeAsync(250);
    });

    expect(container.textContent).toContain("Night Shift Console");
    expect(container.textContent).not.toContain("Merge Queue (VC)");

    await act(async () => {
      input.dispatchEvent(
        new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }),
      );
    });

    expect(pushMock).toHaveBeenCalledWith("/alerts?tab=nightshift");
  });
});
