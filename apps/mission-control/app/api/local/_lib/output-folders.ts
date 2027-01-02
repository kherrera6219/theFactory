import { existsSync, realpathSync, statSync } from "node:fs";
import { readdir, stat } from "node:fs/promises";
import path from "node:path";
import { spawnSync } from "node:child_process";

export const MISSION_ID_PATTERN = /^mission-[a-zA-Z0-9-]{1,120}$/;
const DRIVE_RELATIVE_WIN32_RE = /^[A-Za-z]:(?![\\/])/;

function pathImpl(platform: NodeJS.Platform): typeof path.posix {
  return platform === "win32" ? path.win32 : path.posix;
}

function isContainedInRoot(root: string, target: string, p: typeof path.posix): boolean {
  const relative = p.relative(root, target);
  if (
    relative === "" ||
    relative === ".." ||
    relative.startsWith(`..${p.sep}`) ||
    p.isAbsolute(relative)
  ) {
    return false;
  }
  return true;
}

export class OutputFolderValidationError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "OutputFolderValidationError";
  }
}

export type OutputFolderFile = {
  path: string;
  sizeBytes: number;
};

export type MissionOutputFolder = {
  missionId: string;
  outputRoot: string;
  targetPath: string;
};

export function repoRoot(): string {
  return path.resolve(process.cwd(), "..", "..");
}

export function isPosixGuestPath(candidatePath: string): boolean {
  const trimmed = candidatePath.trim();
  return trimmed.startsWith("/") && !trimmed.startsWith("//");
}

export function assertHostCompatibleOutputPath(
  candidatePath: string,
  platform: NodeJS.Platform = process.platform,
): string {
  if (platform === "win32") {
    const trimmed = candidatePath.trim();
    if (isPosixGuestPath(trimmed)) {
      throw new OutputFolderValidationError(
        "POSIX guest path cannot be resolved or opened directly on Windows.",
      );
    }
    if (trimmed.startsWith("\\\\") || trimmed.startsWith("//")) {
      throw new OutputFolderValidationError(
        "UNC or Windows device paths are not allowed for mission output folders.",
      );
    }
    if (trimmed.startsWith("\\")) {
      throw new OutputFolderValidationError(
        "Root-relative backslash paths are not allowed on Windows.",
      );
    }
    if (DRIVE_RELATIVE_WIN32_RE.test(trimmed)) {
      throw new OutputFolderValidationError(
        "Drive-relative Windows paths are not allowed for mission output folders.",
      );
    }
  }
  return candidatePath;
}

/**
 * Host folder the orchestrator delivers mission output into. The desktop app
 * sets MISSION_OUTPUT_ROOT to the same %APPDATA% folder it bind-mounts into the
 * orchestrator; a source checkout falls back to <repo>/output. Deriving it from
 * cwd alone pointed the installed app at a folder inside its own install dir
 * that nothing writes to.
 */
export function missionOutputRoot(platform: NodeJS.Platform = process.platform): string {
  const p = pathImpl(platform);
  const configured = process.env.MISSION_OUTPUT_ROOT?.trim();
  if (configured) {
    assertHostCompatibleOutputPath(configured, platform);
    return p.resolve(configured);
  }
  return p.resolve(repoRoot(), "output");
}

export function resolveMissionOutputFolder(
  missionId: string,
  options?: { platform?: NodeJS.Platform },
): MissionOutputFolder {
  const platform = options?.platform ?? process.platform;
  const p = pathImpl(platform);
  const normalizedMissionId = missionId.trim();
  assertHostCompatibleOutputPath(normalizedMissionId, platform);
  if (!MISSION_ID_PATTERN.test(normalizedMissionId)) {
    throw new OutputFolderValidationError("Invalid mission id.");
  }

  const outputRoot = missionOutputRoot(platform);
  assertHostCompatibleOutputPath(outputRoot, platform);
  const targetPath = p.resolve(outputRoot, normalizedMissionId);
  if (!isContainedInRoot(outputRoot, targetPath, p)) {
    throw new OutputFolderValidationError("Output folder is outside the allowed root.");
  }

  return {
    missionId: normalizedMissionId,
    outputRoot,
    targetPath,
  };
}

/**
 * Resolves the canonical realpath of a mission output directory and confirms
 * it is a directory contained within the realpath'd output root.
 */
export function resolveRealOutputDirectory(
  folder: MissionOutputFolder,
  options?: { platform?: NodeJS.Platform },
): string | null {
  const platform = options?.platform ?? process.platform;
  const p = pathImpl(platform);
  try {
    assertHostCompatibleOutputPath(folder.outputRoot, platform);
    assertHostCompatibleOutputPath(folder.targetPath, platform);
  } catch {
    return null;
  }
  try {
    const realRoot = realpathSync(folder.outputRoot);
    const realTarget = realpathSync(folder.targetPath);
    if (!isContainedInRoot(realRoot, realTarget, p)) {
      return null;
    }
    if (!statSync(realTarget).isDirectory()) {
      return null;
    }
    return realTarget;
  } catch {
    return null;
  }
}

export function folderExists(targetPath: string): boolean {
  return existsSync(targetPath);
}

export function canOpenLocalWindowsShell(): boolean {
  return process.platform === "win32";
}

export function canOpenVsCode(): boolean {
  if (!canOpenLocalWindowsShell()) {
    return false;
  }
  const result = spawnSync("where.exe", ["code"], {
    stdio: "ignore",
    windowsHide: true,
  });
  return result.status === 0;
}

const MAX_FOLDER_WALK_DEPTH = 16;

export async function summarizeFolderFiles(
  targetPath: string,
  params?: { maxFiles?: number; maxDepth?: number },
): Promise<{ fileCount: number; totalBytes: number; files: OutputFolderFile[] }> {
  const maxFiles = params?.maxFiles ?? 50;
  const maxDepth = params?.maxDepth ?? MAX_FOLDER_WALK_DEPTH;
  const files: OutputFolderFile[] = [];
  let fileCount = 0;
  let totalBytes = 0;

  async function walk(currentPath: string, depth: number) {
    if (depth > maxDepth) {
      return;
    }
    const entries = await readdir(currentPath, { withFileTypes: true });
    for (const entry of entries) {
      const entryPath = path.join(currentPath, entry.name);
      if (entry.isDirectory()) {
        if (depth < maxDepth) {
          await walk(entryPath, depth + 1);
        }
        continue;
      }
      if (!entry.isFile()) {
        continue;
      }
      const entryStat = await stat(entryPath);
      fileCount += 1;
      totalBytes += entryStat.size;
      if (files.length < maxFiles) {
        files.push({
          path: path.relative(targetPath, entryPath).replaceAll(path.sep, "/"),
          sizeBytes: entryStat.size,
        });
      }
    }
  }

  await walk(targetPath, 0);
  return { fileCount, totalBytes, files };
}
