import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const APP_ROOT = path.resolve(process.cwd(), "app");
const NEXT_FONT_VARS = new Set(["--font-display", "--font-mono"]);

function walkSourceFiles(dir: string): string[] {
  const results: string[] = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const fullPath = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      results.push(...walkSourceFiles(fullPath));
    } else if (/\.(css|tsx)$/.test(entry.name) && !/\.test\./.test(entry.name)) {
      results.push(fullPath);
    }
  }
  return results;
}

describe("design tokens", () => {
  it("has zero undefined fallback-less CSS var(--*) references across app/**/*.{css,tsx}", () => {
    const files = walkSourceFiles(APP_ROOT);
    const defined = new Set<string>(NEXT_FONT_VARS);

    for (const file of files) {
      const content = readFileSync(file, "utf8");
      for (const match of content.matchAll(/(--[a-zA-Z0-9_-]+)\s*:/g)) {
        defined.add(match[1]);
      }
    }

    const undefinedRefs: string[] = [];
    for (const file of files) {
      const rel = path.relative(APP_ROOT, file);
      const lines = readFileSync(file, "utf8").split(/\r?\n/);
      lines.forEach((line, index) => {
        for (const match of line.matchAll(/var\(\s*(--[a-zA-Z0-9_-]+)\s*(,)?/g)) {
          const token = match[1];
          const hasFallback = Boolean(match[2]);
          if (!hasFallback && !defined.has(token)) {
            undefinedRefs.push(`${rel}:${index + 1} -> var(${token})`);
          }
        }
      });
    }

    expect(undefinedRefs).toEqual([]);
  });
});
