import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { DialogProvider, useConfirm } from "./dialog-provider";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

describe("DialogProvider", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
  });

  it("opens a confirm dialog, resolves true on confirm, and restores focus", async () => {
    let confirmFn!: ReturnType<typeof useConfirm>;
    function Trigger() {
      confirmFn = useConfirm();
      return (
        <button id="opener" type="button">
          Open
        </button>
      );
    }

    await act(async () => {
      root.render(
        <DialogProvider>
          <Trigger />
        </DialogProvider>,
      );
    });

    const opener = container.querySelector("#opener") as HTMLButtonElement;
    opener.focus();

    let resultPromise!: Promise<boolean>;
    await act(async () => {
      resultPromise = confirmFn({
        title: "Cancel mission?",
        message: "Stop active agents.",
        confirmText: "Cancel now",
        cancelText: "Keep running",
        dangerous: true,
      });
    });

    const dialog = document.querySelector('[role="dialog"]');
    expect(dialog).not.toBeNull();
    const confirmBtn = Array.from(dialog!.querySelectorAll("button")).find(
      (b) => b.textContent === "Cancel now",
    ) as HTMLButtonElement;
    expect(document.activeElement).toBe(confirmBtn);

    await act(async () => {
      confirmBtn.click();
    });

    await expect(resultPromise).resolves.toBe(true);
    expect(document.querySelector('[role="dialog"]')).toBeNull();
    expect(document.activeElement).toBe(opener);
  });

  it("resolves any prior pending promise as false if re-opened and supports Escape", async () => {
    let confirmFn!: ReturnType<typeof useConfirm>;
    function Trigger() {
      confirmFn = useConfirm();
      return null;
    }

    await act(async () => {
      root.render(
        <DialogProvider>
          <Trigger />
        </DialogProvider>,
      );
    });

    let first!: Promise<boolean>;
    let second!: Promise<boolean>;
    await act(async () => {
      first = confirmFn({ title: "First", message: "One" });
      second = confirmFn({ title: "Second", message: "Two" });
    });

    await expect(first).resolves.toBe(false);

    await act(async () => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    });
    await expect(second).resolves.toBe(false);
  });

  it("traps Tab and Shift+Tab inside the dialog buttons", async () => {
    let confirmFn!: ReturnType<typeof useConfirm>;
    function Trigger() {
      confirmFn = useConfirm();
      return null;
    }

    await act(async () => {
      root.render(
        <DialogProvider>
          <Trigger />
        </DialogProvider>,
      );
    });

    await act(async () => {
      void confirmFn({
        title: "Trap",
        message: "Focus test",
        cancelText: "No",
        confirmText: "Yes",
      });
    });

    const buttons = Array.from(
      document.querySelectorAll('[role="dialog"] button'),
    ) as HTMLButtonElement[];
    expect(buttons).toHaveLength(2);
    const [cancelBtn, confirmBtn] = buttons;

    // Make jsdom treat buttons as visible for offsetParent check.
    Object.defineProperty(cancelBtn, "offsetParent", { value: document.body });
    Object.defineProperty(confirmBtn, "offsetParent", { value: document.body });

    confirmBtn.focus();
    const tabForward = new KeyboardEvent("keydown", { key: "Tab", cancelable: true });
    await act(async () => {
      window.dispatchEvent(tabForward);
    });
    expect(tabForward.defaultPrevented).toBe(true);
    expect(document.activeElement).toBe(cancelBtn);

    const tabBack = new KeyboardEvent("keydown", {
      key: "Tab",
      shiftKey: true,
      cancelable: true,
    });
    await act(async () => {
      window.dispatchEvent(tabBack);
    });
    expect(tabBack.defaultPrevented).toBe(true);
    expect(document.activeElement).toBe(confirmBtn);
  });
});
