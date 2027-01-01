import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  OPERATOR_SESSION_COOKIE_NAME,
  createOperatorSessionToken,
} from "../../../lib/server/operator-session";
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

  describe("CTO review batches", () => {
    const path = ["v1", "missions", "m-1", "apply-review-comments"];
    const send = (body: string, segments = path) =>
      POST(
        new Request(`http://localhost/api/gateway/${segments.join("/")}`, { method: "POST", body }),
        context(segments),
      );

    it("sends the operator's keys over any caller-supplied vault, with the longer timeout", async () => {
      const timeout = vi.spyOn(AbortSignal, "timeout");
      await upsertVaultSlot("GEMINI-API-KEY", "gemini", "AIza-review-123456");
      fetchMock.mockResolvedValueOnce(new Response("{}", { status: 200 }));
      fetchMock.mockClear();
      try {
        await send(JSON.stringify({ comments: [], vault: { gemini_api_key: "forged" } }));
        const [, init] = fetchMock.mock.calls[0];
        const sent = JSON.parse(new TextDecoder().decode(init?.body as ArrayBuffer)) as {
          comments: unknown[];
          vault: Record<string, string>;
        };
        expect(sent.comments).toEqual([]);
        expect(sent.vault.gemini_api_key).toBe("AIza-review-123456");
        expect(timeout).toHaveBeenCalledWith(280_000);
      } finally {
        await deleteVaultSlot("GEMINI-API-KEY");
      }
    });

    it("rejects a malformed review and leaves other mission routes untouched", async () => {
      fetchMock.mockClear();
      expect((await send("[]")).status).toBe(400);
      expect((await send("{nope")).status).toBe(400);
      expect(fetchMock).not.toHaveBeenCalled();

      fetchMock.mockResolvedValueOnce(new Response("{}", { status: 200 }));
      await send("{}", ["v1", "missions", "m-1", "resolve-qc-block"]);
      expect(new TextDecoder().decode(fetchMock.mock.calls[0][1]?.body as ArrayBuffer)).toBe("{}");
    });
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

    it("uses redirect: manual and returns 3xx safely without leaking internal headers, cookies, CSP, or unsafe Location", async () => {
      fetchMock.mockResolvedValueOnce(
        new Response(null, {
          status: 302,
          headers: {
            location: "https://evil.example.com/capture",
            "set-cookie": "session=hijack; Path=/",
            "content-security-policy": "default-src *",
            "content-security-policy-report-only": "default-src *",
            "x-api-key": "leaked-internal-key",
            authorization: "Bearer secret",
          },
        }),
      );

      const response = await GET(
        new Request("http://localhost/api/gateway/v1/artifacts/1"),
        context(["v1", "artifacts", "1"]),
      );

      expect(response.status).toBe(302);
      const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
      expect(init.redirect).toBe("manual");
      expect(response.headers.get("location")).toBe("https://evil.example.com/capture");
      expect(response.headers.get("set-cookie")).toBeNull();
      expect(response.headers.get("content-security-policy")).toBeNull();
      expect(response.headers.get("content-security-policy-report-only")).toBeNull();
      expect(response.headers.get("x-api-key")).toBeNull();
      expect(response.headers.get("authorization")).toBeNull();

      fetchMock.mockResolvedValueOnce(
        new Response(null, {
          status: 302,
          headers: { location: "javascript:alert(1)" },
        }),
      );
      const unsafeLocRes = await GET(
        new Request("http://localhost/api/gateway/v1/artifacts/2"),
        context(["v1", "artifacts", "2"]),
      );
      expect(unsafeLocRes.status).toBe(302);
      expect(unsafeLocRes.headers.get("location")).toBeNull();

      fetchMock.mockResolvedValueOnce(
        new Response(null, {
          status: 307,
          headers: { location: "/v1/artifacts/3" },
        }),
      );
      const relLocRes = await GET(
        new Request("http://localhost/api/gateway/v1/artifacts/3"),
        context(["v1", "artifacts", "3"]),
      );
      expect(relLocRes.status).toBe(307);
      expect(relLocRes.headers.get("location")).toBe("/v1/artifacts/3");
    });

    it("strips Set-Cookie and Content-Security-Policy on normal upstream responses", async () => {
      fetchMock.mockResolvedValueOnce(
        new Response(JSON.stringify({ ok: true }), {
          status: 200,
          headers: {
            "content-type": "application/json",
            "set-cookie": "evil=1; Path=/",
            "content-security-policy": "script-src 'unsafe-inline'",
            "content-security-policy-report-only": "default-src *",
            "x-api-key": "should-not-leak",
          },
        }),
      );

      const response = await GET(
        new Request("http://localhost/api/gateway/v1/missions"),
        context(["v1", "missions"]),
      );

      expect(response.status).toBe(200);
      expect(response.headers.get("set-cookie")).toBeNull();
      expect(response.headers.get("content-security-policy")).toBeNull();
      expect(response.headers.get("content-security-policy-report-only")).toBeNull();
      expect(response.headers.get("x-api-key")).toBeNull();
    });

    it("does NOT fall back to INTERNAL_SERVICE_API_KEY in production when OPERATOR-API-KEY is missing", async () => {
      const fs = await import("node:fs");
      const os = await import("node:os");
      const path = await import("node:path");
      const prevInternal = process.env.INTERNAL_SERVICE_API_KEY;
      const prevEnv = process.env.ENVIRONMENT;
      const prevVaultPath = process.env.VAULT_DATA_PATH;
      const prevAdminKey = process.env.MISSION_CONTROL_ADMIN_KEY;
      const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), "tf-gw-prod-"));
      process.env.INTERNAL_SERVICE_API_KEY = "prod-internal-secret";
      process.env.ENVIRONMENT = "production";
      process.env.MISSION_CONTROL_SESSION_SECRET = "prod-session-secret";
      process.env.MISSION_CONTROL_ADMIN_KEY = "0123456789abcdef".repeat(4);
      process.env.VAULT_DATA_PATH = path.join(tempDir, "vault.json");
      delete process.env.MISSION_CONTROL_BYPASS_AUTH;
      vi.resetModules();

      try {
        const vault = await import("../../../lib/server/vault");
        vi.spyOn(vault, "getVaultSecret").mockResolvedValueOnce(null);
        const { GET: freshGet } = await import("./route");
        const token = createOperatorSessionToken(Date.now(), "operator");
        fetchMock.mockResolvedValueOnce(
          new Response(JSON.stringify({ ok: true }), { status: 200 }),
        );

        const response = await freshGet(
          new Request("http://localhost/api/gateway/v1/missions", {
            headers: { cookie: `${OPERATOR_SESSION_COOKIE_NAME}=${token}` },
          }),
          context(["v1", "missions"]),
        );

        expect(response.status).toBe(200);
        const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
        expect(new Headers(init.headers).get("x-api-key")).toBeNull();
      } finally {
        fs.rmSync(tempDir, { recursive: true, force: true });
        if (prevInternal === undefined) delete process.env.INTERNAL_SERVICE_API_KEY;
        else process.env.INTERNAL_SERVICE_API_KEY = prevInternal;
        if (prevEnv === undefined) delete process.env.ENVIRONMENT;
        else process.env.ENVIRONMENT = prevEnv;
        if (prevVaultPath === undefined) delete process.env.VAULT_DATA_PATH;
        else process.env.VAULT_DATA_PATH = prevVaultPath;
        if (prevAdminKey === undefined) delete process.env.MISSION_CONTROL_ADMIN_KEY;
        else process.env.MISSION_CONTROL_ADMIN_KEY = prevAdminKey;
      }
    });

    it("enforces operator session roles for admin/internal and mutating routes", async () => {
      delete process.env.MISSION_CONTROL_BYPASS_AUTH;
      process.env.MISSION_CONTROL_SESSION_SECRET = "rbac-test-secret";

      const viewerCookie = `${OPERATOR_SESSION_COOKIE_NAME}=${createOperatorSessionToken(Date.now(), "viewer")}`;
      const operatorCookie = `${OPERATOR_SESSION_COOKIE_NAME}=${createOperatorSessionToken(Date.now(), "operator")}`;
      const adminCookie = `${OPERATOR_SESSION_COOKIE_NAME}=${createOperatorSessionToken(Date.now(), "admin")}`;

      fetchMock.mockImplementation(
        async () => new Response(JSON.stringify({ ok: true }), { status: 200 }),
      );

      // Viewer: GET ok, POST 403, internal/maintenance 403
      expect(
        (
          await GET(
            new Request("http://localhost/api/gateway/v1/missions", {
              headers: { cookie: viewerCookie },
            }),
            context(["v1", "missions"]),
          )
        ).status,
      ).toBe(200);
      expect(
        (
          await POST(
            new Request("http://localhost/api/gateway/v1/missions", {
              method: "POST",
              headers: { cookie: viewerCookie },
              body: "{}",
            }),
            context(["v1", "missions"]),
          )
        ).status,
      ).toBe(403);
      expect(
        (
          await GET(
            new Request("http://localhost/api/gateway/internal/status", {
              headers: { cookie: viewerCookie },
            }),
            context(["internal", "status"]),
          )
        ).status,
      ).toBe(403);

      // Operator: POST ok, internal/maintenance 403 (including %69nternal!)
      expect(
        (
          await POST(
            new Request("http://localhost/api/gateway/v1/missions", {
              method: "POST",
              headers: { cookie: operatorCookie },
              body: JSON.stringify({ prompt: "hi" }),
            }),
            context(["v1", "missions"]),
          )
        ).status,
      ).toBe(200);
      expect(
        (
          await GET(
            new Request("http://localhost/api/gateway/v1/maintenance/health", {
              headers: { cookie: operatorCookie },
            }),
            context(["v1", "maintenance", "health"]),
          )
        ).status,
      ).toBe(403);
      expect(
        (
          await GET(
            new Request("http://localhost/api/gateway/%69nternal/secret", {
              headers: { cookie: operatorCookie },
            }),
            context(["%69nternal", "secret"]),
          )
        ).status,
      ).toBe(403);

      // Admin: internal & maintenance allowed
      expect(
        (
          await GET(
            new Request("http://localhost/api/gateway/internal/status", {
              headers: { cookie: adminCookie },
            }),
            context(["internal", "status"]),
          )
        ).status,
      ).toBe(200);
      expect(
        (
          await GET(
            new Request("http://localhost/api/gateway/v1/maintenance/health", {
              headers: { cookie: adminCookie },
            }),
            context(["v1", "maintenance", "health"]),
          )
        ).status,
      ).toBe(200);
    });

    it("rejects encoded/double-encoded traversal and malformed encodings before forwarding", async () => {
      for (const badSegments of [
        ["%2e%2e", "etc", "passwd"],
        ["%252e%252e", "etc"],
        ["foo%2fbar"],
        ["%E0%A4%A"],
        ["v1", "bad%00seg"],
      ]) {
        const res = await GET(
          new Request("http://localhost/api/gateway/test"),
          context(badSegments),
        );
        expect(res.status).toBe(400);
      }
      expect(fetchMock).not.toHaveBeenCalled();
    });

    it("ignores spoofed Accept: text/event-stream on non-SSE routes while exempting known SSE endpoints", async () => {
      fetchMock.mockImplementation(
        async () => new Response("ok", { status: 200 }),
      );

      const spoofReq = new Request("http://localhost/api/gateway/v1/missions", {
        headers: { accept: "text/event-stream" },
      });
      await GET(spoofReq, context(["v1", "missions"]));
      const [, spoofInit] = fetchMock.mock.calls[0] as [string, RequestInit];
      expect(spoofInit.signal).not.toBe(spoofReq.signal);

      const sseReq = new Request("http://localhost/api/gateway/v1/missions/m1/state-events");
      await GET(sseReq, context(["v1", "missions", "m1", "state-events"]));
      const [, sseInit] = fetchMock.mock.calls[1] as [string, RequestInit];
      expect(sseInit.signal).toBe(sseReq.signal);
    });
  });
});
