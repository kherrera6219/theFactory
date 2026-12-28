import { requireOperatorRequestSessionAsync } from "../../../lib/server/operator-session";
import { badRequest, formString, isUploadedArchive } from "../upload";
import {
  handleFormDataWorkspaceReview,
  handleJsonWorkspaceReview,
} from "./workspace-review";
import { handleZipArchiveReview } from "./zip-review";

export const runtime = "nodejs";

export async function POST(request: Request) {
  const unauthorized = await requireOperatorRequestSessionAsync(request);
  if (unauthorized) {
    return unauthorized;
  }

  const contentType = request.headers.get("content-type")?.toLowerCase() || "";
  if (contentType.includes("application/json")) {
    return handleJsonWorkspaceReview(request);
  }

  let formData: FormData;
  try {
    formData = await request.formData();
  } catch {
    return badRequest("Repository ZIP review requires multipart/form-data.");
  }

  const archive = formData.get("archive");
  const workspaceIdField = formString(formData, "workspace_id");
  const baseCommitField = formString(formData, "base_commit");
  if (!isUploadedArchive(archive)) {
    if (workspaceIdField) {
      return handleFormDataWorkspaceReview(formData, workspaceIdField);
    }
    return badRequest("archive must be a repository .zip file upload.");
  }

  return handleZipArchiveReview({
    formData,
    archive,
    workspaceIdField,
    baseCommitField,
  });
}
