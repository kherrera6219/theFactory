// @vitest-environment node
import { NextRequest } from "next/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { buildAppCsp, proxy } from "../../../proxy";

describe("proxy per-request nonce CSP", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("uses nonce + strict-dynamic without unsafe-inline or unsafe-eval in production", () => {
    const csp = buildAppCsp("abc123nonce==", true);
    const scriptDirective = csp
      .split(";")
      .map((part) => part.trim())
      .find((part) => part.startsWith("script-src "));

    expect(scriptDirective).toBe("script-src 'self' 'nonce-abc123nonce==' 'strict-dynamic'");
    expect(scriptDirective).not.toContain("'unsafe-inline'");
    expect(scriptDirective).not.toContain("'unsafe-eval'");
    const connectDirective = csp
      .split(";")
      .map((part) => part.trim())
      .find((part) => part.startsWith("connect-src "));
    expect(connectDirective).toBe("connect-src 'self'");
    expect(connectDirective).not.toContain("localhost");
    expect(connectDirective).not.toContain("127.0.0.1");
    expect(csp).toContain("object-src 'none'");
    expect(csp).toContain("frame-ancestors 'none'");

    const devCsp = buildAppCsp("abc123nonce==", false);
    expect(devCsp).toContain("connect-src 'self' http://localhost:* http://127.0.0.1:* ws://localhost:* ws://127.0.0.1:*");
  });

  it("attaches a unique per-request nonce CSP to non-preview responses", () => {
    vi.stubEnv("NODE_ENV", "production");
    vi.stubEnv("OPERATOR_SESSION_BYPASS", "true");

    const req1 = new NextRequest("http://127.0.0.1:3100/chat", {
      headers: { host: "127.0.0.1:3100" },
    });
    const req2 = new NextRequest("http://127.0.0.1:3100/missions", {
      headers: { host: "127.0.0.1:3100" },
    });

    const res1 = proxy(req1);
    const res2 = proxy(req2);

    const csp1 = res1.headers.get("content-security-policy") ?? "";
    const csp2 = res2.headers.get("content-security-policy") ?? "";
    expect(csp1).toContain("'strict-dynamic'");
    expect(csp1).not.toBe(csp2);

    const match1 = csp1.match(/'nonce-([^']+)'/);
    expect(match1).not.toBeNull();
    expect(res1.headers.get("x-middleware-request-x-nonce")).toBe(match1?.[1]);
    expect(res1.headers.get("x-middleware-request-content-security-policy")).toBe(csp1);
  });

  it("skips app CSP on /api/local/preview/ paths so sandboxed PREVIEW_CSP applies", () => {
    vi.stubEnv("NODE_ENV", "production");
    vi.stubEnv("OPERATOR_SESSION_BYPASS", "true");

    const token = "a".repeat(64);
    const req = new NextRequest(
      `http://127.0.0.1:3100/api/local/preview/${token}/mission-123/index.html`,
      { headers: { host: "127.0.0.1:3100", "sec-fetch-site": "cross-site" } },
    );
    const res = proxy(req);
    expect(res.headers.get("content-security-policy")).toBeNull();
  });
});
