import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { PushLocalBranchModal } from "./PushLocalBranchModal";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

describe("PushLocalBranchModal", () => {
  let container: HTMLDivElement;
  let triggerBtn: HTMLButtonElement;
  let root: Root;

  beforeEach(() => {
    triggerBtn = document.createElement("button");
    triggerBtn.textContent = "Open Push Modal";
    document.body.appendChild(triggerBtn);
    triggerBtn.focus();

    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
  });

  afterEach(async () => {
    vi.restoreAllMocks();
    await act(async () => {
      root.unmount();
    });
    container.remove();
    triggerBtn.remove();
  });

  it("places initial focus on open, traps Tab/Shift+Tab inside the dialog, closes on Escape, and restores focus", async () => {
    const onClose = vi.fn();

    await act(async () => {
      root.render(
        <PushLocalBranchModal
          missionId="mission-123"
          mission={null}
          open
          onClose={onClose}
        />,
      );
    });

    const input = container.querySelector<HTMLInputElement>("#push-factory-branch-input")!;
    const closeBtn = Array.from(container.querySelectorAll<HTMLButtonElement>("button")).find((b) =>
      b.textContent?.includes("Close"),
    )!;

    expect(document.activeElement).toBe(input);

    // Shift+Tab from first focusable wraps to last (Close button)
    await act(async () => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", shiftKey: true, cancelable: true }));
    });
    expect(document.activeElement).toBe(closeBtn);

    // Tab from last focusable wraps back to first (branch input)
    await act(async () => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", cancelable: true }));
    });
    expect(document.activeElement).toBe(input);

    // Escape calls onClose
    await act(async () => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", cancelable: true }));
    });
    expect(onClose).toHaveBeenCalledTimes(1);

    // Closing restores focus to the invoking trigger button
    await act(async () => {
      root.render(
        <PushLocalBranchModal
          missionId="mission-123"
          mission={null}
          open={false}
          onClose={onClose}
        />,
      );
    });
    expect(document.activeElement).toBe(triggerBtn);
  });

  it("submits branch push and renders both success and blocked states", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            branch_name: "factory/mission-123",
            pushed_commit: "abcdef1234567890",
            review_commands: ["git diff main..factory/mission-123"],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ detail: "Branch is checked out locally." }),
          { status: 409, headers: { "Content-Type": "application/json" } },
        ),
      );

    await act(async () => {
      root.render(
        <PushLocalBranchModal
          missionId="mission-123"
          mission={{ project_id: "proj-1" } as never}
          open
          onClose={vi.fn()}
        />,
      );
    });

    const form = container.querySelector("form")!;
    await act(async () => {
      form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(fetchSpy).toHaveBeenCalledWith(
      "/api/local/git-bridge/push-branch",
      expect.objectContaining({ method: "POST" }),
    );
    expect(container.textContent).toContain("abcdef123456");
    expect(container.textContent).toContain("git diff main..factory/mission-123");

    await act(async () => {
      form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(container.textContent).toContain("Branch push blocked");
    expect(container.textContent).toContain("Branch is checked out locally.");
  });
});
