import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { deleteVaultSlot, upsertVaultSlot } from "../../../lib/server/vault";
import { GET, POST } from "./route";

const fetchMock = vi.fn<typeof fetch>();
const ORIGINAL_BYPASS = process.env.MISSION_CONTROL_BYPASS_AUTH;
const ORIGINAL_SESSION_SECRET = process.env.MISSION_CONTROL_SESSION_SECRET;
const ORIGINAL_ADMIN_KEY = process.env.MISSION_CONTROL_ADMIN_KEY;

function context(path: string[]) {
  return { params: Promise.resolve({ path }) };
}

describe("gateway proxy route", () => {
  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
    process.env.MISSION_CONTROL_BYPASS_AUTH = "true";
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    if (ORIGINAL_BYPASS === undefined) {
      delete process.env.MISSION_CONTROL_BYPASS_AUTH;
    } else {
      process.env.MISSION_CONTROL_BYPASS_AUTH = ORIGINAL_BYPASS;
    }
    if (ORIGINAL_SESSION_SECRET === undefined) {
      delete process.env.MISSION_CONTROL_SESSION_SECRET;
    } else {
      process.env.MISSION_CONTROL_SESSION_SECRET = ORIGINAL_SESSION_SECRET;
    }
    if (ORIGINAL_ADMIN_KEY === undefined) {
      delete process.env.MISSION_CONTROL_ADMIN_KEY;
    } else {
      process.env.MISSION_CONTROL_ADMIN_KEY = ORIGINAL_ADMIN_KEY;
    }
  });

  it("rejects requests without an operator session, before contacting the backend", async () => {
    // Regression: this catch-all proxy handles nearly all backend traffic
    // (mission creation, /internal/* routes) and previously had no operator
    // session gate at all, unlike every sibling privileged route.
    delete process.env.MISSION_CONTROL_BYPASS_AUTH;
    delete process.env.MISSION_CONTROL_SESSION_SECRET;
    delete process.env.MISSION_CONTROL_ADMIN_KEY;

    const response = await GET(
      new Request("http://localhost/api/gateway/v1/missions"),
      context(["v1", "missions"]),
    );

    expect(response.status).toBe(503);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("forwards a successful upstream response with its status", async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    const response = await GET(
      new Request("http://localhost/api/gateway/health"),
      context(["health"]),
    );

    expect(response.status).toBe(200);
    await expect(response.json()).resolves.toEqual({ ok: true });
  });

  it("propagates a 404 from the backend instead of masking it as 200", async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "Mission not found." }), {
        status: 404,
        headers: { "Content-Type": "application/json" },
      }),
    );

    const response = await GET(
      new Request("http://localhost/api/gateway/v1/missions/missing"),
      context(["v1", "missions", "missing"]),
    );

    expect(response.status).toBe(404);
    await expect(response.json()).resolves.toEqual({ detail: "Mission not found." });
  });

  it("propagates a 500 from the backend", async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "boom" }), {
        status: 500,
        headers: { "Content-Type": "application/json" },
      }),
    );

    const response = await POST(
      new Request("http://localhost/api/gateway/v1/missions", { method: "POST", body: "{}" }),
      context(["v1", "missions"]),
    );

    expect(response.status).toBe(500);
  });

  it("returns 503 with a detail message when the backend is unreachable", async () => {
    fetchMock.mockRejectedValueOnce(new Error("ECONNREFUSED"));

    const response = await GET(
      new Request("http://localhost/api/gateway/health"),
      context(["health"]),
    );

    expect(response.status).toBe(503);
    const body = (await response.json()) as { detail?: string };
    expect(body.detail).toContain("Local runtime gateway is unavailable");
  });

  describe("mission-creation vault injection", () => {
    afterEach(async () => {
      await deleteVaultSlot("ACTIVE-LLM-ROUTE");
    });

    it("injects the operator's active LLM route alongside provider keys on mission creation", async () => {
      await upsertVaultSlot("ACTIVE-LLM-ROUTE", "anthropic", "active-route", "claude-opus-5-5");
      fetchMock.mockResolvedValueOnce(
        new Response(JSON.stringify({ mission_id: "mission-1" }), { status: 201 }),
      );

      await POST(
        new Request("http://localhost/api/gateway/v1/missions", {
          method: "POST",
          body: JSON.stringify({ prompt: "build a thing" }),
        }),
        context(["v1", "missions"]),
      );

      expect(fetchMock).toHaveBeenCalledTimes(1);
      const [, init] = fetchMock.mock.calls[0];
      const sentPayload = JSON.parse(new TextDecoder().decode(init?.body as ArrayBuffer)) as {
        metadata?: { vault?: Record<string, unknown> };
      };
      expect(sentPayload.metadata?.vault?.llm_provider).toBe("anthropic");
      expect(sentPayload.metadata?.vault?.llm_model).toBe("claude-opus-5-5");
    });

    it("omits llm_provider/llm_model when no active route is configured", async () => {
      fetchMock.mockResolvedValueOnce(
        new Response(JSON.stringify({ mission_id: "mission-1" }), { status: 201 }),
      );

      await POST(
        new Request("http://localhost/api/gateway/v1/missions", {
          method: "POST",
          body: JSON.stringify({ prompt: "build a thing" }),
        }),
        context(["v1", "missions"]),
      );

      const [, init] = fetchMock.mock.calls[0];
      const sentPayload = JSON.parse(new TextDecoder().decode(init?.body as ArrayBuffer)) as {
        metadata?: { vault?: Record<string, unknown> };
      };
      expect(sentPayload.metadata?.vault).not.toHaveProperty("llm_provider");
      expect(sentPayload.metadata?.vault).not.toHaveProperty("llm_model");
    });

    it("forwards AGENT-*-API-KEY provider keys and per-agent model overrides on mission creation", async () => {
      await upsertVaultSlot("AGENT-13-PODA-AUDIT-API-KEY", "gemini", "AIza-audit-123456", "gemini-4-carbon");
      await upsertVaultSlot("AGENT-01-PM-API-KEY", "gemini", "AIza-pm-123456", "gemini-4-tiered");
      fetchMock.mockResolvedValueOnce(
        new Response(JSON.stringify({ mission_id: "mission-2" }), { status: 201 }),
      );

      try {
        await POST(
          new Request("http://localhost/api/gateway/v1/missions", {
            method: "POST",
            body: JSON.stringify({ prompt: "build a game" }),
          }),
          context(["v1", "missions"]),
        );

        const [, init] = fetchMock.mock.calls[0];
        const sentPayload = JSON.parse(new TextDecoder().decode(init?.body as ArrayBuffer)) as {
          metadata?: { vault?: Record<string, unknown> };
        };
        // listVaultSlots() sorts by slot_id, so AGENT-01-PM-API-KEY is selected first.
        expect(sentPayload.metadata?.vault?.gemini_api_key).toBe("AIza-pm-123456");
        const routes = JSON.parse(String(sentPayload.metadata?.vault?.agent_routes_json ?? "{}")) as Record<
          string,
          { provider: string; model: string }
        >;
        expect(routes).toEqual({
          "AGENT-13-PODA-AUDIT": { provider: "gemini", model: "gemini-4-carbon" },
        });
      } finally {
        await deleteVaultSlot("AGENT-13-PODA-AUDIT-API-KEY");
        await deleteVaultSlot("AGENT-01-PM-API-KEY");
      }
    });

    it("rejects traversal and SSRF path segments with 400 before forwarding", async () => {
      const { GET } = await import("./route");
      const traversalRes = await GET(
        new Request("http://localhost/api/gateway/..%2Fetc%2Fpasswd", { method: "GET" }),
        context(["..", "etc", "passwd"]),
      );
      expect(traversalRes.status).toBe(400);

      const doubleSlashRes = await GET(
        new Request("http://localhost/api/gateway//evil.com", { method: "GET" }),
        context(["", "evil.com"]),
      );
      expect(doubleSlashRes.status).toBe(400);

      const externalOriginRes = await GET(
        new Request("http://localhost/api/gateway/https%3A%2F%2Fevil.com", { method: "GET" }),
        context(["https://evil.com"]),
      );
      expect(externalOriginRes.status).toBe(400);
      expect(fetchMock).not.toHaveBeenCalled();
    });

    it("returns 400 on invalid JSON for POST /v1/missions without forwarding", async () => {
      const response = await POST(
        new Request("http://localhost/api/gateway/v1/missions", {
          method: "POST",
          body: "{not-json",
        }),
        context(["v1", "missions"]),
      );
      expect(response.status).toBe(400);
      expect(fetchMock).not.toHaveBeenCalled();
    });

    it("injects ORCHESTRATOR_ADMIN_API_KEY for /v1/maintenance admin endpoints", async () => {
      const prevAdminKey = process.env.ORCHESTRATOR_ADMIN_API_KEY;
      process.env.ORCHESTRATOR_ADMIN_API_KEY = "admin-secret-xyz";
      await upsertVaultSlot("OPERATOR-API-KEY", "operator", "operator-only-key");
      fetchMock.mockResolvedValueOnce(
        new Response(JSON.stringify({ ok: true }), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
      );

      try {
        const response = await POST(
          new Request("http://localhost/api/gateway/v1/maintenance/diagnostics", {
            method: "POST",
          }),
          context(["v1", "maintenance", "diagnostics"]),
        );
        expect(response.status).toBe(200);
        const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
        const forwardedHeaders = new Headers(init.headers);
        expect(forwardedHeaders.get("x-api-key")).toBe("admin-secret-xyz");
      } finally {
        await deleteVaultSlot("OPERATOR-API-KEY");
        if (prevAdminKey === undefined) {
          delete process.env.ORCHESTRATOR_ADMIN_API_KEY;
        } else {
          process.env.ORCHESTRATOR_ADMIN_API_KEY = prevAdminKey;
        }
      }
    });

    it("returns 504 with structured payload when upstream request times out", async () => {
      const timeoutErr = new DOMException("The operation timed out.", "TimeoutError");
      fetchMock.mockRejectedValueOnce(timeoutErr);

      const response = await GET(
        new Request("http://localhost/api/gateway/v1/missions"),
        context(["v1", "missions"]),
      );

      expect(response.status).toBe(504);
      const body = (await response.json()) as {
        detail?: { error_code?: string; user_message?: string };
      };
      expect(body.detail?.error_code).toBe("GATEWAY_PROXY_TIMEOUT");
    });

    it("does not apply a proxy timeout signal to SSE stream routes", async () => {
      fetchMock.mockResolvedValueOnce(
        new Response("", {
          status: 200,
          headers: { "content-type": "text/event-stream" },
        }),
      );

      const req = new Request("http://localhost/api/gateway/v1/stream/state", {
        headers: { accept: "text/event-stream" },
      });
      const response = await GET(req, context(["v1", "stream", "state"]));

      expect(response.status).toBe(200);
      const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
      expect(init.signal).toBe(req.signal);
    });

    it("strips cookie and x-desktop-auth headers before forwarding upstream", async () => {
      fetchMock.mockResolvedValueOnce(
        new Response(JSON.stringify({ ok: true }), { status: 200 }),
      );

      await GET(
        new Request("http://localhost/api/gateway/health", {
          headers: {
            cookie: "mc_session=secret",
            "x-desktop-auth": "desktop-token",
            "x-custom": "keep",
          },
        }),
        context(["health"]),
      );

      const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
      const sentHeaders = new Headers(init.headers);
      expect(sentHeaders.get("cookie")).toBeNull();
      expect(sentHeaders.get("x-desktop-auth")).toBeNull();
      expect(sentHeaders.get("x-custom")).toBe("keep");
    });

    it("returns quietly without console.error when the client aborts the request", async () => {
      const controller = new AbortController();
      const errSpy = vi.spyOn(console, "error").mockImplementation(() => undefined);
      fetchMock.mockImplementationOnce(async () => {
        controller.abort();
        throw new DOMException("The operation was aborted.", "AbortError");
      });

      const response = await GET(
        new Request("http://localhost/api/gateway/v1/missions", { signal: controller.signal }),
        context(["v1", "missions"]),
      );

      expect(response.status).toBe(499);
      expect(errSpy).not.toHaveBeenCalled();
    });

    it("NEVER escalates HTTP 403 Forbidden to INTERNAL_SERVICE_API_KEY or ORCHESTRATOR_ADMIN_API_KEY", async () => {
      const prevInternal = process.env.INTERNAL_SERVICE_API_KEY;
      const prevAdmin = process.env.ORCHESTRATOR_ADMIN_API_KEY;
      process.env.INTERNAL_SERVICE_API_KEY = "internal-super-key";
      process.env.ORCHESTRATOR_ADMIN_API_KEY = "admin-super-key";
      vi.resetModules();

      try {
        const vault = await import("../../../lib/server/vault");
        await vault.upsertVaultSlot("OPERATOR-API-KEY", "operator", "operator-scoped-key");
        const { GET: freshGet } = await import("./route");
        fetchMock.mockResolvedValueOnce(
          new Response(JSON.stringify({ detail: "Forbidden for operator role" }), {
            status: 403,
            headers: { "content-type": "application/json" },
          }),
        );

        const response = await freshGet(
          new Request("http://localhost/api/gateway/v1/missions/other-tenant"),
          context(["v1", "missions", "other-tenant"]),
        );

        expect(response.status).toBe(403);
        expect(fetchMock).toHaveBeenCalledTimes(1);
        await vault.deleteVaultSlot("OPERATOR-API-KEY");
      } finally {
        if (prevInternal === undefined) delete process.env.INTERNAL_SERVICE_API_KEY;
        else process.env.INTERNAL_SERVICE_API_KEY = prevInternal;
        if (prevAdmin === undefined) delete process.env.ORCHESTRATOR_ADMIN_API_KEY;
        else process.env.ORCHESTRATOR_ADMIN_API_KEY = prevAdmin;
      }
    });
  });
});
