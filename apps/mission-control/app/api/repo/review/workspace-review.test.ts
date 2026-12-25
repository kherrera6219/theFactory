// @vitest-environment node
import { createHash } from "node:crypto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { MAX_ARCHIVE_UPLOAD_BYTES } from "../upload";
import { POST } from "./route";
import { handleFormDataWorkspaceReview, handleJsonWorkspaceReview } from "./workspace-review";
import { handleZipArchiveReview } from "./zip-review";

type ZipFixtureEntry = {
  name: string;
  content?: string | Buffer;
};

const ORIGINAL_BYPASS = process.env.MISSION_CONTROL_BYPASS_AUTH;
const ORIGINAL_INTERNAL_KEY = process.env.INTERNAL_SERVICE_API_KEY;
const ORIGINAL_ORCH_URL = process.env.ORCHESTRATOR_INTERNAL_BASE_URL;

function restoreEnv(key: string, value: string | undefined): void {
  if (value === undefined) delete process.env[key];
  else process.env[key] = value;
}

function jsonRequest(body: unknown, rawBody?: string): Request {
  return new Request("http://localhost/api/repo/review", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: rawBody ?? JSON.stringify(body),
  });
}

function createStoredZip(entries: ZipFixtureEntry[]): Buffer {
  const localParts: Buffer[] = [];
  const centralParts: Buffer[] = [];
  let offset = 0;
  for (const entry of entries) {
    const fileName = Buffer.from(entry.name, "utf-8");
    const data = Buffer.isBuffer(entry.content)
      ? entry.content
      : Buffer.from(entry.content ?? "", "utf-8");
    const crc = crc32(data);
    const localHeader = Buffer.alloc(30);
    localHeader.writeUInt32LE(0x04034b50, 0);
    localHeader.writeUInt16LE(20, 4);
    localHeader.writeUInt32LE(crc, 14);
    localHeader.writeUInt32LE(data.length, 18);
    localHeader.writeUInt32LE(data.length, 22);
    localHeader.writeUInt16LE(fileName.length, 26);
    localParts.push(localHeader, fileName, data);

    const centralHeader = Buffer.alloc(46);
    centralHeader.writeUInt32LE(0x02014b50, 0);
    centralHeader.writeUInt16LE(20, 4);
    centralHeader.writeUInt16LE(20, 6);
    centralHeader.writeUInt32LE(crc, 16);
    centralHeader.writeUInt32LE(data.length, 20);
    centralHeader.writeUInt32LE(data.length, 24);
    centralHeader.writeUInt16LE(fileName.length, 28);
    centralHeader.writeUInt32LE(entry.name.endsWith("/") ? 0x10 : 0, 38);
    centralHeader.writeUInt32LE(offset, 42);
    centralParts.push(centralHeader, fileName);
    offset += localHeader.length + fileName.length + data.length;
  }
  const centralDirectory = Buffer.concat(centralParts);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(entries.length, 8);
  end.writeUInt16LE(entries.length, 10);
  end.writeUInt32LE(centralDirectory.length, 12);
  end.writeUInt32LE(offset, 16);
  return Buffer.concat([...localParts, centralDirectory, end]);
}

function crc32(buffer: Buffer): number {
  let crc = 0xffffffff;
  for (const byte of buffer) {
    crc = (crc >>> 8) ^ CRC_TABLE[(crc ^ byte) & 0xff];
  }
  return (crc ^ 0xffffffff) >>> 0;
}

const CRC_TABLE = Array.from({ length: 256 }, (_, idx) => {
  let v = idx;
  for (let b = 0; b < 8; b += 1) v = v & 1 ? 0xedb88320 ^ (v >>> 1) : v >>> 1;
  return v >>> 0;
});

function makeZipFormData(
  entries: ZipFixtureEntry[],
  fields: Record<string, string>,
  fileName = "repo.zip",
  overrideSha?: string,
): { formData: FormData; archive: File; sha256: string } {
  const buf = createStoredZip(entries);
  const sha256 = createHash("sha256").update(buf).digest("hex");
  const archive = new File([new Uint8Array(buf)], fileName, { type: "application/zip" });
  const formData = new FormData();
  formData.set("archive", archive);
  if (overrideSha !== "OMIT") {
    formData.set("archive_sha256", overrideSha ?? sha256);
  }
  for (const [k, v] of Object.entries(fields)) {
    formData.set(k, v);
  }
  return { formData, archive, sha256 };
}

describe("workspace-review and zip-review handlers", () => {
  beforeEach(() => {
    process.env.MISSION_CONTROL_BYPASS_AUTH = "true";
    process.env.INTERNAL_SERVICE_API_KEY = "test-internal-key";
    process.env.ORCHESTRATOR_INTERNAL_BASE_URL = "http://orchestrator.local:8101";
  });

  afterEach(() => {
    restoreEnv("MISSION_CONTROL_BYPASS_AUTH", ORIGINAL_BYPASS);
    restoreEnv("INTERNAL_SERVICE_API_KEY", ORIGINAL_INTERNAL_KEY);
    restoreEnv("ORCHESTRATOR_INTERNAL_BASE_URL", ORIGINAL_ORCH_URL);
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("handles JSON workspace review validation and forwards PORT target_language", async () => {
    expect((await handleJsonWorkspaceReview(jsonRequest(null, "{bad json"))).status).toBe(400);
    expect((await handleJsonWorkspaceReview(jsonRequest({ workspace_id: "   " }))).status).toBe(400);
    expect(
      (
        await handleJsonWorkspaceReview(
          jsonRequest({
            workspace_id: "ws-1",
            selected_files: [{ path: "../bad.ts", overlay_action: "include" }],
          }),
        )
      ).status,
    ).toBe(400);

    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ review_fingerprint: "fp-1", mission_type: "port" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const res = await POST(
      jsonRequest({
        workspace_id: "ws/123",
        subdirectory: "/src",
        mission_type: "port",
        description: "Port Python CLI to Rust",
        fork_from_head: true,
        target_language: "rust",
        branch: "main",
        display_name: "demo-cli",
        selected_files: JSON.stringify([{ path: "src/app.py", overlay_action: "include" }]),
      }),
    );

    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ review_fingerprint: "fp-1", mission_type: "port" });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("http://orchestrator.local:8101/internal/workspaces/ws%2F123/review");
    expect(new Headers(init.headers).get("x-api-key")).toBe("test-internal-key");
    expect(JSON.parse(String(init.body))).toEqual({
      subdirectory: "/src",
      mission_type: "port",
      description: "Port Python CLI to Rust",
      fork_from_head: true,
      requested_target_language: "rust",
      target_language: "rust",
      selected_files: [
        {
          path: "src/app.py",
          overlay_action: "include",
          bytes: 0,
          estimated_lines: 1,
          language: "Python",
        },
      ],
      source_ref: "main",
      display_name: "demo-cli",
    });
  });

  it("supports array selected_files, handles missing API key, and forwards backend errors", async () => {
    delete process.env.INTERNAL_SERVICE_API_KEY;
    const noKeyRes = await handleJsonWorkspaceReview(jsonRequest({ workspace_id: "ws-1" }));
    expect(noKeyRes.status).toBe(503);
    await expect(noKeyRes.json()).resolves.toMatchObject({
      detail: expect.stringContaining("INTERNAL_SERVICE_API_KEY"),
    });

    process.env.INTERNAL_SERVICE_API_KEY = "test-internal-key";
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "Workspace not found" }), {
          status: 404,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(new Response("<html>502 Bad Gateway</html>", { status: 502 }))
      .mockRejectedValueOnce(new TypeError("fetch failed"));
    vi.stubGlobal("fetch", fetchMock);

    const err404 = await handleJsonWorkspaceReview(
      jsonRequest({
        workspace_id: "ws-missing",
        selected_files: [{ path: "app.py", overlay_action: "include" }],
        source_ref: "release/1",
      }),
    );
    expect(err404.status).toBe(404);
    expect(await err404.json()).toEqual({ detail: "Workspace not found" });

    const err502 = await handleJsonWorkspaceReview(jsonRequest({ workspace_id: "ws-bad" }));
    expect(err502.status).toBe(502);
    expect(await err502.json()).toEqual({ detail: "Orchestrator returned HTTP 502" });

    const errNet = await handleJsonWorkspaceReview(jsonRequest({ workspace_id: "ws-net" }));
    expect(errNet.status).toBe(502);
  });

  it("handles FormData workspace review through route POST and validates selected_files", async () => {
    const invalidForm = new FormData();
    invalidForm.set("workspace_id", "ws-form");
    invalidForm.set("selected_files", "not-json");
    expect((await handleFormDataWorkspaceReview(invalidForm, "ws-form")).status).toBe(400);

    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ ok: true, source: "workspace" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const formData = new FormData();
    formData.set("workspace_id", "ws-form");
    formData.set("subdirectory", "/pkg");
    formData.set("mission_type", "port");
    formData.set("target_language", "go");
    formData.set("description", "Port module to Go");
    formData.set("branch", "feature/port");
    formData.set("display_name", "pkg-go");
    formData.set(
      "selected_files",
      JSON.stringify([{ path: "pkg/mod.py", overlay_action: "reference" }]),
    );

    const req = {
      headers: new Headers(),
      formData: async () => formData,
    } as unknown as Request;
    const res = await POST(req);
    expect(res.status).toBe(200);
    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(JSON.parse(String(init.body))).toEqual({
      subdirectory: "/pkg",
      mission_type: "port",
      description: "Port module to Go",
      requested_target_language: "go",
      target_language: "go",
      selected_files: [
        {
          path: "pkg/mod.py",
          overlay_action: "reference",
          bytes: 0,
          estimated_lines: 1,
          language: "Python",
        },
      ],
      source_ref: "feature/port",
      display_name: "pkg-go",
    });

    const minimalForm = new FormData();
    minimalForm.set("workspace_id", "ws-min");
    expect((await handleFormDataWorkspaceReview(minimalForm, "ws-min")).status).toBe(200);
    const [, minInit] = fetchMock.mock.calls[1] as [string, RequestInit];
    expect(JSON.parse(String(minInit.body))).toMatchObject({
      subdirectory: "/",
      mission_type: "analyze",
      description: "",
    });
  });

  it("handles ZIP review validation errors, binary assets, SHA mismatch, and workspace metadata", async () => {
    const baseFields = {
      mission_type: "analyze",
      selected_files: JSON.stringify([{ path: "app.py", overlay_action: "include" }]),
    };

    const nonZipExt = makeZipFormData([{ name: "app.py", content: "x=1\n" }], baseFields, "repo.tar");
    expect(
      (await handleZipArchiveReview({ ...nonZipExt, workspaceIdField: "", baseCommitField: "" }))
        .status,
    ).toBe(400);

    const longSubdir = makeZipFormData(
      [{ name: "app.py", content: "x=1\n" }],
      { ...baseFields, subdirectory: "/" + "a".repeat(260) },
    );
    expect(
      (await handleZipArchiveReview({ ...longSubdir, workspaceIdField: "", baseCommitField: "" }))
        .status,
    ).toBe(400);

    const badRef = makeZipFormData(
      [{ name: "app.py", content: "x=1\n" }],
      { ...baseFields, source_ref: "main;rm -rf /" },
    );
    expect(
      (await handleZipArchiveReview({ ...badRef, workspaceIdField: "", baseCommitField: "" }))
        .status,
    ).toBe(400);

    const badMission = makeZipFormData(
      [{ name: "app.py", content: "x=1\n" }],
      { ...baseFields, mission_type: "unknown_type" },
    );
    expect(
      (await handleZipArchiveReview({ ...badMission, workspaceIdField: "", baseCommitField: "" }))
        .status,
    ).toBe(400);

    const badSelected = makeZipFormData(
      [{ name: "app.py", content: "x=1\n" }],
      { mission_type: "analyze", selected_files: "[]" },
    );
    expect(
      (await handleZipArchiveReview({ ...badSelected, workspaceIdField: "", baseCommitField: "" }))
        .status,
    ).toBe(400);

    const oversizeFile = {
      name: "huge.zip",
      size: MAX_ARCHIVE_UPLOAD_BYTES + 1,
      arrayBuffer: async () => new ArrayBuffer(0),
    } as File;
    const oversizeForm = new FormData();
    oversizeForm.set("mission_type", "analyze");
    oversizeForm.set("selected_files", baseFields.selected_files);
    expect(
      (
        await handleZipArchiveReview({
          formData: oversizeForm,
          archive: oversizeFile,
          workspaceIdField: "",
          baseCommitField: "",
        })
      ).status,
    ).toBe(413);

    const notZipBytes = new File([Buffer.from("plain text")], "repo.zip", {
      type: "application/zip",
    });
    const notZipForm = new FormData();
    notZipForm.set("mission_type", "analyze");
    notZipForm.set("selected_files", baseFields.selected_files);
    expect(
      (
        await handleZipArchiveReview({
          formData: notZipForm,
          archive: notZipBytes,
          workspaceIdField: "",
          baseCommitField: "",
        })
      ).status,
    ).toBe(400);

    const shaMismatch = makeZipFormData(
      [{ name: "app.py", content: "x=1\n" }],
      baseFields,
      "repo.zip",
      "f".repeat(64),
    );
    expect(
      (await handleZipArchiveReview({ ...shaMismatch, workspaceIdField: "", baseCommitField: "" }))
        .status,
    ).toBe(409);

    const missingFile = makeZipFormData([{ name: "other.py", content: "x=1\n" }], baseFields);
    expect(
      (await handleZipArchiveReview({ ...missingFile, workspaceIdField: "", baseCommitField: "" }))
        .status,
    ).toBe(400);

    const corruptZipBytes = Buffer.alloc(16);
    corruptZipBytes.writeUInt32LE(0x04034b50, 0);
    const corruptSha = createHash("sha256").update(corruptZipBytes).digest("hex");
    const corruptArchive = new File([corruptZipBytes], "corrupt.zip", { type: "application/zip" });
    const corruptForm = new FormData();
    corruptForm.set("mission_type", "analyze");
    corruptForm.set("archive_sha256", corruptSha);
    corruptForm.set("selected_files", baseFields.selected_files);
    expect(
      (
        await handleZipArchiveReview({
          formData: corruptForm,
          archive: corruptArchive,
          workspaceIdField: "",
          baseCommitField: "",
        })
      ).status,
    ).toBe(400);

    const withBinaryAndPort = makeZipFormData(
      [
        { name: "app.py", content: "print('hi')\n" },
        { name: "assets/logo.bin", content: Buffer.from([0, 1, 2, 3, 4]) },
      ],
      {
        mission_type: "port",
        target_language: "go",
        description: "Port app to Go",
        selected_files: JSON.stringify([
          { path: "app.py", overlay_action: "include" },
          { path: "assets/logo.bin", overlay_action: "reference" },
        ]),
      },
    );
    const okRes = await handleZipArchiveReview({
      ...withBinaryAndPort,
      workspaceIdField: "ws-zip-1",
      baseCommitField: "abc123",
    });
    expect(okRes.status).toBe(200);
    const okBody = (await okRes.json()) as {
      requested_target_language: string;
      repository: Record<string, unknown>;
      files: Array<{ path: string; text_available: boolean; sha: string | null }>;
    };
    expect(okBody.requested_target_language).toBe("go");
    expect(okBody.repository).toMatchObject({
      workspace_id: "ws-zip-1",
      base_commit: "abc123",
    });
    expect(okBody.files.find((f) => f.path === "assets/logo.bin")).toMatchObject({
      text_available: false,
      sha: null,
    });
  });

  it("handles invalid multipart formData on POST", async () => {
    const req = {
      headers: new Headers(),
      formData: async () => {
        throw new Error("bad multipart");
      },
    } as unknown as Request;
    const res = await POST(req);
    expect(res.status).toBe(400);
  });
});
