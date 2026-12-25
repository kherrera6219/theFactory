import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { copyToClipboard } from "./clipboard";
import {
  electronCheckLatestRelease,
  electronClose,
  electronGenerateDiagnostics,
  electronGetAppVersion,
  electronMaximize,
  electronMinimize,
  electronShowOpenDialog,
  electronShowSaveDialog,
  electronUpdateTray,
  isElectron,
  shellOpenArtifactDir,
} from "./electron-bridge";
import { downloadCsv, downloadJson, missionsToCsvRows } from "./export";
import { computeLineDiff, parseMultiFileBundle, sanitizeVirtualPath } from "./file-tree";
import {
  ETA_BY_STATE,
  formatDateTime,
  formatPercent,
  formatTime,
  humanizeState,
  isTerminalState,
  normalizeState,
  PROGRESS_BY_STATE,
} from "./format";
import { GLOSSARY } from "./glossary";
import {
  createProjectDecision,
  exportProjectDecisionsBundle,
  fetchProjectAcceptedVersions,
  fetchProjectDecisions,
  formatVersionRestoreSummary,
  partitionProjectDecisions,
  restoreProjectAcceptedVersion,
  updateProjectDecision,
} from "./project-decisions";
import {
  isVisualSignoffSeparateFromBehavior,
  summarizeWorkflowReplay,
} from "./prototype-workflow";
import {
  clampNumber,
  isAllowedLocalApiBase,
  safeJsonParse,
  sanitizeErrorForDisplay,
  sanitizeUserText,
  stripControlChars,
} from "./security";
import { TEMPLATE_CATALOG } from "./template-catalog";
import { useLastRefreshed } from "./use-last-refreshed";

describe("clipboard", () => {
  const originalDescriptor = Object.getOwnPropertyDescriptor(globalThis, "window");

  afterEach(() => {
    if (originalDescriptor) {
      Object.defineProperty(globalThis, "window", originalDescriptor);
    }
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("returns false during SSR when window is undefined", async () => {
    vi.stubGlobal("window", undefined);
    expect(await copyToClipboard("hello")).toBe(false);
  });

  it("uses navigator.clipboard when available in a secure context", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(window, "isSecureContext", { value: true, configurable: true });
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });

    expect(await copyToClipboard("secret-free")).toBe(true);
    expect(writeText).toHaveBeenCalledWith("secret-free");
  });

  it("falls back to execCommand when navigator.clipboard rejects", async () => {
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const writeText = vi.fn().mockRejectedValue(new Error("denied"));
    Object.defineProperty(window, "isSecureContext", { value: true, configurable: true });
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    const execCommand = vi.fn().mockReturnValue(true);
    Object.defineProperty(document, "execCommand", { value: execCommand, configurable: true });

    expect(await copyToClipboard("fallback-text")).toBe(true);
    expect(warnSpy).toHaveBeenCalledTimes(1);
    expect(execCommand).toHaveBeenCalledWith("copy");
  });

  it("uses execCommand fallback in insecure contexts and returns false if it fails or throws", async () => {
    Object.defineProperty(window, "isSecureContext", { value: false, configurable: true });
    const execCommand = vi.fn().mockReturnValue(false);
    Object.defineProperty(document, "execCommand", { value: execCommand, configurable: true });
    expect(await copyToClipboard("insecure")).toBe(false);

    const errSpy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    execCommand.mockImplementation(() => {
      throw new Error("unsupported");
    });
    expect(await copyToClipboard("throws")).toBe(false);
    expect(errSpy).toHaveBeenCalledTimes(1);
  });
});

describe("export", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("downloadJson appends .json when missing, clicks anchor, and revokes object URL", async () => {
    const createObjectURL = vi.fn().mockReturnValue("blob:json-1");
    const revokeObjectURL = vi.fn();
    Object.defineProperty(URL, "createObjectURL", { value: createObjectURL, configurable: true });
    Object.defineProperty(URL, "revokeObjectURL", { value: revokeObjectURL, configurable: true });
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);

    downloadJson({ ok: true }, "report");
    downloadJson({ ok: false }, "already.json");

    expect(createObjectURL).toHaveBeenCalledTimes(2);
    expect(clickSpy).toHaveBeenCalledTimes(2);
    const firstBlob = createObjectURL.mock.calls[0]?.[0] as Blob;
    expect(firstBlob.type).toBe("application/json");
    expect(await firstBlob.text()).toBe('{\n  "ok": true\n}');

    vi.advanceTimersByTime(1000);
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:json-1");
  });

  it("downloadCsv skips empty arrays and escapes embedded commas/quotes/nulls", async () => {
    const createObjectURL = vi.fn().mockReturnValue("blob:csv-1");
    const revokeObjectURL = vi.fn();
    Object.defineProperty(URL, "createObjectURL", { value: createObjectURL, configurable: true });
    Object.defineProperty(URL, "revokeObjectURL", { value: revokeObjectURL, configurable: true });
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);

    downloadCsv([], "empty");
    expect(createObjectURL).not.toHaveBeenCalled();

    downloadCsv([{ name: 'Alpha, "Beta"', note: null }], "rows");
    downloadCsv([{ name: "Gamma" }], "rows.csv");
    expect(clickSpy).toHaveBeenCalledTimes(2);
    const csvBlob = createObjectURL.mock.calls[0]?.[0] as Blob;
    expect(csvBlob.type).toBe("text/csv");
    expect(await csvBlob.text()).toBe('name,note\n"Alpha, \\"Beta\\"",""');
  });

  it("missionsToCsvRows flattens populated and sparse mission records", () => {
    expect(
      missionsToCsvRows([
        {
          mission_id: "m-1",
          metadata: { name: "Lunar Tactics" },
          state: "COMPLETE",
          mission_type: "BUILD",
          depth_mode: "DEEP",
          output_mode: "WORKSPACE",
          data_classification: "INTERNAL",
          created_at: "2026-12-25T00:00:00Z",
        },
        {
          mission_id: "m-2",
          state: "RUNNING",
          created_at: "2026-12-25T01:00:00Z",
        },
      ]),
    ).toEqual([
      {
        mission_id: "m-1",
        name: "Lunar Tactics",
        state: "COMPLETE",
        mission_type: "BUILD",
        depth_mode: "DEEP",
        output_mode: "WORKSPACE",
        data_classification: "INTERNAL",
        created_at: "2026-12-25T00:00:00Z",
      },
      {
        mission_id: "m-2",
        name: "",
        state: "RUNNING",
        mission_type: "",
        depth_mode: "",
        output_mode: "",
        data_classification: "",
        created_at: "2026-12-25T01:00:00Z",
      },
    ]);
  });
});

describe("glossary & template-catalog", () => {
  it("defines non-empty glossary entries for core phases and terms", () => {
    for (const key of ["INTAKE", "GATING", "ROUTING", "EXECUTION", "VERIFICATION", "DELIVERY", "AUDIT", "RQCA", "LogicNode"]) {
      expect(GLOSSARY[key]?.term.length).toBeGreaterThan(0);
      expect(GLOSSARY[key]?.definition.length).toBeGreaterThan(0);
    }
  });

  it("has unique template IDs with validated starter kits providing prompts", () => {
    const ids = TEMPLATE_CATALOG.map((t) => t.id);
    expect(new Set(ids).size).toBe(ids.length);
    for (const item of TEMPLATE_CATALOG) {
      expect(item.title.length).toBeGreaterThan(0);
      expect(item.category.length).toBeGreaterThan(0);
      expect(item.summary.length).toBeGreaterThan(0);
      if (item.validated) {
        expect(item.prompt).toBeTruthy();
        expect(item.version).toBeTruthy();
      }
    }
  });
});

describe("useLastRefreshed", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    (globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true;
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-25T12:00:00.000Z"));
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
  });

  afterEach(() => {
    act(() => {
      root.unmount();
    });
    container.remove();
    vi.useRealTimers();
    delete (globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT;
  });

  function Harness({ timestamp }: { timestamp: string | null }) {
    const label = useLastRefreshed(timestamp);
    return React.createElement("span", { "data-testid": "label" }, label ?? "EMPTY");
  }

  it("formats just now, seconds, minutes, hours, updates on interval, and resets on null", () => {
    const read = () => container.querySelector('[data-testid="label"]')?.textContent;

    act(() => {
      root.render(React.createElement(Harness, { timestamp: null }));
    });
    expect(read()).toBe("EMPTY");

    act(() => {
      root.render(React.createElement(Harness, { timestamp: "2026-12-25T12:00:05.000Z" }));
    });
    expect(read()).toBe("just now");

    act(() => {
      vi.advanceTimersByTime(20_000);
    });
    expect(read()).toBe("15s ago");

    act(() => {
      vi.advanceTimersByTime(180_000);
    });
    expect(read()).toBe("3m ago");

    act(() => {
      vi.advanceTimersByTime(7_200_000);
    });
    expect(read()).toBe("2h ago");

    act(() => {
      root.render(React.createElement(Harness, { timestamp: null }));
    });
    expect(read()).toBe("EMPTY");
  });
});

describe("electron-bridge helpers", () => {
  const originalDescriptor = Object.getOwnPropertyDescriptor(globalThis, "window");

  afterEach(() => {
    if (originalDescriptor) {
      Object.defineProperty(globalThis, "window", originalDescriptor);
    }
    vi.unstubAllGlobals();
  });

  it("safely no-ops when outside Electron", async () => {
    vi.stubGlobal("window", {});
    expect(isElectron()).toBe(false);
    expect(() => electronMinimize()).not.toThrow();
    expect(() => electronMaximize()).not.toThrow();
    expect(() => electronClose()).not.toThrow();
    expect(() => electronUpdateTray({ activeMissions: 2, status: "live" })).not.toThrow();
    expect(await electronShowOpenDialog()).toBeNull();
    expect(await electronShowSaveDialog()).toBeNull();
    expect(await electronGetAppVersion()).toBeNull();
    expect(await electronCheckLatestRelease()).toBeNull();
    await expect(shellOpenArtifactDir("/tmp/out")).resolves.toBeUndefined();
    expect(await electronGenerateDiagnostics()).toBeNull();
  });

  it("delegates all bridge methods when window.electronAPI is present", async () => {
    const api = {
      minimizeWindow: vi.fn(),
      maximizeWindow: vi.fn(),
      closeWindow: vi.fn(),
      updateTray: vi.fn(),
      showOpenDialog: vi.fn().mockResolvedValue(["/repo"]),
      showSaveDialog: vi.fn().mockResolvedValue("/tmp/out.zip"),
      getAppVersion: vi.fn().mockResolvedValue("2.8.0"),
      checkLatestRelease: vi.fn().mockResolvedValue({
        currentVersion: "2.8.0",
        latestVersion: "2.8.0",
        updateAvailable: false,
        releaseUrl: null,
        checkedAt: "2026-12-25T00:00:00Z",
      }),
      openArtifactDir: vi.fn().mockResolvedValue(undefined),
      generateDiagnostics: vi.fn().mockResolvedValue("/tmp/diag"),
    };
    vi.stubGlobal("window", { electronAPI: api });

    electronMinimize();
    electronMaximize();
    electronClose();
    electronUpdateTray({ activeMissions: 1, status: "live" });
    expect(await electronShowOpenDialog({ title: "Pick" })).toEqual(["/repo"]);
    expect(await electronShowSaveDialog({ defaultPath: "a.zip" })).toBe("/tmp/out.zip");
    expect(await electronGetAppVersion()).toBe("2.8.0");
    expect((await electronCheckLatestRelease())?.currentVersion).toBe("2.8.0");
    await shellOpenArtifactDir("/out");
    expect(await electronGenerateDiagnostics()).toBe("/tmp/diag");

    expect(api.minimizeWindow).toHaveBeenCalledTimes(1);
    expect(api.maximizeWindow).toHaveBeenCalledTimes(1);
    expect(api.closeWindow).toHaveBeenCalledTimes(1);
    expect(api.updateTray).toHaveBeenCalledWith({ activeMissions: 1, status: "live" });
    expect(api.openArtifactDir).toHaveBeenCalledWith("/out");
  });
});

describe("project-decisions API & helpers", () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
  });

  it("partitions decisions and formats restore summary defaults", () => {
    const partitioned = partitionProjectDecisions([
      { decision_id: "1", project_id: "p", decision_key: "k1", title: "t1", value: "v1", source: "o", owner: "o", status: "approved" },
      { decision_id: "2", project_id: "p", decision_key: "k2", title: "t2", value: "v2", source: "o", owner: "o", status: "superseded" },
      { decision_id: "3", project_id: "p", decision_key: "k3", title: "t3", value: "v3", source: "o", owner: "o", status: "suggested" },
    ]);
    expect(partitioned.authoritative.map((d) => d.decision_id)).toEqual(["1"]);
    expect(partitioned.history.map((d) => d.decision_id)).toEqual(["2"]);
    expect(partitioned.suggestions.map((d) => d.decision_id)).toEqual(["3"]);

    expect(
      formatVersionRestoreSummary({
        version_id: "ver-1234567890",
        project_id: "p",
        mission_id: "m",
        is_current: false,
        accepted_by: "op",
        accepted_at: "2026-12-25T00:00:00Z",
      }),
    ).toEqual({
      codeLabel: "Commit ver-12345678 (restores into new workspace)",
      dataReversible: true,
      dataLabel: "No schema conflicts",
      externalLabel: "No external effects",
    });

    expect(
      formatVersionRestoreSummary({
        version_id: "ver-2",
        project_id: "p",
        mission_id: "m",
        is_current: false,
        data_plan: { reversible: false },
        accepted_by: "op",
        accepted_at: "2026-12-25T00:00:00Z",
      }).dataLabel,
    ).toContain("not reversible");
  });

  it("calls decision and accepted-version endpoints and surfaces HTTP errors", async () => {
    const ok = (body: unknown) =>
      new Response(JSON.stringify(body), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });

    vi.stubEnv("NEXT_PUBLIC_API_PROXY_BASE_URL", "https://api.local/");
    fetchMock.mockResolvedValueOnce(ok({ project_id: "p/1", active_decisions: [], pending_suggestions: [] }));
    await fetchProjectDecisions("p/1");
    expect(fetchMock).toHaveBeenLastCalledWith(
      "https://api.local/v1/operations/projects/p%2F1/decisions",
      expect.anything(),
    );

    fetchMock.mockResolvedValueOnce(ok({ decision_id: "d1" }));
    await createProjectDecision("p1", { decision_key: "db", title: "DB", value: "pg" });
    expect(fetchMock).toHaveBeenLastCalledWith(
      "https://api.local/v1/operations/projects/p1/decisions",
      expect.objectContaining({ method: "POST" }),
    );

    fetchMock.mockResolvedValueOnce(ok({ decision_id: "d1", status: "pinned" }));
    await updateProjectDecision("p1", "d1", { status: "pinned" });
    expect(fetchMock).toHaveBeenLastCalledWith(
      "https://api.local/v1/operations/projects/p1/decisions/d1",
      expect.objectContaining({ method: "PATCH" }),
    );

    fetchMock.mockResolvedValueOnce(ok({ bundle: true }));
    await exportProjectDecisionsBundle("p1");

    fetchMock.mockResolvedValueOnce(ok([]));
    await fetchProjectAcceptedVersions("p1");

    fetchMock.mockResolvedValueOnce(ok({ version_id: "v1" }));
    await restoreProjectAcceptedVersion("p1", "v1");

    fetchMock.mockResolvedValueOnce(new Response("boom", { status: 500 }));
    await expect(fetchProjectDecisions("p1")).rejects.toThrow("boom");

    fetchMock.mockResolvedValueOnce(new Response("", { status: 404 }));
    await expect(fetchProjectAcceptedVersions("p1")).rejects.toThrow("HTTP 404");
  });
});

describe("format", () => {
  it("normalizes, humanizes, and checks terminal mission states", () => {
    expect(PROGRESS_BY_STATE.COMPLETE).toBe(100);
    expect(ETA_BY_STATE.FAILED).toBe("unavailable");
    expect(normalizeState(null)).toBe("UNKNOWN");
    expect(normalizeState("pm_intake")).toBe("PM_INTAKE");
    expect(humanizeState("SPECIALIST_ASSIGNED")).toBe("Specialist Assigned");
    expect(isTerminalState("COMPLETE")).toBe(true);
    expect(isTerminalState("failed")).toBe(true);
    expect(isTerminalState("RUNNING")).toBe(false);
  });

  it("formats dates, times, and clamped percentages", () => {
    expect(formatDateTime("not-a-date")).toBe("Unknown");
    expect(formatDateTime("2026-12-25T12:30:00Z")).not.toBe("Unknown");
    expect(formatTime("invalid")).toBe("Unknown");
    expect(formatTime("2026-12-25T12:30:00Z")).not.toBe("Unknown");
    expect(formatPercent(-10)).toBe("0%");
    expect(formatPercent(49.6)).toBe("50%");
    expect(formatPercent(180)).toBe("100%");
  });
});

describe("security", () => {
  it("clamps numbers, parses JSON safely, and validates local API bases", () => {
    expect(clampNumber(5, 0, 10)).toBe(5);
    expect(clampNumber(-2, 0, 10)).toBe(0);
    expect(clampNumber(99, 0, 10)).toBe(10);

    expect(safeJsonParse<{ a: number }>('{"a":1}', { a: 0 })).toEqual({ a: 1 });
    expect(safeJsonParse<{ a: number }>("{bad", { a: 0 })).toEqual({ a: 0 });

    expect(isAllowedLocalApiBase("http://localhost:8100")).toBe(true);
    expect(isAllowedLocalApiBase("https://127.0.0.1:8443/v1")).toBe(true);
    expect(isAllowedLocalApiBase("http://evil.example:8100")).toBe(false);
    expect(isAllowedLocalApiBase("ftp://localhost:21")).toBe(false);
    expect(isAllowedLocalApiBase("not a url")).toBe(false);
  });

  it("strips control characters and redacts paths and URLs in display errors", () => {
    expect(stripControlChars("a\x00b\tc\nd\x1fe\x7f")).toBe("ab\tc\nde");
    expect(sanitizeUserText("  hi\x07there  ")).toBe("hithere");

    expect(sanitizeErrorForDisplay(undefined, "Fallback")).toBe("Fallback");
    expect(sanitizeErrorForDisplay("   ", "Fallback")).toBe("Fallback");
    expect(
      sanitizeErrorForDisplay(
        "Failed reading C:\\Users\\kevin\\secret.txt and /home/app/key at https://internal.local/api",
        "Fallback",
      ),
    ).toBe("Failed reading [path] and [path] at [url]");
    expect(sanitizeErrorForDisplay("x".repeat(300), "Fallback")).toHaveLength(240);
  });
});

describe("prototype-workflow", () => {
  it("covers missing, passed real integration, remap confirmation, and fallback failed replay", () => {
    expect(summarizeWorkflowReplay(null)).toEqual({
      tone: "warning",
      label: "No recorded workflow replay",
      integrationNote: "Not exercised",
    });

    expect(
      summarizeWorkflowReplay({
        status: "passed",
        passed: true,
        backend_mode: "real",
        real_integration_verified: true,
      }),
    ).toEqual({
      tone: "healthy",
      label: "Workflow passed",
      integrationNote: "Real integration verified",
    });

    expect(
      summarizeWorkflowReplay({
        status: "needs_remap_confirmation",
        passed: false,
      }).tone,
    ).toBe("warning");

    expect(
      summarizeWorkflowReplay({
        status: "failed",
        passed: false,
      }).label,
    ).toBe("Workflow failed");

    expect(isVisualSignoffSeparateFromBehavior(null)).toBe(true);
    expect(
      isVisualSignoffSeparateFromBehavior({
        viewport: "1440x900",
        before_label: "Before",
        after_label: "After",
        visual_signoff: "pending",
        behavior_status: "passed",
      }),
    ).toBe(true);
  });
});

describe("file-tree extra edge cases", () => {
  it("handles empty bundles, root-level files, empty paths, and large-file diff fallback", () => {
    expect(sanitizeVirtualPath("///../../")).toBe("output.txt");
    expect(parseMultiFileBundle("")).toEqual([]);
    expect(parseMultiFileBundle("   \n")).toEqual([]);

    const rootFile = parseMultiFileBundle("console.log(1)", "main.js", "javascript");
    expect(rootFile[0]?.directory).toBe("");
    expect(rootFile[0]?.name).toBe("main.js");

    const bundled = parseMultiFileBundle("## FILE README.md\n# Title\n", "fallback.txt", "text");
    expect(bundled[0]?.directory).toBe("");
    expect(bundled[0]?.name).toBe("README.md");

    const bigA = Array.from({ length: 650 }, (_, i) => `line-${i}`).join("\n");
    const bigB = bigA.replace("line-10", "changed-10");
    const bigDiff = computeLineDiff(bigA, bigB);
    expect(bigDiff.some((d) => d.type === "del" && d.line === "line-10")).toBe(true);
    expect(bigDiff.some((d) => d.type === "add" && d.line === "changed-10")).toBe(true);

    const inserted = computeLineDiff("a\nb", "a\nx\nb");
    expect(inserted.map((d) => d.type)).toEqual(["same", "add", "same"]);
  });
});
