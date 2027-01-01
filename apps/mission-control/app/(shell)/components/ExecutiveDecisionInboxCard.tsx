"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import Link from "next/link";

import { Panel } from "../../components/panel";
import { StatusBadge, SystemMessage } from "../../components/status";
import { fetchJson, missionApiUrl } from "../../lib/api-client";
import { useNightshiftI18n } from "../../lib/i18n-slices/nightshift-runtime";
import { shortMissionId } from "../../lib/mission-status";
import { useCompanyUi } from "../../lib/i18n-slices/company-ui";

export type NightShiftDigest = {
  /** True when the database could not be read, so the totals below are placeholders. */
  degraded?: boolean;
  scheduler_enabled: boolean;
  enabled_projects_count: number;
  pending_proposals_count: number;
  high_critical_pending_count: number;
  approved_missions_count: number;
  spent_24h_usd: number;
  spent_7d_usd: number;
  total_nightly_cap_usd: number;
  total_weekly_cap_usd: number;
  budget_capped_runs_24h: number;
};

export type NightShiftProposal = {
  proposal_id: string;
  run_id: string;
  project_id: string;
  proposal_kind: string;
  severity: "critical" | "high" | "medium" | "low";
  title: string;
  summary: string;
  agent_id: string;
  evidence: Record<string, unknown>;
  proposed_patch_text: string | null;
  estimated_fix_cost_usd: number;
  run_spent_usd: number;
  state: "pending_cto" | "approved_mission_launched" | "snoozed" | "dismissed";
  spawned_mission_id: string | null;
  created_at: string;
};

export type NightShiftInboxResponse = {
  generated_at: string;
  digest: NightShiftDigest;
  proposals: NightShiftProposal[];
};

function severityTone(sev: NightShiftProposal["severity"]): "critical" | "warning" | "info" | "neutral" {
  if (sev === "critical" || sev === "high") return "critical";
  if (sev === "medium") return "warning";
  return "info";
}

function defaultSpendCap(estimatedCost: number): string {
  const safeEst = Number.isFinite(estimatedCost) && estimatedCost > 0 ? estimatedCost : 0.5;
  return Math.max(0.25, safeEst * 1.5).toFixed(2);
}

export function ExecutiveDecisionInboxCard() {
  const ui = useCompanyUi();
  const { tn } = useNightshiftI18n();
  const baseId = useId();
  const [inbox, setInbox] = useState<NightShiftInboxResponse | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [launchedMap, setLaunchedMap] = useState<Record<string, string>>({});
  const [actionError, setActionError] = useState<string | null>(null);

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

  const loadInbox = useCallback(async () => {
    try {
      const data = await fetchJson<NightShiftInboxResponse>(
        missionApiUrl("/v1/nightshift/inbox?state=pending_cto&limit=6"),
      );
      setInbox(data);
    } catch {
      // Passive opt-in card: remain hidden when offline or when Night Shift is not mounted.
      setInbox(null);
    }
  }, []);

  useEffect(() => {
    void loadInbox();
  }, [loadInbox]);

  if (!inbox) return null;
  const { digest, proposals } = inbox;
  const isDormant =
    !digest.scheduler_enabled &&
    digest.enabled_projects_count === 0 &&
    proposals.length === 0 &&
    Object.keys(launchedMap).length === 0;
  if (isDormant) return null;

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

  async function handleConfirmApprove(proposal: NightShiftProposal) {
    const parsedCap = Number(spendCapInput.trim());
    if (!Number.isFinite(parsedCap) || parsedCap < 0.05 || parsedCap > 250) {
      setConfirmError(ui("Spend cap must be a valid USD amount between $0.05 and $250.00."));
      return;
    }

    setBusyId(proposal.proposal_id);
    setActionError(null);
    setConfirmError(null);
    const body: { spend_cap_usd: number; operator_note?: string } = {
      spend_cap_usd: Number(parsedCap.toFixed(2)),
    };
    if (operatorNote.trim()) {
      body.operator_note = operatorNote.trim();
    }
    try {
      const res = await fetchJson<{ spawned_mission_id: string }>(
        missionApiUrl(`/v1/nightshift/proposals/${encodeURIComponent(proposal.proposal_id)}/approve`),
        {
          method: "POST",
          body: JSON.stringify(body),
        },
      );
      setLaunchedMap((prev) => ({ ...prev, [proposal.proposal_id]: res.spawned_mission_id }));
      closeApproveConfirm();
      await loadInbox();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : ui("Unable to launch approved fix mission."));
    } finally {
      setBusyId(null);
    }
  }

  async function handleDismiss(proposalId: string, action: "snoozed" | "dismissed") {
    setBusyId(proposalId);
    setActionError(null);
    try {
      await fetchJson(
        missionApiUrl(`/v1/nightshift/proposals/${encodeURIComponent(proposalId)}/dismiss`),
        {
          method: "POST",
          body: JSON.stringify({ action }),
        },
      );
      if (confirmingId === proposalId) {
        closeApproveConfirm();
      }
      await loadInbox();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : ui("Unable to update proposal state."));
    } finally {
      setBusyId(null);
    }
  }

  return (
    <Panel
      title={tn("inbox.title")}
      description={tn("inbox.description")}
      actions={
        <Link href="/alerts?tab=decision-inbox" className="secondary-button shell-link-button">
          {tn("inbox.openAlertsTab")}
        </Link>
      }
    >
      <div className="nightshift-cfo-bar">
        <span>
          {tn("inbox.cfoSpend", {
            spent24h: digest.spent_24h_usd.toFixed(2),
            capNightly: digest.total_nightly_cap_usd.toFixed(2),
            spent7d: digest.spent_7d_usd.toFixed(2),
            capWeekly: digest.total_weekly_cap_usd.toFixed(2),
          })}
        </span>
        <StatusBadge tone="info">{tn("inbox.readOnlyBadge")}</StatusBadge>
      </div>

      {actionError && (
        <SystemMessage tone="critical" title={ui("Action failed")}>
          {actionError}
        </SystemMessage>
      )}

      {Object.entries(launchedMap).map(([propId, missionId]) => (
        <SystemMessage key={propId} tone="success" title={tn("inbox.missionLaunched", { missionId: shortMissionId(missionId) })}>
          <Link href={`/missions/detail?id=${encodeURIComponent(missionId)}`} className="mono-id">
            {missionId}
          </Link>
        </SystemMessage>
      ))}

      {proposals.length === 0 ? (
        <p className="muted">{tn("inbox.empty")}</p>
      ) : (
        <ul className="nightshift-proposal-list" aria-label={tn("inbox.title")}>
          {proposals.map((proposal) => {
            const isBusy = busyId === proposal.proposal_id;
            const isConfirming = confirmingId === proposal.proposal_id;
            const capInputId = `${baseId}-cap-${proposal.proposal_id}`;
            const noteInputId = `${baseId}-note-${proposal.proposal_id}`;
            const dialogTitleId = `${baseId}-confirm-title-${proposal.proposal_id}`;
            return (
              <li key={proposal.proposal_id} className="nightshift-proposal-card">
                <div className="nightshift-proposal-header">
                  <strong>{proposal.title}</strong>
                  <StatusBadge tone={severityTone(proposal.severity)}>{proposal.severity}</StatusBadge>
                </div>
                <p className="muted">
                  <span className="mono-id">{proposal.project_id}</span> · {proposal.agent_id}
                </p>
                <p>{proposal.summary}</p>
                {(proposal.proposed_patch_text || Object.keys(proposal.evidence ?? {}).length > 0) && (
                  <details>
                    <summary>{tn("inbox.viewEvidence")}</summary>
                    <pre className="nightshift-evidence-pre">
                      {proposal.proposed_patch_text || JSON.stringify(proposal.evidence, null, 2)}
                    </pre>
                  </details>
                )}
                {isConfirming ? (
                  <form
                    className="nightshift-approve-dialog"
                    role="dialog"
                    aria-modal="false"
                    aria-labelledby={dialogTitleId}
                    noValidate
                    onSubmit={(e) => {
                      e.preventDefault();
                      void handleConfirmApprove(proposal);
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
                      onClick={() => void handleDismiss(proposal.proposal_id, "snoozed")}
                    >
                      {tn("inbox.snooze")}
                    </button>
                    <button
                      type="button"
                      className="ghost-button"
                      disabled={isBusy}
                      onClick={() => void handleDismiss(proposal.proposal_id, "dismissed")}
                    >
                      {tn("inbox.dismiss")}
                    </button>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </Panel>
  );
}
