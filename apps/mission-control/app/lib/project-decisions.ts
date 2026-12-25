export type ProjectDecisionStatus = "suggested" | "approved" | "pinned" | "superseded" | "forgotten";

export type ProjectDecisionRecord = {
  decision_id: string;
  project_id: string;
  decision_key: string;
  title: string;
  value: string;
  rationale?: string | null;
  source: string;
  owner: string;
  effective_revision?: string | null;
  status: ProjectDecisionStatus;
  supersedes_decision_id?: string | null;
  created_at?: string;
  updated_at?: string;
};

export type ProjectDecisionsResponse = {
  project_id: string;
  active_decisions: ProjectDecisionRecord[];
  pending_suggestions: ProjectDecisionRecord[];
};

export type VersionPlanSection = {
  reversible?: boolean;
  reason?: string;
  note?: string;
  migration_files?: string[];
  untested_recovery_files?: string[];
  effects?: unknown[];
  target_commit?: string;
};

export type ProjectAcceptedVersionRecord = {
  version_id: string;
  project_id: string;
  mission_id: string;
  workspace_id?: string | null;
  git_commit?: string | null;
  bundle_digest?: string | null;
  sow_digest?: string | null;
  is_current: boolean;
  code_plan?: VersionPlanSection;
  data_plan?: VersionPlanSection;
  external_effects?: VersionPlanSection;
  accepted_by: string;
  accepted_at: string;
};

export type ProjectVersionRestoreResponse = {
  project_id: string;
  version_id: string;
  preserves_current_pointer: boolean;
  restored_workspace?: { workspace_id?: string; base_commit?: string; error?: string } | null;
  code_plan: VersionPlanSection;
  data_plan: VersionPlanSection;
  external_effects_plan: VersionPlanSection;
};

function apiProxyBase(): string {
  if (typeof process !== "undefined" && process.env.NEXT_PUBLIC_API_PROXY_BASE_URL) {
    return process.env.NEXT_PUBLIC_API_PROXY_BASE_URL.replace(/\/+$/, "");
  }
  return "/api/gateway";
}

const DEFAULT_TIMEOUT_MS = 10_000;

async function fetchWithTimeout(input: string, init?: RequestInit): Promise<Response> {
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), DEFAULT_TIMEOUT_MS);
  try {
    return await fetch(input, {
      ...init,
      signal: init?.signal ?? controller.signal,
    });
  } finally {
    clearTimeout(timeoutId);
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetchWithTimeout(`${apiProxyBase()}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });
  if (!resp.ok) {
    const text = await resp.text().catch(() => "");
    throw new Error(text || `HTTP ${resp.status}`);
  }
  return (await resp.json()) as T;
}

export function partitionProjectDecisions(decisions: ProjectDecisionRecord[]): {
  authoritative: ProjectDecisionRecord[];
  suggestions: ProjectDecisionRecord[];
  history: ProjectDecisionRecord[];
} {
  return {
    authoritative: decisions.filter((d) => d.status === "pinned" || d.status === "approved"),
    suggestions: decisions.filter((d) => d.status === "suggested"),
    history: decisions.filter((d) => d.status === "superseded"),
  };
}

export function formatVersionRestoreSummary(version: ProjectAcceptedVersionRecord): {
  codeLabel: string;
  dataReversible: boolean;
  dataLabel: string;
  externalLabel: string;
} {
  const dataRev = version.data_plan?.reversible !== false;
  const dataReason =
    version.data_plan?.reason ??
    (dataRev ? "No schema conflicts" : "Schema change without tested recovery is not reversible.");
  const extCount = Array.isArray(version.external_effects?.effects)
    ? version.external_effects.effects.length
    : 0;
  return {
    codeLabel: `Commit ${(version.git_commit || version.version_id).slice(0, 12)} (restores into new workspace)`,
    dataReversible: dataRev,
    dataLabel: dataReason,
    externalLabel: extCount > 0 ? `${extCount} external effect(s) require manual review` : "No external effects",
  };
}

export async function fetchProjectDecisions(projectId: string): Promise<ProjectDecisionsResponse> {
  return requestJson<ProjectDecisionsResponse>(
    `/v1/operations/projects/${encodeURIComponent(projectId)}/decisions`,
  );
}

export async function createProjectDecision(
  projectId: string,
  payload: {
    decision_key: string;
    title: string;
    value: string;
    rationale?: string;
    status?: "suggested" | "approved" | "pinned";
    supersede_active?: boolean;
  },
): Promise<ProjectDecisionRecord> {
  return requestJson<ProjectDecisionRecord>(
    `/v1/operations/projects/${encodeURIComponent(projectId)}/decisions`,
    { method: "POST", body: JSON.stringify(payload) },
  );
}

export async function updateProjectDecision(
  projectId: string,
  decisionId: string,
  payload: {
    status: ProjectDecisionStatus;
    value?: string;
    title?: string;
    rationale?: string;
  },
): Promise<ProjectDecisionRecord> {
  return requestJson<ProjectDecisionRecord>(
    `/v1/operations/projects/${encodeURIComponent(projectId)}/decisions/${encodeURIComponent(decisionId)}`,
    { method: "PATCH", body: JSON.stringify(payload) },
  );
}

export async function exportProjectDecisionsBundle(projectId: string): Promise<Record<string, unknown>> {
  return requestJson<Record<string, unknown>>(
    `/v1/operations/projects/${encodeURIComponent(projectId)}/decisions/export`,
  );
}

export async function fetchProjectAcceptedVersions(
  projectId: string,
): Promise<ProjectAcceptedVersionRecord[]> {
  return requestJson<ProjectAcceptedVersionRecord[]>(
    `/v1/operations/projects/${encodeURIComponent(projectId)}/versions`,
  );
}

export async function restoreProjectAcceptedVersion(
  projectId: string,
  versionId: string,
): Promise<ProjectVersionRestoreResponse> {
  return requestJson<ProjectVersionRestoreResponse>(
    `/v1/operations/projects/${encodeURIComponent(projectId)}/versions/${encodeURIComponent(versionId)}/restore`,
    { method: "POST", body: JSON.stringify({}) },
  );
}
