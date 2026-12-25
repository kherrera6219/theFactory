"use client";

import { useEffect, useRef, useState } from "react";
import { Panel } from "../../../components/panel";
import { EmptyState, SystemMessage } from "../../../components/status";
import { inferRequestedTargetLanguage, languageMaturityTier } from "../../../lib/language";
import { sanitizeUserText } from "../../../lib/security";
import { contractSourceLabel, isDegradedContract } from "../chat-helpers";
import type { BaselinePolicy, ContinuationContext, DisplayFeatureContract } from "../chat-types";
import {
  formatBaselinePolicy,
  formatSlicesLines,
  formatSpendDelta,
  parseSlicesLines,
  summarizeChangeOrderDiff,
} from "../sow-display";

export interface ChatSowSectionProps {
  contract: DisplayFeatureContract | null;
  hasClarificationPrompt: boolean;
  continuationContext: ContinuationContext | null;
  launching: boolean;
  confirmAndLaunch: (contractOverride?: DisplayFeatureContract) => Promise<void>;
  setContract: React.Dispatch<React.SetStateAction<DisplayFeatureContract | null>>;
}

export function ChatSowSection({
  contract,
  hasClarificationPrompt,
  continuationContext,
  launching,
  confirmAndLaunch,
  setContract,
}: ChatSowSectionProps) {
  const [editingContract, setEditingContract] = useState(false);
  const editTitleInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!editingContract) return;
    editTitleInputRef.current?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setEditingContract(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [editingContract]);
  const [editTitle, setEditTitle] = useState("");
  const [editLanguages, setEditLanguages] = useState("");
  const [editScope, setEditScope] = useState("");
  const [editFunctionalReqs, setEditFunctionalReqs] = useState("");
  const [editAcceptance, setEditAcceptance] = useState("");
  const [editDeliverables, setEditDeliverables] = useState("");
  const [editOutOfScope, setEditOutOfScope] = useState("");
  const [editAssumptions, setEditAssumptions] = useState("");
  const [editBaselinePolicy, setEditBaselinePolicy] = useState<BaselinePolicy>("preserve_existing_behaviour");
  const [editSlicesText, setEditSlicesText] = useState("");

  if (!contract && !hasClarificationPrompt) {
    return (
      <Panel title="Feature Contract">
        <EmptyState title="Your Statement of Work appears here" compact>
          Send a request and the PM Agent drafts scope, target language, estimated cost and duration. Nothing starts until you approve it.
        </EmptyState>
      </Panel>
    );
  }

  if (!contract) {
    return null;
  }

  const staleBase = Boolean(contract.changeOrderDiff?.stale_base);
  const missingOutOfScope = contract.outOfScope.length === 0 && !contract.degraded;
  const launchBlockedReason = hasClarificationPrompt
    ? "Answer the clarifying questions in the chat panel above before launching."
    : staleBase
    ? "Reload and recompute the stale change-order diff before launching."
    : missingOutOfScope
    ? "Add at least one Out of Scope exclusion via Edit before launching."
    : null;

  return (
    <div id="chat-sow-panel">
      <Panel title={continuationContext?.changeOrder ? "Change order" : "Statement of Work"}>
        {!editingContract && (
          <>
            {isDegradedContract(contract) && (
              <SystemMessage tone="warning" title="Fallback planning output">
                <p>
                  This SOW was generated without a confirmed live PM model response (
                  {contractSourceLabel(contract)}). Treat it as degraded planning output until provider/key configuration is verified.
                </p>
                {contract.degradedReason && <p>Reason: {contract.degradedReason}</p>}
              </SystemMessage>
            )}
            <dl>
              <div>
                <dt>Engagement</dt>
                <dd>
                  {continuationContext?.changeOrder
                    ? `Change order on ${continuationContext.missionId}`
                    : contract.engagementType}
                </dd>
              </div>
              <div>
                <dt>Mission Title</dt>
                <dd>{contract.title}</dd>
              </div>
              <div>
                <dt>Languages</dt>
                <dd>
                  {contract.languages}
                  {(() => {
                    const inferred = inferRequestedTargetLanguage({ contractLanguages: contract.languages });
                    const maturity = languageMaturityTier(inferred);
                    return maturity ? (
                      <span
                        className="badge"
                        style={{ marginLeft: "0.5rem", fontSize: "0.75rem", opacity: 0.85 }}
                        title={`${maturity.tier} — ${maturity.label}`}
                      >
                        {maturity.tier}
                      </span>
                    ) : null;
                  })()}
                </dd>
              </div>
              <div>
                <dt>In scope</dt>
                <dd style={{ whiteSpace: "pre-wrap", fontFamily: "inherit" }}>{contract.scope}</dd>
              </div>
              <div>
                <dt>Out of scope</dt>
                <dd style={{ fontFamily: "inherit" }}>
                  {contract.outOfScope.length ? contract.outOfScope.join("; ") : "PM must name at least one exclusion"}
                </dd>
              </div>
              <div>
                <dt>Deliverables</dt>
                <dd style={{ fontFamily: "inherit" }}>
                  {contract.deliverables.length > 1 ? (
                    <ul style={{ margin: "4px 0 0", paddingLeft: "1.2rem" }}>
                      {contract.deliverables.map((item, i) => (
                        <li key={i}>{item}</li>
                      ))}
                    </ul>
                  ) : (
                    contract.deliverables[0] || "—"
                  )}
                </dd>
              </div>
              {contract.functionalRequirements && contract.functionalRequirements.length > 0 && (
                <div>
                  <dt>Functional Requirements</dt>
                  <dd style={{ fontFamily: "inherit" }}>
                    <ul style={{ margin: "4px 0 0", paddingLeft: "1.2rem" }}>
                      {contract.functionalRequirements.map((req, i) => (
                        <li key={i}>{req}</li>
                      ))}
                    </ul>
                  </dd>
                </div>
              )}
              <div>
                <dt>Acceptance Criteria</dt>
                <dd style={{ fontFamily: "inherit" }}>
                  {contract.acceptance.length > 1 ? (
                    <ol style={{ margin: "4px 0 0", paddingLeft: "1.2rem" }}>
                      {contract.acceptance.map((item, i) => (
                        <li key={i}>{item}</li>
                      ))}
                    </ol>
                  ) : (
                    contract.acceptance[0] || "—"
                  )}
                </dd>
              </div>
              {contract.assumptions && contract.assumptions.length > 0 && (
                <div>
                  <dt>Assumptions</dt>
                  <dd style={{ fontFamily: "inherit" }}>
                    <ul style={{ margin: "4px 0 0", paddingLeft: "1.2rem" }}>
                      {contract.assumptions.map((item, i) => (
                        <li key={i}>{item}</li>
                      ))}
                    </ul>
                  </dd>
                </div>
              )}
              {contract.risks && contract.risks.length > 0 && (
                <div>
                  <dt>Risks & Constraints</dt>
                  <dd style={{ fontFamily: "inherit" }}>
                    <ul style={{ margin: "4px 0 0", paddingLeft: "1.2rem" }}>
                      {contract.risks.map((item, i) => (
                        <li key={i}>{item}</li>
                      ))}
                    </ul>
                  </dd>
                </div>
              )}
              {contract.baselinePolicy && (
                <div>
                  <dt>Baseline Policy</dt>
                  <dd>{formatBaselinePolicy(contract.baselinePolicy)}</dd>
                </div>
              )}
              {contract.recommendedTargetLanguage?.language && (
                <div>
                  <dt>Recommended Target</dt>
                  <dd>
                    {contract.recommendedTargetLanguage.language}
                    {contract.recommendedTargetLanguage.maturity_tier
                      ? ` (${contract.recommendedTargetLanguage.maturity_tier})`
                      : ""}
                    {contract.recommendedTargetLanguage.rationale
                      ? ` — ${contract.recommendedTargetLanguage.rationale}`
                      : ""}
                  </dd>
                </div>
              )}
              {contract.targetVersions && Object.keys(contract.targetVersions).length > 0 && (
                <div>
                  <dt>Target Versions</dt>
                  <dd>
                    {Object.entries(contract.targetVersions)
                      .map(([k, v]) => `${k}: ${v}`)
                      .join(", ")}
                  </dd>
                </div>
              )}
              {contract.slices && contract.slices.length > 0 && (
                <div>
                  <dt>Execution Slices ({contract.slices.length})</dt>
                  <dd style={{ fontFamily: "inherit" }}>
                    <ul style={{ margin: "4px 0 0", paddingLeft: "1.2rem" }}>
                      {contract.slices.map((slice) => (
                        <li key={slice.id}>
                          <strong>{slice.id}</strong>: {slice.title}
                          {slice.files.length > 0 ? ` [${slice.files.join(", ")}]` : ""}
                          {slice.depends_on && slice.depends_on.length > 0
                            ? ` (after: ${slice.depends_on.join(", ")})`
                            : ""}
                        </li>
                      ))}
                    </ul>
                  </dd>
                </div>
              )}
              <div>
                <dt>Factory estimate</dt>
                <dd>
                  {contract.pricingKnown && contract.likelyUsd != null
                    ? `Likely $${contract.likelyUsd.toFixed(2)} · High $${(contract.highUsd ?? 0).toFixed(2)} · Cap $${(contract.capUsd ?? 0).toFixed(2)}`
                    : "Unpriced — accept only if you acknowledge no quote"}
                  {contract.minutesLow && contract.minutesHigh
                    ? ` · ${contract.minutesLow}–${contract.minutesHigh} min factory time`
                    : ""}
                  <div className="muted">This is model spend for this run, not a human project quote.</div>
                </dd>
              </div>
              {contract.pricingKnown && contract.capUsd != null && (
                <div>
                  <dt>If spend passes the cap</dt>
                  <dd>
                    <div className="inline-actions" role="radiogroup" aria-label="If spend passes the cap">
                      {(
                        [
                          ["pause", "Stop and ask me"],
                          ["continue", "Keep going"],
                        ] as const
                      ).map(([value, label]) => (
                        <label key={value}>
                          <input
                            type="radio"
                            name="spend-policy"
                            value={value}
                            checked={(contract.spendPolicy ?? "pause") === value}
                            onChange={() =>
                              setContract((current) => (current ? { ...current, spendPolicy: value } : current))
                            }
                          />{" "}
                          {label}
                        </label>
                      ))}
                    </div>
                    <div className="muted">
                      {(contract.spendPolicy ?? "pause") === "continue"
                        ? "The run finishes even if it costs more than the cap; the overrun is shown on the mission."
                        : "The mission stops before completion if it costs more than the cap."}
                    </div>
                  </dd>
                </div>
              )}
            </dl>
            {contract.changeOrderDiff && (() => {
              const diff = contract.changeOrderDiff;
              const diffSummary = summarizeChangeOrderDiff(diff);
              return (
                <div className="info-card" style={{ marginBottom: "1rem" }} aria-label="Change order impact diff">
                  <h3>Change Order Diff &amp; Impact</h3>
                  {diffSummary.staleBase && (
                    <SystemMessage tone="critical" title="Stale SOW base">
                      The underlying contract changed since this draft was prepared. Reload and recompute the diff before launching.
                    </SystemMessage>
                  )}
                  {diffSummary.uncertain && (
                    <SystemMessage tone="warning" title="Uncertain static impact">
                      {diff.uncertainty_note || "Static analysis is incomplete; impacted files and checks are estimated."}
                    </SystemMessage>
                  )}
                  {diffSummary.hasConflicts && (
                    <SystemMessage tone="warning" title="Pinned decision conflict">
                      {(diff.decision_conflicts ?? []).map((c, idx) => (
                        <div key={idx}>{c.reason}</div>
                      ))}
                    </SystemMessage>
                  )}
                  <p className="muted" style={{ margin: "0.25rem 0 0.5rem" }}>
                    {diffSummary.criteriaSummary} · {diffSummary.impactSummary}
                  </p>
                  <dl>
                    <div>
                      <dt>Spend delta</dt>
                      <dd>{formatSpendDelta(diff.spend_delta_usd)}</dd>
                    </div>
                    {diff.added_criteria.length > 0 && (
                      <div>
                        <dt>Added criteria</dt>
                        <dd>{diff.added_criteria.join("; ")}</dd>
                      </div>
                    )}
                    {diff.removed_criteria.length > 0 && (
                      <div>
                        <dt>Removed criteria</dt>
                        <dd>{diff.removed_criteria.join("; ")}</dd>
                      </div>
                    )}
                    {diff.affected_criteria.length > 0 && (
                      <div>
                        <dt>Affected criteria</dt>
                        <dd>{diff.affected_criteria.join("; ")}</dd>
                      </div>
                    )}
                    {diff.impacted_files.length > 0 && (
                      <div>
                        <dt>Impacted files</dt>
                        <dd>{diff.impacted_files.join(", ")}</dd>
                      </div>
                    )}
                    {diff.impacted_screens.length > 0 && (
                      <div>
                        <dt>Impacted screens</dt>
                        <dd>{diff.impacted_screens.join(", ")}</dd>
                      </div>
                    )}
                    {diff.proposed_checks.length > 0 && (
                      <div>
                        <dt>Proposed checks</dt>
                        <dd>{diff.proposed_checks.join(", ")}</dd>
                      </div>
                    )}
                  </dl>
                </div>
              );
            })()}
            {contract.prototypeOption && (
              <div className="info-card" style={{ marginBottom: "1rem" }} aria-label="Prototype approval option">
                <h3>Prototype Design Option (Separately Priced)</h3>
                <p className="muted" style={{ margin: "0.25rem 0 0.5rem" }}>
                  Prototype estimate: ${contract.prototypeOption.likelyUsd.toFixed(2)} · Viewports:{" "}
                  {contract.prototypeOption.viewports.join(", ")} · States:{" "}
                  {contract.prototypeOption.states.join(", ")}
                </p>
                <ul className="card-list">
                  {contract.prototypeOption.views.map((view) => (
                    <li key={view.id} className="info-card">
                      <strong>{view.title}</strong> ({view.status})
                      <div className="inline-actions" style={{ marginTop: "0.4rem" }}>
                        {(["approved", "rejected"] as const).map((decision) => (
                          <button
                            key={decision}
                            type="button"
                            className="secondary-button"
                            onClick={() =>
                              setContract((current) => {
                                if (!current?.prototypeOption) return current;
                                return {
                                  ...current,
                                  prototypeOption: {
                                    ...current.prototypeOption,
                                    views: current.prototypeOption.views.map((item) =>
                                      item.id === view.id ? { ...item, status: decision } : item,
                                    ),
                                  },
                                };
                              })
                            }
                          >
                            {decision === "approved" ? "Approve view" : "Reject view"}
                          </button>
                        ))}
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <div className="sow-sticky-actions">
              {launchBlockedReason && (
                <div className="muted" role="status" style={{ fontSize: "0.82rem" }}>
                  {launchBlockedReason}
                </div>
              )}
              <div className="inline-actions">
                <button
                  type="button"
                  onClick={() => void confirmAndLaunch()}
                  disabled={launching || Boolean(launchBlockedReason)}
                >
                  {launching
                    ? "Launching..."
                    : hasClarificationPrompt
                    ? "Clarification required above before launch"
                    : "Accept SOW and start"}
                </button>
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => {
                    setEditTitle(contract.title);
                    setEditLanguages(contract.languages || "Auto-detect");
                    setEditScope(contract.scope);
                    setEditFunctionalReqs((contract.functionalRequirements ?? []).join("\n"));
                    setEditAcceptance((contract.acceptance ?? []).join("\n"));
                    setEditDeliverables((contract.deliverables ?? []).join("\n"));
                    setEditOutOfScope((contract.outOfScope ?? []).join("\n"));
                    setEditAssumptions((contract.assumptions ?? []).join("\n"));
                    setEditBaselinePolicy(contract.baselinePolicy ?? "preserve_existing_behaviour");
                    setEditSlicesText(formatSlicesLines(contract.slices));
                    setEditingContract(true);
                  }}
                >
                  Edit
                </button>
              </div>
            </div>
          </>
        )}
      </Panel>

      {editingContract && (
        <div
          className="contract-edit-backdrop"
          role="presentation"
          onClick={(e) => {
            if (e.target === e.currentTarget) setEditingContract(false);
          }}
        >
          <div
            className="contract-edit-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="contract-edit-title"
          >
            <div className="contract-edit-modal-header">
              <h2 id="contract-edit-title" style={{ margin: 0, fontSize: "1.15rem", fontWeight: 700 }}>
                ✏️ Edit Feature Contract
              </h2>
              <button
                type="button"
                className="contract-edit-close-btn"
                aria-label="Close editor"
                onClick={() => setEditingContract(false)}
              >
                ✕
              </button>
            </div>
            <form
              className="contract-edit-modal-body"
              onSubmit={(event) => {
                event.preventDefault();
                const newTitle = sanitizeUserText(editTitle);
                const newLangs = sanitizeUserText(editLanguages) || "Auto-detect";
                const newScope = editScope.trim();
                const parseLines = (raw: string) =>
                  raw
                    .split(/\r?\n/)
                    .map((line) => sanitizeUserText(line).trim())
                    .filter(Boolean);
                const nextFuncReqs = parseLines(editFunctionalReqs);
                const nextAcceptance = parseLines(editAcceptance);
                const nextDeliverables = parseLines(editDeliverables);
                const nextOutOfScope = parseLines(editOutOfScope);
                const nextAssumptions = parseLines(editAssumptions);
                const nextSlices = parseSlicesLines(editSlicesText);

                setContract((c) => {
                  if (!c) return c;
                  const nextRaw = c.rawContract ? { ...c.rawContract } : undefined;
                  if (nextRaw) {
                    nextRaw.title = newTitle || c.title;
                    nextRaw.summary = newScope || c.scope;
                    nextRaw.functional_requirements = nextFuncReqs;
                    nextRaw.acceptance_criteria = nextAcceptance;
                    nextRaw.deliverables = nextDeliverables.map((name) => ({ name }));
                    nextRaw.out_of_scope = nextOutOfScope;
                    nextRaw.assumptions = nextAssumptions;
                    nextRaw.baseline_policy = editBaselinePolicy;
                    nextRaw.slices = nextSlices;
                  }
                  return {
                    ...c,
                    title: newTitle || c.title,
                    languages: newLangs,
                    scope: newScope || c.scope,
                    functionalRequirements: nextFuncReqs,
                    acceptance: nextAcceptance,
                    deliverables: nextDeliverables,
                    outOfScope: nextOutOfScope,
                    assumptions: nextAssumptions,
                    baselinePolicy: editBaselinePolicy,
                    slices: nextSlices,
                    rawContract: nextRaw,
                  };
                });
                setEditingContract(false);
              }}
            >
              <div className="contract-edit-field">
                <label htmlFor="modal-contract-title" className="contract-edit-label">
                  Mission Title
                </label>
                <input
                  ref={editTitleInputRef}
                  id="modal-contract-title"
                  type="text"
                  className="contract-edit-input"
                  value={editTitle}
                  onChange={(e) => setEditTitle(e.target.value)}
                  placeholder="Enter a descriptive mission title…"
                />
              </div>
              <div className="contract-edit-field">
                <label htmlFor="modal-contract-lang" className="contract-edit-label">
                  Languages
                </label>
                <input
                  id="modal-contract-lang"
                  type="text"
                  className="contract-edit-input"
                  value={editLanguages}
                  onChange={(e) => setEditLanguages(e.target.value)}
                  placeholder="e.g. Python, TypeScript…"
                />
              </div>
              <div className="contract-edit-field contract-edit-field--grow">
                <label htmlFor="modal-contract-scope" className="contract-edit-label">
                  Scope
                  <span className="contract-edit-label-hint">Describe the full requirements for this mission</span>
                </label>
                <textarea
                  id="modal-contract-scope"
                  className="contract-edit-textarea"
                  value={editScope}
                  onChange={(e) => setEditScope(e.target.value)}
                  placeholder="Describe the full requirements, constraints, and goals for this mission…"
                />
              </div>
              <div className="contract-edit-field">
                <label htmlFor="modal-contract-func-reqs" className="contract-edit-label">
                  Functional Requirements
                  <span className="contract-edit-label-hint">One requirement per line</span>
                </label>
                <textarea
                  id="modal-contract-func-reqs"
                  className="contract-edit-textarea"
                  rows={4}
                  value={editFunctionalReqs}
                  onChange={(e) => setEditFunctionalReqs(e.target.value)}
                  placeholder="One functional requirement per line…"
                />
              </div>
              <div className="contract-edit-field">
                <label htmlFor="modal-contract-acceptance" className="contract-edit-label">
                  Acceptance Criteria
                  <span className="contract-edit-label-hint">One verifiable criterion per line</span>
                </label>
                <textarea
                  id="modal-contract-acceptance"
                  className="contract-edit-textarea"
                  rows={4}
                  value={editAcceptance}
                  onChange={(e) => setEditAcceptance(e.target.value)}
                  placeholder="One acceptance criterion per line…"
                />
              </div>
              <div className="contract-edit-field">
                <label htmlFor="modal-contract-deliverables" className="contract-edit-label">
                  Deliverables
                  <span className="contract-edit-label-hint">One deliverable or file path per line</span>
                </label>
                <textarea
                  id="modal-contract-deliverables"
                  className="contract-edit-textarea"
                  rows={3}
                  value={editDeliverables}
                  onChange={(e) => setEditDeliverables(e.target.value)}
                  placeholder="One deliverable per line…"
                />
              </div>
              <div className="contract-edit-field">
                <label htmlFor="modal-contract-out-of-scope" className="contract-edit-label">
                  Out of Scope
                  <span className="contract-edit-label-hint">One exclusion per line (at least 1 required for launch)</span>
                </label>
                <textarea
                  id="modal-contract-out-of-scope"
                  className="contract-edit-textarea"
                  rows={3}
                  value={editOutOfScope}
                  onChange={(e) => setEditOutOfScope(e.target.value)}
                  placeholder="One out-of-scope item per line…"
                />
              </div>
              <div className="contract-edit-field">
                <label htmlFor="modal-contract-assumptions" className="contract-edit-label">
                  Assumptions
                  <span className="contract-edit-label-hint">One assumption per line</span>
                </label>
                <textarea
                  id="modal-contract-assumptions"
                  className="contract-edit-textarea"
                  rows={3}
                  value={editAssumptions}
                  onChange={(e) => setEditAssumptions(e.target.value)}
                  placeholder="One assumption per line…"
                />
              </div>
              <div className="contract-edit-field">
                <label htmlFor="modal-contract-baseline-policy" className="contract-edit-label">
                  Baseline Policy
                </label>
                <select
                  id="modal-contract-baseline-policy"
                  className="contract-edit-input"
                  value={editBaselinePolicy}
                  onChange={(e) => setEditBaselinePolicy(e.target.value as BaselinePolicy)}
                >
                  <option value="preserve_existing_behaviour">Preserve existing behaviour</option>
                  <option value="update_behaviour">Update behaviour</option>
                  <option value="greenfield">Greenfield</option>
                </select>
              </div>
              <div className="contract-edit-field">
                <label htmlFor="modal-contract-slices" className="contract-edit-label">
                  Execution Slices
                  <span className="contract-edit-label-hint">
                    Format per line: slice-id | title | file1.py, file2.py | deps: slice-0
                  </span>
                </label>
                <textarea
                  id="modal-contract-slices"
                  className="contract-edit-textarea"
                  rows={4}
                  value={editSlicesText}
                  onChange={(e) => setEditSlicesText(e.target.value)}
                  placeholder="slice-1 | Core parser | src/parser.py, tests/test_parser.py"
                />
              </div>
              <div className="contract-edit-modal-footer">
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => setEditingContract(false)}
                >
                  Cancel
                </button>
                <button type="submit">Save Contract</button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
