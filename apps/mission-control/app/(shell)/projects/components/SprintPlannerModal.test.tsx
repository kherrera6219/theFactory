import { act, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SUPPORTED_TARGET_LANGUAGES } from "../../../lib/language";
import { SprintPlannerModal } from "./SprintPlannerModal";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function setInputValue(el: HTMLInputElement | HTMLTextAreaElement, value: string): void {
  const proto =
    el instanceof HTMLTextAreaElement
      ? window.HTMLTextAreaElement.prototype
      : window.HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
  setter?.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
}

function ModalHarness({ onCreated }: { onCreated: (id: string) => void }) {
  const [open, setOpen] = useState(false);
  return (
    <div>
      <button type="button" id="open-sprint-btn" onClick={() => setOpen(true)}>
        Open Planner
      </button>
      <SprintPlannerModal
        projectId="proj-1"
        open={open}
        onClose={() => setOpen(false)}
        onCreated={onCreated}
      />
    </div>
  );
}

describe("SprintPlannerModal focus management and 20-language selector", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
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
  });

  it("populates language dropdown from SUPPORTED_TARGET_LANGUAGES (all 20 languages)", async () => {
    await act(async () => {
      root.render(
        <SprintPlannerModal
          projectId="proj-1"
          open={true}
          onClose={vi.fn()}
          onCreated={vi.fn()}
        />,
      );
    });

    const options = Array.from(
      container.querySelectorAll<HTMLOptionElement>("#sprint-lang-select option"),
    ).map((opt) => opt.value);
    expect(options).toEqual([...SUPPORTED_TARGET_LANGUAGES]);
    expect(options.length).toBeGreaterThanOrEqual(20);
    expect(options).toContain("haskell");
    expect(options).toContain("ocaml");
    expect(options).toContain("mathematica");
  });

  it("focuses title on open, traps Tab/Shift+Tab inside dialog, and restores focus on Escape", async () => {
    await act(async () => {
      root.render(<ModalHarness onCreated={vi.fn()} />);
    });

    const triggerBtn = container.querySelector("#open-sprint-btn") as HTMLButtonElement;
    triggerBtn.focus();
    expect(document.activeElement).toBe(triggerBtn);

    await act(async () => {
      triggerBtn.click();
    });

    const titleInput = container.querySelector("#sprint-title-input") as HTMLInputElement;
    const cancelBtn = Array.from(container.querySelectorAll("button")).find(
      (b) => b.textContent === "Cancel",
    ) as HTMLButtonElement;
    expect(document.activeElement).toBe(titleInput);

    // Shift+Tab from first element wraps to last (Cancel)
    await act(async () => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", shiftKey: true }));
    });
    expect(document.activeElement).toBe(cancelBtn);

    // Tab from last element wraps back to first (Title)
    await act(async () => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", shiftKey: false }));
    });
    expect(document.activeElement).toBe(titleInput);

    // Escape closes dialog and restores focus to trigger button
    await act(async () => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    });
    expect(container.querySelector('[role="dialog"]')).toBeNull();
    expect(document.activeElement).toBe(triggerBtn);
  });

  it("validates budget cap and surfaces HTTP errors", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "Sprint Board is disabled" }), {
        status: 409,
        headers: { "Content-Type": "application/json" },
      }),
    );

    await act(async () => {
      root.render(
        <SprintPlannerModal
          projectId="proj-1"
          open={true}
          onClose={vi.fn()}
          onCreated={vi.fn()}
        />,
      );
    });

    const titleInput = container.querySelector("#sprint-title-input") as HTMLInputElement;
    const budgetInput = container.querySelector("#sprint-budget-input") as HTMLInputElement;
    const epicArea = container.querySelector("#sprint-epic-textarea") as HTMLTextAreaElement;
    const form = container.querySelector("form") as HTMLFormElement;

    await act(async () => {
      setInputValue(titleInput, "Sprint X");
      setInputValue(epicArea, "- Task 1");
      setInputValue(budgetInput, "-5");
    });
    await act(async () => {
      form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });
    expect(container.textContent).toContain("Budget cap must be a positive USD number");

    await act(async () => {
      setInputValue(budgetInput, "15");
    });
    await act(async () => {
      form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });
    expect(container.textContent).toContain("Sprint Board is disabled");
  });
});
