"use client";

import React, { useMemo, useState } from "react";
import {
  buildDiffHunks,
  buildSideBySideRows,
  type DiffHunk,
  type DiffLayoutMode,
  type HunkDecision,
  type InlineCommentDraft,
} from "../../../../lib/diff-hunks";
import { useEpicsReviewI18n } from "../../../../lib/i18n-slices/epics-review";
import { InlineCommentComposer } from "./InlineCommentComposer";
import { useCompanyUi } from "../../../../lib/i18n-slices/company-ui";

interface CtoDiffReviewPaneProps {
  filePath: string;
  beforeText: string;
  afterText: string;
  defaultSpecialistId?: string;
  hunkDecisions: Record<string, HunkDecision>;
  onToggleHunkDecision: (hunkId: string, next: HunkDecision) => void;
  comments: InlineCommentDraft[];
  onAddComment: (comment: InlineCommentDraft) => void;
  onRemoveComment: (commentId: string) => void;
}

export function CtoDiffReviewPane({
  filePath,
  beforeText,
  afterText,
  defaultSpecialistId = "AGENT-12-PYTHON",
  hunkDecisions,
  onToggleHunkDecision,
  comments,
  onAddComment,
  onRemoveComment,
}: CtoDiffReviewPaneProps) {
  const ui = useCompanyUi();
  const { tr } = useEpicsReviewI18n();
  const [layout, setLayout] = useState<DiffLayoutMode>("unified");
  const [selection, setSelection] = useState<{
    startLine: number;
    endLine: number;
    side: "old" | "new";
  } | null>(null);

  const hunks = useMemo(() => buildDiffHunks(beforeText, afterText, 3), [beforeText, afterText]);
  const fileComments = useMemo(
    () => comments.filter((c) => c.file_path === filePath),
    [comments, filePath],
  );

  const handleLineClick = (lineNo: number, side: "old" | "new", shiftKey: boolean) => {
    setSelection((prev) => {
      if (shiftKey && prev && prev.side === side) {
        return { startLine: prev.startLine, endLine: lineNo, side };
      }
      return { startLine: lineNo, endLine: lineNo, side };
    });
  };

  const renderHunkRows = (hunk: DiffHunk) => {
    if (layout === "split") {
      const splitRows = buildSideBySideRows(hunk);
      return splitRows.map((pair, idx) => (
        <tr key={`${hunk.hunkId}-sp-${idx}`}>
          <td
            className={`cto-split-cell ${
              pair.left?.type === "del" ? "cto-diff-row--del" : ""
            }`}
          >
            {pair.left && (
              <div style={{ display: "flex" }}>
                <button
                  type="button"
                  className="cto-line-btn"
                  aria-label={ui("Comment on old line {0}", pair.left.oldLine ?? idx + 1)}
                  onClick={(e) =>
                    handleLineClick(pair.left?.oldLine ?? idx + 1, "old", e.shiftKey)
                  }
                >
                  {pair.left.oldLine ?? ""}
                </button>
                <span className="cto-code-cell">
                  {pair.left.type === "del" ? "- " : "  "}
                  {pair.left.line}
                </span>
              </div>
            )}
          </td>
          <td
            className={`cto-split-cell ${
              pair.right?.type === "add" ? "cto-diff-row--add" : ""
            }`}
          >
            {pair.right && (
              <div style={{ display: "flex" }}>
                <button
                  type="button"
                  className="cto-line-btn"
                  aria-label={ui("Comment on new line {0}", pair.right.newLine ?? idx + 1)}
                  onClick={(e) =>
                    handleLineClick(pair.right?.newLine ?? idx + 1, "new", e.shiftKey)
                  }
                >
                  {pair.right.newLine ?? ""}
                </button>
                <span className="cto-code-cell">
                  {pair.right.type === "add" ? "+ " : "  "}
                  {pair.right.line}
                </span>
              </div>
            )}
          </td>
        </tr>
      ));
    }

    return hunk.lines.map((entry, idx) => {
      const lineNo = entry.newLine ?? entry.oldLine ?? idx + 1;
      const side: "old" | "new" = entry.type === "del" ? "old" : "new";
      const isSelected =
        selection &&
        selection.side === side &&
        lineNo >= Math.min(selection.startLine, selection.endLine) &&
        lineNo <= Math.max(selection.startLine, selection.endLine);
      const rowTone =
        entry.type === "add"
          ? "cto-diff-row--add"
          : entry.type === "del"
            ? "cto-diff-row--del"
            : "";
      const prefix = entry.type === "add" ? "+" : entry.type === "del" ? "-" : " ";
      return (
        <tr
          key={`${hunk.hunkId}-u-${idx}`}
          className={`${rowTone} ${isSelected ? "cto-diff-row--selected" : ""}`.trim()}
        >
          <td style={{ width: "3.5rem" }}>
            <button
              type="button"
              className="cto-line-btn"
              aria-label={ui("Select line {0} for inline review", lineNo)}
              onClick={(e) => handleLineClick(lineNo, side, e.shiftKey)}
            >
              {lineNo}
            </button>
          </td>
          <td className="cto-code-cell">
            {prefix} {entry.line}
          </td>
        </tr>
      );
    });
  };

  return (
    <div data-testid="cto-diff-review-pane">
      <div className="cto-review-subbar">
        <div className="inline-actions" role="group" aria-label={ui("Diff layout toggle")}>
          <button
            type="button"
            className={`${layout === "unified" ? "primary-button" : "secondary-button"} compact-btn--xs`}
            onClick={() => setLayout("unified")}
          >
            {tr("review.layoutUnified")}
          </button>
          <button
            type="button"
            className={`${layout === "split" ? "primary-button" : "secondary-button"} compact-btn--xs`}
            onClick={() => setLayout("split")}
          >
            {tr("review.layoutSplit")}
          </button>
        </div>
        <button
          type="button"
          className="secondary-button compact-btn--xs"
          onClick={() => setSelection({ startLine: 1, endLine: 1, side: "new" })}
        >
          + {tr("review.addComment")}
        </button>
      </div>

      {selection && (
        <InlineCommentComposer
          filePath={filePath}
          startLine={selection.startLine}
          endLine={selection.endLine}
          side={selection.side}
          defaultSpecialistId={defaultSpecialistId}
          onSave={(draft) => {
            onAddComment(draft);
            setSelection(null);
          }}
          onCancel={() => setSelection(null)}
        />
      )}

      {fileComments.map((cmt) => (
        <div key={cmt.comment_id} className="cto-comment-thread">
          <div className="cto-comment-controls">
            <strong className="mono-id">@{cmt.mention_agent_id}</strong>
            <span className="preview-chip">{cmt.severity}</span>
            <span className="mono-id">
              L{cmt.start_line}
              {cmt.end_line !== cmt.start_line ? `–L${cmt.end_line}` : ""}
            </span>
            {cmt.dom_context?.selector && (
              <code className="preview-chip">{cmt.dom_context.selector}</code>
            )}
            <button
              type="button"
              className="secondary-button compact-btn--xs"
              onClick={() => onRemoveComment(cmt.comment_id)}
              aria-label={ui("Remove comment {0}", cmt.comment_id)}
            >
              ×
            </button>
          </div>
          <p style={{ margin: 0, fontSize: "var(--text-sm)" }}>{cmt.instruction}</p>
        </div>
      ))}

      <div className="cto-review-pane">
        {hunks.length === 0 ? (
          <p className="muted" style={{ padding: "var(--space-4)" }}>
            {tr("review.noDiffChanges")}
          </p>
        ) : (
          hunks.map((hunk) => {
            const decision = hunkDecisions[hunk.hunkId] ?? "keep";
            const isReverted = decision === "revert";
            return (
              <div
                key={hunk.hunkId}
                className={`cto-hunk-card ${isReverted ? "cto-hunk-card--reverted" : ""}`.trim()}
              >
                <div className="cto-hunk-header">
                  <span className="mono-id">
                    @@ -{hunk.oldStart},{hunk.oldLines} +{hunk.newStart},{hunk.newLines} @@
                  </span>
                  <div className="inline-actions">
                    {isReverted && (
                      <span className="tone-text--warning">{tr("review.revertedBadge")}</span>
                    )}
                    <button
                      type="button"
                      className={`${isReverted ? "primary-button" : "secondary-button"} compact-btn--xs`}
                      onClick={() =>
                        onToggleHunkDecision(hunk.hunkId, isReverted ? "keep" : "revert")
                      }
                    >
                      {isReverted ? tr("review.keepHunk") : tr("review.revertHunk")}
                    </button>
                  </div>
                </div>
                <table className="cto-hunk-table">
                  <tbody>{renderHunkRows(hunk)}</tbody>
                </table>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
