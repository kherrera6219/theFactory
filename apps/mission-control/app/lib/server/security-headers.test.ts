// @vitest-environment node
import { describe, expect, it } from "vitest";

// @ts-expect-error -- next.config.mjs is plain ESM without generated .d.ts declarations
import nextConfig from "../../../next.config.mjs";

type HeaderEntry = { key: string; value: string };
type HeaderRule = { source: string; headers: HeaderEntry[] };

describe("Next.js security headers", () => {
  it("sets a complete baseline CSP and hardening headers on non-preview routes", async () => {
    const config = nextConfig as { headers?: () => Promise<HeaderRule[]> };
    expect(typeof config.headers).toBe("function");
    const rules = await config.headers!();
    expect(rules.length).toBeGreaterThanOrEqual(1);

    const primary = rules[0];
    expect(primary.source).toContain("api/local/preview/");

    const headerMap = new Map(primary.headers.map((h: HeaderEntry) => [h.key.toLowerCase(), h.value]));
    expect(headerMap.get("x-content-type-options")).toBe("nosniff");
    expect(headerMap.get("x-frame-options")).toBe("DENY");
    expect(headerMap.get("referrer-policy")).toBe("strict-origin-when-cross-origin");
    expect(headerMap.get("permissions-policy")).toBe("camera=(), microphone=(), geolocation=()");

    const csp = headerMap.get("content-security-policy") ?? "";
    expect(csp).toContain("default-src 'self'");
    expect(csp).toContain("object-src 'none'");
    expect(csp).toContain("base-uri 'self'");
    expect(csp).toContain("form-action 'self'");
    expect(csp).toContain("frame-ancestors 'none'");
    expect(csp).toContain("frame-src 'self'");
  });
});
