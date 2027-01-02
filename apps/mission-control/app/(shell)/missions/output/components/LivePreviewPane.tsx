'use client';

import React, { useEffect, useRef, useState } from 'react';

import { useLocale } from '../../../../components/locale-provider';
import type { MissionPreviewSession } from '../../../../lib/api-client';
import type { InlineCommentDraft } from '../../../../lib/diff-hunks';
import type { VirtualFileEntry } from '../../../../lib/file-tree';
import { useEpicsReviewI18n } from '../../../../lib/i18n-slices/epics-review';
import { extractGapAndSweepSummary } from '../../../../lib/requirement-receipts';
import type { MissionRecord } from '../../../../lib/types';
import { usePreviewInspectorBridge } from '../hooks/usePreviewInspectorBridge';
import { PreviewElementDirectorDrawer } from './PreviewElementDirectorDrawer';
import { PreviewWorkflowRecorderBar } from './PreviewWorkflowRecorderBar';

type PreviewConsoleEntry = {
  level: 'error' | 'warn';
  message: string;
  timestamp: number;
};

interface LivePreviewPaneProps {
  missionId: string;
  mission: MissionRecord | null;
  session: MissionPreviewSession;
  onStop: () => void;
  onOpenFolder?: () => void;
  onOpenVsCode?: () => void;
  virtualFiles?: VirtualFileEntry[];
  defaultFilePath?: string;
  applyingRevision?: boolean;
  onQueueElementComment?: (comment: InlineCommentDraft) => void;
  onApplyElementCommentNow?: (comment: InlineCommentDraft) => void;
  onWorkflowReplayCompleted?: () => void;
  /** Review items already staged; applying a fix now sends them too, since it changes the revision. */
  stagedReviewCount?: number;
}

export function LivePreviewPane({
  missionId,
  mission,
  session,
  onStop,
  onOpenFolder,
  onOpenVsCode,
  virtualFiles = [],
  defaultFilePath = 'index.html',
  applyingRevision = false,
  onQueueElementComment,
  onApplyElementCommentNow,
  onWorkflowReplayCompleted,
  stagedReviewCount = 0,
}: LivePreviewPaneProps) {
  const { t } = useLocale();
  const { tr } = useEpicsReviewI18n();
  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [consoleEntries, setConsoleEntries] = useState<PreviewConsoleEntry[]>([]);
  const [showConsole, setShowConsole] = useState(false);
  const [showRecorder, setShowRecorder] = useState(false);

  const inspector = usePreviewInspectorBridge({
    iframeRef,
    entryUrl: session.entryUrl,
    sessionId: `${session.sessionId}-${reloadKey}`,
  });

  useEffect(() => {
    setConsoleEntries([]);
  }, [session.sessionId, reloadKey]);

  useEffect(() => {
    function handleMessage(event: MessageEvent) {
      if (!iframeRef.current?.contentWindow || event.source !== iframeRef.current.contentWindow) {
        return;
      }
      // Sandboxed iframe without allow-same-origin MUST have opaque "null" origin ("" in jsdom).
      if (event.origin !== 'null' && event.origin !== '') {
        return;
      }
      const data = event.data as {
        source?: unknown;
        level?: unknown;
        message?: unknown;
        timestamp?: unknown;
      } | null;
      if (!data || data.source !== 'thefactory-preview') return;
      const level = data.level === 'warn' ? 'warn' : 'error';
      const message = typeof data.message === 'string' ? data.message.slice(0, 400) : 'Runtime error';
      const timestamp = typeof data.timestamp === 'number' ? data.timestamp : Date.now();
      setConsoleEntries((prev) => [...prev.slice(-49), { level, message, timestamp }]);
      if (level === 'error') {
        setShowConsole(true);
      }
    }
    window.addEventListener('message', handleMessage);
    return () => window.removeEventListener('message', handleMessage);
  }, []);

  const errorCount = consoleEntries.filter((e) => e.level === 'error').length;
  const gapSweep = extractGapAndSweepSummary(mission);
  const projectId = String(
    mission?.project_id ??
      (mission?.metadata as Record<string, unknown> | undefined)?.project_id ??
      missionId,
  );

  return (
    <section
      aria-label="Live app preview"
      data-testid="live-preview-pane"
      className="preview-pane"
    >
      <div className="preview-pane-toolbar">
        <div className="preview-pane-meta">
          <strong className="preview-pane-title">{t('output.livePreviewTitle')}</strong>
          {session.entryFile && (
            <code className="mono-id preview-pane-entry">
              {session.hasDistBuild ? `dist/${session.entryFile}` : session.entryFile}
            </code>
          )}
          {session.mode === 'web' && (
            <button
              type="button"
              onClick={() => setShowConsole((v) => !v)}
              className={
                errorCount > 0
                  ? 'preview-console-toggle preview-console-toggle--err'
                  : 'preview-console-toggle preview-console-toggle--ok'
              }
            >
              {errorCount > 0 ? `${errorCount} runtime error(s)` : '0 runtime errors'}
            </button>
          )}
        </div>
        <div className="preview-pane-actions">
          {session.mode === 'web' && (
            <>
              <button
                type="button"
                className={`${inspector.mode === 'pick' ? 'primary-button' : 'secondary-button'} compact-btn`}
                onClick={() =>
                  inspector.selectMode(inspector.mode === 'pick' ? 'off' : 'pick')
                }
              >
                {inspector.mode === 'pick'
                  ? tr('preview.pickingElement')
                  : tr('preview.pickElement')}
              </button>
              <button
                type="button"
                className={`${showRecorder ? 'primary-button' : 'secondary-button'} compact-btn`}
                onClick={() => {
                  const next = !showRecorder;
                  setShowRecorder(next);
                  if (!next && (inspector.mode === 'record' || inspector.mode === 'assert')) {
                    inspector.selectMode('off');
                  }
                }}
              >
                {tr('preview.recordWorkflow')}
              </button>
              {inspector.bridgeActivated && (
                <button
                  type="button"
                  className="secondary-button compact-btn"
                  onClick={() => {
                    setShowRecorder(false);
                    inspector.exitInspector();
                  }}
                >
                  {tr('preview.stopInspector')}
                </button>
              )}
              <button
                type="button"
                className="secondary-button compact-btn"
                onClick={() => setReloadKey((k) => k + 1)}
              >
                {t('output.reload')}
              </button>
            </>
          )}
          {onOpenFolder && (
            <button
              type="button"
              className="secondary-button compact-btn"
              onClick={onOpenFolder}
            >
              {t('output.openFolder')}
            </button>
          )}
          {onOpenVsCode && (
            <button
              type="button"
              className="secondary-button compact-btn"
              onClick={onOpenVsCode}
            >
              {t('output.openVsCode')}
            </button>
          )}
          <button
            type="button"
            className="secondary-button compact-btn"
            onClick={onStop}
          >
            {t('output.stopPreview')}
          </button>
        </div>
      </div>

      {session.mode === 'web' && session.needsBuildHint && (
        <div className="preview-build-hint">
          This folder contains unbuilt TypeScript/Vite source files (no <code>dist/index.html</code> yet). Open the folder in your IDE to run <code>npm install &amp;&amp; npm run dev</code> if the raw preview cannot load modules directly.
        </div>
      )}

      {session.mode === 'web' && inspector.effectiveEntryUrl ? (
        <iframe
          ref={iframeRef}
          key={`${session.sessionId}-${reloadKey}-${inspector.bridgeActivated ? 'insp' : 'base'}`}
          src={inspector.effectiveEntryUrl}
          title={`Live preview of ${missionId}`}
          sandbox="allow-scripts allow-forms allow-pointer-lock allow-modals"
          className="preview-iframe"
        />
      ) : (
        <div className="preview-nonui">
          <p className="receipts-empty">
            This mission produced a non-browser project (no HTML entrypoint found). Inspect its entrypoint sweep result below or open the output folder in your IDE to run it locally.
          </p>
          {gapSweep?.sweepMode === 'non_ui' && (
            <div className="preview-nonui-card">
              <strong>Entrypoint Sweep:</strong> {gapSweep.sweepVerdict ?? 'NOT RUN'}
              {gapSweep.entrypoint ? (
                <>
                  {' '}
                  · <code>{gapSweep.entrypoint}</code>
                </>
              ) : null}
              {gapSweep.entrypointExitCode !== null ? ` · exit ${gapSweep.entrypointExitCode}` : ''}
              {gapSweep.findings.length > 0 && (
                <ul className="preview-nonui-errors">
                  {gapSweep.findings.map((line, i) => (
                    <li key={`nonui-err-${i}`}>{line}</li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      )}

      {session.mode === 'web' && inspector.pickedElement && (
        <PreviewElementDirectorDrawer
          pickedElement={inspector.pickedElement}
          virtualFiles={virtualFiles}
          defaultFilePath={defaultFilePath}
          applying={applyingRevision}
          stagedReviewCount={stagedReviewCount}
          onQueueComment={(comment) => onQueueElementComment?.(comment)}
          onApplyImmediate={(comment) => {
            onApplyElementCommentNow?.(comment);
            inspector.clearPickedElement();
          }}
          onClose={inspector.clearPickedElement}
        />
      )}

      {session.mode === 'web' && showRecorder && (
        <PreviewWorkflowRecorderBar
          missionId={missionId}
          projectId={projectId}
          mode={inspector.mode}
          steps={inspector.recordedSteps}
          onSelectMode={inspector.selectMode}
          onClearSteps={inspector.clearRecordedSteps}
          onReplayCompleted={onWorkflowReplayCompleted}
        />
      )}

      {session.mode === 'web' && showConsole && (
        <div data-testid="live-preview-console" className="preview-console">
          {consoleEntries.length === 0 ? (
            <div className="preview-console-ok">
              No console errors or warnings reported by the preview iframe.
            </div>
          ) : (
            consoleEntries.map((entry, idx) => (
              <div
                key={`prev-log-${idx}`}
                className={
                  entry.level === 'error'
                    ? 'preview-console-entry preview-console-entry--error'
                    : 'preview-console-entry preview-console-entry--warn'
                }
              >
                [{entry.level.toUpperCase()}] {entry.message}
              </div>
            ))
          )}
        </div>
      )}
    </section>
  );
}
