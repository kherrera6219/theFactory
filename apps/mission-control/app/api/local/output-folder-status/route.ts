import { NextRequest, NextResponse } from "next/server";

import { requireOperatorRequestSessionAsync } from "../../../lib/server/operator-session";
import {
  canOpenLocalWindowsShell,
  canOpenVsCode,
  folderExists,
  OutputFolderValidationError,
  resolveMissionOutputFolder,
  summarizeFolderFiles,
} from "../_lib/output-folders";

export const runtime = "nodejs";

export async function GET(request: NextRequest) {
  const unauthorized = await requireOperatorRequestSessionAsync(request);
  if (unauthorized) {
    return unauthorized;
  }

  const missionId = request.nextUrl.searchParams.get("missionId") ?? "";
  try {
    const folder = resolveMissionOutputFolder(missionId);
    const exists = folderExists(folder.targetPath);
    const summary = exists
      ? await summarizeFolderFiles(folder.targetPath)
      : { fileCount: 0, totalBytes: 0, files: [] };

    return NextResponse.json({
      missionId: folder.missionId,
      path: folder.targetPath,
      exists,
      fileCount: summary.fileCount,
      totalBytes: summary.totalBytes,
      files: summary.files,
      canOpenFolder: exists && canOpenLocalWindowsShell(),
      canOpenVsCode: exists && canOpenVsCode(),
    });
  } catch (error) {
    if (error instanceof OutputFolderValidationError) {
      return NextResponse.json({ error: error.message }, { status: 400 });
    }
    console.error("Failed to read output folder status:", error);
    return NextResponse.json({ error: "Unable to read output folder status." }, { status: 500 });
  }
}
