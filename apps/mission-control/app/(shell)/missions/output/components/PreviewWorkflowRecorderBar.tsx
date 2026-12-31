"use client";

import React, { useId, useState } from "react";
import type { RecordedWorkflowStep } from "../../../../api/local/_lib/preview-inspector-bridge";
import { fetchJson, missionApiUrl } from "../../../../lib/api-client";
import { useEpicsReviewI18n } from "../../../../lib/i18n-slices/epics-review";
import type { PreviewInspectorMode } from "../hooks/usePreviewInspectorBridge";
import { useCompanyUi } from "../../../../lib/i18n-slices/company-ui";

interface PreviewWorkflowRecorderBarProps {
  missionId: string;
  projectId: string;
  mode: PreviewInspectorMode;
  steps: RecordedWorkflowStep[];
  onSelectMode: (mode: PreviewInspectorMode) => void;
  onClearSteps: () => void;
  onReplayCompleted?: () => void;
}

type SavedRecordingResponse = {
  recording_id: string;
  compiled_spec_text: string;
};

type ReplayResponse = {
  status: string;
  passed: boolean;
  reason?: string;
  committed_spec_path?: string | null;
};

export function PreviewWorkflowRecorderBar({
  missionId,
  projectId,
  mode,
  steps,
  onSelectMode,
  onClearSteps,
  onReplayCompleted,
}: PreviewWorkflowRecorderBarProps) {
  const ui = useCompanyUi();
  const { tr } = useEpicsReviewI18n();
  const baseId = useId();
  const [consentGranted, setConsentGranted] = useState(false);
  const [workflowName, setWorkflowName] = useState("User Smoke Flow");
  const [expectedText, setExpectedText] = useState("");
  const [commitToWorkspace, setCommitToWorkspace] = useState(false);
  const [savedRecording, setSavedRecording] = useState<SavedRecordingResponse | null>(null);
  const [replayResult, setReplayResult] = useState<ReplayResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSave = async () => {
    if (!consentGranted || steps.length === 0) return;
    setBusy(true);
    setError(null);
    try {
      const saved = await fetchJson<SavedRecordingResponse>(
        missionApiUrl(`/v1/projects/${encodeURIComponent(projectId)}/workflows`),
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            workflow_name: workflowName.trim() || "Recorded Flow",
            mission_id: missionId,
            steps,
            expected_outcomes: expectedText.trim()
              ? { ui_text_contains: expectedText.trim() }
              : {},
            consent_granted: consentGranted,
            backend_mode: "fixture",
          }),
        },
      );
      setSavedRecording(saved);
      onSelectMode("off");
    } catch (err) {
      setError(err instanceof Error ? err.message : ui("Failed to save workflow recording."));
    } finally {
      setBusy(false);
    }
  };

  const handleReplay = async (confirmRemap = false) => {
    if (!savedRecording) return;
    setBusy(true);
    setError(null);
    try {
      const res = await fetchJson<ReplayResponse>(
        missionApiUrl(
          `/v1/projects/${encodeURIComponent(projectId)}/workflows/${encodeURIComponent(
            savedRecording.recording_id,
          )}/replay`,
        ),
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            mission_id: missionId,
            remap_confirmed: confirmRemap,
            commit_spec_to_workspace: commitToWorkspace,
          }),
        },
      );
      setReplayResult(res);
      onReplayCompleted?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : ui("Sandbox replay failed."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="preview-recorder-bar"
      data-testid="preview-workflow-recorder"
      role="region"
      aria-label={tr("preview.recorderTitle")}
    >
      <div className="cto-comment-controls">
        <strong>{tr("preview.recorderTitle")}</strong>
        <span className="preview-chip">{ui("{0} step(s)", steps.length)}</span>
        <span className="preview-chip">{ui("Fixture / Offline Sandbox")}</span>
      </div>

      <label htmlFor={`${baseId}-consent`} style={{ fontSize: "var(--text-xs)" }}>
        <input
          id={`${baseId}-consent`}
          type="checkbox"
          checked={consentGranted}
          onChange={(e) => {
            setConsentGranted(e.target.checked);
            if (!e.target.checked) {
              // Withdrawing consent stops capture and drops what was captured.
              onSelectMode("off");
              onClearSteps();
            }
          }}
        />{" "}
        {tr("preview.consentLabel")}
      </label>

      <div className="cto-comment-controls">
        <label htmlFor={`${baseId}-wfname`} className="sr-only">
          {ui("Workflow name")}
        </label>
        <input
          id={`${baseId}-wfname`}
          type="text"
          value={workflowName}
          onChange={(e) => setWorkflowName(e.target.value)}
          placeholder={ui("Workflow name")}
        />
        <label htmlFor={`${baseId}-exp`} className="sr-only">
          {ui("Expected outcome UI text")}
        </label>
        <input
          id={`${baseId}-exp`}
          type="text"
          value={expectedText}
          onChange={(e) => setExpectedText(e.target.value)}
          placeholder={ui("Expected UI text (optional)")}
        />
        <button
          type="button"
          className="secondary-button compact-btn--xs"
          disabled={!consentGranted}
          onClick={() => onSelectMode(mode === "record" ? "off" : "record")}
        >
          {mode === "record" ? tr("preview.pauseRecording") : tr("preview.startRecording")}
        </button>
        <button
          type="button"
          className="secondary-button compact-btn--xs"
          disabled={!consentGranted}
          onClick={() => onSelectMode("assert")}
        >
          {tr("preview.assertMode")}
        </button>
        {steps.length > 0 && (
          <button
            type="button"
            className="secondary-button compact-btn--xs"
            onClick={onClearSteps}
          >
            {ui("Clear")}
          </button>
        )}
      </div>

      {steps.length > 0 && (
        <div className="preview-chip-grid">
          {steps.slice(-8).map((step, i) => (
            <span key={`wf-step-${i}`} className="preview-chip mono-id">
              {step.action} {step.target.selector}
              {step.sensitive_omitted ? " [OMITTED_AT_CAPTURE]" : ""}
            </span>
          ))}
        </div>
      )}

      <div className="inline-actions">
        <button
          type="button"
          className="primary-button compact-btn"
          disabled={!consentGranted || steps.length === 0 || busy}
          onClick={() => void handleSave()}
        >
          {tr("preview.saveAndCompile")}
        </button>
        {savedRecording && (
          <>
            <label htmlFor={`${baseId}-commit`} style={{ fontSize: "var(--text-xs)" }}>
              <input
                id={`${baseId}-commit`}
                type="checkbox"
                checked={commitToWorkspace}
                onChange={(e) => setCommitToWorkspace(e.target.checked)}
              />{" "}
              {ui("Commit .spec.ts to workspace")}
            </label>
            <button
              type="button"
              className="secondary-button compact-btn"
              disabled={busy}
              onClick={() => void handleReplay(false)}
            >
              {tr("preview.replayInSandbox")}
            </button>
          </>
        )}
      </div>

      {savedRecording?.compiled_spec_text && (
        <pre className="code-pane-diff" style={{ maxHeight: "10rem", overflowY: "auto" }}>
          {savedRecording.compiled_spec_text}
        </pre>
      )}

      {replayResult && (
        <div
          className={
            replayResult.passed ? "tone-text--healthy" : "tone-text--warning"
          }
          style={{ fontSize: "var(--text-xs)" }}
        >
          {ui(
            "Replay {0}: {1}",
            replayResult.status,
            replayResult.reason || ui("Verified in sandbox-browser:1"),
          )}
          {replayResult.committed_spec_path
            ? ` · ${ui("Committed {0}", replayResult.committed_spec_path)}`
            : ""}
          {replayResult.status === "needs_remap_confirmation" && (
            <button
              type="button"
              className="secondary-button compact-btn--xs"
              style={{ marginInlineStart: "var(--space-2)" }}
              onClick={() => void handleReplay(true)}
            >
              {ui("Confirm Selector Remap")}
            </button>
          )}
        </div>
      )}

      {error && (
        <div className="tone-text--critical" style={{ fontSize: "var(--text-xs)" }}>
          {error}
        </div>
      )}
    </div>
  );
}
