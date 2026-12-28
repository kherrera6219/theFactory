export type ModelOption = {
  label: string;
  provider: "openai" | "anthropic" | "gemini";
  model:
    | "gpt-6.3-astra"
    | "gpt-6.2-sol"
    | "gpt-6.1-terra"
    | "gpt-6.1-terrea"
    | "gpt-6-luna"
    | "gpt-5.6"
    | "openai-tiered"
    | "claude-fable-5-2"
    | "claude-opus-5-5"
    | "claude-sonnet-5-5"
    | "claude-haiku-5-5"
    | "claude-ops-5.5"
    | "claude-opus-5.5"
    | "claude-opus-4-8"
    | "claude-tiered"
    | "gemini-4-tiered"
    | "gemini-4-carbon"
    | "gemini-4-neon"
    | "gemini-4-helium"
    | "gemini-helium"
    | "gemini-4-hydrogen"
    | "gemini-4-argon"
    | "gemini-3.8-flash";
  endpoint: string;
  tier?: "T1" | "T2" | "T3" | "T4" | "Preset";
  effort: "high";
};

export const MODEL_OPTIONS: ModelOption[] = [
  {
    label: "Gemini 4 Tiered (Carbon / Neon / Helium / Hydrogen)",
    provider: "gemini",
    model: "gemini-4-tiered",
    endpoint: "Role-tiered: Carbon (13) · Neon (38) · Helium (7) · Hydrogen (12)",
    tier: "Preset",
    effort: "high",
  },
  {
    label: "OpenAI Tiered (Astra / Sol / Terra / Luna)",
    provider: "openai",
    model: "openai-tiered",
    endpoint: "Role-tiered: Astra (13) · Sol (38) · Terra (7) · Luna (12)",
    tier: "Preset",
    effort: "high",
  },
  {
    label: "Claude Tiered (Fable / Opus / Sonnet / Haiku)",
    provider: "anthropic",
    model: "claude-tiered",
    endpoint: "Role-tiered: Fable (13) · Opus (38) · Sonnet (7) · Haiku (12)",
    tier: "Preset",
    effort: "high",
  },
  {
    label: "Gemini 4 Carbon (T1)",
    provider: "gemini",
    model: "gemini-4-carbon",
    endpoint: "POST /v1beta/models/gemini-4-carbon:generateContent",
    tier: "T1",
    effort: "high",
  },
  {
    label: "Gemini 4 Neon (T2)",
    provider: "gemini",
    model: "gemini-4-neon",
    endpoint: "POST /v1beta/models/gemini-4-neon:generateContent",
    tier: "T2",
    effort: "high",
  },
  {
    label: "Gemini 4 Helium (T3)",
    provider: "gemini",
    model: "gemini-4-helium",
    endpoint: "POST /v1beta/models/gemini-4-helium:generateContent",
    tier: "T3",
    effort: "high",
  },
  {
    label: "Gemini 4 Hydrogen (T4)",
    provider: "gemini",
    model: "gemini-4-hydrogen",
    endpoint: "POST /v1beta/models/gemini-4-hydrogen:generateContent",
    tier: "T4",
    effort: "high",
  },
  {
    label: "GPT-6.3 Astra (T1)",
    provider: "openai",
    model: "gpt-6.3-astra",
    endpoint: "POST /v1/responses",
    tier: "T1",
    effort: "high",
  },
  {
    label: "GPT-6.2 Sol (T2)",
    provider: "openai",
    model: "gpt-6.2-sol",
    endpoint: "POST /v1/responses",
    tier: "T2",
    effort: "high",
  },
  {
    label: "GPT-6.1 Terra (T3)",
    provider: "openai",
    model: "gpt-6.1-terra",
    endpoint: "POST /v1/responses",
    tier: "T3",
    effort: "high",
  },
  {
    label: "GPT-6 Luna (T4)",
    provider: "openai",
    model: "gpt-6-luna",
    endpoint: "POST /v1/responses",
    tier: "T4",
    effort: "high",
  },
  {
    label: "Claude Fable 5.2 (T1)",
    provider: "anthropic",
    model: "claude-fable-5-2",
    endpoint: "POST /v1/messages",
    tier: "T1",
    effort: "high",
  },
  {
    label: "Claude Opus 5.5 (T2)",
    provider: "anthropic",
    model: "claude-opus-5-5",
    endpoint: "POST /v1/messages",
    tier: "T2",
    effort: "high",
  },
  {
    label: "Claude Sonnet 5.5 (T3)",
    provider: "anthropic",
    model: "claude-sonnet-5-5",
    endpoint: "POST /v1/messages",
    tier: "T3",
    effort: "high",
  },
  {
    label: "Claude Haiku 5.5 (T4)",
    provider: "anthropic",
    model: "claude-haiku-5-5",
    endpoint: "POST /v1/messages",
    tier: "T4",
    effort: "high",
  },
];

export const DEFAULT_MODEL_OPTION = MODEL_OPTIONS[0];

const LEGACY_MODEL_ALIASES: Record<string, ModelOption["model"]> = {
  "gpt-6.1-terrea": "gpt-6.1-terra",
  "gpt-5.6": "gpt-6.1-terra",
  "gpt-5.5": "gpt-6.1-terra",
  "claude-ops-5.5": "claude-opus-5-5",
  "claude-opus-5.5": "claude-opus-5-5",
  "claude-opus-4-8": "claude-opus-5-5",
  "gemini-helium": "gemini-4-helium",
  "gemini-4-argon": "gemini-4-tiered",
  "gemini-3.8-flash": "gemini-4-tiered",
  "gemini-3.7-flash": "gemini-4-tiered",
  "gemini-3.6-flash": "gemini-4-tiered",
  "gemini-3.5-flash": "gemini-4-tiered",
};

function providerFallbackOption(
  rawModel: string,
  providerHint?: string | null,
): ModelOption {
  const normalizedProvider = (providerHint ?? "").trim().toLowerCase();
  const normalizedModel = rawModel.toLowerCase();
  if (normalizedProvider === "anthropic" || normalizedModel.startsWith("claude")) {
    return MODEL_OPTIONS.find((option) => option.model === "claude-opus-5-5") ?? DEFAULT_MODEL_OPTION;
  }
  if (normalizedProvider === "openai" || normalizedModel.startsWith("gpt-")) {
    return MODEL_OPTIONS.find((option) => option.model === "gpt-6.1-terra") ?? DEFAULT_MODEL_OPTION;
  }
  return DEFAULT_MODEL_OPTION;
}

// Normalizes known legacy/typo aliases to canonical MODEL_OPTIONS entries and
// preserves provider affinity when falling back for unknown Anthropic/OpenAI
// models so Anthropic/OpenAI slots never mis-display as Gemini.
export function modelOptionFor(
  model: string | null | undefined,
  providerHint?: string | null,
): ModelOption {
  const trimmed = (model ?? "").trim();
  const normalized = LEGACY_MODEL_ALIASES[trimmed] ?? trimmed;
  return (
    MODEL_OPTIONS.find((option) => option.model === normalized) ??
    providerFallbackOption(trimmed, providerHint)
  );
}

const GEMINI_CARBON_AGENT_IDS = new Set([
  "AGENT-02-CEO",
  "AGENT-05-SECURITY",
  "AGENT-08-COMPLIANCE",
  "AGENT-41-RQCA",
  "AGENT-42-DESIGNER",
  "AGENT-44-ARCHITECT",
  "AGENT-46-MIGRATION",
  "AGENT-50-REVIEWER",
  "AGENT-56-PRIVACY",
  "AGENT-60-VALIDATOR",
  "AGENT-61-PODE-MGR",
  "AGENT-62-PODE-AUDIT",
  "AGENT-68-ASSEMBLY",
]);

const GEMINI_HELIUM_AGENT_IDS = new Set([
  "AGENT-48-PLATFORM",
  "AGENT-52-ACCESSIBILITY",
  "AGENT-53-LOCALIZATION",
  "AGENT-58-MOBILE",
  "AGENT-59-INTEGRATION",
  "AGENT-65-VB",
  "AGENT-66-PASCAL",
]);

const GEMINI_HYDROGEN_AGENT_IDS = new Set([
  "AGENT-03-BROKER",
  "AGENT-04-ACCOUNTANT",
  "AGENT-06-IS",
  "AGENT-07-VC",
  "AGENT-09-HW",
  "AGENT-11-DEPLOY",
  "AGENT-13-PODA-AUDIT",
  "AGENT-19-PODB-AUDIT",
  "AGENT-25-PODC-AUDIT",
  "AGENT-31-PODD-AUDIT",
  "AGENT-40-TESTDATA",
  "AGENT-51-DOCUMENTATION",
]);

// Static agent registry — fallback when orchestrator is offline.
export const STATIC_AGENT_SLOTS: Array<{
  agentId: string;
  name: string;
  provider: string;
  model: string;
}> = [
  ["AGENT-01-PM", "PM Agent"],
  ["AGENT-02-CEO", "CEO Agent"],
  ["AGENT-03-BROKER", "API Broker"],
  ["AGENT-04-ACCOUNTANT", "Accountant"],
  ["AGENT-05-SECURITY", "Security Agent"],
  ["AGENT-06-IS", "IS Agent"],
  ["AGENT-07-VC", "Version Control Agent"],
  ["AGENT-08-COMPLIANCE", "Compliance Agent"],
  ["AGENT-09-HW", "Hardware-Mapping Injector"],
  ["AGENT-10-TESTER", "System Integration Tester"],
  ["AGENT-11-DEPLOY", "Deployment Agent"],
  ["AGENT-12-PODA-MGR", "Pod A Sub-Manager"],
  ["AGENT-13-PODA-AUDIT", "Pod A QC/Audit"],
  ["AGENT-14-PYTHON", "Python Specialist"],
  ["AGENT-15-JAVASCRIPT", "JavaScript Specialist"],
  ["AGENT-16-RUBY", "Ruby Specialist"],
  ["AGENT-17-PHP", "PHP Specialist"],
  ["AGENT-18-PODB-MGR", "Pod B Sub-Manager"],
  ["AGENT-19-PODB-AUDIT", "Pod B QC/Audit"],
  ["AGENT-20-C", "C Specialist"],
  ["AGENT-21-CPP", "C++ Specialist"],
  ["AGENT-22-RUST", "Rust Specialist"],
  ["AGENT-23-ZIG", "Zig Specialist"],
  ["AGENT-24-PODC-MGR", "Pod C Sub-Manager"],
  ["AGENT-25-PODC-AUDIT", "Pod C QC/Audit"],
  ["AGENT-26-JAVA", "Java Specialist"],
  ["AGENT-27-CSHARP", "C# Specialist"],
  ["AGENT-28-SCALA", "Scala Specialist"],
  ["AGENT-29-KOTLIN", "Kotlin Specialist"],
  ["AGENT-30-PODD-MGR", "Pod D Sub-Manager"],
  ["AGENT-31-PODD-AUDIT", "Pod D QC/Audit"],
  ["AGENT-32-MATLAB", "MATLAB Specialist"],
  ["AGENT-33-R", "R Specialist"],
  ["AGENT-34-JULIA", "Julia Specialist"],
  ["AGENT-35-MATHEMATICA", "Mathematica Specialist"],
  ["AGENT-36-GO", "Go Specialist"],
  ["AGENT-37-HASKELL", "Haskell Specialist"],
  ["AGENT-38-OCAML", "OCaml Specialist"],
  ["AGENT-39-DEPABS", "Dependency Absorption Agent"],
  ["AGENT-40-TESTDATA", "Database and Test Data Agent"],
  ["AGENT-41-RQCA", "Runtime QC Agent"],
  ["AGENT-42-DESIGNER", "Frontend UI/UX & Graphics Agent"],
  ["AGENT-43-AUDIO", "Sound, SFX & Music Agent"],
  ["AGENT-44-ARCHITECT", "Principal Systems Architect"],
  ["AGENT-45-DATABASE", "Database Architect Agent"],
  ["AGENT-46-MIGRATION", "Application Migration Agent"],
  ["AGENT-47-DATA-MIGRATION", "Data Migration & Reconciliation Agent"],
  ["AGENT-48-PLATFORM", "Cross-Platform Portability Agent"],
  ["AGENT-49-PERFORMANCE", "Performance Engineering Agent"],
  ["AGENT-50-REVIEWER", "Independent Code Reviewer Agent"],
  ["AGENT-51-DOCUMENTATION", "Technical Documentation & Runbook Agent"],
  ["AGENT-52-ACCESSIBILITY", "Accessibility (WCAG) Specialist Agent"],
  ["AGENT-53-LOCALIZATION", "Localization (i18n/RTL) Agent"],
  ["AGENT-54-NETWORK", "Network & Disconnected Systems Agent"],
  ["AGENT-55-SRE", "Site Reliability Engineering (SRE) Agent"],
  ["AGENT-56-PRIVACY", "Data Privacy & Governance Agent"],
  ["AGENT-57-GAME", "Game Simulation & Systems Design Agent"],
  ["AGENT-58-MOBILE", "Mobile Experience & Lifecycle Agent"],
  ["AGENT-59-INTEGRATION", "External Systems Integration Agent"],
  ["AGENT-60-VALIDATOR", "Independent Acceptance Validator"],
  ["AGENT-61-PODE-MGR", "Pod E Legacy Discovery Manager"],
  ["AGENT-62-PODE-AUDIT", "Pod E Legacy Traceability Auditor"],
  ["AGENT-63-COBOL", "COBOL Legacy Analyst"],
  ["AGENT-64-FORTRAN", "Fortran Legacy Analyst"],
  ["AGENT-65-VB", "VB6 / VBA Legacy Analyst"],
  ["AGENT-66-PASCAL", "Pascal / Delphi Legacy Analyst"],
  ["AGENT-67-RPG", "IBM RPG / RPGLE Legacy Analyst"],
  ["AGENT-68-ASSEMBLY", "Assembly Legacy Analyst"],
  ["AGENT-69-ADA", "Ada Legacy Analyst"],
  ["AGENT-70-MAINFRAME", "Mainframe JCL / CICS Analyst"],
].map(([agentId, name]) => ({
  agentId,
  name,
  provider: "gemini",
  model: GEMINI_CARBON_AGENT_IDS.has(agentId)
    ? "gemini-4-carbon"
    : GEMINI_HELIUM_AGENT_IDS.has(agentId)
      ? "gemini-4-helium"
      : GEMINI_HYDROGEN_AGENT_IDS.has(agentId)
        ? "gemini-4-hydrogen"
        : "gemini-4-neon",
}));
