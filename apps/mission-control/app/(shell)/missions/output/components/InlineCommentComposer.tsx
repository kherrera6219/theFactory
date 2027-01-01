"use client";

import React, { useId, useState } from "react";
import type { InlineCommentDraft, ReviewCommentSeverity } from "../../../../lib/diff-hunks";
import { useEpicsReviewI18n } from "../../../../lib/i18n-slices/epics-review";
import { useCompanyUi } from "../../../../lib/i18n-slices/company-ui";

interface InlineCommentComposerProps {
  filePath: string;
  startLine: number;
  endLine: number;
  side: "old" | "new";
  defaultSpecialistId: string;
  onSave: (comment: InlineCommentDraft) => void;
  onCancel: () => void;
}

const SPECIALIST_OPTIONS = [
  "AGENT-05-SECURITY",
  "AGENT-42-DESIGNER",
  "AGENT-10-TESTER",
  "AGENT-52-ACCESSIBILITY",
];

export function InlineCommentComposer({
  filePath,
  startLine,
  endLine,
  side,
  defaultSpecialistId,
  onSave,
  onCancel,
}: InlineCommentComposerProps) {
  const ui = useCompanyUi();
  const { tr } = useEpicsReviewI18n();
  const baseId = useId();
  const agents = Array.from(new Set([defaultSpecialistId, ...SPECIALIST_OPTIONS])).filter(Boolean);
  const [mentionAgent, setMentionAgent] = useState<string>(agents[0] ?? "AGENT-12-PYTHON");
  const [severity, setSeverity] = useState<ReviewCommentSeverity>("must_fix");
  const [instruction, setInstruction] = useState("");

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = instruction.trim();
    if (trimmed.length < 2) return;
    onSave({
      comment_id: `cmt-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`,
      file_path: filePath,
      start_line: Math.min(startLine, endLine),
      end_line: Math.max(startLine, endLine),
      side,
      mention_agent_id: mentionAgent,
      severity,
      instruction: trimmed,
    });
  };

  return (
    <form
      className="cto-comment-composer"
      onSubmit={handleSubmit}
      aria-label={ui("Inline review comment on {0}", filePath)}
    >
      <div className="cto-comment-controls">
        <span className="mono-id">
          {filePath}:{Math.min(startLine, endLine)}
          {startLine !== endLine ? `–${Math.max(startLine, endLine)}` : ""}
        </span>
        <label htmlFor={`${baseId}-agent`} className="sr-only">
          {ui("Specialist mention")}
        </label>
        <select
          id={`${baseId}-agent`}
          value={mentionAgent}
          onChange={(e) => setMentionAgent(e.target.value)}
        >
          {agents.map((aid) => (
            <option key={aid} value={aid}>
              @{aid}
            </option>
          ))}
        </select>

        <label htmlFor={`${baseId}-sev`} className="sr-only">
          {ui("Comment severity")}
        </label>
        <select
          id={`${baseId}-sev`}
          value={severity}
          onChange={(e) => setSeverity(e.target.value as ReviewCommentSeverity)}
        >
          <option value="must_fix">{tr("review.severityMustFix")}</option>
          <option value="nit">{tr("review.severityNit")}</option>
          <option value="question">{tr("review.severityQuestion")}</option>
        </select>
      </div>

      <label htmlFor={`${baseId}-body`} className="sr-only">
        {ui("Review instruction")}
      </label>
      <textarea
        id={`${baseId}-body`}
        className="cto-comment-textarea"
        value={instruction}
        onChange={(e) => setInstruction(e.target.value)}
        placeholder={tr("review.commentPlaceholder")}
        rows={3}
      />

      <div className="inline-actions" style={{ marginTop: "var(--space-2)" }}>
        <button
          type="submit"
          className="primary-button compact-btn--xs"
          disabled={instruction.trim().length < 2}
        >
          {tr("review.saveComment")}
        </button>
        <button
          type="button"
          className="secondary-button compact-btn--xs"
          onClick={onCancel}
        >
          {tr("review.cancel")}
        </button>
      </div>
    </form>
  );
}
