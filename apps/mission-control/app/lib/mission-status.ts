/**
 * One definition of what a mission *is* for display: its readable title, short
 * id, whether it is internal, and whether a completion gate has parked it.
 *
 * Mirrors services/orchestrator/orchestrator/mission_attention.py. Before this,
 * every page decided for itself: the two Knowledge Lake bootstrap rows were
 * counted as missions, completion-blocked missions showed as green "Verified"
 * (and as "active" on other pages), and every list labelled rows "mission-…".
 */

import { humanizeState, normalizeState } from "./format";
import type { MissionRecord } from "./types";

export const SYSTEM_MISSION_IDS: ReadonlySet<string> = new Set([
  "__knowledge_lake__",
  "system-knowledge-lake",
]);

export const NIGHTSHIFT_SYSTEM_MISSION_PREFIX = "system-nightshift-";

export const COMPLETION_BLOCKED_EVENT = "MISSION_COMPLETION_BLOCKED";

const TERMINAL = new Set(["COMPLETE", "FAILED", "CANCELLED"]);

type MissionLike = Pick<MissionRecord, "mission_id" | "state"> &
  Partial<Pick<MissionRecord, "prompt" | "metadata">>;

function asRecord(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function asText(value: unknown): string {
  return typeof value === "string" ? value.trim() : "";
}

export function isSystemMission(missionId: string | null | undefined): boolean {
  const cleaned = String(missionId ?? "");
  return SYSTEM_MISSION_IDS.has(cleaned) || cleaned.startsWith(NIGHTSHIFT_SYSTEM_MISSION_PREFIX);
}

/** Drops the internal Knowledge Lake rows from a mission list. */
export function withoutSystemMissions<T extends { mission_id: string }>(missions: T[]): T[] {
  return missions.filter((mission) => !isSystemMission(mission.mission_id));
}

export function isCompletionBlocked(mission: MissionLike): boolean {
  if (TERMINAL.has(normalizeState(mission.state))) return false;
  const metadata = asRecord(mission.metadata);
  return asText(metadata?.last_chain_event_type) === COMPLETION_BLOCKED_EVENT;
}

export type BlockReason = { gate: string; reason: string };

function lastBlockedRecord(metadata: Record<string, unknown>): Record<string, unknown> | null {
  for (const key of ["chain_trace", "chain_events"]) {
    const list = metadata[key];
    if (!Array.isArray(list)) continue;
    for (let index = list.length - 1; index >= 0; index -= 1) {
      const record = asRecord(list[index]);
      if (record && asText(record.event_type) === COMPLETION_BLOCKED_EVENT) return record;
    }
  }
  return null;
}

function formatUsd(value: unknown): string | null {
  return typeof value === "number" && Number.isFinite(value) ? `$${value.toFixed(4)}` : null;
}

/** Why a completion gate stopped the mission, in operator language. */
export function completionBlockReason(mission: MissionLike): BlockReason | null {
  if (!isCompletionBlocked(mission)) return null;
  const metadata = asRecord(mission.metadata) ?? {};
  const spendCap = asRecord(metadata.spend_cap);
  if (metadata.spend_cap_hit === true || asText(spendCap?.state) === "pause") {
    const actual = formatUsd(spendCap?.actual_usd);
    const cap = formatUsd(spendCap?.cap_usd);
    const amounts = actual && cap ? ` (${actual} spent of a ${cap} cap)` : "";
    return {
      gate: "Spend cap",
      reason: `LLM spend passed the approved cap${amounts}; approve more budget to finish.`,
    };
  }
  const details = asRecord(lastBlockedRecord(metadata)?.details);
  const gate = asText(details?.gate) || "completion gate";
  const reason = asText(details?.reason) || "A completion gate refused this mission.";
  return { gate: humanizeState(gate), reason };
}

export type QcBlockerStructuredQuestion = {
  id: string;
  question: string;
  impact?: string;
  recommended_default: string;
  options: string[];
};

export type QcBlockerResolution = {
  gate: string;
  status: string;
  awaitingUserDecision: boolean;
  needsUserInput: boolean;
  attemptsRun: number;
  diagnosisSummary: string;
  rootCauses: string[];
  conversationalReply: string;
  questions: string[];
  questionsStructured: QcBlockerStructuredQuestion[];
  generatedAt: string | null;
};

/** Extract (or synthesize) PM chat QC blocker diagnosis and selectable options. */
export function getQcBlockerResolution(mission: MissionLike | null | undefined): QcBlockerResolution | null {
  if (!mission || !isCompletionBlocked(mission)) return null;
  const block = completionBlockReason(mission);
  if (!block || block.gate === "Spend cap") return null;

  const metadata = asRecord(mission.metadata) ?? {};
  const rawRes = asRecord(metadata.qc_blocker_resolution);
  const rawQuestions = Array.isArray(rawRes?.questions_structured) ? rawRes.questions_structured : [];
  const structured: QcBlockerStructuredQuestion[] = [];
  for (const [idx, item] of rawQuestions.entries()) {
    const obj = asRecord(item);
    if (!obj) continue;
    const question = asText(obj.question);
    const options = Array.isArray(obj.options)
      ? obj.options.map((o) => asText(o)).filter(Boolean)
      : [];
    if (!question || options.length === 0) continue;
    const recommended = asText(obj.recommended_default) || options[0];
    structured.push({
      id: asText(obj.id) || `qc_decision_${idx + 1}`,
      question,
      impact: asText(obj.impact) || undefined,
      recommended_default: recommended,
      options,
    });
  }

  const research = asRecord(metadata.runtime_qc_research);
  const qcReport = asRecord(metadata.runtime_qc_report);
  const diagnosisSummary =
    asText(rawRes?.diagnosis_summary) ||
    asText(research?.diagnosis_summary) ||
    asText(qcReport?.stderr_preview).split(/\r?\n/).find(Boolean) ||
    block.reason;

  const rootCauses = (
    Array.isArray(rawRes?.root_causes)
      ? rawRes.root_causes
      : Array.isArray(research?.root_causes)
        ? research.root_causes
        : []
  )
    .map((c) => asText(c))
    .filter(Boolean);

  if (structured.length > 0) {
    return {
      gate: asText(rawRes?.gate) || block.gate,
      status: asText(rawRes?.status) || "awaiting_user_decision",
      awaitingUserDecision: rawRes?.awaiting_user_decision !== false,
      needsUserInput: rawRes?.needs_user_input !== false,
      attemptsRun: typeof rawRes?.attempts_run === "number" ? rawRes.attempts_run : 0,
      diagnosisSummary,
      rootCauses: rootCauses.length > 0 ? rootCauses : [diagnosisSummary],
      conversationalReply:
        asText(rawRes?.conversational_reply) ||
        `I researched why ${block.gate} paused this build: ${diagnosisSummary}`,
      questions: structured.map((q) => q.question),
      questionsStructured: structured,
      generatedAt: asText(rawRes?.generated_at) || null,
    };
  }

  const fallbackOptions: QcBlockerStructuredQuestion[] =
    block.gate.toLowerCase().includes("preservation")
      ? [
          {
            id: "preservation_resolution",
            question: "Baseline preservation checks detected regressions. How should the agents proceed?",
            impact: "Controls whether the specialist keeps existing legacy behavior or authorizes updating the baseline.",
            recommended_default: "Repair the generated patch so all existing baseline tests pass",
            options: [
              "Repair the generated patch so all existing baseline tests pass",
              "Authorize updating the affected legacy behavior and re-verify QC",
              "Narrow scope to minimal non-breaking edits and retry",
            ],
          },
        ]
      : [
          {
            id: "qc_repair_direction",
            question: "Runtime QC stopped completion. How should the agents research and fix it?",
            impact: "Re-runs root-cause diagnosis, multi-file surgical repair, and full verification.",
            recommended_default: "Run multi-file agent diagnosis and repair against the full project tree",
            options: [
              "Run multi-file agent diagnosis and repair against the full project tree",
              "Adjust mismatched tests or edge assumptions while keeping core SOW features intact",
              "Simplify blocking optional scope to guarantee a passing runnable build",
            ],
          },
        ];

  return {
    gate: block.gate,
    status: "awaiting_user_decision",
    awaitingUserDecision: true,
    needsUserInput: true,
    attemptsRun: typeof qcReport?.repair_attempts === "number" ? qcReport.repair_attempts : 0,
    diagnosisSummary,
    rootCauses: rootCauses.length > 0 ? rootCauses : [diagnosisSummary],
    conversationalReply: `I reviewed why ${block.gate} stopped this mission: ${diagnosisSummary}. Pick an option below or tell me how you want the agents to resolve it.`,
    questions: fallbackOptions.map((q) => q.question),
    questionsStructured: fallbackOptions,
    generatedAt: null,
  };
}

/** Why a FAILED mission failed (metadata.failure_reason or its MISSION_FAILED event). */
export function missionFailureReason(mission: MissionLike): string | null {
  if (normalizeState(mission.state) !== "FAILED") return null;
  const metadata = asRecord(mission.metadata) ?? {};
  const stored = asText(metadata.failure_reason);
  if (stored) return stored;
  for (const key of ["chain_trace", "chain_events"]) {
    const list = metadata[key];
    if (!Array.isArray(list)) continue;
    for (let index = list.length - 1; index >= 0; index -= 1) {
      const record = asRecord(list[index]);
      if (record && asText(record.event_type) === "MISSION_FAILED") {
        const reason = asText(asRecord(record.details)?.reason);
        if (reason) return reason;
      }
    }
  }
  return null;
}

/** "Blocked" for parked missions, otherwise the humanized state. */
export function missionDisplayState(mission: MissionLike): string {
  return isCompletionBlocked(mission) ? "Blocked" : humanizeState(mission.state);
}

/** CSS tone for a mission's state pill. */
export function missionStateTone(mission: MissionLike): "healthy" | "warning" | "critical" | "info" {
  if (isCompletionBlocked(mission)) return "warning";
  const state = normalizeState(mission.state);
  if (state === "FAILED" || state === "CANCELLED") return "critical";
  if (state === "COMPLETE" || state === "VERIFIED") return "healthy";
  return "info";
}

/** "mission-5b6e6a8e" — enough to tell rows apart, short enough for a list. */
export function shortMissionId(missionId: string): string {
  const match = /^(mission-[0-9a-f]{8})/i.exec(missionId);
  if (match) return match[1];
  return missionId.length > 20 ? `${missionId.slice(0, 19)}…` : missionId;
}

/** A readable mission name: contract title, operator name, or the prompt's first line. */
export function missionTitle(mission: MissionLike): string {
  const metadata = asRecord(mission.metadata) ?? {};
  const featureContract = asRecord(metadata.feature_contract);
  const contract = asRecord(metadata.contract);
  const missionContract = asRecord(metadata.mission_contract);
  const candidates = [
    asText(metadata.operator_name),
    asText(featureContract?.title),
    asText(contract?.title),
    asText(missionContract?.title),
    asText(metadata.mission_name),
    asText(metadata.name),
    asText(mission.prompt).split(/\r?\n/)[0] ?? "",
  ];
  const title = candidates.find((value) => value.length > 0);
  if (!title) return shortMissionId(mission.mission_id);
  return title.length > 90 ? `${title.slice(0, 89)}…` : title;
}

/** Lower-cased text a mission search should match: id, title, prompt, type, language. */
export function missionSearchText(
  mission: MissionLike & Partial<Pick<MissionRecord, "mission_type" | "requested_target_language">>,
): string {
  return [
    mission.mission_id,
    missionTitle(mission),
    asText(mission.prompt),
    missionDisplayState(mission),
    asText(mission.mission_type ?? ""),
    asText(mission.requested_target_language ?? ""),
  ]
    .join(" ")
    .toLowerCase();
}
