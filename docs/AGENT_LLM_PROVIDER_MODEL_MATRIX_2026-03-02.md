# Agent LLM Provider Model Matrix

Document version: 2026.12.12  
Last updated: 2026-12-12  
Status: Canonical runtime matrix  
Audience: Architects, developers, AI operators, and release reviewers

This document is the current model-routing source of truth for the 41-agent runtime (`services/orchestrator/orchestrator/agent_integrations.py`, `llm_cost_ledger.py`, `sow_estimator.py`, `capabilities.py`). Older phase plans and archived evidence may mention 35-agent, 38-agent, or superseded `gemini-4-argon` / `gemini-3.x` defaults; those references are historical.

---

## Current Default — Gemini 4 Role-Tiered Routing (`gemini-4-tiered`)

Because deprecated `gemini-4-argon` silently routes server-side to Carbon, **theFactory routes all 41 agents across three Gemini 4 models by job responsibility**:

| Tier / Model ID | Assigned Count | Thinking Level | Max Output Tokens | Pricing (USD per 1M in / out) | Assigned Jobs |
|---|---:|---|---:|---|---|
| **`gemini-4-carbon`** | **4** | `high` | `32,768` | `$4.00 / $20.00` | Executive contract/delegation (`CEO`), security threat analysis (`SECURITY`), legal compliance (`COMPLIANCE`), autonomous QC diagnosis (`RQCA`) |
| **`gemini-4-neon`** | **26** | `high` *(codegen: `medium`)* | `65,536` | `$3.00 / $15.00` | Live chat PM (`PM`), integration tester (`TESTER`), dependency absorption (`DEPABS`), Pod A–D Managers, and all 19 Language Specialists |
| **`gemini-4-hydrogen`** | **11** | `low` | `65,536` | `$1.50 / $7.50` | Pod A–D QC/Auditors, API Broker (`BROKER`), Accountant (`ACCOUNTANT`), Knowledge Lake (`IS`), Version Control (`VC`), Hardware (`HW`), Deployment (`DEPLOY`), Test Data (`TESTDATA`) |

---

## Operator-Selectable Model Catalog (Mission Control Settings)

Mission Control **Settings → Primary LLM Provider** (`apps/mission-control/app/(shell)/settings/model-options.ts`) and Gateway **Builder Preview** expose six approved routes (stored in `ACTIVE-LLM-ROUTE`). Choosing **Gemini 4 Tiered** applies the role split above; choosing any single model pins all 41 agents to that route.

| UI Label | Provider Key | Model ID | Route / Endpoint | Notes |
|---|---|---|---|---|
| **Gemini 4 Tiered (Carbon / Neon / Hydrogen)** *(Default)* | `gemini` | `gemini-4-tiered` | Role-tiered (`4 Carbon · 26 Neon · 11 Hydrogen`) | Default `GEMINI_MODEL` across `.env.example`, Compose, Gateway, and Vault migration |
| **Gemini 4 Carbon** | `gemini` | `gemini-4-carbon` | `POST /v1beta/models/gemini-4-carbon:generateContent` | Highest reasoning depth; 32,768 max output |
| **Gemini 4 Neon** | `gemini` | `gemini-4-neon` | `POST /v1beta/models/gemini-4-neon:generateContent` | Balanced coding/agentic workflow model; 65,536 max output |
| **Gemini 4 Hydrogen** | `gemini` | `gemini-4-hydrogen` | `POST /v1beta/models/gemini-4-hydrogen:generateContent` | Fast low-cost workhorse; 65,536 max output |
| **ChatGPT 6.1 Terrea** | `openai` | `gpt-6.1-terrea` | `POST /v1/responses` | High reasoning effort; legacy `gpt-5.6` accepted |
| **Claude Opus 5.5** | `anthropic` | `claude-opus-5-5` | `POST /v1/messages` | Aliases `claude-ops-5.5` / `claude-opus.5.5`; legacy `claude-opus-4-8` supported |

> Superseded Gemini pins (`gemini-3.5-flash`, `gemini-3.6-flash`, `gemini-3.7-flash`, `gemini-3.8-flash`, `gemini-4-argon`) stored in legacy Vault entries automatically migrate forward to `gemini-4-tiered` on read (`apps/mission-control/app/lib/server/vault.ts`).

---

## Per-Agent Defaults (`GEMINI_MODEL=gemini-4-tiered`)

| Agent ID | Agent | Provider | Assigned Model | Thinking Level |
|---|---|---|---|---|
| `AGENT-01-PM` | PM Agent | Gemini | `gemini-4-neon` | high |
| `AGENT-02-CEO` | CEO Agent | Gemini | `gemini-4-carbon` | high |
| `AGENT-03-BROKER` | API Broker | Gemini | `gemini-4-hydrogen` | low |
| `AGENT-04-ACCOUNTANT` | Accountant | Gemini | `gemini-4-hydrogen` | low |
| `AGENT-05-SECURITY` | Security Agent | Gemini | `gemini-4-carbon` | high |
| `AGENT-06-IS` | IS Agent | Gemini | `gemini-4-hydrogen` | low |
| `AGENT-07-VC` | Version Control Agent | Gemini | `gemini-4-hydrogen` | low |
| `AGENT-08-COMPLIANCE` | Compliance Agent | Gemini | `gemini-4-carbon` | high |
| `AGENT-09-HW` | Hardware-Mapping Injector | Gemini | `gemini-4-hydrogen` | low |
| `AGENT-10-TESTER` | System Integration Tester | Gemini | `gemini-4-neon` | high |
| `AGENT-11-DEPLOY` | Deployment Agent | Gemini | `gemini-4-hydrogen` | low |
| `AGENT-12-PODA-MGR` | Pod A Sub-Manager | Gemini | `gemini-4-neon` | high |
| `AGENT-13-PODA-AUDIT` | Pod A QC/Audit | Gemini | `gemini-4-hydrogen` | low |
| `AGENT-14-PYTHON` | Python Specialist | Gemini | `gemini-4-neon` | high / medium codegen |
| `AGENT-15-JAVASCRIPT` | JavaScript Specialist | Gemini | `gemini-4-neon` | high / medium codegen |
| `AGENT-16-RUBY` | Ruby Specialist | Gemini | `gemini-4-neon` | high / medium codegen |
| `AGENT-17-PHP` | PHP Specialist | Gemini | `gemini-4-neon` | high / medium codegen |
| `AGENT-18-PODB-MGR` | Pod B Sub-Manager | Gemini | `gemini-4-neon` | high |
| `AGENT-19-PODB-AUDIT` | Pod B QC/Audit | Gemini | `gemini-4-hydrogen` | low |
| `AGENT-20-C` | C Specialist | Gemini | `gemini-4-neon` | high / medium codegen |
| `AGENT-21-CPP` | C++ Specialist | Gemini | `gemini-4-neon` | high / medium codegen |
| `AGENT-22-RUST` | Rust Specialist | Gemini | `gemini-4-neon` | high / medium codegen |
| `AGENT-23-ZIG` | Zig Specialist | Gemini | `gemini-4-neon` | high / medium codegen |
| `AGENT-24-PODC-MGR` | Pod C Sub-Manager | Gemini | `gemini-4-neon` | high |
| `AGENT-25-PODC-AUDIT` | Pod C QC/Audit | Gemini | `gemini-4-hydrogen` | low |
| `AGENT-26-JAVA` | Java Specialist | Gemini | `gemini-4-neon` | high / medium codegen |
| `AGENT-27-CSHARP` | C# Specialist | Gemini | `gemini-4-neon` | high / medium codegen |
| `AGENT-28-SCALA` | Scala Specialist | Gemini | `gemini-4-neon` | high / medium codegen |
| `AGENT-29-KOTLIN` | Kotlin Specialist | Gemini | `gemini-4-neon` | high / medium codegen |
| `AGENT-30-PODD-MGR` | Pod D Sub-Manager | Gemini | `gemini-4-neon` | high |
| `AGENT-31-PODD-AUDIT` | Pod D QC/Audit | Gemini | `gemini-4-hydrogen` | low |
| `AGENT-32-MATLAB` | MATLAB Specialist | Gemini | `gemini-4-neon` | high / medium codegen |
| `AGENT-33-R` | R Specialist | Gemini | `gemini-4-neon` | high / medium codegen |
| `AGENT-34-JULIA` | Julia Specialist | Gemini | `gemini-4-neon` | high / medium codegen |
| `AGENT-35-MATHEMATICA` | Mathematica Specialist | Gemini | `gemini-4-neon` | high / medium codegen |
| `AGENT-36-GO` | Go Specialist | Gemini | `gemini-4-neon` | high / medium codegen |
| `AGENT-37-HASKELL` | Haskell Specialist | Gemini | `gemini-4-neon` | high / medium codegen |
| `AGENT-38-OCAML` | OCaml Specialist | Gemini | `gemini-4-neon` | high / medium codegen |
| `AGENT-39-DEPABS` | Dependency Absorption Agent | Gemini | `gemini-4-neon` | high |
| `AGENT-40-TESTDATA` | Database and Test Data Agent | Gemini | `gemini-4-hydrogen` | low |
| `AGENT-41-RQCA` | Runtime QC Agent | Gemini | `gemini-4-carbon` | high |

---

## Runtime Defaults

```env
LLM_PROVIDER=gemini
GEMINI_MODEL=gemini-4-tiered
GEMINI_THINKING_LEVEL=high
LLM_CODEGEN_MAX_OUTPUT_TOKENS=65536
LLM_CODEGEN_THINKING_LEVEL=medium
OPENAI_MODEL=gpt-6.1-terrea
OPENAI_REASONING_EFFORT=high
ANTHROPIC_MODEL=claude-opus-5-5
ANTHROPIC_THINKING_BUDGET_TOKENS=8192
```

Provider keys remain externally supplied (via `.env` or Mission Control encrypted Vault slots). Without a live key, the orchestrator falls back to deterministic offline builders so CI checks can run cleanly.
