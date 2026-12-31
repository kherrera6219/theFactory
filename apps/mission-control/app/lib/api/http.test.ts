import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, fetchJson } from "./http";

describe("http parseError RFC 9457 Problem Details support", () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("extracts top-level title, type, and instance fallback when detail is missing", async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          type: "https://thefactory.local/problems/sprint-disabled",
          title: "Sprint Board is currently disabled",
          instance: "req-rfc-9457-001",
        }),
        { status: 409, headers: { "Content-Type": "application/problem+json" } },
      ),
    );

    let caught: unknown;
    try {
      await fetchJson("/api/gateway/v1/projects/p1/sprints");
    } catch (err) {
      caught = err;
    }

    expect(caught).toBeInstanceOf(ApiError);
    expect(caught).toMatchObject({
      message: "Sprint Board is currently disabled",
      statusCode: 409,
      errorCode: "https://thefactory.local/problems/sprint-disabled",
      correlationId: "req-rfc-9457-001",
    });
  });

  it("ignores about:blank type and handles non-string detail while preserving instance correlationId", async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          type: "about:blank",
          title: "Bad Gateway Upstream",
          detail: { code: 502 },
          instance: "trace-inst-42",
        }),
        { status: 502, headers: { "Content-Type": "application/problem+json" } },
      ),
    );

    let caught: unknown;
    try {
      await fetchJson("/api/gateway/v1/health");
    } catch (err) {
      caught = err;
    }

    expect(caught).toBeInstanceOf(ApiError);
    expect((caught as ApiError).message).toBe("Bad Gateway Upstream");
    expect((caught as ApiError).errorCode).toBeUndefined();
    expect((caught as ApiError).correlationId).toBe("trace-inst-42");
  });

  it("attaches instance as correlationId fallback even when title and detail are absent", async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          type: "https://thefactory.local/problems/rate-limit",
          instance: "rl-inst-99",
        }),
        { status: 429, headers: { "Content-Type": "application/problem+json" } },
      ),
    );

    let caught: unknown;
    try {
      await fetchJson("/api/gateway/v1/missions");
    } catch (err) {
      caught = err;
    }

    expect(caught).toBeInstanceOf(ApiError);
    expect(caught).toMatchObject({
      statusCode: 429,
      errorCode: "RATE_LIMIT_EXCEEDED",
      correlationId: "rl-inst-99",
    });
  });
});
