'use client';

import React, { useEffect, useRef, useState } from 'react';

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
}

export function LivePreviewPane({
  missionId,
  mission,
  session,
  onStop,
  onOpenFolder,
}: LivePreviewPaneProps) {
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
      style={{
        marginBottom: 'var(--space-4)',
        background: 'var(--bg-surface)',
        border: '1px solid var(--border)',
        borderRadius: 'var(--radius-md)',
        overflow: 'hidden',
      }}
    >
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '0.75rem',
          flexWrap: 'wrap',
          padding: '0.55rem 0.85rem',
          background: 'var(--bg-elevated)',
          borderBottom: '1px solid var(--border)',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
          <strong style={{ fontSize: '0.85rem' }}>Live App Preview</strong>
          {session.entryFile && (
            <code
              className="mono-id"
              style={{
                fontSize: '0.74rem',
                padding: '0.1rem 0.45rem',
                borderRadius: '999px',
                border: '1px solid var(--border)',
                color: 'var(--ink-muted)',
              }}
            >
              {session.hasDistBuild ? `dist/${session.entryFile}` : session.entryFile}
            </code>
          )}
          {session.mode === 'web' && (
            <button
              type="button"
              onClick={() => setShowConsole((v) => !v)}
              style={{
                fontSize: '0.72rem',
                fontWeight: 600,
                padding: '0.12rem 0.5rem',
                borderRadius: '999px',
                border: '1px solid var(--border)',
                background: 'transparent',
                color: errorCount > 0 ? '#ef4444' : '#22c55e',
                cursor: 'pointer',
              }}
            >
              {errorCount > 0 ? `${errorCount} runtime error(s)` : '0 runtime errors'}
            </button>
          )}
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
          {session.mode === 'web' && (
            <button
              type="button"
              className="secondary-button"
              style={{ marginTop: 0, padding: '0.3rem 0.65rem', fontSize: '0.78rem' }}
              onClick={() => setReloadKey((k) => k + 1)}
            >
              Reload
            </button>
          )}
          {onOpenFolder && (
            <button
              type="button"
              className="secondary-button"
              style={{ marginTop: 0, padding: '0.3rem 0.65rem', fontSize: '0.78rem' }}
              onClick={onOpenFolder}
            >
              Open Folder
            </button>
          )}
          <button
            type="button"
            className="secondary-button"
            style={{ marginTop: 0, padding: '0.3rem 0.65rem', fontSize: '0.78rem' }}
            onClick={onStop}
          >
            Stop Preview
          </button>
        </div>
      </div>

      {session.mode === 'web' && session.needsBuildHint && (
        <div
          style={{
            padding: '0.5rem 0.85rem',
            fontSize: '0.78rem',
            color: '#eab308',
            background: 'rgba(234, 179, 8, 0.08)',
            borderBottom: '1px solid var(--border)',
          }}
        >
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
          style={{
            display: 'block',
            width: '100%',
            height: '540px',
            border: 0,
            background: '#0b0f19',
          }}
        />
      ) : (
        <div style={{ padding: '1rem', fontSize: '0.84rem', display: 'grid', gap: '0.45rem' }}>
          <p style={{ margin: 0, color: 'var(--ink-muted)' }}>
            This mission produced a non-browser project (no HTML entrypoint found). Inspect its entrypoint sweep result below or open the output folder in your IDE to run it locally.
          </p>
          {gapSweep?.sweepMode === 'non_ui' && (
            <div
              style={{
                padding: '0.6rem 0.75rem',
                borderRadius: 'var(--radius-sm)',
                border: '1px solid var(--border)',
                background: 'var(--bg-elevated)',
                fontSize: '0.78rem',
              }}
            >
              <strong>Entrypoint Sweep:</strong> {gapSweep.sweepVerdict ?? 'NOT RUN'}
              {gapSweep.entrypoint ? (
                <>
                  {' '}
                  · <code>{gapSweep.entrypoint}</code>
                </>
              ) : null}
              {gapSweep.entrypointExitCode !== null ? ` · exit ${gapSweep.entrypointExitCode}` : ''}
              {gapSweep.findings.length > 0 && (
                <ul style={{ margin: '0.35rem 0 0', paddingLeft: '1.1rem', color: '#f87171' }}>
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
        <div
          data-testid="live-preview-console"
          style={{
            maxHeight: '180px',
            overflowY: 'auto',
            padding: '0.55rem 0.85rem',
            borderTop: '1px solid var(--border)',
            background: '#090c14',
            fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
            fontSize: '0.74rem',
          }}
        >
          {consoleEntries.length === 0 ? (
            <div style={{ color: '#22c55e' }}>No console errors or warnings reported by the preview iframe.</div>
          ) : (
            consoleEntries.map((entry, idx) => (
              <div
                key={`prev-log-${idx}`}
                style={{
                  color: entry.level === 'error' ? '#f87171' : '#fbbf24',
                  padding: '0.12rem 0',
                  borderBottom: '1px solid rgba(148, 163, 184, 0.12)',
                  wordBreak: 'break-word',
                }}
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
