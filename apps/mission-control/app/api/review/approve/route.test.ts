import { afterEach, describe, expect, it, vi } from "vitest";

import {
  createOperatorSessionToken,
  OPERATOR_SESSION_COOKIE_NAME,
} from "../../../lib/server/operator-session";

describe("review approval route", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.resetModules();
    delete process.env.MISSION_CONTROL_ADMIN_KEY;
    delete process.env.MISSION_CONTROL_SESSION_SECRET;
    delete process.env.INTERNAL_SERVICE_API_KEY;
    delete process.env.ORCHESTRATOR_INTERNAL_BASE_URL;
    delete process.env.APPROVAL_HMAC_SECRET;
  });

  it("persists an approval receipt through orchestrator storage", async () => {
    process.env.MISSION_CONTROL_ADMIN_KEY = "mission-control-admin-secret";
    process.env.MISSION_CONTROL_SESSION_SECRET = "mission-control-session-secret";
    process.env.INTERNAL_SERVICE_API_KEY = "internal-test-key";
    process.env.ORCHESTRATOR_INTERNAL_BASE_URL = "http://orchestrator:8001";
    process.env.APPROVAL_HMAC_SECRET = "approval-hmac-secret";
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          approval_id: "repo-approval-f1234567890abcde",
          scope: "repo",
          fingerprint: "f1234567890abcdef",
          approved_at: "2026-03-29T00:00:00+00:00",
          summary: "Repository review approved for mission launch.",
          metadata: { request_id: "repo-review-001" },
          receipt_digest: "digest-001",
          storage_backend: "postgres",
          record_path: "orchestrator://review-approvals/repo-approval-f1234567890abcde",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);
    const { POST } = await import("./route");
    const cookie = `${OPERATOR_SESSION_COOKIE_NAME}=${createOperatorSessionToken()}`;

    const response = await POST(
      new Request("http://localhost/api/review/approve", {
        method: "POST",
        headers: { "Content-Type": "application/json", Cookie: cookie },
        body: JSON.stringify({
          scope: "repo",
          fingerprint: "f1234567890abcdef",
          summary: "Repository review approved for mission launch.",
          metadata: { request_id: "repo-review-001" },
        }),
      }),
    );

    expect(response.status).toBe(200);
    expect(fetchMock).toHaveBeenCalledWith(
      "http://orchestrator:8001/internal/review-approvals",
      expect.objectContaining({
        method: "POST",
        headers: expect.objectContaining({
          "Content-Type": "application/json",
          "x-api-key": "internal-test-key",
        }),
        cache: "no-store",
      }),
    );

    const payload = (await response.json()) as Record<string, string>;
    expect(payload.approval_id).toContain("repo-approval-");
    expect(payload.record_path).toBe(
      "orchestrator://review-approvals/repo-approval-f1234567890abcde",
    );
    expect(payload.storage_backend).toBe("postgres");
  });

  it("fails closed when the internal service key is missing", async () => {
    process.env.MISSION_CONTROL_ADMIN_KEY = "mission-control-admin-secret";
    process.env.MISSION_CONTROL_SESSION_SECRET = "mission-control-session-secret";
    process.env.APPROVAL_HMAC_SECRET = "approval-hmac-secret";
    const { POST } = await import("./route");
    const cookie = `${OPERATOR_SESSION_COOKIE_NAME}=${createOperatorSessionToken()}`;

    const response = await POST(
      new Request("http://localhost/api/review/approve", {
        method: "POST",
        headers: { "Content-Type": "application/json", Cookie: cookie },
        body: JSON.stringify({
          scope: "builder",
          fingerprint: "builder-fingerprint-1234",
          summary: "Approve builder launch.",
        }),
      }),
    );

    expect(response.status).toBe(503);
    const payload = (await response.json()) as { detail?: string };
    expect(payload.detail).toMatch(/INTERNAL_SERVICE_API_KEY/i);
  });

  it("reads persisted server-side delivery approval receipts via GET /api/review/approve", async () => {
    process.env.MISSION_CONTROL_ADMIN_KEY = "mission-control-admin-secret";
    process.env.MISSION_CONTROL_SESSION_SECRET = "mission-control-session-secret";
    process.env.INTERNAL_SERVICE_API_KEY = "internal-test-key";
    process.env.ORCHESTRATOR_INTERNAL_BASE_URL = "http://orchestrator:8001";
    process.env.APPROVAL_HMAC_SECRET = "approval-hmac-secret";

    const { computeApprovalHmacDigest } = await import("../../../lib/server/review-approvals");
    const fingerprint = "mission-1:art-1:generated_code:abcdef123456";
    const summary = "Accepted generated_code (art-1) for mission mission-1.";
    const approvedAt = "2026-12-27T00:00:00.000Z";
    const hmac = computeApprovalHmacDigest({
      scope: "delivery",
      fingerprint,
      summary,
      approvedAt,
    });

    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            approval_id: `delivery-approval-${fingerprint.slice(0, 24).toLowerCase()}`,
            scope: "delivery",
            fingerprint,
            summary,
            approved_at: approvedAt,
            expires_at: "2099-01-01T00:00:00.000Z",
            hmac_digest: hmac,
            receipt_digest: "digest-ok",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(new Response(JSON.stringify({ detail: "not found" }), { status: 404 }));
    vi.stubGlobal("fetch", fetchMock);

    const { GET } = await import("./route");
    const cookie = `${OPERATOR_SESSION_COOKIE_NAME}=${createOperatorSessionToken()}`;

    const found = await GET(
      new Request(
        `http://localhost/api/review/approve?scope=delivery&fingerprint=${encodeURIComponent(fingerprint)}`,
        { headers: { Cookie: cookie } },
      ),
    );
    expect(found.status).toBe(200);
    const foundJson = (await found.json()) as { approved: boolean; receipt?: { fingerprint: string } };
    expect(foundJson.approved).toBe(true);
    expect(foundJson.receipt?.fingerprint).toBe(fingerprint);

    const missing = await GET(
      new Request(
        `http://localhost/api/review/approve?scope=delivery&fingerprint=${encodeURIComponent(fingerprint)}`,
        { headers: { Cookie: cookie } },
      ),
    );
    expect(missing.status).toBe(200);
    await expect(missing.json()).resolves.toEqual({ approved: false, receipt: null });

    const badScope = await GET(
      new Request("http://localhost/api/review/approve?scope=invalid&fingerprint=123456789012", {
        headers: { Cookie: cookie },
      }),
    );
    expect(badScope.status).toBe(400);
  });
});
