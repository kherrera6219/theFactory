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

vi.mock("../../../../lib/api-client", () => ({
  getMission: (...args: unknown[]) => getMissionMock(...args),
  getMissionEvents: (...args: unknown[]) => getMissionEventsMock(...args),
  getMissionChainTrace: (...args: unknown[]) => getMissionChainTraceMock(...args),
  listOperationsLogicNodes: (...args: unknown[]) => listOperationsLogicNodesMock(...args),
  getOperationsAgents: (...args: unknown[]) => getOperationsAgentsMock(...args),
  listMissionAuditReports: (...args: unknown[]) => listMissionAuditReportsMock(...args),
  getMissionTokenUsage: (...args: unknown[]) => getMissionTokenUsageMock(...args),
  missionStateStreamUrl: ({ missionId }: { missionId: string }) => `/stream/${missionId}`,
  parseLiveStateStreamMessage: () => null,
}));

import { useMissionDetailStream } from "./useMissionDetailStream";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

class FakeEventSource {
  static instances: FakeEventSource[] = [];
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  closed = false;
  constructor(public url: string) {
    FakeEventSource.instances.push(this);
  }
  addEventListener() {}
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

  it("retries SSE after transient error with a bounded retry count of 3", async () => {
    vi.useFakeTimers();
    try {
      function Harness() {
        useMissionDetailStream("mission-1");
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
      await act(async () => {
        fourth.onerror?.();
        await vi.advanceTimersByTimeAsync(60_000);
      });
      expect(fourth.closed).toBe(true);
      expect(FakeEventSource.instances).toHaveLength(4);
    } finally {
      vi.useRealTimers();
    }
  });
});
