import type {
  BuilderPreviewResponse,
  PmFeatureContractResponse,
  RepoImportResponse,
  RepoReviewResponse,
  ReviewApprovalReceipt,
  ReviewApprovalVerificationResult,
} from "../types";
import type {
  BuilderPreviewRequest,
  PmFeatureContractRequest,
  RepoIndexRequest,
  RepoIndexResponse,
  RepoReviewRequest,
  ReviewApprovalRequest,
} from "../types/api";
import { fetchFormData, fetchJson, missionApiUrl } from "./http";

export async function createBuilderPreview(payload: BuilderPreviewRequest): Promise<BuilderPreviewResponse> {
  const {
    viewMode,
    requestedTargetLanguage,
    ...rest
  } = payload as BuilderPreviewRequest & {
    viewMode?: unknown;
    requestedTargetLanguage?: unknown;
  };
  const normalizedPayload = {
    ...rest,
    ...(rest.view_mode === undefined && typeof viewMode === "string" ? { view_mode: viewMode } : {}),
    ...(rest.requested_target_language === undefined && typeof requestedTargetLanguage === "string"
      ? { requested_target_language: requestedTargetLanguage }
      : {}),
  };

  return fetchJson<BuilderPreviewResponse>(missionApiUrl("/v1/builder/preview"), {
    method: "POST",
    timeoutMs: 30_000,
    body: JSON.stringify(normalizedPayload),
  });
}

export async function createPmFeatureContract(
  payload: PmFeatureContractRequest,
  signal?: AbortSignal,
): Promise<PmFeatureContractResponse> {
  const { requestedTargetLanguage, ...rest } = payload as PmFeatureContractRequest & {
    requestedTargetLanguage?: unknown;
  };
  const normalizedPayload = {
    ...rest,
    ...(rest.requested_target_language === undefined && typeof requestedTargetLanguage === "string"
      ? { requested_target_language: requestedTargetLanguage }
      : {}),
  };

  // A grounded, high-effort SOW routinely takes 30-60 s and Gemini is allowed
  // 180 s. This was 30 s: the browser aborted good answers mid-flight and the
  // chat substituted a Builder preview labelled "local fallback". Keep this
  // above the Next route (230 s) and gateway (220 s) timeouts.
  return fetchJson<PmFeatureContractResponse>("/api/pm/feature-contract", {
    method: "POST",
    timeoutMs: 240_000,
    ...(signal ? { signal } : {}),
    body: JSON.stringify(normalizedPayload),
  });
}

export async function createBuilderWorkspaceReview(payload: {
  request: string;
  constraints?: string[];
  viewMode?: string;
}): Promise<BuilderPreviewResponse> {
  return fetchJson<BuilderPreviewResponse>("/api/builder/review", {
    method: "POST",
    timeoutMs: 30_000,
    body: JSON.stringify({
      request: payload.request,
      constraints: payload.constraints,
      view_mode: payload.viewMode,
    }),
  });
}

export async function createRepoReview(payload: RepoReviewRequest): Promise<RepoReviewResponse> {
  return fetchJson<RepoReviewResponse>("/api/repo/review", {
    method: "POST",
    timeoutMs: 30_000,
    body: JSON.stringify(payload),
  });
}

export async function importRepoZip(formData: FormData): Promise<RepoImportResponse> {
  return fetchFormData<RepoImportResponse>("/api/repo/import", formData, {
    timeoutMs: 30_000,
  });
}

export async function importRepoSource(payload: {
  localPath?: string;
  gitUrl?: string;
  ref?: string;
  displayName?: string;
  subdirectory?: string;
  maxFiles?: number;
}): Promise<RepoImportResponse> {
  return fetchJson<RepoImportResponse>("/api/repo/import", {
    method: "POST",
    timeoutMs: 30_000,
    body: JSON.stringify({
      ...(payload.localPath ? { local_path: payload.localPath } : {}),
      ...(payload.gitUrl ? { git_url: payload.gitUrl } : {}),
      ...(payload.ref ? { ref: payload.ref, source_ref: payload.ref } : {}),
      ...(payload.displayName ? { display_name: payload.displayName } : {}),
      ...(payload.subdirectory ? { subdirectory: payload.subdirectory } : {}),
      ...(payload.maxFiles !== undefined ? { max_files: payload.maxFiles } : {}),
    }),
  });
}

export async function createRepoZipReview(formData: FormData): Promise<RepoReviewResponse> {
  return fetchFormData<RepoReviewResponse>("/api/repo/review", formData, {
    timeoutMs: 30_000,
  });
}

export async function createWorkspaceReview(payload: {
  workspaceId: string;
  subdirectory?: string;
  missionType?: "analyze" | "update" | "add_feature" | "refactor" | "port";
  targetLanguage?: string;
  description?: string;
  selectedFiles?: Array<{ path: string; overlay_action: "include" | "reference" }>;
  sourceRef?: string;
  displayName?: string;
  forkFromHead?: boolean;
}): Promise<RepoReviewResponse> {
  return fetchJson<RepoReviewResponse>("/api/repo/review", {
    method: "POST",
    timeoutMs: 30_000,
    body: JSON.stringify({
      workspace_id: payload.workspaceId,
      subdirectory: payload.subdirectory ?? "/",
      mission_type: payload.missionType ?? "analyze",
      description: payload.description ?? "",
      ...(payload.forkFromHead ? { fork_from_head: true } : {}),
      ...(payload.targetLanguage ? { target_language: payload.targetLanguage } : {}),
      ...(payload.selectedFiles ? { selected_files: payload.selectedFiles } : {}),
      ...(payload.sourceRef ? { source_ref: payload.sourceRef } : {}),
      ...(payload.displayName ? { display_name: payload.displayName } : {}),
    }),
  });
}

export async function indexRepoImport(payload: RepoIndexRequest): Promise<RepoIndexResponse> {
  return fetchJson<RepoIndexResponse>("/api/repo/index", {
    method: "POST",
    timeoutMs: 30_000,
    body: JSON.stringify(payload),
  });
}

export async function approveReviewArtifact(payload: ReviewApprovalRequest): Promise<ReviewApprovalReceipt> {
  return fetchJson<ReviewApprovalReceipt>("/api/review/approve", {
    method: "POST",
    timeoutMs: 30_000,
    body: JSON.stringify(payload),
  });
}

export async function getReviewApprovalStatus(
  scope: "builder" | "repo" | "delivery",
  fingerprint: string,
): Promise<{ approved: boolean; receipt: ReviewApprovalReceipt | null }> {
  const query = new URLSearchParams({ scope, fingerprint });
  return fetchJson<{ approved: boolean; receipt: ReviewApprovalReceipt | null }>(
    `/api/review/approve?${query.toString()}`,
    {
      method: "GET",
      timeoutMs: 15_000,
    },
  );
}

export async function verifyReviewApproval(payload: {
  scope: string;
  approvalId: string;
  fingerprint: string;
  receiptDigest: string;
}): Promise<ReviewApprovalVerificationResult> {
  return fetchJson<ReviewApprovalVerificationResult>("/api/review/verify", {
    method: "POST",
    timeoutMs: 30_000,
    body: JSON.stringify({
      scope: payload.scope,
      approval_id: payload.approvalId,
      fingerprint: payload.fingerprint,
      receipt_digest: payload.receiptDigest,
    }),
  });
}
