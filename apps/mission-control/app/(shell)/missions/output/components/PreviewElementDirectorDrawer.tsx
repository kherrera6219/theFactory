"use client";

import React, { useId, useMemo, useState } from "react";
import type { PickedElementPayload } from "../../../../api/local/_lib/preview-inspector-bridge";
import type { InlineCommentDraft } from "../../../../lib/diff-hunks";
import type { VirtualFileEntry } from "../../../../lib/file-tree";
import { useEpicsReviewI18n } from "../../../../lib/i18n-slices/epics-review";
import { useCompanyUi } from "../../../../lib/i18n-slices/company-ui";

interface PreviewElementDirectorDrawerProps {
  pickedElement: PickedElementPayload;
  virtualFiles: VirtualFileEntry[];
  defaultFilePath: string;
  applying?: boolean;
  stagedReviewCount?: number;
  onQueueComment: (comment: InlineCommentDraft) => void;
  onApplyImmediate: (comment: InlineCommentDraft) => void;
  onClose: () => void;
}

function matchVirtualFileAndLine(
  picked: PickedElementPayload,
  files: VirtualFileEntry[],
  fallbackPath: string,
): { filePath: string; line: number } {
  const hints = [
    picked.selector.startsWith("#") ? picked.selector.slice(1) : "",
    picked.accessible_label ?? "",
    picked.tag_name,
  ].filter((h) => h.length >= 2);

  for (const file of files) {
    if (!/\.(tsx|jsx|html|htm|ts|js|css)$/i.test(file.path)) continue;
    const lines = file.content.split("\n");
    for (const hint of hints) {
      const idx = lines.findIndex((ln) => ln.includes(hint));
      if (idx >= 0) {
        return { filePath: file.path, line: idx + 1 };
      }
    }
  }
  const htmlOrUi = files.find((f) => /\.(tsx|jsx|html)$/i.test(f.path));
  return { filePath: htmlOrUi?.path ?? fallbackPath, line: 1 };
}

export function PreviewElementDirectorDrawer({
  pickedElement,
  virtualFiles,
  defaultFilePath,
  applying = false,
  stagedReviewCount = 0,
  onQueueComment,
  onApplyImmediate,
  onClose,
}: PreviewElementDirectorDrawerProps) {
  const ui = useCompanyUi();
  const { tr } = useEpicsReviewI18n();
  const inputId = useId();
  const [instruction, setInstruction] = useState("");
  const matched = useMemo(
    () => matchVirtualFileAndLine(pickedElement, virtualFiles, defaultFilePath),
    [defaultFilePath, pickedElement, virtualFiles],
  );

  const buildDraft = (): InlineCommentDraft => ({
    comment_id: `dom-${Date.now().toString(36)}`,
    file_path: matched.filePath,
    start_line: matched.line,
    end_line: matched.line,
    side: "new",
    mention_agent_id: "AGENT-42-DESIGNER",
    severity: "must_fix",
    instruction: instruction.trim(),
    dom_context: {
      selector: pickedElement.selector,
      tag_name: pickedElement.tag_name,
      role: pickedElement.role,
      accessible_label: pickedElement.accessible_label,
      contrast_ratio: pickedElement.contrast_ratio,
      computed_styles: pickedElement.computed_styles,
    },
  });

  const canSubmit = instruction.trim().length >= 3 && !applying;

  return (
    <div
      className="preview-director-drawer"
      data-testid="preview-element-director"
      role="region"
      aria-label={tr("preview.directorTitle")}
    >
      <div className="cto-comment-controls">
        <strong>{tr("preview.directorTitle")}</strong>
        <code className="preview-chip">{pickedElement.selector}</code>
        <span className="preview-chip">&lt;{pickedElement.tag_name}&gt;</span>
        {pickedElement.contrast_ratio !== null && (
          <span
            className={`preview-chip ${
              pickedElement.contrast_ratio < 4.5 ? "tone-text--warning" : "tone-text--healthy"
            }`}
          >
            {ui("Contrast: {0}:1", pickedElement.contrast_ratio)}
          </span>
        )}
        <span className="preview-chip mono-id">
          {matched.filePath}:{matched.line}
        </span>
        <button
          type="button"
          className="secondary-button compact-btn--xs"
          onClick={onClose}
          aria-label={ui("Close element director")}
        >
          ×
        </button>
      </div>

      {Object.keys(pickedElement.computed_styles).length > 0 && (
        <div className="preview-chip-grid">
          {Object.entries(pickedElement.computed_styles).map(([k, v]) => (
            <span key={k} className="preview-chip mono-id">
              {k}: {v}
            </span>
          ))}
        </div>
      )}

      <label htmlFor={inputId} className="sr-only">
        {ui("Visual revision instruction")}
      </label>
      <textarea
        id={inputId}
        className="cto-comment-textarea"
        value={instruction}
        onChange={(e) => setInstruction(e.target.value)}
        placeholder={tr("preview.directorPlaceholder")}
        rows={2}
      />

      <div className="inline-actions">
        <button
          type="button"
          className="secondary-button compact-btn"
          disabled={!canSubmit}
          onClick={() => {
            onQueueComment(buildDraft());
            onClose();
          }}
        >
          {tr("preview.queueToReview")}
        </button>
        <button
          type="button"
          className="primary-button compact-btn"
          disabled={!canSubmit}
          onClick={() => onApplyImmediate(buildDraft())}
        >
          {tr("preview.applyNow")}
        </button>
      </div>
      {stagedReviewCount > 0 && (
        <p className="muted">{tr("preview.applyIncludesStaged", { count: stagedReviewCount })}</p>
      )}
    </div>
  );
}
