import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const createPmFeatureContractMock = vi.fn();
const resolveMissionQcBlockMock = vi.fn();
const pushMock = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock }),
}));

vi.mock("../../../lib/api-client", () => ({
  createPmFeatureContract: (...args: unknown[]) => createPmFeatureContractMock(...args),
  resolveMissionQcBlock: (...args: unknown[]) => resolveMissionQcBlockMock(...args),
}));

import { useChatWorkflow } from "./useChatWorkflow";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

describe("useChatWorkflow", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    createPmFeatureContractMock.mockReset();
    resolveMissionQcBlockMock.mockReset();
    pushMock.mockReset();
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
  });

  function renderWorkflow(overrides?: Partial<Parameters<typeof useChatWorkflow>[0]>) {
    let latest!: ReturnType<typeof useChatWorkflow>;
    const setMessages = vi.fn((update: unknown) => {
      if (typeof update === "function") {
        (update as (prev: unknown[]) => unknown[])([]);
      }
    });
    const setContract = vi.fn();
    const setClarificationPrompt = vi.fn();
    const setQcBlockerContext = vi.fn();
    const setInput = vi.fn();
    const setError = vi.fn();
    const repoImportRef = { current: null };

    function Harness() {
      latest = useChatWorkflow({
        input: "Build a todo app",
        setInput,
        files: [],
        messages: [],
        setMessages,
        contract: null,
        setContract,
        clarificationPrompt: null,
        setClarificationPrompt,
        continuationContext: null,
        qcBlockerContext: null,
        setQcBlockerContext,
        preferredOfficialType: null,
        repoImportRef,
        readFilesAsText: async () => "",
        setError,
        ...overrides,
      });
      return null;
    }

    return {
      mount: async () => {
        await act(async () => {
          root.render(createElement(Harness));
        });
      },
      get: () => latest,
      setMessages,
      setContract,
      setClarificationPrompt,
      setQcBlockerContext,
      setInput,
      setError,
    };
  }

  it("guards against duplicate concurrent sendMessage calls", async () => {
    let resolveContract!: (v: unknown) => void;
    createPmFeatureContractMock.mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveContract = resolve;
        }),
    );

    const h = renderWorkflow();
    await h.mount();

    await act(async () => {
      const p1 = h.get().sendMessage("Build a todo app");
      const p2 = h.get().sendMessage("Build a todo app");
      await Promise.resolve();
      resolveContract({
        source: "llm",
        feature_contract: {
          title: "Todo App",
          summary: "Tracks tasks",
          target_languages: ["typescript"],
          acceptance_criteria: ["Add tasks"],
          deliverables: ["src/app.ts"],
        },
      });
      await Promise.all([p1, p2]);
    });

    expect(createPmFeatureContractMock).toHaveBeenCalledTimes(1);
    expect(h.setContract).toHaveBeenCalledTimes(1);
  });

  it("rejects prompts shorter than 3 characters", async () => {
    const h = renderWorkflow({ input: "hi" });
    await h.mount();

    await act(async () => {
      await h.get().sendMessage("hi");
    });

    expect(h.setError).toHaveBeenCalledWith("Enter at least 3 characters to continue.");
    expect(createPmFeatureContractMock).not.toHaveBeenCalled();
  });

  it("aborts in-flight PM contract call cleanly on unmount without updating state", async () => {
    let resolveContract!: (v: unknown) => void;
    createPmFeatureContractMock.mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveContract = resolve;
        }),
    );

    const h = renderWorkflow();
    await h.mount();

    let sendPromise!: Promise<void>;
    await act(async () => {
      sendPromise = h.get().sendMessage("Build a long app");
    });

    await act(async () => {
      root.unmount();
    });

    resolveContract({
      source: "llm",
      feature_contract: {
        title: "Late App",
        summary: "Too late",
        target_languages: ["typescript"],
      },
    });
    await sendPromise;

    expect(h.setContract).not.toHaveBeenCalled();
    expect(h.setInput).not.toHaveBeenCalled();
  });

  it("handles needs_clarification responses and formats questions and structured options", async () => {
    createPmFeatureContractMock.mockResolvedValueOnce({
      source: "fallback",
      model_provider: "google",
      model: "gemini-4-neon",
      feature_contract: {
        title: "Arcade Game",
        summary: "Retro browser game",
        intake_status: "needs_clarification",
        ambiguity_score: 0.85,
        target_languages: [],
        deliverables: [{ name: "src/game.ts" }, "README.md"],
        acceptance_criteria: ["Playable loop", "Scoreboard"],
        clarifying_questions: ["Persist high score?"],
        clarifying_questions_structured: [
          {
            id: "q1",
            question: "Persist high score?",
            recommended_default: "localStorage",
            options: ["localStorage", "none"],
          },
        ],
        cost_estimate: {
          likely_usd: 1.2,
          high_usd: 2.5,
          cap_usd: 5,
          pricing_known: true,
          estimated_minutes_low: 5,
          estimated_minutes_high: 10,
        },
        slices: [{ id: "s1", title: "Core", files: ["src/game.ts"] }],
      },
    });

    const file = new File(["export const a = 1;"], "game.ts", { type: "text/plain" });
    const h = renderWorkflow({ files: [file] });
    await h.mount();

    await act(async () => {
      await h.get().sendMessage("Build an arcade game");
    });

    expect(h.setClarificationPrompt).toHaveBeenCalledWith(
      expect.objectContaining({
        questions: ["Persist high score?"],
      }),
    );
    expect(h.setContract).toHaveBeenCalledWith(
      expect.objectContaining({
        title: "Arcade Game",
        degraded: true,
        deliverables: ["src/game.ts", "README.md"],
        modelProvider: "google",
        model: "gemini-4-neon",
        minutesLow: 5,
        minutesHigh: 10,
      }),
    );
    const msgUpdater = h.setMessages.mock.calls[1][0] as (
      prev: unknown[],
    ) => Array<{ text: string }>;
    const pmMsg = msgUpdater([])[0];
    expect(pmMsg.text).toContain("Before launching the factory");
    expect(pmMsg.text).toContain("1. Persist high score?");
    expect(h.setInput).toHaveBeenCalledWith("");
  });

  it("handles repoImport intent detection, conversational reply, and contract errors", async () => {
    createPmFeatureContractMock.mockResolvedValueOnce({
      source: "llm",
      feature_contract: {
        title: "Ported CLI",
        summary: "Port Python CLI to Go",
        conversational_reply: "Here is your Go port SOW.",
        target_languages: ["go"],
        acceptance_criteria: ["Matches output"],
      },
    });
    const repoImportRef = {
      current: {
        repository: { workspace_id: "ws-port", display_name: "cli" },
        source_code: "print('hi')",
        files: [],
        source_stats: { bundled_files: 1 },
      },
    } as never;

    const h = renderWorkflow({ repoImportRef });
    await h.mount();

    await act(async () => {
      await h.get().sendMessage("Please port this repo to Go");
    });

    expect(createPmFeatureContractMock).toHaveBeenCalledWith(
      expect.objectContaining({
        mission_type: "PORT",
        workspace_id: "ws-port",
        source_code: "print('hi')",
      }),
      expect.any(AbortSignal),
    );
    expect(h.setClarificationPrompt).toHaveBeenCalledWith(null);

    // Contract error path keeps input and posts pm-error message
    createPmFeatureContractMock.mockRejectedValueOnce(new Error("timeout"));
    await act(async () => {
      await h.get().sendMessage("Try again please");
    });
    expect(h.setError).toHaveBeenCalledWith(
      expect.stringContaining("could not draft a Statement of Work (timeout)"),
    );
    expect(h.setInput).toHaveBeenCalledTimes(1); // Only cleared on the successful call
  });

  it("ignores rejected PM contract errors when aborted during unmount", async () => {
    let rejectContract!: (err: unknown) => void;
    createPmFeatureContractMock.mockImplementationOnce(
      () =>
        new Promise((_resolve, reject) => {
          rejectContract = reject;
        }),
    );

    const h = renderWorkflow();
    await h.mount();
    let sendPromise!: Promise<void>;
    await act(async () => {
      sendPromise = h.get().sendMessage("Abort on error test");
    });
    h.setError.mockClear();
    await act(async () => {
      root.unmount();
    });
    rejectContract(new Error("aborted"));
    await sendPromise;
    expect(h.setError).not.toHaveBeenCalled();
  });

  it("submits QC blocker decisions from sendMessage, defaults, and explicit selections", async () => {
    resolveMissionQcBlockMock.mockResolvedValue({ ok: true });
    const clarificationPrompt = {
      questions: ["How should we repair?"],
      defaults: ["Patch import"],
      structured: [
        {
          id: "qc_1",
          question: "How should we repair?",
          recommended_default: "Patch import",
          options: ["Patch import", "Revert"],
        },
      ],
      contract: {
        title: "Blocked",
        languages: "typescript",
        scope: "Fix",
        estimatedDuration: "Repair",
        outOfScope: [],
        deliverables: [],
        acceptance: [],
        assumptions: [],
        risks: [],
        engagementType: "BUILD_NEW",
        launchPrompt: "Fix",
      },
    };
    const qcBlockerContext = {
      missionId: "mission-qc-1",
      title: "Blocked Mission",
      resolution: {
        gate: "Runtime QC",
        status: "awaiting_user_decision",
        awaitingUserDecision: true,
        needsUserInput: true,
        attemptsRun: 1,
        diagnosisSummary: "TS error",
        rootCauses: [],
        conversationalReply: "Need help",
        questions: ["How should we repair?"],
        questionsStructured: clarificationPrompt.structured,
        generatedAt: null,
      },
    };

    const h = renderWorkflow({ qcBlockerContext, clarificationPrompt });
    await h.mount();

    await act(async () => {
      h.get().handleEditClarificationAnswers();
    });
    expect(h.setInput).toHaveBeenCalledWith(
      expect.stringContaining("How should we repair?"),
    );

    await act(async () => {
      await h.get().handleProceedWithClarificationDefaults();
    });
    expect(resolveMissionQcBlockMock).toHaveBeenCalledWith("mission-qc-1", {
      operator_decision: expect.stringContaining("Proceed with recommended defaults"),
      selected_options: { qc_1: "Patch import" },
    });
    expect(pushMock).toHaveBeenCalledWith("/missions/detail?id=mission-qc-1&stay=1");

    resolveMissionQcBlockMock.mockClear();
    await act(async () => {
      await h.get().handleSubmitClarificationAnswers({ 0: "Revert" });
    });
    expect(resolveMissionQcBlockMock).toHaveBeenCalledWith("mission-qc-1", {
      operator_decision: expect.stringContaining("Answer: Revert"),
      selected_options: { qc_1: "Revert" },
    });

    resolveMissionQcBlockMock.mockClear();
    await act(async () => {
      await h.get().sendMessage("Apply minimal fix");
    });
    expect(resolveMissionQcBlockMock).toHaveBeenCalledWith("mission-qc-1", {
      operator_decision: "Apply minimal fix",
      selected_options: {},
    });

    // QC blocker API error path
    resolveMissionQcBlockMock.mockRejectedValueOnce(new Error("operator session expired"));
    await act(async () => {
      await h.get().sendMessage("Retry fix");
    });
    expect(h.setError).toHaveBeenCalledWith(
      expect.stringContaining("Mission Control is unlocked for local operation"),
    );
  });

  it("supports clarification defaults and selected answers in normal chat mode and no-ops when null", async () => {
    const hNull = renderWorkflow({ clarificationPrompt: null });
    await hNull.mount();
    await act(async () => {
      hNull.get().handleEditClarificationAnswers();
      await hNull.get().handleProceedWithClarificationDefaults();
      await hNull.get().handleSubmitClarificationAnswers({ 0: "x" });
    });
    expect(createPmFeatureContractMock).not.toHaveBeenCalled();

    await act(async () => {
      root.unmount();
    });
    root = createRoot(container);

    createPmFeatureContractMock.mockResolvedValue({
      source: "llm",
      feature_contract: {
        title: "Clarified",
        summary: "All clear",
        target_languages: ["typescript"],
      },
    });
    const h = renderWorkflow({
      clarificationPrompt: {
        questions: ["Pick UI style?"],
        defaults: ["Modern dark"],
        contract: {
          title: "Draft",
          languages: "typescript",
          scope: "App",
          estimatedDuration: "10m",
          outOfScope: [],
          deliverables: [],
          acceptance: [],
          assumptions: [],
          risks: [],
          engagementType: "BUILD_NEW",
          launchPrompt: "App",
        },
      },
    });
    await h.mount();

    await act(async () => {
      await h.get().handleProceedWithClarificationDefaults();
    });
    expect(createPmFeatureContractMock).toHaveBeenCalledWith(
      expect.objectContaining({
        prompt: expect.stringContaining("Proceed with recommended defaults"),
      }),
      expect.any(AbortSignal),
    );

    await act(async () => {
      await h.get().handleSubmitClarificationAnswers({ 0: "Minimalist" });
    });
    expect(createPmFeatureContractMock).toHaveBeenLastCalledWith(
      expect.objectContaining({
        prompt: expect.stringContaining("Answer: Minimalist"),
      }),
      expect.any(AbortSignal),
    );
  });
});
