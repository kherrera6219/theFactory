/**
 * Automated WCAG 2.1 AA accessibility gate for Mission Control primary routes.
 *
 * Audits every primary workspace route using `@axe-core/playwright` against
 * WCAG 2.0/2.1 Level A and AA rules (`wcag2a`, `wcag2aa`, `wcag21a`, `wcag21aa`)
 * and fails on any `serious` or `critical` violation.
 */

import { expect, test, type Page, type Route } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

import { attachOperatorSession } from "./test-helpers";

const PRIMARY_ROUTES = [
  "/",
  "/chat",
  "/missions",
  "/projects",
  "/repo",
  "/settings",
  "/agents",
] as const;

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

async function setupAccessibilityMocks(page: Page): Promise<void> {
  const now = "2026-12-24T12:00:00.000Z";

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
      return fulfillJson(route, 200, [
        {
          mission_id: "mission-a11y-001",
          prompt: "Audit Mission Control accessibility baseline across primary routes.",
          state: "COMPLETE",
          requested_target_language: "typescript",
          metadata: { source: "a11y-fixture", project_name: "Accessibility Baseline" },
          created_at: now,
        },
      ]);
    }
    if (pathname === "/v1/operations/projects") {
      return fulfillJson(route, 200, {
        projects: [
          {
            project_id: "proj-a11y-001",
            name: "Accessibility Baseline",
            status: "ACTIVE",
            mission_count: 1,
            latest_mission_id: "mission-a11y-001",
            last_updated_at: now,
          },
        ],
      });
    }
    if (pathname === "/v1/operations/agents") {
      return fulfillJson(route, 200, {
        agents: [
          {
            agent_id: "AGENT-01-PM",
            display_name: "Product Manager",
            role: "intake",
            pod: "executive",
            state: "idle",
            queue_depth: 0,
            workload_pct: 0,
            last_heartbeat: now,
          },
          {
            agent_id: "AGENT-02-CEO",
            display_name: "Chief Executive Orchestrator",
            role: "routing",
            pod: "executive",
            state: "idle",
            queue_depth: 0,
            workload_pct: 0,
            last_heartbeat: now,
          },
        ],
      });
    }
    if (pathname.endsWith("/decisions")) {
      return fulfillJson(route, 200, { active: [], suggested: [] });
    }
    if (pathname.endsWith("/versions")) {
      return fulfillJson(route, 200, { versions: [] });
    }
    if (pathname.includes("/audit")) {
      return fulfillJson(route, 200, { events: [] });
    }
    return fulfillJson(route, 200, { items: [], events: [], status: "ok" });
  });
}

function formatViolations(
  routePath: string,
  violations: Array<{
    id: string;
    impact?: string | null;
    description: string;
    helpUrl: string;
    nodes: Array<{ target: unknown; html: string }>;
  }>,
): string {
  if (violations.length === 0) return "";
  return [
    `WCAG 2.1 AA serious/critical violations on ${routePath}:`,
    ...violations.map((v) => {
      const targets = v.nodes
        .slice(0, 5)
        .map((n) => `  - ${JSON.stringify(n.target)} :: ${n.html.slice(0, 140)}`)
        .join("\n");
      return `[${v.impact ?? "unknown"}] ${v.id}: ${v.description} (${v.helpUrl})\n${targets}`;
    }),
  ].join("\n");
}

test.describe("WCAG 2.1 AA accessibility gate", () => {
  test.beforeEach(async ({ page }) => {
    await attachOperatorSession(page);
    await setupAccessibilityMocks(page);
  });

  for (const routePath of PRIMARY_ROUTES) {
    test(`${routePath} has zero serious or critical WCAG 2.1 AA violations`, async ({ page }) => {
      await page.goto(routePath, { waitUntil: "domcontentloaded" });
      await expect(page).not.toHaveURL(/\/unlock|\/error/);
      await expect(page.locator("main")).toBeVisible({ timeout: 15_000 });
      await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible({ timeout: 15_000 });
      await page.waitForLoadState("networkidle").catch(() => {});

      const results = await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
        .analyze();

      const blockingViolations = results.violations.filter(
        (violation) => violation.impact === "serious" || violation.impact === "critical",
      );

      expect(
        blockingViolations,
        formatViolations(routePath, blockingViolations),
      ).toEqual([]);
    });
  }
});
