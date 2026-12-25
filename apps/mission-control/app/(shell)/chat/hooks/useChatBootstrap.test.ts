import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const getMissionMock = vi.fn();
const getMissionChainTraceMock = vi.fn();
const listMissionBuildArtifactsMock = vi.fn();
const getMissionOutputFolderStatusMock = vi.fn();
const createWorkspaceReviewMock = vi.fn();

vi.mock("../../../lib/api-client", () => ({
  getMission: (...args: unknown[]) => getMissionMock(...args),
  getMissionChainTrace: (...args: unknown[]) => getMissionChainTraceMock(...args),
  listMissionBuildArtifacts: (...args: unknown[]) => listMissionBuildArtifactsMock(...args),
  getMissionOutputFolderStatus: (...args: unknown[]) => getMissionOutputFolderStatusMock(...args),
  createWorkspaceReview: (...args: unknown[]) => createWorkspaceReviewMock(...args),
}));

import { REPO_HANDOFF_STORAGE_KEY } from "../../../lib/chat-repo-import";
import { useChatBootstrap } from "./useChatBootstrap";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

describe("useChatBootstrap", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    window.history.replaceState({}, "", "/chat");
    window.sessionStorage.clear();
    getMissionMock.mockReset();
    getMissionChainTraceMock.mockReset();
    listMissionBuildArtifactsMock.mockReset();
    getMissionOutputFolderStatusMock.mockReset();
    createWorkspaceReviewMock.mockReset();
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
    vi.restoreAllMocks();
  });

  function makeParams() {
    return {
      continueMissionRef: { current: null as string | null },
      resolveBlockedRef: { current: null as string | null },
      repoImportRef: { current: null },
      sendMessageRef: { current: vi.fn().mockResolvedValue(undefined) },
      setContinuationContext: vi.fn(),
      setQcBlockerContext: vi.fn(),
      setRepoImport: vi.fn(),
      setPreferredOfficialType: vi.fn(),
      setMessages: vi.fn(),
      setInput: vi.fn(),
      setContract: vi.fn(),
      setClarificationPrompt: vi.fn(),
      setFiles: vi.fn(),
      setActiveSessionId: vi.fn(),
      setError: vi.fn(),
    };
  }

  it("resets continueMissionRef on unmount so StrictMode remounts reload cleanly", async () => {
    window.history.replaceState({}, "", "/chat?continueMissionId=mission-123");
    let resolveMission!: (v: unknown) => void;
    getMissionMock.mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveMission = resolve;
        }),
    );
    getMissionChainTraceMock.mockResolvedValue(null);
    listMissionBuildArtifactsMock.mockResolvedValue([]);
    getMissionOutputFolderStatusMock.mockResolvedValue(null);

    const params = makeParams();
    function Harness() {
      useChatBootstrap(params);
      return null;
    }

    await act(async () => {
      root.render(createElement(Harness));
    });
    expect(params.continueMissionRef.current).toBe("mission-123");

    await act(async () => {
      root.unmount();
    });
    expect(params.continueMissionRef.current).toBeNull();
    resolveMission({ mission_id: "mission-123", state: "COMPLETE", prompt: "x" });
  });

  it("does not throw when sessionStorage.getItem fails for fromRepo=1", async () => {
    window.history.replaceState({}, "", "/chat?fromRepo=1");
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new DOMException("SecurityError", "SecurityError");
    });

    const params = makeParams();
    function Harness() {
      useChatBootstrap(params);
      return null;
    }

    await act(async () => {
      root.render(createElement(Harness));
    });

    expect(params.sendMessageRef.current).not.toHaveBeenCalled();
    expect(params.setError).not.toHaveBeenCalled();
  });

  it("defers auto-send for repo handoff until after state commits", async () => {
    vi.useFakeTimers();
    try {
      window.history.replaceState({}, "", "/chat?fromRepo=1");
      window.sessionStorage.setItem(
        REPO_HANDOFF_STORAGE_KEY,
        JSON.stringify({
          version: 1,
          officialMissionType: "PORT",
          description: "Port sample repo",
          review: {
            repository: { archive_id: "arch-1", display_name: "demo" },
            source_stats: { bundled_files: 3 },
            source_code: "export const demo = 1;",
            files: [],
          },
        }),
      );

      const params = makeParams();
      function Harness() {
        useChatBootstrap(params);
        return null;
      }

      await act(async () => {
        root.render(createElement(Harness));
      });

      expect(params.sendMessageRef.current).not.toHaveBeenCalled();
      await act(async () => {
        vi.runAllTimers();
      });
      expect(params.sendMessageRef.current).toHaveBeenCalledWith("Port sample repo");
    } finally {
      vi.useRealTimers();
    }
  });

  it("loads continuing mission with recovered workspace when incomplete", async () => {
    window.history.replaceState({}, "", "/chat?continueMissionId=mission-rec");
    getMissionMock.mockResolvedValue({
      mission_id: "mission-rec",
      state: "FAILED",
      prompt: "Build chess engine",
      requested_target_language: "rust",
      metadata: {
        name: "Chess Engine",
        sow_id: "sow-prev",
        failure_reason: "Timed out",
        workspace: { workspace_id: "ws-custom" },
      },
    });
    getMissionChainTraceMock.mockResolvedValue({
      feature_contract: {
        cost_estimate: { likely_usd: 2, high_usd: 4, cap_usd: 8, pricing_known: true },
      },
      delivery_summary: { delivery_title: "Draft", delivery_summary: "Half built" },
    });
    listMissionBuildArtifactsMock.mockResolvedValue([
      { artifact_id: "a1", artifact_type: "generated_code", status: "partial", manifest: { filename: "main.rs" } },
    ]);
    getMissionOutputFolderStatusMock.mockResolvedValue({
      path: "out/chess",
      exists: false,
      fileCount: 0,
      totalBytes: 0,
    });
    createWorkspaceReviewMock.mockResolvedValue({
      repository: { workspace_id: "ws-custom-fork", display_name: "Chess Engine" },
      source_stats: { bundled_files: 2 },
      source_code: "fn main() {}",
      files: [{ path: "src/main.rs" }, { path: "src/board.rs" }],
    });

    const params = makeParams();
    function Harness() {
      useChatBootstrap(params);
      return null;
    }

    await act(async () => {
      root.render(createElement(Harness));
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(createWorkspaceReviewMock).toHaveBeenCalledWith(
      expect.objectContaining({ workspaceId: "ws-custom", forkFromHead: true }),
    );
    expect(params.setRepoImport).toHaveBeenCalled();
    expect(params.setPreferredOfficialType).toHaveBeenCalledWith("IMPORT_MODERNIZE");
    expect(params.setContinuationContext).toHaveBeenCalledWith(
      expect.objectContaining({
        missionId: "mission-rec",
        title: "Chess Engine",
        priorSowId: "sow-prev",
        failureReason: "Timed out",
        recoveredWorkspace: expect.objectContaining({
          workspaceId: "ws-custom-fork",
          fileCount: 2,
        }),
      }),
    );
    expect(params.setContract).toHaveBeenCalledWith(null);
    expect(params.setClarificationPrompt).toHaveBeenCalledWith(null);
    expect(params.setFiles).toHaveBeenCalledWith([]);
    expect(params.setActiveSessionId).toHaveBeenCalledWith(null);
  });

  it("loads complete continuing mission without workspace recovery and handles sub-call failures", async () => {
    window.history.replaceState({}, "", "/chat?continueMissionId=mission-done");
    getMissionMock.mockResolvedValue({
      mission_id: "mission-done",
      state: "COMPLETE",
      prompt: "Build notes app",
      metadata: {},
    });
    getMissionChainTraceMock.mockRejectedValue(new Error("trace down"));
    listMissionBuildArtifactsMock.mockResolvedValue([
      { artifact_id: "done-1", artifact_type: "generated_code", status: "ready" },
    ]);
    getMissionOutputFolderStatusMock.mockResolvedValue({
      path: "out/notes",
      exists: true,
      fileCount: 3,
      totalBytes: 120,
    });

    const params = makeParams();
    function Harness() {
      useChatBootstrap(params);
      return null;
    }

    await act(async () => {
      root.render(createElement(Harness));
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(createWorkspaceReviewMock).not.toHaveBeenCalled();
    expect(params.setContinuationContext).toHaveBeenCalledWith(
      expect.objectContaining({
        missionId: "mission-done",
        state: "COMPLETE",
        artifactRefs: [
          expect.objectContaining({ artifactId: "done-1" }),
        ],
      }),
    );
    const msgs = params.setMessages.mock.calls[0][0] as Array<{ text: string }>;
    expect(msgs[1].text).toContain("as a change order");
  });

  it("falls back gracefully when getMission fails during continuation bootstrap", async () => {
    window.history.replaceState({}, "", "/chat?continueMissionId=mission-err");
    getMissionMock.mockRejectedValueOnce(new Error("Gateway 500"));
    getMissionChainTraceMock.mockResolvedValue(null);
    listMissionBuildArtifactsMock.mockResolvedValue([]);
    getMissionOutputFolderStatusMock.mockResolvedValue(null);

    const params = makeParams();
    function Harness() {
      useChatBootstrap(params);
      return null;
    }

    await act(async () => {
      root.render(createElement(Harness));
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(params.setContinuationContext).toHaveBeenCalledWith({
      missionId: "mission-err",
      state: "unknown",
      title: "mission-err",
      artifactRefs: [],
      changeOrder: true,
    });
    expect(params.setError).toHaveBeenCalledWith("Gateway 500");

    await act(async () => {
      root.unmount();
    });
    root = createRoot(container);
    getMissionMock.mockRejectedValueOnce("raw");
    const params2 = makeParams();
    function Harness2() {
      useChatBootstrap(params2);
      return null;
    }
    await act(async () => {
      root.render(createElement(Harness2));
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(params2.setError).toHaveBeenCalledWith("Unable to load mission summary.");
  });

  it("loads QC-blocked mission context, handles clear missions, and handles load errors", async () => {
    window.history.replaceState({}, "", "/chat?resolveBlockedMissionId=mission-blk");
    getMissionMock.mockResolvedValueOnce({
      mission_id: "mission-blk",
      state: "VERIFIED",
      mission_type: "BUILD_NEW",
      prompt: "Build chess",
      requested_target_language: "typescript",
      metadata: {
        last_chain_event_type: "MISSION_COMPLETION_BLOCKED",
        chain_trace: [
          {
            event_type: "MISSION_COMPLETION_BLOCKED",
            details: { gate: "runtime_qc", reason: "Build failed" },
          },
        ],
        feature_contract: {
          title: "Chess Contract",
          summary: "Playable chess",
          acceptance_criteria: ["Valid moves"],
        },
        qc_blocker_resolution: {
          gate: "Runtime Qc",
          status: "awaiting_user_decision",
          awaiting_user_decision: true,
          needs_user_input: true,
          attempts_run: 2,
          diagnosis_summary: "TS2304 missing symbol",
          root_causes: ["Missing type export"],
          conversational_reply: "How should we proceed?",
          questions_structured: [
            {
              id: "fix_1",
              question: "Fix export?",
              recommended_default: "Export missing type",
              options: ["Export missing type", "Inline type"],
            },
          ],
        },
      },
    });

    const params = makeParams();
    function Harness() {
      useChatBootstrap(params);
      return null;
    }

    await act(async () => {
      root.render(createElement(Harness));
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(params.setQcBlockerContext).toHaveBeenCalledWith(
      expect.objectContaining({ missionId: "mission-blk" }),
    );
    expect(params.setContract).toHaveBeenCalledWith(
      expect.objectContaining({
        title: "Chess Contract",
        scope: "Playable chess",
        acceptance: ["Valid moves"],
      }),
    );
    expect(params.setClarificationPrompt).toHaveBeenCalled();

    // Unmount resets resolveBlockedRef
    await act(async () => {
      root.unmount();
    });
    expect(params.resolveBlockedRef.current).toBeNull();

    // Non-blocked mission shows clear message
    root = createRoot(container);
    getMissionMock.mockResolvedValueOnce({
      mission_id: "mission-blk",
      state: "COMPLETE",
      prompt: "Done",
      metadata: {},
    });
    const paramsClear = makeParams();
    function HarnessClear() {
      useChatBootstrap(paramsClear);
      return null;
    }
    await act(async () => {
      root.render(createElement(HarnessClear));
      await Promise.resolve();
      await Promise.resolve();
    });
    const clearMsgs = paramsClear.setMessages.mock.calls[0][0] as Array<{ text: string }>;
    expect(clearMsgs[1].text).toContain("does not currently have an active QC decision blocker");

    // Error path with operator auth message
    await act(async () => {
      root.unmount();
    });
    root = createRoot(container);
    getMissionMock.mockRejectedValueOnce(new Error("operator session expired"));
    const paramsErr = makeParams();
    function HarnessErr() {
      useChatBootstrap(paramsErr);
      return null;
    }
    await act(async () => {
      root.render(createElement(HarnessErr));
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(paramsErr.setError).toHaveBeenCalledWith(
      expect.stringContaining("Mission Control is unlocked for local operation"),
    );
  });

  it("uses fallback description when repo handoff description is blank and ignores invalid handoff", async () => {
    vi.useFakeTimers();
    try {
      window.history.replaceState({}, "", "/chat?fromRepo=1");
      window.sessionStorage.setItem(REPO_HANDOFF_STORAGE_KEY, "{bad");
      const paramsBad = makeParams();
      function HarnessBad() {
        useChatBootstrap(paramsBad);
        return null;
      }
      await act(async () => {
        root.render(createElement(HarnessBad));
        vi.runAllTimers();
      });
      expect(paramsBad.setRepoImport).not.toHaveBeenCalled();

      await act(async () => {
        root.unmount();
      });
      root = createRoot(container);
      window.sessionStorage.setItem(
        REPO_HANDOFF_STORAGE_KEY,
        JSON.stringify({
          version: 1,
          officialMissionType: "ANALYZE_ONLY",
          description: "   ",
          review: {
            repository: { archive_id: "arch-2", display_name: "blank-desc" },
            source_stats: { bundled_files: 5 },
            source_code: "print(1)",
            files: [],
          },
        }),
      );
      const params = makeParams();
      function Harness() {
        useChatBootstrap(params);
        return null;
      }
      await act(async () => {
        root.render(createElement(Harness));
      });
      await act(async () => {
        vi.runAllTimers();
      });
      expect(params.sendMessageRef.current).toHaveBeenCalledWith(
        "Draft a Statement of Work to ANALYZE_ONLY the imported project blank-desc.",
      );
    } finally {
      vi.useRealTimers();
    }
  });
});
