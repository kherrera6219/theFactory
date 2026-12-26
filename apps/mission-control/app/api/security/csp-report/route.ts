import { NextResponse } from "next/server";

import { isPlainObject } from "../../../lib/server/request-validation";

export const runtime = "nodejs";

const ALLOWED_CONTENT_TYPES = new Set([
  "application/csp-report",
  "application/reports+json",
  "application/json",
]);

const MAX_BODY_BYTES = 16_384;
const MAX_REPORTS_PER_PAYLOAD = 20;
const MAX_URI_LENGTH = 512;

const RATE_LIMIT_MAX_REQUESTS = 60;
const RATE_LIMIT_WINDOW_MS = 60_000;
const RATE_LIMIT_MAX_TRACKED_IPS = 10_000;

const requestsByIp = new Map<string, number[]>();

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
  if (requestsByIp.size < RATE_LIMIT_MAX_TRACKED_IPS) {
    return;
  }
  for (const [ip, timestamps] of requestsByIp) {
    const active = pruneWindow(timestamps, nowMs);
    if (active.length === 0) {
      requestsByIp.delete(ip);
    } else if (active.length !== timestamps.length) {
      requestsByIp.set(ip, active);
    }
  }
  while (requestsByIp.size >= RATE_LIMIT_MAX_TRACKED_IPS) {
    const oldestKey = requestsByIp.keys().next().value;
    if (oldestKey === undefined) break;
    requestsByIp.delete(oldestKey);
  }
}

function checkAndRecordRateLimit(ip: string, nowMs: number): number | null {
  const existing = requestsByIp.get(ip) ?? [];
  const active = pruneWindow(existing, nowMs);
  if (active.length >= RATE_LIMIT_MAX_REQUESTS) {
    requestsByIp.set(ip, active);
    const oldestActive = active[0];
    const remainingMs = Math.max(1_000, oldestActive + RATE_LIMIT_WINDOW_MS - nowMs);
    return Math.ceil(remainingMs / 1_000);
  }
  pruneTrackedIps(nowMs);
  active.push(nowMs);
  requestsByIp.delete(ip);
  requestsByIp.set(ip, active);
  return null;
}

function parseMediaType(contentType: string | null): string {
  if (!contentType) {
    return "";
  }
  return contentType.split(";")[0]?.trim().toLowerCase() ?? "";
}

async function readBodyWithinLimit(request: Request, maxBytes: number): Promise<string | null> {
  const contentLengthHeader = request.headers.get("content-length");
  if (contentLengthHeader) {
    const declaredLength = Number.parseInt(contentLengthHeader, 10);
    if (Number.isFinite(declaredLength) && declaredLength > maxBytes) {
      return null;
    }
  }

  if (!request.body) {
    return "";
  }

  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let totalBytes = 0;

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      if (!value) continue;
      totalBytes += value.byteLength;
      if (totalBytes > maxBytes) {
        await reader.cancel().catch(() => undefined);
        return null;
      }
      chunks.push(value);
    }
  } finally {
    reader.releaseLock();
  }

  const combined = new Uint8Array(totalBytes);
  let offset = 0;
  for (const chunk of chunks) {
    combined.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return new TextDecoder("utf-8").decode(combined);
}

function sanitizeUri(value: unknown): string | undefined {
  if (typeof value !== "string") {
    return undefined;
  }
  const trimmed = value.trim();
  if (!trimmed) {
    return undefined;
  }
  if (trimmed.toLowerCase().startsWith("data:")) {
    return "data:";
  }
  const queryIndex = trimmed.indexOf("?");
  const hashIndex = trimmed.indexOf("#");
  let cutIndex = trimmed.length;
  if (queryIndex !== -1 && queryIndex < cutIndex) {
    cutIndex = queryIndex;
  }
  if (hashIndex !== -1 && hashIndex < cutIndex) {
    cutIndex = hashIndex;
  }
  return trimmed.slice(0, cutIndex).slice(0, MAX_URI_LENGTH);
}

function readOptionalString(obj: Record<string, unknown>, key: string): string | undefined {
  const value = obj[key];
  if (typeof value !== "string") {
    return undefined;
  }
  const trimmed = value.trim();
  return trimmed ? trimmed.slice(0, 256) : undefined;
}

function readOptionalNumber(obj: Record<string, unknown>, key: string): number | undefined {
  const value = obj[key];
  return typeof value === "number" && Number.isFinite(value) ? value : undefined;
}

interface NormalizedCspViolation {
  event: "csp_violation";
  format: "csp-report" | "reporting-api";
  document_uri?: string;
  blocked_uri?: string;
  source_file?: string;
  referrer?: string;
  violated_directive?: string;
  effective_directive?: string;
  disposition?: string;
  status_code?: number;
  line_number?: number;
  column_number?: number;
}

function compactObject(record: NormalizedCspViolation): Record<string, string | number> {
  const result: Record<string, string | number> = {};
  for (const [key, value] of Object.entries(record)) {
    if (value !== undefined) {
      result[key] = value;
    }
  }
  return result;
}

function normalizeLegacyReport(raw: Record<string, unknown>): NormalizedCspViolation {
  const inner = isPlainObject(raw["csp-report"]) ? raw["csp-report"] : raw;
  return {
    event: "csp_violation",
    format: "csp-report",
    document_uri: sanitizeUri(inner["document-uri"]),
    blocked_uri: sanitizeUri(inner["blocked-uri"]),
    source_file: sanitizeUri(inner["source-file"]),
    referrer: sanitizeUri(inner.referrer),
    violated_directive: readOptionalString(inner, "violated-directive"),
    effective_directive: readOptionalString(inner, "effective-directive"),
    disposition: readOptionalString(inner, "disposition"),
    status_code: readOptionalNumber(inner, "status-code"),
    line_number: readOptionalNumber(inner, "line-number"),
    column_number: readOptionalNumber(inner, "column-number"),
  };
}

function normalizeReportingApiEntries(entries: unknown[]): NormalizedCspViolation[] {
  const normalized: NormalizedCspViolation[] = [];
  for (const entry of entries.slice(0, MAX_REPORTS_PER_PAYLOAD)) {
    if (!isPlainObject(entry)) continue;
    const body = isPlainObject(entry.body) ? entry.body : entry;
    normalized.push({
      event: "csp_violation",
      format: "reporting-api",
      document_uri: sanitizeUri(body.documentURL ?? entry.url),
      blocked_uri: sanitizeUri(body.blockedURL),
      source_file: sanitizeUri(body.sourceFile),
      referrer: sanitizeUri(body.referrer),
      effective_directive: readOptionalString(body, "effectiveDirective"),
      disposition: readOptionalString(body, "disposition"),
      status_code: readOptionalNumber(body, "statusCode"),
      line_number: readOptionalNumber(body, "lineNumber"),
      column_number: readOptionalNumber(body, "columnNumber"),
    });
  }
  return normalized;
}

export async function POST(request: Request) {
  const clientIp = extractClientIp(request);
  const retryAfter = checkAndRecordRateLimit(clientIp, Date.now());
  if (retryAfter !== null) {
    return NextResponse.json(
      { detail: "Too many CSP reports." },
      { status: 429, headers: { "Retry-After": String(retryAfter) } },
    );
  }

  const mediaType = parseMediaType(request.headers.get("content-type"));
  if (!ALLOWED_CONTENT_TYPES.has(mediaType)) {
    return NextResponse.json({ detail: "Unsupported Content-Type." }, { status: 415 });
  }

  const rawBody = await readBodyWithinLimit(request, MAX_BODY_BYTES);
  if (rawBody === null) {
    return NextResponse.json({ detail: "CSP report payload too large." }, { status: 413 });
  }

  let parsed: unknown;
  try {
    parsed = JSON.parse(rawBody);
  } catch {
    return NextResponse.json({ detail: "Invalid JSON payload." }, { status: 400 });
  }

  const reports = Array.isArray(parsed)
    ? normalizeReportingApiEntries(parsed)
    : isPlainObject(parsed)
      ? [normalizeLegacyReport(parsed)]
      : null;

  if (!reports) {
    return NextResponse.json({ detail: "Invalid CSP report format." }, { status: 400 });
  }

  for (const report of reports) {
    console.warn(JSON.stringify(compactObject(report)));
  }

  return new NextResponse(null, { status: 204 });
}
