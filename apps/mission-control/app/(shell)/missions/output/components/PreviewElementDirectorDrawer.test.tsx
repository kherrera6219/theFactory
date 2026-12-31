import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { PickedElementPayload } from "../../../../api/local/_lib/preview-inspector-bridge";
import { PreviewElementDirectorDrawer } from "./PreviewElementDirectorDrawer";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function setTextareaValue(el: HTMLTextAreaElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(
    window.HTMLTextAreaElement.prototype,
    "value",
  )?.set;
  setter?.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
}

const BASE_PICKED: PickedElementPayload = {
  selector: "#hero-cta",
  tag_name: "button",
  role: "button",
  accessible_label: "Get Started",
  contrast_ratio: 3.1,
  bounding_rect: { x: 10, y: 20, width: 120, height: 40 },
  computed_styles: {
    color: "rgb(100, 100, 100)",
    backgroundColor: "rgb(255, 255, 255)",
  },
};

describe("PreviewElementDirectorDrawer", () => {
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

  it("matches element to source file/line, warns on low contrast, and queues or applies revisions", async () => {
    const onQueueComment = vi.fn();
    const onApplyImmediate = vi.fn();
    const onClose = vi.fn();

    await act(async () => {
      root.render(
        <PreviewElementDirectorDrawer
          pickedElement={BASE_PICKED}
          virtualFiles={[
            {
              path: "README.md",
              name: "README.md",
              directory: "",
              content: "# hero-cta",
              sizeBytes: 10,
              lineCount: 1,
              language: "markdown",
            },
            {
              path: "src/App.tsx",
              name: "App.tsx",
              directory: "src",
              content: "export function App() {\n  return <button id=\"hero-cta\">Get Started</button>;\n}",
              sizeBytes: 80,
              lineCount: 3,
              language: "tsx",
            },
          ]}
          defaultFilePath="index.html"
          onQueueComment={onQueueComment}
          onApplyImmediate={onApplyImmediate}
          onClose={onClose}
        />,
      );
    });

    expect(container.textContent).toContain("src/App.tsx:2");
    expect(container.textContent).toContain("Contrast: 3.1:1");
    expect(container.querySelector(".tone-text--warning")).not.toBeNull();
    expect(container.textContent).toContain("color: rgb(100, 100, 100)");

    const textarea = container.querySelector<HTMLTextAreaElement>("textarea")!;
    await act(async () => {
      setTextareaValue(textarea, "Increase contrast above 4.5:1");
    });

    const buttons = Array.from(container.querySelectorAll("button"));
    const queueBtn = buttons.find((b) => b.textContent?.includes("Add to Review Batch"))!;
    const applyBtn = buttons.find((b) => b.textContent?.includes("Apply Visual Fix Now"))!;

    await act(async () => {
      applyBtn.click();
    });
    expect(onApplyImmediate).toHaveBeenCalledWith(
      expect.objectContaining({
        file_path: "src/App.tsx",
        start_line: 2,
        mention_agent_id: "AGENT-42-DESIGNER",
        instruction: "Increase contrast above 4.5:1",
        dom_context: expect.objectContaining({
          selector: "#hero-cta",
          contrast_ratio: 3.1,
        }),
      }),
    );

    await act(async () => {
      queueBtn.click();
    });
    expect(onQueueComment).toHaveBeenCalledTimes(1);
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("falls back to defaultFilePath and disables actions while applying", async () => {
    const onClose = vi.fn();

    await act(async () => {
      root.render(
        <PreviewElementDirectorDrawer
          pickedElement={{
            ...BASE_PICKED,
            selector: ".missing-class",
            accessible_label: null,
            contrast_ratio: 7.2,
            computed_styles: {},
          }}
          virtualFiles={[
            {
              path: "notes.txt",
              name: "notes.txt",
              directory: "",
              content: "nothing matches",
              sizeBytes: 15,
              lineCount: 1,
              language: "text",
            },
          ]}
          defaultFilePath="public/fallback.html"
          applying
          onQueueComment={vi.fn()}
          onApplyImmediate={vi.fn()}
          onClose={onClose}
        />,
      );
    });

    expect(container.textContent).toContain("public/fallback.html:1");
    expect(container.querySelector(".tone-text--healthy")).not.toBeNull();
    const queueBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Add to Review Batch"),
    );
    expect(queueBtn?.disabled).toBe(true);

    const closeBtn = container.querySelector<HTMLButtonElement>(
      'button[aria-label="Close element director"]',
    );
    await act(async () => {
      closeBtn?.click();
    });
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
