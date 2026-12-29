import { describe, expect, it } from "vitest";

import {
  applyHunkDecisions,
  buildDiffHunks,
  buildSideBySideRows,
} from "./diff-hunks";
import {
  EPICS_REVIEW_MESSAGES,
  translateEpicsReview,
} from "./i18n-slices/epics-review";

describe("diff-hunks utilities", () => {
  it("returns empty hunks when both before and after are empty or identical", () => {
    expect(buildDiffHunks("", "")).toEqual([]);
    expect(buildDiffHunks("line 1\nline 2", "line 1\nline 2")).toEqual([]);
  });

  it("creates single greenfield hunk when beforeText is empty", () => {
    const hunks = buildDiffHunks("", "const a = 1;\nconst b = 2;");
    expect(hunks).toHaveLength(1);
    expect(hunks[0]?.hunkId).toBe("hunk-1");
    expect(hunks[0]?.newLines).toBe(2);
    expect(hunks[0]?.lines.every((l) => l.type === "add")).toBe(true);
  });

  it("splits distant changes into distinct hunks and builds side-by-side rows", () => {
    const baseLines = Array.from({ length: 16 }, (_, idx) => `line-${idx + 1}`);
    const afterLines = [...baseLines];
    afterLines[1] = "line-2-modified";
    afterLines.splice(14, 1, "line-15-a", "line-15-b");

    const before = baseLines.join("\n");
    const after = afterLines.join("\n");
    const hunks = buildDiffHunks(before, after, 2);

    expect(hunks).toHaveLength(2);
    expect(hunks[0]?.hunkId).toBe("hunk-1");
    expect(hunks[1]?.hunkId).toBe("hunk-2");

    const split0 = buildSideBySideRows(hunks[0]!);
    expect(split0.some((r) => r.left?.type === "del" && r.right?.type === "add")).toBe(true);

    const split1 = buildSideBySideRows(hunks[1]!);
    expect(split1.some((r) => r.left === null && r.right?.type === "add")).toBe(true);
  });

  it("applies per-hunk keep and revert decisions deterministically", () => {
    const baseLines = Array.from({ length: 14 }, (_, idx) => `row-${idx + 1}`);
    const afterLines = [...baseLines];
    afterLines[0] = "row-1-edited";
    afterLines[13] = "row-14-edited";
    const before = baseLines.join("\n");
    const after = afterLines.join("\n");

    expect(applyHunkDecisions(before, after, {})).toBe(after);
    expect(applyHunkDecisions(before, after, { "hunk-99": "revert" })).toBe(after);

    const revertedFirst = applyHunkDecisions(
      before,
      after,
      { "hunk-1": "revert", "hunk-2": "keep" },
      2,
    );
    expect(revertedFirst.startsWith("row-1\n")).toBe(true);
    expect(revertedFirst.endsWith("row-14-edited")).toBe(true);

    const revertedAll = applyHunkDecisions(
      before,
      after,
      { "hunk-1": "revert", "hunk-2": "revert" },
      2,
    );
    expect(revertedAll).toBe(before);

    // Greenfield revert restores empty text
    expect(applyHunkDecisions("", "hello\nworld", { "hunk-1": "revert" })).toBe("");
  });
});

describe("epics-review i18n slice parity", () => {
  it("maintains 100% key parity across en, es, fr, and ar and substitutes params", () => {
    const enKeys = Object.keys(EPICS_REVIEW_MESSAGES.en).sort();
    for (const locale of ["es", "fr", "ar"] as const) {
      expect(Object.keys(EPICS_REVIEW_MESSAGES[locale]).sort()).toEqual(enKeys);
      for (const key of enKeys) {
        const val = EPICS_REVIEW_MESSAGES[locale][key as keyof typeof EPICS_REVIEW_MESSAGES.en];
        expect(val.trim().length).toBeGreaterThan(0);
      }
    }

    const formatted = translateEpicsReview("en", "review.batchSummary", {
      comments: 3,
      reverts: 1,
    });
    expect(formatted).toBe("3 comment(s) · 1 hunk revert(s)");
    expect(translateEpicsReview("es", "review.modeButton")).toBe("Revisar PR");
    expect(
      translateEpicsReview("unknown" as "en", "review.modeButton"),
    ).toBe("Review PR");
  });
});
