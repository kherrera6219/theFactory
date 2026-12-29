"use client";

import { useEffect, useState } from "react";

import { Panel } from "../../../components/panel";
import { StatusBadge, SystemMessage } from "../../../components/status";
import { isElectron } from "../../../lib/electron-bridge";
import { useNightshiftI18n } from "../../../lib/i18n-slices/nightshift-runtime";
import type { OperationsSummary } from "../../../lib/types";

type DesktopRuntimeKind = "external-docker" | "embedded-wsl2";
type DesktopTopologyProfile = "full" | "company-lite";

type DesktopRuntimeConfigPayload = {
  runtimeKind: DesktopRuntimeKind;
  topologyProfile: DesktopTopologyProfile;
  ramEstimate?: {
    estimatedIdleRamGb: number;
    composeMemCeilingGb: number;
    activeDatabases: string[];
    sleepingDatabases: string[];
  };
};

type RuntimeElectronApi = {
  getRuntimeConfig?: () => Promise<DesktopRuntimeConfigPayload | null>;
  setRuntimeConfig?: (config: {
    runtimeKind?: DesktopRuntimeKind;
    topologyProfile?: DesktopTopologyProfile;
  }) => Promise<DesktopRuntimeConfigPayload | null>;
};

function runtimeBridge(): RuntimeElectronApi | null {
  if (!isElectron() || typeof window === "undefined") return null;
  return (window.electronAPI as unknown as RuntimeElectronApi | undefined) ?? null;
}

export function RuntimeEnginePanel({
  runtimeSummary,
}: {
  runtimeSummary: OperationsSummary | null;
}) {
  const { tn } = useNightshiftI18n();
  const isCompanyLiteSummary = String(runtimeSummary?.topology_mode ?? "") === "company-lite";
  const [runtimeKind, setRuntimeKind] = useState<DesktopRuntimeKind>("external-docker");
  const [topologyProfile, setTopologyProfile] = useState<DesktopTopologyProfile>(
    isCompanyLiteSummary ? "company-lite" : "full",
  );
  const [saving, setSaving] = useState(false);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);

  useEffect(() => {
    if (isCompanyLiteSummary) {
      setTopologyProfile("company-lite");
    }
    const bridge = runtimeBridge();
    if (!bridge?.getRuntimeConfig) return;
    void bridge
      .getRuntimeConfig()
      .then((cfg) => {
        if (!cfg) return;
        setRuntimeKind(cfg.runtimeKind);
        setTopologyProfile(cfg.topologyProfile);
      })
      .catch(() => {});
  }, [isCompanyLiteSummary]);

  async function updateSelection(next: {
    runtimeKind?: DesktopRuntimeKind;
    topologyProfile?: DesktopTopologyProfile;
  }) {
    const bridge = runtimeBridge();
    const effEngine = next.runtimeKind ?? runtimeKind;
    const effProfile = next.topologyProfile ?? topologyProfile;
    setRuntimeKind(effEngine);
    setTopologyProfile(effProfile);
    if (!bridge?.setRuntimeConfig) {
      setSavedNotice(
        tn("runtime.savedNotice", {
          engine: effEngine,
          profile: effProfile,
        }),
      );
      return;
    }
    setSaving(true);
    try {
      const updated = await bridge.setRuntimeConfig(next);
      if (updated) {
        setRuntimeKind(updated.runtimeKind);
        setTopologyProfile(updated.topologyProfile);
      }
      setSavedNotice(
        tn("runtime.savedNotice", {
          engine: updated?.runtimeKind ?? effEngine,
          profile: updated?.topologyProfile ?? effProfile,
        }),
      );
    } finally {
      setSaving(false);
    }
  }

  return (
    <Panel title={tn("runtime.panelTitle")} description={tn("runtime.panelDesc")}>
      <div className="runtime-selector-grid">
        <div
          className={`runtime-option-card ${
            topologyProfile === "full" ? "runtime-option-card--active" : ""
          }`}
        >
          <div className="panel-title-row">
            <strong>{tn("runtime.profileFull")}</strong>
            <StatusBadge tone={topologyProfile === "full" ? "healthy" : "neutral"}>
              {topologyProfile === "full" ? "Selected" : "Option"}
            </StatusBadge>
          </div>
          <p className="help-text">
            PostgreSQL, PgBouncer, Redis, Qdrant, Milvus, Neo4j, SeaweedFS.
          </p>
          <button
            type="button"
            className={topologyProfile === "full" ? "primary-button" : "secondary-button"}
            disabled={saving}
            aria-pressed={topologyProfile === "full"}
            onClick={() => void updateSelection({ topologyProfile: "full" })}
          >
            {tn("runtime.profileFull")}
          </button>
        </div>

        <div
          className={`runtime-option-card ${
            topologyProfile === "company-lite" ? "runtime-option-card--active" : ""
          }`}
        >
          <div className="panel-title-row">
            <strong>{tn("runtime.profileLite")}</strong>
            <StatusBadge tone={topologyProfile === "company-lite" ? "info" : "neutral"}>
              {topologyProfile === "company-lite" ? "Selected" : "Saves ~2.6 GB RAM"}
            </StatusBadge>
          </div>
          <p className="help-text">
            Sleeps Milvus, Neo4j, and SeaweedFS; keeps Qdrant vectors &amp; local .artifact-store.
          </p>
          <button
            type="button"
            className={topologyProfile === "company-lite" ? "primary-button" : "secondary-button"}
            disabled={saving}
            aria-pressed={topologyProfile === "company-lite"}
            onClick={() => void updateSelection({ topologyProfile: "company-lite" })}
          >
            {tn("runtime.profileLite")}
          </button>
        </div>
      </div>

      {isElectron() && (
        <div className="inline-actions inline-actions--wrap" role="group" aria-label={tn("runtime.engineLabel")}>
          <button
            type="button"
            className={runtimeKind === "external-docker" ? "primary-button" : "secondary-button"}
            disabled={saving}
            aria-pressed={runtimeKind === "external-docker"}
            onClick={() => void updateSelection({ runtimeKind: "external-docker" })}
          >
            {tn("runtime.engineExternal")}
          </button>
          <button
            type="button"
            className={runtimeKind === "embedded-wsl2" ? "primary-button" : "secondary-button"}
            disabled={saving}
            aria-pressed={runtimeKind === "embedded-wsl2"}
            onClick={() => void updateSelection({ runtimeKind: "embedded-wsl2" })}
          >
            {tn("runtime.engineEmbedded")}
          </button>
        </div>
      )}

      <p className="help-text mt-3">{tn("runtime.cliHint")}</p>

      {savedNotice && (
        <SystemMessage tone="info" title="Runtime configuration updated">
          {savedNotice}
        </SystemMessage>
      )}
    </Panel>
  );
}
