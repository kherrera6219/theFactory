"use client";

import Link from "next/link";
import { useCallback, useMemo, useState } from "react";

import {
  InteractiveMermaidAtlas,
  type MermaidAtlasDiagram,
  type MermaidAtlasNode,
} from "../../../components/InteractiveMermaidAtlas";
import { Panel } from "../../../components/panel";
import { StatusBadge } from "../../../components/status";
import { fetchJson, missionApiUrl } from "../../../lib/api-client";
import { useDeepWikiMemoryT } from "../../../lib/i18n-slices/deepwiki-memory";
import { useCompanyUi } from "../../../lib/i18n-slices/company-ui";

export interface DeepWikiSymbolItem {
  name: string;
  kind: string;
  line: number;
  end_line: number;
  signature: string;
}

export interface DeepWikiModuleEntry {
  path: string;
  language: string;
  projection_method: string;
  estimated_lines: number;
  fan_in: number;
  is_entrypoint?: boolean;
  symbols: DeepWikiSymbolItem[];
  imports: string[];
  imported_by: string[];
  business_rule_ids: string[];
}

export interface BusinessRuleEntry {
  rule_id: string;
  title: string;
  category: string;
  dialect_or_language: string;
  is_legacy_pod_e: boolean;
  analyst_agent_id: string;
  source_path: string;
  start_line: number;
  end_line: number;
  commit_sha: string;
  rule_expression_excerpt: string;
  unsupported_hazards: string[];
  linked_tests: string[];
}

export interface DeepWikiAtlasResponse {
  workspace_id: string;
  base_commit: string;
  commit_sha: string;
  graph_backend: "neo4j" | "local_index";
  overview: {
    repository_summary: string;
    primary_language: string;
    detected_languages: string[];
    frameworks: string[];
    total_files: number;
    total_symbols: number;
    total_business_rules: number;
    pod_e_dialects: string[];
  };
  modules: DeepWikiModuleEntry[];
  business_rule_atlas: {
    total_rules: number;
    legacy_rule_count: number;
    rules: BusinessRuleEntry[];
  };
  diagrams: {
    module_graph: MermaidAtlasDiagram;
    data_flow_graph: MermaidAtlasDiagram;
  };
  focus_inspect?: {
    path: string;
    start_line: number;
    end_line: number;
    snippet: string;
  } | null;
}

export interface DeepWikiTabProps {
  projectId?: string | null;
  missionId?: string | null;
  versionId?: string | null;
  initialData?: DeepWikiAtlasResponse | null;
}

type WikiSubView = "module_graph" | "data_flow" | "modules" | "rules";

export function DeepWikiTab({
  projectId,
  missionId,
  versionId,
  initialData = null,
}: DeepWikiTabProps) {
  const ui = useCompanyUi();
  const tm = useDeepWikiMemoryT();
  const [wiki, setWiki] = useState<DeepWikiAtlasResponse | null>(initialData);
  const [subView, setSubView] = useState<WikiSubView>("module_graph");
  const [revision, setRevision] = useState<"head" | "baseline">("head");
  const [filterText, setFilterText] = useState("");
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [inspector, setInspector] = useState<{
    path: string;
    start_line: number;
    end_line: number;
    snippet: string;
  } | null>(initialData?.focus_inspect ?? null);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const buildUrl = useCallback(
    (rev: "head" | "baseline", focusPath?: string, startLine = 1) => {
      const qs = new URLSearchParams();
      if (missionId) {
        qs.set("revision", rev);
      } else if (versionId) {
        qs.set("version_id", versionId);
      }
      if (focusPath) {
        qs.set("focus_path", focusPath);
        qs.set("start_line", String(startLine));
        qs.set("end_line", String(startLine + 65));
      }
      const base = missionId
        ? `/v1/missions/${encodeURIComponent(missionId)}/deepwiki`
        : `/v1/operations/projects/${encodeURIComponent(projectId ?? "")}/deepwiki`;
      return missionApiUrl(`${base}?${qs.toString()}`);
    },
    [missionId, projectId, versionId],
  );

  const loadWiki = useCallback(
    async (rev: "head" | "baseline" = revision, focusPath?: string, startLine = 1) => {
      if (!missionId && !projectId) return;
      setLoading(true);
      setErrorMsg(null);
      try {
        const resp = await fetchJson<DeepWikiAtlasResponse>(buildUrl(rev, focusPath, startLine));
        setWiki(resp);
        if (resp.focus_inspect) {
          setInspector(resp.focus_inspect);
        }
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : "Unable to load local Engineering Wiki.");
      } finally {
        setLoading(false);
      }
    },
    [buildUrl, missionId, projectId, revision],
  );

  const handleSelectDiagramNode = useCallback(
    (node: MermaidAtlasNode) => {
      setSelectedNodeId(node.id);
      if (node.path) {
        void loadWiki(revision, node.path, node.start_line ?? 1);
      }
    },
    [loadWiki, revision],
  );

  const normFilter = filterText.trim().toLowerCase();
  const filteredModules = useMemo(() => {
    const all = wiki?.modules ?? [];
    if (!normFilter) return all;
    return all.filter(
      (m) =>
        m.path.toLowerCase().includes(normFilter) ||
        m.symbols.some((s) => s.name.toLowerCase().includes(normFilter)),
    );
  }, [wiki, normFilter]);

  const filteredRules = useMemo(() => {
    const all = wiki?.business_rule_atlas?.rules ?? [];
    if (!normFilter) return all;
    return all.filter(
      (r) =>
        r.title.toLowerCase().includes(normFilter) ||
        r.source_path.toLowerCase().includes(normFilter) ||
        r.dialect_or_language.toLowerCase().includes(normFilter),
    );
  }, [wiki, normFilter]);

  if (!projectId && !missionId) {
    return null;
  }

  return (
    <Panel title={tm("wiki.title")} description={tm("wiki.subtitle")}>
      <div className="deepwiki-toolbar">
        <StatusBadge tone="healthy">{tm("wiki.localOnlyBadge")}</StatusBadge>
        {missionId && (
          <select
            aria-label={tm("wiki.commitLabel")}
            value={revision}
            disabled={loading}
            onChange={(e) => {
              const nextRev = e.target.value === "baseline" ? "baseline" : "head";
              setRevision(nextRev);
              if (wiki) void loadWiki(nextRev);
            }}
          >
            <option value="head">{tm("wiki.revHead")}</option>
            <option value="baseline">{tm("wiki.revBaseline")}</option>
          </select>
        )}
        <button
          type="button"
          className={wiki ? "secondary-button" : "primary-button"}
          disabled={loading}
          onClick={() => void loadWiki(revision)}
        >
          {loading ? tm("wiki.loading") : wiki ? tm("wiki.refreshButton") : tm("wiki.loadButton")}
        </button>
      </div>

      {errorMsg && (
        <div role="alert" className="kl-alert-error">
          {errorMsg}
        </div>
      )}

      {!wiki ? (
        <p className="muted">{tm("wiki.emptyPrompt")}</p>
      ) : (
        <>
          <div className="deepwiki-meta-strip">
            <span>
              <strong>{tm("wiki.commitLabel")}:</strong>{" "}
              <code>{wiki.commit_sha.slice(0, 12)}</code>
            </span>
            <span>·</span>
            <span>
              <strong>{tm("wiki.backendLabel")}:</strong>{" "}
              <code>{wiki.graph_backend}</code>
            </span>
            <span>·</span>
            <span>{wiki.overview.repository_summary}</span>
            {wiki.overview.pod_e_dialects.map((dialect) => (
              <StatusBadge key={dialect} tone="warning">
                {`Pod E: ${dialect.toUpperCase()}`}
              </StatusBadge>
            ))}
          </div>

          <div className="deepwiki-subtabs">
            <button
              type="button"
              className={subView === "module_graph" ? "primary-button" : "secondary-button"}
              onClick={() => setSubView("module_graph")}
            >
              {tm("wiki.tabModuleGraph")}
            </button>
            <button
              type="button"
              className={subView === "data_flow" ? "primary-button" : "secondary-button"}
              onClick={() => setSubView("data_flow")}
            >
              {tm("wiki.tabDataFlow")}
            </button>
            <button
              type="button"
              className={subView === "modules" ? "primary-button" : "secondary-button"}
              onClick={() => setSubView("modules")}
            >
              {tm("wiki.tabModules", { count: filteredModules.length })}
            </button>
            <button
              type="button"
              className={subView === "rules" ? "primary-button" : "secondary-button"}
              onClick={() => setSubView("rules")}
            >
              {tm("wiki.tabBusinessRules", { count: filteredRules.length })}
            </button>
            <input
              type="search"
              aria-label={tm("wiki.filterPlaceholder")}
              className="deepwiki-filter-input"
              value={filterText}
              onChange={(e) => setFilterText(e.target.value)}
              placeholder={tm("wiki.filterPlaceholder")}
            />
          </div>

          {subView === "module_graph" && (
            <InteractiveMermaidAtlas
              diagram={wiki.diagrams.module_graph}
              selectedNodeId={selectedNodeId}
              onSelectNode={handleSelectDiagramNode}
            />
          )}

          {subView === "data_flow" && (
            <InteractiveMermaidAtlas
              diagram={wiki.diagrams.data_flow_graph}
              selectedNodeId={selectedNodeId}
              onSelectNode={handleSelectDiagramNode}
            />
          )}

          {subView === "modules" && (
            <table className="data-table" aria-label={ui("DeepWiki module architecture table")}>
              <thead>
                <tr>
                  <th scope="col">{ui("Module")}</th>
                  <th scope="col">{ui("Language")}</th>
                  <th scope="col">{ui("Extractor")}</th>
                  <th scope="col">{ui("Fan-In")}</th>
                  <th scope="col">{ui("Symbols")}</th>
                </tr>
              </thead>
              <tbody>
                {filteredModules.map((mod) => (
                  <tr key={mod.path}>
                    <td>
                      <button
                        type="button"
                        className="secondary-button compact-btn--row"
                        onClick={() => void loadWiki(revision, mod.path, 1)}
                      >
                        <code>{mod.path}</code>
                      </button>
                    </td>
                    <td>{mod.language}</td>
                    <td><code>{mod.projection_method}</code></td>
                    <td>{mod.fan_in}</td>
                    <td>{mod.symbols.slice(0, 4).map((s) => s.name).join(", ") || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {subView === "rules" && (
            filteredRules.length === 0 ? (
              <p className="muted">{tm("wiki.noRules")}</p>
            ) : (
              <table className="data-table" aria-label={ui("Business-Rule Dictionary")}>
                <thead>
                  <tr>
                    <th scope="col">{ui("Rule ID")}</th>
                    <th scope="col">{ui("Title")}</th>
                    <th scope="col">{ui("Dialect / Lang")}</th>
                    <th scope="col">{ui("Analyst")}</th>
                    <th scope="col">{ui("Source Location")}</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredRules.map((rl) => (
                    <tr key={rl.rule_id}>
                      <td><code>{rl.rule_id}</code></td>
                      <td>
                        <strong>{rl.title}</strong>
                        {rl.unsupported_hazards.length > 0 && (
                          <div className="muted">
                            {ui("Hazards: {0}", rl.unsupported_hazards.join(", "))}
                          </div>
                        )}
                      </td>
                      <td>
                        <StatusBadge tone={rl.is_legacy_pod_e ? "warning" : "info"}>
                          {rl.dialect_or_language}
                        </StatusBadge>
                      </td>
                      <td><code>{rl.analyst_agent_id}</code></td>
                      <td>
                        <button
                          type="button"
                          className="secondary-button compact-btn--row"
                          onClick={() =>
                            void loadWiki(revision, rl.source_path, rl.start_line)
                          }
                        >
                          <code>{`${rl.source_path}:${rl.start_line}`}</code>
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )
          )}

          {inspector && (
            <div className="deepwiki-inspector-card" role="region" aria-label={tm("wiki.inspectorTitle")}>
              <div className="deepwiki-inspector-head">
                <strong>
                  {tm("wiki.inspectorTitle")}:{" "}
                  <code>{`${inspector.path}:${inspector.start_line}-${inspector.end_line}`}</code>{" "}
                  @ <code>{wiki.commit_sha.slice(0, 12)}</code>
                </strong>
                <div className="inline-actions">
                  {missionId && (
                    <Link
                      href={`/missions/output?id=${encodeURIComponent(missionId)}`}
                      className="secondary-button shell-link-button"
                    >
                      {tm("wiki.openInOutput")}
                    </Link>
                  )}
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={() => setInspector(null)}
                  >
                    {tm("wiki.closeInspector")}
                  </button>
                </div>
              </div>
              <pre className="deepwiki-code-pre">
                <code>{inspector.snippet}</code>
              </pre>
            </div>
          )}
        </>
      )}
    </Panel>
  );
}
