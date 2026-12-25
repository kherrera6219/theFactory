"use client";

import { Panel } from "../../../components/panel";
import { EmptyState, StatusBadge, SystemMessage } from "../../../components/status";
import { isElectron } from "../../../lib/electron-bridge";
import { formatDateTime } from "../../../lib/format";
import { MODEL_OPTIONS, modelOptionFor, type ModelOption } from "../model-options";
import {
  AGENT_SLOT_PATTERN,
  describeVaultStatus,
  vaultStatusTone,
  type SlotRow,
} from "./types";

interface VaultSlotsPanelProps {
  title: string;
  rows: SlotRow[];
  filteredRows: SlotRow[];
  hasAnyKeyData: boolean;
  selectedSlotId: string;
  selectedSlot: SlotRow | null;
  selectedModel: ModelOption["model"];
  onSelectModel: (model: ModelOption["model"]) => void;
  slotSearch: string;
  onSlotSearchChange: (value: string) => void;
  slotSecretInput: string;
  onSlotSecretInputChange: (value: string) => void;
  applyToAllAgents: boolean;
  onApplyToAllAgentsChange: (checked: boolean) => void;
  slotLoading: boolean;
  slotMessage: string | null;
  slotError: string | null;
  orchestratorOffline: boolean;
  editPanelOpen: boolean;
  onRefresh: () => void;
  onOpenEditPanel: (slotId: string) => void;
  onCloseEditPanel: () => void;
  onSave: () => void;
  onTest: () => void;
  onClear: () => void;
}

export function VaultSlotsPanel({
  title,
  rows,
  filteredRows,
  hasAnyKeyData,
  selectedSlotId,
  selectedSlot,
  selectedModel,
  onSelectModel,
  slotSearch,
  onSlotSearchChange,
  slotSecretInput,
  onSlotSecretInputChange,
  applyToAllAgents,
  onApplyToAllAgentsChange,
  slotLoading,
  slotMessage,
  slotError,
  orchestratorOffline,
  editPanelOpen,
  onRefresh,
  onOpenEditPanel,
  onCloseEditPanel,
  onSave,
  onTest,
  onClear,
}: VaultSlotsPanelProps) {
  const selectedModelOption = modelOptionFor(selectedModel);
  const selectedSlotCanChooseModel = Boolean(selectedSlot?.slotId.startsWith("AGENT-"));
  const vaultColumnWidths = hasAnyKeyData
    ? ["30%", "10%", "16%", "10%", "14%", "10%", "10%", "10%"]
    : ["30%", "10%", "16%", "10%", "10%"];

  return (
    <>
      <Panel
        title={title}
        description={
          isElectron()
            ? "Each key is encrypted at rest in the local OS vault and injected at runtime only."
            : "Browser preview: API keys for the desktop app live in the encrypted Windows vault inside %APPDATA% and appear as Missing here when opened in a standalone browser."
        }
        actions={
          <button type="button" className="secondary-button" onClick={onRefresh}>
            Refresh
          </button>
        }
      >
        {slotError && !orchestratorOffline && (
          <SystemMessage tone="critical" title="Vault metadata could not be loaded">
            {slotError}
          </SystemMessage>
        )}
        <p className="help-text">
          Provider and GitHub keys are stored server-side in the configured vault backend and never
          returned in plaintext. Click <strong>Configure</strong> on any row to set or rotate a key.
        </p>

        <input
          type="search"
          className="table-search full-width mb-3"
          placeholder="Filter by slot ID, provider, or model…"
          aria-label="Search vault slots"
          value={slotSearch}
          onChange={(e) => onSlotSearchChange(e.target.value)}
        />

        <div
          className="table-wrap table-scroll-x"
          role="region"
          // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- Scrollable region must be keyboard-focusable (WCAG 2.1.1 / axe scrollable-region-focusable).
          tabIndex={0}
          aria-label="Scrollable API key vault slots table"
        >
          <table className="data-table vault-table">
            <caption className="sr-only">Vault slots for all agents and operator integrations.</caption>
            <colgroup>
              {vaultColumnWidths.map((width, index) => (
                <col key={`${width}-${index}`} style={{ width }} />
              ))}
            </colgroup>
            <thead>
              <tr>
                <th scope="col">Slot ID</th>
                <th scope="col">Provider</th>
                <th scope="col">Model</th>
                <th scope="col">Status</th>
                {hasAnyKeyData && <th scope="col">Masked</th>}
                {hasAnyKeyData && <th scope="col">Last rotated</th>}
                {hasAnyKeyData && <th scope="col">Expires</th>}
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {filteredRows.map((row) => (
                <tr
                  key={row.slotId}
                  className={row.slotId === selectedSlotId ? "vault-row--selected" : undefined}
                >
                  <td className="mono-id text-ellipsis-cell">{row.slotId}</td>
                  <td>{row.provider}</td>
                  <td className="text-ellipsis-cell">{row.model}</td>
                  <td>
                    <StatusBadge tone={vaultStatusTone(row.status)}>
                      {describeVaultStatus(row.status)}
                    </StatusBadge>
                  </td>
                  {hasAnyKeyData && (
                    <td className="vault-cell-masked">{row.maskedPreview ?? "—"}</td>
                  )}
                  {hasAnyKeyData && (
                    <td className="vault-cell-date">
                      {row.lastRotatedAt ? formatDateTime(row.lastRotatedAt) : "—"}
                    </td>
                  )}
                  {hasAnyKeyData && (
                    <td className="vault-cell-date">
                      {row.expiresAt ? formatDateTime(row.expiresAt) : "—"}
                    </td>
                  )}
                  <td>
                    <button
                      type="button"
                      className="secondary-button"
                      onClick={() => onOpenEditPanel(row.slotId)}
                    >
                      Configure
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>

      {editPanelOpen && (
        <Panel
          id="vault-edit-panel"
          title={selectedSlot ? `Configure: ${selectedSlot.slotId}` : "Configure vault slot"}
          actions={
            <button type="button" className="secondary-button" onClick={onCloseEditPanel}>
              Close
            </button>
          }
        >
          {!selectedSlot && (
            <EmptyState title="No vault slot selected" compact>
              Click Configure on a row in the table above.
            </EmptyState>
          )}
          {selectedSlot && (
            <>
              <ul className="summary-list">
                <li><strong>Slot</strong><span>{selectedSlot.slotId}</span></li>
                <li>
                  <strong>Provider</strong>
                  <span>{selectedSlotCanChooseModel ? selectedModelOption.provider : selectedSlot.provider}</span>
                </li>
                <li>
                  <strong>Model</strong>
                  <span>{selectedSlotCanChooseModel ? selectedModelOption.model : selectedSlot.model}</span>
                </li>
                <li>
                  <strong>Status</strong>
                  <span>
                    <StatusBadge tone={vaultStatusTone(selectedSlot.status)}>
                      {describeVaultStatus(selectedSlot.status)}
                    </StatusBadge>
                  </span>
                </li>
                <li><strong>Expires</strong><span>{selectedSlot.expiresAt ? formatDateTime(selectedSlot.expiresAt) : "n/a"}</span></li>
                <li><strong>Rotation due</strong><span>{selectedSlot.rotationDue ? "Yes" : "No"}</span></li>
              </ul>
              {selectedSlotCanChooseModel && (
                <label htmlFor="vault-model" className="field-label-block">
                  Model
                  <select
                    id="vault-model"
                    className="field-control-spaced"
                    value={selectedModel}
                    onChange={(event) => onSelectModel(modelOptionFor(event.target.value).model)}
                  >
                    {MODEL_OPTIONS.map((option) => (
                      <option key={option.model} value={option.model}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              {selectedSlotCanChooseModel && (
                <p className="help-text mt-2">
                  {selectedModelOption.provider} / {selectedModelOption.endpoint} / effort {selectedModelOption.effort}
                </p>
              )}
              {selectedSlotCanChooseModel && selectedModel === "gemini-4-argon" && (
                <div className="warning-box vault-argon-warning" role="alert">
                  <span className="vault-argon-text">
                    Global override <code>gemini-4-argon</code> disables Gemini 4 Tiered routing (13 Carbon / 38 Neon / 7 Helium / 12 Hydrogen).
                  </span>
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={() => onSelectModel(modelOptionFor("gemini-4-tiered").model)}
                  >
                    Switch to Gemini 4 Tiered
                  </button>
                </div>
              )}
              <label htmlFor="vault-secret" className="field-label-block">
                New secret
              </label>
              <input
                id="vault-secret"
                type="password"
                className="field-control-spaced"
                value={slotSecretInput}
                onChange={(event) => onSlotSecretInputChange(event.target.value)}
                autoComplete="off"
                placeholder={
                  selectedSlotCanChooseModel && (selectedSlot.status === "set" || selectedSlot.status === "expiring")
                    ? "Leave blank to keep saved key, or paste a new secret"
                    : `Paste new secret for ${selectedSlot.slotId}`
                }
              />
              {AGENT_SLOT_PATTERN.test(selectedSlot.slotId) ? (
                <label className="inline-toggle toggle-flush">
                  <input
                    type="checkbox"
                    checked={applyToAllAgents}
                    onChange={(event) => onApplyToAllAgentsChange(event.target.checked)}
                  />{" "}
                  Apply this key to all{" "}
                  {rows.filter((row) => AGENT_SLOT_PATTERN.test(row.slotId)).length} agent slots
                </label>
              ) : null}
              <div className="inline-actions inline-actions--spaced">
                <button type="button" onClick={onSave} disabled={slotLoading}>
                  {slotLoading ? "Saving…" : "Save"}
                </button>
                <button type="button" className="secondary-button" onClick={onTest} disabled={slotLoading}>
                  Test
                </button>
                <button type="button" className="secondary-button" onClick={onClear} disabled={slotLoading}>
                  Clear
                </button>
              </div>
            </>
          )}
          {slotMessage && (
            <SystemMessage tone="success" title="Vault updated">
              {slotMessage}
            </SystemMessage>
          )}
          {slotError && editPanelOpen && (
            <SystemMessage tone="critical" title="Vault action failed">
              {slotError}
            </SystemMessage>
          )}
        </Panel>
      )}
    </>
  );
}
