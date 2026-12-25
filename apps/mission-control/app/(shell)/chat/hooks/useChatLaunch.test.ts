import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const pushMock = vi.fn();
const createApprovedSowMock = vi.fn();
const createMissionMock = vi.fn();
const indexRepoImportMock = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock }),
}));

vi.mock("../../../lib/api-client", () => ({
  createApprovedSow: (...args: unknown[]) => createApprovedSowMock(...args),
  createMission: (...args: unknown[]) => createMissionMock(...args),
  indexRepoImport: (...args: unknown[]) => indexRepoImportMock(...args),
}));

import type { RepoReviewResponse } from "../../../lib/types";
import type { ContinuationContext, DisplayFeatureContract } from "../chat-types";
import { useChatLaunch, type UseChatLaunchParams } from "./useChatLaunch";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function makeContract(overrides?: Partial<DisplayFeatureContract>): DisplayFeatureContract {
  return {
    title: "Inventory Service",
    languages: "typescript",
    scope: "Build inventory CRUD API",
    estimatedDuration: "10–20 min factory time",
    outOfScope: [],
    deliverables: ["src/index.ts"],
    acceptance: ["Passes tests"],
    assumptions: [],
    risks: [],
    engagementType: "BUILD_NEW",
    launchPrompt: "Build an inventory service in TypeScript",
    ...overrides,
  };
}

function makeRepoReview(overrides?: Partial<RepoReviewResponse>): RepoReviewResponse {
  return {
    repository: {
      archive_id: "arch-1",
      archive_sha256: "deadbeef",
      display_name: "demo-repo",
      source_ref: "main",
      workspace_id: "ws-1",
      base_commit: "abc123",
    },
    source_stats: {
      bundled_files: 2,
      selected_files: 2,
      text_files: 1,
      binary_files: 1,
      total_bytes: 200,
    },
    source_code: "export const ok = true;",
    files: [
      {
        path: "src/index.ts",
        language: "typescript",
        content_excerpt: "export const ok = true;",
        bytes: 23,
        estimated_lines: 1,
        sha: "sha1",
        overlay_action: "include",
        text_available: true,
      },
      {
        path: "assets/logo.png",
        language: "binary",
        content_excerpt: "",
        bytes: 177,
        estimated_lines: 0,
        sha: "sha2",
        overlay_action: "include",
        text_available: false,
      },
    ],
    ...overrides,
  } as RepoReviewResponse;
}

describe("useChatLaunch", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    pushMock.mockReset();
    createApprovedSowMock.mockReset();
    createMissionMock.mockReset();
    indexRepoImportMock.mockReset();
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
  });

  function setup(overrides?: Partial<UseChatLaunchParams>) {
    let latest!: ReturnType<typeof useChatLaunch>;
    const setError = vi.fn();
    const readFilesAsText = vi.fn().mockResolvedValue("export const fromFile = 1;");
    const continueMissionRef = { current: null as string | null };
    const repoImportRef = { current: null as RepoReviewResponse | null };

    function Harness() {
      latest = useChatLaunch({
        files: [],
        contract: makeContract(),
        continuationContext: null,
        preferredOfficialType: null,
        continueMissionRef,
        repoImportRef,
        readFilesAsText,
        setError,
        ...overrides,
      });
      return null;
    }

    return {
      mount: async () => {
        await act(async () => {
          root.render(createElement(Harness));
        });
      },
      get: () => latest,
      setError,
      readFilesAsText,
      continueMissionRef,
      repoImportRef,
    };
  }

  it("does nothing when contract is null", async () => {
    const h = setup({ contract: null });
    await h.mount();

    await act(async () => {
      await h.get().confirmAndLaunch();
    });

    expect(createApprovedSowMock).not.toHaveBeenCalled();
    expect(createMissionMock).not.toHaveBeenCalled();
    expect(pushMock).not.toHaveBeenCalled();
  });

  it("approves SOW, creates mission, indexes repo import, and navigates on full launch", async () => {
    createApprovedSowMock.mockResolvedValue({ sow_id: "sow-99" });
    createMissionMock.mockResolvedValue({ mission_id: "mission-99" });
    indexRepoImportMock.mockResolvedValue({ ok: true });

    const continuationContext: ContinuationContext = {
      missionId: "mission-prev",
      state: "FAILED",
      title: "Prev Mission",
      outputFolder: { path: "out/prev", exists: true, fileCount: 2, totalBytes: 50 },
      artifactRefs: [{ artifactId: "art-1", artifactType: "generated_code", status: "ready" }],
      deliveryTitle: "Prev Delivery",
      priorSowId: "sow-prev",
      priorCost: { likely_usd: 1.5, cap_usd: 6 },
      recoveredWorkspace: {
        workspaceId: "ws-prev",
        sourceWorkspaceId: "ws-prev-src",
        fileCount: 2,
        files: ["a.ts", "b.ts"],
      },
    };
    const file = new File(["console.log(1);"], "app.ts", { type: "text/plain" });
    const h = setup({
      files: [file],
      continuationContext,
      continueMissionRef: { current: "mission-prev" },
      repoImportRef: { current: makeRepoReview() },
      contract: makeContract({
        engagementType: "",
        rawContract: { title: "Inventory Service", target_languages: ["typescript"] },
        spendPolicy: "continue",
        pricingKnown: false,
      }),
    });
    await h.mount();

    await act(async () => {
      await h.get().confirmAndLaunch();
    });

    expect(h.readFilesAsText).not.toHaveBeenCalled();
    expect(createApprovedSowMock).toHaveBeenCalledWith({
      feature_contract: {
        title: "Inventory Service",
        target_languages: ["typescript"],
        on_spend_cap: "continue",
      },
      approved_by: "operator",
      unpriced_ack: true,
    });
    expect(createMissionMock).toHaveBeenCalledTimes(1);
    const missionArg = createMissionMock.mock.calls[0][0];
    expect(missionArg.mission_type).toBe("IMPORT_MODERNIZE");
    expect(missionArg.source_code).toBe("export const ok = true;");
    expect(missionArg.metadata.sow_id).toBe("sow-99");
    expect(missionArg.metadata.change_order).toEqual({
      prior_mission_id: "mission-prev",
      prior_sow_id: "sow-prev",
      prior_likely_usd: 1.5,
      prior_cap_usd: 6,
    });
    expect(missionArg.metadata.workspace).toEqual({
      workspace_id: "ws-1",
      base_commit: "abc123",
    });
    expect(missionArg.metadata.continued_from.recovered_workspace_id).toBe("ws-prev");
    expect(indexRepoImportMock).toHaveBeenCalledWith({
      mission_id: "mission-99",
      import_id: "arch-1",
      archive_sha256: "deadbeef",
      display_name: "demo-repo",
      source_ref: "main",
      files: [
        {
          path: "src/index.ts",
          language: "typescript",
          content_excerpt: "export const ok = true;",
          bytes: 23,
          estimated_lines: 1,
          sha: "sha1",
          overlay_action: "include",
        },
      ],
    });
    expect(pushMock).toHaveBeenCalledWith("/missions/detail?id=mission-99");
    expect(h.setError).toHaveBeenCalledWith(null);
    expect(h.get().launching).toBe(false);
  });

  it("launches minimal BUILD_NEW mission from files without rawContract or repoImport", async () => {
    createMissionMock.mockResolvedValue({ mission_id: "mission-min" });
    const file = new File(["export const x = 1;"], "main.ts", { type: "text/plain" });
    const h = setup({
      files: [file],
      contract: makeContract({ engagementType: "", rawContract: undefined }),
      preferredOfficialType: null,
    });
    await h.mount();

    await act(async () => {
      await h.get().confirmAndLaunch();
    });

    expect(h.readFilesAsText).toHaveBeenCalledWith([file]);
    expect(createApprovedSowMock).not.toHaveBeenCalled();
    expect(indexRepoImportMock).not.toHaveBeenCalled();
    const missionArg = createMissionMock.mock.calls[0][0];
    expect(missionArg.mission_type).toBe("BUILD_NEW");
    expect(missionArg.source_code).toBe("export const fromFile = 1;");
    expect(missionArg.metadata.change_order).toBeUndefined();
    expect(missionArg.metadata.repo_import).toBeUndefined();
    expect(missionArg.metadata.workspace).toBeUndefined();
    expect(missionArg.metadata.continued_from).toBeUndefined();
    expect(pushMock).toHaveBeenCalledWith("/missions/detail?id=mission-min");
  });

  it("omits source_code when empty, defaults spendPolicy to pause, and skips indexing without archive metadata", async () => {
    createApprovedSowMock.mockResolvedValue({ sow_id: "sow-2" });
    createMissionMock.mockResolvedValue({ mission_id: "mission-2" });
    const review = makeRepoReview({
      source_code: "",
      repository: {
        source: "zip",
        owner: "",
        repo: "ws-only",
        branch: "main",
        html_url: null,
        selected_subdirectory: "/",
        root_prefix: "",
        archive_id: "",
        archive_sha256: "",
        display_name: "ws-only",
        source_ref: "main",
        workspace_id: "ws-only",
      },
    });
    const h = setup({
      repoImportRef: { current: review },
      readFilesAsText: vi.fn().mockResolvedValue(""),
      preferredOfficialType: "PORT",
      continuationContext: {
        missionId: "m-0",
        state: "COMPLETE",
        title: "Prior",
        artifactRefs: [],
      },
      contract: makeContract({
        engagementType: "",
        rawContract: { title: "Port" },
        pricingKnown: true,
      }),
    });
    await h.mount();

    await act(async () => {
      await h.get().confirmAndLaunch();
    });

    expect(createApprovedSowMock).toHaveBeenCalledWith(
      expect.objectContaining({
        feature_contract: expect.objectContaining({ on_spend_cap: "pause" }),
        unpriced_ack: false,
      }),
    );
    const missionArg = createMissionMock.mock.calls[0][0];
    expect(missionArg.mission_type).toBe("PORT");
    expect(missionArg.source_code).toBeUndefined();
    expect(missionArg.metadata.workspace).toEqual({ workspace_id: "ws-only" });
    expect(missionArg.metadata.repo_import).toBeUndefined();
    expect(missionArg.metadata.continued_from.recovered_workspace_id).toBeUndefined();
    expect(indexRepoImportMock).not.toHaveBeenCalled();
  });

  it("reports indexing failure while still navigating to the launched mission", async () => {
    createMissionMock.mockResolvedValue({ mission_id: "mission-idx-err" });
    indexRepoImportMock.mockRejectedValueOnce(new Error("Qdrant unavailable"));

    const h = setup({ repoImportRef: { current: makeRepoReview() } });
    await h.mount();

    await act(async () => {
      await h.get().confirmAndLaunch();
    });

    expect(h.setError).toHaveBeenCalledWith(
      expect.stringContaining("repository indexing failed: Qdrant unavailable"),
    );
    expect(pushMock).toHaveBeenCalledWith("/missions/detail?id=mission-idx-err");

    indexRepoImportMock.mockRejectedValueOnce("non-error");
    await act(async () => {
      await h.get().confirmAndLaunch();
    });
    expect(h.setError).toHaveBeenCalledWith(
      expect.stringContaining("repository indexing failed: unknown error"),
    );
  });

  it("surfaces launch errors for Error and non-Error rejections and resets launching", async () => {
    createMissionMock.mockRejectedValueOnce(new Error("Gateway 503"));
    const h = setup();
    await h.mount();

    await act(async () => {
      await h.get().confirmAndLaunch();
    });
    expect(h.setError).toHaveBeenCalledWith("Gateway 503");
    expect(h.get().launching).toBe(false);
    expect(pushMock).not.toHaveBeenCalled();

    createMissionMock.mockRejectedValueOnce("boom");
    await act(async () => {
      await h.get().confirmAndLaunch();
    });
    expect(h.setError).toHaveBeenCalledWith("Mission launch failed.");
  });

  it("aborts post-await work cleanly if unmounted during file read, SOW approval, or mission creation", async () => {
    let resolveRead!: (v: string) => void;
    const h1 = setup({
      readFilesAsText: () =>
        new Promise((resolve) => {
          resolveRead = resolve;
        }),
    });
    await h1.mount();
    let p1!: Promise<void>;
    await act(async () => {
      p1 = h1.get().confirmAndLaunch();
    });
    await act(async () => {
      root.unmount();
    });
    resolveRead("late");
    await p1;
    expect(createMissionMock).not.toHaveBeenCalled();

    // Remount for SOW unmount check
    root = createRoot(container);
    let resolveSow!: (v: unknown) => void;
    createApprovedSowMock.mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveSow = resolve;
        }),
    );
    const h2 = setup({
      contract: makeContract({ rawContract: { title: "Async" } }),
    });
    await h2.mount();
    let p2!: Promise<void>;
    await act(async () => {
      p2 = h2.get().confirmAndLaunch();
    });
    await act(async () => {
      root.unmount();
    });
    resolveSow({ sow_id: "late-sow" });
    await p2;
    expect(createMissionMock).not.toHaveBeenCalled();

    // Remount for createMission unmount check
    root = createRoot(container);
    let resolveMission!: (v: unknown) => void;
    createMissionMock.mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveMission = resolve;
        }),
    );
    const h3 = setup();
    await h3.mount();
    let p3!: Promise<void>;
    await act(async () => {
      p3 = h3.get().confirmAndLaunch();
    });
    await act(async () => {
      root.unmount();
    });
    resolveMission({ mission_id: "late-mission" });
    await p3;
    expect(pushMock).not.toHaveBeenCalled();
  });
});
