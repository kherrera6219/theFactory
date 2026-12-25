import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const importRepoZipMock = vi.fn();
const createRepoZipReviewMock = vi.fn();
const importRepoSourceMock = vi.fn();
const createWorkspaceReviewMock = vi.fn();

vi.mock("../../../lib/api-client", () => ({
  importRepoZip: (...args: unknown[]) => importRepoZipMock(...args),
  createRepoZipReview: (...args: unknown[]) => createRepoZipReviewMock(...args),
  importRepoSource: (...args: unknown[]) => importRepoSourceMock(...args),
  createWorkspaceReview: (...args: unknown[]) => createWorkspaceReviewMock(...args),
}));

import type { ChatMessage } from "../chat-types";
import { useChatRepoAttachments } from "./useChatRepoAttachments";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function makeSizedFile(name: string, size: number, type = "text/plain"): File {
  const file = new File(["x"], name, { type });
  Object.defineProperty(file, "size", { value: size });
  return file;
}

describe("useChatRepoAttachments", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    importRepoZipMock.mockReset();
    createRepoZipReviewMock.mockReset();
    importRepoSourceMock.mockReset();
    createWorkspaceReviewMock.mockReset();
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
    vi.restoreAllMocks();
  });

  function setup() {
    let latest!: ReturnType<typeof useChatRepoAttachments>;
    const setError = vi.fn();
    let messages: ChatMessage[] = [];
    const setMessages = vi.fn((update: React.SetStateAction<ChatMessage[]>) => {
      messages = typeof update === "function" ? update(messages) : update;
    });

    function Harness() {
      latest = useChatRepoAttachments({ setError, setMessages });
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
      setMessages,
      getMessages: () => messages,
    };
  }

  it("imports a project ZIP, attaches workspace metadata, and appends PM message", async () => {
    importRepoZipMock.mockResolvedValue({
      repository: {
        display_name: "demo-app",
        source_ref: "main",
        archive_sha256: "sha-zip",
        workspace_id: "ws-zip",
        base_commit: "c0ffee",
      },
      stats: { selected_subdirectory: "src" },
      files: [
        { path: "src/index.ts", language: "typescript", bytes: 42, estimated_lines: 2 },
      ],
    });
    createRepoZipReviewMock.mockResolvedValue({
      repository: { display_name: "demo-app", workspace_id: "ws-zip" },
      source_stats: { bundled_files: 1 },
      source_code: "export const zip = true;",
      files: [],
    });

    const h = setup();
    await h.mount();

    const zip = new File(["PK"], "demo-app.zip", { type: "application/zip" });
    await act(async () => {
      await h.get().importAttachedZip(zip);
    });

    const reviewFormData = createRepoZipReviewMock.mock.calls[0][0] as FormData;
    expect(reviewFormData.get("workspace_id")).toBe("ws-zip");
    expect(reviewFormData.get("base_commit")).toBe("c0ffee");
    expect(reviewFormData.get("subdirectory")).toBe("src");
    expect(h.get().repoImport?.repository.display_name).toBe("demo-app");
    expect(h.get().repoImportRef.current?.source_code).toBe("export const zip = true;");
    expect(h.get().preferredOfficialType).toBe("IMPORT_MODERNIZE");
    expect(h.get().repoImporting).toBe(false);
    expect(h.getMessages()[0].text).toContain("Imported demo-app: 1 files ready");
  });

  it("preserves existing preferredOfficialType and omits optional ZIP fields when absent", async () => {
    importRepoZipMock.mockResolvedValue({
      repository: {
        display_name: "plain",
        source_ref: "main",
        archive_sha256: "sha-plain",
      },
      stats: { selected_subdirectory: "" },
      files: [
        { path: "main.py", language: "python", bytes: 10, estimated_lines: 1 },
      ],
    });
    createRepoZipReviewMock.mockResolvedValue({
      repository: { display_name: "plain" },
      source_stats: { bundled_files: 1 },
      source_code: "print(1)",
      files: [],
    });

    const h = setup();
    await h.mount();
    await act(async () => {
      h.get().setPreferredOfficialType("PORT");
    });
    await act(async () => {
      await h.get().importAttachedZip(new File(["PK"], "plain.zip", { type: "application/zip" }));
    });

    const reviewFormData = createRepoZipReviewMock.mock.calls[0][0] as FormData;
    expect(reviewFormData.get("workspace_id")).toBeNull();
    expect(reviewFormData.get("base_commit")).toBeNull();
    expect(reviewFormData.get("subdirectory")).toBe("/");
    expect(h.get().preferredOfficialType).toBe("PORT");
  });

  it("handles empty ZIP and import errors cleanly", async () => {
    importRepoZipMock.mockResolvedValueOnce({
      repository: { display_name: "empty", source_ref: "main", archive_sha256: "s" },
      stats: { selected_subdirectory: "/" },
      files: [],
    });

    const h = setup();
    await h.mount();
    await act(async () => {
      await h.get().importAttachedZip(new File(["PK"], "empty.zip", { type: "application/zip" }));
    });
    expect(h.setError).toHaveBeenCalledWith(
      "The ZIP did not contain any reviewable source files.",
    );
    expect(h.get().repoImport).toBeNull();
    expect(h.get().repoImporting).toBe(false);

    importRepoZipMock.mockRejectedValueOnce("raw-failure");
    await act(async () => {
      await h.get().importAttachedZip(new File(["PK"], "bad.zip", { type: "application/zip" }));
    });
    expect(h.setError).toHaveBeenCalledWith("Unable to import project ZIP.");
  });

  it("imports repo source from localPath/gitUrl and handles missing workspace_id and errors", async () => {
    importRepoSourceMock.mockResolvedValueOnce({
      repository: {
        display_name: "git-repo",
        source_ref: "main",
        workspace_id: "ws-git",
      },
      stats: { selected_subdirectory: "" },
      files: [{ path: "app.go" }],
    });
    createWorkspaceReviewMock.mockResolvedValueOnce({
      repository: { display_name: "git-repo", workspace_id: "ws-git" },
      source_stats: { bundled_files: 1 },
      source_code: "package main",
      files: [],
    });

    const h = setup();
    await h.mount();
    await act(async () => {
      await h.get().importAttachedSource({ gitUrl: "https://example.com/repo.git" });
    });

    expect(createWorkspaceReviewMock).toHaveBeenCalledWith(
      expect.objectContaining({
        workspaceId: "ws-git",
        subdirectory: "/",
        selectedFiles: [{ path: "app.go", overlay_action: "include" }],
      }),
    );
    expect(h.getMessages()[0].text).toContain("Imported git-repo into workspace ws-git");
    expect(h.get().preferredOfficialType).toBe("IMPORT_MODERNIZE");

    // Empty files -> selectedFiles undefined
    importRepoSourceMock.mockResolvedValueOnce({
      repository: {
        display_name: "empty-git",
        source_ref: "main",
        workspace_id: "ws-git-2",
      },
      stats: { selected_subdirectory: "pkg" },
      files: [],
    });
    createWorkspaceReviewMock.mockResolvedValueOnce({
      repository: { display_name: "empty-git", workspace_id: "ws-git-2" },
      source_stats: { bundled_files: 0 },
      source_code: "",
      files: [],
    });
    await act(async () => {
      await h.get().importAttachedSource({ localPath: "/repo" });
    });
    expect(createWorkspaceReviewMock).toHaveBeenLastCalledWith(
      expect.objectContaining({ selectedFiles: undefined, subdirectory: "pkg" }),
    );

    // Missing workspace_id
    importRepoSourceMock.mockResolvedValueOnce({
      repository: { display_name: "bad", source_ref: "main" },
      stats: {},
      files: [],
    });
    await act(async () => {
      await h.get().importAttachedSource({ localPath: "/bad" });
    });
    expect(h.setError).toHaveBeenCalledWith(
      "Orchestrator did not return a Git workspace identifier.",
    );

    // Non-Error rejection
    importRepoSourceMock.mockRejectedValueOnce("offline");
    await act(async () => {
      await h.get().importAttachedSource({ localPath: "/offline" });
    });
    expect(h.setError).toHaveBeenCalledWith("Unable to import repository source.");
  });

  it("validates file size limits, routes ZIPs to importAttachedZip, and clears attachments", async () => {
    importRepoZipMock.mockResolvedValue({
      repository: { display_name: "bundle", source_ref: "main", archive_sha256: "s" },
      stats: { selected_subdirectory: "/" },
      files: [{ path: "a.ts", language: "typescript", bytes: 1, estimated_lines: 1 }],
    });
    createRepoZipReviewMock.mockResolvedValue({
      repository: { display_name: "bundle" },
      source_stats: { bundled_files: 1 },
      source_code: "export const a = 1;",
      files: [],
    });

    const h = setup();
    await h.mount();

    // Empty input does nothing
    await act(async () => {
      h.get().addFiles([]);
    });
    expect(h.get().files).toHaveLength(0);

    // Add valid files, oversized single file (> 5MB), and file exceeding 20MB total
    const validFiles = [
      makeSizedFile("f1.ts", 5 * 1024 * 1024),
      makeSizedFile("f2.ts", 5 * 1024 * 1024),
      makeSizedFile("f3.ts", 5 * 1024 * 1024),
      makeSizedFile("f4.ts", 5 * 1024 * 1024),
      makeSizedFile("over-total.ts", 1024),
      makeSizedFile("too-big.ts", 5 * 1024 * 1024 + 1),
    ];
    const zip = new File(["PK"], "bundle.zip", { type: "application/zip" });

    await act(async () => {
      h.get().addFiles([...validFiles, zip]);
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(h.get().files).toHaveLength(4);
    expect(h.setError).toHaveBeenCalledWith(
      expect.stringContaining("too-big.ts (> 5 MB)"),
    );
    expect(h.setError).toHaveBeenCalledWith(
      expect.stringContaining("over-total.ts (20 MB total limit)"),
    );
    expect(importRepoZipMock).toHaveBeenCalledTimes(1);

    await act(async () => {
      h.get().clearAttachments();
    });
    expect(h.get().files).toHaveLength(0);
    expect(h.get().repoImport).toBeNull();
    expect(h.get().repoImportRef.current).toBeNull();
    expect(h.get().preferredOfficialType).toBeNull();
  });

  it("reads text, binary, oversized, zip-only, and unreadable files cleanly", async () => {
    const h = setup();
    await h.mount();

    expect(await h.get().readFilesAsText([])).toBe("");

    const zip = new File(["PK"], "only.zip", { type: "application/zip" });
    expect(await h.get().readFilesAsText([zip])).toBe("");
    h.get().repoImportRef.current = {
      source_code: "from-zip-ref",
    } as never;
    expect(await h.get().readFilesAsText([zip])).toBe("from-zip-ref");

    const textFile = new File(["hello"], "hello.ts", { type: "text/plain" });
    const binFile = new File(["img"], "icon.png", { type: "image/png" });
    const hugeFile = makeSizedFile("huge.log", 5 * 1024 * 1024 + 10);

    const combined = await h.get().readFilesAsText([textFile, binFile, hugeFile]);
    expect(combined).toContain("// --- hello.ts ---\nhello");
    expect(combined).toContain("// --- icon.png (binary) ---\ndata:");
    expect(combined).toContain("// --- huge.log --- (skipped: exceeds 5 MB attachment cap)");

    // Simulate FileReader errors for both text and binary
    const OrigFileReader = globalThis.FileReader;
    class FailingFileReader {
      onload: (() => void) | null = null;
      onerror: (() => void) | null = null;
      result: string | null = null;
      readAsText() {
        queueMicrotask(() => this.onerror?.());
      }
      readAsDataURL() {
        queueMicrotask(() => this.onerror?.());
      }
    }
    (globalThis as { FileReader?: unknown }).FileReader = FailingFileReader;
    try {
      const errOut = await h.get().readFilesAsText([textFile, binFile]);
      expect(errOut).toContain("// --- hello.ts --- (unreadable)");
      expect(errOut).toContain("// --- icon.png --- (unreadable)");
    } finally {
      (globalThis as { FileReader?: unknown }).FileReader = OrigFileReader;
    }
  });

  it("skips state updates if unmounted while ZIP or source import is in flight", async () => {
    let resolveZip!: (v: unknown) => void;
    importRepoZipMock.mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveZip = resolve;
        }),
    );
    const h1 = setup();
    await h1.mount();
    let p1!: Promise<void>;
    await act(async () => {
      p1 = h1.get().importAttachedZip(new File(["PK"], "u.zip", { type: "application/zip" }));
    });
    await act(async () => {
      root.unmount();
    });
    resolveZip({ repository: {}, stats: {}, files: [] });
    await p1;
    expect(createRepoZipReviewMock).not.toHaveBeenCalled();

    root = createRoot(container);
    let resolveSrc!: (v: unknown) => void;
    importRepoSourceMock.mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveSrc = resolve;
        }),
    );
    const h2 = setup();
    await h2.mount();
    let p2!: Promise<void>;
    await act(async () => {
      p2 = h2.get().importAttachedSource({ localPath: "/late" });
    });
    await act(async () => {
      root.unmount();
    });
    resolveSrc({ repository: {}, stats: {}, files: [] });
    await p2;
    expect(createWorkspaceReviewMock).not.toHaveBeenCalled();
  });
});
