import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type {
  LlmUsageSummary,
  MissionChainTrace,
  MissionEvent,
  MissionRecord,
} from "../../../../../lib/types";
import { MissionProgressPanel } from "./MissionProgressPanel";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function makeMission(overrides: Partial<MissionRecord> = {}): MissionRecord {
  return {
    mission_id: "mission-prog-1",
    prompt: "Build service",
    state: "RUNNING",
    created_at: "2026-12-26T00:00:00.000Z",
    metadata: {},
    ...overrides,
  } as MissionRecord;
}

describe("MissionProgressPanel", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-26T00:02:00.000Z"));
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
    vi.useRealTimers();
  });

  it("renders loading state when mission is null", async () => {
    await act(async () => {
      root.render(
        <MissionProgressPanel
          mission={null}
          chainTrace={null}
          events={[]}
          phaseLabel="Mission phase"
          phaseName="Intake"
          lastUpdatedAt={null}
          transportMode="poll"
          streamEventsSeen={0}
          pollFallbackTicks={0}
          activeAgentCount={0}
          buildArtifactCount={0}
        />,
      );
    });
    expect(container.textContent).toContain("Loading mission progress...");
  });

  it("renders active parallel wave, live slice files, expanded roles, and live token ticker", async () => {
    const mission = makeMission({
      state: "RUNNING",
      metadata: {
        slice_wave_progress: {
          status: "running",
          wave_index: 2,
          total_waves: 4,
          active_workers: 3,
        },
        live_execution: {
          files_total: 8,
          files_completed: 3,
          current_files: ["src/api.ts", "src/db.ts"],
          mode: "parallel_wave",
          active_workers: 3,
          max_workers: 3,
          estimated_remaining_seconds: 95,
        },
        file_promotion_summary: { generated: 5, validated: 3, integrated: 2 },
        expanded_role_plan: {
          selected_roles: [
            "AGENT-44-ARCHITECT",
            "AGENT-45-DATABASE",
            "AGENT-50-REVIEWER",
            "AGENT-55-SRE",
            "AGENT-56-PRIVACY",
            "AGENT-60-VALIDATOR",
          ],
          pod_e_dialects: ["COBOL"],
        },
      },
    });
    const chainTrace = {
      mission_id: "mission-prog-1",
      events: [
        {
          event_type: "MISSION_SLICE_STARTED",
          ts: "2026-12-26T00:01:30.000Z",
          details: { message: "Coding wave 2" },
        },
      ],
    } as unknown as MissionChainTrace;
    const tokenUsage = {
      mission_id: "mission-prog-1",
      call_count: 4,
      total_tokens: 24_500,
      total_input_tokens: 18_000,
      total_output_tokens: 4_500,
      total_thinking_tokens: 2_000,
      estimated_cost_usd: 0.1234,
      by_agent: [{ agent_id: "AGENT-15-JAVASCRIPT", model: "gemini-4-neon", total_tokens: 15000 }],
      activations: [{ created_at: "2026-12-26T00:01:50.000Z" }],
    } as unknown as LlmUsageSummary;

    await act(async () => {
      root.render(
        <MissionProgressPanel
          mission={mission}
          chainTrace={chainTrace}
          events={[]}
          phaseLabel="Mission phase"
          phaseName="Build"
          lastUpdatedAt="2026-12-26T00:01:55.000Z"
          transportMode="stream"
          streamEventsSeen={7}
          pollFallbackTicks={0}
          activeAgentCount={3}
          buildArtifactCount={2}
          plannedSlices={[
            { id: "s1", title: "Core", files: ["src/core.ts"] },
            { id: "s2", title: "API", files: ["src/api.ts"] },
          ]}
          tokenUsage={tokenUsage}
        />,
      );
    });

    expect(container.querySelector('[data-testid="workforce-mode-badge"]')?.textContent).toContain(
      "Team · 3/3 active workers",
    );
    expect(container.querySelector('[data-testid="slice-wave-progress-pill"]')?.textContent).toContain(
      "Wave 2/4 · 3 parallel sub-agents coding",
    );
    expect(container.querySelector('[data-testid="expanded-role-active-pill"]')?.textContent).toContain(
      "Expanded roles (6):",
    );
    expect(container.querySelector('[data-testid="live-slice-files"]')?.textContent).toContain(
      "3/8 done (5 left)",
    );
    expect(container.querySelector('[data-testid="live-token-ticker"]')?.textContent).toContain(
      "$0.1234",
    );
    expect(container.textContent).toContain("5 generated · 3 validated · 2 integrated");
  });

  it("renders blocked, paused, clarifying, failed, complete, and stale states cleanly", async () => {
    const scenarios: Array<{
      mission: MissionRecord;
      transportMode: "stream" | "poll" | "paused";
      lastUpdatedAt: string | null;
      events?: MissionEvent[];
      expectedText: string;
    }> = [
      {
        mission: makeMission({ state: "CLARIFYING" }),
        transportMode: "poll",
        lastUpdatedAt: "2026-12-26T00:01:58.000Z",
        expectedText: "Waiting for PM answers",
      },
      {
        mission: makeMission({ state: "RUNNING" }),
        transportMode: "paused",
        lastUpdatedAt: "2026-12-26T00:01:58.000Z",
        expectedText: "Monitor paused",
      },
      {
        mission: makeMission({ state: "RUNNING" }),
        transportMode: "poll",
        lastUpdatedAt: "2026-12-26T00:00:10.000Z",
        expectedText: "Refresh stale",
      },
      {
        mission: makeMission({ state: "FAILED" }),
        transportMode: "poll",
        lastUpdatedAt: "2026-12-26T00:01:59.000Z",
        expectedText: "Stopped",
      },
      {
        mission: makeMission({ state: "COMPLETE" }),
        transportMode: "stream",
        lastUpdatedAt: "2026-12-26T00:01:59.000Z",
        expectedText: "Finished",
      },
      {
        mission: makeMission({
          state: "VERIFIED",
          metadata: {
            last_chain_event_type: "MISSION_COMPLETION_BLOCKED",
            spend_cap: { state: "pause", actual_usd: 4.5, cap_usd: 4.0 },
          },
        }),
        transportMode: "poll",
        lastUpdatedAt: "2026-12-26T00:01:59.000Z",
        expectedText: "Blocked: Spend cap",
      },
    ];

    for (const scenario of scenarios) {
      await act(async () => {
        root.render(
          <MissionProgressPanel
            mission={scenario.mission}
            chainTrace={null}
            events={scenario.events ?? []}
            phaseLabel="Mission phase"
            phaseName="Verification"
            lastUpdatedAt={scenario.lastUpdatedAt}
            transportMode={scenario.transportMode}
            streamEventsSeen={1}
            pollFallbackTicks={2}
            activeAgentCount={1}
            buildArtifactCount={1}
          />,
        );
      });
      expect(container.textContent).toContain(scenario.expectedText);
    }
  });
});
