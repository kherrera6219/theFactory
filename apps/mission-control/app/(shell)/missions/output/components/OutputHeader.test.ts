import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) =>
    React.createElement("a", { href, ...rest }, children),
}));

import type { MissionBuildArtifactRecord, MissionRecord } from "../../../../lib/types";
import { OutputHeader } from "./OutputHeader";

const SAMPLE_ARTIFACT: MissionBuildArtifactRecord = {
  artifact_id: "art-1",
  mission_id: "mission-1",
  artifact_type: "source_bundle_package",
  stage: "delivery",
  status: "generated",
  storage_backend: "db",
  storage_ref: "ref-1",
  digest_sha256: "abc123",
  size_bytes: 12,
  created_at: "2026-12-13T00:00:00Z",
  updated_at: "2026-12-13T00:00:00Z",
  artifact_text: "## FILE main.py\nprint(1)\n",
  manifest: {},
  verification: {},
  build_log: "",
};

const COMPLETE_MISSION: MissionRecord = {
  mission_id: "mission-1",
  state: "COMPLETE",
  prompt: "Build feature",
  requested_target_language: "python",
  metadata: {},
  created_at: "2026-12-13T00:00:00Z",
};

const BLOCKED_MISSION: MissionRecord = {
  ...COMPLETE_MISSION,
  state: "RUNTIME_QC",
  metadata: {
    last_chain_event_type: "MISSION_COMPLETION_BLOCKED",
    chain_trace: [
      {
        event_type: "MISSION_COMPLETION_BLOCKED",
        details: { gate: "runtime_qc", reason: "QC failed" },
      },
    ],
  },
};

describe("OutputHeader", () => {
  it("disables Accept Code while loading, blocked, or missing artifact text", () => {
    const baseProps = {
      missionId: "mission-1",
      mission: COMPLETE_MISSION,
      generatedCodeArtifact: SAMPLE_ARTIFACT,
      loading: false,
      onCopy: () => {},
      copied: false,
      accepted: false,
      accepting: false,
      onAccept: () => {},
    };

    const loadingHtml = renderToStaticMarkup(
      React.createElement(OutputHeader, { ...baseProps, loading: true }),
    );
    expect(loadingHtml).toMatch(/<button[^>]*disabled=""[^>]*>Accept Code<\/button>/);

    const blockedHtml = renderToStaticMarkup(
      React.createElement(OutputHeader, { ...baseProps, mission: BLOCKED_MISSION }),
    );
    expect(blockedHtml).toMatch(/<button[^>]*disabled=""[^>]*>Accept Code<\/button>/);

    const emptyHtml = renderToStaticMarkup(
      React.createElement(OutputHeader, {
        ...baseProps,
        generatedCodeArtifact: { ...SAMPLE_ARTIFACT, artifact_text: "" },
      }),
    );
    expect(emptyHtml).toMatch(/<button[^>]*disabled=""[^>]*>Accept Code<\/button>/);

    const readyHtml = renderToStaticMarkup(React.createElement(OutputHeader, baseProps));
    expect(readyHtml).toMatch(/<button[^>]*>Accept Code<\/button>/);
    expect(readyHtml).not.toMatch(/<button[^>]*disabled=""[^>]*>Accept Code<\/button>/);
    expect(readyHtml).toContain("artifact_type=source_bundle_package");
  });
});
