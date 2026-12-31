import { createHash, createHmac, randomUUID, timingSafeEqual } from "node:crypto";

import { NextResponse } from "next/server";

import {
  getKey,
  isSharedRedisConfigured,
  setExKey,
  SharedStateUnavailableError,
} from "./shared-state-store";

export const OPERATOR_SESSION_COOKIE_NAME = "mission-control-operator-session";
export const DESKTOP_AUTH_HEADER = "x-desktop-auth";

export type OperatorSessionRole = "admin" | "operator" | "viewer";

export type OperatorSessionPayload = {
  v: 1;
  sid: string;
  iat: number;
  exp: number;
  role?: OperatorSessionRole;
};

const VALID_OPERATOR_ROLES = new Set<OperatorSessionRole>(["admin", "operator", "viewer"]);
const MAX_REVOKED_SESSIONS = 20_000;

// Maps session ID (sid) -> expiry epoch seconds.
const revokedSessionSids = new Map<string, number>();
let lastRevokePruneSec = -1;

function isOperatorRole(value: unknown): value is OperatorSessionRole {
  return typeof value === "string" && VALID_OPERATOR_ROLES.has(value as OperatorSessionRole);
}

function pruneRevokedSessions(nowSec: number): void {
  if (revokedSessionSids.size < MAX_REVOKED_SESSIONS) {
    return;
  }
  if (nowSec !== lastRevokePruneSec) {
    lastRevokePruneSec = nowSec;
    for (const [sid, expEpochSec] of revokedSessionSids) {
      if (expEpochSec <= nowSec) {
        revokedSessionSids.delete(sid);
      }
    }
  }
  while (revokedSessionSids.size >= MAX_REVOKED_SESSIONS) {
    const oldestSid = revokedSessionSids.keys().next().value;
    if (oldestSid === undefined) break;
    revokedSessionSids.delete(oldestSid);
  }
}

export function revokeOperatorSessionSid(
  sid: string,
  expEpochSec: number,
  nowMs = Date.now(),
): void {
  if (!sid || !Number.isFinite(expEpochSec)) {
    return;
  }
  const nowSec = Math.floor(nowMs / 1000);
  if (expEpochSec <= nowSec) {
    return;
  }
  pruneRevokedSessions(nowSec);
  revokedSessionSids.delete(sid);
  revokedSessionSids.set(sid, expEpochSec);
}

export function isOperatorSessionRevoked(sid: string, nowMs = Date.now()): boolean {
  const expEpochSec = revokedSessionSids.get(sid);
  if (expEpochSec === undefined) {
    return false;
  }
  if (expEpochSec * 1000 <= nowMs) {
    revokedSessionSids.delete(sid);
    return false;
  }
  return true;
}

function revokedSidSharedKey(sid: string): string {
  const digest = createHash("sha256").update(sid, "utf8").digest("hex");
  return `mc:revoked:sid:${digest}`;
}

export async function revokeOperatorSessionSidAsync(
  sid: string,
  expEpochSec: number,
  nowMs = Date.now(),
): Promise<void> {
  if (!sid || !Number.isFinite(expEpochSec)) {
    return;
  }
  const nowSec = Math.floor(nowMs / 1000);
  const ttlSec = Math.floor(expEpochSec - nowSec);
  if (ttlSec <= 0) {
    return;
  }
  revokeOperatorSessionSid(sid, expEpochSec, nowMs);
  await setExKey(revokedSidSharedKey(sid), String(Math.floor(expEpochSec)), ttlSec);
}

export async function isOperatorSessionRevokedAsync(
  sid: string,
  nowMs = Date.now(),
): Promise<boolean> {
  if (!sid) {
    return false;
  }
  if (isOperatorSessionRevoked(sid, nowMs)) {
    return true;
  }
  if (!isSharedRedisConfigured()) {
    return false;
  }
  const stored = await getKey(revokedSidSharedKey(sid), { failClosedInProd: true });
  if (stored === null) {
    return false;
  }
  const nowSec = Math.floor(nowMs / 1000);
  const parsedExp = Number.parseInt(stored, 10);
  const cacheExpSec =
    Number.isFinite(parsedExp) && parsedExp > nowSec ? parsedExp : nowSec + 60;
  revokeOperatorSessionSid(sid, cacheExpSec, nowMs);
  return true;
}

export function clearRevokedOperatorSessions(): void {
  revokedSessionSids.clear();
  lastRevokePruneSec = -1;
}

function getConfiguredSessionTtlSeconds(): number {
  const raw = process.env.MISSION_CONTROL_SESSION_TTL_SECONDS?.trim() ?? "28800";
  const parsed = Number.parseInt(raw, 10);
  if (!Number.isFinite(parsed) || parsed <= 0) {
    return 28_800;
  }
  return Math.min(parsed, 604_800);
}

function getExplicitSecureCookieFlag(): boolean | null {
  const raw = process.env.MISSION_CONTROL_SESSION_SECURE?.trim().toLowerCase();
  if (!raw) {
    return null;
  }
  if (["1", "true", "yes", "on"].includes(raw)) {
    return true;
  }
  if (["0", "false", "no", "off"].includes(raw)) {
    return false;
  }
  return null;
}

function shouldUseSecureCookies(): boolean {
  const explicit = getExplicitSecureCookieFlag();
  if (explicit !== null) {
    return explicit;
  }
  const environment = process.env.ENVIRONMENT?.trim().toLowerCase() ?? "";
  return process.env.NODE_ENV === "production" || environment === "production";
}

function base64UrlEncode(value: string): string {
  return Buffer.from(value, "utf-8").toString("base64url");
}

function base64UrlDecode(value: string): string | null {
  try {
    return Buffer.from(value, "base64url").toString("utf-8");
  } catch {
    return null;
  }
}

function hmacDigest(payload: string, secret: string): string {
  return createHmac("sha256", secret).update(payload).digest("base64url");
}

function safeEqual(left: string, right: string): boolean {
  const leftBuffer = Buffer.from(left, "utf-8");
  const rightBuffer = Buffer.from(right, "utf-8");
  if (leftBuffer.length !== rightBuffer.length) {
    return false;
  }
  return timingSafeEqual(leftBuffer, rightBuffer);
}

function parseCookieHeader(cookieHeader: string | null): Record<string, string> {
  if (!cookieHeader) {
    return {};
  }
  const pairs = cookieHeader.split(";");
  const parsed: Record<string, string> = {};
  for (const pair of pairs) {
    const separator = pair.indexOf("=");
    if (separator <= 0) {
      continue;
    }
    const name = pair.slice(0, separator).trim();
    const value = pair.slice(separator + 1).trim();
    if (!name || !value) {
      continue;
    }
    parsed[name] = value;
  }
  return parsed;
}

function parsePayload(token: string): OperatorSessionPayload | null {
  const [encodedPayload, providedSignature] = token.split(".");
  if (!encodedPayload || !providedSignature) {
    return null;
  }
  const decoded = base64UrlDecode(encodedPayload);
  if (!decoded) {
    return null;
  }
  let payload: OperatorSessionPayload;
  try {
    payload = JSON.parse(decoded) as OperatorSessionPayload;
  } catch {
    return null;
  }
  if (
    payload.v !== 1 ||
    typeof payload.sid !== "string" ||
    typeof payload.iat !== "number" ||
    typeof payload.exp !== "number" ||
    (payload.role !== undefined && !isOperatorRole(payload.role))
  ) {
    return null;
  }
  const secret = getOperatorSessionSecret();
  if (!secret) {
    return null;
  }
  const expectedSignature = hmacDigest(encodedPayload, secret);
  if (!safeEqual(expectedSignature, providedSignature)) {
    return null;
  }
  if (payload.exp * 1000 <= Date.now()) {
    return null;
  }
  if (isOperatorSessionRevoked(payload.sid)) {
    return null;
  }
  return payload;
}

export function getMissionControlAdminKey(): string {
  return (
    // `||`, not `??`: compose passes unset keys as "", which must fall through.
    process.env.MISSION_CONTROL_ADMIN_KEY?.trim() ||
    process.env.VAULT_ADMIN_KEY?.trim() ||
    ""
  );
}

function isProductionRuntimeForBypass(): boolean {
  const environment = process.env.ENVIRONMENT?.trim().toLowerCase();
  const runtimeEnv = process.env.NEXT_PUBLIC_RUNTIME_ENV?.trim().toLowerCase();
  const appEnv = process.env.APP_ENV?.trim().toLowerCase();
  const factoryEnv = process.env.FACTORY_ENV?.trim().toLowerCase();
  return (
    process.env.NODE_ENV === "production" ||
    environment === "production" ||
    runtimeEnv === "production" ||
    appEnv === "production" ||
    factoryEnv === "production" ||
    getExplicitSecureCookieFlag() === true
  );
}

/**
 * Returns true when local Mission Control session bypass is enabled.
 * Intended for local development where no admin key setup has been completed.
 * Refuses bypass whenever any production runtime indicator is set.
 */
export function isOperatorSessionBypassed(): boolean {
  if (isProductionRuntimeForBypass()) {
    return false;
  }
  return (
    process.env.MISSION_CONTROL_BYPASS_AUTH === "true" ||
    process.env.OPERATOR_SESSION_BYPASS === "true"
  );
}

export function getOperatorSessionSecret(): string {
  return process.env.MISSION_CONTROL_SESSION_SECRET?.trim() || getMissionControlAdminKey();
}

export function isOperatorSessionConfigured(): boolean {
  return getOperatorSessionSecret().length > 0;
}

export function verifyOperatorAdminKey(candidate: string | undefined): boolean {
  const configuredKey = getMissionControlAdminKey();
  const providedKey = candidate?.trim() ?? "";
  if (!configuredKey || !providedKey) {
    return false;
  }
  return safeEqual(configuredKey, providedKey);
}

export function createOperatorSessionToken(
  nowMs = Date.now(),
  role?: OperatorSessionRole,
): string {
  const secret = getOperatorSessionSecret();
  if (!secret) {
    throw new Error(
      "MISSION_CONTROL_SESSION_SECRET or MISSION_CONTROL_ADMIN_KEY must be configured.",
    );
  }
  const issuedAt = Math.floor(nowMs / 1000);
  const payload: OperatorSessionPayload = {
    v: 1,
    sid: randomUUID(),
    iat: issuedAt,
    exp: issuedAt + getConfiguredSessionTtlSeconds(),
    ...(role !== undefined ? { role } : {}),
  };
  const encodedPayload = base64UrlEncode(JSON.stringify(payload));
  const signature = hmacDigest(encodedPayload, secret);
  return `${encodedPayload}.${signature}`;
}

export function getOperatorSessionFromCookieValue(
  cookieValue: string | undefined,
): OperatorSessionPayload | null {
  if (!cookieValue) {
    return null;
  }
  return parsePayload(cookieValue);
}

export async function getOperatorSessionFromCookieValueAsync(
  cookieValue: string | undefined,
): Promise<OperatorSessionPayload | null> {
  const session = getOperatorSessionFromCookieValue(cookieValue);
  if (!session) {
    return null;
  }
  try {
    if (await isOperatorSessionRevokedAsync(session.sid)) {
      return null;
    }
  } catch (err) {
    if (err instanceof SharedStateUnavailableError) {
      return null;
    }
    throw err;
  }
  return session;
}

export function getOperatorSessionFromRequest(request: Request): OperatorSessionPayload | null {
  const cookies = parseCookieHeader(request.headers.get("cookie"));
  return getOperatorSessionFromCookieValue(cookies[OPERATOR_SESSION_COOKIE_NAME]);
}

async function resolveSessionOrUnavailable(
  request: Request,
): Promise<OperatorSessionPayload | null> {
  const cookies = parseCookieHeader(request.headers.get("cookie"));
  const session = getOperatorSessionFromCookieValue(cookies[OPERATOR_SESSION_COOKIE_NAME]);
  if (!session) {
    return null;
  }
  if (await isOperatorSessionRevokedAsync(session.sid)) {
    return null;
  }
  return session;
}

export async function getOperatorSessionFromRequestAsync(
  request: Request,
): Promise<OperatorSessionPayload | null> {
  try {
    return await resolveSessionOrUnavailable(request);
  } catch (err) {
    if (err instanceof SharedStateUnavailableError) {
      return null;
    }
    throw err;
  }
}

export function getDesktopAuthToken(): string {
  return process.env.MISSION_CONTROL_DESKTOP_TOKEN?.trim() || "";
}

export function hasValidDesktopAuthHeader(request: Request): boolean {
  const configured = getDesktopAuthToken();
  const provided = request.headers.get(DESKTOP_AUTH_HEADER)?.trim() || "";
  if (!configured || !provided) {
    return false;
  }
  return safeEqual(configured, provided);
}

export function hasOperatorSession(request: Request): boolean {
  if (isOperatorSessionBypassed()) return true;
  if (hasValidDesktopAuthHeader(request)) return true;
  return getOperatorSessionFromRequest(request) !== null;
}

export async function hasOperatorSessionAsync(request: Request): Promise<boolean> {
  if (isOperatorSessionBypassed()) return true;
  if (hasValidDesktopAuthHeader(request)) return true;
  return (await getOperatorSessionFromRequestAsync(request)) !== null;
}

export function operatorSessionUnauthorizedResponse(): NextResponse {
  if (!isOperatorSessionConfigured()) {
    return NextResponse.json(
      {
        detail:
          "Mission Control operator session is not configured. Set MISSION_CONTROL_SESSION_SECRET and MISSION_CONTROL_ADMIN_KEY.",
      },
      { status: 503 },
    );
  }
  return NextResponse.json({ detail: "Operator authentication required." }, { status: 401 });
}

export function requireOperatorRequestSession(request: Request): NextResponse | null {
  if (hasOperatorSession(request)) {
    return null;
  }
  return operatorSessionUnauthorizedResponse();
}

export async function requireOperatorRequestSessionAsync(
  request: Request,
): Promise<NextResponse | null> {
  if (isOperatorSessionBypassed() || hasValidDesktopAuthHeader(request)) {
    return null;
  }
  try {
    if ((await resolveSessionOrUnavailable(request)) !== null) {
      return null;
    }
  } catch (err) {
    if (err instanceof SharedStateUnavailableError) {
      return NextResponse.json(
        { detail: "Session verification is temporarily unavailable." },
        { status: 503 },
      );
    }
    throw err;
  }
  return operatorSessionUnauthorizedResponse();
}

export function shouldRotateOperatorSession(
  session: OperatorSessionPayload,
  nowMs = Date.now(),
): boolean {
  const ttlSeconds = session.exp - session.iat;
  if (!Number.isFinite(ttlSeconds) || ttlSeconds <= 0) {
    return false;
  }
  const nowSec = nowMs / 1000;
  if (nowSec >= session.exp) {
    return false;
  }
  return nowSec - session.iat >= ttlSeconds / 2;
}

export function attachOperatorSessionCookie(
  response: NextResponse,
  nowMs = Date.now(),
  role?: OperatorSessionRole,
): void {
  response.cookies.set({
    name: OPERATOR_SESSION_COOKIE_NAME,
    value: createOperatorSessionToken(nowMs, role),
    httpOnly: true,
    sameSite: "strict",
    secure: shouldUseSecureCookies(),
    maxAge: getConfiguredSessionTtlSeconds(),
    path: "/",
  });
}

export function rotateOperatorSessionCookie(
  response: NextResponse,
  session: OperatorSessionPayload,
  nowMs = Date.now(),
): void {
  revokeOperatorSessionSid(session.sid, session.exp, nowMs);
  attachOperatorSessionCookie(response, nowMs, session.role);
}

export function clearOperatorSessionCookie(response: NextResponse): void {
  response.cookies.set({
    name: OPERATOR_SESSION_COOKIE_NAME,
    value: "",
    httpOnly: true,
    sameSite: "strict",
    secure: shouldUseSecureCookies(),
    maxAge: 0,
    expires: new Date(0),
    path: "/",
  });
}

export function getOperatorSessionTtlSeconds(): number {
  return getConfiguredSessionTtlSeconds();
}
