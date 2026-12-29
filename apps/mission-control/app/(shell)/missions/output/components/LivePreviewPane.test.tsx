import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { MissionPreviewSession } from "../../../../lib/api-client";
import type { MissionRecord } from "../../../../lib/types";
import { LivePreviewPane } from "./LivePreviewPane";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function setNativeValue(el: HTMLInputElement | HTMLTextAreaElement, value: string) {
  const proto =
    el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
  setter?.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
}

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
    vi.restoreAllMocks();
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
    expect(iframe?.getAttribute("sandbox")).not.toContain("allow-same-origin");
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

  it("enforces 5-point postMessage validation for Point & Direct element picker and Workflow-to-Playwright recorder", async () => {
    const onQueueElementComment = vi.fn();
    const onApplyElementCommentNow = vi.fn();
    const onWorkflowReplayCompleted = vi.fn();

    const fetchMock = vi.fn(async (url: string) => {
      if (url.endsWith("/workflows")) {
        return new Response(
          JSON.stringify({
            recording_id: "wf-rec-01",
            compiled_spec_text: "test('User Smoke Flow', async ({ page }) => {});",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(
        JSON.stringify({
          status: "needs_remap_confirmation",
          passed: false,
          reason: "Button moved",
          committed_spec_path: "tests/e2e/user-smoke-flow.spec.ts",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });
    vi.stubGlobal("fetch", fetchMock);

    await act(async () => {
      root.render(
        <LivePreviewPane
          missionId="mission-prev-1"
          mission={{ project_id: "proj-live-1" } as unknown as MissionRecord}
          session={makeWebSession({ hasDistBuild: true, needsBuildHint: false })}
          onStop={vi.fn()}
          virtualFiles={[
            {
              path: "src/Hero.tsx",
              name: "Hero.tsx",
              directory: "src",
              content: 'export const Hero = () => <button id="hero-cta">Start Now</button>;',
              language: "typescript",
              sizeBytes: 67,
              lineCount: 1,
            },
          ]}
          onQueueElementComment={onQueueElementComment}
          onApplyElementCommentNow={onApplyElementCommentNow}
          onWorkflowReplayCompleted={onWorkflowReplayCompleted}
        />,
      );
    });

    const findBtn = (label: string) =>
      Array.from(container.querySelectorAll("button")).find((b) =>
        b.textContent?.includes(label),
      );

    // Default iframe URL does NOT include __tf_inspector
    let iframe = container.querySelector("iframe")!;
    expect(iframe.getAttribute("src")).not.toContain("__tf_inspector");

    // Click Pick Element -> activates inspector query param & bridge nonce
    await act(async () => {
      findBtn("Pick Element")?.click();
    });

    iframe = container.querySelector("iframe")!;
    const src = iframe.getAttribute("src") ?? "";
    expect(src).toContain("__tf_inspector=1&__tf_nonce=");
    expect(iframe.getAttribute("sandbox")).toBe(
      "allow-scripts allow-forms allow-pointer-lock allow-modals",
    );
    const nonce = new URL(`http://127.0.0.1:3100${src}`).searchParams.get("__tf_nonce")!;
    expect(nonce).toMatch(/^[a-f0-9]{32}$/);

    const iframeWin = iframe.contentWindow!;

    // 1. Reject non-opaque origin (e.g. non-"null" / non-"")
    await act(async () => {
      window.dispatchEvent(
        new MessageEvent("message", {
          origin: "https://evil.example",
          source: iframeWin,
          data: {
            source: "thefactory-preview-inspector",
            bridgeNonce: nonce,
            kind: "element_picked",
            payload: { selector: "#spoofed", tag_name: "button" },
          },
        }),
      );
    });
    expect(container.querySelector('[data-testid="preview-element-director"]')).toBeNull();

    // 2. Reject mismatched bridgeNonce
    await act(async () => {
      window.dispatchEvent(
        new MessageEvent("message", {
          origin: "null",
          source: iframeWin,
          data: {
            source: "thefactory-preview-inspector",
            bridgeNonce: "0".repeat(32),
            kind: "element_picked",
            payload: { selector: "#wrong-nonce", tag_name: "button" },
          },
        }),
      );
    });
    expect(container.querySelector('[data-testid="preview-element-director"]')).toBeNull();

    // 3. Accept valid bridge_ready & element_picked from opaque iframeWin + matching nonce
    await act(async () => {
      window.dispatchEvent(
        new MessageEvent("message", {
          origin: "null",
          source: iframeWin,
          data: {
            source: "thefactory-preview-inspector",
            bridgeNonce: nonce,
            kind: "bridge_ready",
            payload: { mode: "off" },
          },
        }),
      );
      window.dispatchEvent(
        new MessageEvent("message", {
          origin: "null",
          source: iframeWin,
          data: {
            source: "thefactory-preview-inspector",
            bridgeNonce: nonce,
            kind: "element_picked",
            payload: {
              selector: "#hero-cta",
              tag_name: "button",
              role: "button",
              accessible_label: "Start Now",
              contrast_ratio: 3.1,
              bounding_rect: { x: 10, y: 12, width: 100, height: 36 },
              computed_styles: { color: "rgb(200,200,200)", fontSize: "14px" },
            },
          },
        }),
      );
    });

    const director = container.querySelector('[data-testid="preview-element-director"]');
    expect(director).not.toBeNull();
    expect(director?.textContent).toContain("#hero-cta");
    expect(director?.textContent).toContain("src/Hero.tsx:1");
    expect(director?.textContent).toContain("Contrast: 3.1:1");

    const directorTextarea = director!.querySelector("textarea") as HTMLTextAreaElement;
    await act(async () => {
      setNativeValue(directorTextarea, "Increase contrast ratio to WCAG AA 4.5:1");
    });

    await act(async () => {
      findBtn("Apply Visual Fix Now")?.click();
    });
    expect(onApplyElementCommentNow).toHaveBeenCalledTimes(1);
    expect(onApplyElementCommentNow.mock.calls[0]?.[0]?.dom_context?.selector).toBe("#hero-cta");

    // Pick another element and use "Add to Review Batch" (onQueueElementComment)
    await act(async () => {
      findBtn("Pick Element")?.click();
    });
    await act(async () => {
      window.dispatchEvent(
        new MessageEvent("message", {
          origin: "null",
          source: iframeWin,
          data: {
            source: "thefactory-preview-inspector",
            bridgeNonce: nonce,
            kind: "element_picked",
            payload: {
              selector: "#hero-cta",
              tag_name: "button",
              role: "button",
              accessible_label: "Start Now",
              contrast_ratio: 5.2,
              bounding_rect: { x: 10, y: 12, width: 100, height: 36 },
              computed_styles: { color: "rgb(255,255,255)" },
            },
          },
        }),
      );
    });
    const director2 = container.querySelector('[data-testid="preview-element-director"]')!;
    await act(async () => {
      setNativeValue(director2.querySelector("textarea") as HTMLTextAreaElement, "Tighten button padding");
    });
    await act(async () => {
      findBtn("Add to Review Batch")?.click();
    });
    expect(onQueueElementComment).toHaveBeenCalledTimes(1);

    // 4. Open Record Workflow bar, toggle close while recording, reopen, grant consent, record steps, save & replay
    await act(async () => {
      findBtn("Record Workflow")?.click();
    });
    const recorderFirst = container.querySelector('[data-testid="preview-workflow-recorder"]')!;
    await act(async () => {
      (recorderFirst.querySelector("input[type='checkbox']") as HTMLInputElement).click();
    });
    await act(async () => {
      findBtn("Start Recording")?.click();
    });
    // Closing Record Workflow while recording resets inspector mode to 'off'
    await act(async () => {
      findBtn("Record Workflow")?.click();
    });
    expect(container.querySelector('[data-testid="preview-workflow-recorder"]')).toBeNull();

    await act(async () => {
      findBtn("Record Workflow")?.click();
    });
    const recorder = container.querySelector('[data-testid="preview-workflow-recorder"]')!;
    expect(recorder).not.toBeNull();

    const consentBox = recorder.querySelector("input[type='checkbox']") as HTMLInputElement;
    await act(async () => {
      consentBox.click();
    });
    await act(async () => {
      findBtn("Start Recording")?.click();
    });

    await act(async () => {
      window.dispatchEvent(
        new MessageEvent("message", {
          origin: "null",
          source: iframeWin,
          data: {
            source: "thefactory-preview-inspector",
            bridgeNonce: nonce,
            kind: "workflow_step",
            payload: {
              action: "fill",
              name: "user_password",
              value: "raw-secret",
              target: { selector: "#pw", tag: "input", type: "password" },
            },
          },
        }),
      );
      window.dispatchEvent(
        new MessageEvent("message", {
          origin: "null",
          source: iframeWin,
          data: {
            source: "thefactory-preview-inspector",
            bridgeNonce: nonce,
            kind: "workflow_step",
            payload: {
              action: "assert_text",
              expected_text: "Welcome",
              target: { selector: "#banner", tag: "div" },
            },
          },
        }),
      );
    });

    expect(recorder.textContent).toContain("2 step(s)");
    expect(recorder.textContent).toContain("[OMITTED_AT_CAPTURE]");

    await act(async () => {
      findBtn("Save & Compile Playwright")?.click();
    });
    expect(recorder.textContent).toContain("test('User Smoke Flow'");

    await act(async () => {
      findBtn("Replay in Sandbox Browser")?.click();
    });
    expect(onWorkflowReplayCompleted).toHaveBeenCalledTimes(1);
    expect(recorder.textContent).toContain("Confirm Selector Remap");

    await act(async () => {
      findBtn("Confirm Selector Remap")?.click();
    });
    expect(onWorkflowReplayCompleted).toHaveBeenCalledTimes(2);

    // Exit Inspector deactivates bridge cleanly
    await act(async () => {
      findBtn("Exit Inspector")?.click();
    });
    expect(container.querySelector("iframe")?.getAttribute("src")).not.toContain(
      "__tf_inspector",
    );
  });
});
