import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  buildIdempotencyKey,
  fetchFormData,
  fetchJson,
  fetchWithTimeout,
  missionApiUrl,
  missionStateStreamUrl,
  parseLiveStateStreamMessage,
  toDisplayError,
} from "./http";
import {
  continueMissionSpend,
  createApprovedSow,
  createMission,
  getMission,
  getMissionBuildArtifact,
  getMissionChainTrace,
  getMissionEvents,
  getMissionOutputFolderStatus,
  getMissionTokenUsage,
  getMissionWorkspaceDiff,
  getMissionWorkspaceFile,
  getMissionWorkspaceTree,
  listMissionBuildArtifacts,
  listMissions,
  openMissionOutputFolder,
  openMissionOutputInVsCode,
  resolveMissionQcBlock,
  startMissionPreview,
  stopMissionPreview,
  updateMissionMetadata,
  updateMissionStateWithVault,
} from "./missions";
import {
  createDiagnosticBundle,
  getGatewayHealth,
  getGatewayReadyState,
  getOperationsAgentIntegrations,
  getOperationsAgents,
  getOperationsSummary,
  listMissionAuditEvents,
  listMissionAuditReports,
  listOperationsAlerts,
  listOperationsEvents,
  listOperationsLogicNodes,
  listOperationsPodAssignments,
  listOperationsProjects,
  listProjectAuditEvents,
  pruneAuditTables,
  triggerBackup,
  updateAlertState,
} from "./operations";
import {
  approveKnowledgePack,
  getKnowledgePackRevisions,
  listKnowledgePacks,
  previewKnowledgePack,
  processKnowledgePackJobs,
  publishKnowledgePack,
  queryKnowledgePacks,
  revokeKnowledgePack,
  rollbackKnowledgePack,
  stageKnowledgePack,
  uploadKnowledgePack,
} from "./knowledge-packs";
import {
  approveReviewArtifact,
  createBuilderPreview,
  createBuilderWorkspaceReview,
  createPmFeatureContract,
  createRepoReview,
  createRepoZipReview,
  createWorkspaceReview,
  importRepoSource,
  importRepoZip,
  indexRepoImport,
  verifyReviewApproval,
} from "./repo";

function jsonResponse(body: unknown, status = 200, headers?: Record<string, string>): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...(headers ?? {}) },
  });
}

describe("api/http", () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
  });

  it("normalizes missionApiUrl with custom /v1 base and trailing slashes", async () => {
    expect(missionApiUrl("health")).toBe("/api/gateway/health");
    expect(missionApiUrl("/v1/missions")).toBe("/api/gateway/v1/missions");

    vi.stubEnv("NEXT_PUBLIC_API_PROXY_BASE_URL", "https://proxy.local/v1/");
    vi.resetModules();
    const customHttp = await import("./http");
    expect(customHttp.missionApiUrl("/v1/missions")).toBe("https://proxy.local/v1/missions");
    expect(customHttp.missionApiUrl("health")).toBe("https://proxy.local/v1/health");
  });

  it("builds stream URLs and validates live stream payloads", () => {
    expect(missionStateStreamUrl()).toBe("/api/gateway/v1/stream/state");
    expect(
      missionStateStreamUrl({ missionId: "m-1", includeAgentEvents: false }),
    ).toBe("/api/gateway/v1/stream/state?mission_id=m-1&include_agent_events=false");

    expect(parseLiveStateStreamMessage("null")).toBeNull();
    expect(parseLiveStateStreamMessage("42")).toBeNull();
    expect(parseLiveStateStreamMessage(JSON.stringify({ stream_id: "1-0" }))).toBeNull();
    expect(parseLiveStateStreamMessage("{bad")).toBeNull();
    expect(
      parseLiveStateStreamMessage(JSON.stringify({ stream_id: "1-0", event_type: "PING" })),
    ).toEqual({ stream_id: "1-0", event_type: "PING" });
  });

  it("builds idempotency keys with crypto.randomUUID and fallback", () => {
    const key = buildIdempotencyKey();
    expect(key).toMatch(/^mission-control-.+/);

    vi.stubGlobal("crypto", undefined);
    expect(buildIdempotencyKey()).toMatch(/^mission-control-\d+-[a-f0-9]+$/);
  });

  it("fetchWithTimeout applies no-store cache and clears timeout", async () => {
    const clearSpy = vi.spyOn(globalThis, "clearTimeout");
    fetchMock.mockResolvedValueOnce(jsonResponse({ ok: true }));
    const res = await fetchWithTimeout("/api/test", { timeoutMs: 2500 });
    expect(res.ok).toBe(true);
    expect(fetchMock.mock.calls[0]?.[1]?.cache).toBe("no-store");
    expect(clearSpy).toHaveBeenCalledTimes(1);
  });

  it("parses structured FactoryError, correlation headers, validation arrays, and normalized details", async () => {
    // Top-level FactoryError payload + correlation_id
    fetchMock.mockResolvedValueOnce(
      jsonResponse(
        {
          user_message: "Disk full.",
          recovery_action: "Free space.",
          error_code: "DISK_FULL",
          correlation_id: "corr-top",
        },
        507,
      ),
    );
    await expect(fetchJson("/api/disk")).rejects.toMatchObject({
      statusCode: 507,
      message: "Disk full.",
      recoveryAction: "Free space.",
      errorCode: "DISK_FULL",
      correlationId: "corr-top",
    });

    // x-request-id header fallback when body has no correlation_id
    fetchMock.mockResolvedValueOnce(
      jsonResponse({ detail: "Invalid x-api-key header" }, 401, {
        "x-request-id": "req-401",
      }),
    );
    await expect(fetchJson("/api/auth")).rejects.toMatchObject({
      statusCode: 401,
      errorCode: "MISSION_CONTROL_API_KEY_REQUIRED",
      correlationId: "req-401",
    });

    // Normalized "failed to fetch" detail and "orchestrator unavailable" detail
    fetchMock.mockResolvedValueOnce(
      jsonResponse({ detail: { message: "Gateway is unavailable" } }, 503),
    );
    await expect(fetchJson("/api/gw")).rejects.toMatchObject({
      statusCode: 503,
      errorCode: "LOCAL_RUNTIME_UNREACHABLE",
    });

    fetchMock.mockResolvedValueOnce(
      jsonResponse({ detail: "Orchestrator unavailable right now" }, 503),
    );
    await expect(fetchJson("/api/orch")).rejects.toMatchObject({
      statusCode: 503,
      errorCode: "ORCHESTRATOR_UNREACHABLE",
    });

    // Plain string detail
    fetchMock.mockResolvedValueOnce(jsonResponse({ detail: "Custom bad request" }, 400));
    await expect(fetchJson("/api/bad")).rejects.toMatchObject({
      statusCode: 400,
      message: "Custom bad request",
    });

    // FastAPI validation array (ignores malformed entries, slices to 4)
    fetchMock.mockResolvedValueOnce(
      jsonResponse(
        {
          detail: [
            null,
            { loc: ["body", "a"] },
            { loc: ["body", "f1"], msg: "required" },
            { msg: "global error" },
            { loc: ["query", "f3"], msg: "invalid" },
            { loc: ["body", "f4"], msg: "too short" },
            { loc: ["body", "f5"], msg: "ignored 5th" },
          ],
        },
        422,
      ),
    );
    await expect(fetchJson("/api/val")).rejects.toMatchObject({
      statusCode: 422,
      errorCode: "REQUEST_VALIDATION_FAILED",
      message:
        "Validation failed: body.f1: required; global error; query.f3: invalid; body.f4: too short",
    });

    // Empty validation array falls through to generic status message
    fetchMock.mockResolvedValueOnce(jsonResponse({ detail: [{ loc: ["a"] }] }, 422));
    await expect(fetchJson("/api/val-empty")).rejects.toMatchObject({
      statusCode: 422,
      message: "Request failed with status 422",
    });

    // Non-JSON 429, 500, and 404 bodies
    fetchMock.mockResolvedValueOnce(new Response("rate", { status: 429 }));
    await expect(fetchJson("/api/rl")).rejects.toMatchObject({
      statusCode: 429,
      errorCode: "RATE_LIMIT_EXCEEDED",
    });

    fetchMock.mockResolvedValueOnce(new Response("err", { status: 500 }));
    await expect(fetchJson("/api/500")).rejects.toMatchObject({
      statusCode: 500,
      errorCode: "UPSTREAM_SERVICE_ERROR",
    });

    fetchMock.mockResolvedValueOnce(new Response("nope", { status: 404 }));
    await expect(fetchJson("/api/404")).rejects.toMatchObject({
      statusCode: 404,
      message: "Request failed with status 404",
    });
  });

  it("handles caller AbortSignal both with and without AbortSignal.any", async () => {
    const controller = new AbortController();
    fetchMock.mockResolvedValueOnce(jsonResponse({ ok: true }));
    await expect(fetchJson("/api/sig", { signal: controller.signal })).resolves.toEqual({ ok: true });

    const originalAny = AbortSignal.any;
    Object.defineProperty(AbortSignal, "any", { value: undefined, configurable: true });
    try {
      const active = new AbortController();
      fetchMock.mockResolvedValueOnce(jsonResponse({ ok: 1 }));
      await expect(fetchJson("/api/sig2", { signal: active.signal })).resolves.toEqual({ ok: 1 });

      const aborted = new AbortController();
      aborted.abort();
      fetchMock.mockRejectedValueOnce(new DOMException("aborted", "AbortError"));
      await expect(fetchJson("/api/sig3", { signal: aborted.signal })).rejects.toMatchObject({
        statusCode: 408,
        errorCode: "LOCAL_RUNTIME_REQUEST_TIMEOUT",
      });
    } finally {
      Object.defineProperty(AbortSignal, "any", { value: originalAny, configurable: true });
    }
  });

  it("rethrows unrecognized errors and normalizes network errors in fetchJson", async () => {
    fetchMock.mockRejectedValueOnce(new Error("ECONNREFUSED"));
    await expect(fetchJson("/api/net")).rejects.toMatchObject({
      statusCode: 503,
      errorCode: "LOCAL_RUNTIME_UNREACHABLE",
    });

    const weird = new Error("unexpected syntax bug");
    fetchMock.mockRejectedValueOnce(weird);
    await expect(fetchJson("/api/weird")).rejects.toBe(weird);

    fetchMock.mockRejectedValueOnce("raw-string-error");
    await expect(fetchJson("/api/str")).rejects.toBe("raw-string-error");
  });

  it("fetchFormData handles success, ApiError, timeout, network, and unknown errors", async () => {
    const fd = new FormData();
    fd.append("file", "content");

    fetchMock.mockResolvedValueOnce(jsonResponse({ uploaded: true }));
    await expect(fetchFormData("/api/upload", fd)).resolves.toEqual({ uploaded: true });
    expect(fetchMock.mock.calls[0]?.[1]?.method).toBe("POST");

    fetchMock.mockResolvedValueOnce(jsonResponse({ detail: "Bad zip" }, 400));
    await expect(fetchFormData("/api/upload", fd)).rejects.toMatchObject({
      statusCode: 400,
      message: "Bad zip",
    });

    fetchMock.mockRejectedValueOnce(new DOMException("timed out", "TimeoutError"));
    await expect(fetchFormData("/api/upload", fd)).rejects.toMatchObject({
      statusCode: 408,
      errorCode: "LOCAL_RUNTIME_REQUEST_TIMEOUT",
    });

    fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    await expect(fetchFormData("/api/upload", fd)).rejects.toMatchObject({
      statusCode: 503,
      errorCode: "LOCAL_RUNTIME_UNREACHABLE",
    });

    const other = new Error("boom");
    fetchMock.mockRejectedValueOnce(other);
    await expect(fetchFormData("/api/upload", fd)).rejects.toBe(other);
  });

  it("toDisplayError covers ApiError, empty Error, and non-Error values", () => {
    expect(toDisplayError(new ApiError("Nope", 403))).toEqual({
      whatHappened: "Nope",
      whatYouCanDo: "Try again. If the problem persists, retry shortly.",
      errorCode: undefined,
    });
    expect(toDisplayError(new Error("")).whatHappened).toBe("An unexpected error occurred.");
    expect(toDisplayError("").whatHappened).toBe("An unexpected error occurred.");
    expect(toDisplayError(null).whatHappened).toBe("An unexpected error occurred.");
    expect(toDisplayError("oops").whatHappened).toBe("oops");
  });
});

describe("api/missions", () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("lists missions, fetches events/chain-trace/artifacts, and mutates missions", async () => {
    const controller = new AbortController();
    fetchMock.mockResolvedValueOnce(jsonResponse([{ mission_id: "m1" }]));
    expect(await listMissions(10)).toEqual([{ mission_id: "m1" }]);

    fetchMock.mockResolvedValueOnce(jsonResponse([{ event_id: "e1" }]));
    await getMissionEvents("m1", 25, controller.signal);
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/gateway/v1/missions/m1/events?limit=25",
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse({ mission_id: "m1" }));
    await getMissionChainTrace("m1", controller.signal);
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/gateway/v1/missions/m1/chain-trace",
      expect.objectContaining({ method: "GET" }),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse({ artifact_id: "a1" }));
    await getMissionBuildArtifact("m/1", "a/1");
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/gateway/v1/missions/m%2F1/build-artifacts/a%2F1",
      expect.objectContaining({ method: "GET" }),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse([{ artifact_id: "a1" }]));
    await listMissionBuildArtifacts("m1");
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/gateway/v1/missions/m1/build-artifacts?limit=25",
      expect.objectContaining({ method: "GET" }),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse({ sow_id: "sow-1" }));
    expect(await createApprovedSow({ feature_contract: { title: "App" } })).toEqual({
      sow_id: "sow-1",
    });

    fetchMock.mockResolvedValueOnce(jsonResponse({ mission_id: "m1" }));
    await createMission({ prompt: "hi" });
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/gateway/v1/missions",
      expect.objectContaining({ method: "POST" }),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse({ mission_id: "m1" }));
    await updateMissionMetadata("m1", { name: "Renamed" });
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/gateway/v1/missions/m1",
      expect.objectContaining({ method: "PATCH", body: JSON.stringify({ metadata: { name: "Renamed" } }) }),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse({ mission_id: "m1" }));
    await continueMissionSpend("m1");
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/gateway/v1/missions/m1/continue-spend",
      expect.objectContaining({ method: "POST" }),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse({ mission_id: "m1" }));
    await resolveMissionQcBlock("m1");
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/gateway/v1/missions/m1/resolve-qc-block",
      expect.objectContaining({ method: "POST", body: "{}" }),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse({ mission_id: "m1" }));
    await updateMissionStateWithVault({ mission_id: "m1", next_state: "RUNNING" } as never);
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/operator/mission-state",
      expect.objectContaining({ method: "POST" }),
    );
  });

  it("retries getMission on 404, stops when retries exhaust or aborted, and rethrows non-404", async () => {
    vi.useFakeTimers();

    // Immediate success
    fetchMock.mockResolvedValueOnce(jsonResponse({ mission_id: "m1" }));
    await expect(getMission("m1")).resolves.toEqual({ mission_id: "m1" });

    // 404 then success on retry
    fetchMock.mockResolvedValueOnce(jsonResponse({ detail: "not yet" }, 404));
    fetchMock.mockResolvedValueOnce(jsonResponse({ mission_id: "m2" }));
    const retryPromise = getMission("m2", 2);
    await vi.runAllTimersAsync();
    await expect(retryPromise).resolves.toEqual({ mission_id: "m2" });

    // Exhaust retries on persistent 404
    fetchMock.mockResolvedValueOnce(jsonResponse({ detail: "missing" }, 404));
    fetchMock.mockResolvedValueOnce(jsonResponse({ detail: "missing" }, 404));
    const exhaustPromise = getMission("m3", 1);
    const exhaustAssertion = expect(exhaustPromise).rejects.toMatchObject({ statusCode: 404 });
    await vi.runAllTimersAsync();
    await exhaustAssertion;

    // Abort during retry sleep
    const controller = new AbortController();
    fetchMock.mockResolvedValueOnce(jsonResponse({ detail: "missing" }, 404));
    const abortPromise = getMission("m4", 3, controller.signal);
    const abortAssertion = expect(abortPromise).rejects.toMatchObject({ statusCode: 404 });
    await Promise.resolve();
    await Promise.resolve();
    controller.abort();
    await abortAssertion;

    // Non-404 rethrows immediately
    fetchMock.mockResolvedValueOnce(jsonResponse({ detail: "Forbidden" }, 403));
    await expect(getMission("m5", 3)).rejects.toMatchObject({ statusCode: 403 });
  });

  it("handles local folder, vscode, and preview routes (ok and error paths)", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse({ missionId: "m1", exists: true }));
    expect(await getMissionOutputFolderStatus("m1")).toEqual({ missionId: "m1", exists: true });

    fetchMock.mockResolvedValueOnce(new Response("bad", { status: 500 }));
    await expect(getMissionOutputFolderStatus("m1")).rejects.toThrow(
      "Unable to read output folder status.",
    );

    fetchMock.mockResolvedValueOnce(jsonResponse({ opened: true }));
    expect(await openMissionOutputFolder("m1")).toEqual({ opened: true });

    fetchMock.mockResolvedValueOnce(jsonResponse({ error: "Denied" }, 403));
    await expect(openMissionOutputFolder("m1")).rejects.toThrow("Denied");

    fetchMock.mockResolvedValueOnce(jsonResponse({ opened: true }));
    expect(await openMissionOutputInVsCode("m1")).toEqual({ opened: true });

    fetchMock.mockResolvedValueOnce(new Response("bad", { status: 500 }));
    await expect(openMissionOutputInVsCode("m1")).rejects.toThrow(
      "Unable to open output folder in VS Code.",
    );

    fetchMock.mockResolvedValueOnce(jsonResponse({ sessionId: "s1", mode: "web" }));
    expect(await startMissionPreview("m1")).toEqual({ sessionId: "s1", mode: "web" });

    fetchMock.mockResolvedValueOnce(new Response("bad", { status: 500 }));
    await expect(startMissionPreview("m1")).rejects.toThrow("Unable to start live app preview.");

    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }));
    await expect(stopMissionPreview("m1")).resolves.toBeUndefined();

    fetchMock.mockResolvedValueOnce(new Response("bad", { status: 500 }));
    await expect(stopMissionPreview("m1")).rejects.toThrow("Unable to stop live app preview.");
  });

  // c4dc5066 Low #9 regression guard: null ONLY on ApiError 404, rethrow everything else.
  describe("c4dc5066 Low #9: nullable mission getters return null ONLY on 404", () => {
    const getters = [
      {
        name: "getMissionTokenUsage",
        call: () => getMissionTokenUsage("m-9", new AbortController().signal),
        payload: { total_tokens: 120 },
      },
      {
        name: "getMissionWorkspaceTree",
        call: () => getMissionWorkspaceTree("m-9"),
        payload: { files: ["src/index.ts"] },
      },
      {
        name: "getMissionWorkspaceFile",
        call: () => getMissionWorkspaceFile("m-9", "src/index.ts"),
        payload: { path: "src/index.ts", content: "export {};" },
      },
      {
        name: "getMissionWorkspaceDiff",
        call: () => getMissionWorkspaceDiff("m-9"),
        payload: { diff: "" },
      },
    ];

    for (const getter of getters) {
      it(`${getter.name} returns payload on 200 and null on 404`, async () => {
        fetchMock.mockResolvedValueOnce(jsonResponse(getter.payload));
        await expect(getter.call()).resolves.toEqual(getter.payload);

        fetchMock.mockResolvedValueOnce(jsonResponse({ detail: "Not found" }, 404));
        await expect(getter.call()).resolves.toBeNull();
      });

      for (const status of [401, 403, 500]) {
        it(`${getter.name} rethrows ApiError on HTTP ${status}`, async () => {
          fetchMock.mockResolvedValueOnce(jsonResponse({ detail: `err-${status}` }, status));
          await expect(getter.call()).rejects.toMatchObject({ statusCode: status });
        });
      }

      it(`${getter.name} rethrows network errors`, async () => {
        fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
        await expect(getter.call()).rejects.toMatchObject({
          statusCode: 503,
          errorCode: "LOCAL_RUNTIME_UNREACHABLE",
        });
      });
    }
  });
});

describe("api/operations", () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("covers all operations and maintenance endpoints", async () => {
    const controller = new AbortController();

    fetchMock.mockResolvedValueOnce(jsonResponse({ status: "ok" }));
    expect(await getGatewayHealth()).toEqual({ status: "ok" });

    fetchMock.mockResolvedValueOnce(jsonResponse({ ready: true }));
    expect(await getGatewayReadyState()).toEqual({ ready: true });

    fetchMock.mockResolvedValueOnce(jsonResponse({ detail: "down" }, 503));
    expect(await getGatewayReadyState()).toEqual({ ready: false, detail: "down" });

    fetchMock.mockRejectedValueOnce(new Error("raw failure"));
    expect(await getGatewayReadyState()).toEqual({
      ready: false,
      detail: "Readiness check failed.",
    });

    fetchMock.mockResolvedValueOnce(jsonResponse({ missions_total: 4 }));
    await getOperationsSummary();
    expect(fetchMock).toHaveBeenLastCalledWith("/api/gateway/v1/operations/summary", expect.anything());

    fetchMock.mockResolvedValueOnce(jsonResponse({ agents: [] }));
    await getOperationsAgents(undefined, controller.signal);
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/gateway/v1/operations/agents?mission_limit=1000&assignment_limit=1000&event_limit=300",
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse({ agents: [] }));
    await getOperationsAgents({ missionLimit: 5, assignmentLimit: 6, eventLimit: 7 });
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/gateway/v1/operations/agents?mission_limit=5&assignment_limit=6&event_limit=7",
      expect.anything(),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse({ integrations: [] }));
    await getOperationsAgentIntegrations();

    fetchMock.mockResolvedValueOnce(jsonResponse([]));
    await listOperationsEvents(50);

    fetchMock.mockResolvedValueOnce(jsonResponse([]));
    await listOperationsLogicNodes({ limit: 20, missionId: "m-1" }, controller.signal);
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/gateway/v1/operations/logicnodes?limit=20&mission_id=m-1",
      expect.anything(),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse([]));
    await listOperationsLogicNodes({ limit: 10 });
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/gateway/v1/operations/logicnodes?limit=10",
      expect.anything(),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse([]));
    await listOperationsPodAssignments(15);

    fetchMock.mockResolvedValueOnce(jsonResponse([]));
    await listOperationsProjects(12);

    fetchMock.mockResolvedValueOnce(jsonResponse([]));
    await listProjectAuditEvents({ projectId: "proj-1", limit: 30, missionId: "m-1" });
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/gateway/v1/operations/projects/proj-1/audit-events?limit=30&mission_id=m-1",
      expect.anything(),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse([]));
    await listProjectAuditEvents({ projectId: "proj-1", limit: 30 });
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/gateway/v1/operations/projects/proj-1/audit-events?limit=30",
      expect.anything(),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse([]));
    await listOperationsAlerts(10);

    fetchMock.mockResolvedValueOnce(jsonResponse({ alert_id: "a1", state: "resolved" }));
    await updateAlertState("a1", "resolved");

    fetchMock.mockResolvedValueOnce(jsonResponse({ total_rows_deleted: 0 }));
    await pruneAuditTables();
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/gateway/v1/maintenance/prune-audit",
      expect.objectContaining({ method: "POST" }),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse({ total_rows_deleted: 5 }));
    await pruneAuditTables(14);
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/gateway/v1/maintenance/prune-audit?retention_days=14",
      expect.objectContaining({ method: "POST" }),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse([]));
    await listMissionAuditReports("m-1", 20, controller.signal);
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/gateway/v1/missions/m-1/audit-reports?limit=20",
      expect.anything(),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse([]));
    await listMissionAuditEvents("m-1");
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/gateway/v1/missions/m-1/audit-events?limit=100",
      expect.anything(),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse({ bundle_path: "/tmp/diag.zip" }));
    await createDiagnosticBundle("m-1");
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/gateway/v1/maintenance/diagnostics?mission_id=m-1",
      expect.objectContaining({ method: "POST" }),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse({ bundle_path: "/tmp/diag.zip" }));
    await createDiagnosticBundle();
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/gateway/v1/maintenance/diagnostics",
      expect.objectContaining({ method: "POST" }),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse({ backup_path: "/tmp/backup.tar" }));
    await triggerBackup();
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/gateway/v1/maintenance/backup",
      expect.objectContaining({ method: "POST" }),
    );
  });
});

describe("api/knowledge-packs", () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("calls every knowledge-pack lifecycle endpoint with encoded params and bodies", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse({ catalog_dir: "/packs", count: 0, packs: [] }));
    await listKnowledgePacks();
    expect(fetchMock).toHaveBeenLastCalledWith("/api/gateway/v1/knowledge-packs", expect.anything());

    fetchMock.mockResolvedValueOnce(jsonResponse({ pack_key: "core/ts", revisions: [] }));
    await getKnowledgePackRevisions("core/ts");
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/gateway/v1/knowledge-packs/core%2Fts/revisions?scope=organization&owner=default",
      expect.anything(),
    );

    const postCases: Array<[string, () => Promise<unknown>, unknown]> = [
      ["/api/gateway/v1/knowledge-packs/preview", () => previewKnowledgePack({ pack_name: "ts" }), { pack_name: "ts" }],
      [
        "/api/gateway/v1/knowledge-packs/stage",
        () => stageKnowledgePack({ pack_name: "ts", idempotency_key: "k1" }),
        { pack_name: "ts", idempotency_key: "k1" },
      ],
      [
        "/api/gateway/v1/knowledge-packs/approve",
        () => approveKnowledgePack({ import_id: "i1", expected_digest: "d1" }),
        { import_id: "i1", expected_digest: "d1" },
      ],
      [
        "/api/gateway/v1/knowledge-packs/publish",
        () => publishKnowledgePack({ import_id: "i1", expected_generation: 1, expected_digest: "d1" }),
        { import_id: "i1", expected_generation: 1, expected_digest: "d1" },
      ],
      [
        "/api/gateway/v1/knowledge-packs/query",
        () => queryKnowledgePacks({ query: "retry", top_k: 3 }),
        { query: "retry", top_k: 3 },
      ],
      [
        "/api/gateway/v1/knowledge-packs/rollback",
        () => rollbackKnowledgePack({ pack_key: "ts", target_revision_id: "r1", expected_generation: 2, reason: "bug" }),
        { pack_key: "ts", target_revision_id: "r1", expected_generation: 2, reason: "bug" },
      ],
      [
        "/api/gateway/v1/knowledge-packs/revoke",
        () => revokeKnowledgePack({ pack_key: "ts", reason: "stale" }),
        { pack_key: "ts", reason: "stale" },
      ],
      ["/api/gateway/v1/knowledge-packs/jobs/process", () => processKnowledgePackJobs(), {}],
      [
        "/api/gateway/v1/knowledge-packs/upload",
        () => uploadKnowledgePack({ archive_b64: "AAAA", pack_name: "custom" }),
        { archive_b64: "AAAA", pack_name: "custom" },
      ],
    ];

    for (const [url, run, body] of postCases) {
      fetchMock.mockResolvedValueOnce(jsonResponse({ ok: true }));
      await run();
      expect(fetchMock).toHaveBeenLastCalledWith(
        url,
        expect.objectContaining({ method: "POST", body: JSON.stringify(body) }),
      );
    }
  });
});

describe("api/repo", () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("covers builder, PM contract, repo import/review/index, and review approval endpoints", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse({ plan: [] }));
    await createBuilderPreview({
      request: "Build API",
      view_mode: "web",
      requested_target_language: "rust",
    });
    expect(JSON.parse(String(fetchMock.mock.calls.at(-1)?.[1]?.body))).toEqual({
      request: "Build API",
      view_mode: "web",
      requested_target_language: "rust",
    });

    fetchMock.mockResolvedValueOnce(jsonResponse({ feature_contract: {} }));
    const controller = new AbortController();
    await createPmFeatureContract(
      { prompt: "Build CLI", requested_target_language: "go" },
      controller.signal,
    );
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/pm/feature-contract",
      expect.objectContaining({ method: "POST", signal: expect.any(AbortSignal) }),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse({ plan: [] }));
    await createBuilderWorkspaceReview({ request: "Review" });

    fetchMock.mockResolvedValueOnce(jsonResponse({ summary: "ok" }));
    await createRepoReview({ repository_url: "https://example.com/r" } as never);
    expect(fetchMock).toHaveBeenLastCalledWith("/api/repo/review", expect.anything());

    const fd = new FormData();
    fd.append("archive", "zip");
    fetchMock.mockResolvedValueOnce(jsonResponse({ workspace_id: "ws-1" }));
    await importRepoZip(fd);
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/repo/import",
      expect.objectContaining({ method: "POST", body: fd }),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse({ workspace_id: "ws-2" }));
    await importRepoSource({
      localPath: "/repo",
      gitUrl: "https://github.com/org/repo.git",
      ref: "main",
      displayName: "Demo",
      subdirectory: "src",
      maxFiles: 50,
    });
    expect(JSON.parse(String(fetchMock.mock.calls.at(-1)?.[1]?.body))).toEqual({
      local_path: "/repo",
      git_url: "https://github.com/org/repo.git",
      ref: "main",
      source_ref: "main",
      display_name: "Demo",
      subdirectory: "src",
      max_files: 50,
    });

    fetchMock.mockResolvedValueOnce(jsonResponse({ workspace_id: "ws-3" }));
    await importRepoSource({});
    expect(JSON.parse(String(fetchMock.mock.calls.at(-1)?.[1]?.body))).toEqual({});

    fetchMock.mockResolvedValueOnce(jsonResponse({ review: "ok" }));
    await createRepoZipReview(fd);
    expect(fetchMock).toHaveBeenLastCalledWith(
      "/api/repo/review",
      expect.objectContaining({ method: "POST", body: fd }),
    );

    fetchMock.mockResolvedValueOnce(jsonResponse({ review: "minimal" }));
    await createWorkspaceReview({ workspaceId: "ws-1" });
    expect(JSON.parse(String(fetchMock.mock.calls.at(-1)?.[1]?.body))).toEqual({
      workspace_id: "ws-1",
      subdirectory: "/",
      mission_type: "analyze",
      description: "",
    });

    fetchMock.mockResolvedValueOnce(jsonResponse({ review: "full" }));
    await createWorkspaceReview({
      workspaceId: "ws-1",
      subdirectory: "app",
      missionType: "port",
      targetLanguage: "go",
      description: "Port to Go",
      selectedFiles: [{ path: "app/main.py", overlay_action: "include" }],
      sourceRef: "v1.0",
      displayName: "Main",
      forkFromHead: true,
    });
    expect(JSON.parse(String(fetchMock.mock.calls.at(-1)?.[1]?.body))).toEqual({
      workspace_id: "ws-1",
      subdirectory: "app",
      mission_type: "port",
      target_language: "go",
      description: "Port to Go",
      fork_from_head: true,
      selected_files: [{ path: "app/main.py", overlay_action: "include" }],
      source_ref: "v1.0",
      display_name: "Main",
    });

    fetchMock.mockResolvedValueOnce(jsonResponse({ indexed: true }));
    await indexRepoImport({ workspace_id: "ws-1" } as never);
    expect(fetchMock).toHaveBeenLastCalledWith("/api/repo/index", expect.anything());

    fetchMock.mockResolvedValueOnce(jsonResponse({ approval_id: "ap-1" }));
    await approveReviewArtifact({ scope: "repo", fingerprint: "fp", summary: "ok" } as never);
    expect(fetchMock).toHaveBeenLastCalledWith("/api/review/approve", expect.anything());

    fetchMock.mockResolvedValueOnce(jsonResponse({ valid: true }));
    await verifyReviewApproval({
      scope: "repo",
      approvalId: "ap-1",
      fingerprint: "fp",
      receiptDigest: "dg",
    });
    expect(fetchMock).toHaveBeenLastCalledWith("/api/review/verify", expect.anything());
  });
});
