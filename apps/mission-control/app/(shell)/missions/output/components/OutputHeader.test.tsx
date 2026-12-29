import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { MissionBuildArtifactRecord, MissionRecord } from "../../../../lib/types";
import { OutputHeader } from "./OutputHeader";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function makeMission(overrides: Partial<MissionRecord> = {}): MissionRecord {
  return {
    mission_id: "mission-out-001",
    project_id: "project-invoice",
    prompt: "Build invoice CLI",
    state: "COMPLETE",
    created_at: "2026-12-26T00:00:00.000Z",
    metadata: { name: "Invoice CLI" },
    ...overrides,
  } as MissionRecord;
}

function makeArtifact(overrides: Partial<MissionBuildArtifactRecord> = {}): MissionBuildArtifactRecord {
  return {
    artifact_id: "art-001",
    mission_id: "mission-out-001",
    artifact_type: "generated_code",
    artifact_text: "console.log('ok');",
    created_at: "2026-12-26T00:05:00.000Z",
    ...overrides,
  } as MissionBuildArtifactRecord;
}

describe("OutputHeader", () => {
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

  it("renders title, export links, preview/open folder/copy/accept actions for a complete mission", async () => {
    const onAccept = vi.fn();
    const onCopy = vi.fn();
    const onTogglePreview = vi.fn();
    const onOpenFolder = vi.fn();

    await act(async () => {
      root.render(
        <OutputHeader
          missionId="mission-out-001"
          mission={makeMission()}
          generatedCodeArtifact={makeArtifact()}
          onCopy={onCopy}
          copied={false}
          accepted={false}
          accepting={false}
          onAccept={onAccept}
          canPreview
          previewActive={false}
          previewLoading={false}
          onTogglePreview={onTogglePreview}
          canOpenFolder
          onOpenFolder={onOpenFolder}
        />,
      );
    });

    expect(container.querySelector("h1")?.textContent).toBe("Invoice CLI");
    expect(container.textContent).toContain("Download ZIP");
    expect(container.textContent).toContain("Download .patch");
    expect(container.textContent).toContain("Download SBOM");
    expect(container.textContent).toContain("Push Local Branch");

    const acceptBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Accept Code"),
    );
    const previewBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Preview App"),
    );
    const folderBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Open Folder"),
    );
    const copyBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Copy"),
    );

    expect(acceptBtn?.disabled).toBe(false);
    await act(async () => {
      acceptBtn?.click();
      previewBtn?.click();
      folderBtn?.click();
      copyBtn?.click();
    });

    expect(onAccept).toHaveBeenCalledTimes(1);
    expect(onTogglePreview).toHaveBeenCalledTimes(1);
    expect(onOpenFolder).toHaveBeenCalledTimes(1);
    expect(onCopy).toHaveBeenCalledTimes(1);
  });

  it("opens PushLocalBranchModal, submits verified factory/* branch push, handles errors, and closes on Escape", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            branch_name: "factory/mission-out-001",
            pushed_commit: "abcdef1234567890",
            base_branch: "main",
            review_commands: ["git diff main..factory/mission-out-001"],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "Completion gate blocked" }), {
          status: 409,
          headers: { "Content-Type": "application/json" },
        }),
      );

    await act(async () => {
      root.render(
        <OutputHeader
          missionId="mission-out-001"
          mission={makeMission()}
          generatedCodeArtifact={makeArtifact()}
          onCopy={vi.fn()}
          copied={false}
          accepted={false}
          accepting={false}
          onAccept={vi.fn()}
        />,
      );
    });

    const pushBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Push Local Branch"),
    );
    expect(pushBtn).toBeDefined();

    await act(async () => {
      pushBtn?.click();
    });
    expect(container.querySelector('[role="dialog"]')).not.toBeNull();
    const input = container.querySelector<HTMLInputElement>("#push-factory-branch-input");
    expect(input?.value).toBe("factory/mission-out-001");

    const forceChk = container.querySelector<HTMLInputElement>("#push-factory-force-chk");
    await act(async () => {
      forceChk?.click();
    });

    const form = container.querySelector("form");
    await act(async () => {
      form?.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    expect(container.textContent).toContain("factory/mission-out-001");
    expect(container.textContent).toContain("git diff main..factory/mission-out-001");

    // Second submit triggers error alert branch
    await act(async () => {
      form?.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    });
    expect(container.textContent).toContain("Completion gate blocked");

    // Escape closes modal
    await act(async () => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    });
    expect(container.querySelector('[role="dialog"]')).toBeNull();
  });

  it("disables Accept Code for blocked missions and renders accepted/loading/active states", async () => {
    const blockedMission = makeMission({
      state: "VERIFIED",
      metadata: {
        last_chain_event_type: "MISSION_COMPLETION_BLOCKED",
        chain_trace: [
          {
            event_type: "MISSION_COMPLETION_BLOCKED",
            details: { gate: "runtime_qc", reason: "Tests failed" },
          },
        ],
      },
    });

    await act(async () => {
      root.render(
        <OutputHeader
          missionId="mission-out-001"
          mission={blockedMission}
          generatedCodeArtifact={makeArtifact()}
          onCopy={vi.fn()}
          copied
          accepted={false}
          accepting={false}
          onAccept={vi.fn()}
          canPreview
          previewActive
          previewLoading={false}
          onTogglePreview={vi.fn()}
        />,
      );
    });

    const acceptBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Accept Code"),
    );
    expect(acceptBtn?.disabled).toBe(true);
    expect(container.textContent).toContain("Blocked: Runtime Qc");
    expect(container.textContent).toContain("Stop Preview");
    expect(container.textContent).toContain("✓ Copied");

    await act(async () => {
      root.render(
        <OutputHeader
          missionId="mission-out-001"
          mission={null}
          generatedCodeArtifact={null}
          loading
          onCopy={vi.fn()}
          copied={false}
          accepted
          accepting={false}
          onAccept={vi.fn()}
          canPreview
          previewLoading
          onTogglePreview={vi.fn()}
        />,
      );
    });

    expect(container.querySelector("h1")?.textContent).toBe("Mission Output");
    expect(container.textContent).toContain("✓ Accepted");
    expect(container.textContent).toContain("Starting...");
  });
});
