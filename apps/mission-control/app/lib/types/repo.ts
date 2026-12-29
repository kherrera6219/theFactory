export type BuilderPlanItem = {
  title: string;
  description: string;
};

export type BuilderDiffLine = {
  kind: "context" | "add" | "remove";
  value: string;
};

export type BuilderSourceStats = {
  selected_files: number;
  source_characters: number;
  patch_characters: number;
  high_risk_files: number;
};

export type BuilderPreviewFile = {
  path: string;
  operation: "modify" | "create";
  risk: "low" | "medium" | "high";
  summary: string;
  excerpt?: string;
  lines: BuilderDiffLine[];
};

export type BuilderPreviewResponse = {
  request_id: string;
  source: string;
  generated_at: string;
  plan: BuilderPlanItem[];
  diff_summary: string[];
  risk_notes: string[];
  test_plan: string[];
  builder_fingerprint?: string;
  requested_target_language?: string | null;
  source_code?: string;
  patch_text?: string;
  source_stats?: BuilderSourceStats;
  files?: BuilderPreviewFile[];
  notice?: string;
};

export type ReviewApprovalReceipt = {
  approval_id: string;
  scope: "builder" | "repo" | "delivery";
  fingerprint: string;
  approved_at: string;
  expires_at?: string | null;
  summary: string;
  receipt_digest: string;
  record_path: string;
};

export type ReviewApprovalVerificationResult = {
  valid: boolean;
  approval_id: string;
  scope: "builder" | "repo" | "delivery";
  fingerprint: string;
  approved_at: string;
  expires_at: string | null;
};

export type RepoReviewFileRecord = {
  path: string;
  overlay_action: "include" | "reference";
  language: string;
  requested_language: string | null;
  bytes: number;
  estimated_lines: number;
  summary: string;
  content_excerpt: string;
  text_available: boolean;
  included_in_source: boolean;
  truncated_in_source: boolean;
  sha: string | null;
};

export type RepoImportResponse = {
  repository: {
    source: "zip" | "local" | "git";
    owner: string;
    repo: string;
    branch: string;
    default_branch: string;
    private: boolean;
    html_url: string | null;
    display_name: string;
    archive_id: string;
    archive_sha256: string;
    source_ref: string;
    root_prefix: string;
    workspace_id?: string | null;
    base_commit?: string | null;
  };
  files: Array<{
    path: string;
    language: string;
    bytes: number;
    estimated_lines: number;
  }>;
  stats: {
    total_files: number;
    estimated_total_lines: number;
    selected_subdirectory: string;
    truncated: boolean;
    skipped_large_files: number;
    skipped_unsafe_entries: number;
    skipped_directory_entries: number;
    skipped_unreadable_entries: number;
    entry_limit_reached: boolean;
    byte_limit_reached: boolean;
    total_entries: number;
    total_uncompressed_bytes: number;
  };
  discovered_conventions?: {
    project_id: string;
    detected_files: string[];
    staged_count: number;
    quarantined_count: number;
    staged_suggestions: Array<{
      decision_id: string;
      project_id: string;
      decision_key: string;
      title: string;
      value: string;
      status: string;
      metadata?: {
        source_file?: string;
        line?: number;
      };
    }>;
  } | null;
  logs: string[];
};

export type RepoReviewResponse = {
  request_id: string;
  review_fingerprint: string;
  source: "repo-review";
  generated_at: string;
  repository: {
    source: "zip" | "local" | "git";
    owner: string;
    repo: string;
    branch: string;
    html_url: string | null;
    selected_subdirectory: string;
    archive_id: string;
    archive_sha256: string;
    display_name: string;
    source_ref: string;
    root_prefix: string;
    workspace_id?: string | null;
    base_commit?: string | null;
  };
  mission_type: "analyze" | "update" | "add_feature" | "refactor" | "port";
  requested_target_language: string | null;
  source_code: string;
  source_stats: {
    selected_files: number;
    include_files: number;
    reference_files: number;
    source_characters: number;
    bundled_files: number;
    truncated_files: number;
    unavailable_files: number;
  };
  plan: BuilderPlanItem[];
  diff_summary: string[];
  risk_notes: string[];
  test_plan: string[];
  files: RepoReviewFileRecord[];
  notice?: string;
};

export type WorkspaceTreeEntry = {
  path: string;
  language: string;
  size_bytes?: number;
  bytes?: number;
  estimated_lines: number;
  modified?: boolean;
};

export type WorkspaceTreeResponse = {
  mission_id: string;
  workspace_id: string | null;
  base_commit: string | null;
  head_commit: string | null;
  branch: string | null;
  modified_files: string[];
  files: WorkspaceTreeEntry[];
};

export type WorkspaceFileResponse = {
  mission_id: string;
  workspace_id: string | null;
  path: string;
  content: string;
  baseline_content: string | null;
  size_bytes: number;
  modified: boolean;
};

export type WorkspaceDiffResponse = {
  mission_id: string;
  workspace_id: string | null;
  base_commit: string | null;
  head_commit: string | null;
  branch: string | null;
  modified_files: string[];
  diff: string;
};
