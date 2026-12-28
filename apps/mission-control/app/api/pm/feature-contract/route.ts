import { NextResponse } from "next/server";

import { requireOperatorRequestSessionAsync } from "../../../lib/server/operator-session";
import { parseJsonObject, readTrimmedString } from "../../../lib/server/request-validation";
import {
  fetchUpstreamWithTimeout,
  isUpstreamTimeoutError,
  upstreamErrorResponse,
} from "../../../lib/server/upstream-fetch";
import { getMissionVaultContext, getVaultSecret } from "../../../lib/server/vault";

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
    const prompt = readTrimmedString(payload, "prompt") || readTrimmedString(payload, "request");
    if (prompt.length < 3) {
      return NextResponse.json(
        { detail: "prompt must be at least 3 characters." },
        { status: 400 },
      );
    }

    const operatorKey = await getVaultSecret("OPERATOR-API-KEY");
    const internalKey = process.env.INTERNAL_SERVICE_API_KEY ?? "";
    const activeKey = operatorKey || internalKey;
    if (!activeKey) {
      return NextResponse.json(
        {
          detail:
            "Internal service key is not configured. Set INTERNAL_SERVICE_API_KEY for the local Mission Control stack.",
        },
        { status: 400 },
      );
    }

    const vaultContext = await getMissionVaultContext();

    const modifiedPayload = {
      ...payload,
      prompt,
      vault: vaultContext,
    };

    const upstream = await fetchUpstreamWithTimeout(`${API_BASE_URL}/v1/pm/feature-contract`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "x-api-key": activeKey,
      },
      body: JSON.stringify(modifiedPayload),
      cache: "no-store",
      // Above the gateway's 220 s upstream timeout, below the browser's 240 s.
      timeoutMs: 230_000,
      signal: request.signal,
    });

    const text = await upstream.text();
    let parsed: unknown = {};
    try {
      parsed = text ? JSON.parse(text) : {};
    } catch {
      parsed = { detail: text || "Unexpected upstream response." };
    }

    if (!upstream.ok) {
      return NextResponse.json(parsed, { status: upstream.status });
    }
    return NextResponse.json(parsed);
  } catch (error) {
    if (isUpstreamTimeoutError(error)) {
      return NextResponse.json(
        {
          detail:
            "The PM Agent did not finish drafting the Statement of Work in time. Your message is kept; send it again to retry.",
        },
        { status: 504 },
      );
    }
    return upstreamErrorResponse(error, "PM feature-contract request failed.");
  }
}
