import { NextResponse } from "next/server";

import {
  attachOperatorSessionCookie,
  getMissionControlAdminKey,
  getOperatorSessionTtlSeconds,
  isOperatorSessionConfigured,
  isOperatorSessionBypassed,
  verifyOperatorAdminKey,
} from "../../../lib/server/operator-session";
import { parseJsonObject } from "../../../lib/server/request-validation";
import {
  deleteKey,
  getKey,
  incrWindowCounter,
  isSharedRedisConfigured,
} from "../../../lib/server/shared-state-store";
import { getConfiguredTotpSecret, isMfaRequired, verifyTotpCode } from "../../../lib/server/totp";

export const runtime = "nodejs";

const RATE_LIMIT_MAX_FAILURES = 10;
const RATE_LIMIT_WINDOW_MS = 5 * 60 * 1000;
const RATE_LIMIT_WINDOW_SEC = Math.ceil(RATE_LIMIT_WINDOW_MS / 1000);
const RATE_LIMIT_MAX_TRACKED_IPS = 10_000;

function sharedUnlockFailKey(ip: string): string {
  return `mc:unlock:fail:${ip}`;
}

const failedAttemptsByIp = new Map<string, number[]>();

function extractClientIp(request: Request): string {
  const forwardedFor = request.headers.get("x-forwarded-for");
  if (forwardedFor) {
    const first = forwardedFor.split(",")[0]?.trim();
    if (first) return first;
  }
  const realIp = request.headers.get("x-real-ip")?.trim();
  return realIp || "unknown";
}

function pruneWindow(timestamps: number[], nowMs: number): number[] {
  const cutoff = nowMs - RATE_LIMIT_WINDOW_MS;
  return timestamps.filter((ts) => ts > cutoff);
}

function pruneTrackedIps(nowMs: number): void {
  if (failedAttemptsByIp.size < RATE_LIMIT_MAX_TRACKED_IPS) {
    return;
  }
  for (const [ip, timestamps] of failedAttemptsByIp) {
    const active = pruneWindow(timestamps, nowMs);
    if (active.length === 0) {
      failedAttemptsByIp.delete(ip);
    } else if (active.length !== timestamps.length) {
      failedAttemptsByIp.set(ip, active);
    }
  }
  while (failedAttemptsByIp.size >= RATE_LIMIT_MAX_TRACKED_IPS) {
    const oldestKey = failedAttemptsByIp.keys().next().value;
    if (oldestKey === undefined) break;
    failedAttemptsByIp.delete(oldestKey);
  }
}

function getRetryAfterSeconds(ip: string, nowMs: number): number | null {
  const timestamps = failedAttemptsByIp.get(ip);
  if (!timestamps) {
    return null;
  }
  const active = pruneWindow(timestamps, nowMs);
  if (active.length === 0) {
    failedAttemptsByIp.delete(ip);
    return null;
  }
  if (active.length !== timestamps.length) {
    failedAttemptsByIp.set(ip, active);
  }
  if (active.length < RATE_LIMIT_MAX_FAILURES) {
    return null;
  }
  const oldestActive = active[0];
  const remainingMs = Math.max(1_000, oldestActive + RATE_LIMIT_WINDOW_MS - nowMs);
  return Math.ceil(remainingMs / 1_000);
}

function recordFailedAttempt(ip: string, nowMs: number): void {
  pruneTrackedIps(nowMs);
  const existing = failedAttemptsByIp.get(ip) ?? [];
  const active = pruneWindow(existing, nowMs);
  active.push(nowMs);
  failedAttemptsByIp.delete(ip);
  failedAttemptsByIp.set(ip, active);
}

function clearFailedAttempts(ip: string): void {
  failedAttemptsByIp.delete(ip);
}

function tooManyAttemptsResponse(retryAfterSec: number): NextResponse {
  return NextResponse.json(
    { detail: "Too many failed unlock attempts. Please wait and try again." },
    {
      status: 429,
      headers: { "Retry-After": String(retryAfterSec) },
    },
  );
}

async function recordFailureAndCheckSharedLimit(
  clientIp: string,
  nowMs: number,
  sharedEnabled: boolean,
): Promise<NextResponse | null> {
  recordFailedAttempt(clientIp, nowMs);
  if (!sharedEnabled) {
    return null;
  }
  const counter = await incrWindowCounter(
    sharedUnlockFailKey(clientIp),
    RATE_LIMIT_WINDOW_SEC,
    RATE_LIMIT_MAX_FAILURES,
  );
  return counter.limited ? tooManyAttemptsResponse(counter.retryAfterSec) : null;
}

export async function POST(request: Request) {
  // Dev bypass — auto-issue a session without requiring an admin key.
  if (isOperatorSessionBypassed()) {
    const response = NextResponse.json({
      authenticated: true,
      ttl_seconds: getOperatorSessionTtlSeconds(),
      bypass: true,
    });
    if (isOperatorSessionConfigured()) {
      attachOperatorSessionCookie(response);
    }
    return response;
  }

  if (!getMissionControlAdminKey()) {
    return NextResponse.json(
      {
        detail:
          "MISSION_CONTROL_ADMIN_KEY or VAULT_ADMIN_KEY must be configured before unlocking Mission Control.",
      },
      { status: 503 },
    );
  }

  const clientIp = extractClientIp(request);
  const nowMs = Date.now();
  const sharedEnabled = isSharedRedisConfigured();
  const retryAfter = getRetryAfterSeconds(clientIp, nowMs);
  if (retryAfter !== null) {
    return tooManyAttemptsResponse(retryAfter);
  }
  if (sharedEnabled) {
    const sharedCountRaw = await getKey(sharedUnlockFailKey(clientIp));
    const sharedCount = sharedCountRaw ? Number.parseInt(sharedCountRaw, 10) : 0;
    if (Number.isFinite(sharedCount) && sharedCount >= RATE_LIMIT_MAX_FAILURES) {
      return tooManyAttemptsResponse(RATE_LIMIT_WINDOW_SEC);
    }
  }

  const payload = await parseJsonObject(request);
  if (!payload) {
    return NextResponse.json({ detail: "Invalid JSON payload." }, { status: 400 });
  }

  const adminKey = typeof payload.admin_key === "string" ? payload.admin_key : undefined;
  if (!verifyOperatorAdminKey(adminKey)) {
    const limited = await recordFailureAndCheckSharedLimit(clientIp, nowMs, sharedEnabled);
    if (limited) return limited;
    return NextResponse.json({ detail: "Invalid operator admin key." }, { status: 401 });
  }

  if (isMfaRequired()) {
    const totpCode = typeof payload.totp_code === "string" ? payload.totp_code : "";
    if (!verifyTotpCode(getConfiguredTotpSecret(), totpCode, { timestampMs: nowMs })) {
      const limited = await recordFailureAndCheckSharedLimit(clientIp, nowMs, sharedEnabled);
      if (limited) return limited;
      return NextResponse.json(
        { detail: "Valid MFA verification code is required.", mfa_required: true },
        { status: 401 },
      );
    }
  }

  clearFailedAttempts(clientIp);
  if (sharedEnabled) {
    await deleteKey(sharedUnlockFailKey(clientIp));
  }
  const response = NextResponse.json({
    authenticated: true,
    ttl_seconds: getOperatorSessionTtlSeconds(),
  });
  attachOperatorSessionCookie(response);
  return response;
}
