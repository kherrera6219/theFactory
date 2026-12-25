"use client";

import { Panel } from "../../../components/panel";
import { SystemMessage } from "../../../components/status";
import { isElectron } from "../../../lib/electron-bridge";

interface SystemMaintenancePanelProps {
  versionTitle: string;
  maintenanceTitle: string;
  appVersion: string | null;
  maintenanceLoading: boolean;
  maintenanceMessage: string | null;
  maintenanceError: string | null;
  onCreateDiagnostics: () => void;
  onTriggerBackup: () => void;
  onOfflineDiagnostics: () => void;
}

export function SystemMaintenancePanel({
  versionTitle,
  maintenanceTitle,
  appVersion,
  maintenanceLoading,
  maintenanceMessage,
  maintenanceError,
  onCreateDiagnostics,
  onTriggerBackup,
  onOfflineDiagnostics,
}: SystemMaintenancePanelProps) {
  return (
    <>
      <Panel title={versionTitle}>
        <div className="filters-grid">
          <div>
            <p className="eyebrow">Current version</p>
            <p className="mono-id">
              {isElectron()
                ? (appVersion ?? "…")
                : (process.env.NEXT_PUBLIC_APP_VERSION ?? "2.2.0")}
            </p>
          </div>
        </div>
        <p className="help-text mt-3">
          Updates are delivered via the <strong>theFactory Mission Control</strong> Windows installer.
          Download the latest installer from your release channel and run it to upgrade.
        </p>
      </Panel>

      <Panel title={maintenanceTitle}>
        <p className="help-text">
          Enterprise tools for data resilience and diagnostics. Export system state for support or
          trigger a full backup of all factory database volumes.
        </p>
        <div className="inline-actions">
          <button
            type="button"
            className="secondary-button"
            onClick={onCreateDiagnostics}
            disabled={maintenanceLoading}
          >
            {maintenanceLoading ? "Processing…" : "Export diagnostic bundle"}
          </button>
          <button
            type="button"
            className="secondary-button"
            onClick={onTriggerBackup}
            disabled={maintenanceLoading}
          >
            {maintenanceLoading ? "Processing…" : "Run full stateful backup"}
          </button>
          {isElectron() && (
            <button
              type="button"
              className="secondary-button"
              onClick={onOfflineDiagnostics}
              disabled={maintenanceLoading}
            >
              {maintenanceLoading ? "Processing…" : "Generate offline diagnostics"}
            </button>
          )}
        </div>
        {maintenanceMessage && (
          <SystemMessage tone="success" title="Maintenance complete">
            {maintenanceMessage}
          </SystemMessage>
        )}
        {maintenanceError && (
          <SystemMessage tone="critical" title="Maintenance failed">
            {maintenanceError}
          </SystemMessage>
        )}
      </Panel>
    </>
  );
}
