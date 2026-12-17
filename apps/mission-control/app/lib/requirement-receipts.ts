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
  const behaviouralState = String(
    (equivalenceReport as Record<string, unknown> | null)?.behavioural_evidence_state ??
      behaviouralObj?.status ??
      "",
  )
    .trim()
    .toLowerCase();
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

  const criteriaMet = new Set(asStringArray(deliverySummary?.criteria_met).map((c) => c.toLowerCase()));
  const criteriaUnmet = new Set(asStringArray(deliverySummary?.criteria_unmet).map((c) => c.toLowerCase()));

  const acceptanceList = asStringArray(featureContract?.acceptance_criteria);
  const functionalList = asStringArray(featureContract?.functional_requirements);

  const seen = new Set<string>();
  const combined: Array<{ text: string; category: "acceptance" | "functional" }> = [];
  for (const text of acceptanceList) {
    const key = text.toLowerCase();
    if (!seen.has(key)) {
      seen.add(key);
      combined.push({ text, category: "acceptance" });
    }
  }
  for (const text of functionalList) {
    const key = text.toLowerCase();
    if (!seen.has(key)) {
      seen.add(key);
      combined.push({ text, category: "functional" });
    }
  }

  const items: RequirementReceiptItem[] = combined.map((entry, idx) => {
    const norm = entry.text.toLowerCase();
    let status: ReceiptStatus;
    let evidence: string;

    if (blocked) {
      status = "blocked";
      evidence = blockInfo?.reason ?? "Blocked by completion gate.";
    } else if (
      criteriaUnmet.has(norm) ||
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
    } else if (
      criteriaMet.has(norm) ||
      (missionState === "COMPLETE" &&
        (runtimeQcGate.tone === "healthy" || equivalencePassed))
    ) {
      status = "verified";
      evidence =
        runtimeQcGate.tone === "healthy"
          ? `Runtime QC ${runtimeQcGate.label}`
          : "Delivered and verified against contract.";
    } else {
      status = "unverified";
      evidence =
        runtimeQcGate.tone === "warning"
          ? runtimeQcGate.label
          : "Automated requirement proof pending or advisory.";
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
