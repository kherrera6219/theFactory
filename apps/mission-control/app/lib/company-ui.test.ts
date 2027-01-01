import { readFileSync, readdirSync } from "node:fs";
import path from "node:path";

import ts from "typescript";
import { describe, expect, it } from "vitest";

import { COMPANY_UI_MESSAGES, translateCompanyUi } from "./i18n-slices/company-ui";

const APP = path.resolve(__dirname, "..");
// Names, file paths and sample values that stay the same in every language.
const SAME_EVERYWHERE = new Set([
  "HEAD:",
  "API",
  "OpenAPI 3.1 + SQL:",
  "PostgreSQL, PgBouncer, Redis, Qdrant, Milvus, Neo4j, SeaweedFS.",
]);

const files = readdirSync(APP, { recursive: true, encoding: "utf8" })
  .filter((name) => /\.tsx?$/.test(name) && !/\.test\./.test(name))
  .map((name) => ({ name, source: readFileSync(path.join(APP, name), "utf8") }))
  .filter(({ source }) => /import \{[^}]*(useCompanyUi|englishUi)/.test(source));

function scan(name: string, source: string) {
  const used: string[] = [];
  const untranslated: string[] = [];
  const visit = (node: ts.Node) => {
    if (ts.isCallExpression(node) && node.expression.getText() === "ui") {
      const [first] = node.arguments;
      if (first && ts.isStringLiteralLike(first)) used.push(first.text);
    }
    if (ts.isJsxText(node)) {
      const text = node.text.replace(/\s+/g, " ").trim();
      if (/[A-Za-z]{2}/.test(text.replace(/&\w+;/g, "")) && !SAME_EVERYWHERE.has(text)) {
        untranslated.push(`${name}: ${text}`);
      }
    }
    ts.forEachChild(node, visit);
  };
  visit(ts.createSourceFile(name, source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX));
  return { used, untranslated };
}

describe("company screens", () => {
  // The output page only takes its review messages from this catalogue.
  const scanned = files.map(({ name, source }) => ({ name, ...scan(name, source) }));

  it("translates every sentence passed to ui()", () => {
    const missing = scanned.flatMap((f) => f.used).filter((text) => !COMPANY_UI_MESSAGES[text]);
    expect(missing).toEqual([]);
  });

  it("holds no hard-coded text in the converted screens", () => {
    const found = scanned
      .filter((f) => !f.name.endsWith("page.tsx"))
      .flatMap((f) => f.untranslated);
    expect(found).toEqual([]);
  });

  it("keeps the same values in every language", () => {
    const slots = (text: string) => (text.match(/\{\d+\}/g) ?? []).sort();
    for (const [english, translation] of Object.entries(COMPANY_UI_MESSAGES)) {
      for (const text of Object.values(translation)) {
        expect(text.trim(), english).not.toBe("");
        expect(slots(text), english).toEqual(slots(english));
      }
    }
  });

  it("fills in values and falls back to English", () => {
    expect(translateCompanyUi("en", "Retry {0}", "Login")).toBe("Retry Login");
    expect(translateCompanyUi("es", "Retry {0}", "Login")).toBe("Reintentar Login");
    expect(translateCompanyUi("fr", "Not in the catalogue {0}", 1)).toBe("Not in the catalogue 1");
  });
});
