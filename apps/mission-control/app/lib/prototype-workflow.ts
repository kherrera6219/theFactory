export type PrototypeScreenState = "empty" | "loading" | "error" | "success";

export type PrototypeViewOption = {
  id: string;
  title: string;
  kind?: string;
  status: "pending" | "approved" | "rejected";
  states?: PrototypeScreenState[];
};

export type PrototypeOptionContract = {
  enabled: boolean;
  likelyUsd: number;
  viewports: string[];
  states: PrototypeScreenState[];
  views: PrototypeViewOption[];
};

export type WorkflowReplaySummary = {
  workflow_name?: string;
  status: "passed" | "failed" | "needs_remap_confirmation" | "deleted";
  passed: boolean;
  reason?: string;
  backend_mode?: string;
  real_integration_verified?: boolean;
  visual_signoff_separate?: boolean;
  fixture_identity?: string;
};

export type BeforeAfterComparison = {
  viewport: string;
  before_label: string;
  after_label: string;
  visual_signoff: "pending" | "approved" | "rejected";
  behavior_status: "passed" | "failed" | "unverified";
};

export function summarizeWorkflowReplay(replay?: WorkflowReplaySummary | null): {
  tone: "healthy" | "warning" | "critical";
  label: string;
  integrationNote: string;
} {
  if (!replay) {
    return {
      tone: "warning",
      label: "No recorded workflow replay",
      integrationNote: "Not exercised",
    };
  }
  const backendMode = (replay.backend_mode ?? "mock").toLowerCase();
  const integrationNote =
    backendMode === "real" && replay.real_integration_verified
      ? "Real integration verified"
      : `Mock / Fixture (${backendMode}) — not a real backend integration`;
  if (replay.passed && replay.status === "passed") {
    return { tone: "healthy", label: "Workflow passed", integrationNote };
  }
  if (replay.status === "needs_remap_confirmation") {
    return { tone: "warning", label: "Remap confirmation required", integrationNote };
  }
  return {
    tone: "critical",
    label: replay.reason ? `Workflow failed: ${replay.reason}` : "Workflow failed",
    integrationNote,
  };
}

export function isVisualSignoffSeparateFromBehavior(
  comparison?: BeforeAfterComparison | null,
): boolean {
  if (!comparison) return true;
  return (
    comparison.visual_signoff === "approved" ||
    comparison.visual_signoff === "rejected" ||
    comparison.behavior_status !== undefined
  );
}
