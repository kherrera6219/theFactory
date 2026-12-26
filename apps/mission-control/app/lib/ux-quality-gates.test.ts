import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

type LighthouseAssertion = [string, Record<string, number>];

type LighthouseConfig = {
  ci?: {
    collect?: {
      url?: string[];
      numberOfRuns?: number;
      startServerCommand?: string;
    };
    assert?: {
      assertions?: Record<string, LighthouseAssertion>;
    };
  };
};

const MC_ROOT = process.cwd();
const LIGHTHOUSE_CONFIG_PATH = path.resolve(MC_ROOT, "lighthouserc.json");
const UX_A11Y_SPEC_PATH = path.resolve(MC_ROOT, "e2e", "ux-a11y-matrix.spec.ts");

function readLighthouseConfig(): LighthouseConfig {
  const raw = readFileSync(LIGHTHOUSE_CONFIG_PATH, "utf8");
  return JSON.parse(raw) as LighthouseConfig;
}

describe("UX quality gates", () => {
  it("keeps lighthouserc.json collect config and enforces category + Core Web Vitals thresholds", () => {
    expect(existsSync(LIGHTHOUSE_CONFIG_PATH)).toBe(true);
    const config = readLighthouseConfig();

    expect(config.ci?.collect?.numberOfRuns).toBeGreaterThanOrEqual(1);
    expect(config.ci?.collect?.startServerCommand).toBeTruthy();
    expect(config.ci?.collect?.url?.length).toBeGreaterThanOrEqual(2);

    const assertions = config.ci?.assert?.assertions;
    expect(assertions).toBeDefined();

    const a11y = assertions?.["categories:accessibility"];
    expect(a11y?.[0]).toBe("error");
    expect(a11y?.[1]?.minScore).toBeGreaterThanOrEqual(0.95);

    const bestPractices = assertions?.["categories:best-practices"];
    expect(bestPractices?.[0]).toBe("error");
    expect(bestPractices?.[1]?.minScore).toBeGreaterThanOrEqual(0.95);

    const performance = assertions?.["categories:performance"];
    expect(performance?.[0]).toBe("warn");
    expect(performance?.[1]?.minScore).toBeGreaterThanOrEqual(0.9);

    const lcp = assertions?.["largest-contentful-paint"];
    expect(lcp?.[0]).toBe("warn");
    expect(lcp?.[1]?.maxNumericValue).toBeLessThanOrEqual(5000);

    const cls = assertions?.["cumulative-layout-shift"];
    expect(cls?.[0]).toBe("warn");
    expect(cls?.[1]?.maxNumericValue).toBeLessThanOrEqual(0.1);

    const tbt = assertions?.["total-blocking-time"];
    expect(tbt?.[0]).toBe("warn");
    expect(tbt?.[1]?.maxNumericValue).toBeLessThanOrEqual(300);
  });

  it("maintains e2e/ux-a11y-matrix.spec.ts covering keyboard, i18n RTL, reduced motion, and WCAG 2.1 AA", () => {
    expect(existsSync(UX_A11Y_SPEC_PATH)).toBe(true);
    const spec = readFileSync(UX_A11Y_SPEC_PATH, "utf8");

    // CommandPalette keyboard focus trap & Escape restore.
    expect(spec).toContain("CommandPalette");
    expect(spec).toContain("Control+k");
    expect(spec).toContain("Shift+Tab");
    expect(spec).toContain("Escape");

    // Spanish (LTR) & Arabic (RTL) locale switching + overflow guards.
    expect(spec).toContain("locale-switcher");
    expect(spec).toMatch(/selectOption\(["']es["']\)/);
    expect(spec).toMatch(/selectOption\(["']ar["']\)/);
    expect(spec).toContain('"rtl"');
    expect(spec).toContain('"ltr"');
    expect(spec).toContain("scrollWidth");

    // Reduced motion preference + console/page error assertions.
    expect(spec).toContain('reducedMotion: "reduce"');
    expect(spec).toContain("pageerror");

    // Keyboard skip link into #main-content.
    expect(spec).toContain('a.skip-link[href="#main-content"]');
    expect(spec).toContain("#main-content");

    // Automated axe-core WCAG 2.1 AA enforcement.
    expect(spec).toContain("@axe-core/playwright");
    expect(spec).toContain("wcag2a");
    expect(spec).toContain("wcag2aa");
    expect(spec).toContain("wcag21a");
    expect(spec).toContain("wcag21aa");
    expect(spec).toContain("moderate");
    expect(spec).toContain("serious");
    expect(spec).toContain("critical");
  });
});
