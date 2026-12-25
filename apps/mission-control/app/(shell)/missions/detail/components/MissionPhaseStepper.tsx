"use client";

import { Panel } from "../../../../components/panel";
import { Tooltip } from "../../../../components/tooltip";
import { GLOSSARY } from "../../../../lib/glossary";
import type { MissionRecord } from "../../../../lib/types";

export interface MissionPhaseStepperProps {
  mission: MissionRecord | null;
  loading: boolean;
  phases: readonly string[];
  phaseIndex: number;
  phaseStepperTitle: string;
  phaseStepperAriaLabel: string;
  activePhaseElapsedLabel: string | null;
}

export function MissionPhaseStepper({
  mission,
  loading,
  phases,
  phaseIndex,
  phaseStepperTitle,
  phaseStepperAriaLabel,
  activePhaseElapsedLabel,
}: MissionPhaseStepperProps) {
  if (!mission && loading) {
    return (
      <Panel title="Mission Phase Stepper">
        <p className="muted">Loading mission phase timeline…</p>
      </Panel>
    );
  }

  return (
    <Panel title={phaseStepperTitle}>
      <ol className="phase-stepper" aria-label={phaseStepperAriaLabel}>
        {phases.map((phase, index) => {
          const isFinishedMission =
            mission?.state === "COMPLETE" && index === phaseIndex;
          const complete = index < phaseIndex || isFinishedMission;
          const active = index === phaseIndex && !isFinishedMission;
          const glossaryEntry =
            GLOSSARY[phase.toUpperCase().replace(/\s/g, "_")] ?? GLOSSARY[phase];

          return (
            <li
              key={phase}
              className={`phase-step ${complete ? "complete" : ""} ${active ? "active" : ""}`}
              aria-current={active ? "step" : undefined}
            >
              <span
                className="phase-marker"
                aria-label={complete ? "Completed" : active ? "Active" : "Pending"}
              >
                {complete ? "\u2713" : active ? "\u25CF" : "\u25CB"}
              </span>
              {glossaryEntry ? (
                <Tooltip content={glossaryEntry.definition} side="bottom">
                  <span className="phase-name">{phase}</span>
                </Tooltip>
              ) : (
                <span className="phase-name">{phase}</span>
              )}
              {active && activePhaseElapsedLabel && (
                <span
                  className="phase-elapsed-badge"
                  title="Elapsed time in current phase"
                >
                  {activePhaseElapsedLabel}
                </span>
              )}
            </li>
          );
        })}
      </ol>
    </Panel>
  );
}
