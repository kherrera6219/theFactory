import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const getMissionMock = vi.fn();
const getMissionEventsMock = vi.fn();
const getMissionChainTraceMock = vi.fn();
const listOperationsLogicNodesMock = vi.fn();
const getOperationsAgentsMock = vi.fn();
const listMissionAuditReportsMock = vi.fn();
const getMissionTokenUsageMock = vi.fn();

const parseLiveStateStreamMessageMock = vi.fn();

vi.mock("../../../../lib/api-client", () => ({
  getMission: (...args: unknown[]) => getMissionMock(...args),
  getMissionEvents: (...args: unknown[]) => getMissionEventsMock(...args),
  getMissionChainTrace: (...args: unknown[]) => getMissionChainTraceMock(...args),
  listOperationsLogicNodes: (...args: unknown[]) => listOperationsLogicNodesMock(...args),
  getOperationsAgents: (...args: unknown[]) => getOperationsAgentsMock(...args),
  listMissionAuditReports: (...args: unknown[]) => listMissionAuditReportsMock(...args),
  getMissionTokenUsage: (...args: unknown[]) => getMissionTokenUsageMock(...args),
  missionStateStreamUrl: ({ missionId }: { missionId: string }) => `/stream/${missionId}`,
  parseLiveStateStreamMessage: (...args: unknown[]) => parseLiveStateStreamMessageMock(...args),
}));

import { useMissionDetailStream } from "./useMissionDetailStream";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

class FakeEventSource {
  static instances: FakeEventSource[] = [];
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  listeners: Record<string, Array<(ev: MessageEvent<string>) => void>> = {};
  closed = false;
  constructor(public url: string) {
    FakeEventSource.instances.push(this);
  }
  addEventListener(type: string, cb: (ev: MessageEvent<string>) => void) {
    this.listeners[type] = this.listeners[type] ?? [];
    this.listeners[type].push(cb);
  }
  emit(type: string, data: string) {
    for (const cb of this.listeners[type] ?? []) {
      cb({ data } as MessageEvent<string>);
    }
  }
  close() {
    this.closed = true;
  }
}

describe("useMissionDetailStream", () => {
  let container: HTMLDivElement;
  let root: Root;
  const origEventSource = globalThis.EventSource;

  beforeEach(() => {
    FakeEventSource.instances = [];
    (globalThis as { EventSource?: unknown }).EventSource = FakeEventSource;
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);

    getMissionMock.mockResolvedValue({
      mission_id: "mission-1",
      state: "EXECUTING",
      prompt: "Build demo",
      created_at: "2026-12-25T00:00:00.000Z",
    });
    getMissionEventsMock.mockResolvedValue([]);
    getMissionChainTraceMock.mockResolvedValue({ events: [] });
    listOperationsLogicNodesMock.mockResolvedValue([]);
    getOperationsAgentsMock.mockResolvedValue({ agents: [] });
    listMissionAuditReportsMock.mockResolvedValue([]);
    getMissionTokenUsageMock.mockResolvedValue(null);
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
    (globalThis as { EventSource?: unknown }).EventSource = origEventSource;
    vi.clearAllMocks();
  });

  it("closes EventSource on initial !streamOpen error and falls back to polling", async () => {
    let latest!: ReturnType<typeof useMissionDetailStream>;
    function Harness() {
      latest = useMissionDetailStream("mission-1");
      return null;
    }

    await act(async () => {
      root.render(createElement(Harness));
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(FakeEventSource.instances).toHaveLength(1);
    const es = FakeEventSource.instances[0];

    await act(async () => {
      es.onerror?.();
      await Promise.resolve();
    });

    expect(es.closed).toBe(true);
    expect(latest.transportMode).toBe("poll");
    expect(latest.streamErrors).toBe(1);
  });

  it("deduplicates concurrent non-manual loadDetails calls", async () => {
    let resolveMission!: (v: unknown) => void;
    getMissionMock.mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveMission = resolve;
        }),
    );

    let latest!: ReturnType<typeof useMissionDetailStream>;
    function Harness() {
      latest = useMissionDetailStream("mission-1");
      return null;
    }

    await act(async () => {
      root.render(createElement(Harness));
    });
    const callsAfterMount = getMissionMock.mock.calls.length;

    await act(async () => {
      void latest.loadDetails();
      void latest.loadDetails();
      await Promise.resolve();
    });

    expect(getMissionMock.mock.calls.length).toBe(callsAfterMount);
    await act(async () => {
      resolveMission({
        mission_id: "mission-1",
        state: "COMPLETE",
        prompt: "Build demo",
        created_at: "2026-12-25T00:00:00.000Z",
      });
      await Promise.resolve();
      await Promise.resolve();
    });
  });

  it("forwards AbortSignal to loadDetails calls and aborts on unmount", async () => {
    getMissionMock.mockImplementation(() => new Promise(() => {}));

    function Harness() {
      useMissionDetailStream("mission-1");
      return null;
    }

    await act(async () => {
      root.render(createElement(Harness));
    });

    const signal = getMissionMock.mock.calls[0]?.[2] as AbortSignal | undefined;
    expect(signal).toBeInstanceOf(AbortSignal);
    expect(signal?.aborted).toBe(false);
    expect(getMissionEventsMock.mock.calls[0]?.[2]).toBe(signal);
    expect(getMissionChainTraceMock.mock.calls[0]?.[1]).toBe(signal);
    expect(listOperationsLogicNodesMock.mock.calls[0]?.[1]).toBe(signal);
    expect(getOperationsAgentsMock.mock.calls[0]?.[1]).toBe(signal);
    expect(listMissionAuditReportsMock.mock.calls[0]?.[2]).toBe(signal);
    expect(getMissionTokenUsageMock.mock.calls[0]?.[1]).toBe(signal);

    await act(async () => {
      root.unmount();
    });

    expect(signal?.aborted).toBe(true);
  });

  it("retries SSE after transient error with bounded retries of 3 then probes recovery every 60s when visible", async () => {
    vi.useFakeTimers();
    const visibilityGetter = vi.spyOn(document, "visibilityState", "get");
    visibilityGetter.mockReturnValue("visible");
    try {
      let latest!: ReturnType<typeof useMissionDetailStream>;
      function Harness() {
        latest = useMissionDetailStream("mission-1");
        return null;
      }

      await act(async () => {
        root.render(createElement(Harness));
        await Promise.resolve();
        await Promise.resolve();
      });

      expect(FakeEventSource.instances).toHaveLength(1);

      for (let attempt = 1; attempt <= 3; attempt++) {
        const current = FakeEventSource.instances[attempt - 1];
        await act(async () => {
          current.onerror?.();
          await Promise.resolve();
        });
        expect(current.closed).toBe(true);

        await act(async () => {
          await vi.advanceTimersByTimeAsync(15_000);
        });
        expect(FakeEventSource.instances).toHaveLength(attempt + 1);
      }

      const fourth = FakeEventSource.instances[3];
      // Hidden tab skips probe until visible again
      visibilityGetter.mockReturnValue("hidden");
      await act(async () => {
        fourth.onerror?.();
        await vi.advanceTimersByTimeAsync(60_000);
      });
      expect(fourth.closed).toBe(true);
      expect(FakeEventSource.instances).toHaveLength(4);

      // Visible tab fires the 60s recovery probe and resumes stream on open
      visibilityGetter.mockReturnValue("visible");
      await act(async () => {
        await vi.advanceTimersByTimeAsync(60_000);
      });
      expect(FakeEventSource.instances).toHaveLength(5);

      const probe = FakeEventSource.instances[4];
      await act(async () => {
        probe.onopen?.();
        await Promise.resolve();
      });
      expect(latest.transportMode).toBe("stream");
    } finally {
      visibilityGetter.mockRestore();
      vi.useRealTimers();
    }
  });

  it("handles empty missionId without calling APIs or opening EventSource", async () => {
    let latest!: ReturnType<typeof useMissionDetailStream>;
    function Harness() {
      latest = useMissionDetailStream("");
      return null;
    }

    await act(async () => {
      root.render(createElement(Harness));
      await Promise.resolve();
    });

    expect(getMissionMock).not.toHaveBeenCalled();
    expect(FakeEventSource.instances).toHaveLength(0);
    expect(latest.avgConfidence).toBe("N/A");
  });

  it("streams state_event messages, debounces rapid refreshes, stops polling on open, and supports pauseMonitor", async () => {
    vi.useFakeTimers();
    try {
      let latest!: ReturnType<typeof useMissionDetailStream>;
      function Harness() {
        latest = useMissionDetailStream("mission-1");
        return null;
      }

      await act(async () => {
        root.render(createElement(Harness));
        await Promise.resolve();
        await Promise.resolve();
      });

      const es = FakeEventSource.instances[0];
      await act(async () => {
        es.onopen?.();
        await Promise.resolve();
      });
      expect(latest.transportMode).toBe("stream");

      // Invalid and wrong-mission events are ignored
      parseLiveStateStreamMessageMock.mockReturnValueOnce(null);
      await act(async () => {
        es.emit("state_event", "bad");
      });
      parseLiveStateStreamMessageMock.mockReturnValueOnce({ mission_id: "other" });
      await act(async () => {
        es.emit("state_event", "{}");
      });
      expect(latest.streamEventsSeen).toBe(0);

      // Valid event increments count and refreshes; immediate second event is debounced
      const callsBefore = getMissionMock.mock.calls.length;
      parseLiveStateStreamMessageMock.mockReturnValue({ mission_id: "mission-1" });
      await act(async () => {
        es.emit("state_event", "{}");
        es.emit("state_event", "{}");
        await Promise.resolve();
        await Promise.resolve();
      });
      expect(latest.streamEventsSeen).toBe(2);
      expect(getMissionMock.mock.calls.length).toBe(callsBefore + 1);

      // Heartbeat & focus/visibilitychange trigger refresh when visible
      await act(async () => {
        await vi.advanceTimersByTimeAsync(10_000);
      });
      expect(getMissionMock.mock.calls.length).toBeGreaterThan(callsBefore + 1);

      const beforeFocus = getMissionMock.mock.calls.length;
      await act(async () => {
        window.dispatchEvent(new Event("focus"));
        await Promise.resolve();
      });
      expect(getMissionMock.mock.calls.length).toBe(beforeFocus + 1);

      // pauseMonitor switches to paused and closes stream
      await act(async () => {
        latest.pauseMonitor();
        await Promise.resolve();
      });
      expect(latest.pausedMonitor).toBe(true);
      expect(latest.transportMode).toBe("paused");
      expect(es.closed).toBe(true);
    } finally {
      vi.useRealTimers();
    }
  });

  it("falls back immediately to polling when EventSource is unavailable", async () => {
    vi.useFakeTimers();
    (globalThis as { EventSource?: unknown }).EventSource = undefined;
    try {
      let latest!: ReturnType<typeof useMissionDetailStream>;
      function Harness() {
        latest = useMissionDetailStream("mission-1");
        return null;
      }

      await act(async () => {
        root.render(createElement(Harness));
        await Promise.resolve();
        await Promise.resolve();
      });
      expect(latest.transportMode).toBe("poll");

      await act(async () => {
        await vi.advanceTimersByTimeAsync(2500);
      });
      expect(latest.pollFallbackTicks).toBeGreaterThanOrEqual(1);
    } finally {
      vi.useRealTimers();
    }
  });

  it("computes derived metrics, handles optional sub-call failures, manual refresh, and load errors", async () => {
    getMissionMock.mockResolvedValueOnce({
      mission_id: "mission-1",
      state: "COMPLETE",
      prompt: "Done",
      lifecycle_engine: "mission_flow_v2",
      created_at: "2026-12-25T00:00:00.000Z",
    });
    listOperationsLogicNodesMock.mockResolvedValueOnce([
      { node: { status: "VERIFIED", confidence: 0.9 } },
      { node: { status: "DRAFT", confidence: 0.7 } },
    ]);
    getOperationsAgentsMock.mockResolvedValueOnce({
      agents: [
        { state: "WORKING", active_mission_ids: ["mission-1"] },
        { state: "IDLE", active_mission_ids: ["mission-1"] },
      ],
    });
    listMissionAuditReportsMock.mockRejectedValueOnce(new Error("audit down"));
    getMissionTokenUsageMock.mockRejectedValueOnce(new Error("usage down"));

    let latest!: ReturnType<typeof useMissionDetailStream>;
    function Harness() {
      latest = useMissionDetailStream("mission-1");
      return null;
    }

    await act(async () => {
      root.render(createElement(Harness));
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(latest.isTerminal).toBe(true);
    expect(latest.transportMode).toBe("paused");
    expect(latest.verifiedCount).toBe(1);
    expect(latest.activeAgents).toHaveLength(1);
    expect(latest.auditReports).toEqual([]);
    expect(latest.tokenUsage).toBeNull();
    expect(latest.lifecycleEngine).toBe("MissionFlow V2");
    expect(latest.avgConfidence).toBe("80%");
    expect(latest.activePhaseElapsedLabel).toBeNull();

    // Manual refresh error paths
    getMissionMock.mockRejectedValueOnce(new Error("operator session expired"));
    await act(async () => {
      await latest.loadDetails({ manual: true });
    });
    expect(latest.error).toContain("Mission Control is unlocked for local operation");
    expect(latest.refreshing).toBe(false);

    getMissionMock.mockRejectedValueOnce("raw");
    await act(async () => {
      await latest.loadDetails({ manual: true });
    });
    expect(latest.error).toBe("Unable to load mission details.");
  });
});
