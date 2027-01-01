'use client';

import React, { useMemo, useState } from 'react';
import { Prism as SyntaxHighlighter } from 'react-syntax-highlighter';
import { vscDarkPlus } from 'react-syntax-highlighter/dist/esm/styles/prism';
import type { HunkDecision, InlineCommentDraft } from '../../../../lib/diff-hunks';
import { computeLineDiff, type VirtualFileEntry } from '../../../../lib/file-tree';
import { useEpicsReviewI18n } from '../../../../lib/i18n-slices/epics-review';
import { requestedLanguageFromPath } from '../../../../lib/language';
import type { MissionBuildArtifactRecord } from '../../../../lib/types';
import { CtoDiffReviewPane } from './CtoDiffReviewPane';

interface CodeViewerPaneProps {
  artifact: MissionBuildArtifactRecord | null;
  loading: boolean;
  activeFile?: VirtualFileEntry | null;
  originalFileContent?: string | null;
  workspaceDiffText?: string | null;
  enableReviewMode?: boolean;
  defaultSpecialistId?: string;
  hunkDecisions?: Record<string, HunkDecision>;
  onToggleHunkDecision?: (hunkId: string, next: HunkDecision) => void;
  reviewComments?: InlineCommentDraft[];
  onAddReviewComment?: (comment: InlineCommentDraft) => void;
  onRemoveReviewComment?: (commentId: string) => void;
}

const CODE_VIEWER_CUSTOM_STYLE: React.CSSProperties = {
  margin: 0,
  borderRadius: 0,
  fontSize: '0.82em',
  maxHeight: 'calc(100vh - 14rem)',
  overflowY: 'auto',
  background: 'var(--bg)',
};

const CODE_VIEWER_LINE_NUMBER_STYLE: React.CSSProperties = {
  minWidth: '3em',
  paddingRight: '1em',
  color: 'var(--ink-muted)',
  userSelect: 'none',
};

function countLines(text: string): number {
  if (!text) return 0;
  return text.split('\n').length;
}

/**
 * Full-page syntax-highlighted code viewer with per-file selection,
 * Brownfield Diff View toggle, and opt-in interactive CTO PR Diff Review Mode.
 */
export function CodeViewerPane({
  artifact,
  loading,
  activeFile = null,
  originalFileContent = null,
  workspaceDiffText = null,
  enableReviewMode = false,
  defaultSpecialistId = 'AGENT-12-PYTHON',
  hunkDecisions = {},
  onToggleHunkDecision,
  reviewComments = [],
  onAddReviewComment,
  onRemoveReviewComment,
}: CodeViewerPaneProps) {
  const { tr } = useEpicsReviewI18n();
  const [viewMode, setViewMode] = useState<'code' | 'diff' | 'patch' | 'review'>('code');

  const filename = String(
    activeFile?.path ??
      (artifact?.manifest as { filename?: string } | undefined)?.filename ??
      artifact?.artifact_id ??
      'output',
  );

  const codeText = activeFile?.content ?? artifact?.artifact_text ?? '';

  const language = useMemo(() => {
    if (activeFile?.language && activeFile.language !== 'text') {
      return activeFile.language;
    }
    const routingKey = (artifact?.manifest as { language?: string } | undefined)?.language;
    if (routingKey) return routingKey;
    return requestedLanguageFromPath(filename) ?? 'text';
  }, [activeFile, artifact, filename]);

  const lineCount = codeText ? countLines(codeText.trimEnd()) : null;
  const hasDiff = Boolean(
    originalFileContent !== null &&
      codeText &&
      originalFileContent.trim() !== codeText.trim(),
  );
  const hasWorkspaceDiff = Boolean(workspaceDiffText && workspaceDiffText.trim());
  const canReview = Boolean(enableReviewMode && codeText);

  const diffLines = useMemo(() => {
    if (!hasDiff || viewMode !== 'diff' || !originalFileContent) return [];
    return computeLineDiff(originalFileContent, codeText);
  }, [hasDiff, viewMode, originalFileContent, codeText]);

  if (loading) {
    return (
      <div className="code-pane">
        <div className="code-pane-skeleton-bar" />
        <div className="code-pane-skeleton-body">
          {Array.from({ length: 18 }).map((_, i) => (
            <div
              key={i}
              className="skeleton skeleton-text"
              style={{ width: `${55 + ((i * 17) % 40)}%` }}
            />
          ))}
        </div>
      </div>
    );
  }

  if (!artifact && !activeFile) {
    return (
      <div className="code-pane-empty">
        <p className="code-pane-empty-title">No generated-code artifact recorded</p>
        <p className="code-pane-empty-sub">
          This mission does not yet have a stored code artifact or workspace bundle to display.
        </p>
      </div>
    );
  }

  return (
    <div className="code-pane">
      {/* Toolbar */}
      <div className="code-pane-toolbar">
        <div className="code-pane-toolbar-group">
          <span className="mono-id code-pane-filename">{filename}</span>
          {lineCount !== null && (
            <span className="code-pane-lines">{lineCount.toLocaleString()} lines</span>
          )}
        </div>
        <div className="code-pane-toolbar-group--sm">
          {(hasDiff || hasWorkspaceDiff || canReview) && (
            <div className="inline-actions" role="group" aria-label="View mode toggle">
              <button
                type="button"
                className={`${viewMode === 'code' ? 'primary-button' : 'secondary-button'} compact-btn--xs`}
                onClick={() => setViewMode('code')}
              >
                Code
              </button>
              {hasDiff && (
                <button
                  type="button"
                  className={`${viewMode === 'diff' ? 'primary-button' : 'secondary-button'} compact-btn--xs`}
                  onClick={() => setViewMode('diff')}
                >
                  Diff vs Source
                </button>
              )}
              {hasWorkspaceDiff && (
                <button
                  type="button"
                  className={`${viewMode === 'patch' ? 'primary-button' : 'secondary-button'} compact-btn--xs`}
                  onClick={() => setViewMode('patch')}
                >
                  Git Patch
                </button>
              )}
              {canReview && (
                <button
                  type="button"
                  className={`${viewMode === 'review' ? 'primary-button' : 'secondary-button'} compact-btn--xs`}
                  onClick={() => setViewMode('review')}
                >
                  {tr('review.modeButton')}
                </button>
              )}
            </div>
          )}
          <span className="code-pane-lang">{language}</span>
        </div>
      </div>

      {/* Code, Diff, Git Patch, or Opt-In CTO Review Mode */}
      {viewMode === 'review' && canReview ? (
        <CtoDiffReviewPane
          key={filename}
          filePath={filename}
          beforeText={originalFileContent ?? ''}
          afterText={codeText}
          defaultSpecialistId={defaultSpecialistId}
          hunkDecisions={hunkDecisions}
          onToggleHunkDecision={(hunkId, next) => onToggleHunkDecision?.(hunkId, next)}
          comments={reviewComments}
          onAddComment={(c) => onAddReviewComment?.(c)}
          onRemoveComment={(id) => onRemoveReviewComment?.(id)}
        />
      ) : viewMode === 'patch' && hasWorkspaceDiff ? (
        <SyntaxHighlighter
          language="diff"
          style={vscDarkPlus}
          showLineNumbers
          wrapLongLines={false}
          customStyle={CODE_VIEWER_CUSTOM_STYLE}
        >
          {workspaceDiffText ?? ''}
        </SyntaxHighlighter>
      ) : codeText ? (
        viewMode === 'diff' && hasDiff ? (
          <pre className="code-pane-diff">
            {diffLines.map((entry, idx) => {
              const lineClass =
                entry.type === 'add'
                  ? 'code-diff-line code-diff-line--add'
                  : entry.type === 'del'
                    ? 'code-diff-line code-diff-line--del'
                    : 'code-diff-line';
              const prefix = entry.type === 'add' ? '+' : entry.type === 'del' ? '-' : ' ';
              return (
                <div key={idx} className={lineClass}>
                  <span className="code-diff-gutter">
                    {entry.newLine ?? entry.oldLine ?? ''}
                  </span>
                  <span>{prefix} {entry.line}</span>
                </div>
              );
            })}
          </pre>
        ) : (
          <SyntaxHighlighter
            language={language}
            style={vscDarkPlus}
            showLineNumbers
            wrapLongLines={false}
            customStyle={CODE_VIEWER_CUSTOM_STYLE}
            lineNumberStyle={CODE_VIEWER_LINE_NUMBER_STYLE}
          >
            {codeText}
          </SyntaxHighlighter>
        )
      ) : (
        <div className="code-pane-fallback">
          Artifact recorded but text content is not available (stored externally).
        </div>
      )}
    </div>
  );
}
