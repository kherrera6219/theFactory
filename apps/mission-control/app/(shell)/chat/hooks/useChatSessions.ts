"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import { pruneExpiredSessions } from "../../../lib/chat-session-retention";
import {
  buildSession,
  groupChatSessions,
  initialWelcomeMessage,
  makeId,
} from "../chat-helpers";
import {
  CHAT_STORAGE_KEY,
  HISTORY_STORAGE_KEY,
  MAX_HISTORY_SESSIONS,
  type ChatMessage,
  type ChatSession,
  type DisplayFeatureContract,
} from "../chat-types";

export function useChatSessions(contract: DisplayFeatureContract | null) {
  const [messages, setMessages] = useState<ChatMessage[]>([initialWelcomeMessage()]);
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);

  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }
    const raw = window.sessionStorage.getItem(CHAT_STORAGE_KEY);
    if (!raw) {
      return;
    }
    try {
      const parsed = JSON.parse(raw) as ChatMessage[];
      if (Array.isArray(parsed) && parsed.length > 0) {
        setMessages(parsed);
      }
    } catch {
      // Ignore malformed session data.
    }
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") return;
    window.sessionStorage.setItem(CHAT_STORAGE_KEY, JSON.stringify(messages));
  }, [messages]);

  // Load persistent session list from localStorage, dropping any session
  // older than MAX_SESSION_AGE_DAYS so old full-text transcripts don't
  // accumulate indefinitely just because the 30-session cap was never hit.
  useEffect(() => {
    if (typeof window === "undefined") return;
    try {
      const raw = window.localStorage.getItem(HISTORY_STORAGE_KEY);
      if (raw) {
        const fresh = pruneExpiredSessions(JSON.parse(raw) as ChatSession[]);
        setSessions(fresh);
        window.localStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify(fresh));
      }
    } catch {
      /* ignore malformed data */
    }
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") return;
    if (!messages.some((message) => message.role === "user")) return;

    const id = activeSessionId ?? makeId("session");
    const session = buildSession(messages, id, contract);

    setSessions((current) => {
      const updated = pruneExpiredSessions(
        [session, ...current.filter((item) => item.id !== id)],
      ).slice(0, MAX_HISTORY_SESSIONS);
      try {
        window.localStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify(updated));
      } catch {
        // Storage quota exceeded; keep the in-memory session list for this page.
      }
      return updated;
    });
    if (!activeSessionId) {
      setActiveSessionId(id);
    }
  }, [messages, activeSessionId, contract]);

  const saveSessions = useCallback((updated: ChatSession[]) => {
    const fresh = pruneExpiredSessions(updated);
    setSessions(fresh);
    try {
      window.localStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify(fresh));
    } catch {
      /* storage quota exceeded — silently ignore */
    }
  }, []);

  const saveCurrentSession = useCallback(() => {
    const userMessages = messages.filter((m) => m.role === "user");
    if (userMessages.length === 0) return; // Nothing worth saving.
    const id = activeSessionId ?? makeId("session");
    const session = buildSession(messages, id, contract);
    const updated = [session, ...sessions.filter((s) => s.id !== id)].slice(
      0,
      MAX_HISTORY_SESSIONS,
    );
    saveSessions(updated);
    setActiveSessionId(id);
  }, [activeSessionId, contract, messages, saveSessions, sessions]);

  // Group sessions by "Today" / "Yesterday" / date label.
  const groupedSessions = useMemo(() => groupChatSessions(sessions), [sessions]);

  return {
    messages,
    setMessages,
    sessions,
    activeSessionId,
    setActiveSessionId,
    groupedSessions,
    saveCurrentSession,
  };
}
