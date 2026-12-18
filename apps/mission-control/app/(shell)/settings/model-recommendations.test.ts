import { describe, expect, it } from "vitest";

import { rankOptInRecommendations } from "./model-recommendations";

describe("opt-in model recommendations (Phase 8)", () => {
  it("excludes disallowed providers before ranking and suppresses thin samples & ties", () => {
    const res = rankOptInRecommendations(
      [
        {
          model: "disallowed-cheap",
          provider: "anthropic",
          sampleSize: 10,
          verifiedSuccessRate: 0.99,
          costPerVerifiedUsd: 0.01,
          medianLatencyMs: 500,
          uncertaintyMargin: 0.01,
        },
        {
          model: "thin-sample",
          provider: "gemini",
          sampleSize: 2,
          verifiedSuccessRate: 1.0,
          costPerVerifiedUsd: 0.02,
          medianLatencyMs: 400,
          uncertaintyMargin: 0.2,
        },
        {
          model: "gemini-4-tiered",
          provider: "gemini",
          sampleSize: 8,
          verifiedSuccessRate: 0.95,
          costPerVerifiedUsd: 0.12,
          medianLatencyMs: 800,
          uncertaintyMargin: 0.03,
        },
        {
          model: "gpt-6.1-terrea",
          provider: "openai",
          sampleSize: 8,
          verifiedSuccessRate: 0.93,
          costPerVerifiedUsd: 0.22,
          medianLatencyMs: 900,
          uncertaintyMargin: 0.03,
        },
      ],
      { allowedProviders: ["gemini", "openai"], minSamples: 3, qualityFloor: 0.8 },
    );

    expect(res.excludedCount).toBe(1);
    expect(res.suppressedReasons["disallowed-cheap"]).toBe("disallowed_provider");
    expect(res.suppressedReasons["thin-sample"]).toBe("thin_sample_suppressed");
    expect(res.status).toBe("adopted");
    expect(res.recommendedModel).toBe("gemini-4-tiered");
    expect(res.manualSelectionRetained).toBe(true);
  });
});
