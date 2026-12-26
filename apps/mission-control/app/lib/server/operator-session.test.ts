import { createHmac } from "node:crypto";

import { NextResponse } from "next/server";
import { afterEach, describe, expect, it } from "vitest";

import {
  DESKTOP_AUTH_HEADER,
  OPERATOR_SESSION_COOKIE_NAME,
  clearRevokedOperatorSessions,
  createOperatorSessionToken,
  getDesktopAuthToken,
  getOperatorSessionFromCookieValue,
  getMissionControlAdminKey,
  getOperatorSessionSecret,
  hasOperatorSession,
  hasValidDesktopAuthHeader,
  isOperatorSessionBypassed,
  isOperatorSessionRevoked,
  revokeOperatorSessionSid,
  rotateOperatorSessionCookie,
  shouldRotateOperatorSession,
  verifyOperatorAdminKey,
} from "./operator-session";

describe("operator session helpers", () => {
  afterEach(() => {
    clearRevokedOperatorSessions();
    delete process.env.APP_ENV;
    delete process.env.FACTORY_ENV;
    delete process.env.MISSION_CONTROL_ADMIN_KEY;
    delete process.env.MISSION_CONTROL_BYPASS_AUTH;
    delete process.env.MISSION_CONTROL_DESKTOP_TOKEN;
    delete process.env.MISSION_CONTROL_SESSION_SECRET;
    delete process.env.MISSION_CONTROL_SESSION_SECURE;
    delete process.env.MISSION_CONTROL_SESSION_TTL_SECONDS;
    delete process.env.NEXT_PUBLIC_RUNTIME_ENV;
    delete process.env.OPERATOR_SESSION_BYPASS;
    delete process.env.VAULT_ADMIN_KEY;
  });

  it("falls back to VAULT_ADMIN_KEY when the admin key is blank, as compose passes it", () => {
    process.env.MISSION_CONTROL_ADMIN_KEY = "";
    process.env.MISSION_CONTROL_SESSION_SECRET = "  ";
    process.env.VAULT_ADMIN_KEY = "vault-admin-secret";

    expect(getMissionControlAdminKey()).toBe("vault-admin-secret");
    expect(getOperatorSessionSecret()).toBe("vault-admin-secret");
  });

  it("creates and validates signed operator sessions", () => {
    process.env.MISSION_CONTROL_ADMIN_KEY = "mission-control-admin-secret";
    process.env.MISSION_CONTROL_SESSION_SECRET = "mission-control-session-secret";
    process.env.MISSION_CONTROL_SESSION_TTL_SECONDS = "3600";

    const token = createOperatorSessionToken();
    const session = getOperatorSessionFromCookieValue(token);

    expect(session?.sid).toBeTypeOf("string");
    expect(session?.exp).toBeGreaterThan(session?.iat ?? 0);
  });

  it("rejects tampered operator sessions", () => {
    process.env.MISSION_CONTROL_ADMIN_KEY = "mission-control-admin-secret";
    process.env.MISSION_CONTROL_SESSION_SECRET = "mission-control-session-secret";

    const token = createOperatorSessionToken();
    const tampered = `${token}x`;

    expect(getOperatorSessionFromCookieValue(tampered)).toBeNull();
  });

  it("verifies the configured admin key with constant-time comparison", () => {
    process.env.MISSION_CONTROL_ADMIN_KEY = "mission-control-admin-secret";

    expect(verifyOperatorAdminKey("mission-control-admin-secret")).toBe(true);
    expect(verifyOperatorAdminKey("wrong-secret")).toBe(false);
  });

  it("treats OPERATOR_SESSION_BYPASS=true as an unlocked local operator session", () => {
    process.env.OPERATOR_SESSION_BYPASS = "true";

    expect(isOperatorSessionBypassed()).toBe(true);
    expect(hasOperatorSession(new Request("http://localhost/settings"))).toBe(true);
  });

  it("keeps the legacy MISSION_CONTROL_BYPASS_AUTH=true alias working", () => {
    process.env.MISSION_CONTROL_BYPASS_AUTH = "true";

    expect(isOperatorSessionBypassed()).toBe(true);
    expect(hasOperatorSession(new Request("http://localhost/settings"))).toBe(true);
  });

  it.each([
    ["NEXT_PUBLIC_RUNTIME_ENV", "production"],
    ["APP_ENV", "production"],
    ["FACTORY_ENV", "production"],
    ["MISSION_CONTROL_SESSION_SECURE", "true"],
  ])("refuses auth bypass when %s=%s", (envKey, envValue) => {
    process.env.MISSION_CONTROL_BYPASS_AUTH = "true";
    process.env.OPERATOR_SESSION_BYPASS = "true";
    process.env[envKey] = envValue;

    expect(isOperatorSessionBypassed()).toBe(false);
    expect(hasOperatorSession(new Request("http://localhost/settings"))).toBe(false);
  });

  it("authenticates the desktop shell via per-launch X-Desktop-Auth header without global bypass", () => {
    process.env.MISSION_CONTROL_DESKTOP_TOKEN = "per-launch-secret-token";

    expect(getDesktopAuthToken()).toBe("per-launch-secret-token");
    expect(isOperatorSessionBypassed()).toBe(false);
    expect(hasOperatorSession(new Request("http://localhost/api/vault"))).toBe(false);
    expect(
      hasValidDesktopAuthHeader(
        new Request("http://localhost/api/vault", {
          headers: { [DESKTOP_AUTH_HEADER]: "wrong-token" },
        }),
      ),
    ).toBe(false);
    expect(
      hasOperatorSession(
        new Request("http://localhost/api/vault", {
          headers: { [DESKTOP_AUTH_HEADER]: "per-launch-secret-token" },
        }),
      ),
    ).toBe(true);
  });

  it("revokes session SIDs server-side and prunes expired or oversized entries", () => {
    process.env.MISSION_CONTROL_ADMIN_KEY = "mission-control-admin-secret";
    process.env.MISSION_CONTROL_SESSION_SECRET = "mission-control-session-secret";
    process.env.MISSION_CONTROL_SESSION_TTL_SECONDS = "3600";

    const token = createOperatorSessionToken();
    const session = getOperatorSessionFromCookieValue(token);
    expect(session).not.toBeNull();

    // Invalid and already-expired revocations are ignored.
    revokeOperatorSessionSid("", session!.exp);
    revokeOperatorSessionSid("expired-sid", Math.floor(Date.now() / 1000) - 10);
    expect(isOperatorSessionRevoked("expired-sid")).toBe(false);

    revokeOperatorSessionSid(session!.sid, session!.exp);
    expect(isOperatorSessionRevoked(session!.sid)).toBe(true);
    expect(getOperatorSessionFromCookieValue(token)).toBeNull();

    // After expiry, lookup prunes the entry.
    expect(isOperatorSessionRevoked(session!.sid, (session!.exp + 1) * 1000)).toBe(false);
    expect(isOperatorSessionRevoked(session!.sid)).toBe(false);

    // Bounded store evicts oldest entries past 20_000.
    const nowMs = Date.now();
    const futureExp = Math.floor(nowMs / 1000) + 3600;
    revokeOperatorSessionSid("oldest-sid", futureExp, nowMs);
    for (let i = 0; i < 20_005; i++) {
      revokeOperatorSessionSid(`sid-${i}`, futureExp, nowMs);
    }
    expect(isOperatorSessionRevoked("oldest-sid", nowMs)).toBe(false);
    expect(isOperatorSessionRevoked("sid-20004", nowMs)).toBe(true);
  });

  it("supports optional role claims while keeping legacy v1 tokens valid and rejecting unknown roles", () => {
    process.env.MISSION_CONTROL_SESSION_SECRET = "mission-control-session-secret";
    process.env.MISSION_CONTROL_SESSION_TTL_SECONDS = "3600";

    const legacyToken = createOperatorSessionToken();
    const legacySession = getOperatorSessionFromCookieValue(legacyToken);
    expect(legacySession?.role).toBeUndefined();

    const adminToken = createOperatorSessionToken(Date.now(), "admin");
    const adminSession = getOperatorSessionFromCookieValue(adminToken);
    expect(adminSession?.role).toBe("admin");

    const nowSec = Math.floor(Date.now() / 1000);
    const badPayload = Buffer.from(
      JSON.stringify({ v: 1, sid: "bad-role-sid", iat: nowSec, exp: nowSec + 3600, role: "root" }),
      "utf-8",
    ).toString("base64url");
    const badSig = createHmac("sha256", "mission-control-session-secret")
      .update(badPayload)
      .digest("base64url");
    expect(getOperatorSessionFromCookieValue(`${badPayload}.${badSig}`)).toBeNull();
  });

  it("detects rotation past 50% TTL and rotates cookies preserving role while revoking old sid", () => {
    process.env.MISSION_CONTROL_SESSION_SECRET = "mission-control-session-secret";
    process.env.MISSION_CONTROL_SESSION_TTL_SECONDS = "3600";

    const issuedMs = Date.now();
    const token = createOperatorSessionToken(issuedMs, "operator");
    const session = getOperatorSessionFromCookieValue(token)!;

    expect(shouldRotateOperatorSession(session, issuedMs + 1_799 * 1000)).toBe(false);
    expect(shouldRotateOperatorSession(session, issuedMs + 1_800 * 1000)).toBe(true);
    expect(shouldRotateOperatorSession(session, issuedMs + 3_600 * 1000)).toBe(false);
    expect(shouldRotateOperatorSession({ ...session, exp: session.iat }, issuedMs)).toBe(false);

    const response = NextResponse.json({ ok: true });
    rotateOperatorSessionCookie(response, session, issuedMs + 1_800 * 1000);

    expect(isOperatorSessionRevoked(session.sid, issuedMs + 1_800 * 1000)).toBe(true);
    const rotatedCookie = response.cookies.get(OPERATOR_SESSION_COOKIE_NAME)?.value;
    expect(rotatedCookie).toBeTruthy();
    const rotatedSession = getOperatorSessionFromCookieValue(rotatedCookie);
    expect(rotatedSession?.sid).not.toBe(session.sid);
    expect(rotatedSession?.role).toBe("operator");
  });
});
