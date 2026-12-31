import { describe, expect, it } from "vitest";
import { FEATURE_DEEP_LINKS, NAV_GROUPS, NAV_ITEMS, isNavItemActive } from "./navigation";

describe("navigation helpers", () => {
  it("flattens NAV_GROUPS into NAV_ITEMS", () => {
    expect(NAV_GROUPS.length).toBeGreaterThanOrEqual(3);
    expect(NAV_ITEMS.some((item) => item.href === "/missions")).toBe(true);
    expect(NAV_ITEMS.some((item) => item.href === "/missions/history")).toBe(true);
  });

  it("exposes v3.1.0 project and Night Shift deep links without polluting NAV_ITEMS", () => {
    const hrefs = FEATURE_DEEP_LINKS.map((item) => item.href);
    expect(hrefs).toEqual(
      expect.arrayContaining([
        "/projects?tab=sprints",
        "/projects?tab=mergeQueue",
        "/projects?tab=epics",
        "/projects?tab=deepwiki",
        "/projects?tab=repoBinding",
        "/alerts?tab=decision-inbox",
        "/alerts?tab=nightshift",
      ]),
    );
    expect(NAV_ITEMS.some((item) => item.href.includes("?tab="))).toBe(false);
  });

  it("highlights only the longest matching nav item on nested routes", () => {
    expect(isNavItemActive("/", "/")).toBe(true);
    expect(isNavItemActive("/missions", "/")).toBe(false);

    // /missions/detail and /missions/output belong to /missions
    expect(isNavItemActive("/missions/detail", "/missions")).toBe(true);
    expect(isNavItemActive("/missions/output", "/missions")).toBe(true);
    expect(isNavItemActive("/missions/detail", "/missions/history")).toBe(false);

    // /missions/history should highlight Mission History, NOT Missions
    expect(isNavItemActive("/missions/history", "/missions/history")).toBe(true);
    expect(isNavItemActive("/missions/history", "/missions")).toBe(false);
  });
});
