"use client";

import { missionTitle, shortMissionId } from "../../../../lib/mission-status";
import type { MissionRecord } from "../../../../lib/types";

export interface MissionHeaderTitleProps {
  mission: MissionRecord;
  editingName: boolean;
  setEditingName: React.Dispatch<React.SetStateAction<boolean>>;
  nameInput: string;
  setNameInput: React.Dispatch<React.SetStateAction<string>>;
  nameSaving: boolean;
  nameInputRef: React.RefObject<HTMLInputElement | null>;
  startEditName: () => void;
  saveName: () => Promise<void>;
}

export function MissionHeaderTitle({
  mission,
  editingName,
  setEditingName,
  nameInput,
  setNameInput,
  nameSaving,
  nameInputRef,
  startEditName,
  saveName,
}: MissionHeaderTitleProps) {
  // Operator-set name first, then the contract title / prompt, so the
  // heading is never just a truncated id.
  const meta = (mission.metadata as Record<string, unknown> | undefined) ?? {};
  const missionName =
    String(meta.operator_name ?? meta.name ?? "").trim() || missionTitle(mission);
  const isFallbackRoute = meta.source === "fallback";

  return (
    <span className="mission-name-edit-wrap">
      {editingName ? (
        /* Edit mode */
        <>
          <input
            ref={nameInputRef}
            type="text"
            className="mission-name-input"
            value={nameInput}
            maxLength={120}
            aria-label="Mission name"
            onChange={(e) => setNameInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") void saveName();
              if (e.key === "Escape") setEditingName(false);
            }}
            onBlur={() => void saveName()}
          />
          <button
            type="button"
            className="mission-name-edit-btn"
            aria-label="Cancel editing"
            onMouseDown={(e) => {
              e.preventDefault();
              setEditingName(false);
            }}
            onClick={() => setEditingName(false)}
          >
            {"\u2715"}
          </button>
        </>
      ) : (
        /* Display mode */
        <>
          {missionName ? (
            <>
              <span>{missionName}</span>{" "}
              <span
                className="mono-id mission-heading-id"
                style={{ marginLeft: "0.45rem" }}
              >
                {shortMissionId(mission.mission_id)}
              </span>

              {isFallbackRoute && (
                <span
                  className="status-badge error"
                  role="alert"
                  aria-live="polite"
                  style={{ marginLeft: "1rem", verticalAlign: "middle" }}
                  title="Mission generated via LLM fallback route due to provider outage."
                >
                  {"\u26A0\uFE0F"} FALLBACK ROUTE
                </span>
              )}
            </>
          ) : (
            <>
              Mission{" "}
              <span className="mono-id">
                {mission.mission_id.slice(0, 12)}
                {"\u2026"}
              </span>

              {isFallbackRoute && (
                <span
                  className="status-badge error"
                  role="alert"
                  aria-live="polite"
                  style={{ marginLeft: "1rem", verticalAlign: "middle" }}
                  title="Mission generated via LLM fallback route due to provider outage."
                >
                  {"\u26A0\uFE0F"} FALLBACK ROUTE
                </span>
              )}
            </>
          )}
          <button
            type="button"
            className="mission-name-edit-btn"
            aria-label="Edit mission name"
            title="Click to rename this mission"
            onClick={startEditName}
          >
            {nameSaving ? "\u2026" : "\u270E"}
          </button>
        </>
      )}
    </span>
  );
}
