import { NextResponse } from "next/server";

import { requireOperatorRequestSessionAsync } from "../../../../lib/server/operator-session";
import { parseJsonObject, readTrimmedString } from "../../../../lib/server/request-validation";
import { upstreamErrorResponse } from "../../../../lib/server/upstream-fetch";
import {
  bindAndSyncHostRepo,
  HOST_FOLDERS_UNAVAILABLE_DETAIL,
  hostFoldersUnavailable,
  HostGitBridgeError,
} from "../_lib/host-git-bridge";

export const runtime = "nodejs";

/** Tells the UI whether this server can read the operator's folders at all. */
export async function GET(request: Request) {
  const unauthorized = await requireOperatorRequestSessionAsync(request);
  if (unauthorized) {
    return unauthorized;
  }
  const unavailable = hostFoldersUnavailable();
  return NextResponse.json({
    available: !unavailable,
    detail: unavailable ? HOST_FOLDERS_UNAVAILABLE_DETAIL : null,
  });
}

export async function POST(request: Request) {
  const unauthorized = await requireOperatorRequestSessionAsync(request);
  if (unauthorized) {
    return unauthorized;
  }

  const body = await parseJsonObject(request);
  if (!body) {
    return NextResponse.json({ detail: "Invalid JSON payload." }, { status: 400 });
  }

  const hostPath = readTrimmedString(body, "host_path") || readTrimmedString(body, "local_path");
  if (!hostPath) {
    return NextResponse.json({ detail: "host_path is required." }, { status: 400 });
  }

  try {
    const result = await bindAndSyncHostRepo({
      hostPath,
      projectId: readTrimmedString(body, "project_id") || undefined,
      displayName: readTrimmedString(body, "display_name") || undefined,
      branch: readTrimmedString(body, "branch") || readTrimmedString(body, "source_ref") || undefined,
      subdirectory: readTrimmedString(body, "subdirectory") || "/",
    });
    return NextResponse.json(result.data, { status: result.status });
  } catch (error) {
    if (error instanceof HostGitBridgeError) {
      return NextResponse.json({ detail: error.message }, { status: error.status });
    }
    return upstreamErrorResponse(error, "Unable to bind local Git repository.");
  }
}
