'use client';

import React, { useEffect, useRef, useState } from 'react';

import { useLocale } from '../../../../components/locale-provider';
import type { MissionPreviewSession } from '../../../../lib/api-client';
import { extractGapAndSweepSummary } from '../../../../lib/requirement-receipts';
import type { MissionRecord } from '../../../../lib/types';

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
}

export function LivePreviewPane({
  missionId,
  mission,
  session,
  onStop,
  onOpenFolder,
  onOpenVsCode,
}: LivePreviewPaneProps) {
  const { t } = useLocale();
  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [consoleEntries, setConsoleEntries] = useState<PreviewConsoleEntry[]>([]);
  const [showConsole, setShowConsole] = useState(false);

  useEffect(() => {
    setConsoleEntries([]);
  }, [session.sessionId, reloadKey]);

  useEffect(() => {
    function handleMessage(event: MessageEvent) {
      if (!iframeRef.current?.contentWindow || event.source !== iframeRef.current.contentWindow) {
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
            <button
              type="button"
              className="secondary-button compact-btn"
              onClick={() => setReloadKey((k) => k + 1)}
            >
              {t('output.reload')}
            </button>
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

      {session.mode === 'web' && session.entryUrl ? (
        <iframe
          ref={iframeRef}
          key={`${session.sessionId}-${reloadKey}`}
          src={session.entryUrl}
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
