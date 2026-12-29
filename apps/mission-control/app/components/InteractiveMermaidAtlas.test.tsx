// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  InteractiveMermaidAtlas,
  type MermaidAtlasDiagram,
} from "./InteractiveMermaidAtlas";
import {
  DEEPWIKI_MEMORY_MESSAGES,
  tDeepWikiMemory,
  type DeepWikiMemoryKey,
} from "../lib/i18n-slices/deepwiki-memory";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const SAMPLE_DIAGRAM: MermaidAtlasDiagram = {
  diagram_id: "module_dependencies",
  title: "Module & Call Dependency Graph",
  mermaid: 'flowchart LR\n    m0["app/main.py (3 syms)"]\n    m1["app/db.py (2 syms)"]\n    m0 --> m1\n',
  width: 980,
  height: 260,
  nodes: [
    {
      id: "m0",
      label: "app/main.py",
      subtitle: "python · 3 symbols · 1 rules",
      kind: "entrypoint",
      path: "app/main.py",
      start_line: 1,
      commit_sha: "abc123456789",
      x: 200,
      y: 100,
    },
    {
      id: "m1",
      label: "app/db.py",
      subtitle: "python · 2 symbols · 0 rules",
      kind: "legacy_rule",
      path: "app/db.py",
      start_line: 10,
      commit_sha: "abc123456789",
      x: 520,
      y: 100,
    },
  ],
  edges: [{ from: "m0", to: "m1", relation: "imports" }],
};

describe("InteractiveMermaidAtlas & 4-locale i18n slice", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
  });

  it("maintains 100% 4-locale key and placeholder parity across en/es/fr/ar", () => {
    const enKeys = Object.keys(DEEPWIKI_MEMORY_MESSAGES.en).sort() as DeepWikiMemoryKey[];
    for (const locale of ["es", "fr", "ar"] as const) {
      const locKeys = Object.keys(DEEPWIKI_MEMORY_MESSAGES[locale]).sort();
      expect(locKeys).toEqual(enKeys);
      for (const key of enKeys) {
        const enTokens = (DEEPWIKI_MEMORY_MESSAGES.en[key].match(/\{[a-zA-Z0-9_]+\}/g) ?? []).sort();
        const locTokens = (DEEPWIKI_MEMORY_MESSAGES[locale][key].match(/\{[a-zA-Z0-9_]+\}/g) ?? []).sort();
        expect(locTokens).toEqual(enTokens);
      }
    }
    expect(tDeepWikiMemory("fr", "wiki.tabModules", { count: 7 })).toContain("7");
  });

  it("renders accessible SVG nodes, handles click/keyboard selection, and toggles .mmd source", async () => {
    const onSelect = vi.fn();
    await act(async () => {
      root.render(
        <InteractiveMermaidAtlas
          diagram={SAMPLE_DIAGRAM}
          selectedNodeId="m0"
          onSelectNode={onSelect}
        />,
      );
    });

    const nodeButtons = container.querySelectorAll('g[role="button"]');
    expect(nodeButtons.length).toBe(2);

    await act(async () => {
      nodeButtons[0].dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });
    expect(onSelect).toHaveBeenCalledWith(expect.objectContaining({ id: "m0", path: "app/main.py" }));

    await act(async () => {
      nodeButtons[1].dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
    });
    expect(onSelect).toHaveBeenCalledWith(expect.objectContaining({ id: "m1", path: "app/db.py" }));

    const viewBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Mermaid"),
    ) as HTMLButtonElement;
    await act(async () => {
      viewBtn.click();
    });
    const rawPre = container.querySelector('[data-testid="mermaid-raw-source"]');
    expect(rawPre?.textContent).toContain("flowchart LR");
  });
});
