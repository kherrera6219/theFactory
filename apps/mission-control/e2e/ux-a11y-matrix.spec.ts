/**
 * Phase 5 UX & Accessibility E2E matrix for Mission Control.
 *
 * Covers:
 * - CommandPalette keyboard open, focus trap (Tab / Shift+Tab), and Escape focus restoration
 * - Spanish (`es`) locale switch, LTR direction, zero horizontal overflow, WCAG 2.1 AA axe check
 * - Arabic (`ar`) locale switch, RTL direction, zero horizontal overflow, WCAG 2.1 AA axe check,
 *   and switching back to English (`en`) restoring LTR
 * - Reduced motion preference (`prefers-reduced-motion: reduce`) with zero console/page errors
 *   and zero moderate/serious/critical WCAG 2.1 AA violations
 * - Keyboard skip link (`a.skip-link[href="#main-content"]`) moving focus into `#main-content`
 */

import { expect, test, type Page, type Route } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

import { attachOperatorSession } from "./test-helpers";

const WCAG_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] as const;

type AxeViolation = {
  id: string;
  impact?: string | null;
  description: string;
  helpUrl: string;
  nodes: Array<{ target: unknown; html: string }>;
};

async function fulfillJson(route: Route, status: number, body: unknown): Promise<void> {
  await route.fulfill({
    status,
    contentType: "application/json",
    body: JSON.stringify(body),
  });
}

function gatewayPathname(url: URL): string {
  return url.pathname.replace(/^\/api\/gateway(?=\/|$)/, "");
}

async function setupUxMocks(page: Page): Promise<void> {
  const now = "2026-12-26T08:00:00.000Z";
  const fixtureMission = {
    mission_id: "mission-ux-001",
    prompt: "Verify Mission Control UX polish, RTL layout, and WCAG 2.1 AA gates.",
    state: "COMPLETE",
    requested_target_language: "typescript",
    mission_type: "BUILD_NEW",
    metadata: { source: "ux-a11y-matrix", project_name: "UX Quality Baseline" },
    created_at: now,
    updated_at: now,
  };

  await page.route("**/api/vault**", async (route) => {
    if (route.request().method() === "GET") {
      return fulfillJson(route, 200, {
        configured: false,
        backend: "local",
        slots: [],
      });
    }
    return fulfillJson(route, 200, { ok: true });
  });

  await page.route("**/api/gateway/**", async (route) => {
    const url = new URL(route.request().url());
    const pathname = gatewayPathname(url);

    if (pathname === "/health" || pathname === "/readyz") {
      return fulfillJson(route, 200, { status: "ok" });
    }
    if (pathname === "/v1/missions") {
      return fulfillJson(route, 200, [fixtureMission]);
    }
    if (pathname === "/v1/missions/mission-ux-001") {
      return fulfillJson(route, 200, fixtureMission);
    }
    if (pathname === "/v1/operations/projects") {
      return fulfillJson(route, 200, [
        {
          project_id: "proj-ux-001",
          name: "UX Quality Baseline",
          status: "ACTIVE",
          mission_count: 1,
          latest_mission_id: "mission-ux-001",
          last_updated_at: now,
        },
      ]);
    }
    if (pathname === "/v1/operations/agents") {
      return fulfillJson(route, 200, {
        agents: [
          {
            agent_id: "AGENT-01-PM",
            name: "Product Manager",
            display_name: "Product Manager",
            role: "intake",
            pod: "executive",
            state: "idle",
            queue_depth: 0,
            workload_pct: 0,
            active_mission_ids: [],
            last_heartbeat: now,
          },
        ],
        assignments: [],
        events: [],
      });
    }
    if (
      pathname === "/v1/operations/events" ||
      pathname === "/v1/operations/alerts" ||
      pathname === "/v1/operations/pod-assignments" ||
      pathname === "/v1/operations/logicnodes" ||
      pathname === "/v1/operations/logic-nodes"
    ) {
      return fulfillJson(route, 200, []);
    }
    return fulfillJson(route, 200, { items: [], events: [], status: "ok" });
  });
}

function formatViolations(contextLabel: string, violations: AxeViolation[]): string {
  if (violations.length === 0) return "";
  return [
    `WCAG 2.1 AA moderate/serious/critical violations on ${contextLabel}:`,
    ...violations.map((violation) => {
      const targets = violation.nodes
        .slice(0, 5)
        .map((node) => `  - ${JSON.stringify(node.target)} :: ${node.html.slice(0, 140)}`)
        .join("\n");
      return `[${violation.impact ?? "unknown"}] ${violation.id}: ${violation.description} (${violation.helpUrl})\n${targets}`;
    }),
  ].join("\n");
}

async function waitForShellReady(page: Page, routePath = "/missions"): Promise<void> {
  await page.goto(routePath, { waitUntil: "domcontentloaded" });
  await expect(page).not.toHaveURL(/\/unlock|\/error/);
  await expect(page.locator("#main-content")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible({ timeout: 15_000 });
  await page.waitForLoadState("networkidle").catch(() => {});
}

async function assertNoModerateOrHigherAxeViolations(
  page: Page,
  contextLabel: string,
): Promise<void> {
  const results = await new AxeBuilder({ page })
    .withTags([...WCAG_TAGS])
    .analyze();

  const moderateOrHigher = results.violations.filter(
    (violation) =>
      violation.impact === "moderate" ||
      violation.impact === "serious" ||
      violation.impact === "critical",
  );

  expect(moderateOrHigher, formatViolations(contextLabel, moderateOrHigher)).toEqual([]);
}

async function assertNoHorizontalOverflow(page: Page, contextLabel: string): Promise<void> {
  const dims = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }));

  expect(
    dims.scrollWidth,
    `Horizontal overflow on ${contextLabel}: scrollWidth=${dims.scrollWidth} > clientWidth=${dims.clientWidth}`,
  ).toBeLessThanOrEqual(dims.clientWidth + 1);
}

test.describe("UX polish, i18n RTL & WCAG 2.1 AA matrix", () => {
  test.beforeEach(async ({ page }) => {
    await attachOperatorSession(page);
    await setupUxMocks(page);
  });

  test("CommandPalette traps keyboard focus and restores focus on Escape", async ({ page }) => {
    // The first-visit tour takes focus when it opens; guided-tour.test.tsx covers it.
    await page.addInitScript(() => localStorage.setItem("hgr-tour-seen-v1", "1"));
    await waitForShellReady(page, "/missions");

    const trigger = page.locator("button.cmd-palette-trigger");
    await expect(trigger).toBeVisible({ timeout: 10_000 });

    // Open via Ctrl+K from the focused trigger.
    await trigger.focus();
    await expect(trigger).toBeFocused();
    await page.keyboard.press("Control+k");

    const dialog = page.getByRole("dialog", { name: "Command palette" });
    const searchInput = page.getByRole("combobox", { name: "Command palette search" });
    await expect(dialog).toBeVisible({ timeout: 10_000 });
    await expect(searchInput).toBeFocused();

    // Tab and Shift+Tab must keep focus trapped inside the dialog.
    await page.keyboard.press("Tab");
    const focusAfterTab = await dialog.evaluate((el) => el.contains(document.activeElement));
    expect(focusAfterTab).toBe(true);

    await page.keyboard.press("Shift+Tab");
    const focusAfterShiftTab = await dialog.evaluate((el) => el.contains(document.activeElement));
    expect(focusAfterShiftTab).toBe(true);

    // Escape closes the dialog and restores focus to the trigger (never escapes to body).
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden({ timeout: 10_000 });
    await expect(trigger).toBeFocused();

    // Also verify click-to-open and Escape restore.
    await trigger.click();
    await expect(dialog).toBeVisible({ timeout: 10_000 });
    await expect(searchInput).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden({ timeout: 10_000 });
    const activeTag = await page.evaluate(() => document.activeElement?.tagName.toLowerCase());
    expect(activeTag).not.toBe("body");
    await expect(trigger).toBeFocused();
  });

  test("Spanish (es) locale switch stays LTR with zero overflow and zero WCAG violations", async ({
    page,
  }) => {
    await waitForShellReady(page, "/missions");

    const switcher = page.getByTestId("locale-switcher");
    await expect(switcher).toBeVisible({ timeout: 10_000 });
    await switcher.selectOption("es");

    await expect(page.locator("html")).toHaveAttribute("lang", "es");
    await expect(page.locator("html")).toHaveAttribute("dir", "ltr");

    await assertNoHorizontalOverflow(page, "/missions (locale=es)");
    await assertNoModerateOrHigherAxeViolations(page, "/missions (locale=es)");
  });

  test("Arabic (ar) locale switch enables RTL with zero overflow, passes axe, and restores LTR on en", async ({
    page,
  }) => {
    await waitForShellReady(page, "/missions");

    const switcher = page.getByTestId("locale-switcher");
    await expect(switcher).toBeVisible({ timeout: 10_000 });
    await switcher.selectOption("ar");

    await expect(page.locator("html")).toHaveAttribute("lang", "ar");
    await expect(page.locator("html")).toHaveAttribute("dir", "rtl");

    await assertNoHorizontalOverflow(page, "/missions (locale=ar, rtl)");
    await assertNoModerateOrHigherAxeViolations(page, "/missions (locale=ar, rtl)");

    await switcher.selectOption("en");
    await expect(page.locator("html")).toHaveAttribute("lang", "en");
    await expect(page.locator("html")).toHaveAttribute("dir", "ltr");
    await assertNoHorizontalOverflow(page, "/missions (locale=en, ltr)");
  });

  test("reduced motion mode renders cleanly with zero console/page errors and passes axe", async ({
    page,
  }) => {
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];

    page.on("console", (message) => {
      if (message.type() === "error") {
        consoleErrors.push(message.text());
      }
    });
    page.on("pageerror", (error) => {
      pageErrors.push(error.message);
    });

    await page.emulateMedia({ reducedMotion: "reduce" });
    await waitForShellReady(page, "/missions");

    await assertNoHorizontalOverflow(page, "/missions (reduced-motion)");
    await assertNoModerateOrHigherAxeViolations(page, "/missions (reduced-motion)");

    expect(pageErrors, `Unexpected page errors: ${pageErrors.join(" | ")}`).toEqual([]);
    expect(consoleErrors, `Unexpected console errors: ${consoleErrors.join(" | ")}`).toEqual([]);
  });

  test("keyboard skip link is reachable via Tab and moves focus into #main-content", async ({
    page,
  }) => {
    await waitForShellReady(page, "/missions");

    await page.keyboard.press("Tab");

    const skipLink = page.locator('a.skip-link[href="#main-content"]');
    await expect(skipLink).toBeFocused();
    await expect(skipLink).toBeVisible();

    await page.keyboard.press("Enter");
    await expect(page.locator("#main-content")).toBeFocused();
  });
});
