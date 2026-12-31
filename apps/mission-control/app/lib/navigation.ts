export type NavItem = {
  href: string;
  label: string;
  description: string;
};

export type NavGroup = {
  label: string;
  items: NavItem[];
};

/**
 * Grouped navigation structure. Each group renders with a muted section label
 * and a hairline divider. The flat NAV_ITEMS export is derived from this for
 * any code that still needs a flat list (e.g., active-path matching).
 */
// Builder and LogicNodes are intentionally not listed (2026-11-23). Builder
// duplicated Chat with a weaker plan and no SOW; LogicNodes is an engine view
// that is empty for most missions and is linked from a mission's detail page
// when that mission has extracted nodes. Both routes still work for old links.
export const NAV_GROUPS: NavGroup[] = [
  {
    label: "Workflow",
    items: [
      { href: "/", label: "Home", description: "Launch pad and system health" },
      { href: "/chat", label: "Chat", description: "PM Agent conversation and mission intake" },
      { href: "/missions", label: "Missions", description: "Mission lifecycle control center" },
      { href: "/projects", label: "Projects", description: "Operations projects and audit trail" },
      { href: "/missions/history", label: "Mission History", description: "Full archive under mission operations" },
    ],
  },
  {
    label: "Observability",
    items: [
      { href: "/agents", label: "Agents", description: "Agent and pod monitoring" },
      { href: "/protocol-bus", label: "Protocol Bus", description: "Live protocol stream and filters" },
      { href: "/alerts", label: "Alerts", description: "System alerts and health events" },
      { href: "/performance", label: "Performance", description: "Mission throughput and latency metrics" },
    ],
  },
  {
    label: "Configuration",
    items: [
      { href: "/databases", label: "Databases", description: "Database health and diagnostics" },
      { href: "/repo", label: "Repo Import", description: "Local ZIP import and mission scoping" },
      { href: "/audit", label: "Audit Log", description: "Chronological system activity and event log" },
      { href: "/settings", label: "Settings", description: "Local runtime and integration controls" },
    ],
  },
];

/** Flat list derived from NAV_GROUPS — use for active-path matching and any
 *  code that iterates all nav items without needing group context. */
export const NAV_ITEMS: NavItem[] = NAV_GROUPS.flatMap((group) => group.items);

export type FeatureDeepLink = {
  href: string;
  label: string;
  description: string;
  keywords: string;
  icon: string;
};

/**
 * Command Palette deep links to v3.1.0 project and Night Shift views.
 * Kept separate from NAV_GROUPS so the sidebar stays compact and
 * `isNavItemActive` continues longest-prefix matching against top-level routes.
 */
export const FEATURE_DEEP_LINKS: FeatureDeepLink[] = [
  {
    href: "/projects?tab=sprints",
    label: "CEO Sprint Board",
    description: "Multi-mission sprint waves, SOW quotes, and dispatch",
    keywords: "sprints kanban ceo wave board",
    icon: "▦",
  },
  {
    href: "/projects?tab=mergeQueue",
    label: "Merge Queue (VC)",
    description: "Serialized rebase, preservation gate, and conflict resolution",
    keywords: "merge queue vc rebase conflicts",
    icon: "⑂",
  },
  {
    href: "/projects?tab=epics",
    label: "Full-Stack Epics",
    description: "Multi-department contract-locked epics and integration checks",
    keywords: "epics rfc contract multi department",
    icon: "❖",
  },
  {
    href: "/projects?tab=deepwiki",
    label: "DeepWiki & Business Rules",
    description: "Commit-pinned architecture diagrams and Pod E rule atlas",
    keywords: "deepwiki wiki mermaid business rules atlas",
    icon: "⌘",
  },
  {
    href: "/projects?tab=repoBinding",
    label: "Local Git Binding",
    description: "Bind and incrementally sync host Git repositories via bare mirror",
    keywords: "git repo binding mirror local sync",
    icon: "⇄",
  },
  {
    href: "/alerts?tab=decision-inbox",
    label: "Executive Decision Inbox",
    description: "Triage overnight Night Shift proposals under CFO budget caps",
    keywords: "decision inbox proposals cto nightshift approve",
    icon: "▤",
  },
  {
    href: "/alerts?tab=nightshift",
    label: "Night Shift Console",
    description: "Configure overnight policy, budget caps, emergency stop, and dry runs",
    keywords: "nightshift overnight schedule policy budget dry run",
    icon: "☾",
  },
];

/**
 * Determine whether a navigation item should be highlighted for the given
 * pathname using longest-prefix matching across all nav items so nested routes
 * like `/missions/history` do not simultaneously highlight `/missions`.
 */
export function isNavItemActive(
  pathname: string,
  href: string,
  items: NavItem[] = NAV_ITEMS,
): boolean {
  if (href === "/") {
    return pathname === "/";
  }
  const matches = (candidateHref: string) =>
    candidateHref !== "/" &&
    (pathname === candidateHref || pathname.startsWith(`${candidateHref}/`));

  if (!matches(href)) {
    return false;
  }

  let longestMatchLength = href.length;
  for (const item of items) {
    if (matches(item.href) && item.href.length > longestMatchLength) {
      longestMatchLength = item.href.length;
    }
  }
  return href.length === longestMatchLength;
}

