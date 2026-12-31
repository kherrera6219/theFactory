import { ApiError } from "./api/http";

/** Above the proxy's 280 s and the gateway's 270 s review limits. */
export const REVIEW_REQUEST_TIMEOUT_MS = 290_000;

export type ReviewRevisionReport = {
  new_artifact_digest?: string;
  qc_verdict?: string;
  applied_comment_count?: number;
  reverted_hunk_count?: number;
  /** False when the code was saved but the review record was not. */
  history_saved?: boolean;
};

export function describeRevisionResult(report: ReviewRevisionReport | undefined): string {
  const outcome = describeOutcome(report);
  return report?.history_saved === false
    ? `${outcome} This review could not be saved to the review history.`
    : outcome;
}

function describeOutcome(report: ReviewRevisionReport | undefined): string {
  const verdict = (report?.qc_verdict ?? "").trim().toUpperCase();
  const digest = (report?.new_artifact_digest ?? "").slice(0, 12);
  const revision = digest ? ` (${digest})` : "";
  if (verdict === "PASS") {
    return `Revision applied${revision}. Runtime QC passed. Review it before accepting.`;
  }
  if (!verdict || verdict === "SKIPPED" || verdict === "DRY_RUN") {
    return `Revision applied${revision}, but runtime QC did not run. Test it before accepting.`;
  }
  return `Revision saved${revision}, but runtime QC returned ${verdict}. The mission still needs attention.`;
}

/** True when the request may still be running or may have finished without us seeing it. */
export function isUnknownReviewOutcome(err: unknown): boolean {
  return err instanceof ApiError && [408, 502, 503, 504].includes(err.statusCode);
}

export function describeReviewFailure(err: unknown): string {
  if (err instanceof ApiError && (err.statusCode === 408 || err.statusCode === 504)) {
    return "The revision is taking longer than expected and may still be running. Refresh this page in a few minutes to see whether it was applied.";
  }
  return err instanceof Error && err.message ? err.message : "Failed to apply review revisions.";
}
