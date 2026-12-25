"use client";

import { Panel } from "../../../components/panel";
import { SystemMessage } from "../../../components/status";
import { MODEL_OPTIONS, type ModelOption } from "../model-options";
import type { VaultSlotRecord } from "./types";

interface PrimaryProviderPanelProps {
  title: string;
  activeLlmRouteSlot: VaultSlotRecord | null;
  routeSaving: boolean;
  routeMessage: string | null;
  routeError: string | null;
  onSelectRoute: (option: ModelOption) => void;
}

export function PrimaryProviderPanel({
  title,
  activeLlmRouteSlot,
  routeSaving,
  routeMessage,
  routeError,
  onSelectRoute,
}: PrimaryProviderPanelProps) {
  return (
    <Panel title={title}>
      <p className="help-text">
        Choose a role-tiered preset (<strong>Gemini 4 Tiered</strong>, <strong>OpenAI Tiered</strong>,
        or <strong>Claude Tiered</strong>) to automatically match model tiers to each of the 70 agents
        (<strong>T1 Flagship</strong> for executive/security/compliance/RQCA/design/architect/review/privacy/validator/Pod E lead;{" "}
        <strong>T2 Advanced</strong> for specialists/PM/managers/testing/DB/SRE/game/legacy;{" "}
        <strong>T3 Production</strong> for platform/a11y/i18n/mobile/integration/VB/Pascal;{" "}
        <strong>T4 Economy</strong> for pod audits/knowledge/docs/VC/deploy/ops — with automatic flagship
        escalation on complex or failing pod audits). Individual per-agent overrides in Section 2 always
        take precedence (<strong>Custom</strong> mode).
      </p>
      <div className="inline-actions inline-actions--wrap inline-actions--mb-sm" role="group" aria-label="Tiered routing presets">
        {MODEL_OPTIONS.filter((option) => option.tier === "Preset").map((option) => {
          const isActive =
            activeLlmRouteSlot?.provider === option.provider && activeLlmRouteSlot?.model === option.model;
          return (
            <button
              key={option.model}
              type="button"
              className={`${isActive ? "primary-button" : "secondary-button"} provider-option-btn`}
              disabled={routeSaving}
              aria-pressed={isActive}
              onClick={() => onSelectRoute(option)}
            >
              <span>
                {option.label}
                {isActive ? " (active)" : ""}
              </span>
              <span className="provider-option-endpoint">{option.endpoint}</span>
            </button>
          );
        })}
      </div>
      <div className="inline-actions inline-actions--wrap" role="group" aria-label="Primary LLM provider selection">
        {MODEL_OPTIONS.filter((option) => option.tier !== "Preset").map((option) => {
          const isActive =
            activeLlmRouteSlot?.provider === option.provider && activeLlmRouteSlot?.model === option.model;
          return (
            <button
              key={option.model}
              type="button"
              className={`${isActive ? "primary-button" : "secondary-button"} provider-option-btn`}
              disabled={routeSaving}
              aria-pressed={isActive}
              onClick={() => onSelectRoute(option)}
            >
              <span>
                {option.label}
                {isActive ? " (active)" : ""}
              </span>
              <span className="provider-option-endpoint">{option.endpoint}</span>
            </button>
          );
        })}
      </div>
      <p className="help-text">
        {activeLlmRouteSlot
          ? `Current selection: ${activeLlmRouteSlot.provider} / ${activeLlmRouteSlot.model}.`
          : "No vault override set — using the runtime's .env default."}
      </p>
      <p className="help-text">
        Opt-in evidence recommendations remain advisory only: manual selection above always takes
        precedence and thin or policy-excluded providers never auto-switch your active route.
      </p>
      {routeMessage && (
        <SystemMessage tone="success" title="Primary provider updated">
          {routeMessage}
        </SystemMessage>
      )}
      {routeError && (
        <SystemMessage tone="critical" title="Unable to update primary provider">
          {routeError}
        </SystemMessage>
      )}
    </Panel>
  );
}
