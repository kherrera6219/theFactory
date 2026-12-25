import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const getMissionMock = vi.fn();
const getMissionChainTraceMock = vi.fn();
const getMissionBuildArtifactMock = vi.fn();
const getMissionWorkspaceTreeMock = vi.fn();
const getMissionWorkspaceDiffMock = vi.fn();
const getMissionWorkspaceFileMock = vi.fn();

vi.mock("../../../../lib/api-client", () => ({
  getMission: (...args: unknown[]) => getMissionMock(...args),
  getMissionChainTrace: (...args: unknown[]) => getMissionChainTraceMock(...args),
  getMissionBuildArtifact: (...args: unknown[]) => getMissionBuildArtifactMock(...args),
  getMissionWorkspaceTree: (...args: unknown[]) => getMissionWorkspaceTreeMock(...args),
  getMissionWorkspaceDiff: (...args: unknown[]) => getMissionWorkspaceDiffMock(...args),
  getMissionWorkspaceFile: (...args: unknown[]) => getMissionWorkspaceFileMock(...args),
}));

import { useArtifactData } from "./useArtifactData";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

async function flushPromises() {
  for (let i = 0; i < 6; i += 1) {
    await Promise.resolve();
  }
}

describe("useArtifactData", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    getMissionMock.mockReset();
    getMissionChainTraceMock.mockReset();
    getMissionBuildArtifactMock.mockReset();
    getMissionWorkspaceTreeMock.mockReset();
    getMissionWorkspaceDiffMock.mockReset();
    getMissionWorkspaceFileMock.mockReset();
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
  });

  function setup(initialId: string) {
    let latest!: ReturnType<typeof useArtifactData>;
    let currentId = initialId;

    function Harness() {
      latest = useArtifactData(currentId);
      return null;
    }

    return {
      mount: async () => {
        await act(async () => {
          root.render(createElement(Harness));
          await flushPromises();
        });
      },
      rerender: async (nextId: string) => {
        currentId = nextId;
        await act(async () => {
          root.render(createElement(Harness));
          await flushPromises();
        });
      },
      get: () => latest,
    };
  }

  it("stops loading immediately when missionId is empty", async () => {
    const h = setup("");
    await h.mount();

    expect(h.get().loading).toBe(false);
    expect(h.get().mission).toBeNull();
    expect(getMissionMock).not.toHaveBeenCalled();
  });

  it("loads workspace tree/diff, preloads first modified non-bytecode file, and hydrates artifact text", async () => {
    getMissionMock.mockResolvedValue({
      mission_id: "m-1",
      state: "COMPLETE",
      requested_target_language: "typescript",
      metadata: { source_code: "export const legacy = 1;" },
    });
    getMissionChainTraceMock.mockResolvedValue({
      build_artifacts: [
        {
          artifact_id: "art-summary",
          artifact_type: "summary",
          status: "ready",
        },
        {
          artifact_id: "art-code",
          artifact_type: "generated_code",
          status: "ready",
          artifact_text: "",
        },
      ],
    });
    getMissionBuildArtifactMock.mockResolvedValue({
      artifact_id: "art-code",
      artifact_type: "generated_code",
      status: "ready",
      artifact_text: "// FILE: src/app.ts\nexport const modern = 2;\n",
    });
    getMissionWorkspaceTreeMock.mockResolvedValue({
      files: [
        { path: "__pycache__/noise.pyc", language: "binary", bytes: 10, estimated_lines: 0 },
        { path: "src/app.ts", language: "typescript", bytes: 24, estimated_lines: 1 },
        { path: "README.md", language: "markdown", bytes: 12, estimated_lines: 1 },
      ],
      modified_files: ["pkg/old.pyo", "src/app.ts"],
    });
    getMissionWorkspaceDiffMock.mockResolvedValue({
      modified_files: ["src/__pycache__/bad.pyc", "src/app.ts"],
    });
    getMissionWorkspaceFileMock.mockResolvedValue({
      path: "src/app.ts",
      content: "export const fromWs = 3;",
      baseline_content: "export const baseline = 0;",
      size_bytes: 24,
    });

    const h = setup("m-1");
    await h.mount();

    expect(h.get().loading).toBe(false);
    expect(h.get().error).toBeNull();
    expect(getMissionWorkspaceFileMock).toHaveBeenCalledWith("m-1", "src/app.ts");
    expect(getMissionBuildArtifactMock).toHaveBeenCalledWith("m-1", "art-code");
    expect(h.get().generatedCodeArtifact?.artifact_id).toBe("art-code");
    expect(h.get().modifiedPaths).toEqual(["src/app.ts"]);
    expect(h.get().virtualFiles.map((f) => f.path)).toEqual(["src/app.ts", "README.md"]);
    expect(h.get().virtualFiles[0].content).toBe("export const fromWs = 3;");
    expect(h.get().sourceFilesByPath["src/app.ts"]).toBe("export const baseline = 0;");
    expect(h.get().sourceFilesByPath["source.txt"]).toBe("export const legacy = 1;");

    // loadWorkspaceFile on demand + null response + empty guard
    await act(async () => {
      await h.get().loadWorkspaceFile("");
    });
    expect(getMissionWorkspaceFileMock).toHaveBeenCalledTimes(1);

    getMissionWorkspaceFileMock.mockResolvedValueOnce({
      path: "README.md",
      content: "# Demo",
      size_bytes: 6,
    });
    await act(async () => {
      await h.get().loadWorkspaceFile("README.md");
    });
    expect(h.get().virtualFiles[1].content).toBe("# Demo");

    getMissionWorkspaceFileMock.mockResolvedValueOnce(null);
    await act(async () => {
      await h.get().loadWorkspaceFile("missing.md");
    });
  });

  it("falls back to parsed bundleFiles when workspaceTree is absent and keeps summary artifact when hydration fails", async () => {
    getMissionMock.mockResolvedValue({
      mission_id: "m-2",
      state: "COMPLETE",
      requested_target_language: "python",
      metadata: {},
    });
    getMissionChainTraceMock.mockResolvedValue({
      build_artifacts: [
        {
          artifact_id: "art-only",
          artifact_type: "other",
          status: "ready",
          artifact_text: "print('hi')",
          manifest: { filename: "main.py", language: "python" },
        },
      ],
    });
    getMissionWorkspaceTreeMock.mockResolvedValue(null);
    getMissionWorkspaceDiffMock.mockResolvedValue(null);

    const h = setup("m-2");
    await h.mount();

    expect(getMissionBuildArtifactMock).not.toHaveBeenCalled();
    expect(h.get().virtualFiles).toHaveLength(1);
    expect(h.get().virtualFiles[0].name).toBe("main.py");
    expect(h.get().modifiedPaths).toEqual([]);

    // Hydration failure path
    getMissionChainTraceMock.mockResolvedValue({
      build_artifacts: [{ artifact_id: "art-fail", artifact_type: "generated_code", status: "ready" }],
    });
    getMissionBuildArtifactMock.mockRejectedValueOnce(new Error("404"));
    await h.rerender("m-3");
    expect(h.get().generatedCodeArtifact?.artifact_id).toBe("art-fail");
    expect(h.get().error).toBeNull();
  });

  it("captures fetch errors and ignores stale responses when missionId changes", async () => {
    getMissionMock.mockRejectedValueOnce(new Error("Network down"));
    getMissionChainTraceMock.mockResolvedValueOnce({ build_artifacts: [] });
    getMissionWorkspaceTreeMock.mockResolvedValueOnce(null);
    getMissionWorkspaceDiffMock.mockResolvedValueOnce(null);

    const h = setup("m-err");
    await h.mount();
    expect(h.get().error).toBe("Network down");
    expect(h.get().loading).toBe(false);

    getMissionMock.mockRejectedValueOnce("non-error");
    getMissionChainTraceMock.mockResolvedValueOnce({ build_artifacts: [] });
    getMissionWorkspaceTreeMock.mockResolvedValueOnce(null);
    getMissionWorkspaceDiffMock.mockResolvedValueOnce(null);
    await h.rerender("m-err-2");
    expect(h.get().error).toBe("Failed to load artifact data.");

    // Stale response test
    let resolveSlow!: (v: unknown) => void;
    getMissionMock.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveSlow = resolve;
        }),
    );
    getMissionChainTraceMock.mockResolvedValueOnce({ build_artifacts: [] });
    getMissionWorkspaceTreeMock.mockResolvedValueOnce(null);
    getMissionWorkspaceDiffMock.mockResolvedValueOnce(null);

    await h.rerender("m-slow");

    getMissionMock.mockResolvedValueOnce({ mission_id: "m-fast", state: "COMPLETE", metadata: {} });
    getMissionChainTraceMock.mockResolvedValueOnce({ build_artifacts: [] });
    getMissionWorkspaceTreeMock.mockResolvedValueOnce(null);
    getMissionWorkspaceDiffMock.mockResolvedValueOnce(null);
    await h.rerender("m-fast");

    await act(async () => {
      resolveSlow({ mission_id: "m-slow", state: "FAILED", metadata: {} });
      await flushPromises();
    });
    expect(h.get().mission?.mission_id).toBe("m-fast");
  });
});
