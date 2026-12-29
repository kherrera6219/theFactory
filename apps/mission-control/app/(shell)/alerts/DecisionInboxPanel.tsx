"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";

import { Panel } from "../../components/panel";
import { EmptyState, StatusBadge, SystemMessage } from "../../components/status";
import { fetchJson, missionApiUrl } from "../../lib/api-client";
import { formatDateTime } from "../../lib/format";
import { useNightshiftI18n } from "../../lib/i18n-slices/nightshift-runtime";
import { shortMissionId } from "../../lib/mission-status";
import type {
  NightShiftInboxResponse,
  NightShiftProposal,
} from "../components/ExecutiveDecisionInboxCard";

type ProposalFilterState =
  | "pending_cto"
  | "approved_mission_launched"
  | "snoozed"
  | "dismissed"
  | "all";

export function DecisionInboxPanel({
  onPendingCountChange,
}: {
  onPendingCountChange?: (count: number) => void;
}) {
  const { tn } = useNightshiftI18n();
  const [filterState, setFilterState] = useState<ProposalFilterState>("pending_cto");
  const [inbox, setInbox] = useState<NightShiftInboxResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchJson<NightShiftInboxResponse>(
        missionApiUrl(`/v1/nightshift/inbox?state=${encodeURIComponent(filterState)}&limit=50`),
      );
      setInbox(data);
      onPendingCountChange?.(data.digest.pending_proposals_count);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load Executive Decision Inbox.");
    } finally {
      setLoading(false);
    }
  }, [filterState, onPendingCountChange]);

  useEffect(() => {
    void load();
  }, [load]);

  async function approveProposal(proposal: NightShiftProposal) {
    setBusyId(proposal.proposal_id);
    setError(null);
    try {
      await fetchJson(
        missionApiUrl(`/v1/nightshift/proposals/${encodeURIComponent(proposal.proposal_id)}/approve`),
        { method: "POST", body: JSON.stringify({ decided_by: "cto-operator" }) },
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to approve proposal.");
    } finally {
      setBusyId(null);
    }
  }

  async function dismissProposal(proposalId: string, action: "snoozed" | "dismissed") {
    setBusyId(proposalId);
    setError(null);
    try {
      await fetchJson(
        missionApiUrl(`/v1/nightshift/proposals/${encodeURIComponent(proposalId)}/dismiss`),
        { method: "POST", body: JSON.stringify({ action, decided_by: "cto-operator" }) },
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update proposal.");
    } finally {
      setBusyId(null);
    }
  }

  const filterLabels: Array<[ProposalFilterState, string]> = [
    ["pending_cto", tn("alerts.filterPending")],
    ["approved_mission_launched", tn("alerts.filterApproved")],
    ["snoozed", tn("alerts.filterSnoozed")],
    ["dismissed", tn("alerts.filterDismissed")],
    ["all", tn("alerts.filterAll")],
  ];

  return (
    <Panel title={tn("inbox.title")} description={tn("inbox.description")}>
      {inbox && (
        <div className="nightshift-cfo-bar">
          <span>
            {tn("inbox.cfoSpend", {
              spent24h: inbox.digest.spent_24h_usd.toFixed(2),
              capNightly: inbox.digest.total_nightly_cap_usd.toFixed(2),
              spent7d: inbox.digest.spent_7d_usd.toFixed(2),
              capWeekly: inbox.digest.total_weekly_cap_usd.toFixed(2),
            })}
          </span>
          <StatusBadge tone="info">{tn("inbox.readOnlyBadge")}</StatusBadge>
        </div>
      )}

      <div className="filter-tabs" role="group" aria-label={tn("inbox.title")}>
        {filterLabels.map(([stateKey, label]) => (
          <button
            key={stateKey}
            type="button"
            className={filterState === stateKey ? "active" : ""}
            aria-pressed={filterState === stateKey}
            onClick={() => setFilterState(stateKey)}
          >
            {label}
          </button>
        ))}
      </div>

      {loading && <p className="muted">Loading overnight proposals…</p>}
      {error && (
        <SystemMessage tone="critical" title="Decision Inbox unavailable">
          {error}
        </SystemMessage>
      )}
      {!loading && !error && (inbox?.proposals.length ?? 0) === 0 && (
        <EmptyState title={tn("inbox.empty")} compact>
          {tn("inbox.description")}
        </EmptyState>
      )}

      <ul className="card-list">
        {(inbox?.proposals ?? []).map((proposal) => {
          const isBusy = busyId === proposal.proposal_id;
          return (
            <li key={proposal.proposal_id} className={`info-card alert-${proposal.severity}`}>
              <div className="panel-title-row">
                <h3>{proposal.title}</h3>
                <StatusBadge
                  tone={
                    proposal.state === "approved_mission_launched"
                      ? "healthy"
                      : proposal.severity === "critical" || proposal.severity === "high"
                        ? "critical"
                        : "warning"
                  }
                >
                  {proposal.state}
                </StatusBadge>
              </div>
              <p>{proposal.summary}</p>
              <dl className="card-meta">
                <div>
                  <dt>Project</dt>
                  <dd className="mono-id">{proposal.project_id}</dd>
                </div>
                <div>
                  <dt>Agent</dt>
                  <dd>{proposal.agent_id}</dd>
                </div>
                <div>
                  <dt>Observed</dt>
                  <dd>{formatDateTime(proposal.created_at)}</dd>
                </div>
              </dl>
              {proposal.spawned_mission_id && (
                <p>
                  <Link
                    href={`/missions/detail?id=${encodeURIComponent(proposal.spawned_mission_id)}`}
                    className="mono-id"
                  >
                    {shortMissionId(proposal.spawned_mission_id)}
                  </Link>
                </p>
              )}
              {(proposal.proposed_patch_text || Object.keys(proposal.evidence ?? {}).length > 0) && (
                <details>
                  <summary>{tn("inbox.viewEvidence")}</summary>
                  <pre className="nightshift-evidence-pre">
                    {proposal.proposed_patch_text || JSON.stringify(proposal.evidence, null, 2)}
                  </pre>
                </details>
              )}
              {proposal.state === "pending_cto" && (
                <div className="inline-actions">
                  <button
                    type="button"
                    className="primary-button"
                    disabled={isBusy}
                    onClick={() => void approveProposal(proposal)}
                  >
                    {isBusy
                      ? tn("inbox.approving")
                      : tn("inbox.approve", { cost: proposal.estimated_fix_cost_usd.toFixed(2) })}
                  </button>
                  <button
                    type="button"
                    className="secondary-button"
                    disabled={isBusy}
                    onClick={() => void dismissProposal(proposal.proposal_id, "snoozed")}
                  >
                    {tn("inbox.snooze")}
                  </button>
                  <button
                    type="button"
                    className="ghost-button"
                    disabled={isBusy}
                    onClick={() => void dismissProposal(proposal.proposal_id, "dismissed")}
                  >
                    {tn("inbox.dismiss")}
                  </button>
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </Panel>
  );
}
