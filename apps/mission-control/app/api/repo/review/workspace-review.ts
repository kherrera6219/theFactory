import { NextResponse } from "next/server";

import {
  fetchUpstreamWithTimeout,
  HEAVY_UPSTREAM_TIMEOUT_MS,
  upstreamErrorResponse,
} from "../../../lib/server/upstream-fetch";
import { normalizeSubdirectory } from "../shared";
import { badRequest, formString } from "../upload";
import {
  normalizeExplicitTargetLanguage,
  parseSelectedFilesField,
  sanitizeSelectedFiles,
} from "./validation";

function orchestratorInternalBaseUrl(): string {
  return process.env.ORCHESTRATOR_INTERNAL_BASE_URL?.trim() || "http://localhost:8101";
}

function internalServiceApiKey(): string {
  return process.env.INTERNAL_SERVICE_API_KEY?.trim() || "";
}

async function reviewBackendWorkspace(
  workspaceId: string,
  payload: Record<string, unknown>,
): Promise<NextResponse> {
  const apiKey = internalServiceApiKey();
  if (!apiKey) {
    return NextResponse.json(
      {
        detail:
          "INTERNAL_SERVICE_API_KEY is not configured; cannot review backend workspace.",
      },
      { status: 503 },
    );
  }
  try {
    const upstream = await fetchUpstreamWithTimeout(
      `${orchestratorInternalBaseUrl()}/internal/workspaces/${encodeURIComponent(workspaceId)}/review`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "x-api-key": apiKey,
        },
        body: JSON.stringify(payload),
        cache: "no-store",
        timeoutMs: HEAVY_UPSTREAM_TIMEOUT_MS,
      },
    );
    let parsed: Record<string, unknown> = {};
    try {
      parsed = (await upstream.json()) as Record<string, unknown>;
    } catch {
      parsed = { detail: `Orchestrator returned HTTP ${upstream.status}` };
    }
    return NextResponse.json(parsed, { status: upstream.status });
  } catch (error) {
    return upstreamErrorResponse(error, "Unable to review backend workspace.");
  }
}

export async function handleJsonWorkspaceReview(request: Request): Promise<NextResponse> {
  let body: Record<string, unknown>;
  try {
    body = (await request.json()) as Record<string, unknown>;
  } catch {
    return badRequest("Invalid JSON payload for workspace review.");
  }
  const workspaceId =
    typeof body.workspace_id === "string" ? body.workspace_id.trim() : "";
  if (!workspaceId) {
    return badRequest("workspace_id is required for JSON workspace review.");
  }
  const normalizedSubdirectory = normalizeSubdirectory(
    typeof body.subdirectory === "string" ? body.subdirectory : "/",
  );
  const rawSelected =
    typeof body.selected_files === "string"
      ? parseSelectedFilesField(body.selected_files)
      : Array.isArray(body.selected_files)
        ? body.selected_files
        : undefined;
  let selectedFiles: Array<{ path: string; overlay_action: "include" | "reference" }> | undefined;
  if (rawSelected !== undefined) {
    const validated = sanitizeSelectedFiles(rawSelected, normalizedSubdirectory);
    if (!validated) {
      return badRequest("selected_files must include 1-120 valid include/reference file records.");
    }
    selectedFiles = validated;
  }
  const explicitTargetLanguage = normalizeExplicitTargetLanguage(body.target_language);
  return reviewBackendWorkspace(workspaceId, {
    subdirectory: normalizedSubdirectory,
    mission_type: body.mission_type || "analyze",
    description: body.description || "",
    ...(body.fork_from_head === true ? { fork_from_head: true } : {}),
    ...(explicitTargetLanguage
      ? {
          requested_target_language: explicitTargetLanguage,
          target_language: explicitTargetLanguage,
        }
      : {}),
    ...(selectedFiles ? { selected_files: selectedFiles } : {}),
    source_ref:
      typeof body.source_ref === "string"
        ? body.source_ref
        : typeof body.branch === "string"
          ? body.branch
          : undefined,
    display_name: typeof body.display_name === "string" ? body.display_name : undefined,
  });
}

export async function handleFormDataWorkspaceReview(
  formData: FormData,
  workspaceIdField: string,
): Promise<NextResponse> {
  const normalizedSubdirectory = normalizeSubdirectory(
    formString(formData, "subdirectory") || "/",
  );
  const rawSelectedField = formData.get("selected_files");
  let selectedFiles: Array<{ path: string; overlay_action: "include" | "reference" }> | undefined;
  if (rawSelectedField !== null && String(rawSelectedField).trim()) {
    const validated = sanitizeSelectedFiles(
      parseSelectedFilesField(rawSelectedField),
      normalizedSubdirectory,
    );
    if (!validated) {
      return badRequest("selected_files must include 1-120 valid include/reference file records.");
    }
    selectedFiles = validated;
  }
  const explicitTargetLanguage = normalizeExplicitTargetLanguage(
    formString(formData, "target_language"),
  );
  return reviewBackendWorkspace(workspaceIdField, {
    subdirectory: normalizedSubdirectory,
    mission_type: formString(formData, "mission_type") || "analyze",
    description: formString(formData, "description"),
    ...(explicitTargetLanguage
      ? {
          requested_target_language: explicitTargetLanguage,
          target_language: explicitTargetLanguage,
        }
      : {}),
    ...(selectedFiles ? { selected_files: selectedFiles } : {}),
    source_ref: formString(formData, "source_ref") || formString(formData, "branch") || undefined,
    display_name: formString(formData, "display_name") || undefined,
  });
}
