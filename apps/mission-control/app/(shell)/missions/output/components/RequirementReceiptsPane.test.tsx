import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { MissionRecord } from "../../../../lib/types";
import { RequirementReceiptsPane } from "./RequirementReceiptsPane";

function renderReceipts(source: string, behavioural = "passed") {
  const digest = "f".repeat(64);
  const requirement = "Export a CSV";
  const report = {
    mission_id: "mission-export",
    artifact_digest: digest,
    verdict: "PASS",
    verified_count: 1,
    total_requirements: 1,
    matrix: [{ requirement, status: "verified", artifact_digest: digest, evidence_sources: [source] }],
  };
  const mission: MissionRecord = {
    mission_id: report.mission_id,
    state: "COMPLETE",
    prompt: requirement,
    requested_target_language: "python",
    created_at: "2026-12-26T00:00:00Z",
    metadata: {
      feature_contract: { acceptance_criteria: [requirement] },
      runtime_qc_report: { verdict: "PASS", passed: true, artifact_digest: digest },
      equivalence_report: { behavioural: { status: behavioural }, behavioural_enforcement_enabled: false },
      requirement_validation_report: report,
      postbuild_specialty_reports: { "AGENT-60-VALIDATOR": report },
    },
  };
  return renderToStaticMarkup(
    <RequirementReceiptsPane missionId={mission.mission_id} mission={mission} chainTrace={null} />,
  );
}

describe("RequirementReceiptsPane", () => {
  it("displays the assertion name and matching verified count", () => {
    const html = renderReceipts("assertion:test_csv_export");
    expect(html).toContain("test_csv_export");
    expect(html).toContain("PASS · 1/1 verified");
  });

  it("does not repeat a legacy PASS or credit a failed advisory check", () => {
    for (const html of [
      renderReceipts("impl_coverage(90%):ffffffffffff"),
      renderReceipts("assertion:test_csv_export", "failed"),
    ]) {
      expect(html).toContain("Unverified");
      expect(html).toContain("REVIEW · 0/1 verified");
      expect(html).not.toContain("VALIDATOR: PASS");
    }
  });
});
