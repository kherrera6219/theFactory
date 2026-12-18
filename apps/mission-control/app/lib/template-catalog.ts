import type { TemplateRecord } from "./types";

export const TEMPLATE_CATALOG: TemplateRecord[] = [
  {
    id: "kit-dispatch-form",
    title: "Dispatch Form & Jobs Board Starter",
    category: "Web Dispatch",
    version: "1.0.0",
    validated: true,
    kitType: "ui",
    summary: "Validated starter kit with accessible dispatch form + list, design tokens, and retry-safe tests.",
    prompt: "Create a dispatch form and jobs board using kit-dispatch-form v1.0.0 defaults with retry-safe job creation.",
  },
  {
    id: "kit-reporting-cli",
    title: "Structured Reporting CLI Starter",
    category: "CLI & Data",
    version: "1.0.0",
    validated: true,
    kitType: "cli",
    summary: "Validated starter kit with deterministic fixture tests and container packaging defaults.",
    prompt: "Create a structured JSON/CSV reporting CLI using kit-reporting-cli v1.0.0 defaults.",
  },
  {
    id: "tpl-modernize-legacy",
    title: "Legacy Modernization Plan",
    category: "Modernization",
    validated: false,
    summary: "Analyze legacy systems, extract LogicNodes, and build phased migration tasks.",
  },
  {
    id: "tpl-quality-audit",
    title: "Enterprise Quality Audit",
    category: "Audit",
    validated: false,
    summary: "Run correctness, security, and performance checks with production-grade reporting.",
  },
  {
    id: "tpl-cross-language",
    title: "Cross-Language Equivalence",
    category: "Verification",
    validated: false,
    summary: "Compare implementations across languages and generate equivalence proof artifacts.",
  },
];
