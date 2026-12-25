import { afterEach, describe, expect, it, vi } from "vitest";

import {
  fetchUpstreamWithTimeout,
  isUpstreamTimeoutError,
  upstreamErrorResponse,
  UpstreamTimeoutError,
} from "./upstream-fetch";

describe("upstream-fetch", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    vi.resetModules();
    delete process.env.MISSION_CONTROL_BYPASS_AUTH;
    delete process.env.INTERNAL_SERVICE_API_KEY;
    delete process.env.ORCHESTRATOR_INTERNAL_BASE_URL;
    delete process.env.APPROVAL_HMAC_SECRET;
  });

  it("returns the upstream response and clears the timer on success", async () => {
    const clearTimeoutSpy = vi.spyOn(globalThis, "clearTimeout");
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    const response = await fetchUpstreamWithTimeout("http://orchestrator:8101/internal/health", {
      method: "GET",
      headers: { "x-api-key": "test-key" },
      cache: "no-store",
      timeoutMs: 5_000,
    });

    expect(response.status).toBe(200);
    await expect(response.json()).resolves.toEqual({ ok: true });
    expect(fetchMock).toHaveBeenCalledWith(
      "http://orchestrator:8101/internal/health",
      expect.objectContaining({
        method: "GET",
        headers: { "x-api-key": "test-key" },
        cache: "no-store",
        signal: expect.any(AbortSignal),
      }),
    );
    expect(clearTimeoutSpy).toHaveBeenCalled();
  });

  it("aborts and throws UpstreamTimeoutError -> 504 when upstream stalls past timeoutMs", async () => {
    vi.useFakeTimers();
    const fetchMock = vi.fn((_url: string, init?: RequestInit) => {
      return new Promise<Response>((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () => {
          reject(new DOMException("The operation was aborted.", "AbortError"));
        });
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    const pending = fetchUpstreamWithTimeout("http://orchestrator.internal:8101/internal/workspaces", {
      method: "POST",
      timeoutMs: 250,
    });
    // Attach rejection handler before advancing timers so Node does not flag an unhandled rejection.
    const caught = pending.catch((err) => err);

    await vi.advanceTimersByTimeAsync(250);
    const error = await caught;

    expect(error).toBeInstanceOf(UpstreamTimeoutError);
    expect(isUpstreamTimeoutError(error)).toBe(true);

    const response = upstreamErrorResponse(error, "Unable to reach repository workspace service.");
    expect(response.status).toBe(504);
    const body = (await response.json()) as { detail: string };
    expect(body).toEqual({ detail: "Upstream service timed out." });
    expect(body.detail).not.toContain("orchestrator.internal");
    expect(body.detail).not.toContain("8101");
  });

  it("maps transport errors to sanitized 502 without leaking internal URLs or stack details", async () => {
    const rawTransportError = new TypeError(
      "fetch failed: connect ECONNREFUSED 10.244.0.19:8101 at http://orchestrator.internal:8101/internal/review-approvals",
    );
    const fetchMock = vi.fn().mockRejectedValue(rawTransportError);
    vi.stubGlobal("fetch", fetchMock);

    let capturedError: unknown = null;
    try {
      await fetchUpstreamWithTimeout("http://orchestrator.internal:8101/internal/review-approvals", {
        method: "POST",
        timeoutMs: 1_000,
      });
    } catch (error) {
      capturedError = error;
    }

    expect(capturedError).toBe(rawTransportError);
    expect(isUpstreamTimeoutError(capturedError)).toBe(false);

    const response = upstreamErrorResponse(
      capturedError,
      "Unable to persist review approval record.",
    );
    expect(response.status).toBe(502);
    const body = (await response.json()) as { detail: string };
    expect(body).toEqual({ detail: "Unable to persist review approval record." });
    expect(body.detail).not.toContain("10.244.0.19");
    expect(body.detail).not.toContain("orchestrator.internal");
    expect(body.detail).not.toContain("ECONNREFUSED");
    expect(body.detail).not.toContain("8101");
  });

  it("detects nested timeout causes on transport errors as 504 timeouts", async () => {
    const cause = Object.assign(new Error("connect timeout"), { code: "UND_ERR_CONNECT_TIMEOUT" });
    const wrapped = new TypeError("fetch failed", { cause });

    expect(isUpstreamTimeoutError(wrapped)).toBe(true);
    const response = upstreamErrorResponse(wrapped, "Fallback message.");
    expect(response.status).toBe(504);
    await expect(response.json()).resolves.toEqual({ detail: "Upstream service timed out." });
  });

  it("forwards external AbortSignal cancellation and clears timeout timer", async () => {
    const externalController = new AbortController();
    const clearTimeoutSpy = vi.spyOn(globalThis, "clearTimeout");
    const fetchMock = vi.fn((_url: string, init?: RequestInit) => {
      return new Promise<Response>((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () => {
          reject(new DOMException("Client aborted.", "AbortError"));
        });
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    const pending = fetchUpstreamWithTimeout("http://orchestrator:8101/internal/workspaces", {
      signal: externalController.signal,
      timeoutMs: 30_000,
    });
    externalController.abort();

    await expect(pending).rejects.toThrow("Client aborted.");
    expect(clearTimeoutSpy).toHaveBeenCalled();
  });

  it("wires sanitized 502 and 504 responses through API routes without leaking internal URLs", async () => {
    process.env.MISSION_CONTROL_BYPASS_AUTH = "true";
    process.env.INTERNAL_SERVICE_API_KEY = "unit-internal-key";
    process.env.ORCHESTRATOR_INTERNAL_BASE_URL = "http://secret-internal-host:8101";
    process.env.APPROVAL_HMAC_SECRET = "unit-hmac-secret";

    const transportError = new TypeError(
      "connect ECONNREFUSED http://secret-internal-host:8101/internal/review-approvals",
    );
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(transportError));

    const { POST: approvePost } = await import("../../api/review/approve/route");
    const res502 = await approvePost(
      new Request("http://localhost/api/review/approve", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          scope: "repo",
          fingerprint: "f1234567890abcdef",
          summary: "Approve repo review.",
        }),
      }),
    );

    expect(res502.status).toBe(502);
    const body502 = (await res502.json()) as { detail: string };
    expect(body502.detail).toBe("Unable to persist review approval record.");
    expect(body502.detail).not.toContain("secret-internal-host");
    expect(body502.detail).not.toContain("ECONNREFUSED");

    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new DOMException("The operation was aborted.", "AbortError")),
    );
    const res504 = await approvePost(
      new Request("http://localhost/api/review/approve", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          scope: "repo",
          fingerprint: "f1234567890abcdef",
          summary: "Approve repo review.",
        }),
      }),
    );
    expect(res504.status).toBe(504);
    await expect(res504.json()).resolves.toEqual({ detail: "Upstream service timed out." });
  });
});
