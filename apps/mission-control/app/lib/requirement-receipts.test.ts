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

describe("buildRequirementReceipts", () => {
  it("marks acceptance & functional criteria verified for COMPLETE missions with passing QC", () => {
    const mission = makeMission();
    const trace = {
      mission_id: "mission-receipt-1",
      routing_enforced: true,
      logicnode_count: 1,
      events: [],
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
    expect(summary.items.every((item) => item.status === "verified")).toBe(true);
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
    expect(summary.items.every((item) => item.status === "verified")).toBe(true);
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
    expect(advisory.items.every((item) => item.status === "verified")).toBe(true);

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
