"use client";

import React from "react";
import { useEpicsReviewI18n } from "../../../../lib/i18n-slices/epics-review";
import { useCompanyUi } from "../../../../lib/i18n-slices/company-ui";

interface ReviewBatchBarProps {
  commentCount: number;
  revertCount: number;
  applying: boolean;
  error: string | null;
  lastSummary: string | null;
  onApply: () => void;
  onClear: () => void;
}

export function ReviewBatchBar({
  commentCount,
  revertCount,
  applying,
  error,
  lastSummary,
  onApply,
  onClear,
}: ReviewBatchBarProps) {
  const ui = useCompanyUi();
  const { tr } = useEpicsReviewI18n();
  const hasDraft = commentCount > 0 || revertCount > 0;

  if (!hasDraft && !error && !lastSummary) {
    return null;
  }

  return (
    <section
      className="cto-batch-bar"
      aria-label={ui("CTO surgical review batch")}
      data-testid="cto-review-batch-bar"
    >
      <div>
        <strong>
          {tr("review.batchSummary", {
            comments: commentCount,
            reverts: revertCount,
          })}
        </strong>
        {lastSummary && (
          <div className="tone-text--healthy" style={{ fontSize: "var(--text-xs)" }}>
            {lastSummary}
          </div>
        )}
        {error && (
          <div className="tone-text--critical" style={{ fontSize: "var(--text-xs)" }}>
            {error}
          </div>
        )}
      </div>
      <div className="inline-actions">
        {hasDraft && (
          <button
            type="button"
            className="secondary-button compact-btn"
            onClick={onClear}
            disabled={applying}
          >
            {tr("review.clearBatch")}
          </button>
        )}
        {hasDraft && (
          <button
            type="button"
            className="primary-button compact-btn"
            onClick={onApply}
            disabled={applying}
          >
            {applying ? tr("review.applyingBatch") : tr("review.applyBatch")}
          </button>
        )}
      </div>
    </section>
  );
}
