export type RepoFileOverlayAction = "include" | "reference" | "exclude";
export type MissionType = "analyze" | "update" | "add_feature" | "refactor" | "port";

export const EXPLICIT_TARGET_LANGUAGES = new Set([
  "python",
  "javascript",
  "typescript",
  "ruby",
  "php",
  "c",
  "cpp",
  "rust",
  "go",
  "zig",
  "java",
  "csharp",
  "scala",
  "kotlin",
  "r",
  "matlab",
  "julia",
  "mathematica",
  "haskell",
  "ocaml",
]);

export type RepoReviewRequest = {
  display_name?: string;
  source_ref?: string;
  branch?: string;
  archive_sha256?: string;
  subdirectory?: string;
  mission_type?: MissionType;
  description?: string;
  selected_files?: Array<{
    path?: string;
    overlay_action?: RepoFileOverlayAction;
    language?: string;
    bytes?: number;
    estimated_lines?: number;
  }>;
};

export type ReviewFileRecord = {
  path: string;
  overlay_action: Exclude<RepoFileOverlayAction, "exclude">;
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

export type ReviewResponse = {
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
  mission_type: MissionType;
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
  plan: Array<{ title: string; description: string }>;
  diff_summary: string[];
  risk_notes: string[];
  test_plan: string[];
  files: ReviewFileRecord[];
  notice?: string;
};

export type SanitizedSelectedFile = {
  path: string;
  overlay_action: Exclude<RepoFileOverlayAction, "exclude">;
  bytes: number;
  estimated_lines: number;
  language: string;
};

export type FetchedReviewFile = SanitizedSelectedFile & {
  requested_language: string | null;
  text: string;
  text_available: boolean;
  sha: string | null;
  summary: string;
  content_excerpt: string;
};

export const MAX_SELECTED_FILES = 120;
export const DESCRIPTION_LIMIT = 2_000;
export const SOURCE_CODE_LIMIT = 480_000;
export const INCLUDE_FILE_SOFT_LIMIT = 80_000;
export const REFERENCE_FILE_SOFT_LIMIT = 12_000;
export const EXCERPT_LINE_LIMIT = 20;
export const EXCERPT_CHAR_LIMIT = 1_500;

export const MISSION_TYPES = new Set<MissionType>([
  "analyze",
  "update",
  "add_feature",
  "refactor",
  "port",
]);
