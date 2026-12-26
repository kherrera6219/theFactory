import { normalizeState } from "./format";
import { completionBlockReason, isCompletionBlocked, missionFailureReason } from "./mission-status";
import type {
  EquivalenceReport,
  FeatureContract,
  MissionChainTrace,
  MissionRecord,
  RuntimeQcReport,
} from "./types";

export type ReceiptStatus = "verified" | "failed" | "blocked" | "unverified";
export type GateTone = "healthy" | "warning" | "critical" | "neutral";

export type RequirementReceiptItem = {
  id: string;
  text: string;
  category: "acceptance" | "functional";
  status: ReceiptStatus;
  evidence: string;
};

export type GateReceiptSummary = {
  label: string;
  tone: GateTone;
  detail?: string;
};

export type MissionReceiptsSummary = {
  items: RequirementReceiptItem[];
  gates: {
    runtimeQc: GateReceiptSummary;
    preservation: GateReceiptSummary;
    behavioural: GateReceiptSummary;
  };
  blocked: boolean;
  blockReason: string | null;
};

function asRecord(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function asStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.map((item) => (typeof item === "string" ? item.trim() : "")).filter(Boolean);
}

// Older reports marked keyword overlap plus a passing build as verified. Only a
// named assertion tied to the exact requirement and report revision is proof.
function requirementChecks(value: unknown, missionId: string | undefined) {
  const checks = new Map<string, { failed: boolean; assertion?: string }>();
  const report = asRecord(value);
  const digest = report?.artifact_digest;
  if (
    !missionId || !report || !Array.isArray(report.matrix) ||
    report.mission_id !== missionId ||
    typeof digest !== "string" || !digest.trim()
  ) return checks;

  for (const raw of report.matrix) {
    const row = asRecord(raw);
    if (!row || row.artifact_digest !== digest || typeof row.requirement !== "string") continue;
    const text = row.requirement.trim();
    const assertion = asStringArray(row.evidence_sources)
      .find((source) => source.startsWith("assertion:"))
      ?.slice("assertion:".length).trim();
    const prior = checks.get(text);
    // Conflicting rows must never promote a failed or unverified requirement.
    if (row.status === "failed" || prior?.failed) {
      checks.set(text, { failed: true });
    } else if (row.status === "verified" && assertion && (!prior || prior.assertion)) {
      checks.set(text, { failed: false, assertion });
    } else {
      checks.set(text, { failed: false });
    }
  }
  return checks;
}

export function buildRequirementReceipts(
  mission: MissionRecord | null,
  chainTrace: MissionChainTrace | null,
): MissionReceiptsSummary {
  const metadata = asRecord(mission?.metadata);
  const featureContract =
    chainTrace?.feature_contract ??
    (asRecord(metadata?.feature_contract) as FeatureContract | null);
  const runtimeQc =
    chainTrace?.runtime_qc_report ??
    (asRecord(metadata?.runtime_qc_report) as RuntimeQcReport | null);
  const equivalenceReport =
    chainTrace?.equivalence_report ??
    (asRecord(metadata?.equivalence_report) as EquivalenceReport | null);
  const deliverySummary = chainTrace?.delivery_summary ?? null;

  const blocked = mission ? isCompletionBlocked(mission) : false;
  const blockInfo = mission ? completionBlockReason(mission) : null;
  const failureReason = mission ? missionFailureReason(mission) : null;
  const missionState = normalizeState(mission?.state);

  const qcVerdict = String(
    runtimeQc?.qc_assessment?.qc_verdict ?? runtimeQc?.verdict ?? "",
  )
    .trim()
    .toUpperCase();
  const qcExecVerdict = String(runtimeQc?.verdict ?? "").trim().toUpperCase();

  let runtimeQcGate: GateReceiptSummary;
  if (!runtimeQc || qcExecVerdict === "SKIPPED") {
    runtimeQcGate = { label: "Not run", tone: "neutral", detail: "No runtime QC report recorded." };
  } else if (qcVerdict === "FAIL" || qcExecVerdict === "FAIL" || qcExecVerdict === "TIMEOUT" || qcExecVerdict === "ERROR") {
    runtimeQcGate = { label: qcVerdict || qcExecVerdict, tone: "critical", detail: "Sandbox tests or build failed." };
  } else if (qcExecVerdict === "DRY_RUN" || qcVerdict === "ADVISORY") {
    runtimeQcGate = { label: "Advisory (Dry Run)", tone: "warning", detail: "Smoke run only; no functional assertions." };
  } else if (qcVerdict === "PASS" || qcExecVerdict === "PASS") {
    runtimeQcGate = { label: "Passed", tone: "healthy", detail: "Sandbox verification passed." };
  } else {
    runtimeQcGate = { label: qcVerdict || qcExecVerdict, tone: "neutral" };
  }

  const preservationObj =
    asRecord((runtimeQc as Record<string, unknown> | null)?.preservation_report) ??
    asRecord(metadata?.preservation_report);
  const presVerdict = String(preservationObj?.verdict ?? "").trim().toUpperCase();
  let preservationGate: GateReceiptSummary;
  if (!preservationObj || !presVerdict) {
    preservationGate = { label: "N/A", tone: "neutral" };
  } else if (presVerdict === "PRESERVED") {
    preservationGate = { label: "Preserved", tone: "healthy", detail: String(preservationObj.reason ?? "") };
  } else if (presVerdict === "REGRESSED") {
    preservationGate = { label: "Regressed", tone: "critical", detail: String(preservationObj.reason ?? "") };
  } else {
    preservationGate = { label: presVerdict, tone: "warning", detail: String(preservationObj.reason ?? "") };
  }

  const behaviouralObj = asRecord(
    (equivalenceReport as Record<string, unknown> | null)?.behavioural,
  );
  const behaviouralStatuses = [
    (equivalenceReport as Record<string, unknown> | null)?.behavioural_evidence_state,
    behaviouralObj?.status,
  ].map((state) => String(state ?? "").trim().toLowerCase());
  // A summary must not hide a failed comparison in the underlying report.
  const behaviouralState = behaviouralStatuses.includes("failed")
    ? "failed"
    : behaviouralStatuses.find(Boolean);
  const equivalenceStatus = String(
    (equivalenceReport as Record<string, unknown> | null)?.status ?? "",
  )
    .trim()
    .toLowerCase();
  const equivalencePassed =
    Boolean(equivalenceReport?.passed) || equivalenceStatus === "passed";
  const behaviouralEnforced = Boolean(
    (equivalenceReport as Record<string, unknown> | null)?.behavioural_enforcement_enabled,
  );
  let behaviouralGate: GateReceiptSummary;
  if (behaviouralState === "verified" || behaviouralState === "passed") {
    behaviouralGate = { label: "Verified", tone: "healthy" };
  } else if (behaviouralState === "failed") {
    behaviouralGate =
      !behaviouralEnforced && missionState === "COMPLETE"
        ? { label: "Advisory (Failed)", tone: "warning" }
        : { label: "Failed", tone: "critical" };
  } else if (behaviouralState === "unavailable" || behaviouralState === "skipped") {
    behaviouralGate = { label: "Unavailable", tone: "warning" };
  } else if (equivalencePassed) {
    behaviouralGate = { label: "Contract Passed", tone: "healthy" };
  } else {
    behaviouralGate = { label: "Pending", tone: "neutral" };
  }

  const validation = asRecord(metadata?.requirement_validation_report);
  const checks = requirementChecks(validation, mission?.mission_id);
  // The trace and the mission may arrive at different times after a repair.
  // A consistent row and matrix alone cannot establish the current revision.
  const runtimeDigest = asRecord(runtimeQc)?.artifact_digest;
  const missionDigest = asRecord(metadata?.runtime_qc_report)?.artifact_digest;
  const behaviouralDigest = behaviouralObj?.artifact_digest;
  const currentProof =
    qcExecVerdict === "PASS" && qcVerdict === "PASS" && runtimeQc?.passed === true &&
    typeof runtimeDigest === "string" && runtimeDigest === validation?.artifact_digest &&
    (missionDigest === undefined || missionDigest === runtimeDigest) &&
    (behaviouralDigest === undefined || behaviouralDigest === runtimeDigest);
  const criteriaUnmet = new Set(asStringArray(deliverySummary?.criteria_unmet).map((c) => c.toLowerCase()));

  const acceptanceList = asStringArray(featureContract?.acceptance_criteria);
  const functionalList = asStringArray(featureContract?.functional_requirements);

  const seen = new Set<string>();
  const combined: Array<{ text: string; category: "acceptance" | "functional" }> = [];
  for (const text of acceptanceList) {
    if (!seen.has(text)) {
      seen.add(text);
      combined.push({ text, category: "acceptance" });
    }
  }
  for (const text of functionalList) {
    if (!seen.has(text)) {
      seen.add(text);
      combined.push({ text, category: "functional" });
    }
  }

  const items: RequirementReceiptItem[] = combined.map((entry, idx) => {
    const check = checks.get(entry.text);
    let status: ReceiptStatus;
    let evidence: string;

    if (blocked) {
      status = "blocked";
      evidence = blockInfo?.reason ?? "Blocked by completion gate.";
    } else if (
      criteriaUnmet.has(entry.text.toLowerCase()) ||
      missionState === "FAILED" ||
      runtimeQcGate.tone === "critical" ||
      preservationGate.tone === "critical" ||
      behaviouralGate.tone === "critical"
    ) {
      status = "failed";
      evidence =
        failureReason ??
        (preservationGate.tone === "critical"
          ? "Baseline preservation regressed."
          : runtimeQcGate.tone === "critical"
            ? "Runtime QC failed."
            : behaviouralGate.tone === "critical"
              ? "Behavioural equivalence failed."
              : "Marked unmet in delivery summary.");
    } else if (check?.failed) {
      status = "failed";
      evidence = "Requirement validation failed for this revision.";
    } else if (behaviouralState === "failed") {
      status = "unverified";
      evidence = "Advisory behavioural check failed. Review before accepting.";
    } else if (runtimeQcGate.tone === "warning") {
      status = "unverified";
      evidence = runtimeQcGate.label;
    } else if (check?.assertion && !currentProof) {
      status = "unverified";
      evidence = "The assertion and current runtime result do not confirm the same revision.";
    } else if (check?.assertion && missionState === "COMPLETE") {
      status = "verified";
      evidence = `Assertion ${check.assertion} passed.`;
    } else {
      status = "unverified";
      evidence = check?.assertion
        ? "Awaiting mission completion."
        : "No passing assertion linked to this requirement for this revision.";
    }

    return {
      id: `${entry.category}-${idx + 1}`,
      text: entry.text,
      category: entry.category,
      status,
      evidence,
    };
  });

  return {
    items,
    gates: {
      runtimeQc: runtimeQcGate,
      preservation: preservationGate,
      behavioural: behaviouralGate,
    },
    blocked,
    blockReason: blockInfo ? `${blockInfo.gate}: ${blockInfo.reason}` : null,
  };
}

export type GapAndSweepSummary = {
  gapVerdict: string | null;
  filesScanned: number;
  blockingCount: number;
  warningCount: number;
  truncationCount: number;
  crossSliceCount: number;
  gapSummary: string | null;
  sweepMode: "web" | "non_ui" | null;
  sweepVerdict: string | null;
  pageErrorCount: number;
  consoleErrorCount: number;
  deadClickCount: number;
  controlsSwept: number;
  entrypoint: string | null;
  entrypointExitCode: number | null;
  findings: string[];
};

export function extractGapAndSweepSummary(
  mission: MissionRecord | null,
): GapAndSweepSummary | null {
  const meta = asRecord(mission?.metadata);
  if (!meta) return null;
  const gap = asRecord(meta.gap_analysis_report);
  const sweep = asRecord(meta.error_sweep_report);
  const entry = asRecord(meta.entrypoint_sweep_report);
  if (!gap && !sweep && !entry) return null;

  const counts = asRecord(gap?.counts);
  const blockingGaps = Array.isArray(gap?.blocking_gaps) ? gap.blocking_gaps : [];
  const findings: string[] = [];
  for (const raw of blockingGaps) {
    const rec = asRecord(raw);
    const msg = typeof rec?.message === "string" ? rec.message.trim() : "";
    if (msg && findings.length < 4) findings.push(msg);
  }
  const pageErrors = asStringArray(sweep?.pageErrors);
  const consoleErrors = asStringArray(sweep?.consoleErrors);
  const deadClicks = asStringArray(sweep?.deadClicks);
  const interactionSweep = Array.isArray(sweep?.interactionSweep) ? sweep.interactionSweep : [];
  if (findings.length === 0) {
    for (const err of pageErrors) {
      if (findings.length < 4) findings.push(err);
    }
    for (const tb of asStringArray(entry?.tracebacks)) {
      if (findings.length < 4) findings.push(tb);
    }
  }

  const num = (v: unknown): number =>
    typeof v === "number" && Number.isFinite(v) ? v : 0;
  const numOrNull = (v: unknown): number | null =>
    typeof v === "number" && Number.isFinite(v) ? v : null;

  let sweepMode: "web" | "non_ui" | null = null;
  let sweepVerdict: string | null = null;
  if (sweep) {
    sweepMode = "web";
    sweepVerdict = typeof sweep.verdict === "string" ? sweep.verdict.toUpperCase() : null;
  } else if (entry) {
    sweepMode = "non_ui";
    sweepVerdict = typeof entry.verdict === "string" ? entry.verdict.toUpperCase() : null;
  }

  return {
    gapVerdict: typeof gap?.verdict === "string" ? gap.verdict.toUpperCase() : null,
    filesScanned: num(counts?.files_scanned),
    blockingCount: num(counts?.blocking),
    warningCount: num(counts?.warnings),
    truncationCount: num(counts?.truncation),
    crossSliceCount: num(counts?.cross_slice_wiring),
    gapSummary: typeof gap?.summary === "string" ? gap.summary : null,
    sweepMode,
    sweepVerdict,
    pageErrorCount: pageErrors.length,
    consoleErrorCount: consoleErrors.length,
    deadClickCount: deadClicks.length,
    controlsSwept: interactionSweep.length,
    entrypoint: typeof entry?.entrypoint === "string" ? entry.entrypoint : null,
    entrypointExitCode: numOrNull(entry?.exit_code),
    findings,
  };
}
