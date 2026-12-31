import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { PreviewWorkflowRecorderBar } from "./PreviewWorkflowRecorderBar";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const fetchJsonMock = vi.fn();

vi.mock("../../../../lib/api-client", () => ({
  fetchJson: (...args: unknown[]) => fetchJsonMock(...args),
  missionApiUrl: (path: string) => `/api/gateway${path}`,
}));

function setInputValue(el: HTMLInputElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(
    window.HTMLInputElement.prototype,
    "value",
  )?.set;
  setter?.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
}

const SAMPLE_STEPS = [
  {
    action: "click" as const,
    target: { selector: "#login-btn", tag: "button" },
  },
  {
    action: "fill" as const,
    value: "[OMITTED_AT_CAPTURE]",
    sensitive_omitted: true,
    target: { selector: "#password", tag: "input", type: "password" },
  },
];

describe("PreviewWorkflowRecorderBar", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    fetchJsonMock.mockReset();
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
  });

  it("gates recording and saving behind explicit consent, compiles spec, and handles replay + remap confirmation", async () => {
    const onSelectMode = vi.fn();
    const onClearSteps = vi.fn();
    const onReplayCompleted = vi.fn();

    fetchJsonMock
      .mockResolvedValueOnce({
        recording_id: "wf-123",
        compiled_spec_text: "test('User Smoke Flow', async ({ page }) => {});",
      })
      .mockResolvedValueOnce({
        status: "needs_remap_confirmation",
        passed: false,
        reason: "Selector moved",
      })
      .mockResolvedValueOnce({
        status: "passed",
        passed: true,
        committed_spec_path: "e2e/user-smoke.spec.ts",
      });

    await act(async () => {
      root.render(
        <PreviewWorkflowRecorderBar
          missionId="mission-42"
          projectId="proj-1"
          mode="off"
          steps={SAMPLE_STEPS}
          onSelectMode={onSelectMode}
          onClearSteps={onClearSteps}
          onReplayCompleted={onReplayCompleted}
        />,
      );
    });

    expect(container.textContent).toContain("2 step(s)");
    expect(container.textContent).toContain("[OMITTED_AT_CAPTURE]");

    const buttons = () => Array.from(container.querySelectorAll("button"));
    const recordBtn = () => buttons().find((b) => b.textContent?.includes("Start Recording"))!;
    const saveBtn = () => buttons().find((b) => b.textContent?.includes("Save & Compile"))!;
    const assertBtn = () => buttons().find((b) => b.textContent?.includes("Pick Assertion"))!;

    expect(recordBtn().disabled).toBe(true);
    expect(saveBtn().disabled).toBe(true);

    // Grant consent
    const consentChk = container.querySelector<HTMLInputElement>('input[type="checkbox"]')!;
    await act(async () => {
      consentChk.click();
    });

    expect(recordBtn().disabled).toBe(false);
    expect(saveBtn().disabled).toBe(false);

    await act(async () => {
      recordBtn().click();
      assertBtn().click();
    });
    expect(onSelectMode).toHaveBeenCalledWith("record");
    expect(onSelectMode).toHaveBeenCalledWith("assert");

    const textInputs = container.querySelectorAll<HTMLInputElement>('input[type="text"]');
    await act(async () => {
      setInputValue(textInputs[0], "Login Smoke");
      setInputValue(textInputs[1], "Welcome back");
    });

    await act(async () => {
      saveBtn().click();
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(fetchJsonMock).toHaveBeenCalledWith(
      "/api/gateway/v1/projects/proj-1/workflows",
      expect.objectContaining({
        method: "POST",
        body: expect.stringContaining('"consent_granted":true'),
      }),
    );
    expect(onSelectMode).toHaveBeenCalledWith("off");
    expect(container.textContent).toContain("User Smoke Flow");

    // Toggle commit checkbox and run replay (returns needs_remap_confirmation)
    const checkboxes = container.querySelectorAll<HTMLInputElement>('input[type="checkbox"]');
    await act(async () => {
      checkboxes[1].click();
    });
    const replayBtn = buttons().find((b) => b.textContent?.includes("Replay in Sandbox"))!;
    await act(async () => {
      replayBtn.click();
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(container.textContent).toContain("needs_remap_confirmation");
    const confirmRemapBtn = buttons().find((b) => b.textContent?.includes("Confirm Selector Remap"))!;
    await act(async () => {
      confirmRemapBtn.click();
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(fetchJsonMock).toHaveBeenLastCalledWith(
      "/api/gateway/v1/projects/proj-1/workflows/wf-123/replay",
      expect.objectContaining({
        method: "POST",
        body: expect.stringContaining('"remap_confirmed":true'),
      }),
    );
    expect(container.textContent).toContain("e2e/user-smoke.spec.ts");
    expect(onReplayCompleted).toHaveBeenCalledTimes(2);

    const clearBtn = buttons().find((b) => b.textContent === "Clear")!;
    await act(async () => {
      clearBtn.click();
    });
    expect(onClearSteps).toHaveBeenCalledTimes(1);
  });

  it("displays save errors without clearing state", async () => {
    fetchJsonMock.mockRejectedValueOnce(new Error("Workflow storage unavailable"));

    await act(async () => {
      root.render(
        <PreviewWorkflowRecorderBar
          missionId="mission-42"
          projectId="proj-1"
          mode="record"
          steps={SAMPLE_STEPS}
          onSelectMode={vi.fn()}
          onClearSteps={vi.fn()}
        />,
      );
    });

    const consentChk = container.querySelector<HTMLInputElement>('input[type="checkbox"]')!;
    await act(async () => {
      consentChk.click();
    });
    const saveBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Save & Compile"),
    )!;
    await act(async () => {
      saveBtn.click();
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(container.textContent).toContain("Workflow storage unavailable");
  });
});
