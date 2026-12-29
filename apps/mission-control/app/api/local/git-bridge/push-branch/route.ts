import { NextResponse } from "next/server";

import { requireOperatorRequestSessionAsync } from "../../../../lib/server/operator-session";
import { parseJsonObject, readTrimmedString } from "../../../../lib/server/request-validation";
import { upstreamErrorResponse } from "../../../../lib/server/upstream-fetch";
import {
  HostGitBridgeError,
  pushVerifiedBranchToHostRepo,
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

  const missionId = readTrimmedString(body, "mission_id");
  if (!missionId) {
    return NextResponse.json({ detail: "mission_id is required." }, { status: 400 });
  }

  try {
    const result = await pushVerifiedBranchToHostRepo({
      missionId,
      projectId: readTrimmedString(body, "project_id") || undefined,
      bindingId: readTrimmedString(body, "binding_id") || undefined,
      branchName: readTrimmedString(body, "branch_name") || undefined,
      forceUpdate: body.force_update === true,
    });
    return NextResponse.json(result.data, { status: result.status });
  } catch (error) {
    if (error instanceof HostGitBridgeError) {
      return NextResponse.json({ detail: error.message }, { status: error.status });
    }
    return upstreamErrorResponse(error, "Unable to push verified branch to local repository.");
  }
}
