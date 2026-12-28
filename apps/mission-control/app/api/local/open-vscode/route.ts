import { execFileSync, spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

import { NextRequest, NextResponse } from "next/server";

import { requireOperatorRequestSessionAsync } from "../../../lib/server/operator-session";
import { parseJsonObject, readTrimmedString } from "../../../lib/server/request-validation";
import {
  canOpenLocalWindowsShell,
  canOpenVsCode,
  folderExists,
  OutputFolderValidationError,
  resolveMissionOutputFolder,
  resolveRealOutputDirectory,
  type MissionOutputFolder,
} from "../_lib/output-folders";

export const runtime = "nodejs";

function resolveVsCodeExe(): string | null {
  try {
    const raw = execFileSync("where.exe", ["code"], {
      encoding: "utf8",
      timeout: 2000,
      windowsHide: true,
    });
    for (const line of raw.split(/\r?\n/)) {
      const candidate = line.trim();
      if (!candidate) continue;
      if (candidate.toLowerCase().endsWith(".exe") && fs.existsSync(candidate)) {
        return candidate;
      }
      const adjacentExe = path.resolve(path.dirname(candidate), "..", "Code.exe");
      if (fs.existsSync(adjacentExe)) {
        return adjacentExe;
      }
    }
  } catch {
    return null;
  }
  return null;
}

export async function POST(request: NextRequest) {
  const unauthorized = await requireOperatorRequestSessionAsync(request);
  if (unauthorized) {
    return unauthorized;
  }

  const payload = await parseJsonObject(request);
  if (!payload) {
    return NextResponse.json({ error: "Invalid JSON body." }, { status: 400 });
  }
  const missionId = readTrimmedString(payload, "missionId");

  let folder: MissionOutputFolder;
  try {
    folder = resolveMissionOutputFolder(missionId);
  } catch (error) {
    if (error instanceof OutputFolderValidationError) {
      return NextResponse.json({ error: error.message }, { status: 400 });
    }
    console.error("Failed to resolve mission output folder:", error);
    return NextResponse.json({ error: "Unable to resolve output folder." }, { status: 500 });
  }
  const targetPath = folder.targetPath;

  if (!folderExists(targetPath)) {
    return NextResponse.json(
      { error: "Output folder has not been written yet.", path: targetPath },
      { status: 404 },
    );
  }

  if (!canOpenLocalWindowsShell()) {
    return NextResponse.json(
      {
        error: "Opening VS Code is only supported from the local Windows UI process.",
        path: targetPath,
      },
      { status: 409 },
    );
  }

  if (!canOpenVsCode()) {
    return NextResponse.json(
      {
        error: "VS Code CLI 'code' is not available on PATH.",
        path: targetPath,
      },
      { status: 409 },
    );
  }

  const realTargetPath = resolveRealOutputDirectory(folder);
  if (!realTargetPath) {
    return NextResponse.json(
      { error: "Output folder is not a valid directory.", path: targetPath },
      { status: 400 },
    );
  }

  if (/[\r\n\0"&|<>^%!$`()]/.test(realTargetPath)) {
    return NextResponse.json(
      { error: "Unsafe characters in target output folder path.", path: realTargetPath },
      { status: 400 },
    );
  }

  const codeExe = resolveVsCodeExe();
  if (!codeExe) {
    return NextResponse.json(
      {
        error: "VS Code executable 'Code.exe' could not be located.",
        path: realTargetPath,
      },
      { status: 409 },
    );
  }

  try {
    const child = spawn(/*turbopackIgnore: true*/ codeExe, [realTargetPath], {
      detached: true,
      stdio: "ignore",
      windowsHide: true,
      shell: false,
    });
    child.on("error", (err) => {
      console.error("Failed to open VS Code:", err);
    });
    child.unref();
  } catch (error) {
    console.error("Failed to spawn VS Code:", error);
    return NextResponse.json(
      {
        error: "Unable to open VS Code.",
        path: realTargetPath,
      },
      { status: 500 },
    );
  }

  return NextResponse.json({ opened: true, path: realTargetPath });
}
