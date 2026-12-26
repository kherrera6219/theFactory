"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import type { MessageKey } from "../lib/i18n";
import { NAV_GROUPS, isNavItemActive } from "../lib/navigation";
import { useLocale } from "./locale-provider";

const GROUP_LABEL_KEYS: Record<string, MessageKey> = {
  Workflow: "nav.group.workflow",
  Observability: "nav.group.observability",
  Configuration: "nav.group.configuration",
};

const ITEM_LABEL_KEYS: Record<string, MessageKey> = {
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

const ITEM_DESCRIPTION_KEYS: Record<string, MessageKey> = {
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

export function ShellNav() {
  const pathname = usePathname();
  const { t } = useLocale();

  return (
    <nav aria-label={t("nav.primary")}>
      {NAV_GROUPS.map((group, groupIndex) => {
        const groupKey = GROUP_LABEL_KEYS[group.label];
        const groupLabel = groupKey ? t(groupKey) : group.label;
        return (
          <div key={group.label} className="shell-nav-group">
            {groupIndex > 0 && (
              <hr className="shell-nav-divider" aria-hidden="true" />
            )}
            <span className="shell-nav-group-label" aria-hidden="true">
              {groupLabel}
            </span>
            <ul className="shell-nav-list">
              {group.items.map((item) => {
                const active = isNavItemActive(pathname, item.href);
                const labelKey = ITEM_LABEL_KEYS[item.href];
                const descriptionKey = ITEM_DESCRIPTION_KEYS[item.href];
                return (
                  <li key={item.href}>
                    <Link
                      href={item.href}
                      className={`shell-nav-item ${active ? "active" : ""}`}
                      aria-current={active ? "page" : undefined}
                    >
                      <span className="shell-nav-label">
                        {labelKey ? t(labelKey) : item.label}
                      </span>
                      <span className="shell-nav-description">
                        {descriptionKey ? t(descriptionKey) : item.description}
                      </span>
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        );
      })}
    </nav>
  );
}
