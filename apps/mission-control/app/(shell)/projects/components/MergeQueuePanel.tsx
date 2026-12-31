"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";

import { Panel } from "../../../components/panel";
import { EmptyState, StatusBadge, SystemMessage } from "../../../components/status";
import { isFeatureDisabled } from "../../../lib/feature-disabled";
import { formatDateTime } from "../../../lib/format";
import { useSprintTranslation } from "../../../lib/i18n-slices/sprints";
import { useCompanyUi, type UiText } from "../../../lib/i18n-slices/company-ui";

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

type QueueNotice = { tone: "success" | "critical" | "info"; text: string };

const RESULT_NOTICES: Record<string, QueueNotice> = {
  merged: { tone: "success", text: "Merged." },
  conflict_escalated: {
    tone: "critical",
    text: "Not merged: the change conflicts with the target branch.",
  },
  gate_failed: { tone: "critical", text: "Not merged: a check failed." },
  cancelled: { tone: "info", text: "This item was cancelled." },
  queue_empty: { tone: "info", text: "Nothing is waiting to merge." },
  merge_queue_lease_busy: { tone: "info", text: "Another merge is already running." },
  merge_queue_lease_lost: {
    tone: "critical",
    text: "The merge was interrupted. Refresh the list before trying again.",
  },
};

function describeResult(data: Record<string, unknown>, ui: UiText): QueueNotice {
  const code = String(data.status ?? data.reason ?? "");
  const known = RESULT_NOTICES[code];
  return known
    ? { ...known, text: ui(known.text) }
    : { tone: "info", text: ui("Finished with status: {0}", code || "unknown") };
}

function failureReason(entry: MergeQueueRecord): string | null {
  if (entry.status !== "gate_failed" && entry.status !== "conflict_escalated") return null;
  const reason = entry.gate_report?.detail;
  return typeof reason === "string" && reason ? reason : null;
}

function isAbortError(err: unknown): boolean {
  return err instanceof Error && err.name === "AbortError";
}

async function parseResponseError(resp: Response): Promise<string> {
  try {
    const data = (await resp.json()) as Record<string, unknown>;
    if (typeof data.detail === "string" && data.detail.trim()) {
      return data.detail.trim();
    }
    if (data.detail && typeof data.detail === "object") {
      const nested = data.detail as Record<string, unknown>;
      if (typeof nested.user_message === "string" && nested.user_message.trim()) {
        return nested.user_message.trim();
      }
      if (typeof nested.message === "string" && nested.message.trim()) {
        return nested.message.trim();
      }
    }
    if (typeof data.title === "string" && data.title.trim()) {
      return data.title.trim();
    }
  } catch {
    // Non-JSON error body
  }
  return `HTTP ${resp.status}`;
}

export function MergeQueuePanel({ projectId }: MergeQueuePanelProps) {
  const ui = useCompanyUi();
  const { ts } = useSprintTranslation();
  const [items, setItems] = useState<MergeQueueRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [featureDisabled, setFeatureDisabled] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<QueueNotice | null>(null);

  const loadQueue = useCallback(async (pid: string, signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    setFeatureDisabled(false);
    try {
      const resp = await fetch(
        `/api/gateway/v1/projects/${encodeURIComponent(pid)}/merge-queue`,
        signal ? { signal } : undefined,
      );
      if (signal?.aborted) return;
      if (!resp.ok) {
        const detail = await parseResponseError(resp);
        if (signal?.aborted) return;
        setItems([]);
        if (isFeatureDisabled(resp.status, detail)) {
          setFeatureDisabled(true);
        }
        setError(detail);
        return;
      }
      const data = (await resp.json()) as MergeQueueRecord[];
      if (signal?.aborted) return;
      setItems(Array.isArray(data) ? data : []);
    } catch (err) {
      if (isAbortError(err) || signal?.aborted) return;
      setItems([]);
      setError(
        err instanceof Error ? err.message : ui("Unable to load Merge Queue."),
      );
    } finally {
      if (!signal?.aborted) {
        setLoading(false);
      }
    }
  }, [ui]);

  useEffect(() => {
    setError(null);
    setNotice(null);
    setFeatureDisabled(false);
    if (!projectId) {
      setItems([]);
      setLoading(false);
      return;
    }
    const controller = new AbortController();
    void loadQueue(projectId, controller.signal);
    return () => {
      controller.abort();
    };
  }, [projectId, loadQueue]);

  if (!projectId) {
    return (
      <Panel title={ts("mq.title")} className="projects-full-span">
        <EmptyState title={ui("Select a project to inspect its Merge Queue")} compact>
          {ts("mq.empty")}
        </EmptyState>
      </Panel>
    );
  }

  async function handleProcessNext() {
    if (!projectId || featureDisabled) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const resp = await fetch(
        `/api/gateway/v1/projects/${encodeURIComponent(projectId)}/merge-queue/process-next`,
        { method: "POST" },
      );
      if (!resp.ok) {
        const detail = await parseResponseError(resp);
        if (isFeatureDisabled(resp.status, detail)) {
          setFeatureDisabled(true);
        }
        throw new Error(detail);
      }
      const data = (await resp.json().catch(() => ({}))) as Record<string, unknown>;
      await loadQueue(projectId);
      setNotice(describeResult(data, ui));
    } catch (err) {
      setError(err instanceof Error ? err.message : ui("Merge Queue step failed."));
    } finally {
      setBusy(false);
    }
  }

  async function handleResolveConflict(queueId: string) {
    if (!projectId || featureDisabled) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const resp = await fetch(
        `/api/gateway/v1/projects/${encodeURIComponent(projectId)}/merge-queue/${encodeURIComponent(queueId)}/resolve-conflict`,
        { method: "POST" },
      );
      if (!resp.ok) {
        const detail = await parseResponseError(resp);
        if (isFeatureDisabled(resp.status, detail)) {
          setFeatureDisabled(true);
        }
        throw new Error(detail);
      }
      const data = (await resp.json().catch(() => ({}))) as Record<string, unknown>;
      await loadQueue(projectId);
      setNotice({
        tone: "info",
        text: ui("Spawned repair mission: {0}", String(data.repair_mission_id ?? "")),
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : ui("Conflict escalation failed."));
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
          disabled={busy || featureDisabled || !hasQueued}
          onClick={() => void handleProcessNext()}
        >
          {ts("mq.processNext")}
        </button>
        <button
          type="button"
          className="secondary-button"
          disabled={busy || loading}
          onClick={() => void loadQueue(projectId)}
        >
          {ts("sprint.refreshButton")}
        </button>
      </div>

      {notice && (
        <SystemMessage tone={notice.tone} title={ui("Merge Queue update")}>
          {notice.text}
        </SystemMessage>
      )}
      {featureDisabled && (
        <SystemMessage tone="warning" title={ui("Merge Queue disabled")}>
          {error ? `${error} ` : ""}{ui(
            "Set {0} on the orchestrator service to enable serialized rebase and conflict repair.",
            "MERGE_QUEUE_ENABLED=true",
          )}
        </SystemMessage>
      )}
      {error && !featureDisabled && (
        <SystemMessage tone="critical" title={ui("Merge Queue error")}>
          {error}
        </SystemMessage>
      )}

      {loading && (
        <p className="muted" role="status">
          {ui("Loading merge queue…")}
        </p>
      )}

      {!loading && items.length === 0 && !featureDisabled ? (
        <EmptyState title={ts("mq.empty")} compact>
          {ui("Approved CTO Review tickets appear here for serialized rebase and preservation-gate checks.")}
        </EmptyState>
      ) : items.length > 0 ? (
        /* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- Scrollable region must be keyboard-focusable (WCAG 2.1.1). */
        <div className="table-wrap" role="region" tabIndex={0} aria-label={ui("Merge queue items table")}>
          <table className="data-table">
            <caption className="sr-only">
              {ui("Project merge queue entries with mission, source/target branches, rebase commit, and gate verdict.")}
            </caption>
            <thead>
              <tr>
                <th scope="col">#</th>
                <th scope="col">{ui("Mission")}</th>
                <th scope="col">{ui("Source → Target")}</th>
                <th scope="col">{ui("Status")}</th>
                <th scope="col">{ui("Commit")}</th>
                <th scope="col">{ui("Enqueued")}</th>
                <th scope="col">{ui("Actions")}</th>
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
                        {ui("Conflicts: {0}", entry.conflict_files.join(", "))}
                      </div>
                    )}
                  </td>
                  <td>
                    <StatusBadge tone={queueStatusTone(entry.status)}>
                      {entry.status}
                    </StatusBadge>
                    {failureReason(entry) && (
                      <div className="sprint-blocker-banner">{failureReason(entry)}</div>
                    )}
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
                        disabled={busy || featureDisabled}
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
      ) : null}
    </Panel>
  );
}
