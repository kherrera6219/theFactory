/**
 * Automated WCAG 2.1 AA accessibility gate for Mission Control primary routes.
 *
 * Audits all 18 workspace routes using `@axe-core/playwright` against
 * WCAG 2.0/2.1 Level A and AA rules (`wcag2a`, `wcag2aa`, `wcag21a`, `wcag21aa`)
 * and fails on any `moderate`, `serious`, or `critical` violation.
 */

import { expect, test, type Page, type Route } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

import { attachOperatorSession } from "./test-helpers";

const ALL_ROUTES = [
  "/",
  "/chat",
  "/missions",
  "/missions/history",
  "/missions/detail?id=mission-a11y-001",
  "/missions/output?id=mission-a11y-001",
  "/projects",
  "/repo",
  "/settings",
  "/agents",
  "/protocol-bus",
  "/alerts",
  "/performance",
  "/databases",
  "/audit",
  "/builder",
  "/logicnodes",
  "/unlock",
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
  const fixtureMission = {
    mission_id: "mission-a11y-001",
    prompt: "Audit Mission Control accessibility baseline across primary routes.",
    state: "COMPLETE",
    requested_target_language: "typescript",
    mission_type: "BUILD_NEW",
    metadata: { source: "a11y-fixture", project_name: "Accessibility Baseline" },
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
    if (pathname === "/v1/missions/mission-a11y-001") {
      return fulfillJson(route, 200, fixtureMission);
    }
    if (pathname === "/v1/missions/mission-a11y-001/events") {
      return fulfillJson(route, 200, []);
    }
    if (pathname === "/v1/missions/mission-a11y-001/chain-trace") {
      return fulfillJson(route, 200, {
        mission_id: "mission-a11y-001",
        events: [],
        routing_version: "v2",
        lifecycle_engine: "mission_flow_v2",
      });
    }
    if (pathname === "/v1/missions/mission-a11y-001/build-artifacts") {
      return fulfillJson(route, 200, []);
    }
    if (pathname === "/v1/missions/mission-a11y-001/token-usage") {
      return fulfillJson(route, 200, {
        mission_id: "mission-a11y-001",
        call_count: 0,
        total_tokens: 0,
        total_input_tokens: 0,
        total_output_tokens: 0,
        total_thinking_tokens: 0,
        estimated_cost_usd: 0,
        estimated_cache_savings_usd: 0,
        unknown_pricing_count: 0,
        by_agent: [],
        by_model: [],
      });
    }
    if (pathname === "/v1/missions/mission-a11y-001/audit-reports") {
      return fulfillJson(route, 200, []);
    }
    if (pathname === "/v1/operations/projects") {
      return fulfillJson(route, 200, [
        {
          project_id: "proj-a11y-001",
          name: "Accessibility Baseline",
          status: "ACTIVE",
          mission_count: 1,
          latest_mission_id: "mission-a11y-001",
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
          {
            agent_id: "AGENT-02-CEO",
            name: "Chief Executive Orchestrator",
            display_name: "Chief Executive Orchestrator",
            role: "routing",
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
    if (pathname === "/v1/operations/events") {
      return fulfillJson(route, 200, []);
    }
    if (pathname === "/v1/operations/logicnodes" || pathname === "/v1/operations/logic-nodes") {
      return fulfillJson(route, 200, []);
    }
    if (pathname === "/v1/operations/pod-assignments") {
      return fulfillJson(route, 200, []);
    }
    if (pathname === "/v1/operations/alerts") {
      return fulfillJson(route, 200, []);
    }
    if (pathname.endsWith("/audit-events") || pathname.endsWith("/audit-reports")) {
      return fulfillJson(route, 200, []);
    }
    if (pathname === "/v1/operations/protocol-bus" || pathname.includes("protocol-bus")) {
      return fulfillJson(route, 200, { events: [], items: [], lanes: [] });
    }
    if (pathname === "/v1/operations/performance" || pathname.includes("performance")) {
      return fulfillJson(route, 200, { metrics: [], summary: {} });
    }
    if (pathname === "/v1/operations/databases" || pathname.includes("databases")) {
      return fulfillJson(route, 200, { databases: [], stores: [] });
    }
    if (pathname.includes("/knowledge-packs")) {
      return fulfillJson(route, 200, { packs: [], items: [] });
    }
    if (pathname.endsWith("/decisions")) {
      return fulfillJson(route, 200, { active: [], suggested: [] });
    }
    if (pathname.endsWith("/versions")) {
      return fulfillJson(route, 200, { versions: [] });
    }
    if (pathname.includes("/audit")) {
      return fulfillJson(route, 200, { events: [], items: [], reports: [] });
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
    `WCAG 2.1 AA moderate/serious/critical violations on ${routePath}:`,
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

  for (const routePath of ALL_ROUTES) {
    test(`${routePath} has zero moderate, serious, or critical WCAG 2.1 AA violations`, async ({ page }) => {
      await page.goto(routePath, { waitUntil: "domcontentloaded" });
      if (routePath !== "/unlock") {
        await expect(page).not.toHaveURL(/\/unlock|\/error/);
      } else {
        await expect(page).not.toHaveURL(/\/error/);
      }
      await expect(page.locator("main")).toBeVisible({ timeout: 15_000 });
      await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible({ timeout: 15_000 });
      await expect(page.getByRole("heading", { level: 1 }).first()).not.toHaveText(/Application Error/i);
      await page.waitForLoadState("networkidle").catch(() => {});

      const results = await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
        .analyze();

      const moderateOrHigher = results.violations.filter(
        (violation) =>
          violation.impact === "moderate" ||
          violation.impact === "serious" ||
          violation.impact === "critical",
      );

      expect(
        moderateOrHigher,
        formatViolations(routePath, moderateOrHigher),
      ).toEqual([]);
    });
  }

  test("open CommandPalette dialog has zero moderate, serious, or critical WCAG 2.1 AA violations", async ({ page }) => {
    await page.goto("/missions", { waitUntil: "domcontentloaded" });
    await expect(page.locator("main")).toBeVisible({ timeout: 15_000 });
    await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible({ timeout: 15_000 });
    await page.waitForLoadState("networkidle").catch(() => {});

    const trigger = page.locator("button.cmd-palette-trigger");
    await expect(trigger).toBeVisible({ timeout: 10_000 });
    await trigger.click();

    const dialog = page.getByRole("dialog", { name: "Command palette" });
    await expect(dialog).toBeVisible({ timeout: 10_000 });

    const results = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();

    const moderateOrHigher = results.violations.filter(
      (violation) =>
        violation.impact === "moderate" ||
        violation.impact === "serious" ||
        violation.impact === "critical",
    );

    expect(
      moderateOrHigher,
      formatViolations("/missions (open CommandPalette)", moderateOrHigher),
    ).toEqual([]);
  });
});
