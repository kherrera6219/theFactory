import { sanitizeUserText } from "../../../lib/security";
import { estimateLines, languageFromPath } from "../shared";
import {
  EXCERPT_CHAR_LIMIT,
  EXCERPT_LINE_LIMIT,
  EXPLICIT_TARGET_LANGUAGES,
  MAX_SELECTED_FILES,
  type FetchedReviewFile,
  type RepoReviewRequest,
  type SanitizedSelectedFile,
} from "./types";

export function normalizeExplicitTargetLanguage(raw: unknown): string | null {
  if (typeof raw !== "string") {
    return null;
  }
  const normalized = raw.trim().toLowerCase();
  return EXPLICIT_TARGET_LANGUAGES.has(normalized) ? normalized : null;
}

export function parseSelectedFilesField(
  value: FormDataEntryValue | null,
): RepoReviewRequest["selected_files"] | null {
  if (typeof value !== "string" || !value.trim()) {
    return null;
  }
  try {
    const parsed = JSON.parse(value) as RepoReviewRequest["selected_files"];
    return Array.isArray(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

export function sanitizeText(value: string | undefined): string {
  return sanitizeUserText(String(value ?? ""));
}

export function sanitizeSelectedFiles(
  rawFiles: RepoReviewRequest["selected_files"] | null,
  normalizedSubdirectory: string,
): SanitizedSelectedFile[] | null {
  if (!Array.isArray(rawFiles) || rawFiles.length === 0) {
    return null;
  }
  const normalizedSubdir = normalizedSubdirectory === "/" ? "" : normalizedSubdirectory.slice(1);
  const accepted: SanitizedSelectedFile[] = [];
  const seenPaths = new Set<string>();

  for (const rawFile of rawFiles) {
    if (!rawFile || typeof rawFile !== "object") {
      continue;
    }
    const path = sanitizeText(typeof rawFile.path === "string" ? rawFile.path : "");
    const overlayAction = rawFile.overlay_action;
    if (!path || (overlayAction !== "include" && overlayAction !== "reference")) {
      continue;
    }
    if (
      path.startsWith("/") ||
      path.includes("\\") ||
      path.split("/").some((segment) => segment === "..")
    ) {
      return null;
    }
    if (normalizedSubdir && !path.startsWith(`${normalizedSubdir}/`)) {
      return null;
    }
    if (seenPaths.has(path)) {
      continue;
    }
    seenPaths.add(path);

    const bytes =
      typeof rawFile.bytes === "number" && Number.isFinite(rawFile.bytes) && rawFile.bytes > 0
        ? Math.floor(rawFile.bytes)
        : 0;
    const estimatedLines =
      typeof rawFile.estimated_lines === "number" &&
      Number.isFinite(rawFile.estimated_lines) &&
      rawFile.estimated_lines > 0
        ? Math.floor(rawFile.estimated_lines)
        : estimateLines(bytes);
    const language =
      sanitizeText(typeof rawFile.language === "string" ? rawFile.language : "") ||
      languageFromPath(path);
    accepted.push({
      path,
      overlay_action: overlayAction,
      bytes,
      estimated_lines: estimatedLines,
      language,
    });
  }

  if (accepted.length === 0 || accepted.length > MAX_SELECTED_FILES) {
    return null;
  }
  return accepted;
}

export function isLikelyBinaryText(value: string): boolean {
  if (!value) {
    return false;
  }
  let controlChars = 0;
  for (let index = 0; index < value.length; index += 1) {
    const code = value.charCodeAt(index);
    if (code === 0) {
      return true;
    }
    if (code < 32 && code !== 9 && code !== 10 && code !== 13) {
      controlChars += 1;
    }
  }
  return controlChars / Math.max(1, value.length) > 0.03;
}

function firstMeaningfulLine(text: string): string | null {
  const lines = text.split(/\r?\n/);
  for (const line of lines) {
    const normalized = line.trim();
    if (!normalized) {
      continue;
    }
    if (
      normalized.startsWith("//") ||
      normalized.startsWith("#") ||
      normalized.startsWith("/*") ||
      normalized.startsWith("*")
    ) {
      continue;
    }
    return normalized;
  }
  return null;
}

export function summarizeFileContent(path: string, language: string, text: string): string {
  const meaningfulLine = firstMeaningfulLine(text);
  const lowerPath = path.toLowerCase();
  const lowerText = text.toLowerCase();

  if (lowerPath.endsWith(".tsx") || lowerPath.endsWith(".jsx")) {
    if (lowerText.includes('"use client"') || lowerText.includes("'use client'")) {
      return `Client ${language} component focused on ${meaningfulLine ?? "interactive UI state"}.`;
    }
    return `${language} component or route focused on ${meaningfulLine ?? "rendered UI state"}.`;
  }
  if (lowerPath.endsWith(".ts") || lowerPath.endsWith(".js")) {
    if (lowerText.includes("export async function") || lowerPath.includes("/api/")) {
      return `${language} API or service module centered on ${meaningfulLine ?? "request handling"}.`;
    }
    return `${language} module centered on ${meaningfulLine ?? "application behavior"}.`;
  }
  if (lowerPath.endsWith(".py")) {
    if (
      lowerText.includes("fastapi") ||
      lowerText.includes("router = apirouter") ||
      lowerText.includes("@app.")
    ) {
      return `Python service module handling ${meaningfulLine ?? "API flow and orchestration"}.`;
    }
    return `Python module focused on ${meaningfulLine ?? "runtime behavior"}.`;
  }
  if (lowerPath.endsWith(".md")) {
    return `Documentation file covering ${meaningfulLine ?? "repository context and operator guidance"}.`;
  }
  if (lowerText.includes("create table") || lowerText.includes("alter table")) {
    return `Schema or SQL migration focused on ${meaningfulLine ?? "database structure changes"}.`;
  }
  return `${language} file focused on ${meaningfulLine ?? "repository implementation details"}.`;
}

export function buildContentExcerpt(text: string): string {
  const lines = text.split(/\r?\n/).slice(0, EXCERPT_LINE_LIMIT);
  const excerpt = lines.join("\n").trim();
  if (excerpt.length <= EXCERPT_CHAR_LIMIT) {
    return excerpt;
  }
  return `${excerpt.slice(0, EXCERPT_CHAR_LIMIT - 3)}...`;
}

export function inferRequestedTargetLanguage(files: FetchedReviewFile[]): string | null {
  const preferredScopes = [
    files.filter((file) => file.overlay_action === "include"),
    files,
  ];

  for (const scope of preferredScopes) {
    const scores = new Map<string, number>();
    for (const file of scope) {
      if (!file.requested_language) {
        continue;
      }
      const weight = Math.max(file.bytes, file.estimated_lines * 45, 1);
      scores.set(file.requested_language, (scores.get(file.requested_language) ?? 0) + weight);
    }
    if (scores.size === 0) {
      continue;
    }

    let winningLanguage: string | null = null;
    let winningScore = -1;
    for (const [language, score] of scores.entries()) {
      if (score > winningScore) {
        winningLanguage = language;
        winningScore = score;
      }
    }
    return winningLanguage;
  }

  return null;
}
