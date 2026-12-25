export type RepoFileOverlayAction = "include" | "reference" | "exclude";

export type RepoFile = {
  path: string;
  language: string;
  bytes: number;
  estimatedLines: number;
  selected: boolean;
  overlayAction: RepoFileOverlayAction;
};

export type RepoMissionType = "analyze" | "update" | "add_feature" | "refactor" | "port";

export type RepoSourceMode = "zip" | "local" | "git";

export const PORT_TARGET_LANGUAGES = [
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
] as const;

export function formatBytes(value: number): string {
  if (value >= 1_000_000) {
    return `${(value / 1_000_000).toFixed(1)} MB`;
  }
  if (value >= 1_000) {
    return `${Math.round(value / 1_000)} KB`;
  }
  return `${value} B`;
}

export function overlayLabel(action: RepoFileOverlayAction): string {
  if (action === "include") {
    return "Include";
  }
  if (action === "reference") {
    return "Reference";
  }
  return "Exclude";
}
