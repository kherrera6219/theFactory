"use client";

import { Panel } from "../../../components/panel";
import { EmptyState } from "../../../components/status";
import type { RepoReviewResponse, ReviewApprovalReceipt } from "../../../lib/types";
import type { RepoMissionType } from "./types";

interface RepoStepHandoffProps {
  locked: boolean;
  missionType: RepoMissionType | null;
  reviewPreview: RepoReviewResponse | null;
  approvalReceipt: ReviewApprovalReceipt | null;
  launching: boolean;
  onLaunch: () => void;
}

export function RepoStepHandoff({
  locked,
  missionType,
  reviewPreview,
  approvalReceipt,
  launching,
  onLaunch,
}: RepoStepHandoffProps) {
  return (
    <Panel title="Step 4: Continue with PM" className={`step-panel ${locked ? "locked" : ""}`}>
      {locked && (
        <EmptyState title="PM handoff is locked by review approval" compact>
          Apply the Step 3 review gate to persist scope approval and unlock the PM Statement of Work.
        </EmptyState>
      )}
      {!locked && (
        <>
          <ul className="summary-list">
            <li>
              <strong>Mission type</strong>
              <span>{missionType}</span>
            </li>
            <li>
              <strong>Requested target language</strong>
              <span>{reviewPreview?.requested_target_language ?? "default specialist fallback"}</span>
            </li>
            <li>
              <strong>Approval receipt</strong>
              <span>{approvalReceipt?.approval_id ?? "n/a"}</span>
            </li>
            <li>
              <strong>Bundled files</strong>
              <span>
                {reviewPreview?.source_stats.bundled_files} / {reviewPreview?.source_stats.selected_files}
              </span>
            </li>
            <li>
              <strong>Source bundle size</strong>
              <span>{reviewPreview ? `${reviewPreview.source_stats.source_characters} chars` : "n/a"}</span>
            </li>
          </ul>
          <div className="inline-actions">
            <button type="button" onClick={onLaunch} disabled={launching}>
              {launching ? "Opening PM..." : "Draft SOW with PM"}
            </button>
          </div>
        </>
      )}
    </Panel>
  );
}
