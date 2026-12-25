export type AgentState = "IDLE" | "ACTIVE" | "RUNNING" | "VERIFYING" | "ERROR" | "PAUSED";

export type AgentRuntimeClass = "shared_worker" | "synthesized_heartbeat";

export type TopologyMode = "condensed" | "dedicated" | "full-dedicated";

export type AgentRecord = {
  id: string;
  name: string;
  role: string;
  pod: string;
  state: AgentState;
  workloadPct: number;
  queueDepth: number;
  lastHeartbeatIso: string;
};

export type LogicNodeRecord = {
  id: string;
  missionId: string;
  domain: string;
  intent: string;
  confidence: number;
  status: "PENDING" | "VERIFIED" | "FAILED";
  sourceRef: string;
};

export type BusEventRecord = {
  id: string;
  ts: string;
  protocol: "ALPHA" | "BETA" | "DELTA" | "SIGMA" | "OMEGA" | "RHO";
  producer: string;
  consumer?: string;
  message_type?: string;
  topic: string;
  summary: string;
  priority: "NORMAL" | "HIGH";
  payload?: Record<string, unknown>;
};

export type OperationsAgentState = "IDLE" | "ACTIVE" | "RUNNING" | "VERIFYING" | "ERROR" | "PAUSED";

export type OperationsAgentPersonaProfile = {
  job_role: {
    title: string;
    primary_function: string;
    scope: string;
  };
  education_certifications: string[];
  traits_skills: string[];
  methods_procedures: string[];
  tools: string[];
  master_instruction: string;
  protocol: {
    primary_code: string;
    primary_name: string;
    primary_purpose: string;
    message_format: string;
    supported_codes: string[];
    supported_names: string[];
  };
  api_configuration: {
    api_key_env_var: string;
    api_slot_id: string;
    context_window_tokens: number;
    cached_content: string[];
    model_routing: {
      provider: string;
      model: string;
      [key: string]: unknown;
    };
  };
  standards_alignment: Array<{
    standard_id: string;
    framework: string;
    version: string;
    role_mapping: string;
    focus_areas: string[];
  }>;
  evidence_sources: Array<{
    source_id: string;
    title: string;
    organization: string;
    version: string;
    url: string;
    last_verified: string;
    applicability: string;
  }>;
};

export type AgentHeartbeatSource = "live" | "stale" | "heuristic";

export type OperationsAgentRecord = {
  index: number;
  agent_id: string;
  short_code: string;
  name: string;
  tier: string;
  pod: string;
  role: string;
  category: string;
  specialties: string[];
  state: OperationsAgentState;
  queue_depth: number;
  workload_pct: number;
  last_heartbeat_iso: string;
  heartbeat_age_seconds?: number | null;
  heartbeat_source?: AgentHeartbeatSource | null;
  active_mission_ids: string[];
  runtime_class: AgentRuntimeClass;
  persona_profile: OperationsAgentPersonaProfile;
};

export type OperationsAgentsSnapshot = {
  generated_at: string;
  total_agents: number;
  topology_mode?: TopologyMode;
  runtime: {
    redis_ready: boolean;
    db_ready: boolean;
    protocol_ready: boolean;
    consumer_running: boolean;
    langgraph_enabled?: boolean | null;
    langgraph_fail_open?: boolean | null;
    langgraph_checkpointer?: string | null;
  };
  mission_backlog: {
    active: number;
    verified: number;
    // Completion-blocked missions, excluded from active/verified.
    blocked?: number;
    complete: number;
    assigned_active: number;
  };
  tier_counts: Record<string, number>;
  pod_counts: Record<string, number>;
  state_counts: Record<string, number>;
  agents: OperationsAgentRecord[];
  runtime_error?: string;
};

export type OperationsAgentIntegrationRecord = {
  agent_id: string;
  name: string;
  short_code: string;
  tier: string;
  pod: string;
  llm_recommendation: {
    provider: string;
    model: string;
    [key: string]: unknown;
  };
  persona_profile: OperationsAgentPersonaProfile;
};

export type OperationsAgentIntegrationsSnapshot = {
  generated_at: string;
  total_agents: number;
  persona_profile_framework: string;
  persona_profile_sections: string[];
  llm_strategy_version: string;
  llm_provider_counts: Record<string, number>;
  llm_model_counts: Record<string, number>;
  agents: OperationsAgentIntegrationRecord[];
};
