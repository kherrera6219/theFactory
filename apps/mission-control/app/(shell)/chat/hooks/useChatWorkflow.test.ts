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
    const setMessages = vi.fn();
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
});
