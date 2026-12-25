import type { TopologyMode } from "./agents";

export type AlertRecord = {
  id: string;
  title: string;
  severity: "critical" | "high" | "medium" | "low";
  state: "open" | "acknowledged" | "resolved";
  source: string;
  createdAt: string;
  recommendation: string;
  missionIds?: string[];
};

export type ProjectRecord = {
  id: string;
  name: string;
  status: "active" | "paused" | "completed";
  lastUpdatedAt: string;
  missionCount: number;
};

export type TemplateRecord = {
  id: string;
  title: string;
  category: string;
  summary: string;
  version?: string;
  validated?: boolean;
  kitType?: "ui" | "cli";
  prompt?: string;
};

export type GatewayHealth = {
  ok: boolean;
  service: string;
  orchestrator_url: string;
  orchestrator_healthy: boolean;
  redis_url: string;
  redis_healthy: boolean;
  intake_stream: string;
  intake_topic: string;
};

export type PodAssignmentRecord = {
  mission_id: string;
  pod_name: string;
  metadata: Record<string, unknown>;
  assigned_at: string;
  updated_at: string;
};

export type ProtocolBusLaneName = "alpha" | "beta" | "delta" | "sigma" | "omega" | "rho";

export type ProtocolBusLaneActivity = {
  messages_queued_total: number;
  dlq_writes_total: number;
  messages_deduplicated_total: number;
  messages_replayed_total: number;
  dlq_depth: number | null;
};

export type ProtocolBusLaneActivitySnapshot = {
  generated_at: string;
  redis_ready: boolean;
  lanes: Partial<Record<ProtocolBusLaneName, ProtocolBusLaneActivity>>;
};

export type OperationsSummary = {
  generated_at: string;
  topology_mode: TopologyMode;
  runtime: {
    redis_ready: boolean;
    db_ready: boolean;
    qdrant_ready?: boolean | null;
    milvus_ready?: boolean | null;
    neo4j_ready?: boolean | null;
    object_storage_ready?: boolean | null;
    jaeger_ready?: boolean | null;
    protocol_ready: boolean;
    consumer_running: boolean;
  };
  // Excludes the internal Knowledge Lake bootstrap missions.
  mission_state_counts: Record<string, number>;
  // Missions parked by a completion gate (still VERIFIED). Absent on older
  // orchestrators.
  blocked_mission_ids?: string[];
  // KNOWLEDGE_EMBEDDING_PROVIDER the orchestrator is running with.
  knowledge_embedding_provider?: string;
  pod_assignment_counts: Record<string, number>;
  active_lifecycle_tasks: number;
  // PBLA-05: null when protocol-bus-mcp is unreachable — never blocks the
  // rest of the summary.
  lane_activity: ProtocolBusLaneActivitySnapshot | null;
  // Completion plan Phase 4: internal PostgreSQL diagnostics. Null when the
  // database is not ready or the orchestrator predates the field.
  database_diagnostics?: DatabaseDiagnostics | null;
};

export type DatabaseDiagnostics = {
  pool: {
    initialized: boolean;
    min_size: number;
    max_size: number;
    pool_size?: number;
    pool_available?: number;
    requests_waiting?: number;
  };
  latest_migration_version: string;
  migration_count: number;
  table_counts: Record<string, number>;
  retention_days_default: number;
};

export type OperationsLogicNodeRecord = {
  mission_id: string;
  node_id: string;
  node: Record<string, unknown>;
  created_at: string;
};

export type OperationsProjectRecord = {
  project_id: string;
  project_name?: string;
  source: string;
  mission_count: number;
  failed_count: number;
  complete_count: number;
  status: "active" | "paused" | "completed";
  last_updated_at: string;
};

export type OperationsAuditEventRecord = {
  event_id: string;
  project_id: string;
  mission_id: string;
  agent_id: string;
  service_name: string;
  event_type: string;
  status: string;
  object_type?: string | null;
  object_id?: string | null;
  tool_name?: string | null;
  trace_id?: string | null;
  span_id?: string | null;
  correlation_id?: string | null;
  parent_event_id?: string | null;
  started_at: string;
  ended_at?: string | null;
  duration_ms?: number | null;
  payload_summary?: Record<string, unknown>;
  content_sha256?: string | null;
  blob_ref?: string | null;
  prev_event_digest_sha256?: string | null;
  event_digest_sha256: string;
  created_at: string;
};

export type OperationsAlertRecord = {
  alert_id: string;
  severity: "critical" | "high" | "medium" | "low";
  state: "open" | "acknowledged" | "resolved";
  title: string;
  source: string;
  created_at: string;
  recommendation: string;
  // Missions the alert is about (completion-blocked alert), when known.
  mission_ids?: string[];
};

export type OperationsAuditReportRecord = {
  mission_id: string;
  audit_id: string;
  status: string;
  report: Record<string, unknown>;
  created_at: string;
};
