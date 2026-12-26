import { describe, expect, it } from "vitest";

import { buildRequirementReceipts, extractGapAndSweepSummary } from "./requirement-receipts";
import type { MissionChainTrace, MissionRecord } from "./types";

function makeMission(overrides: Partial<MissionRecord> = {}): MissionRecord {
  return {
    mission_id: "mission-receipt-1",
    state: "COMPLETE",
    prompt: "Build ledger service",
    requested_target_language: "python",
    metadata: {
      feature_contract: {
        schema_version: "feature_contract.v1",
        title: "Ledger",
        summary: "Ledger",
        functional_requirements: ["Deduplicate externalRef entries"],
        non_functional_requirements: [],
        acceptance_criteria: ["Reject duplicate externalRef on append"],
        target_languages: ["python"],
        estimated_complexity: "low",
        human_approval_required: false,
        risk_notes: [],
        clarifying_questions: [],
      },
    },
    created_at: "2026-12-16T00:00:00Z",
    ...overrides,
  };
}

const digest = "a".repeat(64);
const matchingRow = {
  requirement: "Reject duplicate externalRef on append",
  status: "verified",
  evidence_sources: ["assertion:test_reject_duplicate"],
  artifact_digest: digest,
};

function withChecks(matrix: unknown, overrides: Record<string, unknown> = {}): MissionRecord {
  return makeMission({
    metadata: {
      ...makeMission().metadata,
      runtime_qc_report: { verdict: "PASS", passed: true, artifact_digest: digest },
      requirement_validation_report: {
        mission_id: "mission-receipt-1",
        artifact_digest: digest,
        matrix,
        ...overrides,
      },
    },
  });
}

describe("buildRequirementReceipts", () => {
  it("keeps passing mission gates separate from requirement proof", () => {
    const mission = makeMission();
    const trace = {
      mission_id: "mission-receipt-1",
      routing_enforced: true,
      logicnode_count: 1,
      events: [],
      delivery_summary: { criteria_met: [matchingRow.requirement], criteria_unmet: [] },
      runtime_qc_report: {
        verdict: "PASS",
        passed: true,
        execution_type: "docker_live",
        language: "python",
        filename: "app.py",
        source: "live_execution",
        qc_assessment: {
          qc_verdict: "PASS",
          confidence: "HIGH",
          findings: [],
          remediation: [],
          deployment_safe: true,
          source: "deterministic",
        },
        preservation_report: {
          verdict: "PRESERVED",
          reason: "All baseline tests preserved",
        },
      },
      equivalence_report: {
        schema_version: "equivalence_report.v1",
        report_id: "eq-1",
        mission_id: "mission-receipt-1",
        generated_at: "2026-12-16T00:00:00Z",
        status: "passed",
        passed: true,
        blocking: false,
        enforcement_enabled: false,
        risk_level: "low",
        checks: [],
        findings: [],
        evidence_refs: [],
        source: "deterministic",
        behavioural_evidence_state: "verified",
      },
    } as unknown as MissionChainTrace;

    const summary = buildRequirementReceipts(mission, trace);
    expect(summary.blocked).toBe(false);
    expect(summary.gates.runtimeQc.tone).toBe("healthy");
    expect(summary.gates.preservation.tone).toBe("healthy");
    expect(summary.gates.behavioural.tone).toBe("healthy");
    expect(summary.items).toHaveLength(2);
    expect(summary.items.every((item) => item.status === "unverified")).toBe(true);
  });

  it("credits only the exact requirement with a passing assertion on this revision", () => {
    const mission = withChecks([matchingRow], { stale_evidence_invalidated: true });
    const receipts = buildRequirementReceipts(mission, null);
    expect(receipts.items.map((item) => item.status)).toEqual(["verified", "unverified"]);
    expect(receipts.items[0].evidence).toContain("test_reject_duplicate");
    expect(receipts.items[1].evidence).toContain("No passing assertion");

    const pending = buildRequirementReceipts({ ...mission, state: "RUNNING" }, null);
    expect(pending.items[0].status).toBe("unverified");
    expect(pending.items[0].evidence).toContain("Awaiting mission completion");
  });

  it.each([
    { requirement: matchingRow.requirement.toLowerCase() },
    { artifact_digest: "b".repeat(64) },
    { artifact_digest: undefined },
    { status: "unverified" },
    { evidence_sources: ["impl_coverage(95%):abcd", "runtime_qc:abcd"] },
    { evidence_sources: ["assertion:   "] },
    { evidence_sources: [123, null, "test_duplicate"] },
    { evidence_sources: "assertion:test_duplicate" },
  ])("rejects unsupported or mismatched evidence %j", (patch) => {
    const mission = withChecks([null, { ...matchingRow, ...patch }]);
    expect(buildRequirementReceipts(mission, null).items[0].status).toBe("unverified");
  });

  it("ignores an absent digest, a malformed matrix, or a report for another mission", () => {
    for (const mission of [
      withChecks([matchingRow], { artifact_digest: undefined }),
      withChecks([{ ...matchingRow, artifact_digest: "  " }], { artifact_digest: "  " }),
      withChecks([matchingRow], { mission_id: "other-mission" }),
      withChecks([matchingRow], { mission_id: undefined }),
      withChecks({ row: matchingRow }),
    ]) {
      expect(buildRequirementReceipts(mission, null).items[0].status).toBe("unverified");
    }
    expect(buildRequirementReceipts(null, null).items).toEqual([]);
  });

  it("rejects a matching row and matrix when the current test evidence differs", () => {
    const mission = withChecks([matchingRow]);
    const pass = { verdict: "PASS", passed: true, artifact_digest: digest };
    for (const trace of [
      { runtime_qc_report: { ...pass, artifact_digest: "b".repeat(64) } },
      { runtime_qc_report: { ...pass, artifact_digest: undefined } },
      { runtime_qc_report: { ...pass, passed: false } },
      { equivalence_report: { behavioural: { status: "passed", artifact_digest: "old" } } },
    ]) {
      const result = buildRequirementReceipts(mission, trace as unknown as MissionChainTrace);
      expect(result.items[0].status).toBe("unverified");
    }
  });

  it("never lets a passing row override contradictory evidence", () => {
    for (const status of ["failed", "unverified"]) {
      const contrary = { ...matchingRow, status };
      for (const rows of [[matchingRow, contrary], [contrary, matchingRow]]) {
        const receipts = buildRequirementReceipts(withChecks(rows), null);
        expect(receipts.items[0].status).toBe(status);
      }
    }
    const trace = {
      delivery_summary: { criteria_unmet: [matchingRow.requirement] },
    } as unknown as MissionChainTrace;
    expect(buildRequirementReceipts(withChecks([matchingRow]), trace).items[0].status).toBe("failed");
  });

  it("cannot verify an assertion from a dry run", () => {
    const trace = { runtime_qc_report: { verdict: "DRY_RUN" } } as unknown as MissionChainTrace;
    const receipts = buildRequirementReceipts(withChecks([matchingRow]), trace);
    expect(receipts.items[0].status).toBe("unverified");
  });

  it("preserves a failed comparison even when its summary claims success", () => {
    const trace = {
      equivalence_report: {
        behavioural_evidence_state: "verified",
        behavioural: { status: "FAILED" },
        behavioural_enforcement_enabled: false,
      },
    } as unknown as MissionChainTrace;
    const summary = buildRequirementReceipts(withChecks([matchingRow]), trace);
    expect(summary.gates.behavioural.label).toBe("Advisory (Failed)");
    expect(summary.items[0].status).toBe("unverified");
  });

  it("preserves failure and blocked gate precedence over a passing assertion", () => {
    const mission = withChecks([matchingRow]);
    const blocked = makeMission({
      state: "VERIFIED",
      metadata: { ...mission.metadata, last_chain_event_type: "MISSION_COMPLETION_BLOCKED" },
    });
    expect(buildRequirementReceipts(blocked, null).items[0].status).toBe("blocked");
    const regressed = makeMission({
      metadata: { ...mission.metadata, preservation_report: { verdict: "REGRESSED" } },
    });
    expect(buildRequirementReceipts(regressed, null).items[0].status).toBe("failed");
    const failed = makeMission({ state: "FAILED", metadata: mission.metadata });
    expect(buildRequirementReceipts(failed, null).items[0].status).toBe("failed");
  });

  it("extracts gap analysis, web error sweep, and non-UI entrypoint sweep summaries", () => {
    const webMission = makeMission({
      metadata: {
        gap_analysis_report: {
          verdict: "FAIL",
          counts: { files_scanned: 66, blocking: 3, warnings: 2, truncation: 1, cross_slice_wiring: 1 },
          blocking_gaps: [{ message: "index.html is truncated" }],
          summary: "Gap analysis FAIL",
        },
        error_sweep_report: {
          verdict: "FAIL",
          pageErrors: ["TypeError: boom"],
          consoleErrors: ["404"],
          deadClicks: ["Start"],
          interactionSweep: [{ label: "Start" }],
        },
      },
    });
    const webSummary = extractGapAndSweepSummary(webMission);
    expect(webSummary).not.toBeNull();
    expect(webSummary?.gapVerdict).toBe("FAIL");
    expect(webSummary?.truncationCount).toBe(1);
    expect(webSummary?.sweepMode).toBe("web");
    expect(webSummary?.pageErrorCount).toBe(1);
    expect(webSummary?.deadClickCount).toBe(1);
    expect(webSummary?.findings[0]).toBe("index.html is truncated");

    const cliMission = makeMission({
      metadata: {
        entrypoint_sweep_report: {
          verdict: "FAIL",
          entrypoint: "main.py",
          exit_code: 1,
          tracebacks: ["SyntaxError: invalid syntax"],
        },
      },
    });
    const cliSummary = extractGapAndSweepSummary(cliMission);
    expect(cliSummary?.sweepMode).toBe("non_ui");
    expect(cliSummary?.entrypoint).toBe("main.py");
    expect(cliSummary?.entrypointExitCode).toBe(1);
    expect(cliSummary?.findings[0]).toBe("SyntaxError: invalid syntax");
  });

  it("marks requirements blocked when completion gate parked mission", () => {
    const mission = makeMission({
      state: "VERIFIED",
      metadata: {
        ...makeMission().metadata,
        last_chain_event_type: "MISSION_COMPLETION_BLOCKED",
        chain_trace: [
          {
            event_type: "MISSION_COMPLETION_BLOCKED",
            details: { gate: "preservation", reason: "2 baseline tests regressed" },
          },
        ],
      },
    });
    const summary = buildRequirementReceipts(mission, null);
    expect(summary.blocked).toBe(true);
    expect(summary.blockReason).toContain("2 baseline tests regressed");
    expect(summary.items.every((item) => item.status === "blocked")).toBe(true);
  });

  it("marks requirements failed when runtime QC fails and unverified on dry-run", () => {
    const mission = makeMission({ state: "VERIFIED" });
    const failedTrace = {
      mission_id: "mission-receipt-1",
      routing_enforced: true,
      logicnode_count: 1,
      events: [],
      runtime_qc_report: {
        verdict: "FAIL",
        passed: false,
        execution_type: "docker_live",
        language: "python",
        filename: "app.py",
        source: "live_execution",
        qc_assessment: {
          qc_verdict: "FAIL",
          confidence: "HIGH",
          findings: ["AssertionError"],
          remediation: [],
          deployment_safe: false,
          source: "deterministic",
        },
      },
    } as unknown as MissionChainTrace;

    const failed = buildRequirementReceipts(mission, failedTrace);
    expect(failed.gates.runtimeQc.tone).toBe("critical");
    expect(failed.items.every((item) => item.status === "failed")).toBe(true);

    const dryRunTrace = {
      ...failedTrace,
      runtime_qc_report: {
        verdict: "DRY_RUN",
        passed: false,
        execution_type: "dry_run",
        language: "python",
        filename: "app.py",
        source: "live_execution",
        qc_assessment: {
          qc_verdict: "ADVISORY",
          confidence: "LOW",
          findings: [],
          remediation: [],
          deployment_safe: false,
          source: "advisory",
        },
      },
    } as unknown as MissionChainTrace;
    const unverified = buildRequirementReceipts(mission, dryRunTrace);
    expect(unverified.gates.runtimeQc.tone).toBe("warning");
    expect(unverified.items.every((item) => item.status === "unverified")).toBe(true);
  });

  it("falls back to metadata preservation_report and equivalence_report.status === 'passed'", () => {
    const mission = makeMission({
      state: "COMPLETE",
      metadata: {
        ...makeMission().metadata,
        preservation_report: {
          verdict: "PRESERVED",
          reason: "All baseline passing tests preserved",
        },
        equivalence_report: {
          schema_version: "equivalence_report.v1",
          report_id: "eq-fallback",
          mission_id: "mission-receipt-1",
          generated_at: "2026-12-16T00:00:00Z",
          status: "passed",
          passed: false,
          blocking: false,
          enforcement_enabled: false,
          risk_level: "low",
          checks: [],
          findings: [],
          evidence_refs: [],
          source: "deterministic",
        },
      },
    });
    const summary = buildRequirementReceipts(mission, null);
    expect(summary.gates.preservation.tone).toBe("healthy");
    expect(summary.gates.preservation.label).toBe("Preserved");
    expect(summary.gates.behavioural.tone).toBe("healthy");
    expect(summary.gates.behavioural.label).toBe("Contract Passed");
    expect(summary.items.every((item) => item.status === "unverified")).toBe(true);
  });

  it("treats unenforced behavioural failure as advisory on COMPLETE builds and critical when enforced", () => {
    const passingQc = {
      verdict: "PASS",
      passed: true,
      execution_type: "docker_live",
      language: "python",
      filename: "csv_stats.py",
      source: "live_execution",
      qc_assessment: {
        qc_verdict: "PASS",
        confidence: "HIGH",
        findings: [],
        remediation: [],
        deployment_safe: true,
        source: "deterministic",
      },
    };
    const advisoryMission = makeMission({
      state: "COMPLETE",
      metadata: {
        ...makeMission().metadata,
        runtime_qc_report: passingQc,
        equivalence_report: {
          schema_version: "equivalence_report.v1",
          report_id: "eq-advisory",
          mission_id: "mission-receipt-1",
          generated_at: "2026-12-16T00:00:00Z",
          status: "review_required",
          passed: false,
          blocking: false,
          enforcement_enabled: false,
          behavioural_enforcement_enabled: false,
          risk_level: "low",
          checks: [],
          findings: [],
          evidence_refs: [],
          source: "deterministic",
          behavioural: { status: "failed" },
        },
      },
    });
    const advisory = buildRequirementReceipts(advisoryMission, null);
    expect(advisory.gates.behavioural.label).toBe("Advisory (Failed)");
    expect(advisory.gates.behavioural.tone).toBe("warning");
    expect(advisory.items.every((item) => item.status === "unverified")).toBe(true);
    const withAssertion = makeMission({
      metadata: { ...withChecks([matchingRow]).metadata, ...advisoryMission.metadata },
    });
    const warned = buildRequirementReceipts(withAssertion, null);
    expect(warned.items[0].status).toBe("unverified");
    expect(warned.items[0].evidence).toContain("behavioural check failed");

    const enforcedMission = makeMission({
      state: "COMPLETE",
      metadata: {
        ...advisoryMission.metadata,
        equivalence_report: {
          ...(advisoryMission.metadata?.equivalence_report as Record<string, unknown>),
          behavioural_enforcement_enabled: true,
        },
      },
    });
    const enforced = buildRequirementReceipts(enforcedMission, null);
    expect(enforced.gates.behavioural.label).toBe("Failed");
    expect(enforced.gates.behavioural.tone).toBe("critical");
    expect(enforced.items.every((item) => item.status === "failed")).toBe(true);
  });
});
