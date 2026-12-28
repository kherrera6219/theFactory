import { NextResponse } from "next/server";

import { requireOperatorRequestSessionAsync } from "../../../lib/server/operator-session";
import { parseJsonObject, readTrimmedString } from "../../../lib/server/request-validation";
import {
  DEFAULT_UPSTREAM_TIMEOUT_MS,
  fetchUpstreamWithTimeout,
  upstreamErrorResponse,
} from "../../../lib/server/upstream-fetch";
import { getVaultSecret } from "../../../lib/server/vault";

export const runtime = "nodejs";

const API_BASE_URL =
  (process.env.MISSION_API_BASE_URL ?? process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8100").trim();

export async function POST(request: Request) {
  const unauthorized = await requireOperatorRequestSessionAsync(request);
  if (unauthorized) {
    return unauthorized;
  }
  try {
    const payload = await parseJsonObject(request);
    if (!payload) {
      return NextResponse.json({ detail: "Invalid JSON payload." }, { status: 400 });
    }
    const missionId = readTrimmedString(payload, "mission_id");
    const newState = readTrimmedString(payload, "new_state");
    const expectedState = readTrimmedString(payload, "expected_state");
    if (!missionId || !newState) {
      return NextResponse.json(
        { detail: "mission_id and new_state are required." },
        { status: 400 },
      );
    }

    const operatorKey = await getVaultSecret("OPERATOR-API-KEY");
    const internalKey = process.env.INTERNAL_SERVICE_API_KEY ?? "";
    const activeKey = operatorKey || internalKey;
    if (!activeKey) {
      return NextResponse.json(
        { detail: "Internal service key is not configured for mission state updates." },
        { status: 400 },
      );
    }

    let upstream: Response;
    try {
      upstream = await fetchUpstreamWithTimeout(
        `${API_BASE_URL}/v1/missions/${encodeURIComponent(missionId)}/state`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "x-api-key": activeKey,
          },
          body: JSON.stringify({
            new_state: newState,
            expected_state: expectedState || undefined,
          }),
          cache: "no-store",
          timeoutMs: DEFAULT_UPSTREAM_TIMEOUT_MS,
        },
      );
    } catch (error) {
      return upstreamErrorResponse(error, "Unable to reach mission state service.");
    }

    const text = await upstream.text();
    let parsed: unknown = {};
    try {
      parsed = text ? JSON.parse(text) : {};
    } catch {
      parsed = {
        detail:
          upstream.status >= 500
            ? "Unexpected upstream response."
            : text || "Unexpected upstream response.",
      };
    }

    if (!upstream.ok) {
      return NextResponse.json(parsed, { status: upstream.status });
    }
    return NextResponse.json(parsed);
  } catch {
    return NextResponse.json(
      { detail: "Mission state update failed." },
      { status: 500 },
    );
  }
}
