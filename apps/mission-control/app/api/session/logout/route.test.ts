// @vitest-environment node
import { afterEach, describe, expect, it } from "vitest";

import {
  OPERATOR_SESSION_COOKIE_NAME,
  clearRevokedOperatorSessions,
  createOperatorSessionToken,
  getOperatorSessionFromCookieValue,
  isOperatorSessionRevoked,
} from "../../../lib/server/operator-session";
import { POST } from "./route";

const ORIGINAL_SECURE = process.env.MISSION_CONTROL_SESSION_SECURE;

describe("POST /api/session/logout", () => {
  afterEach(() => {
    clearRevokedOperatorSessions();
    delete process.env.MISSION_CONTROL_SESSION_SECRET;
    if (ORIGINAL_SECURE === undefined) {
      delete process.env.MISSION_CONTROL_SESSION_SECURE;
    } else {
      process.env.MISSION_CONTROL_SESSION_SECURE = ORIGINAL_SECURE;
    }
  });

  it("returns logged_out: true and clears the operator session cookie", async () => {
    process.env.MISSION_CONTROL_SESSION_SECURE = "false";

    const response = await POST(new Request("http://localhost/api/session/logout", { method: "POST" }));

    expect(response.status).toBe(200);
    await expect(response.json()).resolves.toEqual({ logged_out: true });

    const setCookie = response.headers.get("set-cookie") ?? "";
    expect(setCookie).toContain(`${OPERATOR_SESSION_COOKIE_NAME}=;`);
    expect(setCookie).toContain("Path=/");
    expect(setCookie).toContain("Max-Age=0");
    expect(setCookie).toContain("HttpOnly");
    expect(setCookie.toLowerCase()).toContain("samesite=strict");
    expect(setCookie).toContain("Expires=Thu, 01 Jan 1970 00:00:00 GMT");
    expect(setCookie).not.toContain("; Secure");
  });

  it("sets the Secure attribute when session cookies require HTTPS", async () => {
    process.env.MISSION_CONTROL_SESSION_SECURE = "true";

    const response = await POST(new Request("http://localhost/api/session/logout", { method: "POST" }));

    expect(response.status).toBe(200);
    const setCookie = response.headers.get("set-cookie") ?? "";
    expect(setCookie).toContain(`${OPERATOR_SESSION_COOKIE_NAME}=;`);
    expect(setCookie).toContain("Secure");
    expect(setCookie).toContain("Max-Age=0");
  });

  it("revokes the active session SID server-side when a valid cookie is sent", async () => {
    process.env.MISSION_CONTROL_SESSION_SECRET = "logout-test-session-secret";
    process.env.MISSION_CONTROL_SESSION_SECURE = "false";

    const token = createOperatorSessionToken();
    const session = getOperatorSessionFromCookieValue(token);
    expect(session).not.toBeNull();

    const response = await POST(
      new Request("http://localhost/api/session/logout", {
        method: "POST",
        headers: { cookie: `${OPERATOR_SESSION_COOKIE_NAME}=${token}` },
      }),
    );

    expect(response.status).toBe(200);
    expect(isOperatorSessionRevoked(session!.sid)).toBe(true);
    expect(getOperatorSessionFromCookieValue(token)).toBeNull();
  });
});
