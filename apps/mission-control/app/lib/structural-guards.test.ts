import { existsSync, readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const MC_ROOT = process.cwd();
const APP_ROOT = path.resolve(MC_ROOT, "app");
const STYLES_ROOT = path.resolve(APP_ROOT, "styles");
const ELECTRON_ROOT = path.resolve(MC_ROOT, "electron");
const COMPONENTS_ROOT = path.resolve(MC_ROOT, "components");

const IGNORED_DIRS = new Set(["node_modules", ".next", "dist"]);
const HARDCODED_COLOR_RE = /#[0-9a-fA-F]{3,8}\b|\brgba?\s*\(/;

function walkFiles(dir: string, exts: RegExp, excludeTests = true): string[] {
  if (!existsSync(dir)) return [];
  const results: string[] = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (entry.isDirectory()) {
      if (IGNORED_DIRS.has(entry.name)) continue;
      results.push(...walkFiles(path.join(dir, entry.name), exts, excludeTests));
      continue;
    }
    if (!exts.test(entry.name)) continue;
    if (entry.name === "api.gen.ts") continue;
    if (excludeTests && /\.test\.(?:ts|tsx)$/.test(entry.name)) continue;
    results.push(path.join(dir, entry.name));
  }
  return results;
}

function stripCssComments(css: string): string {
  return css.replace(/\/\*[\s\S]*?\*\//g, (match) => match.replace(/[^\n]/g, " "));
}

function extractInlineStyleBlocks(source: string): Array<{ line: number; body: string }> {
  const blocks: Array<{ line: number; body: string }> = [];
  const marker = /style\s*=\s*\{\{/g;
  let match: RegExpExecArray | null;
  while ((match = marker.exec(source)) !== null) {
    const start = match.index + match[0].length;
    let depth = 2;
    let idx = start;
    while (idx < source.length && depth > 0) {
      const ch = source[idx];
      if (ch === "{") depth += 1;
      else if (ch === "}") depth -= 1;
      idx += 1;
    }
    if (depth === 0) {
      const body = source.slice(start, idx - 2);
      const line = source.slice(0, match.index).split(/\r?\n/).length;
      blocks.push({ line, body });
    }
  }
  return blocks;
}

describe("structural invariants (Wave D + c4dc5066)", () => {
  it("has zero hand-written TS/TSX/CSS/Electron files >= 1,000 lines", () => {
    const roots = [APP_ROOT, ELECTRON_ROOT, COMPONENTS_ROOT];
    const offenders: string[] = [];

    for (const root of roots) {
      for (const file of walkFiles(root, /\.(?:ts|tsx|css)$/)) {
        const lineCount = readFileSync(file, "utf8").split(/\r?\n/).length;
        if (lineCount >= 1000) {
          offenders.push(`${path.relative(MC_ROOT, file)} (${lineCount}L)`);
        }
      }
    }

    expect(offenders).toEqual([]);
  });

  it("has zero !important declarations in app/**/*.css (comments ignored)", () => {
    const offenders: string[] = [];
    for (const file of walkFiles(APP_ROOT, /\.css$/)) {
      const stripped = stripCssComments(readFileSync(file, "utf8"));
      const lines = stripped.split(/\r?\n/);
      lines.forEach((line, index) => {
        if (/!important\b/i.test(line)) {
          offenders.push(`${path.relative(MC_ROOT, file)}:${index + 1}: ${line.trim()}`);
        }
      });
    }
    expect(offenders).toEqual([]);
  });

  it("has zero hardcoded hex/rgb/rgba colors in app/styles/**/*.css (comments ignored)", () => {
    const offenders: string[] = [];
    for (const file of walkFiles(STYLES_ROOT, /\.css$/)) {
      const stripped = stripCssComments(readFileSync(file, "utf8"));
      const lines = stripped.split(/\r?\n/);
      lines.forEach((line, index) => {
        if (HARDCODED_COLOR_RE.test(line)) {
          offenders.push(`${path.relative(MC_ROOT, file)}:${index + 1}: ${line.trim()}`);
        }
      });
    }
    expect(offenders).toEqual([]);
  });

  it("has zero hardcoded hex/rgb/rgba colors inside TSX style={{...}} blocks across app/**/*.tsx", () => {
    const offenders: string[] = [];
    for (const file of walkFiles(APP_ROOT, /\.tsx$/)) {
      const content = readFileSync(file, "utf8");
      for (const block of extractInlineStyleBlocks(content)) {
        if (HARDCODED_COLOR_RE.test(block.body)) {
          offenders.push(
            `${path.relative(MC_ROOT, file)}:${block.line}: ${block.body.replace(/\s+/g, " ").trim()}`,
          );
        }
      }
    }
    expect(offenders).toEqual([]);
  });

  it("keeps app/lib/types/index.ts removed", () => {
    expect(existsSync(path.join(APP_ROOT, "lib", "types", "index.ts"))).toBe(false);
  });

  it("keeps app/global-error.tsx importing split CSS directly without the full api-client barrel", () => {
    const content = readFileSync(path.join(APP_ROOT, "global-error.tsx"), "utf8");
    expect(content).toContain('import "./generated-tokens.css";');
    expect(content).toContain('import "./styles/tokens-reset.css";');
    expect(content).toContain('import "./styles/panel-components.css";');
    expect(content).not.toMatch(/from\s+["']\.\/lib\/api-client["']/);
  });

  it("keeps app/layout.tsx explicitly force-dynamic for per-request CSP nonces", () => {
    const content = readFileSync(path.join(APP_ROOT, "layout.tsx"), "utf8");
    expect(content).toContain('export const dynamic = "force-dynamic";');
  });
});
