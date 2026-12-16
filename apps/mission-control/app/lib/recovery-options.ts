import { normalizeState } from "./format";
import {
  completionBlockReason,
  getQcBlockerResolution,
  isCompletionBlocked,
  missionFailureReason,
} from "./mission-status";
import type { MissionRecord } from "./types";

export type RecoveryKind =
  | "spend_cap"
  | "preservation"
  | "runtime_qc"
  | "compliance"
  | "failed"
  | "none";

export type RecoveryAction = {
  kind: RecoveryKind;
  label: string;
  href: string;
  summary: string;
};

export function buildRecoveryAction(mission: MissionRecord): RecoveryAction {
  const missionId = encodeURIComponent(mission.mission_id);
  const blocked = isCompletionBlocked(mission);
  const state = normalizeState(mission.state);

  if (blocked) {
    const block = completionBlockReason(mission);
    const gate = String(block?.gate ?? "").trim().toLowerCase();
    const reason = block?.reason ?? "Blocked by completion gate.";
    const qcResolution = getQcBlockerResolution(mission);

    if (gate.includes("spend")) {
      return {
        kind: "spend_cap",
        label: "Review Spend Cap",
        href: `/missions/detail?id=${missionId}#spend-cap`,
        summary: reason,
      };
    }

    if (gate.includes("preservation") || gate.includes("runtime")) {
      if (qcResolution?.needsUserInput) {
        return {
          kind: gate.includes("preservation") ? "preservation" : "runtime_qc",
          label: "Resolve in PM Chat",
          href: `/chat?resolveBlockedMissionId=${missionId}`,
          summary: qcResolution.diagnosisSummary || reason,
        };
      }
      return {
        kind: gate.includes("preservation") ? "preservation" : "runtime_qc",
        label: "Inspect Blocker & Retry",
        href: `/missions/detail?id=${missionId}`,
        summary: reason,
      };
    }

    return {
      kind: "compliance",
      label: "Review Gate Report",
      href: `/missions/detail?id=${missionId}`,
      summary: reason,
    };
  }

  if (state === "FAILED") {
    return {
      kind: "failed",
      label: "Inspect Failure",
      href: `/missions/detail?id=${missionId}`,
      summary: missionFailureReason(mission) ?? "The mission failed.",
    };
  }

  return {
    kind: "none",
    label: "",
    href: "",
    summary: "",
  };
}
