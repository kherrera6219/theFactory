"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";

import { CopyId } from "../../../components/copy-id";
import { PageHeader } from "../../../components/page-header";
import { Panel } from "../../../components/panel";
import { EmptyState, SystemMessage } from "../../../components/status";
import { useLastRefreshed } from "../../../lib/use-last-refreshed";
import { listMissions } from "../../../lib/api-client";
import { downloadCsv, downloadJson, missionsToCsvRows } from "../../../lib/export";
import { formatDateTime, isTerminalState, normalizeState } from "../../../lib/format";
import { formatCompactElapsed, isMissionInProgress } from "../../../lib/mission-progress";
import {
  isCompletionBlocked,
  missionDisplayState,
  missionSearchText,
  missionStateTone,
  missionTitle,
  shortMissionId,
  withoutSystemMissions,
} from "../../../lib/mission-status";
import type { MissionRecord } from "../../../lib/types";

const HISTORY_LIMIT = 200;
const PAGE_SIZE = 25;

// "Completed" used to match VERIFIED (so delivered missions never showed under
// it) and "Active" counted completion-blocked missions as in flight.
const STATE_GROUPS = [
  { label: "All", value: "ALL" },
  { label: "In progress", value: "IN_PROGRESS" },
  { label: "Blocked", value: "BLOCKED" },
  { label: "Complete", value: "COMPLETE" },
  { label: "Failed", value: "FAILED" },
] as const;

type StateGroupValue = (typeof STATE_GROUPS)[number]["value"];

function matchesGroup(mission: MissionRecord, group: StateGroupValue): boolean {
  if (group === "ALL") return true;
  const blocked = isCompletionBlocked(mission);
  if (group === "BLOCKED") return blocked;
  const state = normalizeState(mission.state);
  if (group === "IN_PROGRESS") return !blocked && !isTerminalState(state);
  return state === group;
}

export default function MissionHistoryPage() {
  const [missions, setMissions] = useState<MissionRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [lastFetchAt, setLastFetchAt] = useState<string | null>(null);
  const [stateGroup, setStateGroup] = useState<StateGroupValue>("ALL");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);

  const lastRefreshedLabel = useLastRefreshed(lastFetchAt);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const data = await listMissions(HISTORY_LIMIT);
      setMissions(withoutSystemMissions(data));
      setLastFetchAt(new Date().toISOString());
      setPage(0);
    } catch (loadError) {
      setError(
        loadError instanceof Error ? loadError.message : "Unable to load mission history.",
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  const filtered = useMemo(() => {
    const q = search.toLowerCase().trim();
    return missions.filter((m) => {
      if (!matchesGroup(m, stateGroup)) return false;
      if (!q) return true;
      return missionSearchText(m).includes(q);
    });
  }, [missions, stateGroup, search]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages - 1);
  const visibleMissions = filtered.slice(safePage * PAGE_SIZE, safePage * PAGE_SIZE + PAGE_SIZE);
  const hasVisibleInProgress = visibleMissions.some((m) => isMissionInProgress(m));
  const [clock, setClock] = useState(() => Date.now());
  useEffect(() => {
    if (!hasVisibleInProgress) return;
    const timer = window.setInterval(() => setClock(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [hasVisibleInProgress]);

  function handleGroupChange(group: StateGroupValue) {
    setStateGroup(group);
    setPage(0);
  }

  function handleSearchChange(value: string) {
    setSearch(value);
    setPage(0);
  }

  return (
    <div className="page shell-page">
      <PageHeader
        compact
        eyebrow="Missions"
        title="Mission History"
        description="Browse the full mission archive with state filtering, text search, and direct links to live mission detail."
        actions={
          <Link href="/missions" className="secondary-button shell-link-button">
            ← Back to Intake
          </Link>
        }
      />

      <Panel
        title="Mission Archive"
        actions={
          <>
            {lastRefreshedLabel && (
              <span className="last-refreshed">{lastRefreshedLabel}</span>
            )}
            <button
              type="button"
              className="secondary-button"
              onClick={() => void load()}
              disabled={loading}
            >
              {loading ? "Loading…" : "Refresh"}
            </button>
            <button
              type="button"
              className="secondary-button"
              disabled={filtered.length === 0}
              onClick={() =>
                downloadCsv(
                  missionsToCsvRows(filtered),
                  `missions-${new Date().toISOString().slice(0, 10)}`,
                )
              }
            >
              CSV
            </button>
            <button
              type="button"
              className="secondary-button"
              disabled={filtered.length === 0}
              onClick={() =>
                downloadJson(filtered, `missions-${new Date().toISOString().slice(0, 10)}`)
              }
            >
              JSON
            </button>
          </>
        }
      >
        {/* Filters */}
        <div className="history-filters">
          <div className="inline-actions">
            {STATE_GROUPS.map((g) => (
              <button
                key={g.value}
                type="button"
                className={`secondary-button${stateGroup === g.value ? " active-tab" : ""}`}
                onClick={() => handleGroupChange(g.value)}
              >
                {g.label}
              </button>
            ))}
          </div>
          <input
            type="search"
            className="table-search"
            placeholder="Search by name, prompt, ID, type, or language…"
            value={search}
            aria-label="Search missions"
            onChange={(e) => handleSearchChange(e.target.value)}
          />
        </div>

        {/* Error */}
        {error && (
          <SystemMessage tone="critical" title="Mission history unavailable">
            {error} Start the local runtime and refresh, or check API key configuration in Settings.
          </SystemMessage>
        )}

        {/* Loading skeletons */}
        {loading && (
          <ul className="mission-list" aria-label="Loading mission history">
            {Array.from({ length: 6 }, (_, i) => (
              <li key={`skeleton-${i}`}>
                <div className="mission-item">
                  <div className="mission-item-skeleton-main" aria-hidden="true">
                    <span className="skeleton-line skeleton-mission-id" />
                    <span className="skeleton-line skeleton-mission-meta" />
                  </div>
                </div>
              </li>
            ))}
          </ul>
        )}

        {/* Empty */}
        {!loading && !error && filtered.length === 0 && missions.length === 0 && (
          <EmptyState title="No missions in the archive yet">
            Launch a mission from the Intake page or the PM Agent Chat to populate mission history.
          </EmptyState>
        )}
        {!loading && !error && filtered.length === 0 && missions.length > 0 && (
          <EmptyState title="No missions match these filters" compact>
            Try a different state group or clear the search field.
          </EmptyState>
        )}

        {/* Mission list */}
        {!loading && visibleMissions.length > 0 && (
          <>
            <p className="muted history-count">
              Showing {safePage * PAGE_SIZE + 1}–{Math.min(safePage * PAGE_SIZE + PAGE_SIZE, filtered.length)} of {filtered.length}{" "}
              {stateGroup === "ALL"
                ? ""
                : `${STATE_GROUPS.find((g) => g.value === stateGroup)?.label.toLowerCase()} `}
              mission{filtered.length !== 1 ? "s" : ""}
            </p>
            <div className="table-wrap" style={{ overflowX: "auto" }}>
              <table className="data-table" style={{ fontSize: "0.8rem", tableLayout: "fixed", width: "100%" }}>
                <caption className="sr-only">Mission archive with state, type, depth, and creation date</caption>
                <colgroup>
                  <col />
                  <col style={{ width: "148px" }} />
                  <col style={{ width: "112px" }} />
                  <col style={{ width: "112px" }} />
                  <col style={{ width: "88px" }} />
                  <col style={{ width: "112px" }} />
                  <col style={{ width: "76px" }} />
                </colgroup>
                <thead>
                  <tr>
                    <th scope="col" style={{ padding: "0.45rem 0.45rem" }}>Mission</th>
                    <th scope="col" style={{ padding: "0.45rem 0.35rem" }}>ID</th>
                    <th scope="col" style={{ padding: "0.45rem 0.35rem" }}>State</th>
                    <th scope="col" style={{ padding: "0.45rem 0.35rem" }}>Type</th>
                    <th scope="col" style={{ padding: "0.45rem 0.35rem" }}>Depth</th>
                    <th scope="col" style={{ padding: "0.45rem 0.35rem" }}>Created</th>
                    <th scope="col" style={{ padding: "0.45rem 0.35rem", whiteSpace: "nowrap" }}>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {visibleMissions.map((m) => {
                    const titleText = missionTitle(m);
                    const typeText = m.mission_type ?? "—";
                    return (
                      <tr key={m.mission_id}>
                        <td
                          className="mission-title-cell"
                          title={titleText}
                          style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", padding: "0.45rem 0.45rem" }}
                        >
                          <Link href={`/missions/detail?id=${encodeURIComponent(m.mission_id)}`}>
                            {titleText}
                          </Link>
                        </td>
                        <td
                          title={m.mission_id}
                          style={{ padding: "0.45rem 0.35rem", overflow: "hidden", whiteSpace: "nowrap" }}
                        >
                          <CopyId id={m.mission_id} display={shortMissionId(m.mission_id)} />
                        </td>
                        <td style={{ padding: "0.45rem 0.35rem" }}>
                          <span className={`state-pill ${missionStateTone(m)}`}>
                            {missionDisplayState(m)}
                          </span>
                          {isMissionInProgress(m) && (
                            <span className="mission-live-badge" style={{ marginLeft: "6px" }}>
                              <span className="mission-live-pulse" aria-hidden="true" />
                              {formatCompactElapsed(
                                Math.max(
                                  0,
                                  Math.floor((clock - new Date(m.created_at).getTime()) / 1000),
                                ),
                              )}
                            </span>
                          )}
                        </td>
                        <td
                          className="muted"
                          title={typeText}
                          style={{ padding: "0.45rem 0.35rem", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}
                        >
                          {typeText}
                        </td>
                        <td
                          className="muted"
                          title={m.depth_mode ?? "—"}
                          style={{ padding: "0.45rem 0.35rem", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}
                        >
                          {m.depth_mode ?? "—"}
                        </td>
                        <td className="muted" style={{ padding: "0.45rem 0.35rem", whiteSpace: "normal" }}>{formatDateTime(m.created_at)}</td>
                        <td style={{ padding: "0.45rem 0.35rem", whiteSpace: "nowrap" }}>
                          <Link
                            href={`/missions/detail?id=${encodeURIComponent(m.mission_id)}`}
                            className="secondary-button shell-link-button"
                            style={{ padding: "0.26rem 0.5rem", whiteSpace: "nowrap" }}
                          >
                            Open
                          </Link>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {/* Pagination */}
            {totalPages > 1 && (
              <div className="pagination-bar">
                <button
                  type="button"
                  className="secondary-button"
                  disabled={safePage === 0}
                  onClick={() => setPage((p) => Math.max(0, p - 1))}
                >
                  ← Prev
                </button>
                <span className="muted">
                  Page {safePage + 1} of {totalPages}
                </span>
                <button
                  type="button"
                  className="secondary-button"
                  disabled={safePage >= totalPages - 1}
                  onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
                >
                  Next →
                </button>
              </div>
            )}
          </>
        )}
      </Panel>
    </div>
  );
}
