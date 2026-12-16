import { describe, expect, it } from "vitest";

import { assessRepoReadiness } from "./repo-readiness";

describe("assessRepoReadiness", () => {
  it("detects primary language, maturity tier, manifests, tests, and excluded files", () => {
    const report = assessRepoReadiness([
      { path: "pom.xml", bytes: 1200, selected: true, overlayAction: "include" },
      { path: "src/main/java/com/acme/Ledger.java", language: "java", bytes: 2400, selected: true, overlayAction: "include" },
      { path: "src/test/java/com/acme/LedgerTest.java", language: "java", bytes: 1800, selected: true, overlayAction: "include" },
      { path: "docs/notes.md", language: "other", bytes: 500, selected: false, overlayAction: "exclude" },
    ]);

    expect(report.primaryLanguage).toBe("java");
    expect(report.maturityTier?.tier).toBe("Tier 1");
    expect(report.includedCount).toBe(3);
    expect(report.excludedCount).toBe(1);
    expect(report.totalBytes).toBe(5400);
    expect(report.detectedManifests).toEqual(["pom.xml"]);
    expect(report.detectedTestFiles).toEqual(["src/test/java/com/acme/LedgerTest.java"]);
    expect(report.warnings).toEqual([]);
    expect(report.ready).toBe(true);
  });

  it("warns on empty selection, missing tests, and oversized bundles", () => {
    const empty = assessRepoReadiness([
      { path: "ignored.py", bytes: 100, selected: false, overlayAction: "exclude" },
    ]);
    expect(empty.ready).toBe(false);
    expect(empty.warnings[0]).toContain("No included files selected");

    const big = assessRepoReadiness([
      { path: "app.txt", bytes: 11 * 1024 * 1024, selected: true, overlayAction: "include" },
    ]);
    expect(big.ready).toBe(false);
    expect(big.warnings).toHaveLength(3);
  });
});
