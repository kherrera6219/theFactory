import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { InlineCommentComposer } from "./InlineCommentComposer";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function setControlValue(el: HTMLTextAreaElement | HTMLSelectElement, value: string) {
  const proto =
    el instanceof HTMLTextAreaElement
      ? window.HTMLTextAreaElement.prototype
      : window.HTMLSelectElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
  setter?.call(el, value);
  el.dispatchEvent(new Event(el instanceof HTMLSelectElement ? "change" : "input", { bubbles: true }));
}

describe("InlineCommentComposer", () => {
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

  it("normalizes line range, updates mention and severity, and submits a trimmed comment", async () => {
    const onSave = vi.fn();
    const onCancel = vi.fn();

    await act(async () => {
      root.render(
        <InlineCommentComposer
          filePath="src/app.py"
          startLine={24}
          endLine={18}
          side="new"
          defaultSpecialistId="AGENT-12-PYTHON"
          onSave={onSave}
          onCancel={onCancel}
        />,
      );
    });

    expect(container.textContent).toContain("src/app.py:18–24");
    const submitBtn = container.querySelector<HTMLButtonElement>('button[type="submit"]');
    expect(submitBtn?.disabled).toBe(true);

    const selects = container.querySelectorAll<HTMLSelectElement>("select");
    const textarea = container.querySelector<HTMLTextAreaElement>("textarea");
    await act(async () => {
      setControlValue(selects[0], "AGENT-05-SECURITY");
      setControlValue(selects[1], "nit");
      setControlValue(textarea!, "  Escape HTML output here.  ");
    });

    expect(submitBtn?.disabled).toBe(false);

    const form = container.querySelector("form");
    await act(async () => {
      form?.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });

    expect(onSave).toHaveBeenCalledTimes(1);
    expect(onSave).toHaveBeenCalledWith(
      expect.objectContaining({
        file_path: "src/app.py",
        start_line: 18,
        end_line: 24,
        side: "new",
        mention_agent_id: "AGENT-05-SECURITY",
        severity: "nit",
        instruction: "Escape HTML output here.",
      }),
    );

    const cancelBtn = container.querySelector<HTMLButtonElement>('button[type="button"]');
    await act(async () => {
      cancelBtn?.click();
    });
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it("ignores submit when instruction is shorter than 2 trimmed characters", async () => {
    const onSave = vi.fn();

    await act(async () => {
      root.render(
        <InlineCommentComposer
          filePath="src/index.ts"
          startLine={5}
          endLine={5}
          side="old"
          defaultSpecialistId=""
          onSave={onSave}
          onCancel={vi.fn()}
        />,
      );
    });

    expect(container.textContent).toContain("src/index.ts:5");
    expect(container.textContent).not.toContain("–");

    const textarea = container.querySelector<HTMLTextAreaElement>("textarea");
    await act(async () => {
      setControlValue(textarea!, " a ");
      container
        .querySelector("form")
        ?.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });
    expect(onSave).not.toHaveBeenCalled();
  });
});
