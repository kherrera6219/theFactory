import type {
  ApplicationIntelligenceMap,
  DepabsExecution,
  DependencyAbsorptionReport,
  DependencyClassificationReport,
  DependencyInventory,
  DependencySurvivalJustification,
  EquivalenceReport,
  LlmUsageSummary,
  LogicClusters,
  PodGroupStandard,
  RuntimeQcReport,
  SbomDelta,
  SecurityComplianceReport,
  TestdataManifest,
} from "./analysis";

export type MissionType =
  | "BUILD_NEW"
  | "IMPORT_MODERNIZE"
  | "PORT"
  | "DEBUG_REPAIR"
  | "SECURITY_HARDEN"
  | "REDUCE_DEPENDENCIES"
  | "RUN_QC"
  | "ARCHITECTURE_DOCS"
  | "ANALYZE_ONLY"
  | "SELF_ANALYZE";

export type DepthMode =
  | "SPRINT"
  | "STANDARD"
  | "PRODUCTION"
  | "REGULATED"
  | "AUTONOMOUS_LONG_RUN";

export type OutputMode =
  | "ANALYZE_ONLY"
  | "PLAN_ONLY"
  | "PATCH_PROPOSAL"
  | "APPLY_PATCH"
  | "FULL_BUILD"
  | "DEPENDENCY_REDUCTION"
  | "RUN_QC"
  | "FULL_TRANSFORMATION";

export type DataClassification =
  | "TIER_0_PUBLIC"
  | "TIER_1_INTERNAL"
  | "TIER_2_SENSITIVE"
  | "TIER_3_REGULATED";

export type MissionRecord = {
  mission_id: string;
  prompt?: string;
  state: string;
  requested_target_language: string | null;
  mission_type?: MissionType | null;
  depth_mode?: DepthMode | null;
  output_mode?: OutputMode | null;
  data_classification?: DataClassification | null;
  metadata?: Record<string, unknown>;
  project_id?: string | null;
  lifecycle_engine?: string | null;
  created_at: string;
};

export type MissionEvent = {
  mission_id?: string;
  previous_state: string | null;
  new_state: string;
  event_type: string;
  ts: string;
};

export type MissionChainEvent = {
  event_type: string;
  agent_id?: string | null;
  ts: string;
  details?: Record<string, unknown>;
};

export type MissionRouteProvenanceStage = {
  role: "ceo" | "pod_manager" | "specialist";
  source?: string | null;
  llm_route?: string | null;
  model_provider?: string | null;
  model?: string | null;
  target_agent_id?: string | null;
  specialist_agent_id?: string | null;
  pod_manager_agent_id?: string | null;
  rationale?: string | null;
  plan_summary?: string | null;
  deliverables?: string[] | null;
  risk_notes?: string[] | null;
  mission_source?: string | null;
};

export type MissionBuildArtifactRecord = {
  mission_id: string;
  artifact_id: string;
  artifact_type: string;
  stage: string;
  status: string;
  storage_backend: string;
  storage_ref?: string | null;
  digest_sha256?: string | null;
  size_bytes: number;
  manifest?: Record<string, unknown>;
  verification?: Record<string, unknown>;
  build_log?: string;
  artifact_text?: string | null;
  created_at: string;
  updated_at: string;
};

export type MissionContractLogicNodeRequirement = {
  domain: string;
  concept: string;
  intent: string;
  priority: "HIGH" | "MEDIUM" | "LOW";
};

export type MissionContract = {
  schema_version: "mission_contract.v1";
  contract_summary: string;
  mission_type: string;
  target_languages: string[];
  output_mode: string;
  output_format: string;
  required_domains: string[];
  logicnode_requirements: MissionContractLogicNodeRequirement[];
  acceptance_criteria: string[];
  risk_notes: string[];
  source: "llm" | "fallback";
  llm_route?: string;
  model_provider?: string;
  model?: string;
  created_at: string;
};

export type StructuredClarifyingQuestion = {
  id: string;
  question: string;
  recommended_default: string;
  options: string[];
  impact?: string;
};

export type FeatureContract = {
  schema_version: "feature_contract.v1";
  title: string;
  summary: string;
  conversational_reply?: string;
  functional_requirements: string[];
  non_functional_requirements: string[];
  acceptance_criteria: string[];
  target_languages: string[];
  estimated_complexity: "low" | "medium" | "high" | "very_high";
  human_approval_required: boolean;
  risk_notes: string[];
  clarifying_questions: string[];
  clarifying_questions_structured?: StructuredClarifyingQuestion[];
  assumptions?: string[];
  out_of_scope?: string[];
  deliverables?: Array<string | { name: string; artifact_hint?: string }>;
  engagement_type?: string;
  build_tier?: "prototype_mvp" | "full_v1" | "enterprise_grade";
  baseline_policy?: "preserve_existing_behaviour" | "update_behaviour" | "greenfield";
  slices?: Array<{
    id: string;
    title: string;
    description?: string;
    files: string[];
    acceptance_criteria?: string[];
    depends_on?: string[];
  }>;
  target_versions?: Record<string, string>;
  recommended_target_language?: {
    language: string;
    rationale?: string;
    maturity_tier?: string;
  };
  cost_estimate?: {
    likely_usd?: number | null;
    high_usd?: number | null;
    cap_usd?: number | null;
    pricing_known?: boolean;
    estimated_minutes_low?: number;
    estimated_minutes_high?: number;
    basis?: string;
  };
  timeline?: {
    estimated_minutes_low?: number;
    estimated_minutes_high?: number;
  };
  intake_status?: "needs_clarification" | "ready";
  ambiguity_score?: number;
  source: "llm" | "fallback";
  degraded?: boolean;
  degraded_reason?: string;
  llm_route?: string;
  model_provider?: string;
  model?: string;
  created_at: string;
};

export type PmFeatureContractResponse = {
  feature_contract: FeatureContract;
  mission_charter?: MissionCharter | null;
  source: "llm" | "fallback" | string;
  model_provider?: string | null;
  model?: string | null;
};

export type MissionCharter = {
  schema_version: string;
  charter_id: string;
  mission_id: string;
  created_at: string;
  requested_by: string;
  mission_mode: number;
  mission_mode_label?: string;
  depth_mode: string;
  output_mode: string;
  target: Record<string, unknown>;
  objective: string;
  raw_input?: string;
  scope?: Record<string, unknown>;
  success_criteria: string[];
  definition_of_done: Record<string, unknown>;
  non_functional_constraints?: Record<string, unknown>;
  slices?: MissionSlicePlanItem[];
  checkpoint?: {
    last_completed_slice_id?: string | null;
    active_slice_id?: string | null;
    workspace_commit_sha?: string | null;
    updated_at?: string;
  };
  metadata?: Record<string, string>;
};

export type MissionChainTrace = {
  mission_id: string;
  lifecycle_engine?: string | null;
  routing_enforced: boolean;
  routing_version?: string | null;
  selected_agent_id?: string | null;
  intake_agent_id?: string | null;
  executive_agent_id?: string | null;
  assigned_pod_manager_agent_id?: string | null;
  assigned_specialist_agent_id?: string | null;
  pod_assignment?: Record<string, unknown> | null;
  logicnode_count: number;
  artifact_summary?: Record<string, Record<string, unknown>>;
  build_artifacts?: MissionBuildArtifactRecord[];
  feature_contract?: FeatureContract | null;
  mission_charter?: MissionCharter | null;
  mission_contract?: MissionContract | null;
  logic_clusters?: LogicClusters | null;
  pod_group_standards?: Record<string, PodGroupStandard> | null;
  fetch_result?: {
    indexed_languages: string[];
    refreshed_languages?: string[];
    unchanged_languages?: string[];
    skipped_languages: string[];
    errors: string[];
    knowledge_ready: boolean;
    refresh_enabled?: boolean;
    embedding_provider?: string;
    embedding_model?: string;
    indexed_at: string;
    mission_id: string;
  } | null;
  application_intelligence_map?: ApplicationIntelligenceMap | null;
  equivalence_report?: EquivalenceReport | null;
  security_compliance_report?: SecurityComplianceReport | null;
  dependency_inventory?: DependencyInventory | null;
  dependency_classification_report?: DependencyClassificationReport | null;
  dependency_absorption_report?: DependencyAbsorptionReport | null;
  depabs_execution?: DepabsExecution | null;
  sbom_delta?: SbomDelta | null;
  dependency_survival_justifications?: DependencySurvivalJustification[] | null;
  testdata_manifest?: TestdataManifest | null;
  runtime_qc_report?: RuntimeQcReport | null;
  master_logic_stream?: {
    master_logic_stream: Array<{
      node_id: string;
      domain: string;
      concept: string;
      canonical_intent: string;
      source_pods: string[];
      dependency_order: number;
    }>;
    total_unified_nodes: number;
    eliminated_across_pods: number;
    ready_for_codegen: boolean;
    source: string;
    model_provider?: string;
    model?: string;
  } | null;
  delivery_summary?: {
    delivery_title: string;
    delivery_summary: string;
    criteria_met: string[];
    criteria_unmet: string[];
    usage_notes?: string;
    recommendations: string[];
    primary_artifact_type?: string | null;
    source: string;
    degraded?: boolean;
    model_provider?: string;
    model?: string;
  } | null;
  route_provenance?: {
    ceo?: MissionRouteProvenanceStage | null;
    pod_manager?: MissionRouteProvenanceStage | null;
    specialist?: MissionRouteProvenanceStage | null;
    fallback_used?: boolean;
  };
  events: MissionChainEvent[];
  // PORT two-phase fields
  port_phase?: string | null;
  port_source_language?: string | null;
  port_target_language?: string | null;
  port_source_logicnodes?: Array<Record<string, unknown>> | null;
  // Mission type (surfaced in chain trace for UI)
  mission_type?: string | null;
  // Generated output metadata (for PORT phase indicator)
  generated_output?: {
    source?: string;
    filename?: string;
    language?: string;
    generated_code?: string;
    code_length_chars?: number;
  } | null;
  pm_clarification?: PmClarificationState | null;
  llm_usage_summary?: LlmUsageSummary | null;
  vc_commit_strategy?: VcCommitStrategy | null;
  integration_tests?: IntegrationTests | null;
  pod_audit_verdict?: PodAuditVerdict | null;
};

export type PmClarificationState = {
  questions: string[];
  ambiguity_score: number;
  pending: boolean;
};

export type LiveStateStreamEvent = {
  stream_id: string;
  event_type: string;
  mission_id: string | null;
  state: string | null;
  topic: string | null;
  producer: string | null;
  created_at: string | null;
  payload: Record<string, unknown>;
};

export type VcCommitStrategy = {
  strategy_id: string;
  commit_hash?: string | null;
  branch_name?: string | null;
  message?: string | null;
  status: "pending" | "applied" | "failed" | string;
};

export type IntegrationTests = {
  framework: string;
  test_count: number;
  passed_count: number;
  failed_count: number;
  duration_ms: number;
  results: Array<{
    name: string;
    status: "pass" | "fail" | string;
    error_message?: string | null;
  }>;
};

export type PodAuditVerdict = {
  audit_id: string;
  pod_name: string;
  verdict: "APPROVED" | "REJECTED" | "WARNING" | string;
  rationale: string;
  audited_at: string;
};

export type MissionSlicePlanItem = {
  id: string;
  title: string;
  description?: string;
  files: string[];
  acceptance_criteria?: string[];
  depends_on?: string[];
  pause_after_slice?: boolean;
};

export type SliceCompletedRecord = {
  id: string;
  title?: string;
  files?: string[];
  commit_sha?: string;
  diff_stat?: {
    files_changed?: number;
    modified_files?: string[];
  };
  verdict?: string;
  verified_at?: string;
  cost_usd?: number;
};

export type GithubPrResult = {
  exported: boolean;
  skipped?: boolean;
  status?: string;
  repo?: string;
  head_branch?: string;
  base_branch?: string;
  pr_number?: number | null;
  pr_url?: string;
  reason?: string;
  created_at?: string;
};
