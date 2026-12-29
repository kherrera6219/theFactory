// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const fetchJsonMock = vi.fn();

vi.mock("../../../lib/api-client", () => ({
  fetchJson: (...args: unknown[]) => fetchJsonMock(...args),
  missionApiUrl: (path: string) => `http://localhost:8100${path}`,
}));

import { DeepWikiTab, type DeepWikiAtlasResponse } from "./DeepWikiTab";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const SAMPLE_WIKI: DeepWikiAtlasResponse = {
  workspace_id: "ws-cobol1",
  base_commit: "1111222233334444",
  commit_sha: "aaaabbbbccccdddd",
  graph_backend: "local_index",
  overview: {
    repository_summary: "Workspace ws-cobol1 indexed 2 files (140 lines) in cobol, python.",
    primary_language: "python",
    detected_languages: ["cobol", "python"],
    frameworks: ["fastapi"],
    total_files: 2,
    total_symbols: 5,
    total_business_rules: 1,
    pod_e_dialects: ["cobol"],
  },
  modules: [
    {
      path: "legacy/acctfee.cbl",
      language: "cobol",
      projection_method: "regex",
      estimated_lines: 90,
      fan_in: 2,
      symbols: [{ name: "ACCTFEE", kind: "function", line: 1, end_line: 40, signature: "PROGRAM-ID ACCTFEE" }],
      imports: [],
      imported_by: [],
      business_rule_ids: ["BR-COBO-001"],
    },
  ],
  business_rule_atlas: {
    total_rules: 1,
    legacy_rule_count: 1,
    rules: [
      {
        rule_id: "BR-COBO-001",
        title: "[COBOL] IS-VIP-EXEMPT",
        category: "validation_guard",
        dialect_or_language: "cobol",
        is_legacy_pod_e: true,
        analyst_agent_id: "AGENT-63-COBOL",
        source_path: "legacy/acctfee.cbl",
        start_line: 12,
        end_line: 18,
        commit_sha: "aaaabbbbccccdddd",
        rule_expression_excerpt: "88 IS-VIP-EXEMPT VALUE 'Y'.",
        unsupported_hazards: ["COMP-3 packed decimal"],
        linked_tests: ["tests/test_acctfee.py"],
      },
    ],
  },
  diagrams: {
    module_graph: {
      diagram_id: "module_dependencies",
      title: "Module & Call Dependency Graph",
      mermaid: 'flowchart LR\n    m0["legacy/acctfee.cbl"]\n',
      nodes: [{ id: "m0", label: "legacy/acctfee.cbl", path: "legacy/acctfee.cbl", x: 200, y: 90 }],
      edges: [],
    },
    data_flow_graph: {
      diagram_id: "business_data_flow",
      title: "Entrypoint to Business-Rule Data Flow",
      mermaid: 'flowchart TD\n    r0["IS-VIP-EXEMPT"]\n',
      nodes: [{ id: "r0", label: "IS-VIP-EXEMPT", path: "legacy/acctfee.cbl", start_line: 12, x: 200, y: 90 }],
      edges: [],
    },
  },
  focus_inspect: {
    path: "legacy/acctfee.cbl",
    start_line: 12,
    end_line: 18,
    snippet: "88 IS-VIP-EXEMPT VALUE 'Y'.",
  },
};

describe("DeepWikiTab", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    fetchJsonMock.mockReset();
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

  it("loads commit-pinned DeepWiki on click, switches views, and inspects Pod E business rules", async () => {
    fetchJsonMock.mockResolvedValue(SAMPLE_WIKI);

    await act(async () => {
      root.render(<DeepWikiTab missionId="mission-cobol-1" />);
    });

    expect(fetchJsonMock).not.toHaveBeenCalled();
    const loadBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Load Local Engineering Wiki"),
    ) as HTMLButtonElement;

    await act(async () => {
      loadBtn.click();
    });

    expect(fetchJsonMock).toHaveBeenCalledTimes(1);
    expect(container.textContent).toContain("aaaabbbbcccc");
    expect(container.textContent).toContain("Pod E: COBOL");

    const rulesTabBtn = Array.from(container.querySelectorAll("button")).find((b) =>
      b.textContent?.includes("Business Rules"),
    ) as HTMLButtonElement;
    await act(async () => {
      rulesTabBtn.click();
    });

    expect(container.textContent).toContain("BR-COBO-001");
    expect(container.textContent).toContain("AGENT-63-COBOL");
    expect(container.textContent).toContain("COMP-3 packed decimal");
    expect(container.textContent).toContain("88 IS-VIP-EXEMPT VALUE");
  });
});
