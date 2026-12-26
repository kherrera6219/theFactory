import { afterEach, describe, expect, it } from "vitest";

import {
  DESKTOP_AUTH_HEADER,
  createOperatorSessionToken,
  getDesktopAuthToken,
  getOperatorSessionFromCookieValue,
  hasOperatorSession,
  hasValidDesktopAuthHeader,
  getMissionControlAdminKey,
  getOperatorSessionSecret,
  isOperatorSessionBypassed,
  verifyOperatorAdminKey,
} from "./operator-session";

describe("operator session helpers", () => {
  afterEach(() => {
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
});
