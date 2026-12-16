import { languageMaturityTier, requestedLanguageFromPath } from "./language";

export type RepoReadinessInputFile = {
  path: string;
  language?: string;
  bytes: number;
  selected?: boolean;
  overlayAction?: "include" | "reference" | "exclude" | string;
};

export type RepoReadinessReport = {
  primaryLanguage: string | null;
  maturityTier: { tier: string; label: string } | null;
  includedCount: number;
  excludedCount: number;
  totalBytes: number;
  detectedManifests: string[];
  detectedTestFiles: string[];
  warnings: string[];
  ready: boolean;
};

const MANIFEST_PATTERNS: RegExp[] = [
  /(^|\/)package\.json$/i,
  /(^|\/)pyproject\.toml$/i,
  /(^|\/)requirements(?:-[a-z0-9._-]+)?\.txt$/i,
  /(^|\/)pom\.xml$/i,
  /(^|\/)build\.gradle(?:\.kts)?$/i,
  /(^|\/)(?:GNU)?Makefile$/i,
  /(^|\/)CMakeLists\.txt$/i,
  /(^|\/)go\.mod$/i,
  /(^|\/)Cargo\.toml$/i,
  /(^|\/)composer\.json$/i,
  /(^|\/)Gemfile$/i,
  /(^|\/)build\.sbt$/i,
  /(^|\/)build\.zig$/i,
  /(^|\/)Project\.toml$/i,
  /\.csproj$/i,
  /\.cabal$/i,
];

const TEST_FILE_PATTERNS: RegExp[] = [
  /(^|\/)(?:tests?|__tests__|specs?)\//i,
  /(?:\.|_)(?:test|spec)\.[^./]+$/i,
  /(^|\/)test_[^/]+$/i,
  /(^|\/)[^/]*Tests?\.[^./]+$/,
];

const LARGE_SELECTION_BYTES = 10 * 1024 * 1024;

export function assessRepoReadiness(files: ReadonlyArray<RepoReadinessInputFile>): RepoReadinessReport {
  const included: RepoReadinessInputFile[] = [];
  let excludedCount = 0;

  for (const file of files) {
    const isExcluded = file.overlayAction === "exclude" || file.selected === false;
    if (isExcluded) {
      excludedCount += 1;
    } else {
      included.push(file);
    }
  }

  let totalBytes = 0;
  const languageCounts = new Map<string, number>();
  const detectedManifests: string[] = [];
  const detectedTestFiles: string[] = [];

  for (const file of included) {
    totalBytes += Math.max(0, Number(file.bytes) || 0);
    const normPath = String(file.path || "").replace(/\\/g, "/");
    const inferredLang =
      (file.language && file.language !== "other" ? file.language.trim().toLowerCase() : null) ??
      requestedLanguageFromPath(normPath);
    if (inferredLang && inferredLang !== "batch") {
      languageCounts.set(inferredLang, (languageCounts.get(inferredLang) ?? 0) + 1);
    }
    if (MANIFEST_PATTERNS.some((pattern) => pattern.test(normPath))) {
      detectedManifests.push(normPath);
    }
    if (TEST_FILE_PATTERNS.some((pattern) => pattern.test(normPath))) {
      detectedTestFiles.push(normPath);
    }
  }

  let primaryLanguage: string | null = null;
  let topCount = 0;
  for (const [lang, count] of languageCounts.entries()) {
    if (count > topCount) {
      primaryLanguage = lang;
      topCount = count;
    }
  }

  const maturityTier = primaryLanguage ? languageMaturityTier(primaryLanguage) : null;
  const warnings: string[] = [];

  if (included.length === 0) {
    warnings.push("No included files selected — mark at least one file as Include before review.");
  } else {
    if (detectedTestFiles.length === 0) {
      warnings.push(
        "No existing test files detected — baseline preservation cannot verify regressions automatically.",
      );
    }
    if (!primaryLanguage || !maturityTier) {
      warnings.push(
        "Primary repository language is unrecognized by specialist routing — verify the target language in Step 3.",
      );
    }
    if (totalBytes > LARGE_SELECTION_BYTES) {
      warnings.push(
        "Selected files exceed 10 MB — consider switching auxiliary folders to Reference or Exclude.",
      );
    }
  }

  return {
    primaryLanguage,
    maturityTier,
    includedCount: included.length,
    excludedCount,
    totalBytes,
    detectedManifests: detectedManifests.sort(),
    detectedTestFiles: detectedTestFiles.sort(),
    warnings,
    ready: included.length > 0 && Boolean(maturityTier),
  };
}
