'use client';

import React from 'react';
import Link from 'next/link';

import {
  buildRequirementReceipts,
  type GateTone,
  type ReceiptStatus,
} from '../../../../lib/requirement-receipts';
import type { MissionChainTrace, MissionRecord } from '../../../../lib/types';

interface RequirementReceiptsPaneProps {
  missionId: string;
  mission: MissionRecord | null;
  chainTrace: MissionChainTrace | null;
  loading?: boolean;
}

const TONE_COLOR: Record<GateTone, string> = {
  healthy: '#22c55e',
  warning: '#eab308',
  critical: '#ef4444',
  neutral: 'var(--color-text-muted)',
};

const STATUS_BADGE: Record<ReceiptStatus, { label: string; color: string }> = {
  verified: { label: 'Verified', color: '#22c55e' },
  failed: { label: 'Failed', color: '#ef4444' },
  blocked: { label: 'Blocked', color: '#eab308' },
  unverified: { label: 'Unverified', color: 'var(--color-text-muted)' },
};

export function RequirementReceiptsPane({
  missionId,
  mission,
  chainTrace,
  loading = false,
}: RequirementReceiptsPaneProps) {
  const receipts = buildRequirementReceipts(mission, chainTrace);

  if (loading && !mission && !chainTrace) {
    return (
      <section
        aria-label="Requirement receipts"
        data-testid="requirement-receipts-pane"
        style={{
          background: 'var(--color-surface)',
          border: '1px solid var(--color-border)',
          borderRadius: 'var(--radius-md)',
          overflow: 'hidden',
        }}
      >
        <div
          style={{
            padding: '0.5rem 0.75rem',
            borderBottom: '1px solid var(--color-border)',
            background: 'var(--color-surface-offset)',
            fontSize: 'var(--text-xs)',
            fontWeight: 600,
            textTransform: 'uppercase',
            letterSpacing: '0.05em',
            color: 'var(--color-text-muted)',
          }}
        >
          Requirement Receipts
        </div>
        <p style={{ padding: '0.75rem', margin: 0, fontSize: '0.8rem', color: 'var(--color-text-muted)' }}>
          Loading requirement receipts...
        </p>
      </section>
    );
  }

  return (
    <section
      aria-label="Requirement receipts"
      data-testid="requirement-receipts-pane"
      style={{
        background: 'var(--color-surface)',
        border: '1px solid var(--color-border)',
        borderRadius: 'var(--radius-md)',
        overflow: 'hidden',
      }}
    >
      <div
        style={{
          padding: '0.5rem 0.75rem',
          borderBottom: '1px solid var(--color-border)',
          background: 'var(--color-surface-offset)',
          fontSize: 'var(--text-xs)',
          fontWeight: 600,
          textTransform: 'uppercase',
          letterSpacing: '0.05em',
          color: 'var(--color-text-muted)',
        }}
      >
        Requirement Receipts
      </div>
      <div style={{ padding: '0.75rem', display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem', fontSize: '0.75rem' }}>
          <span
            style={{
              border: '1px solid var(--color-border)',
              borderRadius: '999px',
              padding: '0.15rem 0.5rem',
              color: TONE_COLOR[receipts.gates.runtimeQc.tone],
            }}
          >
            QC: {receipts.gates.runtimeQc.label}
          </span>
          <span
            style={{
              border: '1px solid var(--color-border)',
              borderRadius: '999px',
              padding: '0.15rem 0.5rem',
              color: TONE_COLOR[receipts.gates.preservation.tone],
            }}
          >
            Baseline: {receipts.gates.preservation.label}
          </span>
          <span
            style={{
              border: '1px solid var(--color-border)',
              borderRadius: '999px',
              padding: '0.15rem 0.5rem',
              color: TONE_COLOR[receipts.gates.behavioural.tone],
            }}
          >
            Behaviour: {receipts.gates.behavioural.label}
          </span>
        </div>

        {receipts.items.length === 0 ? (
          <p style={{ margin: 0, fontSize: '0.8rem', color: 'var(--color-text-muted)' }}>
            No formal SOW requirements attached to this mission.
          </p>
        ) : (
          <ul
            style={{
              listStyle: 'none',
              margin: 0,
              padding: 0,
              display: 'flex',
              flexDirection: 'column',
              gap: '0.45rem',
            }}
          >
            {receipts.items.map((item) => {
              const badge = STATUS_BADGE[item.status];
              return (
                <li
                  key={item.id}
                  style={{
                    border: '1px solid var(--color-border)',
                    borderRadius: 'var(--radius-sm)',
                    padding: '0.45rem 0.55rem',
                    fontSize: '0.78rem',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '0.2rem',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', gap: '0.4rem' }}>
                    <span style={{ fontWeight: 500 }}>{item.text}</span>
                    <span
                      style={{
                        fontSize: '0.72rem',
                        fontWeight: 600,
                        color: badge.color,
                        whiteSpace: 'nowrap',
                      }}
                    >
                      {badge.label}
                    </span>
                  </div>
                  <span style={{ fontSize: '0.72rem', color: 'var(--color-text-muted)' }}>
                    {item.evidence}
                  </span>
                </li>
              );
            })}
          </ul>
        )}

        <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap', paddingTop: '0.2rem' }}>
          {receipts.blocked ? (
            <Link
              href={`/chat?resolveBlockedMissionId=${encodeURIComponent(missionId)}`}
              className="secondary-button shell-link-button"
              style={{ fontSize: '0.78rem', padding: '0.3rem 0.6rem' }}
            >
              Resolve Blocker in PM Chat
            </Link>
          ) : (
            <Link
              href="/chat"
              className="secondary-button shell-link-button"
              style={{ fontSize: '0.78rem', padding: '0.3rem 0.6rem' }}
            >
              Request Follow-Up Change
            </Link>
          )}
        </div>
      </div>
    </section>
  );
}
