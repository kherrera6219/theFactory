import { describe, expect, it, vi } from "vitest";

import {
  collectDeliveryQualityWarnings,
  computeActivePhaseElapsedLabel,
  extractQuotedCostEstimate,
  formatDeliverySummaryText,
  isAgentActive,
  lifecycleEngineLabel,
  nodeConfidence,
} from "./detail-helpers";

describe("detail-helpers", () => {
  it("maps lifecycleEngineLabel values", () => {
    expect(lifecycleEngineLabel("mission_flow_v2")).toBe("MissionFlow V2");
    expect(lifecycleEngineLabel("missionflow_v2")).toBe("MissionFlow V2");
    expect(lifecycleEngineLabel("langgraph")).toBe("LangGraph");
    expect(lifecycleEngineLabel("legacy_v1")).toBe("Legacy V1");
    expect(lifecycleEngineLabel("custom")).toBe("custom");
    expect(lifecycleEngineLabel("")).toBeNull();
  });

  it("checks active agent state", () => {
    expect(
      isAgentActive(
        { active_mission_ids: ["m1"], state: "EXECUTING" } as never,
        "m1",
      ),
    ).toBe(true);
    expect(
      isAgentActive(
        { active_mission_ids: ["m1"], state: "IDLE" } as never,
        "m1",
      ),
    ).toBe(false);
    expect(
      isAgentActive(
        { active_mission_ids: ["m2"], state: "EXECUTING" } as never,
        "m1",
      ),
    ).toBe(false);
  });

  it("normalizes nodeConfidence percentages to 0..1", () => {
    expect(nodeConfidence({ node: { confidence: 0.92 } } as never)).toBe(0.92);
    expect(nodeConfidence({ node: { confidence: 85 } } as never)).toBe(0.85);
    expect(nodeConfidence({ node: { confidence: Number.NaN } } as never)).toBeNull();
  });

  it("trims long ellipsis-terminated delivery summaries at word boundary", () => {
    expect(formatDeliverySummaryText("short summary")).toBe("short summary");
    const long = `${"word ".repeat(60)}...`;
    const formatted = formatDeliverySummaryText(long);
    expect(formatted.endsWith("…")).toBe(true);
    expect(formatted.length).toBeLessThan(long.length);
  });

  it("collects delivery quality warnings", () => {
    const warnings = collectDeliveryQualityWarnings({
      security_qc_report: { verdict: "FAIL" },
      visual_qc_report: { verdict: "FAIL" },
      equivalence_report: { behavioural: { status: "failed" } },
      runtime_qc_report: { verdict: "DRY_RUN", external_deps_stubbed: ["react"] },
    });
    expect(warnings).toHaveLength(5);
    expect(warnings[0]).toContain("Security QC");
    expect(warnings[4]).toContain("react");
  });

  it("computes elapsed label for non-terminal missions", () => {
    vi.useFakeTimers();
    try {
      vi.setSystemTime(new Date("2026-12-25T00:02:05.000Z"));
      expect(
        computeActivePhaseElapsedLabel({
          isTerminal: true,
          events: [],
          createdAt: "2026-12-25T00:00:00.000Z",
        }),
      ).toBeNull();
      expect(
        computeActivePhaseElapsedLabel({
          isTerminal: false,
          events: [],
          createdAt: "2026-12-25T00:00:00.000Z",
        }),
      ).toBe("2m 5s");
    } finally {
      vi.useRealTimers();
    }
  });

  it("extracts quoted cost estimate from contract or mission metadata", () => {
    const estimate = { likely_usd: 1.5, high_usd: 3, cap_usd: 5, pricing_known: true };
    expect(
      extractQuotedCostEstimate({ cost_estimate: estimate } as never, null),
    ).toEqual(estimate);
    expect(
      extractQuotedCostEstimate(null, {
        metadata: { feature_contract: { cost_estimate: estimate } },
      } as never),
    ).toEqual(estimate);
  });
});
