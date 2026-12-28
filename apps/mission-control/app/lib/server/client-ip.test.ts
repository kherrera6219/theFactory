// @vitest-environment node
import { afterEach, describe, expect, it } from "vitest";

import {
  extractClientIp,
  isTrustProxyHeadersEnabled,
  sanitizeClientIpForKey,
} from "./client-ip";

describe("client-ip helper", () => {
  afterEach(() => {
    delete process.env.MISSION_CONTROL_TRUST_PROXY_HEADERS;
  });

  it("ignores proxy headers by default and returns direct", () => {
    expect(isTrustProxyHeadersEnabled()).toBe(false);
    const req = new Request("http://localhost/api/session/unlock", {
      headers: {
        "x-forwarded-for": "1.2.3.4, 5.6.7.8",
        "x-real-ip": "9.9.9.9",
      },
    });
    expect(extractClientIp(req)).toBe("direct");
  });

  it("uses rightmost X-Forwarded-For hop when MISSION_CONTROL_TRUST_PROXY_HEADERS=true", () => {
    process.env.MISSION_CONTROL_TRUST_PROXY_HEADERS = "true";
    expect(isTrustProxyHeadersEnabled()).toBe(true);

    const req = new Request("http://localhost/api/session/unlock", {
      headers: {
        "x-forwarded-for": "198.51.100.1, 203.0.113.55",
      },
    });
    expect(extractClientIp(req)).toBe("203.0.113.55");

    const realIpReq = new Request("http://localhost/api/session/unlock", {
      headers: { "x-real-ip": "2001:DB8::1" },
    });
    expect(extractClientIp(realIpReq)).toBe("2001:db8::1");

    const noHeadersReq = new Request("http://localhost/api/session/unlock");
    expect(extractClientIp(noHeadersReq)).toBe("direct");
  });

  it("sanitizes unsafe IP strings before Redis key interpolation", () => {
    expect(sanitizeClientIpForKey("203.0.113.10")).toBe("203.0.113.10");
    expect(sanitizeClientIpForKey("")).toBe("direct");
    expect(sanitizeClientIpForKey("direct")).toBe("direct");
    const injected = sanitizeClientIpForKey("1.2.3.4\r\nFLUSHALL\r\n");
    expect(injected).toMatch(/^h_[0-9a-f]{24}$/);
    expect(injected).not.toContain("\r");
    expect(injected).not.toContain("FLUSHALL");
  });
});
