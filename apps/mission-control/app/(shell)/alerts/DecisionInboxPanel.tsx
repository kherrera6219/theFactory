"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import Link from "next/link";

import { useConfirm } from "../../components/dialog-provider";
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
import { useCompanyUi } from "../../lib/i18n-slices/company-ui";

type ProposalFilterState =
  | "pending_cto"
  | "approved_mission_launched"
  | "snoozed"
  | "dismissed"
  | "all";

function defaultSpendCap(estimatedCost: number): string {
  const safeEst = Number.isFinite(estimatedCost) && estimatedCost > 0 ? estimatedCost : 0.5;
  return Math.max(0.25, safeEst * 1.5).toFixed(2);
}

export function DecisionInboxPanel({
  onPendingCountChange,
}: {
  onPendingCountChange?: (count: number) => void;
}) {
  const ui = useCompanyUi();
  const { tn } = useNightshiftI18n();
  const confirm = useConfirm();
  const baseId = useId();
  const [filterState, setFilterState] = useState<ProposalFilterState>("pending_cto");
  const [inbox, setInbox] = useState<NightShiftInboxResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const [confirmingId, setConfirmingId] = useState<string | null>(null);
  const [spendCapInput, setSpendCapInput] = useState("");
  const [operatorNote, setOperatorNote] = useState("");
  const [confirmError, setConfirmError] = useState<string | null>(null);
  const capInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!confirmingId) return;
    capInputRef.current?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        setConfirmingId(null);
        setSpendCapInput("");
        setOperatorNote("");
        setConfirmError(null);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [confirmingId]);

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
      setError(err instanceof Error ? err.message : ui("Unable to load Executive Decision Inbox."));
    } finally {
      setLoading(false);
    }
  }, [filterState, onPendingCountChange, ui]);

  useEffect(() => {
    void load();
  }, [load]);

  function openApproveConfirm(proposal: NightShiftProposal) {
    setConfirmingId(proposal.proposal_id);
    setSpendCapInput(defaultSpendCap(proposal.estimated_fix_cost_usd));
    setOperatorNote("");
    setConfirmError(null);
  }

  function closeApproveConfirm() {
    setConfirmingId(null);
    setSpendCapInput("");
    setOperatorNote("");
    setConfirmError(null);
  }

  async function confirmApproveProposal(proposal: NightShiftProposal) {
    const parsedCap = Number(spendCapInput.trim());
    if (!Number.isFinite(parsedCap) || parsedCap < 0.05 || parsedCap > 250) {
      setConfirmError(ui("Spend cap must be a valid USD amount between $0.05 and $250.00."));
      return;
    }

    setBusyId(proposal.proposal_id);
    setError(null);
    setConfirmError(null);
    const body: { spend_cap_usd: number; operator_note?: string } = {
      spend_cap_usd: Number(parsedCap.toFixed(2)),
    };
    if (operatorNote.trim()) {
      body.operator_note = operatorNote.trim();
    }
    try {
      await fetchJson(
        missionApiUrl(`/v1/nightshift/proposals/${encodeURIComponent(proposal.proposal_id)}/approve`),
        { method: "POST", body: JSON.stringify(body) },
      );
      closeApproveConfirm();
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : ui("Failed to approve proposal."));
    } finally {
      setBusyId(null);
    }
  }

  async function dismissProposal(proposalId: string, action: "snoozed" | "dismissed") {
    if (action === "dismissed") {
      const confirmed = await confirm({
        title: tn("inbox.dismissConfirmTitle"),
        message: tn("inbox.dismissConfirmBody"),
        confirmText: tn("inbox.dismiss"),
        dangerous: true,
      });
      if (!confirmed) return;
    }
    setBusyId(proposalId);
    setError(null);
    try {
      await fetchJson(
        missionApiUrl(`/v1/nightshift/proposals/${encodeURIComponent(proposalId)}/dismiss`),
        { method: "POST", body: JSON.stringify({ action }) },
      );
      if (confirmingId === proposalId) {
        closeApproveConfirm();
      }
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : ui("Failed to update proposal."));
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

      {inbox?.digest.degraded && (
        <SystemMessage tone="warning" title={tn("inbox.title")}>
          {tn("inbox.degraded")}
        </SystemMessage>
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

      {loading && <p className="muted">{ui("Loading overnight proposals…")}</p>}
      {error && (
        <SystemMessage tone="critical" title={ui("Decision Inbox unavailable")}>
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
          const isConfirming = confirmingId === proposal.proposal_id;
          const capInputId = `${baseId}-cap-${proposal.proposal_id}`;
          const noteInputId = `${baseId}-note-${proposal.proposal_id}`;
          const dialogTitleId = `${baseId}-confirm-title-${proposal.proposal_id}`;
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
                  <dt>{ui("Project")}</dt>
                  <dd className="mono-id">{proposal.project_id}</dd>
                </div>
                <div>
                  <dt>{ui("Agent")}</dt>
                  <dd>{proposal.agent_id}</dd>
                </div>
                <div>
                  <dt>{ui("Observed")}</dt>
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
                isConfirming ? (
                  <form
                    className="nightshift-approve-dialog"
                    role="dialog"
                    aria-modal="false"
                    aria-labelledby={dialogTitleId}
                    noValidate
                    onSubmit={(e) => {
                      e.preventDefault();
                      void confirmApproveProposal(proposal);
                    }}
                  >
                    <strong id={dialogTitleId}>
                      {ui("Confirm Billable Fix Mission (Est. ${0})", proposal.estimated_fix_cost_usd.toFixed(2))}
                    </strong>
                    <label className="nightshift-field" htmlFor={capInputId}>
                      <span>{ui("Spend Cap (USD)")}</span>
                      <input
                        ref={capInputRef}
                        id={capInputId}
                        type="number"
                        step="0.05"
                        min="0.05"
                        max="250"
                        value={spendCapInput}
                        disabled={isBusy}
                        onChange={(e) => setSpendCapInput(e.target.value)}
                      />
                    </label>
                    <label className="nightshift-field" htmlFor={noteInputId}>
                      <span>{ui("Operator Note (optional)")}</span>
                      <textarea
                        id={noteInputId}
                        rows={2}
                        maxLength={1000}
                        value={operatorNote}
                        disabled={isBusy}
                        onChange={(e) => setOperatorNote(e.target.value)}
                        placeholder={ui("Optional guidance for the fix mission…")}
                      />
                    </label>
                    {confirmError && (
                      <p role="alert" className="muted">
                        {confirmError}
                      </p>
                    )}
                    <div className="inline-actions">
                      <button
                        type="submit"
                        className="primary-button"
                        disabled={isBusy}
                      >
                        {isBusy ? tn("inbox.approving") : ui("Confirm & Launch Fix Mission")}
                      </button>
                      <button
                        type="button"
                        className="secondary-button"
                        disabled={isBusy}
                        onClick={closeApproveConfirm}
                      >
                        {ui("Cancel")}
                      </button>
                    </div>
                  </form>
                ) : (
                  <div className="inline-actions">
                    <button
                      type="button"
                      className="primary-button"
                      disabled={isBusy}
                      onClick={() => openApproveConfirm(proposal)}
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
                )
              )}
            </li>
          );
        })}
      </ul>
    </Panel>
  );
}
