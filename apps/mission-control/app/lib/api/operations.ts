import type {
  GatewayHealth,
  MissionEvent,
  OperationsAgentIntegrationsSnapshot,
  OperationsAgentsSnapshot,
  OperationsAlertRecord,
  OperationsAuditEventRecord,
  OperationsAuditReportRecord,
  OperationsLogicNodeRecord,
  OperationsProjectRecord,
  OperationsSummary,
  PodAssignmentRecord,
} from "../types";
import type {
  OperationsAgentsQuery,
  OperationsLogicNodesQuery,
  ProjectAuditEventsQuery,
} from "../types/api";
import { ApiError, fetchJson, missionApiUrl } from "./http";

export async function getGatewayHealth(): Promise<GatewayHealth> {
  return fetchJson<GatewayHealth>(missionApiUrl("/health"));
}

export async function getGatewayReadyState(): Promise<{ ready: boolean; detail?: string }> {
  try {
    await fetchJson(missionApiUrl("/readyz"));
    return { ready: true };
  } catch (error: unknown) {
    if (error instanceof ApiError) {
      return { ready: false, detail: error.message };
    }
    return { ready: false, detail: "Readiness check failed." };
  }
}

export async function getOperationsSummary(): Promise<OperationsSummary> {
  return fetchJson<OperationsSummary>(missionApiUrl("/v1/operations/summary"));
}

export async function getOperationsAgents(
  params?: OperationsAgentsQuery,
  signal?: AbortSignal,
): Promise<OperationsAgentsSnapshot> {
  const searchParams = new URLSearchParams({
    mission_limit: String(params?.missionLimit ?? 1000),
    assignment_limit: String(params?.assignmentLimit ?? 1000),
    event_limit: String(params?.eventLimit ?? 300),
  });
  return fetchJson<OperationsAgentsSnapshot>(
    missionApiUrl(`/v1/operations/agents?${searchParams.toString()}`),
    signal ? { signal } : undefined,
  );
}

export async function getOperationsAgentIntegrations(): Promise<OperationsAgentIntegrationsSnapshot> {
  return fetchJson<OperationsAgentIntegrationsSnapshot>(missionApiUrl("/v1/operations/agent-integrations"));
}

export async function listOperationsEvents(limit: number): Promise<MissionEvent[]> {
  return fetchJson<MissionEvent[]>(missionApiUrl(`/v1/operations/events?limit=${limit}`));
}

export async function listOperationsLogicNodes(
  params: OperationsLogicNodesQuery,
  signal?: AbortSignal,
): Promise<OperationsLogicNodeRecord[]> {
  const searchParams = new URLSearchParams({ limit: String(params.limit) });
  if (params.missionId) searchParams.set("mission_id", params.missionId);
  return fetchJson<OperationsLogicNodeRecord[]>(
    missionApiUrl(`/v1/operations/logicnodes?${searchParams.toString()}`),
    signal ? { signal } : undefined,
  );
}

export async function listOperationsPodAssignments(limit: number): Promise<PodAssignmentRecord[]> {
  return fetchJson<PodAssignmentRecord[]>(missionApiUrl(`/v1/operations/pod-assignments?limit=${limit}`));
}

export async function listOperationsProjects(limit: number): Promise<OperationsProjectRecord[]> {
  return fetchJson<OperationsProjectRecord[]>(missionApiUrl(`/v1/operations/projects?limit=${limit}`));
}

export async function listProjectAuditEvents(params: ProjectAuditEventsQuery): Promise<OperationsAuditEventRecord[]> {
  const searchParams = new URLSearchParams({ limit: String(params.limit) });
  if (params.missionId) searchParams.set("mission_id", params.missionId);
  return fetchJson<OperationsAuditEventRecord[]>(missionApiUrl(`/v1/operations/projects/${params.projectId}/audit-events?${searchParams.toString()}`));
}

export async function listOperationsAlerts(limit: number): Promise<OperationsAlertRecord[]> {
  return fetchJson<OperationsAlertRecord[]>(missionApiUrl(`/v1/operations/alerts?limit=${limit}`));
}

export async function updateAlertState(
  alertId: string,
  state: "acknowledged" | "resolved",
): Promise<{ alert_id: string; state: string }> {
  return fetchJson<{ alert_id: string; state: string }>(
    missionApiUrl(`/v1/operations/alerts/${encodeURIComponent(alertId)}/state`),
    {
      method: "POST",
      body: JSON.stringify({ state }),
    },
  );
}

export type PruneAuditResult = {
  generated_at: string;
  retention_days: number;
  total_rows_deleted: number;
  tables: Array<{ table_name: string; rows_deleted: number }>;
};

export async function pruneAuditTables(retentionDays?: number): Promise<PruneAuditResult> {
  const query = typeof retentionDays === "number" ? `?retention_days=${retentionDays}` : "";
  return fetchJson<PruneAuditResult>(missionApiUrl(`/v1/maintenance/prune-audit${query}`), {
    method: "POST",
  });
}

export async function listMissionAuditReports(
  missionId: string,
  limit = 50,
  signal?: AbortSignal,
): Promise<OperationsAuditReportRecord[]> {
  return fetchJson<OperationsAuditReportRecord[]>(
    missionApiUrl(`/v1/missions/${missionId}/audit-reports?limit=${limit}`),
    signal ? { signal } : undefined,
  );
}

export async function listMissionAuditEvents(missionId: string, limit = 100): Promise<OperationsAuditEventRecord[]> {
  return fetchJson<OperationsAuditEventRecord[]>(missionApiUrl(`/v1/missions/${missionId}/audit-events?limit=${limit}`));
}

export async function createDiagnosticBundle(missionId?: string): Promise<{ bundle_path: string }> {
  const url = missionId
    ? missionApiUrl(`/v1/maintenance/diagnostics?mission_id=${encodeURIComponent(missionId)}`)
    : missionApiUrl("/v1/maintenance/diagnostics");
  return fetchJson(url, { method: "POST" });
}

export async function triggerBackup(): Promise<{ backup_path: string }> {
  return fetchJson(missionApiUrl("/v1/maintenance/backup"), { method: "POST" });
}
