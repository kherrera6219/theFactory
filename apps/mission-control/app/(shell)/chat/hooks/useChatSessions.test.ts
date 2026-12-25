import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  CHAT_STORAGE_KEY,
  HISTORY_STORAGE_KEY,
  type ChatMessage,
  type ChatSession,
  type DisplayFeatureContract,
} from "../chat-types";
import { useChatSessions } from "./useChatSessions";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function makeContract(): DisplayFeatureContract {
  return {
    title: "Saved Contract",
    languages: "typescript",
    scope: "Scope",
    estimatedDuration: "10m",
    outOfScope: [],
    deliverables: [],
    acceptance: [],
    assumptions: [],
    risks: [],
    engagementType: "BUILD_NEW",
    launchPrompt: "Build it",
  };
}

describe("useChatSessions", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    window.sessionStorage.clear();
    window.localStorage.clear();
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
    vi.restoreAllMocks();
  });

  function setup(contract: DisplayFeatureContract | null = null) {
    let latest!: ReturnType<typeof useChatSessions>;

    function Harness() {
      latest = useChatSessions(contract);
      return null;
    }

    return {
      mount: async () => {
        await act(async () => {
          root.render(createElement(Harness));
        });
      },
      get: () => latest,
    };
  }

  it("initializes with welcome message when storage is empty", async () => {
    const h = setup();
    await h.mount();

    expect(h.get().messages).toHaveLength(1);
    expect(h.get().messages[0].id).toBe("welcome");
    expect(h.get().sessions).toEqual([]);
    expect(h.get().activeSessionId).toBeNull();
    expect(h.get().groupedSessions).toEqual([]);
  });

  it("restores valid sessionStorage messages and prunes expired localStorage sessions", async () => {
    const savedMessages: ChatMessage[] = [
      { id: "u1", role: "user", text: "Hello PM", ts: "2026-12-25T10:00:00.000Z" },
    ];
    const nowIso = new Date().toISOString();
    const yesterdayIso = new Date(Date.now() - 86_400_000).toISOString();
    const oldIso = new Date(Date.now() - 45 * 86_400_000).toISOString();
    const savedSessions: ChatSession[] = [
      { id: "s-today", title: "Today", savedAt: nowIso, messageCount: 1, messages: savedMessages },
      { id: "s-yday", title: "Yesterday", savedAt: yesterdayIso, messageCount: 1, messages: savedMessages },
      { id: "s-expired", title: "Expired", savedAt: oldIso, messageCount: 1, messages: savedMessages },
    ];
    window.sessionStorage.setItem(CHAT_STORAGE_KEY, JSON.stringify(savedMessages));
    window.localStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify(savedSessions));

    const h = setup();
    await h.mount();

    expect(h.get().messages[0].text).toBe("Hello PM");
    expect(h.get().sessions.some((s) => s.id === "s-expired")).toBe(false);
    expect(h.get().sessions.some((s) => s.id === "s-today")).toBe(true);
    expect(h.get().sessions.some((s) => s.id === "s-yday")).toBe(true);
    expect(h.get().activeSessionId).toBeTruthy();

    const groups = h.get().groupedSessions.map(([label]) => label);
    expect(groups).toContain("Today");
    expect(groups).toContain("Yesterday");
  });

  it("ignores malformed JSON in sessionStorage and localStorage", async () => {
    window.sessionStorage.setItem(CHAT_STORAGE_KEY, "{not-json");
    window.localStorage.setItem(HISTORY_STORAGE_KEY, "[bad-json");

    const h = setup();
    await h.mount();

    expect(h.get().messages[0].id).toBe("welcome");
    expect(h.get().sessions).toEqual([]);
  });

  it("auto-persists user conversations, updates active session, and supports saveCurrentSession", async () => {
    const h = setup(makeContract());
    await h.mount();

    // No user messages yet -> saveCurrentSession is a no-op
    await act(async () => {
      h.get().saveCurrentSession();
    });
    expect(h.get().sessions).toHaveLength(0);

    // Adding a user message auto-creates and persists a session
    await act(async () => {
      h.get().setMessages((prev) => [
        ...prev,
        { id: "u-1", role: "user", text: "Build a calculator", ts: new Date().toISOString() },
      ]);
    });

    const firstId = h.get().activeSessionId;
    expect(firstId).toBeTruthy();
    expect(h.get().sessions).toHaveLength(1);
    expect(h.get().sessions[0].title).toBe("Build a calculator");
    expect(JSON.parse(window.sessionStorage.getItem(CHAT_STORAGE_KEY) || "[]")).toHaveLength(2);
    expect(JSON.parse(window.localStorage.getItem(HISTORY_STORAGE_KEY) || "[]")).toHaveLength(1);

    // Resetting activeSessionId and calling saveCurrentSession creates a new entry
    await act(async () => {
      h.get().setActiveSessionId(null);
    });
    await act(async () => {
      h.get().saveCurrentSession();
    });
    expect(h.get().activeSessionId).toBeTruthy();
    expect(h.get().sessions.length).toBeGreaterThanOrEqual(2);
  });

  it("tolerates localStorage quota errors when saving sessions", async () => {
    const h = setup();
    await h.mount();

    const origSetItem = Storage.prototype.setItem;
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(function (this: Storage, key: string, value: string) {
      if (this === window.localStorage) {
        throw new DOMException("QuotaExceededError", "QuotaExceededError");
      }
      return origSetItem.call(window.sessionStorage, key, value);
    });

    await act(async () => {
      h.get().setMessages((prev) => [
        ...prev,
        { id: "u-quota", role: "user", text: "Quota test", ts: new Date().toISOString() },
      ]);
    });

    // In-memory state still updates even though localStorage threw
    expect(h.get().sessions).toHaveLength(1);

    await act(async () => {
      h.get().saveCurrentSession();
    });
    expect(h.get().sessions).toHaveLength(1);
  });
});
