import { spawn } from "node:child_process";

import { NextRequest, NextResponse } from "next/server";

import { requireOperatorRequestSessionAsync } from "../../../lib/server/operator-session";
import {
  canOpenLocalWindowsShell,
  folderExists,
  OutputFolderValidationError,
  resolveMissionOutputFolder,
  resolveRealOutputDirectory,
  type MissionOutputFolder,
} from "../_lib/output-folders";

export const runtime = "nodejs";
export async function POST(request: NextRequest) {
  const unauthorized = await requireOperatorRequestSessionAsync(request);
  if (unauthorized) {
    return unauthorized;
  }

  let missionId = "";
  try {
    const payload = (await request.json()) as { missionId?: unknown };
    missionId = String(payload.missionId ?? "").trim();
  } catch {
    return NextResponse.json({ error: "Invalid JSON body." }, { status: 400 });
  }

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
      {
        error: "Output folder has not been written yet.",
        path: targetPath,
      },
      { status: 404 },
    );
  }

  if (!canOpenLocalWindowsShell()) {
    return NextResponse.json(
      {
        error: "Opening folders is only supported from the local Windows UI process.",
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

  try {
    const child = spawn("explorer.exe", [realTargetPath], {
      detached: true,
      stdio: "ignore",
      windowsHide: false,
    });
    child.on("error", (err) => {
      console.error("Failed to open output folder:", err);
    });
    child.unref();
  } catch (error) {
    console.error("Failed to spawn explorer for output folder:", error);
    return NextResponse.json(
      {
        error: "Unable to open output folder.",
        path: targetPath,
      },
      { status: 500 },
    );
  }

  return NextResponse.json({ opened: true, path: realTargetPath });
}
