// @vitest-environment node
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { POST } from "./route";

function makeCspRequest(
  body: string,
  options: { contentType?: string; ip?: string; headers?: Record<string, string> } = {},
): Request {
  const headers: Record<string, string> = {
    "content-type": options.contentType ?? "application/csp-report",
    "x-forwarded-for": options.ip ?? "198.51.100.10",
    ...options.headers,
  };
  return new Request("http://localhost/api/security/csp-report", {
    method: "POST",
    headers,
    body,
  });
}

describe("POST /api/security/csp-report", () => {
  let warnSpy: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    process.env.MISSION_CONTROL_TRUST_PROXY_HEADERS = "true";
    warnSpy = vi.spyOn(console, "warn").mockImplementation(() => undefined);
  });

  afterEach(() => {
    vi.useRealTimers();
    warnSpy.mockRestore();
    delete process.env.MISSION_CONTROL_TRUST_PROXY_HEADERS;
  });

  it("accepts legacy application/csp-report, strips query/fragment, and returns 204", async () => {
    const payload = JSON.stringify({
      "csp-report": {
        "document-uri": "https://mc.local/settings?token=secret123#tab-vault",
        "blocked-uri": "https://evil.example/script.js?key=abc#frag",
        "source-file": "https://mc.local/_next/static/app.js?v=1#line",
        referrer: "https://mc.local/login?next=/admin",
        "violated-directive": "script-src",
        "effective-directive": "script-src-elem",
        disposition: "enforce",
        "status-code": 200,
        "line-number": 12,
        "column-number": 4,
        "original-policy": "default-src 'self'; script-src 'nonce-DO_NOT_LOG'",
      },
    });

    const response = await POST(
      makeCspRequest(payload, {
        ip: "198.51.100.1",
        headers: {
          cookie: "mission-control-operator-session=SECRET_COOKIE",
          authorization: "Bearer SECRET_BEARER",
        },
      }),
    );

    expect(response.status).toBe(204);
    expect(warnSpy).toHaveBeenCalledTimes(1);

    const loggedRaw = String(warnSpy.mock.calls[0][0]);
    const logged = JSON.parse(loggedRaw) as Record<string, unknown>;
    expect(logged).toEqual({
      event: "csp_violation",
      format: "csp-report",
      document_uri: "https://mc.local/settings",
      blocked_uri: "https://evil.example/script.js",
      source_file: "https://mc.local/_next/static/app.js",
      referrer: "https://mc.local/login",
      violated_directive: "script-src",
      effective_directive: "script-src-elem",
      disposition: "enforce",
      status_code: 200,
      line_number: 12,
      column_number: 4,
    });
    expect(loggedRaw).not.toContain("secret123");
    expect(loggedRaw).not.toContain("DO_NOT_LOG");
    expect(loggedRaw).not.toContain("SECRET_COOKIE");
    expect(loggedRaw).not.toContain("SECRET_BEARER");
  });

  it("accepts Reporting API application/reports+json arrays and collapses data: URIs", async () => {
    const payload = JSON.stringify([
      {
        type: "csp-violation",
        url: "https://mc.local/chat?session=leak#hash",
        body: {
          documentURL: "https://mc.local/chat?session=leak#hash",
          blockedURL: "data:text/javascript;base64,YWxlcnQoMSk=",
          sourceFile: "https://mc.local/chunk.js?k=1",
          effectiveDirective: "script-src",
          disposition: "enforce",
          statusCode: 200,
          lineNumber: 7,
          columnNumber: 2,
        },
      },
    ]);

    const response = await POST(
      makeCspRequest(payload, { contentType: "application/reports+json", ip: "198.51.100.2" }),
    );
    expect(response.status).toBe(204);
    expect(warnSpy).toHaveBeenCalledTimes(1);

    const logged = JSON.parse(String(warnSpy.mock.calls[0][0])) as Record<string, unknown>;
    expect(logged.event).toBe("csp_violation");
    expect(logged.format).toBe("reporting-api");
    expect(logged.document_uri).toBe("https://mc.local/chat");
    expect(logged.blocked_uri).toBe("data:");
    expect(logged.source_file).toBe("https://mc.local/chunk.js");
  });

  it("accepts application/json with charset parameter", async () => {
    const response = await POST(
      makeCspRequest(JSON.stringify({ "csp-report": { "blocked-uri": "inline" } }), {
        contentType: "application/json; charset=utf-8",
        ip: "198.51.100.3",
      }),
    );
    expect(response.status).toBe(204);
  });

  it("rejects unsupported Content-Type with 415", async () => {
    const response = await POST(
      makeCspRequest("plain text", { contentType: "text/plain", ip: "198.51.100.4" }),
    );
    expect(response.status).toBe(415);
  });

  it("rejects invalid JSON or non-object payload with 400", async () => {
    const badJson = await POST(makeCspRequest("{not json", { ip: "198.51.100.5" }));
    expect(badJson.status).toBe(400);

    const badShape = await POST(makeCspRequest('"just a string"', { ip: "198.51.100.6" }));
    expect(badShape.status).toBe(400);
  });

  it("rejects payloads exceeding 16_384 bytes with 413", async () => {
    const oversized = JSON.stringify({ "csp-report": { "blocked-uri": "a".repeat(17_000) } });
    const streamRes = await POST(makeCspRequest(oversized, { ip: "198.51.100.7" }));
    expect(streamRes.status).toBe(413);

    const headerRes = await POST(
      makeCspRequest("{}", {
        ip: "198.51.100.8",
        headers: { "content-length": "20000" },
      }),
    );
    expect(headerRes.status).toBe(413);
  });

  it("rate-limits per IP after 60 requests in 60 seconds with 429 and Retry-After", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-26T02:00:00.000Z"));

    const ip = "203.0.113.99";
    for (let i = 0; i < 60; i++) {
      const res = await POST(
        makeCspRequest(JSON.stringify({ "csp-report": { "blocked-uri": "self" } }), { ip }),
      );
      expect(res.status).toBe(204);
    }

    const blocked = await POST(
      makeCspRequest(JSON.stringify({ "csp-report": { "blocked-uri": "self" } }), { ip }),
    );
    expect(blocked.status).toBe(429);
    const retryAfter = Number.parseInt(blocked.headers.get("retry-after") ?? "", 10);
    expect(retryAfter).toBeGreaterThan(0);
    expect(retryAfter).toBeLessThanOrEqual(60);

    // Distinct IP is unaffected.
    const otherRes = await POST(
      makeCspRequest(JSON.stringify({ "csp-report": { "blocked-uri": "self" } }), {
        ip: "203.0.113.100",
      }),
    );
    expect(otherRes.status).toBe(204);

    // Window resets after 60 seconds.
    vi.advanceTimersByTime(60_001);
    const afterWindow = await POST(
      makeCspRequest(JSON.stringify({ "csp-report": { "blocked-uri": "self" } }), { ip }),
    );
    expect(afterWindow.status).toBe(204);
  });

  it("ignores spoofed X-Forwarded-For headers when MISSION_CONTROL_TRUST_PROXY_HEADERS is unset", async () => {
    delete process.env.MISSION_CONTROL_TRUST_PROXY_HEADERS;
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-26T04:00:00.000Z"));

    for (let i = 0; i < 60; i++) {
      const res = await POST(
        makeCspRequest(JSON.stringify({ "csp-report": { "blocked-uri": "self" } }), {
          ip: `203.0.113.${i + 1}`,
        }),
      );
      expect(res.status).toBe(204);
    }
    const blocked = await POST(
      makeCspRequest(JSON.stringify({ "csp-report": { "blocked-uri": "self" } }), {
        ip: "198.51.100.222",
      }),
    );
    expect(blocked.status).toBe(429);
  });
});
