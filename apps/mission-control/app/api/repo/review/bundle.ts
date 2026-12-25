import { createHash } from "node:crypto";

import {
  INCLUDE_FILE_SOFT_LIMIT,
  REFERENCE_FILE_SOFT_LIMIT,
  SOURCE_CODE_LIMIT,
  type FetchedReviewFile,
  type MissionType,
} from "./types";

export function canonicalReviewFingerprint(params: {
  owner: string;
  repo: string;
  branch: string;
  subdirectory: string;
  archiveSha256: string;
  missionType: MissionType;
  targetLanguage?: string | null;
  description: string;
  files: FetchedReviewFile[];
}): string {
  const canonical = JSON.stringify({
    repository: `${params.owner}/${params.repo}`,
    branch: params.branch,
    subdirectory: params.subdirectory,
    archive_sha256: params.archiveSha256,
    mission_type: params.missionType,
    ...(params.targetLanguage ? { target_language: params.targetLanguage } : {}),
    description: params.description,
    files: params.files.map((file) => ({
      path: file.path,
      overlay_action: file.overlay_action,
      sha: file.sha,
      bytes: file.bytes,
      requested_language: file.requested_language,
    })),
  });
  return createHash("sha256").update(canonical).digest("hex");
}

export function buildSourceBundle(params: {
  owner: string;
  repo: string;
  branch: string;
  subdirectory: string;
  missionType: MissionType;
  description: string;
  reviewFingerprint: string;
  requestedTargetLanguage: string | null;
  files: FetchedReviewFile[];
}): {
  sourceCode: string;
  bundledPaths: Set<string>;
  truncatedPaths: Set<string>;
  unavailablePaths: Set<string>;
  notice: string | undefined;
} {
  const sections: string[] = [
    "# Repository Source Bundle",
    `repository: ${params.owner}/${params.repo}`,
    `branch: ${params.branch}`,
    `subdirectory: ${params.subdirectory}`,
    `mission_type: ${params.missionType}`,
    `review_fingerprint: ${params.reviewFingerprint}`,
    `requested_target_language: ${params.requestedTargetLanguage ?? "auto"}`,
    `objective: ${params.description || `Execute ${params.missionType} work against the selected repository scope.`}`,
    "",
    "## File Scope",
    ...params.files.map(
      (file) =>
        `- ${file.overlay_action}: ${file.path} (${file.language}, ${file.estimated_lines} LOC, ${file.bytes} bytes)`,
    ),
    "",
  ];

  const bundledPaths = new Set<string>();
  const truncatedPaths = new Set<string>();
  const unavailablePaths = new Set<string>();

  let current = sections.join("\n");
  for (const file of params.files) {
    if (!file.text_available) {
      unavailablePaths.add(file.path);
      continue;
    }

    const fileHeader = [
      "",
      `## FILE ${file.path}`,
      `overlay: ${file.overlay_action}`,
      `language: ${file.language}`,
      `summary: ${file.summary}`,
      "",
    ].join("\n");
    const perFileLimit =
      file.overlay_action === "include" ? INCLUDE_FILE_SOFT_LIMIT : REFERENCE_FILE_SOFT_LIMIT;
    const rawBody = file.overlay_action === "include" ? file.text : file.content_excerpt || file.text;
    const availableRoom = SOURCE_CODE_LIMIT - current.length - fileHeader.length - 64;

    if (availableRoom <= 0) {
      truncatedPaths.add(file.path);
      continue;
    }

    let body = rawBody.slice(0, Math.min(perFileLimit, availableRoom));
    const truncated = body.length < rawBody.length;
    if (truncated) {
      body = `${body}\n\n[truncated to fit source bundle budget]`;
    }
    const nextSection = `${fileHeader}${body}\n`;
    if (current.length + nextSection.length > SOURCE_CODE_LIMIT) {
      truncatedPaths.add(file.path);
      continue;
    }
    current += nextSection;
    bundledPaths.add(file.path);
    if (truncated) {
      truncatedPaths.add(file.path);
    }
  }

  let notice: string | undefined;
  if (truncatedPaths.size > 0 || unavailablePaths.size > 0) {
    const notices: string[] = [];
    if (truncatedPaths.size > 0) {
      notices.push(
        `${truncatedPaths.size} file${truncatedPaths.size === 1 ? "" : "s"} were truncated or omitted to stay within the mission source bundle limit.`,
      );
    }
    if (unavailablePaths.size > 0) {
      notices.push(
        `${unavailablePaths.size} file${unavailablePaths.size === 1 ? "" : "s"} were treated as non-text and left out of the bundle body.`,
      );
    }
    notice = notices.join(" ");
  }

  return { sourceCode: current, bundledPaths, truncatedPaths, unavailablePaths, notice };
}

export function buildPlan(params: {
  files: FetchedReviewFile[];
  missionType: MissionType;
  description: string;
}): Array<{ title: string; description: string }> {
  const includePaths = params.files
    .filter((file) => file.overlay_action === "include")
    .map((file) => file.path)
    .slice(0, 4);
  const referencePaths = params.files
    .filter((file) => file.overlay_action === "reference")
    .map((file) => file.path)
    .slice(0, 4);

  const missionLineByType: Record<MissionType, string> = {
    analyze:
      "Inspect the selected repository scope and extract implementation intent before any downstream execution.",
    update:
      "Apply the requested update within the include scope while preserving the current repository contract.",
    add_feature:
      "Add the requested feature inside the selected repository scope and preserve surrounding integration points.",
    refactor:
      "Refactor the selected implementation while preserving observable behavior and existing repository contracts.",
    port:
      "Port the selected repository scope to the requested target language while preserving observable behavior.",
  };

  const plan = [
    {
      title: "Lock Approved Scope",
      description: missionLineByType[params.missionType],
    },
    {
      title: "Edit Direct Files",
      description:
        includePaths.length > 0
          ? `Direct-edit scope is ${includePaths.join(", ")}.`
          : "No direct-edit files were selected.",
    },
  ];

  if (referencePaths.length > 0) {
    plan.push({
      title: "Preserve Reference Context",
      description: `Reference-only files inform surrounding contracts: ${referencePaths.join(", ")}.`,
    });
  }
  if (params.description) {
    plan.push({
      title: "Mission Objective",
      description: params.description,
    });
  }
  return plan;
}

export function buildRiskNotes(params: {
  files: FetchedReviewFile[];
  requestedTargetLanguage: string | null;
  notice: string | undefined;
}): string[] {
  const riskNotes: string[] = [];
  const languages = Array.from(
    new Set(params.files.map((file) => file.requested_language).filter(Boolean)),
  );
  if (languages.length > 1) {
    riskNotes.push(
      `Selected scope spans multiple specialist languages (${languages.join(", ")}), so cross-module contract drift is possible.`,
    );
  }
  if (params.files.some((file) => file.path.toLowerCase().includes("/api/"))) {
    riskNotes.push("API-facing files are in scope; preserve request/response contracts and error handling.");
  }
  if (params.files.some((file) => file.path.toLowerCase().endsWith(".md"))) {
    riskNotes.push("Documentation files are in scope; keep operator guidance aligned with the shipped implementation.");
  }
  if (params.files.some((file) => file.overlay_action === "reference")) {
    riskNotes.push(
      "Reference-only files will not be edited directly unless they are moved into include scope and re-reviewed.",
    );
  }
  if (!params.requestedTargetLanguage) {
    riskNotes.push(
      "No dominant implementation language was inferred from the selected files, so routing may fall back to the default specialist.",
    );
  }
  if (params.notice) {
    riskNotes.push(params.notice);
  }
  return riskNotes;
}

export function buildTestPlan(params: {
  files: FetchedReviewFile[];
  requestedTargetLanguage: string | null;
}): string[] {
  const testPlan = ["Re-run repository review if the selected file scope changes before launch."];

  if (
    params.files.some(
      (file) => file.path.toLowerCase().includes("/api/") || file.path.toLowerCase().endsWith(".py"),
    )
  ) {
    testPlan.push("Run backend or service-level tests covering the edited repository surface.");
  }
  if (
    params.files.some(
      (file) =>
        file.path.toLowerCase().endsWith(".tsx") || file.path.toLowerCase().endsWith(".ts"),
    )
  ) {
    testPlan.push("Run Mission Control TypeScript and Vitest coverage for the touched UI and route logic.");
  }
  if (params.files.some((file) => file.path.toLowerCase().endsWith(".md"))) {
    testPlan.push("Verify that operator-facing documentation still reflects the updated repository behavior.");
  }
  if (
    params.requestedTargetLanguage &&
    !testPlan.some((step) => step.toLowerCase().includes(params.requestedTargetLanguage ?? ""))
  ) {
    testPlan.push(
      `Run focused verification for the ${params.requestedTargetLanguage} specialist path before marking the mission complete.`,
    );
  }
  return testPlan;
}
