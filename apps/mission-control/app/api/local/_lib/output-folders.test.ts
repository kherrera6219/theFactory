// @vitest-environment node
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, describe, expect, it } from "vitest";

import {
  assertHostCompatibleOutputPath,
  isPosixGuestPath,
  missionOutputRoot,
  OutputFolderValidationError,
  resolveMissionOutputFolder,
  resolveRealOutputDirectory,
} from "./output-folders";

const originalOutputRoot = process.env.MISSION_OUTPUT_ROOT;
const tempDirs: string[] = [];

afterEach(() => {
  if (originalOutputRoot === undefined) {
    delete process.env.MISSION_OUTPUT_ROOT;
  } else {
    process.env.MISSION_OUTPUT_ROOT = originalOutputRoot;
  }
  while (tempDirs.length > 0) {
    const dir = tempDirs.pop();
    if (dir && fs.existsSync(dir)) {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  }
});

describe("output-folders POSIX guest path guard (GAP-19)", () => {
  it("detects POSIX guest paths without flagging Windows drive or UNC paths", () => {
    expect(isPosixGuestPath("/var/lib/thefactory/output")).toBe(true);
    expect(isPosixGuestPath("/sandbox-workspace/mission-1")).toBe(true);
    expect(isPosixGuestPath("/tmp/mission-output")).toBe(true);
    expect(isPosixGuestPath("  /etc/passwd")).toBe(true);

    expect(isPosixGuestPath("C:\\Users\\dev\\output")).toBe(false);
    expect(isPosixGuestPath("C:/Users/dev/output")).toBe(false);
    expect(isPosixGuestPath("\\\\server\\share\\output")).toBe(false);
    expect(isPosixGuestPath("relative/output")).toBe(false);
  });

  it("rejects POSIX guest paths on win32 and allows them on non-win32", () => {
    for (const guestPath of ["/var/lib/sandbox", "/sandbox-workspace/m1", "/tmp/out"]) {
      expect(() => assertHostCompatibleOutputPath(guestPath, "win32")).toThrow(
        OutputFolderValidationError,
      );
      expect(assertHostCompatibleOutputPath(guestPath, "linux")).toBe(guestPath);
    }

    expect(assertHostCompatibleOutputPath("C:\\output\\mission-1", "win32")).toBe(
      "C:\\output\\mission-1",
    );
  });

  it("fails closed in missionOutputRoot and resolveMissionOutputFolder on win32 with POSIX paths", () => {
    process.env.MISSION_OUTPUT_ROOT = "/sandbox-workspace/outputs";
    expect(() => missionOutputRoot("win32")).toThrow(OutputFolderValidationError);
    expect(() => resolveMissionOutputFolder("mission-abc", { platform: "win32" })).toThrow(
      OutputFolderValidationError,
    );

    expect(() =>
      resolveMissionOutputFolder("/var/lib/thefactory/mission-abc", { platform: "win32" }),
    ).toThrow(OutputFolderValidationError);
  });

  it("returns null from resolveRealOutputDirectory for POSIX guest paths on win32", () => {
    expect(
      resolveRealOutputDirectory(
        {
          missionId: "mission-1",
          outputRoot: "/sandbox-workspace",
          targetPath: "/sandbox-workspace/mission-1",
        },
        { platform: "win32" },
      ),
    ).toBeNull();
  });

  it("rejects UNC, device, backslash-rooted, and drive-relative paths on win32", () => {
    for (const unsafePath of [
      "\\\\server\\share\\output",
      "\\\\?\\C:\\output",
      "\\\\.\\pipe\\thefactory",
      "//server/share/output",
      "//?/C:/output",
      "\\Windows\\System32",
      "C:relative\\path",
      "D:foo",
    ]) {
      expect(() => assertHostCompatibleOutputPath(unsafePath, "win32")).toThrow(
        OutputFolderValidationError,
      );
      expect(
        resolveRealOutputDirectory(
          {
            missionId: "mission-1",
            outputRoot: unsafePath,
            targetPath: `${unsafePath}\\mission-1`,
          },
          { platform: "win32" },
        ),
      ).toBeNull();
    }

    process.env.MISSION_OUTPUT_ROOT = "C:\\data\\outputs";
    const winResolved = resolveMissionOutputFolder("mission-win-1", { platform: "win32" });
    expect(winResolved.outputRoot).toBe("C:\\data\\outputs");
    expect(winResolved.targetPath).toBe("C:\\data\\outputs\\mission-win-1");

    process.env.MISSION_OUTPUT_ROOT = "/var/lib/thefactory/outputs";
    const posixResolved = resolveMissionOutputFolder("mission-lin-1", { platform: "linux" });
    expect(posixResolved.outputRoot).toBe("/var/lib/thefactory/outputs");
    expect(posixResolved.targetPath).toBe("/var/lib/thefactory/outputs/mission-lin-1");
  });

  it("caps MISSION_ID_PATTERN length and resolves a valid host output folder", () => {
    const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "tf-output-folders-"));
    tempDirs.push(tmpRoot);
    const missionDir = path.join(tmpRoot, "mission-valid-123");
    fs.mkdirSync(missionDir, { recursive: true });
    process.env.MISSION_OUTPUT_ROOT = tmpRoot;

    const resolved = resolveMissionOutputFolder("mission-valid-123", {
      platform: process.platform,
    });
    expect(resolved.missionId).toBe("mission-valid-123");
    expect(resolved.targetPath).toBe(path.resolve(tmpRoot, "mission-valid-123"));
    expect(resolveRealOutputDirectory(resolved, { platform: process.platform })).toBe(
      fs.realpathSync(missionDir),
    );

    // Reject pointing directly at outputRoot (relative === "").
    expect(
      resolveRealOutputDirectory(
        {
          missionId: "mission-root",
          outputRoot: tmpRoot,
          targetPath: tmpRoot,
        },
        { platform: process.platform },
      ),
    ).toBeNull();

    // Reject overly long mission IDs (> 128 chars).
    expect(() =>
      resolveMissionOutputFolder(`mission-${"a".repeat(121)}`, { platform: process.platform }),
    ).toThrow(OutputFolderValidationError);

    expect(() => resolveMissionOutputFolder("../escape", { platform: "linux" })).toThrow(
      OutputFolderValidationError,
    );
  });
});
