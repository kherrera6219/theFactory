"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";

import { listMissions, getOperationsAgents, listOperationsLogicNodes } from "../lib/api-client";
import { formatDateTime, type MessageKey } from "../lib/i18n";
import {
  isSystemMission,
  missionDisplayState,
  missionSearchText,
  missionTitle,
  shortMissionId,
} from "../lib/mission-status";
import { FEATURE_DEEP_LINKS, NAV_GROUPS } from "../lib/navigation";
import type { MissionRecord } from "../lib/types";
import { useLocale } from "./locale-provider";

const DEBOUNCE_MS = 180;
const MAX_RESULTS_PER_GROUP = 5;

/** Keyboard shortcuts shown next to nav items. */
const NAV_SHORTCUTS: Record<string, string> = {
  "/": "Ctrl+D",
  "/chat": "Ctrl+N",
  "/missions": "Ctrl+M",
  "/agents": "Ctrl+A",
  "/protocol-bus": "Ctrl+B",
  "/settings": "Ctrl+,",
};

/** Icons for nav groups. */
const GROUP_ICONS: Record<string, string> = {
  Workflow: "⟳",
  Observability: "◉",
  Configuration: "⚙",
};

const GROUP_LABEL_KEYS: Record<string, MessageKey> = {
  Workflow: "nav.group.workflow",
  Observability: "nav.group.observability",
  Configuration: "nav.group.configuration",
};

const NAV_ITEM_LABEL_KEYS: Record<string, MessageKey> = {
  "/": "nav.home",
  "/chat": "nav.chat",
  "/missions": "nav.missions",
  "/projects": "nav.projects",
  "/missions/history": "nav.missionHistory",
  "/agents": "nav.agents",
  "/protocol-bus": "nav.protocolBus",
  "/alerts": "nav.alerts",
  "/performance": "nav.performance",
  "/databases": "nav.databases",
  "/repo": "nav.repoImport",
  "/audit": "nav.auditLog",
  "/settings": "nav.settings",
};

const NAV_ITEM_DESCRIPTION_KEYS: Record<string, MessageKey> = {
  "/": "nav.home.desc",
  "/chat": "nav.chat.desc",
  "/missions": "nav.missions.desc",
  "/projects": "nav.projects.desc",
  "/missions/history": "nav.missionHistory.desc",
  "/agents": "nav.agents.desc",
  "/protocol-bus": "nav.protocolBus.desc",
  "/alerts": "nav.alerts.desc",
  "/performance": "nav.performance.desc",
  "/databases": "nav.databases.desc",
  "/repo": "nav.repoImport.desc",
  "/audit": "nav.auditLog.desc",
  "/settings": "nav.settings.desc",
};

type PaletteItem = {
  id: string;
  groupKey: string;
  group: string;
  label: string;
  sublabel?: string;
  searchKeywords?: string;
  shortcut?: string;
  icon?: string;
  href?: string;
  onSelect?: () => void;
};

/**
 * 6C — Command Palette.
 *
 * - Empty query → navigation links + quick actions.
 * - Query ≥ 2 chars → fuzzy-search missions, agents, logic nodes (pre-loaded).
 * - Ctrl+K or custom event "command-palette-open" opens the palette.
 * - Full ARIA listbox pattern; keyboard navigable with focus save/restore.
 */
export function CommandPalette() {
  const router = useRouter();
  const { locale, t } = useLocale();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);

  // Pre-loaded search data
  const [missions, setMissions] = useState<MissionRecord[]>([]);
  const [agents, setAgents] = useState<Array<{ agent_id: string; name: string; state: string; pod: string }>>([]);
  const [logicNodes, setLogicNodes] = useState<Array<{ node_id: string; node_name: string; state: string }>>([]);

  const dialogRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);
  const wasOpenRef = useRef(false);
  const hasLoadedRef = useRef(false);

  // Lazy-load palette data the first time the palette opens.
  useEffect(() => {
    if (!open || hasLoadedRef.current) {
      return;
    }
    hasLoadedRef.current = true;
    void listMissions(100)
      .then(setMissions)
      .catch(() => {});
    void getOperationsAgents({ missionLimit: 50, assignmentLimit: 50, eventLimit: 50 })
      .then((snap) =>
        setAgents(
          snap.agents.map((a) => ({
            agent_id: a.agent_id,
            name: a.name,
            state: a.state,
            pod: a.pod,
          })),
        ),
      )
      .catch(() => {});
    void listOperationsLogicNodes({ limit: 100 })
      .then((nodes) =>
        setLogicNodes(
          nodes.map((n) => ({
            node_id: n.node_id,
            node_name: String(n.node?.node_name ?? n.node_id),
            state: String(n.node?.state ?? "unknown"),
          })),
        ),
      )
      .catch(() => {});
  }, [open]);

  // Debounce query.
  useEffect(() => {
    const id = window.setTimeout(() => setDebouncedQuery(query), DEBOUNCE_MS);
    return () => window.clearTimeout(id);
  }, [query]);

  const capturePreviousFocus = useCallback(() => {
    if (!previousFocusRef.current && document.activeElement instanceof HTMLElement) {
      previousFocusRef.current = document.activeElement;
    }
  }, []);

  const close = useCallback((options?: { restoreFocus?: boolean }) => {
    const shouldRestore = options?.restoreFocus !== false;
    setOpen(false);
    setQuery("");
    setDebouncedQuery("");
    setActiveIndex(0);
    if (shouldRestore) {
      const target = previousFocusRef.current;
      previousFocusRef.current = null;
      if (target && target.isConnected) {
        target.focus();
      }
    } else {
      previousFocusRef.current = null;
    }
  }, []);

  // Global Ctrl+K + custom event listener.
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (!open) {
          capturePreviousFocus();
        }
        setOpen(true);
      }
      if (e.key === "Escape" && open) {
        e.preventDefault();
        close();
      }
    }
    function onCustom() {
      if (!open) {
        capturePreviousFocus();
      }
      setOpen(true);
    }
    document.addEventListener("keydown", onKey);
    document.addEventListener("command-palette-open", onCustom);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("command-palette-open", onCustom);
    };
  }, [open, close, capturePreviousFocus]);

  // Capture previous focus and move focus into input when opened.
  useEffect(() => {
    let rafId: number | null = null;
    if (open && !wasOpenRef.current) {
      capturePreviousFocus();
      setQuery("");
      setDebouncedQuery("");
      setActiveIndex(0);
      inputRef.current?.focus();
      rafId = requestAnimationFrame(() => {
        if (document.activeElement !== inputRef.current) {
          inputRef.current?.focus();
        }
      });
    }
    wasOpenRef.current = open;
    return () => {
      if (rafId !== null) {
        cancelAnimationFrame(rafId);
      }
    };
  }, [open, capturePreviousFocus]);

  // Reset active index when items change.
  useEffect(() => {
    setActiveIndex(0);
  }, [debouncedQuery]);

  // ── Build item list ──────────────────────────────────────────────────────

  const isSearching = debouncedQuery.trim().length >= 2;

  const navItems: PaletteItem[] = useMemo(
    () =>
      NAV_GROUPS.flatMap((group) => {
        const groupKey = group.label.toLowerCase().replace(/[^a-z0-9]+/g, "-");
        const groupMsgKey = GROUP_LABEL_KEYS[group.label];
        const groupLabel = groupMsgKey ? t(groupMsgKey) : group.label;
        return group.items.map((item) => {
          const labelMsgKey = NAV_ITEM_LABEL_KEYS[item.href];
          const descMsgKey = NAV_ITEM_DESCRIPTION_KEYS[item.href];
          const label = labelMsgKey ? t(labelMsgKey) : item.label;
          const sublabel = descMsgKey ? t(descMsgKey) : item.description;
          return {
            id: `nav-${item.href}`,
            groupKey,
            group: groupLabel,
            label,
            sublabel,
            searchKeywords: `${item.label} ${item.description}`.toLowerCase(),
            shortcut: NAV_SHORTCUTS[item.href],
            icon: GROUP_ICONS[group.label] ?? "→",
            href: item.href,
          };
        });
      }),
    [t],
  );

  const deepLinkItems: PaletteItem[] = useMemo(
    () =>
      FEATURE_DEEP_LINKS.map((link) => ({
        id: `deep-${link.href}`,
        groupKey: "feature-views",
        group: "Project & Night Shift Views",
        label: link.label,
        sublabel: link.description,
        searchKeywords: `${link.label} ${link.description} ${link.keywords}`.toLowerCase(),
        icon: link.icon,
        href: link.href,
      })),
    [],
  );

  const actionItems: PaletteItem[] = useMemo(
    () => [
      {
        id: "action-shortcuts",
        groupKey: "actions",
        group: t("palette.group.actions"),
        label: t("palette.action.shortcuts"),
        sublabel: t("palette.action.shortcutsDesc"),
        shortcut: "Ctrl+?",
        icon: "⌨",
        onSelect: () => {
          document.dispatchEvent(new KeyboardEvent("keydown", { key: "?", ctrlKey: true, bubbles: true }));
        },
      },
      {
        id: "action-refresh",
        groupKey: "actions",
        group: t("palette.group.actions"),
        label: t("palette.action.refresh"),
        sublabel: t("palette.action.refreshDesc"),
        shortcut: "Ctrl+R",
        icon: "↺",
        onSelect: () => window.location.reload(),
      },
    ],
    [t],
  );

  const searchItems: PaletteItem[] = useMemo(() => {
    const q = debouncedQuery.trim().toLowerCase();
    if (q.length < 2) return [];

    // Pages stay searchable while typing ("settings" works across locales).
    const pageResults: PaletteItem[] = navItems.filter(
      (item) =>
        item.label.toLowerCase().includes(q) ||
        String(item.sublabel ?? "").toLowerCase().includes(q) ||
        String(item.searchKeywords ?? "").includes(q),
    );

    const missionResults: PaletteItem[] = missions
      .filter((m) => !isSystemMission(m.mission_id) && missionSearchText(m).includes(q))
      .slice(0, MAX_RESULTS_PER_GROUP)
      .map((m) => ({
        id: `mission-${m.mission_id}`,
        groupKey: "missions",
        group: t("palette.group.missions"),
        label: missionTitle(m),
        sublabel: `${shortMissionId(m.mission_id)} · ${missionDisplayState(m)} · ${formatDateTime(m.created_at, locale)}`,
        icon: "◎",
        href: `/missions/detail?id=${encodeURIComponent(m.mission_id)}`,
      }));

    const agentResults: PaletteItem[] = agents
      .filter(
        (a) =>
          a.name.toLowerCase().includes(q) ||
          a.agent_id.toLowerCase().includes(q) ||
          a.pod.toLowerCase().includes(q),
      )
      .slice(0, MAX_RESULTS_PER_GROUP)
      .map((a) => ({
        id: `agent-${a.agent_id}`,
        groupKey: "agents",
        group: t("palette.group.agents"),
        label: a.name,
        sublabel: `${a.state} · pod: ${a.pod}`,
        icon: "◈",
        href: "/agents",
      }));

    const nodeResults: PaletteItem[] = logicNodes
      .filter((n) => n.node_name.toLowerCase().includes(q) || n.node_id.toLowerCase().includes(q))
      .slice(0, MAX_RESULTS_PER_GROUP)
      .map((n) => ({
        id: `node-${n.node_id}`,
        groupKey: "logic-nodes",
        group: t("palette.group.logicNodes"),
        label: n.node_name,
        sublabel: `state: ${n.state}`,
        icon: "◇",
        href: "/logicnodes",
      }));

    const featureResults: PaletteItem[] = deepLinkItems.filter(
      (item) =>
        item.label.toLowerCase().includes(q) ||
        String(item.sublabel ?? "").toLowerCase().includes(q) ||
        String(item.searchKeywords ?? "").includes(q),
    );

    return [...pageResults, ...featureResults, ...missionResults, ...agentResults, ...nodeResults];
  }, [debouncedQuery, missions, agents, logicNodes, navItems, deepLinkItems, t, locale]);

  const allItems: PaletteItem[] = useMemo(
    () => (isSearching ? searchItems : [...navItems, ...deepLinkItems, ...actionItems]),
    [isSearching, searchItems, navItems, deepLinkItems, actionItems],
  );

  // Group items for rendering with stable ASCII group keys (prevents duplicate IDs in RTL/Arabic).
  const grouped: Array<{ key: string; label: string; items: PaletteItem[] }> = useMemo(() => {
    const map = new Map<string, { key: string; label: string; items: PaletteItem[] }>();
    for (const item of allItems) {
      const existing = map.get(item.groupKey);
      if (existing) {
        existing.items.push(item);
      } else {
        map.set(item.groupKey, { key: item.groupKey, label: item.group, items: [item] });
      }
    }
    return Array.from(map.values());
  }, [allItems]);

  // ── Keyboard navigation & focus trap ─────────────────────────────────────

  function handleDialogKeyDown(e: React.KeyboardEvent<HTMLDivElement>) {
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      close();
      return;
    }
    if (e.key !== "Tab") {
      return;
    }
    const dialog = dialogRef.current;
    if (!dialog) {
      return;
    }
    const focusables = Array.from(
      dialog.querySelectorAll<HTMLElement>(
        'input:not([disabled]), button:not([disabled]), [href], [tabindex]:not([tabindex="-1"])',
      ),
    ).filter((el) => !el.hasAttribute("hidden"));

    if (focusables.length === 0) {
      e.preventDefault();
      return;
    }
    if (focusables.length === 1) {
      e.preventDefault();
      focusables[0].focus();
      return;
    }
    const first = focusables[0];
    const last = focusables[focusables.length - 1];
    const active = document.activeElement;
    if (e.shiftKey && (active === first || !dialog.contains(active))) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && (active === last || !dialog.contains(active))) {
      e.preventDefault();
      first.focus();
    }
  }

  function handleInputKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActiveIndex((i) => Math.min(i + 1, Math.max(allItems.length - 1, 0)));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActiveIndex((i) => Math.max(i - 1, 0));
    } else if (e.key === "Enter") {
      e.preventDefault();
      const item = allItems[activeIndex];
      if (item) selectItem(item);
    }
  }

  function selectItem(item: PaletteItem) {
    close({ restoreFocus: false });
    if (item.href) router.push(item.href);
    else item.onSelect?.();
  }

  if (!open) return null;

  let flatIndex = -1;

  return (
    <div
      className="cmd-palette-backdrop"
      role="presentation"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) {
          e.preventDefault();
          close();
        }
      }}
    >
      {/* eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions -- modal dialog captures Escape and Tab focus-trap keys */}
      <div
        ref={dialogRef}
        className="cmd-palette"
        role="dialog"
        aria-modal="true"
        aria-label={t("palette.label")}
        onKeyDown={handleDialogKeyDown}
      >
        {/* Search input */}
        <div className="cmd-palette-input-wrap">
          <span className="cmd-palette-icon" aria-hidden="true">⌕</span>
          <input
            ref={inputRef}
            type="text"
            role="combobox"
            className="cmd-palette-input"
            placeholder={
              isSearching ? t("palette.placeholderSearching") : t("palette.placeholder")
            }
            value={query}
            autoComplete="off"
            spellCheck={false}
            aria-label={t("palette.searchLabel")}
            aria-autocomplete="list"
            aria-expanded="true"
            aria-controls="cmd-palette-list"
            aria-activedescendant={allItems[activeIndex] ? `cmd-item-${allItems[activeIndex].id}` : undefined}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={handleInputKeyDown}
          />
          {query.length > 0 && (
            <button
              type="button"
              className="cmd-palette-clear"
              aria-label={t("palette.clearSearch")}
              onClick={() => {
                setQuery("");
                setDebouncedQuery("");
                inputRef.current?.focus();
              }}
            >
              ✕
            </button>
          )}
        </div>

        {/* Results list */}
        <div
          ref={listRef}
          id="cmd-palette-list"
          role="listbox"
          aria-label={t("palette.results")}
          className="cmd-palette-results"
        >
          {grouped.map((section) => {
            const groupId = `cmd-group-${section.key}`;
            return (
              <div key={section.key} role="group" aria-labelledby={groupId} className="cmd-section">
                <span id={groupId} className="cmd-section-label">
                  {section.label}
                </span>
                {section.items.map((item) => {
                  flatIndex++;
                  const itemIndex = flatIndex;
                  const isActive = activeIndex === itemIndex;
                  return (
                    <div
                      key={item.id}
                      id={`cmd-item-${item.id}`}
                      role="option"
                      aria-selected={isActive}
                      tabIndex={-1}
                      className={`cmd-item${isActive ? " active" : ""}`}
                      onClick={() => selectItem(item)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          selectItem(item);
                        }
                      }}
                      onMouseEnter={() => setActiveIndex(itemIndex)}
                    >
                      {item.icon && (
                        <span className="cmd-item-icon" aria-hidden="true">
                          {item.icon}
                        </span>
                      )}
                      <span className="cmd-item-body">
                        <span className="cmd-item-label">{item.label}</span>
                        {item.sublabel && (
                          <span className="cmd-item-sublabel">{item.sublabel}</span>
                        )}
                      </span>
                      {item.shortcut && (
                        <kbd className="cmd-item-shortcut">{item.shortcut}</kbd>
                      )}
                    </div>
                  );
                })}
              </div>
            );
          })}
        </div>

        {allItems.length === 0 && isSearching && (
          <div className="cmd-palette-empty" role="status" aria-live="polite">
            {t("palette.empty", { query: debouncedQuery })}
          </div>
        )}

        {/* Footer hint */}
        <div className="cmd-palette-footer" aria-hidden="true">
          <span>{t("palette.hint.navigate")}</span>
          <span>{t("palette.hint.select")}</span>
          <span>{t("palette.hint.close")}</span>
        </div>
      </div>
    </div>
  );
}

/**
 * Trigger button for the shell header. Clicking opens the command palette
 * by firing the custom "command-palette-open" event.
 */
export function CommandPaletteTrigger() {
  const { t } = useLocale();
  function open() {
    document.dispatchEvent(new Event("command-palette-open"));
  }
  return (
    <button
      type="button"
      data-testid="command-palette-trigger"
      className="cmd-palette-trigger"
      onClick={open}
      title={t("palette.triggerTitle")}
      aria-keyshortcuts="Control+K"
    >
      <span className="cmd-palette-trigger-icon" aria-hidden="true">⌕</span>
      <span className="cmd-palette-trigger-label">{t("common.search")}</span>
      <kbd className="cmd-palette-trigger-badge" aria-hidden="true">Ctrl+K</kbd>
    </button>
  );
}
