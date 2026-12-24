import { NextRequest, NextResponse } from "next/server";

import { requireOperatorRequestSession } from "../../../lib/server/operator-session";
import {
  getActivePreviewSessionForMission,
  inspectMissionPreviewTarget,
  startPreviewSession,
  stopPreviewSession,
} from "../_lib/preview-sessions";

export const runtime = "nodejs";

function serializeSession(session: NonNullable<ReturnType<typeof startPreviewSession>>) {
  return {
    sessionId: session.sessionId,
    missionId: session.missionId,
    mode: session.mode,
    entryUrl: session.entryUrl,
    entryFile: session.entryFile,
    hasDistBuild: session.hasDistBuild,
    needsBuildHint: session.needsBuildHint,
    expiresAt: session.expiresAt,
  };
}

export async function GET(request: NextRequest) {
  const unauthorized = requireOperatorRequestSession(request);
  if (unauthorized) return unauthorized;

  const missionId = (request.nextUrl.searchParams.get("missionId") ?? "").trim();
  if (!missionId) {
    return NextResponse.json({ error: "missionId is required." }, { status: 400 });
  }

  try {
    const target = inspectMissionPreviewTarget(missionId);
    const active = getActivePreviewSessionForMission(missionId);
    return NextResponse.json({
      available: target.available,
      mode: target.mode,
      entryFile: target.entryFile,
      hasDistBuild: target.hasDistBuild,
      needsBuildHint: target.needsBuildHint,
      active: active ? serializeSession(active) : null,
    });
  } catch (error) {
    return NextResponse.json(
      { error: error instanceof Error ? error.message : "Invalid mission id." },
      { status: 400 },
    );
  }
}

export async function POST(request: NextRequest) {
  const unauthorized = requireOperatorRequestSession(request);
  if (unauthorized) return unauthorized;

  let missionId = "";
  try {
    const body = (await request.json()) as { missionId?: unknown };
    missionId = String(body.missionId ?? "").trim();
  } catch {
    return NextResponse.json({ error: "Invalid JSON body." }, { status: 400 });
  }

  if (!missionId) {
    return NextResponse.json({ error: "missionId is required." }, { status: 400 });
  }

  try {
    const session = startPreviewSession(missionId);
    if (!session) {
      return NextResponse.json(
        { error: "Output folder has not been written yet." },
        { status: 404 },
      );
    }
    return NextResponse.json(serializeSession(session));
  } catch (error) {
    return NextResponse.json(
      { error: error instanceof Error ? error.message : "Unable to start preview." },
      { status: 400 },
    );
  }
}

export async function DELETE(request: NextRequest) {
  const unauthorized = requireOperatorRequestSession(request);
  if (unauthorized) return unauthorized;

  const missionId = (request.nextUrl.searchParams.get("missionId") ?? "").trim();
  if (!missionId) {
    return NextResponse.json({ error: "missionId is required." }, { status: 400 });
  }

  const stopped = stopPreviewSession(missionId);
  return NextResponse.json({ stopped });
}
