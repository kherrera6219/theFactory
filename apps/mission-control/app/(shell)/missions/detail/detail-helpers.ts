import { normalizeState } from "../../../lib/format";
import type {
  FeatureContract,
  MissionChainTrace,
  MissionEvent,
  MissionRecord,
  OperationsAgentRecord,
  OperationsLogicNodeRecord,
} from "../../../lib/types";

export type MissionDetailTab =
  | "execution"
  | "agents"
  | "artifacts"
  | "contracts"
  | "events";

export const MISSION_DETAIL_TABS: readonly MissionDetailTab[] = [
  "execution",
  "agents",
  "artifacts",
  "contracts",
  "events",
] as const;

export function lifecycleEngineLabel(value: string | null | undefined): string | null {
  const normalized = (value ?? "").trim().toLowerCase();
  if (!normalized) return null;
  if (normalized === "mission_flow_v2" || normalized === "missionflow_v2") {
    return "MissionFlow V2";
  }
  if (normalized === "langgraph") return "LangGraph";
  if (normalized === "legacy_v1") return "Legacy V1";
  return value ?? null;
}

export function isAgentActive(
  agent: OperationsAgentRecord,
  missionId: string,
): boolean {
  const state = normalizeState(agent.state);
  return (
    agent.active_mission_ids.includes(missionId) &&
    state !== "IDLE" &&
    state !== "PAUSED" &&
    state !== "ERROR"
  );
}

export function nodeConfidence(node: OperationsLogicNodeRecord): number | null {
  const candidate = node.node.confidence;
  if (typeof candidate === "number" && Number.isFinite(candidate)) {
    return candidate > 1 ? candidate / 100 : candidate;
  }
  return null;
}

export function formatDeliverySummaryText(raw: unknown): string {
  const text = String(raw ?? "");
  if (text.length <= 260 || !text.endsWith("...")) return text;
  const cut = text.slice(0, 260).lastIndexOf(" ");
  return cut > 80 ? `${text.slice(0, cut)}…` : text;
}

export function collectDeliveryQualityWarnings(
  metadata: Record<string, unknown> | undefined,
): string[] {
  const meta = metadata ?? {};
  const sec = meta.security_qc_report as Record<string, unknown> | undefined;
  const vis = meta.visual_qc_report as Record<string, unknown> | undefined;
  const rqc = meta.runtime_qc_report as Record<string, unknown> | undefined;
  const eqv = meta.equivalence_report as Record<string, unknown> | undefined;
  const behav = eqv?.behavioural as Record<string, unknown> | undefined;
  const stubbed = Array.isArray(rqc?.external_deps_stubbed)
    ? (rqc.external_deps_stubbed as string[])
    : [];
  const warns: string[] = [];
  if (String(sec?.verdict ?? "").toUpperCase() === "FAIL") {
    warns.push("Security QC reported FAIL");
  }
  if (String(vis?.verdict ?? "").toUpperCase() === "FAIL") {
    warns.push("Visual/UX/Audio QC reported FAIL");
  }
  if (String(behav?.status ?? "").toLowerCase() === "failed") {
    warns.push("Behavioral equivalence reported FAILED");
  }
  if (String(rqc?.verdict ?? "").toUpperCase() === "DRY_RUN") {
    warns.push("Runtime QC was DRY_RUN (not live)");
  }
  if (stubbed.length > 0) {
    warns.push(`Typecheck stubbed external deps (${stubbed.join(", ")})`);
  }
  return warns;
}

export function computeActivePhaseElapsedLabel(params: {
  isTerminal: boolean;
  chainTraceEvents?: MissionChainTrace["events"];
  events: MissionEvent[];
  createdAt?: string | null;
}): string | null {
  if (params.isTerminal) return null;
  const latestTs =
    (params.chainTraceEvents && params.chainTraceEvents.length > 0
      ? params.chainTraceEvents[params.chainTraceEvents.length - 1]?.ts
      : null) ??
    (params.events.length > 0 ? params.events[0]?.ts : null) ??
    params.createdAt ??
    null;
  if (!latestTs) return null;
  const parsed = new Date(latestTs).getTime();
  if (Number.isNaN(parsed)) return null;
  const seconds = Math.max(0, Math.floor((Date.now() - parsed) / 1000));
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  return `${minutes}m ${seconds % 60}s`;
}

export function extractQuotedCostEstimate(
  featureContract: FeatureContract | null,
  mission: MissionRecord | null,
): FeatureContract["cost_estimate"] | null {
  return (
    featureContract?.cost_estimate ??
    (typeof mission?.metadata?.feature_contract === "object" &&
    mission.metadata.feature_contract &&
    "cost_estimate" in mission.metadata.feature_contract
      ? (
          mission.metadata.feature_contract as {
            cost_estimate?: FeatureContract["cost_estimate"];
          }
        ).cost_estimate
      : null) ??
    null
  );
}
