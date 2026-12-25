import type {
  LlmUsageSummary,
  MissionBuildArtifactRecord,
  MissionChainTrace,
  MissionEvent,
  MissionRecord,
  WorkspaceDiffResponse,
  WorkspaceFileResponse,
  WorkspaceTreeResponse,
} from "../types";
import type { MissionCreatePayload, MissionStateVaultUpdate } from "../types/api";
import { ApiError, buildIdempotencyKey, fetchJson, fetchWithTimeout, missionApiUrl } from "./http";

export async function listMissions(limit: number): Promise<MissionRecord[]> {
  return fetchJson<MissionRecord[]>(missionApiUrl(`/v1/missions?limit=${limit}`));
}

export async function getMission(
  missionId: string,
  maxRetries = 3,
  signal?: AbortSignal,
): Promise<MissionRecord> {
  let attempt = 0;
  while (true) {
    try {
      return await fetchJson<MissionRecord>(
        missionApiUrl(`/v1/missions/${missionId}`),
        signal ? { signal } : undefined,
      );
    } catch (error) {
      if (
        !signal?.aborted &&
        error instanceof ApiError &&
        error.statusCode === 404 &&
        attempt < maxRetries
      ) {
        attempt++;
        await new Promise<void>((resolve) => {
          const timer = setTimeout(() => {
            signal?.removeEventListener("abort", onAbort);
            resolve();
          }, 500 * attempt);
          const onAbort = () => {
            clearTimeout(timer);
            resolve();
          };
          signal?.addEventListener("abort", onAbort, { once: true });
        });
        if (signal?.aborted) {
          throw error;
        }
        continue;
      }
      throw error;
    }
  }
}

export async function getMissionEvents(
  missionId: string,
  limit: number,
  signal?: AbortSignal,
): Promise<MissionEvent[]> {
  return fetchJson<MissionEvent[]>(
    missionApiUrl(`/v1/missions/${missionId}/events?limit=${limit}`),
    signal ? { signal } : undefined,
  );
}

export async function getMissionChainTrace(
  missionId: string,
  signal?: AbortSignal,
): Promise<MissionChainTrace> {
  return fetchJson<MissionChainTrace>(
    missionApiUrl(`/v1/missions/${missionId}/chain-trace`),
    { method: "GET", ...(signal ? { signal } : {}) },
  );
}

export async function getMissionBuildArtifact(
  missionId: string,
  artifactId: string,
): Promise<MissionBuildArtifactRecord> {
  return fetchJson<MissionBuildArtifactRecord>(
    missionApiUrl(
      `/v1/missions/${encodeURIComponent(missionId)}/build-artifacts/${encodeURIComponent(artifactId)}`,
    ),
    { method: "GET" },
  );
}

export async function listMissionBuildArtifacts(
  missionId: string,
  limit = 25,
): Promise<MissionBuildArtifactRecord[]> {
  return fetchJson<MissionBuildArtifactRecord[]>(
    missionApiUrl(
      `/v1/missions/${encodeURIComponent(missionId)}/build-artifacts?limit=${encodeURIComponent(String(limit))}`,
    ),
    { method: "GET" },
  );
}

export type MissionOutputFolderStatus = {
  missionId: string;
  path: string;
  exists: boolean;
  fileCount: number;
  totalBytes: number;
  files: Array<{
    path: string;
    sizeBytes: number;
  }>;
  canOpenFolder: boolean;
  canOpenVsCode: boolean;
};

export async function getMissionOutputFolderStatus(
  missionId: string,
): Promise<MissionOutputFolderStatus> {
  const query = new URLSearchParams({ missionId });
  const response = await fetchWithTimeout(`/api/local/output-folder-status?${query.toString()}`, {
    method: "GET",
  });
  const payload = (await response.json().catch(() => ({}))) as MissionOutputFolderStatus & {
    error?: string;
  };
  if (!response.ok) {
    throw new Error(payload.error ?? "Unable to read output folder status.");
  }
  return payload;
}

export async function openMissionOutputFolder(
  missionId: string,
): Promise<{ opened?: boolean; path?: string; error?: string }> {
  const response = await fetchWithTimeout("/api/local/open-output-folder", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ missionId }),
  });
  const payload = (await response.json().catch(() => ({}))) as {
    opened?: boolean;
    path?: string;
    error?: string;
  };
  if (!response.ok) {
    throw new Error(payload.error ?? "Unable to open output folder.");
  }
  return payload;
}

export async function openMissionOutputInVsCode(
  missionId: string,
): Promise<{ opened?: boolean; path?: string; error?: string }> {
  const response = await fetchWithTimeout("/api/local/open-vscode", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ missionId }),
  });
  const payload = (await response.json().catch(() => ({}))) as {
    opened?: boolean;
    path?: string;
    error?: string;
  };
  if (!response.ok) {
    throw new Error(payload.error ?? "Unable to open output folder in VS Code.");
  }
  return payload;
}

export async function createApprovedSow(payload: {
  feature_contract: Record<string, unknown>;
  approved_by?: string;
  unpriced_ack?: boolean;
}): Promise<{ sow_id: string; digest?: string; approved_at?: string }> {
  return fetchJson(missionApiUrl("/v1/sows"), {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function createMission(payload: MissionCreatePayload): Promise<MissionRecord> {
  return fetchJson<MissionRecord>(missionApiUrl("/v1/missions"), {
    method: "POST",
    headers: { "Idempotency-Key": buildIdempotencyKey() },
    body: JSON.stringify(payload),
  });
}

export async function updateMissionMetadata(
  missionId: string,
  metadata: Record<string, unknown>,
): Promise<MissionRecord> {
  return fetchJson<MissionRecord>(missionApiUrl(`/v1/missions/${encodeURIComponent(missionId)}`), {
    method: "PATCH",
    body: JSON.stringify({ metadata }),
  });
}

export async function continueMissionSpend(missionId: string): Promise<MissionRecord> {
  return fetchJson<MissionRecord>(
    missionApiUrl(`/v1/missions/${encodeURIComponent(missionId)}/continue-spend`),
    { method: "POST" },
  );
}

export type ResolveQcBlockPayload = {
  operator_decision?: string;
  selected_options?: Record<string, string>;
  max_repair_attempts?: number;
};

export async function resolveMissionQcBlock(
  missionId: string,
  payload: ResolveQcBlockPayload = {},
): Promise<MissionRecord> {
  return fetchJson<MissionRecord>(
    missionApiUrl(`/v1/missions/${encodeURIComponent(missionId)}/resolve-qc-block`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
}

export async function updateMissionStateWithVault(
  payload: MissionStateVaultUpdate,
): Promise<MissionRecord> {
  // In Admin Mode, this might be simplified, but keep for compat
  return fetchJson<MissionRecord>("/api/operator/mission-state", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function getMissionTokenUsage(
  missionId: string,
  signal?: AbortSignal,
): Promise<LlmUsageSummary | null> {
  try {
    return await fetchJson<LlmUsageSummary>(
      missionApiUrl(`/v1/missions/${encodeURIComponent(missionId)}/token-usage`),
      signal ? { signal } : undefined,
    );
  } catch (error) {
    if (error instanceof ApiError && error.statusCode === 404) {
      return null;
    }
    throw error;
  }
}

export async function getMissionWorkspaceTree(missionId: string): Promise<WorkspaceTreeResponse | null> {
  try {
    return await fetchJson<WorkspaceTreeResponse>(
      missionApiUrl(`/v1/missions/${encodeURIComponent(missionId)}/workspace/tree`),
    );
  } catch (error) {
    if (error instanceof ApiError && error.statusCode === 404) {
      return null;
    }
    throw error;
  }
}

export async function getMissionWorkspaceFile(
  missionId: string,
  filePath: string,
): Promise<WorkspaceFileResponse | null> {
  try {
    return await fetchJson<WorkspaceFileResponse>(
      missionApiUrl(
        `/v1/missions/${encodeURIComponent(missionId)}/workspace/file?path=${encodeURIComponent(filePath)}`,
      ),
    );
  } catch (error) {
    if (error instanceof ApiError && error.statusCode === 404) {
      return null;
    }
    throw error;
  }
}

export async function getMissionWorkspaceDiff(missionId: string): Promise<WorkspaceDiffResponse | null> {
  try {
    return await fetchJson<WorkspaceDiffResponse>(
      missionApiUrl(`/v1/missions/${encodeURIComponent(missionId)}/workspace/diff`),
    );
  } catch (error) {
    if (error instanceof ApiError && error.statusCode === 404) {
      return null;
    }
    throw error;
  }
}

export type MissionPreviewSession = {
  sessionId: string;
  missionId: string;
  mode: "web" | "non_ui";
  entryUrl: string | null;
  entryFile: string | null;
  hasDistBuild: boolean;
  needsBuildHint: boolean;
  expiresAt: number;
};

export async function startMissionPreview(missionId: string): Promise<MissionPreviewSession> {
  const response = await fetchWithTimeout("/api/local/preview", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ missionId }),
  });
  const payload = (await response.json().catch(() => ({}))) as MissionPreviewSession & {
    error?: string;
  };
  if (!response.ok) {
    throw new Error(payload.error ?? "Unable to start live app preview.");
  }
  return payload;
}

export async function stopMissionPreview(missionId: string): Promise<void> {
  const query = new URLSearchParams({ missionId });
  const response = await fetchWithTimeout(`/api/local/preview?${query.toString()}`, {
    method: "DELETE",
  });
  if (!response.ok) {
    const payload = (await response.json().catch(() => ({}))) as { error?: string };
    throw new Error(payload.error ?? "Unable to stop live app preview.");
  }
}
