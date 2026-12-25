"use client";

import { Panel } from "../../../components/panel";
import { EmptyState } from "../../../components/status";
import { formatDateTime } from "../../../lib/format";
import type { RepoReviewResponse, ReviewApprovalReceipt } from "../../../lib/types";
import {
  PORT_TARGET_LANGUAGES,
  overlayLabel,
  type RepoFile,
  type RepoMissionType,
} from "./types";

interface RepoStepReviewProps {
  locked: boolean;
  missionType: RepoMissionType | null;
  onSelectMissionType: (type: RepoMissionType) => void;
  portTargetLanguage: string;
  onPortTargetLanguageChange: (language: string) => void;
  description: string;
  onDescriptionChange: (value: string) => void;
  selectedFiles: RepoFile[];
  reviewing: boolean;
  onGenerateReview: () => void;
  approving: boolean;
  onApplyReviewGate: () => void;
  reviewPreview: RepoReviewResponse | null;
  approvalReceipt: ReviewApprovalReceipt | null;
}

const MISSION_TYPES: ReadonlyArray<{ id: RepoMissionType; label: string }> = [
  { id: "analyze", label: "Analyze" },
  { id: "update", label: "Update" },
  { id: "add_feature", label: "Add Feature" },
  { id: "port", label: "Port" },
  { id: "refactor", label: "Refactor" },
];

export function RepoStepReview({
  locked,
  missionType,
  onSelectMissionType,
  portTargetLanguage,
  onPortTargetLanguageChange,
  description,
  onDescriptionChange,
  selectedFiles,
  reviewing,
  onGenerateReview,
  approving,
  onApplyReviewGate,
  reviewPreview,
  approvalReceipt,
}: RepoStepReviewProps) {
  return (
    <Panel title="Step 3: Review Scope and Apply Gate" className={`step-panel ${locked ? "locked" : ""}`}>
      {locked && (
        <EmptyState title="Review gate requires selected files" compact>
          Select at least one file in Step 2, then generate a review artifact before launch.
        </EmptyState>
      )}
      {!locked && (
        <div className="stack-gap">
          <div className="mission-type-grid">
            {MISSION_TYPES.map((type) => (
              <button
                key={type.id}
                type="button"
                className={`secondary-button ${missionType === type.id ? "active-tab" : ""}`}
                onClick={() => onSelectMissionType(type.id)}
              >
                {type.label}
              </button>
            ))}
          </div>
          {missionType === "port" && (
            <label htmlFor="repo-target-language">
              Port target language
              <select
                id="repo-target-language"
                value={portTargetLanguage}
                onChange={(event) => onPortTargetLanguageChange(event.target.value)}
              >
                <option value="">Auto-detect</option>
                {PORT_TARGET_LANGUAGES.map((lang) => (
                  <option key={lang} value={lang}>
                    {lang}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label htmlFor="repo-mission-description">Mission description</label>
          <textarea
            id="repo-mission-description"
            rows={4}
            value={description}
            onChange={(event) => onDescriptionChange(event.target.value)}
            placeholder="Describe requested changes, business constraints, and expected outputs."
          />
          <ul className="summary-list">
            {selectedFiles.map((file) => (
              <li key={`${file.path}-overlay`}>
                <strong>{file.path}</strong>
                <span>
                  {overlayLabel(file.overlayAction)} - {file.estimatedLines} LOC
                </span>
              </li>
            ))}
          </ul>
          <div className="inline-actions">
            <button type="button" onClick={onGenerateReview} disabled={reviewing}>
              {reviewing ? "Generating Review..." : "Generate Repository Review"}
            </button>
            <button
              type="button"
              className="secondary-button"
              onClick={onApplyReviewGate}
              disabled={!reviewPreview || approving}
            >
              {approving
                ? "Applying Review Gate..."
                : approvalReceipt
                  ? "Reapply Review Gate"
                  : "Apply Review Gate"}
            </button>
          </div>
          {approvalReceipt && (
            <p className="success-box">
              Review gate persisted at {formatDateTime(approvalReceipt.approved_at)}.
            </p>
          )}
          {!approvalReceipt && reviewPreview && (
            <p className="warning-box">
              Review generated at {formatDateTime(reviewPreview.generated_at)}. Apply gate to unlock mission launch.
            </p>
          )}
          {reviewPreview && (
            <div className="stack-gap">
              {reviewPreview.notice && <p className="warning-box">{reviewPreview.notice}</p>}
              <h3 className="section-title">Review Summary</h3>
              <ul className="summary-list">
                {reviewPreview.diff_summary.map((item) => (
                  <li key={item}>
                    <span>{item}</span>
                  </li>
                ))}
                {reviewPreview.diff_summary.length === 0 && (
                  <li>
                    <span>No review summary lines returned by the review service.</span>
                  </li>
                )}
              </ul>
              <h3 className="section-title">Repository Scope</h3>
              <ul className="summary-list">
                {reviewPreview.files.map((file) => (
                  <li key={`${file.overlay_action}-${file.path}`}>
                    <strong>{file.path}</strong>
                    <span>
                      {overlayLabel(file.overlay_action)} - {file.language} - {file.summary}
                    </span>
                  </li>
                ))}
              </ul>
              <h3 className="section-title">Execution Plan</h3>
              <ul className="summary-list">
                {reviewPreview.plan.map((step) => (
                  <li key={step.title}>
                    <strong>{step.title}</strong>
                    <span>{step.description}</span>
                  </li>
                ))}
              </ul>
              <h3 className="section-title">Risk Notes</h3>
              <ul className="summary-list">
                {reviewPreview.risk_notes.map((risk) => (
                  <li key={risk}>
                    <span>{risk}</span>
                  </li>
                ))}
                {reviewPreview.risk_notes.length === 0 && (
                  <li>
                    <span>No additional risk notes returned.</span>
                  </li>
                )}
              </ul>
              <h3 className="section-title">Test Plan</h3>
              <ul className="summary-list">
                {reviewPreview.test_plan.map((step) => (
                  <li key={step}>
                    <span>{step}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </Panel>
  );
}
