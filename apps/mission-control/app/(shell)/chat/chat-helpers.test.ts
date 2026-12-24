import { describe, expect, it } from "vitest";
import {
  buildClarificationPrompt,
  buildSelectedClarificationAnswersText,
  continuationPromptText,
  emptySowFields,
  hasRecoverableContinuationBaseline,
} from "./chat-helpers";
import type { DisplayFeatureContract } from "./chat-types";

describe("PM Studio clarification helpers (Phase 5)", () => {
  const baseContract: DisplayFeatureContract = {
    title: "Modern Snake Game",
    languages: "TypeScript",
    scope: "Build a responsive Snake game.",
    estimatedDuration: "10–15 min factory time",
    ...emptySowFields(),
    launchPrompt: "Build Snake game",
  };

  it("populates structured clarification items with recommended default and options", () => {
    const prompt = buildClarificationPrompt(
      ["What visual style should we use? (Recommended default: Modern neon arcade)"],
      baseContract,
      [
        {
          id: "q1",
          question: "What visual style should we use?",
          recommended_default: "Modern neon arcade",
          options: ["Modern neon arcade", "Retro pixel art", "Minimalist flat"],
          impact: "Defines UI styling and assets.",
        },
      ],
    );
    expect(prompt.structured).toBeDefined();
    expect(prompt.structured?.[0]?.id).toBe("q1");
    expect(prompt.structured?.[0]?.recommended_default).toBe("Modern neon arcade");
    expect(prompt.structured?.[0]?.options).toContain("Retro pixel art");
  });

  it("builds formatted decision text from operator-selected answers", () => {
    const prompt = buildClarificationPrompt(
      [
        "What visual style should we use?",
        "Where should high scores be saved?",
      ],
      baseContract,
    );
    const text = buildSelectedClarificationAnswersText(prompt, {
      0: "Retro pixel art",
      1: "LocalStorage only",
    });
    expect(text).toContain("1. What visual style should we use?\nAnswer: Retro pixel art");
    expect(text).toContain("2. Where should high scores be saved?\nAnswer: LocalStorage only");
    expect(text).toContain("Finalize the feature contract with these decisions");
  });

  it("flags empty failed mission continuations as non-recoverable baselines", () => {
    expect(hasRecoverableContinuationBaseline(null)).toBe(true);
    expect(
      hasRecoverableContinuationBaseline({
        missionId: "mission-empty-fail",
        state: "FAILED",
        title: "Failed Run",
        outputFolder: undefined,
        artifactRefs: [],
      }),
    ).toBe(false);
    expect(
      hasRecoverableContinuationBaseline({
        missionId: "mission-with-artifacts",
        state: "FAILED",
        title: "Partial Run",
        outputFolder: { path: "/output/partial", exists: true, fileCount: 3, totalBytes: 512 },
        artifactRefs: [{ artifactId: "artifact-1", artifactType: "code", status: "ready" }],
      }),
    ).toBe(true);
    expect(
      hasRecoverableContinuationBaseline({
        missionId: "mission-complete",
        state: "COMPLETE",
        title: "Done Run",
        outputFolder: undefined,
        artifactRefs: [],
      }),
    ).toBe(true);
    expect(
      hasRecoverableContinuationBaseline({
        missionId: "mission-partial-ws",
        state: "FAILED",
        title: "Partial Workspace Run",
        outputFolder: undefined,
        artifactRefs: [],
        recoveredWorkspace: {
          workspaceId: "ws-forked-123",
          sourceWorkspaceId: "ws-mission-partial-ws",
          fileCount: 37,
          files: ["index.html", "src/engine/gameState.ts"],
        },
      }),
    ).toBe(true);
  });

  it("pre-fills continuation prompt with recovered partial workspace files and original spec", () => {
    const files = Array.from({ length: 42 }, (_, idx) => `src/mod_${idx}.ts`);
    const prompt = continuationPromptText({
      missionId: "mission-af899c31",
      state: "FAILED",
      title: "Sovereigns of the Arcane",
      targetLanguage: "typescript",
      artifactRefs: [],
      failureReason: "Code generation returned no files for slice slice-15",
      priorPrompt: "Build Sovereigns of the Arcane in TypeScript.",
      recoveredWorkspace: {
        workspaceId: "ws-forked-af899c31",
        sourceWorkspaceId: "ws-mission-af899c31",
        fileCount: files.length,
        files,
      },
    });
    expect(prompt).toContain("Recovered partial workspace: ws-forked-af899c31 (42 files preserved from mission-af899c31).");
    expect(prompt).toContain("Previous stop reason: Code generation returned no files for slice slice-15");
    expect(prompt).toContain("Already-built files (42): src/mod_0.ts");
    expect(prompt).toContain("... (+2 more)");
    expect(prompt).toContain("Original mission specification:\nBuild Sovereigns of the Arcane in TypeScript.");
    expect(prompt).toContain("Finish implementing the original specification above on top of the 42 already-built files");
  });
});
