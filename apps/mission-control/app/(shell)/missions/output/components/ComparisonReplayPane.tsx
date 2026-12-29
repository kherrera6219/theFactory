"use client";

import React from "react";
import { StatusBadge } from "../../../../components/status";
import type { MissionRecord } from "../../../../lib/types";
import {
  summarizeWorkflowReplay,
  type BeforeAfterComparison,
  type WorkflowReplaySummary,
} from "../../../../lib/prototype-workflow";

interface ComparisonReplayPaneProps {
  mission: MissionRecord | null;
}

export function ComparisonReplayPane({ mission }: ComparisonReplayPaneProps) {
  const metadata = (mission?.metadata ?? {}) as Record<string, unknown>;
  const comparisons = Array.isArray(metadata.prototype_comparisons)
    ? (metadata.prototype_comparisons as BeforeAfterComparison[])
    : [];
  const replay = (metadata.workflow_replay as (WorkflowReplaySummary & {
    replayed_at?: string;
    remap_issues?: Array<{ step_index?: number; kind?: string }>;
  }) | undefined) ?? null;

  if (comparisons.length === 0 && !replay) {
    return null;
  }

  const replaySummary = summarizeWorkflowReplay(replay);
  const remapIssues = Array.isArray(replay?.remap_issues) ? replay.remap_issues : [];

  return (
    <section
      className="panel"
      aria-label="Visual Comparison and Workflow Replay"
      style={{ padding: "var(--space-4)", borderRadius: "var(--radius-md)" }}
    >
      <h2 style={{ fontSize: "1rem", margin: "0 0 0.75rem" }}>Comparison &amp; Workflow Replay</h2>

      {replay && (
        <div style={{ marginBottom: comparisons.length > 0 ? "0.75rem" : 0 }}>
          <StatusBadge tone={replaySummary.tone}>{replaySummary.label}</StatusBadge>
          <p className="muted" style={{ fontSize: "0.82rem", margin: "0.35rem 0 0" }}>
            {replaySummary.integrationNote}
          </p>
          {replay.fixture_identity && (
            <p className="muted" style={{ fontSize: "0.8rem", margin: "0.2rem 0 0" }}>
              Fixture: <code>{replay.fixture_identity}</code>
            </p>
          )}
          {remapIssues.length > 0 && (
            <p className="tone-text--warning" style={{ fontSize: "0.78rem", margin: "0.25rem 0 0" }}>
              Selector drift detected on {remapIssues.length} control(s); operator confirmation required.
            </p>
          )}
        </div>
      )}

      {comparisons.length > 0 && (
        <ul style={{ listStyle: "none", padding: 0, margin: 0, display: "grid", gap: "0.5rem" }}>
          {comparisons.map((cmp, index) => (
            <li
              key={`${cmp.viewport}-${index}`}
              style={{
                border: "1px solid var(--border)",
                borderRadius: "var(--radius-sm)",
                padding: "0.5rem",
                fontSize: "0.85rem",
              }}
            >
              <div><strong>Viewport:</strong> {cmp.viewport}</div>
              <div className="muted">{cmp.before_label} → {cmp.after_label}</div>
              <div style={{ display: "flex", gap: "0.4rem", marginTop: "0.35rem", flexWrap: "wrap" }}>
                <StatusBadge tone={cmp.visual_signoff === "approved" ? "healthy" : cmp.visual_signoff === "rejected" ? "critical" : "info"}>
                  Visual: {cmp.visual_signoff}
                </StatusBadge>
                <StatusBadge tone={cmp.behavior_status === "passed" ? "healthy" : cmp.behavior_status === "failed" ? "critical" : "warning"}>
                  Behavior: {cmp.behavior_status}
                </StatusBadge>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
