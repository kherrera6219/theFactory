"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";

import { Panel } from "../../../components/panel";
import { EmptyState, StatusBadge, SystemMessage } from "../../../components/status";
import { isFeatureDisabled } from "../../../lib/feature-disabled";
import {
  useSprintTranslation,
  type SprintMessageKey,
} from "../../../lib/i18n-slices/sprints";
import { SprintPlannerModal } from "./SprintPlannerModal";
import { useCompanyUi } from "../../../lib/i18n-slices/company-ui";

export type SprintColumnKey =
  | "backlog"
  | "sow_quoted"
  | "in_engineering"
  | "cto_review"
  | "merge_queue"
  | "shipped";

export type SprintItemRecord = {
  sprint_item_id: string;
  sprint_id: string;
  title: string;
  objective: string;
  requested_target_language: string;
  column_state: SprintColumnKey;
  wave_index: number;
  predicted_files?: string[];
  quoted_likely_usd?: number | null;
  mission_id?: string | null;
  sow_id?: string | null;
  blocker_reason?: string | null;
};

export type SprintSummaryRecord = {
  sprint_id: string;
  project_id: string;
  title: string;
  status: string;
  integration_branch: string;
  budget_cap_usd?: number | null;
  quoted_likely_usd?: number | null;
  quoted_reserved_usd?: number | null;
};

const KANBAN_COLUMNS: ReadonlyArray<{
  key: SprintColumnKey;
  labelKey: SprintMessageKey;
}> = [
  { key: "backlog", labelKey: "sprint.col.backlog" },
  { key: "sow_quoted", labelKey: "sprint.col.sow_quoted" },
  { key: "in_engineering", labelKey: "sprint.col.in_engineering" },
  { key: "cto_review", labelKey: "sprint.col.cto_review" },
  { key: "merge_queue", labelKey: "sprint.col.merge_queue" },
  { key: "shipped", labelKey: "sprint.col.shipped" },
];

const IDLE_REASONS: Record<string, string> = {
  sprint_not_active: "This sprint is not active.",
  all_slots_in_use: "All engineering slots are in use. Try again when a ticket finishes.",
  source_unavailable: "The project's source code is not available, so nothing was started.",
  no_ready_tickets: "No tickets are ready. They may be waiting for another ticket to finish.",
  sprint_dispatch_lease_busy: "Another launch is already running for this sprint.",
};

type DispatchResult = {
  launched_mission_ids?: string[];
  reason?: string;
  held?: { sprint_item_id: string; reason: string }[];
};

function describeDispatch(result: DispatchResult): string {
  const count = result.launched_mission_ids?.length ?? 0;
  if (count > 0) return `Started ${count} ${count === 1 ? "ticket" : "tickets"}.`;
  const heldReason = result.held?.[0]?.reason;
  return heldReason ?? IDLE_REASONS[result.reason ?? ""] ?? "No tickets were started.";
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

interface SprintBoardViewProps {
  projectId: string | null;
  onOpenMergeQueue?: () => void;
}

export function SprintBoardView({
  projectId,
  onOpenMergeQueue,
}: SprintBoardViewProps) {
  const ui = useCompanyUi();
  const { ts } = useSprintTranslation();
  const [sprints, setSprints] = useState<SprintSummaryRecord[]>([]);
  const [activeSprintId, setActiveSprintId] = useState<string | null>(null);
  const activeSprintIdRef = useRef<string | null>(null);
  const boardAbortRef = useRef<AbortController | null>(null);
  const [items, setItems] = useState<SprintItemRecord[]>([]);
  const [plannerOpen, setPlannerOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [featureDisabled, setFeatureDisabled] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [confirmUnpriced, setConfirmUnpriced] = useState(false);

  useEffect(() => {
    setNotice(null);
    setConfirmUnpriced(false);
  }, [activeSprintId]);

  useEffect(() => {
    activeSprintIdRef.current = activeSprintId;
  }, [activeSprintId]);

  const loadBoard = useCallback(
    async (pid: string, sprintId: string, signal?: AbortSignal) => {
      const controller = signal ? null : new AbortController();
      if (controller) {
        boardAbortRef.current?.abort();
        boardAbortRef.current = controller;
      }
      const effectiveSignal = signal ?? controller?.signal;
      try {
        const resp = await fetch(
          `/api/gateway/v1/projects/${encodeURIComponent(pid)}/sprints/${encodeURIComponent(sprintId)}`,
          effectiveSignal ? { signal: effectiveSignal } : undefined,
        );
        if (effectiveSignal?.aborted) return;
        if (!resp.ok) {
          const detail = await parseResponseError(resp);
          if (effectiveSignal?.aborted) return;
          if (isFeatureDisabled(resp.status, detail)) {
            setFeatureDisabled(true);
          }
          setError(detail);
          return;
        }
        const data = (await resp.json()) as {
          sprint?: SprintSummaryRecord;
          items?: SprintItemRecord[];
        };
        if (effectiveSignal?.aborted) return;
        setItems(Array.isArray(data.items) ? data.items : []);
        if (data.sprint) {
          setSprints((prev) =>
            prev.map((s) =>
              s.sprint_id === data.sprint?.sprint_id ? data.sprint : s,
            ),
          );
        }
      } catch (err) {
        if (isAbortError(err) || effectiveSignal?.aborted) return;
        setError(
          err instanceof Error ? err.message : ui("Unable to load sprint board."),
        );
      }
    },
    [ui],
  );

  const loadSprints = useCallback(
    async (pid: string, preferredId?: string, signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      setFeatureDisabled(false);
      try {
        const resp = await fetch(
          `/api/gateway/v1/projects/${encodeURIComponent(pid)}/sprints`,
          signal ? { signal } : undefined,
        );
        if (signal?.aborted) return;
        if (!resp.ok) {
          const detail = await parseResponseError(resp);
          if (signal?.aborted) return;
          setSprints([]);
          setActiveSprintId(null);
          setItems([]);
          if (isFeatureDisabled(resp.status, detail)) {
            setFeatureDisabled(true);
          }
          setError(detail);
          return;
        }
        const list = (await resp.json()) as SprintSummaryRecord[];
        if (signal?.aborted) return;
        const arr = Array.isArray(list) ? list : [];
        setSprints(arr);
        const currentActive = activeSprintIdRef.current;
        const targetId =
          preferredId ||
          (currentActive && arr.some((s) => s.sprint_id === currentActive)
            ? currentActive
            : arr[0]?.sprint_id ?? null);
        setActiveSprintId(targetId);
        if (targetId) {
          await loadBoard(pid, targetId, signal);
        } else {
          setItems([]);
        }
      } catch (err) {
        if (isAbortError(err) || signal?.aborted) return;
        setError(err instanceof Error ? err.message : ui("Unable to load sprints."));
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [loadBoard, ui],
  );

  useEffect(() => {
    if (!projectId) {
      setSprints([]);
      setActiveSprintId(null);
      setItems([]);
      setFeatureDisabled(false);
      setError(null);
      setLoading(false);
      return;
    }
    const controller = new AbortController();
    void loadSprints(projectId, undefined, controller.signal);
    return () => {
      controller.abort();
      boardAbortRef.current?.abort();
    };
  }, [projectId, loadSprints]);

  if (!projectId) {
    return (
      <Panel title={ts("projects.tab.sprints")} className="projects-full-span">
        <EmptyState title={ui("Select a project to view its Sprint Board")} compact>
          {ts("sprint.emptyBody")}
        </EmptyState>
      </Panel>
    );
  }

  const activeSprint =
    sprints.find((s) => s.sprint_id === activeSprintId) ?? null;

  const hasUnknownCost =
    activeSprint !== null && typeof activeSprint.quoted_likely_usd !== "number";

  async function handleApproveSow() {
    if (!projectId || !activeSprintId || featureDisabled) return;
    if (hasUnknownCost && !confirmUnpriced) {
      setConfirmUnpriced(true);
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const resp = await fetch(
        `/api/gateway/v1/projects/${encodeURIComponent(projectId)}/sprints/${encodeURIComponent(activeSprintId)}/approve-sow`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ unpriced_ack: hasUnknownCost, dispatch_wave: true }),
        },
      );
      if (!resp.ok) {
        const detail = await parseResponseError(resp);
        if (isFeatureDisabled(resp.status, detail)) {
          setFeatureDisabled(true);
        }
        throw new Error(detail);
      }
      const data = (await resp.json().catch(() => ({}))) as { dispatch?: DispatchResult };
      setConfirmUnpriced(false);
      await loadBoard(projectId, activeSprintId);
      if (data.dispatch) setNotice(describeDispatch(data.dispatch));
    } catch (err) {
      setError(err instanceof Error ? err.message : ui("SOW approval failed."));
    } finally {
      setBusy(false);
    }
  }

  async function handleDispatchNextWave() {
    if (!projectId || !activeSprintId || featureDisabled) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const resp = await fetch(
        `/api/gateway/v1/projects/${encodeURIComponent(projectId)}/sprints/${encodeURIComponent(activeSprintId)}/dispatch`,
        { method: "POST" },
      );
      if (!resp.ok) {
        const detail = await parseResponseError(resp);
        if (isFeatureDisabled(resp.status, detail)) {
          setFeatureDisabled(true);
        }
        throw new Error(detail);
      }
      const result = (await resp.json().catch(() => ({}))) as DispatchResult;
      await loadBoard(projectId, activeSprintId);
      setNotice(describeDispatch(result));
    } catch (err) {
      setError(err instanceof Error ? err.message : ui("Wave dispatch failed."));
    } finally {
      setBusy(false);
    }
  }

  async function handleRetry(item: SprintItemRecord) {
    if (!projectId || !activeSprintId || featureDisabled) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const resp = await fetch(
        `/api/gateway/v1/projects/${encodeURIComponent(projectId)}/sprints/${encodeURIComponent(activeSprintId)}/items/${encodeURIComponent(item.sprint_item_id)}`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ column_state: "sow_quoted" }),
        },
      );
      if (!resp.ok) throw new Error(await parseResponseError(resp));
      await loadBoard(projectId, activeSprintId);
      setNotice(ui("\"{0}\" is ready to start again with the next wave.", item.title));
    } catch (err) {
      setError(err instanceof Error ? err.message : ui("Retry failed."));
    } finally {
      setBusy(false);
    }
  }

  async function handleEnqueueMerge(item: SprintItemRecord) {
    if (!projectId || !activeSprint || !item.mission_id || featureDisabled) return;
    setBusy(true);
    setError(null);
    try {
      const resp = await fetch(
        `/api/gateway/v1/projects/${encodeURIComponent(projectId)}/merge-queue`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            mission_id: item.mission_id,
            sprint_id: activeSprint.sprint_id,
            sprint_item_id: item.sprint_item_id,
            target_branch: activeSprint.integration_branch,
          }),
        },
      );
      if (!resp.ok) {
        const detail = await parseResponseError(resp);
        throw new Error(detail);
      }
      await loadBoard(projectId, activeSprint.sprint_id);
      onOpenMergeQueue?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : ui("Merge Queue enqueue failed."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel
      title={`${ts("projects.tab.sprints")}: ${projectId}`}
      className="projects-full-span"
    >
      <div className="sprint-toolbar">
        <div className="inline-actions">
          {sprints.length > 0 && (
            <select
              aria-label={ui("Select active sprint")}
              value={activeSprintId ?? ""}
              onChange={(e) => {
                const next = e.target.value;
                setActiveSprintId(next);
                if (next) void loadBoard(projectId, next);
              }}
            >
              {sprints.map((s) => (
                <option key={s.sprint_id} value={s.sprint_id}>
                  {s.title} ({s.status})
                </option>
              ))}
            </select>
          )}
          <button
            type="button"
            disabled={featureDisabled || busy}
            onClick={() => setPlannerOpen(true)}
          >
            {ts("sprint.planButton")}
          </button>
        </div>

        {activeSprint && (
          <div className="inline-actions">
            {activeSprint.status === "sow_quoted" && (
              <button
                type="button"
                className="primary-button"
                disabled={busy || featureDisabled}
                onClick={() => void handleApproveSow()}
              >
                {confirmUnpriced
                  ? ui("Approve with unknown cost")
                  : ts("sprint.approveSowButton")}
              </button>
            )}
            {activeSprint.status === "active" && (
              <button
                type="button"
                className="secondary-button"
                disabled={busy || featureDisabled}
                onClick={() => void handleDispatchNextWave()}
              >
                {ts("sprint.dispatchWaveButton")}
              </button>
            )}
            <button
              type="button"
              className="secondary-button"
              disabled={busy || loading}
              onClick={() => void loadBoard(projectId, activeSprint.sprint_id)}
            >
              {ts("sprint.refreshButton")}
            </button>
          </div>
        )}
      </div>

      {featureDisabled && (
        <SystemMessage tone="warning" title={ui("Sprint Board disabled")}>
          {error ? `${error} ` : ""}{ui(
            "Set {0} on the orchestrator service to enable sprint planning and dispatch.",
            "SPRINT_BOARD_ENABLED=true",
          )}
        </SystemMessage>
      )}

      {error && !featureDisabled && (
        <SystemMessage tone="critical" title={ui("Sprint Board error")}>
          {error}
        </SystemMessage>
      )}

      {confirmUnpriced && hasUnknownCost && (
        <SystemMessage tone="warning" title={ui("Some ticket costs are unknown")}>
          {ui("At least one ticket uses a model with no known price, so this sprint has no total. Choose the approve button again to continue anyway.")}
        </SystemMessage>
      )}

      {notice && (
        <SystemMessage tone="info" title={ui("Sprint update")}>
          {notice}
        </SystemMessage>
      )}

      {loading && (
        <p className="muted" role="status">
          {ui("Loading sprints…")}
        </p>
      )}

      {!loading && !activeSprint && !featureDisabled ? (
        <EmptyState title={ts("sprint.emptyTitle")} compact>
          {ts("sprint.emptyBody")}
        </EmptyState>
      ) : activeSprint ? (
        <>
          <div className="sprint-kpi-strip">
            <span>
              <strong>{ui("Sprint:")}</strong> {activeSprint.title}
            </span>
            <span>
              <strong>{ui("Branch:")}</strong> {activeSprint.integration_branch}
            </span>
            <span>
              <strong>{ui("SOW Quote:")}</strong>{" "}
              {typeof activeSprint.quoted_likely_usd === "number"
                ? `$${activeSprint.quoted_likely_usd.toFixed(4)}`
                : ui("Unknown")}
            </span>
            {typeof activeSprint.budget_cap_usd === "number" && (
              <span>
                <strong>{ui("Budget Cap:")}</strong> $
                {activeSprint.budget_cap_usd.toFixed(2)}
              </span>
            )}
            <StatusBadge
              tone={activeSprint.status === "completed" ? "healthy" : "info"}
            >
              {activeSprint.status}
            </StatusBadge>
          </div>

          <div
            className="sprint-kanban-grid"
            role="region"
            aria-label={ui("Six-column CEO Sprint Kanban board")}
          >
            {KANBAN_COLUMNS.map((col) => {
              const colItems = items.filter((i) => i.column_state === col.key);
              return (
                <section
                  key={col.key}
                  className="sprint-column"
                  aria-label={ts(col.labelKey)}
                >
                  <div className="sprint-column-header">
                    <span>{ts(col.labelKey)}</span>
                    <span className="sprint-column-count">{colItems.length}</span>
                  </div>
                  <ul className="sprint-ticket-list">
                    {colItems.map((ticket) => (
                      <li
                        key={ticket.sprint_item_id}
                        className="sprint-ticket-card"
                      >
                        <strong>{ticket.title}</strong>
                        <div className="sprint-ticket-meta">
                          <span className="sprint-wave-pill">
                            {ts("sprint.waveBadge", { wave: ticket.wave_index })}
                          </span>
                          <span>{ticket.requested_target_language}</span>
                          <span>
                            {typeof ticket.quoted_likely_usd === "number"
                              ? `$${ticket.quoted_likely_usd.toFixed(4)}`
                              : ui("Cost unknown")}
                          </span>
                        </div>
                        {ticket.blocker_reason && (
                          <div className="sprint-blocker-banner">
                            {ticket.blocker_reason}
                          </div>
                        )}
                        {ticket.mission_id && (
                          <div className="inline-actions">
                            <Link
                              href={`/missions/output?id=${encodeURIComponent(ticket.mission_id)}`}
                              className="secondary-button shell-link-button"
                            >
                              {ui("Output")}
                            </Link>
                            {col.key === "in_engineering" && ticket.blocker_reason && (
                              <button
                                type="button"
                                disabled={busy || featureDisabled}
                                aria-label={ui("Retry {0}", ticket.title)}
                                onClick={() => void handleRetry(ticket)}
                              >
                                {ui("Retry")}
                              </button>
                            )}
                            {col.key === "cto_review" && (
                              <button
                                type="button"
                                disabled={busy || featureDisabled}
                                onClick={() => void handleEnqueueMerge(ticket)}
                              >
                                {ts("sprint.enqueueMergeButton")}
                              </button>
                            )}
                          </div>
                        )}
                      </li>
                    ))}
                  </ul>
                </section>
              );
            })}
          </div>
        </>
      ) : null}

      <SprintPlannerModal
        projectId={projectId}
        open={plannerOpen}
        onClose={() => setPlannerOpen(false)}
        onCreated={(newSprintId) => void loadSprints(projectId, newSprintId)}
      />
    </Panel>
  );
}
