// @vitest-environment node
import { EventEmitter } from "node:events";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";

import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const childProcessMock = vi.hoisted(() => ({
  spawn: vi.fn(),
  spawnSync: vi.fn(),
  execFileSync: vi.fn(),
}));

vi.mock("node:child_process", () => ({
  spawn: childProcessMock.spawn,
  spawnSync: childProcessMock.spawnSync,
  execFileSync: childProcessMock.execFileSync,
  default: childProcessMock,
}));

import * as outputFolders from "./_lib/output-folders";
import {
  clearAllPreviewSessionsForTest,
  getActivePreviewSessionForMission,
  getValidPreviewSession,
  inspectMissionPreviewTarget,
  MAX_ACTIVE_PREVIEW_SESSIONS,
  mimeTypeForPreviewAsset,
  PREVIEW_TTL_MS,
  reapExpiredPreviewSessions,
  resolvePreviewAssetPath,
  rewritePreviewHtml,
  startPreviewSession,
  stopPreviewSession,
} from "./_lib/preview-sessions";
import { POST as openOutputFolder } from "./open-output-folder/route";
import { POST as openVsCode } from "./open-vscode/route";
import {
  DELETE as deletePreview,
  GET as getPreview,
  POST as postPreview,
} from "./preview/route";

function createFakeChild() {
  const child = new EventEmitter() as EventEmitter & { unref: ReturnType<typeof vi.fn> };
  child.unref = vi.fn();
  return child;
}

describe("local output-folders, preview-sessions, and local routes", () => {
  const prevOutputRoot = process.env.MISSION_OUTPUT_ROOT;
  const prevBypass = process.env.MISSION_CONTROL_BYPASS_AUTH;
  const prevAdminKey = process.env.MISSION_CONTROL_ADMIN_KEY;
  const prevSessionSecret = process.env.MISSION_CONTROL_SESSION_SECRET;
  let tempRoot = "";
  const missionId = "mission-local-test-1";

  beforeEach(() => {
    clearAllPreviewSessionsForTest();
    tempRoot = mkdtempSync(path.join(os.tmpdir(), "tf-local-routes-"));
    process.env.MISSION_OUTPUT_ROOT = tempRoot;
    process.env.MISSION_CONTROL_BYPASS_AUTH = "true";
    childProcessMock.spawn.mockReset();
    childProcessMock.spawnSync.mockReset();
    childProcessMock.execFileSync.mockReset();
  });

  afterEach(() => {
    clearAllPreviewSessionsForTest();
    vi.useRealTimers();
    vi.restoreAllMocks();
    if (prevOutputRoot === undefined) delete process.env.MISSION_OUTPUT_ROOT;
    else process.env.MISSION_OUTPUT_ROOT = prevOutputRoot;
    if (prevBypass === undefined) delete process.env.MISSION_CONTROL_BYPASS_AUTH;
    else process.env.MISSION_CONTROL_BYPASS_AUTH = prevBypass;
    if (prevAdminKey === undefined) delete process.env.MISSION_CONTROL_ADMIN_KEY;
    else process.env.MISSION_CONTROL_ADMIN_KEY = prevAdminKey;
    if (prevSessionSecret === undefined) delete process.env.MISSION_CONTROL_SESSION_SECRET;
    else process.env.MISSION_CONTROL_SESSION_SECRET = prevSessionSecret;
    if (tempRoot) rmSync(tempRoot, { recursive: true, force: true });
  });

  describe("_lib/output-folders", () => {
    it("resolves mission output folders and enforces root containment", () => {
      expect(outputFolders.repoRoot()).toBe(path.resolve(process.cwd(), "..", ".."));
      expect(outputFolders.missionOutputRoot()).toBe(path.resolve(tempRoot));

      delete process.env.MISSION_OUTPUT_ROOT;
      expect(outputFolders.missionOutputRoot()).toBe(path.resolve(outputFolders.repoRoot(), "output"));
      process.env.MISSION_OUTPUT_ROOT = tempRoot;

      const folder = outputFolders.resolveMissionOutputFolder(` ${missionId} `);
      expect(folder).toEqual({
        missionId,
        outputRoot: path.resolve(tempRoot),
        targetPath: path.resolve(tempRoot, missionId),
      });

      expect(() => outputFolders.resolveMissionOutputFolder("../escape")).toThrow(
        outputFolders.OutputFolderValidationError,
      );
      expect(() => outputFolders.resolveMissionOutputFolder("mission-bad/path")).toThrow(
        outputFolders.OutputFolderValidationError,
      );
      expect(() => outputFolders.resolveMissionOutputFolder("")).toThrow(
        outputFolders.OutputFolderValidationError,
      );
    });

    it("validates real output directories, summarizes files, and checks VS Code availability", async () => {
      const targetDir = path.join(tempRoot, missionId);
      mkdirSync(path.join(targetDir, "nested"), { recursive: true });
      writeFileSync(path.join(targetDir, "a.txt"), "hello", "utf8");
      writeFileSync(path.join(targetDir, "nested", "b.js"), "export {};", "utf8");

      const folder = outputFolders.resolveMissionOutputFolder(missionId);
      expect(outputFolders.folderExists(folder.targetPath)).toBe(true);
      expect(outputFolders.resolveRealOutputDirectory(folder)).not.toBeNull();

      const missingFolder = outputFolders.resolveMissionOutputFolder("mission-missing-99");
      expect(outputFolders.resolveRealOutputDirectory(missingFolder)).toBeNull();

      const fileAsMission = path.join(tempRoot, "mission-is-file");
      writeFileSync(fileAsMission, "not a dir", "utf8");
      expect(
        outputFolders.resolveRealOutputDirectory(
          outputFolders.resolveMissionOutputFolder("mission-is-file"),
        ),
      ).toBeNull();

      const summary = await outputFolders.summarizeFolderFiles(targetDir, { maxFiles: 1 });
      expect(summary.fileCount).toBe(2);
      expect(summary.totalBytes).toBe(15);
      expect(summary.files).toHaveLength(1);
      expect(["a.txt", "nested/b.js"]).toContain(summary.files[0].path);

      childProcessMock.spawnSync.mockReturnValueOnce({ status: 0 });
      expect(outputFolders.canOpenVsCode()).toBe(process.platform === "win32");
      childProcessMock.spawnSync.mockReturnValueOnce({ status: 1 });
      expect(outputFolders.canOpenVsCode()).toBe(false);

      vi.spyOn(outputFolders, "canOpenLocalWindowsShell").mockReturnValue(true);
      // Direct check when platform is win32 vs mocked
      if (process.platform !== "win32") {
        expect(outputFolders.canOpenVsCode()).toBe(false);
      }
    });
  });

  describe("_lib/preview-sessions", () => {
    it("inspects missing, dist, root+src+package.json, standalone html, and non_ui targets", () => {
      expect(inspectMissionPreviewTarget("mission-missing").available).toBe(false);

      const mRoot = path.join(tempRoot, "mission-root-build");
      mkdirSync(path.join(mRoot, "src"), { recursive: true });
      writeFileSync(path.join(mRoot, "index.html"), "<html></html>", "utf8");
      writeFileSync(path.join(mRoot, "package.json"), "{}", "utf8");
      expect(inspectMissionPreviewTarget("mission-root-build")).toMatchObject({
        available: true,
        mode: "web",
        entryFile: "index.html",
        hasDistBuild: false,
        needsBuildHint: true,
      });

      const mHtml = path.join(tempRoot, "mission-alt-html");
      mkdirSync(mHtml, { recursive: true });
      writeFileSync(path.join(mHtml, "demo.htm"), "<html></html>", "utf8");
      expect(inspectMissionPreviewTarget("mission-alt-html")).toMatchObject({
        available: true,
        mode: "web",
        entryFile: "demo.htm",
        hasDistBuild: false,
        needsBuildHint: false,
      });

      const mNonUi = path.join(tempRoot, "mission-cli");
      mkdirSync(mNonUi, { recursive: true });
      writeFileSync(path.join(mNonUi, "main.py"), "print(1)\n", "utf8");
      expect(inspectMissionPreviewTarget("mission-cli")).toMatchObject({
        available: true,
        mode: "non_ui",
        entryFile: null,
      });
    });

    it("enforces session cap, mission revocation, TTL expiry, and token validation", () => {
      vi.useFakeTimers();
      vi.setSystemTime(new Date("2026-12-25T12:00:00.000Z"));

      expect(startPreviewSession("mission-no-folder")).toBeNull();

      const tokens: string[] = [];
      for (let i = 1; i <= MAX_ACTIVE_PREVIEW_SESSIONS + 1; i += 1) {
        const id = `mission-cap-${i}`;
        const dir = path.join(tempRoot, id);
        mkdirSync(dir, { recursive: true });
        writeFileSync(path.join(dir, "index.html"), "<html></html>", "utf8");
        vi.advanceTimersByTime(10);
        const session = startPreviewSession(id);
        expect(session).not.toBeNull();
        tokens.push(session!.token);
      }

      // Oldest session evicted.
      expect(getActivePreviewSessionForMission("mission-cap-1")).toBeNull();
      expect(getValidPreviewSession(tokens[0], "mission-cap-1")).toBeNull();
      expect(getValidPreviewSession("short", "mission-cap-2")).toBeNull();
      expect(getValidPreviewSession(tokens[1], "mission-wrong")).toBeNull();

      // Valid access refreshes TTL.
      vi.advanceTimersByTime(PREVIEW_TTL_MS - 1_000);
      expect(getValidPreviewSession(tokens[1], "mission-cap-2")).not.toBeNull();

      // Other sessions expire; refreshed session stays alive.
      vi.advanceTimersByTime(2_000);
      reapExpiredPreviewSessions();
      expect(getActivePreviewSessionForMission("mission-cap-3")).toBeNull();
      expect(getActivePreviewSessionForMission("mission-cap-2")).not.toBeNull();

      // Stop removes session and returns boolean.
      expect(stopPreviewSession("mission-cap-2")).toBe(true);
      expect(stopPreviewSession("mission-cap-2")).toBe(false);
    });

    it("validates asset containment, MIME types, and HTML rewriting", () => {
      const serveRoot = path.join(tempRoot, "preview-assets");
      mkdirSync(serveRoot, { recursive: true });
      writeFileSync(path.join(serveRoot, "index.html"), "<html>hi</html>", "utf8");

      expect(resolvePreviewAssetPath(serveRoot, ["a\0b"])).toMatchObject({ ok: false, status: 400 });
      expect(resolvePreviewAssetPath(serveRoot, ["a\\b"])).toMatchObject({ ok: false, status: 400 });
      expect(resolvePreviewAssetPath(serveRoot, [".."])).toMatchObject({ ok: false, status: 403 });
      expect(resolvePreviewAssetPath(serveRoot, [".secret"])).toMatchObject({ ok: false, status: 403 });
      expect(resolvePreviewAssetPath(serveRoot, ["missing.js"])).toMatchObject({ ok: false, status: 404 });
      expect(resolvePreviewAssetPath(serveRoot, ["", "."]).ok).toBe(true);

      expect(mimeTypeForPreviewAsset("app.wasm")).toBe("application/wasm");
      expect(mimeTypeForPreviewAsset("file.unknown")).toBe("application/octet-stream");

      const rewrittenWithHead = rewritePreviewHtml(
        '<head><script src="/a.js"></script><link href="//cdn.example/b.css"></head>',
        "/api/local/preview/tok/m/",
      );
      expect(rewrittenWithHead).toContain('src="/api/local/preview/tok/m/a.js"');
      expect(rewrittenWithHead).toContain('href="//cdn.example/b.css"');
      expect(rewrittenWithHead).toContain("thefactory-preview");

      const rewrittenNoHead = rewritePreviewHtml("<div>hi</div>", "/base");
      expect(rewrittenNoHead.startsWith("<script>")).toBe(true);
    });
  });

  describe("open-output-folder route", () => {
    function req(body: unknown, raw?: string): NextRequest {
      return new NextRequest("http://localhost/api/local/open-output-folder", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: raw ?? JSON.stringify(body),
      });
    }

    it("handles invalid JSON, non-Windows, invalid dir, spawn success, and spawn errors", async () => {
      expect((await openOutputFolder(req(null, "{bad"))).status).toBe(400);

      const targetDir = path.join(tempRoot, missionId);
      mkdirSync(targetDir, { recursive: true });

      vi.spyOn(outputFolders, "canOpenLocalWindowsShell").mockReturnValueOnce(false);
      expect((await openOutputFolder(req({ missionId }))).status).toBe(409);

      const fileTarget = path.join(tempRoot, "mission-file-only");
      writeFileSync(fileTarget, "not a dir", "utf8");
      vi.spyOn(outputFolders, "canOpenLocalWindowsShell").mockReturnValue(true);
      expect((await openOutputFolder(req({ missionId: "mission-file-only" }))).status).toBe(400);

      const fakeChild = createFakeChild();
      const errSpy = vi.spyOn(console, "error").mockImplementation(() => {});
      childProcessMock.spawn.mockReturnValueOnce(fakeChild);
      const okRes = await openOutputFolder(req({ missionId }));
      expect(okRes.status).toBe(200);
      await expect(okRes.json()).resolves.toMatchObject({ opened: true });
      expect(childProcessMock.spawn).toHaveBeenCalledWith(
        "explorer.exe",
        [expect.stringContaining(missionId)],
        expect.objectContaining({ detached: true, stdio: "ignore" }),
      );
      expect(fakeChild.unref).toHaveBeenCalledTimes(1);
      fakeChild.emit("error", new Error("ENOENT"));
      expect(errSpy).toHaveBeenCalled();

      childProcessMock.spawn.mockImplementationOnce(() => {
        throw new Error("spawn boom");
      });
      expect((await openOutputFolder(req({ missionId }))).status).toBe(500);

      vi.spyOn(outputFolders, "resolveMissionOutputFolder").mockImplementationOnce(() => {
        throw new Error("unexpected fs error");
      });
      expect((await openOutputFolder(req({ missionId }))).status).toBe(500);
    });
  });

  describe("open-vscode route", () => {
    function req(body: unknown): NextRequest {
      return new NextRequest("http://localhost/api/local/open-vscode", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
    }

    it("handles non-Windows, missing CLI, missing exe, unsafe path, direct/adjacent Code.exe, and spawn errors", async () => {
      const targetDir = path.join(tempRoot, missionId);
      mkdirSync(targetDir, { recursive: true });

      vi.spyOn(outputFolders, "canOpenLocalWindowsShell").mockReturnValueOnce(false);
      expect((await openVsCode(req({ missionId }))).status).toBe(409);

      vi.spyOn(outputFolders, "canOpenLocalWindowsShell").mockReturnValue(true);
      vi.spyOn(outputFolders, "canOpenVsCode").mockReturnValueOnce(false);
      expect((await openVsCode(req({ missionId }))).status).toBe(409);

      vi.spyOn(outputFolders, "canOpenVsCode").mockReturnValue(true);

      const fileTarget = path.join(tempRoot, "mission-file-vsc");
      writeFileSync(fileTarget, "not a dir", "utf8");
      expect((await openVsCode(req({ missionId: "mission-file-vsc" }))).status).toBe(400);

      vi.spyOn(outputFolders, "resolveRealOutputDirectory").mockReturnValueOnce(
        "C:\\safe\\dir&evil",
      );
      expect((await openVsCode(req({ missionId }))).status).toBe(400);

      // where.exe throws -> 409
      childProcessMock.execFileSync.mockImplementationOnce(() => {
        throw new Error("not found");
      });
      expect((await openVsCode(req({ missionId }))).status).toBe(409);

      // where.exe points to non-existent binary -> 409
      childProcessMock.execFileSync.mockReturnValueOnce("C:\\nonexistent\\code.cmd\r\n");
      expect((await openVsCode(req({ missionId }))).status).toBe(409);

      // Adjacent Code.exe resolved from bin/code.cmd shim -> 200
      const fakeVsCodeRoot = path.join(tempRoot, "vscode-app");
      mkdirSync(path.join(fakeVsCodeRoot, "bin"), { recursive: true });
      const shimPath = path.join(fakeVsCodeRoot, "bin", "code.cmd");
      const exePath = path.join(fakeVsCodeRoot, "Code.exe");
      writeFileSync(shimPath, "@echo off\n", "utf8");
      writeFileSync(exePath, "MZ", "utf8");

      const fakeChild = createFakeChild();
      const errSpy = vi.spyOn(console, "error").mockImplementation(() => {});
      childProcessMock.execFileSync.mockReturnValueOnce(`${shimPath}\r\n`);
      childProcessMock.spawn.mockReturnValueOnce(fakeChild);
      const okRes = await openVsCode(req({ missionId }));
      expect(okRes.status).toBe(200);
      expect(childProcessMock.spawn).toHaveBeenCalledWith(
        exePath,
        [expect.stringContaining(missionId)],
        expect.objectContaining({ detached: true, shell: false }),
      );
      expect(fakeChild.unref).toHaveBeenCalledTimes(1);
      fakeChild.emit("error", new Error("launch failed"));
      expect(errSpy).toHaveBeenCalled();

      // Direct .exe path + spawn throws -> 500
      childProcessMock.execFileSync.mockReturnValueOnce(`${exePath}\r\n`);
      childProcessMock.spawn.mockImplementationOnce(() => {
        throw new Error("cannot spawn");
      });
      expect((await openVsCode(req({ missionId }))).status).toBe(500);

      // Unexpected resolveMissionOutputFolder error -> 500
      vi.spyOn(outputFolders, "resolveMissionOutputFolder").mockImplementationOnce(() => {
        throw new Error("boom");
      });
      expect((await openVsCode(req({ missionId }))).status).toBe(500);
    });
  });

  describe("preview route error and auth branches", () => {
    it("guards auth, validates missionId/JSON, and maps errors cleanly", async () => {
      delete process.env.MISSION_CONTROL_BYPASS_AUTH;
      delete process.env.MISSION_CONTROL_ADMIN_KEY;
      delete process.env.MISSION_CONTROL_SESSION_SECRET;

      expect(
        (await getPreview(new NextRequest(`http://localhost/api/local/preview?missionId=${missionId}`)))
          .status,
      ).toBe(503);
      expect(
        (
          await postPreview(
            new NextRequest("http://localhost/api/local/preview", {
              method: "POST",
              body: JSON.stringify({ missionId }),
            }),
          )
        ).status,
      ).toBe(503);
      expect(
        (
          await deletePreview(
            new NextRequest(`http://localhost/api/local/preview?missionId=${missionId}`, {
              method: "DELETE",
            }),
          )
        ).status,
      ).toBe(503);

      process.env.MISSION_CONTROL_BYPASS_AUTH = "true";

      expect(
        (await getPreview(new NextRequest("http://localhost/api/local/preview"))).status,
      ).toBe(400);
      expect(
        (await getPreview(new NextRequest("http://localhost/api/local/preview?missionId=../bad")))
          .status,
      ).toBe(400);
      expect(
        (await deletePreview(new NextRequest("http://localhost/api/local/preview"))).status,
      ).toBe(400);
      expect(
        (
          await postPreview(
            new NextRequest("http://localhost/api/local/preview", {
              method: "POST",
              body: "{bad",
            }),
          )
        ).status,
      ).toBe(400);
      expect(
        (
          await postPreview(
            new NextRequest("http://localhost/api/local/preview", {
              method: "POST",
              body: JSON.stringify({ missionId: "" }),
            }),
          )
        ).status,
      ).toBe(400);
      expect(
        (
          await postPreview(
            new NextRequest("http://localhost/api/local/preview", {
              method: "POST",
              body: JSON.stringify({ missionId: "../escape" }),
            }),
          )
        ).status,
      ).toBe(400);
      expect(
        (
          await postPreview(
            new NextRequest("http://localhost/api/local/preview", {
              method: "POST",
              body: JSON.stringify({ missionId: "mission-absent" }),
            }),
          )
        ).status,
      ).toBe(404);

      const errSpy = vi.spyOn(console, "error").mockImplementation(() => {});
      vi.spyOn(outputFolders, "resolveMissionOutputFolder").mockImplementationOnce(() => {
        throw new Error("unexpected inspect");
      });
      expect(
        (await getPreview(new NextRequest(`http://localhost/api/local/preview?missionId=${missionId}`)))
          .status,
      ).toBe(500);

      vi.spyOn(outputFolders, "resolveMissionOutputFolder").mockImplementationOnce(() => {
        throw new Error("unexpected start");
      });
      expect(
        (
          await postPreview(
            new NextRequest("http://localhost/api/local/preview", {
              method: "POST",
              body: JSON.stringify({ missionId }),
            }),
          )
        ).status,
      ).toBe(500);
      expect(errSpy).toHaveBeenCalledTimes(2);
    });
  });
});
