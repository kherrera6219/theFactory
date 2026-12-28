import { NextResponse } from "next/server";

import { sanitizeUserText } from "../../../lib/security";
import { requireOperatorRequestSessionAsync } from "../../../lib/server/operator-session";
import { parseJsonObject, readTrimmedString } from "../../../lib/server/request-validation";
import {
  DEFAULT_UPSTREAM_TIMEOUT_MS,
  fetchUpstreamWithTimeout,
  upstreamErrorResponse,
} from "../../../lib/server/upstream-fetch";
import {
  computeApprovalHmacDigest,
  getApprovalHmacSecret,
  getApprovalTtlSeconds,
  isApprovalHmacValid,
} from "../../../lib/server/review-approvals";

export const runtime = "nodejs";

const ORCHESTRATOR_INTERNAL_BASE_URL =
  process.env.ORCHESTRATOR_INTERNAL_BASE_URL?.trim() || "http://localhost:8101";
const INTERNAL_SERVICE_API_KEY = process.env.INTERNAL_SERVICE_API_KEY?.trim() || "";

function sanitizeText(value: string | undefined, maxLength: number): string {
  return sanitizeUserText(String(value ?? "")).slice(0, maxLength);
}

function deterministicApprovalId(scope: string, fingerprint: string): string {
  return `${scope}-approval-${fingerprint.slice(0, 24).toLowerCase()}`;
}

type StoredApprovalRecord = {
  approval_id?: string;
  scope?: string;
  fingerprint?: string;
  summary?: string;
  receipt_digest?: string;
  approved_at?: string;
  expires_at?: string | null;
  hmac_digest?: string | null;
  record_path?: string;
};

export async function GET(request: Request) {
  const unauthorized = await requireOperatorRequestSessionAsync(request);
  if (unauthorized) {
    return unauthorized;
  }

  const url = new URL(request.url);
  const scope = url.searchParams.get("scope")?.trim() ?? "";
  if (scope !== "builder" && scope !== "repo" && scope !== "delivery") {
    return NextResponse.json({ detail: "scope must be builder, repo, or delivery." }, { status: 400 });
  }
  const fingerprint = sanitizeText(url.searchParams.get("fingerprint") ?? undefined, 200);
  if (fingerprint.length < 12) {
    return NextResponse.json({ detail: "fingerprint must be at least 12 characters." }, { status: 400 });
  }
  if (!INTERNAL_SERVICE_API_KEY) {
    return NextResponse.json(
      { detail: "INTERNAL_SERVICE_API_KEY is required for review approval lookup." },
      { status: 503 },
    );
  }

  const approvalId = deterministicApprovalId(scope, fingerprint);
  try {
    const upstream = await fetchUpstreamWithTimeout(
      `${ORCHESTRATOR_INTERNAL_BASE_URL}/internal/review-approvals/${encodeURIComponent(approvalId)}`,
      {
        method: "GET",
        headers: {
          "Content-Type": "application/json",
          "x-api-key": INTERNAL_SERVICE_API_KEY,
        },
        cache: "no-store",
        timeoutMs: DEFAULT_UPSTREAM_TIMEOUT_MS,
      },
    );

    if (upstream.status === 404) {
      return NextResponse.json({ approved: false, receipt: null }, { status: 200 });
    }

    const text = await upstream.text();
    let parsed: StoredApprovalRecord | { detail?: string } = {};
    try {
      parsed = text ? (JSON.parse(text) as StoredApprovalRecord) : {};
    } catch {
      parsed = { detail: "Unexpected review approval lookup response." };
    }
    if (!upstream.ok) {
      return NextResponse.json(parsed, { status: upstream.status });
    }

    const record = parsed as StoredApprovalRecord;
    if (record.scope !== scope || record.fingerprint !== fingerprint) {
      return NextResponse.json({ approved: false, receipt: null }, { status: 200 });
    }
    if (record.expires_at) {
      const expiresAtMs = Date.parse(record.expires_at);
      if (Number.isFinite(expiresAtMs) && expiresAtMs <= Date.now()) {
        return NextResponse.json({ approved: false, receipt: null }, { status: 200 });
      }
    }
    if (
      getApprovalHmacSecret() &&
      (!record.summary ||
        !record.approved_at ||
        !record.hmac_digest ||
        !isApprovalHmacValid(record.hmac_digest, {
          scope,
          fingerprint,
          summary: record.summary,
          approvedAt: record.approved_at,
        }))
    ) {
      return NextResponse.json({ approved: false, receipt: null }, { status: 200 });
    }

    return NextResponse.json({ approved: true, receipt: record }, { status: 200 });
  } catch (error) {
    return upstreamErrorResponse(error, "Unable to read review approval record.");
  }
}

export async function POST(request: Request) {
  const unauthorized = await requireOperatorRequestSessionAsync(request);
  if (unauthorized) {
    return unauthorized;
  }
  const payload = await parseJsonObject(request);
  if (!payload) {
    return NextResponse.json({ detail: "Invalid JSON payload." }, { status: 400 });
  }

  const scope = payload.scope;
  if (scope !== "builder" && scope !== "repo" && scope !== "delivery") {
    return NextResponse.json({ detail: "scope must be builder, repo, or delivery." }, { status: 400 });
  }

  const fingerprint = sanitizeText(readTrimmedString(payload, "fingerprint"), 200);
  if (fingerprint.length < 12) {
    return NextResponse.json({ detail: "fingerprint must be at least 12 characters." }, { status: 400 });
  }

  const summary = sanitizeText(readTrimmedString(payload, "summary"), 400);
  if (summary.length < 3) {
    return NextResponse.json({ detail: "summary must be at least 3 characters." }, { status: 400 });
  }

  if (!INTERNAL_SERVICE_API_KEY) {
    return NextResponse.json(
      { detail: "INTERNAL_SERVICE_API_KEY is required for review approval persistence." },
      { status: 503 },
    );
  }
  if (!getApprovalHmacSecret()) {
    return NextResponse.json(
      { detail: "APPROVAL_HMAC_SECRET is required for review approval persistence." },
      { status: 503 },
    );
  }

  const approvedAt = new Date().toISOString();
  const hmacDigest = computeApprovalHmacDigest({
    scope,
    fingerprint,
    summary,
    approvedAt,
  });
  const safeMetadata =
    payload.metadata && typeof payload.metadata === "object" ? payload.metadata : {};

  try {
    const upstream = await fetchUpstreamWithTimeout(
      `${ORCHESTRATOR_INTERNAL_BASE_URL}/internal/review-approvals`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "x-api-key": INTERNAL_SERVICE_API_KEY,
        },
        body: JSON.stringify({
          scope,
          fingerprint,
          summary,
          approved_at: approvedAt,
          expires_at: new Date(Date.now() + getApprovalTtlSeconds() * 1000).toISOString(),
          hmac_digest: hmacDigest,
          metadata: safeMetadata,
        }),
        cache: "no-store",
        timeoutMs: DEFAULT_UPSTREAM_TIMEOUT_MS,
      },
    );

    const text = await upstream.text();
    let parsed: Record<string, unknown> = {};
    try {
      parsed = text ? (JSON.parse(text) as Record<string, unknown>) : {};
    } catch {
      parsed = {
        detail:
          upstream.status >= 500
            ? "Unexpected approval persistence response."
            : text || "Unexpected approval persistence response.",
      };
    }

    return NextResponse.json(parsed, { status: upstream.status });
  } catch (error) {
    return upstreamErrorResponse(error, "Unable to persist review approval record.");
  }
}
