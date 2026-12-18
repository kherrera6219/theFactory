export type ModelHoldoutObservation = {
  model: string;
  provider: string;
  sampleSize: number;
  verifiedSuccessRate: number;
  costPerVerifiedUsd: number;
  medianLatencyMs: number;
  uncertaintyMargin: number;
};

export type RecommendationRankingResult = {
  status: "adopted" | "tie" | "insufficient_evidence";
  recommendedModel: string | null;
  eligible: ModelHoldoutObservation[];
  excludedCount: number;
  suppressedReasons: Record<string, string>;
  manualSelectionRetained: boolean;
};

export function rankOptInRecommendations(
  observations: ModelHoldoutObservation[],
  options: {
    allowedProviders?: string[];
    minSamples?: number;
    qualityFloor?: number;
  } = {},
): RecommendationRankingResult {
  const allowed = options.allowedProviders
    ? new Set(options.allowedProviders.map((p) => p.trim().toLowerCase()).filter(Boolean))
    : null;
  const minSamples = options.minSamples ?? 3;
  const qualityFloor = options.qualityFloor ?? 0.8;

  let excludedCount = 0;
  const suppressedReasons: Record<string, string> = {};
  const eligible: ModelHoldoutObservation[] = [];

  for (const obs of observations) {
    if (allowed && !allowed.has(obs.provider.trim().toLowerCase())) {
      excludedCount += 1;
      suppressedReasons[obs.model] = "disallowed_provider";
      continue;
    }
    if (obs.sampleSize < minSamples) {
      suppressedReasons[obs.model] = "thin_sample_suppressed";
      continue;
    }
    if (obs.verifiedSuccessRate < qualityFloor) {
      suppressedReasons[obs.model] = "below_quality_floor";
      continue;
    }
    eligible.push(obs);
  }

  eligible.sort((a, b) => a.costPerVerifiedUsd - b.costPerVerifiedUsd);
  if (eligible.length === 0) {
    return {
      status: "insufficient_evidence",
      recommendedModel: null,
      eligible,
      excludedCount,
      suppressedReasons,
      manualSelectionRetained: true,
    };
  }
  if (eligible.length >= 2) {
    const [best, second] = eligible;
    const denom = Math.max(Math.abs(best.costPerVerifiedUsd), 1e-6);
    if (Math.abs(second.costPerVerifiedUsd - best.costPerVerifiedUsd) / denom <= 0.02) {
      return {
        status: "tie",
        recommendedModel: null,
        eligible,
        excludedCount,
        suppressedReasons,
        manualSelectionRetained: true,
      };
    }
  }

  return {
    status: "adopted",
    recommendedModel: eligible[0].model,
    eligible,
    excludedCount,
    suppressedReasons,
    manualSelectionRetained: true,
  };
}
