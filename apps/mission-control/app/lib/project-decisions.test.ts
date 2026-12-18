import { describe, expect, it } from "vitest";

import {
  formatVersionRestoreSummary,
  partitionProjectDecisions,
  type ProjectDecisionRecord,
} from "./project-decisions";

describe("project-decisions helpers (Phase 4)", () => {
  it("separates authoritative decisions from pending suggestions and never surfaces forgotten ones", () => {
    const records: ProjectDecisionRecord[] = [
      {
        decision_id: "d1",
        project_id: "proj-a",
        decision_key: "java",
        title: "Java Version",
        value: "8",
        source: "owner",
        owner: "operator",
        status: "pinned",
      },
      {
        decision_id: "d2",
        project_id: "proj-a",
        decision_key: "db",
        title: "Database",
        value: "postgres",
        source: "pm_suggestion",
        owner: "pm",
        status: "suggested",
      },
      {
        decision_id: "d3",
        project_id: "proj-a",
        decision_key: "legacy",
        title: "Old choice",
        value: "mysql",
        source: "owner",
        owner: "operator",
        status: "forgotten",
      },
    ];
    const partitioned = partitionProjectDecisions(records);
    expect(partitioned.authoritative.map((d) => d.decision_id)).toEqual(["d1"]);
    expect(partitioned.suggestions.map((d) => d.decision_id)).toEqual(["d2"]);
    expect(partitioned.history).toEqual([]);
  });

  it("flags untested schema migrations as non-reversible in version restore summary", () => {
    const summary = formatVersionRestoreSummary({
      version_id: "ver-1",
      project_id: "proj-a",
      mission_id: "m-1",
      git_commit: "abcdef1234567890",
      is_current: true,
      data_plan: {
        reversible: false,
        reason: "Schema change without tested recovery is not reversible.",
      },
      external_effects: { effects: ["webhook-registered"] },
      accepted_by: "operator",
      accepted_at: "2026-12-17T00:00:00Z",
    });
    expect(summary.dataReversible).toBe(false);
    expect(summary.dataLabel).toContain("not reversible");
    expect(summary.externalLabel).toContain("1 external effect");
  });
});
