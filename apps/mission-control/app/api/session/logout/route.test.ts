// @vitest-environment node
import { createHash } from "node:crypto";
import net from "node:net";

import { afterEach, describe, expect, it } from "vitest";

import {
  OPERATOR_SESSION_COOKIE_NAME,
  clearRevokedOperatorSessions,
  createOperatorSessionToken,
  getOperatorSessionFromCookieValue,
  isOperatorSessionRevoked,
  isOperatorSessionRevokedAsync,
} from "../../../lib/server/operator-session";
import { clearLocalSharedStateForTest } from "../../../lib/server/shared-state-store";
import { POST } from "./route";

const ORIGINAL_SECURE = process.env.MISSION_CONTROL_SESSION_SECURE;

describe("POST /api/session/logout", () => {
  afterEach(() => {
    clearRevokedOperatorSessions();
    clearLocalSharedStateForTest();
    delete process.env.MISSION_CONTROL_REDIS_URL;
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

  it("persists revoked session SID hash to shared Redis store on logout", async () => {
    const store = new Map<string, string>();
    const server = net.createServer((socket) => {
      let buf = Buffer.alloc(0);
      socket.on("data", (chunk: Buffer) => {
        buf = Buffer.concat([buf, chunk]);
        while (buf.length > 0 && buf[0] === 0x2a) {
          const headerEnd = buf.indexOf("\r\n");
          if (headerEnd === -1) break;
          const count = Number.parseInt(buf.toString("utf8", 1, headerEnd), 10);
          let cursor = headerEnd + 2;
          const args: string[] = [];
          let complete = true;
          for (let i = 0; i < count; i++) {
            const lenEnd = buf.indexOf("\r\n", cursor + 1);
            if (lenEnd === -1) {
              complete = false;
              break;
            }
            const len = Number.parseInt(buf.toString("utf8", cursor + 1, lenEnd), 10);
            const end = lenEnd + 2 + len;
            if (buf.length < end + 2) {
              complete = false;
              break;
            }
            args.push(buf.toString("utf8", lenEnd + 2, end));
            cursor = end + 2;
          }
          if (!complete) break;
          buf = buf.subarray(cursor);
          const cmd = args[0]?.toUpperCase();
          if (cmd === "SET") {
            store.set(args[1] ?? "", args[2] ?? "");
            socket.write("+OK\r\n");
          } else if (cmd === "GET") {
            const val = store.get(args[1] ?? "");
            if (val === undefined) socket.write("$-1\r\n");
            else socket.write(`$${Buffer.byteLength(val, "utf8")}\r\n${val}\r\n`);
          } else {
            socket.write("+OK\r\n");
          }
        }
      });
    });
    await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
    const port = (server.address() as net.AddressInfo).port;

    try {
      process.env.MISSION_CONTROL_REDIS_URL = `redis://127.0.0.1:${port}`;
      process.env.MISSION_CONTROL_SESSION_SECRET = "logout-redis-secret";
      process.env.MISSION_CONTROL_SESSION_SECURE = "false";

      const token = createOperatorSessionToken();
      const session = getOperatorSessionFromCookieValue(token)!;
      const expectedKey = `mc:revoked:sid:${createHash("sha256").update(session.sid, "utf8").digest("hex")}`;

      const response = await POST(
        new Request("http://localhost/api/session/logout", {
          method: "POST",
          headers: { cookie: `${OPERATOR_SESSION_COOKIE_NAME}=${token}` },
        }),
      );
      expect(response.status).toBe(200);
      expect(store.has(expectedKey)).toBe(true);

      clearRevokedOperatorSessions();
      expect(await isOperatorSessionRevokedAsync(session.sid)).toBe(true);
    } finally {
      await new Promise<void>((resolve) => server.close(() => resolve()));
    }
  });
});
