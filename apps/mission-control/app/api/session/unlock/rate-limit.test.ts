import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { POST } from "./route";

function unlockRequest(ip: string, adminKey: string): Request {
  return new Request("http://localhost/api/session/unlock", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "x-forwarded-for": `${ip}, 10.0.0.1`,
    },
    body: JSON.stringify({ admin_key: adminKey }),
  });
}

describe("session unlock rate limiting", () => {
  beforeEach(() => {
    process.env.MISSION_CONTROL_ADMIN_KEY = "correct-admin-key";
    process.env.MISSION_CONTROL_SESSION_SECRET = "test-session-secret";
    delete process.env.MISSION_CONTROL_BYPASS_AUTH;
    delete process.env.OPERATOR_SESSION_BYPASS;
  });

  afterEach(() => {
    vi.useRealTimers();
    delete process.env.MISSION_CONTROL_ADMIN_KEY;
    delete process.env.MISSION_CONTROL_SESSION_SECRET;
  });

  it("rate-limits an IP with HTTP 429 and Retry-After after 10 failed attempts", async () => {
    const ip = "203.0.113.10";
    for (let i = 0; i < 10; i++) {
      const res = await POST(unlockRequest(ip, "wrong-key"));
      expect(res.status).toBe(401);
    }

    const blocked = await POST(unlockRequest(ip, "wrong-key"));
    expect(blocked.status).toBe(429);
    const retryAfter = Number.parseInt(blocked.headers.get("retry-after") ?? "", 10);
    expect(retryAfter).toBeGreaterThan(0);
    expect(retryAfter).toBeLessThanOrEqual(300);

    // Distinct IP is unaffected.
    const otherIp = await POST(unlockRequest("203.0.113.11", "wrong-key"));
    expect(otherIp.status).toBe(401);
  });

  it("clears failed attempts after a successful unlock", async () => {
    const ip = "203.0.113.20";
    for (let i = 0; i < 9; i++) {
      expect((await POST(unlockRequest(ip, "wrong-key"))).status).toBe(401);
    }

    const ok = await POST(unlockRequest(ip, "correct-admin-key"));
    expect(ok.status).toBe(200);

    // Counter reset: 10 fresh failures are allowed before 429 triggers again.
    for (let i = 0; i < 10; i++) {
      expect((await POST(unlockRequest(ip, "wrong-key"))).status).toBe(401);
    }
    expect((await POST(unlockRequest(ip, "wrong-key"))).status).toBe(429);
  });

  it("expires the sliding window after 5 minutes and falls back to x-real-ip", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-26T00:00:00.000Z"));

    const makeRealIpReq = (key: string) =>
      new Request("http://localhost/api/session/unlock", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "x-real-ip": "198.51.100.42",
        },
        body: JSON.stringify({ admin_key: key }),
      });

    for (let i = 0; i < 10; i++) {
      expect((await POST(makeRealIpReq("wrong-key"))).status).toBe(401);
    }
    expect((await POST(makeRealIpReq("wrong-key"))).status).toBe(429);

    vi.advanceTimersByTime(5 * 60 * 1000 + 1);
    expect((await POST(makeRealIpReq("wrong-key"))).status).toBe(401);
  });
});
