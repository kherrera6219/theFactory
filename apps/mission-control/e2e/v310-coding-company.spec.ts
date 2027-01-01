/**
 * v3.1.0 Coding Company E2E + WCAG 2.1 AA accessibility spec.
 *
 * Covers with deterministic mocked API routes (zero waitForTimeout sleeps):
 * - /alerts?tab=nightshift (Night Shift Console renders honest HTTP 409 disabled notice, zero axe violations)
 * - /alerts?tab=decision-inbox (Decision Inbox renders proposal card, opens inline Approve dialog with spend cap & note, zero axe violations)
 * - /projects?tab=sprints & /projects?tab=mergeQueue (HTTP 409 disabled-flag notices surface honestly instead of empty state, zero axe violations)
 * - /projects?tab=deepwiki (DeepWiki tab renders without console/page errors and loads atlas cleanly, zero axe violations)
 */

import { expect, test, type Page, type Route } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

import { attachOperatorSession } from "./test-helpers";

const WCAG_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] as const;
const PROJECT_ID = "proj-v310-001";
const NOW_ISO = "2026-12-31T04:00:00.000Z";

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

async function assertNoModerateOrHigherAxeViolations(
  page: Page,
  contextLabel: string,
): Promise<void> {
  const results = await new AxeBuilder({ page }).withTags([...WCAG_TAGS]).analyze();
  const moderateOrHigher = results.violations.filter(
    (violation) =>
      violation.impact === "moderate" ||
      violation.impact === "serious" ||
      violation.impact === "critical",
  );
  expect(moderateOrHigher, formatViolations(contextLabel, moderateOrHigher)).toEqual([]);
}

function attachErrorCollectors(
  page: Page,
  { allow409ConsoleNoise = false }: { allow409ConsoleNoise?: boolean } = {},
): { consoleErrors: string[]; pageErrors: string[] } {
  const consoleErrors: string[] = [];
  const pageErrors: string[] = [];

  page.on("pageerror", (err) => {
    pageErrors.push(err.message);
  });
  page.on("console", (msg) => {
    if (msg.type() !== "error") return;
    const text = msg.text();
    if (allow409ConsoleNoise && text.includes("status of 409")) return;
    consoleErrors.push(text);
  });

  return { consoleErrors, pageErrors };
}

async function setupBaseMocks(
  page: Page,
  options: {
    nightshiftDisabled?: boolean;
    sprintsDisabled?: boolean;
    mergeQueueDisabled?: boolean;
  } = {},
): Promise<void> {
  await page.route("**/api/vault**", async (route) => {
    if (route.request().method() === "GET") {
      return fulfillJson(route, 200, { configured: false, backend: "local", slots: [] });
    }
    return fulfillJson(route, 200, { ok: true });
  });

  await page.route("**/api/gateway/**", async (route) => {
    const url = new URL(route.request().url());
    const pathname = gatewayPathname(url);

    if (pathname === "/health" || pathname === "/readyz") {
      return fulfillJson(route, 200, { status: "ok" });
    }
    if (pathname === "/v1/operations/projects") {
      return fulfillJson(route, 200, [
        {
          project_id: PROJECT_ID,
          project_name: "Acme Coding Company",
          name: "Acme Coding Company",
          status: "ACTIVE",
          mission_count: 3,
          latest_mission_id: "mission-v310-001",
          last_updated_at: NOW_ISO,
        },
      ]);
    }
    if (pathname === "/v1/operations/alerts") {
      return fulfillJson(route, 200, []);
    }
    if (pathname === `/v1/projects/${PROJECT_ID}/nightshift-policy`) {
      if (options.nightshiftDisabled) {
        return fulfillJson(route, 409, {
          detail: "NIGHTSHIFT_SCHEDULER_ENABLED is disabled on this orchestrator.",
        });
      }
      return fulfillJson(route, 200, {
        project_id: PROJECT_ID,
        enabled: false,
        manual_path_verified: true,
        cron_expr: "0 2 * * *",
        timezone: "UTC",
        nightly_cap_usd: 0.5,
        weekly_cap_usd: 2.5,
        routing_mode: "tier4_economy",
        ollama_model: null,
        enabled_jobs: ["cve_dep_hygiene"],
        pause_when_active_missions: true,
        emergency_stopped: false,
        last_run_at: null,
        next_run_at: null,
      });
    }
    if (pathname === "/v1/nightshift/inbox") {
      return fulfillJson(route, 200, {
        generated_at: NOW_ISO,
        digest: {
          scheduler_enabled: true,
          enabled_projects_count: 1,
          pending_proposals_count: 1,
          high_critical_pending_count: 1,
          approved_missions_count: 0,
          spent_24h_usd: 0.14,
          spent_7d_usd: 0.62,
          total_nightly_cap_usd: 1.0,
          total_weekly_cap_usd: 5.0,
          budget_capped_runs_24h: 0,
        },
        proposals: [
          {
            proposal_id: "prop-cve-001",
            run_id: "ns-run-001",
            project_id: PROJECT_ID,
            proposal_kind: "cve_dep_hygiene",
            severity: "high",
            title: "Upgrade vulnerable transitive HTTP parser",
            summary: "Night Shift detected a high-severity advisory with a non-breaking patch release.",
            agent_id: "AGENT-18-SECURITY",
            evidence: { advisory: "GHSA-0000-0000", current: "1.2.3", fixed: "1.2.4" },
            proposed_patch_text: null,
            estimated_fix_cost_usd: 0.4,
            run_spent_usd: 0.08,
            state: "pending_cto",
            spawned_mission_id: null,
            created_at: NOW_ISO,
          },
        ],
      });
    }
    if (pathname === `/v1/projects/${PROJECT_ID}/sprints`) {
      if (options.sprintsDisabled) {
        return fulfillJson(route, 409, {
          detail: "Sprint Board is disabled (set SPRINT_BOARD_ENABLED=true to activate).",
        });
      }
      return fulfillJson(route, 200, []);
    }
    if (pathname === `/v1/projects/${PROJECT_ID}/merge-queue`) {
      if (options.mergeQueueDisabled) {
        return fulfillJson(route, 409, {
          detail: "Merge Queue is disabled (set MERGE_QUEUE_ENABLED=true to activate).",
        });
      }
      return fulfillJson(route, 200, []);
    }
    if (pathname === `/v1/operations/projects/${PROJECT_ID}/deepwiki`) {
      return fulfillJson(route, 200, {
        workspace_id: "ws-v310-001",
        base_commit: "abc123def4567890",
        commit_sha: "abc123def4567890",
        graph_backend: "local_index",
        overview: {
          repository_summary: "Modular FastAPI orchestrator and Next.js Mission Control shell.",
          primary_language: "python",
          detected_languages: ["python", "typescript"],
          frameworks: ["fastapi", "nextjs"],
          total_files: 42,
          total_symbols: 180,
          total_business_rules: 1,
          pod_e_dialects: [],
        },
        modules: [
          {
            path: "services/orchestrator/orchestrator/sprint_planner.py",
            language: "python",
            projection_method: "tree_sitter",
            estimated_lines: 185,
            fan_in: 3,
            symbols: [
              {
                name: "plan_sprint_waves",
                kind: "function",
                line: 40,
                end_line: 92,
                signature: "def plan_sprint_waves(items: list[dict]) -> list[list[dict]]",
              },
            ],
            imports: [],
            imported_by: ["sprint_dispatcher.py"],
            business_rule_ids: ["BR-001"],
          },
        ],
        business_rule_atlas: {
          total_rules: 1,
          legacy_rule_count: 0,
          rules: [
            {
              rule_id: "BR-001",
              title: "Serialize merge queue rebases per project",
              category: "workflow",
              dialect_or_language: "python",
              is_legacy_pod_e: false,
              analyst_agent_id: "AGENT-07-VC",
              source_path: "services/orchestrator/orchestrator/merge_queue.py",
              start_line: 12,
              end_line: 48,
              commit_sha: "abc123def4567890",
              rule_expression_excerpt: "Only one item may rebase at a time per project.",
              unsupported_hazards: [],
              linked_tests: ["tests/services/test_pillar2_worktree_sprints_and_merge_queue.py"],
            },
          ],
        },
        diagrams: {
          module_graph: {
            diagram_id: "module_graph",
            title: "Module Architecture",
            mermaid: "flowchart LR\n  A[sprint_planner] --> B[sprint_dispatcher]",
            width: 680,
            height: 220,
            nodes: [
              {
                id: "A",
                label: "sprint_planner",
                path: "services/orchestrator/orchestrator/sprint_planner.py",
                start_line: 1,
                x: 24,
                y: 40,
              },
              {
                id: "B",
                label: "sprint_dispatcher",
                path: "services/orchestrator/orchestrator/sprint_dispatcher.py",
                start_line: 1,
                x: 340,
                y: 40,
              },
            ],
            edges: [{ from: "A", to: "B", relation: "dispatches" }],
          },
          data_flow_graph: {
            diagram_id: "data_flow_graph",
            title: "Data Flow",
            mermaid: "flowchart LR\n  UI[Mission Control] --> API[API Gateway]",
            width: 680,
            height: 220,
            nodes: [],
            edges: [],
          },
        },
        focus_inspect: null,
      });
    }
    if (pathname.includes("/decisions")) {
      return fulfillJson(route, 200, { active_decisions: [], pending_suggestions: [] });
    }
    if (pathname.includes("/accepted-versions")) {
      return fulfillJson(route, 200, []);
    }
    if (pathname.includes("/audit-events")) {
      return fulfillJson(route, 200, []);
    }
    return fulfillJson(route, 200, []);
  });
}

test.describe("v3.1.0 Coding Company views & WCAG 2.1 AA", () => {
  test.beforeEach(async ({ page }) => {
    await attachOperatorSession(page);
  });

  test("Night Shift Console surfaces HTTP 409 disabled notice cleanly with zero axe violations", async ({
    page,
  }) => {
    const { consoleErrors, pageErrors } = attachErrorCollectors(page, {
      allow409ConsoleNoise: true,
    });
    await setupBaseMocks(page, { nightshiftDisabled: true });

    await page.goto("/alerts?tab=nightshift", { waitUntil: "domcontentloaded" });
    await expect(page.locator("#main-content")).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText("Night Shift scheduler disabled")).toBeVisible({
      timeout: 15_000,
    });
    await expect(page.getByText("NIGHTSHIFT_SCHEDULER_ENABLED=true")).toBeVisible();

    await assertNoModerateOrHigherAxeViolations(page, "/alerts?tab=nightshift");
    expect(pageErrors).toEqual([]);
    expect(consoleErrors).toEqual([]);
  });

  test("Decision Inbox renders proposal card and inline Approve confirmation dialog with zero axe violations", async ({
    page,
  }) => {
    const { consoleErrors, pageErrors } = attachErrorCollectors(page);
    await setupBaseMocks(page);

    await page.goto("/alerts?tab=decision-inbox", { waitUntil: "domcontentloaded" });
    await expect(page.locator("#main-content")).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText("Upgrade vulnerable transitive HTTP parser")).toBeVisible({
      timeout: 15_000,
    });

    await page.getByRole("button", { name: /\$0\.40/ }).click();

    const confirmDialog = page.getByRole("dialog", {
      name: /Confirm Billable Fix Mission/i,
    });
    await expect(confirmDialog).toBeVisible();
    await expect(confirmDialog.getByLabel("Spend Cap (USD)")).toBeVisible();
    await expect(confirmDialog.getByLabel(/Operator Note/i)).toBeVisible();

    await assertNoModerateOrHigherAxeViolations(page, "/alerts?tab=decision-inbox (confirm dialog)");
    expect(pageErrors).toEqual([]);
    expect(consoleErrors).toEqual([]);
  });

  test("Sprint Board and Merge Queue surface HTTP 409 disabled notices instead of empty states", async ({
    page,
  }) => {
    const { consoleErrors, pageErrors } = attachErrorCollectors(page, {
      allow409ConsoleNoise: true,
    });
    await setupBaseMocks(page, { sprintsDisabled: true, mergeQueueDisabled: true });

    await page.goto("/projects?tab=sprints", { waitUntil: "domcontentloaded" });
    await expect(page.locator("#main-content")).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText("Sprint Board disabled")).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText("SPRINT_BOARD_ENABLED=true")).toBeVisible();
    await assertNoModerateOrHigherAxeViolations(page, "/projects?tab=sprints");

    await page.goto("/projects?tab=mergeQueue", { waitUntil: "domcontentloaded" });
    await expect(page.locator("#main-content")).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText("Merge Queue disabled")).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText("MERGE_QUEUE_ENABLED=true")).toBeVisible();
    await assertNoModerateOrHigherAxeViolations(page, "/projects?tab=mergeQueue");

    expect(pageErrors).toEqual([]);
    expect(consoleErrors).toEqual([]);
  });

  test("DeepWiki tab renders without console/page errors and passes axe audit", async ({ page }) => {
    const { consoleErrors, pageErrors } = attachErrorCollectors(page);
    await setupBaseMocks(page);

    await page.goto("/projects?tab=deepwiki", { waitUntil: "domcontentloaded" });
    await expect(page.locator("#main-content")).toBeVisible({ timeout: 15_000 });

    const loadButton = page.locator(".deepwiki-toolbar button.primary-button");
    await expect(loadButton).toBeVisible({ timeout: 15_000 });
    await loadButton.click();

    await expect(
      page.getByText("Modular FastAPI orchestrator and Next.js Mission Control shell."),
    ).toBeVisible({ timeout: 15_000 });

    await assertNoModerateOrHigherAxeViolations(page, "/projects?tab=deepwiki");
    expect(pageErrors).toEqual([]);
    expect(consoleErrors).toEqual([]);
  });
});
