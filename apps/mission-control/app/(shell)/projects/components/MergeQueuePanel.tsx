"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";

import { Panel } from "../../../components/panel";
import { EmptyState, StatusBadge, SystemMessage } from "../../../components/status";
import { formatDateTime } from "../../../lib/format";
import { useSprintTranslation } from "../../../lib/i18n-slices/sprints";

export type MergeQueueRecord = {
  queue_id: string;
  project_id: string;
  mission_id: string;
  source_branch: string;
  source_commit: string;
  target_branch: string;
  rebased_commit?: string | null;
  status: string;
  position: number;
  conflict_files?: string[];
  gate_report?: Record<string, unknown>;
  enqueued_at?: string;
};

interface MergeQueuePanelProps {
  projectId: string | null;
}

function queueStatusTone(
  status: string,
): "healthy" | "warning" | "critical" | "info" {
  if (status === "merged") return "healthy";
  if (status === "conflict_escalated" || status === "gate_failed") {
    return "critical";
  }
  if (status === "rebasing" || status === "verifying") return "warning";
  return "info";
}

export function MergeQueuePanel({ projectId }: MergeQueuePanelProps) {
  const { ts } = useSprintTranslation();
  const [items, setItems] = useState<MergeQueueRecord[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [infoMsg, setInfoMsg] = useState<string | null>(null);

  const loadQueue = useCallback(async (pid: string) => {
    try {
      const resp = await fetch(
        `/api/gateway/v1/projects/${encodeURIComponent(pid)}/merge-queue`,
      );
      if (!resp.ok) {
        setItems([]);
        return;
      }
      const data = (await resp.json()) as MergeQueueRecord[];
      setItems(Array.isArray(data) ? data : []);
    } catch {
      setItems([]);
    }
  }, []);

  useEffect(() => {
    setError(null);
    setInfoMsg(null);
    if (!projectId) {
      setItems([]);
      return;
    }
    void loadQueue(projectId);
  }, [projectId, loadQueue]);

  if (!projectId) {
    return (
      <Panel title={ts("mq.title")} className="projects-full-span">
        <EmptyState title="Select a project to inspect its Merge Queue" compact>
          {ts("mq.empty")}
        </EmptyState>
      </Panel>
    );
  }

  async function handleProcessNext() {
    if (!projectId) return;
    setBusy(true);
    setError(null);
    setInfoMsg(null);
    try {
      const resp = await fetch(
        `/api/gateway/v1/projects/${encodeURIComponent(projectId)}/merge-queue/process-next`,
        { method: "POST" },
      );
      const data = (await resp.json().catch(() => ({}))) as Record<string, unknown>;
      if (!resp.ok) {
        throw new Error(
          typeof data.detail === "string" ? data.detail : `HTTP ${resp.status}`,
        );
      }
      await loadQueue(projectId);
      setInfoMsg(
        `AGENT-07-VC result: ${String(data.status ?? data.reason ?? "processed")}`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Merge Queue step failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleResolveConflict(queueId: string) {
    if (!projectId) return;
    setBusy(true);
    setError(null);
    setInfoMsg(null);
    try {
      const resp = await fetch(
        `/api/gateway/v1/projects/${encodeURIComponent(projectId)}/merge-queue/${encodeURIComponent(queueId)}/resolve-conflict`,
        { method: "POST" },
      );
      const data = (await resp.json().catch(() => ({}))) as Record<string, unknown>;
      if (!resp.ok) {
        throw new Error(
          typeof data.detail === "string" ? data.detail : `HTTP ${resp.status}`,
        );
      }
      await loadQueue(projectId);
      setInfoMsg(
        `Spawned repair mission: ${String(data.repair_mission_id ?? "")}`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Conflict escalation failed.");
    } finally {
      setBusy(false);
    }
  }

  const hasQueued = items.some((i) => i.status === "queued");

  return (
    <Panel title={`${ts("mq.title")}: ${projectId}`} className="projects-full-span">
      <div className="sprint-toolbar">
        <button
          type="button"
          className="primary-button"
          disabled={busy || !hasQueued}
          onClick={() => void handleProcessNext()}
        >
          {ts("mq.processNext")}
        </button>
        <button
          type="button"
          className="secondary-button"
          disabled={busy}
          onClick={() => void loadQueue(projectId)}
        >
          {ts("sprint.refreshButton")}
        </button>
      </div>

      {infoMsg && (
        <SystemMessage tone="info" title="Merge Queue update">
          {infoMsg}
        </SystemMessage>
      )}
      {error && (
        <SystemMessage tone="critical" title="Merge Queue error">
          {error}
        </SystemMessage>
      )}

      {items.length === 0 ? (
        <EmptyState title={ts("mq.empty")} compact>
          Approved CTO Review tickets appear here for serialized rebase and preservation-gate checks.
        </EmptyState>
      ) : (
        /* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- Scrollable region must be keyboard-focusable (WCAG 2.1.1). */
        <div className="table-wrap" role="region" tabIndex={0} aria-label="Merge queue items table">
          <table className="data-table">
            <caption className="sr-only">
              Project merge queue entries with mission, source/target branches, rebase commit, and gate verdict.
            </caption>
            <thead>
              <tr>
                <th scope="col">#</th>
                <th scope="col">Mission</th>
                <th scope="col">Source → Target</th>
                <th scope="col">Status</th>
                <th scope="col">Commit</th>
                <th scope="col">Enqueued</th>
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {items.map((entry) => (
                <tr key={entry.queue_id}>
                  <td>{entry.position}</td>
                  <td>
                    <Link href={`/missions/output?id=${encodeURIComponent(entry.mission_id)}`}>
                      {entry.mission_id}
                    </Link>
                  </td>
                  <td>
                    {entry.source_branch} → {entry.target_branch}
                    {entry.conflict_files && entry.conflict_files.length > 0 && (
                      <div className="sprint-blocker-banner">
                        Conflicts: {entry.conflict_files.join(", ")}
                      </div>
                    )}
                  </td>
                  <td>
                    <StatusBadge tone={queueStatusTone(entry.status)}>
                      {entry.status}
                    </StatusBadge>
                  </td>
                  <td>
                    {(entry.rebased_commit || entry.source_commit || "").slice(0, 12)}
                  </td>
                  <td>
                    {entry.enqueued_at ? formatDateTime(entry.enqueued_at) : "—"}
                  </td>
                  <td>
                    {(entry.status === "conflict_escalated" ||
                      entry.status === "gate_failed") && (
                      <button
                        type="button"
                        className="secondary-button"
                        disabled={busy}
                        onClick={() => void handleResolveConflict(entry.queue_id)}
                      >
                        {ts("mq.resolveConflict")}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}
