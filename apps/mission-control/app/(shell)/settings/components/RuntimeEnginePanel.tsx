"use client";

import { useEffect, useRef, useState } from "react";

import { Panel } from "../../../components/panel";
import { StatusBadge, SystemMessage } from "../../../components/status";
import {
  isElectron,
  type DesktopRuntimeConfigUpdate,
  type DesktopRuntimeKind,
  type DesktopTopologyProfile,
} from "../../../lib/electron-bridge";
import { useNightshiftI18n } from "../../../lib/i18n-slices/nightshift-runtime";
import type { OperationsSummary } from "../../../lib/types";
import { useCompanyUi } from "../../../lib/i18n-slices/company-ui";

function runtimeBridge() {
  if (!isElectron() || typeof window === "undefined") return null;
  return window.electronAPI ?? null;
}

export function RuntimeEnginePanel({
  runtimeSummary,
}: {
  runtimeSummary: OperationsSummary | null;
}) {
  const ui = useCompanyUi();
  const { tn } = useNightshiftI18n();
  const isCompanyLiteSummary = String(runtimeSummary?.topology_mode ?? "") === "company-lite";
  const [runtimeKind, setRuntimeKind] = useState<DesktopRuntimeKind>("external-docker");
  const [topologyProfile, setTopologyProfile] = useState<DesktopTopologyProfile>(
    isCompanyLiteSummary ? "company-lite" : "full",
  );
  const [embeddedAvailable, setEmbeddedAvailable] = useState(false);
  const [saving, setSaving] = useState(false);
  const [canPersist, setCanPersist] = useState(false);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const requestGenRef = useRef(0);

  useEffect(() => {
    let cancelled = false;
    const gen = ++requestGenRef.current;
    if (isCompanyLiteSummary) {
      setTopologyProfile("company-lite");
    }
    const bridge = runtimeBridge();
    const supportsPersistence = Boolean(bridge?.setRuntimeConfig);
    setCanPersist(supportsPersistence);
    setLoadError(null);
    if (!bridge?.getRuntimeConfig) return;
    void bridge
      .getRuntimeConfig()
      .then((cfg) => {
        if (cancelled || gen !== requestGenRef.current || !cfg) return;
        setRuntimeKind(cfg.runtimeKind);
        setTopologyProfile(cfg.topologyProfile);
        setEmbeddedAvailable(cfg.embeddedEngineAvailable === true);
      })
      .catch((err) => {
        if (cancelled || gen !== requestGenRef.current) return;
        setLoadError(
          err instanceof Error
            ? err.message
            : ui("Failed to load runtime configuration from the desktop shell."),
        );
      });
    return () => {
      cancelled = true;
    };
  }, [isCompanyLiteSummary, ui]);

  async function updateSelection(next: DesktopRuntimeConfigUpdate) {
    const bridge = runtimeBridge();
    if (!bridge?.setRuntimeConfig) {
      return;
    }
    const gen = ++requestGenRef.current;
    const effEngine = next.runtimeKind ?? runtimeKind;
    const effProfile = next.topologyProfile ?? topologyProfile;
    setSaving(true);
    setSavedNotice(null);
    setSaveError(null);
    setLoadError(null);
    try {
      const updated = await bridge.setRuntimeConfig(next);
      if (gen !== requestGenRef.current) return;
      if (!updated) {
        setSaveError(ui("Runtime preference was not saved by the desktop shell."));
        return;
      }
      setRuntimeKind(updated.runtimeKind);
      setTopologyProfile(updated.topologyProfile);
      if (typeof updated.embeddedEngineAvailable === "boolean") {
        setEmbeddedAvailable(updated.embeddedEngineAvailable);
      }
      setSavedNotice(
        tn("runtime.savedNotice", {
          engine: updated.runtimeKind ?? effEngine,
          profile: updated.topologyProfile ?? effProfile,
        }),
      );
    } catch (err) {
      if (gen !== requestGenRef.current) return;
      setSaveError(
        err instanceof Error ? err.message : ui("Failed to save runtime configuration."),
      );
    } finally {
      if (gen === requestGenRef.current) {
        setSaving(false);
      }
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
              {topologyProfile === "full" ? (canPersist ? ui("Selected") : ui("Detected")) : ui("Option")}
            </StatusBadge>
          </div>
          <p className="help-text">
            PostgreSQL, PgBouncer, Redis, Qdrant, Milvus, Neo4j, SeaweedFS.
          </p>
          <button
            type="button"
            className={topologyProfile === "full" ? "primary-button" : "secondary-button"}
            disabled={saving || !canPersist}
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
              {topologyProfile === "company-lite"
                ? canPersist
                  ? ui("Selected")
                  : ui("Detected")
                : ui("Saves ~2.6 GB RAM")}
            </StatusBadge>
          </div>
          <p className="help-text">
            {ui("Sleeps Milvus, Neo4j, and SeaweedFS; keeps Qdrant vectors & local .artifact-store.")}
          </p>
          <button
            type="button"
            className={topologyProfile === "company-lite" ? "primary-button" : "secondary-button"}
            disabled={saving || !canPersist}
            aria-pressed={topologyProfile === "company-lite"}
            onClick={() => void updateSelection({ topologyProfile: "company-lite" })}
          >
            {tn("runtime.profileLite")}
          </button>
        </div>
      </div>

      {canPersist && (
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
            disabled={saving || !embeddedAvailable}
            aria-pressed={runtimeKind === "embedded-wsl2"}
            onClick={() => void updateSelection({ runtimeKind: "embedded-wsl2" })}
          >
            {tn("runtime.engineEmbedded")}
          </button>
          {!embeddedAvailable && (
            <p className="help-text">{tn("runtime.engineEmbeddedUnavailable")}</p>
          )}
        </div>
      )}

      {!canPersist && (
        <p className="help-text mt-3">
          {ui(
            "Read-only on web deployments: detected topology is {0}. Switch profiles using the CLI command below and restart the stack.",
            topologyProfile === "company-lite" ? "company-lite" : "full",
          )}
        </p>
      )}

      <p className="help-text mt-3">{tn("runtime.cliHint")}</p>

      {loadError && (
        <SystemMessage tone="critical" title={ui("Runtime configuration unavailable")}>
          {loadError}
        </SystemMessage>
      )}

      {saveError && (
        <SystemMessage tone="critical" title={ui("Runtime configuration not saved")}>
          {saveError}
        </SystemMessage>
      )}

      {savedNotice && (
        <SystemMessage tone="info" title={ui("Runtime configuration updated")}>
          {savedNotice}
        </SystemMessage>
      )}
    </Panel>
  );
}
