import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { MissionPreviewSession } from "../../../../lib/api-client";
import type { MissionRecord } from "../../../../lib/types";
import { LivePreviewPane } from "./LivePreviewPane";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function makeWebSession(overrides: Partial<MissionPreviewSession> = {}): MissionPreviewSession {
  return {
    sessionId: "sess-001",
    missionId: "mission-prev-1",
    mode: "web",
    entryUrl: "/api/local/preview/tok/mission-prev-1/index.html",
    entryFile: "index.html",
    hasDistBuild: false,
    needsBuildHint: true,
    expiresAt: Date.now() + 600_000,
    ...overrides,
  };
}

describe("LivePreviewPane", () => {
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

  it("renders sandboxed iframe, build hint, Open Folder, Open in VS Code, Reload, and Stop actions", async () => {
    const onStop = vi.fn();
    const onOpenFolder = vi.fn();
    const onOpenVsCode = vi.fn();

    await act(async () => {
      root.render(
        <LivePreviewPane
          missionId="mission-prev-1"
          mission={null}
          session={makeWebSession()}
          onStop={onStop}
          onOpenFolder={onOpenFolder}
          onOpenVsCode={onOpenVsCode}
        />,
      );
    });

    const iframe = container.querySelector("iframe");
    expect(iframe).not.toBeNull();
    expect(iframe?.getAttribute("sandbox")).toBe(
      "allow-scripts allow-forms allow-pointer-lock allow-modals",
    );
    expect(container.textContent).toContain("dist/index.html");

    const buttons = Array.from(container.querySelectorAll("button"));
    const findBtn = (label: string) => buttons.find((b) => b.textContent?.trim() === label);

    await act(async () => {
      findBtn("Open Folder")?.click();
      findBtn("Open in VS Code")?.click();
      findBtn("Reload")?.click();
      findBtn("Stop Preview")?.click();
    });

    expect(onOpenFolder).toHaveBeenCalledTimes(1);
    expect(onOpenVsCode).toHaveBeenCalledTimes(1);
    expect(onStop).toHaveBeenCalledTimes(1);

    // Toggle runtime error console drawer and deliver a message from the iframe
    const consoleToggle = container.querySelector(".preview-console-toggle") as HTMLButtonElement;
    await act(async () => {
      consoleToggle.click();
    });
    expect(container.querySelector('[data-testid="live-preview-console"]')?.textContent).toContain(
      "No console errors",
    );

    const iframeWin = iframe?.contentWindow;
    // Unrelated source is ignored
    await act(async () => {
      window.dispatchEvent(
        new MessageEvent("message", {
          data: { source: "thefactory-preview", level: "error", message: "Ignored" },
          source: window,
        }),
      );
    });
    expect(container.textContent).not.toContain("Ignored");

    if (iframeWin) {
      await act(async () => {
        window.dispatchEvent(
          new MessageEvent("message", {
            data: { source: "thefactory-preview", level: "error", message: "TypeError: boom" },
            source: iframeWin,
          }),
        );
        window.dispatchEvent(
          new MessageEvent("message", {
            data: { source: "thefactory-preview", level: "warn", message: "Deprecation warning" },
            source: iframeWin,
          }),
        );
      });
      expect(container.textContent).toContain("1 runtime error(s)");
      expect(container.textContent).toContain("[ERROR] TypeError: boom");
      expect(container.textContent).toContain("[WARN] Deprecation warning");
    }
  });

  it("renders non-UI entrypoint sweep summary when session.mode is non_ui", async () => {
    const mission = {
      mission_id: "mission-cli-1",
      state: "COMPLETE",
      created_at: "2026-12-26T00:00:00.000Z",
      metadata: {
        entrypoint_sweep_report: {
          verdict: "FAIL",
          entrypoint: "main.py",
          exit_code: 1,
          tracebacks: ["ImportError: missing module foo"],
        },
      },
    } as unknown as MissionRecord;

    await act(async () => {
      root.render(
        <LivePreviewPane
          missionId="mission-cli-1"
          mission={mission}
          session={makeWebSession({
            mode: "non_ui",
            entryUrl: null,
            entryFile: "main.py",
            hasDistBuild: true,
            needsBuildHint: false,
          })}
          onStop={vi.fn()}
        />,
      );
    });

    expect(container.querySelector("iframe")).toBeNull();
    expect(container.textContent).toContain("non-browser project");
    expect(container.textContent).toContain("Entrypoint Sweep:");
    expect(container.textContent).toContain("main.py");
    expect(container.textContent).toContain("ImportError: missing module foo");
  });
});
