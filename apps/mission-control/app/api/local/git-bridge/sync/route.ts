import { NextResponse } from "next/server";

import { requireOperatorRequestSessionAsync } from "../../../../lib/server/operator-session";
import { parseJsonObject, readTrimmedString } from "../../../../lib/server/request-validation";
import { upstreamErrorResponse } from "../../../../lib/server/upstream-fetch";
import {
  bindAndSyncHostRepo,
  findBoundRepoEntry,
  HostGitBridgeError,
} from "../_lib/host-git-bridge";

export const runtime = "nodejs";

export async function POST(request: Request) {
  const unauthorized = await requireOperatorRequestSessionAsync(request);
  if (unauthorized) {
    return unauthorized;
  }

  const body = await parseJsonObject(request);
  if (!body) {
    return NextResponse.json({ detail: "Invalid JSON payload." }, { status: 400 });
  }

  const bindingId = readTrimmedString(body, "binding_id") || undefined;
  const projectId = readTrimmedString(body, "project_id") || undefined;
  const entry = findBoundRepoEntry({ bindingId, projectId });
  if (!entry) {
    return NextResponse.json(
      { detail: "No bound local Git repository found for this project." },
      { status: 404 },
    );
  }

  try {
    const result = await bindAndSyncHostRepo({
      hostPath: entry.host_repo_realpath,
      projectId: entry.project_id,
      branch: readTrimmedString(body, "branch") || entry.default_branch,
      subdirectory: readTrimmedString(body, "subdirectory") || "/",
    });
    return NextResponse.json(result.data, { status: result.status });
  } catch (error) {
    if (error instanceof HostGitBridgeError) {
      return NextResponse.json({ detail: error.message }, { status: error.status });
    }
    return upstreamErrorResponse(error, "Unable to sync local Git mirror.");
  }
}
