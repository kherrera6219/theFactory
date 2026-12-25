import { NextResponse } from "next/server";

import {
  branchLooksValid,
  languageFromPath,
  normalizeSubdirectory,
  requestedLanguageFromPath,
} from "../shared";
import { indexZipArchive, readZipTextFiles } from "../archive";
import {
  archiveLooksLikeZip,
  badRequest,
  formString,
  RepoZipRequestError,
  sanitizeDisplayName,
  stripZipExtension,
  uploadedArchiveBuffer,
} from "../upload";
import {
  DESCRIPTION_LIMIT,
  MAX_SELECTED_FILES,
  MISSION_TYPES,
  type FetchedReviewFile,
  type MissionType,
  type ReviewFileRecord,
  type ReviewResponse,
} from "./types";
import {
  buildContentExcerpt,
  inferRequestedTargetLanguage,
  isLikelyBinaryText,
  normalizeExplicitTargetLanguage,
  parseSelectedFilesField,
  sanitizeSelectedFiles,
  sanitizeText,
  summarizeFileContent,
} from "./validation";
import {
  buildPlan,
  buildRiskNotes,
  buildSourceBundle,
  buildTestPlan,
  canonicalReviewFingerprint,
} from "./bundle";

export async function handleZipArchiveReview(params: {
  formData: FormData;
  archive: File;
  workspaceIdField: string;
  baseCommitField: string;
}): Promise<NextResponse> {
  const { formData, archive, workspaceIdField, baseCommitField } = params;

  const fileName = String(archive.name ?? "repository.zip").trim() || "repository.zip";
  if (!fileName.toLowerCase().endsWith(".zip")) {
    return badRequest("archive must have a .zip filename.");
  }

  const normalizedSubdirectory = normalizeSubdirectory(formString(formData, "subdirectory") || "/");
  if (normalizedSubdirectory.length > 250) {
    return badRequest("subdirectory path is too long.");
  }

  const sourceRef = formString(formData, "source_ref") || formString(formData, "branch");
  if (sourceRef && !branchLooksValid(sourceRef)) {
    return badRequest("source_ref contains unsupported characters.");
  }

  const missionType = formString(formData, "mission_type") as MissionType;
  if (!missionType || !MISSION_TYPES.has(missionType)) {
    return badRequest("mission_type must be one of analyze, update, add_feature, refactor, or port.");
  }

  const description = sanitizeText(formString(formData, "description")).slice(0, DESCRIPTION_LIMIT);
  if ((missionType === "update" || missionType === "add_feature") && description.length < 3) {
    return badRequest("description must be provided for update and add_feature reviews.");
  }

  const selectedFiles = sanitizeSelectedFiles(
    parseSelectedFilesField(formData.get("selected_files")),
    normalizedSubdirectory,
  );
  if (!selectedFiles) {
    return badRequest("selected_files must include 1-120 valid include/reference file records.");
  }

  let buffer: Buffer;
  try {
    buffer = await uploadedArchiveBuffer(archive);
  } catch (error) {
    if (error instanceof RepoZipRequestError) {
      return NextResponse.json({ detail: error.message }, { status: error.status });
    }
    throw error;
  }
  if (!archiveLooksLikeZip(buffer)) {
    return badRequest("archive must be a valid ZIP file.");
  }

  try {
    const expectedArchiveSha256 = formString(formData, "archive_sha256");
    if (!expectedArchiveSha256) {
      return badRequest("archive_sha256 is required for repository ZIP review.");
    }

    const indexed = await indexZipArchive(
      { kind: "buffer", buffer },
      {
        subdirectory: normalizedSubdirectory,
        maxFiles: MAX_SELECTED_FILES,
        requiredPaths: selectedFiles.map((file) => file.path),
      },
    );
    if (expectedArchiveSha256 !== indexed.stats.archive_sha256) {
      return NextResponse.json(
        { detail: "archive_sha256 does not match the uploaded ZIP archive." },
        { status: 409 },
      );
    }

    const metadataByPath = new Map(indexed.files.map((file) => [file.path, file]));
    const textResults = await readZipTextFiles(
      { kind: "buffer", buffer },
      selectedFiles.map((file) => file.path),
      { rootPrefix: indexed.stats.root_prefix },
    );
    const fetchedFiles = selectedFiles.map((file) => {
      const metadata = metadataByPath.get(file.path);
      if (!metadata) {
        throw new RepoZipRequestError(
          400,
          "Selected file is not available in the uploaded archive: " + file.path,
        );
      }
      const bytes = metadata.bytes;
      const estimatedLines = metadata.estimated_lines > 0 ? metadata.estimated_lines : file.estimated_lines;
      const language = metadata.language || file.language || languageFromPath(file.path);
      const fetched = textResults.get(file.path);
      if (fetched && !("error" in fetched)) {
        const textAvailable = !isLikelyBinaryText(fetched.text);
        return {
          ...file,
          bytes: fetched.bytes,
          estimated_lines: estimatedLines,
          language,
          requested_language: requestedLanguageFromPath(file.path),
          text: fetched.text,
          text_available: textAvailable,
          sha: fetched.sha256,
          summary: textAvailable
            ? summarizeFileContent(file.path, language, fetched.text)
            : "Binary or non-text " + language + " asset retained as metadata only.",
          content_excerpt: textAvailable ? buildContentExcerpt(fetched.text) : "",
        } satisfies FetchedReviewFile;
      }

      if (fetched && "error" in fetched) {
        const message = fetched.error.message;
        if (
          message.includes("appears to be binary") ||
          message.includes("exceeds text read limit") ||
          message.includes("exceeded text read limit") ||
          message.includes("cannot be decoded")
        ) {
          return {
            ...file,
            bytes,
            estimated_lines: estimatedLines,
            language,
            requested_language: requestedLanguageFromPath(file.path),
            text: "",
            text_available: false,
            sha: null,
            summary: "Binary or non-text " + language + " asset retained as metadata only.",
            content_excerpt: "",
          } satisfies FetchedReviewFile;
        }
        throw fetched.error;
      }

      throw new RepoZipRequestError(
        400,
        "Selected file is not available in the uploaded archive: " + file.path,
      );
    });

    const displayName = sanitizeDisplayName(
      formString(formData, "display_name") || stripZipExtension(fileName),
    );
    const resolvedBranch = sourceRef || "zip-upload";
    const owner = "local";
    const repo = displayName;
    const explicitTargetLanguage = normalizeExplicitTargetLanguage(
      formString(formData, "target_language"),
    );
    const requestedTargetLanguage =
      explicitTargetLanguage ?? inferRequestedTargetLanguage(fetchedFiles);
    const reviewFingerprint = canonicalReviewFingerprint({
      owner,
      repo,
      branch: resolvedBranch,
      subdirectory: normalizedSubdirectory,
      archiveSha256: indexed.stats.archive_sha256,
      missionType,
      targetLanguage: explicitTargetLanguage,
      description,
      files: fetchedFiles,
    });
    const bundle = buildSourceBundle({
      owner,
      repo,
      branch: resolvedBranch,
      subdirectory: normalizedSubdirectory,
      missionType,
      description,
      reviewFingerprint,
      requestedTargetLanguage,
      files: fetchedFiles,
    });

    const files: ReviewFileRecord[] = fetchedFiles.map((file) => ({
      path: file.path,
      overlay_action: file.overlay_action,
      language: file.language,
      requested_language: file.requested_language,
      bytes: file.bytes,
      estimated_lines: file.estimated_lines,
      summary: file.summary,
      content_excerpt: file.content_excerpt,
      text_available: file.text_available,
      included_in_source: bundle.bundledPaths.has(file.path),
      truncated_in_source: bundle.truncatedPaths.has(file.path),
      sha: file.sha,
    }));

    const includeCount = files.filter((file) => file.overlay_action === "include").length;
    const referenceCount = files.length - includeCount;
    const archiveId = "repozip-" + indexed.stats.archive_sha256.slice(0, 12);
    const response: ReviewResponse = {
      request_id: "repo-review-" + reviewFingerprint.slice(0, 12),
      review_fingerprint: reviewFingerprint,
      source: "repo-review",
      generated_at: new Date().toISOString(),
      repository: {
        source: "zip",
        owner,
        repo,
        branch: resolvedBranch,
        html_url: null,
        selected_subdirectory: normalizedSubdirectory,
        archive_id: archiveId,
        archive_sha256: indexed.stats.archive_sha256,
        display_name: displayName,
        source_ref: sourceRef,
        root_prefix: indexed.stats.root_prefix,
        ...(workspaceIdField ? { workspace_id: workspaceIdField } : {}),
        ...(baseCommitField ? { base_commit: baseCommitField } : {}),
      },
      mission_type: missionType,
      requested_target_language: requestedTargetLanguage,
      source_code: bundle.sourceCode,
      source_stats: {
        selected_files: files.length,
        include_files: includeCount,
        reference_files: referenceCount,
        source_characters: bundle.sourceCode.length,
        bundled_files: bundle.bundledPaths.size,
        truncated_files: bundle.truncatedPaths.size,
        unavailable_files: bundle.unavailablePaths.size,
      },
      plan: buildPlan({
        files: fetchedFiles,
        missionType,
        description,
      }),
      diff_summary: [
        "Reviewed " + files.length + " selected file" + (files.length === 1 ? "" : "s") + " from uploaded ZIP " + displayName + "@" + resolvedBranch + ".",
        "Direct-edit scope covers " + includeCount + " file" + (includeCount === 1 ? "" : "s") + "; " + referenceCount + " file" + (referenceCount === 1 ? "" : "s") + " remain reference-only.",
        "Primary target language resolved to " + (requestedTargetLanguage ?? "default specialist fallback") + ".",
        "Prepared a repository source bundle with " + bundle.bundledPaths.size + " bundled file" + (bundle.bundledPaths.size === 1 ? "" : "s") + " and " + bundle.sourceCode.length + " characters.",
      ],
      risk_notes: buildRiskNotes({
        files: fetchedFiles,
        requestedTargetLanguage,
        notice: bundle.notice,
      }),
      test_plan: buildTestPlan({
        files: fetchedFiles,
        requestedTargetLanguage,
      }),
      files,
      notice: bundle.notice,
    };

    return NextResponse.json(response);
  } catch (error) {
    if (error instanceof RepoZipRequestError) {
      return NextResponse.json({ detail: error.message }, { status: error.status });
    }
    const message = error instanceof Error ? error.message : "Unknown ZIP parse error.";
    if (message.toLowerCase().includes("zip") || message.toLowerCase().includes("invalid")) {
      return badRequest("Invalid ZIP archive: " + message);
    }
    console.error("Repository ZIP review failed unexpectedly.", error);
    return NextResponse.json(
      { detail: "Repository ZIP review failed unexpectedly." },
      { status: 500 },
    );
  }
}
