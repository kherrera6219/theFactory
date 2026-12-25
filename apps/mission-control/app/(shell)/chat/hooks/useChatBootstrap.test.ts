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
});
