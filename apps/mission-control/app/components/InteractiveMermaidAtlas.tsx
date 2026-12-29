"use client";

import { useMemo, useState } from "react";

import { useDeepWikiMemoryT } from "../lib/i18n-slices/deepwiki-memory";

export interface MermaidAtlasNode {
  id: string;
  label: string;
  subtitle?: string;
  kind?: string;
  path?: string;
  start_line?: number;
  commit_sha?: string;
  x: number;
  y: number;
}

export interface MermaidAtlasEdge {
  from: string;
  to: string;
  relation?: string;
}

export interface MermaidAtlasDiagram {
  diagram_id: string;
  title: string;
  mermaid: string;
  width?: number;
  height?: number;
  nodes: MermaidAtlasNode[];
  edges: MermaidAtlasEdge[];
}

export interface InteractiveMermaidAtlasProps {
  diagram: MermaidAtlasDiagram | null;
  selectedNodeId?: string | null;
  onSelectNode?: (node: MermaidAtlasNode) => void;
}

const NODE_WIDTH = 252;
const NODE_HEIGHT = 76;

function truncateLabel(value: string, maxLen: number): string {
  return value.length > maxLen ? `${value.slice(0, maxLen - 1)}…` : value;
}

function rectModifierClass(kind?: string): string {
  if (kind === "entrypoint") return "mermaid-node-rect mermaid-node-rect--entrypoint";
  if (kind === "legacy_rule") return "mermaid-node-rect mermaid-node-rect--legacy";
  return "mermaid-node-rect";
}

export function InteractiveMermaidAtlas({
  diagram,
  selectedNodeId,
  onSelectNode,
}: InteractiveMermaidAtlasProps) {
  const tm = useDeepWikiMemoryT();
  const [showSource, setShowSource] = useState(false);
  const [copied, setCopied] = useState(false);

  const nodeMap = useMemo(() => {
    const map = new Map<string, MermaidAtlasNode>();
    for (const node of diagram?.nodes ?? []) {
      map.set(node.id, node);
    }
    return map;
  }, [diagram]);

  if (!diagram || diagram.nodes.length === 0) {
    return <p className="muted">{tm("mermaid.emptyGraph")}</p>;
  }

  const svgWidth = diagram.width ?? 980;
  const svgHeight = diagram.height ?? 360;
  const markerId = `mermaid-arrow-${diagram.diagram_id}`;

  async function handleCopyMermaid() {
    if (!diagram?.mermaid) return;
    try {
      await navigator.clipboard.writeText(diagram.mermaid);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setShowSource(true);
    }
  }

  return (
    <div className="mermaid-atlas-frame">
      <div className="mermaid-atlas-header">
        <strong>{diagram.title}</strong>
        <div className="inline-actions">
          <button
            type="button"
            className="secondary-button"
            onClick={() => setShowSource((prev) => !prev)}
          >
            {showSource ? tm("mermaid.hideSource") : tm("mermaid.showSource")}
          </button>
          <button
            type="button"
            className="secondary-button"
            onClick={() => void handleCopyMermaid()}
          >
            {copied ? tm("mermaid.copied") : tm("mermaid.copySource")}
          </button>
        </div>
      </div>

      <svg
        className="mermaid-atlas-svg"
        viewBox={`0 0 ${svgWidth} ${svgHeight}`}
        role="group"
        aria-label={diagram.title}
      >
        <defs>
          <marker
            id={markerId}
            markerWidth="8"
            markerHeight="8"
            refX="7"
            refY="4"
            orient="auto"
          >
            <path d="M0,0 L8,4 L0,8 Z" className="mermaid-arrow-head" />
          </marker>
        </defs>

        {diagram.edges.map((edge) => {
          const src = nodeMap.get(edge.from);
          const dst = nodeMap.get(edge.to);
          if (!src || !dst) return null;
          const pathD = `M ${src.x} ${src.y + NODE_HEIGHT / 2} C ${src.x} ${(src.y + dst.y) / 2}, ${dst.x} ${(src.y + dst.y) / 2}, ${dst.x} ${dst.y - NODE_HEIGHT / 2}`;
          return (
            <path
              key={`${edge.from}->${edge.to}`}
              d={pathD}
              className="mermaid-edge-line"
              markerEnd={`url(#${markerId})`}
            />
          );
        })}

        {diagram.nodes.map((node) => {
          const left = node.x - NODE_WIDTH / 2;
          const top = node.y - NODE_HEIGHT / 2;
          const isSelected = selectedNodeId === node.id;
          return (
            <g
              key={node.id}
              className="mermaid-node-group"
              role="button"
              tabIndex={0}
              data-selected={isSelected ? "true" : undefined}
              aria-label={`${node.label}${node.subtitle ? ` — ${node.subtitle}` : ""}`}
              transform={`translate(${left}, ${top})`}
              onClick={() => onSelectNode?.(node)}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  onSelectNode?.(node);
                }
              }}
            >
              <rect
                width={NODE_WIDTH}
                height={NODE_HEIGHT}
                rx={10}
                className={rectModifierClass(node.kind)}
              />
              <text x={14} y={30} className="mermaid-node-title">
                {truncateLabel(node.label, 30)}
              </text>
              {node.subtitle && (
                <text x={14} y={52} className="mermaid-node-sub">
                  {truncateLabel(node.subtitle, 36)}
                </text>
              )}
            </g>
          );
        })}
      </svg>

      {showSource && (
        <pre className="mermaid-source-pre" data-testid="mermaid-raw-source">
          <code>{diagram.mermaid}</code>
        </pre>
      )}
    </div>
  );
}
